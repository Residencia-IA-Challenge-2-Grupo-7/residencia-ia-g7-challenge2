"""Testes do modo demo para portfólio (sem cadastro oficial, 3 salas pré-criadas e sem custo de LLM)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.auth.repositorio import RepositorioAuthMemoria
from src.auth.rotas import trocar_repositorio_auth
from src.main import app
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.rotas import obter_gerenciador


def test_modo_demo_fluxo_completo(monkeypatch):
    monkeypatch.setenv("ROLES_MODO_DEMO", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "0")

    trocar_repositorio_auth(RepositorioAuthMemoria())
    gerenciador_demo = GerenciadorSalas()
    app.dependency_overrides[obter_gerenciador] = lambda: gerenciador_demo

    try:
        client = TestClient(app)

        # 1) Status demo ativo
        r_status = client.get("/api/auth/demo-status")
        assert r_status.status_code == 200
        assert r_status.json() == {"modo_demo": True}

        # 2) Cadastro oficial bloqueado no modo demo
        r_cad = client.post(
            "/api/auth/cadastro",
            json={
                "nome": "Teste",
                "email": "teste@exemplo.com",
                "senha": "SenhaForte123",
                "maior_de_idade": True,
            },
        )
        assert r_cad.status_code == 403

        # 3) Login 1-clique na conta demo cria usuário + 3 salas em estágios distintos
        r_demo = client.post("/api/auth/demo")
        assert r_demo.status_code == 200
        dados = r_demo.json()
        assert dados["token"]
        assert dados["usuario"]["nome"] == "Visitante Demo"

        salas = dados["salas_vinculadas"]
        assert len(salas) == 3
        statuses = {s["status"] for s in salas}
        assert statuses == {"coletando", "votacao", "orquestrado"}

        creds = dados["demo_credenciais"]
        assert set(creds.keys()) == {s["codigo"] for s in salas}

        # 4) Sala orquestrada já possui despesa e rateio Pix acessível com o token retornado
        sala_res = next(s for s in salas if s["status"] == "orquestrado")
        tok_org = creds[sala_res["codigo"]]["token_organizador"]
        r_desp = client.get(
            f"/api/salas/{sala_res['codigo']}/despesas",
            headers={"X-Token": tok_org},
        )
        assert r_desp.status_code == 200
        assert len(r_desp.json()["despesas"]) >= 1
    finally:
        app.dependency_overrides.pop(obter_gerenciador, None)
        trocar_repositorio_auth(None)
