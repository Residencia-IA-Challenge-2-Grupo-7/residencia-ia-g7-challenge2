"""Testes de cadastro, login, perfil e vínculo de salas (/api/auth)."""
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.auth.repositorio import RepositorioAuthMemoria
from src.auth.rotas import GerenciadorAuth, _criar_repositorio_auth, _token_hash, trocar_repositorio_auth
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import SupabaseClient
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


class RelogioFalso:
    """Um relógio que só anda quando o teste manda, para testar vencimento sem esperar 30 dias."""

    def __init__(self):
        self.agora = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.agora


def _status_ao_autenticar(auth: GerenciadorAuth, token: str) -> int:
    try:
        auth.autenticar(token)
        return 200
    except HTTPException as e:
        return e.status_code


def test_sessao_vence_depois_do_prazo():
    relogio = RelogioFalso()
    auth = GerenciadorAuth(dias_sessao=30, relogio=relogio)
    _, token = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    relogio.agora += timedelta(days=29, hours=23)
    assert _status_ao_autenticar(auth, token) == 200

    relogio.agora += timedelta(hours=1)  # 30 dias exatos
    assert _status_ao_autenticar(auth, token) == 401

    # Um login novo abre outra sessão, com prazo contado de agora
    _, token_novo = auth.login("marina@exemplo.com", "segredo123")
    assert _status_ao_autenticar(auth, token_novo) == 200


def test_logout_revoga_so_a_sessao_usada():
    auth = GerenciadorAuth(dias_sessao=30, relogio=RelogioFalso())
    _, token_celular = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)
    _, token_notebook = auth.login("marina@exemplo.com", "segredo123")

    auth.logout(token_celular)
    assert _status_ao_autenticar(auth, token_celular) == 401
    assert _status_ao_autenticar(auth, token_notebook) == 200

    auth.logout(token_celular)  # repetir o logout não dá erro
    auth.logout(None)


def test_prazo_da_sessao_vem_do_ambiente(monkeypatch):
    relogio = RelogioFalso()
    monkeypatch.setenv("AUTH_SESSAO_DIAS", "1")
    auth = GerenciadorAuth(relogio=relogio)
    _, token = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    relogio.agora += timedelta(days=1)
    assert _status_ao_autenticar(auth, token) == 401


@pytest.mark.parametrize("valor", ["0", "-3", "trinta"])
def test_prazo_invalido_no_ambiente_impede_subir(monkeypatch, valor):
    monkeypatch.setenv("AUTH_SESSAO_DIAS", valor)
    with pytest.raises(RuntimeError, match="AUTH_SESSAO_DIAS"):
        GerenciadorAuth()


def test_organizador_que_abre_a_propria_sala_continua_organizador():
    """O front vincula como organizador ao criar a sala e como participante ao abri-la (App.tsx)."""
    email = f"org.{secrets.token_hex(4)}@exemplo.com"
    token = cliente.post(
        "/api/auth/cadastro",
        json={"nome": "Org", "email": email, "senha": "segredo123", "maior_de_idade": True},
    ).json()["token"]
    cod = cliente.post(
        "/api/salas",
        json={"nome_role": "Sábado", "organizador": "Org", "maior_de_idade": True},
    ).json()["codigo"]
    cabecalho = {"X-Auth-Token": token}

    cliente.post("/api/auth/salas", headers=cabecalho, json={"codigo": cod, "papel": "organizador"})
    r = cliente.post("/api/auth/salas", headers=cabecalho, json={"codigo": cod, "papel": "participante"})

    assert r.status_code == 200
    assert [s["papel"] for s in r.json()["salas_vinculadas"] if s["codigo"] == cod] == ["organizador"]


def test_repositorio_de_auth_segue_roles_repositorio(monkeypatch):
    monkeypatch.delenv("ROLES_REPOSITORIO", raising=False)
    assert isinstance(_criar_repositorio_auth(), RepositorioAuthMemoria)

    monkeypatch.setenv("ROLES_REPOSITORIO", "Supabase")  # maiúsculas e espaços não importam
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    assert isinstance(_criar_repositorio_auth(), RepositorioAuthSQL)

    monkeypatch.setenv("ROLES_REPOSITORIO", "redis")
    with pytest.raises(RuntimeError, match="ROLES_REPOSITORIO"):
        _criar_repositorio_auth()


def test_login_apaga_sessoes_encerradas():
    relogio = RelogioFalso()
    repo = RepositorioAuthMemoria()
    auth = GerenciadorAuth(repo, dias_sessao=30, relogio=relogio)
    _, token_velho = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    relogio.agora += timedelta(days=31)
    auth.login("marina@exemplo.com", "segredo123")

    assert repo.obter_sessao(_token_hash(token_velho)) is None


@pytest.fixture
def auth_no_banco(tmp_path):
    """A API gravando num SQLite temporário; `reiniciar()` troca por um repositório novo no mesmo arquivo."""
    arquivo = tmp_path / "auth.db"
    clientes = []

    def reiniciar():
        clientes.append(SupabaseClient(db_path=arquivo))
        trocar_repositorio_auth(RepositorioAuthSQL(clientes[-1]))

    reiniciar()
    yield reiniciar
    trocar_repositorio_auth(None)
    for c in clientes:
        c.fechar()


def test_api_mantem_conta_sessao_e_salas_depois_de_reiniciar(auth_no_banco):
    r = cliente.post(
        "/api/auth/cadastro",
        json={"nome": "Marina", "email": "marina@exemplo.com", "senha": "segredo123", "maior_de_idade": True},
    )
    token = r.json()["token"]
    cod = cliente.post(
        "/api/salas",
        json={"nome_role": "Sexta", "organizador": "Marina", "maior_de_idade": True},
    ).json()["codigo"]
    cliente.post("/api/auth/salas", headers={"X-Auth-Token": token}, json={"codigo": cod, "papel": "organizador"})

    auth_no_banco()  # "reinicia" a parte de contas: nada fica na memória do repositório antigo

    r_me = cliente.get("/api/auth/me", headers={"X-Auth-Token": token})
    assert r_me.status_code == 200
    assert r_me.json()["usuario"]["email"] == "marina@exemplo.com"
    assert [s["codigo"] for s in r_me.json()["salas_vinculadas"]] == [cod]

    r_login = cliente.post("/api/auth/login", json={"email": "marina@exemplo.com", "senha": "segredo123"})
    assert r_login.status_code == 200


def test_get_salas_lista_o_historico_da_conta():
    email = f"hist.{secrets.token_hex(4)}@exemplo.com"
    token = cliente.post(
        "/api/auth/cadastro",
        json={"nome": "Hist", "email": email, "senha": "segredo123", "maior_de_idade": True},
    ).json()["token"]
    cabecalho = {"X-Auth-Token": token}

    assert cliente.get("/api/auth/salas", headers=cabecalho).json() == {"salas_vinculadas": []}

    codigos = []
    for nome in ("Primeira", "Segunda", "Terceira"):
        cod = cliente.post(
            "/api/salas", json={"nome_role": nome, "organizador": "Hist", "maior_de_idade": True}
        ).json()["codigo"]
        cliente.post("/api/auth/salas", headers=cabecalho, json={"codigo": cod, "papel": "organizador"})
        codigos.append(cod)

    r = cliente.get("/api/auth/salas", headers=cabecalho)
    assert r.status_code == 200
    salas = r.json()["salas_vinculadas"]
    assert [s["codigo"] for s in salas] == codigos[::-1]  # a mais recente primeiro
    assert salas[0]["nome_role"] == "Terceira"
    assert set(salas[0]) == {"codigo", "nome_role", "status", "preencheram", "papel"}  # mesmo formato do POST
    assert token not in r.text

    r_um = cliente.get("/api/auth/salas", params={"limite": 1}, headers=cabecalho)
    assert [s["codigo"] for s in r_um.json()["salas_vinculadas"]] == [codigos[-1]]


def test_get_salas_exige_sessao_e_limite_valido():
    assert cliente.get("/api/auth/salas").status_code == 401
    assert cliente.get("/api/auth/salas", headers={"X-Auth-Token": "inventado"}).status_code == 401

    email = f"lim.{secrets.token_hex(4)}@exemplo.com"
    token = cliente.post(
        "/api/auth/cadastro",
        json={"nome": "Lim", "email": email, "senha": "segredo123", "maior_de_idade": True},
    ).json()["token"]
    for limite in (0, 101):
        r = cliente.get("/api/auth/salas", params={"limite": limite}, headers={"X-Auth-Token": token})
        assert r.status_code == 422
