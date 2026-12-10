"""Medição de latência ponta a ponta (SLA RNF-14 <= 60 s) e auditoria RNF-02 do fluxo multiagente.

Executa N rodadas completas pelo caminho real das salas (`GerenciadorSalas.gerar_sugestoes` com
`usar_multiagente=True` e `incluir_base_aberta=True`), registrando:
- latência ponta a ponta por rodada, p50, p90, min, max e média;
- breakdown por nó do grafo LangGraph (`no_pessoal`..`no_finalizar`);
- chamadas, tokens, falhas e custo USD/BRL por rodada;
- conformidade RNF-02 (zero vazamento no painel público e no `MultiAgentState`) e RNF-14 (<= 60 s).

Uso:
    PYTHONPATH=. python scripts/medir_sla_multiagente.py --rodadas 5
    PYTHONPATH=. python scripts/medir_sla_multiagente.py --offline --rodadas 2
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import requests  # noqa: E402

from src.orquestracao.estado import dados_privados_no_estado  # noqa: E402
from src.orquestracao.llm import MODELO_AGENTES, MODELO_JUIZ, ClienteLLM  # noqa: E402
from src.interpretador.lugares import ras_validas  # noqa: E402
from src.interpretador.numeros import canon  # noqa: E402
from src.rag import busca_vetorial  # noqa: E402
from src.rag.llm_pura import COTACAO_USD_BRL  # noqa: E402
from src.salas import gerenciador_salas as gs_mod  # noqa: E402
from src.salas.gerenciador_salas import GerenciadorSalas  # noqa: E402
from src.salas.repositorio import RepositorioMemoria  # noqa: E402
from src.telemetria.telemetria import flush_telemetria  # noqa: E402

SLA_MAX_SEGUNDOS = 60.0
AGORA_REFERENCIA = datetime(2026, 12, 10, 10, 0)
PADRAO_SAIDA_JSON = RAIZ / "eval" / "resultados" / "sla-multiagente-2026-12-08.json"
PADRAO_SAIDA_MD = RAIZ / "docs" / "experimentos" / "2026-12-08-e2e-rnf02-sla-multiagente.md"

MEMBROS_PADRAO_SLA: tuple[dict[str, str], ...] = (
    {
        "nome": "Rafaela",
        "origem": "Asa Sul SQS 308",
        "horarios": "sábado das 13h às 18h",
        "teto": "113",
        "preferencias": "parque ou restaurante ou café, vou de metrô",
    },
    {
        "nome": "Bruno",
        "origem": "Águas Claras perto da estação",
        "horarios": "sábado das 13h às 18h",
        "teto": "79",
        "preferencias": "parque ao ar livre ou café calmo, vou de metrô",
    },
    {
        "nome": "Clara",
        "origem": "Guará",
        "horarios": "sábado das 14h às 18h",
        "teto": "87",
        "preferencias": "café ou parque ecológico ou galeria, vou de Uber",
    },
)


def calcular_percentil(valores: list[float], percentil: float) -> float:
    """Percentil por interpolação linear (método C=1 / PERCENTILE.INC), 0 <= percentil <= 100."""
    if not valores:
        raise ValueError("Lista de valores vazia para cálculo de percentil.")
    if not 0.0 <= percentil <= 100.0:
        raise ValueError(f"Percentil fora do intervalo [0, 100]: {percentil}")
    ordenados = sorted(float(v) for v in valores)
    if len(ordenados) == 1:
        return round(ordenados[0], 3)
    pos = (len(ordenados) - 1) * (percentil / 100.0)
    inf = math.floor(pos)
    sup = math.ceil(pos)
    if inf == sup:
        return round(ordenados[inf], 3)
    frac = pos - inf
    return round(ordenados[inf] + frac * (ordenados[sup] - ordenados[inf]), 3)


def resumir_latencias(latencias_s: list[float], sla_limite_s: float = SLA_MAX_SEGUNDOS) -> dict:
    """Calcula min, p50, p90, max, média e status SLA RNF-14 a partir das latências em segundos."""
    if not latencias_s:
        raise ValueError("Nenhuma latência registrada.")
    p50 = calcular_percentil(latencias_s, 50.0)
    p90 = calcular_percentil(latencias_s, 90.0)
    return {
        "rodadas": len(latencias_s),
        "min_s": round(min(latencias_s), 3),
        "p50_s": p50,
        "p90_s": p90,
        "max_s": round(max(latencias_s), 3),
        "media_s": round(sum(latencias_s) / len(latencias_s), 3),
        "sla_limite_s": sla_limite_s,
        "dentro_sla_p90": p90 <= sla_limite_s,
        "dentro_sla_todas": all(v <= sla_limite_s for v in latencias_s),
    }


def auditar_painel_rnf02(painel: dict, membros: tuple[dict[str, str], ...] | list[dict[str, str]]) -> list[str]:
    """Varre o painel público atrás de vazamentos de tetos, origens, preferências e chaves privadas (RNF-02)."""
    achados: list[str] = []
    texto = json.dumps(painel, ensure_ascii=False)
    texto_sem_tempos = re.sub(r'"tempo_(?:medio|maximo)_chegada_min":\s*\d+|~\d+\s*min', "", texto)
    nomes_cartoes = {canon(s.get("nome") or "") for s in painel.get("sugestoes") or []}
    ras_canon = {canon(ra) for ra in ras_validas()}
    campos_fora_cartoes = canon(json.dumps({
        "avisos": painel.get("avisos"),
        "janela_escolhida": painel.get("janela_escolhida"),
    }, ensure_ascii=False))

    for m in membros:
        teto = str(m["teto"]).strip()
        if teto and re.search(rf"(?<![\w.%]){re.escape(teto)}(?:[.,]00?)?(?![\w.%])", texto_sem_tempos):
            achados.append(f"teto_vazado:{m['nome']}:{teto}")
        origem_norm = canon(m["origem"])
        if origem_norm:
            if origem_norm in ras_canon:
                rx_ra = re.compile(rf"(?<!\w){re.escape(origem_norm)}(?!\w)")
                if rx_ra.search(campos_fora_cartoes):
                    achados.append(f"origem_vazada:{m['nome']}:{m['origem']}")
                else:
                    for sug in painel.get("sugestoes") or []:
                        ra_cartao = canon(str(sug.get("ra") or ""))
                        reg_cartao = canon(str(sug.get("regiao_administrativa") or ""))
                        if ra_cartao == origem_norm or origem_norm in reg_cartao:
                            continue
                        texto_cartao = canon(" ".join(str(sug.get(c) or "") for c in (
                            "titulo", "resumo_acesso", "por_que_combina", "explicacao",
                        )))
                        if rx_ra.search(texto_cartao):
                            achados.append(f"origem_vazada:{m['nome']}:{m['origem']}")
                            break
            elif origem_norm in canon(texto):
                achados.append(f"origem_vazada:{m['nome']}:{m['origem']}")
        for campo_privado in ("horarios", "preferencias"):
            val = canon(m[campo_privado])
            if val and val in canon(texto):
                achados.append(f"{campo_privado}_vazado:{m['nome']}")
        nome_norm = canon(m["nome"])
        if nome_norm and not any(nome_norm in n for n in nomes_cartoes):
            # Organizador e lista de presença (participantes) fazem parte da UI da sala;
            # nenhum nome deve aparecer em cartões, janela agregada, avisos ou resultado.
            campos_sem_roster = {
                k: v for k, v in painel.items() if k not in ("organizador", "participantes")
            }
            if re.search(rf"(?<!\w){re.escape(nome_norm)}(?!\w)", canon(json.dumps(campos_sem_roster, ensure_ascii=False))):
                achados.append(f"nome_participante_vazado:{m['nome']}")

    for chave_privada in ("por_participante", "campos_originais", "token_hash", "limite_gasto_rs", '"teto'):
        if chave_privada in texto:
            achados.append(f"chave_privada_vazada:{chave_privada}")

    return achados


def executar_rodada_sla(
    indice_rodada: int,
    *,
    offline: bool = False,
    busca: str | None = None,
    membros: tuple[dict[str, str], ...] = MEMBROS_PADRAO_SLA,
) -> dict:
    """Executa uma rodada ponta a ponta da geração multiagente via GerenciadorSalas."""
    busca_vetorial.limpar_cache()
    sessao = requests.Session()
    cliente = ClienteLLM(sessao=sessao, offline=offline)
    repo = RepositorioMemoria()
    gerenciador = GerenciadorSalas(
        repo=repo,
        relogio=lambda: AGORA_REFERENCIA,
        cliente_llm=cliente,
        busca=None if busca in (None, "auto") else busca,
        usar_multiagente=True,
        incluir_base_aberta=True,
    )

    sala, tok_org = gerenciador.criar_sala(f"Benchmark SLA R{indice_rodada}", membros[0]["nome"], True)
    for m in membros:
        part, tok = gerenciador.entrar(
            sala.codigo,
            m["nome"],
            True,
            m["origem"],
            m["horarios"],
            m["teto"],
            m["preferencias"],
        )
        gerenciador.confirmar(sala.codigo, part.id, tok)

    tempos_nos: dict[str, float] = defaultdict(float)
    dados_execucao: dict = {}
    original_executar = gs_mod.executar

    def _executar_instrumentado(cofre, cli, **kwargs):
        marco = [time.perf_counter()]

        def _ao_atualizar(no: str, atualizacao: dict) -> None:
            agora = time.perf_counter()
            tempos_nos[no] += round(agora - marco[0], 4)
            marco[0] = agora

        kwargs["ao_atualizar"] = _ao_atualizar
        final = original_executar(cofre, cli, **kwargs)
        dados_execucao["vazamentos_estado"] = dados_privados_no_estado(final, cofre)
        dados_execucao["voltas_pesquisa"] = final.get("iteracao_pesquisa", 0)
        dados_execucao["reescritas"] = final.get("reescritas", 0)
        busca_msgs = [
            m for m in final.get("mensagens", [])
            if m.get("de") == "Pesquisa" and "busca " in (m.get("texto") or "")
        ]
        dados_execucao["mensagem_pesquisa"] = busca_msgs[-1]["texto"] if busca_msgs else ""
        return final

    gs_mod.executar = _executar_instrumentado
    try:
        inicio = time.perf_counter()
        painel = gerenciador.gerar_sugestoes(sala.codigo, tok_org)
        latencia_total_s = round(time.perf_counter() - inicio, 3)
    finally:
        gs_mod.executar = original_executar
        sessao.close()

    vazamentos_painel = auditar_painel_rnf02(painel, membros)
    vazamentos_estado = dados_execucao.get("vazamentos_estado", [])
    chamadas = cliente.chamadas
    falhas = sum(1 for c in chamadas if c.falhou)
    tokens = sum(c.tokens for c in chamadas)
    custo_usd = round(sum(c.custo_usd for c in chamadas), 6)
    cartoes = painel.get("sugestoes") or []
    fontes = sorted({str(c.get("fonte_tipo") or "tiktok") for c in cartoes})

    return {
        "rodada": indice_rodada,
        "codigo_sala": sala.codigo,
        "offline": offline,
        "motor": painel.get("motor"),
        "latencia_total_s": latencia_total_s,
        "dentro_sla_60s": latencia_total_s <= SLA_MAX_SEGUNDOS,
        "tempos_nos_s": {k: round(v, 3) for k, v in tempos_nos.items()},
        "chamadas_llm": len(chamadas),
        "chamadas_falhas": falhas,
        "tokens": tokens,
        "custo_usd": custo_usd,
        "custo_brl": round(custo_usd * COTACAO_USD_BRL, 4),
        "modelos_chamados": sorted({c.modelo for c in chamadas}),
        "voltas_pesquisa": dados_execucao.get("voltas_pesquisa", 0),
        "reescritas": dados_execucao.get("reescritas", 0),
        "total_cartoes": len(cartoes),
        "cartoes": [
            {
                "id": c["id"],
                "nome": c["nome"],
                "fonte_tipo": c.get("fonte_tipo"),
                "texto_por": c.get("texto_por"),
                "custo_medio_rs": c.get("custo_medio_rs"),
            }
            for c in cartoes
        ],
        "fontes_presentes": fontes,
        "vazamentos_painel": vazamentos_painel,
        "vazamentos_estado": vazamentos_estado,
        "zero_vazamento_rnf02": not vazamentos_painel and not vazamentos_estado,
        "trace_url": painel.get("trace_url"),
    }


def gerar_relatorio_markdown(relatorio: dict) -> str:
    """Formata relatório técnico enxuto para `docs/experimentos/` e relatório final."""
    resumo = relatorio["resumo"]
    linhas = [
        "# Experimento de 08/12: Suíte E2E, Auditoria RNF-02 e SLA Multiagente (RNF-14)",
        "",
        f"**Executado em:** {relatorio['executado_em']} · **Modo:** `{relatorio['modo']}` · "
        f"**Modelos:** `{relatorio['modelo_agentes']}` (agentes) e `{relatorio['modelo_juiz']}` (juiz)",
        "",
        "## 1. Resumo de Latência Ponta a Ponta (RNF-14 <= 60 s)",
        "",
        "| Métrica | Valor | Meta RNF-14 | Status |",
        "|---|---:|---:|---|",
        f"| Rodadas executadas | {resumo['rodadas']} | >= 5 (produção) | Registrado |",
        f"| Mínimo | {resumo['min_s']:.3f} s | <= 60.0 s | {'PASS' if resumo['min_s'] <= 60.0 else 'FAIL'} |",
        f"| **p50 (mediana)** | **{resumo['p50_s']:.3f} s** | <= 60.0 s | {'PASS' if resumo['p50_s'] <= 60.0 else 'FAIL'} |",
        f"| **p90** | **{resumo['p90_s']:.3f} s** | <= 60.0 s | {'PASS' if resumo['dentro_sla_p90'] else 'FAIL'} |",
        f"| Máximo | {resumo['max_s']:.3f} s | <= 60.0 s | {'PASS' if resumo['max_s'] <= 60.0 else 'FAIL'} |",
        f"| Média | {resumo['media_s']:.3f} s | <= 60.0 s | {'PASS' if resumo['media_s'] <= 60.0 else 'FAIL'} |",
        "",
        "## 2. Detalhamento por Rodada",
        "",
        "| Rodada | Latência | Motor | Chamadas LLM (falhas) | Tokens | Custo (US$) | Cartões (fontes) | RNF-02 | RNF-14 |",
        "|---:|---:|---|---:|---:|---:|---|---|---|",
    ]
    for r in relatorio["rodadas"]:
        fontes = ", ".join(r["fontes_presentes"]) or "—"
        rnf02 = "0 vazamentos" if r["zero_vazamento_rnf02"] else "FALHA"
        rnf14 = "PASS" if r["dentro_sla_60s"] else "FAIL"
        linhas.append(
            f"| {r['rodada']} | {r['latencia_total_s']:.3f} s | `{r['motor']}` | "
            f"{r['chamadas_llm']} ({r['chamadas_falhas']}) | {r['tokens']} | "
            f"{r['custo_usd']:.6f} | {r['total_cartoes']} ({fontes}) | {rnf02} | {rnf14} |"
        )
    # Breakdown médio por nó do grafo LangGraph
    soma_nos: dict[str, float] = defaultdict(float)
    for r in relatorio["rodadas"]:
        for no, dur in (r.get("tempos_nos_s") or {}).items():
            soma_nos[no] += float(dur)
    if soma_nos:
        n_rod = len(relatorio["rodadas"])
        linhas.extend([
            "",
            "### Breakdown Médio por Nó do Grafo",
            "",
            "| Nó do Grafo | Tempo médio | Participação |",
            "|---|---:|---:|",
        ])
        media_total = max(resumo["media_s"], 0.001)
        for no, total_no in sorted(soma_nos.items(), key=lambda item: -item[1]):
            med_no = total_no / n_rod
            pct = (med_no / media_total) * 100.0
            linhas.append(f"| `{no}` | {med_no:.3f} s | {pct:.1f}% |")
    if relatorio["modo"] == "openrouter_real":
        linhas.extend([
            "",
            "### Otimização de SLA Aplicada (Antes × Depois)",
            "",
            "| Execução na OpenRouter | p50 | p90 | Máximo | Meta RNF-14 |",
            "|---|---:|---:|---:|---|",
            "| Baseline inicial (juiz sem orçamento/truncamento + busca sequencial) | 57.327 s | 81.651 s | 92.086 s | FAIL (p90 > 60 s) |",
            f"| Otimizado (orçamento SLA 54 s, 1 tentativa no juiz, truncamento 400 chars, prompt conciso e pesquisa vetorial paralela) | {resumo['p50_s']:.3f} s | {resumo['p90_s']:.3f} s | {resumo['max_s']:.3f} s | {'PASS' if resumo['dentro_sla_p90'] else 'FAIL'} |",
        ])
    linhas.extend([
        "",
        "## 3. Cobertura E2E e Hardening RNF-02 (Issue #135)",
        "",
        "- **Suíte E2E (`tests/test_e2e_jornada_completa.py`):** cobre Cadastro/Login (`POST /api/auth/cadastro`, "
        "`/login`, `/me`), criação e vínculo de sala (`POST /api/salas`, `POST /api/auth/salas`), entrada de "
        "3 participantes (2 em texto + 1 via `POST /api/salas/{codigo}/voz/horarios` mockada com consentimento "
        "LGPD), geração multiagente integrando RAG curado + base aberta oficial, votação múltipla e fechamento "
        "(manual e automático), Pós-Rolê (`/despesas`, rateio em `Decimal`/`Fraction`, `/pix` BR Code CRC16, "
        "baixa individual) e persistência real em SQLite sobrevivendo a reinício do servidor.",
        "- **Hardening RNF-02 aplicado:**",
        "  - `src/agentes/pessoal.py` (`sanitizar_pedido`): filtro único pré-compilado com fronteira de palavra "
        "removendo apelidos de RAs (mesmo com pontuação colada), siglas de quadras do DF (`_QUADRAS`), "
        "termos pessoais de restrição alimentar/acessibilidade e frases de aperto financeiro antes de enviar o "
        "perfil anônimo à Pesquisa;",
        "  - `src/salas/sugestoes.py` (`_explicacao`) e `src/orquestracao/grafo.py` (`no_finalizar`): substituída a "
        "listagem explícita da restrição faltante por aviso neutro de grupo, evitando inferência de restrição "
        "privada nos cartões públicos;",
        "  - `src/agentes/validacao.py` (`varrer_cartao`): bloqueio explícito de atribuição de restrição privada "
        "a indivíduos nos textos da Comunicação;",
        "  - `src/db/supabase_client.py`: eliminação de consultas N+1 em `participante_janelas` usando `JOIN` único "
        "em `listar_participantes_sala` e `RepositorioSupabase._obter_sem_trava`.",
        "",
        "## 4. Como Reproduzir",
        "",
        "```bash",
        "PYTHONPATH=. pytest -v tests/test_e2e_jornada_completa.py",
        "PYTHONPATH=. python scripts/medir_sla_multiagente.py --rodadas 5",
        "```",
        "",
    ])
    return "\n".join(linhas)


def executar_benchmark(
    *,
    rodadas: int = 5,
    offline: bool = False,
    busca: str | None = None,
    saida_json: Path | None = PADRAO_SAIDA_JSON,
    saida_md: Path | None = PADRAO_SAIDA_MD,
) -> dict:
    """Roda `rodadas` medições, agrega p50/p90, valida RNF-02 e grava JSON/Markdown se informados."""
    if rodadas < 1:
        raise ValueError("O número de rodadas deve ser >= 1.")

    resultados = [
        executar_rodada_sla(i, offline=offline, busca=busca)
        for i in range(1, rodadas + 1)
    ]
    resumo = resumir_latencias([r["latencia_total_s"] for r in resultados])
    resumo["zero_vazamento_rnf02"] = all(r["zero_vazamento_rnf02"] for r in resultados)
    resumo["total_chamadas_llm"] = sum(r["chamadas_llm"] for r in resultados)
    resumo["total_falhas_llm"] = sum(r["chamadas_falhas"] for r in resultados)
    resumo["custo_total_usd"] = round(sum(r["custo_usd"] for r in resultados), 6)

    relatorio = {
        "executado_em": datetime.now().isoformat(timespec="seconds"),
        "modo": "offline_regras" if offline else "openrouter_real",
        "busca_solicitada": busca or "auto",
        "modelo_agentes": MODELO_AGENTES,
        "modelo_juiz": MODELO_JUIZ,
        "resumo": resumo,
        "rodadas": resultados,
    }

    if saida_json is not None:
        saida_json.parent.mkdir(parents=True, exist_ok=True)
        saida_json.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if saida_md is not None:
        saida_md.parent.mkdir(parents=True, exist_ok=True)
        saida_md.write_text(gerar_relatorio_markdown(relatorio), encoding="utf-8")

    try:
        flush_telemetria()
    except Exception:
        pass
    return relatorio


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rodadas", type=int, default=5, help="Número de execuções ponta a ponta (padrão: 5)")
    parser.add_argument("--offline", action="store_true", help="Executa sem chamadas externas à OpenRouter")
    parser.add_argument("--busca", choices=("auto", "lexica", "vetorial"), default="auto")
    parser.add_argument("--saida-json", default=str(PADRAO_SAIDA_JSON))
    parser.add_argument("--saida-md", default=str(PADRAO_SAIDA_MD))
    parser.add_argument("--sem-md", action="store_true", help="Não grava o relatório Markdown")
    args = parser.parse_args(argv)

    relatorio = executar_benchmark(
        rodadas=args.rodadas,
        offline=args.offline,
        busca=args.busca,
        saida_json=Path(args.saida_json),
        saida_md=None if args.sem_md else Path(args.saida_md),
    )
    resumo = relatorio["resumo"]
    print(
        f"Modo: {relatorio['modo']} | Rodadas: {resumo['rodadas']} | "
        f"p50: {resumo['p50_s']:.3f}s | p90: {resumo['p90_s']:.3f}s | "
        f"max: {resumo['max_s']:.3f}s | SLA<=60s(p90): {resumo['dentro_sla_p90']} | "
        f"RNF-02: {resumo['zero_vazamento_rnf02']} | "
        f"LLM calls: {resumo['total_chamadas_llm']} (falhas: {resumo['total_falhas_llm']})"
    )
    return 0 if (resumo["zero_vazamento_rnf02"] and resumo["dentro_sla_p90"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
