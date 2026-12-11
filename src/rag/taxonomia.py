"""Taxonomia unificada em dois níveis, esquemas Pydantic de validação e deduplicação de entidades (Estratégia E).

Centraliza os rótulos e contratos antes espalhados em `coletor_tiktok_2fa.py`, `agentes/ferramentas.py`,
`agentes/pesquisa.py` e `interpretador/campos.py`, preservando 100% de compatibilidade com os 289 lugares da base 2FA
e habilitando os novos eixos de Esporte, Arte/Cultura e Turismo no Distrito Federal.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ------------------------------------------------------------------ 1. Taxonomia em dois níveis

MACRO_SUBCATEGORIAS: dict[str, tuple[str, ...]] = {
    "gastronomia": ("restaurante", "bar", "cafeteria", "lanchonete", "sorveteria", "padaria"),
    "esporte": (
        "corrida",
        "ciclismo",
        "quadra",
        "escalada",
        "piscina",
        "estadio",
        "academia_ar_livre",
        "centro_olimpico",
        "esporte_geral",
    ),
    "arte_cultura": (
        "museu",
        "teatro",
        "galeria",
        "centro_cultural",
        "cinema",
        "biblioteca",
        "show",
        "feira",
        "evento_cultural",
    ),
    "turismo": ("monumento", "mirante", "passeio", "patrimonio", "ponto_turistico"),
    "natureza": ("parque", "trilha", "cachoeira", "jardim_botanico", "orla_lago"),
    "vida_noturna": ("casa_de_show", "balada", "karaoke", "pub"),
    "familia": ("parque_diversoes", "espaco_kids", "zoologico", "lazer_familiar"),
}

MacroCategoria = Literal[
    "gastronomia", "esporte", "arte_cultura", "turismo", "natureza", "vida_noturna", "familia"
]

# Rótulos canônicos de `tipo_de_role` (5 legados preservados + 3 novos eixos estratégicos)
TIPOS_DE_ROLE_PERMITIDOS: list[str] = [
    "Bar / Boteco / Pub",
    "Restaurante / Gastronomia",
    "Cafeteria / Doceria",
    "Experiência / Evento",
    "Ao Ar Livre / Parque",
    "Esporte / Lazer Ativo",
    "Arte / Cultura",
    "Turismo / Patrimônio",
]

# Mapeamento único para as 3 cestas do contrato `TipoRole` dos agentes (`comer_beber`, `ar_livre_gratuito`, `local_evento`)
PARA_TIPO_ROLE: dict[str, str] = {
    "Bar / Boteco / Pub": "comer_beber",
    "Restaurante / Gastronomia": "comer_beber",
    "Cafeteria / Doceria": "comer_beber",
    "Ao Ar Livre / Parque": "ar_livre_gratuito",
    "Esporte / Lazer Ativo": "ar_livre_gratuito",
    "Turismo / Patrimônio": "ar_livre_gratuito",
    "Experiência / Evento": "local_evento",
    "Arte / Cultura": "local_evento",
}

TIPOS_DA_BASE: dict[str, set[str]] = {
    "comer_beber": {t for t, c in PARA_TIPO_ROLE.items() if c == "comer_beber"},
    "ar_livre_gratuito": {t for t, c in PARA_TIPO_ROLE.items() if c == "ar_livre_gratuito"},
    "local_evento": {t for t, c in PARA_TIPO_ROLE.items() if c == "local_evento"},
}

VIBES_PERMITIDAS: list[str] = [
    "Romântico / Date",
    "Calmo / Bom para Conversar",
    "Intimista / Aconchegante",
    "Baratinho",
    "Cultural / Alternativo",
    "Kid Friendly",
    "Animado / Galera",
]

FONTES_ORIGEM = ("tiktok", "osm", "gdf", "ibram", "secec", "setur", "cadastur", "wikidata", "agenda_oficial", "busca_web", "comunidade")
PRECISAO_COORD = ("exata", "geocodificada", "ra", "desconhecida")

FonteOrigem = Literal["tiktok", "osm", "gdf", "ibram", "secec", "setur", "cadastur", "wikidata", "agenda_oficial", "busca_web", "comunidade"]
PrecisaoCoord = Literal["exata", "geocodificada", "ra", "desconhecida"]
DiaSemana = Literal["seg", "ter", "qua", "qui", "sex", "sab", "dom"]

_PADRAO_MACRO_POR_TIPO: dict[str, tuple[str, str]] = {
    "Restaurante / Gastronomia": ("gastronomia", "restaurante"),
    "Bar / Boteco / Pub": ("gastronomia", "bar"),
    "Cafeteria / Doceria": ("gastronomia", "cafeteria"),
    "Ao Ar Livre / Parque": ("natureza", "parque"),
    "Experiência / Evento": ("arte_cultura", "evento_cultural"),
    "Esporte / Lazer Ativo": ("esporte", "esporte_geral"),
    "Arte / Cultura": ("arte_cultura", "centro_cultural"),
    "Turismo / Patrimônio": ("turismo", "ponto_turistico"),
}

_REGRAS_SUBCATEGORIA: tuple[tuple[str, str, str], ...] = (
    (r"\b(museu|memorial)\b", "arte_cultura", "museu"),
    (r"\b(teatro|peca|espetaculo)\b", "arte_cultura", "teatro"),
    (r"\b(galeria|exposicao)\b", "arte_cultura", "galeria"),
    (r"\b(centro cultural|ccbb|caixa cultural|sesi lab)\b", "arte_cultura", "centro_cultural"),
    (r"\b(cine|cinema|drive[- ]in)\b", "arte_cultura", "cinema"),
    (r"\b(biblioteca|bienal do livro)\b", "arte_cultura", "biblioteca"),
    (r"\b(feira)\b", "arte_cultura", "feira"),
    (r"\b(centro olimpico|vila olimpica)\b", "esporte", "centro_olimpico"),
    (r"\b(corrida|maratona|cooper)\b", "esporte", "corrida"),
    (r"\b(ciclovia|ciclismo|bike|bicicleta|pedal)\b", "esporte", "ciclismo"),
    (r"\b(escalada|boulder)\b", "esporte", "escalada"),
    (r"\b(quadra|volei|futevolei|beach tennis|futebol|basquete|tenis)\b", "esporte", "quadra"),
    (r"\b(piscina|natacao|clube aquatico)\b", "esporte", "piscina"),
    (r"\b(estadio|arena|ginasio)\b", "esporte", "estadio"),
    (r"\b(mirante|torre de tv)\b", "turismo", "mirante"),
    (r"\b(monumento|catedral|congresso|itamaraty|praca dos tres poderes|panteao)\b", "turismo", "monumento"),
    (r"\b(cachoeira)\b", "natureza", "cachoeira"),
    (r"\b(trilha|flona|chapada)\b", "natureza", "trilha"),
    (r"\b(jardim botanico)\b", "natureza", "jardim_botanico"),
    (r"\b(pontao|lago paranoa|ermida|prainha)\b", "natureza", "orla_lago"),
    (r"\b(sorvete|sorveteria|gelato|acai)\b", "gastronomia", "sorveteria"),
    (r"\b(padaria|panificadora)\b", "gastronomia", "padaria"),
    (r"\b(karaoke)\b", "vida_noturna", "karaoke"),
)


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def classificar_taxonomia(tipo_de_role: str, nome: str = "", resumo: str = "") -> tuple[str, str]:
    """Infere `(macro_categoria, subcategoria)` deterministicamente a partir do tipo, nome e resumo."""
    padrao = _PADRAO_MACRO_POR_TIPO.get(tipo_de_role, ("gastronomia", "restaurante"))
    alvo = _sem_acento(f"{nome} {resumo}")
    # Se for restaurante/bar/cafeteria explícito, só refina dentro de gastronomia/vida_noturna
    restrito_gastro = tipo_de_role in {"Restaurante / Gastronomia", "Bar / Boteco / Pub", "Cafeteria / Doceria"}
    for padrao_rx, macro, sub in _REGRAS_SUBCATEGORIA:
        if restrito_gastro and macro not in {"gastronomia", "vida_noturna"}:
            continue
        if re.search(padrao_rx, alvo):
            return macro, sub
    return padrao


def validar_par_taxonomia(macro: str, sub: str) -> bool:
    """Verifica se `(macro_categoria, subcategoria)` pertence à taxonomia fechada."""
    return macro in MACRO_SUBCATEGORIAS and sub in MACRO_SUBCATEGORIAS[macro]


# ------------------------------------------------------------------ 2. Esquemas Pydantic de extração e proveniência

_RE_HORA_ESTRUTURADA = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class HorarioEstruturado(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dia: DiaSemana
    abre: str
    fecha: str

    @field_validator("abre", "fecha")
    @classmethod
    def _validar_hhmm(cls, v: str) -> str:
        v = (v or "").strip()
        if not _RE_HORA_ESTRUTURADA.match(v):
            raise ValueError(f"Horário deve estar em HH:MM (recebido: {v!r})")
        return v


class ExtracaoFator1(BaseModel):
    """Validação estrita da saída do LLM extrator (substitui `json.loads` sem contrato)."""

    model_config = ConfigDict(extra="ignore")

    eh_role_valido: bool = False
    eh_role_lazer_gastronomia: bool | None = None
    motivo_descarte_se_nao_for_role: str = ""
    nome: str = ""
    tipo_de_role: str = "Restaurante / Gastronomia"
    macro_categoria: str | None = None
    subcategoria: str | None = None
    vibes: list[str] = Field(default_factory=list)
    kid_friendly_detectado: bool = False
    evidencia_kid_friendly: str = ""
    bairro_ou_endereco_citado: str = ""
    regiao_administrativa_estimada: str = ""
    gratuito_confirmado: bool = False
    preco_citado_no_video_rs: float | None = None
    faixa_preco_estimada_tiktok: str = "Não informado"
    horario_citado: str = ""
    horarios_estruturados: list[HorarioEstruturado] = Field(default_factory=list)
    eh_evento_datado: bool = False
    data_inicio: date | None = None
    data_fim: date | None = None
    resumo_sensorial: str = ""

    @model_validator(mode="before")
    @classmethod
    def _compatibilizar_flag_legada(cls, dados: Any) -> Any:
        if isinstance(dados, dict):
            dados = dict(dados)
            if "eh_role_valido" not in dados and "eh_role_lazer_gastronomia" in dados:
                dados["eh_role_valido"] = bool(dados["eh_role_lazer_gastronomia"])
            elif "eh_role_lazer_gastronomia" not in dados and "eh_role_valido" in dados:
                dados["eh_role_lazer_gastronomia"] = bool(dados["eh_role_valido"])
        return dados

    @field_validator("tipo_de_role")
    @classmethod
    def _validar_tipo(cls, v: str) -> str:
        v = (v or "").strip()
        if v not in TIPOS_DE_ROLE_PERMITIDOS:
            raise ValueError(f"tipo_de_role inválido: {v!r}; permitidos: {TIPOS_DE_ROLE_PERMITIDOS}")
        return v

    @field_validator("vibes")
    @classmethod
    def _validar_vibes(cls, v: list[str]) -> list[str]:
        if not isinstance(v, list):
            raise ValueError("vibes deve ser uma lista")
        invalidas = [item for item in v if item not in VIBES_PERMITIDAS]
        if invalidas:
            raise ValueError(f"vibes fora da enumeração permitida: {invalidas}")
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _preencher_taxonomia_e_gratuidade(self) -> ExtracaoFator1:
        if self.preco_citado_no_video_rs is not None and self.preco_citado_no_video_rs < 0:
            raise ValueError("preco_citado_no_video_rs não pode ser negativo")
        if self.preco_citado_no_video_rs == 0:
            self.gratuito_confirmado = True
        if not self.macro_categoria or not self.subcategoria or not validar_par_taxonomia(
            self.macro_categoria, self.subcategoria
        ):
            macro, sub = classificar_taxonomia(self.tipo_de_role, self.nome, self.resumo_sensorial)
            self.macro_categoria = macro
            self.subcategoria = sub
        return self


class LugarValidado(BaseModel):
    """Contrato completo de um lugar recorrente com proveniência por registro."""

    model_config = ConfigDict(extra="allow")

    id: str
    nome: str = Field(min_length=1)
    tipo_de_role: str
    macro_categoria: MacroCategoria
    subcategoria: str
    regiao_administrativa: str
    endereco: str
    lat: float | None = None
    lng: float | None = None
    coord_precisao: PrecisaoCoord = "desconhecida"
    gratuito: bool = False
    faixa_de_preco: str
    custo_medio_rs: float = Field(ge=0.0)
    horarios: list[HorarioEstruturado] = Field(default_factory=list)
    horario_funcionamento: str = "Consultar no local"
    vibes: list[str] = Field(default_factory=list)
    kid_friendly: bool = False
    resumo_sensorial: str = ""
    fonte_tipo: FonteOrigem = "tiktok"
    fonte_url: str = ""
    licenca: str = "uso_academico"
    metodo: str = "extracao_ia_2fa"
    verificado_em: str = ""

    @field_validator("tipo_de_role")
    @classmethod
    def _checar_tipo_lugar(cls, v: str) -> str:
        if v not in TIPOS_DE_ROLE_PERMITIDOS:
            raise ValueError(f"tipo_de_role inválido: {v!r}")
        return v


class EventoValidado(BaseModel):
    """Contrato de evento datado ou recorrente, separado de `LugarValidado`."""

    model_config = ConfigDict(extra="allow")

    id: str
    lugar_id: str | None = None
    titulo: str = Field(min_length=1)
    macro_categoria: MacroCategoria = "arte_cultura"
    subcategoria: str = "evento_cultural"
    regiao_administrativa: str
    endereco: str = ""
    lat: float | None = None
    lng: float | None = None
    inicio: datetime
    fim: datetime
    recorrencia_rrule: str | None = None
    expira_em: datetime | None = None
    gratuito: bool = False
    preco_min_rs: float = Field(default=0.0, ge=0.0)
    preco_max_rs: float = Field(default=0.0, ge=0.0)
    meia_entrada: bool = True
    esgotado: bool = False
    cancelado: bool = False
    link_oficial: str = ""
    fonte_tipo: FonteOrigem = "agenda_oficial"
    fonte_url: str = ""
    evidencia: str = ""
    verificado_em: str = ""

    @model_validator(mode="after")
    def _validar_datas_evento(self) -> EventoValidado:
        if self.fim < self.inicio:
            raise ValueError("fim do evento deve ser maior ou igual ao início")
        if self.expira_em is None:
            self.expira_em = self.fim
        return self


# ------------------------------------------------------------------ 3. Deduplicação e mesclagem por entidade

_PALAVRAS_RUIDO_NOME = re.compile(
    r"\b(restaurante|bar|boteco|pub|cafeteria|cafe|doceria|hamburgueria|pizzaria|brasilia|df|oficial|unidades?)\b"
)


def normalizar_nome_entidade(nome: str) -> str:
    """Normaliza nome comercial removendo acentos, pontuação, anos de edição e sufixos genéricos."""
    base = _sem_acento(nome or "")
    base = re.sub(r"[^a-z0-9\s]", " ", base)
    reduzido = _PALAVRAS_RUIDO_NOME.sub(" ", base)
    limpo = " ".join(reduzido.split())
    return limpo if len(limpo) >= 3 else " ".join(base.split())


def distancia_metros(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distância Haversine em metros entre dois pontos WGS84."""
    raio_terra_m = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * raio_terra_m * math.asin(min(1.0, math.sqrt(a)))


def _place_id_real(item: dict[str, Any]) -> str | None:
    pid = str(item.get("place_id") or "").strip()
    if pid and not pid.startswith("poi_df_"):
        return pid
    return None


_FONTES_OFICIAIS_GDF = frozenset({"gdf", "ibram", "secec", "setur"})
_SUBCATEGORIAS_GRANDE_PORTE = frozenset({"parque", "centro_olimpico", "estadio", "museu"})
_TERMOS_GRANDE_PORTE = ("parque", "centro olimpico", "vila olimpica", "estadio", "museu")
_SINONIMOS_ENTIDADE: tuple[tuple[str, ...], ...] = (
    ("museu nacional da republica", "conjunto cultural da republica", "honestino guimaraes", "museu honestino guimaraes"),
    ("centro olimpico", "vila olimpica"),
    ("parque da cidade", "parque sarah kubitschek", "dona sarah kubitschek"),
    ("estadio nacional", "arena brb", "mane garrincha"),
)


def _eh_grande_equipamento(item: dict[str, Any]) -> bool:
    sub = _sem_acento(str(item.get("subcategoria") or "")).replace(" ", "_")
    if sub in _SUBCATEGORIAS_GRANDE_PORTE:
        return True
    texto = f"{_sem_acento(str(item.get('nome') or ''))} {_sem_acento(str(item.get('tipo_de_role') or ''))}"
    return any(termo in texto for termo in _TERMOS_GRANDE_PORTE)


def _sinonimo_compativel(nome_a: str, nome_b: str) -> bool:
    a = re.sub(r"[^a-z0-9\s]", " ", _sem_acento(nome_a))
    b = re.sub(r"[^a-z0-9\s]", " ", _sem_acento(nome_b))
    a = " ".join(a.split())
    b = " ".join(b.split())
    for grupo in _SINONIMOS_ENTIDADE:
        if any(s in a for s in grupo) and any(s in b for s in grupo):
            return True
    return False


def _rank_qualidade_registro(item: dict[str, Any]) -> tuple[int, int, int, int]:
    ordem_coord = {"exata": 3, "geocodificada": 2, "ra": 1, "desconhecida": 0}
    eh_oficial = 1 if str(item.get("fonte_tipo") or "").strip().lower() in _FONTES_OFICIAIS_GDF else 0
    precisao = item.get("coord_precisao")
    if not precisao:
        fonte_f2 = str(item.get("fonte_validacao_fator2") or "").lower()
        if "places api" in fonte_f2:
            precisao = "exata"
        elif "openstreetmap" in fonte_f2:
            precisao = "geocodificada"
        elif "centr" in fonte_f2:
            precisao = "ra"
        else:
            precisao = "desconhecida"
    tem_horario = 1 if "consultar" not in str(item.get("horario_funcionamento") or "consultar").lower() else 0
    tamanho_resumo = len(str(item.get("resumo_sensorial") or ""))
    return (eh_oficial, ordem_coord.get(precisao, 0), tem_horario, tamanho_resumo)


def sao_mesma_entidade(a: dict[str, Any], b: dict[str, Any], raio_metros: float = 100.0) -> bool:
    """Detecta se dois registros representam o mesmo lugar físico (raio 500 m em grandes equipamentos)."""
    pa, pb = _place_id_real(a), _place_id_real(b)
    if pa and pb:
        return pa == pb

    na = normalizar_nome_entidade(str(a.get("nome") or ""))
    nb = normalizar_nome_entidade(str(b.get("nome") or ""))
    if not na or not nb:
        return False
    nomes_compativeis = (
        na == nb
        or (min(len(na), len(nb)) >= 6 and (na in nb or nb in na))
        or _sinonimo_compativel(str(a.get("nome") or ""), str(b.get("nome") or ""))
    )
    if not nomes_compativeis:
        return False

    raio_efetivo = max(raio_metros, 500.0) if (_eh_grande_equipamento(a) or _eh_grande_equipamento(b)) else raio_metros
    lat_a, lng_a = a.get("lat"), a.get("lng")
    lat_b, lng_b = b.get("lat"), b.get("lng")
    if all(isinstance(v, (int, float)) for v in (lat_a, lng_a, lat_b, lng_b)):
        if distancia_metros(float(lat_a), float(lng_a), float(lat_b), float(lng_b)) <= raio_efetivo:
            return True
        prec_a = str(a.get("coord_precisao") or "desconhecida")
        prec_b = str(b.get("coord_precisao") or "desconhecida")
        if prec_a in ("exata", "geocodificada") and prec_b in ("exata", "geocodificada"):
            return False

    ra_a = _sem_acento(str(a.get("regiao_administrativa") or ""))
    ra_b = _sem_acento(str(b.get("regiao_administrativa") or ""))
    return bool(ra_a and ra_b and ra_a == ra_b)


def mesclar_entidades(principal: dict[str, Any], secundario: dict[str, Any]) -> dict[str, Any]:
    """Mescla dois registros da mesma entidade mantendo coordenadas mais precisas e unindo vibes/fontes."""
    if _rank_qualidade_registro(secundario) > _rank_qualidade_registro(principal):
        principal, secundario = secundario, principal

    combinado = dict(principal)
    vibes = list(dict.fromkeys(list(principal.get("vibes") or []) + list(secundario.get("vibes") or [])))
    if vibes:
        combinado["vibes"] = vibes

    fontes_extras = list(principal.get("fontes_secundarias") or [])
    url_sec = secundario.get("fonte_url") or secundario.get("tiktok_url")
    if url_sec and url_sec != (combinado.get("fonte_url") or combinado.get("tiktok_url")) and url_sec not in fontes_extras:
        fontes_extras.append(url_sec)
    if fontes_extras:
        combinado["fontes_secundarias"] = fontes_extras

    if not combinado.get("horarios") and secundario.get("horarios"):
        combinado["horarios"] = secundario["horarios"]
    if "_pontuacao" in principal or "_pontuacao" in secundario:
        combinado["_pontuacao"] = max(
            float(principal.get("_pontuacao", -1.0)),
            float(secundario.get("_pontuacao", -1.0)),
        )
    return combinado


def deduplicar_lugares(lugares: list[dict[str, Any]], raio_metros: float = 100.0) -> list[dict[str, Any]]:
    """Remove duplicatas por `place_id` oficial ou proximidade geográfica + nome normalizado."""
    unicos: list[dict[str, Any]] = []
    for item in lugares:
        mesclou = False
        for idx, existente in enumerate(unicos):
            if sao_mesma_entidade(existente, item, raio_metros=raio_metros):
                unicos[idx] = mesclar_entidades(existente, item)
                mesclou = True
                break
        if not mesclou:
            unicos.append(dict(item))
    return unicos
