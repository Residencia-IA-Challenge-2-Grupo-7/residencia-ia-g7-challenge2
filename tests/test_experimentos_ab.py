"""Testes unitários e de integração do teste A/B determinístico por sala (Issue #161)."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import pytest

from src.main import app
from src.salas.experimentos import (
    EXPERIMENTO_AB_BUSCA,
    EXPERIMENTO_DESLIGADO,
    VARIANTE_CONTROLE_A,
    VARIANTE_PADRAO,
    VARIANTE_TRATAMENTO_B,
    RegistroMetricasExperimento,
    atribuir_variante,
    bucket_sala,
    metricas_experimentos,
    resolver_busca_variante,
    resolver_experimento_sala,
)
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria


@pytest.fixture(autouse=True)
def _limpar_metricas_e_env(monkeypatch):
    metricas_experimentos.resetar()
    monkeypatch.delenv("EXPERIMENTO_ATIVO", raising=False)
    monkeypatch.delenv("EXPERIMENTO_PERCENTUAL_B", raising=False)
    yield
    metricas_experimentos.resetar()


def test_atribuir_variante_deterministico_por_codigo_sala(monkeypatch):
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "50")

    for codigo in ("SALA-001", "BEIRUTE-DF", "SEXTA-99", "ANO-NOVO"):
        primeira = atribuir_variante(codigo)
        assert primeira in (VARIANTE_CONTROLE_A, VARIANTE_TRATAMENTO_B)
        # Mesma sala, inclusive com variações de maiúsculas/espaços, cai sempre no mesmo braço
        assert atribuir_variante(codigo) == primeira
        assert atribuir_variante(f"  {codigo.lower()}  ") == primeira
        assert bucket_sala(codigo) == bucket_sala(codigo.lower())


def test_distribuicao_aproximada_20_e_50_por_cento(monkeypatch):
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    codigos = [f"SALA-{i:04d}" for i in range(1000)]

    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "20")
    qtd_b_20 = sum(1 for c in codigos if atribuir_variante(c) == VARIANTE_TRATAMENTO_B)
    assert 150 <= qtd_b_20 <= 250, f"Esperado ~200 (20%), obtido {qtd_b_20}"

    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "50")
    qtd_b_50 = sum(1 for c in codigos if atribuir_variante(c) == VARIANTE_TRATAMENTO_B)
    assert 440 <= qtd_b_50 <= 560, f"Esperado ~500 (50%), obtido {qtd_b_50}"


def test_experimento_desligado_preserva_retrocompatibilidade(monkeypatch):
    # Sem env vars: padrão é desligado
    atrib = resolver_experimento_sala("SALA-XYZ")
    assert atrib.experimento_ativo == EXPERIMENTO_DESLIGADO
    assert atrib.variante == VARIANTE_PADRAO
    assert atrib.busca is None
    assert atrib.percentual_b == 0

    # Mesmo com percentual B preenchido, desligado prevalece
    monkeypatch.setenv("EXPERIMENTO_ATIVO", "desligado")
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "80")
    assert atribuir_variante("SALA-XYZ") == VARIANTE_PADRAO
    assert resolver_busca_variante(VARIANTE_PADRAO) is None


def test_rollback_imediato_via_env_vars(monkeypatch):
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "100")
    codigos = [f"RB-{i:03d}" for i in range(50)]
    assert all(atribuir_variante(c) == VARIANTE_TRATAMENTO_B for c in codigos)

    # Rollback imediato 1: percentual_b = 0 -> 100% controle_A (busca léxica)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "0")
    assert all(atribuir_variante(c) == VARIANTE_CONTROLE_A for c in codigos)
    assert resolver_busca_variante(VARIANTE_CONTROLE_A) == "lexica"

    # Rollback imediato 2: EXPERIMENTO_ATIVO = desligado -> 100% padrao
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_DESLIGADO)
    assert all(atribuir_variante(c) == VARIANTE_PADRAO for c in codigos)


def test_registro_metricas_calcula_percentis_taxas_e_votos():
    reg = RegistroMetricasExperimento()
    reg.registrar_execucao("S1", VARIANTE_CONTROLE_A, latencia_ms=100.0, fallback=False, qtd_sugestoes=3, custo_usd=0.002)
    reg.registrar_execucao("S2", VARIANTE_CONTROLE_A, latencia_ms=300.0, fallback=True, qtd_sugestoes=0, custo_usd=0.004)
    reg.registrar_voto("S1")

    reg.registrar_execucao("S3", VARIANTE_TRATAMENTO_B, latencia_ms=150.0, fallback=False, qtd_sugestoes=4, custo_usd=0.003)
    reg.registrar_voto("S3")
    reg.registrar_voto("S3")

    snap = reg.snapshot()
    va = snap["variantes"][VARIANTE_CONTROLE_A]
    vb = snap["variantes"][VARIANTE_TRATAMENTO_B]

    assert va["execucoes"] == 2
    assert va["latencia_p50_ms"] == 100.0
    assert va["latencia_p95_ms"] == 300.0
    assert va["taxa_fallback"] == 0.5
    assert va["taxa_zero_sugestoes"] == 0.5
    assert va["custo_medio_usd"] == 0.003
    assert va["salas_com_voto"] == 1
    assert va["taxa_votos"] == 0.5

    assert vb["execucoes"] == 1
    assert vb["taxa_fallback"] == 0.0
    assert vb["taxa_zero_sugestoes"] == 0.0
    assert vb["total_votos"] == 2
    assert vb["salas_com_voto"] == 1
    assert vb["taxa_votos"] == 1.0


def _criar_sala_pronta(gerenciador: GerenciadorSalas) -> tuple[str, str, str, str]:
    sala, tok_org = gerenciador.criar_sala("Rolê A/B", "Rafaela", True)
    codigo = sala.codigo

    p1, tok1 = gerenciador.entrar(
        codigo,
        "Rafaela",
        True,
        origem="Asa Norte",
        horarios="Sexta depois das 19h",
        teto="80",
        preferencias="Barzinho calmo",
    )
    gerenciador.confirmar(codigo, p1.id, tok1)

    p2, tok2 = gerenciador.entrar(
        codigo,
        "Bia",
        True,
        origem="Asa Sul",
        horarios="Sexta depois das 19h",
        teto="90",
        preferencias="Bar ou café",
    )
    gerenciador.confirmar(codigo, p2.id, tok2)
    return codigo, tok_org, p1.id, tok1


def test_integracao_gerar_sugestoes_votar_e_endpoint_metrics(monkeypatch):
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "1")
    monkeypatch.setenv("OFFLINE", "1")
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "100")  # força tratamento_B -> busca="vetorial"

    g = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 8, 15, 0),
        incluir_base_aberta=False,
    )
    codigo, tok_org, pid1, tok1 = _criar_sala_pronta(g)

    chamadas_executar: list[dict] = []

    def fake_executar(cofre, cliente, *, busca=None, thread_id="sala", incluir_base_aberta=False, metadados_experimento=None):
        chamadas_executar.append(
            {
                "busca": busca,
                "thread_id": thread_id,
                "metadados_experimento": metadados_experimento,
            }
        )
        # Retorna sem cartões para acionar fallback determinístico e validar contabilização de fallback
        return {"resultado_final_cartoes": [], "trace_url": "https://cloud.langfuse.com/trace/mock-b", "metricas_llm": {"custo_usd": 0.0012}}

    with patch("src.salas.gerenciador_salas.executar", side_effect=fake_executar):
        painel = g.gerar_sugestoes(codigo, tok_org)

    assert len(chamadas_executar) == 1
    assert chamadas_executar[0]["busca"] == "vetorial"
    assert chamadas_executar[0]["metadados_experimento"] == {
        "experimento_ativo": EXPERIMENTO_AB_BUSCA,
        "experimento_variante": VARIANTE_TRATAMENTO_B,
    }
    assert painel["sugestoes"]

    # Participante vota em uma opção -> incrementa conversão da variante B
    primeira_opcao = painel["sugestoes"][0]["id"]
    g.votar(codigo, pid1, tok1, [primeira_opcao])

    client = TestClient(app)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["experimento_ativo"] == EXPERIMENTO_AB_BUSCA
    assert body["percentual_b"] == 100
    vb = body["variantes"][VARIANTE_TRATAMENTO_B]
    assert vb["execucoes"] == 1
    assert vb["fallbacks"] == 1
    assert vb["taxa_fallback"] == 1.0
    assert vb["custo_medio_usd"] == pytest.approx(0.0012, rel=1e-4)
    assert vb["total_votos"] == 1
    assert vb["taxa_votos"] == 1.0
    assert body["criterios_decisao"]["latencia_p95_sla_ms"] == 60000.0


def test_nao_contamina_metricas_quando_multiagente_desligado(monkeypatch):
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "0")
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "100")

    g = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 8, 15, 0),
        incluir_base_aberta=False,
    )
    codigo, tok_org, pid1, tok1 = _criar_sala_pronta(g)

    painel = g.gerar_sugestoes(codigo, tok_org)
    assert painel["sugestoes"]
    g.votar(codigo, pid1, tok1, [painel["sugestoes"][0]["id"]])

    snap = metricas_experimentos.snapshot()
    for variante in (VARIANTE_CONTROLE_A, VARIANTE_TRATAMENTO_B, VARIANTE_PADRAO):
        assert snap["variantes"][variante]["execucoes"] == 0
        assert snap["variantes"][variante]["total_votos"] == 0


def test_nao_contamina_metricas_quando_nao_ha_janela_comum(monkeypatch):
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "1")
    monkeypatch.setenv("EXPERIMENTO_ATIVO", EXPERIMENTO_AB_BUSCA)
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "100")

    g = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 8, 15, 0),
        incluir_base_aberta=False,
    )
    sala, tok_org = g.criar_sala("Sem Janela", "Rafaela", True)
    p1, tok1 = g.entrar(
        sala.codigo,
        "Rafaela",
        True,
        origem="Asa Norte",
        horarios="Sexta das 18h às 20h",
        teto="80",
        preferencias="Bar",
    )
    g.confirmar(sala.codigo, p1.id, tok1)
    p2, tok2 = g.entrar(
        sala.codigo,
        "Bia",
        True,
        origem="Asa Sul",
        horarios="Domingo das 09h às 11h",
        teto="80",
        preferencias="Bar",
    )
    g.confirmar(sala.codigo, p2.id, tok2)

    painel = g.gerar_sugestoes(sala.codigo, tok_org)
    assert painel["sugestoes"] == []

    snap = metricas_experimentos.snapshot()
    for variante in (VARIANTE_CONTROLE_A, VARIANTE_TRATAMENTO_B, VARIANTE_PADRAO):
        assert snap["variantes"][variante]["execucoes"] == 0
        assert snap["variantes"][variante]["zero_sugestoes"] == 0


def test_registrar_span_agente_usa_apenas_api_valida_do_langfuse_v5():
    from langfuse import Langfuse
    from src.telemetria.langfuse_agentes import registrar_span_agente

    fake_span = MagicMock()
    fake_span.is_recording.return_value = True
    fake_client = MagicMock(spec=Langfuse)

    with (
        patch("opentelemetry.trace.get_current_span", return_value=fake_span),
        patch("langfuse.get_client", return_value=fake_client),
    ):
        registrar_span_agente(
            "grafo_sala_multiagente",
            {"membros": 2},
            None,
            experimento_ativo=EXPERIMENTO_AB_BUSCA,
            experimento_variante=VARIANTE_CONTROLE_A,
            experimento_busca="lexica",
        )

    fake_client.update_current_span.assert_called_once()
    span_meta = fake_client.update_current_span.call_args.kwargs["metadata"]
    assert span_meta["experimento_ativo"] == EXPERIMENTO_AB_BUSCA
    assert span_meta["experimento_variante"] == VARIANTE_CONTROLE_A
    assert span_meta["experimento_busca"] == "lexica"


def test_executar_grafo_propaga_metadados_e_tags_via_propagate_attributes():
    from contextlib import nullcontext
    from src.orquestracao.grafo import cofre_dos_dados, executar
    from src.orquestracao.llm import ClienteLLM

    cofre = cofre_dos_dados(
        {
            "codigo": "PROP-01",
            "agora": datetime(2026, 12, 8, 15, 0),
            "membros": [
                {"nome": "Rafa", "origem": "Asa Norte", "horarios": "Sexta das 19h às 23h", "teto": "90", "preferencias": "Bar"},
                {"nome": "Bia", "origem": "Asa Sul", "horarios": "Sexta das 19h às 23h", "teto": "90", "preferencias": "Bar"},
            ],
        },
        lugares=[],
    )
    cliente = ClienteLLM(offline=True)

    with patch("langfuse.propagate_attributes", return_value=nullcontext()) as mock_prop:
        executar(
            cofre,
            cliente,
            busca="lexica",
            thread_id="PROP-01",
            incluir_base_aberta=False,
            metadados_experimento={
                "experimento_ativo": EXPERIMENTO_AB_BUSCA,
                "experimento_variante": VARIANTE_CONTROLE_A,
            },
        )

    mock_prop.assert_called_once()
    kwargs = mock_prop.call_args.kwargs
    assert kwargs["session_id"] == "sala:PROP-01"
    assert kwargs["metadata"]["experimento_ativo"] == EXPERIMENTO_AB_BUSCA
    assert kwargs["metadata"]["experimento_variante"] == VARIANTE_CONTROLE_A
    assert kwargs["metadata"]["experimento_busca"] == "lexica"
    assert f"exp:{EXPERIMENTO_AB_BUSCA}" in kwargs["tags"]
    assert f"variante:{VARIANTE_CONTROLE_A}" in kwargs["tags"]
