"""Sincroniza prompts dos agentes e o Golden Dataset oficial com o Langfuse Cloud (Issue #172).

Uso:
    python scripts/sincronizar_langfuse.py --dry-run
    python scripts/sincronizar_langfuse.py --prompts --dataset --label production

Requer `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` (via `.env` ou ambiente) quando executado sem `--dry-run`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

DIRETORIO_PROMPTS = RAIZ / "src" / "agentes" / "prompts"
ARQUIVO_GOLDEN = RAIZ / "data" / "golden_dataset_semana3.json"
NOME_DATASET_GOLDEN = "golden-dataset-brasilia-2fa"


def carregar_prompts_locais(diretorio: Path = DIRETORIO_PROMPTS) -> list[dict[str, Any]]:
    """Lê todos os prompts `.md` de `src/agentes/prompts/` extraindo nome, versão e conteúdo limpo."""
    itens: list[dict[str, Any]] = []
    for arquivo in sorted(diretorio.glob("*.md")):
        bruto = arquivo.read_text(encoding="utf-8")
        m = re.search(r"versao:\s*([\w.-]+)", bruto)
        versao = m.group(1) if m else "1.0"
        conteudo = re.sub(r"^<!--.*?-->\s*", "", bruto, flags=re.DOTALL).strip()
        itens.append({
            "slug": arquivo.stem,
            "nome_langfuse": f"orquestrador-{arquivo.stem}",
            "versao_repo": versao,
            "arquivo": str(arquivo.relative_to(RAIZ)) if arquivo.is_relative_to(RAIZ) else arquivo.name,
            "conteudo": conteudo,
        })
    return itens


def carregar_golden_dataset(caminho: Path = ARQUIVO_GOLDEN) -> list[dict[str, Any]]:
    """Carrega o Golden Dataset oficial de Brasília (base 2FA)."""
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    if not isinstance(dados, list):
        raise ValueError(f"Esperada lista JSON em {caminho}")
    return dados


def sincronizar_prompts(
    client: Any,
    *,
    label: str = "production",
    diretorio: Path = DIRETORIO_PROMPTS,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Envia os prompts locais para o Langfuse Prompt Management."""
    prompts = carregar_prompts_locais(diretorio)
    resultados: list[dict[str, Any]] = []
    for item in prompts:
        registro = {
            "nome_langfuse": item["nome_langfuse"],
            "versao_repo": item["versao_repo"],
            "label": label,
            "tamanho_chars": len(item["conteudo"]),
            "status": "dry_run" if dry_run else "sincronizado",
        }
        if not dry_run:
            client.create_prompt(
                name=item["nome_langfuse"],
                prompt=item["conteudo"],
                labels=[label] if label else [],
                tags=["orquestrador-roles", "grupo7"],
                type="text",
                config={
                    "versao_repo": item["versao_repo"],
                    "arquivo": item["arquivo"],
                },
                commit_message=f"Sync automático do repositório ({item['arquivo']} v{item['versao_repo']})",
            )
        resultados.append(registro)
    return resultados


def sincronizar_golden_dataset(
    client: Any,
    *,
    nome_dataset: str = NOME_DATASET_GOLDEN,
    caminho: Path = ARQUIVO_GOLDEN,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Cria/atualiza o dataset oficial `golden-dataset-brasilia-2fa` no Langfuse Cloud (idempotente)."""
    itens = carregar_golden_dataset(caminho)
    if not dry_run:
        try:
            client.create_dataset(
                name=nome_dataset,
                description=(
                    "Golden Dataset oficial do Orquestrador de Rolês (20 perguntas reais de Brasília / DF "
                    "sobre a base curada 2FA para avaliação offline e experimentos RAG × LLM)."
                ),
                metadata={
                    "projeto": "Orquestrador de Roles",
                    "origem": "data/golden_dataset_semana3.json",
                    "total_itens": len(itens),
                },
            )
        except Exception:
            # Dataset já existente: seguimos fazendo upsert idempotente dos itens
            pass

        for item in itens:
            item_id = f"golden-2fa-{item['id']}"
            client.create_dataset_item(
                dataset_name=nome_dataset,
                id=item_id,
                input={
                    "pergunta": item.get("pergunta"),
                    "categoria": item.get("categoria"),
                    "ra_esperada": item.get("ra_esperada"),
                },
                expected_output={
                    "locais_gabarito": item.get("locais_gabarito", []),
                    "preco_maximo_gabarito": item.get("preco_maximo_gabarito"),
                    "horario_gabarito": item.get("horario_gabarito"),
                },
                metadata={
                    "golden_id": item.get("id"),
                    "evidencia_id_tiktok": item.get("evidencia_id_tiktok"),
                    "armadilha_llm_pura": item.get("armadilha_llm_pura"),
                },
            )

    return {
        "dataset": nome_dataset,
        "total_itens": len(itens),
        "status": "dry_run" if dry_run else "sincronizado",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sincroniza prompts e Golden Dataset com o Langfuse Cloud.")
    parser.add_argument("--prompts", action="store_true", help="Sincroniza os prompts de src/agentes/prompts/.")
    parser.add_argument("--dataset", action="store_true", help="Sincroniza data/golden_dataset_semana3.json.")
    parser.add_argument("--label", default="production", help="Label aplicada aos prompts (padrão: production).")
    parser.add_argument("--dry-run", action="store_true", help="Apenas valida e exibe o plano sem chamar o Langfuse.")
    args = parser.parse_args(argv)

    fazer_prompts = args.prompts or (not args.prompts and not args.dataset)
    fazer_dataset = args.dataset or (not args.prompts and not args.dataset)

    client = None
    if not args.dry_run:
        from src.telemetria.telemetria import obter_cliente

        client = obter_cliente()
        if not client.auth_check():
            print("ERRO: Credenciais do Langfuse inválidas ou ausentes.", file=sys.stderr)
            return 1

    saida: dict[str, Any] = {}
    if fazer_prompts:
        saida["prompts"] = sincronizar_prompts(client, label=args.label, dry_run=args.dry_run)
    if fazer_dataset:
        saida["dataset"] = sincronizar_golden_dataset(client, dry_run=args.dry_run)

    if client is not None and hasattr(client, "flush"):
        client.flush()

    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
