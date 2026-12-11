"""Coletor thread-safe de métricas operacionais agregadas (SLIs/SLOs) sem PII — Issues #159, #191 e #193.

Mantém em memória (com janelas limitadas para uso constante de RAM) e persiste opcionalmente
em PostgreSQL/Supabase (ou SQLite local) os indicadores operacionais da API e do pipeline
multiagente/RAG, expostos em ``GET /metrics``:

- Requisições HTTP por faixa de status (``2xx``, ``4xx``, ``5xx``) e latência ``p50``/``p95``;
- Geração de sugestões (``p50``/``p95`` agregados, latência ``p50``/``p95`` por motor em
  ``geracao_sugestoes.latencia_por_motor`` — ``multiagente_langgraph`` vs ``regras``
  (fallback após tentativa do grafo) vs ``regras_direto`` —, taxa de 0 sugestões viáveis);
- Busca RAG (``vetorial`` vs fallback ``lexica``);
- Validação do Agente 3 (total de candidatos avaliados, vetos por motivo canônico e
  reprovações de texto);
- Confiabilidade do Juiz LLM (avaliações, sucessos, erros por categoria canônica e taxa de erro — Issue #191;
  avaliações puladas sem tentativa por motivo canônico em contador separado, sem inflar a taxa — Issue #225);
- Custo estimado USD de chamadas LLM/embeddings (acumulado e janela móvel de 24 h em relógio UTC);
- Janela explícita (``janela_desde``, ``janela_duracao_s``, ``uptime_s``), modo de persistência,
  ``amostras_por_sli`` e ``slos_status`` (amostras atuais e pendentes por SLO — Issue #193);
- Avaliação automática contra SLOs configuráveis via variáveis de ambiente, retornando
  ``status: "ok" | "alerta"`` e a lista estruturada de violações.

Restrição de privacidade (RNF-02 / LGPD): este módulo **nunca** armazena códigos de sala,
nomes, tokens, IPs, URLs com parâmetros ou textos enviados por usuários — apenas contadores
numéricos, tempos de resposta e categorias fechadas.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import logging
import math
import os
import threading
import time
from typing import Any, Iterable, Mapping

logger = logging.getLogger(__name__)

_MAX_AMOSTRAS_LATENCIA = 2000
_MAX_AMOSTRAS_LATENCIA_PERSISTIDAS = 250
_MAX_EVENTOS_CUSTO_24H = 10_000
_MAX_EVENTOS_CUSTO_PERSISTIDOS = 1000
_JANELA_CUSTO_S = 86_400.0  # 24 horas
_CHAVE_ESTADO_PADRAO = "global"
_INTERVALO_FLUSH_HTTP_PADRAO_S = 15.0
_COOLDOWN_RECONEXAO_DB_S = 60.0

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

_MOTIVOS_PULO_JUIZ_CANONICOS = frozenset(
    {
        "sem_cartoes",
        "deadline",
        "llm_indisponivel",
        "outro",
    }
)
"""Por que o Juiz nem tentou a chamada LLM (issue #225): contador separado das tentativas,
para o SLO não ficar mudo quando só há pulos. `sem_cartoes` cobre a entrada vazia
(cartões na Passagem 2, candidatos na Passagem 1); `deadline`, o <5 s restantes do SLA
no grafo; `llm_indisponivel`, cliente ausente/offline/sem chave."""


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


def _normalizar_motivo_pulo_juiz(motivo: str | None) -> str:
    chave = (motivo or "").strip().lower()
    if chave in _MOTIVOS_PULO_JUIZ_CANONICOS:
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


CAUSAS_FALLBACK = ("erro_grafo", "sem_lugar_viavel", "outra")
"""Por que o multiagente caiu no motor de regras (issue #189): o grafo falhou (exceção) ou rodou e nenhum cartão
sobrou. Separar as duas é o que diz se o fallback é robustez (erro) ou falta de lugar (regra/base)."""

MOTORES_LATENCIA_GERACAO = ("multiagente_langgraph", "regras", "regras_direto")
"""Chaves de ``geracao_sugestoes.latencia_por_motor``, derivadas no mesmo ponto que os contadores
existentes de ``registrar_geracao_sugestoes`` (sem parâmetro novo): ``multiagente_langgraph`` é a
tentativa do grafo sem fallback; ``regras`` é o fallback após a tentativa (motor final
``regras``, como em ``Sala.motor`` — a duração inclui a tentativa do grafo); ``regras_direto`` é
o motor determinístico sem tentativa do grafo. Separar os três impede que a mediana agregada
misture o caminho barato (só regras) com o grafo e o grafo+fallback."""

MINIMO_CARTOES_META = 3
"""A meta da issue #189: % de gerações com pelo menos 3 cartões."""


def _deve_auto_persistir() -> bool:
    """Decide se o coletor global deve persistir em SQL/Supabase conforme variáveis de ambiente."""
    flag = (os.environ.get("METRICAS_PERSISTIR") or "").strip().lower()
    if flag in {"0", "false", "nao", "não", "no", "off"}:
        return False
    if flag in {"1", "true", "sim", "yes", "on"}:
        return True
    repo = (os.environ.get("ROLES_REPOSITORIO") or "memoria").strip().lower()
    tem_database_url = bool((os.environ.get("DATABASE_URL") or "").strip())
    return repo == "supabase" and tem_database_url


def _epoch_para_iso_utc(epoch_s: float) -> str:
    return datetime.fromtimestamp(float(epoch_s), tz=timezone.utc).isoformat()


def _iso_utc_para_epoch(valor: str | None) -> float | None:
    if not valor:
        return None
    texto = str(valor).strip()
    if texto.endswith("Z"):
        texto = texto[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


class ColetorMetricasOperacionais:
    """Agregador thread-safe de SLIs/SLOs operacionais com persistência opcional sem PII."""

    def __init__(
        self,
        *,
        relogio_monotonico=None,
        relogio_wall=None,
        persistencia: Any = None,
        auto_persistir: bool = False,
        chave_estado: str = _CHAVE_ESTADO_PADRAO,
    ) -> None:
        self._lock = threading.Lock()
        self._persist_lock = threading.Lock()
        self._relogio = relogio_monotonico or time.monotonic
        self._mono_customizado = relogio_monotonico is not None
        self._relogio_wall_fn = relogio_wall
        self._mono_base = self._relogio()
        self._wall_base = float(relogio_wall()) if relogio_wall is not None else time.time()

        self._persistencia: Any = persistencia
        self._auto_persistir = bool(auto_persistir)
        self._chave_estado = (chave_estado or _CHAVE_ESTADO_PADRAO).strip()[:64] or _CHAVE_ESTADO_PADRAO
        self._hidratado = False
        self._sujo = False
        self._ultimo_flush_mono = 0.0
        self._proxima_tentativa_db_mono = 0.0
        self._proxima_tentativa_hidratacao_mono = 0.0

        self.resetar()

    def _agora_wall_unlocked(self) -> float:
        if self._relogio_wall_fn is not None:
            return float(self._relogio_wall_fn())
        if self._mono_customizado:
            return self._wall_base + (self._relogio() - self._mono_base)
        return time.time()

    def configurar_persistencia(self, persistencia: Any, *, hidratar: bool = True) -> None:
        """Conecta (ou desconecta, com None) um repositório SQL de métricas operacionais."""
        with self._lock:
            self._persistencia = persistencia
            self._hidratado = False
            self._proxima_tentativa_db_mono = 0.0
            self._proxima_tentativa_hidratacao_mono = 0.0
        if hidratar and persistencia is not None:
            self._garantir_hidratado()

    def _obter_persistencia(self) -> Any:
        if self._persistencia is not None:
            return self._persistencia
        if not self._auto_persistir or not _deve_auto_persistir():
            return None
        agora = self._relogio()
        if agora < self._proxima_tentativa_db_mono:
            return None
        with self._persist_lock:
            if self._persistencia is not None:
                return self._persistencia
            if self._relogio() < self._proxima_tentativa_db_mono:
                return None
            try:
                from src.db.guarda_ambiente import verificar_destino_do_banco
                from src.db.supabase_client import RepositorioMetricasSQL

                # METRICAS_PERSISTIR=1 grava mesmo com ROLES_REPOSITORIO=memoria: também passa pela trava (#195).
                # Bloqueado, cai no except abaixo e as métricas seguem só em memória.
                verificar_destino_do_banco()
                self._persistencia = RepositorioMetricasSQL()
                return self._persistencia
            except Exception as exc:
                self._proxima_tentativa_db_mono = self._relogio() + _COOLDOWN_RECONEXAO_DB_S
                logger.warning(
                    "Persistência de /metrics indisponível (%s); operando em memória.",
                    type(exc).__name__,
                )
                return None

    def _garantir_hidratado(self, *, ignorar_cooldown: bool = False) -> bool:
        if self._hidratado:
            return True
        persistencia = self._obter_persistencia()
        if persistencia is None:
            return False
        if not ignorar_cooldown and self._relogio() < self._proxima_tentativa_hidratacao_mono:
            return False
        with self._persist_lock:
            if self._hidratado:
                return True
            if not ignorar_cooldown and self._relogio() < self._proxima_tentativa_hidratacao_mono:
                return False
            try:
                registro = persistencia.carregar(self._chave_estado)
            except Exception as exc:
                self._proxima_tentativa_hidratacao_mono = self._relogio() + _COOLDOWN_RECONEXAO_DB_S
                logger.warning(
                    "Falha ao hidratar /metrics do banco (%s); adiando flush até nova tentativa de leitura.",
                    type(exc).__name__,
                )
                return False

            with self._lock:
                if not self._hidratado:
                    if isinstance(registro, dict):
                        self._aplicar_estado_persistido_unlocked(
                            registro.get("janela_desde"),
                            registro.get("estado") or {},
                        )
                    self._hidratado = True
                    self._proxima_tentativa_hidratacao_mono = 0.0
            return True

    def _aplicar_estado_persistido_unlocked(
        self, janela_desde_iso: str | None, estado: Mapping[str, Any]
    ) -> None:
        if not isinstance(estado, Mapping):
            return
        epoch_salvo = _iso_utc_para_epoch(janela_desde_iso)
        if epoch_salvo is not None:
            self._janela_desde_epoch = min(self._janela_desde_epoch, epoch_salvo)

        def _int_nao_neg(chave: str) -> int:
            try:
                return max(0, int(estado.get(chave) or 0))
            except (TypeError, ValueError):
                return 0

        # Soma ao que eventualmente já ocorreu no processo antes da hidratação
        self._http_total += _int_nao_neg("http_total")
        self._http_2xx += _int_nao_neg("http_2xx")
        self._http_4xx += _int_nao_neg("http_4xx")
        self._http_5xx += _int_nao_neg("http_5xx")
        self._http_outros += _int_nao_neg("http_outros")

        lat_http_antigas = [
            float(v)
            for v in (estado.get("http_latencias_ms") or [])
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) and float(v) >= 0.0
        ]
        if lat_http_antigas:
            atuais = list(self._http_latencias_ms)
            self._http_latencias_ms = deque(
                (lat_http_antigas + atuais)[-_MAX_AMOSTRAS_LATENCIA:],
                maxlen=_MAX_AMOSTRAS_LATENCIA,
            )

        self._geracao_total += _int_nao_neg("geracao_total")
        self._geracao_multiagente += _int_nao_neg("geracao_multiagente")
        self._geracao_fallback_regras += _int_nao_neg("geracao_fallback_regras")
        self._geracao_regras_direto += _int_nao_neg("geracao_regras_direto")
        self._geracao_zero_sugestoes += _int_nao_neg("geracao_zero_sugestoes")
        self._geracao_3_ou_mais += _int_nao_neg("geracao_3_ou_mais")
        self._geracao_fallback_sem_cartoes += _int_nao_neg("geracao_fallback_sem_cartoes")
        causas_salvas = estado.get("geracao_fallback_por_causa")
        if isinstance(causas_salvas, Mapping):
            for causa in CAUSAS_FALLBACK:
                try:
                    n = max(0, int(causas_salvas.get(causa) or 0))
                except (TypeError, ValueError):
                    n = 0
                self._geracao_fallback_por_causa[causa] += n
        # #215: janela legada persistida antes da causa (fallback_regras > soma das
        # causas) fecha atribuindo o déficit a "outra" — a soma volta a fechar com
        # o total sem inventar erro_grafo/sem_lugar_viavel retroativo.
        deficit_causas = self._geracao_fallback_regras - sum(self._geracao_fallback_por_causa.values())
        if deficit_causas > 0:
            self._geracao_fallback_por_causa["outra"] += deficit_causas

        lat_ger_antigas = [
            float(v)
            for v in (estado.get("geracao_latencias_ms") or [])
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) and float(v) >= 0.0
        ]
        if lat_ger_antigas:
            atuais_g = list(self._geracao_latencias_ms)
            self._geracao_latencias_ms = deque(
                (lat_ger_antigas + atuais_g)[-_MAX_AMOSTRAS_LATENCIA:],
                maxlen=_MAX_AMOSTRAS_LATENCIA,
            )

        self._rag_total += _int_nao_neg("rag_total")
        self._rag_vetorial_ok += _int_nao_neg("rag_vetorial_ok")
        self._rag_fallback_lexico += _int_nao_neg("rag_fallback_lexico")
        self._rag_lexica_direta += _int_nao_neg("rag_lexica_direta")

        self._agente3_avaliados += _int_nao_neg("agente3_avaliados")
        self._agente3_vetos += _int_nao_neg("agente3_vetos")
        self._agente3_reprovacoes_texto += _int_nao_neg("agente3_reprovacoes_texto")
        motivos_salvos = estado.get("agente3_vetos_por_motivo")
        if isinstance(motivos_salvos, Mapping):
            for motivo, qtd in motivos_salvos.items():
                try:
                    n = max(0, int(qtd or 0))
                except (TypeError, ValueError):
                    n = 0
                if n > 0:
                    self._agente3_vetos_por_motivo[_normalizar_motivo_veto(str(motivo))] += n

        self._juiz_avaliacoes_total += _int_nao_neg("juiz_avaliacoes_total")
        self._juiz_sucessos_total += _int_nao_neg("juiz_sucessos_total")
        self._juiz_erros_total += _int_nao_neg("juiz_erros_total")
        erros_juiz_salvos = estado.get("juiz_erros_por_tipo")
        if isinstance(erros_juiz_salvos, Mapping):
            for tipo, qtd in erros_juiz_salvos.items():
                try:
                    n = max(0, int(qtd or 0))
                except (TypeError, ValueError):
                    n = 0
                if n > 0:
                    self._juiz_erros_por_tipo[_normalizar_tipo_erro_juiz(str(tipo))] += n

        self._juiz_pulados_total += _int_nao_neg("juiz_pulados_total")
        pulos_juiz_salvos = estado.get("juiz_pulados_por_motivo")
        if isinstance(pulos_juiz_salvos, Mapping):
            for motivo, qtd in pulos_juiz_salvos.items():
                try:
                    n = max(0, int(qtd or 0))
                except (TypeError, ValueError):
                    n = 0
                if n > 0:
                    self._juiz_pulados_por_motivo[_normalizar_motivo_pulo_juiz(str(motivo))] += n

        try:
            custo_salvo = float(estado.get("custo_total_usd") or 0.0)
        except (TypeError, ValueError):
            custo_salvo = 0.0
        if math.isfinite(custo_salvo) and custo_salvo > 0.0:
            self._custo_total_usd += custo_salvo

        eventos_salvos: list[tuple[float, float]] = []
        for par in estado.get("custo_eventos_24h") or []:
            if isinstance(par, (list, tuple)) and len(par) == 2:
                try:
                    ts, val = float(par[0]), float(par[1])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(ts) and math.isfinite(val) and val > 0.0:
                    eventos_salvos.append((ts, val))
        if eventos_salvos:
            combinados = sorted(eventos_salvos + list(self._custo_eventos_24h), key=lambda x: x[0])
            self._custo_eventos_24h = deque(
                combinados[-_MAX_EVENTOS_CUSTO_24H:],
                maxlen=_MAX_EVENTOS_CUSTO_24H,
            )
            self._podar_custo_24h_unlocked(self._agora_wall_unlocked())

    def _exportar_estado_unlocked(self) -> tuple[str, dict[str, Any]]:
        agora_wall = self._agora_wall_unlocked()
        self._podar_custo_24h_unlocked(agora_wall)
        janela_iso = _epoch_para_iso_utc(self._janela_desde_epoch)
        estado = {
            "http_total": self._http_total,
            "http_2xx": self._http_2xx,
            "http_4xx": self._http_4xx,
            "http_5xx": self._http_5xx,
            "http_outros": self._http_outros,
            "http_latencias_ms": list(self._http_latencias_ms)[-_MAX_AMOSTRAS_LATENCIA_PERSISTIDAS:],
            "geracao_total": self._geracao_total,
            "geracao_multiagente": self._geracao_multiagente,
            "geracao_fallback_regras": self._geracao_fallback_regras,
            "geracao_regras_direto": self._geracao_regras_direto,
            "geracao_zero_sugestoes": self._geracao_zero_sugestoes,
            "geracao_3_ou_mais": self._geracao_3_ou_mais,
            "geracao_fallback_sem_cartoes": self._geracao_fallback_sem_cartoes,
            "geracao_fallback_por_causa": dict(self._geracao_fallback_por_causa),
            "geracao_latencias_ms": list(self._geracao_latencias_ms)[-_MAX_AMOSTRAS_LATENCIA_PERSISTIDAS:],
            "rag_total": self._rag_total,
            "rag_vetorial_ok": self._rag_vetorial_ok,
            "rag_fallback_lexico": self._rag_fallback_lexico,
            "rag_lexica_direta": self._rag_lexica_direta,
            "agente3_avaliados": self._agente3_avaliados,
            "agente3_vetos": self._agente3_vetos,
            "agente3_reprovacoes_texto": self._agente3_reprovacoes_texto,
            "agente3_vetos_por_motivo": dict(self._agente3_vetos_por_motivo),
            "juiz_avaliacoes_total": self._juiz_avaliacoes_total,
            "juiz_sucessos_total": self._juiz_sucessos_total,
            "juiz_erros_total": self._juiz_erros_total,
            "juiz_erros_por_tipo": dict(self._juiz_erros_por_tipo),
            "juiz_pulados_total": self._juiz_pulados_total,
            "juiz_pulados_por_motivo": dict(self._juiz_pulados_por_motivo),
            "custo_total_usd": round(self._custo_total_usd, 8),
            "custo_eventos_24h": [
                [round(ts, 3), round(val, 8)]
                for ts, val in list(self._custo_eventos_24h)[-_MAX_EVENTOS_CUSTO_PERSISTIDOS:]
            ],
        }
        return janela_iso, estado

    def persistir(self, *, forcar: bool = True) -> bool:
        """Persiste o estado agregado atual no repositório SQL, quando habilitado (best-effort)."""
        persistencia = self._obter_persistencia()
        if persistencia is None:
            return False
        intervalo = _ler_float_env(
            "METRICAS_FLUSH_INTERVALO_S", _INTERVALO_FLUSH_HTTP_PADRAO_S, minimo=0.0
        )
        with self._lock:
            if not self._sujo:
                return False
            agora_mono = self._relogio()
            if not forcar and (agora_mono - self._ultimo_flush_mono) < intervalo:
                return False

        # Nunca sobrescreve histórico persistido antes de hidratar com sucesso
        if not self._hidratado and not self._garantir_hidratado(ignorar_cooldown=forcar):
            return False

        with self._lock:
            if not self._sujo:
                return False
            agora_mono = self._relogio()
            if not forcar and (agora_mono - self._ultimo_flush_mono) < intervalo:
                return False
            janela_iso, estado = self._exportar_estado_unlocked()
            self._sujo = False
            self._ultimo_flush_mono = agora_mono

        with self._persist_lock:
            try:
                persistencia.salvar(self._chave_estado, janela_iso, estado)
                return True
            except Exception as exc:
                with self._lock:
                    self._sujo = True
                logger.warning(
                    "Falha ao persistir /metrics no banco (%s); mantendo em memória.",
                    type(exc).__name__,
                )
                return False

    def resetar(self, *, limpar_persistencia: bool = False) -> None:
        with self._lock:
            self._iniciado_em = self._relogio()
            self._mono_base = self._iniciado_em
            if self._relogio_wall_fn is not None:
                self._wall_base = float(self._relogio_wall_fn())
            else:
                self._wall_base = time.time()
            self._janela_desde_epoch = self._agora_wall_unlocked()
            self._hidratado = False
            self._sujo = False
            self._ultimo_flush_mono = 0.0
            self._proxima_tentativa_hidratacao_mono = 0.0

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
            self._geracao_3_ou_mais = 0
            self._geracao_fallback_sem_cartoes = 0
            self._geracao_fallback_por_causa = {c: 0 for c in CAUSAS_FALLBACK}
            self._geracao_latencias_ms: deque[float] = deque(maxlen=_MAX_AMOSTRAS_LATENCIA)
            # Latência por motor (aditivo): mesmo teto do agregado, só em memória — não é
            # exportada/hidratada no estado persistido, então zera a cada restart até novas
            # gerações (o agregado, esse sim, persiste como antes).
            self._geracao_latencias_por_motor: dict[str, deque[float]] = {
                motor: deque(maxlen=_MAX_AMOSTRAS_LATENCIA) for motor in MOTORES_LATENCIA_GERACAO
            }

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

            # Juiz LLM (Passagem 1 e Passagem 2 — Issue #191; pulos sem tentativa — Issue #225)
            self._juiz_avaliacoes_total = 0
            self._juiz_sucessos_total = 0
            self._juiz_erros_total = 0
            self._juiz_erros_por_tipo: dict[str, int] = {
                t: 0 for t in sorted(_TIPOS_ERRO_JUIZ_CANONICOS)
            }
            self._juiz_pulados_total = 0
            self._juiz_pulados_por_motivo: dict[str, int] = {
                m: 0 for m in sorted(_MOTIVOS_PULO_JUIZ_CANONICOS)
            }

            # Custo USD (acumulado + janela móvel 24 h em relógio UTC)
            self._custo_total_usd = 0.0
            self._custo_eventos_24h: deque[tuple[float, float]] = deque(
                maxlen=_MAX_EVENTOS_CUSTO_24H
            )

        if limpar_persistencia and self._persistencia is not None:
            try:
                self._persistencia.apagar(self._chave_estado)
            except Exception:
                pass

    def _podar_custo_24h_unlocked(self, agora_wall: float) -> float:
        corte = agora_wall - _JANELA_CUSTO_S
        while self._custo_eventos_24h and self._custo_eventos_24h[0][0] < corte:
            self._custo_eventos_24h.popleft()
        return sum(valor for _, valor in self._custo_eventos_24h)

    def _adicionar_custo_unlocked(self, custo_usd: float) -> None:
        valor = float(custo_usd or 0.0)
        if not math.isfinite(valor) or valor <= 0.0:
            return
        agora_wall = self._agora_wall_unlocked()
        self._custo_total_usd += valor
        self._custo_eventos_24h.append((agora_wall, valor))
        self._podar_custo_24h_unlocked(agora_wall)

    def registrar_requisicao_http(self, status_code: int, duracao_ms: float) -> None:
        """Registra status HTTP agregado e duração em ms (sem guardar path ou dados pessoais)."""
        self._garantir_hidratado()
        codigo = int(status_code)
        ms = float(duracao_ms)
        if not math.isfinite(ms) or ms < 0.0:
            ms = 0.0
        eh_5xx = 500 <= codigo < 600
        with self._lock:
            self._http_total += 1
            if 200 <= codigo < 300:
                self._http_2xx += 1
            elif 400 <= codigo < 500:
                self._http_4xx += 1
            elif eh_5xx:
                self._http_5xx += 1
            else:
                self._http_outros += 1
            self._http_latencias_ms.append(ms)
            self._sujo = True
        self.persistir(forcar=eh_5xx)

    def registrar_geracao_sugestoes(
        self,
        *,
        duracao_ms: float,
        tentou_multiagente: bool,
        houve_fallback: bool,
        qtd_sugestoes: int,
        custo_usd: float = 0.0,
        causa_fallback: str | None = None,
    ) -> None:
        """Registra uma execução da geração de sugestões em grupo.

        `causa_fallback` (issue #189): por que o multiagente caiu no motor de regras, uma de `CAUSAS_FALLBACK`.
        Valor fora da lista conta como "outra", para nenhum texto livre chegar ao /metrics."""
        self._garantir_hidratado()
        ms = float(duracao_ms)
        if not math.isfinite(ms) or ms < 0.0:
            ms = 0.0
        with self._lock:
            self._geracao_total += 1
            # #215: houve_fallback implica tentativa do multiagente. Sem isto, um
            # chamador que passasse tentou=False + houve_fallback=True contava o
            # fallback como regras_direto e a causa se perdia (produção: 25 x 0/0/0).
            if bool(tentou_multiagente) or bool(houve_fallback):
                if houve_fallback:
                    self._geracao_fallback_regras += 1
                    causa = causa_fallback if causa_fallback in CAUSAS_FALLBACK else "outra"
                    self._geracao_fallback_por_causa[causa] += 1
                    self._geracao_latencias_por_motor["regras"].append(ms)
                    if int(qtd_sugestoes) == 0:
                        self._geracao_fallback_sem_cartoes += 1
                else:
                    self._geracao_multiagente += 1
                    self._geracao_latencias_por_motor["multiagente_langgraph"].append(ms)
            else:
                self._geracao_regras_direto += 1
                self._geracao_latencias_por_motor["regras_direto"].append(ms)
            if int(qtd_sugestoes) == 0:
                self._geracao_zero_sugestoes += 1
            if int(qtd_sugestoes) >= MINIMO_CARTOES_META:
                self._geracao_3_ou_mais += 1
            self._geracao_latencias_ms.append(ms)
            self._adicionar_custo_unlocked(custo_usd)
            self._sujo = True
        self.persistir(forcar=True)

    def registrar_busca_rag(
        self,
        *,
        busca_solicitada: str,
        busca_executada: str,
        custo_usd: float = 0.0,
    ) -> None:
        """Registra busca vetorial bem-sucedida, fallback para léxica ou busca léxica direta."""
        self._garantir_hidratado()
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
            self._sujo = True
        self.persistir(forcar=False)

    def registrar_validacao_agente3(
        self,
        *,
        candidatos_avaliados: int,
        vetos_por_motivo: Mapping[str, int] | None = None,
        derrubados_juiz: int = 0,
    ) -> None:
        """Registra contagem agregada de avaliações e vetos do Agente 3 (sem dados de sala)."""
        self._garantir_hidratado()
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
            self._sujo = True
        self.persistir(forcar=False)

    def registrar_reprovacao_texto(self, quantidade: int) -> None:
        """Registra quantidade de cartões reprovados na validação de textos (RNF-02/RNF-03).

        Mantida apenas em ``reprovacoes_texto_total`` (fora de ``vetos_por_motivo``)
        para preservar a invariante ``sum(vetos_por_motivo.values()) == vetos_total``.
        """
        n = max(0, int(quantidade))
        if n == 0:
            return
        self._garantir_hidratado()
        with self._lock:
            self._agente3_reprovacoes_texto += n
            self._sujo = True
        self.persistir(forcar=False)

    def registrar_avaliacao_juiz(
        self,
        *,
        sucesso: bool,
        tipo_erro: str | None = None,
    ) -> None:
        """Registra tentativa de chamada LLM do Juiz (sucesso ou erro categorizado sem PII)."""
        self._garantir_hidratado()
        with self._lock:
            self._juiz_avaliacoes_total += 1
            if sucesso:
                self._juiz_sucessos_total += 1
            else:
                chave = _normalizar_tipo_erro_juiz(tipo_erro)
                self._juiz_erros_total += 1
                self._juiz_erros_por_tipo[chave] += 1
            self._sujo = True
        self.persistir(forcar=False)

    def registrar_pulo_juiz(self, motivo: str | None = None) -> None:
        """Registra uma avaliação do Juiz pulada sem tentativa de LLM (Issue #225).

        Contador separado de `registrar_avaliacao_juiz`: pulos não entram em
        `avaliacoes_total` nem na `taxa_erro_juiz` (nem como amostra do seu SLO),
        apenas tornam visível por que o Juiz não foi chamado. `motivo` fora do
        conjunto canônico vira "outro" — nenhum texto livre chega ao /metrics."""
        self._garantir_hidratado()
        chave = _normalizar_motivo_pulo_juiz(motivo)
        with self._lock:
            self._juiz_pulados_total += 1
            self._juiz_pulados_por_motivo[chave] += 1
            self._sujo = True
        self.persistir(forcar=False)

    def registrar_custo_llm(self, custo_usd: float) -> None:
        """Registra custo estimado USD avulso de chamada LLM/embedding."""
        self._garantir_hidratado()
        with self._lock:
            self._adicionar_custo_unlocked(custo_usd)
            self._sujo = True
        self.persistir(forcar=False)

    def snapshot(self) -> dict[str, Any]:
        """Retorna fotografia completa e sem PII de SLIs, SLOs, janela e amostras por SLI."""
        self._garantir_hidratado()
        self.persistir(forcar=True)
        slos = obter_slos_configurados()
        min_amostras = int(slos["min_amostras_taxa"])
        persistencia_ativa = self._obter_persistencia()
        modo_persistencia = getattr(persistencia_ativa, "modo", "memoria") if persistencia_ativa else "memoria"

        with self._lock:
            agora_mono = self._relogio()
            agora_wall = self._agora_wall_unlocked()
            uptime_s = round(max(0.0, agora_mono - self._iniciado_em), 2)
            janela_desde_iso = _epoch_para_iso_utc(self._janela_desde_epoch)
            janela_duracao_s = round(max(0.0, agora_wall - self._janela_desde_epoch), 2)
            custo_24h = self._podar_custo_24h_unlocked(agora_wall)
            qtd_eventos_custo_24h = len(self._custo_eventos_24h)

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
            ger_3 = self._geracao_3_ou_mais
            ger_fb_vazio = self._geracao_fallback_sem_cartoes
            ger_fb_causa = dict(self._geracao_fallback_por_causa)
            ger_lat = list(self._geracao_latencias_ms)
            ger_lat_por_motor = {
                motor: list(self._geracao_latencias_por_motor[motor])
                for motor in MOTORES_LATENCIA_GERACAO
            }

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
            juiz_pulados = self._juiz_pulados_total
            juiz_pulados_por_motivo = dict(self._juiz_pulados_por_motivo)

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
        # Aditivo: agregado acima continua sendo o p50/p95 histórico (e o SLO existente);
        # por motor é só leitura separada dos mesmos registros, sem tocar o agregado.
        latencia_por_motor = {
            motor: {
                "amostras": len(valores),
                "p50_ms": _percentil(valores, 50),
                "p95_ms": _percentil(valores, 95),
            }
            for motor, valores in ger_lat_por_motor.items()
        }
        ger_multi_p95 = latencia_por_motor["multiagente_langgraph"]["p95_ms"]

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
        codigos_alerta = {a["codigo"] for a in alertas}

        def _status_slo(
            codigo: str,
            metrica: str,
            valor_atual: float,
            limiar: float,
            amostras_atuais: int,
            min_necessario: int,
        ) -> dict[str, Any]:
            pendentes = max(0, min_necessario - amostras_atuais)
            return {
                "metrica": metrica,
                "valor_atual": valor_atual,
                "limiar": limiar,
                "amostras_atuais": amostras_atuais,
                "min_amostras": min_necessario,
                "amostras_pendentes": pendentes,
                "avaliado": amostras_atuais >= min_necessario,
                "em_alerta": codigo in codigos_alerta,
            }

        slos_status = {
            "slo_erro_5xx": _status_slo(
                "slo_erro_5xx",
                "taxa_erro_5xx",
                taxa_5xx,
                float(slos["max_taxa_erro_5xx"]),
                http_total,
                min_amostras,
            ),
            "slo_latencia_p95_geracao": _status_slo(
                "slo_latencia_p95_geracao",
                "geracao_latencia_p95_ms",
                ger_p95,
                float(slos["max_latencia_p95_geracao_ms"]),
                len(ger_lat),
                1,
            ),
            "slo_fallback_multiagente": _status_slo(
                "slo_fallback_multiagente",
                "taxa_fallback_multiagente",
                taxa_fb_multi,
                float(slos["max_taxa_fallback_multiagente"]),
                tentativas_multi,
                min_amostras,
            ),
            "slo_fallback_lexico": _status_slo(
                "slo_fallback_lexico",
                "taxa_fallback_lexico",
                taxa_fb_lex,
                float(slos["max_taxa_fallback_lexico"]),
                tentativas_vet,
                min_amostras,
            ),
            "slo_zero_sugestoes": _status_slo(
                "slo_zero_sugestoes",
                "taxa_zero_sugestoes",
                taxa_zero,
                float(slos["max_taxa_zero_sugestoes"]),
                ger_total,
                min_amostras,
            ),
            "slo_erro_juiz": _status_slo(
                "slo_erro_juiz",
                "taxa_erro_juiz",
                taxa_erro_juiz,
                float(slos["max_taxa_erro_juiz"]),
                juiz_avaliacoes,
                min_amostras,
            ),
            "slo_custo_diario_usd": _status_slo(
                "slo_custo_diario_usd",
                "custo_diario_usd",
                custo_24h_r,
                float(slos["max_custo_diario_usd"]),
                qtd_eventos_custo_24h,
                0,
            ),
        }

        # Issue #225: com 0 tentativas o SLO do Juiz ficava só com "0/5 amostras",
        # indistinguível de "nunca chamado". Os pulos explicam o zero sem virarem
        # amostras da taxa (amostras_atuais continua sendo só tentativas).
        st_juiz = slos_status["slo_erro_juiz"]
        st_juiz["pulados_total"] = juiz_pulados
        st_juiz["pulados_por_motivo"] = dict(juiz_pulados_por_motivo)
        if juiz_avaliacoes == 0 and juiz_pulados > 0:
            st_juiz["leitura"] = (
                f"0 tentativas do Juiz LLM e {juiz_pulados} avaliações puladas sem tentativa "
                "(ver pulados_por_motivo): taxa de erro não avaliável até haver tentativas; "
                "pulos não contam como amostras da taxa."
            )
        elif juiz_avaliacoes == 0:
            st_juiz["leitura"] = (
                "0 tentativas do Juiz LLM e nenhum pulo registrado: taxa de erro não avaliável."
            )
        else:
            st_juiz["leitura"] = (
                f"{juiz_avaliacoes} tentativas do Juiz LLM; {juiz_pulados} pulos sem tentativa "
                "não entram na taxa de erro."
            )

        amostras_por_sli = {
            "taxa_erro_5xx": http_total,
            "http_latencia_p50_ms": len(http_lat),
            "http_latencia_p95_ms": len(http_lat),
            "geracao_latencia_p50_ms": len(ger_lat),
            "geracao_latencia_p95_ms": len(ger_lat),
            "geracao_multiagente_latencia_p95_ms": latencia_por_motor["multiagente_langgraph"]["amostras"],
            "taxa_fallback_multiagente": tentativas_multi,
            "taxa_fallback_lexico": tentativas_vet,
            "taxa_zero_sugestoes": ger_total,
            "taxa_vetos_agente3": a3_avaliados,
            "taxa_erro_juiz": juiz_avaliacoes,
            "custo_diario_usd": qtd_eventos_custo_24h,
        }

        slis = {
            "taxa_erro_5xx": taxa_5xx,
            "http_latencia_p50_ms": http_p50,
            "http_latencia_p95_ms": http_p95,
            "geracao_latencia_p50_ms": ger_p50,
            "geracao_latencia_p95_ms": ger_p95,
            "geracao_multiagente_latencia_p95_ms": ger_multi_p95,
            "taxa_fallback_multiagente": taxa_fb_multi,
            "taxa_fallback_lexico": taxa_fb_lex,
            "taxa_zero_sugestoes": taxa_zero,
            "taxa_vetos_agente3": taxa_vetos_a3,
            "vetos_agente3_total": a3_vetos,
            "taxa_erro_juiz": taxa_erro_juiz,
            "erros_juiz_total": juiz_erros,
            "juiz_pulados_total": juiz_pulados,
            "custo_total_usd": custo_total_r,
            "custo_diario_usd": custo_24h_r,
        }

        return {
            "status": status,
            "atualizado_em": _epoch_para_iso_utc(agora_wall),
            "janela_desde": janela_desde_iso,
            "janela_duracao_s": janela_duracao_s,
            "uptime_s": uptime_s,
            "persistencia": {
                "modo": modo_persistencia,
                "persistente": modo_persistencia != "memoria",
                "sobrevive_reinicio": modo_persistencia != "memoria",
            },
            "slis": slis,
            "amostras_por_sli": amostras_por_sli,
            "slos": slos,
            "slos_status": slos_status,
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
                "com_3_ou_mais_cartoes": ger_3,
                "taxa_3_ou_mais_cartoes": round(ger_3 / ger_total, 4) if ger_total > 0 else 0.0,
                "fallback_por_causa": ger_fb_causa,
                "fallback_sem_cartoes": ger_fb_vazio,
                "latencia_p50_ms": ger_p50,
                "latencia_p95_ms": ger_p95,
                "amostras_latencia": len(ger_lat),
                "latencia_por_motor": latencia_por_motor,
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
                "leitura_deslocamento": (
                    "Série histórica pré-ADR 0030: deslocamento não veta mais desde o deploy "
                    "sem teto de deslocamento; o valor acumulado não soma mais desde o ADR 0030 "
                    "e está congelado como histórico pré-corte — não representa veto atual."
                ),
            },
            "juiz": {
                "avaliacoes_total": juiz_avaliacoes,
                "sucessos_total": juiz_sucessos,
                "erros_total": juiz_erros,
                "taxa_erro_juiz": taxa_erro_juiz,
                "erros_por_tipo": juiz_erros_por_tipo,
                "pulados_total": juiz_pulados,
                "pulados_por_motivo": juiz_pulados_por_motivo,
            },
            "custo_llm": {
                "custo_total_usd": custo_total_r,
                "custo_diario_usd": custo_24h_r,
                "custo_medio_geracao_usd": custo_medio_ger,
            },
        }


metricas_operacionais = ColetorMetricasOperacionais(auto_persistir=True)
