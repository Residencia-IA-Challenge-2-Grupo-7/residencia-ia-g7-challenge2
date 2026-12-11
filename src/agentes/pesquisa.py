"""Agente 1 — Pesquisa (LLM + ferramenta de busca).

Duas etapas, cada uma com uma chamada ao LLM e o prompt `prompts/pesquisa.md`:

1. **planejar:** a partir do perfil anônimo do grupo (e do pedido da Validação, na volta), escreve de 1 a 3
   consultas; o código roda `ferramentas.buscar` em cada uma;
2. **selecionar:** lê os documentos trazidos e escolhe de 8 a 10 candidatos, cada um com motivo e trecho literal,
   que o código confere (`ferramentas.conferir_trecho`).

Sem chave da OpenRouter, ou se o LLM falhar, as consultas e a seleção saem por regras (reserva), para o grafo nunca
parar (RNF-15).

Interface da issue #70:

- `buscar_lugares_rag(query, categorias)`: a ferramenta determinística, sobre a base oficial de 289 lugares (ADR 0008)
  e a busca do RAG (léxica ou vetorial, ADR 0012);
- `executar_agente_pesquisa(perfil_grupo, feedback_validacao=None)`: o agente inteiro, com a saída
  `{fonte_id, nome, tipo, motivo, trecho_citado}` por candidato.

Por que o LLM não chama a ferramenta por *tool calling* nativo: ele escreve até 3 consultas numa resposta só, com
JSON Schema estrito, e o código as executa. É a mesma ferramenta com uma chamada de LLM a menos por rodada (RNF-14)
e sem o modelo decidir quantas vezes buscar.

A entrada é validada: o perfil do grupo pelo esquema `PreferenciasGrupo` e o retorno da Validação pelo
`PedidoNovaBusca`, que só tem contagens. Chave a mais (um teto, um texto livre) é erro antes de chegar ao LLM (RNF-02).
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os

import requests

from src.orquestracao import ferramentas
from src.orquestracao.contratos import Candidato, Consulta, SaidaPlanejar, SaidaSelecionar, TipoRole, esquema_estrito
from src.orquestracao.estado import PedidoNovaBusca, PreferenciasGrupo
from src.orquestracao.llm import ClienteLLM, ErroLLM, embrulhar, modo_offline, prompt_com_cliente
from src.db.supabase_client import SupabaseClient
from src.interpretador.lugares import ras_validas
from src.rag.taxonomia import PARA_TIPO_ROLE, classificar_taxonomia
from src.salas import integracoes as integ

CATEGORIAS = frozenset(TipoRole.__args__)  # comer_beber, ar_livre_gratuito, local_evento
MAX_DOCUMENTOS = 20
MAX_CANDIDATOS = 10
GRUPO_VAZIO = {"tamanho": 1, "tipos": [], "tipos_pedidos": {}, "vibes": [], "evitar": [], "restricoes": [],
               "trechos_pedido": [], "janela": None}


def _consultas_por_regras(grupo: dict, pedido: dict | None) -> list[Consulta]:
    tipos = sorted({PARA_TIPO_ROLE[t] for t in grupo["tipos"] if t in PARA_TIPO_ROLE})
    vibes = " ".join(v.split(" / ")[0].lower() for v in grupo["vibes"][:3])
    nomes_tipos = " ".join(t.split(" / ")[0].lower() for t in grupo["tipos"][:3])
    texto = (f"{nomes_tipos} {vibes}".strip() or "rolê com amigos")
    consultas = [Consulta(texto=texto, tipos_role=tipos, exigir=grupo["restricoes"], ras=[])]
    if pedido and pedido.get("vetos", {}).get("orcamento"):
        consultas.append(Consulta(texto="lugar barato baratinho", tipos_role=[], exigir=grupo["restricoes"], ras=[]))
    if pedido and pedido.get("vetos", {}).get("horario"):
        consultas.append(Consulta(texto=f"{vibes} aberto todos os dias", tipos_role=[], exigir=[], ras=[]))
    return consultas[:3]


def _mensagem(etapa: str, grupo: dict, pedido: dict | None, extra: str = "") -> str:
    partes = [f"Etapa: {etapa}", embrulhar("perfil_anonimo_do_grupo", grupo)]
    if pedido:  # gerado por código (contagens), não é dado de usuário
        partes.append("Pedido da Validação (gerado pelo sistema): " + json.dumps(pedido, ensure_ascii=False))
    if extra:
        partes.append(extra)
    return "\n\n".join(partes)


def _resolver_busca(busca: str | None, cliente: ClienteLLM | None = None) -> str:
    """Resolve o modo de busca ('vetorial' ou 'lexica') para o agente de Pesquisa.

    Por padrão (`busca=None`), utiliza busca RAG vetorial (`src/rag/busca_vetorial.py`) quando o cliente está
    online com sessão HTTP real e fora do modo OFFLINE=1; em modo offline ou com sessão mockada em testes sem
    rede, usa busca léxica. Se `busca='vetorial'` for solicitado explicitamente e a OpenRouter falhar/expirar
    (ou `OFFLINE=1`), `ferramentas.buscar` aplica o fallback determinístico para léxica.
    """
    if busca is not None:
        normalizada = str(busca).strip().lower()
        if normalizada != "vetorial":
            return "lexica"
        if cliente is not None and cliente.offline:
            return "lexica"
        return "vetorial"
    if modo_offline():
        return "lexica"
    if cliente is not None:
        if cliente.offline or not cliente.disponivel or not isinstance(cliente.sessao, requests.Session):
            return "lexica"
    return "vetorial"


def pesquisar(grupo: dict, pedido: dict | None, lugares: list[dict], cliente: ClienteLLM, *,
              busca: str | None = None, excluir: set[str] = frozenset(),
              incluir_base_aberta: bool = False, lugares_abertos: list[dict] | None = None) -> dict:
    """-> {candidatos, observacao, consultas, usou_llm, descartados, buscas, documentos}. `grupo` e `pedido` são
    validados (PreferenciasGrupo e PedidoNovaBusca): nada além de perfil anônimo e contagens vai ao LLM."""
    grupo = PreferenciasGrupo.model_validate(grupo).model_dump()
    pedido = PedidoNovaBusca.model_validate(pedido).model_dump() if pedido else None
    if lugares_abertos is not None:
        incluir_base_aberta = True
    busca_efetiva = _resolver_busca(busca, cliente)
    sistema, prompt_pesquisa = prompt_com_cliente("pesquisa")
    planejou_com_llm = False   # as consultas vieram do LLM
    usou_llm = False           # a seleção final veio do LLM (revisão do #80: reserva por regras não conta)
    # 1. planejar
    consultas: list[Consulta] = []
    if cliente.disponivel:
        try:
            bruto = cliente.json("pesquisa_planejar", sistema, _mensagem("planejar", grupo, pedido),
                                 esquema_estrito(SaidaPlanejar), max_tokens=600, prompt_obj=prompt_pesquisa)
            validas = set(ras_validas())
            consultas = [c.model_copy(update={"ras": [r for r in c.ras if r in validas]})
                         for c in SaidaPlanejar.model_validate(bruto).consultas]
            planejou_com_llm = True
        except (ErroLLM, ValueError):
            consultas = []
    consultas = consultas or _consultas_por_regras(grupo, pedido)

    # 2. ferramenta de busca (RAG curado + Base Aberta separados na busca, unidos antes da seleção)
    achados: dict[str, dict] = {}
    buscas = []
    por_id = {ferramentas.id_lugar(l): l for l in lugares if ferramentas.id_lugar(l)}
    db_client = None
    if incluir_base_aberta and lugares_abertos is None and os.environ.get("DATABASE_URL"):
        try:
            db_client = SupabaseClient()
        except Exception:
            db_client = None
    try:
        if busca_efetiva == "vetorial" and len(consultas) > 1:
            with ThreadPoolExecutor(max_workers=len(consultas)) as pool:
                resultados_rag = list(
                    pool.map(lambda c: ferramentas.buscar(c, lugares, busca=busca_efetiva), consultas)
                )
        else:
            resultados_rag = [ferramentas.buscar(c, lugares, busca=busca_efetiva) for c in consultas]

        for c, (itens, meta) in zip(consultas, resultados_rag):
            trouxe_aberta = 0
            if incluir_base_aberta:
                abertos_raw = ferramentas.buscar_base_aberta(
                    c, grupo=grupo, lugares_abertos=lugares_abertos, db_client=db_client
                )
                if abertos_raw:
                    itens_abertos, _ = ferramentas.buscar(c, abertos_raw, busca="lexica")
                    trouxe_aberta = len(itens_abertos)
                    for l in abertos_raw:
                        lid = ferramentas.id_lugar(l)
                        if lid:
                            por_id[lid] = l
                    rag_raw = [{**por_id[it["id"]], "_pontuacao": it["pontuacao"]} for it in itens if it["id"] in por_id]
                    ab_raw = [{**por_id[it["id"]], "_pontuacao": it["pontuacao"]} for it in itens_abertos if it["id"] in por_id]
                    dedup = ferramentas.combinar_candidatos_rag_e_aberta(rag_raw, ab_raw)
                    itens = []
                    for l in dedup:
                        lid = ferramentas.id_lugar(l)
                        if not lid:
                            continue
                        nota_max = float(l.pop("_pontuacao", 0.0))
                        por_id[lid] = l
                        itens.append({**ferramentas.documento(l), "pontuacao": round(nota_max, 4)})
            buscas.append({"consulta": c.texto, "tipos_role": c.tipos_role, **meta,
                           "trouxe": len(itens), "trouxe_base_aberta": trouxe_aberta})
            for it in itens:
                if it["id"] not in excluir and it["pontuacao"] > achados.get(it["id"], {}).get("pontuacao", -1):
                    achados[it["id"]] = it
    finally:
        if db_client is not None:
            db_client.fechar()
    documentos = sorted(achados.values(), key=lambda d: -d["pontuacao"])[:MAX_DOCUMENTOS]
    distribuicao_fonte_tipo = dict(Counter(
        (por_id.get(d["id"], {}).get("fonte_tipo") or "tiktok") for d in documentos
    ))

    def _macro_doc(doc_id: str) -> str:
        reg = por_id.get(doc_id, {})
        if reg.get("macro_categoria"):
            return str(reg["macro_categoria"])
        if reg.get("tipo_de_role") or reg.get("nome"):
            return classificar_taxonomia(
                str(reg.get("tipo_de_role") or ""),
                str(reg.get("nome") or ""),
                str(reg.get("resumo_sensorial") or ""),
            )[0]
        return "desconhecida"

    distribuicao_macro_categoria = dict(Counter(_macro_doc(d["id"]) for d in documentos))

    # 3. selecionar
    candidatos: list[Candidato] = []
    observacao = ""
    descartados = 0
    if cliente.disponivel and documentos:
        docs_llm = [{k: v for k, v in d.items() if k != "pontuacao"} for d in documentos]
        try:
            bruto = cliente.json("pesquisa_selecionar", sistema,
                                 _mensagem("selecionar", grupo, pedido, embrulhar("documentos_da_base", docs_llm)),
                                 esquema_estrito(SaidaSelecionar), max_tokens=1800, prompt_obj=prompt_pesquisa)
            saida = SaidaSelecionar.model_validate(bruto)
            ids_docs = {d["id"] for d in documentos}
            vistos = set()
            for c in saida.candidatos:
                if c.id in ids_docs and c.id not in vistos and ferramentas.conferir_trecho(c.trecho, por_id[c.id]):
                    candidatos.append(c)
                    vistos.add(c.id)
                else:
                    descartados += 1
            observacao = saida.observacao
            usou_llm = bool(candidatos)
        except (ErroLLM, ValueError):
            candidatos = []
    if len(candidatos) < 3:  # reserva: os mais bem pontuados da busca
        # Até o máximo, como o LLM pode: com a base já triada (#189), cada vaga a mais é uma chance de cartão sem
        # precisar de outra volta da Pesquisa.
        ja = {c.id for c in candidatos}
        for d in documentos:
            if len(candidatos) >= MAX_CANDIDATOS:
                break
            if d["id"] not in ja:
                tipo = d["tipo"].split(" / ")[0].lower() or "lugar"
                candidatos.append(Candidato(id=d["id"], trecho=d["nome"],
                                            motivo=f"{tipo.capitalize()} entre os mais próximos do pedido do grupo."))
    return {"candidatos": [c.model_dump() for c in candidatos[:MAX_CANDIDATOS]], "observacao": observacao,
            "consultas": [c.model_dump() for c in consultas], "usou_llm": usou_llm,
            "planejou_com_llm": planejou_com_llm, "descartados": descartados,
            "buscas": buscas, "documentos": {d["id"]: d for d in documentos},
            "distribuicao_fonte_tipo": distribuicao_fonte_tipo,
            "distribuicao_macro_categoria": distribuicao_macro_categoria,
            "lugares_recuperados": {d["id"]: por_id[d["id"]] for d in documentos if d["id"] in por_id}}


# ------------------------------------------------------------------ interface da issue #70

def _categorias(categorias) -> list[str]:
    """Aceita as categorias da ferramenta (comer_beber...) ou os tipos da base ("Bar / Boteco / Pub"...)."""
    saida = []
    for c in categorias or []:
        cat = PARA_TIPO_ROLE.get(c, c)
        if cat not in CATEGORIAS:
            raise ValueError(f"categoria desconhecida: {c!r}; use {sorted(CATEGORIAS)} ou um tipo da base")
        if cat not in saida:
            saida.append(cat)
    return saida


def buscar_lugares_rag(query: str, categorias: list[str] | None = None, *, exigir: list[str] | None = None,
                       ras: list[str] | None = None, lugares: list[dict] | None = None, busca: str = "lexica",
                       k: int = 12) -> list[dict]:
    """Ferramenta determinística da Pesquisa: os `k` lugares da base oficial que mais combinam com `query`, já no
    formato que um LLM pode ler (id, nome, tipo, região do lugar, vibes, descrição e pontuação; sem preço, horário
    nem endereço). `categorias`: comer_beber, ar_livre_gratuito, local_evento (vazio = todas)."""
    consulta = Consulta(texto=query, tipos_role=_categorias(categorias), exigir=list(exigir or []),
                        ras=list(ras or []))
    base = list(lugares) if lugares is not None else list(integ.carregar_lugares())
    itens, _ = ferramentas.buscar(consulta, base, busca=busca, k=k)
    return itens


def executar_agente_pesquisa(perfil_grupo: dict, feedback_validacao: dict | None = None, *,
                             cliente: ClienteLLM | None = None, lugares: list[dict] | None = None,
                             busca: str | None = None, excluir: set[str] | frozenset[str] = frozenset(),
                             incluir_base_aberta: bool | None = None,
                             lugares_abertos: list[dict] | None = None) -> list[dict]:
    """O agente de Pesquisa (issue #70): de 8 a 10 candidatos da base, cada um com o trecho literal do documento
    que sustenta o motivo, conferido em código.

    `perfil_grupo`: o perfil anônimo do grupo (`PreferenciasGrupo`; campos ausentes ficam vazios).
    `feedback_validacao`: na volta da Validação, `{faltam, vetos: {motivo: contagem}, ja_vistos}`.
    `excluir`: ids que já foram julgados nas voltas anteriores. Sem `cliente`, usa a OpenRouter do .env; sem chave,
    tudo sai por regras."""
    cliente = cliente or ClienteLLM()
    usar_aberta = (lugares is None or lugares_abertos is not None) if incluir_base_aberta is None else incluir_base_aberta
    base = list(lugares) if lugares is not None else list(integ.carregar_lugares())
    r = pesquisar({**GRUPO_VAZIO, **perfil_grupo}, feedback_validacao, base, cliente, busca=busca,
                  excluir=set(excluir), incluir_base_aberta=usar_aberta, lugares_abertos=lugares_abertos)
    docs = r["documentos"]
    return [{"fonte_id": c["id"], "nome": docs[c["id"]]["nome"], "tipo": docs[c["id"]]["tipo"],
             "motivo": c["motivo"], "trecho_citado": c["trecho"]} for c in r["candidatos"]]
