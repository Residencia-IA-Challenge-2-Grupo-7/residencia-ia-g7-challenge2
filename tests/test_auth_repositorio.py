"""Contrato do `RepositorioAuth` (issue #117).

Os mesmos testes valem para todo repositório: hoje só o de memória; o de banco entra na lista `REPOSITORIOS`
quando existir, e precisa passar sem mudar uma linha dos testes.
"""
from datetime import datetime, timedelta, timezone

import pytest

from src.auth.repositorio import (
    LIMITE_SALAS_VINCULADAS,
    EmailJaCadastrado,
    RepositorioAuthMemoria,
    Sessao,
    Usuario,
)

AGORA = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)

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


def test_sessao_guardada_e_devolvida(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("hash-do-token", Sessao("u1", criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))

    s = repo.obter_sessao("hash-do-token")
    assert s.usuario_id == "u1"
    assert s.expira_em == AGORA + timedelta(days=30)
    assert s.revogada_em is None
    assert repo.obter_sessao("hash-que-nunca-existiu") is None


def test_revogar_marca_a_data_so_na_primeira_vez(repo):
    repo.criar_usuario(_usuario())
    repo.criar_sessao("hash-do-token", Sessao("u1", criada_em=AGORA, expira_em=AGORA + timedelta(days=30)))

    repo.revogar_sessao("hash-do-token", AGORA + timedelta(hours=1))
    repo.revogar_sessao("hash-do-token", AGORA + timedelta(hours=2))
    assert repo.obter_sessao("hash-do-token").revogada_em == AGORA + timedelta(hours=1)

    repo.revogar_sessao("hash-que-nunca-existiu", AGORA)  # não levanta


def test_sessao_valida_em():
    s = Sessao("u1", criada_em=AGORA, expira_em=AGORA + timedelta(days=1))
    assert s.valida_em(AGORA)
    assert not s.valida_em(AGORA + timedelta(days=1))  # no instante do vencimento já não vale
    s.revogada_em = AGORA
    assert not s.valida_em(AGORA)


def test_vinculo_de_salas_mais_recente_primeiro_sem_repetir(repo):
    repo.criar_usuario(_usuario())
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador", AGORA)
    repo.vincular_sala("u1", "ROLE-BBBB", "participante", AGORA + timedelta(minutes=1))
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador", AGORA + timedelta(minutes=2))  # volta ao topo, sem duplicar

    assert repo.listar_salas("u1") == [
        {"codigo": "ROLE-AAAA", "papel": "organizador"},
        {"codigo": "ROLE-BBBB", "papel": "participante"},
    ]
    assert repo.listar_salas("outro-usuario") == []


def test_guarda_o_historico_todo_e_devolve_as_mais_recentes(repo):
    repo.criar_usuario(_usuario())
    total = LIMITE_SALAS_VINCULADAS + 3
    for i in range(total):
        repo.vincular_sala("u1", f"ROLE-{i:04d}", "participante", AGORA + timedelta(minutes=i))

    padrao = repo.listar_salas("u1")
    assert len(padrao) == LIMITE_SALAS_VINCULADAS
    assert padrao[0]["codigo"] == f"ROLE-{total - 1:04d}"   # a última vinculada vem primeiro

    todas = repo.listar_salas("u1", limite=None)
    assert len(todas) == total                               # as mais antigas não foram apagadas
    assert todas[-1]["codigo"] == "ROLE-0000"


def test_organizador_nao_e_rebaixado_a_participante(repo):
    repo.criar_usuario(_usuario())
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador", AGORA)
    repo.vincular_sala("u1", "ROLE-AAAA", "participante", AGORA + timedelta(minutes=1))
    assert repo.listar_salas("u1") == [{"codigo": "ROLE-AAAA", "papel": "organizador"}]


def test_participante_pode_virar_organizador(repo):
    """Se o vínculo de participante chegar antes do de organizador, o de organizador ainda vale."""
    repo.criar_usuario(_usuario())
    repo.vincular_sala("u1", "ROLE-AAAA", "participante", AGORA)
    repo.vincular_sala("u1", "ROLE-AAAA", "organizador", AGORA + timedelta(minutes=1))
    assert repo.listar_salas("u1") == [{"codigo": "ROLE-AAAA", "papel": "organizador"}]
