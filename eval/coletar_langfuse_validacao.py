"""Coleta os números de uma rodada de validação no Langfuse (issue #137, métrica M5).

Busca o trace `grafo_sala_multiagente` de uma rodada pela API pública do Langfuse e grava
**só números** numa linha de `eval/resultados/validacao-usuarios/langfuse.csv`: duração,
chamadas de LLM, erros, custo, cartões, motor e as notas dos avaliadores. Nenhum texto de
entrada ou saída do trace é gravado (protocolo em
`docs/experimentos/2026-12-09-validacao-usuarios-producao.md`).

Uso:
    python -m eval.coletar_langfuse_validacao --rodada R1 --trace-id <id>
    python -m eval.coletar_langfuse_validacao --rodada R1 --sessao sala:ROLE-XXXX

Com `--sessao`, o script usa o trace mais recente da sessão e grava só o `trace_id`: o código
da sala não vai para o arquivo. Rodar de novo para a mesma rodada substitui a linha dela.

Requer `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` (no `.env` ou no ambiente). O endereço vem
de `LANGFUSE_BASE_URL` ou `LANGFUSE_HOST` (padrão: https://cloud.langfuse.com).
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO_SAIDA = RAIZ / "eval" / "resultados" / "validacao-usuarios" / "langfuse.csv"

NOME_TRACE = "grafo_sala_multiagente"
COLUNAS = (
    "rodada",
    "trace_id",
    "coletado_em",
    "duracao_s",
    "chamadas_llm",
    "erros_llm",
    "custo_usd",
    "cartoes_gerados",
    "motor_inferido",
    "privacidade_rnf02",
    "clareza_tom_cartoes",
    "traces_na_sessao",
)
RE_RODADA = re.compile(r"^R\d+$")

BuscarJson = Callable[[str, Mapping[str, Any] | None], Any]


class ErroColeta(RuntimeError):
    """Falha que o script explica em português, sem traceback."""


def _numero(valor: Any) -> float | None:
    """Converte para float; devolve None para ausente, booleano ou texto que não é número."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _ultimas_notas(scores: list[Mapping[str, Any]]) -> dict[str, float]:
    """Nota mais recente de cada nome. Um avaliador pode rodar mais de uma vez no mesmo trace."""
    por_nome: dict[str, tuple[str, float]] = {}
    for s in scores or []:
        nome, valor = s.get("name"), _numero(s.get("value"))
        if not nome or valor is None:
            continue
        quando = str(s.get("timestamp") or "")
        if nome not in por_nome or quando >= por_nome[nome][0]:
            por_nome[nome] = (quando, valor)
    return {nome: valor for nome, (_, valor) in por_nome.items()}


def _duracao_s(trace: Mapping[str, Any], observacoes: list[Mapping[str, Any]]) -> float | None:
    """Usa a latência do trace; sem ela, calcula do primeiro início ao último fim das observações."""
    latencia = _numero(trace.get("latency"))
    if latencia is not None:
        return latencia
    inicios, fins = [], []
    for o in observacoes:
        try:
            if o.get("startTime"):
                inicios.append(datetime.fromisoformat(str(o["startTime"]).replace("Z", "+00:00")))
            if o.get("endTime"):
                fins.append(datetime.fromisoformat(str(o["endTime"]).replace("Z", "+00:00")))
        except ValueError:
            continue
    if inicios and fins:
        return (max(fins) - min(inicios)).total_seconds()
    return None


def _custo_usd(trace: Mapping[str, Any], geracoes: list[Mapping[str, Any]], notas: Mapping[str, float]) -> float | None:
    """Custo do trace; sem ele, a soma das gerações; sem elas, o score `custo_total_usd` do próprio app."""
    custo = _numero(trace.get("totalCost"))
    if custo is not None:
        return custo
    parciais = [_numero(g.get("calculatedTotalCost")) for g in geracoes]
    parciais = [p for p in parciais if p is not None]
    if parciais:
        return sum(parciais)
    return notas.get("custo_total_usd")


def resumir_trace(trace: Mapping[str, Any]) -> dict[str, Any]:
    """Reduz o trace completo aos números da M5. Não lê `input` nem `output` de nada."""
    observacoes = list(trace.get("observations") or [])
    geracoes = [o for o in observacoes if str(o.get("type", "")).upper() == "GENERATION"]
    erros = [g for g in geracoes if str(g.get("level", "")).upper() == "ERROR"]
    notas = _ultimas_notas(list(trace.get("scores") or []))

    convergiu = notas.get("convergiu")
    cartoes = notas.get("cartoes_gerados")
    # Mesma regra de src/salas/gerenciador_salas.py: o app só troca para o motor de regras
    # quando o grafo não devolve nenhum cartão (ou falha antes de registrar a nota).
    motor = "multiagente_langgraph" if convergiu == 1.0 else "regras"

    return {
        "trace_id": str(trace.get("id") or ""),
        "duracao_s": _duracao_s(trace, observacoes),
        "chamadas_llm": len(geracoes),
        "erros_llm": len(erros),
        "custo_usd": _custo_usd(trace, geracoes, notas),
        "cartoes_gerados": int(cartoes) if cartoes is not None else None,
        "motor_inferido": motor,
        "privacidade_rnf02": notas.get("privacidade_rnf02"),
        "clareza_tom_cartoes": notas.get("clareza_tom_cartoes"),
    }


def _cliente_http() -> BuscarJson:
    """Função `buscar_json(caminho, params)` autenticada na API pública do Langfuse."""
    import requests

    from src.telemetria._env import carregar_env

    carregar_env()
    chave_publica = os.environ.get("LANGFUSE_PUBLIC_KEY")
    chave_secreta = os.environ.get("LANGFUSE_SECRET_KEY")
    if not chave_publica or not chave_secreta:
        raise ErroColeta("Faltam LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY no .env ou no ambiente.")
    host = (os.environ.get("LANGFUSE_BASE_URL") or os.environ.get("LANGFUSE_HOST")
            or "https://cloud.langfuse.com").rstrip("/")

    sessao = requests.Session()
    sessao.auth = (chave_publica, chave_secreta)

    def buscar_json(caminho: str, params: Mapping[str, Any] | None = None) -> Any:
        try:
            resp = sessao.get(f"{host}{caminho}", params=params, timeout=30)
        except requests.RequestException as exc:
            raise ErroColeta(f"Não consegui falar com {host} ({type(exc).__name__}). Confira a internet e o endereço.")
        if resp.status_code == 401:
            raise ErroColeta("O Langfuse recusou as chaves (HTTP 401). Confira o projeto e as chaves do .env.")
        if resp.status_code == 404:
            raise ErroColeta(
                "Trace não encontrado (HTTP 404). Confira o id; um trace recém-criado pode levar alguns "
                "segundos para aparecer."
            )
        if not resp.ok:
            raise ErroColeta(f"O Langfuse respondeu HTTP {resp.status_code} em {caminho}.")
        return resp.json()

    return buscar_json


def trace_mais_recente_da_sessao(buscar_json: BuscarJson, sessao: str) -> tuple[str, int]:
    """Id do trace `grafo_sala_multiagente` mais recente da sessão e quantos existem nela.

    Mais de um trace significa que alguém gerou as sugestões de novo; vale o último, que é o
    que o grupo viu na votação.
    """
    resposta = buscar_json("/api/public/traces", {"sessionId": sessao, "name": NOME_TRACE, "limit": 50})
    traces = list((resposta or {}).get("data") or [])
    if not traces:
        raise ErroColeta(f"Nenhum trace '{NOME_TRACE}' nessa sessão. Confira o código da sala.")
    mais_recente = max(traces, key=lambda t: str(t.get("timestamp") or ""))
    return str(mais_recente["id"]), len(traces)


def _formatar(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float):
        return f"{valor:.6f}".rstrip("0").rstrip(".") or "0"
    return str(valor)


def gravar_linha(linha: Mapping[str, Any], caminho: Path = ARQUIVO_SAIDA) -> None:
    """Grava a linha da rodada no CSV, substituindo a anterior da mesma rodada, em ordem de rodada."""
    linhas: dict[str, dict[str, str]] = {}
    if caminho.exists():
        with caminho.open(encoding="utf-8", newline="") as f:
            for existente in csv.DictReader(f):
                linhas[existente["rodada"]] = existente
    linhas[str(linha["rodada"])] = {c: _formatar(linha.get(c)) for c in COLUNAS}

    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUNAS, lineterminator="\n")
        escritor.writeheader()
        for rodada in sorted(linhas, key=lambda r: int(r[1:]) if r[1:].isdigit() else 0):
            escritor.writerow({c: linhas[rodada].get(c, "") for c in COLUNAS})


def coletar(
    rodada: str,
    *,
    trace_id: str | None = None,
    sessao: str | None = None,
    buscar_json: BuscarJson | None = None,
    caminho: Path = ARQUIVO_SAIDA,
    agora: datetime | None = None,
) -> dict[str, Any]:
    """Busca o trace da rodada, resume e grava. Devolve a linha gravada."""
    if not RE_RODADA.match(rodada):
        raise ErroColeta(f"Rodada inválida: '{rodada}'. Use R1, R2, ...")
    if bool(trace_id) == bool(sessao):
        raise ErroColeta("Informe só um dos dois: --trace-id ou --sessao.")

    buscar = buscar_json or _cliente_http()
    traces_na_sessao = None
    if sessao:
        trace_id, traces_na_sessao = trace_mais_recente_da_sessao(buscar, sessao)

    trace = buscar(f"/api/public/traces/{trace_id}", None)
    if trace.get("name") not in (None, NOME_TRACE):
        raise ErroColeta(f"O trace é '{trace.get('name')}', não '{NOME_TRACE}'. Confira o id.")

    linha = {
        "rodada": rodada,
        **resumir_trace(trace),
        "coletado_em": (agora or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "traces_na_sessao": traces_na_sessao,
    }
    gravar_linha(linha, caminho)
    return linha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grava os números de uma rodada de validação vindos do Langfuse.")
    parser.add_argument("--rodada", required=True, help="R1, R2, ...")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--trace-id", help="Id do trace grafo_sala_multiagente da rodada.")
    grupo.add_argument("--sessao", help="Sessão do Langfuse (sala:ROLE-XXXX). Não é gravada.")
    parser.add_argument("--saida", type=Path, default=ARQUIVO_SAIDA, help="CSV de saída.")
    args = parser.parse_args(argv)

    try:
        linha = coletar(args.rodada, trace_id=args.trace_id, sessao=args.sessao, caminho=args.saida)
    except ErroColeta as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1

    for coluna in COLUNAS:
        print(f"{coluna:>20}: {_formatar(linha.get(coluna)) or '(vazio)'}")
    if linha.get("privacidade_rnf02") is None or linha.get("clareza_tom_cartoes") is None:
        print("\nAVISO: faltam notas dos avaliadores do Langfuse. Elas rodam depois do trace; "
              "tente de novo em alguns minutos.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
