"""O STATUS.md não pode voltar a conflitar em todo PR.

Antes, toda branch inseria um bullet novo no mesmo trecho do topo do
STATUS.md (convenção antiga do AGENTS.md) e o merge virava conflito
serializado (#135, #162...). Duas travas:

1. ``.gitattributes`` com ``STATUS.md merge=union`` — inserções dos dois
   lados são mantidas pelo Git em vez de conflitar;
2. a convenção de fragmentos em ``docs/status/`` documentada no AGENTS.md
   e em ``docs/status/README.md`` — PR de feature não edita o STATUS.md
   direto, e a consolidação é semanal.
"""
import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_gitattributes_declara_merge_union_para_status():
    linhas = [
        l.strip()
        for l in (RAIZ / ".gitattributes").read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    assert "STATUS.md merge=union" in linhas


def test_git_resolve_merge_union_para_o_status():
    if shutil.which("git") is None:
        return  # sem git no ambiente, a declaração acima já é a trava
    saida = subprocess.run(
        ["git", "check-attr", "merge", "--", "STATUS.md"],
        cwd=RAIZ, capture_output=True, text=True, timeout=30, check=True,
    ).stdout
    assert saida.strip().endswith("merge: union"), saida


def test_convencao_de_fragmentos_documentada():
    readme_fragmentos = RAIZ / "docs" / "status" / "README.md"
    assert readme_fragmentos.is_file()
    agents = (RAIZ / "AGENTS.md").read_text(encoding="utf-8")
    assert "docs/status/" in agents
    # A instrução antiga ("atualize o STATUS.md ao fim de toda sessão") é a
    # causa raiz do conflito seriado; não pode voltar sem a consolidação.
    assert "Não edite o `STATUS.md` direto" in agents
