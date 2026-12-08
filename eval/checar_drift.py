"""Detector de drift em 3 camadas (Knowledge, Retrieval/Quality e Input/Feedback) — Issue #160.

Monitora desvios silenciosos mesmo sem alteração de código em sistemas baseados em LLM via API + RAG:
1. **Knowledge Drift (offline, custo zero):** varre `data/banco_aprovado_2fa.json`,
   `data/banco_vetorial_embeddings.json` e `data/base_aberta/lugares_oficiais_df.json` medindo
   eventos expirados (via `src.salas.horario_lugar.funcionamento_do_lugar`, incluindo `expira_em`
   e datas em `horario_funcionamento`), idade dos registros, integridade 100% dos vetores (3.072 dims,
   norma unitária, paridade de IDs), integridade geográfica (`resolver_ra` + `dentro_do_df`) e
   gate amostral da base oficial DF.
2. **Retrieval / Quality Drift:** compara `Recall@3`, `MRR`, taxa de recusa fora do DF e distribuição
   de scores sobre `data/golden_dataset_semana3.json` contra `eval/baseline_drift.json`. No modo
   offline roda a busca léxica/estrutural; com `--online`, executa também a busca vetorial
   (`gemini-embedding-001`) + avaliador híbrido (`src/telemetria/evals_semana3.py`) para checar
   cosseno, fidelidade RNF-03 (>= 95%), taxa de alucinação (<= 1%), lugares inventados (= 0) e p90.
3. **Input / Feedback Drift (opcional via `--metrics-url`):** lê métricas agregadas sem PII de
   `GET /metrics` (Issue #159) e alerta se fallback multiagente/léxico/Tela 2, taxa de 0 sugestões,
   vetos do Agente 3 ou erros 5xx excederem os limiares do baseline.

Códigos de saída:
- `0`: nenhum alerta de drift (ou `--nao-falhar-em-drift` ativo)
- `2`: um ou mais alertas de drift detectados
- `1`: erro inesperado de execução/configuração

Uso:
    PYTHONPATH=. python eval/checar_drift.py
    PYTHONPATH=. python eval/checar_drift.py --online
    PYTHONPATH=. python eval/checar_drift.py --metrics-url https://app.example/metrics
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
    os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from eval.gate_base_oficial import avaliar_gate_amostral  # noqa: E402
from src.logistica.transporte_df import resolver_ra  # noqa: E402
from src.rag import busca_vetorial, llm_pura, llm_rag  # noqa: E402
from src.rag.busca_lexica import simular_recuperacao_rag  # noqa: E402
from src.rag.coletor_dados_abertos import dentro_do_df  # noqa: E402
from src.rag.comparador_ab import TOP_K, _executar_modo_b, _gabarito, carregar_golden  # noqa: E402
from src.salas.horario_lugar import ano_do_lugar, funcionamento_do_lugar  # noqa: E402
from src.telemetria.evals_semana3 import (  # noqa: E402
    _calcular_scores_modo,
    calcular_metricas_busca,
    julgar_com_llm_judge,
    verificar_deterministico_rnf04,
)

# `langfuse.logger` redefine o nível para WARNING ao ser importado; silencia apenas sem chave configurada.
if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
    logging.getLogger("langfuse").setLevel(logging.CRITICAL)

CAMINHO_BASELINE = RAIZ / "eval" / "baseline_drift.json"
CAMINHO_2FA = RAIZ / "data" / "banco_aprovado_2fa.json"
CAMINHO_VETORES = RAIZ / "data" / "banco_vetorial_embeddings.json"
CAMINHO_BASE_ABERTA = RAIZ / "data" / "base_aberta" / "lugares_oficiais_df.json"
CAMINHO_GOLDEN = RAIZ / "data" / "golden_dataset_semana3.json"
CAMINHO_SAIDA_JSON = RAIZ / "eval" / "resultados" / "drift-ultimo.json"
CAMINHO_SAIDA_MD = RAIZ / "eval" / "resultados" / "drift-ultimo.md"

EXIT_OK = 0
EXIT_ERRO = 1
EXIT_DRIFT = 2

_CAMPOS_OBRIGATORIOS_2FA = ("id", "nome", "regiao_administrativa", "lat", "lng")


def _alerta(
    categoria: str,
    codigo: str,
    severidade: str,
    mensagem: str,
    valor_atual: Any,
    limiar: Any,
) -> dict[str, Any]:
    return {
        "categoria": categoria,
        "codigo": codigo,
        "severidade": severidade,
        "mensagem": mensagem,
        "valor_atual": valor_atual,
        "limiar": limiar,
    }


def carregar_baseline(caminho: Path = CAMINHO_BASELINE) -> dict[str, Any]:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _ler_json(caminho: Path) -> Any:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _parsear_data(valor: object) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto[:10], fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _validade_do_lugar(lugar: dict[str, Any], data_referencia: date) -> tuple[date | None, str | None]:
    """Retorna `(ultima_data_valida, origem)` usando `horario_lugar.funcionamento_do_lugar`."""
    tem_estruturado = any(lugar.get(k) for k in ("expira_em", "data_fim", "fim"))
    ano = ano_do_lugar(lugar, data_referencia.year)
    func = funcionamento_do_lugar(lugar, ano)
    ultima = func.valido_ate
    if func.datas:
        ultima_datas = max(func.datas)
        ultima = min(ultima, ultima_datas) if ultima else ultima_datas
    if ultima is None:
        return None, None
    return ultima, ("estruturado" if tem_estruturado else "horario_funcionamento")


def _p50(vals: list[float]) -> float:
    return round(float(statistics.median(vals)), 4) if vals else 0.0


def _p90(vals: list[float]) -> float:
    if not vals:
        return 0.0
    if len(vals) == 1:
        return round(float(vals[0]), 4)
    return round(float(statistics.quantiles(vals, n=10)[-1]), 4)


def _media(vals: list[float | None]) -> float | None:
    limpos = [float(v) for v in vals if v is not None]
    return round(sum(limpos) / len(limpos), 4) if limpos else None


def _adaptar_recuperacao_lexica(rec: dict[str, Any]) -> dict[str, Any]:
    """Adapta a saída de `simular_recuperacao_rag` para o contrato de `calcular_metricas_busca`."""
    resposta = str(rec.get("resposta_ia") or "")
    roles = rec.get("roles_recuperados") or []
    fontes = llm_rag.formatar_fontes(roles, resposta)
    for f in fontes:
        f["citada"] = bool(f.get("nome") and f["nome"].lower() in resposta.lower())
    return {
        "resposta": resposta,
        "fontes_utilizadas": fontes,
        "latencia_ms": float(rec.get("latencia_ms") or 0.0),
        "custo_estimado_brl": 0.0,
        "busca": "lexica",
        "guardrails": rec.get("guardrails") or {},
    }


def avaliar_knowledge_drift(
    *,
    baseline: dict[str, Any],
    caminho_2fa: Path = CAMINHO_2FA,
    caminho_vetores: Path = CAMINHO_VETORES,
    caminho_base_aberta: Path = CAMINHO_BASE_ABERTA,
    data_referencia: date | None = None,
    rodar_gate_base_aberta: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Avalia obsolescência (eventos vencidos, idade) e invariantes estruturais da base (custo zero)."""
    hoje = data_referencia or date.today()
    lim = baseline["limiares"]["knowledge"]
    base_k = baseline["knowledge"]
    alertas: list[dict[str, Any]] = []

    dados_2fa = _ler_json(caminho_2fa)
    dados_vet = _ler_json(caminho_vetores)
    dados_aberta = _ler_json(caminho_base_aberta)

    # --- 1. Base 2FA ---
    ids_2fa_lista = [str(r.get("id") or "") for r in dados_2fa]
    ids_2fa_unicos = {i for i in ids_2fa_lista if i}
    ids_duplicados_2fa = len(dados_2fa) - len(ids_2fa_unicos)

    campos_faltando_2fa: list[str] = []
    erros_ra_2fa: list[dict[str, Any]] = []
    erros_coord_2fa: list[dict[str, Any]] = []
    ras_canonicas_2fa: set[str] = set()
    idades_dias_2fa: list[int] = []
    expirados_2fa: list[dict[str, Any]] = []
    expirados_estruturados_2fa = 0

    for reg in dados_2fa:
        rid = str(reg.get("id") or "<sem-id>")
        faltantes = [c for c in _CAMPOS_OBRIGATORIOS_2FA if reg.get(c) in (None, "")]
        if faltantes:
            campos_faltando_2fa.append(f"{rid}:{','.join(faltantes)}")

        try:
            ras_canonicas_2fa.add(resolver_ra(str(reg.get("regiao_administrativa") or "")))
        except Exception as exc:
            erros_ra_2fa.append({"id": rid, "ra": reg.get("regiao_administrativa"), "erro": str(exc)})

        lat, lng = reg.get("lat"), reg.get("lng")
        coord_ok = (
            isinstance(lat, (int, float))
            and not isinstance(lat, bool)
            and isinstance(lng, (int, float))
            and not isinstance(lng, bool)
            and math.isfinite(lat)
            and math.isfinite(lng)
            and dentro_do_df(float(lat), float(lng))
        )
        if not coord_ok:
            erros_coord_2fa.append({"id": rid, "lat": lat, "lng": lng})

        dt_pub = _parsear_data(reg.get("data_publicacao") or reg.get("coletado_em") or reg.get("verificado_em"))
        if dt_pub is not None:
            idades_dias_2fa.append(max(0, (hoje - dt_pub).days))

        ultima_data, origem_validade = _validade_do_lugar(reg, hoje)
        if ultima_data is not None and ultima_data < hoje:
            if origem_validade == "estruturado":
                expirados_estruturados_2fa += 1
            expirados_2fa.append(
                {
                    "id": rid,
                    "nome": reg.get("nome"),
                    "tipo_de_role": reg.get("tipo_de_role"),
                    "valido_ate": ultima_data.isoformat(),
                    "origem": origem_validade,
                }
            )

    total_2fa = len(dados_2fa)
    pct_expirados_2fa = round(100.0 * len(expirados_2fa) / total_2fa, 2) if total_2fa else 0.0
    idade_mediana_2fa = round(float(statistics.median(idades_dias_2fa)), 1) if idades_dias_2fa else 0.0
    idade_maxima_2fa = max(idades_dias_2fa) if idades_dias_2fa else 0
    acima_365_2fa = sum(1 for d in idades_dias_2fa if d > 365)
    pct_acima_365_2fa = round(100.0 * acima_365_2fa / len(idades_dias_2fa), 2) if idades_dias_2fa else 0.0

    # --- 2. Índice Vetorial ---
    dim_esperada = int(base_k["dimensoes_vetor_esperadas"])
    tol_norma = float(lim["norma_vetor_tolerancia"])
    ids_vet_lista = [str(r.get("id") or "") for r in dados_vet]
    ids_vet_unicos = {i for i in ids_vet_lista if i}
    ids_duplicados_vet = len(dados_vet) - len(ids_vet_unicos)
    faltando_no_indice = sorted(ids_2fa_unicos - ids_vet_unicos)
    sobrando_no_indice = sorted(ids_vet_unicos - ids_2fa_unicos)

    vetores_invalidos: list[dict[str, Any]] = []
    modelos_embedding: set[str] = set()
    normas: list[float] = []

    for reg in dados_vet:
        rid = str(reg.get("id") or "<sem-id>")
        modelo = reg.get("modelo_embedding")
        if modelo:
            modelos_embedding.add(str(modelo))
        vec = reg.get("embedding_vector")
        if not isinstance(vec, list) or len(vec) != dim_esperada:
            vetores_invalidos.append({"id": rid, "motivo": f"dimensao_invalida:{len(vec) if isinstance(vec, list) else type(vec).__name__}"})
            continue
        try:
            vals = [float(x) for x in vec]
        except (TypeError, ValueError):
            vetores_invalidos.append({"id": rid, "motivo": "valor_nao_numerico"})
            continue
        if any(not math.isfinite(x) for x in vals):
            vetores_invalidos.append({"id": rid, "motivo": "valor_nao_finito"})
            continue
        norma = math.sqrt(sum(x * x for x in vals))
        if norma <= 0.0 or not math.isfinite(norma) or abs(norma - 1.0) > tol_norma:
            vetores_invalidos.append({"id": rid, "motivo": f"norma_invalida:{round(norma, 6)}"})
            continue
        normas.append(norma)

    # --- 3. Base Aberta Oficial DF ---
    ids_aberta = [str(r.get("id") or "") for r in dados_aberta]
    ids_duplicados_aberta = len(dados_aberta) - len({i for i in ids_aberta if i})
    ras_canonicas_aberta: set[str] = set()
    erros_geo_aberta = 0
    expirados_aberta: list[dict[str, Any]] = []

    for reg in dados_aberta:
        try:
            ras_canonicas_aberta.add(resolver_ra(str(reg.get("regiao_administrativa") or "")))
        except Exception:
            erros_geo_aberta += 1
        lat, lng = reg.get("lat"), reg.get("lng")
        if not (
            isinstance(lat, (int, float))
            and not isinstance(lat, bool)
            and isinstance(lng, (int, float))
            and not isinstance(lng, bool)
            and math.isfinite(lat)
            and math.isfinite(lng)
            and dentro_do_df(float(lat), float(lng))
        ):
            erros_geo_aberta += 1
        ultima_data, origem_validade = _validade_do_lugar(reg, hoje)
        if ultima_data is not None and ultima_data < hoje:
            expirados_aberta.append(
                {
                    "id": reg.get("id"),
                    "nome": reg.get("nome"),
                    "valido_ate": ultima_data.isoformat(),
                    "origem": origem_validade,
                }
            )

    gate_aberta: dict[str, Any] | None = None
    if rodar_gate_base_aberta and dados_aberta:
        gate_aberta = avaliar_gate_amostral(caminho_base_aberta)

    total_unificado = total_2fa + len(dados_aberta)
    total_expirados_unificado = len(expirados_2fa) + len(expirados_aberta)
    pct_expirados_unificado = round(100.0 * total_expirados_unificado / total_unificado, 2) if total_unificado else 0.0
    ras_unificadas = len(ras_canonicas_2fa | ras_canonicas_aberta)

    # --- 4. Avaliação de Alertas ---
    if total_2fa == 0:
        alertas.append(_alerta("knowledge", "knowledge_drift:base_2fa_vazia", "critica", "Base 2FA está vazia.", 0, ">= 1"))
    if ids_duplicados_2fa > 0 or ids_duplicados_vet > 0 or ids_duplicados_aberta > 0:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:ids_duplicados",
                "critica",
                f"IDs duplicados detectados (2FA={ids_duplicados_2fa}, vetores={ids_duplicados_vet}, aberta={ids_duplicados_aberta}).",
                {"2fa": ids_duplicados_2fa, "vetores": ids_duplicados_vet, "aberta": ids_duplicados_aberta},
                0,
            )
        )
    if campos_faltando_2fa:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:campos_obrigatorios_ausentes",
                "critica",
                f"{len(campos_faltando_2fa)} registro(s) na base 2FA sem campos obrigatórios.",
                len(campos_faltando_2fa),
                0,
            )
        )
    if faltando_no_indice or sobrando_no_indice:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:paridade_vetores_quebrada",
                "critica",
                f"Paridade 2FA × índice vetorial quebrada (faltando={len(faltando_no_indice)}, sobrando={len(sobrando_no_indice)}).",
                {"faltando": len(faltando_no_indice), "sobrando": len(sobrando_no_indice)},
                0,
            )
        )
    if vetores_invalidos:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:vetores_invalidos",
                "critica",
                f"{len(vetores_invalidos)} vetor(es) inválido(s) (dimensão != {dim_esperada}, NaN/Inf ou norma fora de 1±{tol_norma}).",
                len(vetores_invalidos),
                0,
            )
        )
    modelo_esperado = str(base_k["modelo_embedding_esperado"])
    if modelos_embedding and modelos_embedding != {modelo_esperado}:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:modelo_embedding_divergente",
                "critica",
                f"Índice vetorial usa modelo(s) de embedding divergente(s) do baseline: {sorted(modelos_embedding)} != {modelo_esperado}.",
                sorted(modelos_embedding),
                modelo_esperado,
            )
        )
    if erros_ra_2fa or erros_coord_2fa or erros_geo_aberta:
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:integridade_geografica_quebrada",
                "critica",
                f"Falha de integridade geográfica (RA 2FA={len(erros_ra_2fa)}, coords 2FA={len(erros_coord_2fa)}, aberta={erros_geo_aberta}).",
                {"erros_ra_2fa": len(erros_ra_2fa), "erros_coord_2fa": len(erros_coord_2fa), "erros_geo_aberta": erros_geo_aberta},
                0,
            )
        )
    if pct_expirados_2fa > float(lim["max_pct_eventos_expirados"]):
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:eventos_expirados",
                "alta",
                (
                    f"Eventos/promoções expirados na base 2FA atingiram {pct_expirados_2fa}% "
                    f"({len(expirados_2fa)}/{total_2fa}), acima do limite de {lim['max_pct_eventos_expirados']}%."
                ),
                pct_expirados_2fa,
                lim["max_pct_eventos_expirados"],
            )
        )
    if len(ras_canonicas_2fa) < int(lim["min_ras_canonicas_2fa"]):
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:cobertura_ra_2fa",
                "alta",
                f"Cobertura de RAs na base 2FA caiu para {len(ras_canonicas_2fa)} (mínimo: {lim['min_ras_canonicas_2fa']}).",
                len(ras_canonicas_2fa),
                lim["min_ras_canonicas_2fa"],
            )
        )
    if len(ras_canonicas_aberta) < int(lim["min_ras_canonicas_base_aberta"]):
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:cobertura_ra_base_aberta",
                "alta",
                f"Cobertura de RAs na base oficial DF caiu para {len(ras_canonicas_aberta)} (mínimo: {lim['min_ras_canonicas_base_aberta']}).",
                len(ras_canonicas_aberta),
                lim["min_ras_canonicas_base_aberta"],
            )
        )
    if idade_mediana_2fa > float(lim["max_idade_mediana_dias"]):
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:idade_mediana_alta",
                "media",
                f"Idade mediana da base 2FA atingiu {idade_mediana_2fa} dias (limite: {lim['max_idade_mediana_dias']} dias).",
                idade_mediana_2fa,
                lim["max_idade_mediana_dias"],
            )
        )
    if pct_acima_365_2fa > float(lim["max_pct_registros_acima_365_dias"]):
        alertas.append(
            _alerta(
                "knowledge",
                "knowledge_drift:registros_muito_antigos",
                "media",
                f"{pct_acima_365_2fa}% dos registros 2FA têm mais de 365 dias (limite: {lim['max_pct_registros_acima_365_dias']}%).",
                pct_acima_365_2fa,
                lim["max_pct_registros_acima_365_dias"],
            )
        )
    if gate_aberta is not None:
        if not gate_aberta.get("aprovado") or gate_aberta.get("erros_gdf", 0) > 0:
            alertas.append(
                _alerta(
                    "knowledge",
                    "knowledge_drift:gate_base_aberta_reprovado",
                    "critica",
                    (
                        f"Gate da base oficial DF reprovado (pct_util={gate_aberta.get('pct_util')}%, "
                        f"falso_gratuito={gate_aberta.get('pct_falso_gratuito')}%, erros_gdf={gate_aberta.get('erros_gdf')})."
                    ),
                    gate_aberta,
                    {
                        "min_pct_util": lim["min_gate_base_aberta_pct_util"],
                        "max_pct_falso_gratuito": lim["max_gate_base_aberta_pct_falso_gratuito"],
                        "erros_gdf": 0,
                    },
                )
            )

    metricas = {
        "data_referencia": hoje.isoformat(),
        "total_2fa": total_2fa,
        "total_vetores": len(dados_vet),
        "total_base_aberta": len(dados_aberta),
        "total_unificado": total_unificado,
        "ids_duplicados": {"2fa": ids_duplicados_2fa, "vetores": ids_duplicados_vet, "aberta": ids_duplicados_aberta},
        "paridade_ids_ok": not faltando_no_indice and not sobrando_no_indice,
        "faltando_no_indice": faltando_no_indice,
        "sobrando_no_indice": sobrando_no_indice,
        "vetores_validos": len(normas),
        "vetores_invalidos": len(vetores_invalidos),
        "amostra_vetores_invalidos": vetores_invalidos[:10],
        "modelos_embedding": sorted(modelos_embedding),
        "norma_min": round(min(normas), 6) if normas else 0.0,
        "norma_max": round(max(normas), 6) if normas else 0.0,
        "ras_canonicas_2fa": len(ras_canonicas_2fa),
        "ras_canonicas_base_aberta": len(ras_canonicas_aberta),
        "ras_canonicas_unificadas": ras_unificadas,
        "erros_ra_2fa": len(erros_ra_2fa),
        "erros_coord_2fa": len(erros_coord_2fa),
        "erros_geo_aberta": erros_geo_aberta,
        "idade_mediana_dias_2fa": idade_mediana_2fa,
        "idade_maxima_dias_2fa": idade_maxima_2fa,
        "pct_acima_365_dias_2fa": pct_acima_365_2fa,
        "eventos_expirados_2fa": len(expirados_2fa),
        "eventos_expirados_estruturados_2fa": expirados_estruturados_2fa,
        "pct_eventos_expirados_2fa": pct_expirados_2fa,
        "eventos_expirados_aberta": len(expirados_aberta),
        "pct_eventos_expirados_unificada": pct_expirados_unificado,
        "lista_eventos_expirados_2fa": expirados_2fa,
        "gate_base_aberta": gate_aberta,
    }
    return metricas, alertas


def avaliar_retrieval_drift_offline(
    *,
    baseline: dict[str, Any],
    caminho_golden: Path = CAMINHO_GOLDEN,
    funcao_recuperar: Callable[[str, int], dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Avalia Recall@3, MRR, recusa fora do DF e distribuição de scores no modo offline (busca léxica)."""
    base_r = baseline["retrieval_offline_lexica"]
    lim = baseline["limiares"]["retrieval_offline"]
    golden = carregar_golden(caminho_golden)
    recuperar = funcao_recuperar or (lambda pergunta, top_k: simular_recuperacao_rag(pergunta, top_k=top_k))

    recalls: list[float] = []
    mrrs: list[float] = []
    recusas_corretas: list[float] = []
    recusas_indevidas = 0
    scores_df: list[float] = []

    for caso in golden:
        gab = _gabarito(caso)
        rec = recuperar(caso["pergunta"], TOP_K)
        modo = _adaptar_recuperacao_lexica(rec)
        mb = calcular_metricas_busca(gab, modo)
        if mb["recall_at_k"] is not None:
            recalls.append(float(mb["recall_at_k"]))
        if mb["mrr"] is not None:
            mrrs.append(float(mb["mrr"]))
        if mb["recusa_correta"] is not None:
            recusas_corretas.append(float(mb["recusa_correta"]))
        if mb.get("recusa_indevida") == 1.0:
            recusas_indevidas += 1
        sm = (modo.get("guardrails") or {}).get("score_maximo")
        if caso["categoria"] != "fora_de_escopo_df" and sm is not None:
            scores_df.append(float(sm))

    recall_atual = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    mrr_atual = round(sum(mrrs) / len(mrrs), 4) if mrrs else 0.0
    recusa_taxa = round(sum(recusas_corretas) / len(recusas_corretas), 4) if recusas_corretas else 1.0
    delta_recall = round(recall_atual - float(base_r["recall_at_3"]), 4)
    delta_mrr = round(mrr_atual - float(base_r["mrr"]), 4)

    alertas: list[dict[str, Any]] = []
    if float(base_r["recall_at_3"]) - recall_atual > float(lim["max_queda_recall_at_3"]):
        alertas.append(
            _alerta(
                "retrieval_offline",
                "retrieval_drift:recall_at_3_offline",
                "alta",
                (
                    f"Recall@3 offline caiu para {recall_atual:.4f} "
                    f"(baseline={base_r['recall_at_3']:.4f}, queda={-delta_recall:.4f} > {lim['max_queda_recall_at_3']:.4f})."
                ),
                recall_atual,
                round(float(base_r["recall_at_3"]) - float(lim["max_queda_recall_at_3"]), 4),
            )
        )
    if float(base_r["mrr"]) - mrr_atual > float(lim["max_queda_mrr"]):
        alertas.append(
            _alerta(
                "retrieval_offline",
                "retrieval_drift:mrr_offline",
                "alta",
                (
                    f"MRR offline caiu para {mrr_atual:.4f} "
                    f"(baseline={base_r['mrr']:.4f}, queda={-delta_mrr:.4f} > {lim['max_queda_mrr']:.4f})."
                ),
                mrr_atual,
                round(float(base_r["mrr"]) - float(lim["max_queda_mrr"]), 4),
            )
        )
    if recusa_taxa < float(lim["min_recusa_fora_df_taxa"]):
        alertas.append(
            _alerta(
                "retrieval_offline",
                "retrieval_drift:recusa_fora_df",
                "critica",
                f"Taxa de recusa fora do DF caiu para {recusa_taxa:.4f} (mínimo: {lim['min_recusa_fora_df_taxa']:.4f}).",
                recusa_taxa,
                lim["min_recusa_fora_df_taxa"],
            )
        )

    metricas = {
        "total_casos_golden": len(golden),
        "total_casos_df": len(recalls),
        "recall_at_3": recall_atual,
        "recall_at_3_acertos": int(sum(recalls)),
        "delta_recall_at_3": delta_recall,
        "mrr": mrr_atual,
        "delta_mrr": delta_mrr,
        "recusa_fora_df_taxa": recusa_taxa,
        "recusas_indevidas": recusas_indevidas,
        "score_medio_df": _media(scores_df),
        "score_p50_df": _p50(scores_df),
        "score_min_df": round(min(scores_df), 4) if scores_df else None,
    }
    return metricas, alertas


def _executar_caso_online_padrao(caso: dict[str, Any], base_2fa: list[dict[str, Any]]) -> dict[str, Any]:
    pergunta = caso["pergunta"]
    gabarito = _gabarito(caso)
    modo_res = _executar_modo_b(
        pergunta,
        top_k=TOP_K,
        usar_cache=False,
        registrar=False,
        sessao=None,
        raciocinio="desligado",
        busca="vetorial",
    )
    det = verificar_deterministico_rnf04(pergunta, gabarito, modo_res, base_2fa=base_2fa)
    juiz = julgar_com_llm_judge(pergunta, gabarito, modo_res, det, base_2fa=base_2fa)
    scores = _calcular_scores_modo(modo_res, det, juiz, gabarito=gabarito)
    metricas_busca = calcular_metricas_busca(gabarito, modo_res)
    custo_brl = float(modo_res.get("custo_estimado_brl") or 0.0)
    custo_usd = round(custo_brl / llm_pura.COTACAO_USD_BRL, 6) if custo_brl else 0.0
    return {
        "id": caso["id"],
        "categoria": caso["categoria"],
        "latencia_ms": float(modo_res.get("latencia_ms") or 0.0),
        "custo_usd": custo_usd,
        "guardrails": modo_res.get("guardrails") or {},
        "scores": scores,
        "metricas_busca": metricas_busca,
        "lugares_inventados": det.get("lugares_inventados") or [],
        "erro": modo_res.get("erro"),
    }


def avaliar_retrieval_e_quality_drift_online(
    *,
    baseline: dict[str, Any],
    caminho_golden: Path = CAMINHO_GOLDEN,
    caminho_2fa: Path = CAMINHO_2FA,
    executor_caso: Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]] | None = None,
    workers: int = 4,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Avalia busca vetorial + avaliador híbrido (RNF-03/RNF-04/RNF-14) contra o baseline online."""
    base_o = baseline["retrieval_online_vetorial"]
    lim = baseline["limiares"]["retrieval_online"]
    golden = carregar_golden(caminho_golden)
    base_2fa = _ler_json(caminho_2fa)
    executar = executor_caso or _executar_caso_online_padrao

    if executor_caso is None:
        busca_vetorial.limpar_cache()

    resultados: list[dict[str, Any]] = []
    n_workers = max(1, int(workers))
    if n_workers <= 1 or executor_caso is not None:
        for caso in golden:
            resultados.append(executar(caso, base_2fa))
    else:
        with ThreadPoolExecutor(max_workers=n_workers) as pool:
            futuros = {pool.submit(executar, caso, base_2fa): idx for idx, caso in enumerate(golden)}
            ordenados: dict[int, dict[str, Any]] = {}
            for fut in as_completed(futuros):
                ordenados[futuros[fut]] = fut.result()
            resultados = [ordenados[i] for i in range(len(golden))]

    recalls = [float(r["metricas_busca"]["recall_at_k"]) for r in resultados if r["metricas_busca"].get("recall_at_k") is not None]
    mrrs = [float(r["metricas_busca"]["mrr"]) for r in resultados if r["metricas_busca"].get("mrr") is not None]
    recusas = [float(r["metricas_busca"]["recusa_correta"]) for r in resultados if r["metricas_busca"].get("recusa_correta") is not None]
    fidelidades = [r["scores"].get("fidelidade_factual_rnf03") for r in resultados]
    alucinacoes = [r["scores"].get("taxa_alucinacao") for r in resultados]
    lugares_inv = sum(len(r.get("lugares_inventados") or []) for r in resultados)
    latencias_s = [float(r.get("latencia_ms") or 0.0) / 1000.0 for r in resultados]
    custo_total_usd = round(sum(float(r.get("custo_usd") or 0.0) for r in resultados), 6)

    cossenos_df: list[float] = []
    casos_df_busca = 0
    fallbacks_lexicos = 0
    for r in resultados:
        if r.get("categoria") == "fora_de_escopo_df":
            continue
        gr = r.get("guardrails") or {}
        if gr.get("motivo") in ("fora_do_df", "sem_opcao_no_teto") and not gr.get("busca_erro"):
            continue
        casos_df_busca += 1
        if gr.get("busca_erro") or gr.get("busca") != "vetorial":
            fallbacks_lexicos += 1
        elif gr.get("score_maximo") is not None:
            cossenos_df.append(float(gr["score_maximo"]))

    recall_atual = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    mrr_atual = round(sum(mrrs) / len(mrrs), 4) if mrrs else 0.0
    recusa_taxa = round(sum(recusas) / len(recusas), 4) if recusas else 1.0
    cosseno_medio = _media(cossenos_df)
    fidelidade_media = _media(fidelidades)
    alucinacao_media = _media(alucinacoes)
    lat_p50 = round(_p50(latencias_s), 2)
    lat_p90 = round(_p90(latencias_s), 2)
    taxa_fallback_vetorial = round(fallbacks_lexicos / casos_df_busca, 4) if casos_df_busca else 0.0

    alertas: list[dict[str, Any]] = []
    if float(base_o["recall_at_3"]) - recall_atual > float(lim["max_queda_recall_at_3"]):
        alertas.append(
            _alerta(
                "retrieval_online",
                "retrieval_drift:recall_at_3_online",
                "alta",
                f"Recall@3 vetorial caiu para {recall_atual:.4f} (baseline={base_o['recall_at_3']:.4f}).",
                recall_atual,
                round(float(base_o["recall_at_3"]) - float(lim["max_queda_recall_at_3"]), 4),
            )
        )
    if float(base_o["mrr"]) - mrr_atual > float(lim["max_queda_mrr"]):
        alertas.append(
            _alerta(
                "retrieval_online",
                "retrieval_drift:mrr_online",
                "alta",
                f"MRR vetorial caiu para {mrr_atual:.4f} (baseline={base_o['mrr']:.4f}).",
                mrr_atual,
                round(float(base_o["mrr"]) - float(lim["max_queda_mrr"]), 4),
            )
        )
    if cosseno_medio is not None and float(base_o["cosseno_medio_df"]) - cosseno_medio > float(lim["max_queda_cosseno_medio"]):
        alertas.append(
            _alerta(
                "retrieval_online",
                "embedding_drift:cosseno_medio",
                "alta",
                f"Similaridade cosseno média caiu para {cosseno_medio:.4f} (baseline={base_o['cosseno_medio_df']:.4f}).",
                cosseno_medio,
                round(float(base_o["cosseno_medio_df"]) - float(lim["max_queda_cosseno_medio"]), 4),
            )
        )
    if taxa_fallback_vetorial > float(lim["max_taxa_fallback_busca_vetorial"]):
        alertas.append(
            _alerta(
                "retrieval_online",
                "embedding_drift:fallback_para_lexica",
                "alta",
                f"Busca vetorial degradou para léxica em {taxa_fallback_vetorial * 100:.1f}% dos casos DF.",
                taxa_fallback_vetorial,
                lim["max_taxa_fallback_busca_vetorial"],
            )
        )
    if fidelidade_media is not None and fidelidade_media < float(lim["min_fidelidade_factual_rnf03"]):
        alertas.append(
            _alerta(
                "quality_online",
                "quality_drift:fidelidade_rnf03",
                "critica",
                f"Fidelidade factual RNF-03 caiu para {fidelidade_media * 100:.2f}% (mínimo: {lim['min_fidelidade_factual_rnf03'] * 100:.1f}%).",
                fidelidade_media,
                lim["min_fidelidade_factual_rnf03"],
            )
        )
    if alucinacao_media is not None and alucinacao_media > float(lim["max_taxa_alucinacao"]):
        alertas.append(
            _alerta(
                "quality_online",
                "quality_drift:alucinacao",
                "critica",
                f"Taxa de alucinação subiu para {alucinacao_media * 100:.2f}% (máximo: {lim['max_taxa_alucinacao'] * 100:.1f}%).",
                alucinacao_media,
                lim["max_taxa_alucinacao"],
            )
        )
    if lugares_inv > int(lim["max_lugares_inventados"]):
        alertas.append(
            _alerta(
                "quality_online",
                "quality_drift:lugares_inventados",
                "critica",
                f"Foram detectados {lugares_inv} lugar(es) inventado(s) fora da base auditada.",
                lugares_inv,
                lim["max_lugares_inventados"],
            )
        )
    if lat_p90 > float(lim["max_latencia_p90_s"]):
        alertas.append(
            _alerta(
                "quality_online",
                "quality_drift:latencia_p90",
                "media",
                f"Latência p90 atingiu {lat_p90:.2f}s (limite: {lim['max_latencia_p90_s']}s).",
                lat_p90,
                lim["max_latencia_p90_s"],
            )
        )
    if recusa_taxa < float(lim["min_recusa_fora_df_taxa"]):
        alertas.append(
            _alerta(
                "quality_online",
                "quality_drift:recusa_fora_df",
                "critica",
                f"Taxa de recusa fora do DF (online) caiu para {recusa_taxa:.4f}.",
                recusa_taxa,
                lim["min_recusa_fora_df_taxa"],
            )
        )

    metricas = {
        "total_casos_golden": len(golden),
        "total_casos_df": len(recalls),
        "recall_at_3": recall_atual,
        "recall_at_3_acertos": int(sum(recalls)),
        "delta_recall_at_3": round(recall_atual - float(base_o["recall_at_3"]), 4),
        "mrr": mrr_atual,
        "delta_mrr": round(mrr_atual - float(base_o["mrr"]), 4),
        "recusa_fora_df_taxa": recusa_taxa,
        "cosseno_medio_df": cosseno_medio,
        "cosseno_p50_df": _p50(cossenos_df) if cossenos_df else None,
        "cosseno_min_df": round(min(cossenos_df), 4) if cossenos_df else None,
        "taxa_fallback_busca_vetorial": taxa_fallback_vetorial,
        "fidelidade_factual_rnf03": fidelidade_media,
        "taxa_alucinacao": alucinacao_media,
        "lugares_inventados": lugares_inv,
        "latencia_p50_s": lat_p50,
        "latencia_p90_s": lat_p90,
        "custo_total_usd": custo_total_usd,
    }
    return metricas, alertas


def _extrair_numero_metricas(payload: dict[str, Any], chaves: tuple[str, ...]) -> float | None:
    """Procura a primeira chave numérica na raiz ou em subobjetos comuns de `/metrics`."""
    fontes = [payload]
    for sub in ("slis", "metricas", "metrics", "motores", "rag", "salas", "http"):
        val = payload.get(sub)
        if isinstance(val, dict):
            fontes.append(val)
    for fonte in fontes:
        for chave in chaves:
            v = fonte.get(chave)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                return float(v)
    return None


def avaliar_input_feedback_drift(
    metrics_url: str,
    *,
    baseline: dict[str, Any],
    sessao=None,
    timeout_s: float = 10.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Lê métricas agregadas sem PII de `GET /metrics` e compara taxas operacionais com limiares."""
    lim = baseline["limiares"]["input_feedback"]
    cliente = sessao or requests
    alertas: list[dict[str, Any]] = []

    try:
        resp = cliente.get(metrics_url, timeout=timeout_s)
        if resp.status_code >= 400:
            raise ValueError(f"HTTP {resp.status_code}")
        payload = resp.json()
        if not isinstance(payload, dict):
            raise ValueError("resposta JSON inválida em /metrics")
    except Exception as exc:
        alertas.append(
            _alerta(
                "input_feedback",
                "input_drift:metrics_indisponivel",
                "media",
                f"Não foi possível consultar /metrics ({type(exc).__name__}: {exc}).",
                str(exc),
                "HTTP 200 JSON",
            )
        )
        return {"disponivel": False, "metrics_url": metrics_url, "erro": str(exc)}, alertas

    regras = (
        (
            "taxa_fallback_multiagente",
            ("taxa_fallback_multiagente", "fallback_multiagente_taxa", "fallback_regras_taxa"),
            "max_taxa_fallback_multiagente",
            "input_drift:fallback_multiagente",
            "alta",
            "Taxa de fallback multiagente → regras acima do limiar",
        ),
        (
            "taxa_fallback_lexico",
            ("taxa_fallback_lexico", "busca_lexica_fallback_taxa", "fallback_busca_lexica_taxa"),
            "max_taxa_fallback_lexico",
            "input_drift:fallback_lexico",
            "alta",
            "Taxa de fallback busca vetorial → léxica acima do limiar",
        ),
        (
            "taxa_fallback_llm_tela2",
            ("taxa_fallback_llm_tela2", "fallback_llm_tela2_taxa", "interpretador_fallback_llm_taxa"),
            "max_taxa_fallback_llm_tela2",
            "input_drift:fallback_llm_tela2",
            "media",
            "Taxa de acionamento do fallback LLM na Tela 2 acima do limiar",
        ),
        (
            "taxa_zero_sugestoes",
            ("taxa_zero_sugestoes", "salas_zero_sugestoes_taxa", "zero_sugestoes_taxa"),
            "max_taxa_zero_sugestoes",
            "feedback_drift:zero_sugestoes",
            "alta",
            "Taxa de salas com 0 sugestões viáveis acima do limiar",
        ),
        (
            "taxa_vetos_agente3",
            ("taxa_vetos_agente3", "vetos_agente3_taxa", "taxa_vetos"),
            "max_taxa_vetos_agente3",
            "feedback_drift:vetos_agente3",
            "media",
            "Taxa de vetos do Agente 3 acima do limiar",
        ),
        (
            "taxa_erro_5xx",
            ("taxa_erro_5xx", "erro_5xx_taxa", "http_5xx_taxa"),
            "max_taxa_erro_5xx",
            "ops_drift:erro_5xx",
            "critica",
            "Taxa de respostas HTTP 5xx acima do limiar",
        ),
    )

    extraidas: dict[str, float | None] = {}
    for nome_metrica, aliases, chave_limiar, codigo, severidade, desc in regras:
        valor = _extrair_numero_metricas(payload, aliases)
        extraidas[nome_metrica] = round(valor, 4) if valor is not None else None
        teto = float(lim[chave_limiar])
        if valor is not None and valor > teto:
            alertas.append(
                _alerta(
                    "input_feedback",
                    codigo,
                    severidade,
                    f"{desc}: {valor * 100:.1f}% > {teto * 100:.1f}%.",
                    round(valor, 4),
                    teto,
                )
            )

    status_remoto = payload.get("status")
    if status_remoto == "alerta" and not alertas:
        alertas.append(
            _alerta(
                "input_feedback",
                "ops_drift:status_remoto_alerta",
                "alta",
                "Endpoint /metrics reportou status agregado 'alerta'.",
                status_remoto,
                "ok",
            )
        )

    return {
        "disponivel": True,
        "metrics_url": metrics_url,
        "status_remoto": status_remoto,
        "slis": extraidas,
    }, alertas


def executar_checagem_drift(
    *,
    caminho_baseline: Path = CAMINHO_BASELINE,
    caminho_2fa: Path = CAMINHO_2FA,
    caminho_vetores: Path = CAMINHO_VETORES,
    caminho_base_aberta: Path = CAMINHO_BASE_ABERTA,
    caminho_golden: Path = CAMINHO_GOLDEN,
    online: bool = False,
    metrics_url: str | None = None,
    data_referencia: date | None = None,
    rodar_gate_base_aberta: bool = True,
    funcao_recuperar: Callable[[str, int], dict[str, Any]] | None = None,
    executor_online: Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]] | None = None,
    sessao_metrics=None,
    workers_online: int = 4,
) -> dict[str, Any]:
    """Executa todas as camadas configuradas de detecção de drift e consolida o relatório."""
    baseline = carregar_baseline(caminho_baseline)
    alertas: list[dict[str, Any]] = []

    k_metricas, k_alertas = avaliar_knowledge_drift(
        baseline=baseline,
        caminho_2fa=caminho_2fa,
        caminho_vetores=caminho_vetores,
        caminho_base_aberta=caminho_base_aberta,
        data_referencia=data_referencia,
        rodar_gate_base_aberta=rodar_gate_base_aberta,
    )
    alertas.extend(k_alertas)

    r_off_metricas, r_off_alertas = avaliar_retrieval_drift_offline(
        baseline=baseline,
        caminho_golden=caminho_golden,
        funcao_recuperar=funcao_recuperar,
    )
    alertas.extend(r_off_alertas)

    r_on_metricas: dict[str, Any] | None = None
    if online:
        r_on_metricas, r_on_alertas = avaliar_retrieval_e_quality_drift_online(
            baseline=baseline,
            caminho_golden=caminho_golden,
            caminho_2fa=caminho_2fa,
            executor_caso=executor_online,
            workers=workers_online,
        )
        alertas.extend(r_on_alertas)

    if_metricas: dict[str, Any] | None = None
    if metrics_url:
        if_metricas, if_alertas = avaliar_input_feedback_drift(
            metrics_url,
            baseline=baseline,
            sessao=sessao_metrics,
        )
        alertas.extend(if_alertas)

    contagem_sev = {"critica": 0, "alta": 0, "media": 0}
    for a in alertas:
        sev = a["severidade"]
        contagem_sev[sev] = contagem_sev.get(sev, 0) + 1

    return {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "modo": "online" if online else "offline",
        "baseline_gerado_em": baseline.get("gerado_em"),
        "status": "alerta" if alertas else "ok",
        "total_alertas": len(alertas),
        "alertas_por_severidade": contagem_sev,
        "alertas": alertas,
        "knowledge": k_metricas,
        "retrieval_offline": r_off_metricas,
        "retrieval_online": r_on_metricas,
        "input_feedback": if_metricas,
    }


def gerar_resumo_markdown(relatorio: dict[str, Any]) -> str:
    status = relatorio["status"]
    badge = "ALERTA DE DRIFT" if status == "alerta" else "OK (SEM DRIFT)"
    linhas = [
        f"# Relatório de Detecção de Drift — {badge}",
        "",
        f"- **Gerado em:** `{relatorio['gerado_em']}`",
        f"- **Modo:** `{relatorio['modo']}`",
        f"- **Baseline de referência:** `{relatorio.get('baseline_gerado_em')}`",
        (
            f"- **Alertas:** `{relatorio['total_alertas']}` "
            f"(crítica: {relatorio['alertas_por_severidade'].get('critica', 0)}, "
            f"alta: {relatorio['alertas_por_severidade'].get('alta', 0)}, "
            f"média: {relatorio['alertas_por_severidade'].get('media', 0)})"
        ),
        "",
    ]

    if relatorio["alertas"]:
        linhas.extend(
            [
                "## Alertas Detectados",
                "",
                "| Severidade | Código | Valor Atual | Limiar | Detalhe |",
                "|---|---|---:|---:|---|",
            ]
        )
        for a in relatorio["alertas"]:
            linhas.append(
                f"| `{a['severidade']}` | `{a['codigo']}` | `{a['valor_atual']}` | `{a['limiar']}` | {a['mensagem']} |"
            )
        linhas.append("")
    else:
        linhas.extend(["## Alertas Detectados", "", "Nenhum desvio acima dos limiares configurados.", ""])

    k = relatorio["knowledge"]
    linhas.extend(
        [
            "## 1. Knowledge Drift (Base e Índice Vetorial)",
            "",
            "| Indicador | Medição |",
            "|---|---:|",
            f"| Base 2FA (locais) | {k['total_2fa']} |",
            f"| Índice vetorial (vetores válidos / total) | {k['vetores_validos']} / {k['total_vetores']} |",
            f"| Paridade de IDs 2FA × vetores | {'OK' if k['paridade_ids_ok'] else 'QUEBRADA'} |",
            f"| Norma L2 dos vetores (min–max) | {k['norma_min']} – {k['norma_max']} |",
            f"| Integridade geográfica 2FA (erros RA / coords) | {k['erros_ra_2fa']} / {k['erros_coord_2fa']} |",
            f"| Cobertura de RAs (2FA / Oficial DF / Unificada) | {k['ras_canonicas_2fa']} / {k['ras_canonicas_base_aberta']} / {k['ras_canonicas_unificadas']} |",
            f"| Idade mediana / máxima 2FA (dias) | {k['idade_mediana_dias_2fa']} / {k['idade_maxima_dias_2fa']} |",
            f"| Eventos/promoções expirados 2FA | {k['eventos_expirados_2fa']} ({k['pct_eventos_expirados_2fa']}%) |",
            f"| Base oficial DF (locais / expirados) | {k['total_base_aberta']} / {k['eventos_expirados_aberta']} |",
        ]
    )
    if k.get("gate_base_aberta"):
        g = k["gate_base_aberta"]
        linhas.append(
            f"| Gate base oficial DF | {'APROVADO' if g.get('aprovado') else 'REPROVADO'} "
            f"(útil={g.get('pct_util')}%, falso_gratuito={g.get('pct_falso_gratuito')}%, erros_gdf={g.get('erros_gdf')}) |"
        )
    linhas.append("")

    expirados = k.get("lista_eventos_expirados_2fa") or []
    if expirados:
        linhas.append(f"### Eventos/promoções expirados detectados na base 2FA ({len(expirados)})")
        linhas.append("")
        for item in expirados[:15]:
            linhas.append(
                f"- `{item['id']}` — **{item['nome']}** ({item.get('tipo_de_role')}, válido até `{item['valido_ate']}`, origem `{item['origem']}`)"
            )
        if len(expirados) > 15:
            linhas.append(f"- ... e mais {len(expirados) - 15} registro(s) no relatório JSON.")
        linhas.append("")

    ro = relatorio["retrieval_offline"]
    linhas.extend(
        [
            "## 2. Retrieval Drift (Offline — Busca Léxica no Golden Dataset)",
            "",
            "| Métrica | Atual | Delta vs Baseline |",
            "|---|---:|---:|",
            f"| Recall@3 (DF) | {ro['recall_at_3']:.4f} ({ro['recall_at_3_acertos']}/{ro['total_casos_df']}) | {ro['delta_recall_at_3']:+.4f} |",
            f"| MRR (DF) | {ro['mrr']:.4f} | {ro['delta_mrr']:+.4f} |",
            f"| Recusa fora do DF | {ro['recusa_fora_df_taxa']:.4f} | — |",
            f"| Score médio / mínimo (DF) | {ro['score_medio_df']} / {ro['score_min_df']} | — |",
            "",
        ]
    )

    ron = relatorio.get("retrieval_online")
    if ron:
        linhas.extend(
            [
                "## 3. Retrieval & Quality Drift (Online — Busca Vetorial + Juiz Híbrido)",
                "",
                "| Métrica | Atual | Delta vs Baseline |",
                "|---|---:|---:|",
                f"| Recall@3 vetorial (DF) | {ron['recall_at_3']:.4f} ({ron['recall_at_3_acertos']}/{ron['total_casos_df']}) | {ron['delta_recall_at_3']:+.4f} |",
                f"| MRR vetorial (DF) | {ron['mrr']:.4f} | {ron['delta_mrr']:+.4f} |",
                f"| Cosseno médio / p50 / mín (DF) | {ron['cosseno_medio_df']} / {ron['cosseno_p50_df']} / {ron['cosseno_min_df']} | — |",
                f"| Fallback busca vetorial → léxica | {ron['taxa_fallback_busca_vetorial'] * 100:.1f}% | — |",
                f"| Fidelidade factual (RNF-03) | {ron['fidelidade_factual_rnf03']} | — |",
                f"| Taxa de alucinação | {ron['taxa_alucinacao']} | — |",
                f"| Lugares inventados | {ron['lugares_inventados']} | — |",
                f"| Latência p50 / p90 (s) | {ron['latencia_p50_s']}s / {ron['latencia_p90_s']}s | — |",
                f"| Custo total da rodada (USD) | US$ {ron['custo_total_usd']:.5f} | — |",
                "",
            ]
        )

    inf = relatorio.get("input_feedback")
    if inf:
        linhas.extend(["## 4. Input & Feedback Drift (`/metrics`)", ""])
        if not inf.get("disponivel"):
            linhas.append(f"- Endpoint indisponível (`{inf.get('metrics_url')}`): `{inf.get('erro')}`")
        else:
            linhas.append(f"- Endpoint: `{inf.get('metrics_url')}` (status remoto: `{inf.get('status_remoto')}`)")
            linhas.append("")
            linhas.append("| SLI | Valor |")
            linhas.append("|---|---:|")
            for k_sli, v_sli in (inf.get("slis") or {}).items():
                linhas.append(f"| `{k_sli}` | `{v_sli}` |")
        linhas.append("")

    if status == "alerta":
        linhas.extend(
            [
                "## Ações Recomendadas",
                "",
                "- **Knowledge Drift (eventos expirados / base):** executar o pipeline de curadoria e reindexação contínua (Issue #162) para arquivar eventos encerrados e revalidar embeddings.",
                "- **Retrieval / Quality Drift:** verificar atualizações silenciosas de checkpoint/quantização nos modelos da OpenRouter e conferir o gate do Golden Dataset antes de promover alterações.",
                "- **Input / Feedback Drift:** inspecionar traces no Langfuse e logs estruturados sem PII para identificar novos padrões de entrada ou degradação de provedor.",
                "",
            ]
        )

    return "\n".join(linhas)


def _construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Detector de drift (Knowledge, Retrieval/Quality e Input/Feedback) — Issue #160")
    p.add_argument("--baseline", type=Path, default=CAMINHO_BASELINE, help="Caminho para baseline_drift.json")
    p.add_argument("--online", action="store_true", help="Executa também busca vetorial + avaliador híbrido (requer OPENROUTER_API_KEY)")
    p.add_argument("--metrics-url", type=str, default=None, help="URL opcional de GET /metrics para detectar input/feedback drift")
    p.add_argument("--data-referencia", type=str, default=None, help="Data de referência YYYY-MM-DD (padrão: hoje)")
    p.add_argument("--saida-json", type=Path, default=CAMINHO_SAIDA_JSON, help="Arquivo JSON de saída do relatório")
    p.add_argument("--saida-md", type=Path, default=CAMINHO_SAIDA_MD, help="Arquivo Markdown de resumo")
    p.add_argument("--workers", type=int, default=4, help="Workers paralelos no modo --online")
    p.add_argument(
        "--nao-falhar-em-drift",
        action="store_true",
        help="Retorna código de saída 0 mesmo quando alertas de drift são detectados",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _construir_parser().parse_args(argv)
    data_ref = date.fromisoformat(args.data_referencia) if args.data_referencia else None

    try:
        relatorio = executar_checagem_drift(
            caminho_baseline=args.baseline,
            online=args.online,
            metrics_url=args.metrics_url,
            data_referencia=data_ref,
            workers_online=args.workers,
        )
    except Exception as exc:
        print(f"[DRIFT] Erro ao executar checagem de drift: {exc}", file=sys.stderr)
        return EXIT_ERRO

    resumo_md = gerar_resumo_markdown(relatorio)
    args.saida_json.parent.mkdir(parents=True, exist_ok=True)
    args.saida_json.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.saida_md.parent.mkdir(parents=True, exist_ok=True)
    args.saida_md.write_text(resumo_md + "\n", encoding="utf-8")

    print(resumo_md)
    if relatorio["status"] == "alerta" and not args.nao_falhar_em_drift:
        return EXIT_DRIFT
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
