"""Onde as salas ficam guardadas (guia oficial, semana 3).

O gerenciador de salas só conversa com um `Repositorio`. Hoje há o de memória, que serve para os testes e
para rodar local; quando o cliente do Supabase da Eduarda (`src/db/supabase_client.py`) existir, entra um
`RepositorioSupabase` com os mesmos três métodos, escolhido por `ROLES_REPOSITORIO=supabase` no `.env`.

A sala é guardada inteira (participantes, cartões, votos), como um agregado: quem grava no banco decide como
quebrar nas 5 tabelas. O de memória perde tudo ao reiniciar o servidor.
"""
from __future__ import annotations

import copy
import os
import threading
from abc import ABC, abstractmethod
from datetime import datetime

from src.salas.modelos import FUSO_BRASILIA, RETENCAO_LGPD, Sala


def _instante(momento: datetime) -> datetime:
    """Datetime com fuso; sem fuso, vale Brasília (como em `SupabaseClient.apagar_salas_expiradas`)."""
    return momento if momento.tzinfo is not None else momento.replace(tzinfo=FUSO_BRASILIA)


class Repositorio(ABC):
    @abstractmethod
    def existe(self, codigo: str) -> bool: ...

    @abstractmethod
    def obter(self, codigo: str) -> Sala | None:
        """Uma cópia da sala; mudanças só valem depois de `salvar`."""

    @abstractmethod
    def salvar(self, sala: Sala) -> None: ...

    @abstractmethod
    def apagar(self, codigo: str) -> bool:
        """Apaga a sala inteira pelo código (issue #216), com tudo o que é dela.

        No banco, apagar a linha de `salas` derruba participantes, janelas, sugestões,
        votos e despesas/rateios em cascata; os vínculos em `usuario_salas` não têm FK
        para `salas` e são apagados junto na mesma operação. Devolve se a sala existia.
        """

    @abstractmethod
    def apagar_expiradas(self, agora: datetime) -> int:
        """Descarte LGPD (ADR 0008): apaga as salas criadas há mais de `RETENCAO_LGPD`, com tudo o que é delas.

        `agora` pode vir com fuso (ex.: UTC) ou sem; sem fuso, vale Brasília. As implementações comparam
        instantes, nunca o texto nem datetimes de tipos misturados.
        Devolve quantas saíram. Tem de poder rodar a qualquer hora e quantas vezes for (idempotente).
        """


class RepositorioMemoria(Repositorio):
    def __init__(self):
        self._salas: dict[str, Sala] = {}
        self._trava = threading.Lock()

    def existe(self, codigo: str) -> bool:
        with self._trava:
            return codigo in self._salas

    def obter(self, codigo: str) -> Sala | None:
        with self._trava:
            s = self._salas.get(codigo)
            return copy.deepcopy(s) if s else None

    def salvar(self, sala: Sala) -> None:
        with self._trava:
            self._salas[sala.codigo] = copy.deepcopy(sala)

    def apagar(self, codigo: str) -> bool:
        cod = (codigo or "").strip().upper()
        if not cod:
            return False
        with self._trava:
            return self._salas.pop(cod, None) is not None

    def apagar_expiradas(self, agora: datetime) -> int:
        # Os dois lados viram instantes com fuso: comparar um datetime sem fuso com outro com fuso dá TypeError.
        limite = _instante(agora)
        with self._trava:
            vencidas = [c for c, s in self._salas.items() if _instante(s.criado_em) + RETENCAO_LGPD < limite]
            for codigo in vencidas:
                del self._salas[codigo]
            return len(vencidas)


_repositorio: Repositorio | None = None
_trava_global = threading.Lock()


def obter_repositorio() -> Repositorio:
    """O repositório do processo, escolhido por `ROLES_REPOSITORIO` (padrão: memoria)."""
    global _repositorio
    with _trava_global:
        if _repositorio is None:
            tipo = os.environ.get("ROLES_REPOSITORIO", "memoria").lower()
            if tipo == "memoria":
                _repositorio = RepositorioMemoria()
            elif tipo == "supabase":
                from src.db.guarda_ambiente import verificar_destino_do_banco
                from src.db.supabase_client import RepositorioSupabase

                # Depois do import: o supabase_client já carregou o .env, então DATABASE_URL está no ambiente.
                verificar_destino_do_banco()
                _repositorio = RepositorioSupabase()
            else:
                raise RuntimeError(
                    f"ROLES_REPOSITORIO={tipo!r} ainda não existe. Implemente um Repositorio em src/db/ "
                    "(obter, salvar, existe) e registre aqui.")
        return _repositorio


def trocar_repositorio(repo: Repositorio | None) -> None:
    """Para testes: usa outro repositório (ou volta ao padrão com None)."""
    global _repositorio
    with _trava_global:
        _repositorio = repo


# ------------------------------------------------------------ log pessoal (issue #183)

class ItemLogPessoal:
    """Envelope compatível com o retorno de `BaseStore.get(...)` do LangGraph (atributo `.value`)."""

    __slots__ = ("value",)

    def __init__(self, value: dict):
        self.value = value


class StoreLogPessoal(ABC):
    """Armazenamento persistente do log pessoal do Agente Pessoal (compatível com `ler_log` / `gravar_no_log`)."""

    @abstractmethod
    def get(self, namespace: tuple[str, ...], key: str) -> ItemLogPessoal | None: ...

    @abstractmethod
    def put(self, namespace: tuple[str, ...], key: str, value: dict) -> None: ...


class StoreLogPessoalMemoria(StoreLogPessoal):
    """Store em memória (thread-safe) para testes e desenvolvimento local (`ROLES_REPOSITORIO=memoria`)."""

    def __init__(self):
        self._dados: dict[tuple[tuple[str, ...], str], dict] = {}
        self._trava = threading.Lock()

    def get(self, namespace: tuple[str, ...], key: str) -> ItemLogPessoal | None:
        with self._trava:
            val = self._dados.get((tuple(namespace), key))
            return ItemLogPessoal(copy.deepcopy(val)) if val is not None else None

    def put(self, namespace: tuple[str, ...], key: str, value: dict) -> None:
        with self._trava:
            self._dados[(tuple(namespace), key)] = copy.deepcopy(value)


_store_log_pessoal: StoreLogPessoal | None = None
_trava_store = threading.Lock()


def obter_store_log_pessoal() -> StoreLogPessoal:
    """Store do log pessoal do processo, seguindo `ROLES_REPOSITORIO` (padrão: memoria)."""
    global _store_log_pessoal
    with _trava_store:
        if _store_log_pessoal is None:
            tipo = os.environ.get("ROLES_REPOSITORIO", "memoria").lower()
            if tipo == "memoria":
                _store_log_pessoal = StoreLogPessoalMemoria()
            elif tipo == "supabase":
                from src.db.supabase_client import StoreLogPessoalSupabase
                _store_log_pessoal = StoreLogPessoalSupabase()
            else:
                raise RuntimeError(
                    f"ROLES_REPOSITORIO={tipo!r} ainda não suporta StoreLogPessoal."
                )
        return _store_log_pessoal


def trocar_store_log_pessoal(store: StoreLogPessoal | None) -> None:
    """Para testes: usa outro store do log pessoal (ou volta ao padrão com None)."""
    global _store_log_pessoal
    with _trava_store:
        _store_log_pessoal = store
