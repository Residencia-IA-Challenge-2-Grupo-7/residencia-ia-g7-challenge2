def test_ambiente_container_ok():
    """
    Smoke test: garante que o ambiente Python e as dependências essenciais
    carregam com sucesso.
    """
    import fastapi
    import httpx
    import langfuse
    import langgraph
    import numpy
    import pydantic

    assert fastapi.__version__
    assert httpx.__version__
    assert langfuse is not None
    assert langgraph is not None
    assert numpy.__version__
    assert pydantic.__version__


def test_api_rotas_carregadas():
    """Garante que a aplicação FastAPI inicializa com o SPA React e todas as rotas de API."""
    from src.main import app

    assert app.title == "Orquestrador de Roles - RAG API"
    rotas = [getattr(route, "path", None) for route in app.routes]
    for rota in ("/", "/como-funciona", "/meus-dados", "/votacao", "/resultado", "/status", "/health", "/telemetria/status", "/rag/buscar"):
        assert rota in rotas

    # Rotas legadas de HTML removidas (Issue #125)
    for rota_removida in ("/app", "/entregaveis", "/hub", "/comparativo", "/api/entregaveis/arquivo"):
        assert rota_removida not in rotas

    caminhos = app.openapi()["paths"]
    for rota in (
        "/api/salas",
        "/api/salas/{codigo}",
        "/api/salas/{codigo}/participantes",
        "/api/salas/{codigo}/gerar-sugestoes",
        "/api/salas/{codigo}/votar",
        "/api/salas/{codigo}/despesas",
        "/api/salas/{codigo}/despesas/{despesa_id}",
        "/api/salas/{codigo}/despesas/{despesa_id}/pix",
        "/api/salas/{codigo}/despesas/{despesa_id}/rateios/{devedor_id}/pagar",
        "/api/auth/cadastro",
        "/api/auth/login",
        "/api/auth/me",
        "/api/auth/salas",
        "/api/voz",
        "/api/comparativo/golden",
        "/api/comparativo/executar",
        "/api/comparativo/avaliar",
    ):
        assert rota in caminhos


def test_spa_react_servido_na_raiz():
    """Valida que a raiz serve o bundle compilado do SPA React (ou JSON quando solicitado) e redireciona /sala/{codigo}."""
    import os
    from fastapi.testclient import TestClient
    from src.main import FRONTEND_DIST_DIR, app

    client = TestClient(app)

    res_html = client.get("/", headers={"Accept": "text/html"})
    dist_pronto = os.path.isfile(os.path.join(FRONTEND_DIST_DIR, "index.html"))
    if dist_pronto or os.environ.get("CI"):
        assert res_html.status_code == 200
        assert 'id="root"' in res_html.text
    else:
        assert res_html.status_code == 503

    res_json = client.get("/", headers={"Accept": "application/json"})
    assert res_json.status_code == 200
    assert res_json.json()["status"] == "online"

    res_legado = client.get("/sala/ROLE-7KQ2", follow_redirects=False)
    assert res_legado.status_code == 307
    assert res_legado.headers["location"] == "/?codigo=ROLE-7KQ2"


def test_manifest_pwa_servido():
    """Valida que /manifest.webmanifest é servido corretamente para suporte PWA (RNF-09 / Issue #132)."""
    from fastapi.testclient import TestClient
    from src.main import app

    client = TestClient(app)
    res = client.get("/manifest.webmanifest")
    assert res.status_code == 200
    assert "manifest+json" in res.headers.get("content-type", "")
    dados = res.json()
    assert dados["name"]
    assert dados["start_url"] == "/"
    assert dados["display"] == "standalone"
    assert any(icone.get("sizes") == "192x192" for icone in dados.get("icons", []))
    assert any(icone.get("sizes") == "512x512" for icone in dados.get("icons", []))


def test_simulacao_rag_telemetria():
    """Valida a execução da função de busca do RAG com observabilidade."""
    from src.telemetria.telemetria import simular_recuperacao_rag

    resultado = simular_recuperacao_rag("date calmo na Asa Sul", top_k=2)
    assert "resultados" in resultado
    assert len(resultado["resultados"]) == 2
    assert resultado["status_sla"] == "conforme_rnf_14"
