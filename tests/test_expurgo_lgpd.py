"""Descarte LGPD das salas vencidas: `SupabaseClient.apagar_salas_expiradas()` (ADR 0008, issue #131).

A sala vence 30 dias depois de criada (`expira_em`). Ao vencer, sai do banco com tudo o que é dela, pelo
ON DELETE CASCADE: participantes com os 4 campos secretos, janelas, cartões de sugestão e votos.
Os testes rodam no SQLite, o mesmo `schema.sql` do Supabase.
"""
from datetime import datetime, timedelta, timezone

import pytest

from src.db.supabase_client import FUSO_BRASILIA, RepositorioSupabase, SupabaseClient
from src.salas.gerenciador_salas import GerenciadorSalas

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
