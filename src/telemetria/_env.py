"""Carregamento leve de `.env` para telemetria Langfuse sem dependências circulares."""
from __future__ import annotations

import os
from pathlib import Path


def carregar_env() -> None:
    """Carrega variáveis do `.env` para `os.environ` caso ainda não estejam definidas."""
    caminhos = [
        Path(".env"),
        Path("/app/.env"),
        Path(__file__).resolve().parent.parent.parent / ".env",
    ]
    for p in caminhos:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k, v = k.strip(), v.strip()
                            if k not in os.environ:
                                os.environ[k] = v
                break
            except Exception:
                pass
