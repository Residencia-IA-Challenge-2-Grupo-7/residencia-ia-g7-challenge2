"""Descarte LGPD das salas vencidas (ADR 0008, issue #131).

Primeiro o SQL (`SupabaseClient.apagar_salas_expiradas`), depois quem o aciona: `Repositorio.apagar_expiradas`,
`GerenciadorSalas.expurgar_se_preciso` e a tarefa de fundo de `POST /api/salas`.

A sala vence 30 dias depois de criada (`expira_em`). Ao vencer, sai do banco com tudo o que é dela, pelo
ON DELETE CASCADE: participantes com os 4 campos secretos, janelas, cartões de sugestão e votos.
Os testes rodam no SQLite, o mesmo `schema.sql` do Supabase.
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from src.db.supabase_client import FUSO_BRASILIA, RepositorioSupabase, SupabaseClient
from src.main import app
from src.salas import rotas as salas_rotas
from src.salas.gerenciador_salas import INTERVALO_EXPURGO, GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria

# Como em produção (`agora_local`), o gerenciador anota `criado_em` no horário de Brasília, sem fuso.
CRIACAO = datetime(2026, 11, 1, 10, 0)
# 30 dias depois, 10:00 em Brasília = 13:00 UTC.
EXPIRA_UTC = datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc)

TABELAS_DA_SALA = ("salas", "sala_participantes", "participante_janelas", "sugestoes_role", "votos")


class Relogio:
    def __init__(self, agora: datetime):
        self.agora = agora

    def __call__(self) -> datetime:
        return self.agora


@pytest.fixture
def banco(tmp_path):
    cliente = SupabaseClient(db_path=tmp_path / "expurgo.db")
    yield cliente
    cliente.fechar()


def _gerenciador(banco, criado_em=CRIACAO) -> GerenciadorSalas:
    return GerenciadorSalas(RepositorioSupabase(banco), relogio=Relogio(criado_em))


def _sala_com_dois_amigos(g: GerenciadorSalas, nome_role="Sexta no Beirute") -> str:
    sala, _ = g.criar_sala(nome_role, "Marina", True)
    for nome, origem, teto in (("Bia", "Guará", "50"), ("Cadu", "Ceilândia Centro", "35")):
        g.entrar(sala.codigo, nome, True, origem, "sexta depois das 19h", teto, "barzinho")
    return sala.codigo


def _linhas(banco, tabela: str) -> int:
    return banco._get_connection().execute(f"SELECT COUNT(*) FROM {tabela};").fetchone()[0]


def test_apaga_sala_vencida_e_mantem_a_que_esta_no_prazo(banco):
    vencida = _sala_com_dois_amigos(_gerenciador(banco, CRIACAO))
    no_prazo = _sala_com_dois_amigos(_gerenciador(banco, CRIACAO + timedelta(days=20)), "Sábado")
    repo = RepositorioSupabase(banco)

    removidas = banco.apagar_salas_expiradas(agora=EXPIRA_UTC + timedelta(days=1))

    assert removidas == 1
    assert repo.obter(vencida) is None
    assert repo.obter(no_prazo) is not None
    assert len(repo.obter(no_prazo).participantes) == 2


def test_cascata_leva_participantes_janelas_e_tudo_da_sala(banco):
    """O que importa na LGPD não é a linha da sala, e sim os 4 campos secretos de quem entrou nela."""
    _sala_com_dois_amigos(_gerenciador(banco))
    assert _linhas(banco, "sala_participantes") == 2  # sanidade: os dados existiam antes

    banco.apagar_salas_expiradas(agora=EXPIRA_UTC + timedelta(seconds=1))

    assert {t: _linhas(banco, t) for t in TABELAS_DA_SALA} == dict.fromkeys(TABELAS_DA_SALA, 0)


@pytest.mark.parametrize(
    ("agora", "removidas"),
    [
        pytest.param(EXPIRA_UTC - timedelta(hours=1), 0, id="1h-antes"),
        pytest.param(EXPIRA_UTC, 0, id="no-instante-exato"),
        pytest.param(EXPIRA_UTC + timedelta(seconds=1), 1, id="1s-depois"),
    ],
)
def test_vence_no_instante_certo_mesmo_com_fusos_diferentes(banco, agora, removidas):
    """`expira_em` fica gravado em -03:00 e o "agora" chega em UTC.

    Comparar como texto erra: "…T10:00:00-03:00" < "…T12:00:00+00:00", e a sala sumiria 1h antes do prazo
    (até 3h antes, perto da virada). A comparação tem de ser entre instantes.
    """
    _sala_com_dois_amigos(_gerenciador(banco))

    assert banco.apagar_salas_expiradas(agora=agora) == removidas


def test_aceita_agora_sem_fuso_como_horario_de_brasilia(banco):
    _sala_com_dois_amigos(_gerenciador(banco))

    assert banco.apagar_salas_expiradas(agora=datetime(2026, 12, 1, 9, 59)) == 0
    assert banco.apagar_salas_expiradas(agora=datetime(2026, 12, 1, 10, 1)) == 1


def test_sala_gravada_por_criar_sala_tambem_vence(banco):
    """`criar_sala` direto do cliente grava `expira_em` em UTC: o expurgo tem de entender os dois formatos."""
    banco.criar_sala("ROLEUTC1", "Rolê antigo", "Ana")
    agora = datetime.now(timezone.utc)

    assert banco.apagar_salas_expiradas(agora=agora + timedelta(days=29)) == 0
    assert banco.apagar_salas_expiradas(agora=agora + timedelta(days=31)) == 1
    assert banco.obter_sala("ROLEUTC1") is None


def test_rodar_de_novo_nao_apaga_nada(banco):
    _sala_com_dois_amigos(_gerenciador(banco))
    depois = EXPIRA_UTC + timedelta(days=1)

    assert banco.apagar_salas_expiradas(agora=depois) == 1
    assert banco.apagar_salas_expiradas(agora=depois) == 0  # idempotente: pode rodar quantas vezes quiser


def test_sem_argumento_usa_a_hora_atual(banco):
    """Quem já chamava `apagar_salas_expiradas()` sem argumento continua funcionando."""
    agora_brasilia = datetime.now(FUSO_BRASILIA).replace(tzinfo=None)
    vencida = _sala_com_dois_amigos(_gerenciador(banco, agora_brasilia - timedelta(days=31)))
    recente = _sala_com_dois_amigos(_gerenciador(banco, agora_brasilia - timedelta(days=1)), "Sábado")

    assert banco.apagar_salas_expiradas() == 1
    assert banco.obter_sala(vencida) is None
    assert banco.obter_sala(recente) is not None


# ------------------------------------------------------------------ quem aciona o expurgo


@pytest.fixture(params=["memoria", "supabase"])
def repo(request, banco):
    """Os dois repositórios cumprem o mesmo contrato de `apagar_expiradas`."""
    return RepositorioMemoria() if request.param == "memoria" else RepositorioSupabase(banco)


@pytest.mark.parametrize(
    ("agora", "removidas"),
    [
        pytest.param(CRIACAO + timedelta(days=30), 0, id="no-instante-exato"),
        pytest.param(CRIACAO + timedelta(days=30, seconds=1), 1, id="1s-depois"),
        # O mesmo contrato com `agora` em UTC (com fuso): 13:00 UTC = 10:00 em Brasília, o instante exato.
        pytest.param(EXPIRA_UTC, 0, id="utc-no-instante-exato"),
        pytest.param(EXPIRA_UTC - timedelta(hours=1), 0, id="utc-1h-antes"),
        pytest.param(EXPIRA_UTC + timedelta(seconds=1), 1, id="utc-1s-depois"),
    ],
)
def test_os_dois_repositorios_apagam_so_a_vencida(repo, agora, removidas):
    g = GerenciadorSalas(repo, relogio=Relogio(CRIACAO))
    vencida = _sala_com_dois_amigos(g)
    g.relogio = Relogio(CRIACAO + timedelta(days=10))
    recente = _sala_com_dois_amigos(g, "Sábado")

    assert repo.apagar_expiradas(agora) == removidas
    assert (repo.obter(vencida) is None) is bool(removidas)
    assert repo.obter(recente) is not None


class RepoContador(RepositorioMemoria):
    """Conta as chamadas e, se mandarem, falha como um banco fora do ar."""

    def __init__(self, erro: Exception | None = None):
        super().__init__()
        self.chamadas = 0
        self.erro = erro

    def apagar_expiradas(self, agora):
        self.chamadas += 1
        if self.erro is not None:
            raise self.erro
        return super().apagar_expiradas(agora)


def test_expurgo_roda_no_maximo_uma_vez_por_intervalo():
    relogio = Relogio(CRIACAO)
    repo = RepoContador()
    g = GerenciadorSalas(repo, relogio=relogio)

    assert g.expurgar_se_preciso() == 0
    relogio.agora += INTERVALO_EXPURGO - timedelta(seconds=1)
    assert g.expurgar_se_preciso() is None  # ainda dentro do intervalo: nem consulta o banco
    relogio.agora += timedelta(seconds=1)
    assert g.expurgar_se_preciso() == 0

    assert repo.chamadas == 2


def test_falha_no_expurgo_vira_aviso_sem_dados_e_tenta_de_novo(caplog):
    repo = RepoContador(erro=ConnectionError("conexão recusada por postgres://usuario:senha@host/banco"))
    g = GerenciadorSalas(repo, relogio=Relogio(CRIACAO))

    with caplog.at_level(logging.WARNING, logger="orquestrador.salas"):
        assert g.expurgar_se_preciso() is None  # não levanta: é tarefa de fundo
    assert "ConnectionError" in caplog.text
    assert "senha" not in caplog.text  # a mensagem do erro pode ter segredos: só o tipo vai para o log

    repo.erro = None
    assert g.expurgar_se_preciso() == 0  # a falha não conta como expurgo feito
    assert repo.chamadas == 2


@pytest.fixture
def api_com_relogio(monkeypatch):
    """A API com um gerenciador em memória e relógio controlado; devolve (cliente, gerenciador, relogio)."""
    relogio = Relogio(CRIACAO)
    g = GerenciadorSalas(RepoContador(), relogio=relogio)
    monkeypatch.setattr(salas_rotas, "_gerenciador", g)
    return TestClient(app), g, relogio


def _criar_pela_api(cliente, nome_role="Sexta"):
    r = cliente.post("/api/salas", json={"nome_role": nome_role, "organizador": "Marina", "maior_de_idade": True})
    assert r.status_code == 201, r.text
    return r.json()["codigo"]


def test_criar_sala_pela_api_apaga_as_vencidas(api_com_relogio):
    cliente, g, relogio = api_com_relogio
    antiga = _criar_pela_api(cliente, "Rolê de outubro")
    assert cliente.get(f"/api/salas/{antiga}").status_code == 200

    relogio.agora += timedelta(days=31)
    nova = _criar_pela_api(cliente, "Rolê de dezembro")  # o TestClient roda a tarefa de fundo antes de voltar

    assert cliente.get(f"/api/salas/{antiga}").status_code == 404
    assert cliente.get(f"/api/salas/{nova}").status_code == 200


def test_criar_sala_funciona_mesmo_com_o_expurgo_quebrado(api_com_relogio):
    cliente, g, _ = api_com_relogio
    g.repo.erro = ConnectionError("banco fora do ar")

    codigo = _criar_pela_api(cliente)

    assert cliente.get(f"/api/salas/{codigo}").status_code == 200
    assert g.repo.chamadas == 1
