"""Testes da separação arquitetural da issue #130:

1. `src/rag/busca_lexica.py` concentra a recuperação léxica, RRF e guardrails, com re-exports limpos
   em `src/telemetria/telemetria.py`;
2. `_etapa_generation`, `simular_recuperacao_rag` e `llm_rag._reserva` não registram tokens nem custos
   simulados falsos (`texto-fixo-sem-llm`) no Langfuse;
3. `src/agentes/comunicacao.py` não mantém a implementação duplicada fora do grafo;
4. Prompts ativos e guardrails não citam '93 lugares' / '93 locais' / '93 rolês' hardcoded.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.agentes import comunicacao
from src.rag import busca_lexica, guardrails as gr, llm_pura, llm_rag
from src.telemetria import _env, telemetria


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
    assert res["langfuse_trace_id"] == "trace-130"
    assert any(c.get("metadata", {}).get("usa_llm") is False for c in chamadas_span)


def test_simular_sem_trace_nao_fabrica_id_nem_url_falsa(monkeypatch):
    class _ClienteSemTrace:
        def get_current_trace_id(self):
            return None

        def update_current_span(self, **kwargs):
            pass

    monkeypatch.setattr("src.telemetria.telemetria.obter_cliente", lambda: _ClienteSemTrace())

    res = busca_lexica.simular_recuperacao_rag("date calmo na Asa Sul", top_k=2)
    assert res["trace_id"] is None
    assert res["langfuse_trace_id"] is None
    assert res["trace_url"] is None


def test_llm_rag_reserva_nao_registra_generation_falsa_no_langfuse(monkeypatch):
    chamadas_generation: list[dict] = []
    chamadas_span: list[dict] = []

    class _ClienteFalso:
        def update_current_span(self, **kwargs):
            chamadas_span.append(kwargs)

        def update_current_generation(self, **kwargs):
            chamadas_generation.append(kwargs)

    monkeypatch.setattr("src.telemetria.telemetria.obter_cliente", lambda: _ClienteFalso())
    monkeypatch.setattr(llm_pura, "segredo", lambda nome: None)

    lugares = busca_lexica.carregar_base_oficial_leticia()[:2]
    res = llm_rag.gerar_resposta_rag("café calmo na Asa Sul", lugares, usar_cache=False, registrar=False)

    assert res["disponivel"] is False
    assert res["modelo"] == llm_rag.MODELO_RESERVA
    assert chamadas_generation == []
    assert any(c.get("metadata", {}).get("usa_llm") is False for c in chamadas_span)


def test_etapa_generation_cobre_lista_vazia_e_balada_e_busca_invalida():
    vazio = busca_lexica._etapa_generation("qualquer pedido", [])
    assert "Nenhum rolê correspondente" in vazio
    assert "93" not in vazio

    lugar_demo = {
        "nome": "Bar Exemplo",
        "regiao_administrativa": "Asa Norte",
        "endereco": "CLN 102",
        "horario_funcionamento": "até 01h",
        "custo_medio_rs": 60,
        "faixa_de_preco": "Médio ($$)",
    }
    balada = busca_lexica._etapa_generation("balada de madrugada", [lugar_demo])
    assert "Nota de Escopo" in balada
    assert "93" not in balada

    with pytest.raises(ValueError):
        busca_lexica.recuperar_com_guardrails("bar no DF", busca="invalida")


def test_busca_lexica_usa_carregador_de_env_compartilhado():
    assert busca_lexica.carregar_env is _env.carregar_env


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
        RAIZ / "src" / "rag" / "pipeline_haystack.py",
    ):
        conteudo = arquivo.read_text(encoding="utf-8")
        assert "93 lugares" not in conteudo
        assert "93 locais" not in conteudo
        assert "93 rolês" not in conteudo
