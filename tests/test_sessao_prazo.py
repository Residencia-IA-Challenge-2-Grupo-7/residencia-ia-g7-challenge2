"""Sessões de 7 dias, inclusive as que foram abertas quando o prazo era 30 (issue #195)."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

from src.auth import senhas
from src.auth.repositorio import RepositorioAuthMemoria, Sessao, Usuario
from src.auth.rotas import DIAS_SESSAO_PADRAO, GerenciadorAuth, _token_hash
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import SupabaseClient

RAIZ = Path(__file__).resolve().parents[1]
AGORA = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)


class Relogio:
    def __init__(self):
        self.agora = AGORA

    def __call__(self):
        return self.agora


def _vale(auth, token) -> bool:
    try:
        auth.autenticar(token)
        return True
    except HTTPException as erro:
        assert erro.status_code == 401
        return False


@pytest.fixture(params=["memoria", "sqlite"])
def repo(request, tmp_path):
    if request.param == "memoria":
        yield RepositorioAuthMemoria()
        return
    r = RepositorioAuthSQL(SupabaseClient(db_path=tmp_path / "auth.db"))
    yield r
    r.cliente.fechar()


def _sessao_da_versao_antiga(repo, aberta_ha: timedelta) -> str:
    """Grava direto no repositório uma sessão como a versão anterior gravava: 30 dias a partir do login."""
    repo.criar_usuario(Usuario(id="00000000-0000-0000-0000-000000000001", nome="Marina",
                               email="marina@exemplo.com", senha_hash=senhas.gerar_hash_legado("segredo123")))
    token = f"token-antigo-{aberta_ha.days}"
    criada = AGORA - aberta_ha
    repo.criar_sessao(_token_hash(token), Sessao(usuario_id="00000000-0000-0000-0000-000000000001",
                                                 criada_em=criada, expira_em=criada + timedelta(days=30)))
    return token


def test_padrao_e_7_dias(monkeypatch):
    monkeypatch.delenv("AUTH_SESSAO_DIAS", raising=False)
    assert DIAS_SESSAO_PADRAO == 7
    relogio = Relogio()
    auth = GerenciadorAuth(relogio=relogio)
    _, token = auth.cadastrar("Marina", "marina@exemplo.com", "segredo123", True)

    relogio.agora += timedelta(days=6, hours=23)
    assert _vale(auth, token)
    relogio.agora += timedelta(hours=1)          # 7 dias exatos
    assert not _vale(auth, token)


def test_sessao_antiga_de_30_dias_com_mais_de_7_dias_deixa_de_valer(repo):
    token = _sessao_da_versao_antiga(repo, aberta_ha=timedelta(days=10))
    auth = GerenciadorAuth(repo, dias_sessao=7, relogio=Relogio())
    assert not _vale(auth, token)
    # A versão anterior ainda a aceitaria: o expira_em gravado é daqui a 20 dias.
    assert repo.obter_sessao(_token_hash(token)).valida_em(AGORA)


def test_sessao_antiga_recente_continua_valendo_ate_completar_7_dias(repo):
    token = _sessao_da_versao_antiga(repo, aberta_ha=timedelta(days=3))
    relogio = Relogio()
    auth = GerenciadorAuth(repo, dias_sessao=7, relogio=relogio)
    assert _vale(auth, token)                    # ninguém é deslogado de surpresa no deploy
    relogio.agora += timedelta(days=4)           # completa 7 dias desde o login
    assert not _vale(auth, token)


def test_vale_o_que_vencer_primeiro():
    s = Sessao("u", criada_em=AGORA, expira_em=AGORA + timedelta(days=7))
    # Prazo do ambiente maior que o gravado (ex.: AUTH_SESSAO_DIAS voltou a 30): o expira_em gravado manda.
    assert not s.valida_em(AGORA + timedelta(days=8), timedelta(days=30))
    # Prazo do ambiente menor que o gravado: o prazo de hoje manda.
    assert not s.valida_em(AGORA + timedelta(days=2), timedelta(days=1))
    assert s.valida_em(AGORA + timedelta(hours=23), timedelta(days=1))
    # Sem prazo máximo, só o expira_em (comportamento anterior).
    assert s.valida_em(AGORA + timedelta(days=6))


def test_revogada_continua_invalida_dentro_do_prazo():
    s = Sessao("u", criada_em=AGORA, expira_em=AGORA + timedelta(days=7), revogada_em=AGORA)
    assert not s.valida_em(AGORA + timedelta(minutes=1), timedelta(days=7))


def test_producao_e_exemplo_usam_7_dias():
    """O padrão do código não vale em produção se a infra define AUTH_SESSAO_DIAS: os três precisam bater."""
    yaml = (RAIZ / "infra" / "azure-containerapp.yaml").read_text(encoding="utf-8")
    script = (RAIZ / "infra" / "provisionar_azure.sh").read_text(encoding="utf-8")
    exemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    assert re.search(r'name: AUTH_SESSAO_DIAS\s+value: "(\d+)"', yaml).group(1) == str(DIAS_SESSAO_PADRAO)
    assert re.search(r'"AUTH_SESSAO_DIAS=(\d+)"', script).group(1) == str(DIAS_SESSAO_PADRAO)
    assert re.search(r"^AUTH_SESSAO_DIAS=(\d+)$", exemplo, re.M).group(1) == str(DIAS_SESSAO_PADRAO)
