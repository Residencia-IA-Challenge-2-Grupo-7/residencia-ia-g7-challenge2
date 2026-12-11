"""Instrumentação de Telemetria e Tracing do Grafo Multiagente no Langfuse Cloud (Issue #73, RNF-10, RNF-14).

Responsabilidades:
1. Spans explícitos padronizados para cada nó do grafo multiagente (`@observar_agente` e `registrar_span_agente`)
   em conformidade estrita com o ADR 0015 (evitando explosão de observações e mantendo entradas/saídas enxutas).
2. Nomes canônicos padronizados para cada nó do grafo (agente_0_pessoal, agente_1_pesquisa, agente_2_logistica,
   agente_3_validacao, agente_4_comunicacao, agente_3_validacao_textos, agente_orquestrador_consolidar,
   agente_orquestrador_finalizar, grafo_sala_multiagente).
3. Registro estruturado de metadados: iterações do loop condicional (iteracao_pesquisa), quantidade e motivos de
   vetos (quantidade_vetos, motivos_vetos), status de convergência, auditorias do juiz (juiz, juiz_llm, exposicoes)
   e métricas de chamadas de LLM (tokens, custo_usd, latencia_llm_s, chamadas_llm, tentativas_sem_resposta).
4. Captura e retorno do link oficial do trace (`trace_url`) no Langfuse Cloud dinamicamente via SDK.
5. Mascaramento preventivo de PII privada (telefones, e-mails, CPFs, origens individuais e nomes de membros).
   A proteção de tetos e orçamentos individuais é garantida primariamente pelo isolamento no cofre (RNF-02),
   preservando valores e faixas de preço públicos dos estabelecimentos para conferência do juiz.
6. Resiliência e fallback offline caso o Langfuse Cloud esteja desconectado ou credenciais ausentes.
"""
from __future__ import annotations

import logging
import os
import re
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional

logger = logging.getLogger(__name__)

PROJETO_LANGFUSE_ID = "cmw59be2y01d8ad0jqbgsjut6"

# Mapeamento canônico dos nós do grafo para os nomes oficiais de spans exigidos pela Issue #73 e RNF-10
SPANS_AGENTES: Mapping[str, str] = {
    "no_pessoal": "agente_0_pessoal",
    "pessoal": "agente_0_pessoal",
    "agente_pessoal": "agente_0_pessoal",
    "agente_0_pessoal": "agente_0_pessoal",
    "pessoal_pos_role": "agente_0_pessoal_pos_role",
    "agente_0_pessoal_pos_role": "agente_0_pessoal_pos_role",
    "no_consolidar_grupo": "agente_orquestrador_consolidar",
    "consolidar_grupo": "agente_orquestrador_consolidar",
    "agente_orquestrador_consolidar": "agente_orquestrador_consolidar",
    "no_pesquisa": "agente_1_pesquisa",
    "pesquisa": "agente_1_pesquisa",
    "agente_1_pesquisa": "agente_1_pesquisa",
    "pesquisa.buscar": "agente_1_pesquisa_buscar",
    "no_logistica": "agente_2_logistica",
    "logistica": "agente_2_logistica",
    "agente_2_logistica": "agente_2_logistica",
    "no_validacao": "agente_3_validacao",
    "validacao": "agente_3_validacao",
    "agente_3_validacao": "agente_3_validacao",
    "validacao.vetos": "agente_3_validacao_vetos",
    "no_comunicacao": "agente_4_comunicacao",
    "comunicacao": "agente_4_comunicacao",
    "agente_4_comunicacao": "agente_4_comunicacao",
    "no_validacao_textos": "agente_3_validacao_textos",
    "validacao_textos": "agente_3_validacao_textos",
    "agente_3_validacao_textos": "agente_3_validacao_textos",
    "no_finalizar": "agente_orquestrador_finalizar",
    "finalizar": "agente_orquestrador_finalizar",
    "agente_orquestrador_finalizar": "agente_orquestrador_finalizar",
    "sala_multiagente": "grafo_sala_multiagente",
    "grafo_sala_multiagente": "grafo_sala_multiagente",
}

# Regexes de detecção e mascaramento de PII privada (RNF-02, RNF-10)
# NOTA: Valores públicos de cardápio e preços dos lugares NÃO são mascarados para permitir auditoria factual pelo juiz.
# O teto de gastos individual dos participantes fica isolado com segurança no cofre (fora do estado).
RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
RE_TELEFONE = re.compile(r"(?<!\w)(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?(?:9?\d{4}[-\s]?\d{4})\b")
RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_ORIGEM_EXPLICITA = re.compile(
    r"\b(?:quem\s+vem\s+de|quem\s+sai\s+de|saindo\s+de|vindo\s+de|mora\s+em|pra\s+quem\s+sai\s+de|"
    r"saindo\s+do|vindo\s+do|partindo\s+de)\s+([A-Za-zÀ-ÖØ-öø-ÿ0-9\s]+)",
    re.IGNORECASE,
)


def mascarar_pii(dados: Any, nomes_proibidos: Iterable[str] | None = None) -> Any:
    """Varre recursivamente estruturas de dados e mascara PII privada (RNF-02, RNF-10).
    
    Substitui:
    - E-mails -> [EMAIL_REMOVIDO]
    - Telefones -> [TELEFONE_REMOVIDO]
    - CPFs -> [CPF_REMOVIDO]
    - Menções explícitas de origem individual -> [ORIGEM_REMOVIDA]
    - Nomes de participantes fornecidos -> [NOME_REMOVIDO]
    - Chaves estritamente privadas (teto, origem...) -> [DADO_PRIVADO_REMOVIDO]
    """
    if dados is None:
        return None

    if isinstance(dados, str):
        t = dados
        t = RE_EMAIL.sub("[EMAIL_REMOVIDO]", t)
        t = RE_CPF.sub("[CPF_REMOVIDO]", t)
        t = RE_TELEFONE.sub("[TELEFONE_REMOVIDO]", t)
        t = RE_ORIGEM_EXPLICITA.sub("[ORIGEM_REMOVIDA]", t)

        if nomes_proibidos:
            for nome in nomes_proibidos:
                n = str(nome).strip()
                if len(n) >= 3:
                    padrao = rf"\b{re.escape(n)}\b"
                    t = re.sub(padrao, "[NOME_REMOVIDO]", t, flags=re.IGNORECASE)
        return t

    if isinstance(dados, Mapping):
        mascarado: dict[str, Any] = {}
        for k, v in dados.items():
            # Chaves estritamente privadas nunca são repassadas
            if k in {"teto", "teto_rs", "teto_individual", "origem", "origem_ra", "ra_origem", "usuario"}:
                mascarado[k] = "[DADO_PRIVADO_REMOVIDO]"
            else:
                mascarado[k] = mascarar_pii(v, nomes_proibidos)
        return mascarado

    if isinstance(dados, (list, tuple, set)):
        tipo = type(dados)
        itens = [mascarar_pii(item, nomes_proibidos) for item in dados]
        return tipo(itens)

    return dados


def obter_trace_url(trace_id: str | None = None) -> str | None:
    """Retorna a URL pública canônica do trace no Langfuse Cloud (ou None caso indisponível)."""
    try:
        from langfuse import get_client

        c = get_client()
        tid = trace_id or c.get_current_trace_id()
        if tid:
            url = c.get_trace_url(trace_id=tid)
            if url:
                return url
    except Exception:
        pass

    env_host = os.environ.get("LANGFUSE_BASE_URL") or os.environ.get("LANGFUSE_HOST") or "https://cloud.langfuse.com"
    tid_fallback = trace_id
    if not tid_fallback:
        try:
            from langfuse import get_client
            tid_fallback = get_client().get_current_trace_id()
        except Exception:
            pass

    if tid_fallback:
        proj = os.environ.get("LANGFUSE_PROJECT_ID", PROJETO_LANGFUSE_ID)
        return f"{env_host.rstrip('/')}/project/{proj}/traces/{tid_fallback}"
    return None


def registrar_span_agente(
    nome_agente: str = "",
    entrada: Any = None,
    saida: Any = None,
    *,
    nomes_proibidos: Iterable[str] | None = None,
    **metadados: Any,
) -> None:
    """Atualiza o span do agente atual no Langfuse Cloud aplicando máscara estrita de PII (RNF-02, RNF-10).
    
    Registra:
    - Nome canônico do agente (ex: agente_1_pesquisa);
    - Entrada e saída selecionadas à mão e sanitizadas;
    - Metadados de iteração, vetos, convergência, tokens, custo e latência.
    """
    try:
        from opentelemetry import trace
        if not trace.get_current_span().is_recording():
            return

        from langfuse import get_client
        c = get_client()

        nome_canonico = SPANS_AGENTES.get(nome_agente, nome_agente) if nome_agente else None
        entrada_limpa = mascarar_pii(entrada, nomes_proibidos) if entrada is not None else None
        saida_limpa = mascarar_pii(saida, nomes_proibidos) if saida is not None else None
        meta_limpa = mascarar_pii(metadados, nomes_proibidos) if metadados else None

        kw: dict[str, Any] = {
            "input": entrada_limpa,
            "output": saida_limpa,
            "metadata": meta_limpa or None,
        }
        if nome_canonico:
            kw["name"] = nome_canonico

        c.update_current_span(**kw)
    except Exception as e:
        logger.debug("Não foi possível atualizar o span no Langfuse (%s)", type(e).__name__)


def observar_agente(nome: str, tipo: str = "agent"):
    """Decorador de nó do grafo para rastreamento no Langfuse Cloud.
    
    Desabilita captura automática de input/output bruto do LangGraph (capture_input=False,
    capture_output=False) para evitar vazamento acidental de estado privado (RNF-02).
    """
    nome_canonico = SPANS_AGENTES.get(nome, nome)
    try:
        from langfuse import observe
        return observe(name=nome_canonico, as_type=tipo, capture_input=False, capture_output=False)
    except Exception:
        # Fallback sem Langfuse instalado
        return lambda f: f


def langfuse_habilitado() -> bool:
    """Retorna False quando LANGFUSE_TRACING_ENABLED está explicitamente desativado."""
    flag = (os.environ.get("LANGFUSE_TRACING_ENABLED") or "").strip().lower()
    return flag not in {"0", "false", "no", "off"}


def obter_ambiente_langfuse() -> str:
    """Resolve o ambiente de rastreamento (LANGFUSE_TRACING_ENVIRONMENT ou ENVIRONMENT)."""
    return (
        (os.environ.get("LANGFUSE_TRACING_ENVIRONMENT") or "").strip()
        or (os.environ.get("ENVIRONMENT") or "").strip()
        or "desenvolvimento"
    )


def obter_release_langfuse() -> str | None:
    """Resolve a release/versão do deploy (LANGFUSE_RELEASE ou GIT_SHA válido)."""
    rel = (os.environ.get("LANGFUSE_RELEASE") or os.environ.get("GIT_SHA") or "").strip()
    if not rel or rel.lower() == "desconhecido":
        return None
    return rel


def obter_trace_id() -> str | None:
    """Retorna o trace_id ativo no Langfuse Cloud, ou None se indisponível/desativado."""
    if not langfuse_habilitado():
        return None
    try:
        from langfuse import get_client

        tid = get_client().get_current_trace_id()
        return str(tid) if tid else None
    except Exception:
        return None


class _GeracaoHandle:
    """Handle leve para atualizar uma observação `generation` do Langfuse v5 com PII mascarada."""

    def __init__(self, obs: Any = None, *, nomes_proibidos: Iterable[str] | None = None):
        self._obs = obs
        self._nomes = nomes_proibidos

    def registrar_sucesso(
        self,
        *,
        modelo_real: str | None = None,
        saida: Any = None,
        tokens_entrada: int | None = None,
        tokens_saida: int | None = None,
        tokens_total: int | None = None,
        custo_usd: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        if self._obs is None:
            return
        try:
            usage: dict[str, int] = {}
            if tokens_entrada is not None and tokens_entrada >= 0:
                usage["input"] = int(tokens_entrada)
            if tokens_saida is not None and tokens_saida >= 0:
                usage["output"] = int(tokens_saida)
            if tokens_total is not None and tokens_total >= 0:
                usage["total"] = int(tokens_total)
            elif "input" in usage or "output" in usage:
                usage["total"] = usage.get("input", 0) + usage.get("output", 0)

            cost: dict[str, float] | None = None
            if custo_usd is not None and float(custo_usd) >= 0.0:
                cost = {"total": float(custo_usd)}

            kw: dict[str, Any] = {
                "output": mascarar_pii(saida, self._nomes) if saida is not None else None,
            }
            if modelo_real:
                kw["model"] = str(modelo_real)
            if usage:
                kw["usage_details"] = usage
            if cost:
                kw["cost_details"] = cost
            if metadata:
                kw["metadata"] = mascarar_pii(dict(metadata), self._nomes)
            self._obs.update(**kw)
        except Exception as exc:
            logger.debug("Não foi possível atualizar generation no Langfuse (%s)", type(exc).__name__)

    def registrar_erro(
        self,
        mensagem: str,
        *,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        if self._obs is None:
            return
        try:
            kw: dict[str, Any] = {
                "level": "ERROR",
                "status_message": mascarar_pii(str(mensagem), self._nomes),
            }
            if metadata:
                kw["metadata"] = mascarar_pii(dict(metadata), self._nomes)
            self._obs.update(**kw)
        except Exception as exc:
            logger.debug("Não foi possível registrar erro na generation (%s)", type(exc).__name__)


@contextmanager
def observar_geracao_llm(
    nome: str,
    *,
    modelo: str,
    entrada: Any = None,
    model_parameters: Mapping[str, Any] | None = None,
    prompt: Any = None,
    metadata: Mapping[str, Any] | None = None,
    nomes_proibidos: Iterable[str] | None = None,
) -> Iterator[_GeracaoHandle]:
    """Abre uma observação nativa `as_type="generation"` no Langfuse v5 com mascaramento de PII (RNF-02).

    Resiliente: quando o Langfuse está desativado ou indisponível, cede um handle no-op sem afetar o fluxo.
    """
    if not langfuse_habilitado():
        yield _GeracaoHandle(None, nomes_proibidos=nomes_proibidos)
        return

    cm = None
    try:
        from langfuse import get_client

        client = get_client()
        kw: dict[str, Any] = {
            "name": nome,
            "as_type": "generation",
            "model": modelo,
            "input": mascarar_pii(entrada, nomes_proibidos) if entrada is not None else None,
        }
        if model_parameters:
            kw["model_parameters"] = {
                str(k): v
                for k, v in model_parameters.items()
                if isinstance(v, (str, int, float, bool, list)) or v is None
            }
        if prompt is not None:
            kw["prompt"] = prompt
        if metadata:
            kw["metadata"] = mascarar_pii(dict(metadata), nomes_proibidos)
        cm = client.start_as_current_observation(**kw)
    except Exception as exc:
        logger.debug("Não foi possível abrir generation no Langfuse (%s)", type(exc).__name__)
        yield _GeracaoHandle(None, nomes_proibidos=nomes_proibidos)
        return

    with cm as obs:
        yield _GeracaoHandle(obs, nomes_proibidos=nomes_proibidos)


def registrar_score_trace(
    nome: str,
    valor: float | int | str,
    *,
    trace_id: str | None = None,
    data_type: str | None = None,
    comment: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    score_id: str | None = None,
) -> bool:
    """Registra um score no trace atual ou em um `trace_id` específico (resiliente e sem PII)."""
    if not langfuse_habilitado():
        return False
    try:
        from langfuse import get_client

        client = get_client()
        kw: dict[str, Any] = {
            "name": nome,
            "value": float(valor) if isinstance(valor, bool) else valor,
        }
        if data_type:
            kw["data_type"] = data_type
        if comment:
            kw["comment"] = mascarar_pii(comment)
        if metadata:
            kw["metadata"] = mascarar_pii(dict(metadata))
        if score_id:
            kw["score_id"] = score_id

        if trace_id:
            client.create_score(trace_id=trace_id, **kw)
            return True
        if client.get_current_trace_id():
            client.score_current_trace(**kw)
            return True
        return False
    except Exception as exc:
        logger.debug("Não foi possível registrar score '%s' no Langfuse (%s)", nome, type(exc).__name__)
        return False


MOTIVOS_MOTOR_REGRAS = ("erro_grafo", "sem_lugar_viavel", "motor_direto", "outra")
"""Motivos agregados do span mínimo do motor de regras (#215): conjunto fechado, sem atribuir nada a ninguém."""


def registrar_motor_regras(
    nome: str,
    *,
    motivo: str,
    qtd_cartoes: int,
    latencia_ms: float,
) -> bool:
    """Registra span mínimo + scores quando o motor de regras responde (#215, RNF-02).

    Cobre o fallback do multiagente (`motor_regras_fallback`) e o motor direto
    (`motor_regras_direto`): só agregados — motor, motivo de um conjunto fechado,
    nº de cartões, latência da geração e custo zero do motor. Nenhum conteúdo do
    usuário (input/output ficam None). No-op (False) com tracing desligado.
    """
    if not langfuse_habilitado():
        return False
    motivo_canonico = motivo if motivo in MOTIVOS_MOTOR_REGRAS else "outra"
    metadados: dict[str, Any] = {
        "motor": "regras",
        "motivo": motivo_canonico,
        "qtd_cartoes": max(0, int(qtd_cartoes)),
        "latencia_ms": round(max(0.0, float(latencia_ms)), 3),
        "custo_usd": 0.0,
    }
    try:
        from langfuse import get_client

        client = get_client()
        with client.start_as_current_observation(
            name=nome,
            as_type="span",
            input=None,
            output=None,
            metadata=metadados,
        ):
            trace_id = client.get_current_trace_id()
            registrar_score_trace(
                nome, 1.0, trace_id=str(trace_id) if trace_id else None,
                data_type="NUMERIC", metadata=metadados,
            )
            registrar_score_trace(
                "motor_regras_cartoes", metadados["qtd_cartoes"],
                trace_id=str(trace_id) if trace_id else None, data_type="NUMERIC",
            )
            registrar_score_trace(
                "motor_regras_custo_usd", 0.0,
                trace_id=str(trace_id) if trace_id else None, data_type="NUMERIC",
            )
        return True
    except Exception as exc:
        logger.debug("Não foi possível registrar span do motor de regras (%s)", type(exc).__name__)
        return False


def obter_prompt_langfuse(
    nome: str,
    fallback_texto: str,
    *,
    label: str = "production",
    cache_ttl_seconds: int = 300,
) -> tuple[str, Any]:
    """Busca prompt versionado no Langfuse Prompt Management com fallback imediato para o texto local.

    Retorna `(texto_prompt, prompt_client_ou_none)`. Em modo offline, sem chaves Langfuse ou com
    `LANGFUSE_PROMPTS_ENABLED=false`, retorna imediatamente o fallback local sem chamadas de rede.
    """
    prompts_flag = (os.environ.get("LANGFUSE_PROMPTS_ENABLED") or "true").strip().lower()
    offline_flag = (os.environ.get("OFFLINE") or "").strip().lower()
    tem_chaves = bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))

    if (
        not langfuse_habilitado()
        or prompts_flag in {"0", "false", "no", "off"}
        or offline_flag in {"1", "true", "sim", "yes"}
        or not tem_chaves
    ):
        return fallback_texto, None

    try:
        from langfuse import get_client

        client = get_client()
        prompt_obj = client.get_prompt(
            nome,
            label=label,
            fallback=fallback_texto,
            cache_ttl_seconds=cache_ttl_seconds,
            fetch_timeout_seconds=2,
        )
        texto = prompt_obj.compile() if hasattr(prompt_obj, "compile") else str(getattr(prompt_obj, "prompt", fallback_texto))
        return (texto or fallback_texto), prompt_obj
    except Exception as exc:
        logger.debug("Fallback local para prompt '%s' (%s)", nome, type(exc).__name__)
        return fallback_texto, None
