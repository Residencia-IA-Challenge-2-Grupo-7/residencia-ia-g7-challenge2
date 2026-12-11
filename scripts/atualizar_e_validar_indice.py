"""Pipeline automatizado de atualização e reindexação contínua do RAG (Issue #162).

Opera sempre sobre uma cópia isolada de **staging** antes de tocar nos arquivos de produção:
1. Higiene temporal (`expira_em < hoje` + auditoria de `horario_funcionamento` via
   `src.salas.horario_lugar.funcionamento_do_lugar`) e validação de esquema/taxonomia (`src/rag/taxonomia.py`).
2. Gate da base oficial (`eval/gate_base_oficial.py`) e invariantes completos da base
   (coordenadas dentro do DF via `dentro_do_df`, `resolver_ra` com tratamento de `ValueError`,
   paridade exata `ids_aprovados == ids_vetoriais`, vetores 3.072 dims finitos com norma unitária
   e margem segura de `min_lugares` compatível com expurgo de expirados).
3. Reindexação incremental não destrutiva (`banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)`).
4. Gate de regressão no Golden Dataset usando os retrievers reais de produção:
   - Offline (padrão): `src/rag/busca_lexica.simular_recuperacao_rag` comparado contra
     `retrieval_offline_lexica` e `limiares.retrieval_offline` de `eval/baseline_drift.json`,
     somado à checagem de degeneração dos embeddings do staging.
   - Online (opcional via `--online` quando `OPENROUTER_API_KEY` estiver disponível):
     `src/rag/busca_lexica.recuperar_com_guardrails(..., busca="vetorial")` contra
     `retrieval_online_vetorial` e `limiares.retrieval_online`.
5. Promoção atômica dos `.json` e `.csv` (`banco_aprovado_2fa.{json,csv}` e
   `banco_vetorial_embeddings.{json,csv}`) se todos os gates passarem; caso contrário, aborta com
   exit code != 0, preserva intacta a versão anterior e grava relatório detalhado.

Uso:
    PYTHONPATH=. python scripts/atualizar_e_validar_indice.py --dry-run
    PYTHONPATH=. python scripts/atualizar_e_validar_indice.py --relatorio eval/resultados/retreino_rag_ultimo.json
    PYTHONPATH=. python scripts/atualizar_e_validar_indice.py --online
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

# Silencia ruído do Langfuse quando executado offline sem chave configurada
if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
    os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
    logging.getLogger("langfuse").setLevel(logging.CRITICAL)

from eval.gate_base_oficial import BASE_OFICIAL_PATH, avaliar_gate_amostral
from src.logistica.transporte_df import resolver_ra
from src.rag import banco_vetorial, busca_lexica, busca_vetorial, llm_rag
from src.rag.banco_vetorial import DIMENSOES_EMBEDDING, _vetor_embedding_valido
from src.rag.coletor_dados_abertos import dentro_do_df
from src.rag.taxonomia import validar_par_taxonomia
from src.salas.horario_lugar import funcionamento_do_lugar
from src.telemetria.evals_semana3 import calcular_metricas_busca

if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
    logging.getLogger("langfuse").setLevel(logging.CRITICAL)

BANCO_APROVADO_PADRAO = RAIZ / "data" / "banco_aprovado_2fa.json"
BANCO_VETORIAL_PADRAO = RAIZ / "data" / "banco_vetorial_embeddings.json"
GOLDEN_DATASET_PADRAO = RAIZ / "data" / "golden_dataset_semana3.json"
BASELINE_DRIFT_PADRAO = RAIZ / "eval" / "baseline_drift.json"
RELATORIO_PADRAO = RAIZ / "eval" / "resultados" / "retreino_rag_ultimo.json"

# Margem padrão sobre `knowledge.total_2fa` para permitir expurgo de eventos expirados
# sem falsos bloqueios (ex.: 289 -> mínimo 245, tolerando até ~15% de expurgo/limpeza).
MARGEM_EXPURGO_PADRAO = 0.15
TOLERANCIA_NORMA_PADRAO = 0.05


def _parse_data_expiracao(valor: Any) -> date | None:
    if not valor:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        if len(texto) == 10:
            return date.fromisoformat(texto)
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _numero_finito(valor: Any) -> bool:
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(valor)
    )


def _detectar_expiracao_horario(item: dict[str, Any], hoje: date) -> date | None:
    """Reutiliza `funcionamento_do_lugar` (mesmo parser do runtime) para detectar datas encerradas.

    Espelha `eval/checar_drift.py:_validade_do_lugar` (#171): a última data
    válida é `valido_ate` combinada com o teto de `datas` (o menor dos dois).
    Só olhar `func.datas` perdia expirados só-via-`valido_ate`
    (ex.: "Somente até o final de julho" → `datas=set()`, `valido_ate` passado).
    """
    try:
        func = funcionamento_do_lugar(item, hoje.year)
    except Exception:
        return None
    ultima = func.valido_ate
    if func.datas:
        ultima_datas = max(func.datas)
        ultima = min(ultima, ultima_datas) if ultima else ultima_datas
    if ultima is not None and ultima < hoje:
        return ultima
    return None


def _resolver_min_lugares(baseline_cfg: dict[str, Any]) -> int:
    """Deriva `min_lugares` do baseline canônico com margem compatível com expurgo de expirados."""
    invariantes = baseline_cfg.get("invariantes") or {}
    if "min_lugares_oficial" in invariantes:
        return max(1, int(invariantes["min_lugares_oficial"]))
    knowledge = baseline_cfg.get("knowledge") or {}
    total_2fa = int(knowledge.get("total_2fa") or 0)
    if total_2fa <= 0:
        return 1
    margem = max(1, math.ceil(total_2fa * MARGEM_EXPURGO_PADRAO))
    return max(1, total_2fa - margem)


def filtrar_expirados_e_validar_esquema(
    registros: list[dict[str, Any]],
    *,
    hoje: date,
    remover_expirados_texto: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Remove registros vencidos (`expira_em < hoje`), audita `horario_funcionamento` e valida esquema/taxonomia."""
    ativos: list[dict[str, Any]] = []
    expirados_ids: list[str] = []
    expirados_horario_ids: list[str] = []
    erros_esquema: list[str] = []
    ids_vistos: set[str] = set()

    for idx, item in enumerate(registros):
        if not isinstance(item, dict):
            erros_esquema.append(f"registro[{idx}]: não é objeto JSON")
            continue

        item_id = str(item.get("id") or "").strip()
        exp = _parse_data_expiracao(item.get("expira_em"))
        if exp is not None and exp < hoje:
            expirados_ids.append(item_id or f"idx_{idx}")
            continue

        exp_horario = _detectar_expiracao_horario(item, hoje)
        if exp_horario is not None:
            expirados_horario_ids.append(item_id or f"idx_{idx}")
            if remover_expirados_texto:
                expirados_ids.append(item_id or f"idx_{idx}")
                continue

        if not item_id:
            erros_esquema.append(f"registro[{idx}]: campo 'id' ausente")
        elif item_id in ids_vistos:
            erros_esquema.append(f"registro[{idx}]: id duplicado '{item_id}'")
        else:
            ids_vistos.add(item_id)

        if not str(item.get("nome") or "").strip():
            erros_esquema.append(f"{item_id or idx}: campo 'nome' ausente")
        if not str(item.get("regiao_administrativa") or "").strip():
            erros_esquema.append(f"{item_id or idx}: campo 'regiao_administrativa' ausente")

        macro = item.get("macro_categoria")
        sub = item.get("subcategoria")
        if (macro is not None or sub is not None) and not validar_par_taxonomia(
            str(macro or ""), str(sub or "")
        ):
            erros_esquema.append(
                f"{item_id or idx}: par de taxonomia inválido ({macro!r}, {sub!r})"
            )

        ativos.append(item)

    resumo = {
        "total_entrada": len(registros),
        "expirados_removidos": len(expirados_ids),
        "expirados_ids": expirados_ids[:20],
        "expirados_horario_detectados": len(expirados_horario_ids),
        "expirados_horario_ids": expirados_horario_ids[:20],
        "remover_expirados_texto": remover_expirados_texto,
        "total_ativos": len(ativos),
        "erros_esquema": erros_esquema[:20],
        "total_erros_esquema": len(erros_esquema),
        "aprovado": len(erros_esquema) == 0 and len(ativos) > 0,
    }
    return ativos, resumo


def validar_invariantes_base(
    aprovados: list[dict[str, Any]],
    vetoriais: list[dict[str, Any]],
    *,
    min_lugares: int = 1,
    norma_tolerancia: float = TOLERANCIA_NORMA_PADRAO,
) -> dict[str, Any]:
    """Valida invariantes da base: coordenadas no DF, `resolver_ra`, paridade exata de IDs e vetores unitários."""
    sem_coord: list[str] = []
    fora_df: list[str] = []
    sem_ra: list[str] = []
    ids_aprovados: set[str] = set()

    for idx, item in enumerate(aprovados):
        item_id = str(item.get("id") or f"idx_{idx}")
        ids_aprovados.add(item_id)
        lat = item.get("lat")
        lng = item.get("lng")
        if not (_numero_finito(lat) and _numero_finito(lng)):
            sem_coord.append(item_id)
        elif not dentro_do_df(float(lat), float(lng)):
            fora_df.append(item_id)

        ra = str(item.get("regiao_administrativa") or "").strip()
        if not ra:
            sem_ra.append(item_id)
        else:
            try:
                if not resolver_ra(ra):
                    sem_ra.append(item_id)
            except ValueError:
                sem_ra.append(item_id)

    vetores_invalidos: list[str] = []
    norma_fora_faixa: list[str] = []
    ids_vetoriais: set[str] = set()
    ids_vetoriais_duplicados: list[str] = []
    assinaturas_vetores: set[tuple[float, ...]] = set()
    vetores_validos_count = 0

    for idx, item in enumerate(vetoriais):
        item_id = str(item.get("id") or f"idx_{idx}")
        if item_id in ids_vetoriais:
            ids_vetoriais_duplicados.append(item_id)
        ids_vetoriais.add(item_id)

        vec = item.get("embedding_vector")
        if not _vetor_embedding_valido(vec):
            vetores_invalidos.append(item_id)
            continue

        norma = math.sqrt(sum(float(x) * float(x) for x in vec))
        if abs(norma - 1.0) > norma_tolerancia:
            norma_fora_faixa.append(item_id)
            continue

        vetores_validos_count += 1
        # Assinatura compacta das primeiras 16 + últimas 8 coordenadas para detectar colapso/duplicação massiva
        assinatura = tuple(round(float(x), 5) for x in (vec[:16] + vec[-8:]))
        assinaturas_vetores.add(assinatura)

    sem_vetor = sorted(ids_aprovados - ids_vetoriais)
    vetores_orfaos = sorted(ids_vetoriais - ids_aprovados)
    vetores_duplicados_conteudo = max(0, vetores_validos_count - len(assinaturas_vetores))
    # Degeneração: se >= 2 vetores válidos colapsaram para exatamente o mesmo vetor (ou > 5% idênticos)
    taxa_vetores_unicos = (
        round(len(assinaturas_vetores) / vetores_validos_count, 4)
        if vetores_validos_count > 0
        else 0.0
    )
    embeddings_degenerados = (
        vetores_validos_count >= 2
        and (len(assinaturas_vetores) <= 1 or taxa_vetores_unicos < 0.95)
    )

    quantidade_ok = (
        len(aprovados) >= min_lugares
        and len(vetoriais) == len(aprovados)
        and len(ids_vetoriais_duplicados) == 0
    )
    aprovado = (
        quantidade_ok
        and len(sem_coord) == 0
        and len(fora_df) == 0
        and len(sem_ra) == 0
        and len(vetores_invalidos) == 0
        and len(norma_fora_faixa) == 0
        and len(sem_vetor) == 0
        and len(vetores_orfaos) == 0
        and not embeddings_degenerados
    )
    return {
        "total_aprovados": len(aprovados),
        "total_vetoriais": len(vetoriais),
        "min_lugares_esperado": min_lugares,
        "dimensoes_esperadas": DIMENSOES_EMBEDDING,
        "sem_coordenadas": len(sem_coord),
        "fora_do_df": len(fora_df),
        "sem_ra_valida": len(sem_ra),
        "vetores_invalidos": len(vetores_invalidos),
        "norma_fora_faixa": len(norma_fora_faixa),
        "ids_sem_vetor": len(sem_vetor),
        "vetores_orfaos": len(vetores_orfaos),
        "ids_vetoriais_duplicados": len(ids_vetoriais_duplicados),
        "vetores_duplicados_conteudo": vetores_duplicados_conteudo,
        "taxa_vetores_unicos": taxa_vetores_unicos,
        "embeddings_degenerados": embeddings_degenerados,
        "amostra_erros": {
            "sem_coordenadas": sem_coord[:5],
            "fora_do_df": fora_df[:5],
            "sem_ra_valida": sem_ra[:5],
            "vetores_invalidos": vetores_invalidos[:5],
            "norma_fora_faixa": norma_fora_faixa[:5],
            "ids_sem_vetor": sem_vetor[:5],
            "vetores_orfaos": vetores_orfaos[:5],
        },
        "aprovado": aprovado,
    }


def _adaptar_para_metricas_busca(rec: dict[str, Any], *, busca: str) -> dict[str, Any]:
    """Adapta saída do retriever real de produção para `calcular_metricas_busca`."""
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
        "busca": busca,
        "guardrails": rec.get("guardrails") or {},
    }


def _gabarito_caso(caso: dict[str, Any]) -> dict[str, Any]:
    return {
        "categoria": caso.get("categoria", "df"),
        "locais_gabarito": caso.get("locais_gabarito") or [],
        "criterios_rnf04": caso.get("criterios_rnf04") or [],
    }


def _ler_parametros_baseline(
    baseline: dict[str, Any],
    *,
    modo: str,
    tolerancia_override: float | None = None,
) -> tuple[float, float, float, float, float]:
    """Extrai `(baseline_recall, baseline_mrr, max_queda_recall, max_queda_mrr, min_recusa_fora_df)`."""
    if modo == "vetorial":
        bloco = baseline.get("retrieval_online_vetorial") or {}
        lim = (baseline.get("limiares") or {}).get("retrieval_online") or {}
        default_tol = 0.10
    else:
        bloco = baseline.get("retrieval_offline_lexica") or {}
        lim = (baseline.get("limiares") or {}).get("retrieval_offline") or {}
        default_tol = 0.05

    # Retrocompatibilidade com fixtures simplificadas de teste
    base_recall = float(bloco.get("recall_at_3", baseline.get("recall_at_3", 0.0)))
    base_mrr = float(bloco.get("mrr", baseline.get("mrr", 0.0)))
    max_queda_recall = float(
        tolerancia_override
        if tolerancia_override is not None
        else lim.get("max_queda_recall_at_3", baseline.get("tolerancia_regressao", default_tol))
    )
    max_queda_mrr = float(
        tolerancia_override
        if tolerancia_override is not None
        else lim.get("max_queda_mrr", baseline.get("tolerancia_regressao", default_tol))
    )
    min_recusa = float(lim.get("min_recusa_fora_df_taxa", 1.0))
    return base_recall, base_mrr, max_queda_recall, max_queda_mrr, min_recusa


def avaliar_regressao_golden(
    aprovados_staging: list[dict[str, Any]],
    golden_path: Path = GOLDEN_DATASET_PADRAO,
    baseline_path: Path = BASELINE_DRIFT_PADRAO,
    *,
    top_k: int = 3,
    tolerancia: float | None = None,
    vetoriais_staging_path: Path | None = None,
    executar_online: bool = False,
) -> dict[str, Any]:
    """Avalia `Recall@3`, `MRR` e recusa fora do DF com o retriever real de produção sobre o staging."""
    golden_bruto = json.loads(golden_path.read_text(encoding="utf-8"))
    casos = [c for c in golden_bruto if isinstance(c, dict) and c.get("pergunta")]
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

    (
        base_recall,
        base_mrr,
        max_queda_recall,
        max_queda_mrr,
        min_recusa_fora_df,
    ) = _ler_parametros_baseline(baseline, modo="lexica", tolerancia_override=tolerancia)
    limiar_recall = round(max(0.0, base_recall - max_queda_recall), 4)
    limiar_mrr = round(max(0.0, base_mrr - max_queda_mrr), 4)

    # Injeta a base de staging no retriever real de produção (`src/rag/busca_lexica.py`)
    orig_carregar = busca_lexica.carregar_base_oficial_leticia
    busca_lexica.carregar_base_oficial_leticia = lambda: list(aprovados_staging)
    try:
        recalls: list[float] = []
        mrrs: list[float] = []
        recusas_corretas: list[float] = []
        falhas: list[dict[str, Any]] = []

        for caso in casos:
            gab = _gabarito_caso(caso)
            rec = busca_lexica.simular_recuperacao_rag(str(caso["pergunta"]), top_k=top_k)
            modo_adaptado = _adaptar_para_metricas_busca(rec, busca="lexica")
            mb = calcular_metricas_busca(gab, modo_adaptado)

            if mb["recall_at_k"] is not None:
                recalls.append(float(mb["recall_at_k"]))
                if mb["recall_at_k"] < 1.0:
                    falhas.append(
                        {
                            "id": caso.get("id"),
                            "gabarito": gab["locais_gabarito"],
                            "recuperados": [f.get("nome") for f in modo_adaptado["fontes_utilizadas"]],
                        }
                    )
            if mb["mrr"] is not None:
                mrrs.append(float(mb["mrr"]))
            if mb["recusa_correta"] is not None:
                recusas_corretas.append(float(mb["recusa_correta"]))
    finally:
        busca_lexica.carregar_base_oficial_leticia = orig_carregar

    acertos = int(sum(recalls))
    recall_atual = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    mrr_atual = round(sum(mrrs) / len(mrrs), 4) if mrrs else 0.0
    recusa_taxa = round(sum(recusas_corretas) / len(recusas_corretas), 4) if recusas_corretas else 1.0

    offline_ok = (
        bool(recalls)
        and recall_atual >= limiar_recall
        and mrr_atual >= limiar_mrr
        and recusa_taxa >= min_recusa_fora_df
    )

    resultado_online: dict[str, Any] | None = None
    online_ok = True
    openrouter_disponivel = bool(os.environ.get("OPENROUTER_API_KEY")) and (
        (os.environ.get("OFFLINE") or "").strip().lower() not in {"1", "true", "sim", "yes"}
    )
    if executar_online and openrouter_disponivel and vetoriais_staging_path and vetoriais_staging_path.exists():
        (
            base_rec_on,
            base_mrr_on,
            max_q_rec_on,
            max_q_mrr_on,
            min_recusa_on,
        ) = _ler_parametros_baseline(baseline, modo="vetorial", tolerancia_override=tolerancia)
        lim_rec_on = round(max(0.0, base_rec_on - max_q_rec_on), 4)
        lim_mrr_on = round(max(0.0, base_mrr_on - max_q_mrr_on), 4)

        orig_carregar_on = busca_lexica.carregar_base_oficial_leticia
        orig_caminho_vet = busca_vetorial.CAMINHO_VETORES
        busca_lexica.carregar_base_oficial_leticia = lambda: list(aprovados_staging)
        busca_vetorial.CAMINHO_VETORES = str(vetoriais_staging_path)
        busca_vetorial.carregar_vetores.cache_clear()
        try:
            recalls_on: list[float] = []
            mrrs_on: list[float] = []
            recusas_on: list[float] = []
            for caso in casos:
                gab = _gabarito_caso(caso)
                guard, roles = busca_lexica.recuperar_com_guardrails(
                    str(caso["pergunta"]), top_k=top_k, busca="vetorial"
                )
                resposta = (
                    busca_lexica._etapa_generation(str(caso["pergunta"]), roles)
                    if guard.permitido
                    else " ".join(guard.avisos)
                )
                rec_on = {
                    "resposta_ia": resposta,
                    "roles_recuperados": roles,
                    "guardrails": guard.para_json(),
                }
                mb = calcular_metricas_busca(gab, _adaptar_para_metricas_busca(rec_on, busca="vetorial"))
                if mb["recall_at_k"] is not None:
                    recalls_on.append(float(mb["recall_at_k"]))
                if mb["mrr"] is not None:
                    mrrs_on.append(float(mb["mrr"]))
                if mb["recusa_correta"] is not None:
                    recusas_on.append(float(mb["recusa_correta"]))
        finally:
            busca_lexica.carregar_base_oficial_leticia = orig_carregar_on
            busca_vetorial.CAMINHO_VETORES = orig_caminho_vet
            busca_vetorial.carregar_vetores.cache_clear()

        rec_on_val = round(sum(recalls_on) / len(recalls_on), 4) if recalls_on else 0.0
        mrr_on_val = round(sum(mrrs_on) / len(mrrs_on), 4) if mrrs_on else 0.0
        recusa_on_val = round(sum(recusas_on) / len(recusas_on), 4) if recusas_on else 1.0
        online_ok = (
            bool(recalls_on)
            and rec_on_val >= lim_rec_on
            and mrr_on_val >= lim_mrr_on
            and recusa_on_val >= min_recusa_on
        )
        resultado_online = {
            "retriever": "src.rag.busca_vetorial",
            "casos_df": len(recalls_on),
            "acertos": int(sum(recalls_on)),
            "recall_at_3": rec_on_val,
            "baseline_recall_at_3": base_rec_on,
            "limiar_minimo_recall": lim_rec_on,
            "mrr": mrr_on_val,
            "baseline_mrr": base_mrr_on,
            "limiar_minimo_mrr": lim_mrr_on,
            "recusa_fora_df_taxa": recusa_on_val,
            "aprovado": online_ok,
        }

    return {
        "retriever": "src.rag.busca_lexica",
        "top_k": top_k,
        "casos_avaliados": len(recalls),
        "total_casos_golden": len(casos),
        "acertos": acertos,
        "recall_at_3": recall_atual,
        "baseline_recall_at_3": base_recall,
        "tolerancia": max_queda_recall,
        "limiar_minimo": limiar_recall,
        "delta_vs_baseline": round(recall_atual - base_recall, 4),
        "mrr": mrr_atual,
        "baseline_mrr": base_mrr,
        "limiar_minimo_mrr": limiar_mrr,
        "delta_mrr": round(mrr_atual - base_mrr, 4),
        "recusa_fora_df_taxa": recusa_taxa,
        "min_recusa_fora_df_taxa": min_recusa_fora_df,
        "online_vetorial": resultado_online,
        "falhas": falhas[:10],
        "aprovado": offline_ok and online_ok,
    }


def _exportar_csv_se_ausente(json_path: Path, csv_path: Path) -> None:
    """Garante que o arquivo `.csv` espelho exista no staging para promoção sincronizada."""
    if csv_path.exists():
        return
    registros = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(registros, list) or not registros:
        return
    chaves: list[str] = []
    vistas: set[str] = set()
    for reg in registros:
        if isinstance(reg, dict):
            for k in reg.keys():
                if k not in vistas:
                    vistas.add(k)
                    chaves.append(k)
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=chaves)
        writer.writeheader()
        for reg in registros:
            if not isinstance(reg, dict):
                continue
            linha = {
                k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                for k, v in reg.items()
            }
            writer.writerow(linha)


def _sincronizar_vetores_em_staging(
    staging_aprovado: Path,
    staging_vetorial: Path,
    staging_dir: Path,
    *,
    sincronizador: Callable[..., list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Executa `banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)` isolado no staging."""
    orig_aprovado = banco_vetorial.BANCO_APROVADO_FILE
    orig_vetorial = banco_vetorial.VECTOR_DB_FILE
    orig_csv_clean = banco_vetorial.CSV_CLEAN_FILE
    orig_csv_vec = banco_vetorial.CSV_VECTOR_FILE

    st_csv_clean = staging_dir / "banco_aprovado_2fa.csv"
    st_csv_vec = staging_dir / "banco_vetorial_embeddings.csv"

    banco_vetorial.BANCO_APROVADO_FILE = staging_aprovado
    banco_vetorial.VECTOR_DB_FILE = staging_vetorial
    banco_vetorial.CSV_CLEAN_FILE = st_csv_clean
    banco_vetorial.CSV_VECTOR_FILE = st_csv_vec
    try:
        fn = sincronizador or banco_vetorial.sincronizar_banco_vetorial
        resultado = fn(regerar_se_alterado=True)
    finally:
        banco_vetorial.BANCO_APROVADO_FILE = orig_aprovado
        banco_vetorial.VECTOR_DB_FILE = orig_vetorial
        banco_vetorial.CSV_CLEAN_FILE = orig_csv_clean
        banco_vetorial.CSV_VECTOR_FILE = orig_csv_vec

    _exportar_csv_se_ausente(staging_aprovado, st_csv_clean)
    _exportar_csv_se_ausente(staging_vetorial, st_csv_vec)
    return resultado


def _promover_arquivo_atomico(origem: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destino.with_name(f".{destino.name}.tmp.{os.getpid()}")
    shutil.copy2(origem, tmp_path)
    os.replace(tmp_path, destino)


def executar_pipeline_retreino(
    *,
    banco_aprovado_path: Path = BANCO_APROVADO_PADRAO,
    banco_vetorial_path: Path = BANCO_VETORIAL_PADRAO,
    base_oficial_path: Path = BASE_OFICIAL_PATH,
    golden_path: Path = GOLDEN_DATASET_PADRAO,
    baseline_path: Path = BASELINE_DRIFT_PADRAO,
    relatorio_path: Path | None = RELATORIO_PADRAO,
    hoje: date | None = None,
    dry_run: bool = False,
    validar_base_oficial: bool = True,
    executar_online: bool = False,
    remover_expirados_texto: bool = False,
    sincronizador: Callable[..., list[dict[str, Any]]] | None = None,
    avaliador_regressao: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Executa o pipeline completo de atualização, validação, gate de regressão e promoção/rollback."""
    data_ref = hoje or datetime.now(timezone.utc).date()
    motivos_reprovacao: list[str] = []

    baseline_cfg = json.loads(baseline_path.read_text(encoding="utf-8"))
    min_lugares = _resolver_min_lugares(baseline_cfg)
    norma_tol = float(
        (baseline_cfg.get("limiares") or {})
        .get("knowledge", {})
        .get("norma_vetor_tolerancia", TOLERANCIA_NORMA_PADRAO)
    )

    with tempfile.TemporaryDirectory(prefix="retreino_rag_staging_") as tmp:
        staging_dir = Path(tmp)
        st_aprovado = staging_dir / "banco_aprovado_2fa.json"
        st_vetorial = staging_dir / "banco_vetorial_embeddings.json"
        st_csv_aprovado = staging_dir / "banco_aprovado_2fa.csv"
        st_csv_vetorial = staging_dir / "banco_vetorial_embeddings.csv"
        st_oficial = staging_dir / "lugares_oficiais_df.json"

        shutil.copy2(banco_aprovado_path, st_aprovado)
        shutil.copy2(banco_vetorial_path, st_vetorial)
        if validar_base_oficial and base_oficial_path.exists():
            shutil.copy2(base_oficial_path, st_oficial)

        # 1. Higiene temporal e esquema no staging
        aprovados_raw = json.loads(st_aprovado.read_text(encoding="utf-8"))
        aprovados_limpos, res_esquema = filtrar_expirados_e_validar_esquema(
            aprovados_raw,
            hoje=data_ref,
            remover_expirados_texto=remover_expirados_texto,
        )
        st_aprovado.write_text(
            json.dumps(aprovados_limpos, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if not res_esquema["aprovado"]:
            motivos_reprovacao.append(
                f"Falha no esquema/taxonomia ({res_esquema['total_erros_esquema']} erro(s))."
            )

        # 2. Gate da base oficial (n=30, seed=42)
        res_gate_oficial: dict[str, Any] = {"aprovado": True, "ignorado": True}
        if validar_base_oficial:
            if not st_oficial.exists():
                res_gate_oficial = {"aprovado": False, "erro": "Arquivo base oficial ausente."}
            else:
                res_gate_oficial = avaliar_gate_amostral(st_oficial)
            if not res_gate_oficial.get("aprovado"):
                motivos_reprovacao.append("Reprovado no gate da base oficial (eval/gate_base_oficial.py).")

        # 3. Reindexação incremental não destrutiva no staging
        erro_reindex: str | None = None
        try:
            vetoriais_staging = _sincronizar_vetores_em_staging(
                st_aprovado,
                st_vetorial,
                staging_dir,
                sincronizador=sincronizador,
            )
            if not isinstance(vetoriais_staging, list):
                vetoriais_staging = json.loads(st_vetorial.read_text(encoding="utf-8"))
        except Exception as exc:
            erro_reindex = f"{type(exc).__name__}: {exc}"
            vetoriais_staging = json.loads(st_vetorial.read_text(encoding="utf-8"))
            motivos_reprovacao.append(f"Falha na reindexação incremental: {erro_reindex}")

        # 4. Invariantes da base (coordenadas no DF, resolver_ra, paridade exata de IDs e vetores)
        res_invariantes = validar_invariantes_base(
            aprovados_limpos,
            vetoriais_staging,
            min_lugares=min_lugares,
            norma_tolerancia=norma_tol,
        )
        if not res_invariantes["aprovado"]:
            motivos_reprovacao.append(
                "Invariantes reprovados "
                f"(coord={res_invariantes['sem_coordenadas']}, fora_df={res_invariantes['fora_do_df']}, "
                f"ra={res_invariantes['sem_ra_valida']}, vet_invalidos={res_invariantes['vetores_invalidos']}, "
                f"norma={res_invariantes['norma_fora_faixa']}, sem_vetor={res_invariantes['ids_sem_vetor']}, "
                f"orfaos={res_invariantes['vetores_orfaos']}, degenerados={res_invariantes['embeddings_degenerados']}, "
                f"total={res_invariantes['total_aprovados']}/{min_lugares})."
            )

        # 5. Gate de regressão no Golden Dataset usando retrievers reais de produção
        if avaliador_regressao is not None:
            res_regressao = avaliador_regressao(
                aprovados_limpos,
                golden_path=golden_path,
                baseline_path=baseline_path,
            )
        else:
            res_regressao = avaliar_regressao_golden(
                aprovados_limpos,
                golden_path=golden_path,
                baseline_path=baseline_path,
                vetoriais_staging_path=st_vetorial,
                executar_online=executar_online,
            )
        if not res_regressao.get("aprovado"):
            motivos_reprovacao.append(
                f"Regressão no Golden Dataset: Recall@3={res_regressao.get('recall_at_3')} "
                f"(limiar {res_regressao.get('limiar_minimo')}), "
                f"MRR={res_regressao.get('mrr')} (limiar {res_regressao.get('limiar_minimo_mrr')})."
            )

        aprovado_final = len(motivos_reprovacao) == 0
        promovido = False
        arquivos_promovidos: list[str] = []
        if aprovado_final and not dry_run:
            _promover_arquivo_atomico(st_aprovado, banco_aprovado_path)
            _promover_arquivo_atomico(st_vetorial, banco_vetorial_path)
            arquivos_promovidos.extend([str(banco_aprovado_path), str(banco_vetorial_path)])

            if st_csv_aprovado.exists():
                destino_csv_ap = banco_aprovado_path.with_suffix(".csv")
                _promover_arquivo_atomico(st_csv_aprovado, destino_csv_ap)
                arquivos_promovidos.append(str(destino_csv_ap))
            if st_csv_vetorial.exists():
                destino_csv_vet = banco_vetorial_path.with_suffix(".csv")
                _promover_arquivo_atomico(st_csv_vetorial, destino_csv_vet)
                arquivos_promovidos.append(str(destino_csv_vet))

            if validar_base_oficial and st_oficial.exists():
                _promover_arquivo_atomico(st_oficial, base_oficial_path)
                arquivos_promovidos.append(str(base_oficial_path))
            promovido = True

    relatorio = {
        "executado_em": datetime.now(timezone.utc).isoformat(),
        "data_referencia": data_ref.isoformat(),
        "dry_run": dry_run,
        "status": "aprovado" if aprovado_final else "bloqueado",
        "aprovado": aprovado_final,
        "promovido": promovido,
        "arquivos_promovidos": arquivos_promovidos,
        "rollback_aplicado": not aprovado_final,
        "motivos_reprovacao": motivos_reprovacao,
        "gates": {
            "esquema_e_expiracao": res_esquema,
            "base_oficial": res_gate_oficial,
            "reindexacao": {"erro": erro_reindex, "aprovado": erro_reindex is None},
            "invariantes": res_invariantes,
            "regressao_golden": res_regressao,
        },
    }

    if relatorio_path is not None:
        relatorio_path.parent.mkdir(parents=True, exist_ok=True)
        relatorio_path.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return relatorio


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pipeline automatizado de atualização e reindexação contínua do RAG com gate e rollback."
    )
    parser.add_argument("--banco-aprovado", type=Path, default=BANCO_APROVADO_PADRAO)
    parser.add_argument("--banco-vetorial", type=Path, default=BANCO_VETORIAL_PADRAO)
    parser.add_argument("--base-oficial", type=Path, default=BASE_OFICIAL_PATH)
    parser.add_argument("--golden", type=Path, default=GOLDEN_DATASET_PADRAO)
    parser.add_argument("--baseline", type=Path, default=BASELINE_DRIFT_PADRAO)
    parser.add_argument("--relatorio", type=Path, default=RELATORIO_PADRAO)
    parser.add_argument("--dry-run", action="store_true", help="Valida no staging sem promover arquivos.")
    parser.add_argument(
        "--online",
        action="store_true",
        help="Quando OPENROUTER_API_KEY estiver configurada, valida também a busca vetorial online no Golden Dataset.",
    )
    parser.add_argument(
        "--remover-expirados-texto",
        action="store_true",
        help="Além de expira_em estruturado, remove também eventos expirados detectados em horario_funcionamento.",
    )
    parser.add_argument(
        "--pular-base-oficial",
        action="store_true",
        help="Pula o gate amostral de data/base_aberta/lugares_oficiais_df.json.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    relatorio = executar_pipeline_retreino(
        banco_aprovado_path=args.banco_aprovado,
        banco_vetorial_path=args.banco_vetorial,
        base_oficial_path=args.base_oficial,
        golden_path=args.golden,
        baseline_path=args.baseline,
        relatorio_path=args.relatorio,
        dry_run=args.dry_run,
        validar_base_oficial=not args.pular_base_oficial,
        executar_online=args.online,
        remover_expirados_texto=args.remover_expirados_texto,
    )
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    return 0 if relatorio["aprovado"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
