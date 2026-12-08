"""Teste A/B determinístico por sala com telemetria segmentada (Issue #161).

Permite comparar variantes em tráfego real de forma controlada e com rollback
instantâneo via variáveis de ambiente (sem redeploy):

- ``EXPERIMENTO_ATIVO``:
    - ``"desligado"`` (padrão seguro — 100% retrocompatível)
    - ``"ab_busca"`` (Braço A = busca léxica/baseline; Braço B = busca vetorial)
- ``EXPERIMENTO_PERCENTUAL_B``:
    - inteiro ``0..100`` (ex.: ``20`` para 80/20, ``50`` para 50/50, ``0`` para rollback imediato)

A atribuição usa ``SHA-256(codigo_sala)`` para garantir determinismo: a mesma sala
sempre cai na mesma variante independentemente de quantas vezes a função seja chamada.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
import hashlib
import math
import os
import threading
from typing import Any, Iterable

EXPERIMENTO_DESLIGADO = "desligado"
EXPERIMENTO_AB_BUSCA = "ab_busca"
EXPERIMENTOS_SUPORTADOS = frozenset({EXPERIMENTO_DESLIGADO, EXPERIMENTO_AB_BUSCA})

VARIANTE_CONTROLE_A = "controle_A"
VARIANTE_TRATAMENTO_B = "tratamento_B"
VARIANTE_PADRAO = "padrao"
VARIANTES_CONHECIDAS = (VARIANTE_CONTROLE_A, VARIANTE_TRATAMENTO_B, VARIANTE_PADRAO)

_MAX_AMOSTRAS_LATENCIA = 2000
_MAX_SALAS_RASTREADAS = 10_000


@dataclass(frozen=True)
class AtribuicaoExperimento:
    """Resultado determinístico da atribuição de experimento para uma sala."""

    experimento_ativo: str
    variante: str
    busca: str | None
    percentual_b: int


def obter_experimento_ativo() -> str:
    """Lê ``EXPERIMENTO_ATIVO`` (padrão ``'desligado'`` para valores ausentes ou inválidos)."""
    bruto = (os.environ.get("EXPERIMENTO_ATIVO") or EXPERIMENTO_DESLIGADO).strip().lower()
    if bruto in EXPERIMENTOS_SUPORTADOS:
        return bruto
    return EXPERIMENTO_DESLIGADO


def obter_percentual_b() -> int:
    """Lê ``EXPERIMENTO_PERCENTUAL_B`` (inteiro entre 0 e 100; padrão 0)."""
    bruto = (os.environ.get("EXPERIMENTO_PERCENTUAL_B") or "0").strip()
    try:
        valor = int(bruto)
    except ValueError:
        return 0
    return max(0, min(100, valor))


def bucket_sala(codigo_sala: str) -> int:
    """Calcula um bucket determinístico uniforme em ``0..99`` via SHA-256 do código da sala."""
    normalizado = str(codigo_sala or "").strip().upper()
    digest = hashlib.sha256(normalizado.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 100


def atribuir_variante(
    codigo_sala: str,
    *,
    experimento: str | None = None,
    percentual_b: int | None = None,
) -> str:
    """Atribui de forma determinística a variante de uma sala.

    Retorna:
    - ``"padrao"`` quando ``EXPERIMENTO_ATIVO == "desligado"`` (ou inválido);
    - ``"controle_A"`` ou ``"tratamento_B"`` quando o experimento está ativo.
    """
    exp = (
        obter_experimento_ativo()
        if experimento is None
        else str(experimento).strip().lower()
    )
    if exp == EXPERIMENTO_DESLIGADO or exp not in EXPERIMENTOS_SUPORTADOS:
        return VARIANTE_PADRAO

    pct = (
        obter_percentual_b()
        if percentual_b is None
        else max(0, min(100, int(percentual_b)))
    )
    if pct <= 0:
        return VARIANTE_CONTROLE_A
    if pct >= 100:
        return VARIANTE_TRATAMENTO_B
    return VARIANTE_TRATAMENTO_B if bucket_sala(codigo_sala) < pct else VARIANTE_CONTROLE_A


def resolver_busca_variante(variante: str, experimento: str | None = None) -> str | None:
    """Traduz a variante atribuída no modo de busca do Agente Pesquisa (ou ``None`` no modo padrão)."""
    exp = (
        obter_experimento_ativo()
        if experimento is None
        else str(experimento).strip().lower()
    )
    if exp != EXPERIMENTO_AB_BUSCA:
        return None
    if variante == VARIANTE_CONTROLE_A:
        return "lexica"
    if variante == VARIANTE_TRATAMENTO_B:
        return "vetorial"
    return None


def resolver_experimento_sala(
    codigo_sala: str,
    *,
    experimento: str | None = None,
    percentual_b: int | None = None,
) -> AtribuicaoExperimento:
    """Resolve experimento ativo, variante e modo de busca para ``codigo_sala``."""
    exp = (
        obter_experimento_ativo()
        if experimento is None
        else (str(experimento).strip().lower() if str(experimento).strip().lower() in EXPERIMENTOS_SUPORTADOS else EXPERIMENTO_DESLIGADO)
    )
    pct = (
        obter_percentual_b()
        if percentual_b is None
        else max(0, min(100, int(percentual_b)))
    )
    variante = atribuir_variante(codigo_sala, experimento=exp, percentual_b=pct)
    busca = resolver_busca_variante(variante, experimento=exp)
    return AtribuicaoExperimento(
        experimento_ativo=exp,
        variante=variante,
        busca=busca,
        percentual_b=pct if exp != EXPERIMENTO_DESLIGADO else 0,
    )


def _percentil(valores: Iterable[float], p: float) -> float:
    """Calcula percentil ``p`` (0..100) usando método nearest-rank."""
    ordenados = sorted(valores)
    if not ordenados:
        return 0.0
    indice = max(0, min(len(ordenados) - 1, math.ceil((p / 100.0) * len(ordenados)) - 1))
    return round(ordenados[indice], 2)


def _registrar_chave_limitada(mapa: OrderedDict[str, Any], chave: str, valor: Any = None, *, limite: int = _MAX_SALAS_RASTREADAS) -> None:
    """Insere/atualiza ``chave`` em ``OrderedDict`` aplicando evicção FIFO ao atingir ``limite``."""
    if chave in mapa:
        mapa[chave] = valor
        return
    if len(mapa) >= limite:
        mapa.popitem(last=False)
    mapa[chave] = valor


@dataclass
class _AcumuladorVariante:
    execucoes: int = 0
    latencias_ms: deque[float] = field(default_factory=lambda: deque(maxlen=_MAX_AMOSTRAS_LATENCIA))
    fallbacks: int = 0
    zero_sugestoes: int = 0
    custo_total_usd: float = 0.0
    salas_geradas: OrderedDict[str, None] = field(default_factory=OrderedDict)
    salas_com_voto: OrderedDict[str, None] = field(default_factory=OrderedDict)
    total_votos: int = 0

    def resumir(self) -> dict[str, Any]:
        n = self.execucoes
        salas = len(self.salas_geradas)
        return {
            "execucoes": n,
            "salas_unicas": salas,
            "latencia_p50_ms": _percentil(self.latencias_ms, 50.0),
            "latencia_p95_ms": _percentil(self.latencias_ms, 95.0),
            "fallbacks": self.fallbacks,
            "taxa_fallback": round(self.fallbacks / n, 4) if n else 0.0,
            "zero_sugestoes": self.zero_sugestoes,
            "taxa_zero_sugestoes": round(self.zero_sugestoes / n, 4) if n else 0.0,
            "custo_total_usd": round(self.custo_total_usd, 6),
            "custo_medio_usd": round(self.custo_total_usd / n, 6) if n else 0.0,
            "total_votos": self.total_votos,
            "salas_com_voto": len(self.salas_com_voto),
            "taxa_votos": round(len(self.salas_com_voto) / salas, 4) if salas else 0.0,
        }


class RegistroMetricasExperimento:
    """Coletor em memória (thread-safe) das métricas de execução e conversão por variante A/B."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._dados: dict[str, _AcumuladorVariante] = {
            v: _AcumuladorVariante() for v in VARIANTES_CONHECIDAS
        }
        self._variante_por_sala: OrderedDict[str, str] = OrderedDict()

    def _garantir_variante(self, variante: str) -> _AcumuladorVariante:
        chave = variante if variante in self._dados else VARIANTE_PADRAO
        return self._dados[chave]

    def registrar_execucao(
        self,
        codigo_sala: str,
        variante: str,
        *,
        latencia_ms: float,
        fallback: bool,
        qtd_sugestoes: int,
        custo_usd: float = 0.0,
    ) -> None:
        """Registra uma rodada de ``gerar_sugestoes`` na variante correspondente."""
        sala_norm = str(codigo_sala or "").strip().upper()
        with self._lock:
            acc = self._garantir_variante(variante)
            acc.execucoes += 1
            acc.latencias_ms.append(max(0.0, float(latencia_ms)))
            if fallback:
                acc.fallbacks += 1
            if int(qtd_sugestoes) <= 0:
                acc.zero_sugestoes += 1
            acc.custo_total_usd += max(0.0, float(custo_usd or 0.0))
            if sala_norm:
                _registrar_chave_limitada(acc.salas_geradas, sala_norm)
                _registrar_chave_limitada(
                    self._variante_por_sala,
                    sala_norm,
                    variante if variante in self._dados else VARIANTE_PADRAO,
                )

    def registrar_voto(self, codigo_sala: str, *, variante: str | None = None) -> None:
        """Registra um voto atribuindo-o à variante que gerou as sugestões da sala."""
        sala_norm = str(codigo_sala or "").strip().upper()
        with self._lock:
            alvo = variante or self._variante_por_sala.get(sala_norm) or atribuir_variante(sala_norm)
            acc = self._garantir_variante(alvo)
            acc.total_votos += 1
            if sala_norm:
                _registrar_chave_limitada(acc.salas_com_voto, sala_norm)
                if sala_norm not in acc.salas_geradas:
                    _registrar_chave_limitada(acc.salas_geradas, sala_norm)

    def snapshot(self) -> dict[str, Any]:
        """Retorna fotografia consolidada das métricas segmentadas por variante para ``GET /metrics``."""
        exp_ativo = obter_experimento_ativo()
        pct_b = obter_percentual_b() if exp_ativo != EXPERIMENTO_DESLIGADO else 0
        with self._lock:
            variantes = {nome: acc.resumir() for nome, acc in self._dados.items()}
        return {
            "experimento_ativo": exp_ativo,
            "percentual_b": pct_b,
            "variantes": variantes,
            "criterios_decisao": {
                "vazamentos_pii_max": 0,
                "taxa_fallback": "tratamento_B <= controle_A",
                "latencia_p95_sla_ms": 60000.0,
                "taxa_votos": "tratamento_B >= controle_A",
                "rollback_imediato": "EXPERIMENTO_PERCENTUAL_B=0 ou EXPERIMENTO_ATIVO=desligado",
            },
        }

    def resetar(self) -> None:
        """Limpa todos os contadores em memória (útil para isolamento em testes)."""
        with self._lock:
            self._dados = {v: _AcumuladorVariante() for v in VARIANTES_CONHECIDAS}
            self._variante_por_sala.clear()


metricas_experimentos = RegistroMetricasExperimento()
