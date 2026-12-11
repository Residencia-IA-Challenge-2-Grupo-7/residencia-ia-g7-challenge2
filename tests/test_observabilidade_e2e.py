"""Testes de observabilidade HTTP, tratamento global de erros, /health e flush Langfuse (Issue #96)."""
from __future__ import annotations

import json
import logging
import os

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
    assert comp["base_lugares"]["total"] >= 274
    assert comp["base_lugares"]["esperado"] == 274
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
    assert s["base_lugares"]["total"] >= 274
    assert s["base_lugares"]["esperado"] == 274


def test_fluxo_critico_salas_executa_flush_telemetria(monkeypatch):
    chamadas = {"count": 0}
    from src.salas import rotas as salas_rotas

    monkeypatch.setattr(salas_rotas, "flush_telemetria", lambda: chamadas.__setitem__("count", chamadas["count"] + 1))

    cliente = TestClient(main_mod.app)
    # Mesmo quando a sala não existe (404), o finally deve garantir flush_telemetria()
    resp = cliente.post("/api/salas/INEXISTENTE/gerar-sugestoes", headers={"X-Token": "tok-x"})
    assert resp.status_code == 404
    assert chamadas["count"] == 1


_CSP_ESPERADA = (
    "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; frame-src 'none'; "
    "form-action 'self'; object-src 'none'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src 'self' data: blob:; font-src 'self' data: https://fonts.gstatic.com; "
    "connect-src 'self'; media-src 'self' blob:; worker-src 'self' blob:; manifest-src 'self'"
)


def _assert_headers_seguranca_completos(resp):
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Content-Security-Policy") == _CSP_ESPERADA
    assert resp.headers.get("Referrer-Policy") == "no-referrer"
    assert resp.headers.get("Permissions-Policy") == (
        "microphone=(self), camera=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
    )
    assert resp.headers.get("Strict-Transport-Security") == "max-age=31536000; includeSubDomains"


def test_logging_nivel_info_e_headers_seguranca():
    assert main_mod.logger.getEffectiveLevel() <= logging.INFO
    cliente = TestClient(main_mod.app)
    resp = cliente.get("/health")
    _assert_headers_seguranca_completos(resp)


def test_http_exception_inclui_request_id_no_corpo_e_headers_seguranca():
    cliente = TestClient(main_mod.app)
    resp = cliente.get("/api/salas/NAOEXISTE99", headers={"X-Request-ID": "req-404-teste"})
    assert resp.status_code == 404
    assert resp.headers.get("X-Request-ID") == "req-404-teste"
    _assert_headers_seguranca_completos(resp)
    corpo = resp.json()
    assert corpo["request_id"] == "req-404-teste"
    assert "detail" in corpo


def test_headers_seguranca_presentes_em_home_asset_manifest_e_404():
    """CSP/Referrer/Permissions/HSTS valem no SPA (/), em asset estatico, no manifest e em 404."""
    cliente = TestClient(main_mod.app)

    resp_home = cliente.get("/")
    # 200 com frontend/dist presente; 503 (mesmos headers) sem o build -- ver _frontend_spa.
    assert resp_home.status_code in (200, 503)
    _assert_headers_seguranca_completos(resp_home)

    resp_asset = cliente.get("/assets/logos/carro_icone_32.png")
    # 200 quando o checkout traz frontend/public/assets; 404 sem o frontend (ex.: imagem Docker de `make test`).
    asset_existe = os.path.isfile(
        os.path.join(main_mod.FRONTEND_ASSETS_DIR or "", "logos", "carro_icone_32.png")
    )
    assert resp_asset.status_code == (200 if asset_existe else 404)
    _assert_headers_seguranca_completos(resp_asset)

    resp_manifest = cliente.get("/manifest.webmanifest")
    manifest_existe = any(
        os.path.isfile(caminho)
        for caminho in (
            os.path.join(main_mod.FRONTEND_DIST_DIR, "manifest.webmanifest"),
            os.path.join(main_mod.FRONTEND_DIR, "public", "manifest.webmanifest"),
        )
    )
    assert resp_manifest.status_code == (200 if manifest_existe else 404)
    _assert_headers_seguranca_completos(resp_manifest)

    resp_404 = cliente.get("/rota-que-nao-existe-404")
    assert resp_404.status_code == 404
    _assert_headers_seguranca_completos(resp_404)


def test_health_retorna_503_degraded_quando_base_lugares_indisponivel(monkeypatch):
    monkeypatch.setenv("ROLES_REPOSITORIO", "memoria")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setattr(main_mod, "checar_conexao_langfuse", lambda: True)
    monkeypatch.setattr(main_mod, "carregar_base_oficial_leticia", lambda: [])

    cliente = TestClient(main_mod.app)
    resp = cliente.get("/health")
    assert resp.status_code == 503
    corpo = resp.json()
    assert corpo["status"] == "degraded"
    assert "base_lugares_indisponivel" in corpo["motivos"]
    assert corpo["componentes"]["base_lugares"]["ok"] is False
    assert corpo["componentes"]["base_lugares"]["esperado"] == 274


def test_health_retorna_503_degraded_quando_supabase_obrigatorio_falha(monkeypatch):
    monkeypatch.setenv("ROLES_REPOSITORIO", "supabase")
    monkeypatch.setattr(main_mod, "checar_conexao_langfuse", lambda: True)
    from src.db import supabase_client as supa_mod

    monkeypatch.setattr(supa_mod, "checar_conexao_supabase", lambda: {"conectado": False, "erro": "timeout"})
    cliente = TestClient(main_mod.app)
    resp = cliente.get("/health")
    assert resp.status_code == 503
    corpo = resp.json()
    assert corpo["status"] == "degraded"
    assert "supabase_desconectado" in corpo["motivos"]
    assert corpo["componentes"]["supabase_conectado"] is False

    # Quando Supabase reconecta, volta a 200 healthy
    monkeypatch.setattr(supa_mod, "checar_conexao_supabase", lambda: {"conectado": True, "tipo": "PostgreSQL"})
    resp_ok = cliente.get("/health")
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "healthy"


def test_limitador_taxa_janela_deslizante_com_relogio_deterministico():
    from src.rate_limit import LimitadorTaxa

    agora = [100.0]
    lim = LimitadorTaxa(max_requisicoes=2, janela_segundos=30, relogio=lambda: agora[0])
    assert lim.permitir("ip1") == (True, 0)
    agora[0] = 110.0
    assert lim.permitir("ip1") == (True, 0)
    ok, espera = lim.permitir("ip1")
    assert ok is False and espera == 20
    # Outro IP não é afetado
    assert lim.permitir("ip2") == (True, 0)
    # Após expirar a primeira requisição (100 + 30 = 130), volta a permitir
    agora[0] = 131.0
    assert lim.permitir("ip1") == (True, 0)


def test_rate_limit_login_retorna_429_e_isola_por_ip(monkeypatch):
    from src.rate_limit import LimitadorTaxa
    from src.auth import rotas as auth_rotas

    monkeypatch.setattr(auth_rotas, "limitador_login", LimitadorTaxa(max_requisicoes=3, janela_segundos=60))
    cliente = TestClient(main_mod.app)
    payload = {"email": "naoexiste@exemplo.com", "senha": "errada"}

    for _ in range(3):
        r = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.10"})
        assert r.status_code == 401

    r_429 = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.10"})
    assert r_429.status_code == 429
    assert int(r_429.headers["Retry-After"]) >= 1
    assert r_429.headers.get("X-Request-ID")
    corpo = r_429.json()
    assert corpo["request_id"] == r_429.headers["X-Request-ID"]
    assert corpo["detail"]["erro"] == "limite_requisicoes"

    # Outro IP continua livre
    r_outro = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.11"})
    assert r_outro.status_code == 401


def test_rate_limit_comparativo_retorna_429_antes_de_chamar_llm(monkeypatch):
    from src.rate_limit import LimitadorTaxa

    chamadas = {"count": 0}

    def _falso_comparativo(*args, **kwargs):
        chamadas["count"] += 1
        return {"pergunta": "teste", "modo_a_llm_pura": {}, "modo_b_rag": {}}

    monkeypatch.setattr(main_mod, "limitador_comparativo", LimitadorTaxa(max_requisicoes=2, janela_segundos=60))
    monkeypatch.setattr(main_mod, "executar_comparacao_ab", _falso_comparativo)
    monkeypatch.setattr(main_mod, "flush_telemetria", lambda: None)

    cliente = TestClient(main_mod.app)
    for _ in range(2):
        r = cliente.post("/api/comparativo/executar", json={"pergunta": "café"}, headers={"X-Forwarded-For": "198.51.100.5"})
        assert r.status_code == 200

    r_429 = cliente.post("/api/comparativo/executar", json={"pergunta": "café"}, headers={"X-Forwarded-For": "198.51.100.5"})
    assert r_429.status_code == 429
    assert int(r_429.headers["Retry-After"]) >= 1
    assert r_429.headers.get("X-Content-Type-Options") == "nosniff"
    assert r_429.headers.get("X-Frame-Options") == "DENY"
    assert chamadas["count"] == 2
    assert r_429.json()["detail"]["erro"] == "limite_requisicoes"
    assert isinstance(r_429.json()["detail"]["mensagem"], str)


def test_headers_seguranca_presentes_em_todos_os_erros_422_503_504_e_500():
    class _GerenciadorFalho:
        def __init__(self, exc):
            self._exc = exc

        def painel(self, codigo: str):
            raise self._exc

    cliente = TestClient(main_mod.app, raise_server_exceptions=False)
    r422 = cliente.post("/api/salas", json={"organizador": ""})
    assert r422.status_code == 422
    _assert_headers_seguranca_completos(r422)

    try:
        for exc, status_esperado in (
            (TimeoutError("timeout"), 504),
            (ConnectionError("offline"), 503),
            (RuntimeError("falha interna"), 500),
        ):
            main_mod.app.dependency_overrides[obter_gerenciador] = lambda e=exc: _GerenciadorFalho(e)
            resp = cliente.get("/api/salas/TESTE1")
            assert resp.status_code == status_esperado
            assert resp.headers.get("X-Request-ID")
            _assert_headers_seguranca_completos(resp)
    finally:
        main_mod.app.dependency_overrides.clear()


def test_rate_limit_normaliza_x_forwarded_for_multiplos_proxies_e_porta_ipv4(monkeypatch):
    from src.rate_limit import LimitadorTaxa
    from src.auth import rotas as auth_rotas

    monkeypatch.setattr(auth_rotas, "limitador_login", LimitadorTaxa(max_requisicoes=2, janela_segundos=60))
    cliente = TestClient(main_mod.app)
    payload = {"email": "naoexiste@exemplo.com", "senha": "errada"}

    # Mesmo IPv4 com portas efêmeras diferentes atrás de proxy (padrão Azure) deve compartilhar o limite
    r1 = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.50:40001, 10.0.0.1"})
    r2 = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.50:40002, 10.0.0.2"})
    r3 = cliente.post("/api/auth/login", json=payload, headers={"X-Forwarded-For": "203.0.113.50"})
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 429


def test_limitador_taxa_thread_safe_sob_concorrencia():
    from concurrent.futures import ThreadPoolExecutor
    from src.rate_limit import LimitadorTaxa

    lim = LimitadorTaxa(max_requisicoes=5, janela_segundos=60)
    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(pool.map(lambda _: lim.permitir("ip-concorrente")[0], range(20)))
    assert resultados.count(True) == 5
    assert resultados.count(False) == 15


def test_limitador_taxa_respeita_teto_de_chaves_em_memoria(monkeypatch):
    from src import rate_limit as rl

    monkeypatch.setattr(rl, "_MAX_CHAVES_MEMORIA", 3)
    lim = rl.LimitadorTaxa(max_requisicoes=2, janela_segundos=60)
    for i in range(10):
        ok, _ = lim.permitir(f"ip-{i}")
        assert ok is True
    assert len(lim._registros) <= 3
