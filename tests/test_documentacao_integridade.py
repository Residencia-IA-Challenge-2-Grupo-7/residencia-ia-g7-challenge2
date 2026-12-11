"""
Testes automatizados de integridade da documentação, ADRs, mapa de arquitetura, MkDocs e CI/CD.
Issue #136: [DOCS] Atualizar README, arquitetura, ADRs, docs da Semana 5 e portal MkDocs.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import yaml


ROOT = Path(__file__).resolve().parent.parent


class _MkDocsLoader(yaml.SafeLoader):
    pass


_MkDocsLoader.add_multi_constructor(
    "tag:yaml.org,2002:python/name:",
    lambda loader, suffix, node: suffix,
)


def _extrair_caminhos_nav(nav) -> list[str]:
    caminhos: list[str] = []
    if isinstance(nav, list):
        for item in nav:
            caminhos.extend(_extrair_caminhos_nav(item))
    elif isinstance(nav, dict):
        for val in nav.values():
            caminhos.extend(_extrair_caminhos_nav(val))
    elif isinstance(nav, str):
        caminhos.append(nav)
    return caminhos


def test_mkdocs_nav_todos_arquivos_existem_e_cobre_semana5():
    mkdocs_path = ROOT / "mkdocs.yml"
    assert mkdocs_path.exists()

    config = yaml.load(mkdocs_path.read_text(encoding="utf-8"), Loader=_MkDocsLoader)
    caminhos = _extrair_caminhos_nav(config.get("nav", []))
    assert caminhos, "nav do mkdocs.yml não pode estar vazia"

    for rel in caminhos:
        alvo = ROOT / "docs" / rel
        assert alvo.exists(), f"Arquivo listado no nav do mkdocs.yml não existe: docs/{rel}"

    esperados = {
        "index.md",
        "arquitetura/multiagente.md",
        "decisoes/README.md",
        "auditoria_repositorio.md",
        "semanas/semana-05.md",
        "entregas/semana-05/ASSISTENTE_MULTIMODAL.md",
        "entregas/semana-05/RELATORIO_TECNICO_SEMANA_05.md",
        "experimentos/2026-12-09-validacao-usuarios-producao.md",
    }
    faltantes = esperados - set(caminhos)
    assert not faltantes, f"Páginas essenciais ausentes no nav do mkdocs.yml: {sorted(faltantes)}"


def test_adrs_indexados_e_implementados_aceitos():
    decisoes_dir = ROOT / "docs" / "decisoes"
    indice = (decisoes_dir / "README.md").read_text(encoding="utf-8")

    adr_files = sorted(p for p in decisoes_dir.glob("00*.md") if p.name != "0000-template.md")
    assert len(adr_files) >= 23

    # Todo ADR criado precisa estar indexado em docs/decisoes/README.md
    for adr in adr_files:
        assert f"({adr.name})" in indice, f"ADR {adr.name} ausente do índice docs/decisoes/README.md"
        # O rótulo visível [NNNN] precisa ser o par do arquivo NNNN-... (issue #237):
        # só citar o nome do arquivo deixava passar rótulo trocado (ex.: [0025](0026-...)).
        numero = adr.name[:4]
        assert f"[{numero}]({adr.name})" in indice, (
            f"ADR {adr.name} sem rótulo correspondente [{numero}] no índice docs/decisoes/README.md"
        )

    # ADRs implementados em produção não podem ficar como 'proposta'
    implementados = (
        "0003-canal-app-web.md",
        "0007-interpretador-e-contrato-de-busca.md",
        "0008-base-2fa-de-93-lugares-e-lgpd.md",
        "0009-entrada-pelos-4-campos-de-texto.md",
        "0010-baseline-llm-pura-e-guardrails.md",
        "0011-comparativo-ab-com-o-mesmo-llm.md",
        "0012-busca-vetorial-pela-openrouter.md",
        "0013-deslocamento-e-menor-miseria.md",
        "0014-juiz-glm-5.3-flash.md",
        "0015-orquestracao-com-langgraph.md",
        "0016-estrutura-dos-agentes.md",
        "0017-voz-no-campo-de-horarios.md",
        "0018-frontend-definitivo-react-vite.md",
        "0019-persistencia-de-contas-e-sessoes.md",
        "0020-teste-ab-deterministico-por-sala.md",
        "0021-serving-producao-custo-e-build-vs-buy.md",
        "0022-estrategia-retreino-rag-llmops.md",
        "0023-separacao-orquestracao-e-consolidacao-rag.md",
    )
    for nome in implementados:
        linhas = (decisoes_dir / nome).read_text(encoding="utf-8").splitlines()
        status_line = next((ln for ln in linhas[:12] if "Status:" in ln), "")
        assert status_line, f"Linha Status ausente em {nome}"
        assert "proposta" not in status_line.lower(), f"ADR implementado ainda marcado como proposta: {nome}"
        assert any(tok in status_line.lower() for tok in ("aceita", "aceito")), (
            f"ADR implementado sem status aceito em {nome}: {status_line}"
        )

    # Nenhuma linha da tabela do índice deve marcar os ADRs 0003..0023 (exceto substituídos) como proposta
    for linha in indice.splitlines():
        m = re.match(r"^\|\s*\[(\d{4})\]\([^)]+\)\s*\|[^|]+\|\s*([^|]+)\|$", linha)
        if not m:
            continue
        num, status_col = m.group(1), m.group(2).lower()
        if num not in {"0005", "0006"}:
            assert "proposta" not in status_col, f"Índice de ADR {num} ainda marca 'proposta': {linha}"


def test_docs_producao_sem_render_legado_e_links_readme_validos():
    index_md = (ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "onrender.com" not in index_md
    assert "azurecontainerapps.io" in index_md

    agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "(ADR 0017, proposta)" not in agents_md
    assert "274 lugares" in agents_md and "79 equipamentos" in agents_md

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for alvo in re.findall(r"\[[^\]]+\]\(([^)]+)\)", readme):
        if alvo.startswith(("http://", "https://", "#")):
            continue
        caminho = alvo.split("#", 1)[0]
        if caminho:
            assert (ROOT / caminho).exists(), f"Link relativo quebrado em README.md: {alvo}"


def test_mapa_arquitetura_index_html_integridade_e_privacidade():
    html_path = ROOT / "docs" / "arquitetura" / "index.html"
    html = html_path.read_text(encoding="utf-8")

    ini = html.find("/* ===== DADOS DO MAPA")
    fim = html.find("/* ===== FIM DOS DADOS")
    assert 0 < ini < fim, "Marcadores DADOS DO MAPA / FIM DOS DADOS ausentes em docs/arquitetura/index.html"
    dados = html[ini:fim]

    assert "multiagente.html" not in html
    assert "onrender.com" not in dados
    assert "const ATUALIZADO = '11/12/2026'" in dados

    # Regra de docs/arquitetura/AGENTS.md: site público não deve expor nomes reais de integrantes
    for nome_real in ("Cauan", "Letícia Miti", "Maria Carolina", "Maria Eduarda", "Samara Letícia"):
        assert nome_real not in dados, f"Nome real encontrado no mapa público: {nome_real}"

    # Verifica consistência de IDs entre CARDS, EDGES, TOURS e DEC
    card_ids = set(re.findall(r"\{id:'([^']+)'", dados))
    assert len(card_ids) >= 35

    for a, b in re.findall(r"\{a:'([^']+)',b:'([^']+)'", dados):
        assert a in card_ids, f"Origem de seta inexistente em index.html: {a}"
        assert b in card_ids, f"Destino de seta inexistente em index.html: {b}"

    for arr in re.findall(r"c:\[([^\]]*)\]", dados):
        for cid in re.findall(r"'([^']+)'", arr):
            assert cid in card_ids, f"Referência a card inexistente em TOURS/DEC: {cid}"

    sts = set(re.findall(r",st:'([^']+)'", dados))
    assert sts <= {"ok", "plan", "prop", "aberto"}, f"Situações inválidas no mapa: {sts}"

    for idx, ln in enumerate(dados.splitlines(), 1):
        s = ln.strip()
        if s.startswith(("//", "/*", "*")):
            continue
        assert ln.count("'") % 2 == 0, f"Aspas simples desbalanceadas em index.html (bloco dados, linha {idx})"

    # Etapas (k:'etapa') devem respeitar o limite de ~115 caracteres no tx (checar.mjs)
    for m in re.finditer(r"\{id:'(s\d+)',k:'etapa'.*?tx:'([^']*)'", dados, flags=re.DOTALL):
        etapa_id, tx = m.group(1), m.group(2)
        assert len(tx) <= 115, f"Etapa {etapa_id} excede 115 caracteres ({len(tx)})"

    node_bin = shutil.which("node")
    if node_bin:
        res = subprocess.run(
            [node_bin, str(ROOT / "docs" / "arquitetura" / "checar.mjs")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"checar.mjs falhou:\n{res.stdout}\n{res.stderr}"


def test_workflows_docs_e_pipeline_ci_cd():
    docs_wf = yaml.safe_load((ROOT / ".github" / "workflows" / "docs.yaml").read_text(encoding="utf-8"))
    # PyYAML converte chave 'on' para booleano True no YAML 1.1
    triggers = docs_wf.get("on", docs_wf.get(True, {}))
    assert "pull_request" in triggers, "docs.yaml deve validar documentação em pull_request"
    assert "push" in triggers

    jobs = docs_wf.get("jobs", {})
    assert "validate" in jobs and "deploy" in jobs
    validate_steps = "\n".join(str(s.get("run", "")) for s in jobs["validate"].get("steps", []))
    assert "mkdocs build --strict" in validate_steps
    assert "docs/arquitetura/checar.mjs" in validate_steps
    assert "push" in str(jobs["deploy"].get("if", ""))

    pipeline_wf = yaml.safe_load((ROOT / ".github" / "workflows" / "pipeline.yaml").read_text(encoding="utf-8"))
    test_steps = "\n".join(str(s.get("run", "")) for s in pipeline_wf["jobs"]["test"]["steps"])
    assert "docs/arquitetura/checar.mjs" in test_steps


def test_estado_multiagente_documentado_1_para_1():
    from src.orquestracao.estado import MultiAgentState

    md = (ROOT / "docs" / "arquitetura" / "multiagente.md").read_text(encoding="utf-8")
    for campo in MultiAgentState.__annotations__:
        assert campo in md, f"Campo de MultiAgentState ausente em multiagente.md: {campo}"


def test_links_internos_em_docs_modificados():
    docs_root = (ROOT / "docs").resolve()
    alvos = (
        docs_root / "index.md",
        docs_root / "arquitetura" / "multiagente.md",
        docs_root / "decisoes" / "README.md",
    )
    for doc_path in alvos:
        texto = doc_path.read_text(encoding="utf-8")
        # Remove blocos de código cercados para não capturar exemplos
        sem_codigo = re.sub(r"```.*?```", "", texto, flags=re.DOTALL)
        for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", sem_codigo):
            if link.startswith(("http://", "https://", "mailto:", "#")):
                continue
            caminho = link.split("#", 1)[0].strip()
            if not caminho:
                continue
            resolvido = (doc_path.parent / caminho).resolve()
            assert resolvido.exists(), f"Link quebrado em {doc_path.relative_to(ROOT)}: {link}"
