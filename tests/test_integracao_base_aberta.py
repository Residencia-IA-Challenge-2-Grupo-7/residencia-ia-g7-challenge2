"""Testes da integração da base aberta oficial (GDF/IBRAM/SECEC/SETUR/OSM) na busca híbrida (Issue #124)."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path

from src.agentes import comunicacao, pesquisa
from src.orquestracao import ferramentas
from src.orquestracao.llm import ClienteLLM
from src.db.supabase_client import BASE_ABERTA_JSON_PATH, SupabaseClient
from src.interpretador.campos import PerfilInterpretado, Preferencias
from src.interpretador.tempo import JanelaResolvida
from src.salas.integracoes import formatar_fonte_lugar
from src.salas.janelas import JanelaComum
from src.salas.sugestoes import gerar


def _amostra_aberta() -> list[dict]:
    return [
        {
            "id": "gdf_cop_ceilandia_parque",
            "nome": "Centro Olímpico e Paralímpico de Ceilândia",
            "tipo_de_role": "Esporte / Lazer Ativo",
            "macro_categoria": "esporte",
            "subcategoria": "centro_olimpico",
            "regiao_administrativa": "Ceilândia",
            "endereco": "QNP 21 Área Especial, Ceilândia - DF",
            "lat": -15.8224,
            "lng": -48.1162,
            "coord_precisao": "exata",
            "gratuito": True,
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horarios": [{"dia": "sab", "abre": "08:00", "fecha": "17:00"}],
            "horario_funcionamento": "Sábado e domingo: 8h às 17h",
            "vibes": ["Animado / Galera", "Baratinho"],
            "kid_friendly": True,
            "resumo_sensorial": "Centro Olímpico público gratuito em Ceilândia com quadras e pistas.",
            "fonte_tipo": "gdf",
            "fonte_url": "https://www.esporte.df.gov.br/",
            "licenca": "LAI-Dados-Abertos-GDF",
            "atribuicao": "Governo do Distrito Federal (SEL-DF)",
            "metodo": "catalogo_oficial_gdf",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "ibram_parque_taguatinga",
            "nome": "Parque Ecológico Saburo Onoyama",
            "tipo_de_role": "Ao Ar Livre / Parque",
            "macro_categoria": "natureza",
            "subcategoria": "parque",
            "regiao_administrativa": "Taguatinga",
            "endereco": "Taguatinga Sul - DF",
            "lat": -15.845,
            "lng": -48.055,
            "coord_precisao": "exata",
            "gratuito": True,
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horarios": [{"dia": "sab", "abre": "06:00", "fecha": "18:00"}],
            "horario_funcionamento": "Todos os dias: 6h às 18h",
            "vibes": ["Tranquilo / Natureza", "Baratinho"],
            "kid_friendly": True,
            "resumo_sensorial": "Parque ecológico arborizado com trilhas e nascentes em Taguatinga.",
            "fonte_tipo": "ibram",
            "fonte_url": "https://www.ibram.df.gov.br/",
            "licenca": "LAI-Dados-Abertos-GDF",
            "atribuicao": "Instituto Brasília Ambiental (IBRAM-DF)",
            "metodo": "catalogo_oficial_gdf",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "secec_museu_nacional",
            "nome": "Museu Nacional da República",
            "tipo_de_role": "Arte / Cultura",
            "macro_categoria": "arte_cultura",
            "subcategoria": "museu",
            "regiao_administrativa": "Plano Piloto",
            "endereco": "Setor Cultural Sul, Lote 2, Brasília - DF",
            "lat": -15.7975,
            "lng": -47.8786,
            "coord_precisao": "exata",
            "gratuito": True,
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horarios": [{"dia": "sab", "abre": "09:00", "fecha": "18:30"}],
            "horario_funcionamento": "Terça a domingo: 9h às 18h30",
            "vibes": ["Cultural"],
            "kid_friendly": True,
            "resumo_sensorial": "Museu icônico de arquitetura de Niemeyer na Esplanada.",
            "fonte_tipo": "secec",
            "fonte_url": "https://www.cultura.df.gov.br/",
            "licenca": "LAI-Dados-Abertos-GDF",
            "atribuicao": "Secretaria de Cultura e Economia Criativa (SECEC-DF)",
            "metodo": "catalogo_oficial_gdf",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "setur_torre_tv_pago_exemplo",
            "nome": "Mirante Pago Exemplo",
            "tipo_de_role": "Turismo / Patrimônio",
            "macro_categoria": "turismo",
            "subcategoria": "mirante",
            "regiao_administrativa": "Plano Piloto",
            "endereco": "Eixo Monumental, Brasília - DF",
            "lat": -15.79,
            "lng": -47.89,
            "coord_precisao": "exata",
            "gratuito": False,
            "faixa_de_preco": "Moderado ($$)",
            "custo_medio_rs": 40.0,
            "horarios": [{"dia": "sab", "abre": "10:00", "fecha": "18:00"}],
            "horario_funcionamento": "10h às 18h",
            "vibes": ["Turístico"],
            "kid_friendly": True,
            "resumo_sensorial": "Mirante com vista panorâmica.",
            "fonte_tipo": "setur",
            "fonte_url": "https://www.turismo.df.gov.br/",
            "licenca": "LAI-Dados-Abertos-GDF",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "osm_parque_verificado",
            "nome": "Parque Verificado OSM",
            "tipo_de_role": "Ao Ar Livre / Parque",
            "macro_categoria": "natureza",
            "subcategoria": "parque",
            "regiao_administrativa": "Samambaia",
            "endereco": "Samambaia Sul - DF",
            "lat": -15.875,
            "lng": -48.085,
            "coord_precisao": "exata",
            "gratuito": True,
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horarios": [{"dia": "sab", "abre": "06:00", "fecha": "18:00"}],
            "horario_funcionamento": "6h às 18h",
            "vibes": ["Tranquilo / Natureza"],
            "kid_friendly": True,
            "resumo_sensorial": "Área verde verificada para caminhada em Samambaia.",
            "fonte_tipo": "osm",
            "fonte_url": "https://www.openstreetmap.org/way/123456",
            "licenca": "ODbL-1.0",
            "atribuicao": "© OpenStreetMap contributors",
            "metodo": "overpass_osm",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "gdf_inativo_teste",
            "nome": "Quadra Fechada Exemplo",
            "tipo_de_role": "Esporte / Lazer Ativo",
            "macro_categoria": "esporte",
            "subcategoria": "quadra",
            "regiao_administrativa": "Ceilândia",
            "endereco": "Ceilândia - DF",
            "lat": -15.82,
            "lng": -48.11,
            "coord_precisao": "exata",
            "gratuito": True,
            "status": "fechado",
            "fonte_tipo": "gdf",
        },
    ]


def test_caminho_padrao_aponta_para_lugares_oficiais_df():
    assert BASE_ABERTA_JSON_PATH.name == "lugares_oficiais_df.json"
    assert BASE_ABERTA_JSON_PATH.exists()


def test_base_oficial_real_retorna_parques_esporte_cultura_turismo():
    db = SupabaseClient(use_memory_fallback=True)
    try:
        # Banco vazio -> consulta fallback oficial real (data/base_aberta/lugares_oficiais_df.json)
        ceilandia_esporte = db.buscar_lugares_abertos(
            ras=["Ceilândia"],
            macro_categorias=["esporte"],
            gratuito=True,
        )
        assert any(l["id"] == "gdf_cop_ceilandia_parque" for l in ceilandia_esporte)
        taguatinga_parques = db.buscar_lugares_abertos(
            ras=["Taguatinga"],
            macro_categorias=["natureza"],
            gratuito=True,
        )
        assert any(l["id"] == "ibram_parque_saburo_onoyama" for l in taguatinga_parques)
    finally:
        db.fechar()


def test_upsert_idempotente_sqlite_mapeia_colunas_e_fontes_oficiais():
    db = SupabaseClient(use_memory_fallback=True)
    try:
        amostra = _amostra_aberta()
        n1 = db.upsert_lugares_abertos(amostra)
        assert n1 == len(amostra)

        # Segunda carga com atualização de nome deve ser idempotente (sem duplicar IDs)
        amostra_atualizada = [dict(amostra[0], nome="Centro Olímpico Ceilândia Atualizado")]
        n2 = db.upsert_lugares_abertos(amostra_atualizada)
        assert n2 == 1

        conn = db._get_connection()
        total = conn.execute("SELECT COUNT(*) AS c FROM lugares;").fetchone()["c"]
        assert total == len(amostra)

        row = conn.execute("SELECT * FROM lugares WHERE id = ?;", ("gdf_cop_ceilandia_parque",)).fetchone()
        assert row["nome"] == "Centro Olímpico Ceilândia Atualizado"
        assert row["regiao_ra"] == "Ceilândia"
        assert json.loads(row["horarios_json"])[0]["dia"] == "sab"
        assert "Baratinho" in json.loads(row["vibes_json"])
    finally:
        db.fechar()


def test_consulta_estruturada_sqlite_filtra_ra_categoria_gratuito_e_status():
    db = SupabaseClient(use_memory_fallback=True)
    try:
        db.upsert_lugares_abertos(_amostra_aberta())

        esporte_ceilandia = db.buscar_lugares_abertos(
            ras=["Ceilândia"],
            macro_categorias=["esporte"],
            gratuito=True,
        )
        assert [x["id"] for x in esporte_ceilandia] == ["gdf_cop_ceilandia_parque"]

        cultura_plano = db.buscar_lugares_abertos(
            ras=["Plano Piloto"],
            macro_categorias=["arte_cultura"],
            gratuito=True,
        )
        assert [x["id"] for x in cultura_plano] == ["secec_museu_nacional"]

        pagos_turismo = db.buscar_lugares_abertos(
            ras=["Plano Piloto"],
            macro_categorias=["turismo"],
            gratuito=False,
        )
        assert [x["id"] for x in pagos_turismo] == ["setur_torre_tv_pago_exemplo"]
    finally:
        db.fechar()


def test_consulta_estruturada_fallback_json_local(tmp_path: Path):
    arquivo_oficial = tmp_path / "lugares_oficiais_df.json"
    arquivo_oficial.write_text(json.dumps(_amostra_aberta(), ensure_ascii=False), encoding="utf-8")

    db = SupabaseClient(use_memory_fallback=True)
    try:
        # Banco vazio -> cai automaticamente no fallback de lugares_oficiais_df.json
        parques_fora_plano = db.buscar_lugares_abertos(
            ras=["Taguatinga", "Ceilândia", "Samambaia"],
            macro_categorias=["esporte", "natureza"],
            gratuito=True,
            limite=20,
            caminho_fallback=arquivo_oficial,
        )
        ids = {p["id"] for p in parques_fora_plano}
        assert "gdf_cop_ceilandia_parque" in ids
        assert "ibram_parque_taguatinga" in ids
        assert "osm_parque_verificado" in ids
        assert "gdf_inativo_teste" not in ids
    finally:
        db.fechar()


def test_deduplicacao_500m_sinonimos_e_prioridade_oficial_gdf():
    # 1) Grande equipamento a ~350 m + sinônimo conhecido (Museu Nacional == Honestino Guimarães)
    rag = [
        {
            "video_id": "tiktok_honestino",
            "nome": "Museu Honestino Guimarães",
            "tipo_de_role": "Arte / Cultura",
            "regiao_administrativa": "Plano Piloto",
            "lat": -15.8002,  # ~350 m de distância do oficial (-15.7975, -47.8786)
            "lng": -47.8768,
            "coord_precisao": "exata",
            "vibes": ["Instagramável"],
            "fonte_tipo": "tiktok",
            "tiktok_url": "https://tiktok.com/@exemplo/video/museu",
            "resumo_sensorial": "Museu icônico na Esplanada.",
        },
        {
            "video_id": "tiktok_vila_olimpica",
            "nome": "Vila Olímpica de Ceilândia",
            "tipo_de_role": "Esporte / Lazer Ativo",
            "regiao_administrativa": "Ceilândia",
            "lat": -15.8250,  # ~330 m do oficial (-15.8224, -48.1162)
            "lng": -48.1145,
            "coord_precisao": "exata",
            "vibes": ["Esporte"],
            "fonte_tipo": "tiktok",
            "tiktok_url": "https://tiktok.com/@exemplo/video/cop",
            "resumo_sensorial": "Espaço esportivo em Ceilândia.",
        },
        {
            "video_id": "tiktok_bar_asa_sul",
            "nome": "Bar do Zé",
            "tipo_de_role": "Bar / Boteco / Pub",
            "regiao_administrativa": "Plano Piloto (Asa Sul)",
            "lat": -15.81,
            "lng": -47.90,
            "vibes": ["Animado / Galera"],
            "fonte_tipo": "tiktok",
            "resumo_sensorial": "Bar animado na Asa Sul.",
        },
    ]
    abertos = [_amostra_aberta()[0], _amostra_aberta()[2]]  # gdf_cop_ceilandia_parque + secec_museu_nacional
    combinados = ferramentas.combinar_candidatos_rag_e_aberta(rag, abertos)
    ids = {c["id"] for c in combinados}

    # Ambos os pares devem ser mesclados com prioridade para os IDs oficiais GDF/SECEC
    assert "secec_museu_nacional" in ids
    assert "tiktok_honestino" not in ids
    assert "gdf_cop_ceilandia_parque" in ids
    assert "tiktok_vila_olimpica" not in ids
    assert "tiktok_bar_asa_sul" in ids

    museu = next(c for c in combinados if c["id"] == "secec_museu_nacional")
    assert "Instagramável" in museu["vibes"]
    assert "https://tiktok.com/@exemplo/video/museu" in museu["fontes_secundarias"]


def test_pesquisa_hibrida_integra_base_aberta_sem_degradar_rag_e_gera_telemetria():
    rag_mock = [
        {
            "id": "tiktok_cafe_1",
            "nome": "Café da Esquina",
            "tipo_de_role": "Cafeteria / Doceria",
            "macro_categoria": "gastronomia",
            "regiao_administrativa": "Plano Piloto (Asa Norte)",
            "vibes": ["Tranquilo / Natureza"],
            "resumo_sensorial": "Café tranquilo na Asa Norte.",
            "fonte_tipo": "tiktok",
        }
    ]
    grupo = {
        "tamanho": 3,
        "tipos": ["Esporte / Lazer Ativo", "Ao Ar Livre / Parque"],
        "tipos_pedidos": {"Esporte / Lazer Ativo": "2 pedidos"},
        "vibes": ["Baratinho"],
        "evitar": [],
        "restricoes": [],
        "trechos_pedido": ["parque ou esporte gratuito em Taguatinga ou Ceilândia"],
        "janela": None,
    }
    res = pesquisa.pesquisar(
        grupo,
        None,
        rag_mock,
        ClienteLLM(chave=""),
        incluir_base_aberta=True,
        lugares_abertos=_amostra_aberta(),
    )
    ids_retornados = {c["id"] for c in res["candidatos"]}
    assert "gdf_cop_ceilandia_parque" in ids_retornados or "ibram_parque_taguatinga" in ids_retornados
    assert res["distribuicao_fonte_tipo"]
    assert res["distribuicao_macro_categoria"]

    # Fluxo atual do RAG isolado (sem base aberta) continua preservado
    res_rag_puro = pesquisa.pesquisar(
        {"tamanho": 2, "tipos": ["Cafeteria / Doceria"], "tipos_pedidos": {}, "vibes": [], "evitar": [],
         "restricoes": [], "trechos_pedido": ["café tranquilo"], "janela": None},
        None,
        rag_mock,
        ClienteLLM(chave=""),
        incluir_base_aberta=False,
    )
    assert [c["id"] for c in res_rag_puro["candidatos"]] == ["tiktok_cafe_1"]


def test_atribuicao_condicional_odbl_osm_em_sugestoes_e_comunicacao():
    osm_lugar = _amostra_aberta()[4]
    assert "© OpenStreetMap contributors" in formatar_fonte_lugar(osm_lugar)

    # Registro oficial IBRAM não exibe atribuição OSM
    ibram_lugar = _amostra_aberta()[1]
    assert "© OpenStreetMap contributors" not in formatar_fonte_lugar(ibram_lugar)

    # 1) Em src/salas/sugestoes.py
    inicio = datetime(2026, 12, 12, 10, 0)
    fim = inicio + timedelta(hours=6)
    perfis = {
        "p1": PerfilInterpretado(
            ra="Samambaia",
            regiao="Samambaia",
            teto=Decimal("50.00"),
            janelas=[JanelaResolvida(inicio=inicio, fim=fim)],
            preferencias=Preferencias(tipos=["Ao Ar Livre / Parque"], vibes=["Tranquilo / Natureza"]),
        ),
        "p2": PerfilInterpretado(
            ra="Ceilândia",
            regiao="Ceilândia",
            teto=Decimal("50.00"),
            janelas=[JanelaResolvida(inicio=inicio, fim=fim)],
            preferencias=Preferencias(tipos=["Ao Ar Livre / Parque"]),
        ),
    }
    janelas = [JanelaComum(inicio=inicio, fim=fim, presentes=frozenset({"p1", "p2"}), total=2)]
    resultado = gerar(perfis, janelas, [osm_lugar], agora=inicio - timedelta(days=1))
    assert len(resultado.sugestoes) == 1
    assert "© OpenStreetMap contributors" in resultado.sugestoes[0].fonte

    # 2) Em src/agentes/comunicacao.py (fluxo consolidado do grafo + esquema CartaoSugestaoValidado)
    ranking = [{
        "id": osm_lugar["id"],
        "nome": osm_lugar["nome"],
        "ra_do_lugar": osm_lugar["regiao_administrativa"],
        "horario_situacao": "aberto",
        "quantos_podem": "2 de 2 podem",
        "pior_trajeto_min": 20,
        "diferenca_min": 10,
        "nota_justica": 90.0,
    }]
    fatos = comunicacao.montar_fatos(
        [osm_lugar["id"]],
        ranking,
        [{"id": osm_lugar["id"], "motivo": "Parque arborizado na região."}],
        {osm_lugar["id"]: {"tipo": osm_lugar["tipo_de_role"], "vibes": osm_lugar["vibes"],
                           "descricao": osm_lugar["resumo_sensorial"]}},
        teto_aplicado=True,
    )
    escrito = comunicacao.escrever(fatos, {"tipos": ["Ao Ar Livre / Parque"]}, ClienteLLM(chave="", offline=True))
    assert len(escrito["cartoes"]) == 1
    cartao_validado = comunicacao.CartaoSugestaoValidado.model_validate({
        **resultado.sugestoes[0].publico(),
        "titulo": escrito["cartoes"][0]["titulo"],
        "resumo_acesso": escrito["cartoes"][0]["resumo_acesso"],
        "por_que_combina": escrito["cartoes"][0]["por_que_combina"],
        "texto_por": "reserva_por_regras",
    })
    assert cartao_validado.fonte_tipo == "osm"
    assert "© OpenStreetMap contributors" in cartao_validado.fonte


def test_roundtrip_db_preserva_horarios_uso_livre_cop():
    from src.salas.horario_lugar import funcionamento_do_lugar

    cop = dict(
        _amostra_aberta()[0],
        horario_funcionamento="Terça a sexta: 7h às 22h (aulas matriculadas); Sábado e domingo: 8h às 17h (uso livre para lazer)",
        horarios=[
            {"dia": "ter", "abre": "07:00", "fecha": "22:00"},
            {"dia": "qua", "abre": "07:00", "fecha": "22:00"},
            {"dia": "sab", "abre": "08:00", "fecha": "17:00"},
            {"dia": "dom", "abre": "08:00", "fecha": "17:00"},
        ],
    )
    db = SupabaseClient(use_memory_fallback=True)
    try:
        db.upsert_lugares_abertos([cop])
        recuperados = db.buscar_lugares_abertos(ras=["Ceilândia"], macro_categorias=["esporte"])
        assert len(recuperados) == 1
        assert len(recuperados[0].get("horarios_uso_livre") or []) == 2
        func = funcionamento_do_lugar(recuperados[0], 2026)
        assert func.situacao(datetime(2026, 12, 12, 9, 0), datetime(2026, 12, 12, 12, 0))[0] == "aberto"
        assert func.situacao(datetime(2026, 12, 9, 14, 0), datetime(2026, 12, 9, 17, 0))[0] == "fechado"
    finally:
        db.fechar()


def test_gatilho_texto_evita_falsos_positivos_de_endereco_em_brasilia():
    from src.orquestracao.contratos import Consulta

    amostra = _amostra_aberta()
    # "quadra 204" e "pista de dança" não devem acionar a base aberta
    c_bar = Consulta(texto="bar na quadra 204 norte", tipos_role=[], exigir=[], ras=[])
    c_balada = Consulta(texto="balada com pista de dança animada", tipos_role=[], exigir=[], ras=[])
    assert ferramentas.buscar_base_aberta(c_bar, lugares_abertos=amostra) == []
    assert ferramentas.buscar_base_aberta(c_balada, lugares_abertos=amostra) == []

    # "museu gratuito" infere macro_categoria="arte_cultura"
    c_museu = Consulta(texto="museu gratuito em brasilia", tipos_role=[], exigir=[], ras=[])
    achados = ferramentas.buscar_base_aberta(c_museu, lugares_abertos=amostra)
    assert [a["id"] for a in achados] == ["secec_museu_nacional"]


def test_fusao_rag_e_gdf_preserva_maior_pontuacao_semantica():
    rag = [
        {
            "video_id": "tiktok_honestino",
            "nome": "Museu Honestino Guimarães",
            "tipo_de_role": "Arte / Cultura",
            "regiao_administrativa": "Plano Piloto",
            "lat": -15.7990,
            "lng": -47.8780,
            "coord_precisao": "exata",
            "fonte_tipo": "tiktok",
            "_pontuacao": 0.88,
        }
    ]
    abertos = [dict(_amostra_aberta()[2], _pontuacao=0.15)]  # secec_museu_nacional
    dedup = ferramentas.combinar_candidatos_rag_e_aberta(rag, abertos)
    assert len(dedup) == 1
    assert dedup[0]["id"] == "secec_museu_nacional"
    assert dedup[0]["_pontuacao"] == 0.88


def test_telemetria_classifica_macro_categoria_de_registros_tiktok_legados():
    rag_legado = [
        {
            "id": "tiktok_bar_legado",
            "nome": "Boteco Tradicional",
            "tipo_de_role": "Bar / Boteco / Pub",
            "regiao_administrativa": "Plano Piloto (Asa Sul)",
            "vibes": ["Animado / Galera"],
            "resumo_sensorial": "Chopp gelado e petiscos na Asa Sul.",
        }
    ]
    res = pesquisa.pesquisar(
        {"tamanho": 2, "tipos": ["Bar / Boteco / Pub"], "tipos_pedidos": {}, "vibes": [], "evitar": [],
         "restricoes": [], "trechos_pedido": ["boteco chopp"], "janela": None},
        None,
        rag_legado,
        ClienteLLM(chave=""),
        incluir_base_aberta=False,
    )
    assert res["distribuicao_fonte_tipo"] == {"tiktok": 1}
    assert res["distribuicao_macro_categoria"] == {"gastronomia": 1}


def test_comunicacao_resolve_lugar_oficial_sem_lugares_base_explicito():
    from src.orquestracao.grafo import executar_fluxo_multiagente

    dados_sala = {
        "codigo": "SALA-IBRAM",
        "agora": datetime(2026, 12, 10, 10, 0),
        "membros": [
            {"nome": "Ana", "origem": "Taguatinga", "horarios": "sábado de 9h às 16h", "teto": "R$ 40",
             "preferencias": "parque ecologico saburo onoyama em taguatinga"},
            {"nome": "Beto", "origem": "Taguatinga", "horarios": "sábado de 9h às 16h", "teto": "R$ 40",
             "preferencias": "parque ecologico gratuito em taguatinga"},
        ],
    }
    final = executar_fluxo_multiagente(
        dados_sala,
        cliente=ClienteLLM(chave="", offline=True),
        lugares=[],
        incluir_base_aberta=True,
    )
    cartoes = final["resultado_final_cartoes"]
    assert cartoes
    saburo = next((c for c in cartoes if c["lugar_id"] == "ibram_parque_saburo_onoyama"), None)
    assert saburo is not None
    validado = comunicacao.CartaoSugestaoValidado.model_validate(saburo)
    assert validado.nome == "Parque Ecológico Saburo Onoyama"
    assert "Taguatinga" in validado.endereco
    assert "IBRAM" in validado.fonte
    assert validado.fonte_tipo == "ibram"


def test_busca_aberta_nao_quebra_em_producao_sem_database_url(monkeypatch):
    from src.orquestracao.contratos import Consulta

    monkeypatch.setenv("ENVIRONMENT", "producao")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    consulta = Consulta(texto="parque ecologico em taguatinga", tipos_role=["ar_livre_gratuito"], exigir=[], ras=["Taguatinga"])
    achados = ferramentas.buscar_base_aberta(consulta, grupo={"tipos": ["Ao Ar Livre / Parque"], "vibes": []})
    assert any(a["id"] == "ibram_parque_saburo_onoyama" for a in achados)

    res = pesquisa.pesquisar(
        {"tamanho": 2, "tipos": ["Ao Ar Livre / Parque"], "tipos_pedidos": {}, "vibes": ["Baratinho"],
         "evitar": [], "restricoes": [], "trechos_pedido": ["parque taguatinga"], "janela": None},
        None,
        [],
        ClienteLLM(chave="", offline=True),
        incluir_base_aberta=True,
    )
    assert res["documentos"]
    assert any(ft in {"ibram", "gdf", "secec", "setur"} for ft in res["distribuicao_fonte_tipo"])


def test_consulta_explicitamente_comer_beber_nao_mistura_base_aberta():
    from src.orquestracao.contratos import Consulta

    consulta = Consulta(texto="hamburgueria artesanal", tipos_role=["comer_beber"], exigir=[], ras=[])
    grupo_misto = {"tipos": ["Restaurante / Gastronomia", "Ao Ar Livre / Parque"], "vibes": []}
    achados = ferramentas.buscar_base_aberta(consulta, grupo=grupo_misto, lugares_abertos=_amostra_aberta())
    assert achados == []


def test_grafo_no_finalizar_aplica_atribuicao_odbl_e_fonte_tipo_para_osm():
    from src.orquestracao.grafo import executar_fluxo_multiagente

    osm_lugar = _amostra_aberta()[4]  # osm_parque_verificado (Samambaia, 6h-18h)
    dados_sala = {
        "codigo": "SALA-OSM",
        "agora": datetime(2026, 12, 10, 10, 0),
        "membros": [
            {"nome": "Ana", "origem": "Samambaia", "horarios": "sábado de 9h às 16h", "teto": "R$ 50",
             "preferencias": "parque ao ar livre"},
            {"nome": "Beto", "origem": "Taguatinga", "horarios": "sábado de 9h às 16h", "teto": "R$ 50",
             "preferencias": "parque ao ar livre"},
        ],
    }
    final = executar_fluxo_multiagente(
        dados_sala,
        cliente=ClienteLLM(chave="", offline=True),
        lugares=[osm_lugar],
        incluir_base_aberta=False,
    )
    cartoes = final["resultado_final_cartoes"]
    assert len(cartoes) == 1
    assert cartoes[0]["fonte_tipo"] == "osm"
    assert "© OpenStreetMap contributors" in cartoes[0]["fonte"]


def test_gerenciador_salas_ativa_base_aberta_no_fluxo_real():
    from src.salas.gerenciador_salas import GerenciadorSalas
    from src.salas.repositorio import RepositorioMemoria

    ger = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 12, 10, 10, 0),
        cliente_llm=ClienteLLM(chave="", offline=True),
        usar_multiagente=True,
    )
    sala, token_org = ger.criar_sala("Parque no sábado", "Ana", maior_de_idade=True)
    p1, t1 = ger.entrar(
        sala.codigo, "Ana",
        origem="Taguatinga", horarios="sábado de 9h às 16h", teto="R$ 40",
        preferencias="parque ao ar livre barato", maior_de_idade=True,
    )
    p2, t2 = ger.entrar(
        sala.codigo, "Beto",
        origem="Ceilândia", horarios="sábado de 9h às 16h", teto="R$ 40",
        preferencias="parque ao ar livre gratuito", maior_de_idade=True,
    )
    ger.confirmar(sala.codigo, p1.id, t1)
    ger.confirmar(sala.codigo, p2.id, t2)

    painel = ger.gerar_sugestoes(sala.codigo, token_org)
    assert painel["sugestoes"]
    assert any(s.get("fonte_tipo") in {"ibram", "gdf", "secec", "setur"} for s in painel["sugestoes"])


def test_cli_carregar_base_aberta_exige_postgres_quando_flag_ativa(monkeypatch, tmp_path: Path):
    import scripts.carregar_base_aberta as cli_carga

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "teste")
    monkeypatch.setattr(
        cli_carga,
        "SupabaseClient",
        lambda: SupabaseClient(db_path=tmp_path / "isolado.db"),
    )
    codigo = cli_carga.main(["--exigir-postgres"])
    assert codigo == 1


def test_cli_carregar_base_aberta_verifica_e_escreve_step_summary(monkeypatch, tmp_path: Path):
    import scripts.carregar_base_aberta as cli_carga

    arquivo_json = tmp_path / "oficiais.json"
    arquivo_json.write_text(json.dumps(_amostra_aberta()[:3], ensure_ascii=False), encoding="utf-8")
    summary_path = tmp_path / "step_summary.md"

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "teste")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_path))
    monkeypatch.setattr(
        cli_carga,
        "SupabaseClient",
        lambda: SupabaseClient(db_path=tmp_path / "carga.db"),
    )

    codigo = cli_carga.main(["--caminho", str(arquivo_json), "--verificar"])
    assert codigo == 0
    conteudo = summary_path.read_text(encoding="utf-8")
    assert "Sincronização Supabase" in conteudo
    assert "`gdf`" in conteudo
    assert "`ibram`" in conteudo
    assert "`secec`" in conteudo


def test_supabase_client_faz_strip_em_database_url_com_quebra_de_linha():
    cli = SupabaseClient(database_url="postgresql://user:pass@aws-1-us-east-1.pooler.supabase.com:6543/postgres\r\n")
    assert cli.database_url == "postgresql://user:pass@aws-1-us-east-1.pooler.supabase.com:6543/postgres"
