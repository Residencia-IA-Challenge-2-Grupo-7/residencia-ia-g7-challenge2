"""Testes do coletor da Estratégia A (src/rag/coletor_dados_abertos.py), sem rede.

Usa elementos no formato da resposta do Overpass para conferir o mapeamento de tags para a taxonomia, o filtro
anti-ruído colaborativo, a regra de preço (gratuito confirmado, inferido ou quarentena), os equipamentos públicos do
GDF (SEL-DF / SECEC-DF), a RA pelo centroide, a conversão de `opening_hours` e a deduplicação.
"""
from __future__ import annotations

from src.rag import coletor_dados_abertos as col

RAS = col.carregar_ras()
HOJE = "2026-12-03"


def _el(id_, tags, lat=-15.80, lon=-47.90, tipo="node"):
    base = {"type": tipo, "id": id_, "tags": tags}
    if tipo == "node":
        base.update(lat=lat, lon=lon)
    else:
        base["center"] = {"lat": lat, "lon": lon}
    return base


def test_consulta_cobre_todas_as_tags_e_exige_nome():
    q = col.montar_consulta_overpass()
    assert 'area["ISO3166-2"="BR-DF"]->.df;' in q
    for chave, valor in col.MAPA_TAGS:
        assert f'nwr["{chave}"~' in q
        assert valor in q
    assert '["name"](area.df);' in q
    assert "out center tags;" in q


def test_museu_com_fee_no_vira_arte_cultura_gratuito_confirmado():
    reg = col.mapear_elemento(_el(1, {"tourism": "museum", "name": "Museu Nacional", "fee": "no"},
                                  lat=-15.7966, lon=-47.8784), RAS, HOJE)
    assert reg["tipo_de_role"] == "Arte / Cultura"
    assert (reg["macro_categoria"], reg["subcategoria"]) == ("arte_cultura", "museu")
    assert reg["preco_status"] == "gratuito_confirmado" and reg["custo_medio_rs"] == 0.0
    assert reg["regiao_administrativa"] == "Plano Piloto"
    assert reg["fonte_url"] == "https://www.openstreetmap.org/node/1"
    assert "OpenStreetMap" in reg["licenca"]


def test_parque_sem_fee_e_gratuito_inferido_e_marcado():
    reg = col.mapear_elemento(_el(2, {"leisure": "park", "name": "Parque Ecológico de Águas Claras"},
                                  lat=-15.840, lon=-48.025, tipo="way"), RAS, HOJE)
    assert reg["preco_status"] == "gratuito_inferido" and reg["gratuito"] is True
    assert reg["regiao_administrativa"] == "Águas Claras"
    assert reg["id"] == "osm_way_2"


def test_prioridade_de_tags_museu_vence_attraction():
    tags = {"tourism": "museum", "historic": "monument", "name": "Memorial JK"}
    assert col.classificar_tags(tags)[2] == "museu"


def test_descarta_privado_sem_nome_fora_do_df_e_ruido_de_mapeamento():
    assert col.mapear_elemento(_el(3, {"leisure": "sports_centre", "name": "Clube X", "access": "private"}), RAS) is None
    assert col.mapear_elemento(_el(4, {"leisure": "park"}), RAS) is None
    assert col.mapear_elemento(_el(5, {"leisure": "park", "name": "Parque em Goiânia"}, lat=-16.68, lon=-49.25), RAS) is None
    assert col.mapear_elemento(_el(6, {"shop": "bakery", "name": "Padaria"}), RAS) is None
    # Ruídos reais achados no OSM do DF: papelaria como library e CRAS/banca de jornal como park
    assert col.mapear_elemento(_el(7, {"amenity": "library", "name": "Bella Arte Papelaria"}), RAS) is None
    assert col.mapear_elemento(_el(8, {"leisure": "park", "name": "CRAS Samambaia"}), RAS) is None
    assert col.mapear_elemento(_el(9, {"leisure": "park", "name": "Banca de Jornal 108 Sul"}), RAS) is None


def test_esporte_e_cultura_publicos_aprovados_e_academias_privadas_em_quarentena():
    elementos = [
        _el(30, {"leisure": "stadium", "name": "Centro Olímpico do Gama", "fee": "no"}, lat=-16.017, lon=-48.064),
        _el(31, {"amenity": "arts_centre", "name": "Casa do Cantador", "fee": "no"}, lat=-15.818, lon=-48.105),
        _el(32, {"leisure": "sports_centre", "name": "Academia Spartacus Fitness"}, lat=-15.819, lon=-48.106),
        _el(33, {"tourism": "museum", "name": "Memorial JK"}, lat=-15.784, lon=-47.913),
        _el(34, {"leisure": "park", "name": "Parque sem Fee"}, lat=-15.840, lon=-48.025),
    ]
    aprovados, quarentena = col.processar_elementos(elementos, RAS, HOJE)
    assert {a["nome"] for a in aprovados} == {"Centro Olímpico do Gama", "Casa do Cantador"}
    por_nome = {a["nome"]: a for a in aprovados}
    assert por_nome["Centro Olímpico do Gama"]["subcategoria"] == "centro_olimpico"
    assert {q["nome"] for q in quarentena} == {"Academia Spartacus Fitness", "Memorial JK", "Parque sem Fee"}


def test_semente_oficial_gdf_valida_e_deduplica_com_osm():
    gdf = col.carregar_equipamentos_gdf(HOJE)
    assert len(gdf) >= 14
    assert all(item["fonte_tipo"] == "gdf" and item["gratuito"] is True for item in gdf)
    # Mesmo Centro Olímpico vindo do OSM deve fundir com o registro oficial do GDF
    osm_dup = _el(99, {"leisure": "stadium", "name": "Centro Olímpico e Paralímpico do Gama"}, lat=-16.0176, lon=-48.0644)
    aprovados, _ = col.processar_elementos([osm_dup], RAS, HOJE, incluir_equipamentos_gdf=True)
    assert len(aprovados) == len(gdf)


def test_opening_hours_simples_e_complexo():
    h = col.converter_opening_hours("Tu-Su 09:00-18:00")
    assert [x["dia"] for x in h] == ["ter", "qua", "qui", "sex", "sab", "dom"]
    assert h[0] == {"dia": "ter", "abre": "09:00", "fecha": "18:00"}
    assert len(col.converter_opening_hours("24/7")) == 7
    assert col.converter_opening_hours("Mo-Fr 08:00-12:00; Sa 08:00-24:00")[-1]["fecha"] == "23:59"
    assert col.converter_opening_hours("Mo-Fr 08:00-18:00; PH off") == []


def test_pipeline_separa_aprovados_quarentena_e_deduplica():
    elementos = [
        _el(10, {"tourism": "viewpoint", "name": "Mirante da Torre de TV", "fee": "no"}, lat=-15.7905, lon=-47.8929),
        _el(11, {"tourism": "viewpoint", "name": "Mirante da Torre de TV", "fee": "no"}, lat=-15.7906, lon=-47.8930),
        _el(12, {"amenity": "theatre", "name": "Teatro Nacional"}, lat=-15.7922, lon=-47.8800),
        _el(13, {"leisure": "fitness_station", "name": "PEC Ceilândia", "fee": "no"}, lat=-15.817, lon=-48.107),
    ]
    aprovados, quarentena = col.processar_elementos(elementos, RAS, HOJE)
    nomes = sorted(a["nome"] for a in aprovados)
    assert nomes == ["Mirante da Torre de TV", "PEC Ceilândia"]
    assert [q["nome"] for q in quarentena] == ["Teatro Nacional"]
    assert "Preço" in quarentena[0]["motivo"]
    resumo = col.resumir(aprovados, quarentena)
    assert resumo["por_macro"] == {"turismo": 1, "esporte": 1}


def test_executar_sem_salvar_nao_toca_a_base_oficial(tmp_path, monkeypatch):
    monkeypatch.setattr(col, "DIR_SAIDA", tmp_path)
    r = col.executar([_el(20, {"leisure": "park", "name": "Parque da Cidade", "fee": "no"}, lat=-15.80, lon=-47.905)], salvar=False)
    assert r["aprovados"] == 1 and r["elementos_brutos"] == 1
    assert not list(tmp_path.iterdir())


def test_travas_defensivas_bloqueiam_grafica_condominio_nome_generico_e_usam_coletado_em():
    assert col.mapear_elemento(_el(50, {"amenity": "library", "name": "Gráfica Express DF"}), RAS) is None
    assert col.mapear_elemento(_el(51, {"leisure": "park", "name": "Condomínio Solar de Brasília"}), RAS) is None
    assert col.mapear_elemento(_el(52, {"leisure": "park", "name": "Parque"}), RAS) is None

    reg = col.mapear_elemento(_el(53, {"leisure": "park", "name": "Parque Ecológico", "fee": "no"}), RAS, HOJE)
    assert reg["coletado_em"] == HOJE
    assert "verificado_em" not in reg


def test_semente_gdf_corrigida_e_consistencia_horarios():
    from datetime import datetime
    from eval.gate_base_oficial import avaliar_gate_amostral, horario_consistente
    from src.salas.horario_lugar import funcionamento_do_lugar

    gdf = col.carregar_equipamentos_gdf(HOJE)
    assert len(gdf) == 15
    cop_ceilandia = next(x for x in gdf if x["id"] == "gdf_cop_ceilandia_parque")
    assert "QNP 21" in cop_ceilandia["endereco"]

    for item in gdf:
        assert horario_consistente(item), f"Horário inconsistente em {item['id']}"
        if item["subcategoria"] == "centro_olimpico":
            assert "uso livre para lazer" in item["horario_funcionamento"]
            assert len(item["horarios_uso_livre"]) == 2

    # COP deve estar aberto no sábado (uso livre) e fechado na quarta (aulas matriculadas)
    func_cop = funcionamento_do_lugar(cop_ceilandia, 2026)
    sit_sab, _ = func_cop.situacao(datetime(2026, 12, 12, 9, 0), datetime(2026, 12, 12, 12, 0))
    sit_qua, _ = func_cop.situacao(datetime(2026, 12, 9, 14, 0), datetime(2026, 12, 9, 17, 0))
    assert sit_sab == "aberto"
    assert sit_qua == "fechado"

    gate = avaliar_gate_amostral()
    assert 60 <= gate["total_base"] <= 100
    assert gate["ids_unicos"] is True
    assert gate["aprovado"] is True
    assert gate["pct_util"] >= 90.0
    assert gate["pct_falso_gratuito"] <= 3.0
    assert gate["erros_gdf"] == 0
