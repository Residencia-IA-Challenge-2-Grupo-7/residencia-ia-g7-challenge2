"""
Módulo de Telemetria e Observabilidade (ML/LLMOps)
Projeto: Orquestrador de Rolês (Residência em IA — UnB / Instituto Eldorado)
Responsável: Maria Eduarda (MLOps/LLMOps & DevOps)

Responsabilidade exclusiva de infraestrutura Langfuse Cloud v5.x (Issue #130).
A lógica de recuperação léxica/híbrida e guardrails vive em `src/rag/busca_lexica.py`
(re-exportada abaixo apenas para compatibilidade retroativa).
"""

import os
from pathlib import Path
from typing import Any, Dict

from langfuse import get_client, observe


def _carregar_env() -> None:
    """Carrega variáveis do .env para os.environ caso ainda não estejam definidas."""
    caminhos = [
        Path(".env"),
        Path("/app/.env"),
        Path(__file__).resolve().parent.parent.parent / ".env",
    ]
    for p in caminhos:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k, v = k.strip(), v.strip()
                            if k not in os.environ:
                                os.environ[k] = v
                break
            except Exception:
                pass


_carregar_env()


def obter_cliente():
    """Retorna o cliente autenticado do Langfuse."""
    _carregar_env()
    return get_client()


def checar_conexao_langfuse() -> bool:
    """Verifica se as credenciais do Langfuse Cloud são válidas."""
    try:
        client = obter_cliente()
        return bool(client.auth_check())
    except Exception as exc:
        print(f"[Telemetria] Falha de autenticação com o Langfuse: {exc}")
        return False


def flush_telemetria() -> None:
    """Garante a sincronização de todos os traces na fila com o Langfuse Cloud."""
    try:
        client = obter_cliente()
        client.flush()
    except Exception:
        pass


@observe(name="primeiro_trace_verificacao", as_type="span")
def disparar_primeiro_trace() -> Dict[str, Any]:
    """Gera um trace inicial para validar a conexão e a infraestrutura de ML/LLMOps."""
    client = obter_cliente()
    trace_id = client.get_current_trace_id()

    try:
        client.update_current_span(
            metadata={
                "projeto": "Orquestrador de Roles",
                "modulo": "ML/LLMOps - Observabilidade",
                "responsavel": "Maria Eduarda",
                "base_leticia": "data/banco_aprovado_2fa.json",
                "status": "online",
            }
        )
    except Exception:
        pass

    client.flush()
    return {
        "status": "sucesso",
        "trace_id": trace_id,
        "mensagem": "Trace enviado e registrado com sucesso no Langfuse Cloud!",
    }


# Re-exports de compatibilidade retroativa (recuperação movida para src/rag/busca_lexica.py na issue #130)
from src.rag.busca_lexica import (  # noqa: E402, F401
    BUSCAS,
    K_FUSAO,
    _etapa_generation,
    _etapa_retriever,
    calcular_similaridade_leticia,
    carregar_base_oficial_leticia,
    fundir_rankings,
    recuperar_com_guardrails,
    simular_recuperacao_rag,
)
