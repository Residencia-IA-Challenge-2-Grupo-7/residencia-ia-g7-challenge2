"""Pipeline automatizado de atualização e reindexação contínua do RAG (Issue #162).

Opera sempre sobre uma cópia isolada de **staging** antes de tocar nos arquivos de produção:
1. Higiene temporal (`expira_em < hoje`) e validação de esquema/taxonomia (`src/rag/taxonomia.py`).
2. Gate da base oficial (`eval/gate_base_oficial.py`) e invariantes 289/289
   (coordenadas numéricas, `resolver_ra`, vetores de 3.072 dims e norma > 0).
3. Reindexação incremental não destrutiva (`banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)`).
4. Gate de regressão no Golden Dataset (`Recall@3 >= baseline - 0.02`).
5. Promoção atômica para produção se todos os gates passarem; caso contrário, aborta com
   exit code != 0, preserva intacta a versão anterior e grava relatório detalhado.

Uso:
    PYTHONPATH=. python scripts/atualizar_e_validar_indice.py
    PYTHONPATH=. python scripts/atualizar_e_validar_indice.py --relatorio eval/resultados/retreino_rag_ultimo.json
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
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

# Evita escrita de telemetria em ~/.haystack durante CI/sandbox
os.environ.setdefault("HAYSTACK_TELEMETRY_ENABLED", "False")

from haystack import Document
from haystack.components.retrievers.in_memory import InMemoryBM25Retriever
from haystack.document_stores.in_memory import InMemoryDocumentStore

from eval.gate_base_oficial import BASE_OFICIAL_PATH, avaliar_gate_amostral
from src.logistica.transporte_df import resolver_ra
from src.rag import banco_vetorial
from src.rag.banco_vetorial import DIMENSOES_EMBEDDING, _vetor_embedding_valido
from src.rag.taxonomia import validar_par_taxonomia

BANCO_APROVADO_PADRAO = RAIZ / "data" / "banco_aprovado_2fa.json"
BANCO_VETORIAL_PADRAO = RAIZ / "data" / "banco_vetorial_embeddings.json"
GOLDEN_DATASET_PADRAO = RAIZ / "data" / "golden_dataset_semana3.json"
BASELINE_DRIFT_PADRAO = RAIZ / "eval" / "baseline_drift.json"
RELATORIO_PADRAO = RAIZ / "eval" / "resultados" / "retreino_rag_ultimo.json"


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


def filtrar_expirados_e_validar_esquema(
    registros: list[dict[str, Any]],
    *,
    hoje: date,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Remove registros vencidos (`expira_em < hoje`) e valida campos obrigatórios e taxonomia."""
    ativos: list[dict[str, Any]] = []
    expirados_ids: list[str] = []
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
) -> dict[str, Any]:
    """Valida invariantes 289/289: coordenadas, `resolver_ra`, vetores 3.072 dims e norma > 0."""
    sem_coord: list[str] = []
    sem_ra: list[str] = []
    ids_aprovados: set[str] = set()

    for idx, item in enumerate(aprovados):
        item_id = str(item.get("id") or f"idx_{idx}")
        ids_aprovados.add(item_id)
        if not (_numero_finito(item.get("lat")) and _numero_finito(item.get("lng"))):
            sem_coord.append(item_id)
        ra = str(item.get("regiao_administrativa") or "").strip()
        if not ra or not resolver_ra(ra):
            sem_ra.append(item_id)

    vetores_invalidos: list[str] = []
    ids_vetoriais: set[str] = set()
    for idx, item in enumerate(vetoriais):
        item_id = str(item.get("id") or f"idx_{idx}")
        ids_vetoriais.add(item_id)
        if not _vetor_embedding_valido(item.get("embedding_vector")):
            vetores_invalidos.append(item_id)

    sem_vetor = sorted(ids_aprovados - ids_vetoriais)
    quantidade_ok = len(aprovados) >= min_lugares and len(vetoriais) >= len(aprovados)
    aprovado = (
        quantidade_ok
        and len(sem_coord) == 0
        and len(sem_ra) == 0
        and len(vetores_invalidos) == 0
        and len(sem_vetor) == 0
    )
    return {
        "total_aprovados": len(aprovados),
        "total_vetoriais": len(vetoriais),
        "min_lugares_esperado": min_lugares,
        "dimensoes_esperadas": DIMENSOES_EMBEDDING,
        "sem_coordenadas": len(sem_coord),
        "sem_ra_valida": len(sem_ra),
        "vetores_invalidos": len(vetores_invalidos),
        "ids_sem_vetor": len(sem_vetor),
        "amostra_erros": {
            "sem_coordenadas": sem_coord[:5],
            "sem_ra_valida": sem_ra[:5],
            "vetores_invalidos": vetores_invalidos[:5],
            "ids_sem_vetor": sem_vetor[:5],
        },
        "aprovado": aprovado,
    }


def avaliar_regressao_golden(
    aprovados_staging: list[dict[str, Any]],
    golden_path: Path = GOLDEN_DATASET_PADRAO,
    baseline_path: Path = BASELINE_DRIFT_PADRAO,
    *,
    top_k: int = 3,
    tolerancia: float | None = None,
) -> dict[str, Any]:
    """Avalia `Recall@3` sobre o staging contra o Golden Dataset e o baseline de drift."""
    golden_bruto = json.loads(golden_path.read_text(encoding="utf-8"))
    casos = [c for c in golden_bruto if isinstance(c, dict) and c.get("locais_gabarito")]

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    baseline_recall = float(baseline.get("recall_at_3", 0.0))
    tol = float(
        tolerancia
        if tolerancia is not None
        else baseline.get("tolerancia_regressao", 0.02)
    )
    limiar_minimo = round(max(0.0, baseline_recall - tol), 4)

    docs: list[Document] = []
    for item in aprovados_staging:
        vibes = item.get("vibes")
        vibes_txt = ", ".join(vibes) if isinstance(vibes, list) else ""
        partes = [
            f"{item.get('nome', '')}.",
            f"Tipo: {item.get('tipo_de_role', '')}.",
            f"Região administrativa: {item.get('regiao_administrativa', '')}.",
            f"Vibes: {vibes_txt}.",
            f"{item.get('resumo_sensorial') or ''}",
        ]
        docs.append(
            Document(
                content=" ".join(p for p in partes if p).strip(),
                meta={"id": item.get("id"), "nome": item.get("nome", "")},
            )
        )

    store = InMemoryDocumentStore()
    if docs:
        store.write_documents(docs)
    retriever = InMemoryBM25Retriever(document_store=store)

    acertos = 0
    falhas: list[dict[str, Any]] = []
    for caso in casos:
        recuperados = (
            retriever.run(query=str(caso["pergunta"]), top_k=top_k)["documents"]
            if docs
            else []
        )
        nomes = [str(d.meta.get("nome") or "") for d in recuperados]
        gabarito = [str(g) for g in caso["locais_gabarito"]]
        acertou = any(g in nomes for g in gabarito)
        if acertou:
            acertos += 1
        else:
            falhas.append(
                {
                    "id": caso.get("id"),
                    "gabarito": gabarito,
                    "recuperados": nomes,
                }
            )

    recall_atual = round(acertos / len(casos), 4) if casos else 0.0
    aprovado = bool(casos) and recall_atual >= limiar_minimo
    return {
        "top_k": top_k,
        "casos_avaliados": len(casos),
        "acertos": acertos,
        "recall_at_3": recall_atual,
        "baseline_recall_at_3": baseline_recall,
        "tolerancia": tol,
        "limiar_minimo": limiar_minimo,
        "delta_vs_baseline": round(recall_atual - baseline_recall, 4),
        "falhas": falhas[:10],
        "aprovado": aprovado,
    }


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

    banco_vetorial.BANCO_APROVADO_FILE = staging_aprovado
    banco_vetorial.VECTOR_DB_FILE = staging_vetorial
    banco_vetorial.CSV_CLEAN_FILE = staging_dir / "banco_aprovado_2fa.csv"
    banco_vetorial.CSV_VECTOR_FILE = staging_dir / "banco_vetorial_embeddings.csv"
    try:
        fn = sincronizador or banco_vetorial.sincronizar_banco_vetorial
        return fn(regerar_se_alterado=True)
    finally:
        banco_vetorial.BANCO_APROVADO_FILE = orig_aprovado
        banco_vetorial.VECTOR_DB_FILE = orig_vetorial
        banco_vetorial.CSV_CLEAN_FILE = orig_csv_clean
        banco_vetorial.CSV_VECTOR_FILE = orig_csv_vec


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
    sincronizador: Callable[..., list[dict[str, Any]]] | None = None,
    avaliador_regressao: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Executa o pipeline completo de atualização, validação, gate de regressão e promoção/rollback."""
    data_ref = hoje or datetime.now(timezone.utc).date()
    motivos_reprovacao: list[str] = []

    baseline_cfg = json.loads(baseline_path.read_text(encoding="utf-8"))
    min_lugares = int(baseline_cfg.get("invariantes", {}).get("min_lugares_oficial", 1))

    with tempfile.TemporaryDirectory(prefix="retreino_rag_staging_") as tmp:
        staging_dir = Path(tmp)
        st_aprovado = staging_dir / "banco_aprovado_2fa.json"
        st_vetorial = staging_dir / "banco_vetorial_embeddings.json"
        st_oficial = staging_dir / "lugares_oficiais_df.json"

        shutil.copy2(banco_aprovado_path, st_aprovado)
        shutil.copy2(banco_vetorial_path, st_vetorial)
        if validar_base_oficial and base_oficial_path.exists():
            shutil.copy2(base_oficial_path, st_oficial)

        # 1. Higiene temporal e esquema no staging
        aprovados_raw = json.loads(st_aprovado.read_text(encoding="utf-8"))
        aprovados_limpos, res_esquema = filtrar_expirados_e_validar_esquema(
            aprovados_raw, hoje=data_ref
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

        # 4. Invariantes 289/289 (coordenadas, resolver_ra, vetores 3072 dims, norma > 0)
        res_invariantes = validar_invariantes_base(
            aprovados_limpos,
            vetoriais_staging,
            min_lugares=min_lugares,
        )
        if not res_invariantes["aprovado"]:
            motivos_reprovacao.append(
                "Invariantes reprovados "
                f"(coord={res_invariantes['sem_coordenadas']}, ra={res_invariantes['sem_ra_valida']}, "
                f"vet_invalidos={res_invariantes['vetores_invalidos']}, sem_vetor={res_invariantes['ids_sem_vetor']}, "
                f"total={res_invariantes['total_aprovados']}/{min_lugares})."
            )

        # 5. Gate de regressão no Golden Dataset (Recall@3 >= baseline - 0.02)
        fn_reg = avaliador_regressao or avaliar_regressao_golden
        res_regressao = fn_reg(
            aprovados_limpos,
            golden_path=golden_path,
            baseline_path=baseline_path,
        )
        if not res_regressao.get("aprovado"):
            motivos_reprovacao.append(
                f"Regressão no Golden Dataset: Recall@3={res_regressao.get('recall_at_3')} "
                f"< limiar {res_regressao.get('limiar_minimo')}."
            )

        aprovado_final = len(motivos_reprovacao) == 0
        promovido = False
        if aprovado_final and not dry_run:
            _promover_arquivo_atomico(st_aprovado, banco_aprovado_path)
            _promover_arquivo_atomico(st_vetorial, banco_vetorial_path)
            if validar_base_oficial and st_oficial.exists():
                _promover_arquivo_atomico(st_oficial, base_oficial_path)
            promovido = True

    relatorio = {
        "executado_em": datetime.now(timezone.utc).isoformat(),
        "data_referencia": data_ref.isoformat(),
        "dry_run": dry_run,
        "status": "aprovado" if aprovado_final else "bloqueado",
        "aprovado": aprovado_final,
        "promovido": promovido,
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
    )
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    return 0 if relatorio["aprovado"] else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
