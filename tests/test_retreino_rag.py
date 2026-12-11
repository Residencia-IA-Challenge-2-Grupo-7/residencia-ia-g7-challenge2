"""Testes unitários do pipeline de retreino contínuo do RAG (Issue #162).

Cobre explicitamente:
1. Promoção aprovada (higiene de expirados + invariantes + retriever real `busca_lexica` + promoção `.json` e `.csv`).
2. Bloqueio e rollback por queda de Recall@3/MRR (preservando o índice anterior intacto).
3. Bloqueio e rollback por dado/vetor corrompido isolado da API Gemini (exit code != 0).
4. Tratamento de `ValueError` em `resolver_ra` para RA inválida (sem derrubar o script, gerando relatório de rollback).
5. Invariantes adicionais: coordenada fora do DF (`dentro_do_df`), vetor órfão e embeddings degenerados.
6. Integridade real do `eval/baseline_drift.json` canônico e da base oficial do repositório.
"""
from __future__ import annotations

import csv
from datetime import date
import json
from pathlib import Path

from eval.checar_drift import _validade_do_lugar
from scripts.atualizar_e_validar_indice import (
    BANCO_APROVADO_PADRAO,
    BANCO_VETORIAL_PADRAO,
    BASELINE_DRIFT_PADRAO,
    GOLDEN_DATASET_PADRAO,
    _detectar_expiracao_horario,
    _resolver_min_lugares,
    avaliar_regressao_golden,
    executar_pipeline_retreino,
    filtrar_expirados_e_validar_esquema,
    main as main_retreino,
    validar_invariantes_base,
)
from src.rag import banco_vetorial
from src.rag.banco_vetorial import DIMENSOES_EMBEDDING


def _vetor_valido(indice_ativo: int = 0) -> list[float]:
    vec = [0.0] * DIMENSOES_EMBEDDING
    vec[indice_ativo % DIMENSOES_EMBEDDING] = 1.0
    return vec


def _criar_fixture_staging(tmp_path: Path) -> dict[str, Path]:
    aprovados = [
        {
            "id": "loc_1",
            "nome": "Beirute Bar",
            "tipo_de_role": "Bar / Boteco / Pub",
            "macro_categoria": "gastronomia",
            "subcategoria": "bar",
            "regiao_administrativa": "Asa Sul",
            "lat": -15.819,
            "lng": -47.901,
            "vibes": ["Tradicional", "Galera"],
            "resumo_sensorial": "Clássico bar da Asa Sul com quibe e chope gelado.",
            "custo_medio_rs": 60.0,
        },
        {
            "id": "loc_2",
            "nome": "Café Rapport",
            "tipo_de_role": "Cafeteria / Doceria",
            "macro_categoria": "gastronomia",
            "subcategoria": "cafeteria",
            "regiao_administrativa": "Asa Sul",
            "lat": -15.812,
            "lng": -47.895,
            "vibes": ["Calmo", "Aconchegante"],
            "resumo_sensorial": "Cafeteria calma para conversar e trabalhar na 201 Sul.",
            "custo_medio_rs": 35.0,
        },
        {
            "id": "loc_expirado",
            "nome": "Festival Antigo 2025",
            "tipo_de_role": "Evento / Festival",
            "macro_categoria": "arte_cultura",
            "subcategoria": "evento_cultural",
            "regiao_administrativa": "Asa Norte",
            "lat": -15.779,
            "lng": -47.882,
            "vibes": ["Temporário"],
            "resumo_sensorial": "Evento encerrado.",
            "expira_em": "2026-11-01",
            "custo_medio_rs": 0.0,
        },
    ]
    vetoriais = [
        {
            **item,
            "embedding_vector": _vetor_valido(idx),
            "dimensoes_vetor": DIMENSOES_EMBEDDING,
            "modelo_embedding": "models/gemini-embedding-001",
        }
        for idx, item in enumerate(aprovados)
    ]
    golden = [
        {
            "id": "g_01",
            "categoria": "df",
            "pergunta": "Quero um bar tradicional com quibe e chope na Asa Sul",
            "locais_gabarito": ["Beirute Bar"],
        },
        {
            "id": "g_02",
            "categoria": "df",
            "pergunta": "Cafeteria calma e aconchegante para conversar na 201 Sul",
            "locais_gabarito": ["Café Rapport"],
        },
    ]
    baseline = {
        "versao_schema": 1,
        "knowledge": {
            "total_2fa": 3,
            "dimensoes_vetor_esperadas": DIMENSOES_EMBEDDING,
        },
        "retrieval_offline_lexica": {
            "recall_at_3": 1.0,
            "mrr": 1.0,
            "recusa_fora_df_taxa": 1.0,
        },
        "limiares": {
            "knowledge": {"norma_vetor_tolerancia": 0.05},
            "retrieval_offline": {
                "max_queda_recall_at_3": 0.05,
                "max_queda_mrr": 0.05,
                "min_recusa_fora_df_taxa": 1.0,
            },
        },
    }

    p_aprovado = tmp_path / "banco_aprovado_2fa.json"
    p_vetorial = tmp_path / "banco_vetorial_embeddings.json"
    p_golden = tmp_path / "golden.json"
    p_baseline = tmp_path / "baseline_drift.json"
    p_relatorio = tmp_path / "relatorio_gate.json"

    p_aprovado.write_text(json.dumps(aprovados, ensure_ascii=False, indent=2), encoding="utf-8")
    p_vetorial.write_text(json.dumps(vetoriais, ensure_ascii=False, indent=2), encoding="utf-8")
    p_golden.write_text(json.dumps(golden, ensure_ascii=False, indent=2), encoding="utf-8")
    p_baseline.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "aprovado": p_aprovado,
        "vetorial": p_vetorial,
        "golden": p_golden,
        "baseline": p_baseline,
        "relatorio": p_relatorio,
    }


def _sincronizador_mock(*, regerar_se_alterado: bool = False):
    """Sincronizador determinístico local que preserva vetores válidos no staging sem rede."""
    aprovados = json.loads(banco_vetorial.BANCO_APROVADO_FILE.read_text(encoding="utf-8"))
    atuais = {
        x["id"]: x["embedding_vector"]
        for x in json.loads(banco_vetorial.VECTOR_DB_FILE.read_text(encoding="utf-8"))
    }
    saida = [
        {
            **item,
            "embedding_vector": atuais.get(item["id"], _vetor_valido(idx + 10)),
            "dimensoes_vetor": DIMENSOES_EMBEDDING,
            "modelo_embedding": "models/gemini-embedding-001",
        }
        for idx, item in enumerate(aprovados)
    ]
    banco_vetorial.VECTOR_DB_FILE.write_text(
        json.dumps(saida, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return saida


def test_promocao_aprovada_remove_expirado_e_promove_json_e_csv(tmp_path):
    paths = _criar_fixture_staging(tmp_path)

    rel = executar_pipeline_retreino(
        banco_aprovado_path=paths["aprovado"],
        banco_vetorial_path=paths["vetorial"],
        golden_path=paths["golden"],
        baseline_path=paths["baseline"],
        relatorio_path=paths["relatorio"],
        hoje=date(2026, 12, 8),
        validar_base_oficial=False,
        sincronizador=_sincronizador_mock,
    )

    assert rel["status"] == "aprovado"
    assert rel["aprovado"] is True
    assert rel["promovido"] is True
    assert rel["rollback_aplicado"] is False
    assert rel["motivos_reprovacao"] == []
    assert rel["gates"]["esquema_e_expiracao"]["expirados_removidos"] == 1
    assert rel["gates"]["regressao_golden"]["retriever"] == "src.rag.busca_lexica"
    assert rel["gates"]["regressao_golden"]["recall_at_3"] == 1.0

    # Produção promovida sem o registro expirado — tanto JSON quanto CSV
    promovidos = json.loads(paths["aprovado"].read_text(encoding="utf-8"))
    assert [p["id"] for p in promovidos] == ["loc_1", "loc_2"]
    assert paths["relatorio"].exists()

    csv_aprovado = paths["aprovado"].with_suffix(".csv")
    csv_vetorial = paths["vetorial"].with_suffix(".csv")
    assert csv_aprovado.exists()
    assert csv_vetorial.exists()
    with open(csv_vetorial, encoding="utf-8-sig", newline="") as f:
        linhas_csv = list(csv.DictReader(f))
    assert [l["id"] for l in linhas_csv] == ["loc_1", "loc_2"]


def test_bloqueio_e_rollback_por_queda_de_recall_preserva_indice_anterior(tmp_path):
    paths = _criar_fixture_staging(tmp_path)
    aprovado_antes = paths["aprovado"].read_text(encoding="utf-8")
    vetorial_antes = paths["vetorial"].read_text(encoding="utf-8")

    def avaliador_com_queda(*args, **kwargs):
        return {
            "retriever": "src.rag.busca_lexica",
            "top_k": 3,
            "casos_avaliados": 2,
            "acertos": 1,
            "recall_at_3": 0.5,
            "baseline_recall_at_3": 1.0,
            "tolerancia": 0.05,
            "limiar_minimo": 0.95,
            "delta_vs_baseline": -0.5,
            "mrr": 0.5,
            "limiar_minimo_mrr": 0.95,
            "falhas": [{"id": "g_02"}],
            "aprovado": False,
        }

    rel = executar_pipeline_retreino(
        banco_aprovado_path=paths["aprovado"],
        banco_vetorial_path=paths["vetorial"],
        golden_path=paths["golden"],
        baseline_path=paths["baseline"],
        relatorio_path=paths["relatorio"],
        hoje=date(2026, 12, 8),
        validar_base_oficial=False,
        sincronizador=_sincronizador_mock,
        avaliador_regressao=avaliador_com_queda,
    )

    assert rel["status"] == "bloqueado"
    assert rel["aprovado"] is False
    assert rel["promovido"] is False
    assert rel["rollback_aplicado"] is True
    assert any("Recall@3" in m for m in rel["motivos_reprovacao"])

    # Versão anterior de produção preservada byte-a-byte
    assert paths["aprovado"].read_text(encoding="utf-8") == aprovado_antes
    assert paths["vetorial"].read_text(encoding="utf-8") == vetorial_antes


def test_bloqueio_e_rollback_por_vetor_corrompido_retorna_exit_code_nao_zero(tmp_path, monkeypatch):
    paths = _criar_fixture_staging(tmp_path)
    # Corrompe o vetor de loc_1 (norma zero / dimensão errada)
    vet = json.loads(paths["vetorial"].read_text(encoding="utf-8"))
    vet[0]["embedding_vector"] = [0.0, 0.0, 0.0]
    paths["vetorial"].write_text(json.dumps(vet, ensure_ascii=False, indent=2), encoding="utf-8")

    aprovado_antes = paths["aprovado"].read_text(encoding="utf-8")
    vetorial_antes = paths["vetorial"].read_text(encoding="utf-8")

    def sincronizador_que_mantem_corrompido(*, regerar_se_alterado: bool = False):
        return json.loads(banco_vetorial.VECTOR_DB_FILE.read_text(encoding="utf-8"))

    # Isolamento estrito de rede / API Gemini
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(banco_vetorial, "sincronizar_banco_vetorial", sincronizador_que_mantem_corrompido)

    rel = executar_pipeline_retreino(
        banco_aprovado_path=paths["aprovado"],
        banco_vetorial_path=paths["vetorial"],
        golden_path=paths["golden"],
        baseline_path=paths["baseline"],
        relatorio_path=paths["relatorio"],
        hoje=date(2026, 12, 8),
        validar_base_oficial=False,
    )

    assert rel["status"] == "bloqueado"
    assert rel["aprovado"] is False
    assert rel["promovido"] is False
    assert rel["rollback_aplicado"] is True
    assert rel["gates"]["invariantes"]["vetores_invalidos"] >= 1
    assert paths["aprovado"].read_text(encoding="utf-8") == aprovado_antes
    assert paths["vetorial"].read_text(encoding="utf-8") == vetorial_antes

    # Verifica também que a CLI devolve código de saída != 0 sem acessar rede
    exit_code = main_retreino(
        [
            "--banco-aprovado",
            str(paths["aprovado"]),
            "--banco-vetorial",
            str(paths["vetorial"]),
            "--golden",
            str(paths["golden"]),
            "--baseline",
            str(paths["baseline"]),
            "--relatorio",
            str(paths["relatorio"]),
            "--pular-base-oficial",
            "--dry-run",
        ]
    )
    assert exit_code == 1


def test_ra_invalida_nao_lanca_excecao_e_gera_relatorio_rollback(tmp_path):
    paths = _criar_fixture_staging(tmp_path)
    ap = json.loads(paths["aprovado"].read_text(encoding="utf-8"))
    ap[0]["regiao_administrativa"] = "Região Inexistente XYZ"
    paths["aprovado"].write_text(json.dumps(ap, ensure_ascii=False, indent=2), encoding="utf-8")

    rel = executar_pipeline_retreino(
        banco_aprovado_path=paths["aprovado"],
        banco_vetorial_path=paths["vetorial"],
        golden_path=paths["golden"],
        baseline_path=paths["baseline"],
        relatorio_path=paths["relatorio"],
        hoje=date(2026, 12, 8),
        validar_base_oficial=False,
        sincronizador=_sincronizador_mock,
    )

    assert rel["status"] == "bloqueado"
    assert rel["aprovado"] is False
    assert rel["rollback_aplicado"] is True
    assert rel["gates"]["invariantes"]["sem_ra_valida"] == 1
    assert paths["relatorio"].exists()


def test_invariantes_detectam_fora_do_df_vetor_orfao_e_degeneracao():
    aprovados = [
        {"id": "a", "regiao_administrativa": "Asa Sul", "lat": 0.0, "lng": 0.0},
        {"id": "b", "regiao_administrativa": "Asa Norte", "lat": -15.779, "lng": -47.882},
    ]
    # Mesmo vetor para ambos (degeneração) + vetor órfão "c"
    vetoriais = [
        {"id": "a", "embedding_vector": _vetor_valido(0)},
        {"id": "b", "embedding_vector": _vetor_valido(0)},
        {"id": "c", "embedding_vector": _vetor_valido(0)},
    ]

    res = validar_invariantes_base(aprovados, vetoriais, min_lugares=2)
    assert res["aprovado"] is False
    assert res["fora_do_df"] == 1
    assert res["vetores_orfaos"] == 1
    assert res["embeddings_degenerados"] is True


def test_invariantes_e_regressao_golden_na_base_real():
    aprovados = json.loads(BANCO_APROVADO_PADRAO.read_text(encoding="utf-8"))
    vetoriais = json.loads(BANCO_VETORIAL_PADRAO.read_text(encoding="utf-8"))
    baseline_cfg = json.loads(BASELINE_DRIFT_PADRAO.read_text(encoding="utf-8"))

    # Margem compatível com expurgo de expirados (não trava exatamente em 289)
    min_lugares = _resolver_min_lugares(baseline_cfg)
    assert min_lugares < len(aprovados)

    _, res_esquema = filtrar_expirados_e_validar_esquema(aprovados, hoje=date(2026, 12, 8))
    assert res_esquema["aprovado"] is True
    # Pós-expurgo #171 a base real não tem expirados por texto (a sensibilidade
    # do detector é travada pelos casos escritos de paridade acima).
    assert res_esquema["expirados_horario_detectados"] == 0

    res_inv = validar_invariantes_base(aprovados, vetoriais, min_lugares=min_lugares)
    assert res_inv["aprovado"] is True
    assert res_inv["sem_coordenadas"] == 0
    assert res_inv["fora_do_df"] == 0
    assert res_inv["sem_ra_valida"] == 0
    assert res_inv["vetores_invalidos"] == 0
    assert res_inv["ids_sem_vetor"] == 0
    assert res_inv["vetores_orfaos"] == 0
    assert res_inv["embeddings_degenerados"] is False

    res_reg = avaliar_regressao_golden(
        aprovados,
        golden_path=GOLDEN_DATASET_PADRAO,
        baseline_path=BASELINE_DRIFT_PADRAO,
    )
    assert res_reg["retriever"] == "src.rag.busca_lexica"
    assert res_reg["aprovado"] is True
    assert res_reg["recall_at_3"] >= res_reg["limiar_minimo"]
    assert res_reg["mrr"] >= res_reg["limiar_minimo_mrr"]


def _expirado_pelo_checar_drift(registro, hoje):
    """(expirado?, última data válida) pelo critério de `eval/checar_drift.py`."""
    ultima, _origem = _validade_do_lugar(registro, hoje)
    return (ultima is not None and ultima < hoje), ultima


def test_paridade_detectores_expiracao_casos_escritos():
    """Pipeline e checar_drift concordam nos casos que motivaram a correção (#171).

    Caso divergente original: "Somente até o final de julho" gera
    `datas=set()` + `valido_ate` passado — só o `valido_ate` denuncia a expiração.
    """
    hoje = date(2026, 12, 11)
    casos = [
        # (registro, expirado esperado, última data válida esperada)
        (
            {"id": "casa", "ano_mes": "2026-06", "horario_funcionamento": "Somente até o final de julho"},
            True,
            date(2026, 7, 31),
        ),
        (
            {"id": "vale", "ano_mes": "2026-10", "horario_funcionamento": "Estreia dia 6 de novembro"},
            True,
            date(2026, 11, 6),
        ),
        (
            {"id": "futuro", "ano_mes": "2026-10", "horario_funcionamento": "Estreia dia 6 de novembro"},
            False,
            date(2026, 11, 6),
        ),
        (
            {"id": "permanente", "horario_funcionamento": "Terça a domingo, das 18h às 23h"},
            False,
            None,
        ),
        (
            {"id": "sem_horario", "horario_funcionamento": "Consultar no local"},
            False,
            None,
        ),
    ]
    refs = [hoje, hoje, date(2026, 10, 1), hoje, hoje]
    for (registro, expirado_esperado, ultima_esperada), ref in zip(casos, refs, strict=True):
        expirado_drift, ultima_drift = _expirado_pelo_checar_drift(registro, ref)
        assert expirado_drift is expirado_esperado, registro["id"]
        assert ultima_drift == ultima_esperada, registro["id"]

        detectado = _detectar_expiracao_horario(registro, ref)
        assert (detectado is not None) is expirado_esperado, registro["id"]
        assert detectado == (ultima_esperada if expirado_esperado else None), registro["id"]

    # E o expurgo por texto do pipeline remove o caso só-via-`valido_ate`.
    ativos, resumo = filtrar_expirados_e_validar_esquema(
        [casos[0][0]], hoje=hoje, remover_expirados_texto=True
    )
    assert ativos == []
    assert resumo["expirados_horario_detectados"] == 1
    assert resumo["expirados_ids"] == ["casa"]


def test_paridade_detectores_expiracao_na_base_real():
    """Sobre a base real versionada, os dois detectores concordam em todos os registros."""
    hoje = date(2026, 12, 11)
    aprovados = json.loads(BANCO_APROVADO_PADRAO.read_text(encoding="utf-8"))
    assert aprovados, "base real vazia não exercita a paridade"

    divergentes = []
    for registro in aprovados:
        expirado_drift, ultima_drift = _expirado_pelo_checar_drift(registro, hoje)
        detectado = _detectar_expiracao_horario(registro, hoje)
        if (detectado is not None) != expirado_drift or (
            expirado_drift and detectado != ultima_drift
        ):
            divergentes.append(registro.get("id"))
    assert divergentes == [], f"detectores divergentes em: {divergentes}"
