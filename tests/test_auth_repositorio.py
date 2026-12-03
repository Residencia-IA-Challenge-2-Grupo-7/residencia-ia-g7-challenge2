"""Contrato do `RepositorioAuth` (issue #117).

Os mesmos testes valem para todo repositório: hoje só o de memória; o de banco entra na lista `REPOSITORIOS`
quando existir, e precisa passar sem mudar uma linha dos testes.
"""
import pytest

from src.auth.repositorio import (
    LIMITE_SALAS_VINCULADAS,
    EmailJaCadastrado,
    RepositorioAuthMemoria,
    Usuario,
)

REPOSITORIOS = [pytest.param(RepositorioAuthMemoria, id="memoria")]


@pytest.fixture(params=REPOSITORIOS)
def repo(request):
    return request.param()


def _usuario(uid="u1", email="marina@exemplo.com") -> Usuario:
    return Usuario(id=uid, nome="Marina", email=email, senha_hash="salt$hash")


def test_cria_e_obtem_por_id_e_por_email(repo):
    repo.criar_usuario(_usuario())
    assert repo.obter_por_id("u1").email == "marina@exemplo.com"
    assert repo.obter_por_email("marina@exemplo.com").id == "u1"
    assert repo.obter_por_id("nao-existe") is None
    assert repo.obter_por_email("ninguem@exemplo.com") is None


def test_email_duplicado_levanta_erro(repo):
    repo.criar_usuario(_usuario())
    with pytest.raises(EmailJaCadastrado):
        repo.criar_usuario(_usuario(uid="u2"))


def test_mudar_o_objeto_devolvido_nao_grava_sem_atualizar(repo):
    repo.criar_usuario(_usuario())
    u = repo.obter_por_id("u1")
    u.nome = "Outro Nome"
    assert repo.obter_por_id("u1").nome == "Marina"

    repo.atualizar_usuario(u)
    assert repo.obter_por_id("u1").nome == "Outro Nome"


def test_sessao_criada_e_encerrada(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("hash-do-token", "u1")
    assert repo.usuario_da_sessao("hash-do-token") == "u1"

    repo.encerrar_sessao("hash-do-token")
    assert repo.usuario_da_sessao("hash-do-token") is None
    repo.encerrar_sessao("hash-que-nunca-existiu")  # não levanta


def test_vinculo_de_salas_mais_recente_primeiro_sem_repetir(repo):
    repo.criar_usuario(_usuario())
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador")
    repo.vincular_sala("u1", "ROLE-BBBB", "participante")
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador")  # volta para o topo, sem duplicar

    assert repo.listar_salas("u1") == [
        {"codigo": "ROLE-AAAA", "papel": "organizador"},
        {"codigo": "ROLE-BBBB", "papel": "participante"},
    ]
    assert repo.listar_salas("outro-usuario") == []


def test_lista_de_salas_tem_limite(repo):
    repo.criar_usuario(_usuario())
    for i in range(LIMITE_SALAS_VINCULADAS + 3):
        repo.vincular_sala("u1", f"ROLE-{i:04d}", "participante")
    assert len(repo.listar_salas("u1")) == LIMITE_SALAS_VINCULADAS
