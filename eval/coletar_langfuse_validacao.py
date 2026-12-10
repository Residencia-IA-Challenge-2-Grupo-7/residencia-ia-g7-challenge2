"""Coleta os números de uma rodada de validação no Langfuse (issue #137, métrica M5).

Busca as observações do trace `grafo_sala_multiagente` de uma rodada pela API pública do
Langfuse (v2 observations + v3 scores; a antiga v1 de traces foi removida pelo Langfuse Cloud
em 16/11/2026) e grava **só números** numa linha de
`eval/resultados/validacao-usuarios/langfuse.csv`: duração,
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
        nome = s.get("name")
        # Scores booleanos da API v3 voltam como true/false; os numéricos, como número.
        valor = (1.0 if s.get("value") else 0.0) if isinstance(s.get("value"), bool) else _numero(s.get("value"))
        if not nome or valor is None:
            continue
        quando = str(s.get("timestamp") or "")
        if nome not in por_nome or quando >= por_nome[nome][0]:
            por_nome[nome] = (quando, valor)
    return {nome: valor for nome, (_, valor) in por_nome.items()}


def _duracao_s(observacoes: list[Mapping[str, Any]]) -> float | None:
    """Do primeiro início ao último fim das observações do trace."""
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


def _custo_usd(observacoes: list[Mapping[str, Any]], notas: Mapping[str, float]) -> float | None:
    """Soma o custo das observações com preço; sem nenhum, o score `custo_total_usd` do próprio app."""
    parciais = []
    for o in observacoes:
        custo = _numero(o.get("totalCost"))
        if custo is None:
            custo = _numero(o.get("calculatedTotalCost"))
        if custo is not None:
            parciais.append(custo)
    if parciais:
        return sum(parciais)
    return notas.get("custo_total_usd")


def _observacao_raiz(observacoes: list[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    for o in observacoes:
        if o.get("isRootObservation"):
            return o
    return None


def resumir_observacoes(
    trace_id: str,
    observacoes: list[Mapping[str, Any]],
    scores: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Reduz as observações e notas do trace aos números da M5. Não lê `input` nem `output` de nada."""
    geracoes = [o for o in observacoes if str(o.get("type", "")).upper() == "GENERATION"]
    erros = [g for g in geracoes if str(g.get("level", "")).upper() == "ERROR"]
    notas = _ultimas_notas(list(scores or []))

    convergiu = notas.get("convergiu")
    cartoes = notas.get("cartoes_gerados")
    # Mesma regra de src/salas/gerenciador_salas.py: o app só troca para o motor de regras
    # quando o grafo não devolve nenhum cartão (ou falha antes de registrar a nota).
    motor = "multiagente_langgraph" if convergiu == 1.0 else "regras"

    return {
        "trace_id": str(trace_id or ""),
        "duracao_s": _duracao_s(observacoes),
        "chamadas_llm": len(geracoes),
        "erros_llm": len(erros),
        "custo_usd": _custo_usd(observacoes, notas),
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


def _paginar(
    buscar_json: BuscarJson,
    caminho: str,
    params: Mapping[str, Any],
    max_paginas: int = 50,
) -> list[Mapping[str, Any]]:
    """Junta as páginas (`data` + cursor em `meta`) de um endpoint público paginado."""
    dados: list[Mapping[str, Any]] = []
    cursor: str | None = None
    for _ in range(max(1, max_paginas)):
        pagina: dict[str, Any] = {"limit": 100, **params}
        if cursor:
            pagina["cursor"] = cursor
        resposta = buscar_json(caminho, pagina) or {}
        lote = list(resposta.get("data") or [])
        dados.extend(lote)
        cursor = (resposta.get("meta") or {}).get("cursor")
        if not lote or not cursor:
            break
    return dados


def _observacoes_do_trace(buscar_json: BuscarJson, trace_id: str) -> list[Mapping[str, Any]]:
    return _paginar(
        buscar_json,
        "/api/public/v2/observations",
        {"traceId": trace_id, "fields": "core,basic,usage"},
    )


def _scores_do_trace(buscar_json: BuscarJson, trace_id: str) -> list[Mapping[str, Any]]:
    return _paginar(buscar_json, "/api/public/v3/scores", {"traceId": trace_id})


def trace_mais_recente_da_sessao(buscar_json: BuscarJson, sessao: str) -> tuple[str, int]:
    """Id do trace `grafo_sala_multiagente` mais recente da sessão e quantos existem nela.

    Mais de um trace significa que alguém gerou as sugestões de novo; vale o último, que é o
    que o grupo viu na votação. Sem o filtro por nome da API v1, filtramos a observação raiz
    aqui e na sessão quando o campo vem na resposta.
    """
    observacoes = _paginar(
        buscar_json,
        "/api/public/v2/observations",
        {"sessionId": sessao, "fields": "core,basic"},
        max_paginas=20,
    )
    raizes = [
        o for o in observacoes
        if o.get("isRootObservation")
        and o.get("name") == NOME_TRACE
        and o.get("traceId")
        and (not o.get("sessionId") or o.get("sessionId") == sessao)
    ]
    if not raizes:
        raise ErroColeta(f"Nenhum trace '{NOME_TRACE}' nessa sessão. Confira o código da sala.")
    mais_recente = max(raizes, key=lambda o: str(o.get("startTime") or ""))
    return str(mais_recente["traceId"]), len({o["traceId"] for o in raizes})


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

    observacoes = _observacoes_do_trace(buscar, trace_id)
    if not observacoes:
        raise ErroColeta(
            "Trace não encontrado. Confira o id; um trace recém-criado pode levar alguns "
            "segundos para aparecer."
        )
    raiz = _observacao_raiz(observacoes)
    if raiz is not None and raiz.get("name") not in (None, NOME_TRACE):
        raise ErroColeta(f"O trace é '{raiz.get('name')}', não '{NOME_TRACE}'. Confira o id.")
    scores = _scores_do_trace(buscar, trace_id)

    linha = {
        "rodada": rodada,
        **resumir_observacoes(trace_id, observacoes, scores),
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
