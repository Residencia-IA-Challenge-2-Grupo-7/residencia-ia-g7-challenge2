"""Coletor da Estratégia A: lugares de esporte, arte/cultura, turismo e natureza no DF via dados abertos (OSM + GDF).

Fontes combinadas e deduplicadas:
1. **OpenStreetMap via Overpass API** (polígono oficial `ISO3166-2 = BR-DF`, licença ODbL 1.0 — exige atribuição
   "© OpenStreetMap contributors" e compartilhamento pela mesma licença de bases derivadas).
2. **Equipamentos Públicos Oficiais do GDF (SEL-DF e SECEC-DF):** Centros Olímpicos e Paralímpicos (COPs) nas RAs e
   equipamentos culturais distritais gratuitos com coordenadas verificadas e links institucionais (`fonte_tipo = "gdf"`).

Fluxo (100% em código determinístico, sem LLM — RNF-04):
1. `consultar_overpass`: consulta agrupada por chave no polígono `BR-DF`, com rotação entre espelhos públicos oficiais;
2. `_eh_ruido_osm`: descarta erros comuns de mapeamento colaborativo (papelarias marcadas como biblioteca, CRAS/bancas
   de jornal/bacias de contenção marcadas como parque, comércio/escritórios);
3. `_classificar_preco`: distingue `gratuito_confirmado` (`fee=no` ou equipamento público oficial GDF),
   `gratuito_inferido` (parques, mirantes, monumentos, bibliotecas públicas, quadras públicas, centros olímpicos,
   museus e centros culturais públicos sem cobrança registrada) e `quarentena` (locais privados ou com cobrança possível);
4. RA pelo centroide mais próximo de `data/regioes_df_gps.json` (`ra_metodo = "centroide_mais_proximo"` no OSM, ou RA
   oficial nos equipamentos do GDF);
5. `converter_opening_hours` para `horarios[]` estruturado + validação Pydantic (`LugarValidado`) + `deduplicar_lugares`.

Saída intermediária da coleta manual em `data/base_aberta/` (não versionada e
não é a base de runtime; isolada de `data/banco_aprovado_2fa.json` para preservar
o golden dataset da semana 3 — a base aberta versionada é `lugares_oficiais_df.json`):
- `coleta_osm_aprovados.json`: lugares aprovados (OSM + equipamentos públicos GDF deduplicados)
- `quarentena_osm.json`: candidatos retidos por falta de confirmação de preço/gratuidade

Uso: `python -m src.rag.coletor_dados_abertos`
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import requests
from pydantic import ValidationError

from src.rag.taxonomia import LugarValidado, deduplicar_lugares

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_RAS = RAIZ / "data" / "regioes_df_gps.json"
DIR_SAIDA = RAIZ / "data" / "base_aberta"
ARQUIVO_APROVADOS = DIR_SAIDA / "coleta_osm_aprovados.json"
ARQUIVO_QUARENTENA = DIR_SAIDA / "quarentena_osm.json"

OVERPASS_URLS = (
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_URL = OVERPASS_URLS[0]
USER_AGENT = "OrquestradorRolesDF/0.1 (Residencia IA UnB-Eldorado, Grupo 7; uso academico)"
LICENCA_OSM = "ODbL-1.0 (© OpenStreetMap contributors)"
ATRIBUICAO_OSM = "© OpenStreetMap contributors"

BBOX_DF = {"lat_min": -16.06, "lat_max": -15.49, "lng_min": -48.29, "lng_max": -47.30}

# (chave OSM, valor OSM) -> (tipo_de_role, macro_categoria, subcategoria, gratuito_por_padrao)
MAPA_TAGS: dict[tuple[str, str], tuple[str, str, str, bool]] = {
    # Esporte
    ("leisure", "sports_centre"): ("Esporte / Lazer Ativo", "esporte", "esporte_geral", False),
    ("leisure", "stadium"): ("Esporte / Lazer Ativo", "esporte", "estadio", False),
    ("leisure", "fitness_station"): ("Esporte / Lazer Ativo", "esporte", "academia_ar_livre", True),
    ("leisure", "track"): ("Esporte / Lazer Ativo", "esporte", "corrida", True),
    ("leisure", "pitch"): ("Esporte / Lazer Ativo", "esporte", "quadra", False),
    ("leisure", "swimming_pool"): ("Esporte / Lazer Ativo", "esporte", "piscina", False),
    ("sport", "climbing"): ("Esporte / Lazer Ativo", "esporte", "escalada", False),
    # Arte e cultura
    ("tourism", "museum"): ("Arte / Cultura", "arte_cultura", "museu", False),
    ("tourism", "gallery"): ("Arte / Cultura", "arte_cultura", "galeria", False),
    ("amenity", "theatre"): ("Arte / Cultura", "arte_cultura", "teatro", False),
    ("amenity", "arts_centre"): ("Arte / Cultura", "arte_cultura", "centro_cultural", False),
    ("amenity", "cinema"): ("Arte / Cultura", "arte_cultura", "cinema", False),
    ("amenity", "library"): ("Arte / Cultura", "arte_cultura", "biblioteca", True),
    # Turismo e patrimônio
    ("tourism", "attraction"): ("Turismo / Patrimônio", "turismo", "ponto_turistico", False),
    ("tourism", "viewpoint"): ("Turismo / Patrimônio", "turismo", "mirante", True),
    ("historic", "monument"): ("Turismo / Patrimônio", "turismo", "monumento", True),
    ("historic", "memorial"): ("Turismo / Patrimônio", "turismo", "monumento", True),
    # Natureza
    ("leisure", "park"): ("Ao Ar Livre / Parque", "natureza", "parque", True),
    ("leisure", "nature_reserve"): ("Ao Ar Livre / Parque", "natureza", "parque", True),
    ("leisure", "garden"): ("Ao Ar Livre / Parque", "natureza", "jardim_botanico", False),
    ("natural", "waterfall"): ("Ao Ar Livre / Parque", "natureza", "cachoeira", False),
}

PRIORIDADE_CHAVES = ("tourism", "amenity", "historic", "leisure", "sport", "natural")
PRIORIDADE_TOURISM = ("museum", "gallery", "viewpoint", "attraction")

VIBES_POR_MACRO = {
    "esporte": ["Animado / Galera"],
    "arte_cultura": ["Cultural / Alternativo"],
    "turismo": ["Cultural / Alternativo"],
    "natureza": ["Calmo / Bom para Conversar"],
}

RESUMO_POR_SUB = {
    "esporte_geral": "Equipamento esportivo",
    "centro_olimpico": "Centro Olímpico e Paralímpico público com quadras, pistas e práticas esportivas",
    "estadio": "Estádio ou ginásio esportivo",
    "academia_ar_livre": "Academia pública ao ar livre e ponto de encontro comunitário",
    "corrida": "Pista pública de corrida, atletismo ou caminhada",
    "quadra": "Quadra esportiva pública aberta à comunidade",
    "piscina": "Complexo aquático",
    "escalada": "Espaço de escalada",
    "museu": "Museu aberto à visitação",
    "galeria": "Galeria de artes visuais",
    "teatro": "Teatro e espaço cênico",
    "centro_cultural": "Centro cultural com programação artística e exposições",
    "cinema": "Sala de cinema",
    "biblioteca": "Biblioteca pública com acervo e espaço de leitura",
    "ponto_turistico": "Ponto turístico e marco arquitetônico/cultural",
    "mirante": "Mirante com vista panorâmica",
    "monumento": "Monumento histórico ou memorial público",
    "patrimonio": "Patrimônio histórico, cívico e praça pública",
    "passeio": "Passeio turístico e cultural ao ar livre",
    "parque": "Parque ecológico ou urbano para lazer ao ar livre",
    "orla_lago": "Orla e parque de convivência às margens do Lago Paranoá",
    "jardim_botanico": "Jardim contemplativo",
    "cachoeira": "Cachoeira e atrativo natural",
}

# Erros frequentes de categorização colaborativa no OSM que não são locais de rolê
_RE_RUIDO_NOME = re.compile(
    r"\b("
    r"papelaria|grafica|copiadora|impressao|livraria comercial|banca de jornal|banca de revista|loterica|"
    r"cras|creas|caps|ubs|posto de saude|hospital|clinica|upa|"
    r"captacao de agua|aguas pluviais|aguas fluviais|bacia de contencao|estacao de tratamento|subestacao|"
    r"cemiterio|estacionamento|garagem|condominio|residencial|loteamento|economia solidaria|"
    r"escola classe|centro de ensino|cef\s*\d|ced\s*\d|cem\s*\d|ec\s*\d|jardim de infancia"
    r")\b"
)

_NOMES_GENERICOS_SEM_ENDERECO = frozenset({
    "parque", "praca", "quadra", "quadra poliesportiva", "campo", "campo de futebol",
    "biblioteca", "jardim", "museu", "teatro", "pista", "area de lazer",
})

# Indicadores de estabelecimento esportivo/lazer privado pago quando `fee` está ausente
_RE_PRIVADO_OU_PAGO = re.compile(
    r"\b("
    r"academia\s+(?!da\s+terceira|da\s+praca|ao\s+ar\s+livre|comunitaria|popular|de\s+rua)|"
    r"crossfit|fitness|fit\b|smart\s*fit|bluefit|bodytech|"
    r"clube\b|club\b|country\s+club|iate\s+clube|aabb|associa|"
    r"soccer|arena\s+beach|beach\s+tennis\s+club|escolinha|"
    r"memorial\s+jk|jardim\s+botanico\s+de\s+brasilia|parque\s+nacional\s+de\s+brasilia|"
    r"chapada\s+imperial|poco\s+azul|tororo"
    r")\b"
)

# Equipamentos públicos gratuitos reconhecíveis no DF mesmo quando o colaborador do OSM omitiu `fee=no`
_RE_ESPORTE_PUBLICO_GRATUITO = re.compile(
    r"\b("
    r"centro\s+olimpico|vila\s+olimpica|ginasio\s+de\s+esportes|pec\b|ponto\s+de\s+encontro\s+comunitario|"
    r"quadra\s+poliesportiva|quadra\s+de\s+esportes?|quadra\s+publica|quadra\s+de\s+areia|"
    r"quadra\s+de\s+basquete|quadra\s+de\s+volei|quadra\s+de\s+futsal|campo\s+sintetico|"
    r"pista\s+de\s+skate|skate\s*park"
    r")\b"
)

_RE_CULTURA_PUBLICA_GRATUITA = re.compile(
    r"\b("
    r"museu\s+nacional|museu\s+vivo|museu\s+da\s+memoria|museu\s+historico|museu\s+de\s+arte|"
    r"museu\s+de\s+valores|museu\s+da\s+imprensa|museu\s+dos\s+correios|panteao\s+da\s+patria|"
    r"memorial\s+dos\s+povos\s+indigenas|espaco\s+lucio\s+costa|"
    r"centro\s+cultural\s+banco\s+do\s+brasil|ccbb|caixa\s+cultural|casa\s+do\s+cantador|"
    r"espaco\s+cultural\s+renato\s+russo|complexo\s+cultural|casa\s+da\s+cultura|"
    r"centro\s+de\s+juventude|galeria\s+referencia|galeria\s+risofloras|galeria\s+de\s+arte\s+do\s+banco\s+central"
    r")\b"
)

_RE_TURISMO_ABERTO_GRATUITO = re.compile(
    r"\b("
    r"congresso\s+nacional|praca\s+dos\s+tres\s+poderes|praca\s+do\s+cruzeiro|pontao\s+do\s+lago\s+sul|"
    r"igrejinha|catedral\s+metropolitana|santuario\s+dom\s+bosco|ermida\s+dom\s+bosco|"
    r"fonte\s+da\s+torre|mastro\s+da\s+bandeira|mastro\s+da\s+praca|planetario\s+de\s+brasilia|"
    r"eu\s+amo\s+brasilia|parque\s+da\s+cidade|parque\s+distrital|tunel\s+do\s+ficus|beijodromo"
    r")\b"
)

_HORARIO_COP_TEXTO = (
    "Terça a sexta: 7h às 22h (aulas matriculadas); "
    "Sábado e domingo: 8h às 17h (uso livre para lazer)"
)
_HORARIOS_COP_SEMANA: tuple[dict[str, str], ...] = (
    {"dia": "ter", "abre": "07:00", "fecha": "22:00"},
    {"dia": "qua", "abre": "07:00", "fecha": "22:00"},
    {"dia": "qui", "abre": "07:00", "fecha": "22:00"},
    {"dia": "sex", "abre": "07:00", "fecha": "22:00"},
    {"dia": "sab", "abre": "08:00", "fecha": "17:00"},
    {"dia": "dom", "abre": "08:00", "fecha": "17:00"},
)

# Semente auditável de equipamentos públicos oficiais do GDF (SEL-DF e SECEC-DF) para garantir cobertura nas RAs
EQUIPAMENTOS_OFICIAIS_GDF: tuple[dict[str, Any], ...] = (
    {
        "id": "gdf_cop_ceilandia_parque",
        "nome": "Centro Olímpico e Paralímpico de Ceilândia (Parque da Vaquejada)",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Ceilândia",
        "endereco": "QNP 21 Área Especial, Parque da Vaquejada, Ceilândia - DF",
        "lat": -15.8095,
        "lng": -48.1376,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_samambaia",
        "nome": "Centro Olímpico e Paralímpico de Samambaia",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Samambaia",
        "endereco": "QS 119 Área Especial I, Samambaia Sul - DF",
        "lat": -15.8758,
        "lng": -48.0764,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_gama",
        "nome": "Centro Olímpico e Paralímpico do Gama",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Gama",
        "endereco": "Setor Central Área Especial, Gama - DF",
        "lat": -16.0176,
        "lng": -48.0644,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_sobradinho",
        "nome": "Centro Olímpico e Paralímpico de Sobradinho",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Sobradinho",
        "endereco": "Quadra 02 Área Especial 01/05, Sobradinho - DF",
        "lat": -15.6522,
        "lng": -47.7946,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_recanto_emas",
        "nome": "Centro Olímpico e Paralímpico do Recanto das Emas",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Recanto das Emas",
        "endereco": "Quadra 400 Área Especial 01, Recanto das Emas - DF",
        "lat": -15.9102,
        "lng": -48.0741,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_santa_maria",
        "nome": "Centro Olímpico e Paralímpico de Santa Maria",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Santa Maria",
        "endereco": "CL 416 Área Especial, Santa Maria - DF",
        "lat": -16.0049,
        "lng": -48.0158,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_sao_sebastiao",
        "nome": "Centro Olímpico e Paralímpico de São Sebastião",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "São Sebastião",
        "endereco": "Quadra 101 Conjunto 09, Residencial Oeste, São Sebastião - DF",
        "lat": -15.9032,
        "lng": -47.7819,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_brazlandia",
        "nome": "Centro Olímpico e Paralímpico de Brazlândia",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Brazlândia",
        "endereco": "Setor Norte EQ 02/04 Área Especial, Brazlândia - DF",
        "lat": -15.6698,
        "lng": -48.1984,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_estrutural",
        "nome": "Centro Olímpico e Paralímpico da Estrutural",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "SCIA/Estrutural",
        "endereco": "Setor Norte Quadra 02 Área Especial, Cidade Estrutural - DF",
        "lat": -15.7812,
        "lng": -47.9945,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_planaltina",
        "nome": "Centro Olímpico e Paralímpico de Planaltina",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Planaltina",
        "endereco": "Setor Recreativo e Cultural, Módulo Esportivo, Planaltina - DF",
        "lat": -15.6175,
        "lng": -47.6561,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_cop_riacho_fundo",
        "nome": "Centro Olímpico e Paralímpico do Riacho Fundo I",
        "tipo_de_role": "Esporte / Lazer Ativo",
        "macro_categoria": "esporte",
        "subcategoria": "centro_olimpico",
        "regiao_administrativa": "Riacho Fundo",
        "endereco": "QS 16 Área Especial, Riacho Fundo I - DF",
        "lat": -15.8845,
        "lng": -48.0182,
        "horario_funcionamento": _HORARIO_COP_TEXTO,
        "horarios": list(_HORARIOS_COP_SEMANA),
        "fonte_url": "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/",
    },
    {
        "id": "gdf_secec_museu_nacional",
        "nome": "Museu Nacional da República",
        "tipo_de_role": "Arte / Cultura",
        "macro_categoria": "arte_cultura",
        "subcategoria": "museu",
        "regiao_administrativa": "Plano Piloto",
        "endereco": "Setor Cultural Sul, Lote 2, Esplanada dos Ministérios, Brasília - DF",
        "lat": -15.7974,
        "lng": -47.8781,
        "horario_funcionamento": "Terça a domingo: 9h às 18h30",
        "horarios": [
            {"dia": "ter", "abre": "09:00", "fecha": "18:30"},
            {"dia": "qua", "abre": "09:00", "fecha": "18:30"},
            {"dia": "qui", "abre": "09:00", "fecha": "18:30"},
            {"dia": "sex", "abre": "09:00", "fecha": "18:30"},
            {"dia": "sab", "abre": "09:00", "fecha": "18:30"},
            {"dia": "dom", "abre": "09:00", "fecha": "18:30"},
        ],
        "fonte_url": "https://www.cultura.df.gov.br/museu-nacional-da-republica/",
    },
    {
        "id": "gdf_secec_mab",
        "nome": "Museu de Arte de Brasília (MAB)",
        "tipo_de_role": "Arte / Cultura",
        "macro_categoria": "arte_cultura",
        "subcategoria": "museu",
        "regiao_administrativa": "Plano Piloto",
        "endereco": "SHTN Trecho 1, Projeto Orla Polo 03, Lote 05, Brasília - DF",
        "lat": -15.7885,
        "lng": -47.8294,
        "horario_funcionamento": "Quarta a segunda: 10h às 19h",
        "horarios": [
            {"dia": "seg", "abre": "10:00", "fecha": "19:00"},
            {"dia": "qua", "abre": "10:00", "fecha": "19:00"},
            {"dia": "qui", "abre": "10:00", "fecha": "19:00"},
            {"dia": "sex", "abre": "10:00", "fecha": "19:00"},
            {"dia": "sab", "abre": "10:00", "fecha": "19:00"},
            {"dia": "dom", "abre": "10:00", "fecha": "19:00"},
        ],
        "fonte_url": "https://www.cultura.df.gov.br/museu-de-arte-de-brasilia/",
    },
    {
        "id": "gdf_secec_complexo_samambaia",
        "nome": "Complexo Cultural de Samambaia",
        "tipo_de_role": "Arte / Cultura",
        "macro_categoria": "arte_cultura",
        "subcategoria": "centro_cultural",
        "regiao_administrativa": "Samambaia",
        "endereco": "Quadra 301 Conjunto 05 Lote 01, Centro Urbano, Samambaia - DF",
        "lat": -15.8765,
        "lng": -48.0912,
        "horario_funcionamento": "Terça a domingo: 9h às 21h",
        "horarios": [
            {"dia": "ter", "abre": "09:00", "fecha": "21:00"},
            {"dia": "qua", "abre": "09:00", "fecha": "21:00"},
            {"dia": "qui", "abre": "09:00", "fecha": "21:00"},
            {"dia": "sex", "abre": "09:00", "fecha": "21:00"},
            {"dia": "sab", "abre": "09:00", "fecha": "21:00"},
            {"dia": "dom", "abre": "09:00", "fecha": "21:00"},
        ],
        "fonte_url": "https://www.cultura.df.gov.br/complexo-cultural-de-samambaia/",
    },
    {
        "id": "gdf_secec_complexo_planaltina",
        "nome": "Complexo Cultural de Planaltina",
        "tipo_de_role": "Arte / Cultura",
        "macro_categoria": "arte_cultura",
        "subcategoria": "centro_cultural",
        "regiao_administrativa": "Planaltina",
        "endereco": "Av. Uberdan Cardoso, Setor Administrativo, Planaltina - DF",
        "lat": -15.6194,
        "lng": -47.6532,
        "horario_funcionamento": "Terça a domingo: 9h às 20h",
        "horarios": [
            {"dia": "ter", "abre": "09:00", "fecha": "20:00"},
            {"dia": "qua", "abre": "09:00", "fecha": "20:00"},
            {"dia": "qui", "abre": "09:00", "fecha": "20:00"},
            {"dia": "sex", "abre": "09:00", "fecha": "20:00"},
            {"dia": "sab", "abre": "09:00", "fecha": "20:00"},
            {"dia": "dom", "abre": "09:00", "fecha": "20:00"},
        ],
        "fonte_url": "https://www.cultura.df.gov.br/complexo-cultural-de-planaltina/",
    },
)


def _canon(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


# ------------------------------------------------------------------ 1. Consulta Overpass

def montar_consulta_overpass(timeout_s: int = 120) -> str:
    """Consulta Overpass QL agrupada por chave: elementos nomeados no polígono oficial do DF (`BR-DF`)."""
    por_chave: dict[str, list[str]] = {}
    for chave, valor in MAPA_TAGS:
        por_chave.setdefault(chave, []).append(valor)
    filtros = [
        f'  nwr["{chave}"~"^({"|".join(valores)})$"]["name"](area.df);'
        for chave, valores in por_chave.items()
    ]
    corpo = "\n".join(filtros)
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        'area["ISO3166-2"="BR-DF"]->.df;\n'
        f"(\n{corpo}\n);\n"
        "out center tags;"
    )


def consultar_overpass(consulta: str | None = None, *, url: str | None = None, tentativas: int = 4,
                       sessao: Any = None) -> list[dict[str, Any]]:
    """Executa a consulta com rotação de espelhos públicos e verificação de `remark` de timeout."""
    consulta = consulta or montar_consulta_overpass()
    cliente = sessao or requests
    servidores = (url,) if url else OVERPASS_URLS
    ultimo_erro: Exception | None = None
    for i in range(tentativas):
        endpoint = servidores[i % len(servidores)]
        try:
            resp = cliente.post(endpoint, data={"data": consulta}, headers={"User-Agent": USER_AGENT}, timeout=150)
            if resp.status_code == 200:
                payload = resp.json()
                if payload.get("remark") and not payload.get("elements"):
                    ultimo_erro = RuntimeError(f"Overpass remark em {endpoint}: {payload['remark']}")
                else:
                    return list(payload.get("elements", []))
            else:
                ultimo_erro = RuntimeError(f"Overpass ({endpoint}) respondeu HTTP {resp.status_code}")
        except (requests.RequestException, ValueError) as e:  # pragma: no cover - depende de rede
            ultimo_erro = e
        if i + 1 < tentativas:
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Falha ao consultar o Overpass: {ultimo_erro}")


# ------------------------------------------------------------------ 2. Mapeamento e Higienização

def classificar_tags(tags: dict[str, str]) -> tuple[str, str, str, bool] | None:
    """Escolhe a classificação mais específica entre as tags do elemento."""
    for chave in PRIORIDADE_CHAVES:
        valor = tags.get(chave)
        if not valor:
            continue
        if chave == "tourism":
            for v in PRIORIDADE_TOURISM:
                if valor == v and (chave, v) in MAPA_TAGS:
                    return MAPA_TAGS[(chave, v)]
        if (chave, valor) in MAPA_TAGS:
            return MAPA_TAGS[(chave, valor)]
    return None


def _eh_ruido_osm(nome: str, tags: dict[str, str]) -> bool:
    """Detecta erros típicos de categorização no OSM (gráfica/papelaria, condomínio, nome genérico sem endereço)."""
    if tags.get("shop") and "tourism" not in tags:
        return True
    if tags.get("amenity") in {"social_facility", "clinic", "hospital", "school", "parking", "fuel"}:
        return True
    if tags.get("office") or tags.get("healthcare"):
        return True
    nome_norm = " ".join(_canon(nome).split())
    if len(nome_norm) < 3:
        return True
    if _RE_RUIDO_NOME.search(nome_norm):
        return True
    tem_endereco = any(tags.get(k) for k in ("addr:street", "addr:place", "addr:housenumber", "addr:suburb"))
    if not tem_endereco and nome_norm in _NOMES_GENERICOS_SEM_ENDERECO:
        return True
    return False


def _classificar_preco(
    nome: str,
    tags: dict[str, str],
    macro: str,
    sub: str,
    gratuito_padrao: bool,
) -> tuple[str, bool, str, str]:
    """Retorna `(preco_status, gratuito, macro_ajustada, sub_ajustada)` com regras determinísticas."""
    fee = (tags.get("fee") or "").strip().lower()
    nome_norm = _canon(nome)

    # Reclassifica quadras/centros olímpicos mapeados por engano como parque ou estádio
    if "centro olimpico" in nome_norm or "vila olimpica" in nome_norm:
        macro, sub = "esporte", "centro_olimpico"
    elif sub == "parque" and re.search(r"\bquadra\s+(?:poliesportiva|de\s+areia|de\s+esportes?)\b", nome_norm):
        macro, sub = "esporte", "quadra"

    if fee == "no":
        return "gratuito_confirmado", True, macro, sub
    if fee == "yes" or tags.get("charge"):
        return "pago_sem_valor", False, macro, sub
    if _RE_PRIVADO_OU_PAGO.search(nome_norm):
        return "sem_informacao", False, macro, sub

    if gratuito_padrao:
        return "gratuito_inferido", True, macro, sub
    if _RE_ESPORTE_PUBLICO_GRATUITO.search(nome_norm):
        return "gratuito_inferido", True, "esporte", (sub if macro == "esporte" else "quadra")
    if sub == "quadra" and tags.get("access") in {None, "yes", "public", "permissive"}:
        return "gratuito_inferido", True, macro, sub
    if _RE_CULTURA_PUBLICA_GRATUITA.search(nome_norm):
        return "gratuito_inferido", True, macro, sub
    if _RE_TURISMO_ABERTO_GRATUITO.search(nome_norm):
        return "gratuito_inferido", True, macro, sub
    return "sem_informacao", False, macro, sub


def carregar_ras(caminho: Path = ARQUIVO_RAS) -> list[dict[str, Any]]:
    return json.loads(caminho.read_text(encoding="utf-8"))


def ra_mais_proxima(lat: float, lng: float, ras: list[dict[str, Any]]) -> str:
    """RA cujo centroide está mais perto (aproximação registrada em `ra_metodo`)."""
    def d2(r: dict[str, Any]) -> float:
        dlat = lat - float(r["lat"])
        dlng = (lng - float(r["lng"])) * math.cos(math.radians(lat))
        return dlat * dlat + dlng * dlng
    return min(ras, key=d2)["nome"]


def dentro_do_df(lat: float, lng: float) -> bool:
    return BBOX_DF["lat_min"] <= lat <= BBOX_DF["lat_max"] and BBOX_DF["lng_min"] <= lng <= BBOX_DF["lng_max"]


_DIAS_OSM = {"Mo": "seg", "Tu": "ter", "We": "qua", "Th": "qui", "Fr": "sex", "Sa": "sab", "Su": "dom"}
_ORDEM_OSM = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_RE_REGRA_OSM = re.compile(
    r"^(?P<dias>(?:Mo|Tu|We|Th|Fr|Sa|Su)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?(?:,(?:Mo|Tu|We|Th|Fr|Sa|Su)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?)*)"
    r"\s+(?P<abre>\d{2}:\d{2})-(?P<fecha>\d{2}:\d{2})$"
)


def _expandir_dias(spec: str) -> list[str]:
    dias: list[str] = []
    for parte in spec.split(","):
        if "-" in parte:
            a, b = parte.split("-")
            ia, ib = _ORDEM_OSM.index(a), _ORDEM_OSM.index(b)
            idx = range(ia, ib + 1) if ia <= ib else list(range(ia, 7)) + list(range(0, ib + 1))
            dias += [_ORDEM_OSM[i] for i in idx]
        else:
            dias.append(parte)
    return list(dict.fromkeys(dias))


def converter_opening_hours(texto: str | None) -> list[dict[str, str]]:
    """Converte o subconjunto simples de `opening_hours` ("Mo-Fr 08:00-18:00; Sa 09:00-13:00", "24/7")."""
    if not texto:
        return []
    t = texto.strip()
    if t == "24/7":
        return [{"dia": _DIAS_OSM[d], "abre": "00:00", "fecha": "23:59"} for d in _ORDEM_OSM]
    horarios: list[dict[str, str]] = []
    for regra in [r.strip() for r in t.split(";") if r.strip()]:
        m = _RE_REGRA_OSM.match(regra)
        if not m:
            return []
        abre, fecha = m.group("abre"), m.group("fecha")
        if fecha == "24:00":
            fecha = "23:59"
        for d in _expandir_dias(m.group("dias")):
            horarios.append({"dia": _DIAS_OSM[d], "abre": abre, "fecha": fecha})
    return horarios


def _coordenadas(el: dict[str, Any]) -> tuple[float | None, float | None]:
    if "lat" in el and "lon" in el:
        return float(el["lat"]), float(el["lon"])
    centro = el.get("center") or {}
    if "lat" in centro and "lon" in centro:
        return float(centro["lat"]), float(centro["lon"])
    return None, None


def _endereco(tags: dict[str, str], ra: str) -> str:
    partes = [tags.get("addr:street"), tags.get("addr:housenumber"), tags.get("addr:suburb")]
    texto = ", ".join(p for p in partes if p)
    return f"{texto}, {ra}, Brasília - DF" if texto else f"{ra}, Brasília - DF"


_TIPO_POR_MACRO = {
    "esporte": "Esporte / Lazer Ativo",
    "arte_cultura": "Arte / Cultura",
    "turismo": "Turismo / Patrimônio",
    "natureza": "Ao Ar Livre / Parque",
}


def mapear_elemento(el: dict[str, Any], ras: list[dict[str, Any]], hoje: str | None = None) -> dict[str, Any] | None:
    """Elemento OSM -> registro padronizado com `preco_status`, ou `None` se fora de escopo/ruído."""
    tags = el.get("tags") or {}
    nome = (tags.get("name") or "").strip()
    if not nome:
        return None
    if tags.get("access") in {"private", "no", "customers", "members"}:
        return None
    if _eh_ruido_osm(nome, tags):
        return None
    classe = classificar_tags(tags)
    if classe is None:
        return None
    tipo, macro, sub, gratuito_padrao = classe
    lat, lng = _coordenadas(el)
    if lat is None or lng is None or not dentro_do_df(lat, lng):
        return None

    ra = ra_mais_proxima(lat, lng, ras)
    preco_status, gratuito, macro, sub = _classificar_preco(nome, tags, macro, sub, gratuito_padrao)
    tipo = _TIPO_POR_MACRO.get(macro, tipo)

    oh = tags.get("opening_hours")
    osm_id = f"{el.get('type', 'node')}/{el.get('id')}"
    resumo_base = RESUMO_POR_SUB.get(sub, "Local de lazer")
    resumo = f"{resumo_base} em {ra}." + (" Acesso gratuito." if gratuito else "")

    return {
        "id": f"osm_{el.get('type', 'node')}_{el.get('id')}",
        "nome": nome,
        "tipo_de_role": tipo,
        "macro_categoria": macro,
        "subcategoria": sub,
        "regiao_administrativa": ra,
        "ra_metodo": "centroide_mais_proximo",
        "endereco": _endereco(tags, ra),
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "coord_precisao": "exata",
        "gratuito": gratuito,
        "preco_status": preco_status,
        "faixa_de_preco": "Gratuito" if gratuito else "Não informado",
        "custo_medio_rs": 0.0,
        "horarios": converter_opening_hours(oh),
        "horario_funcionamento": oh or "Consultar no local",
        "vibes": list(VIBES_POR_MACRO.get(macro, [])) + (["Baratinho"] if gratuito else []),
        "kid_friendly": sub in {"parque", "museu", "biblioteca", "centro_olimpico"},
        "resumo_sensorial": resumo,
        "site_oficial": tags.get("website") or tags.get("contact:website") or "",
        "osm_id": osm_id,
        "fonte_tipo": "osm",
        "fonte_url": f"https://www.openstreetmap.org/{osm_id}",
        "licenca": LICENCA_OSM,
        "atribuicao": ATRIBUICAO_OSM,
        "metodo": "ingestao_overpass",
        "coletado_em": hoje or date.today().isoformat(),
    }


def carregar_equipamentos_gdf(hoje: str | None = None) -> list[dict[str, Any]]:
    """Converte a semente auditável de equipamentos públicos do GDF (SEL-DF e SECEC-DF) no esquema validado."""
    data_ref = hoje or date.today().isoformat()
    registros: list[dict[str, Any]] = []
    for item in EQUIPAMENTOS_OFICIAIS_GDF:
        macro = item["macro_categoria"]
        sub = item["subcategoria"]
        ra = item["regiao_administrativa"]
        resumo = f"{RESUMO_POR_SUB.get(sub, 'Equipamento público')} em {ra}. Equipamento público gratuito do GDF."
        reg = {
            "id": item["id"],
            "nome": item["nome"],
            "tipo_de_role": item["tipo_de_role"],
            "macro_categoria": macro,
            "subcategoria": sub,
            "regiao_administrativa": ra,
            "ra_metodo": "cadastro_oficial_gdf",
            "endereco": item["endereco"],
            "lat": item["lat"],
            "lng": item["lng"],
            "coord_precisao": "exata",
            "gratuito": True,
            "preco_status": "gratuito_confirmado",
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horarios": list(item.get("horarios") or []),
            "horario_funcionamento": item["horario_funcionamento"],
            "vibes": list(VIBES_POR_MACRO.get(macro, [])) + ["Baratinho"],
            "kid_friendly": True,
            "resumo_sensorial": resumo,
            "site_oficial": item["fonte_url"],
            "fonte_tipo": "gdf",
            "fonte_url": item["fonte_url"],
            "licenca": "LAI-Dados-Abertos-GDF",
            "atribuicao": "Governo do Distrito Federal (SEL-DF / SECEC-DF)",
            "metodo": "catalogo_oficial_gdf",
            "verificado_em": data_ref,
        }
        if sub == "centro_olimpico":
            reg["horarios_uso_livre"] = [
                {"dia": "sab", "abre": "08:00", "fecha": "17:00"},
                {"dia": "dom", "abre": "08:00", "fecha": "17:00"},
            ]
        LugarValidado.model_validate(reg)
        registros.append(reg)
    return registros


# ------------------------------------------------------------------ 3. Pipeline

def processar_elementos(
    elementos: list[dict[str, Any]],
    ras: list[dict[str, Any]],
    hoje: str | None = None,
    *,
    incluir_equipamentos_gdf: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """-> `(aprovados, quarentena)` validados por `LugarValidado` e deduplicados."""
    aprovados: list[dict[str, Any]] = carregar_equipamentos_gdf(hoje) if incluir_equipamentos_gdf else []
    quarentena: list[dict[str, Any]] = []
    for el in elementos:
        reg = mapear_elemento(el, ras, hoje)
        if reg is None:
            continue
        if not reg["gratuito"]:
            quarentena.append({**reg, "motivo": "Preço não informado no OSM (fee ausente ou local privado/pago)."})
            continue
        if reg.get("preco_status") == "gratuito_inferido":
            quarentena.append({**reg, "motivo": "Gratuidade inferida sem confirmação explícita (fee=no)."})
            continue
        try:
            LugarValidado.model_validate(reg)
        except ValidationError as e:
            quarentena.append({**reg, "motivo": f"Falhou na validação: {e.errors()[0].get('msg')}"})
            continue
        aprovados.append(reg)
    return deduplicar_lugares(aprovados), deduplicar_lugares(quarentena)


def resumir(aprovados: list[dict[str, Any]], quarentena: list[dict[str, Any]]) -> dict[str, Any]:
    fora_plano = sum(1 for a in aprovados if a["regiao_administrativa"] != "Plano Piloto")
    return {
        "aprovados": len(aprovados),
        "quarentena": len(quarentena),
        "fora_plano_piloto": fora_plano,
        "pct_fora_plano_piloto": round(100.0 * fora_plano / len(aprovados), 1) if aprovados else 0.0,
        "por_macro": dict(Counter(a["macro_categoria"] for a in aprovados).most_common()),
        "por_fonte": dict(Counter(a["fonte_tipo"] for a in aprovados).most_common()),
        "por_preco_status": dict(Counter(a["preco_status"] for a in aprovados).most_common()),
        "ras_cobertas": len({a["regiao_administrativa"] for a in aprovados}),
        "por_ra": dict(Counter(a["regiao_administrativa"] for a in aprovados).most_common()),
    }


def executar(elementos: list[dict[str, Any]] | None = None, *, salvar: bool = True,
             incluir_equipamentos_gdf: bool | None = None) -> dict[str, Any]:
    ras = carregar_ras()
    incluir_gdf = (elementos is None) if incluir_equipamentos_gdf is None else incluir_equipamentos_gdf
    if elementos is None:
        elementos = consultar_overpass()
    aprovados, quarentena = processar_elementos(elementos, ras, incluir_equipamentos_gdf=incluir_gdf)
    if salvar:
        DIR_SAIDA.mkdir(parents=True, exist_ok=True)
        ARQUIVO_APROVADOS.write_text(json.dumps(aprovados, ensure_ascii=False, indent=2), encoding="utf-8")
        ARQUIVO_QUARENTENA.write_text(json.dumps(quarentena, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"elementos_brutos": len(elementos), **resumir(aprovados, quarentena)}


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(executar(), ensure_ascii=False, indent=2))
