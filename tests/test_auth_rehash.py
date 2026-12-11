"""Login com o custo novo do PBKDF2: rehash transparente e tempo igual para e-mail inexistente (issue #195)."""
import logging

import pytest
from fastapi import HTTPException

from src.auth import senhas
from src.auth.repositorio import RepositorioAuthMemoria, Usuario
from src.auth.rotas import GerenciadorAuth

EMAIL = "marina@exemplo.com"
SENHA = "segredo123"


def _conta_legada(repo, senha_hash=None):
    """Conta como as que já existem no banco: hash `salt$hash` com 120 mil iterações."""
    guardado = senha_hash if senha_hash is not None else senhas.gerar_hash_legado(SENHA)
    repo.criar_usuario(Usuario(id="u1", nome="Marina", email=EMAIL, senha_hash=guardado))
    return guardado


class _RepoQueConta(RepositorioAuthMemoria):
    def __init__(self):
        super().__init__()
        self.rehashes = 0

    def atualizar_senha_hash(self, usuario_id, senha_hash):
        self.rehashes += 1
        super().atualizar_senha_hash(usuario_id, senha_hash)


def test_conta_antiga_entra_e_migra_para_o_custo_novo_no_mesmo_login():
    repo = _RepoQueConta()
    legado = _conta_legada(repo)
    auth = GerenciadorAuth(repo, dias_sessao=30)

    usuario, token = auth.login(EMAIL, SENHA)

    assert token
    guardado = repo.obter_por_email(EMAIL).senha_hash
    assert guardado != legado
    assert senhas.iteracoes_do_hash(guardado) == senhas.ITERACOES == 600_000
    assert usuario.senha_hash == guardado
    assert repo.rehashes == 1

    auth.login(EMAIL, SENHA)       # continua entrando com a mesma senha
    assert repo.rehashes == 1      # e não refaz de novo um hash que já está no baseline


def test_conta_nova_ja_nasce_no_custo_novo_e_nao_refaz_no_login():
    repo = _RepoQueConta()
    auth = GerenciadorAuth(repo, dias_sessao=30)
    auth.cadastrar("Marina", EMAIL, SENHA, True)
    assert senhas.iteracoes_do_hash(repo.obter_por_email(EMAIL).senha_hash) == senhas.ITERACOES
    auth.login(EMAIL, SENHA)
    assert repo.rehashes == 0


def test_senha_errada_nao_mexe_no_hash():
    repo = _RepoQueConta()
    legado = _conta_legada(repo)
    with pytest.raises(HTTPException) as erro:
        GerenciadorAuth(repo, dias_sessao=30).login(EMAIL, "errada123")
    assert erro.value.status_code == 401
    assert repo.obter_por_email(EMAIL).senha_hash == legado
    assert repo.rehashes == 0


def test_falha_ao_gravar_o_hash_novo_nao_impede_o_login(caplog):
    class _RepoQueFalha(RepositorioAuthMemoria):
        def atualizar_senha_hash(self, usuario_id, senha_hash):
            raise ConnectionError("banco fora do ar")

    repo = _RepoQueFalha()
    legado = _conta_legada(repo)
    with caplog.at_level(logging.WARNING, logger="src.auth.rotas"):
        _, token = GerenciadorAuth(repo, dias_sessao=30).login(EMAIL, SENHA)
    assert token
    assert repo.obter_por_email(EMAIL).senha_hash == legado   # segue no hash antigo, migra no próximo login
    assert "Rehash" in caplog.text and SENHA not in caplog.text


@pytest.fixture
def conferencias(monkeypatch):
    """Registra contra qual hash cada login conferiu a senha."""
    vistos = []
    original = senhas.confere

    def _espiao(senha, guardado):
        vistos.append(guardado)
        return original(senha, guardado)

    monkeypatch.setattr(senhas, "confere", _espiao)
    return vistos


def test_email_sem_conta_confere_contra_hash_ficticio_do_mesmo_custo(conferencias):
    auth = GerenciadorAuth(RepositorioAuthMemoria(), dias_sessao=30)
    with pytest.raises(HTTPException) as erro:
        auth.login("ninguem@exemplo.com", SENHA)
    assert erro.value.status_code == 401
    assert conferencias == [senhas.hash_ficticio()]
    assert senhas.iteracoes_do_hash(conferencias[0]) == senhas.ITERACOES


def test_perfil_sem_senha_tambem_confere_contra_o_ficticio(conferencias):
    repo = RepositorioAuthMemoria()
    _conta_legada(repo, senha_hash="")       # senha_hash NULL no banco: perfil sem login
    with pytest.raises(HTTPException) as erro:
        GerenciadorAuth(repo, dias_sessao=30).login(EMAIL, SENHA)
    assert erro.value.status_code == 401
    assert conferencias == [senhas.hash_ficticio()]


def test_mesma_mensagem_para_email_inexistente_e_senha_errada():
    repo = RepositorioAuthMemoria()
    _conta_legada(repo)
    auth = GerenciadorAuth(repo, dias_sessao=30)
    with pytest.raises(HTTPException) as sem_conta:
        auth.login("ninguem@exemplo.com", SENHA)
    with pytest.raises(HTTPException) as senha_errada:
        auth.login(EMAIL, "errada123")
    assert sem_conta.value.detail == senha_errada.value.detail
