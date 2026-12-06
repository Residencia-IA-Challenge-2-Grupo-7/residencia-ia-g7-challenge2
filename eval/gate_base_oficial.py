"""Gate amostral determinístico da base aberta oficial-primeiro (`n=30`, seed fixa = 42, Issue #142).

Valida os critérios de aceite:
- >= 90% útil (campos obrigatórios, endereço real, RA válida, horário e `fonte_url` oficial)
- <= 3% falso gratuito (100% `gratuito_confirmado`, zero `gratuito_inferido`)
- 0% erro na semente GDF (`EQUIPAMENTOS_OFICIAIS_GDF`)
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import random
import sys
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.rag.coletor_dados_abertos import EQUIPAMENTOS_OFICIAIS_GDF, carregar_ras, dentro_do_df
from src.rag.taxonomia import LugarValidado, validar_par_taxonomia

BASE_OFICIAL_PATH = RAIZ / "data" / "base_aberta" / "lugares_oficiais_df.json"


def _dias_esperados_do_texto(texto: str) -> set[str]:
    t = texto.lower()
    if "todos os dias" in t or "aberto 24h" in t:
        return {"seg", "ter", "qua", "qui", "sex", "sab", "dom"}
    if "terça a domingo" in t:
        return {"ter", "qua", "qui", "sex", "sab", "dom"}
    if "quarta a segunda" in t:
        return {"seg", "qua", "qui", "sex", "sab", "dom"}
    if "segunda a sábado" in t:
        return {"seg", "ter", "qua", "qui", "sex", "sab"}
    if "segunda a sexta" in t:
        return {"seg", "ter", "qua", "qui", "sex"}
    esperados: set[str] = set()
    if "terça a sexta" in t:
        esperados.update({"ter", "qua", "qui", "sex"})
    if "sábado" in t:
        esperados.add("sab")
    if "domingo" in t:
        esperados.add("dom")
    return esperados


def horario_consistente(item: dict[str, Any]) -> bool:
    texto = str(item.get("horario_funcionamento") or "")
    dias_presentes = {h.get("dia") for h in (item.get("horarios") or []) if isinstance(h, dict)}
    esperados = _dias_esperados_do_texto(texto)
    return bool(dias_presentes) and esperados.issubset(dias_presentes)


def avaliar_gate_amostral(
    caminho: Path = BASE_OFICIAL_PATH,
    *,
    n: int = 30,
    seed: int = 42,
) -> dict[str, Any]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    ras_validas = {r["nome"] for r in carregar_ras()}

    rng = random.Random(seed)
    amostra = rng.sample(dados, min(n, len(dados)))

    uteis = 0
    falsos_gratuitos = 0
    for item in amostra:
        valido = True
        try:
            LugarValidado.model_validate(item)
        except Exception:
            valido = False

        if item.get("preco_status") != "gratuito_confirmado" or item.get("gratuito") is not True:
            falsos_gratuitos += 1
            valido = False
        if item.get("regiao_administrativa") not in ras_validas:
            valido = False
        if not validar_par_taxonomia(str(item.get("macro_categoria") or ""), str(item.get("subcategoria") or "")):
            valido = False
        lat, lng = item.get("lat"), item.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)) or not dentro_do_df(lat, lng):
            valido = False
        if not item.get("endereco") or not str(item.get("fonte_url") or "").startswith("https://"):
            valido = False
        if not horario_consistente(item):
            valido = False

        if valido:
            uteis += 1

    # Conferência de 100% dos itens da semente GDF
    erros_gdf = 0
    por_id = {d["id"]: d for d in dados}
    for gdf_item in EQUIPAMENTOS_OFICIAIS_GDF:
        reg = por_id.get(gdf_item["id"])
        if not reg or not horario_consistente(reg):
            erros_gdf += 1
        if gdf_item["id"] == "gdf_cop_ceilandia_parque" and (
            "QNP 21" not in str(gdf_item.get("endereco", ""))
            or not reg
            or "QNP 21" not in str(reg.get("endereco", ""))
        ):
            erros_gdf += 1
        if gdf_item["subcategoria"] == "centro_olimpico" and not (reg and reg.get("horarios_uso_livre")):
            erros_gdf += 1

    ids_unicos = len(por_id) == len(dados)
    pct_util = round(100.0 * uteis / len(amostra), 2) if amostra else 0.0
    pct_falso_gratuito = round(100.0 * falsos_gratuitos / len(amostra), 2) if amostra else 0.0
    pct_erro_gdf = round(100.0 * erros_gdf / len(EQUIPAMENTOS_OFICIAIS_GDF), 2)

    aprovado = ids_unicos and pct_util >= 90.0 and pct_falso_gratuito <= 3.0 and erros_gdf == 0
    return {
        "total_base": len(dados),
        "ids_unicos": ids_unicos,
        "ras_cobertas": len({d["regiao_administrativa"] for d in dados}),
        "por_fonte": dict(Counter(d.get("fonte_tipo") for d in dados)),
        "por_macro": dict(Counter(d.get("macro_categoria") for d in dados)),
        "amostra_n": len(amostra),
        "seed": seed,
        "pct_util": pct_util,
        "pct_falso_gratuito": pct_falso_gratuito,
        "erros_gdf": erros_gdf,
        "pct_erro_gdf": pct_erro_gdf,
        "aprovado": aprovado,
    }


if __name__ == "__main__":  # pragma: no cover
    res = avaliar_gate_amostral()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    raise SystemExit(0 if res["aprovado"] else 1)
