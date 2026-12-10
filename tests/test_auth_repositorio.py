"""Contrato do `RepositorioAuth` (issue #117).

Os mesmos testes valem para todo repositório da lista `REPOSITORIOS`: o de memória e o de banco (SQLite num
arquivo temporário, pelo mesmo `SupabaseClient` que fala com o Postgres). No fim, testes só do banco:
os dados sobrevivem a um "reinício" (outro objeto lendo o mesmo arquivo).
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from src.auth.repositorio import (
    LIMITE_SALAS_VINCULADAS,
    EmailJaCadastrado,
    RepositorioAuthMemoria,
    Sessao,
    Usuario,
)
from src.auth.rotas import GerenciadorAuth
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import SupabaseClient

AGORA = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)

# Ids no formato UUID, como a coluna usuarios.id exige no Postgres
U1 = str(uuid.UUID(int=1))
U2 = str(uuid.UUID(int=2))


def _sql_no_arquivo(caminho):
    return RepositorioAuthSQL(SupabaseClient(db_path=caminho))


REPOSITORIOS = [
    pytest.param(lambda tmp_path: RepositorioAuthMemoria(), id="memoria"),
    pytest.param(lambda tmp_path: _sql_no_arquivo(tmp_path / "auth.db"), id="sqlite"),
]


@pytest.fixture(params=REPOSITORIOS)
def repo(request, tmp_path):
    r = request.param(tmp_path)
    yield r
    if isinstance(r, RepositorioAuthSQL):
        r.cliente.fechar()


def _usuario(uid=U1, email="marina@exemplo.com") -> Usuario:
    return Usuario(id=uid, nome="Marina", email=email, senha_hash="salt$hash")


def test_cria_e_obtem_por_id_e_por_email(repo):
    repo.criar_usuario(_usuario())
    assert repo.obter_por_id(U1).email == "marina@exemplo.com"
    assert repo.obter_por_email("marina@exemplo.com").id == U1
    assert repo.obter_por_id(U2) is None
    assert repo.obter_por_email("ninguem@exemplo.com") is None


def test_email_duplicado_levanta_erro(repo):
    repo.criar_usuario(_usuario())
    with pytest.raises(EmailJaCadastrado):
        repo.criar_usuario(_usuario(uid=U2))


def test_mudar_o_objeto_devolvido_nao_grava_sem_atualizar(repo):
    repo.criar_usuario(_usuario())
    u = repo.obter_por_id(U1)
    u.nome = "Outro Nome"
    assert repo.obter_por_id(U1).nome == "Marina"

    repo.atualizar_usuario(u)
    assert repo.obter_por_id(U1).nome == "Outro Nome"


def test_atualizar_senha_hash_troca_so_o_hash(repo):
    repo.criar_usuario(_usuario())
    repo.atualizar_senha_hash(U1, "pbkdf2_sha256$600000$00$11")
    u = repo.obter_por_id(U1)
    assert u.senha_hash == "pbkdf2_sha256$600000$00$11"
    assert (u.nome, u.email) == ("Marina", "marina@exemplo.com")
    repo.atualizar_senha_hash(U2, "qualquer")  # conta inexistente: ignora, não levanta
    assert repo.obter_por_id(U2) is None


def test_sessao_guardada_e_devolvida(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("hash-do-token", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))

    s = repo.obter_sessao("hash-do-token")
    assert s.usuario_id == U1
    assert s.expira_em == AGORA + timedelta(days=30)
    assert s.revogada_em is None
    assert repo.obter_sessao("hash-que-nunca-existiu") is None


def test_revogar_marca_a_data_so_na_primeira_vez(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("hash-do-token", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))

    repo.revogar_sessao("hash-do-token", AGORA + timedelta(hours=1))
    repo.revogar_sessao("hash-do-token", AGORA + timedelta(hours=2))
    assert repo.obter_sessao("hash-do-token").revogada_em == AGORA + timedelta(hours=1)

    repo.revogar_sessao("hash-que-nunca-existiu", AGORA)  # não levanta


def test_sessao_valida_em():
    s = Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=1))
    assert s.valida_em(AGORA)
    assert not s.valida_em(AGORA + timedelta(days=1))  # no instante do vencimento já não vale
    s.revogada_em = AGORA
    assert not s.valida_em(AGORA)


def test_vinculo_de_salas_mais_recente_primeiro_sem_repetir(repo):
    repo.criar_usuario(_usuario())
    repo.vincular_sala(U1, "ROLE-AAAA", "organizador", AGORA)
    repo.vincular_sala(U1, "ROLE-BBBB", "participante", AGORA + timedelta(minutes=1))
    repo.vincular_sala(U1, "ROLE-AAAA", "organizador", AGORA + timedelta(minutes=2))  # volta ao topo, sem duplicar

    assert repo.listar_salas(U1) == [
        {"codigo": "ROLE-AAAA", "papel": "organizador"},
        {"codigo": "ROLE-BBBB", "papel": "participante"},
    ]
    assert repo.listar_salas(U2) == []


def test_guarda_o_historico_todo_e_devolve_as_mais_recentes(repo):
    repo.criar_usuario(_usuario())
    total = LIMITE_SALAS_VINCULADAS + 3
    for i in range(total):
        repo.vincular_sala(U1, f"ROLE-{i:04d}", "participante", AGORA + timedelta(minutes=i))

    padrao = repo.listar_salas(U1)
    assert len(padrao) == LIMITE_SALAS_VINCULADAS
    assert padrao[0]["codigo"] == f"ROLE-{total - 1:04d}"   # a última vinculada vem primeiro

    todas = repo.listar_salas(U1, limite=None)
    assert len(todas) == total                               # as mais antigas não foram apagadas
    assert todas[-1]["codigo"] == "ROLE-0000"


def test_organizador_nao_e_rebaixado_a_participante(repo):
    repo.criar_usuario(_usuario())
    repo.vincular_sala(U1, "ROLE-AAAA", "organizador", AGORA)
    repo.vincular_sala(U1, "ROLE-AAAA", "participante", AGORA + timedelta(minutes=1))
    assert repo.listar_salas(U1) == [{"codigo": "ROLE-AAAA", "papel": "organizador"}]


def test_participante_pode_virar_organizador(repo):
    """Se o vínculo de participante chegar antes do de organizador, o de organizador ainda vale."""
    repo.criar_usuario(_usuario())
    repo.vincular_sala(U1, "ROLE-AAAA", "participante", AGORA)
    repo.vincular_sala(U1, "ROLE-AAAA", "organizador", AGORA + timedelta(minutes=1))
    assert repo.listar_salas(U1) == [{"codigo": "ROLE-AAAA", "papel": "organizador"}]


def test_apaga_so_as_sessoes_encerradas(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("vencida", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=1)))
    repo.criar_sessao("revogada", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))
    repo.criar_sessao("ativa", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))
    repo.revogar_sessao("revogada", AGORA + timedelta(hours=1))

    assert repo.apagar_sessoes_encerradas(AGORA + timedelta(days=2)) == 2
    assert repo.obter_sessao("vencida") is None
    assert repo.obter_sessao("revogada") is None
    assert repo.obter_sessao("ativa") is not None


# ------------------------------------------------------------------ só o banco: sobrevive ao reinício


def test_dados_sobrevivem_a_um_novo_repositorio_no_mesmo_banco(tmp_path):
    arquivo = tmp_path / "auth.db"
    antes = _sql_no_arquivo(arquivo)
    antes.criar_usuario(_usuario())
    antes.criar_sessao("hash-do-token", Sessao(U1, criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))
    antes.vincular_sala(U1, "ROLE-AAAA", "organizador", AGORA)
    antes.cliente.fechar()  # "desliga o servidor"

    depois = _sql_no_arquivo(arquivo)
    assert depois.obter_por_email("marina@exemplo.com").id == U1
    assert depois.obter_sessao("hash-do-token").expira_em == AGORA + timedelta(days=30)
    assert depois.listar_salas(U1) == [{"codigo": "ROLE-AAAA", "papel": "organizador"}]
    depois.cliente.fechar()


def test_login_feito_antes_do_reinicio_continua_valendo(tmp_path):
    arquivo = tmp_path / "auth.db"
    auth_antes = GerenciadorAuth(_sql_no_arquivo(arquivo), dias_sessao=30)
    usuario, token = auth_antes.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)
    auth_antes.atualizar(token, None, "Águas Claras", "Metrô DF")

    auth_depois = GerenciadorAuth(_sql_no_arquivo(arquivo), dias_sessao=30)
    perfil = auth_depois.autenticar(token)
    assert perfil.id == usuario.id
    assert perfil.bairro_padrao == "Águas Claras"
    assert perfil.transporte_padrao == "Metrô DF"
    _, outro_token = auth_depois.login("marina@exemplo.com", "segredo123")  # a senha também persistiu
    assert outro_token != token


def test_banco_guarda_hashes_e_nunca_a_senha_ou_o_token(tmp_path):
    repo = _sql_no_arquivo(tmp_path / "auth.db")
    auth = GerenciadorAuth(repo, dias_sessao=30)
    _, token = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    conn = repo.cliente._get_connection()
    usuarios = [dict(l) for l in conn.execute("SELECT * FROM usuarios;").fetchall()]
    sessoes = [dict(l) for l in conn.execute("SELECT * FROM sessoes_auth;").fetchall()]
    tudo = repr(usuarios) + repr(sessoes)
    assert "segredo123" not in tudo
    assert token not in tudo
    assert len(sessoes[0]["token_hash"]) == 64


def test_rehash_no_login_sobrevive_ao_reinicio(tmp_path):
    """Conta com hash legado: o login grava o hash novo no banco, e outro processo já lê o novo."""
    from src.auth import senhas

    caminho = tmp_path / "auth.db"
    repo = _sql_no_arquivo(caminho)
    legado = senhas.gerar_hash_legado("segredo123")
    repo.criar_usuario(Usuario(id=U1, nome="Marina", email="marina@exemplo.com", senha_hash=legado))
    GerenciadorAuth(repo, dias_sessao=30).login("marina@exemplo.com", "segredo123")
    repo.cliente.fechar()

    depois = _sql_no_arquivo(caminho)
    try:
        guardado = depois.obter_por_id(U1).senha_hash
        assert guardado != legado
        assert senhas.iteracoes_do_hash(guardado) == senhas.ITERACOES
        GerenciadorAuth(depois, dias_sessao=30).login("marina@exemplo.com", "segredo123")
    finally:
        depois.cliente.fechar()
