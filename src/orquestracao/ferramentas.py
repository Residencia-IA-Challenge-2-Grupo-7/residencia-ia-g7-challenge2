"""Ferramentas que os agentes chamam: a busca da Pesquisa, o documento que um LLM pode ler e a conferência do
trecho literal. Tudo em código, sem LLM (RNF-04).

`buscar` recebe a `Consulta` que o agente de Pesquisa escreveu (subconjunto da `ConsultaBusca` do ADR 0007, sem
teto em reais) e devolve os lugares da base oficial com a pontuação. Não aplica o limiar de aderência do guardrail
1b: numa sala o grupo sempre precisa de candidatos (caso golden_06 da semana 3).
"""
from __future__ import annotations

import os
import re

from src.orquestracao.contratos import Consulta
from src.db.supabase_client import SupabaseClient, filtrar_lugares_abertos_local
from src.interpretador.numeros import canon
from src.rag.taxonomia import TIPOS_DA_BASE, deduplicar_lugares
from src.salas import integracoes as integ
from src.salas.sugestoes import TERMOS_RESTRICAO
from src.rag.busca_lexica import calcular_similaridade_leticia
from src.telemetria.metricas_operacionais import metricas_operacionais

CAMPOS_LEGIVEIS = ("nome", "tipo_de_role", "regiao_administrativa", "vibes", "resumo_sensorial")

TIPO_PARA_MACRO: dict[str, tuple[str, ...]] = {
    "Ao Ar Livre / Parque": ("natureza", "turismo"),
    "Esporte / Lazer Ativo": ("esporte",),
    "Arte / Cultura": ("arte_cultura",),
    "Turismo / Patrimônio": ("turismo",),
    "Experiência / Evento": ("arte_cultura", "turismo"),
}

TIPO_ROLE_PARA_MACRO: dict[str, tuple[str, ...]] = {
    "ar_livre_gratuito": ("esporte", "natureza", "turismo"),
    "local_evento": ("arte_cultura", "turismo"),
}


def id_lugar(lugar: dict) -> str:
    """Identificador único unificado entre base curada (`id` / `video_id`) e base aberta (`id`)."""
    return str(lugar.get("id") or lugar.get("video_id") or "")


def documento(lugar: dict) -> dict:
    """O que um agente LLM pode ler de um lugar: sem preço, horário e endereço (esses vão por código) e sem a
    legenda e a transcrição originais do vídeo, que são texto de terceiros e longas."""
    return {"id": id_lugar(lugar), "nome": lugar.get("nome", ""), "tipo": lugar.get("tipo_de_role", ""),
            "regiao_do_lugar": lugar.get("regiao_administrativa", ""), "vibes": list(lugar.get("vibes") or []),
            "descricao": lugar.get("resumo_sensorial") or ""}


def _texto_legivel(lugar: dict) -> str:
    return canon(" ".join(str(lugar.get(k) or "") if k != "vibes" else " ".join(lugar.get("vibes") or [])
                          for k in CAMPOS_LEGIVEIS))


def conferir_trecho(trecho: str, lugar: dict) -> bool:
    """O trecho citado está, literalmente (sem acento e caixa), no documento que o agente recebeu?"""
    t = canon(trecho or "").strip(" .\"'")
    return len(t) >= 4 and t in _texto_legivel(lugar)


def _cumpre(lugar: dict, restricao: str) -> bool:
    rx = TERMOS_RESTRICAO.get(restricao)
    return bool(rx and re.search(rx, canon(" ".join(str(lugar.get(k) or "") for k in
                                                    ("nome", "resumo_sensorial", "legenda_original")))))


def buscar(consulta: Consulta, lugares: list[dict], *, busca: str = "lexica", k: int = 12,
           sessao=None) -> tuple[list[dict], dict]:
    """(lugares ordenados, metadados da busca). `busca`: "lexica" ou "vetorial" (cai para a léxica sem chave,
    em modo offline ou em falha/timeout da OpenRouter, ADR 0012)."""
    meta = {"busca": "lexica", "embedding_ms": 0.0, "custo_usd": 0.0, "erro": None}
    base = list(lugares)
    if consulta.tipos_role:
        tipos = set().union(*(TIPOS_DA_BASE[t] for t in consulta.tipos_role))
        filtrados = [l for l in base if l.get("tipo_de_role") in tipos]
        base = filtrados if len(filtrados) >= 3 else base  # filtro que esvazia a busca vira preferência
    if consulta.ras:
        na_ra = [l for l in base if integ.ra_do_lugar(l) in set(consulta.ras)]
        base = na_ra if na_ra else base

    cos = None
    if busca == "vetorial":
        try:
            from src.rag.busca_vetorial import similaridades
            cos, m = similaridades(consulta.texto, sessao=sessao)
            meta.update(embedding_ms=m.get("latencia_ms", 0.0), custo_usd=m.get("custo_usd", 0.0), erro=m.get("erro"))
            if cos is not None:
                meta["busca"] = "vetorial"
        except Exception as exc:
            meta["erro"] = f"falha vetorial: {type(exc).__name__}"

    metricas_operacionais.registrar_busca_rag(
        busca_solicitada=busca,
        busca_executada=meta["busca"],
        custo_usd=float(meta.get("custo_usd") or 0.0),
    )

    def nota(l: dict) -> float:
        lid = id_lugar(l)
        n = cos.get(lid, 0.0) if cos is not None else calcular_similaridade_leticia(consulta.texto, l)
        return n + 0.1 * sum(_cumpre(l, r) for r in consulta.exigir)

    ordem = sorted(base, key=lambda l: -nota(l))[:k]
    return [{**documento(l), "pontuacao": round(nota(l), 4)} for l in ordem], meta


_RE_TERMOS_MACRO_ABERTA: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("natureza", re.compile(r"\b(?:parques?|trilhas?|cachoeiras?|ecologic[oa]s?|ar\s+livre)\b")),
    ("esporte", re.compile(
        r"\b(?:esportes?|esportiv[oa]s?|corridas?|ciclismo|ciclovias?|centros?\s+olimpicos?|vilas?\s+olimpicas?|"
        r"quadras?\s+(?:esportivas?|poliesportivas?|de\s+areia|de\s+esportes?|publicas?)|skate|eixao\s+do\s+lazer)\b"
    )),
    ("arte_cultura", re.compile(r"\b(?:museus?|teatros?|cultura|cultural|bibliotecas?|galerias?|exposic(?:ao|oes)|ccbb|caixa\s+cultural)\b")),
    ("turismo", re.compile(r"\b(?:turismo|turistic[oa]s?|mirantes?|monumentos?|patrimonios?|catedral|congresso\s+nacional|pontao|praca\s+dos\s+tres\s+poderes)\b")),
)


def _macro_categorias_da_consulta(consulta: Consulta, grupo: dict | None = None) -> list[str]:
    macros: list[str] = []
    if consulta.tipos_role:
        for tr in consulta.tipos_role:
            for m in TIPO_ROLE_PARA_MACRO.get(tr, ()):
                if m not in macros:
                    macros.append(m)
        if not macros:
            # Consulta explicitamente restrita a gastronomia/vida noturna (`comer_beber`)
            return []
        # Refina pelas macro-categorias específicas do grupo quando compatíveis com os tipos_role pedidos
        macros_grupo = [
            m for tipo in (grupo or {}).get("tipos") or []
            for m in TIPO_PARA_MACRO.get(tipo, ())
            if m in macros
        ]
        if macros_grupo:
            return list(dict.fromkeys(macros_grupo))
        return macros
    for tipo in (grupo or {}).get("tipos") or []:
        for m in TIPO_PARA_MACRO.get(tipo, ()):
            if m not in macros:
                macros.append(m)
    if macros:
        return macros
    texto_c = canon(consulta.texto)
    for macro, rx in _RE_TERMOS_MACRO_ABERTA:
        if rx.search(texto_c) and macro not in macros:
            macros.append(macro)
    return macros


def buscar_base_aberta(
    consulta: Consulta,
    *,
    grupo: dict | None = None,
    lugares_abertos: list[dict] | None = None,
    db_client: SupabaseClient | None = None,
    k: int = 12,
) -> list[dict]:
    """Consulta estruturada da base aberta oficial (GDF/IBRAM/SECEC/SETUR/OSM) separada do RAG vetorial."""
    macros = _macro_categorias_da_consulta(consulta, grupo)
    if not macros:
        # Gastronomia, vida noturna e buscas por vibe permanecem atendidas pelo RAG curado (TikTok)
        return []
    texto_c = canon(consulta.texto)
    vibes_g = set((grupo or {}).get("vibes") or [])
    gratuito = True if ("Baratinho" in vibes_g or "gratuito" in texto_c or "de graca" in texto_c) else None
    ras = list(consulta.ras) if consulta.ras else None

    if lugares_abertos is not None:
        candidatos = filtrar_lugares_abertos_local(
            registros=lugares_abertos,
            ras=ras,
            macro_categorias=macros,
            gratuito=gratuito,
            limite=max(k * 4, 50),
        )
        if not candidatos and ras:
            candidatos = filtrar_lugares_abertos_local(
                registros=lugares_abertos,
                ras=None,
                macro_categorias=macros,
                gratuito=gratuito,
                limite=max(k * 4, 50),
            )
        return candidatos

    if db_client is None and not os.environ.get("DATABASE_URL"):
        candidatos = filtrar_lugares_abertos_local(
            ras=ras,
            macro_categorias=macros,
            gratuito=gratuito,
            limite=max(k * 4, 50),
        )
        if not candidatos and ras:
            candidatos = filtrar_lugares_abertos_local(
                ras=None,
                macro_categorias=macros,
                gratuito=gratuito,
                limite=max(k * 4, 50),
            )
        return candidatos

    cli = db_client
    deve_fechar = False
    if cli is None:
        try:
            cli = SupabaseClient()
            deve_fechar = True
        except Exception:
            candidatos = filtrar_lugares_abertos_local(
                ras=ras,
                macro_categorias=macros,
                gratuito=gratuito,
                limite=max(k * 4, 50),
            )
            if not candidatos and ras:
                candidatos = filtrar_lugares_abertos_local(
                    ras=None,
                    macro_categorias=macros,
                    gratuito=gratuito,
                    limite=max(k * 4, 50),
                )
            return candidatos
    try:
        candidatos = cli.buscar_lugares_abertos(
            ras=ras,
            macro_categorias=macros,
            gratuito=gratuito,
            limite=max(k * 4, 50),
        )
        if not candidatos and ras:
            candidatos = cli.buscar_lugares_abertos(
                ras=None,
                macro_categorias=macros,
                gratuito=gratuito,
                limite=max(k * 4, 50),
            )
        return candidatos
    finally:
        if deve_fechar and cli is not None:
            cli.fechar()


def combinar_candidatos_rag_e_aberta(
    rag_lugares: list[dict],
    abertos_lugares: list[dict],
    *,
    raio_metros: float = 100.0,
) -> list[dict]:
    """Une candidatos do RAG e da base aberta aplicando deduplicação e ID único."""
    combinados = []
    for item in list(rag_lugares) + list(abertos_lugares):
        copia = dict(item)
        lid = id_lugar(copia)
        if lid:
            copia["id"] = lid
        combinados.append(copia)
    return deduplicar_lugares(combinados, raio_metros=raio_metros)
