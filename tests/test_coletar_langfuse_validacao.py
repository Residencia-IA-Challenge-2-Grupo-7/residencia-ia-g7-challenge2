"""Testes do coletor de números do Langfuse para a validação com usuários (issue #137).

Sem rede: a API do Langfuse é trocada por um dicionário de respostas falsas (`buscar_json`),
no formato atual: v2 observations + v3 scores (a v1 de traces foi removida em 16/11/2026).
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from typing import Any

import pytest

from eval import coletar_langfuse_validacao as col

AGORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
SEGREDO = "Maria saindo de Ceilândia com teto de R$ 47"


def _observacoes(**extra: Any) -> list[dict[str, Any]]:
    base = [
        {"type": "SPAN", "name": "grafo_sala_multiagente", "isRootObservation": True,
         "traceId": "trace-abc", "startTime": "2026-12-10T14:00:00Z",
         "endTime": "2026-12-10T14:00:27.61Z", "input": {"membros": SEGREDO}},
        {"type": "GENERATION", "name": "llm:pesquisa_planejar", "level": "DEFAULT",
         "totalCost": 0.0001},
        {"type": "GENERATION", "name": "llm:comunicacao", "level": "DEFAULT",
         "totalCost": 0.002676, "output": SEGREDO},
        {"type": "GENERATION", "name": "llm:juiz_comunicacao", "level": "ERROR"},
    ]
    indice = extra.pop("indice", None)
    if indice is not None:
        base[indice].update(extra)
    elif extra:
        base.append(extra)
    return base


def _scores(**extra: Any) -> list[dict[str, Any]]:
    base = [
        {"name": "convergiu", "value": 1.0, "timestamp": "2026-12-10T14:00:00Z"},
        {"name": "cartoes_gerados", "value": 3, "timestamp": "2026-12-10T14:00:00Z"},
        {"name": "privacidade_rnf02", "value": 0.0, "timestamp": "2026-12-10T14:01:00Z"},
        {"name": "privacidade_rnf02", "value": 1.0, "timestamp": "2026-12-10T14:05:00Z"},
        {"name": "clareza_tom_cartoes", "value": 0.79, "timestamp": "2026-12-10T14:05:00Z"},
        {"name": "comentario", "value": "texto", "timestamp": "2026-12-10T14:05:00Z"},
    ]
    base.extend(extra.values())
    return base


def _api(observacoes_by_trace=None, scores_by_trace=None, raizes_by_session=None):
    chamadas: list[tuple[str, Any]] = []

    def buscar_json(caminho: str, params=None):
        chamadas.append((caminho, params))
        params = params or {}
        if caminho == "/api/public/v2/observations":
            if "traceId" in params:
                return {"data": list((observacoes_by_trace or {}).get(params["traceId"], []))}
            return {"data": list((raizes_by_session or {}).get(params.get("sessionId"), []))}
        if caminho == "/api/public/v3/scores":
            return {"data": list((scores_by_trace or {}).get(params.get("traceId"), []))}
        raise AssertionError(f"caminho inesperado: {caminho}")

    buscar_json.chamadas = chamadas  # type: ignore[attr-defined]
    return buscar_json


def _api_padrao(observacoes=None, scores=None):
    return _api(
        observacoes_by_trace={"trace-abc": _observacoes() if observacoes is None else observacoes},
        scores_by_trace={"trace-abc": _scores() if scores is None else scores},
    )


def _ler(caminho):
    with caminho.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_resumo_tem_so_os_numeros_da_m5():
    r = col.resumir_observacoes("trace-abc", _observacoes(), _scores())
    assert r == {
        "trace_id": "trace-abc",
        "duracao_s": 27.61,
        "chamadas_llm": 3,
        "erros_llm": 1,
        "custo_usd": pytest.approx(0.002776),
        "cartoes_gerados": 3,
        "motor_inferido": "multiagente_langgraph",
        "privacidade_rnf02": 1.0,  # a nota mais recente vence
        "clareza_tom_cartoes": 0.79,
    }


def test_sem_convergencia_o_motor_e_o_de_regras():
    r = col.resumir_observacoes("trace-abc", _observacoes(),
                                [{"name": "convergiu", "value": 0.0, "timestamp": "t"}])
    assert r["motor_inferido"] == "regras"
    r = col.resumir_observacoes("trace-abc", _observacoes(), [])
    assert r["motor_inferido"] == "regras"
    # API v3 devolve score booleano como true/false, não como 1.0/0.0.
    r = col.resumir_observacoes("trace-abc", _observacoes(),
                                [{"name": "convergiu", "value": True, "timestamp": "t"}])
    assert r["motor_inferido"] == "multiagente_langgraph"


def test_reservas_de_duracao_e_custo():
    observacoes = [
        {"type": "GENERATION", "startTime": "2026-12-10T14:00:00Z", "endTime": "2026-12-10T14:00:05Z",
         "calculatedTotalCost": 0.001},
        {"type": "GENERATION", "startTime": "2026-12-10T14:00:10Z", "endTime": "2026-12-10T14:00:30.5Z",
         "totalCost": 0.002},
    ]
    r = col.resumir_observacoes("trace-abc", observacoes, [])
    assert r["duracao_s"] == 30.5
    assert r["custo_usd"] == pytest.approx(0.003)

    so_score = [{"name": "custo_total_usd", "value": 0.004, "timestamp": "t"}]
    r = col.resumir_observacoes("trace-abc", [], so_score)
    assert r["duracao_s"] is None
    assert r["custo_usd"] == 0.004


def test_notas_ausentes_ficam_vazias_e_nao_viram_zero(tmp_path):
    saida = tmp_path / "langfuse.csv"
    api = _api_padrao(scores=[])
    col.coletar("R1", trace_id="trace-abc", buscar_json=api, caminho=saida, agora=AGORA)
    linha = _ler(saida)[0]
    assert linha["privacidade_rnf02"] == ""
    assert linha["clareza_tom_cartoes"] == ""
    assert linha["cartoes_gerados"] == ""


def test_grava_csv_sem_nenhum_texto_do_trace(tmp_path):
    saida = tmp_path / "sub" / "langfuse.csv"
    api = _api_padrao()
    col.coletar("R1", trace_id="trace-abc", buscar_json=api, caminho=saida, agora=AGORA)

    conteudo = saida.read_text(encoding="utf-8")
    for pedaco in ("Maria", "Ceilândia", "47", "ROLE-TEST"):
        assert pedaco not in conteudo
    linhas = _ler(saida)
    assert list(linhas[0].keys()) == list(col.COLUNAS)
    assert linhas[0]["coletado_em"] == "2026-12-10T15:00:00Z"
    assert linhas[0]["custo_usd"] == "0.002776"
    assert linhas[0]["traces_na_sessao"] == ""


def test_sessao_usa_o_trace_mais_recente_e_nao_grava_o_codigo(tmp_path):
    saida = tmp_path / "langfuse.csv"
    raizes = [
        {"type": "SPAN", "name": "grafo_sala_multiagente", "isRootObservation": True,
         "traceId": "trace-velho", "sessionId": "sala:ROLE-TEST",
         "startTime": "2026-12-10T13:00:00Z"},
        {"type": "SPAN", "name": "grafo_sala_multiagente", "isRootObservation": True,
         "traceId": "trace-abc", "sessionId": "sala:ROLE-TEST",
         "startTime": "2026-12-10T14:00:00Z"},
        {"type": "SPAN", "name": "outra_coisa", "isRootObservation": True,
         "traceId": "trace-fora", "sessionId": "sala:ROLE-TEST",
         "startTime": "2026-12-10T15:00:00Z"},
    ]
    api = _api(
        observacoes_by_trace={"trace-abc": _observacoes()},
        scores_by_trace={"trace-abc": _scores()},
        raizes_by_session={"sala:ROLE-TEST": raizes},
    )
    linha = col.coletar("R2", sessao="sala:ROLE-TEST", buscar_json=api, caminho=saida, agora=AGORA)

    assert linha["trace_id"] == "trace-abc"
    assert linha["traces_na_sessao"] == 2
    assert api.chamadas[0][0] == "/api/public/v2/observations"
    assert api.chamadas[0][1]["sessionId"] == "sala:ROLE-TEST"
    assert "ROLE-TEST" not in saida.read_text(encoding="utf-8")


def test_rodar_de_novo_substitui_a_linha_e_mantem_a_ordem(tmp_path):
    saida = tmp_path / "langfuse.csv"
    api = _api_padrao()
    col.coletar("R2", trace_id="trace-abc", buscar_json=api, caminho=saida, agora=AGORA)
    col.coletar("R10", trace_id="trace-abc", buscar_json=api, caminho=saida, agora=AGORA)
    col.coletar("R1", trace_id="trace-abc", buscar_json=api, caminho=saida, agora=AGORA)

    obs30 = _observacoes()
    obs30[0] = {**obs30[0], "endTime": "2026-12-10T14:00:30Z"}
    api2 = _api_padrao(observacoes=obs30)
    col.coletar("R2", trace_id="trace-abc", buscar_json=api2, caminho=saida, agora=AGORA)

    linhas = _ler(saida)
    assert [l["rodada"] for l in linhas] == ["R1", "R2", "R10"]
    assert linhas[1]["duracao_s"] == "30"


@pytest.mark.parametrize(
    "kwargs, mensagem",
    [
        ({"rodada": "rodada1", "trace_id": "x"}, "Rodada inválida"),
        ({"rodada": "R1"}, "só um dos dois"),
        ({"rodada": "R1", "trace_id": "x", "sessao": "sala:Y"}, "só um dos dois"),
    ],
)
def test_entradas_invalidas(tmp_path, kwargs, mensagem):
    with pytest.raises(col.ErroColeta, match=mensagem):
        col.coletar(buscar_json=_api({}), caminho=tmp_path / "x.csv", **kwargs)


def test_recusa_trace_de_outro_tipo(tmp_path):
    obs = _observacoes()
    obs[0] = {**obs[0], "name": "llm_pura"}
    api = _api_padrao(observacoes=obs, scores=[])
    with pytest.raises(col.ErroColeta, match="llm_pura"):
        col.coletar("R1", trace_id="trace-abc", buscar_json=api, caminho=tmp_path / "x.csv")
    assert not (tmp_path / "x.csv").exists()


def test_sessao_sem_trace(tmp_path):
    api = _api({})
    with pytest.raises(col.ErroColeta, match="Nenhum trace"):
        col.coletar("R1", sessao="sala:ROLE-NADA", buscar_json=api, caminho=tmp_path / "x.csv")


def test_sem_chaves_explica_o_que_falta(monkeypatch):
    monkeypatch.setattr("src.telemetria._env.carregar_env", lambda: None)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    with pytest.raises(col.ErroColeta, match="LANGFUSE_PUBLIC_KEY"):
        col._cliente_http()


class _Resposta:
    def __init__(self, status: int, corpo: Any = None):
        self.status_code, self._corpo = status, corpo
        self.ok = 200 <= status < 300

    def json(self):
        return self._corpo


@pytest.mark.parametrize(
    "efeito, mensagem",
    [
        (_Resposta(401), "HTTP 401"),
        (_Resposta(404), "não encontrado"),
        (_Resposta(500), "HTTP 500"),
        ("conexao", "Não consegui falar"),
    ],
)
def test_erros_http_viram_mensagens_claras(monkeypatch, efeito, mensagem):
    import requests

    monkeypatch.setattr("src.telemetria._env.carregar_env", lambda: None)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-teste")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-teste")

    def get(self, url, params=None, timeout=None):
        assert url.startswith("https://cloud.langfuse.com/api/public/")
        if efeito == "conexao":
            raise requests.ConnectionError("sem rede")
        return efeito

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    buscar = col._cliente_http()
    with pytest.raises(col.ErroColeta, match=mensagem):
        buscar("/api/public/v2/observations", {"traceId": "trace-abc"})
