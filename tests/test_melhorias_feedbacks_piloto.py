"""Melhorias dos feedbacks do piloto (branch feat/melhorias-feedbacks-piloto):

- rolês gratuitos aceitos (vibe + filtro determinístico + base oficial no fallback);
- geração automática das sugestões quando todos confirmam (sem esperar o organizador);
- sala criada com número esperado de pessoas, que o organizador pode aumentar;
- motivo agregado quando nenhum lugar é encontrado (painel.motivo_sem_sugestoes).

    PYTHONPATH=. pytest -v tests/test_melhorias_feedbacks_piloto.py
"""
import copy
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.interpretador.campos import interpretar_campos
from src.main import app
from src.salas import sugestoes as motor
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.integracoes import carregar_lugares_oficiais
from src.salas.janelas import cruzar
from src.salas.repositorio import RepositorioMemoria
from src.salas.rotas import obter_gerenciador

TER = datetime(2026, 11, 10, 14, 0)  # terça-feira, 14h (mesmo relógio do test_salas_backend)


@pytest.fixture()
def ambiente():
    repo = RepositorioMemoria()
    g = GerenciadorSalas(repo, relogio=lambda: TER, usar_multiagente=False)
    app.dependency_overrides[obter_gerenciador] = lambda: g
    yield TestClient(app), g
    app.dependency_overrides.clear()


def _criar(cliente, esperados=2, teto="80", preferencias="Barzinho ou café calmo, vou de carro"):
    r = cliente.post("/api/salas", json={
        "nome_role": "Rolê da turma", "organizador": "Rafaela", "maior_de_idade": True,
        "participantes_esperados": esperados,
    })
    assert r.status_code == 201, r.text
    corpo = r.json()
    return corpo["codigo"], corpo["token_organizador"], corpo["sala"]


def _entrar_confirmar(cliente, codigo, nome, **kw):
    dados = {
        "nome": nome, "maior_de_idade": True, "origem": "Asa Norte 408",
        "horarios": "Sábado à noite", "teto": "80",
        "preferencias": "Barzinho ou café calmo, vou de carro",
    }
    dados.update(kw)
    r = cliente.post(f"/api/salas/{codigo}/participantes", json=dados)
    assert r.status_code == 201, r.text
    corpo = r.json()
    r = cliente.post(
        f"/api/salas/{codigo}/participantes/{corpo['participante_id']}/confirmar",
        headers={"X-Token": corpo["token"]},
    )
    assert r.status_code == 200, r.text
    return corpo["participante_id"], corpo["token"]


def test_criar_sala_com_participantes_esperados(ambiente):
    cliente, _ = ambiente
    _, _, sala = _criar(cliente, esperados=4)
    assert sala["participantes_esperados"] == 4

    r = cliente.post("/api/salas", json={
        "nome_role": "X", "organizador": "Rafaela", "maior_de_idade": True,
        "participantes_esperados": 1,
    })
    assert r.status_code == 422
    r = cliente.post("/api/salas", json={
        "nome_role": "X", "organizador": "Rafaela", "maior_de_idade": True,
        "participantes_esperados": 21,
    })
    assert r.status_code == 422


def test_entrar_alem_do_esperado_bloqueia_e_organizador_aumenta(ambiente):
    cliente, _ = ambiente
    codigo, tok_org, _ = _criar(cliente, esperados=2)
    pid1, _tok1 = _entrar_confirmar(cliente, codigo, "Rafaela")
    _entrar_confirmar(cliente, codigo, "Bia")

    # terceira pessoa não entra: a sala foi criada para 2
    r = cliente.post(f"/api/salas/{codigo}/participantes", json={
        "nome": "Cadu", "maior_de_idade": True, "origem": "Ceilândia Centro",
        "horarios": "Sábado à noite", "teto": "60", "preferencias": "vou de metrô",
    })
    assert r.status_code == 409

    # participante não pode alterar o esperado; só o organizador
    r = cliente.put(f"/api/salas/{codigo}/participantes-esperados",
                    json={"quantidade": 3}, headers={"X-Token": _tok1})
    assert r.status_code == 403
    r = cliente.put(f"/api/salas/{codigo}/participantes-esperados",
                    json={"quantidade": 3}, headers={"X-Token": tok_org})
    assert r.status_code == 200, r.text
    assert r.json()["participantes_esperados"] == 3

    r = cliente.post(f"/api/salas/{codigo}/participantes", json={
        "nome": "Cadu", "maior_de_idade": True, "origem": "Ceilândia Centro",
        "horarios": "Sábado à noite", "teto": "60", "preferencias": "barzinho, vou de metrô",
    })
    assert r.status_code == 201, r.text


def test_geracao_automatica_ao_completar_o_esperado(ambiente):
    cliente, _ = ambiente
    codigo, _, _ = _criar(cliente, esperados=2)
    _entrar_confirmar(cliente, codigo, "Rafaela")
    painel = cliente.get(f"/api/salas/{codigo}").json()
    assert painel["status"] == "coletando" and painel["sugestoes"] == []
    assert painel["participantes_esperados"] == 2 and painel["confirmados_total"] == 1

    _entrar_confirmar(cliente, codigo, "Bia")  # ninguém chamou gerar-sugestoes
    painel = cliente.get(f"/api/salas/{codigo}").json()
    assert painel["status"] == "votacao"
    assert painel["sugestoes"], "sugestões deveriam ter sido geradas automaticamente"
    assert painel["motor"] == "regras"  # fixture desliga o multiagente


def test_sem_esperado_nao_dispara_sozinho_mas_manual_funciona(ambiente):
    cliente, _ = ambiente
    codigo, tok_org, sala = _criar(cliente, esperados=None)
    assert sala["participantes_esperados"] is None
    _entrar_confirmar(cliente, codigo, "Rafaela")
    _entrar_confirmar(cliente, codigo, "Bia")
    painel = cliente.get(f"/api/salas/{codigo}").json()
    # Sem número esperado não dá para saber se mais gente ainda vai entrar: nada de disparo prematuro.
    assert painel["status"] == "coletando" and painel["motor"] is None
    r = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "votacao" and r.json()["sugestoes"]


def test_motivo_quando_nenhum_lugar_atende(ambiente):
    cliente, _ = ambiente
    codigo, _, _ = _criar(cliente, esperados=2)
    _entrar_confirmar(cliente, codigo, "Rafaela", teto="1")
    _entrar_confirmar(cliente, codigo, "Bia", teto="1")
    painel = cliente.get(f"/api/salas/{codigo}").json()
    assert painel["status"] == "coletando" and painel["sugestoes"] == []
    motivo = painel["motivo_sem_sugestoes"]
    assert motivo and "orçamento" in motivo


def test_gratuito_vira_baratinho_e_motor_so_devolve_gratuitos():
    perfil = interpretar_campos(
        "Asa Norte 408", "Sábado à tarde", "80",
        "Quero um rolê gratuito, vou de metrô", agora=TER,
    )
    assert "Baratinho" in perfil.preferencias.vibes

    gdf = carregar_lugares_oficiais()[0]
    pago = copy.deepcopy(gdf)
    pago.update({"id": "pago-teste", "nome": "Lugar Pago Teste", "custo_medio_rs": 50.0, "gratuito": False})
    perfis = {"m1": perfil, "m2": perfil}
    janelas = cruzar({pid: pf.janelas for pid, pf in perfis.items()}, TER)
    assert janelas
    res = motor.gerar(perfis, janelas, [pago, gdf], TER)
    assert res.sugestoes and all(float(s.consumo_rs) == 0 for s in res.sugestoes)
    assert res.descartes["nao_gratuito"] == 1

    res2 = motor.gerar(perfis, janelas, [pago], TER)
    assert res2.sugestoes == [] and res2.descartes["nao_gratuito"] == 1


def test_persistencia_esperados_e_motivo_no_sqlite():
    cli_db = SupabaseClient(use_memory_fallback=True)
    try:
        cli_db.garantir_schema()
        repo = RepositorioSupabase(cli_db)
        g = GerenciadorSalas(repo, relogio=lambda: TER, usar_multiagente=False)
        sala, _ = g.criar_sala("Rolê", "Rafaela", True, participantes_esperados=3)
        sala.motivo_sem_sugestoes = "Nenhum lugar pôde ser sugerido: teste."
        repo.salvar(sala)
        relida = repo.obter(sala.codigo)
        assert relida is not None
        assert relida.participantes_esperados == 3
        assert relida.motivo_sem_sugestoes == "Nenhum lugar pôde ser sugerido: teste."
    finally:
        cli_db.fechar()
