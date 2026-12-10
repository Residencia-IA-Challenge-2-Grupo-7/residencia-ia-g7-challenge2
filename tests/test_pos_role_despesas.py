"""Testes das rotas REST de Pós-Rolê (divisão de conta + Pix BR Code + persistência) — Issue #133.

Cobre RF-30, RF-32, RF-33, RF-34, RNF-02 e RNF-04 tanto em `RepositorioMemoria` quanto em
`RepositorioSupabase` (SQLite persistente), validando:
- lançamento de despesa com itens parciais (`excluidos` e `consumidores`), centavos exatos em Decimal/Fraction;
- geração determinística de Pix BR Code com CRC16 válido e campos EMV conferíveis;
- sigilo estrito por ator (devedor vê apenas o próprio rateio/Pix; painel público nunca expõe chave/dívidas);
- controle de permissão na baixa de pagamento (somente pagador ou organizador; nunca o devedor);
- persistência real nas tabelas `despesas_pos_role` e `despesa_rateios` sobrevivendo a reinício.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.financas.pix import crc_confere, ler_campos
from src.main import app
from src.salas import rotas as salas_rotas
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria, trocar_repositorio


def _criar_sala_com_tres_amigos(client: TestClient):
    """Cria sala com Rafaela (pagadora), Bia e Cadu (devedores) + Duda (não compareceu)."""
    res_sala = client.post(
        "/api/salas",
        json={"nome_role": "Bar de Sexta", "organizador": "Rafaela", "maior_de_idade": True},
    )
    assert res_sala.status_code == 201
    dados_sala = res_sala.json()
    codigo = dados_sala["codigo"]
    token_org = dados_sala["token_organizador"]

    participantes = {}
    for nome, origem, teto in (
        ("Rafaela", "Asa Sul", "100"),
        ("Bia", "Águas Claras", "80"),
        ("Cadu", "Asa Norte", "90"),
        ("Duda", "Guará", "70"),
    ):
        r = client.post(
            f"/api/salas/{codigo}/participantes",
            json={
                "nome": nome,
                "maior_de_idade": True,
                "origem": origem,
                "horarios": "Sexta das 19h às 23h",
                "teto": teto,
                "preferencias": "barzinho calmo, vou de Uber",
            },
        )
        assert r.status_code == 201
        corpo = r.json()
        rc = client.post(
            f"/api/salas/{codigo}/participantes/{corpo['participante_id']}/confirmar",
            headers={"X-Token": corpo["token"]},
        )
        assert rc.status_code == 200
        participantes[nome] = {"id": corpo["participante_id"], "token": corpo["token"]}

    return codigo, token_org, participantes


@pytest.fixture(params=["memoria", "supabase_sqlite"])
def ambiente_pos_role(request, tmp_path):
    """Instala um GerenciadorSalas isolado em memória ou em RepositorioSupabase (SQLite em disco)."""
    db_path = tmp_path / "pos_role.db"
    cliente_db = None
    if request.param == "memoria":
        repo = RepositorioMemoria()
    else:
        cliente_db = SupabaseClient(database_url=None, db_path=db_path)
        repo = RepositorioSupabase(cliente=cliente_db)

    trocar_repositorio(repo)
    gerenciador = GerenciadorSalas(
        repo=repo,
        relogio=lambda: datetime(2026, 12, 8, 22, 0),
        usar_multiagente=False,
    )
    app.dependency_overrides[salas_rotas.obter_gerenciador] = lambda: gerenciador
    client = TestClient(app)
    try:
        yield request.param, client, db_path
    finally:
        app.dependency_overrides.clear()
        trocar_repositorio(None)
        if cliente_db is not None:
            cliente_db.fechar()


def test_fluxo_completo_pos_role_rateio_pix_sigilo_e_baixa(ambiente_pos_role):
    modo, client, db_path = ambiente_pos_role
    codigo, token_org, parts = _criar_sala_com_tres_amigos(client)
    rafa, bia, cadu, duda = parts["Rafaela"], parts["Bia"], parts["Cadu"], parts["Duda"]

    # 1. Rafaela lança R$ 200,00 entre os 3 presentes (Duda não foi); chope de R$ 60 sem a Bia
    res_lancar = client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={
            "valor_total_rs": "200.00",
            "chave_pix": "Rafaela@Email.com",
            "descricao": "Conta do bar",
            "participantes_presentes": [rafa["id"], bia["id"], cadu["id"]],
            "itens": [{"descricao": "Chope", "valor": "60.00", "excluidos": [bia["id"]]}],
        },
    )
    assert res_lancar.status_code == 201
    desp = res_lancar.json()
    despesa_id = desp["id"]

    # Centavos exatos: 140/3 = 46.666... -> 46.66 (Bia), 76.666... -> 76.66 (Cadu), absorvido 4/300 = 0.01
    assert desp["valor_total_rs"] == "200.00"
    assert desp["centavos_do_pagador_rs"] == "0.01"
    assert desp["tipo_chave_pix"] == "email"
    assert desp["chave_pix_mascarada"] == "ra***@email.com"
    assert "rafaela@email.com" not in str(desp)
    assert desp["papel_na_despesa"] == "pagador"
    assert desp["quitado"] is False
    assert desp["total_pago_rs"] == "0.00"
    assert desp["total_pendente_rs"] == "123.32"

    por_devedor = {r["devedor_participante_id"]: r for r in desp["rateios"]}
    assert set(por_devedor) == {bia["id"], cadu["id"]}
    assert por_devedor[bia["id"]]["valor_rs"] == "46.66"
    assert por_devedor[cadu["id"]]["valor_rs"] == "76.66"

    # 2. Painel público NUNCA expõe chave Pix, valores de rateio nem despesas
    painel_txt = client.get(f"/api/salas/{codigo}").text
    assert "rafaela@email.com" not in painel_txt.lower()
    assert "46.66" not in painel_txt
    assert "76.66" not in painel_txt

    # 3. Bia consulta suas despesas -> vê SOMENTE o próprio rateio + Pix BR Code válido (nunca a dívida do Cadu)
    res_bia = client.get(f"/api/salas/{codigo.lower()}/despesas", headers={"X-Token": bia["token"]})
    assert res_bia.status_code == 200
    corpo_bia = res_bia.json()
    assert corpo_bia["total_a_pagar_rs"] == "46.66"
    assert corpo_bia["total_a_receber_rs"] == "0.00"
    desp_bia = corpo_bia["despesas"][0]
    assert desp_bia["papel_na_despesa"] == "devedor"
    assert "rateios" not in desp_bia  # RNF-02: não vê o rateio dos outros
    assert "participantes_presentes" not in desp_bia
    assert "itens" not in desp_bia
    assert "76.66" not in res_bia.text
    meu_bia = desp_bia["meu_rateio"]
    assert meu_bia["valor_rs"] == "46.66"
    assert meu_bia["pago"] is False
    assert crc_confere(meu_bia["codigo_pix"])
    campos_bia = ler_campos(meu_bia["codigo_pix"])
    assert campos_bia["54"] == "46.66"
    assert campos_bia["59"] == "Rafaela"
    assert campos_bia["60"] == "BRASILIA"
    assert "Confira o nome" in meu_bia["aviso_conferencia"]

    # 4. Rota dedicada /pix para o Cadu devolve BR Code de R$ 76,66 com CRC16 válido
    res_pix_cadu = client.get(
        f"/api/salas/{codigo}/despesas/{despesa_id}/pix",
        headers={"X-Token": cadu["token"]},
    )
    assert res_pix_cadu.status_code == 200
    pix_cadu = res_pix_cadu.json()
    assert pix_cadu["valor_rs"] == "76.66"
    assert crc_confere(pix_cadu["codigo_pix"])
    assert ler_campos(pix_cadu["codigo_pix"])["54"] == "76.66"

    # 5. Duda (não compareceu) vê a despesa como isenta, sem detalhes financeiros, e não tem Pix a pagar
    res_duda = client.get(f"/api/salas/{codigo}/despesas/{despesa_id}", headers={"X-Token": duda["token"]})
    assert res_duda.status_code == 200
    corpo_duda = res_duda.json()
    assert corpo_duda["papel_na_despesa"] == "isento"
    assert corpo_duda["meu_rateio"] is None
    for campo_privado in ("rateios", "valor_total_rs", "itens", "participantes_presentes", "chave_pix_mascarada"):
        assert campo_privado not in corpo_duda
    assert client.get(
        f"/api/salas/{codigo}/despesas/{despesa_id}/pix",
        headers={"X-Token": duda["token"]},
    ).status_code == 404

    # 5b. Organizador vê total_pendente_sala_rs explícito (e total_a_receber_rs zerado)
    res_org = client.get(f"/api/salas/{codigo}/despesas", headers={"X-Token": token_org})
    assert res_org.status_code == 200
    assert res_org.json()["total_a_receber_rs"] == "0.00"
    assert res_org.json()["total_pendente_sala_rs"] == "123.32"

    # 6. Devedor NÃO pode dar baixa na própria dívida (RF-34 -> 403)
    res_baixa_proibida = client.post(
        f"/api/salas/{codigo}/despesas/{despesa_id}/rateios/{bia['id']}/pagar",
        headers={"X-Token": bia["token"]},
    )
    assert res_baixa_proibida.status_code == 403

    # 7. Rafaela (pagadora) dá baixa no rateio da Bia
    res_baixa_bia = client.post(
        f"/api/salas/{codigo}/despesas/{despesa_id}/rateios/{bia['id']}/pagar",
        headers={"X-Token": rafa["token"]},
    )
    assert res_baixa_bia.status_code == 200
    b_bia = res_baixa_bia.json()
    assert b_bia["pago"] is True
    assert b_bia["ja_estava_pago"] is False
    assert b_bia["despesa_quitada"] is False
    assert b_bia["despesa"]["total_pago_rs"] == "46.66"
    assert b_bia["despesa"]["total_pendente_rs"] == "76.66"

    # Baixa repetida é idempotente e preserva pago_em
    res_baixa_rep = client.post(
        f"/api/salas/{codigo}/despesas/{despesa_id}/rateios/{bia['id']}/pagar",
        headers={"X-Token": rafa["token"]},
    )
    assert res_baixa_rep.status_code == 200
    assert res_baixa_rep.json()["ja_estava_pago"] is True
    assert res_baixa_rep.json()["pago_em"] == b_bia["pago_em"]

    # 8. Organizador dá baixa no rateio do Cadu -> despesa inteira quitada!
    res_baixa_cadu = client.post(
        f"/api/salas/{codigo}/despesas/{despesa_id}/rateios/{cadu['id']}/pagar",
        headers={"X-Token": token_org},
    )
    assert res_baixa_cadu.status_code == 200
    b_cadu = res_baixa_cadu.json()
    assert b_cadu["despesa_quitada"] is True
    assert b_cadu["despesa"]["quitado"] is True
    assert b_cadu["despesa"]["total_pendente_rs"] == "0.00"

    # 9. Em modo supabase_sqlite, fecha e reabre do disco para provar persistência real em despesas_pos_role/despesa_rateios
    if modo == "supabase_sqlite":
        cliente_novo = SupabaseClient(database_url=None, db_path=db_path)
        try:
            repo_novo = RepositorioSupabase(cliente=cliente_novo)
            sala_recarregada = repo_novo.obter(codigo)
            assert sala_recarregada is not None
            assert len(sala_recarregada.despesas) == 1
            d_rec = sala_recarregada.despesas[0]
            assert d_rec.id == despesa_id
            assert d_rec.valor_total_rs == Decimal("200.00")
            assert d_rec.centavos_do_pagador == Decimal("0.01")
            assert d_rec.quitado is True
            assert len(d_rec.rateios) == 2
            assert all(r.pago_em is not None for r in d_rec.rateios)

            # Confirma também leitura direta via SupabaseClient.obter_despesas_sala
            linhas = cliente_novo.obter_despesas_sala(codigo)
            assert len(linhas) == 1
            assert len(linhas[0]["rateios"]) == 2
            assert bool(linhas[0]["quitado"]) is True
        finally:
            cliente_novo.fechar()


def test_lancar_despesa_com_consumidores_e_pelo_organizador(ambiente_pos_role):
    _, client, _ = ambiente_pos_role
    codigo, token_org, parts = _criar_sala_com_tres_amigos(client)
    rafa, bia, cadu = parts["Rafaela"], parts["Bia"], parts["Cadu"]

    # Organizador lança despesa de R$ 90 em nome da Rafaela usando formato `consumidores` (vinho R$ 60 só Rafa + Bia)
    res = client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": token_org},
        json={
            "pagador_participante_id": rafa["id"],
            "valor_total_rs": "90.00",
            "chave_pix": "+55 61 99999-8888",
            "participantes_presentes": [rafa["id"], bia["id"], cadu["id"]],
            "itens": [{"descricao": "Vinho", "valor": "60.00", "consumidores": [rafa["id"], bia["id"]]}],
        },
    )
    assert res.status_code == 201
    desp = res.json()
    assert desp["tipo_chave_pix"] == "telefone"
    assert desp["papel_na_despesa"] == "organizador"
    por_devedor = {r["devedor_participante_id"]: r["valor_rs"] for r in desp["rateios"]}
    # Geral: 30/3 = 10 cada; vinho: 60/2 = 30 para Rafa e Bia -> Bia deve 40.00, Cadu deve 10.00
    assert por_devedor == {bia["id"]: "40.00", cadu["id"]: "10.00"}


def test_validacoes_e_permissoes_despesas_pos_role(ambiente_pos_role):
    _, client, _ = ambiente_pos_role
    codigo, token_org, parts = _criar_sala_com_tres_amigos(client)
    rafa, bia, cadu = parts["Rafaela"], parts["Bia"], parts["Cadu"]

    # Sem X-Token -> 403
    assert client.get(f"/api/salas/{codigo}/despesas").status_code == 403
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        json={"valor_total_rs": "50.00", "chave_pix": "rafaela@email.com"},
    ).status_code == 403

    # Participante tentando lançar em nome de outro participante -> 403
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": bia["token"]},
        json={
            "pagador_participante_id": rafa["id"],
            "valor_total_rs": "50.00",
            "chave_pix": "rafaela@email.com",
        },
    ).status_code == 403

    # Organizador sem informar pagador_participante_id -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": token_org},
        json={"valor_total_rs": "50.00", "chave_pix": "rafaela@email.com"},
    ).status_code == 422

    # Chave Pix inválida -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "50.00", "chave_pix": "12345678900"},
    ).status_code == 422

    # Valor com 3 casas decimais -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "50.123", "chave_pix": "rafaela@email.com"},
    ).status_code == 422

    # Soma dos itens maior que total -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={
            "valor_total_rs": "50.00",
            "chave_pix": "rafaela@email.com",
            "participantes_presentes": [rafa["id"], bia["id"]],
            "itens": [{"descricao": "Caro", "valor": "60.00", "excluidos": []}],
        },
    ).status_code == 422

    # Item com excluidos e consumidores simultâneos -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={
            "valor_total_rs": "50.00",
            "chave_pix": "rafaela@email.com",
            "participantes_presentes": [rafa["id"], bia["id"]],
            "itens": [{"descricao": "Ambos", "valor": "20.00", "excluidos": [bia["id"]], "consumidores": [rafa["id"]]}],
        },
    ).status_code == 422

    # Participante inexistente na sala -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={
            "valor_total_rs": "50.00",
            "chave_pix": "rafaela@email.com",
            "participantes_presentes": [rafa["id"], "inexistente"],
        },
    ).status_code == 422

    # Despesa inexistente -> 404
    assert client.get(f"/api/salas/{codigo}/despesas/nao-existe", headers={"X-Token": rafa["token"]}).status_code == 404
    assert client.post(
        f"/api/salas/{codigo}/despesas/nao-existe/rateios/{cadu['id']}/pagar",
        headers={"X-Token": rafa["token"]},
    ).status_code == 404

    # Organizador chamando /pix (não é devedor) -> 403; pagador chamando /pix -> 404
    ok = client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "60.00", "chave_pix": "rafaela@email.com"},
    )
    assert ok.status_code == 201
    did = ok.json()["id"]
    assert client.get(f"/api/salas/{codigo}/despesas/{did}/pix", headers={"X-Token": token_org}).status_code == 403
    assert client.get(f"/api/salas/{codigo}/despesas/{did}/pix", headers={"X-Token": rafa["token"]}).status_code == 404


def test_edge_cases_numericos_booleanos_e_divisoes_limite(ambiente_pos_role):
    _, client, _ = ambiente_pos_role
    codigo, _, parts = _criar_sala_com_tres_amigos(client)
    rafa, bia = parts["Rafaela"], parts["Bia"]

    # Valores perigosos/inválidos nunca devem gerar HTTP 500 (sempre 422)
    for valor_invalido in (True, False, "Infinity", "-Infinity", "NaN", "1e100", "100000000.00", "0", "-10.00"):
        res = client.post(
            f"/api/salas/{codigo}/despesas",
            headers={"X-Token": rafa["token"]},
            json={"valor_total_rs": valor_invalido, "chave_pix": "rafaela@email.com"},
        )
        assert res.status_code == 422, f"esperava 422 para valor_total_rs={valor_invalido!r}, veio {res.status_code}"

    # Item com bool, Infinity, <= 0 ou campo extra (extra='forbid') -> 422
    for valor_item in (True, "Infinity", "1e100", "0.00", "-5.00"):
        res = client.post(
            f"/api/salas/{codigo}/despesas",
            headers={"X-Token": rafa["token"]},
            json={
                "valor_total_rs": "50.00",
                "chave_pix": "rafaela@email.com",
                "participantes_presentes": [rafa["id"], bia["id"]],
                "itens": [{"descricao": "Item", "valor": valor_item}],
            },
        )
        assert res.status_code == 422

    # Campo extra proibido -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "50.00", "chave_pix": "rafaela@email.com", "campo_inventado": 1},
    ).status_code == 422

    # Lista vazia ou duplicada em participantes_presentes -> 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "50.00", "chave_pix": "rafaela@email.com", "participantes_presentes": []},
    ).status_code == 422
    assert client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "50.00", "chave_pix": "rafaela@email.com", "participantes_presentes": [rafa["id"], rafa["id"]]},
    ).status_code == 422

    # Divisão com 1 pessoa só (apenas a pagadora) -> sem rateios e quitado=True imediato
    res_sozinha = client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "25.00", "chave_pix": "rafaela@email.com", "participantes_presentes": [rafa["id"]]},
    )
    assert res_sozinha.status_code == 201
    assert res_sozinha.json()["rateios"] == []
    assert res_sozinha.json()["quitado"] is True

    # Centavo indivisível (R$ 0,01 entre 2) -> devedor paga 0,00 (fica fora de devidos), quitado=True imediato
    res_centavo = client.post(
        f"/api/salas/{codigo}/despesas",
        headers={"X-Token": rafa["token"]},
        json={"valor_total_rs": "0.01", "chave_pix": "rafaela@email.com", "participantes_presentes": [rafa["id"], bia["id"]]},
    )
    assert res_centavo.status_code == 201
    assert res_centavo.json()["rateios"] == []
    assert res_centavo.json()["quitado"] is True
