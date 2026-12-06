"""Deixa os dois estilos de import funcionarem com um `pytest tests` simples, sem PYTHONPATH:
`src.main` / `src.salas` (API, raiz no caminho) e `interpretador` (módulos antigos, `src/` no caminho)."""
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
for caminho in (RAIZ, RAIZ / "src"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))


@pytest.fixture(autouse=True)
def _limpar_rate_limits_entre_testes():
    """Isola os contadores de rate-limit em memória entre testes automatizados."""
    from src.rate_limit import limpar_limitadores

    limpar_limitadores()
    yield
    limpar_limitadores()
