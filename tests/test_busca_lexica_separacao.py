"""Testes da separação arquitetural da issue #130:

1. `src/rag/busca_lexica.py` concentra a recuperação léxica, RRF e guardrails, com re-exports limpos
   em `src/telemetria/telemetria.py`;
2. `_etapa_generation` e `simular_recuperacao_rag` não registram tokens nem custos simulados falsos no Langfuse;
3. `src/agentes/comunicacao.py` não mantém a implementação duplicada fora do grafo;
4. Prompts e guardrails não citam '93 lugares' / '93 locais' hardcoded.
"""
from __future__ import annotations

from pathlib import Path

from src.agentes import comunicacao
from src.rag import busca_lexica, guardrails as gr
from src.telemetria import telemetria


RAIZ = Path(__file__).resolve().parent.parent


def test_busca_lexica_extraida_com_reexports_identicos_em_telemetria():
    for nome in (
        "carregar_base_oficial_leticia",
        "calcular_similaridade_leticia",
        "fundir_rankings",
        "recuperar_com_guardrails",
        "simular_recuperacao_rag",
    ):
        fn_rag = getattr(busca_lexica, nome)
        fn_tel = getattr(telemetria, nome)
        assert fn_rag is fn_tel
        assert fn_rag.__module__ == "src.rag.busca_lexica"


def test_etapa_generation_e_simular_nao_registram_tokens_ou_custos_falsos(monkeypatch):
    chamadas_generation: list[dict] = []
    chamadas_span: list[dict] = []

    class _ClienteFalso:
        def get_current_trace_id(self):
            return "trace-130"

        def set_current_trace_as_public(self):
            pass

        def get_trace_url(self):
            return "https://cloud.langfuse.com/trace/trace-130"

        def create_score(self, **kwargs):
            pass

        def update_current_span(self, **kwargs):
            chamadas_span.append(kwargs)

        def update_current_generation(self, **kwargs):
            chamadas_generation.append(kwargs)

    monkeypatch.setattr("src.telemetria.telemetria.obter_cliente", lambda: _ClienteFalso())

    res = busca_lexica.simular_recuperacao_rag("date calmo na Asa Sul", top_k=2)

    assert chamadas_generation == [], "texto determinístico em Python não deve registrar generation falsa no Langfuse"
    assert res["tokens_utilizados"] == 0
    assert res["custo_estimado_brl"] == 0.0
    assert any(c.get("metadata", {}).get("usa_llm") is False for c in chamadas_span)


def test_comunicacao_sem_implementacao_duplicada():
    assert not hasattr(comunicacao, "executar_agente_comunicacao")
    assert not hasattr(comunicacao, "no_comunicacao")
    assert hasattr(comunicacao, "montar_fatos")
    assert hasattr(comunicacao, "escrever")
    assert hasattr(comunicacao, "texto_reserva")
    assert hasattr(comunicacao, "CartaoSugestaoValidado")


def test_prompts_e_guardrails_sem_93_lugares_hardcoded():
    for texto in (gr.AVISO_FORA_DO_DF, gr.AVISO_SIMILARIDADE):
        assert "93" not in texto

    for arquivo in (
        RAIZ / "src" / "agentes" / "prompts" / "pesquisa.md",
        RAIZ / "src" / "agentes" / "prompts" / "juiz_pesquisa.md",
        RAIZ / "src" / "agentes" / "prompts" / "juiz_comunicacao.md",
    ):
        conteudo = arquivo.read_text(encoding="utf-8")
        assert "93 lugares" not in conteudo
        assert "93 locais" not in conteudo
