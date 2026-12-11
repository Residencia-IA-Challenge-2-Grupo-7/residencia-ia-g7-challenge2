"""Testes da observabilidade avançada no Langfuse Cloud v5 (Issue #172).

Valida:
1. Generations nativas (`as_type="generation"`) em `ClienteLLM.json` e `OpenRouter.interpretar`
   com `usage_details` (`input`/`output`/`total`), `cost_details` (`total`), `model_parameters` e erros (`level="ERROR"`).
2. Mascaramento estrito de PII (RNF-02) nas entradas/saídas enviadas ao Langfuse.
3. Propagação de `session_id="sala:<id>"`, `environment`, `tags` e emissão de scores automáticos no grafo.
4. Persistência de `trace_id` na `Sala` e envio de scores de resultado ao encerrar votação.
5. Prompt Management com fallback local imediato em modo offline/sem chaves.
6. Script `scripts/sincronizar_langfuse.py` (5 prompts + 20 itens do Golden Dataset).
7. Resiliência offline quando `LANGFUSE_TRACING_ENABLED=false` ou Langfuse indisponível.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from scripts.sincronizar_langfuse import (
    NOME_DATASET_GOLDEN,
    carregar_golden_dataset,
    carregar_prompts_locais,
    main as sync_main,
    sincronizar_golden_dataset,
    sincronizar_prompts,
)
from src.orquestracao import grafo
from src.orquestracao.llm import ClienteLLM
from src.interpretador.llm import OpenRouter
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria
from src.telemetria.langfuse_agentes import (
    observar_geracao_llm,
    obter_prompt_langfuse,
    registrar_motor_regras,
    registrar_score_trace,
)


class _FakeObs:
    def __init__(self, kwargs: dict):
        self.init_kwargs = kwargs
        self.updates: list[dict] = []

    def update(self, **kwargs):
        self.updates.append(kwargs)


class _FakeLangfuseClient:
    def __init__(self, trace_id: str = "trace-abc-123"):
        self.trace_id = trace_id
        self.observations: list[_FakeObs] = []
        self.scores: list[dict] = []
        self.prompts_created: list[dict] = []
        self.datasets_created: list[dict] = []
        self.dataset_items: list[dict] = []

    def get_current_trace_id(self):
        return self.trace_id

    def get_trace_url(self, trace_id: str | None = None):
        tid = trace_id or self.trace_id
        return f"https://cloud.langfuse.com/project/test/traces/{tid}"

    @contextmanager
    def start_as_current_observation(self, **kwargs):
        obs = _FakeObs(kwargs)
        self.observations.append(obs)
        yield obs

    def score_current_trace(self, **kwargs):
        self.scores.append({"mode": "current", **kwargs})

    def create_score(self, **kwargs):
        self.scores.append({"mode": "explicit", **kwargs})

    def create_prompt(self, **kwargs):
        self.prompts_created.append(kwargs)
        return SimpleNamespace(name=kwargs["name"])

    def create_dataset(self, **kwargs):
        self.datasets_created.append(kwargs)
        return SimpleNamespace(name=kwargs["name"])

    def create_dataset_item(self, **kwargs):
        self.dataset_items.append(kwargs)
        return SimpleNamespace(id=kwargs.get("id"))


class _FakeHTTPResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, responses: list[_FakeHTTPResponse]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        return self._responses.pop(0)


def test_observar_geracao_llm_mascara_pii_e_registra_usage_e_custo(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()

    with patch("langfuse.get_client", return_value=fake_client):
        with observar_geracao_llm(
            "llm:comunicacao",
            modelo="deepseek/deepseek-v4.1-flash-1017",
            entrada={"texto": "Contato duda@teste.com, CPF 123.456.789-00", "teto": 80},
            model_parameters={"temperature": 0, "max_tokens": 1200},
            nomes_proibidos=["Eduarda"],
        ) as gen:
            gen.registrar_sucesso(
                modelo_real="deepseek/deepseek-v4.1-flash-1017",
                saida={"titulo": "Rolê com Eduarda", "tel": "(61) 99999-8888"},
                tokens_entrada=320,
                tokens_saida=110,
                tokens_total=430,
                custo_usd=0.00042,
            )

    assert len(fake_client.observations) == 1
    obs = fake_client.observations[0]
    assert obs.init_kwargs["as_type"] == "generation"
    assert obs.init_kwargs["model"] == "deepseek/deepseek-v4.1-flash-1017"
    assert obs.init_kwargs["model_parameters"] == {"temperature": 0, "max_tokens": 1200}
    # RNF-02: zero PII na entrada
    entrada_str = json.dumps(obs.init_kwargs["input"], ensure_ascii=False)
    assert "duda@teste.com" not in entrada_str
    assert "123.456.789-00" not in entrada_str
    assert obs.init_kwargs["input"]["teto"] == "[DADO_PRIVADO_REMOVIDO]"

    # Usage, custo e PII mascarada na saída
    assert len(obs.updates) == 1
    upd = obs.updates[0]
    assert upd["usage_details"] == {"input": 320, "output": 110, "total": 430}
    assert upd["cost_details"] == {"total": 0.00042}
    saida_str = json.dumps(upd["output"], ensure_ascii=False)
    assert "Eduarda" not in saida_str
    assert "99999-8888" not in saida_str


def test_cliente_llm_json_emite_generation_e_registra_tokens_entrada_saida(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    sessao = _FakeSession([
        _FakeHTTPResponse(
            200,
            {
                "model": "deepseek/deepseek-v4.1-flash-1017",
                "provider": "DeepSeek",
                "choices": [{"message": {"content": json.dumps({"ok": True})}}],
                "usage": {"prompt_tokens": 200, "completion_tokens": 50, "total_tokens": 250, "cost": 0.00025},
            },
        )
    ])
    cliente = ClienteLLM(sessao=sessao, chave="sk-fake-test")

    with patch("langfuse.get_client", return_value=fake_client):
        res = cliente.json("pesquisa", "sistema", "usuario", {"type": "object"})

    assert res == {"ok": True}
    assert len(cliente.chamadas) == 1
    assert cliente.chamadas[0].tokens_entrada == 200
    assert cliente.chamadas[0].tokens_saida == 50
    assert cliente.chamadas[0].tokens == 250
    assert len(fake_client.observations) == 1
    obs = fake_client.observations[0]
    assert obs.init_kwargs["name"] == "llm:pesquisa"
    assert obs.init_kwargs["as_type"] == "generation"
    assert obs.updates[0]["usage_details"] == {"input": 200, "output": 50, "total": 250}
    assert obs.updates[0]["cost_details"] == {"total": 0.00025}


def _cliente_fake_para_entrada():
    sessao = _FakeSession([
        _FakeHTTPResponse(200, {
            "model": "deepseek/deepseek-v4.1-flash-1017",
            "choices": [{"message": {"content": json.dumps({"ok": True})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001},
        })
    ])
    return ClienteLLM(sessao=sessao, chave="sk-fake-test")


@pytest.mark.parametrize(
    "kwargs, esperado",
    [
        # Padrão: prompt completo sob as chaves sistema/usuario (mascarado).
        ({}, "mascarado"),
        # entrada_telemetria (#188): grava só o dict fornecido (fatos públicos).
        ({"entrada_telemetria": {"fatos_publicos": [{"nome": "Lugar X"}]}}, "fatos"),
        # ocultar vence a entrada_telemetria: telemetria sem conteúdo.
        ({"entrada_telemetria": {"fatos_publicos": []}, "ocultar_conteudo_telemetria": True}, "nulo"),
    ],
)
def test_cliente_llm_json_escolhe_entrada_da_telemetria(monkeypatch, kwargs, esperado):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    cliente = _cliente_fake_para_entrada()
    with patch("langfuse.get_client", return_value=fake_client):
        cliente.json("comunicacao", "sistema", "prompt com fatos", {"type": "object"}, **kwargs)
    entrada = fake_client.observations[0].init_kwargs["input"]
    if esperado == "mascarado":
        assert entrada["usuario"] == "[DADO_PRIVADO_REMOVIDO]"
    elif esperado == "fatos":
        assert entrada == {"fatos_publicos": [{"nome": "Lugar X"}]}
    else:
        assert entrada is None


def test_cliente_llm_json_registra_erro_na_generation(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    sessao = _FakeSession([_FakeHTTPResponse(401, {"error": "unauthorized"})])
    cliente = ClienteLLM(sessao=sessao, chave="sk-fake-test")

    with patch("langfuse.get_client", return_value=fake_client):
        with pytest.raises(Exception):
            cliente.json("pesquisa", "sistema", "usuario", {"type": "object"}, tentativas=1)

    assert len(fake_client.observations) == 1
    upd = fake_client.observations[0].updates[0]
    assert upd["level"] == "ERROR"
    assert "HTTP 401" in upd["status_message"]


def test_openrouter_interpretar_emite_generation(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-fake-test")
    fake_client = _FakeLangfuseClient()
    or_cli = OpenRouter(modelo="deepseek/deepseek-v4.1-flash-1017")
    or_cli.sessao = _FakeSession([
        _FakeHTTPResponse(
            200,
            {
                "model": "deepseek/deepseek-v4.1-flash-1017",
                "provider": "DeepSeek",
                "choices": [{"message": {"content": json.dumps({"dias": ["sabado"]})}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150, "cost": 0.00012},
            },
        )
    ])

    with patch("langfuse.get_client", return_value=fake_client):
        saida, meta = or_cli.interpretar("sys", "posso sábado à noite")

    assert saida == {"dias": ["sabado"]}
    assert meta.tokens_entrada == 120
    assert meta.tokens_saida == 30
    assert len(fake_client.observations) == 1
    assert fake_client.observations[0].init_kwargs["name"] == "llm:interpretador"
    assert fake_client.observations[0].updates[0]["usage_details"] == {"input": 120, "output": 30, "total": 150}


def test_cliente_llm_json_mascara_nome_proibido_do_cofre_na_generation(monkeypatch):
    """#215 item 1: nome do Cofre digitado no texto não aparece na entrada da generation;
    conteúdo normal passa; a saída do LLM também é mascarada."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    sessao = _FakeSession([
        _FakeHTTPResponse(200, {
            "model": "m1",
            "choices": [{"message": {"content": json.dumps({"texto": "ZuleikaFicticia vai amar o bar"})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001},
        })
    ])
    cliente = ClienteLLM(sessao=sessao, chave="sk-fake-test")
    cliente.nomes_proibidos = ["ZuleikaFicticia"]  # como o grafo faz a partir do Cofre
    with patch("langfuse.get_client", return_value=fake_client):
        cliente.json("pesquisa", "sistema", "procure um bar tranquilo para ZuleikaFicticia", {"type": "object"})
    obs = fake_client.observations[0]
    entrada = json.dumps(obs.init_kwargs["input"], ensure_ascii=False)
    assert "ZuleikaFicticia" not in entrada
    # A chave "usuario" já é redigida inteira pela máscara (#188); o conteúdo normal
    # passa nas demais chaves e na saída (só o nome proibido é trocado).
    assert obs.init_kwargs["input"]["sistema"] == "sistema"
    saida = json.dumps(obs.updates[0]["output"], ensure_ascii=False)
    assert "ZuleikaFicticia" not in saida
    assert "vai amar o bar" in saida


def test_cliente_llm_json_ocultar_conteudo_vence_nomes_proibidos(monkeypatch):
    """#215 item 1: a exceção do pós-rolê fica intacta — ocultar=True grava None mesmo com nomes."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    cliente = _cliente_fake_para_entrada()
    with patch("langfuse.get_client", return_value=fake_client):
        cliente.json("pessoal_pos_role", "sistema", "comentário com ZuleikaFicticia", {"type": "object"},
                     ocultar_conteudo_telemetria=True, nomes_proibidos=["ZuleikaFicticia"])
    obs = fake_client.observations[0]
    assert obs.init_kwargs["input"] is None
    assert obs.updates[0]["output"] is None


def test_openrouter_interpretar_mascara_nome_proibido_no_texto_livre(monkeypatch):
    """#215 item 1: nome fictício no texto livre não aparece na entrada registrada do interpretador."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-fake-test")
    fake_client = _FakeLangfuseClient()
    or_cli = OpenRouter(modelo="deepseek/deepseek-v4.1-flash-1017")
    or_cli.sessao = _FakeSession([
        _FakeHTTPResponse(200, {
            "model": "m1",
            "choices": [{"message": {"content": json.dumps({"dias": ["sabado"]})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001},
        })
    ])
    with patch("langfuse.get_client", return_value=fake_client):
        or_cli.interpretar("sys", "sábado com ZuleikaFicticia no bar", nomes_proibidos=["ZuleikaFicticia"])
    entrada = json.dumps(fake_client.observations[0].init_kwargs["input"], ensure_ascii=False)
    assert "ZuleikaFicticia" not in entrada
    # Chave "usuario" redigida inteira pela máscara; conteúdo normal da saída passa.
    assert fake_client.observations[0].init_kwargs["input"]["sistema"] == "sys"
    assert fake_client.observations[0].updates[0]["output"] == {"dias": ["sabado"]}


def test_registrar_motor_regras_emite_span_minimo_sem_pii_e_noop_desligado(monkeypatch):
    """#215 item 4: span/scores só com agregados; desligado, nada é registrado."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient()
    with patch("langfuse.get_client", return_value=fake_client):
        assert registrar_motor_regras("motor_regras_fallback", motivo="erro_grafo",
                                      qtd_cartoes=2, latencia_ms=123.456) is True
    obs = fake_client.observations[0]
    assert obs.init_kwargs["name"] == "motor_regras_fallback"
    assert obs.init_kwargs["as_type"] == "span"
    assert obs.init_kwargs["input"] is None and obs.init_kwargs["output"] is None
    assert obs.init_kwargs["metadata"] == {
        "motor": "regras", "motivo": "erro_grafo", "qtd_cartoes": 2,
        "latencia_ms": 123.456, "custo_usd": 0.0,
    }
    scores = {s["name"]: s["value"] for s in fake_client.scores}
    assert scores["motor_regras_fallback"] == 1.0
    assert scores["motor_regras_cartoes"] == 2
    assert scores["motor_regras_custo_usd"] == 0.0
    assert "ZuleikaFicticia" not in json.dumps(fake_client.observations[0].init_kwargs, ensure_ascii=False)

    with patch("langfuse.get_client", return_value=fake_client):
        registrar_motor_regras("motor_regras_fallback", motivo="sala da ZuleikaFicticia",
                               qtd_cartoes=0, latencia_ms=1.0)
    assert fake_client.observations[-1].init_kwargs["metadata"]["motivo"] == "outra"

    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "false")
    fake2 = _FakeLangfuseClient()
    with patch("langfuse.get_client", return_value=fake2):
        assert registrar_motor_regras("motor_regras_fallback", motivo="texto livre com nome",
                                      qtd_cartoes=0, latencia_ms=1.0) is False
    assert fake2.observations == [] and fake2.scores == []


def _sala_dois_participantes(ger):
    sala_criada, tok_org = ger.criar_sala("Sextou215", "AnaFicticia215", maior_de_idade=True)
    codigo = sala_criada.codigo
    p1, tok1 = ger.entrar(codigo, "AnaFicticia215", True, "Asa Norte, de carro",
                          "hoje das 19h às 23h", "150 reais", "bar ou hamburgueria")
    p2, tok2 = ger.entrar(codigo, "BrunoFicticio215", True, "Asa Sul, de uber",
                          "hoje das 19h às 23h", "150 reais", "bar animado")
    ger.confirmar(codigo, p1.id, tok1)
    ger.confirmar(codigo, p2.id, tok2)
    return codigo, tok_org


def test_gerar_motor_direto_emite_trace_minimo_sem_pii(monkeypatch):
    """#215 item 4: motor direto (:943) emite span mínimo; nenhum nome de participante nele."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient(trace_id="trace-motor-direto")
    ger = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 11, 14, 0),
        cliente_llm=ClienteLLM(offline=True),
        usar_multiagente=False,
        incluir_base_aberta=False,
    )
    codigo, tok_org = _sala_dois_participantes(ger)
    with patch("langfuse.get_client", return_value=fake_client):
        painel = ger.gerar_sugestoes(codigo, tok_org)
    spans = [o for o in fake_client.observations if o.init_kwargs["name"] == "motor_regras_direto"]
    assert len(spans) == 1
    meta = spans[0].init_kwargs["metadata"]
    assert meta["motor"] == "regras" and meta["motivo"] == "motor_direto"
    assert meta["qtd_cartoes"] == len(painel["sugestoes"]) >= 1
    assert meta["custo_usd"] == 0.0 and spans[0].init_kwargs["input"] is None
    texto = json.dumps(spans[0].init_kwargs, ensure_ascii=False)
    assert "AnaFicticia215" not in texto and "BrunoFicticio215" not in texto


def test_gerar_fallback_emite_trace_minimo_sem_pii(monkeypatch):
    """#215 item 4: fallback (:1018) emite span mínimo com o motivo agregado da causa."""
    from src.orquestracao.cenarios import carregar_cenario

    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    fake_client = _FakeLangfuseClient(trace_id="trace-fallback-215")
    c = carregar_cenario("cenario_padrao_4_amigos")

    @contextmanager
    def _fake_propagate(**kwargs):
        yield

    ger = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: datetime.fromisoformat(c["agora_referencia"]),
                           cliente_llm=ClienteLLM(chave="", offline=True), usar_multiagente=True,
                           incluir_base_aberta=False)
    sala, token = ger.criar_sala("Teste215", c["amigos"][0]["nome_ficticio"], maior_de_idade=True)
    for a in c["amigos"]:
        t = a["campos_tela2"]
        # Teto de R$ 1: cenário vazio real por orçamento (o padrão não fica mais vazio sem o veto de deslocamento, ADR 0030).
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto="1", preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)
    with (
        patch("langfuse.get_client", return_value=fake_client),
        patch("langfuse.propagate_attributes", side_effect=_fake_propagate),
    ):
        ger.gerar_sugestoes(sala.codigo, token)
    spans = [o for o in fake_client.observations if o.init_kwargs["name"] == "motor_regras_fallback"]
    assert len(spans) == 1
    meta = spans[0].init_kwargs["metadata"]
    assert meta["motivo"] == "sem_lugar_viavel" and meta["motor"] == "regras"
    assert meta["qtd_cartoes"] == 0 and meta["custo_usd"] == 0.0
    assert spans[0].init_kwargs["input"] is None
    for a in c["amigos"]:
        assert a["nome_ficticio"] not in json.dumps(spans[0].init_kwargs, ensure_ascii=False)


def test_grafo_executar_propaga_session_id_tags_e_emite_scores(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_TRACING_ENVIRONMENT", "producao")
    fake_client = _FakeLangfuseClient(trace_id="trace-sala-99")
    propagados: list[dict] = []

    @contextmanager
    def _fake_propagate(**kwargs):
        propagados.append(kwargs)
        yield

    dados_sala = {
        "codigo": "SALA99",
        "agora": datetime(2026, 12, 11, 14, 0),
        "membros": [
            {
                "nome": "Ana",
                "origem": "Asa Norte",
                "horarios": "sexta à noite 19h às 23h",
                "teto": "120 reais",
                "preferencias": "bar ou hamburgueria",
            },
            {
                "nome": "Bruno",
                "origem": "Asa Sul",
                "horarios": "sexta à noite 19h às 23h",
                "teto": "120 reais",
                "preferencias": "bar animado",
            },
        ],
    }

    with (
        patch("langfuse.get_client", return_value=fake_client),
        patch("langfuse.propagate_attributes", side_effect=_fake_propagate),
    ):
        final = grafo.executar_fluxo_multiagente(
            dados_sala,
            cliente=ClienteLLM(offline=True),
            busca="lexica",
            incluir_base_aberta=False,
        )

    assert final["trace_id"] == "trace-sala-99"
    assert len(propagados) == 1
    assert propagados[0]["session_id"] == "sala:SALA99"
    assert propagados[0]["environment"] == "producao"
    assert "busca:lexica" in propagados[0]["tags"]
    assert "base:2fa" in propagados[0]["tags"]

    nomes_scores = {s["name"] for s in fake_client.scores}
    assert {
        "cartoes_gerados",
        "convergiu",
        "vetos_total",
        "iteracoes_pesquisa",
        "reescritas_comunicacao",
        "usou_llm_cartoes",
        "custo_total_usd",
    } <= nomes_scores


def test_grafo_root_span_inclui_cartoes_publicos_sem_pii(monkeypatch):
    """P1: Output do span raiz inclui campos públicos dos cartões para avaliador fidelidade_rag sem PII."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    saidas_raiz: list[dict] = []

    def _capturar_registrar(entrada, saida, *, nome_agente="", **meta):
        if nome_agente == "grafo_sala_multiagente" and isinstance(saida, dict):
            saidas_raiz.append(saida)

    # Cenário com cartões de verdade (fluxo offline determinístico): a versão
    # anterior deste teste produzia 0 cartões e as asserções de evidência
    # nunca executavam (revisão da #188).
    dados_sala = {
        "codigo": "SALA_PUB",
        "agora": datetime(2026, 11, 17, 10, 0),
        "membros": [
            {
                "nome": "FernandaSecreta",
                "origem": "Ceilândia Centro",
                "horarios": "sábado depois das 18h",
                "teto": "80",
                "preferencias": "barzinho ou restaurante animado, vou de metrô",
            },
            {
                "nome": "GustavoSecreto",
                "origem": "Asa Norte 408",
                "horarios": "sábado à noite",
                "teto": "150",
                "preferencias": "restaurante, vou de Uber",
            },
            {
                "nome": "CaioSecreto",
                "origem": "Samambaia",
                "horarios": "sábado depois das 17h",
                "teto": "60",
                "preferencias": "qualquer coisa, ônibus",
            },
            {
                "nome": "DudaSecreta",
                "origem": "Águas Claras perto da estação",
                "horarios": "sábado das 18h às 23h",
                "teto": "100",
                "preferencias": "café ou restaurante calmo, metrô",
            },
        ],
    }

    with patch.object(grafo, "_registrar", side_effect=_capturar_registrar):
        final = grafo.executar_fluxo_multiagente(
            dados_sala,
            cliente=ClienteLLM(offline=True),
            busca="lexica",
            incluir_base_aberta=False,
        )

    assert len(saidas_raiz) == 1
    out = saidas_raiz[0]
    assert "cartoes" in out and "cartoes_publicos" in out
    assert len(out["cartoes_publicos"]) == len(out["cartoes"])
    assert len(out["cartoes_publicos"]) >= 1, "cenário deve produzir cartões"
    for cartao in out["cartoes_publicos"]:
        assert "nome" in cartao and "regiao_administrativa" in cartao and "lugar_id" in cartao
        # Evidência (#188): sem os trechos-fonte da base, o avaliador
        # fidelidade_rag (regra sobre a observação grafo_sala_multiagente)
        # não tem como conferir as afirmações do cartão.
        assert cartao.get("evidencia"), "span raiz sem evidencia para o avaliador de fidelidade"
        assert all(isinstance(t, str) and t for t in cartao["evidencia"])
    # Derivados determinísticos (#188, etapa 2): presentes no span quando existem no
    # cartão completo, ausentes quando o completo não traz (`None`/ausente) — e nenhuma
    # chave fora da lista pública (+evidencia) sai no span.
    completos = final["resultado_final_cartoes"]
    assert len(completos) == len(out["cartoes_publicos"])
    campos_derivados = ("horario_situacao", "custo_medio_rs",
                        "tempo_medio_chegada_min", "tempo_maximo_chegada_min")
    for completo, cartao in zip(completos, out["cartoes_publicos"]):
        assert set(cartao) <= set(grafo.CAMPOS_PUBLICOS_SPAN) | {"evidencia"}
        assert cartao.get("horario_situacao") in ("aberto", "provavel", "incerto", "fechado")
        for campo in campos_derivados:
            if completo.get(campo) not in (None, ""):
                assert cartao.get(campo) == completo[campo], campo
            else:
                assert campo not in cartao, campo
    # O cenário precisa exercer a exportação dos tempos (senão a checagem acima passa vazia).
    assert any(c.get("tempo_medio_chegada_min") is not None for c in out["cartoes_publicos"])
    texto = str(out)
    for nome_secreto in ("FernandaSecreta", "GustavoSecreto", "CaioSecreto", "DudaSecreta"):
        assert nome_secreto not in texto


def test_cartoes_publicos_span_exporta_derivados_sem_privados_e_tolera_legado():
    """#188 (etapa 2): o span raiz exporta os determinísticos públicos que explicam
    horário/faixa/tempos, sem nada atribuível, e cartão legado sem os campos não quebra."""
    base = {
        "id": "A", "lugar_id": "L1", "nome": "Lugar Teste", "tipo": "parque",
        "vibes": ["calmo"], "regiao_administrativa": "Plano Piloto",
        "horario": "sábado, 10h-14h", "faixa_gasto_rs": {"min": "11.00", "max": "11.00"},
        "titulo": "Lugar Teste", "resumo_acesso": "entrada livre",
        "por_que_combina": "combina com o grupo",
    }
    completo = {
        **base,
        "horario_situacao": "aberto",
        "custo_medio_rs": 0.0,
        "tempo_medio_chegada_min": 25,
        "tempo_maximo_chegada_min": 40,
        # Privados que moram no cartão interno e nunca podem sair no span (RNF-02):
        # por membro (origem indireta via modal/tempo/gasto), teto e nome.
        "por_participante": {"m1": {"modo": "onibus", "minutos": 40, "gasto_total_rs": "11.00"},
                             "m2": {"modo": "metro", "minutos": 10, "gasto_total_rs": "11.00"}},
        "teto": "987", "origem": "OrigemSecretaXYZ", "nome_membro": "FernandaSecreta",
        "consumo_rs": "0.00",  # atributo da Sugestao; a chave pública dele é custo_medio_rs
    }
    legado = {**base, "id": "B", "lugar_id": "L2", "nome": "Lugar Legado"}  # sem os derivados
    sem_tempos = {**base, "id": "C", "lugar_id": "L3", "nome": "Lugar Sem Tempos",
                  "horario_situacao": "incerto", "custo_medio_rs": 50.0,
                  "tempo_medio_chegada_min": None, "tempo_maximo_chegada_min": None}
    fatos = [{"lugar_id": "L1", "trechos_do_documento": ["trecho público da base"]}]

    pubs = grafo._cartoes_publicos_span([completo, legado, sem_tempos], fatos)

    # (a) Derivados presentes e iguais aos do completo quando existem — 0.0 inclusive
    # (lugar gratuito: o custo-base zero é a fonte da faixa, não pode cair no filtro).
    assert pubs[0]["horario_situacao"] == "aberto"
    assert pubs[0]["custo_medio_rs"] == 0.0
    assert pubs[0]["tempo_medio_chegada_min"] == 25
    assert pubs[0]["tempo_maximo_chegada_min"] == 40
    assert pubs[0]["evidencia"] == ["trecho público da base"]
    # (b) Nada privado/atribuível no público do span: nem chave, nem valor.
    assert set(pubs[0]) <= set(grafo.CAMPOS_PUBLICOS_SPAN) | {"evidencia"}
    texto = str(pubs[0])
    for segredo in ("por_participante", "onibus", "metro", "987",
                    "OrigemSecretaXYZ", "FernandaSecreta", "consumo_rs"):
        assert segredo not in texto
    # (c) Legado sem os campos (e completo com tempos None) não quebra nem ganha campo vazio.
    for pub in pubs[1:]:
        assert set(pub) <= set(grafo.CAMPOS_PUBLICOS_SPAN) | {"evidencia"}
        assert "tempo_medio_chegada_min" not in pub
        assert "tempo_maximo_chegada_min" not in pub
    assert "horario_situacao" not in pubs[1] and "custo_medio_rs" not in pubs[1]
    assert pubs[2]["horario_situacao"] == "incerto" and pubs[2]["custo_medio_rs"] == 50.0


def test_fechar_votacao_envia_scores_para_trace_id_da_sala(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "1")
    fake_client = _FakeLangfuseClient(trace_id="trace-voto-01")
    ger = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 11, 14, 0),
        cliente_llm=ClienteLLM(offline=True),
        busca="lexica",
        incluir_base_aberta=False,
    )

    sala_criada, tok_org = ger.criar_sala("Sextou", "Ana", maior_de_idade=True)
    codigo = sala_criada.codigo
    p1, tok1 = ger.entrar(
        codigo,
        "Ana",
        True,
        "Asa Norte, de carro",
        "hoje das 19h às 23h",
        "150 reais",
        "bar ou hamburgueria",
    )
    p2, tok2 = ger.entrar(
        codigo,
        "Bruno",
        True,
        "Asa Sul, de uber",
        "hoje das 19h às 23h",
        "150 reais",
        "bar animado",
    )
    ger.confirmar(codigo, p1.id, tok1)
    ger.confirmar(codigo, p2.id, tok2)

    with patch("langfuse.get_client", return_value=fake_client):
        painel = ger.gerar_sugestoes(codigo, tok_org)
        sala = ger.repo.obter(codigo)
        assert sala is not None and sala.trace_id == "trace-voto-01"
        opcao = painel["sugestoes"][0]["id"]
        ger.votar(codigo, p1.id, tok1, [opcao])
        ger.votar(codigo, p2.id, tok2, [opcao])

    explicitos = {s["name"]: s for s in fake_client.scores if s["mode"] == "explicit"}
    assert "votacao_concluida" in explicitos
    assert explicitos["votacao_concluida"]["trace_id"] == "trace-voto-01"
    assert "vencedor_nota_justica" in explicitos
    assert "vencedor_posicao_ranking" in explicitos
    assert "houve_desempate" in explicitos


def test_obter_prompt_langfuse_fallback_offline_e_remoto(monkeypatch):
    monkeypatch.setenv("OFFLINE", "1")
    texto, obj = obter_prompt_langfuse("orquestrador-pesquisa", "PROMPT_LOCAL")
    assert texto == "PROMPT_LOCAL"
    assert obj is None

    monkeypatch.delenv("OFFLINE", raising=False)
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PROMPTS_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")

    fake_prompt = SimpleNamespace(compile=lambda: "PROMPT_REMOTO_V2")
    fake_client = MagicMock()
    fake_client.get_prompt.return_value = fake_prompt
    with patch("langfuse.get_client", return_value=fake_client):
        texto2, obj2 = obter_prompt_langfuse("orquestrador-pesquisa", "PROMPT_LOCAL")
    assert texto2 == "PROMPT_REMOTO_V2"
    assert obj2 is fake_prompt


def test_sincronizar_langfuse_dry_run_e_mock():
    prompts = carregar_prompts_locais()
    golden = carregar_golden_dataset()
    assert len(prompts) == 5
    assert len(golden) == 19

    assert sync_main(["--dry-run"]) == 0

    fake_client = _FakeLangfuseClient()
    res_p = sincronizar_prompts(fake_client, label="production", dry_run=False)
    res_d = sincronizar_golden_dataset(fake_client, dry_run=False)
    assert len(res_p) == 5
    assert len(fake_client.prompts_created) == 5
    assert all(p["labels"] == ["production"] for p in fake_client.prompts_created)
    assert res_d == {"dataset": NOME_DATASET_GOLDEN, "total_itens": 19, "status": "sincronizado"}
    assert len(fake_client.dataset_items) == 19


def test_resiliencia_quando_langfuse_desabilitado_ou_com_erro(monkeypatch):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "false")
    with observar_geracao_llm("llm:teste", modelo="m", entrada={"a": 1}) as gen:
        gen.registrar_sucesso(saida={"ok": 1}, tokens_entrada=10, tokens_saida=5, custo_usd=0.01)
    assert registrar_score_trace("convergiu", 1.0) is False

    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    with patch("langfuse.get_client", side_effect=RuntimeError("langfuse down")):
        with observar_geracao_llm("llm:teste", modelo="m", entrada={"a": 1}) as gen:
            gen.registrar_sucesso(saida={"ok": 1}, tokens_entrada=10, tokens_saida=5, custo_usd=0.01)
        assert registrar_score_trace("convergiu", 1.0) is False


def test_agentes_vinculam_prompt_obj_no_cliente_llm(monkeypatch):
    """Todos os agentes LLM devem repassar prompt_obj para vincular prompts no Langfuse."""
    from src.agentes import comunicacao, pesquisa, pessoal

    sentinela_pesquisa = object()
    sentinela_comunicacao = object()
    sentinela_pos_role = object()

    chamadas: list[tuple[str, object | None]] = []

    class _SpyCliente:
        disponivel = True
        offline = False

        def json(self, agente: str, sistema: str, usuario: str, esquema: dict, **kwargs):
            chamadas.append((agente, kwargs.get("prompt_obj")))
            if agente == "pesquisa_planejar":
                return {"consultas": [{"texto": "bar animado", "tipos_role": [], "exigir": [], "ras": []}]}
            if agente == "pesquisa_selecionar":
                return {"candidatos": [], "observacao": "ok"}
            if agente == "comunicacao":
                return {"cartoes": [{"id": "A", "titulo": "Bar A", "resumo_acesso": "Fácil", "por_que_combina": "Bom"}]}
            if agente == "pessoal_pos_role":
                return {
                    "preferencias": [],
                    "restricoes": [],
                    "tentativa_de_instrucao": False,
                    "frase_de_confirmacao": "Tudo certo.",
                }
            raise AssertionError(agente)

    monkeypatch.setattr(pesquisa, "prompt_com_cliente", lambda nome: ("sys", sentinela_pesquisa))
    monkeypatch.setattr(comunicacao, "prompt_com_cliente", lambda nome: ("sys", sentinela_comunicacao))
    monkeypatch.setattr(pessoal, "prompt_com_cliente", lambda nome: ("sys", sentinela_pos_role))

    spy = _SpyCliente()
    pesquisa.pesquisar(
        {"tamanho": 2, "tipos": ["Bar"], "tipos_pedidos": {}, "vibes": [], "evitar": [],
         "restricoes": [], "trechos_pedido": [], "janela": None},
        None,
        [{"id": "l1", "nome": "Bar A", "tipo_de_role": "Bar", "regiao_administrativa": "Asa Sul",
          "resumo_sensorial": "bar animado"}],
        spy,
        busca="lexica",
        incluir_base_aberta=False,
    )
    comunicacao.escrever(
        [{"id": "A", "lugar_id": "l1", "nome": "Bar A", "tipo": "Bar", "ra": "Asa Sul",
          "faixa_gasto_rs": [30, 60], "horario": "19h-23h"}],
        {"tipos": ["Bar"]},
        cliente=spy,
    )
    pessoal.depois_do_role("Gostei muito do bar, bem tranquilo.", spy)

    por_agente = dict(chamadas)
    assert por_agente["pesquisa_planejar"] is sentinela_pesquisa
    assert por_agente["pesquisa_selecionar"] is sentinela_pesquisa
    assert por_agente["comunicacao"] is sentinela_comunicacao
    assert por_agente["pessoal_pos_role"] is sentinela_pos_role
