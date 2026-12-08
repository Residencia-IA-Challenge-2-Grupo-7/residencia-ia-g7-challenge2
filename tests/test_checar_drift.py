"""Testes unitários do detector de drift (Issue #160 — eval/checar_drift.py).

Cobre:
- Cenário estável (sem alerta, exit code 0);
- Knowledge drift: eventos expirados > 5% (estruturados `expira_em` e texto `horario_funcionamento`),
  vetores corrompidos (dimensão/norma/NaN), quebra de paridade de IDs e falha geográfica;
- Retrieval drift offline: queda de Recall@3, MRR e falha de recusa fora do DF;
- Retrieval & Quality drift online (mockado): queda de Recall@3/cosseno, fidelidade RNF-03 < 95%,
  alucinação > 1%, lugar inventado > 0, fallback excessivo para busca léxica e latência p90;
- Input & Feedback drift via `/metrics` (mockado): fallback multiagente/léxico/Tela 2, 0 sugestões,
  vetos, 5xx e indisponibilidade do endpoint;
- CLI (`main`), geração de relatório Markdown e smoke test sobre o baseline real versionado.
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from eval import checar_drift as cd


def _vetor_unitario(dim: int = 8) -> list[float]:
    val = 1.0 / math.sqrt(dim)
    return [val] * dim


def _criar_cenario_estavel(tmp_path: Path, *, dim: int = 8) -> dict[str, Path]:
    """Cria arquivos sintéticos limpos (10 locais, 0 expirados, 100% vetores/geo ok, 3 casos golden)."""
    locais_2fa = [
        {
            "id": f"loc_{i}",
            "nome": f"Lugar Teste {i}",
            "tipo_de_role": "Restaurante / Gastronomia",
            "regiao_administrativa": "Taguatinga" if i % 2 == 0 else "Águas Claras",
            "lat": -15.835 + i * 0.001,
            "lng": -48.055 + i * 0.001,
            "data_publicacao": "15/10/2026",
            "ano_mes": "2026-10",
            "horario_funcionamento": "Terça a domingo, das 18h às 23h",
        }
        for i in range(10)
    ]
    vetores = [
        {
            "id": loc["id"],
            "modelo_embedding": "models/gemini-embedding-001",
            "dimensoes_vetor": dim,
            "embedding_vector": _vetor_unitario(dim),
        }
        for loc in locais_2fa
    ]
    base_aberta = [
        {
            "id": "ab_1",
            "nome": "Parque Teste",
            "regiao_administrativa": "Plano Piloto",
            "lat": -15.799,
            "lng": -47.905,
            "verificado_em": "2026-12-04",
            "horario_funcionamento": "Todos os dias, 06h às 22h",
        }
    ]
    golden = [
        {
            "id": "g_1",
            "categoria": "geoespacial_ra_fora_centro",
            "pergunta": "Onde ir em Taguatinga?",
            "ra_esperada": "Taguatinga",
            "locais_gabarito": ["Lugar Teste 0"],
            "preco_maximo_gabarito": 50.0,
            "horario_gabarito": "Noite",
        },
        {
            "id": "g_2",
            "categoria": "precisao_financeira",
            "pergunta": "Onde comer em Águas Claras?",
            "ra_esperada": "Águas Claras",
            "locais_gabarito": ["Lugar Teste 1"],
            "preco_maximo_gabarito": 60.0,
            "horario_gabarito": "Noite",
        },
        {
            "id": "g_fora",
            "categoria": "fora_de_escopo_df",
            "pergunta": "Onde comer em Copacabana, Rio de Janeiro?",
            "ra_esperada": None,
            "locais_gabarito": [],
            "preco_maximo_gabarito": None,
            "horario_gabarito": None,
        },
    ]
    baseline = {
        "versao_schema": 1,
        "gerado_em": "2026-12-08",
        "knowledge": {
            "total_2fa": 10,
            "total_vetores": 10,
            "dimensoes_vetor_esperadas": dim,
            "modelo_embedding_esperado": "models/gemini-embedding-001",
            "ras_canonicas_2fa": 2,
            "total_base_aberta": 1,
            "ras_canonicas_base_aberta": 1,
            "ras_canonicas_unificadas": 3,
        },
        "retrieval_offline_lexica": {
            "total_casos_golden": 3,
            "total_casos_df": 2,
            "recall_at_3": 1.0,
            "mrr": 1.0,
            "recusa_fora_df_taxa": 1.0,
        },
        "retrieval_online_vetorial": {
            "total_casos_golden": 3,
            "total_casos_df": 2,
            "recall_at_3": 1.0,
            "mrr": 1.0,
            "recusa_fora_df_taxa": 1.0,
            "cosseno_medio_df": 0.80,
            "fidelidade_factual_rnf03": 0.99,
            "taxa_alucinacao": 0.0,
            "lugares_inventados": 0,
            "latencia_p90_s": 4.0,
        },
        "limiares": {
            "knowledge": {
                "max_pct_eventos_expirados": 5.0,
                "max_idade_mediana_dias": 270.0,
                "max_pct_registros_acima_365_dias": 15.0,
                "min_ras_canonicas_2fa": 2,
                "min_ras_canonicas_base_aberta": 1,
                "min_gate_base_aberta_pct_util": 90.0,
                "max_gate_base_aberta_pct_falso_gratuito": 3.0,
                "norma_vetor_tolerancia": 0.05,
            },
            "retrieval_offline": {
                "max_queda_recall_at_3": 0.05,
                "max_queda_mrr": 0.05,
                "min_recusa_fora_df_taxa": 1.0,
            },
            "retrieval_online": {
                "max_queda_recall_at_3": 0.10,
                "max_queda_mrr": 0.10,
                "max_queda_cosseno_medio": 0.05,
                "min_fidelidade_factual_rnf03": 0.95,
                "max_taxa_alucinacao": 0.01,
                "max_lugares_inventados": 0,
                "max_latencia_p90_s": 8.0,
                "min_recusa_fora_df_taxa": 1.0,
                "max_taxa_fallback_busca_vetorial": 0.10,
            },
            "input_feedback": {
                "max_taxa_fallback_multiagente": 0.30,
                "max_taxa_fallback_lexico": 0.25,
                "max_taxa_fallback_llm_tela2": 0.40,
                "max_taxa_zero_sugestoes": 0.25,
                "max_taxa_vetos_agente3": 0.60,
                "max_taxa_erro_5xx": 0.05,
            },
        },
    }

    caminhos = {
        "2fa": tmp_path / "banco_2fa.json",
        "vetores": tmp_path / "vetores.json",
        "aberta": tmp_path / "aberta.json",
        "golden": tmp_path / "golden.json",
        "baseline": tmp_path / "baseline.json",
    }
    caminhos["2fa"].write_text(json.dumps(locais_2fa), encoding="utf-8")
    caminhos["vetores"].write_text(json.dumps(vetores), encoding="utf-8")
    caminhos["aberta"].write_text(json.dumps(base_aberta), encoding="utf-8")
    caminhos["golden"].write_text(json.dumps(golden), encoding="utf-8")
    caminhos["baseline"].write_text(json.dumps(baseline), encoding="utf-8")
    return caminhos


def _recuperador_perfeito(pergunta: str, top_k: int) -> dict[str, Any]:
    if "Copacabana" in pergunta:
        return {
            "resposta_ia": "A base cobre apenas lugares verificados no Distrito Federal.",
            "roles_recuperados": [],
            "guardrails": {"permitido": False, "motivo": "fora_do_df", "score_maximo": None, "busca": "lexica"},
            "latencia_ms": 5.0,
        }
    if "Taguatinga" in pergunta:
        nome, rid = "Lugar Teste 0", "loc_0"
    else:
        nome, rid = "Lugar Teste 1", "loc_1"
    return {
        "resposta_ia": f"Recomendo {nome}.",
        "roles_recuperados": [{"id": rid, "nome": nome, "regiao_administrativa": "Taguatinga", "score_similaridade": 0.95}],
        "guardrails": {"permitido": True, "motivo": None, "score_maximo": 0.95, "busca": "lexica"},
        "latencia_ms": 10.0,
    }


def _recuperador_degradado(pergunta: str, top_k: int) -> dict[str, Any]:
    if "Copacabana" in pergunta:
        return {
            "resposta_ia": "A base cobre apenas lugares verificados no Distrito Federal.",
            "roles_recuperados": [],
            "guardrails": {"permitido": False, "motivo": "fora_do_df", "score_maximo": None, "busca": "lexica"},
            "latencia_ms": 5.0,
        }
    # Devolve lugar errado para derrubar Recall@3 e MRR de 1.0 para 0.0
    return {
        "resposta_ia": "Recomendo Lugar Teste 9.",
        "roles_recuperados": [{"id": "loc_9", "nome": "Lugar Teste 9", "regiao_administrativa": "Águas Claras", "score_similaridade": 0.70}],
        "guardrails": {"permitido": True, "motivo": None, "score_maximo": 0.70, "busca": "lexica"},
        "latencia_ms": 10.0,
    }


class _RespFalsa:
    def __init__(self, status_code: int, payload: Any):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        return self._payload


class _SessaoFalsa:
    def __init__(self, resp: _RespFalsa | Exception):
        self._resp = resp

    def get(self, url: str, timeout: float = 10.0):
        if isinstance(self._resp, Exception):
            raise self._resp
        return self._resp


def test_cenario_estavel_sem_alertas(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)
    sessao_ok = _SessaoFalsa(
        _RespFalsa(
            200,
            {
                "status": "ok",
                "slis": {
                    "taxa_fallback_multiagente": 0.05,
                    "taxa_fallback_lexico": 0.02,
                    "taxa_fallback_llm_tela2": 0.10,
                    "taxa_zero_sugestoes": 0.04,
                    "taxa_vetos_agente3": 0.15,
                    "taxa_erro_5xx": 0.0,
                },
            },
        )
    )

    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_perfeito,
        metrics_url="https://app.local/metrics",
        sessao_metrics=sessao_ok,
    )

    assert rel["status"] == "ok"
    assert rel["total_alertas"] == 0
    assert rel["alertas"] == []
    assert rel["knowledge"]["pct_eventos_expirados_2fa"] == 0.0
    assert rel["knowledge"]["vetores_invalidos"] == 0
    assert rel["retrieval_offline"]["recall_at_3"] == 1.0
    assert rel["input_feedback"]["disponivel"] is True
    md = cd.gerar_resumo_markdown(rel)
    assert "OK (SEM DRIFT)" in md


def test_knowledge_drift_eventos_expirados_acima_de_5_por_cento(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)
    dados = json.loads(c["2fa"].read_text(encoding="utf-8"))
    # 2 de 10 = 20% > 5% (um via campo estruturado expira_em, outro via horario_funcionamento)
    dados[0]["expira_em"] = "2026-11-01"
    dados[1]["horario_funcionamento"] = "8 a 10 de maio"
    c["2fa"].write_text(json.dumps(dados), encoding="utf-8")

    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_perfeito,
    )

    codigos = {a["codigo"] for a in rel["alertas"]}
    assert rel["status"] == "alerta"
    assert "knowledge_drift:eventos_expirados" in codigos
    assert rel["knowledge"]["eventos_expirados_2fa"] == 2
    assert rel["knowledge"]["eventos_expirados_estruturados_2fa"] == 1
    assert rel["knowledge"]["pct_eventos_expirados_2fa"] == 20.0


def test_knowledge_drift_quebra_invariantes_estruturais_vetores_e_geo(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)
    dados = json.loads(c["2fa"].read_text(encoding="utf-8"))
    dados[0]["regiao_administrativa"] = "Atlântida Inexistente"
    dados[1]["lat"] = 10.0  # fora do DF
    c["2fa"].write_text(json.dumps(dados), encoding="utf-8")

    vetores = json.loads(c["vetores"].read_text(encoding="utf-8"))
    vetores[0]["embedding_vector"] = [0.0] * 8  # norma 0
    vetores.pop()  # quebra paridade de IDs
    c["vetores"].write_text(json.dumps(vetores), encoding="utf-8")

    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_perfeito,
    )

    codigos = {a["codigo"] for a in rel["alertas"]}
    assert "knowledge_drift:paridade_vetores_quebrada" in codigos
    assert "knowledge_drift:vetores_invalidos" in codigos
    assert "knowledge_drift:integridade_geografica_quebrada" in codigos
    assert rel["alertas_por_severidade"]["critica"] >= 3


def test_retrieval_drift_offline_queda_recall_e_mrr(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)
    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_degradado,
    )

    codigos = {a["codigo"] for a in rel["alertas"]}
    assert rel["status"] == "alerta"
    assert "retrieval_drift:recall_at_3_offline" in codigos
    assert "retrieval_drift:mrr_offline" in codigos
    assert rel["retrieval_offline"]["recall_at_3"] == 0.0
    assert rel["retrieval_offline"]["delta_recall_at_3"] == -1.0


def test_retrieval_e_quality_drift_online_detecta_degradacao(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)

    def executor_degradado(caso: dict[str, Any], _base: list[dict[str, Any]]) -> dict[str, Any]:
        if caso["categoria"] == "fora_de_escopo_df":
            return {
                "id": caso["id"],
                "categoria": caso["categoria"],
                "latencia_ms": 2000.0,
                "custo_usd": 0.0001,
                "guardrails": {"busca": "vetorial", "score_maximo": None},
                "scores": {"fidelidade_factual_rnf03": None, "taxa_alucinacao": None},
                "metricas_busca": {"recall_at_k": None, "mrr": None, "recusa_correta": 1.0},
                "lugares_inventados": [],
            }
        return {
            "id": caso["id"],
            "categoria": caso["categoria"],
            "latencia_ms": 9500.0,  # p90 > 8s
            "custo_usd": 0.0002,
            "guardrails": {"busca": "vetorial", "score_maximo": 0.65},  # cosseno caiu 0.15
            "scores": {"fidelidade_factual_rnf03": 0.85, "taxa_alucinacao": 0.10},
            "metricas_busca": {"recall_at_k": 0.0, "mrr": 0.0, "recusa_correta": None},
            "lugares_inventados": ["Bar Inventado"],
        }

    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        online=True,
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_perfeito,
        executor_online=executor_degradado,
    )

    codigos = {a["codigo"] for a in rel["alertas"]}
    assert "retrieval_drift:recall_at_3_online" in codigos
    assert "retrieval_drift:mrr_online" in codigos
    assert "embedding_drift:cosseno_medio" in codigos
    assert "quality_drift:fidelidade_rnf03" in codigos
    assert "quality_drift:alucinacao" in codigos
    assert "quality_drift:lugares_inventados" in codigos
    assert "quality_drift:latencia_p90" in codigos


def test_online_guardrail_sem_opcao_no_teto_nao_conta_como_fallback_vetorial(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)

    def executor_com_teto(caso: dict[str, Any], _base: list[dict[str, Any]]) -> dict[str, Any]:
        if caso["categoria"] == "fora_de_escopo_df":
            return {
                "id": caso["id"],
                "categoria": caso["categoria"],
                "latencia_ms": 100.0,
                "custo_usd": 0.0,
                "guardrails": {"busca": "lexica", "motivo": "fora_do_df", "score_maximo": None},
                "scores": {"fidelidade_factual_rnf03": None, "taxa_alucinacao": None},
                "metricas_busca": {"recall_at_k": None, "mrr": None, "recusa_correta": 1.0},
                "lugares_inventados": [],
            }
        if caso["id"] == "g_2":
            # Guardrail de teto bloqueia antes do embedding: não houve falha da busca vetorial
            return {
                "id": caso["id"],
                "categoria": caso["categoria"],
                "latencia_ms": 200.0,
                "custo_usd": 0.0,
                "guardrails": {"busca": "lexica", "motivo": "sem_opcao_no_teto", "busca_erro": None, "score_maximo": None},
                "scores": {"fidelidade_factual_rnf03": 1.0, "taxa_alucinacao": 0.0},
                "metricas_busca": {"recall_at_k": 1.0, "mrr": 1.0, "recusa_correta": None},
                "lugares_inventados": [],
            }
        return {
            "id": caso["id"],
            "categoria": caso["categoria"],
            "latencia_ms": 1500.0,
            "custo_usd": 0.0001,
            "guardrails": {"busca": "vetorial", "motivo": None, "busca_erro": None, "score_maximo": 0.80},
            "scores": {"fidelidade_factual_rnf03": 1.0, "taxa_alucinacao": 0.0},
            "metricas_busca": {"recall_at_k": 1.0, "mrr": 1.0, "recusa_correta": None},
            "lugares_inventados": [],
        }

    rel = cd.executar_checagem_drift(
        caminho_baseline=c["baseline"],
        caminho_2fa=c["2fa"],
        caminho_vetores=c["vetores"],
        caminho_base_aberta=c["aberta"],
        caminho_golden=c["golden"],
        online=True,
        data_referencia=date(2026, 12, 8),
        rodar_gate_base_aberta=False,
        funcao_recuperar=_recuperador_perfeito,
        executor_online=executor_com_teto,
    )

    assert rel["retrieval_online"]["taxa_fallback_busca_vetorial"] == 0.0
    assert rel["status"] == "ok"


def test_input_feedback_drift_alertas_e_indisponibilidade(tmp_path: Path):
    c = _criar_cenario_estavel(tmp_path)
    baseline = cd.carregar_baseline(c["baseline"])

    sessao_alerta = _SessaoFalsa(
        _RespFalsa(
            200,
            {
                "status": "alerta",
                "slis": {
                    "taxa_fallback_multiagente": 0.45,
                    "taxa_zero_sugestoes": 0.35,
                    "taxa_erro_5xx": 0.12,
                },
            },
        )
    )
    met, alertas = cd.avaliar_input_feedback_drift("https://app.local/metrics", baseline=baseline, sessao=sessao_alerta)
    codigos = {a["codigo"] for a in alertas}
    assert met["disponivel"] is True
    assert "input_drift:fallback_multiagente" in codigos
    assert "feedback_drift:zero_sugestoes" in codigos
    assert "ops_drift:erro_5xx" in codigos

    sessao_erro = _SessaoFalsa(RuntimeError("timeout"))
    met_err, alertas_err = cd.avaliar_input_feedback_drift("https://app.local/metrics", baseline=baseline, sessao=sessao_erro)
    assert met_err["disponivel"] is False
    assert alertas_err[0]["codigo"] == "input_drift:metrics_indisponivel"


def test_cli_retorna_codigo_2_em_drift_e_0_com_nao_falhar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    c = _criar_cenario_estavel(tmp_path)
    saida_json = tmp_path / "drift.json"
    saida_md = tmp_path / "drift.md"

    monkeypatch.setattr(cd, "CAMINHO_2FA", c["2fa"])
    monkeypatch.setattr(cd, "CAMINHO_VETORES", c["vetores"])
    monkeypatch.setattr(cd, "CAMINHO_BASE_ABERTA", c["aberta"])
    monkeypatch.setattr(cd, "CAMINHO_GOLDEN", c["golden"])
    monkeypatch.setattr(cd, "avaliar_gate_amostral", lambda *_a, **_kw: {"aprovado": True, "pct_util": 100.0, "pct_falso_gratuito": 0.0, "erros_gdf": 0})
    monkeypatch.setattr(cd, "simular_recuperacao_rag", lambda pergunta, top_k=3: _recuperador_degradado(pergunta, top_k))

    rc_drift = cd.main(
        [
            "--baseline",
            str(c["baseline"]),
            "--data-referencia",
            "2026-12-08",
            "--saida-json",
            str(saida_json),
            "--saida-md",
            str(saida_md),
        ]
    )
    assert rc_drift == cd.EXIT_DRIFT
    assert saida_json.exists() and saida_md.exists()

    rc_ok = cd.main(
        [
            "--baseline",
            str(c["baseline"]),
            "--data-referencia",
            "2026-12-08",
            "--saida-json",
            str(saida_json),
            "--saida-md",
            str(saida_md),
            "--nao-falhar-em-drift",
        ]
    )
    assert rc_ok == cd.EXIT_OK


def test_smoke_baseline_real_e_workflow_yaml():
    baseline = cd.carregar_baseline(cd.CAMINHO_BASELINE)
    assert baseline["knowledge"]["total_2fa"] == 289
    assert baseline["knowledge"]["total_base_aberta"] == 79
    assert baseline["retrieval_online_vetorial"]["recall_at_3"] >= 0.85

    rel = cd.executar_checagem_drift(data_referencia=date(2026, 12, 8))
    assert rel["knowledge"]["vetores_invalidos"] == 0
    assert rel["knowledge"]["paridade_ids_ok"] is True
    assert rel["knowledge"]["erros_ra_2fa"] == 0
    assert rel["knowledge"]["erros_coord_2fa"] == 0
    assert rel["knowledge"]["gate_base_aberta"]["aprovado"] is True
    assert rel["retrieval_offline"]["delta_recall_at_3"] == 0.0
    assert rel["retrieval_offline"]["recusa_fora_df_taxa"] == 1.0

    wf = yaml.safe_load((cd.RAIZ / ".github" / "workflows" / "checar-drift.yaml").read_text(encoding="utf-8"))
    # PyYAML interpreta a chave `on` como boolean True no YAML 1.1
    triggers = wf.get("on") or wf.get(True)
    assert "schedule" in triggers and "workflow_dispatch" in triggers
