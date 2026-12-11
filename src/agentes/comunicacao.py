"""Agente 4: Síntese e Comunicação (Issues #69, #71 e #130; ADR 0015).

Persona: 'Anfitrião de Brasília'.
Responsabilidades:
1. Monta fatos agregados de grupo (`montar_fatos`) exclusivamente para os candidatos aprovados pela Validação
   (no máximo 4 cartões A..D), sem números ou dados individuais de membros (RNF-02);
2. Invoca o LLM com o prompt do Anfitrião e saída estrita em JSON (`SaidaComunicacao`: `titulo`,
   `resumo_acesso`, `por_que_combina`), suportando reescrita seletiva dos cartões reprovados (`escrever`);
3. Fornece reserva determinística sem LLM e sem números (`texto_reserva`), incluindo lembrete RNF-16 para bares;
4. Valida texto em código (`texto_conforme_regras`) e esquema estrito de cartão final (`CartaoSugestaoValidado`,
   `extra='forbid'`, RF-06, RNF-02, RNF-03, RNF-04).
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.orquestracao.contratos import SaidaComunicacao, esquema_estrito
from src.orquestracao.llm import ClienteLLM, ErroLLM, embrulhar, prompt_com_cliente

LIMITE_MAXIMO_CARTOES = 4
# Campos de `montar_fatos` que podem ir à telemetria (#188): só evidência
# pública da base — sem motivo_da_pesquisa (texto livre de LLM) nem sinais.
_CAMPOS_TELEMETRIA_FATOS = (
    "id", "nome", "tipo", "ra_do_lugar", "trechos_do_documento", "vibes", "horario_situacao",
)
PIOR_TRAJETO_EQUILIBRADO_MIN = 45
DIFERENCA_EQUILIBRADA_MIN = 30


# ------------------------------------------------------------------ Pydantic Card Schema (Strict)
class FaixaGasto(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min: str
    max: str


class CartaoSugestaoValidado(BaseModel):
    """Esquema Pydantic para validação estrita dos cartões finais (RF-06, RNF-03, RNF-04, RNF-02)."""
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., description="Letra do cartão (A, B, C, D)")
    posicao: int = Field(..., ge=1, le=4, description="Posição no ranking (1 a 4)")
    lugar_id: str = Field(..., description="ID oficial do local na base 2FA")
    nome: str = Field(..., description="Nome oficial do estabelecimento")
    tipo: str = Field(..., description="Tipo de rolê (ex: Bar, Gastronomia, Café)")
    ra: str | None = Field(default=None, description="Região Administrativa oficial")
    regiao_administrativa: str = Field(..., description="Nome da RA formatado")
    endereco: str = Field(..., description="Endereço oficial completo")
    inicio: str | None = Field(default=None, description="Data/hora de início em ISO-8601 ou não informada")
    fim: str | None = Field(default=None, description="Data/hora de fim em ISO-8601 ou não informada")
    horario: str = Field(..., description="Texto legível do horário")
    horario_situacao: str = Field(..., description="Situação factual: aberto, provavel ou incerto")
    quantos_podem: str = Field(..., description="Contagem pública de confirmação")
    consumo_estimado_rs: str = Field(..., description="Consumo médio estimado por pessoa em R$")
    custo_medio_rs: float | None = Field(default=None, description="Consumo médio estimado por pessoa em R$ (numérico)")
    faixa_gasto_rs: FaixaGasto | dict[str, str] = Field(..., description="Faixa estimada incluindo transporte")
    tempo_medio_chegada_min: int | None = Field(default=None, description="Média de trajeto em minutos")
    tempo_maximo_chegada_min: int | None = Field(default=None, description="Pior trajeto em minutos")
    nota_justica: float = Field(..., description="Nota da Menor Miséria (0 a 100)")
    pontuacao: float = Field(default=0.0, description="Pontuação composta do ranking")
    explicacao: str = Field(..., description="Explicação consolidada para a votação")
    tiktok_url: str | None = Field(default=None, description="Link do vídeo TikTok 2FA (só TikTok real, issue #221)")
    # Populado ao validar os cartões do grafo: `Sugestao.publico()` expõe a
    # fonte verificável em `fonte_url` (qualquer origem) e em `tiktok_url`
    # só quando é TikTok real (#221) — o grafo guarda a fonte no campo
    # persistido `tiktok_url` da `Sugestao` e o `publico()` a deriva daí.
    fonte_url: str | None = Field(default=None, description="URL pública verificável da fonte (TikTok ou oficial/OSM)")
    fonte: str = Field(..., description="Crédito e data da fonte 2FA")
    fonte_tipo: str = Field(default="tiktok", description="Tipo da fonte de origem (tiktok, gdf, ibram, secec, setur, osm)")
    vibes: list[str] = Field(default_factory=list, description="Lista de vibes e etiquetas")
    titulo: str = Field(..., description="Título acolhedor gerado pelo Anfitrião")
    resumo_acesso: str = Field(..., description="Resumo de acesso gerado pelo Anfitrião")
    por_que_combina: str = Field(..., description="Motivo de afinidade gerado pelo Anfitrião")
    texto_por: Literal[
        "agente_comunicacao", "reserva_por_regras", "fallback_deterministico", "motor_deterministico"
    ] = Field(
        default="reserva_por_regras",
        description="Quem escreveu o texto do cartão: o LLM da Comunicação, a reserva por regras ou o fallback determinístico")


# ------------------------------------------------------------------ Validação de Texto em Código
def texto_conforme_regras(texto: str) -> bool:
    """Valida em código se o texto gerado respeita RNF-02 e RNF-04:

    - Zero algarismos ou números;
    - Zero menção a moedas ('R$', 'reais'), minutos ('min') ou distâncias ('km');
    - Zero menção a pontos de origem individuais ('quem vem de', 'sai de').
    """
    if not texto or not texto.strip():
        return False
    if re.search(r"\d", texto):
        return False
    if re.search(r"(?:r\$|\b(?:reais|min|minuto|minutos|km|quilometro|quilometros)\b)", texto, re.IGNORECASE):
        return False
    if re.search(r"(quem vem de|pra quem sai de|quem sai de|vindo de|saindo de)", texto, re.IGNORECASE):
        return False
    return True


# ------------------------------------------------------------------ Comunicação usada pelo grafo LangGraph
def montar_fatos(
    aprovados: list[str],
    ranking: list[dict],
    candidatos: list[dict],
    documentos: dict[str, dict],
    teto_aplicado: bool,
) -> list[dict]:
    """Fatos de grupo por cartão (A, B, C, D), sem números nem dados individuais de membros."""
    rank = {r["id"]: r for r in ranking}
    cand = {c["id"]: c for c in candidatos}
    fatos = []
    for letra, lid in zip("ABCD"[:LIMITE_MAXIMO_CARTOES], aprovados):
        r, c, d = rank[lid], cand.get(lid, {}), documentos.get(lid, {})
        equilibrada = (
            r["pior_trajeto_min"] is not None
            and r["pior_trajeto_min"] <= PIOR_TRAJETO_EQUILIBRADO_MIN
            and (r["diferenca_min"] or 0) <= DIFERENCA_EQUILIBRADA_MIN
        )
        fatos.append({
            "id": letra,
            "lugar_id": lid,
            "nome": r["nome"],
            "tipo": d.get("tipo", ""),
            "ra_do_lugar": r["ra_do_lugar"],
            "trechos_do_documento": [
                t[:240] for t in dict.fromkeys((c.get("trecho"), d.get("descricao", "")[:240])) if t
            ],
            "motivo_da_pesquisa": c.get("motivo", ""),
            "vibes": d.get("vibes", []),
            "horario_situacao": r["horario_situacao"],
            "sinais": {
                "chegada_equilibrada": equilibrada,
                "cabe_no_orcamento_do_grupo": teto_aplicado,
                "todos_podem_na_janela": _todos_podem(r["quantos_podem"]),
            },
        })
    return fatos


def _todos_podem(contagem: str) -> bool:
    m = re.match(r"(\d+) de (\d+)", contagem or "")
    return bool(m and m.group(1) == m.group(2))


def texto_reserva(f: dict, *, seguro: bool = False) -> dict:
    """Texto por regras, sem LLM e sem números. `seguro`: sem o motivo escrito pela Pesquisa (cartão reprovado)."""
    acesso = (
        "Fica no meio do caminho: ninguém precisa atravessar o DF para chegar."
        if f["sinais"]["chegada_equilibrada"]
        else "Confira no seu painel quanto tempo você leva para chegar."
    )
    tipo_principal = (f.get("tipo") or "rolê").split(" / ")[0]
    generico = f"Combina com o que o grupo pediu: {tipo_principal.lower()}."
    combina = (generico if seguro else (f.get("motivo_da_pesquisa") or generico)).strip()
    if combina and combina[-1] not in ".!?":
        combina += "."
    if f["sinais"]["cabe_no_orcamento_do_grupo"]:
        combina += " Cabe no orçamento do grupo."
    if f.get("horario_situacao") in ("provavel", "incerto"):
        combina += " Confirme o horário antes de ir."
    tipo_lower = (f.get("tipo") or "").lower()
    if re.search(r"\b(bar|pub|boteco|cervejaria|choperia)\b", tipo_lower):
        combina += " Lembrem-se de combinar a volta com carona ou transporte sem dirigir."
    return {"id": f["id"], "titulo": f["nome"][:60], "resumo_acesso": acesso, "por_que_combina": combina}


def escrever(
    fatos: list[dict],
    pedido_grupo: dict,
    cliente: ClienteLLM | None,
    correcoes: dict[str, list[str]] | None = None,
) -> dict:
    """-> {cartoes: [...], usou_llm}. `correcoes`: {letra: motivos da Validação} na reescrita."""
    if correcoes:  # na reescrita, só os cartões reprovados vão para o LLM e voltam (revisão do #80)
        fatos = [f for f in fatos if f["id"] in correcoes]
    if not fatos:
        return {"cartoes": [], "usou_llm": False}
    if cliente is not None and cliente.disponivel:
        fatos_llm = [{k: v for k, v in f.items() if k not in ("lugar_id",)} for f in fatos]
        mensagem = embrulhar("fatos_dos_cartoes", {"pedido_do_grupo": pedido_grupo, "cartoes": fatos_llm})
        if correcoes:
            mensagem += (
                "\n\nCorreções da Validação (geradas pelo sistema), reescreva só estes cartões: "
                + json.dumps(correcoes, ensure_ascii=False)
            )
        try:
            sistema_comunicacao, prompt_comunicacao = prompt_com_cliente("comunicacao")
            bruto = cliente.json(
                "comunicacao",
                sistema_comunicacao,
                mensagem,
                esquema_estrito(SaidaComunicacao),
                max_tokens=1500,
                prompt_obj=prompt_comunicacao,
                # Telemetria (#188): whitelist só com campos da base. O prompt
                # completo mistura o pedido do grupo (com trechos livres) e é
                # mascarado por inteiro no Langfuse; e o motivo_da_pesquisa é
                # texto livre de outro LLM — evidência é o trecho da base,
                # não a afirmação da Pesquisa. Ficam fora também os sinais.
                entrada_telemetria={"fatos_publicos": [
                    {k: f[k] for k in _CAMPOS_TELEMETRIA_FATOS if f.get(k) not in (None, "")}
                    for f in fatos_llm
                ]},
            )
            saida = SaidaComunicacao.model_validate(bruto)
            por_letra = {c.id: c.model_dump() for c in saida.cartoes}
            if all(f["id"] in por_letra for f in fatos):
                return {"cartoes": [por_letra[f["id"]] for f in fatos], "usou_llm": True}
        except (ErroLLM, ValueError):
            pass
    return {"cartoes": [texto_reserva(f) for f in fatos], "usou_llm": False}
