"""Testes de cadastro, login, perfil e vínculo de salas (/api/auth)."""
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import re

from src.auth.repositorio import RepositorioAuthMemoria
from src.auth.rotas import GerenciadorAuth, _criar_repositorio_auth, _token_hash, trocar_repositorio_auth
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.main import app
from src.salas import rotas as salas_rotas
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria as RepositorioSalasMemoria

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
        headers={"X-Auth-Token": token_login, "X-Token": r_sala.json()["token_organizador"]},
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
    sala = cliente.post(
        "/api/salas",
        json={"nome_role": "Sábado", "organizador": "Org", "maior_de_idade": True},
    ).json()
    cod = sala["codigo"]
    cabecalho = {"X-Auth-Token": token}

    cliente.post(
        "/api/auth/salas",
        headers={**cabecalho, "X-Token": sala["token_organizador"]},
        json={"codigo": cod, "papel": "organizador"},
    )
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
    sala = cliente.post(
        "/api/salas",
        json={"nome_role": "Sexta", "organizador": "Marina", "maior_de_idade": True},
    ).json()
    cod = sala["codigo"]
    cliente.post(
        "/api/auth/salas",
        headers={"X-Auth-Token": token, "X-Token": sala["token_organizador"]},
        json={"codigo": cod, "papel": "organizador"},
    )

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
        sala = cliente.post(
            "/api/salas", json={"nome_role": nome, "organizador": "Hist", "maior_de_idade": True}
        ).json()
        cod = sala["codigo"]
        cliente.post(
            "/api/auth/salas",
            headers={**cabecalho, "X-Token": sala["token_organizador"]},
            json={"codigo": cod, "papel": "organizador"},
        )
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



# ------------------------------------------------------------------ ponta a ponta (issue #117)
# Critérios de aceitação: contas, sessões, perfil e salas no banco sobrevivem a reinícios; convidados
# continuam entrando por código sem conta; nenhuma resposta expõe senha_hash nem o token fora do login.

SENHA = "segredo123"
_RE_PBKDF2 = re.compile(r"[0-9a-f]{32}\$[0-9a-f]{64}")  # formato do senha_hash: salt$hash


@pytest.fixture
def app_no_banco(tmp_path, monkeypatch):
    """Salas e contas no mesmo SQLite temporário, como com ROLES_REPOSITORIO=supabase.

    `reiniciar()` descarta os objetos e abre o mesmo arquivo de novo: só sobrevive o que está no banco.
    """
    arquivo = tmp_path / "app.db"
    clientes = []

    def reiniciar():
        salas_db, auth_db = SupabaseClient(db_path=arquivo), SupabaseClient(db_path=arquivo)
        clientes.extend([salas_db, auth_db])
        monkeypatch.setattr(
            salas_rotas,
            "_gerenciador",
            GerenciadorSalas(RepositorioSupabase(salas_db), relogio=lambda: datetime(2026, 4, 14, 15, 0)),
        )
        trocar_repositorio_auth(RepositorioAuthSQL(auth_db))

    reiniciar()
    yield reiniciar
    trocar_repositorio_auth(None)
    for c in clientes:
        c.fechar()


def _cadastrar(nome="Marina Costa", email="marina@exemplo.com"):
    r = cliente.post(
        "/api/auth/cadastro",
        json={"nome": nome, "email": email, "senha": SENHA, "maior_de_idade": True},
    )
    assert r.status_code == 201
    return r.json()["token"]


def _criar_sala(nome_role="Sexta no Beirute", organizador="Marina"):
    """Cria a sala e devolve `(codigo, token_organizador)`."""
    r = cliente.post("/api/salas", json={"nome_role": nome_role, "organizador": organizador, "maior_de_idade": True})
    assert r.status_code == 201
    return r.json()["codigo"], r.json()["token_organizador"]


def _convidado_entra(codigo, nome="Bia", cabecalhos=None):
    r = cliente.post(
        f"/api/salas/{codigo}/participantes",
        headers=cabecalhos or {},
        json={"nome": nome, "maior_de_idade": True, "origem": "Guará", "horarios": "amanhã à noite",
              "teto": "50", "preferencias": "barzinho"},
    )
    assert r.status_code == 201, r.text
    return r.json()["participante_id"], r.json()["token"]


def test_fluxo_completo_sobrevive_a_reinicios_com_tudo_no_banco(app_no_banco):
    token = _cadastrar()
    cab = {"X-Auth-Token": token}
    cliente.put("/api/auth/me", headers=cab, json={"bairro_padrao": "Águas Claras", "transporte_padrao": "Metrô DF"})
    cod, tok_org = _criar_sala()
    cliente.post("/api/auth/salas", headers={**cab, "X-Token": tok_org}, json={"codigo": cod, "papel": "organizador"})
    pid_bia, token_bia = _convidado_entra(cod)  # convidada sem conta, só com o código

    app_no_banco()  # reinício 1

    me = cliente.get("/api/auth/me", headers=cab)
    assert me.status_code == 200
    assert me.json()["usuario"]["bairro_padrao"] == "Águas Claras"
    assert me.json()["usuario"]["transporte_padrao"] == "Metrô DF"
    [sala] = me.json()["salas_vinculadas"]
    assert (sala["codigo"], sala["papel"], sala["nome_role"]) == (cod, "organizador", "Sexta no Beirute")
    assert sala["preencheram"] == "0 de 1"  # a Bia continua na sala, vinda do banco das salas

    # A convidada segue usando o próprio token de participante, sem conta
    r_conf = cliente.post(f"/api/salas/{cod}/participantes/{pid_bia}/confirmar", headers={"X-Token": token_bia})
    assert r_conf.status_code == 200

    assert cliente.post("/api/auth/logout", headers=cab).status_code == 200

    app_no_banco()  # reinício 2: a revogação também ficou no banco

    assert cliente.get("/api/auth/me", headers=cab).status_code == 401
    r_login = cliente.post("/api/auth/login", json={"email": "marina@exemplo.com", "senha": SENHA})
    assert r_login.status_code == 200
    assert [s["codigo"] for s in r_login.json()["salas_vinculadas"]] == [cod]


def test_convidado_entra_por_codigo_sem_conta():
    cod, _ = _criar_sala(organizador="Ana")

    _convidado_entra(cod, "Bia")
    _convidado_entra(cod, "Cadu", cabecalhos={"X-Auth-Token": "token-que-nao-existe"})  # sessão inválida não atrapalha

    painel = cliente.get(f"/api/salas/{cod}").json()
    assert [p["nome"] for p in painel["participantes"]] == ["Bia", "Cadu"]


def test_respostas_nao_expoem_senha_hash_nem_token(app_no_banco):
    r_cad = cliente.post(
        "/api/auth/cadastro",
        json={"nome": "Marina", "email": "marina@exemplo.com", "senha": SENHA, "maior_de_idade": True},
    )
    r_login = cliente.post("/api/auth/login", json={"email": "marina@exemplo.com", "senha": SENHA})
    tokens = [r_cad.json()["token"], r_login.json()["token"]]
    cab = {"X-Auth-Token": tokens[1]}
    cod, tok_org = _criar_sala()

    # O token só aparece no corpo do cadastro e do login, que é como o front o recebe
    respostas = [
        r_cad,
        r_login,
        cliente.get("/api/auth/me", headers=cab),
        cliente.put("/api/auth/me", headers=cab, json={"nome": "Marina Costa"}),
        cliente.post("/api/auth/salas", headers={**cab, "X-Token": tok_org}, json={"codigo": cod, "papel": "organizador"}),
        cliente.get("/api/auth/salas", headers=cab),
        cliente.get(f"/api/salas/{cod}"),
    ]
    for r in respostas:
        assert r.status_code in (200, 201), r.text
        assert "senha_hash" not in r.text
        assert SENHA not in r.text
        assert not _RE_PBKDF2.search(r.text)
        assert "token_hash" not in r.text
        assert tok_org not in r.text  # o token de organizador só sai na criação da sala
    for r in respostas[2:]:
        assert all(t not in r.text for t in tokens)


# ------------------------------------------------------------------ vínculo como organizador (issue #131)
# Critério de aceite: vincular como `organizador` sem um X-Token válido daquela sala retorna 403 e não grava nada.

_NEGADO = "Só quem criou a sala pode vinculá-la como organizador."


def _vincular(token_conta, codigo, papel="organizador", x_token=None):
    cab = {"X-Auth-Token": token_conta}
    if x_token is not None:
        cab["X-Token"] = x_token
    return cliente.post("/api/auth/salas", headers=cab, json={"codigo": codigo, "papel": papel})


@pytest.mark.parametrize(
    "caso",
    ["sem_x_token", "x_token_vazio", "x_token_inventado", "x_token_de_outra_sala", "token_de_participante"],
)
def test_vincular_como_organizador_sem_prova_valida_retorna_403(app_no_banco, caso):
    token = _cadastrar()
    cod, _tok_org = _criar_sala()
    _outra, tok_outra = _criar_sala(nome_role="Outra sala")
    _pid, tok_participante = _convidado_entra(cod)
    x_token = {
        "sem_x_token": None,
        "x_token_vazio": "",
        "x_token_inventado": "tok-inventado-123",
        "x_token_de_outra_sala": tok_outra,
        "token_de_participante": tok_participante,
    }[caso]

    r = _vincular(token, cod, x_token=x_token)

    assert r.status_code == 403
    assert r.json()["detail"]["mensagem"] == _NEGADO  # mesma mensagem em todos os casos: não diz o que estava errado
    assert cliente.get("/api/auth/salas", headers={"X-Auth-Token": token}).json() == {"salas_vinculadas": []}


def test_vincular_como_organizador_de_sala_inexistente_retorna_403_e_nao_404(app_no_banco):
    """404 contaria a um atacante quais códigos existem; aqui ele só sabe que não tem a prova."""
    token = _cadastrar()
    _cod, tok_org = _criar_sala()

    r = _vincular(token, "ROLEZZZZ", x_token=tok_org)

    assert r.status_code == 403
    assert r.json()["detail"]["mensagem"] == _NEGADO


def test_vincular_como_organizador_com_x_token_certo_funciona(app_no_banco):
    token = _cadastrar()
    cod, tok_org = _criar_sala()

    r = _vincular(token, cod.lower(), x_token=tok_org)  # o código é normalizado antes de conferir

    assert r.status_code == 200
    assert [(s["codigo"], s["papel"]) for s in r.json()["salas_vinculadas"]] == [(cod, "organizador")]
    assert tok_org not in r.text


def test_sessao_e_conferida_antes_do_papel(app_no_banco):
    """Sem sessão é 401 mesmo com X-Token certo: primeiro quem é você, depois o que você pode."""
    cod, tok_org = _criar_sala()

    r = cliente.post(
        "/api/auth/salas",
        headers={"X-Token": tok_org},
        json={"codigo": cod, "papel": "organizador"},
    )

    assert r.status_code == 401


def test_vincular_como_participante_continua_sem_x_token(app_no_banco):
    token = _cadastrar()
    cod, _ = _criar_sala()

    r = _vincular(token, cod, papel="participante")

    assert r.status_code == 200
    assert [(s["codigo"], s["papel"]) for s in r.json()["salas_vinculadas"]] == [(cod, "participante")]


def test_confere_organizador_sem_token_nem_le_o_banco():
    """Sem X-Token a resposta já é False: não vale remontar a sala inteira no Supabase para descartá-la."""

    class RepoQueContaLeituras(RepositorioSalasMemoria):
        leituras = 0

        def obter(self, codigo):
            RepoQueContaLeituras.leituras += 1
            return super().obter(codigo)

    g = GerenciadorSalas(RepoQueContaLeituras())
    sala, tok_org = g.criar_sala("Sexta", "Ana", True)

    assert g.confere_organizador(sala.codigo, None) is False
    assert g.confere_organizador(sala.codigo, "") is False
    assert RepoQueContaLeituras.leituras == 0
    assert g.confere_organizador(sala.codigo, tok_org) is True  # com token, lê e confere como antes
    assert RepoQueContaLeituras.leituras == 1


def test_gerenciador_nega_organizador_quando_ninguem_passa_prova():
    """Padrão fechado: quem chamar `vincular_sala` sem `prova_organizador` não consegue virar organizador."""
    auth = GerenciadorAuth(RepositorioAuthMemoria(), dias_sessao=30)
    _, token = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    with pytest.raises(HTTPException) as erro:
        auth.vincular_sala(token, "ROLEABCD", "organizador")
    assert erro.value.status_code == 403

    assert auth.vincular_sala(token, "ROLEABCD", "organizador", prova_organizador=lambda cod: cod == "ROLEABCD")
