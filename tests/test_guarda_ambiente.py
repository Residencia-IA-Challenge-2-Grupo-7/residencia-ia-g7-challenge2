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
HOSTADDR_REMOTO = "203.0.113.10"
DSN_LIBPQ_HOST = f"host={HOST_REMOTO} dbname=postgres user=u password=s3gr3d0"
DSN_LIBPQ_HOSTADDR = f"hostaddr={HOSTADDR_REMOTO} dbname=postgres user=u password=s3gr3d0"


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
        (f"postgresql:///db?hostaddr={HOSTADDR_REMOTO}", [HOSTADDR_REMOTO]),
        (f"postgresql://u:p@localhost:5432/db?hostaddr={HOSTADDR_REMOTO}", ["localhost", HOSTADDR_REMOTO]),
        (f"postgresql:///db?host=localhost&hostaddr={HOSTADDR_REMOTO}", ["localhost", HOSTADDR_REMOTO]),
        ("postgresql:///db?hostaddr=127.0.0.1", ["127.0.0.1"]),
        ("host=db.x.supabase.co dbname=postgres user=u password=p", ["db.x.supabase.co"]),
        (f"hostaddr={HOSTADDR_REMOTO} dbname=postgres user=u password=p", [HOSTADDR_REMOTO]),
        (f"hostaddr='{HOSTADDR_REMOTO}' dbname=postgres", [HOSTADDR_REMOTO]),
        ("hostaddr=127.0.0.1 dbname=postgres", ["127.0.0.1"]),
        ("hostaddr=/var/run/postgresql dbname=postgres", ["/var/run/postgresql"]),
        ("host=localhost hostaddr=203.0.113.10 dbname=postgres", ["localhost", "203.0.113.10"]),
        ("hostaddr= dbname=postgres", []),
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


# --- libpq: `host=` e `hostaddr=` têm a mesma semântica (issue #239) --------------------------------------
# Antes da #239, um DSN só com `hostaddr=<remoto>` voltava [] e passava como socket local.

FORMAS_REMOTAS = [
    (REMOTO, HOST_REMOTO),
    (DSN_LIBPQ_HOST, HOST_REMOTO),
    (DSN_LIBPQ_HOSTADDR, HOSTADDR_REMOTO),
]


@pytest.mark.parametrize(("dsn", "host_destino"), FORMAS_REMOTAS)
def test_dsn_remoto_bloqueia_fora_de_producao_sem_mostrar_segredo(dsn, host_destino):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"}
    with pytest.raises(BancoRemotoForaDeProducao) as erro:
        verificar_destino_do_banco(env)
    assert host_destino in str(erro.value)
    assert "s3gr3d0" not in str(erro.value)


@pytest.mark.parametrize(("dsn", "host_destino"), FORMAS_REMOTAS)
@pytest.mark.parametrize("ambiente", ["producao", "PRODUCAO", " production "])
def test_dsn_remoto_libpq_em_producao_passa(dsn, host_destino, ambiente):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": ambiente}
    assert host_destino in verificar_destino_do_banco(env)


@pytest.mark.parametrize(("dsn", "host_destino"), FORMAS_REMOTAS)
def test_confirmacao_exata_do_destino_libera(dsn, host_destino):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento",
           VARIAVEL_CONFIRMACAO: host_destino.upper()}
    descricao = verificar_destino_do_banco(env)
    assert "confirmado" in descricao
    assert host_destino in descricao


@pytest.mark.parametrize(("dsn", "host_destino"), FORMAS_REMOTAS)
@pytest.mark.parametrize("confirmacao", ["1", "true", "db.outro-projeto.supabase.co", "203.0.113.9"])
def test_confirmacao_generica_ou_errada_nao_libera_libpq(dsn, host_destino, confirmacao):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento", VARIAVEL_CONFIRMACAO: confirmacao}
    with pytest.raises(BancoRemotoForaDeProducao):
        verificar_destino_do_banco(env)


def test_hostaddr_remoto_com_host_local_tambem_bloqueia():
    """`host=localhost` + `hostaddr=<remoto>`: o remoto da união bloqueia; a confirmação é a união."""
    destino = f"localhost,{HOSTADDR_REMOTO}"
    dsn = f"host=localhost hostaddr={HOSTADDR_REMOTO} dbname=postgres user=u password=s3gr3d0"
    with pytest.raises(BancoRemotoForaDeProducao) as erro:
        verificar_destino_do_banco({"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"})
    assert destino in str(erro.value)
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento", VARIAVEL_CONFIRMACAO: destino}
    assert "confirmado" in verificar_destino_do_banco(env)


@pytest.mark.parametrize(
    ("dsn", "esperado"),
    [
        ("hostaddr=127.0.0.1 dbname=postgres", "Postgres local (127.0.0.1)"),
        ("hostaddr=::1 dbname=postgres", "Postgres local (::1)"),
        ("hostaddr=localhost dbname=postgres", "Postgres local (localhost)"),
        ("hostaddr=/var/run/postgresql dbname=postgres", "Postgres local (/var/run/postgresql)"),
    ],
)
def test_hostaddr_local_ou_socket_passa_em_desenvolvimento(dsn, esperado):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"}
    assert verificar_destino_do_banco(env) == esperado


def test_sem_host_nem_hostaddr_segue_socket_local():
    for dsn in ["dbname=postgres user=u password=p", "dbname=postgres hostaddr=", "dbname=postgres host="]:
        env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"}
        assert verificar_destino_do_banco(env) == "Postgres local (socket Unix local)"


# --- URL: `?hostaddr=` entra na união com o host da query/netloc (correção da revisão do PR #240) ----------
# A libpq honra `hostaddr` também na forma URL, com precedência sobre o endereço de `host`.

FORMAS_URL_HOSTADDR_REMOTO = [
    # (a) `?hostaddr=` remoto sem host (netloc vazio): o destino é só o `hostaddr`.
    (f"postgresql:///db?hostaddr={HOSTADDR_REMOTO}", HOSTADDR_REMOTO),
    # (b) netloc local + `?hostaddr=` remoto: confirmação é a união `localhost,<hostaddr>`.
    (f"postgresql://u:p@localhost:5432/db?hostaddr={HOSTADDR_REMOTO}", f"localhost,{HOSTADDR_REMOTO}"),
    # (c) `?host=` local + `?hostaddr=` remoto: mesma união.
    (f"postgresql:///db?host=localhost&hostaddr={HOSTADDR_REMOTO}", f"localhost,{HOSTADDR_REMOTO}"),
]


@pytest.mark.parametrize(("dsn", "destino"), FORMAS_URL_HOSTADDR_REMOTO)
def test_url_com_hostaddr_remoto_bloqueia_fora_de_producao(dsn, destino):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"}
    with pytest.raises(BancoRemotoForaDeProducao) as erro:
        verificar_destino_do_banco(env)
    assert destino in str(erro.value)


@pytest.mark.parametrize(("dsn", "destino"), FORMAS_URL_HOSTADDR_REMOTO)
@pytest.mark.parametrize("ambiente", ["producao", "production"])
def test_url_com_hostaddr_remoto_em_producao_passa(dsn, destino, ambiente):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": ambiente}
    assert destino in verificar_destino_do_banco(env)


@pytest.mark.parametrize(("dsn", "destino"), FORMAS_URL_HOSTADDR_REMOTO)
def test_url_confirmacao_exata_da_uniao_libera(dsn, destino):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento",
           VARIAVEL_CONFIRMACAO: destino.upper()}
    descricao = verificar_destino_do_banco(env)
    assert "confirmado" in descricao
    assert destino in descricao


@pytest.mark.parametrize(("dsn", "destino"), FORMAS_URL_HOSTADDR_REMOTO)
@pytest.mark.parametrize("confirmacao", ["1", "localhost", "203.0.113.9"])
def test_url_confirmacao_errada_nao_libera(dsn, destino, confirmacao):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento", VARIAVEL_CONFIRMACAO: confirmacao}
    with pytest.raises(BancoRemotoForaDeProducao):
        verificar_destino_do_banco(env)


def test_url_confirmar_so_o_hostaddr_da_uniao_nao_libera():
    """Nos casos (b)/(c), confirmar só o IP (sem o host local) não é a união exata do destino."""
    for dsn in [dsn for dsn, destino in FORMAS_URL_HOSTADDR_REMOTO if "," in destino]:
        env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento",
               VARIAVEL_CONFIRMACAO: HOSTADDR_REMOTO}
        with pytest.raises(BancoRemotoForaDeProducao):
            verificar_destino_do_banco(env)


@pytest.mark.parametrize(
    ("dsn", "esperado"),
    [
        ("postgresql:///db?hostaddr=127.0.0.1", "Postgres local (127.0.0.1)"),
        ("postgresql://u:p@localhost:5432/db?hostaddr=127.0.0.1", "Postgres local (localhost,127.0.0.1)"),
        ("postgresql:///db?host=localhost&hostaddr=::1", "Postgres local (localhost,::1)"),
    ],
)
def test_url_com_hostaddr_local_passa_em_desenvolvimento(dsn, esperado):
    env = {"DATABASE_URL": dsn, "ENVIRONMENT": "desenvolvimento"}
    assert verificar_destino_do_banco(env) == esperado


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
