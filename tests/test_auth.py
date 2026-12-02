"""Testes de cadastro, login, perfil e vínculo de salas (/api/auth)."""
import secrets

from fastapi.testclient import TestClient

from src.main import app

cliente = TestClient(app)


def test_cadastro_login_perfil_e_vinculo_de_sala():
    email = f"marina.{secrets.token_hex(4)}@exemplo.com"

    # Menor de idade é bloqueado (RF-01)
    r_menor = cliente.post(
        "/api/auth/cadastro",
        json={
            "nome": "Menor",
            "email": email,
            "senha": "segredo123",
            "maior_de_idade": False,
        },
    )
    assert r_menor.status_code == 403

    # Cadastro válido
    r_cad = cliente.post(
        "/api/auth/cadastro",
        json={
            "nome": "Marina Costa",
            "email": email,
            "senha": "segredo123",
            "maior_de_idade": True,
            "bairro_padrao": "Asa Norte (SQN 208)",
            "transporte_padrao": "Uber / 99",
        },
    )
    assert r_cad.status_code == 201
    dados = r_cad.json()
    assert dados["usuario"]["nome"] == "Marina Costa"
    assert dados["usuario"]["email"] == email
    assert "senha_hash" not in dados["usuario"]
    token = dados["token"]

    # E-mail duplicado retorna 409
    r_dup = cliente.post(
        "/api/auth/cadastro",
        json={
            "nome": "Outra Marina",
            "email": email,
            "senha": "segredo123",
            "maior_de_idade": True,
        },
    )
    assert r_dup.status_code == 409

    # Login com senha errada retorna 401
    r_err = cliente.post("/api/auth/login", json={"email": email, "senha": "errada"})
    assert r_err.status_code == 401

    # Login válido
    r_login = cliente.post("/api/auth/login", json={"email": email, "senha": "segredo123"})
    assert r_login.status_code == 200
    token_login = r_login.json()["token"]

    # Atualiza perfil
    r_put = cliente.put(
        "/api/auth/me",
        headers={"X-Auth-Token": token_login},
        json={"bairro_padrao": "Águas Claras", "transporte_padrao": "Metrô DF"},
    )
    assert r_put.status_code == 200
    assert r_put.json()["usuario"]["bairro_padrao"] == "Águas Claras"

    # Cria sala e vincula à conta
    r_sala = cliente.post(
        "/api/salas",
        json={"nome_role": "Sexta Auth", "organizador": "Marina Costa", "maior_de_idade": True},
    )
    assert r_sala.status_code == 201
    cod = r_sala.json()["codigo"]

    r_vinc = cliente.post(
        "/api/auth/salas",
        headers={"X-Auth-Token": token_login},
        json={"codigo": cod, "papel": "organizador"},
    )
    assert r_vinc.status_code == 200
    assert any(s["codigo"] == cod and s["papel"] == "organizador" for s in r_vinc.json()["salas_vinculadas"])

    # Logout invalida o token usado
    assert cliente.post("/api/auth/logout", headers={"X-Auth-Token": token_login}).status_code == 200
    assert cliente.get("/api/auth/me", headers={"X-Auth-Token": token_login}).status_code == 401
    assert cliente.get("/api/auth/me", headers={"X-Auth-Token": token}).status_code == 200
