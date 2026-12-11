"""Melhorias dos feedbacks do piloto (branch feat/melhorias-feedbacks-piloto):

- rolês gratuitos aceitos (vibe + filtro determinístico + base oficial no fallback);
- geração automática das sugestões quando todos confirmam (sem esperar o organizador);
- sala criada com número esperado de pessoas, que o organizador pode aumentar;
- motivo agregado quando nenhum lugar é encontrado (painel.motivo_sem_sugestoes).

    PYTHONPATH=. pytest -v tests/test_melhorias_feedbacks_piloto.py
"""
import copy
import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.interpretador.campos import interpretar_campos
from src.main import app
from src.orquestracao.llm import ClienteLLM
from src.salas import sugestoes as motor
from src.salas.gerenciador_salas import AVISO_FALHA_GERACAO_AUTO, ErroSala, GerenciadorSalas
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
    sem_custo = copy.deepcopy(pago)
    sem_custo.update({"id": "sem-custo-teste", "nome": "Sem Custo Teste", "custo_medio_rs": None})
    perfis = {"m1": perfil, "m2": perfil}
    janelas = cruzar({pid: pf.janelas for pid, pf in perfis.items()}, TER)
    assert janelas
    res = motor.gerar(perfis, janelas, [pago, gdf, sem_custo], TER)
    assert res.sugestoes and all(float(s.consumo_rs) == 0 for s in res.sugestoes)
    # Pago conta como não gratuito; registro sem custo informado (None) também não é "grátis".
    assert res.descartes["nao_gratuito"] == 2

    res2 = motor.gerar(perfis, janelas, [pago], TER)
    assert res2.sugestoes == [] and res2.descartes["nao_gratuito"] == 1


def test_definir_esperados_respeita_quem_ja_entrou(ambiente):
    cliente, g = ambiente
    sala, tok_org = g.criar_sala("Rolê", "Rafaela", True, participantes_esperados=None)
    # 4 pessoas entram; só 2 confirmam.
    toks = []
    for nome in ("Rafaela", "Bia", "Cadu", "Duda"):
        p, tok = g.entrar(sala.codigo, nome, True, "Asa Norte 408", "Sábado à noite", "80",
                          "vou de carro")
        toks.append((p, tok))
    for p, tok in toks[:2]:
        g.confirmar(sala.codigo, p.id, tok)

    # Esperado não pode ficar abaixo dos 4 que já estão dentro (não só dos confirmados).
    r = cliente.put(f"/api/salas/{sala.codigo}/participantes-esperados",
                    json={"quantidade": 2}, headers={"X-Token": tok_org})
    assert r.status_code == 422
    r = cliente.put(f"/api/salas/{sala.codigo}/participantes-esperados",
                    json={"quantidade": 4}, headers={"X-Token": tok_org})
    assert r.status_code == 200, r.text
    assert r.json()["participantes_esperados"] == 4


def test_trava_impede_dupla_geracao_concorrente(ambiente):
    _, g = ambiente
    sala, tok_org = g.criar_sala("Rolê", "Rafaela", True, participantes_esperados=2)
    for nome in ("Rafaela", "Bia"):
        p, tok = g.entrar(sala.codigo, nome, True, "Asa Norte 408", "Sábado à noite", "80",
                          "vou de carro")
        g.confirmar(sala.codigo, p.id, tok)

    trava = g._trava_geracao(sala.codigo)
    assert trava.acquire(blocking=False)
    try:
        with pytest.raises(ErroSala) as exc:
            g.gerar_sugestoes(sala.codigo, tok_org)
        assert exc.value.status == 409
        # Automática também recusa em silêncio, sem marcar falha (outra geração está rodando).
        assert g.gerar_automatico_se_completo(sala.codigo) is None
        painel = g.painel(sala.codigo)
        assert not any(a.startswith(AVISO_FALHA_GERACAO_AUTO) for a in painel["avisos"])
    finally:
        trava.release()


def test_falha_automatica_sinaliza_e_libera_manual(ambiente, monkeypatch):
    _, g = ambiente
    sala, _tok_org = g.criar_sala("Rolê", "Rafaela", True, participantes_esperados=2)
    for nome in ("Rafaela", "Bia"):
        p, tok = g.entrar(sala.codigo, nome, True, "Asa Norte 408", "Sábado à noite", "80",
                          "vou de carro")
        g.confirmar(sala.codigo, p.id, tok)

    def _falha(_sala):
        raise RuntimeError("boom")

    monkeypatch.setattr(g, "_executar_geracao_sala", _falha)
    assert g.gerar_automatico_se_completo(sala.codigo) is None
    painel = g.painel(sala.codigo)
    assert painel["gerando_sugestoes"] is False
    assert painel["gerar_automaticamente"] is False  # não fica preso em "gerando automaticamente"
    assert any(a.startswith(AVISO_FALHA_GERACAO_AUTO) for a in painel["avisos"])


def test_gratuito_tambem_no_multiagente_offline():
    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: TER,
                         cliente_llm=ClienteLLM(offline=True), usar_multiagente=True)
    sala, tok_org = g.criar_sala("Rolê grátis", "Rafaela", True, participantes_esperados=2)
    for nome in ("Rafaela", "Bia"):
        p, tok = g.entrar(sala.codigo, nome, True, "Asa Norte 408", "Sábado à tarde", "80",
                          "Quero um rolê gratuito, vou de metrô")
        g.confirmar(sala.codigo, p.id, tok)
    painel = g.gerar_sugestoes(sala.codigo, tok_org)
    assert painel["sugestoes"], "multiagente offline deveria entregar ao menos um gratuito (ou cair no fallback filtrado)"
    assert all(float(s["consumo_estimado_rs"]) == 0 for s in painel["sugestoes"])


def test_teto_zero_sem_palavra_gratuito_so_aceita_gratuitos():
    gdf = carregar_lugares_oficiais()[0]
    pago = copy.deepcopy(gdf)
    pago.update({"id": "pago-teste", "nome": "Lugar Pago Teste", "custo_medio_rs": 50.0, "gratuito": False})
    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: TER, lugares=[pago, gdf],
                         usar_multiagente=False)
    sala, tok_org = g.criar_sala("Rolê", "Rafaela", True, participantes_esperados=2)
    for nome in ("Rafaela", "Bia"):
        p, tok = g.entrar(sala.codigo, nome, True, "Asa Norte 408", "Sábado à tarde", "0",
                          "vou a pé")
        g.confirmar(sala.codigo, p.id, tok)
    painel = g.gerar_sugestoes(sala.codigo, tok_org)
    assert painel["sugestoes"] and all(float(s["consumo_estimado_rs"]) == 0 for s in painel["sugestoes"])


def test_base_runtime_versionada_eh_274_curados_mais_79_oficiais():
    """A base de runtime versionada é 274 (2FA+embeddings) + 79 oficiais; os 719 OSM
    da coleta de 03/12 foram removidos na auditoria e não são versionados nem usados."""
    raiz = Path(__file__).resolve().parents[1]
    base = json.loads((raiz / "data" / "banco_aprovado_2fa.json").read_text(encoding="utf-8"))
    embeddings = json.loads(
        (raiz / "data" / "banco_vetorial_embeddings.json").read_text(encoding="utf-8")
    )
    oficiais = json.loads(
        (raiz / "data" / "base_aberta" / "lugares_oficiais_df.json").read_text(encoding="utf-8")
    )
    assert len(base) == 274
    assert len(embeddings) == 274
    assert all(len(e.get("embedding_vector") or []) == 3072 for e in embeddings)
    assert len(oficiais) == 79
    assert not (raiz / "data" / "base_aberta" / "lugares_osm.json").exists()

    readme = (raiz / "README.md").read_text(encoding="utf-8")
    assert "274 lugares curados" in readme and "79 lugares oficiais" in readme
    assert "719 locais" not in readme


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
