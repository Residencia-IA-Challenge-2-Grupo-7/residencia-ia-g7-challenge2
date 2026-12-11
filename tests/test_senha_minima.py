"""Senha mínima de 8 caracteres no cadastro, sem travar quem já tem conta (issue #195)."""
import re
import secrets
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.auth import senhas
from src.auth.repositorio import RepositorioAuthMemoria, Usuario
from src.auth.rotas import SENHA_MINIMA, GerenciadorAuth, trocar_repositorio_auth
from src.main import app

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture
def cliente():
    """API com contas em memória, isoladas deste arquivo."""
    repo = RepositorioAuthMemoria()
    trocar_repositorio_auth(repo)
    try:
        yield TestClient(app), repo
    finally:
        trocar_repositorio_auth(None)


def _cadastro(senha):
    return {"nome": "Marina", "email": f"m.{secrets.token_hex(4)}@exemplo.com", "senha": senha,
            "maior_de_idade": True}


def test_minimo_e_8():
    assert SENHA_MINIMA == 8


@pytest.mark.parametrize("senha", ["", "1234567", "abcdefg"])
def test_cadastro_com_senha_curta_recebe_mensagem_em_portugues(cliente, senha):
    api, _ = cliente
    r = api.post("/api/auth/cadastro", json=_cadastro(senha))
    assert r.status_code == 422
    # A mensagem vem do GerenciadorAuth, não do Pydantic ("String should have at least ..."): é o que o front mostra.
    assert r.json()["detail"]["mensagem"] == "A senha precisa ter pelo menos 8 caracteres."


@pytest.mark.parametrize("senha", ["12345678", "x" * 128])
def test_cadastro_aceita_de_8_a_128(cliente, senha):
    api, _ = cliente
    assert api.post("/api/auth/cadastro", json=_cadastro(senha)).status_code == 201


def test_teto_de_128_continua(cliente):
    api, _ = cliente
    assert api.post("/api/auth/cadastro", json=_cadastro("x" * 129)).status_code == 422


def test_regra_vale_tambem_fora_da_api():
    with pytest.raises(HTTPException) as erro:
        GerenciadorAuth(RepositorioAuthMemoria(), dias_sessao=30).cadastrar("Marina", "m@exemplo.com", "1234567", True)
    assert erro.value.status_code == 422


@pytest.mark.parametrize("senha_antiga", ["abc123", "abc1234"])  # 6 e 7 caracteres: o mínimo antigo era 6
def test_conta_antiga_com_senha_curta_continua_entrando(cliente, senha_antiga):
    api, repo = cliente
    repo.criar_usuario(Usuario(id="u-antiga", nome="Marina", email="antiga@exemplo.com",
                               senha_hash=senhas.gerar_hash_legado(senha_antiga)))
    r = api.post("/api/auth/login", json={"email": "antiga@exemplo.com", "senha": senha_antiga})
    assert r.status_code == 200
    assert r.json()["token"]


def test_front_usa_o_mesmo_minimo_do_backend():
    """O front valida antes de enviar; se os números divergirem, a pessoa vê uma regra e o servidor aplica outra."""
    tsx = (RAIZ / "frontend" / "src" / "pages" / "AuthPage.tsx").read_text(encoding="utf-8")
    assert re.search(rf"^const SENHA_MINIMA = {SENHA_MINIMA};$", tsx, re.M)
    assert "minLength={6}" not in tsx and "mín. 6" not in tsx
