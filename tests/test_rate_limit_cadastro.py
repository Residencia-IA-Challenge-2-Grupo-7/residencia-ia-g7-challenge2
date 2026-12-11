"""Rate-limit no cadastro (issue #238): antes do PBKDF2, sem vazar existência de conta.

Espelha os testes do limitador de login em `tests/test_observabilidade_e2e.py`: o limitador
é trocado por um `LimitadorTaxa` pequeno via `monkeypatch` e o cliente é isolado por
`X-Forwarded-For`. A senha abaixo é só um marcador de teste, como nos demais testes de auth.
"""
import secrets

from fastapi.testclient import TestClient

from src.auth import rotas as auth_rotas
from src.main import app
from src.rate_limit import LimitadorTaxa, limitador_cadastro, limitador_login, limpar_limitadores

cliente = TestClient(app)
_SENHA_DE_TESTE = "segredo123"
_IP_A = "198.51.100.238"
_IP_B = "198.51.100.239"


def _payload_cadastro(email: str) -> dict:
    return {
        "nome": "Marina Costa",
        "email": email,
        "senha": _SENHA_DE_TESTE,
        "maior_de_idade": True,
    }


def _email_unico(rotulo: str) -> str:
    return f"{rotulo}.{secrets.token_hex(4)}@exemplo.com"


def _post_cadastro(payload: dict, ip: str):
    return cliente.post("/api/auth/cadastro", json=payload, headers={"X-Forwarded-For": ip})


def test_abaixo_do_limite_cadastra_e_excedido_retorna_429_generico(monkeypatch):
    limitador = LimitadorTaxa(max_requisicoes=2, janela_segundos=60)
    monkeypatch.setattr(auth_rotas, "limitador_cadastro", limitador)

    email1, email2, email3 = _email_unico("um"), _email_unico("dois"), _email_unico("tres")
    assert _post_cadastro(_payload_cadastro(email1), _IP_A).status_code == 201
    assert _post_cadastro(_payload_cadastro(email2), _IP_A).status_code == 201

    # Acima do MAX na janela: 429 genérico, antes de derivar a senha ou checar duplicado.
    r_429 = _post_cadastro(_payload_cadastro(email3), _IP_A)
    assert r_429.status_code == 429
    assert int(r_429.headers["Retry-After"]) >= 1
    assert r_429.json()["detail"]["erro"] == "limite_requisicoes"
    assert email3 not in r_429.text
    assert _SENHA_DE_TESTE not in r_429.text
    assert "Já existe" not in r_429.text

    # Nem com um e-mail já cadastrado o 429 vira 409: a resposta não revela a existência da conta.
    r_dup = _post_cadastro(_payload_cadastro(email1), _IP_A)
    assert r_dup.status_code == 429
    assert "Já existe" not in r_dup.text

    # A tentativa barrada não criou conta: liberada a janela, o mesmo cadastro passa.
    limitador.limpar()
    assert _post_cadastro(_payload_cadastro(email3), _IP_A).status_code == 201


def test_cadastro_limitado_nao_bloqueia_login_nem_outro_ip(monkeypatch):
    monkeypatch.setattr(
        auth_rotas, "limitador_cadastro", LimitadorTaxa(max_requisicoes=1, janela_segundos=60)
    )

    email = _email_unico("dono")
    assert _post_cadastro(_payload_cadastro(email), _IP_A).status_code == 201
    assert _post_cadastro(_payload_cadastro(_email_unico("bloqueado")), _IP_A).status_code == 429

    # O login segue com o limitador próprio: quem cadastrou continua entrando do mesmo IP.
    r_login = cliente.post(
        "/api/auth/login",
        json={"email": email, "senha": _SENHA_DE_TESTE},
        headers={"X-Forwarded-For": _IP_A},
    )
    assert r_login.status_code == 200

    # Outro IP não é afetado pelo limite do primeiro.
    assert _post_cadastro(_payload_cadastro(_email_unico("outro-ip")), _IP_B).status_code == 201


def test_login_esgotado_nao_bloqueia_cadastro(monkeypatch):
    monkeypatch.setattr(
        auth_rotas, "limitador_login", LimitadorTaxa(max_requisicoes=2, janela_segundos=60)
    )
    monkeypatch.setattr(
        auth_rotas, "limitador_cadastro", LimitadorTaxa(max_requisicoes=10, janela_segundos=60)
    )

    email = _email_unico("login")
    assert _post_cadastro(_payload_cadastro(email), _IP_A).status_code == 201

    payload_login = {"email": email, "senha": "errada"}
    cabecalho = {"X-Forwarded-For": _IP_A}
    assert cliente.post("/api/auth/login", json=payload_login, headers=cabecalho).status_code == 401
    assert cliente.post("/api/auth/login", json=payload_login, headers=cabecalho).status_code == 401
    r_429 = cliente.post("/api/auth/login", json=payload_login, headers=cabecalho)
    assert r_429.status_code == 429
    assert r_429.json()["detail"]["erro"] == "limite_requisicoes"

    # Contadores separados: esgotar o login não tira o cadastro do mesmo IP.
    assert _post_cadastro(_payload_cadastro(_email_unico("apos-login")), _IP_A).status_code == 201


def test_defaults_do_cadastro_espelham_os_do_login_e_limpar_zera_o_contador():
    # Defaults públicos versionados (código, .env.example e IaC): 10 por 60 s, como o login.
    assert (limitador_cadastro.max_requisicoes, limitador_cadastro.janela_segundos) == (10, 60)
    assert (limitador_cadastro.max_requisicoes, limitador_cadastro.janela_segundos) == (
        limitador_login.max_requisicoes,
        limitador_login.janela_segundos,
    )

    chave = f"cadastro:{_IP_A}"
    try:
        limitador_cadastro.limpar()
        for _ in range(limitador_cadastro.max_requisicoes):
            assert limitador_cadastro.permitir(chave) == (True, 0)
        assert limitador_cadastro.permitir(chave)[0] is False

        limpar_limitadores()
        assert limitador_cadastro.permitir(chave) == (True, 0)
    finally:
        limpar_limitadores()
