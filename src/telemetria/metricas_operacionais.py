"""Coletor thread-safe de métricas operacionais agregadas (SLIs/SLOs) sem PII — Issue #159.

Mantém em memória (com janelas limitadas para uso constante de RAM) os indicadores
operacionais da API e do pipeline multiagente/RAG, expostos em ``GET /metrics``:

- Requisições HTTP por faixa de status (``2xx``, ``4xx``, ``5xx``) e latência ``p50``/``p95``;
- Geração de sugestões (``p50``/``p95``, ``multiagente_langgraph`` vs fallback ``regras``,
  taxa de 0 sugestões viáveis);
- Busca RAG (``vetorial`` vs fallback ``lexica``);
- Validação do Agente 3 (total de candidatos avaliados, vetos por motivo canônico e
  reprovações de texto);
- Confiabilidade do Juiz LLM (avaliações, sucessos, erros por categoria canônica e taxa de erro — Issue #191);
- Custo estimado USD de chamadas LLM/embeddings (acumulado no processo e janela móvel de 24 h);
- Avaliação automática contra SLOs configuráveis via variáveis de ambiente, retornando
  ``status: "ok" | "alerta"`` e a lista estruturada de violações.

Restrição de privacidade (RNF-02 / LGPD): este módulo **nunca** armazena códigos de sala,
nomes, tokens, IPs, URLs com parâmetros ou textos enviados por usuários — apenas contadores
numéricos, tempos de resposta e categorias fechadas.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import math
import os
import threading
import time
from typing import Any, Iterable, Mapping

_MAX_AMOSTRAS_LATENCIA = 2000
_MAX_EVENTOS_CUSTO_24H = 10_000
_JANELA_CUSTO_S = 86_400.0  # 24 horas

_MOTIVOS_VETO_CANONICOS = frozenset(
    {"orcamento", "horario", "deslocamento", "restricao", "juiz_parecer", "outro"}
)

_TIPOS_ERRO_JUIZ_CANONICOS = frozenset(
    {
        "http_404",
        "http_4xx",
        "http_5xx",
        "json_invalido",
        "timeout",
        "esquema_invalido",
        "erro_rede",
        "outro",
    }
)


def _ler_float_env(nome: str, padrao: float, *, minimo: float = 0.0) -> float:
    bruto = (os.environ.get(nome) or "").strip()
    if not bruto:
        return padrao
    try:
        valor = float(bruto)
    except ValueError:
        return padrao
    if not math.isfinite(valor) or valor < minimo:
        return padrao
    return valor


def _ler_int_env(nome: str, padrao: int, *, minimo: int = 1) -> int:
    bruto = (os.environ.get(nome) or "").strip()
    if not bruto:
        return padrao
    try:
        valor = int(bruto)
    except ValueError:
        return padrao
    return max(minimo, valor)


def _percentil(valores: Iterable[float], p: float) -> float:
    """Calcula percentil ``p`` (0..100) pelo método nearest-rank."""
    ordenados = sorted(valores)
    if not ordenados:
        return 0.0
    indice = max(0, min(len(ordenados) - 1, math.ceil((p / 100.0) * len(ordenados)) - 1))
    return round(ordenados[indice], 2)


def _normalizar_motivo_veto(motivo: str) -> str:
    chave = (motivo or "").strip().lower()
    if chave in _MOTIVOS_VETO_CANONICOS:
        return chave
    return "outro"


def _normalizar_tipo_erro_juiz(tipo: str | None) -> str:
    chave = (tipo or "").strip().lower()
    if chave in _TIPOS_ERRO_JUIZ_CANONICOS:
        return chave
    return "outro"


def obter_slos_configurados() -> dict[str, Any]:
    """Lê limiares de SLO configuráveis por variáveis de ambiente (sem redeploy)."""
    return {
        "max_taxa_erro_5xx": _ler_float_env("SLO_MAX_TAXA_ERRO_5XX", 0.05, minimo=0.0),
        "max_latencia_p95_geracao_ms": _ler_float_env(
            "SLO_MAX_LATENCIA_P95_GERACAO_MS", 60000.0, minimo=1.0
        ),
        "max_taxa_fallback_multiagente": _ler_float_env(
            "SLO_MAX_TAXA_FALLBACK_MULTIAGENTE", 0.30, minimo=0.0
        ),
        "max_taxa_fallback_lexico": _ler_float_env(
            "SLO_MAX_TAXA_FALLBACK_LEXICO", 0.30, minimo=0.0
        ),
        "max_taxa_zero_sugestoes": _ler_float_env(
            "SLO_MAX_TAXA_ZERO_SUGESTOES", 0.40, minimo=0.0
        ),
        "max_taxa_erro_juiz": _ler_float_env("SLO_MAX_TAXA_ERRO_JUIZ", 0.20, minimo=0.0),
        "max_custo_diario_usd": _ler_float_env("SLO_MAX_CUSTO_DIARIO_USD", 5.0, minimo=0.0),
        "min_amostras_taxa": _ler_int_env("SLO_MIN_AMOSTRAS_TAXA", 5, minimo=1),
    }


class ColetorMetricasOperacionais:
    """Agregador thread-safe de SLIs/SLOs operacionais em memória (zero PII)."""

    def __init__(self, *, relogio_monotonico=time.monotonic) -> None:
        self._lock = threading.Lock()
        self._relogio = relogio_monotonico
        self._iniciado_em = self._relogio()
        self.resetar()

    def resetar(self) -> None:
        with self._lock:
            self._iniciado_em = self._relogio()

            # HTTP
            self._http_total = 0
            self._http_2xx = 0
            self._http_4xx = 0
            self._http_5xx = 0
            self._http_outros = 0
            self._http_latencias_ms: deque[float] = deque(maxlen=_MAX_AMOSTRAS_LATENCIA)

            # Geração de sugestões
            self._geracao_total = 0
            self._geracao_multiagente = 0
            self._geracao_fallback_regras = 0
            self._geracao_regras_direto = 0
            self._geracao_zero_sugestoes = 0
            self._geracao_latencias_ms: deque[float] = deque(maxlen=_MAX_AMOSTRAS_LATENCIA)

            # Busca RAG (vetorial vs léxica)
            self._rag_total = 0
            self._rag_vetorial_ok = 0
            self._rag_fallback_lexico = 0
            self._rag_lexica_direta = 0

            # Validação (Agente 3)
            self._agente3_avaliados = 0
            self._agente3_vetos = 0
            self._agente3_reprovacoes_texto = 0
            self._agente3_vetos_por_motivo: dict[str, int] = {
                m: 0 for m in sorted(_MOTIVOS_VETO_CANONICOS)
            }

            # Juiz LLM (Passagem 1 e Passagem 2 — Issue #191)
            self._juiz_avaliacoes_total = 0
            self._juiz_sucessos_total = 0
            self._juiz_erros_total = 0
            self._juiz_erros_por_tipo: dict[str, int] = {
                t: 0 for t in sorted(_TIPOS_ERRO_JUIZ_CANONICOS)
            }

            # Custo USD (acumulado + janela móvel 24 h)
            self._custo_total_usd = 0.0
            self._custo_eventos_24h: deque[tuple[float, float]] = deque(
                maxlen=_MAX_EVENTOS_CUSTO_24H
            )

    def _podar_custo_24h_unlocked(self, agora: float) -> float:
        corte = agora - _JANELA_CUSTO_S
        while self._custo_eventos_24h and self._custo_eventos_24h[0][0] < corte:
            self._custo_eventos_24h.popleft()
        return sum(valor for _, valor in self._custo_eventos_24h)

    def _adicionar_custo_unlocked(self, custo_usd: float) -> None:
        valor = float(custo_usd or 0.0)
        if not math.isfinite(valor) or valor <= 0.0:
            return
        agora = self._relogio()
        self._custo_total_usd += valor
        self._custo_eventos_24h.append((agora, valor))
        self._podar_custo_24h_unlocked(agora)

    def registrar_requisicao_http(self, status_code: int, duracao_ms: float) -> None:
        """Registra status HTTP agregado e duração em ms (sem guardar path ou dados pessoais)."""
        codigo = int(status_code)
        ms = float(duracao_ms)
        if not math.isfinite(ms) or ms < 0.0:
            ms = 0.0
        with self._lock:
            self._http_total += 1
            if 200 <= codigo < 300:
                self._http_2xx += 1
            elif 400 <= codigo < 500:
                self._http_4xx += 1
            elif 500 <= codigo < 600:
                self._http_5xx += 1
            else:
                self._http_outros += 1
            self._http_latencias_ms.append(ms)

    def registrar_geracao_sugestoes(
        self,
        *,
        duracao_ms: float,
        tentou_multiagente: bool,
        houve_fallback: bool,
        qtd_sugestoes: int,
        custo_usd: float = 0.0,
    ) -> None:
        """Registra uma execução da geração de sugestões em grupo."""
        ms = float(duracao_ms)
        if not math.isfinite(ms) or ms < 0.0:
            ms = 0.0
        with self._lock:
            self._geracao_total += 1
            if tentou_multiagente:
                if houve_fallback:
                    self._geracao_fallback_regras += 1
                else:
                    self._geracao_multiagente += 1
            else:
                self._geracao_regras_direto += 1
            if int(qtd_sugestoes) == 0:
                self._geracao_zero_sugestoes += 1
            self._geracao_latencias_ms.append(ms)
            self._adicionar_custo_unlocked(custo_usd)

    def registrar_busca_rag(
        self,
        *,
        busca_solicitada: str,
        busca_executada: str,
        custo_usd: float = 0.0,
    ) -> None:
        """Registra busca vetorial bem-sucedida, fallback para léxica ou busca léxica direta."""
        solicitada = (busca_solicitada or "lexica").strip().lower()
        executada = (busca_executada or "lexica").strip().lower()
        with self._lock:
            self._rag_total += 1
            if solicitada == "vetorial":
                if executada == "vetorial":
                    self._rag_vetorial_ok += 1
                else:
                    self._rag_fallback_lexico += 1
            else:
                self._rag_lexica_direta += 1
            self._adicionar_custo_unlocked(custo_usd)

    def registrar_validacao_agente3(
        self,
        *,
        candidatos_avaliados: int,
        vetos_por_motivo: Mapping[str, int] | None = None,
        derrubados_juiz: int = 0,
    ) -> None:
        """Registra contagem agregada de avaliações e vetos do Agente 3 (sem dados de sala)."""
        avaliados = max(0, int(candidatos_avaliados))
        juiz_qtd = max(0, int(derrubados_juiz))
        with self._lock:
            self._agente3_avaliados += avaliados
            total_vetos = 0
            for motivo, qtd in (vetos_por_motivo or {}).items():
                n = max(0, int(qtd))
                if n > 0:
                    chave = _normalizar_motivo_veto(str(motivo))
                    self._agente3_vetos_por_motivo[chave] += n
                    total_vetos += n
            if juiz_qtd > 0:
                self._agente3_vetos_por_motivo["juiz_parecer"] += juiz_qtd
                total_vetos += juiz_qtd
            self._agente3_vetos += total_vetos

    def registrar_reprovacao_texto(self, quantidade: int) -> None:
        """Registra quantidade de cartões reprovados na validação de textos (RNF-02/RNF-03).

        Mantida apenas em ``reprovacoes_texto_total`` (fora de ``vetos_por_motivo``)
        para preservar a invariante ``sum(vetos_por_motivo.values()) == vetos_total``.
        """
        n = max(0, int(quantidade))
        if n == 0:
            return
        with self._lock:
            self._agente3_reprovacoes_texto += n

    def registrar_avaliacao_juiz(
        self,
        *,
        sucesso: bool,
        tipo_erro: str | None = None,
    ) -> None:
        """Registra tentativa de chamada LLM do Juiz (sucesso ou erro categorizado sem PII)."""
        with self._lock:
            self._juiz_avaliacoes_total += 1
            if sucesso:
                self._juiz_sucessos_total += 1
            else:
                chave = _normalizar_tipo_erro_juiz(tipo_erro)
                self._juiz_erros_total += 1
                self._juiz_erros_por_tipo[chave] += 1

    def registrar_custo_llm(self, custo_usd: float) -> None:
        """Registra custo estimado USD avulso de chamada LLM/embedding."""
        with self._lock:
            self._adicionar_custo_unlocked(custo_usd)

    def snapshot(self) -> dict[str, Any]:
        """Retorna fotografia completa e sem PII de SLIs, SLOs e status operacional."""
        slos = obter_slos_configurados()
        min_amostras = int(slos["min_amostras_taxa"])

        with self._lock:
            agora = self._relogio()
            uptime_s = round(max(0.0, agora - self._iniciado_em), 2)
            custo_24h = self._podar_custo_24h_unlocked(agora)

            # HTTP
            http_total = self._http_total
            http_2xx = self._http_2xx
            http_4xx = self._http_4xx
            http_5xx = self._http_5xx
            http_outros = self._http_outros
            http_lat = list(self._http_latencias_ms)

            # Geração
            ger_total = self._geracao_total
            ger_multi = self._geracao_multiagente
            ger_fallback = self._geracao_fallback_regras
            ger_regras_direto = self._geracao_regras_direto
            ger_zero = self._geracao_zero_sugestoes
            ger_lat = list(self._geracao_latencias_ms)

            # RAG
            rag_total = self._rag_total
            rag_vet = self._rag_vetorial_ok
            rag_fb = self._rag_fallback_lexico
            rag_lex = self._rag_lexica_direta

            # Agente 3
            a3_avaliados = self._agente3_avaliados
            a3_vetos = self._agente3_vetos
            a3_reprov_texto = self._agente3_reprovacoes_texto
            a3_motivos = dict(self._agente3_vetos_por_motivo)

            # Juiz LLM
            juiz_avaliacoes = self._juiz_avaliacoes_total
            juiz_sucessos = self._juiz_sucessos_total
            juiz_erros = self._juiz_erros_total
            juiz_erros_por_tipo = dict(self._juiz_erros_por_tipo)

            # Custo
            custo_total = self._custo_total_usd

        taxa_5xx = round(http_5xx / http_total, 4) if http_total > 0 else 0.0
        http_p50 = _percentil(http_lat, 50)
        http_p95 = _percentil(http_lat, 95)

        tentativas_multi = ger_multi + ger_fallback
        taxa_fb_multi = (
            round(ger_fallback / tentativas_multi, 4) if tentativas_multi > 0 else 0.0
        )
        taxa_zero = round(ger_zero / ger_total, 4) if ger_total > 0 else 0.0
        ger_p50 = _percentil(ger_lat, 50)
        ger_p95 = _percentil(ger_lat, 95)

        tentativas_vet = rag_vet + rag_fb
        taxa_fb_lex = round(rag_fb / tentativas_vet, 4) if tentativas_vet > 0 else 0.0

        taxa_vetos_a3 = round(a3_vetos / a3_avaliados, 4) if a3_avaliados > 0 else 0.0
        taxa_erro_juiz = round(juiz_erros / juiz_avaliacoes, 4) if juiz_avaliacoes > 0 else 0.0

        custo_total_r = round(custo_total, 6)
        custo_24h_r = round(custo_24h, 6)
        custo_medio_ger = round(custo_total / ger_total, 6) if ger_total > 0 else 0.0

        # Avaliação automática de SLOs
        alertas: list[dict[str, Any]] = []

        if http_total >= min_amostras and taxa_5xx > float(slos["max_taxa_erro_5xx"]):
            alertas.append(
                {
                    "codigo": "slo_erro_5xx",
                    "severidade": "critica",
                    "metrica": "taxa_erro_5xx",
                    "valor_atual": taxa_5xx,
                    "limiar": slos["max_taxa_erro_5xx"],
                    "mensagem": (
                        f"Taxa de erros HTTP 5xx em {taxa_5xx * 100:.1f}% "
                        f"(limite {slos['max_taxa_erro_5xx'] * 100:.1f}%)."
                    ),
                }
            )

        if ger_lat and ger_p95 > float(slos["max_latencia_p95_geracao_ms"]):
            alertas.append(
                {
                    "codigo": "slo_latencia_p95_geracao",
                    "severidade": "alta",
                    "metrica": "geracao_latencia_p95_ms",
                    "valor_atual": ger_p95,
                    "limiar": slos["max_latencia_p95_geracao_ms"],
                    "mensagem": (
                        f"Latência p95 da geração de sugestões em {ger_p95:.1f} ms "
                        f"(SLA RNF-14: <= {slos['max_latencia_p95_geracao_ms']:.1f} ms)."
                    ),
                }
            )

        if tentativas_multi >= min_amostras and taxa_fb_multi > float(
            slos["max_taxa_fallback_multiagente"]
        ):
            alertas.append(
                {
                    "codigo": "slo_fallback_multiagente",
                    "severidade": "alta",
                    "metrica": "taxa_fallback_multiagente",
                    "valor_atual": taxa_fb_multi,
                    "limiar": slos["max_taxa_fallback_multiagente"],
                    "mensagem": (
                        f"Fallback multiagente → regras em {taxa_fb_multi * 100:.1f}% "
                        f"(limite {slos['max_taxa_fallback_multiagente'] * 100:.1f}%)."
                    ),
                }
            )

        if tentativas_vet >= min_amostras and taxa_fb_lex > float(
            slos["max_taxa_fallback_lexico"]
        ):
            alertas.append(
                {
                    "codigo": "slo_fallback_lexico",
                    "severidade": "alta",
                    "metrica": "taxa_fallback_lexico",
                    "valor_atual": taxa_fb_lex,
                    "limiar": slos["max_taxa_fallback_lexico"],
                    "mensagem": (
                        f"Fallback busca vetorial → léxica em {taxa_fb_lex * 100:.1f}% "
                        f"(limite {slos['max_taxa_fallback_lexico'] * 100:.1f}%)."
                    ),
                }
            )

        if ger_total >= min_amostras and taxa_zero > float(slos["max_taxa_zero_sugestoes"]):
            alertas.append(
                {
                    "codigo": "slo_zero_sugestoes",
                    "severidade": "media",
                    "metrica": "taxa_zero_sugestoes",
                    "valor_atual": taxa_zero,
                    "limiar": slos["max_taxa_zero_sugestoes"],
                    "mensagem": (
                        f"Taxa de salas com 0 sugestões viáveis em {taxa_zero * 100:.1f}% "
                        f"(limite {slos['max_taxa_zero_sugestoes'] * 100:.1f}%)."
                    ),
                }
            )

        if juiz_avaliacoes >= min_amostras and taxa_erro_juiz > float(slos["max_taxa_erro_juiz"]):
            alertas.append(
                {
                    "codigo": "slo_erro_juiz",
                    "severidade": "alta",
                    "metrica": "taxa_erro_juiz",
                    "valor_atual": taxa_erro_juiz,
                    "limiar": slos["max_taxa_erro_juiz"],
                    "mensagem": (
                        f"Taxa de erro do Juiz LLM em {taxa_erro_juiz * 100:.1f}% "
                        f"(limite {slos['max_taxa_erro_juiz'] * 100:.1f}%)."
                    ),
                }
            )

        if custo_24h_r > float(slos["max_custo_diario_usd"]):
            alertas.append(
                {
                    "codigo": "slo_custo_diario_usd",
                    "severidade": "alta",
                    "metrica": "custo_diario_usd",
                    "valor_atual": custo_24h_r,
                    "limiar": slos["max_custo_diario_usd"],
                    "mensagem": (
                        f"Custo estimado de LLM em 24 h atingiu US$ {custo_24h_r:.4f} "
                        f"(teto US$ {slos['max_custo_diario_usd']:.2f})."
                    ),
                }
            )

        status = "alerta" if alertas else "ok"

        slis = {
            "taxa_erro_5xx": taxa_5xx,
            "http_latencia_p50_ms": http_p50,
            "http_latencia_p95_ms": http_p95,
            "geracao_latencia_p50_ms": ger_p50,
            "geracao_latencia_p95_ms": ger_p95,
            "taxa_fallback_multiagente": taxa_fb_multi,
            "taxa_fallback_lexico": taxa_fb_lex,
            "taxa_zero_sugestoes": taxa_zero,
            "taxa_vetos_agente3": taxa_vetos_a3,
            "vetos_agente3_total": a3_vetos,
            "taxa_erro_juiz": taxa_erro_juiz,
            "erros_juiz_total": juiz_erros,
            "custo_total_usd": custo_total_r,
            "custo_diario_usd": custo_24h_r,
        }

        return {
            "status": status,
            "atualizado_em": datetime.now(timezone.utc).isoformat(),
            "uptime_s": uptime_s,
            "slis": slis,
            "slos": slos,
            "alertas": alertas,
            "http": {
                "total_requisicoes": http_total,
                "status_2xx": http_2xx,
                "status_4xx": http_4xx,
                "status_5xx": http_5xx,
                "status_outros": http_outros,
                "taxa_erro_5xx": taxa_5xx,
                "latencia_p50_ms": http_p50,
                "latencia_p95_ms": http_p95,
                "amostras_latencia": len(http_lat),
            },
            "geracao_sugestoes": {
                "total_execucoes": ger_total,
                "multiagente": ger_multi,
                "fallback_regras": ger_fallback,
                "motor_regras_direto": ger_regras_direto,
                "tentativas_multiagente": tentativas_multi,
                "taxa_fallback_multiagente": taxa_fb_multi,
                "zero_sugestoes": ger_zero,
                "taxa_zero_sugestoes": taxa_zero,
                "latencia_p50_ms": ger_p50,
                "latencia_p95_ms": ger_p95,
                "amostras_latencia": len(ger_lat),
            },
            "rag": {
                "total_buscas": rag_total,
                "vetorial_ok": rag_vet,
                "fallback_lexico": rag_fb,
                "lexica_direta": rag_lex,
                "tentativas_vetorial": tentativas_vet,
                "taxa_fallback_lexico": taxa_fb_lex,
            },
            "validacao_agente3": {
                "avaliacoes_total": a3_avaliados,
                "vetos_total": a3_vetos,
                "taxa_vetos_agente3": taxa_vetos_a3,
                "reprovacoes_texto_total": a3_reprov_texto,
                "vetos_por_motivo": a3_motivos,
            },
            "juiz": {
                "avaliacoes_total": juiz_avaliacoes,
                "sucessos_total": juiz_sucessos,
                "erros_total": juiz_erros,
                "taxa_erro_juiz": taxa_erro_juiz,
                "erros_por_tipo": juiz_erros_por_tipo,
            },
            "custo_llm": {
                "custo_total_usd": custo_total_r,
                "custo_diario_usd": custo_24h_r,
                "custo_medio_geracao_usd": custo_medio_ger,
            },
        }


metricas_operacionais = ColetorMetricasOperacionais()
