"""Testes unitários e de integração para métricas operacionais, SLOs e monitoramento (Issue #159)."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
import yaml

from eval.checar_drift import avaliar_input_feedback_drift, carregar_baseline
from scripts import checar_producao
from src.orquestracao.contratos import Consulta
from src.orquestracao import ferramentas
from src.main import app
from src.salas.experimentos import metricas_experimentos
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria
from src.telemetria.metricas_operacionais import (
    ColetorMetricasOperacionais,
    metricas_operacionais,
)


@pytest.fixture(autouse=True)
def _limpar_coletores():
    metricas_operacionais.resetar()
    metricas_experimentos.resetar()
    yield
    metricas_operacionais.resetar()
    metricas_experimentos.resetar()


def test_calculo_p50_p95_e_contadores_http():
    coletor = ColetorMetricasOperacionais()
    for i in range(1, 21):
        status = 200 if i <= 18 else (404 if i == 19 else 500)
        coletor.registrar_requisicao_http(status, float(i * 10))

    snap = coletor.snapshot()
    assert snap["http"]["total_requisicoes"] == 20
    assert snap["http"]["status_2xx"] == 18
    assert snap["http"]["status_4xx"] == 1
    assert snap["http"]["status_5xx"] == 1
    assert snap["http"]["taxa_erro_5xx"] == pytest.approx(0.05)
    assert snap["http"]["latencia_p50_ms"] == 100.0
    assert snap["http"]["latencia_p95_ms"] == 190.0
    assert snap["slis"]["http_latencia_p50_ms"] == 100.0
    assert snap["slis"]["http_latencia_p95_ms"] == 190.0
    # 5% exato não ultrapassa o limiar > 5%
    assert snap["status"] == "ok"


def test_taxas_fallback_multiagente_rag_vetos_e_custo_janela_24h():
    tempo = [1000.0]
    coletor = ColetorMetricasOperacionais(relogio_monotonico=lambda: tempo[0])

    # 3 execuções multiagente: 2 ok + 1 fallback; 1 execução regras direto; 1 com 0 sugestões
    coletor.registrar_geracao_sugestoes(
        duracao_ms=12000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=3, custo_usd=0.002
    )
    coletor.registrar_geracao_sugestoes(
        duracao_ms=24000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=2, custo_usd=0.003
    )
    coletor.registrar_geracao_sugestoes(
        duracao_ms=41000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=0.001
    )
    coletor.registrar_geracao_sugestoes(
        duracao_ms=500.0, tentou_multiagente=False, houve_fallback=False, qtd_sugestoes=3, custo_usd=0.0
    )

    # Busca RAG: 3 vetoriais ok, 1 fallback léxico, 2 léxicas diretas (não entram no denominador vetorial)
    for _ in range(3):
        coletor.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="vetorial", custo_usd=0.0005)
    coletor.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="lexica", custo_usd=0.0)
    for _ in range(2):
        coletor.registrar_busca_rag(busca_solicitada="lexica", busca_executada="lexica", custo_usd=0.0)

    # Agente 3: motivo desconhecido com texto arbitrário deve ser reduzido para "outro" (zero PII)
    coletor.registrar_validacao_agente3(
        candidatos_avaliados=10,
        vetos_por_motivo={"orcamento": 2, "horario": 1, "texto_sensivel_joao_sqs308": 1},
        derrubados_juiz=1,
    )
    coletor.registrar_reprovacao_texto(2)

    snap = coletor.snapshot()
    assert snap["geracao_sugestoes"]["total_execucoes"] == 4
    assert snap["geracao_sugestoes"]["multiagente"] == 2
    assert snap["geracao_sugestoes"]["fallback_regras"] == 1
    assert snap["geracao_sugestoes"]["motor_regras_direto"] == 1
    assert snap["geracao_sugestoes"]["taxa_fallback_multiagente"] == pytest.approx(1 / 3, abs=1e-4)
    assert snap["geracao_sugestoes"]["taxa_zero_sugestoes"] == pytest.approx(0.25)
    assert snap["rag"]["taxa_fallback_lexico"] == pytest.approx(0.25)
    assert snap["validacao_agente3"]["avaliacoes_total"] == 10
    assert snap["validacao_agente3"]["vetos_total"] == 5
    assert snap["validacao_agente3"]["taxa_vetos_agente3"] == pytest.approx(0.5)
    assert snap["validacao_agente3"]["vetos_por_motivo"]["outro"] == 1
    # ADR 0030: a chave "deslocamento" fica no conjunto canônico (série histórica), zerada sem novos vetos.
    assert snap["validacao_agente3"]["vetos_por_motivo"]["deslocamento"] == 0
    assert "texto" not in snap["validacao_agente3"]["vetos_por_motivo"]
    assert sum(snap["validacao_agente3"]["vetos_por_motivo"].values()) == snap["validacao_agente3"]["vetos_total"]
    assert snap["validacao_agente3"]["reprovacoes_texto_total"] == 2
    assert "joao" not in json.dumps(snap).lower()

    # Custo acumulado e poda da janela de 24 h
    assert snap["custo_llm"]["custo_total_usd"] == pytest.approx(0.0075, rel=1e-4)
    assert snap["custo_llm"]["custo_diario_usd"] == pytest.approx(0.0075, rel=1e-4)

    # Avança > 24 h e registra novo custo pequeno: janela 24 h deve refletir apenas o novo evento
    tempo[0] += 86_500.0
    coletor.registrar_custo_llm(0.001)
    snap_depois = coletor.snapshot()
    assert snap_depois["custo_llm"]["custo_total_usd"] == pytest.approx(0.0085, rel=1e-4)
    assert snap_depois["custo_llm"]["custo_diario_usd"] == pytest.approx(0.001, rel=1e-4)


def test_avaliacao_slos_e_configuracao_via_env(monkeypatch):
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_5XX", "0.05")
    monkeypatch.setenv("SLO_MAX_LATENCIA_P95_GERACAO_MS", "60000")
    monkeypatch.setenv("SLO_MAX_TAXA_FALLBACK_MULTIAGENTE", "0.30")
    monkeypatch.setenv("SLO_MAX_TAXA_FALLBACK_LEXICO", "0.30")
    monkeypatch.setenv("SLO_MAX_TAXA_ZERO_SUGESTOES", "0.40")
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_JUIZ", "0.20")
    monkeypatch.setenv("SLO_MAX_CUSTO_DIARIO_USD", "1.00")
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "1")

    coletor = ColetorMetricasOperacionais()
    coletor.registrar_requisicao_http(500, 120.0)
    coletor.registrar_geracao_sugestoes(
        duracao_ms=65000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=1.25
    )
    coletor.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="lexica", custo_usd=0.0)
    coletor.registrar_avaliacao_juiz(sucesso=False, tipo_erro="http_404")

    snap = coletor.snapshot()
    assert snap["status"] == "alerta"
    codigos = {a["codigo"] for a in snap["alertas"]}
    assert codigos == {
        "slo_erro_5xx",
        "slo_latencia_p95_geracao",
        "slo_fallback_multiagente",
        "slo_fallback_lexico",
        "slo_zero_sugestoes",
        "slo_erro_juiz",
        "slo_custo_diario_usd",
    }


def test_metricas_juiz_contadores_categorias_e_slo_erro_juiz(monkeypatch):
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_JUIZ", "0.20")
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "5")
    coletor = ColetorMetricasOperacionais()

    coletor.registrar_avaliacao_juiz(sucesso=True)
    coletor.registrar_avaliacao_juiz(sucesso=True)
    coletor.registrar_avaliacao_juiz(sucesso=False, tipo_erro="http_404")
    coletor.registrar_avaliacao_juiz(sucesso=False, tipo_erro="json_invalido")

    # 4 amostras (< 5): expõe taxa 50%, mas ainda não dispara alerta
    snap_antes = coletor.snapshot()
    assert snap_antes["juiz"]["avaliacoes_total"] == 4
    assert snap_antes["juiz"]["sucessos_total"] == 2
    assert snap_antes["juiz"]["erros_total"] == 2
    assert snap_antes["juiz"]["taxa_erro_juiz"] == pytest.approx(0.5)
    assert snap_antes["juiz"]["erros_por_tipo"]["http_404"] == 1
    assert snap_antes["juiz"]["erros_por_tipo"]["json_invalido"] == 1
    assert sum(snap_antes["juiz"]["erros_por_tipo"].values()) == snap_antes["juiz"]["erros_total"]
    assert snap_antes["alertas"] == []

    # 5ª amostra com categoria arbitrária contendo PII: normaliza para "outro" e dispara slo_erro_juiz
    coletor.registrar_avaliacao_juiz(sucesso=False, tipo_erro="erro_do_joao_asa_sul_teto_90")
    snap = coletor.snapshot()
    assert snap["juiz"]["avaliacoes_total"] == 5
    assert snap["juiz"]["erros_total"] == 3
    assert snap["juiz"]["erros_por_tipo"]["outro"] == 1
    assert sum(snap["juiz"]["erros_por_tipo"].values()) == snap["juiz"]["erros_total"]
    assert snap["slis"]["taxa_erro_juiz"] == pytest.approx(0.6)
    assert snap["slis"]["erros_juiz_total"] == 3
    assert "joao" not in json.dumps(snap).lower()
    assert any(a["codigo"] == "slo_erro_juiz" and a["severidade"] == "alta" for a in snap["alertas"])


def test_metricas_juiz_pulados_separados_sem_inflar_taxa_e_status_legivel(monkeypatch):
    """Issue #225: pulos (sem tentativa) não inflam avaliacoes_total/taxa_erro_juiz,
    mas deixam o slo_erro_juiz legível quando há 0 tentativas."""
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_JUIZ", "0.20")
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "5")
    coletor = ColetorMetricasOperacionais()

    coletor.registrar_pulo_juiz("sem_cartoes")
    coletor.registrar_pulo_juiz("sem_cartoes")
    coletor.registrar_pulo_juiz("deadline")
    coletor.registrar_pulo_juiz("llm_indisponivel")
    # Motivo arbitrário com PII: normaliza para "outro", nunca chega ao /metrics
    coletor.registrar_pulo_juiz("motivo_do_joao_teto_90")

    snap = coletor.snapshot()
    assert snap["juiz"]["avaliacoes_total"] == 0
    assert snap["juiz"]["sucessos_total"] == 0
    assert snap["juiz"]["erros_total"] == 0
    assert snap["juiz"]["taxa_erro_juiz"] == 0.0
    assert snap["slis"]["taxa_erro_juiz"] == 0.0
    assert snap["slis"]["erros_juiz_total"] == 0
    assert sum(snap["juiz"]["erros_por_tipo"].values()) == snap["juiz"]["erros_total"] == 0

    assert snap["juiz"]["pulados_total"] == 5
    assert snap["juiz"]["pulados_por_motivo"]["sem_cartoes"] == 2
    assert snap["juiz"]["pulados_por_motivo"]["deadline"] == 1
    assert snap["juiz"]["pulados_por_motivo"]["llm_indisponivel"] == 1
    assert snap["juiz"]["pulados_por_motivo"]["outro"] == 1
    assert sum(snap["juiz"]["pulados_por_motivo"].values()) == snap["juiz"]["pulados_total"]
    assert snap["slis"]["juiz_pulados_total"] == 5
    assert "joao" not in json.dumps(snap).lower()
    assert snap["alertas"] == []

    # Status do SLO legível com 0 tentativas + pulos: não avaliado, mas explica o zero
    st = snap["slos_status"]["slo_erro_juiz"]
    assert st["avaliado"] is False
    assert st["em_alerta"] is False
    assert st["amostras_atuais"] == 0
    assert st["amostras_pendentes"] == 5
    assert st["pulados_total"] == 5
    assert st["pulados_por_motivo"]["deadline"] == 1
    assert "0 tentativas" in st["leitura"]
    assert "5 avaliações puladas" in st["leitura"]

    # Uma tentativa real não muda os pulos nem é inflada por eles
    coletor.registrar_avaliacao_juiz(sucesso=True)
    snap2 = coletor.snapshot()
    assert snap2["juiz"]["avaliacoes_total"] == 1
    assert snap2["juiz"]["taxa_erro_juiz"] == 0.0
    assert snap2["juiz"]["pulados_total"] == 5
    assert "1 tentativas" in snap2["slos_status"]["slo_erro_juiz"]["leitura"]


def test_metricas_juiz_pulados_persistem_e_estado_legado_hidrata_zero():
    """Issue #225 + #193: pulos sobrevivem ao cold start; estado antigo sem as
    chaves novas hidrata com zero (retrocompatível)."""

    class _RepoMemoria:
        modo = "sqlite"

        def __init__(self, registro=None):
            self.registro_salvo = registro
            self.salvos: list[dict] = []

        def carregar(self, chave: str):
            return self.registro_salvo

        def salvar(self, chave: str, janela_desde: str, estado: dict) -> None:
            self.salvos.append(dict(estado))
            self.registro_salvo = {"janela_desde": janela_desde, "estado": dict(estado)}

    # Estado legado (antes da #225): sem juiz_pulados_* -> zero, sem erro
    repo_legado = _RepoMemoria(
        {"janela_desde": "2026-12-10T10:00:00+00:00", "estado": {"juiz_avaliacoes_total": 3}}
    )
    c_legado = ColetorMetricasOperacionais(persistencia=repo_legado)
    snap_legado = c_legado.snapshot()
    assert snap_legado["juiz"]["avaliacoes_total"] == 3
    assert snap_legado["juiz"]["pulados_total"] == 0
    assert sum(snap_legado["juiz"]["pulados_por_motivo"].values()) == 0

    repo = _RepoMemoria()
    c1 = ColetorMetricasOperacionais(persistencia=repo)
    c1.registrar_pulo_juiz("deadline")
    c1.registrar_pulo_juiz("sem_cartoes")
    c1.registrar_avaliacao_juiz(sucesso=False, tipo_erro="http_404")
    assert c1.persistir(forcar=True) is True
    assert repo.salvos[-1]["juiz_pulados_total"] == 2
    assert repo.salvos[-1]["juiz_pulados_por_motivo"]["deadline"] == 1

    # Novo processo (cold start): hidrata tentativas e pulos do estado persistido
    c2 = ColetorMetricasOperacionais(persistencia=repo)
    snap2 = c2.snapshot()
    assert snap2["juiz"]["avaliacoes_total"] == 1
    assert snap2["juiz"]["erros_total"] == 1
    assert snap2["juiz"]["pulados_total"] == 2
    assert snap2["juiz"]["pulados_por_motivo"]["sem_cartoes"] == 1
    assert snap2["slos_status"]["slo_erro_juiz"]["pulados_total"] == 2


def test_default_min_amostras_taxa_evita_falso_positivo_em_cold_start(monkeypatch):
    monkeypatch.delenv("SLO_MIN_AMOSTRAS_TAXA", raising=False)
    coletor = ColetorMetricasOperacionais()
    coletor.registrar_requisicao_http(500, 100.0)
    coletor.registrar_geracao_sugestoes(
        duracao_ms=5000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=0.01
    )
    coletor.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="lexica")

    snap = coletor.snapshot()
    assert snap["slos"]["min_amostras_taxa"] == 5
    # Taxas individuais são 1.0, mas volume < 5 amostras não dispara alerta de taxa
    assert snap["slis"]["taxa_erro_5xx"] == 1.0
    assert snap["status"] == "ok"
    assert snap["alertas"] == []


def test_endpoint_metrics_http_retrocompatibilidade_ab_e_zero_pii_rnf02(monkeypatch):
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "1")
    monkeypatch.setenv("OFFLINE", "1")
    monkeypatch.setenv("EXPERIMENTO_ATIVO", "ab_busca")
    monkeypatch.setenv("EXPERIMENTO_PERCENTUAL_B", "100")

    g = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 8, 15, 0),
        incluir_base_aberta=False,
    )
    sala, tok_org = g.criar_sala("Aniversário Secreto Cauan", "Cauan Segredo", True)
    p1, tok1 = g.entrar(
        sala.codigo,
        "Cauan Segredo",
        True,
        origem="SQS 308 Asa Sul",
        horarios="Sexta das 19h às 23h",
        teto="87",
        preferencias="Bar calmo, sou vegetariano, privado@teste.com",
    )
    g.confirmar(sala.codigo, p1.id, tok1)
    p2, tok2 = g.entrar(
        sala.codigo,
        "Beatriz Privada",
        True,
        origem="QNM 18 Ceilândia",
        horarios="Sexta das 19h às 23h",
        teto="93",
        preferencias="Bar com comida boa, sem glúten",
    )
    g.confirmar(sala.codigo, p2.id, tok2)

    g.gerar_sugestoes(sala.codigo, tok_org)

    # Também exercita middleware HTTP (200 e 404)
    client = TestClient(app)
    assert client.get("/status").status_code == 200
    assert client.get("/rota-inexistente-para-404").status_code == 404

    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.json()

    # Retrocompatibilidade 100% com Issue #161 (teste A/B na raiz)
    assert body["experimento_ativo"] == "ab_busca"
    assert body["percentual_b"] == 100
    assert "variantes" in body
    assert "criterios_decisao" in body

    # Novos blocos operacionais (Issue #159)
    assert body["status"] in ("ok", "alerta")
    assert body["http"]["status_2xx"] >= 1
    assert body["http"]["status_4xx"] >= 1
    assert body["geracao_sugestoes"]["total_execucoes"] == 1
    assert body["slis"]["geracao_latencia_p95_ms"] >= 0.0
    assert "slos" in body

    # Auditoria estrita de ausência absoluta de PII (RNF-02)
    serializado = json.dumps(body, ensure_ascii=False).lower()
    termos_proibidos = [
        sala.codigo.lower(),
        "cauan",
        "segredo",
        "beatriz",
        "privada",
        "sqs 308",
        "qnm 18",
        "privado@teste.com",
        "vegetariano",
        "glúten",
        tok_org.lower(),
        tok1.lower(),
        tok2.lower(),
    ]
    for termo in termos_proibidos:
        assert termo not in serializado, f"Vazamento de PII detectado em /metrics: {termo!r}"


def test_hook_ferramentas_buscar_contabiliza_fallback_vetorial():
    lugar = {
        "id": "lug_1",
        "nome": "Bar da Esquina",
        "tipo_de_role": "Bar / Boteco / Pub",
        "regiao_administrativa": "Asa Norte",
        "vibes": ["Calmo"],
        "resumo_sensorial": "Ambiente tranquilo para conversar",
    }
    consulta = Consulta(texto="bar calmo", tipos_role=["comer_beber"], ras=["Asa Norte"], exigir=[])

    with patch("src.rag.busca_vetorial.similaridades", return_value=(None, {"erro": "sem chave"})):
        ferramentas.buscar(consulta, [lugar], busca="vetorial")

    snap = metricas_operacionais.snapshot()
    assert snap["rag"]["total_buscas"] == 1
    assert snap["rag"]["fallback_lexico"] == 1
    assert snap["rag"]["taxa_fallback_lexico"] == 1.0


def test_compatibilidade_metrics_com_detector_drift_issue_160():
    metricas_operacionais.registrar_requisicao_http(200, 30.0)
    metricas_operacionais.registrar_requisicao_http(500, 90.0)
    metricas_operacionais.registrar_geracao_sugestoes(
        duracao_ms=15000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=0.002
    )
    metricas_operacionais.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="lexica")

    payload_real = TestClient(app).get("/metrics").json()

    class _RespFake:
        status_code = 200

        def json(self):
            return payload_real

    class _SessaoFake:
        def get(self, url, timeout=10.0):
            return _RespFake()

    baseline = carregar_baseline()
    metricas, alertas = avaliar_input_feedback_drift(
        "https://app.example/metrics", baseline=baseline, sessao=_SessaoFake()
    )
    assert metricas["disponivel"] is True
    assert metricas["slis"]["taxa_erro_5xx"] == pytest.approx(0.5)
    assert metricas["slis"]["taxa_fallback_multiagente"] == pytest.approx(1.0)
    assert metricas["slis"]["taxa_fallback_lexico"] == pytest.approx(1.0)
    assert metricas["slis"]["taxa_zero_sugestoes"] == pytest.approx(1.0)
    codigos = {a["codigo"] for a in alertas}
    assert {"ops_drift:erro_5xx", "input_drift:fallback_multiagente", "input_drift:fallback_lexico", "feedback_drift:zero_sugestoes"}.issubset(codigos)


def test_checar_producao_saudavel_cold_start_alerta_e_simulacao(tmp_path: Path):
    chamadas_health = {"n": 0}

    class _Resp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    class _SessaoSaudavelComColdStart:
        def get(self, url: str, timeout: float = 25.0):
            if url.endswith("/health"):
                chamadas_health["n"] += 1
                if chamadas_health["n"] == 1:
                    return _Resp(503, {"status": "degraded", "motivos": ["cold_start"]})
                return _Resp(200, {"status": "healthy"})
            if url.endswith("/status"):
                return _Resp(200, {"status": "online", "versao": "abc1234", "ambiente": "producao"})
            return _Resp(
                200,
                {
                    "status": "ok",
                    "alertas": [],
                    "slis": {
                        "taxa_erro_5xx": 0.0,
                        "geracao_latencia_p95_ms": 22000.0,
                        "taxa_fallback_multiagente": 0.0,
                        "taxa_fallback_lexico": 0.0,
                        "taxa_zero_sugestoes": 0.0,
                        "custo_diario_usd": 0.05,
                    },
                },
            )

    rel_ok = checar_producao.avaliar_producao(
        "https://prod.example",
        sessao=_SessaoSaudavelComColdStart(),
        tentativas=2,
        espera_retry_s=0.0,
        dormir=lambda _: None,
    )
    assert chamadas_health["n"] == 2
    assert rel_ok["status"] == "ok"
    assert rel_ok["total_alertas"] == 0
    assert "SAUDÁVEL" in checar_producao.formatar_markdown(rel_ok)

    # Simulação de violação de limiar (critério de aceite #3 da Issue #159)
    chamadas_health["n"] = 1
    rel_sim = checar_producao.avaliar_producao(
        "https://prod.example",
        simular_alerta=True,
        sessao=_SessaoSaudavelComColdStart(),
        tentativas=2,
        espera_retry_s=0.0,
        dormir=lambda _: None,
    )
    assert rel_sim["status"] == "alerta"
    assert rel_sim["simulado"] is True
    assert any(a["codigo"] == "simulacao_violacao_slo" and a["simulado"] for a in rel_sim["alertas"])

    discord = checar_producao.formatar_payload_discord(
        rel_sim,
        issue_url="https://github.com/org/repo/issues/999",
        run_url="https://github.com/org/repo/actions/runs/123",
    )
    assert "[SIMULAÇÃO DE ALERTA]" in discord["content"]
    assert "issues/999" in discord["content"]
    assert len(discord["content"]) <= 1900

    # Produção degradada + violação de SLO -> exit code 2 via CLI main()
    class _SessaoDegradada:
        def get(self, url: str, timeout: float = 25.0):
            if url.endswith("/health"):
                return _Resp(503, {"status": "degraded", "motivos": ["supabase_desconectado"]})
            if url.endswith("/status"):
                return _Resp(200, {"status": "online", "versao": "abc1234", "ambiente": "producao"})
            return _Resp(
                200,
                {
                    "status": "alerta",
                    "alertas": [
                        {
                            "codigo": "slo_erro_5xx",
                            "severidade": "critica",
                            "mensagem": "Taxa de 5xx acima de 5%.",
                            "valor_atual": 0.2,
                            "limiar": 0.05,
                        }
                    ],
                    "slis": {"taxa_erro_5xx": 0.2},
                },
            )

    saida_json = tmp_path / "prod.json"
    saida_md = tmp_path / "prod.md"
    with patch("scripts.checar_producao.requests", _SessaoDegradada()):
        rc = checar_producao.main(
            [
                "--app-url",
                "https://prod.example",
                "--tentativas",
                "1",
                "--saida-json",
                str(saida_json),
                "--saida-md",
                str(saida_md),
            ]
        )
    assert rc == checar_producao.EXIT_ALERTA
    dados = json.loads(saida_json.read_text(encoding="utf-8"))
    assert {a["codigo"] for a in dados["alertas"]} >= {"prod_health_degradado", "slo_erro_5xx"}
    assert "ALERTA" in saida_md.read_text(encoding="utf-8")


def test_checar_producao_respeita_slos_do_servidor_e_fallback_legado():
    class _Resp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    # Cenário 1: servidor configurou SLO mais tolerante / min_amostras_taxa=5 e retornou status="ok", alertas=[]
    class _SessaoServidorAutoritativo:
        def get(self, url: str, timeout: float = 25.0):
            if url.endswith("/health"):
                return _Resp(200, {"status": "healthy"})
            if url.endswith("/status"):
                return _Resp(200, {"status": "online", "versao": "abc1234", "ambiente": "producao"})
            return _Resp(
                200,
                {
                    "status": "ok",
                    "alertas": [],
                    "slos": {"max_taxa_erro_5xx": 0.15, "min_amostras_taxa": 5},
                    "slis": {"taxa_erro_5xx": 1.0, "taxa_fallback_multiagente": 1.0},
                },
            )

    rel_srv = checar_producao.avaliar_producao(
        "https://prod.example",
        sessao=_SessaoServidorAutoritativo(),
        tentativas=1,
        espera_retry_s=0.0,
    )
    assert rel_srv["status"] == "ok"
    assert rel_srv["alertas"] == []
    assert rel_srv["limiares"]["max_taxa_erro_5xx"] == 0.15

    # Cenário 2: payload legado sem chave `alertas` -> aplica fallback local em `regras_locais`
    class _SessaoPayloadLegado:
        def get(self, url: str, timeout: float = 25.0):
            if url.endswith("/health"):
                return _Resp(200, {"status": "healthy"})
            if url.endswith("/status"):
                return _Resp(200, {"status": "online"})
            return _Resp(200, {"slis": {"taxa_erro_5xx": 0.25}})

    rel_leg = checar_producao.avaliar_producao(
        "https://prod.example",
        sessao=_SessaoPayloadLegado(),
        tentativas=1,
        espera_retry_s=0.0,
    )
    assert rel_leg["status"] == "alerta"
    assert any(a["codigo"] == "slo_erro_5xx" for a in rel_leg["alertas"])


def test_metrics_declara_janela_amostras_por_sli_e_slos_pendentes(monkeypatch):
    """Issue #193: /metrics declara janela_desde, amostras_por_sli e amostras pendentes por SLO."""
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "5")
    coletor = ColetorMetricasOperacionais()
    # Cenário real de 10/12: 50% de fallback (1/2), abaixo de min_amostras=5
    coletor.registrar_geracao_sugestoes(
        duracao_ms=15000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=3, custo_usd=0.002
    )
    coletor.registrar_geracao_sugestoes(
        duracao_ms=18000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=2, custo_usd=0.001
    )

    snap = coletor.snapshot()
    assert snap["janela_desde"]
    assert snap["janela_duracao_s"] >= 0.0
    assert snap["persistencia"] == {
        "modo": "memoria",
        "persistente": False,
        "sobrevive_reinicio": False,
    }
    assert snap["amostras_por_sli"]["taxa_fallback_multiagente"] == 2
    assert snap["amostras_por_sli"]["geracao_latencia_p95_ms"] == 2
    assert snap["amostras_por_sli"]["custo_diario_usd"] == 2

    st_fb = snap["slos_status"]["slo_fallback_multiagente"]
    assert st_fb["valor_atual"] == pytest.approx(0.5)
    assert st_fb["amostras_atuais"] == 2
    assert st_fb["min_amostras"] == 5
    assert st_fb["amostras_pendentes"] == 3
    assert st_fb["avaliado"] is False
    assert st_fb["em_alerta"] is False
    assert snap["alertas"] == []


def test_persistencia_sqlite_sobrevive_reinicio_cold_start_e_janela_24h(tmp_path: Path, monkeypatch):
    """Issue #193: contadores, janela_desde, custo_diario_usd e alertas sobrevivem a cold start/redeploy."""
    from src.db.supabase_client import RepositorioMetricasSQL, SupabaseClient

    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "5")
    monkeypatch.setenv("SLO_MAX_TAXA_FALLBACK_MULTIAGENTE", "0.30")
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_JUIZ", "0.20")

    db_path = tmp_path / "metricas_operacionais.db"
    t0 = 1_765_000_000.0

    # Processo 1 (antes do cold start / deploy): 3 amostras de geração (2 fallbacks) + 3 erros do Juiz + custo
    cli1 = SupabaseClient(database_url="", db_path=db_path)
    try:
        repo1 = RepositorioMetricasSQL(cli1)
        c1 = ColetorMetricasOperacionais(persistencia=repo1, relogio_wall=lambda: t0)
        c1.registrar_requisicao_http(200, 35.0)
        c1.registrar_requisicao_http(500, 120.0)
        # Em produção, eventos do Juiz ocorrem antes de registrar_geracao_sugestoes, que faz o flush do lote
        for _ in range(3):
            c1.registrar_avaliacao_juiz(sucesso=False, tipo_erro="http_404")
        c1.registrar_geracao_sugestoes(
            duracao_ms=22000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=3, custo_usd=0.002
        )
        c1.registrar_geracao_sugestoes(
            duracao_ms=25000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=2, custo_usd=0.003
        )
        c1.registrar_geracao_sugestoes(
            duracao_ms=28000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=0.005
        )
        snap1 = c1.snapshot()
        assert snap1["persistencia"] == {
            "modo": "sqlite",
            "persistente": True,
            "sobrevive_reinicio": True,
        }
        janela_inicial = snap1["janela_desde"]
    finally:
        cli1.fechar()

    # Processo 2 (1 hora depois, após scale-to-zero / redeploy): hidrata e adiciona mais 2 amostras -> dispara SLO!
    t1 = t0 + 3600.0
    cli2 = SupabaseClient(database_url="", db_path=db_path)
    try:
        repo2 = RepositorioMetricasSQL(cli2)
        c2 = ColetorMetricasOperacionais(persistencia=repo2, relogio_wall=lambda: t1)
        snap_hidratado = c2.snapshot()
        assert snap_hidratado["janela_desde"] == janela_inicial
        assert snap_hidratado["janela_duracao_s"] == pytest.approx(3600.0, abs=1.0)
        assert snap_hidratado["http"]["total_requisicoes"] == 2
        assert snap_hidratado["http"]["status_5xx"] == 1
        assert snap_hidratado["geracao_sugestoes"]["tentativas_multiagente"] == 3
        assert snap_hidratado["geracao_sugestoes"]["fallback_regras"] == 2
        assert snap_hidratado["juiz"]["erros_por_tipo"]["http_404"] == 3
        assert snap_hidratado["custo_llm"]["custo_diario_usd"] == pytest.approx(0.01, rel=1e-4)

        # Completa 5 amostras no processo 2 -> alertas disparam mesmo após reinício
        for _ in range(2):
            c2.registrar_avaliacao_juiz(sucesso=False, tipo_erro="json_invalido")
            c2.registrar_geracao_sugestoes(
                duracao_ms=24000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=1, custo_usd=0.004
            )

        snap2 = c2.snapshot()
        assert snap2["status"] == "alerta"
        codigos = {a["codigo"] for a in snap2["alertas"]}
        assert {"slo_fallback_multiagente", "slo_erro_juiz"}.issubset(codigos)
        assert snap2["slos_status"]["slo_fallback_multiagente"]["avaliado"] is True
        assert snap2["slos_status"]["slo_fallback_multiagente"]["amostras_pendentes"] == 0
        assert snap2["custo_llm"]["custo_total_usd"] == pytest.approx(0.018, rel=1e-4)
        assert snap2["custo_llm"]["custo_diario_usd"] == pytest.approx(0.018, rel=1e-4)
    finally:
        cli2.fechar()

    # Processo 3 (> 24 h depois de t1): custo_diario_usd poda eventos antigos mantendo custo_total_usd
    t2 = t1 + 86_500.0
    cli3 = SupabaseClient(database_url="", db_path=db_path)
    try:
        repo3 = RepositorioMetricasSQL(cli3)
        c3 = ColetorMetricasOperacionais(persistencia=repo3, relogio_wall=lambda: t2)
        c3.registrar_custo_llm(0.0025)
        snap3 = c3.snapshot()
        assert snap3["custo_llm"]["custo_total_usd"] == pytest.approx(0.0205, rel=1e-4)
        assert snap3["custo_llm"]["custo_diario_usd"] == pytest.approx(0.0025, rel=1e-4)
    finally:
        cli3.fechar()


def test_falha_hidratacao_inicial_nao_sobrescreve_historico_e_recupera_no_flush():
    """Revisão PR #201: falha transitória na leitura inicial não pode sobrescrever o banco com zeros."""
    relogio = [100.0]

    class _RepoIntermitente:
        modo = "sqlite"

        def __init__(self) -> None:
            self.falhar_leitura = True
            self.salvos: list[dict] = []
            self.registro_salvo = {
                "janela_desde": "2026-12-10T10:00:00+00:00",
                "estado": {
                    "http_total": 10,
                    "http_2xx": 10,
                    "geracao_total": 4,
                    "geracao_multiagente": 4,
                    "custo_total_usd": 0.05,
                },
            }

        def carregar(self, chave: str):
            if self.falhar_leitura:
                raise RuntimeError("transient db timeout")
            return self.registro_salvo

        def salvar(self, chave: str, janela_desde: str, estado: dict) -> None:
            self.salvos.append(dict(estado))
            self.registro_salvo = {"janela_desde": janela_desde, "estado": dict(estado)}

    repo = _RepoIntermitente()
    c = ColetorMetricasOperacionais(persistencia=repo, relogio_monotonico=lambda: relogio[0])

    # Leitura inicial falha; eventos acumulam localmente sem sobrescrever o banco
    c.registrar_requisicao_http(500, 120.0)
    c.registrar_geracao_sugestoes(
        duracao_ms=12000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=2, custo_usd=0.01
    )
    assert repo.salvos == []
    assert repo.registro_salvo["estado"]["geracao_total"] == 4

    # Banco volta a responder -> próximo flush hidrata, soma histórico + local e só então persiste
    repo.falhar_leitura = False
    assert c.persistir(forcar=True) is True
    assert len(repo.salvos) == 1
    assert repo.salvos[0]["http_total"] == 11
    assert repo.salvos[0]["http_5xx"] == 1
    assert repo.salvos[0]["geracao_total"] == 5
    assert repo.salvos[0]["custo_total_usd"] == pytest.approx(0.06, rel=1e-4)


def test_eventos_intermediarios_de_ia_usam_throttle_ate_flush_da_geracao(monkeypatch):
    """Revisão PR #201: evita N upserts síncronos numa mesma geração; flush ocorre no fechamento."""
    monkeypatch.setenv("METRICAS_FLUSH_INTERVALO_S", "30")
    relogio = [100.0]

    class _RepoContador:
        modo = "sqlite"

        def __init__(self) -> None:
            self.chamadas_salvar = 0
            self.ultimo_estado: dict = {}

        def carregar(self, chave: str):
            return None

        def salvar(self, chave: str, janela_desde: str, estado: dict) -> None:
            self.chamadas_salvar += 1
            self.ultimo_estado = dict(estado)

    repo = _RepoContador()
    c = ColetorMetricasOperacionais(persistencia=repo, relogio_monotonico=lambda: relogio[0])

    # Primeiro evento intermediário grava (janela desde 0.0 >= 30s), mas os demais dentro de 30s não disparam novos upserts
    c.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="vetorial", custo_usd=0.0005)
    assert repo.chamadas_salvar == 1

    relogio[0] += 2.0
    c.registrar_validacao_agente3(candidatos_avaliados=5, vetos_por_motivo={"orcamento": 1})
    c.registrar_reprovacao_texto(1)
    c.registrar_avaliacao_juiz(sucesso=True)
    c.registrar_custo_llm(0.001)
    assert repo.chamadas_salvar == 1

    # Ao concluir a geração, um único flush persiste todo o lote acumulado
    relogio[0] += 1.0
    c.registrar_geracao_sugestoes(
        duracao_ms=15000.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=3, custo_usd=0.002
    )
    assert repo.chamadas_salvar == 2
    assert repo.ultimo_estado["rag_total"] == 1
    assert repo.ultimo_estado["agente3_vetos"] == 1
    assert repo.ultimo_estado["juiz_avaliacoes_total"] == 1
    assert repo.ultimo_estado["geracao_total"] == 1
    assert repo.ultimo_estado["custo_total_usd"] == pytest.approx(0.0035, rel=1e-4)


def test_checar_producao_interpreta_janela_curta_volatil_e_slos_pendentes():
    class _Resp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    class _SessaoVolatilColdStart:
        def get(self, url: str, timeout: float = 25.0):
            if url.endswith("/health"):
                return _Resp(200, {"status": "healthy"})
            if url.endswith("/status"):
                return _Resp(200, {"status": "online", "versao": "abc1234", "ambiente": "producao"})
            return _Resp(
                200,
                {
                    "status": "ok",
                    "janela_desde": "2026-12-10T16:00:00+00:00",
                    "janela_duracao_s": 12.0,
                    "uptime_s": 12.0,
                    "persistencia": {"modo": "memoria", "persistente": False, "sobrevive_reinicio": False},
                    "alertas": [],
                    "slis": {"taxa_fallback_multiagente": 0.5},
                    "amostras_por_sli": {"taxa_fallback_multiagente": 2},
                    "slos_status": {
                        "slo_fallback_multiagente": {
                            "metrica": "taxa_fallback_multiagente",
                            "valor_atual": 0.5,
                            "limiar": 0.3,
                            "amostras_atuais": 2,
                            "min_amostras": 5,
                            "amostras_pendentes": 3,
                            "avaliado": False,
                            "em_alerta": False,
                        }
                    },
                },
            )

    rel_vol = checar_producao.avaliar_producao(
        "https://prod.example",
        sessao=_SessaoVolatilColdStart(),
        tentativas=1,
        espera_retry_s=0.0,
    )
    assert rel_vol["janela_metricas"]["janela_curta_volatil"] is True
    assert rel_vol["janela_metricas"]["confiavel_para_normalizacao"] is False
    assert len(rel_vol["janela_metricas"]["slos_pendentes"]) == 1
    md = checar_producao.formatar_markdown(rel_vol)
    assert "SLOs com amostra ainda insuficiente" in md
    assert "slo_fallback_multiagente" in md

    # Se /health falhar por erro de rede, não desperdiça chamadas extras em /status e /metrics
    chamadas = []

    class _SessaoOffline:
        def get(self, url: str, timeout: float = 25.0):
            chamadas.append(url)
            raise ConnectionError("host unreachable")

    rel_off = checar_producao.avaliar_producao(
        "https://prod.example",
        sessao=_SessaoOffline(),
        tentativas=1,
        espera_retry_s=0.0,
    )
    assert chamadas == ["https://prod.example/health"]
    assert rel_off["status"] == "alerta"
    assert rel_off["endpoints"]["metrics"]["erro"] == "ignorado_apos_falha_health"


def test_workflow_monitorar_producao_valido_e_seguro():
    caminho = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "monitorar-producao.yaml"
    texto = caminho.read_text(encoding="utf-8")
    dados = yaml.safe_load(texto)

    gatilhos = dados.get("on") or dados.get(True)
    assert gatilhos["schedule"][0]["cron"] == "0 11,13,15,17,19,21,23,1,3 * * *"
    assert "simular_alerta" in gatilhos["workflow_dispatch"]["inputs"]
    assert dados["permissions"]["issues"] == "write"
    assert "alerta:producao" in texto
    assert "DISCORD_ALERT_WEBHOOK_URL" in texto
    assert "!item.pull_request" in texto
    assert "confiavel_para_normalizacao" in texto
    # Garante que inputs não sejam interpolados diretamente dentro de comandos shell `run:`
    for passo in dados["jobs"]["monitorar"]["steps"]:
        run_cmd = passo.get("run") or ""
        assert "${{ inputs." not in run_cmd


def test_geracao_separa_a_causa_do_fallback_e_conta_salas_com_3_cartoes():
    """Issue #189: o /metrics diz se o fallback foi erro ou falta de lugar, se devolveu cartão e quantas gerações
    chegaram a 3 cartões. Causa fora da lista vira "outra" (nada de texto livre no /metrics)."""
    coletor = ColetorMetricasOperacionais(relogio_monotonico=lambda: 1000.0)
    registrar = coletor.registrar_geracao_sugestoes
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=4)
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=2)
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=3,
              causa_fallback="sem_lugar_viavel")
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0,
              causa_fallback="sem_lugar_viavel")
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, causa_fallback="erro_grafo")
    registrar(duracao_ms=1.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=1,
              causa_fallback="sala ROLE-1234 do João")

    ger = coletor.snapshot()["geracao_sugestoes"]
    assert ger["fallback_por_causa"] == {"erro_grafo": 1, "sem_lugar_viavel": 2, "outra": 1}
    assert ger["fallback_sem_cartoes"] == 2
    assert ger["com_3_ou_mais_cartoes"] == 2
    assert ger["taxa_3_ou_mais_cartoes"] == pytest.approx(2 / 6, abs=1e-4)
    assert "João" not in json.dumps(ger, ensure_ascii=False)
    assert ger["taxa_fallback_multiagente"] == pytest.approx(4 / 6, abs=1e-4)   # a taxa antiga não muda


def test_gerenciador_registra_sem_lugar_viavel_quando_o_grafo_conclui_sem_cartao():
    from src.orquestracao.cenarios import carregar_cenario
    from src.orquestracao.llm import ClienteLLM

    metricas_operacionais.resetar()
    c = carregar_cenario("cenario_padrao_4_amigos")
    ger = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: datetime.fromisoformat(c["agora_referencia"]),
                           cliente_llm=ClienteLLM(chave="", offline=True), usar_multiagente=True)
    sala, token = ger.criar_sala("Teste", c["amigos"][0]["nome_ficticio"], maior_de_idade=True)
    for a in c["amigos"]:
        t = a["campos_tela2"]
        # Teto de R$ 1: sala vazia por motivo vivo (orçamento), não mais pelo veto de deslocamento (ADR 0030).
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto="1", preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)
    ger.gerar_sugestoes(sala.codigo, token)
    snap = metricas_operacionais.snapshot()["geracao_sugestoes"]
    assert snap["fallback_por_causa"]["sem_lugar_viavel"] == 1 and snap["fallback_por_causa"]["erro_grafo"] == 0
    assert snap["fallback_sem_cartoes"] == 1 and snap["com_3_ou_mais_cartoes"] == 0


def test_persistencia_preserva_contadores_da_issue_189(tmp_path):
    """Os contadores de causa de fallback (#189) sobrevivem ao estado persistido (#193).

    Veio da junção das duas mudanças no mesmo coletor: sem exportar/restaurar
    `geracao_fallback_por_causa`, `geracao_fallback_sem_cartoes` e
    `geracao_3_ou_mais`, eles zeravam a cada cold start.
    """
    from src.db.supabase_client import RepositorioMetricasSQL, SupabaseClient

    db_path = tmp_path / "metricas_189.db"
    t0 = 1_765_000_000.0
    cli1 = SupabaseClient(database_url="", db_path=db_path)
    try:
        c1 = ColetorMetricasOperacionais(persistencia=RepositorioMetricasSQL(cli1), relogio_wall=lambda: t0)
        c1.registrar_geracao_sugestoes(
            duracao_ms=1000.0, tentou_multiagente=True, houve_fallback=True,
            qtd_sugestoes=0, causa_fallback="sem_lugar_viavel",
        )
        c1.registrar_geracao_sugestoes(
            duracao_ms=1000.0, tentou_multiagente=True, houve_fallback=True,
            qtd_sugestoes=2, causa_fallback="erro_grafo",
        )
        c1.registrar_geracao_sugestoes(
            duracao_ms=1000.0, tentou_multiagente=True, houve_fallback=False,
            qtd_sugestoes=4, causa_fallback=None,
        )
        # registrar_geracao_sugestoes já faz flush imediato dos eventos de IA
        # (persistência da #193); persistir() aqui só confirmaria estado limpo.
        c1.snapshot()
    finally:
        cli1.fechar()

    cli2 = SupabaseClient(database_url="", db_path=db_path)
    try:
        c2 = ColetorMetricasOperacionais(persistencia=RepositorioMetricasSQL(cli2), relogio_wall=lambda: t0 + 60)
        snap = c2.snapshot()["geracao_sugestoes"]
        assert snap["fallback_por_causa"] == {
            "erro_grafo": 1, "sem_lugar_viavel": 1, "outra": 0,
        }
        assert snap["fallback_sem_cartoes"] == 1
        assert snap["com_3_ou_mais_cartoes"] == 1
        assert snap["taxa_3_ou_mais_cartoes"] == pytest.approx(1 / 3, abs=1e-4)
    finally:
        cli2.fechar()


def test_fallback_por_causa_fecha_mesmo_sem_flag_tentou_multiagente():
    """Issue #215 item 3: houve_fallback=True com tentou_multiagente=False (chamador
    inconsistente) também conta a causa — a soma das causas fecha com o total de fallbacks."""
    coletor = ColetorMetricasOperacionais(relogio_monotonico=lambda: 1000.0)
    registrar = coletor.registrar_geracao_sugestoes
    for _ in range(2):
        registrar(duracao_ms=1.0, tentou_multiagente=False, houve_fallback=True, qtd_sugestoes=1,
                  causa_fallback="erro_grafo")
    for _ in range(3):
        registrar(duracao_ms=1.0, tentou_multiagente=False, houve_fallback=True, qtd_sugestoes=0,
                  causa_fallback="sem_lugar_viavel")
    registrar(duracao_ms=1.0, tentou_multiagente=False, houve_fallback=True, qtd_sugestoes=2,
              causa_fallback=None)
    registrar(duracao_ms=1.0, tentou_multiagente=False, houve_fallback=False, qtd_sugestoes=2)

    ger = coletor.snapshot()["geracao_sugestoes"]
    assert ger["fallback_regras"] == 6
    assert ger["fallback_por_causa"] == {"erro_grafo": 2, "sem_lugar_viavel": 3, "outra": 1}
    assert sum(ger["fallback_por_causa"].values()) == ger["fallback_regras"]
    assert ger["motor_regras_direto"] == 1
    assert ger["tentativas_multiagente"] == 6


def test_janela_legada_sem_causas_hidrata_fechando_em_outra():
    """Issue #215 item 3: estado persistido legado (25 fallbacks, causas 0/0/0, como em
    produção) hidrata atribuindo o déficit a "outra", e novos eventos seguem fechando."""
    class _RepoLegado:
        modo = "sqlite"

        def __init__(self):
            self.registro = {
                "janela_desde": None,
                "estado": {
                    "geracao_total": 25,
                    "geracao_multiagente": 0,
                    "geracao_fallback_regras": 25,
                    "geracao_regras_direto": 0,
                    "geracao_fallback_por_causa": {"erro_grafo": 0, "sem_lugar_viavel": 0, "outra": 0},
                },
            }
            self.salvos = []

        def carregar(self, chave):
            return self.registro

        def salvar(self, chave, janela_iso, estado):
            self.salvos.append(estado)

    coletor = ColetorMetricasOperacionais(persistencia=_RepoLegado())
    ger = coletor.snapshot()["geracao_sugestoes"]
    assert ger["fallback_regras"] == 25
    assert ger["fallback_por_causa"] == {"erro_grafo": 0, "sem_lugar_viavel": 0, "outra": 25}
    assert sum(ger["fallback_por_causa"].values()) == ger["fallback_regras"]

    coletor.registrar_geracao_sugestoes(
        duracao_ms=1.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=1,
        causa_fallback="erro_grafo")
    ger2 = coletor.snapshot()["geracao_sugestoes"]
    assert ger2["fallback_por_causa"] == {"erro_grafo": 1, "sem_lugar_viavel": 0, "outra": 25}
    assert sum(ger2["fallback_por_causa"].values()) == ger2["fallback_regras"] == 26


def test_latencia_por_motor_separa_grafo_fallback_e_regras_direto_sem_tocar_agregado():
    """Split por motor (aditivo): o agregado e o SLO ficam iguais; cada motor tem seu
    p50/p95. Sem amostras, os três motores aparecem zerados (estrutura estável)."""
    coletor = ColetorMetricasOperacionais(relogio_monotonico=lambda: 1000.0)
    vazio = coletor.snapshot()
    assert vazio["geracao_sugestoes"]["latencia_por_motor"] == {
        "multiagente_langgraph": {"amostras": 0, "p50_ms": 0.0, "p95_ms": 0.0},
        "regras": {"amostras": 0, "p50_ms": 0.0, "p95_ms": 0.0},
        "regras_direto": {"amostras": 0, "p50_ms": 0.0, "p95_ms": 0.0},
    }
    assert vazio["slis"]["geracao_multiagente_latencia_p95_ms"] == 0.0

    registrar = coletor.registrar_geracao_sugestoes
    for ms in (10000.0, 20000.0, 30000.0, 40000.0):
        registrar(duracao_ms=ms, tentou_multiagente=True, houve_fallback=False, qtd_sugestoes=3)
    registrar(duracao_ms=50000.0, tentou_multiagente=True, houve_fallback=True,
              qtd_sugestoes=1, causa_fallback="erro_grafo")
    for ms in (100.0, 200.0, 300.0):
        registrar(duracao_ms=ms, tentou_multiagente=False, houve_fallback=False, qtd_sugestoes=3)

    snap = coletor.snapshot()
    por_motor = snap["geracao_sugestoes"]["latencia_por_motor"]
    assert por_motor["multiagente_langgraph"] == {"amostras": 4, "p50_ms": 20000.0, "p95_ms": 40000.0}
    assert por_motor["regras"] == {"amostras": 1, "p50_ms": 50000.0, "p95_ms": 50000.0}
    assert por_motor["regras_direto"] == {"amostras": 3, "p50_ms": 200.0, "p95_ms": 300.0}
    assert sum(m["amostras"] for m in por_motor.values()) == snap["geracao_sugestoes"]["total_execucoes"] == 8

    # Agregado inalterado: 8 amostras misturadas, p50/p95 como antes do split.
    assert snap["geracao_sugestoes"]["latencia_p50_ms"] == 10000.0
    assert snap["geracao_sugestoes"]["latencia_p95_ms"] == 50000.0
    assert snap["geracao_sugestoes"]["amostras_latencia"] == 8
    assert snap["slis"]["geracao_latencia_p50_ms"] == 10000.0
    assert snap["slis"]["geracao_latencia_p95_ms"] == 50000.0
    assert snap["slos_status"]["slo_latencia_p95_geracao"]["valor_atual"] == 50000.0
    # SLI aditivo do multiagente: só as raízes do grafo, com sua contagem de amostras.
    assert snap["slis"]["geracao_multiagente_latencia_p95_ms"] == 40000.0
    assert snap["amostras_por_sli"]["geracao_multiagente_latencia_p95_ms"] == 4

    # Corte do deslocamento (ADR 0030): chave histórica mantida + leitura explícita no payload.
    validacao = snap["validacao_agente3"]
    assert validacao["vetos_por_motivo"]["deslocamento"] == 0
    leitura = validacao["leitura_deslocamento"]
    assert leitura == (
        "Série histórica pré-ADR 0030: deslocamento não veta mais desde o deploy "
        "sem teto de deslocamento; o valor acumulado não soma mais desde o ADR 0030 "
        "e está congelado como histórico pré-corte — não representa veto atual."
    )


def test_latencia_por_motor_fallback_sem_flag_tentou_conta_como_regras():
    """Mesma classificação dos contadores (#215): houve_fallback sozinho vai para
    ``regras`` (fallback), nunca para ``regras_direto`` nem para o multiagente."""
    coletor = ColetorMetricasOperacionais(relogio_monotonico=lambda: 1000.0)
    coletor.registrar_geracao_sugestoes(
        duracao_ms=60000.0, tentou_multiagente=False, houve_fallback=True, qtd_sugestoes=1,
        causa_fallback="erro_grafo")
    por_motor = coletor.snapshot()["geracao_sugestoes"]["latencia_por_motor"]
    assert por_motor["regras"] == {"amostras": 1, "p50_ms": 60000.0, "p95_ms": 60000.0}
    assert por_motor["multiagente_langgraph"]["amostras"] == 0
    assert por_motor["regras_direto"]["amostras"] == 0
