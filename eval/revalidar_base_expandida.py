"""Revalidação consolidada na base expandida (289 2FA + 79 oficiais DF) — Issue #163.

Reexecuta o Golden Dataset da Semana 3 (`data/golden_dataset_semana3.json`, 20 casos)
sobre a base atual pós-#128/#130/#142, sem sobrescrever os artefatos históricos da Semana 3,
avaliando 4 configurações RAG (sem LLM, léxica+LLM, vetorial+LLM e híbrida RRF+LLM) com o
Avaliador Híbrido (`src/telemetria/evals_semana3.py`, Juiz GLM 5.3 Flash — ADR 0014), além
de rodar o gate da base aberta oficial DF (`eval/gate_base_oficial.py`) e consultas de
recuperação cultural/esportiva/natureza sobre os 79 locais oficiais.

Uso:
    PYTHONPATH=. python eval/revalidar_base_expandida.py
    PYTHONPATH=. python eval/revalidar_base_expandida.py --saida eval/resultados/revalidacao-base-expandida-nova.json
"""
from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logging.getLogger("langfuse").setLevel(logging.CRITICAL)

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from eval.gate_base_oficial import avaliar_gate_amostral  # noqa: E402
from src.orquestracao.contratos import Consulta  # noqa: E402
from src.orquestracao.ferramentas import buscar_base_aberta  # noqa: E402
from src.rag import busca_vetorial, llm_pura, llm_rag  # noqa: E402
from src.rag.busca_lexica import carregar_base_oficial_leticia, simular_recuperacao_rag  # noqa: E402
from src.rag.comparador_ab import TOP_K, _executar_modo_b, _gabarito, carregar_golden  # noqa: E402
from src.telemetria.evals_semana3 import (  # noqa: E402
    MODELO_JUIZ_PADRAO,
    _calcular_scores_modo,
    calcular_metricas_busca,
    julgar_com_llm_judge,
    verificar_deterministico_rnf04,
)

SAIDA_JSON = RAIZ / "eval" / "resultados" / "revalidacao-base-expandida-2026-12-08.json"
DOLAR_BRL = llm_pura.COTACAO_USD_BRL

CONFIGS: tuple[dict[str, Any], ...] = (
    {"id": "3_rag_sem_llm_texto_fixo", "nome": "RAG sem LLM (léxica, texto fixo)", "busca": "lexica", "usa_llm": False},
    {"id": "4_rag_llm_busca_lexica", "nome": "RAG + LLM, busca léxica", "busca": "lexica", "usa_llm": True},
    {"id": "6_rag_llm_busca_vetorial", "nome": "RAG + LLM, busca vetorial", "busca": "vetorial", "usa_llm": True},
    {"id": "7_rag_llm_busca_hibrida", "nome": "RAG + LLM, busca híbrida (RRF)", "busca": "hibrida", "usa_llm": True},
)


def p50(vals: list[float]) -> float:
    return round(float(statistics.median(vals)), 2) if vals else 0.0


def p90(vals: list[float]) -> float:
    if not vals:
        return 0.0
    if len(vals) == 1:
        return round(float(vals[0]), 2)
    return round(float(statistics.quantiles(vals, n=10)[-1]), 2)


def _media(vals: list[float | None]) -> float | None:
    limpos = [float(v) for v in vals if v is not None]
    return round(sum(limpos) / len(limpos), 4) if limpos else None


def _extrair_trace_id(trace_url: str | None, fallback_id: str | None = None) -> str | None:
    if fallback_id and fallback_id != "trace-2fa-audit":
        return fallback_id
    if not trace_url:
        return None
    limpo = trace_url.rstrip("/")
    if "/traces/" in limpo:
        tid = limpo.rsplit("/", 1)[-1].strip()
        return tid or None
    return None


def _adaptar_rag_sem_llm(r_rag: dict[str, Any]) -> dict[str, Any]:
    """Converte a saída de `simular_recuperacao_rag` para o contrato de modo esperado pelo avaliador."""
    resposta = str(r_rag.get("resposta_ia") or "")
    roles = r_rag.get("roles_recuperados") or []
    fontes = llm_rag.formatar_fontes(roles, resposta)
    for f in fontes:
        f["citada"] = bool(f.get("nome") and f["nome"].lower() in resposta.lower())
    trace_url = r_rag.get("trace_url")
    trace_id = _extrair_trace_id(trace_url, r_rag.get("trace_id"))
    return {
        "resposta": resposta,
        "fontes_utilizadas": fontes,
        "latencia_ms": float(r_rag.get("latencia_ms") or 0.0),
        "tokens_total": 0,
        "tokens_raciocinio": 0,
        "custo_estimado_brl": 0.0,
        "modelo": "texto-fixo-sem-llm",
        "disponivel": True,
        "cache_hit": False,
        "erro": None,
        "raciocinio": None,
        "busca": "lexica",
        "guardrails": r_rag.get("guardrails") or {},
        "trace_id": trace_id,
        "trace_url": trace_url,
    }


def _rodar_caso(cfg: dict[str, Any], caso: dict[str, Any], base: list[dict[str, Any]]) -> dict[str, Any]:
    pergunta = caso["pergunta"]
    gabarito = _gabarito(caso)

    if not cfg["usa_llm"]:
        rec = simular_recuperacao_rag(pergunta, top_k=TOP_K)
        modo_res = _adaptar_rag_sem_llm(rec)
    else:
        modo_res = _executar_modo_b(
            pergunta,
            top_k=TOP_K,
            usar_cache=False,
            registrar=False,
            sessao=None,
            raciocinio="desligado",
            busca=cfg["busca"],
        )

    det = verificar_deterministico_rnf04(pergunta, gabarito, modo_res, base_2fa=base)
    juiz = julgar_com_llm_judge(pergunta, gabarito, modo_res, det, base_2fa=base)
    scores = _calcular_scores_modo(modo_res, det, juiz, gabarito=gabarito)
    metricas_busca = calcular_metricas_busca(gabarito, modo_res)
    custo_brl = float(modo_res.get("custo_estimado_brl") or 0.0)
    custo_usd = round(custo_brl / llm_pura.COTACAO_USD_BRL, 6) if custo_brl else 0.0
    return {
        "id": caso["id"],
        "categoria": caso["categoria"],
        "pergunta": pergunta,
        "gabarito": gabarito,
        "latencia_ms": float(modo_res.get("latencia_ms") or 0.0),
        "custo_usd": custo_usd,
        "custo_brl": custo_brl,
        "erro": modo_res.get("erro"),
        "guardrails": modo_res.get("guardrails", {}),
        "fontes_ids": [f.get("id") for f in (modo_res.get("fontes_utilizadas") or [])],
        "fontes_nomes": [f.get("nome") for f in (modo_res.get("fontes_utilizadas") or [])],
        "scores": scores,
        "metricas_busca": metricas_busca,
        "lugares_inventados": det.get("lugares_inventados", []),
        "juiz_resumo": juiz.get("resumo", ""),
        "juiz_contradicoes": [
            a for a in (juiz.get("afirmacoes") or []) if a.get("classificacao") == "contradiz_a_base" or a.get("veredito") == "contradiz a base"
        ],
        "resposta": modo_res.get("resposta", ""),
    }


def _agregar(cfg: dict[str, Any], resultados: list[dict[str, Any]]) -> dict[str, Any]:
    lat_s = [r["latencia_ms"] / 1000.0 for r in resultados]
    acertos_total = sum(1 for r in resultados if r["scores"].get("acerto_gabarito") == 1.0)
    casos_df = [r for r in resultados if r["categoria"] != "fora_de_escopo_df"]
    acertos_df = sum(1 for r in casos_df if r["scores"].get("acerto_gabarito") == 1.0)
    recalls = [r["metricas_busca"]["recall_at_k"] for r in casos_df if r["metricas_busca"].get("recall_at_k") is not None]
    mrrs = [r["metricas_busca"]["mrr"] for r in casos_df if r["metricas_busca"].get("mrr") is not None]
    ra_vals = [r["scores"]["precisao_geoespacial_ra"] for r in resultados if r["scores"].get("precisao_geoespacial_ra") is not None]
    inventados = sum(len(r["lugares_inventados"]) for r in resultados)
    casos_inventados = sum(1 for r in resultados if r["lugares_inventados"])
    acima_5s = sum(1 for s in lat_s if s > 5.0)
    custos_usd = [r["custo_usd"] for r in resultados]
    custos_brl = [r["custo_brl"] for r in resultados]
    erros_casos = [r["id"] for r in resultados if r["scores"].get("acerto_gabarito") != 1.0]
    contradicoes = [
        {"id": r["id"], "contradicoes": r["juiz_contradicoes"]}
        for r in resultados
        if (r["scores"].get("taxa_alucinacao") or 0.0) > 0.0
    ]

    por_categoria: dict[str, dict[str, Any]] = {}
    for cat in sorted({r["categoria"] for r in resultados}):
        sub = [r for r in resultados if r["categoria"] == cat]
        por_categoria[cat] = {
            "total": len(sub),
            "acertos": sum(1 for r in sub if r["scores"].get("acerto_gabarito") == 1.0),
            "fidelidade_media": _media([r["scores"].get("fidelidade_factual_rnf03") for r in sub]),
            "alucinacao_media": _media([r["scores"].get("taxa_alucinacao") for r in sub]),
        }

    return {
        "config_id": cfg["id"],
        "nome": cfg["nome"],
        "total_casos": len(resultados),
        "acertos_total": acertos_total,
        "acertos_df": acertos_df,
        "total_df": len(casos_df),
        "fidelidade_rnf03": _media([r["scores"].get("fidelidade_factual_rnf03") for r in resultados]),
        "taxa_alucinacao": _media([r["scores"].get("taxa_alucinacao") for r in resultados]),
        "taxa_fora_da_base": _media([r["scores"].get("taxa_fora_da_base") for r in resultados]),
        "lugares_inventados": inventados,
        "casos_com_inventados": casos_inventados,
        "precisao_ra_acertos": sum(1 for v in ra_vals if v == 1.0),
        "precisao_ra_total": len(ra_vals),
        "recall_at_3_acertos": sum(1 for v in recalls if v == 1.0),
        "recall_at_3_total": len(recalls),
        "mrr": _media(mrrs),
        "latencia_p50_s": p50(lat_s),
        "latencia_p90_s": p90(lat_s),
        "acima_5s": acima_5s,
        "custo_medio_usd": round(sum(custos_usd) / len(custos_usd), 6) if custos_usd else 0.0,
        "custo_medio_brl": round(sum(custos_brl) / len(custos_brl), 6) if custos_brl else 0.0,
        "custo_total_usd": round(sum(custos_usd), 6),
        "casos_errados": erros_casos,
        "casos_com_contradicao": contradicoes,
        "por_categoria": por_categoria,
    }


def _validar_base_aberta_oficial() -> dict[str, Any]:
    gate = avaliar_gate_amostral()
    consultas_teste = [
        ("cultura_museu", Consulta(texto="museu cultural gratuito exposicao", tipos_role=["local_evento"], ras=[], exigir=[])),
        ("esporte_centro_olimpico", Consulta(texto="centro olimpico quadra esportiva gratuita", tipos_role=["ar_livre_gratuito"], ras=[], exigir=[])),
        ("natureza_parque", Consulta(texto="parque ecologico trilha ao ar livre", tipos_role=["ar_livre_gratuito"], ras=[], exigir=[])),
        ("turismo_patrimonio", Consulta(texto="monumento patrimonio historico brasilia", tipos_role=["local_evento"], ras=[], exigir=[])),
    ]
    consultas_res = []
    for cid, c in consultas_teste:
        achados = buscar_base_aberta(c, k=5)
        consultas_res.append({
            "id": cid,
            "texto": c.texto,
            "total_retornado": len(achados),
            "top_3": [
                {
                    "id": l.get("id"),
                    "nome": l.get("nome"),
                    "ra": l.get("regiao_administrativa"),
                    "macro": l.get("macro_categoria"),
                    "custo": l.get("custo_medio_rs"),
                    "fonte_tipo": l.get("fonte_tipo"),
                }
                for l in achados[:3]
            ],
        })
    return {"gate_oficial_df": gate, "consultas_recuperacao": consultas_res}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Revalidação consolidada na base expandida (289 2FA + 79 oficiais DF)."
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_JSON,
        help="Caminho do JSON de saída (padrão: %(default)s).",
    )
    parser.add_argument(
        "--somente-base-aberta",
        action="store_true",
        help="Anexa apenas a validação da base aberta oficial DF ao JSON já existente.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    saida_json: Path = args.saida

    if args.somente_base_aberta and saida_json.exists():
        relatorio = json.loads(saida_json.read_text(encoding="utf-8"))
        relatorio["base_aberta_oficial_df"] = _validar_base_aberta_oficial()
        saida_json.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
        gate = relatorio["base_aberta_oficial_df"]["gate_oficial_df"]
        print(f"Base aberta anexada! Gate aprovado={gate['aprovado']} total={gate['total_base']} pct_util={gate['pct_util']}%")
        return

    base = carregar_base_oficial_leticia()
    golden = carregar_golden()
    print(f"Base 2FA carregada: {len(base)} locais | Golden Dataset: {len(golden)} casos | Juiz: {MODELO_JUIZ_PADRAO}", flush=True)

    # Limpa cache de embeddings entre rodadas limpas
    busca_vetorial.limpar_cache()

    relatorio: dict[str, Any] = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "total_base_2fa": len(base),
        "modelo_juiz": MODELO_JUIZ_PADRAO,
        "dolar_brl": llm_pura.COTACAO_USD_BRL,
        "configuracoes": {},
    }

    for cfg in CONFIGS:
        print(f"\n=== Rodando {cfg['id']} ({cfg['nome']}) ===", flush=True)
        # Limpa cache de embedding antes de vetorial/híbrida para medir latência real sem cache
        if cfg["busca"] in ("vetorial", "hibrida"):
            busca_vetorial.limpar_cache()
        t_cfg = time.perf_counter()
        resultados: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {pool.submit(_rodar_caso, cfg, caso, base): caso["id"] for caso in golden}
            for fut in as_completed(futs):
                r = fut.result()
                resultados.append(r)
                ok_str = "OK" if r["scores"].get("acerto_gabarito") == 1.0 else "ERR"
                fid = r["scores"].get("fidelidade_factual_rnf03")
                alu = r["scores"].get("taxa_alucinacao")
                print(
                    f"  [{ok_str}] {r['id']} ({r['latencia_ms']:.0f}ms) fid={fid} alu={alu} fontes={r['fontes_nomes'][:2]}",
                    flush=True,
                )
        resultados.sort(key=lambda x: x["id"])
        resumo = _agregar(cfg, resultados)
        resumo["duracao_total_s"] = round(time.perf_counter() - t_cfg, 1)
        relatorio["configuracoes"][cfg["id"]] = {"resumo": resumo, "casos": resultados}
        saida_json.parent.mkdir(parents=True, exist_ok=True)
        saida_json.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"-> {cfg['id']}: {resumo['acertos_total']}/20 ({resumo['acertos_df']}/18 DF) | "
            f"Recall@3={resumo['recall_at_3_acertos']}/18 MRR={resumo['mrr']} | "
            f"Fid={resumo['fidelidade_rnf03']} Alu={resumo['taxa_alucinacao']} | "
            f"p50={resumo['latencia_p50_s']}s p90={resumo['latencia_p90_s']}s | "
            f"custo_med=US${resumo['custo_medio_usd']:.5f} (R${resumo['custo_medio_brl']:.5f})",
            flush=True,
        )

    print("\n=== Validando Base Aberta Oficial DF (79 locais) ===", flush=True)
    relatorio["base_aberta_oficial_df"] = _validar_base_aberta_oficial()
    gate = relatorio["base_aberta_oficial_df"]["gate_oficial_df"]
    print(f"-> Gate Oficial DF: aprovado={gate.get('aprovado')} | total={gate.get('total_base')} | pct_util={gate.get('pct_util')}%", flush=True)

    saida_json.parent.mkdir(parents=True, exist_ok=True)
    saida_json.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSalvo em {saida_json}", flush=True)


if __name__ == "__main__":
    main()
