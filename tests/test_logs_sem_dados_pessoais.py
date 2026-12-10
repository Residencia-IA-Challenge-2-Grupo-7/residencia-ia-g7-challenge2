"""Nenhum dado pessoal ou orçamento nos logs de erro nem nas respostas de auth/salas (issue #131, ADR 0008).

Os dados sensíveis são montados em tempo de execução, nunca escritos na linha do `raise`: o traceback mostra
as linhas de código, e um literal ali faria o teste acusar o próprio código do teste.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from src import main as main_mod
from src.salas import rotas as salas_rotas
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria
from src.telemetria.logs_seguros import (
    MENSAGEM_OMITIDA,
    formatar_excecao_sem_mensagem,
    instalar_logs_sem_dados_pessoais,
)

ORIGEM = "Guará " + "QE 38 conjunto 4"
TETO = "R$ " + "37,50"
EMAIL = "bia.silva" + "@exemplo.com"
SENHA_BANCO = "senha" + "-do-banco-123"
DADOS = (ORIGEM, TETO, EMAIL, SENHA_BANCO)
MENSAGEM_PERIGOSA = f"Failing row contains (Bia, {ORIGEM}, {TETO}, {EMAIL}) via postgres://app:{SENHA_BANCO}@db"


def _sem_dados(texto: str) -> bool:
    return not any(d in texto for d in DADOS)


def _falha_interna():
    raise RuntimeError(MENSAGEM_PERIGOSA)


# ------------------------------------------------------------------ o filtro em si


def test_traceback_mantem_tipo_e_linhas_mas_perde_a_mensagem(caplog):
    with caplog.at_level(logging.ERROR):
        try:
            _falha_interna()
        except RuntimeError:
            logging.getLogger("qualquer.modulo").exception("deu ruim")

    assert _sem_dados(caplog.text)
    assert f"RuntimeError: {MENSAGEM_OMITIDA}" in caplog.text
    assert "in _falha_interna" in caplog.text  # quem depura ainda acha a linha do erro


def test_excecoes_encadeadas_tambem_perdem_a_mensagem():
    try:
        try:
            _falha_interna()
        except RuntimeError as original:
            raise ValueError(EMAIL) from original
    except ValueError as erro:
        texto = formatar_excecao_sem_mensagem(erro)

    assert _sem_dados(texto)
    assert "RuntimeError" in texto and "ValueError" in texto
    assert "direct cause" in texto


def _falha_secundaria():
    raise ValueError(EMAIL)


def test_grupo_de_excecoes_mostra_cada_sub_excecao_sem_mensagem():
    """O AnyIO/Starlette embrulham erros de `TaskGroup` em `ExceptionGroup`: o erro real fica dentro dele."""
    erros = []
    for falha in (_falha_interna, _falha_secundaria):
        try:
            falha()
        except Exception as e:  # noqa: BLE001
            erros.append(e)
    try:
        raise ExceptionGroup(TETO, erros)
    except ExceptionGroup as grupo:
        texto = formatar_excecao_sem_mensagem(grupo)

    assert _sem_dados(texto)
    assert "ExceptionGroup" in texto
    assert "sub-exceção 1 de 2" in texto and "sub-exceção 2 de 2" in texto
    assert "in _falha_interna" in texto and "in _falha_secundaria" in texto  # as linhas reais continuam lá
    assert "RuntimeError" in texto and "ValueError" in texto


def test_log_record_montado_a_mao_com_exc_info_true_nao_quebra():
    """`exc_info=True` só vira tupla dentro de `Logger._log`; montado direto pela fábrica, continua `True`."""
    fabrica = logging.getLogRecordFactory()

    registro = fabrica("qualquer", logging.ERROR, __file__, 1, "msg", None, True)

    assert registro.exc_info is True  # passou sem TypeError e sem mexer no que não entende


def test_vale_para_o_log_do_uvicorn(caplog):
    """O Starlette relança o erro depois de responder, e o uvicorn loga o traceback em `uvicorn.error`."""
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        try:
            _falha_interna()
        except RuntimeError:
            logging.getLogger("uvicorn.error").exception("Exception in ASGI application")

    assert "Exception in ASGI application" in caplog.text
    assert _sem_dados(caplog.text)


def test_log_sem_excecao_nao_muda(caplog):
    with caplog.at_level(logging.INFO):
        logging.getLogger("qualquer.modulo").info("sala %s criada", "ROLE-ABCD")
    assert caplog.records[-1].getMessage() == "sala ROLE-ABCD criada"


def test_instalar_de_novo_nao_embrulha_a_fabrica_duas_vezes():
    """Isolado: a fábrica é global ao processo, então o teste devolve a que encontrou."""
    original = logging.getLogRecordFactory()
    try:
        logging.setLogRecordFactory(logging.LogRecord)
        instalar_logs_sem_dados_pessoais()
        primeira = logging.getLogRecordFactory()
        instalar_logs_sem_dados_pessoais()
        assert primeira is not logging.LogRecord
        assert logging.getLogRecordFactory() is primeira
    finally:
        logging.setLogRecordFactory(original)


# ------------------------------------------------------------------ pela API de salas


class RepoQueQuebraAoGuardarParticipante(RepositorioMemoria):
    def salvar(self, sala):
        if sala.participantes:
            raise RuntimeError(MENSAGEM_PERIGOSA)
        super().salvar(sala)


class RepoForaDoAr(RepositorioMemoria):
    def obter(self, codigo):
        raise ConnectionError(MENSAGEM_PERIGOSA)


@pytest.fixture
def cliente_com_repo(monkeypatch):
    def montar(repo):
        monkeypatch.setattr(salas_rotas, "_gerenciador", GerenciadorSalas(repo))
        return TestClient(main_mod.app, raise_server_exceptions=False)
    return montar


def test_erro_500_ao_entrar_na_sala_nao_vaza_os_4_campos(cliente_com_repo, caplog):
    cliente = cliente_com_repo(RepoQueQuebraAoGuardarParticipante())
    codigo = cliente.post(
        "/api/salas", json={"nome_role": "Sexta", "organizador": "Ana", "maior_de_idade": True}
    ).json()["codigo"]

    with caplog.at_level(logging.INFO):
        r = cliente.post(
            f"/api/salas/{codigo}/participantes",
            json={"nome": "Bia", "maior_de_idade": True, "origem": ORIGEM, "horarios": "sexta 19h",
                  "teto": TETO, "preferencias": "barzinho"},
        )

    assert r.status_code == 500
    assert _sem_dados(r.text)
    assert _sem_dados(caplog.text)
    assert r.json()["request_id"] in caplog.text  # o erro continua rastreável pelo request_id


def test_erro_503_loga_so_o_tipo_do_erro(cliente_com_repo, caplog):
    cliente = cliente_com_repo(RepoForaDoAr())

    with caplog.at_level(logging.WARNING):
        r = cliente.get("/api/salas/ROLE-ABCD")

    assert r.status_code == 503
    assert _sem_dados(r.text)
    assert _sem_dados(caplog.text)
    assert '"detalhe": "ConnectionError"' in caplog.text


# ------------------------------------------------------------------ respostas 422 não ecoam o que foi digitado


def test_422_do_cadastro_nao_ecoa_a_senha():
    senha_longa = "MinhaSenhaSecreta" * 10  # passa do máximo de 128 caracteres
    r = TestClient(main_mod.app).post(
        "/api/auth/cadastro",
        json={"nome": "Bia", "email": EMAIL, "senha": senha_longa, "maior_de_idade": True},
    )
    assert r.status_code == 422
    assert "MinhaSenhaSecreta" not in r.text
    assert EMAIL not in r.text


def test_422_ao_entrar_na_sala_nao_ecoa_o_teto(cliente_com_repo):
    cliente = cliente_com_repo(RepositorioMemoria())
    codigo = cliente.post(
        "/api/salas", json={"nome_role": "Sexta", "organizador": "Ana", "maior_de_idade": True}
    ).json()["codigo"]
    teto_longo = TETO * 10  # passa do máximo de 40 caracteres

    r = cliente.post(
        f"/api/salas/{codigo}/participantes",
        json={"nome": "Bia", "maior_de_idade": True, "origem": ORIGEM, "horarios": "", "teto": teto_longo,
              "preferencias": ""},
    )

    assert r.status_code == 422
    assert _sem_dados(r.text)
