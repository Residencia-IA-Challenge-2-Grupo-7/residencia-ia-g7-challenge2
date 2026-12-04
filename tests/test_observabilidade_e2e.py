"""Testes de observabilidade HTTP, tratamento global de erros, /health e flush Langfuse (Issue #96)."""
from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient

from src import main as main_mod
from src.salas.rotas import obter_gerenciador


def test_middleware_gera_x_request_id_e_log_estruturado_sem_pii(caplog):
    cliente = TestClient(main_mod.app)
    with caplog.at_level(logging.INFO, logger=main_mod.logger.name):
        resp = cliente.get(
            "/health",
            headers={"X-Token": "tok-super-secreto-123", "X-Auth-Token": "auth-secreto-456"},
        )

    assert resp.status_code == 200
    request_id = resp.headers.get("X-Request-ID")
    assert request_id and len(request_id) >= 8

    logs_http = []
    for rec in caplog.records:
        if rec.name == main_mod.logger.name:
            try:
                payload = json.loads(rec.getMessage())
            except json.JSONDecodeError:
                continue
            if payload.get("evento") == "http_request":
                logs_http.append(payload)

    assert logs_http, "Middleware deve registrar evento JSON http_request"
    ultimo = logs_http[-1]
    assert ultimo["request_id"] == request_id
    assert ultimo["method"] == "GET"
    assert ultimo["path"] == "/health"
    assert ultimo["status_code"] == 200
    assert isinstance(ultimo["duracao_ms"], (int, float))

    texto_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "tok-super-secreto-123" not in texto_logs
    assert "auth-secreto-456" not in texto_logs


def test_middleware_preserva_x_request_id_valido():
    cliente = TestClient(main_mod.app)
    resp = cliente.get("/health", headers={"X-Request-ID": "req-e2e-abc123"})
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID") == "req-e2e-abc123"


def test_erro_validacao_422_retorna_json_padronizado():
    cliente = TestClient(main_mod.app)
    resp = cliente.post("/api/salas", json={"organizador": ""})
    assert resp.status_code == 422
    assert resp.headers.get("X-Request-ID")
    corpo = resp.json()
    assert corpo["erro"] == "dados_invalidos"
    assert corpo["request_id"] == resp.headers["X-Request-ID"]
    assert "nome_role" in corpo["mensagem"]
    assert isinstance(corpo["detail"], list) and len(corpo["detail"]) >= 1


def test_erros_externos_503_504_e_erro_interno_500_sem_stack_trace():
    class _GerenciadorFalho:
        def __init__(self, exc):
            self._exc = exc

        def painel(self, codigo: str):
            raise self._exc

    cliente = TestClient(main_mod.app, raise_server_exceptions=False)
    try:
        main_mod.app.dependency_overrides[obter_gerenciador] = lambda: _GerenciadorFalho(
            TimeoutError("OpenRouter timeout 30s")
        )
        r504 = cliente.get("/api/salas/TESTE1")
        assert r504.status_code == 504
        assert r504.headers.get("X-Request-ID")
        assert r504.json()["erro"] == "tempo_esgotado"
        assert r504.json()["request_id"] == r504.headers["X-Request-ID"]

        main_mod.app.dependency_overrides[obter_gerenciador] = lambda: _GerenciadorFalho(
            ConnectionError("Supabase offline")
        )
        r503 = cliente.get("/api/salas/TESTE1")
        assert r503.status_code == 503
        assert r503.headers.get("X-Request-ID")
        assert r503.json()["erro"] == "servico_indisponivel"

        main_mod.app.dependency_overrides[obter_gerenciador] = lambda: _GerenciadorFalho(
            RuntimeError("segredo_interno_stack_trace_nao_vazar")
        )
        r500 = cliente.get("/api/salas/TESTE1")
        assert r500.status_code == 500
        assert r500.headers.get("X-Request-ID")
        corpo_500 = r500.json()
        assert corpo_500["erro"] == "erro_interno"
        assert corpo_500["request_id"] == r500.headers["X-Request-ID"]
        assert "Traceback" not in r500.text
        assert "segredo_interno_stack_trace_nao_vazar" not in r500.text
    finally:
        main_mod.app.dependency_overrides.clear()


def test_health_e_status_informam_estado_real_dos_componentes(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-teste")
    monkeypatch.setenv("ROLES_REPOSITORIO", "memoria")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setattr(main_mod, "checar_conexao_langfuse", lambda: True)

    cliente = TestClient(main_mod.app)
    r_health = cliente.get("/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "healthy"
    comp = h["componentes"]
    assert comp["llm_openrouter"] == "configurada"
    assert comp["langfuse"] == "conectado"
    assert comp["repositorio"] == "memoria"
    assert comp["supabase"] == "nao_configurado"
    assert comp["supabase_conectado"] is False
    assert comp["base_lugares"]["total"] >= 93
    assert comp["base_lugares"]["ok"] is True

    monkeypatch.setenv("GIT_SHA", "abc1234teste")
    monkeypatch.setenv("SUPABASE_URL", "https://exemplo.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key-teste")
    from src.db import supabase_client as supa_mod

    monkeypatch.setattr(supa_mod, "checar_conexao_supabase", lambda: {"conectado": True, "tipo": "PostgreSQL"})

    r_status = cliente.get("/status")
    assert r_status.status_code == 200
    s = r_status.json()
    assert s["status"] == "online"
    assert s["versao"] == "abc1234teste"
    assert s["telemetria_langfuse"] == "conectado"
    assert s["llm_openrouter"] == "configurada"
    assert s["repositorio"] == "memoria"
    assert s["componentes"]["supabase"] == "conectado"
    assert s["componentes"]["supabase_conectado"] is True
    assert s["base_lugares"]["total"] >= 93


def test_fluxo_critico_salas_executa_flush_telemetria(monkeypatch):
    chamadas = {"count": 0}
    from src.salas import rotas as salas_rotas

    monkeypatch.setattr(salas_rotas, "flush_telemetria", lambda: chamadas.__setitem__("count", chamadas["count"] + 1))

    cliente = TestClient(main_mod.app)
    # Mesmo quando a sala não existe (404), o finally deve garantir flush_telemetria()
    resp = cliente.post("/api/salas/INEXISTENTE/gerar-sugestoes", headers={"X-Token": "tok-x"})
    assert resp.status_code == 404
    assert chamadas["count"] == 1
