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
    monkeypatch.setenv("SLO_MAX_CUSTO_DIARIO_USD", "1.00")
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "1")

    coletor = ColetorMetricasOperacionais()
    coletor.registrar_requisicao_http(500, 120.0)
    coletor.registrar_geracao_sugestoes(
        duracao_ms=65000.0, tentou_multiagente=True, houve_fallback=True, qtd_sugestoes=0, custo_usd=1.25
    )
    coletor.registrar_busca_rag(busca_solicitada="vetorial", busca_executada="lexica", custo_usd=0.0)

    snap = coletor.snapshot()
    assert snap["status"] == "alerta"
    codigos = {a["codigo"] for a in snap["alertas"]}
    assert codigos == {
        "slo_erro_5xx",
        "slo_latencia_p95_geracao",
        "slo_fallback_multiagente",
        "slo_fallback_lexico",
        "slo_zero_sugestoes",
        "slo_custo_diario_usd",
    }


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


def test_workflow_monitorar_producao_valido_e_seguro():
    caminho = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "monitorar-producao.yaml"
    texto = caminho.read_text(encoding="utf-8")
    dados = yaml.safe_load(texto)

    gatilhos = dados.get("on") or dados.get(True)
    assert gatilhos["schedule"][0]["cron"] == "*/30 * * * *"
    assert "simular_alerta" in gatilhos["workflow_dispatch"]["inputs"]
    assert dados["permissions"]["issues"] == "write"
    assert "alerta:producao" in texto
    assert "DISCORD_ALERT_WEBHOOK_URL" in texto
    assert "!item.pull_request" in texto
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
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto=t["teto"], preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)
    ger.gerar_sugestoes(sala.codigo, token)
    snap = metricas_operacionais.snapshot()["geracao_sugestoes"]
    assert snap["fallback_por_causa"]["sem_lugar_viavel"] == 1 and snap["fallback_por_causa"]["erro_grafo"] == 0
    assert snap["fallback_sem_cartoes"] == 1 and snap["com_3_ou_mais_cartoes"] == 0
