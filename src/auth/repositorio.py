"""Onde as contas, as sessões e os vínculos com salas ficam guardados (issue #117).

O `GerenciadorAuth` (em `rotas.py`) valida, gera hashes e decide os erros HTTP; quem guarda é um
`RepositorioAuth`. É o mesmo desenho de `src/state.py` para as salas: há o de memória, que serve para os
testes e para rodar local, e o de banco entra depois com os mesmos métodos.

Regras que todo repositório segue:
- Só guarda `senha_hash` e o SHA-256 do token de sessão, nunca a senha ou o token em claro.
- Não decide se uma sessão vale: guarda e devolve a `Sessao`; a regra (`Sessao.valida_em`) fica num lugar só.
- Devolve cópias: mudar um `Usuario` devolvido não muda nada guardado até chamar `atualizar_usuario`.
  Assim o de memória se comporta como um banco, e um esquecimento aparece já nos testes.
- `criar_usuario` é quem garante o e-mail único (sem "consulta e depois grava", que deixa duas
  requisições simultâneas passarem); se o e-mail já existe, levanta `EmailJaCadastrado`.
"""
from __future__ import annotations

import copy
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone

BAIRRO_PADRAO = "Asa Norte (SQN 208)"
TRANSPORTE_PADRAO = "Uber / 99"
LIMITE_SALAS_VINCULADAS = 12


class EmailJaCadastrado(Exception):
    """Já existe uma conta com este e-mail."""


@dataclass
class Usuario:
    id: str
    nome: str
    email: str
    senha_hash: str
    bairro_padrao: str = BAIRRO_PADRAO
    transporte_padrao: str = TRANSPORTE_PADRAO
    criado_em: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def publico(self) -> dict:
        """O que pode sair na resposta da API: sem `senha_hash` e sem token (RNF-02)."""
        return {
            "id": self.id,
            "nome": self.nome,
            "email": self.email,
            "bairro_padrao": self.bairro_padrao,
            "transporte_padrao": self.transporte_padrao,
        }


@dataclass
class Sessao:
    """Uma sessão de login. Datas sempre com fuso (UTC), para comparar sem erro."""

    usuario_id: str
    criada_em: datetime
    expira_em: datetime
    revogada_em: datetime | None = None

    def valida_em(self, agora: datetime) -> bool:
        """Vale se ninguém fez logout com ela e o prazo ainda não venceu."""
        return self.revogada_em is None and agora < self.expira_em


class RepositorioAuth(ABC):
    # Usuários
    @abstractmethod
    def criar_usuario(self, usuario: Usuario) -> None:
        """Grava a conta nova. Levanta `EmailJaCadastrado` se o e-mail já tiver dono."""

    @abstractmethod
    def obter_por_id(self, usuario_id: str) -> Usuario | None: ...

    @abstractmethod
    def obter_por_email(self, email: str) -> Usuario | None:
        """`email` já chega normalizado (minúsculas, sem espaços)."""

    @abstractmethod
    def atualizar_usuario(self, usuario: Usuario) -> None:
        """Grava nome, bairro e transporte padrão da conta."""

    # Sessões
    @abstractmethod
    def criar_sessao(self, token_hash: str, sessao: Sessao) -> None: ...

    @abstractmethod
    def obter_sessao(self, token_hash: str) -> Sessao | None:
        """A sessão guardada (válida ou não), ou None se ela não existe."""

    @abstractmethod
    def revogar_sessao(self, token_hash: str, quando: datetime) -> None:
        """Logout: marca `revogada_em`. Só a primeira revogação conta; sessão inexistente é ignorada."""

    # Vínculo usuário ↔ sala
    @abstractmethod
    def vincular_sala(self, usuario_id: str, codigo: str, papel: str) -> None:
        """Liga a sala à conta; a sala vinculada por último fica no topo da lista."""

    @abstractmethod
    def listar_salas(self, usuario_id: str) -> list[dict[str, str]]:
        """`[{"codigo", "papel"}]`, da mais recente para a mais antiga."""


class RepositorioAuthMemoria(RepositorioAuth):
    """Tudo em dicionários do processo: perde tudo ao reiniciar o servidor."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._por_id: dict[str, Usuario] = {}
        self._por_email: dict[str, str] = {}             # email -> usuario_id
        self._sessoes: dict[str, Sessao] = {}            # sha256(token) -> Sessao
        self._salas: dict[str, list[dict[str, str]]] = {}  # usuario_id -> [{"codigo", "papel"}]

    def criar_usuario(self, usuario: Usuario) -> None:
        with self._trava:
            if usuario.email in self._por_email:
                raise EmailJaCadastrado(usuario.email)
            self._por_id[usuario.id] = copy.deepcopy(usuario)
            self._por_email[usuario.email] = usuario.id

    def obter_por_id(self, usuario_id: str) -> Usuario | None:
        with self._trava:
            u = self._por_id.get(usuario_id)
            return copy.deepcopy(u) if u else None

    def obter_por_email(self, email: str) -> Usuario | None:
        with self._trava:
            uid = self._por_email.get(email)
            u = self._por_id.get(uid) if uid else None
            return copy.deepcopy(u) if u else None

    def atualizar_usuario(self, usuario: Usuario) -> None:
        with self._trava:
            atual = self._por_id.get(usuario.id)
            if atual is None:
                return
            atual.nome = usuario.nome
            atual.bairro_padrao = usuario.bairro_padrao
            atual.transporte_padrao = usuario.transporte_padrao

    def criar_sessao(self, token_hash: str, sessao: Sessao) -> None:
        with self._trava:
            self._sessoes[token_hash] = copy.deepcopy(sessao)

    def obter_sessao(self, token_hash: str) -> Sessao | None:
        with self._trava:
            s = self._sessoes.get(token_hash)
            return copy.deepcopy(s) if s else None

    def revogar_sessao(self, token_hash: str, quando: datetime) -> None:
        with self._trava:
            s = self._sessoes.get(token_hash)
            if s is not None and s.revogada_em is None:
                s.revogada_em = quando

    def vincular_sala(self, usuario_id: str, codigo: str, papel: str) -> None:
        with self._trava:
            atuais = self._salas.get(usuario_id, [])
            restantes = [s for s in atuais if s["codigo"] != codigo]
            self._salas[usuario_id] = [{"codigo": codigo, "papel": papel}, *restantes][:LIMITE_SALAS_VINCULADAS]

    def listar_salas(self, usuario_id: str) -> list[dict[str, str]]:
        with self._trava:
            return copy.deepcopy(self._salas.get(usuario_id, []))
