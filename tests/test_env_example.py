"""O `.env.example` cobre todas as variáveis de ambiente que o código lê (issue #195).

O teste lê o código-fonte (AST), não roda nada: acha as leituras de `src/`, `scripts/` e `eval/`, as chaves
`chave_env` dos `config.toml` e as `${VAR}` do `docker-compose.yml`, e compara com as linhas `NOME=` do
`.env.example` (ativas ou comentadas, já que uma linha `# NOME=padrão` também documenta a variável).

Formas de leitura reconhecidas:
- `os.environ.get("X")`, `os.environ["X"]`, `os.environ.setdefault("X", ...)`, `os.getenv("X")`;
- `env.get("X")` / `ambiente.get("X")` (mapeamentos injetados nos testes, como em `guarda_ambiente.py`);
- funções auxiliares com "env" no nome (`_ler_int_env("X", 10)`) e `segredo("X")` do interpretador;
- `env_nome = "X"` (nome escolhido antes da leitura, como no juiz);
- o argumento pode ser uma constante do módulo (`VARIAVEL_CONFIRMACAO = "X"`).
Se aparecer uma forma nova de ler variável que o teste não reconhece, ensine-a aqui em vez de pular o teste.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTAS_DE_CODIGO = ("src", "scripts", "eval")
NOME_VARIAVEL = re.compile(r"^[A-Z][A-Z0-9_]+$")
MAPEAMENTOS_DE_AMBIENTE = {"env", "ambiente", "environ"}

# Preenchidas pelo build ou pelo CI, nunca por quem roda local: documentá-las no .env.example confundiria.
SO_BUILD_OU_CI = {
    "GIT_SHA": "build arg do Dockerfile, preenchido pelo deploy",
    "GITHUB_STEP_SUMMARY": "definida pelo GitHub Actions",
}


def _eh_os_environ(no: ast.AST) -> bool:
    return isinstance(no, ast.Attribute) and no.attr == "environ"


def _constantes_do_modulo(arvore: ast.Module) -> dict[str, str]:
    constantes = {}
    for no in arvore.body:
        if isinstance(no, ast.Assign) and isinstance(no.value, ast.Constant) and isinstance(no.value.value, str):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    constantes[alvo.id] = no.value.value
    return constantes


def _texto(no: ast.AST, constantes: dict[str, str]) -> str | None:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    if isinstance(no, ast.Name):
        return constantes.get(no.id)
    return None


def _leituras_no_python(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    constantes = _constantes_do_modulo(arvore)
    nomes: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and no.args:
            funcao = no.func
            nome_funcao = funcao.attr if isinstance(funcao, ast.Attribute) else getattr(funcao, "id", "")
            le_de_mapeamento = isinstance(funcao, ast.Attribute) and funcao.attr in {"get", "setdefault", "pop"} and (
                _eh_os_environ(funcao.value)
                or (isinstance(funcao.value, ast.Name) and funcao.value.id in MAPEAMENTOS_DE_AMBIENTE)
            )
            if le_de_mapeamento or "env" in nome_funcao.lower() or nome_funcao == "segredo":
                valor = _texto(no.args[0], constantes)
                if valor:
                    nomes.add(valor)
        elif isinstance(no, ast.Subscript) and _eh_os_environ(no.value):
            valor = _texto(no.slice, constantes)
            if valor:
                nomes.add(valor)
        elif isinstance(no, ast.Assign) and isinstance(no.value, ast.Constant) and isinstance(no.value.value, str):
            if any(isinstance(alvo, ast.Name) and "env" in alvo.id.lower() for alvo in no.targets):
                nomes.add(no.value.value)
    return {n for n in nomes if NOME_VARIAVEL.match(n)}


def variaveis_lidas_no_codigo() -> set[str]:
    nomes: set[str] = set()
    for pasta in PASTAS_DE_CODIGO:
        for arquivo in sorted((RAIZ / pasta).rglob("*.py")):
            nomes |= _leituras_no_python(arquivo)
    for toml in (RAIZ / "src").rglob("*.toml"):
        nomes |= set(re.findall(r'^\s*chave_env\s*=\s*"([A-Z][A-Z0-9_]+)"', toml.read_text(encoding="utf-8"), re.M))
    compose = RAIZ / "docker-compose.yml"
    if compose.exists():
        nomes |= set(re.findall(r"\$\{([A-Z][A-Z0-9_]+)", compose.read_text(encoding="utf-8")))
    return nomes


def variaveis_documentadas() -> set[str]:
    texto = (RAIZ / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", texto, re.M))


def test_leitor_reconhece_as_formas_de_leitura_do_projeto():
    """Se o leitor parar de achar estas, o teste de cobertura passaria vazio e não provaria nada."""
    lidas = variaveis_lidas_no_codigo()
    exemplos = {
        "DATABASE_URL",                  # os.environ.get("...")
        "LANGFUSE_TRACING_ENABLED",      # os.environ.setdefault("...")
        "RATE_LIMIT_POS_ROLE_MAX",       # _ler_int_env("...")
        "SLO_MAX_TAXA_ERRO_5XX",         # _ler_float_env("...")
        "JUIZ_PESQUISA_MAX_TOKENS",      # env_nome = "..."
        "ROLES_CONFIRMAR_BANCO_REMOTO",  # env.get(CONSTANTE)
        "OPENROUTER_API_KEY",            # chave_env do config.toml
        "BASE_PG_SENHA",                 # ${...} do docker-compose
    }
    assert exemplos <= lidas, sorted(exemplos - lidas)


def test_env_example_documenta_toda_variavel_lida_no_codigo():
    faltando = variaveis_lidas_no_codigo() - variaveis_documentadas() - set(SO_BUILD_OU_CI)
    assert not faltando, (
        "Variáveis lidas no código sem linha no .env.example (ative com o valor ou comente com o padrão): "
        f"{sorted(faltando)}"
    )


def test_env_example_nao_documenta_variavel_que_ninguem_le():
    sobrando = variaveis_documentadas() - variaveis_lidas_no_codigo()
    assert not sobrando, f"Variáveis no .env.example que o código não lê mais: {sorted(sobrando)}"
