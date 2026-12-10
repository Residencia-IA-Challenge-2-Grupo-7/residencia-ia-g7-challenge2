"""Formato e conferência dos hashes de senha (`src/auth/senhas.py`, issue #195)."""
import re

import pytest

from src.auth import senhas

SALT_FIXO = bytes.fromhex("00112233445566778899aabbccddeeff")
# Gerado pelo `_hash_senha` antigo de src/auth/rotas.py (PBKDF2-HMAC-SHA256, 120.000 iterações, "salt$hash")
# para a senha "segredo123" com SALT_FIXO. É o formato de todas as contas que já existem no banco.
HASH_DA_VERSAO_ANTIGA = (
    "00112233445566778899aabbccddeeff$496fc9b5156e7bf0feb5f57bbeb4ca0278c96be085fe4792a5d38b1662b19082"
)
_RE_LEGADO = re.compile(r"^[0-9a-f]{32}\$[0-9a-f]{64}$")


def test_hash_gravado_pela_versao_antiga_continua_conferindo():
    assert senhas.confere("segredo123", HASH_DA_VERSAO_ANTIGA)
    assert not senhas.confere("segredo124", HASH_DA_VERSAO_ANTIGA)
    assert senhas.iteracoes_do_hash(HASH_DA_VERSAO_ANTIGA) == senhas.ITERACOES_LEGADO == 120_000


def test_legado_gerado_agora_e_identico_ao_da_versao_antiga():
    assert senhas.gerar_hash_legado("segredo123", salt=SALT_FIXO) == HASH_DA_VERSAO_ANTIGA


def test_formato_versionado_guarda_o_custo_e_confere():
    guardado = senhas.gerar_hash("segredo123", 1_000, salt=SALT_FIXO)
    assert guardado.startswith("pbkdf2_sha256$1000$00112233445566778899aabbccddeeff$")
    assert senhas.iteracoes_do_hash(guardado) == 1_000
    assert senhas.confere("segredo123", guardado)
    assert not senhas.confere("Segredo123", guardado)


def test_mesma_senha_mesmo_salt_e_mesmo_custo_dao_o_mesmo_digest_nos_dois_formatos():
    """O formato versionado só embrulha o mesmo PBKDF2: nenhuma mudança de criptografia neste passo."""
    versionado = senhas.gerar_hash("segredo123", senhas.ITERACOES_LEGADO, salt=SALT_FIXO)
    assert versionado.split("$")[-1] == HASH_DA_VERSAO_ANTIGA.split("$")[-1]


def test_cadastro_ainda_grava_no_formato_legado():
    """Quem fizer rollback desta versão continua lendo as senhas criadas por ela. Muda no próximo commit."""
    guardado = senhas.hash_para_gravar("segredo123")
    assert _RE_LEGADO.match(guardado)
    assert senhas.confere("segredo123", guardado)


def test_salt_novo_a_cada_hash():
    assert senhas.hash_para_gravar("segredo123") != senhas.hash_para_gravar("segredo123")
    assert senhas.gerar_hash("x", 10) != senhas.gerar_hash("x", 10)


@pytest.mark.parametrize(
    "guardado",
    [
        "",                                        # perfil sem login (senha_hash NULL vira "")
        "texto-qualquer",
        "zz$abcd",                                 # salt que não é hex
        "$abcd",                                   # salt vazio
        "0011$",                                   # hash vazio
        "a$b$c",                                   # 3 partes
        "md5$1000$0011$abcd",                      # outro algoritmo
        "pbkdf2_sha256$mil$0011$abcd",             # iterações que não são número
        "pbkdf2_sha256$0$0011$abcd",
        "pbkdf2_sha256$-5$0011$abcd",
        "pbkdf2_sha256$99999999999$0011$abcd",     # acima do teto: não pode travar o login
    ],
)
def test_hash_invalido_nunca_confere_nem_explode(guardado):
    assert senhas.confere("segredo123", guardado) is False
    assert senhas.iteracoes_do_hash(guardado) is None


@pytest.mark.parametrize("iteracoes", [0, -1, senhas.ITERACOES_MAXIMAS + 1])
def test_gerar_hash_recusa_custo_fora_do_intervalo(iteracoes):
    with pytest.raises(ValueError):
        senhas.gerar_hash("segredo123", iteracoes)
