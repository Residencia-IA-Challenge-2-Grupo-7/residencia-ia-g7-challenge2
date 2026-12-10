"""Script CLI para carga idempotente da base aberta oficial na tabela `lugares` do Supabase.

Uso:
    python scripts/carregar_base_aberta.py
    python scripts/carregar_base_aberta.py --caminho data/base_aberta/lugares_oficiais_df.json
    python scripts/carregar_base_aberta.py --exigir-postgres --verificar
"""
from __future__ import annotations

import argparse
from collections import Counter
import os
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.db.supabase_client import BASE_ABERTA_JSON_PATH, FONTES_BASE_ABERTA, SupabaseClient


def _resumo_por_fonte(cliente: SupabaseClient) -> Counter[str]:
    itens = cliente.buscar_lugares_abertos(
        fonte_tipos=FONTES_BASE_ABERTA,
        limite=5000,
    )
    return Counter(str(item.get("fonte_tipo") or "desconhecida") for item in itens)


def _gravar_step_summary(
    destino: str,
    total_carregado: int,
    contagem: Counter[str],
    paridade: dict | None = None,
) -> None:
    caminho_summary = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not caminho_summary:
        return
    linhas = [
        "### Sincronização Supabase (Base Aberta DF)",
        "",
        f"- **Destino:** `{destino}`",
        f"- **Registros processados (upsert):** `{total_carregado}`",
        f"- **Total ativo consultado no banco:** `{sum(contagem.values())}`",
        "",
        "| Fonte oficial | Quantidade ativa |",
        "| --- | ---: |",
    ]
    for fonte in sorted(contagem):
        linhas.append(f"| `{fonte}` | {contagem[fonte]} |")
    if paridade is not None:
        status_paridade = "OK" if paridade.get("paridade_ok") else "DIVERGENTE"
        linhas.extend(
            [
                "",
                "### Paridade de Schema (`src/db/schema.sql` × Banco)",
                "",
                f"- **Status:** `{status_paridade}`",
                f"- **Tabelas esperadas (`schema.sql`):** `{len(paridade.get('esperadas') or [])}`",
                f"- **Tabelas existentes no banco:** `{len(paridade.get('existentes') or [])}`",
            ]
        )
        if paridade.get("ausentes"):
            linhas.append(f"- **Ausentes no banco:** `{', '.join(paridade['ausentes'])}`")
        if paridade.get("extras"):
            linhas.append(f"- **Órfãs/extras no banco:** `{', '.join(paridade['extras'])}`")
    linhas.append("")
    with open(caminho_summary, "a", encoding="utf-8") as arq:
        arq.write("\n".join(linhas))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aplica schema.sql e carrega lugares da base aberta oficial na tabela `lugares`."
    )
    parser.add_argument(
        "--caminho",
        type=Path,
        default=BASE_ABERTA_JSON_PATH,
        help="Caminho para lugares_oficiais_df.json",
    )
    parser.add_argument(
        "--exigir-postgres",
        action="store_true",
        help="Falha caso não haja conexão PostgreSQL/Supabase ativa (bloqueia fallback SQLite).",
    )
    parser.add_argument(
        "--verificar",
        action="store_true",
        help="Valida pós-carga consultando a tabela `lugares` e exibe contagem por fonte oficial.",
    )
    args = parser.parse_args(argv)

    cliente = SupabaseClient()
    try:
        if args.exigir_postgres and not cliente.is_postgres:
            print(
                "Erro: conexão PostgreSQL/Supabase obrigatória (--exigir-postgres). "
                "Verifique DATABASE_URL e psycopg.",
                file=sys.stderr,
            )
            return 1

        cliente.garantir_schema()
        total = cliente.carregar_base_aberta_json(args.caminho)
        destino = "PostgreSQL/Supabase" if cliente.is_postgres else "SQLite local"

        if total <= 0:
            print(f"Erro: nenhum lugar carregado a partir de {args.caminho}.", file=sys.stderr)
            return 1

        print(f"{total} lugares da base aberta carregados com sucesso em {destino}.")

        if args.verificar:
            contagem = _resumo_por_fonte(cliente)
            total_ativo = sum(contagem.values())
            detalhes = ", ".join(f"{fonte}={qtd}" for fonte, qtd in sorted(contagem.items()))
            print(f"Verificação pós-carga: {total_ativo} ativos ({detalhes}).")
            paridade = cliente.verificar_paridade_schema()
            _gravar_step_summary(destino, total, contagem, paridade=paridade)
            if total_ativo < total:
                print(
                    f"Erro: contagem pós-carga ({total_ativo}) menor que o total carregado ({total}).",
                    file=sys.stderr,
                )
                return 1
            if not paridade["paridade_ok"]:
                print(
                    "Erro: divergência entre schema.sql e tabelas do banco "
                    f"(ausentes={paridade['ausentes']}, extras={paridade['extras']}).",
                    file=sys.stderr,
                )
                return 1
            print(
                f"Paridade de schema OK ({len(paridade['existentes'])}/{len(paridade['esperadas'])} tabelas)."
            )
    finally:
        cliente.fechar()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
