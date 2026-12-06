"""Script CLI para carga idempotente da base aberta (OSM/GDF) na tabela `lugares` do Supabase.

Uso:
    python scripts/carregar_base_aberta.py
    python scripts/carregar_base_aberta.py --caminho data/base_aberta/lugares_oficiais_df.json
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.db.supabase_client import BASE_ABERTA_JSON_PATH, SupabaseClient


def main() -> int:
    parser = argparse.ArgumentParser(description="Carrega lugares da base aberta (OSM/GDF) na tabela `lugares`.")
    parser.add_argument("--caminho", type=Path, default=BASE_ABERTA_JSON_PATH, help="Caminho para lugares_oficiais_df.json")
    args = parser.parse_args()

    cliente = SupabaseClient()
    try:
        total = cliente.carregar_base_aberta_json(args.caminho)
    finally:
        cliente.fechar()

    destino = "PostgreSQL/Supabase" if cliente.is_postgres else "SQLite local"
    print(f"{total} lugares da base aberta carregados com sucesso em {destino}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
