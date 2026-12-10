"""Testes automatizados da Estratégia E (infraestrutura de expansão da base de rolês do DF).

Valida a unificação da taxonomia em dois níveis nos 4 pontos do código, a aprovação de rolês gratuitos na Trava 2,
a remoção de rating inventado (RNF-03), a validação estrita via Pydantic, a deduplicação geoespacial/semântica,
a leitura de horários estruturados e expiração de eventos, e as novas tabelas `lugares` e `eventos` em `schema.sql`.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.agentes import pesquisa
from src.orquestracao import ferramentas
from src.db.supabase_client import SupabaseClient
from src.interpretador.campos import TIPOS, interpretar_campos, interpretar_preferencias
from src.rag.banco_vetorial import montar_texto_para_vetorizacao
from src.rag.coletor_tiktok_2fa import executar_fator_2_places
from src.rag.taxonomia import (
    PARA_TIPO_ROLE,
    TIPOS_DA_BASE,
    TIPOS_DE_ROLE_PERMITIDOS,
    EventoValidado,
    ExtracaoFator1,
    LugarValidado,
    classificar_taxonomia,
    deduplicar_lugares,
)
from src.salas import sugestoes
from src.salas.horario_lugar import funcionamento_do_lugar
from src.salas.janelas import cruzar


def test_taxonomia_unificada_entre_coletor_agentes_interpretador_e_salas():
    """Garante que os 8 tipos canônicos estão sincronizados em todos os módulos sem quebrar contratos existentes."""
    esperados = set(TIPOS_DE_ROLE_PERMITIDOS)
    assert len(esperados) == 8
    assert {"Esporte / Lazer Ativo", "Arte / Cultura", "Turismo / Patrimônio"} <= esperados
    assert set(PARA_TIPO_ROLE) == esperados
    assert set().union(*TIPOS_DA_BASE.values()) == esperados
    assert ferramentas.TIPOS_DA_BASE is TIPOS_DA_BASE
    assert pesquisa.PARA_TIPO_ROLE is PARA_TIPO_ROLE
    assert pesquisa.CATEGORIAS == {"comer_beber", "ar_livre_gratuito", "local_evento"}
    assert set(TIPOS) == esperados
    assert set(sugestoes.HORA_PREFERIDA) == esperados

    # `buscar_lugares_rag` aceita os novos tipos diretamente
    lugar_esporte = {
        "id": "gdf_cop_ceilandia",
        "nome": "Centro Olímpico de Ceilândia",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "regiao_administrativa": "Ceilândia",
        "vibes": ["Animado / Galera", "Baratinho"],
        "resumo_sensorial": "Quadras poliesportivas, pista de corrida e piscina pública gratuita.",
    }
    achados = pesquisa.buscar_lugares_rag("quadra corrida esporte", ["Esporte / Lazer Ativo"], lugares=[lugar_esporte], k=1)
    assert len(achados) == 1 and achados[0]["id"] == "gdf_cop_ceilandia"


def test_classificacao_dois_niveis_esporte_cultura_turismo_gastronomia():
    assert classificar_taxonomia("Arte / Cultura", "SESI Lab", "Museu interativo de arte e ciência") == (
        "arte_cultura",
        "museu",
    )
    assert classificar_taxonomia("Esporte / Lazer Ativo", "Centro Olímpico do Gama", "Quadras e natação") == (
        "esporte",
        "centro_olimpico",
    )
    assert classificar_taxonomia("Turismo / Patrimônio", "Torre de TV de Brasília", "Mirante panorâmico") == (
        "turismo",
        "mirante",
    )
    assert classificar_taxonomia("Restaurante / Gastronomia", "Cantina da Massa", "Massas artesanais") == (
        "gastronomia",
        "restaurante",
    )


def test_interpretador_detecta_preferencias_esporte_cultura_e_turismo():
    p_esp = interpretar_preferencias("Quero jogar vôlei numa quadra ou correr, vou de bike")
    assert "Esporte / Lazer Ativo" in p_esp.tipos
    assert "bike" in p_esp.transporte

    p_cult = interpretar_preferencias("Visitar uma galeria ou centro cultural tipo CCBB")
    assert "Arte / Cultura" in p_cult.tipos

    p_tur = interpretar_preferencias("Passeio pelos pontos turísticos, catedral e mirante da Torre de TV")
    assert "Turismo / Patrimônio" in p_tur.tipos


def test_pydantic_extracao_fator1_valida_enumeracoes_e_gratuidade():
    ext = ExtracaoFator1.model_validate(
        {
            "eh_role_valido": True,
            "nome": "CCBB Brasília",
            "tipo_de_role": "Arte / Cultura",
            "vibes": ["Cultural / Alternativo", "Baratinho"],
            "regiao_administrativa_estimada": "Plano Piloto",
            "bairro_ou_endereco_citado": "SCES Trecho 2",
            "preco_citado_no_video_rs": 0,
            "resumo_sensorial": "Centro cultural com exposições, cinema e jardins abertos.",
        }
    )
    assert ext.gratuito_confirmado is True
    assert ext.macro_categoria == "arte_cultura"
    assert ext.subcategoria == "centro_cultural"

    with pytest.raises(ValidationError):
        ExtracaoFator1.model_validate({"eh_role_valido": True, "tipo_de_role": "Categoria Inventada"})

    with pytest.raises(ValidationError):
        ExtracaoFator1.model_validate({"eh_role_valido": True, "vibes": ["Vibe Inexistente"]})


def test_fator2_aprova_gratuito_confirmado_e_nao_inventa_rating():
    fator1 = {
        "nome": "Parque Ecológico de Águas Claras",
        "tipo_de_role": "Ao Ar Livre / Parque",
        "bairro_ou_endereco_citado": "Av. Castanheiras, Águas Claras",
        "regiao_administrativa_estimada": "Águas Claras",
        "gratuito_confirmado": True,
        "preco_citado_no_video_rs": 0.0,
        "faixa_preco_estimada_tiktok": "Gratuito",
    }
    res = executar_fator_2_places(fator1, env={})
    assert res["trava_1_localizacao_ok"] is True
    assert res["trava_2_preco_ok"] is True
    assert res["aprovado_2fa"] is True
    assert res["gratuito"] is True
    assert res["faixa_de_preco"] == "Gratuito"
    assert res["custo_medio_rs"] == 0.0
    assert res["rating_places"] is None  # RNF-03: nunca inventar nota 4.7 sem retorno da API
    assert res["coord_precisao"] in {"geocodificada", "ra"}


def test_deduplicacao_preserva_coordenada_exata_e_une_vibes():
    centroide = {
        "id": "tiktok_1",
        "nome": "SESI Lab Brasília",
        "regiao_administrativa": "Plano Piloto",
        "lat": -15.7942,
        "lng": -47.8825,
        "coord_precisao": "ra",
        "vibes": ["Cultural / Alternativo"],
        "horario_funcionamento": "Consultar no local",
        "fonte_url": "https://www.tiktok.com/@curador/video/1",
    }
    exato = {
        "id": "gdf_sesilab",
        "nome": "Sesi Lab",
        "regiao_administrativa": "Plano Piloto",
        "lat": -15.7981,
        "lng": -47.8849,
        "coord_precisao": "exata",
        "vibes": ["Kid Friendly"],
        "horario_funcionamento": "Terça a domingo: 9h às 18h",
        "fonte_url": "https://sesilab.com.br",
    }
    dedup = deduplicar_lugares([centroide, exato])
    assert len(dedup) == 1
    unico = dedup[0]
    assert unico["coord_precisao"] == "exata"
    assert unico["lat"] == -15.7981
    assert set(unico["vibes"]) == {"Cultural / Alternativo", "Kid Friendly"}
    assert "https://www.tiktok.com/@curador/video/1" in unico["fontes_secundarias"]


def test_funcionamento_estruturado_e_expiracao_de_eventos():
    museu = {
        "id": "gdf_mab",
        "nome": "Museu de Arte de Brasília",
        "horarios": [
            {"dia": "qua", "abre": "10:00", "fecha": "19:00"},
            {"dia": "sab", "abre": "10:00", "fecha": "19:00"},
            {"dia": "dom", "abre": "10:00", "fecha": "19:00"},
        ],
    }
    f_museu = funcionamento_do_lugar(museu, 2026)
    # Sábado 14/11/2026 das 14h às 18h -> aberto
    sit_sab, trecho = f_museu.situacao(datetime(2026, 11, 14, 14, 0), datetime(2026, 11, 14, 18, 0))
    assert sit_sab == "aberto" and trecho == (datetime(2026, 11, 14, 14, 0), datetime(2026, 11, 14, 18, 0))
    # Segunda 16/11/2026 -> fechado
    sit_seg, _ = f_museu.situacao(datetime(2026, 11, 16, 14, 0), datetime(2026, 11, 16, 18, 0))
    assert sit_seg == "fechado"

    evento_vencido = {
        "id": "evt_festival_inverno",
        "nome": "Festival de Inverno",
        "data_inicio": "2026-07-10",
        "expira_em": "2026-07-12",
        "horarios": [{"dia": "sab", "abre": "14:00", "fecha": "22:00"}],
    }
    sit_venc, _ = funcionamento_do_lugar(evento_vencido, 2026).situacao(
        datetime(2026, 11, 14, 15, 0), datetime(2026, 11, 14, 20, 0)
    )
    assert sit_venc == "encerrado"


def test_vetorizacao_e_sugestao_com_lugar_gratuito_de_fonte_aberta():
    lugar_aberto = LugarValidado(
        id="gdf_parque_olhos_dagua",
        nome="Parque Olhos D'Água",
        tipo_de_role="Esporte / Lazer Ativo",
        macro_categoria="esporte",
        subcategoria="corrida",
        regiao_administrativa="Plano Piloto",
        endereco="SQN 413/414, Asa Norte, Brasília - DF",
        lat=-15.7445,
        lng=-47.8856,
        coord_precisao="exata",
        gratuito=True,
        faixa_de_preco="Gratuito",
        custo_medio_rs=0.0,
        horarios=[{"dia": "sab", "abre": "06:00", "fecha": "20:00"}],
        horario_funcionamento="Todos os dias: 6h às 20h",
        vibes=["Calmo / Bom para Conversar", "Baratinho"],
        resumo_sensorial="Parque ecológico com pista de cooper de 2 km e trilha arborizada.",
        fonte_tipo="gdf",
        fonte_url="https://www.ibram.df.gov.br/",
        licenca="dados_abertos_gdf",
        metodo="ingestao_dados_abertos",
        verificado_em="2026-12-01",
    ).model_dump(mode="json")

    texto_doc = montar_texto_para_vetorizacao(lugar_aberto)
    assert "esporte/corrida" in texto_doc
    assert "Gratuito (R$ 0.0)" in texto_doc
    assert "Relato do TikTok" not in texto_doc

    agora = datetime(2026, 11, 10, 12, 0)
    p1 = interpretar_campos("Asa Norte", "sábado das 8h às 12h", "20", "Quero correr, esporte grátis", agora=agora)
    p2 = interpretar_campos("Águas Claras", "sábado das 8h às 12h", "25", "Corrida ou caminhada, metrô", agora=agora)
    janelas = cruzar({"a": p1.janelas, "b": p2.janelas}, agora)
    res = sugestoes.gerar({"a": p1, "b": p2}, janelas, [lugar_aberto], agora=agora)
    assert len(res.sugestoes) == 1
    cartao = res.sugestoes[0]
    assert cartao.consumo_rs == Decimal("0.00")
    assert cartao.fonte == "Fonte gdf verificada em 2026-12-01"


def test_schema_sql_possui_tabelas_lugares_e_eventos_operacionais(tmp_path):
    raiz = Path(__file__).resolve().parents[1]
    schema_txt = (raiz / "src" / "db" / "schema.sql").read_text(encoding="utf-8").lower()
    assert "create table if not exists lugares" in schema_txt
    assert "create table if not exists eventos" in schema_txt
    assert "alter table lugares enable row level security" in schema_txt
    assert "alter table eventos enable row level security" in schema_txt

    evento_val = EventoValidado(
        id="evt_ccbb_jazz_2026",
        lugar_id="gdf_ccbb_bsb",
        titulo="Festival CCBB de Jazz",
        macro_categoria="arte_cultura",
        subcategoria="show",
        regiao_administrativa="Plano Piloto",
        endereco="SCES Trecho 2",
        inicio=datetime(2026, 12, 12, 19, 0),
        fim=datetime(2026, 12, 12, 22, 0),
        gratuito=True,
        fonte_tipo="agenda_oficial",
        fonte_url="https://ccbb.com.br/brasilia/",
    )
    assert evento_val.expira_em == datetime(2026, 12, 12, 22, 0)

    cliente = SupabaseClient(use_memory_fallback=False, db_path=tmp_path / "estrategia_e.db")
    try:
        cliente.garantir_schema()
        conn = cliente._get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO lugares (id, nome, tipo_de_role, macro_categoria, subcategoria, regiao_ra, endereco,
                                 lat, lng, coord_precisao, gratuito, faixa_de_preco, custo_medio_rs,
                                 fonte_tipo, fonte_url, licenca)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                "gdf_ccbb_bsb",
                "CCBB Brasília",
                "Arte / Cultura",
                "arte_cultura",
                "centro_cultural",
                "Plano Piloto",
                "SCES Trecho 2",
                -15.8194,
                -47.8347,
                "exata",
                1,
                "Gratuito",
                0.0,
                "gdf",
                "https://ccbb.com.br/brasilia/",
                "dados_abertos",
            ),
        )
        cur.execute(
            """
            INSERT INTO eventos (id, lugar_id, titulo, macro_categoria, subcategoria, regiao_ra, endereco,
                                 inicio, fim, expira_em, gratuito, fonte_tipo, fonte_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                evento_val.id,
                evento_val.lugar_id,
                evento_val.titulo,
                evento_val.macro_categoria,
                evento_val.subcategoria,
                evento_val.regiao_administrativa,
                evento_val.endereco,
                evento_val.inicio.isoformat(),
                evento_val.fim.isoformat(),
                evento_val.expira_em.isoformat(),
                1,
                evento_val.fonte_tipo,
                evento_val.fonte_url,
            ),
        )
        conn.commit()

        cur.execute("SELECT nome, macro_categoria, gratuito FROM lugares WHERE id = 'gdf_ccbb_bsb';")
        row_lugar = dict(cur.fetchone())
        assert row_lugar["nome"] == "CCBB Brasília"
        assert row_lugar["macro_categoria"] == "arte_cultura"

        cur.execute("SELECT titulo, lugar_id FROM eventos WHERE id = 'evt_ccbb_jazz_2026';")
        row_evt = dict(cur.fetchone())
        assert row_evt["lugar_id"] == "gdf_ccbb_bsb"
    finally:
        cliente.fechar()


def test_vetorizacao_tolera_custo_medio_malformado():
    for custo_bruto in ("", "N/A", None):
        doc = montar_texto_para_vetorizacao(
            {
                "nome": "Local Legado",
                "tipo_de_role": "Bar / Boteco / Pub",
                "regiao_administrativa": "Plano Piloto",
                "endereco": "CLS 102",
                "custo_medio_rs": custo_bruto,
            }
        )
        assert "Local: Local Legado" in doc
        assert "R$ s/d" in doc

    doc_virgula = montar_texto_para_vetorizacao(
        {
            "nome": "Parque Gratuito Legado",
            "tipo_de_role": "Ao Ar Livre / Parque",
            "regiao_administrativa": "Plano Piloto",
            "endereco": "Eixão",
            "custo_medio_rs": "0,00",
        }
    )
    assert "Gratuito (R$ 0.0)" in doc_virgula

