"""Trava contra gravar no banco remoto fora de produção (issue #195, `src/db/guarda_ambiente.py`)."""
import pytest

from src.auth.repositorio import RepositorioAuthMemoria
from src.auth.rotas import _criar_repositorio_auth
from src.db.guarda_ambiente import (
    VARIAVEL_CONFIRMACAO,
    BancoRemotoForaDeProducao,
    _hosts_do_dsn,
    host_e_local,
    verificar_destino_do_banco,
)
from src.salas import repositorio as repo_salas

REMOTO = "postgresql://postgres.abc:s3gr3d0@aws-0-sa-east-1.pooler.supabase.com:6543/postgres"
HOST_REMOTO = "aws-0-sa-east-1.pooler.supabase.com"


@pytest.mark.parametrize(
    ("dsn", "hosts"),
    [
        (REMOTO, [HOST_REMOTO]),
        ("postgresql://u:p@db.x.supabase.co/postgres", ["db.x.supabase.co"]),
        ("postgresql://u:p@ss@host.com:5432/db", ["host.com"]),  # "@" dentro da senha
        ("postgresql://u:p@[::1]:5432/db", ["::1"]),
        ("postgresql://u:p@h1:5432,h2:5433/db", ["h1", "h2"]),
        ("postgresql:///db?host=/var/run/postgresql", ["/var/run/postgresql"]),
        ("postgresql:///db", []),
        ("host=db.x.supabase.co dbname=postgres user=u password=p", ["db.x.supabase.co"]),
        ("dbname=postgres", []),
    ],
)
def test_hosts_do_dsn(dsn, hosts):
    assert _hosts_do_dsn(dsn) == hosts


@pytest.mark.parametrize("host", ["localhost", "LOCALHOST", "127.0.0.1", "127.0.1.1", "::1", "base-pg",
                                  "host.docker.internal", "/tmp", ""])
def test_hosts_locais(host):
    assert host_e_local(host)


@pytest.mark.parametrize("host", [HOST_REMOTO, "db.x.supabase.co", "10.0.0.5", "localhost.evil.com"])
def test_hosts_remotos(host):
    assert not host_e_local(host)


def test_sem_database_url_e_sqlite_local():
    assert "SQLite" in verificar_destino_do_banco({"ENVIRONMENT": "desenvolvimento"})


def test_postgres_local_do_compose_passa_em_desenvolvimento():
    env = {"DATABASE_URL": "postgresql://base:base_local@base-pg:5432/base", "ENVIRONMENT": "desenvolvimento"}
    assert verificar_destino_do_banco(env) == "Postgres local (base-pg)"


@pytest.mark.parametrize("ambiente", [None, "desenvolvimento", "teste", "staging", ""])
def test_banco_remoto_fora_de_producao_bloqueia_sem_mostrar_segredo(ambiente):
    env = {"DATABASE_URL": REMOTO}
    if ambiente is not None:
        env["ENVIRONMENT"] = ambiente
    with pytest.raises(BancoRemotoForaDeProducao) as erro:
        verificar_destino_do_banco(env)
    mensagem = str(erro.value)
    assert HOST_REMOTO in mensagem
    assert VARIAVEL_CONFIRMACAO in mensagem
    assert "s3gr3d0" not in mensagem and "postgres.abc" not in mensagem


@pytest.mark.parametrize("ambiente", ["producao", "PRODUCAO", " production "])
def test_banco_remoto_em_producao_passa(ambiente):
    assert HOST_REMOTO in verificar_destino_do_banco({"DATABASE_URL": REMOTO, "ENVIRONMENT": ambiente})


def test_confirmacao_com_o_host_certo_libera_e_avisa(caplog):
    env = {"DATABASE_URL": REMOTO, "ENVIRONMENT": "desenvolvimento", VARIAVEL_CONFIRMACAO: HOST_REMOTO.upper()}
    with caplog.at_level("WARNING", logger="src.db.guarda_ambiente"):
        descricao = verificar_destino_do_banco(env)
    assert "confirmado" in descricao
    assert HOST_REMOTO in caplog.text
    assert "s3gr3d0" not in caplog.text


@pytest.mark.parametrize("confirmacao", ["1", "true", "sim", "db.outro-projeto.supabase.co"])
def test_confirmacao_generica_ou_de_outro_host_nao_libera(confirmacao):
    env = {"DATABASE_URL": REMOTO, "ENVIRONMENT": "desenvolvimento", VARIAVEL_CONFIRMACAO: confirmacao}
    with pytest.raises(BancoRemotoForaDeProducao):
        verificar_destino_do_banco(env)


def test_um_host_remoto_entre_varios_ja_bloqueia():
    env = {"DATABASE_URL": f"postgresql://u:p@localhost:5432,{HOST_REMOTO}:6543/db"}
    with pytest.raises(BancoRemotoForaDeProducao):
        verificar_destino_do_banco(env)


# --- As duas fábricas de repositório chamam a trava -------------------------------------------------------

@pytest.fixture
def ambiente_dev_com_producao(monkeypatch):
    monkeypatch.setenv("ROLES_REPOSITORIO", "supabase")
    monkeypatch.setenv("DATABASE_URL", REMOTO)
    monkeypatch.setenv("ENVIRONMENT", "desenvolvimento")
    monkeypatch.delenv(VARIAVEL_CONFIRMACAO, raising=False)


def test_fabrica_de_auth_bloqueia_banco_remoto_em_desenvolvimento(ambiente_dev_com_producao):
    with pytest.raises(BancoRemotoForaDeProducao):
        _criar_repositorio_auth()


def test_fabrica_de_salas_bloqueia_banco_remoto_em_desenvolvimento(ambiente_dev_com_producao, monkeypatch):
    monkeypatch.setattr(repo_salas, "_repositorio", None)
    with pytest.raises(BancoRemotoForaDeProducao):
        repo_salas.obter_repositorio()
    assert repo_salas._repositorio is None  # nada ficou criado pela metade


def test_fabricas_em_memoria_nao_olham_o_banco(ambiente_dev_com_producao, monkeypatch):
    monkeypatch.setenv("ROLES_REPOSITORIO", "memoria")
    monkeypatch.setattr(repo_salas, "_repositorio", None)
    assert isinstance(_criar_repositorio_auth(), RepositorioAuthMemoria)
    assert isinstance(repo_salas.obter_repositorio(), repo_salas.RepositorioMemoria)


def test_metricas_persistidas_nao_gravam_no_banco_remoto_em_desenvolvimento(monkeypatch):
    """`METRICAS_PERSISTIR=1` grava mesmo com `ROLES_REPOSITORIO=memoria`: a trava também vale ali."""
    from src.db import supabase_client
    from src.telemetria.metricas_operacionais import ColetorMetricasOperacionais

    criados = []
    monkeypatch.setattr(supabase_client, "RepositorioMetricasSQL", lambda: criados.append(1) or object())
    monkeypatch.setenv("ROLES_REPOSITORIO", "memoria")
    monkeypatch.setenv("METRICAS_PERSISTIR", "1")
    monkeypatch.setenv("DATABASE_URL", REMOTO)
    monkeypatch.setenv("ENVIRONMENT", "desenvolvimento")
    monkeypatch.delenv(VARIAVEL_CONFIRMACAO, raising=False)

    assert ColetorMetricasOperacionais(auto_persistir=True)._obter_persistencia() is None
    assert criados == []

    monkeypatch.setenv("ENVIRONMENT", "producao")
    assert ColetorMetricasOperacionais(auto_persistir=True)._obter_persistencia() is not None
    assert criados == [1]
