"""Monitoramento sintético de produção (/health, /status e /metrics) — Issue #159.

Consulta os endpoints públicos sem PII da aplicação em produção (Azure Container Apps),
avalia disponibilidade e SLOs operacionais, e gera relatório JSON + resumo Markdown para o
workflow `.github/workflows/monitorar-producao.yaml` (GitHub Issue + Discord).

Códigos de saída:
- `0`: produção saudável e dentro dos SLOs (ou `--nao-falhar-em-alerta` ativo)
- `2`: um ou mais alertas operacionais detectados (ou simulados via `--simular-alerta`)
- `1`: erro inesperado de execução/configuração
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

import requests

APP_URL_PADRAO = (
    "https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io"
)

EXIT_OK = 0
EXIT_ERRO = 1
EXIT_ALERTA = 2

LIMIARES_PADRAO: dict[str, float] = {
    "max_taxa_erro_5xx": 0.05,
    "max_latencia_p95_geracao_ms": 60000.0,
    "max_taxa_fallback_multiagente": 0.30,
    "max_taxa_fallback_lexico": 0.30,
    "max_taxa_zero_sugestoes": 0.40,
    "max_taxa_erro_juiz": 0.20,
    "max_custo_diario_usd": 5.0,
}


def _alerta(
    codigo: str,
    severidade: str,
    mensagem: str,
    valor_atual: Any = None,
    limiar: Any = None,
    *,
    simulado: bool = False,
) -> dict[str, Any]:
    return {
        "codigo": codigo,
        "severidade": severidade,
        "mensagem": mensagem,
        "valor_atual": valor_atual,
        "limiar": limiar,
        "simulado": simulado,
    }


def _buscar_json(
    sessao: Any,
    url: str,
    *,
    timeout_s: float = 25.0,
    tentativas: int = 2,
    espera_retry_s: float = 3.0,
    dormir=time.sleep,
) -> dict[str, Any]:
    """Executa GET com retry curto para absorver cold start (`minReplicas: 0`) no Azure."""
    ultimo_erro: str | None = None
    ultimo_status: int | None = None
    ultima_latencia_ms = 0.0
    ultimo_corpo: dict[str, Any] | None = None

    for tentativa in range(1, max(1, tentativas) + 1):
        t0 = time.perf_counter()
        try:
            resp = sessao.get(url, timeout=timeout_s)
            ultima_latencia_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            ultimo_status = int(resp.status_code)
            try:
                corpo = resp.json()
                ultimo_corpo = corpo if isinstance(corpo, dict) else None
            except Exception:
                ultimo_corpo = None
            ultimo_erro = None
            if ultimo_status < 500 or tentativa == tentativas:
                break
        except Exception as exc:
            ultima_latencia_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            ultimo_erro = f"{type(exc).__name__}: {exc}"
            ultimo_status = None
            ultimo_corpo = None
        if tentativa < tentativas and espera_retry_s > 0:
            dormir(espera_retry_s)

    return {
        "url": url,
        "status_code": ultimo_status,
        "latencia_ms": ultima_latencia_ms,
        "erro": ultimo_erro,
        "dados": ultimo_corpo,
    }


def _numero_valido(valor: Any) -> float | None:
    if isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(float(valor)):
        return float(valor)
    return None


def avaliar_producao(
    app_url: str,
    *,
    limiares: dict[str, float] | None = None,
    simular_alerta: bool = False,
    sessao: Any = None,
    timeout_s: float = 25.0,
    tentativas: int = 2,
    espera_retry_s: float = 3.0,
    dormir=time.sleep,
) -> dict[str, Any]:
    """Consulta `/health`, `/status` e `/metrics` e devolve relatório estruturado sem PII."""
    base_url = (app_url or "").strip().rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError(f"APP_URL inválida: {app_url!r}")

    cliente = sessao or requests
    tetos = {**LIMIARES_PADRAO, **(limiares or {})}
    alertas: list[dict[str, Any]] = []

    res_health = _buscar_json(
        cliente,
        f"{base_url}/health",
        timeout_s=timeout_s,
        tentativas=tentativas,
        espera_retry_s=espera_retry_s,
        dormir=dormir,
    )
    if res_health["erro"] is not None:
        res_status = {
            "url": f"{base_url}/status",
            "status_code": None,
            "latencia_ms": 0.0,
            "erro": "ignorado_apos_falha_health",
            "dados": None,
        }
        res_metrics = {
            "url": f"{base_url}/metrics",
            "status_code": None,
            "latencia_ms": 0.0,
            "erro": "ignorado_apos_falha_health",
            "dados": None,
        }
    else:
        res_status = _buscar_json(
            cliente,
            f"{base_url}/status",
            timeout_s=timeout_s,
            tentativas=1,
            espera_retry_s=0.0,
            dormir=dormir,
        )
        res_metrics = _buscar_json(
            cliente,
            f"{base_url}/metrics",
            timeout_s=timeout_s,
            tentativas=1,
            espera_retry_s=0.0,
            dormir=dormir,
        )

    # 1. Avaliação de /health
    if res_health["erro"] is not None:
        alertas.append(
            _alerta(
                "prod_health_indisponivel",
                "critica",
                f"Falha ao consultar /health ({res_health['erro']}).",
                res_health["erro"],
                "HTTP 200 healthy",
            )
        )
    elif res_health["status_code"] != 200:
        motivos = (res_health["dados"] or {}).get("motivos") or []
        detalhe = f" ({', '.join(map(str, motivos))})" if motivos else ""
        alertas.append(
            _alerta(
                "prod_health_degradado",
                "critica",
                f"/health retornou HTTP {res_health['status_code']}{detalhe}.",
                res_health["status_code"],
                200,
            )
        )
    elif (res_health["dados"] or {}).get("status") != "healthy":
        alertas.append(
            _alerta(
                "prod_health_status_inesperado",
                "critica",
                f"/health retornou status={(res_health['dados'] or {}).get('status')!r}.",
                (res_health["dados"] or {}).get("status"),
                "healthy",
            )
        )

    # 2. Avaliação de /status
    if res_status["erro"] is not None or res_status["status_code"] != 200:
        alertas.append(
            _alerta(
                "prod_status_indisponivel",
                "alta",
                f"/status indisponível (HTTP {res_status['status_code']}, erro={res_status['erro']}).",
                res_status["status_code"],
                200,
            )
        )
    elif (res_status["dados"] or {}).get("status") != "online":
        alertas.append(
            _alerta(
                "prod_status_offline",
                "alta",
                f"/status retornou status={(res_status['dados'] or {}).get('status')!r}.",
                (res_status["dados"] or {}).get("status"),
                "online",
            )
        )

    # 3. Avaliação de /metrics (SLIs, SLOs, janela e amostras — Issues #159 e #193)
    slis: dict[str, Any] = {}
    amostras_por_sli: dict[str, Any] = {}
    slos_status: dict[str, Any] = {}
    slos_pendentes: list[dict[str, Any]] = []
    janela_metricas: dict[str, Any] = {
        "janela_desde": None,
        "janela_duracao_s": None,
        "uptime_s": None,
        "persistencia": {"modo": "desconhecido", "persistente": False, "sobrevive_reinicio": False},
        "slos_pendentes": [],
        "janela_curta_volatil": False,
        "confiavel_para_normalizacao": True,
    }
    if res_metrics["erro"] is not None or res_metrics["status_code"] != 200 or res_metrics["dados"] is None:
        alertas.append(
            _alerta(
                "prod_metrics_indisponivel",
                "alta",
                f"/metrics indisponível (HTTP {res_metrics['status_code']}, erro={res_metrics['erro']}).",
                res_metrics["status_code"],
                200,
            )
        )
    else:
        payload = res_metrics["dados"]
        slis = dict(payload.get("slis") or {})
        amostras_por_sli = dict(payload.get("amostras_por_sli") or {})
        slos_status = dict(payload.get("slos_status") or {})
        persistencia_remota = payload.get("persistencia")
        if isinstance(persistencia_remota, dict):
            persistencia_info = {
                "modo": str(persistencia_remota.get("modo") or "desconhecido"),
                "persistente": bool(persistencia_remota.get("persistente")),
                "sobrevive_reinicio": bool(persistencia_remota.get("sobrevive_reinicio")),
            }
        else:
            persistencia_info = {"modo": "desconhecido", "persistente": False, "sobrevive_reinicio": False}

        for cod_slo, st in slos_status.items():
            if isinstance(st, dict) and st.get("avaliado") is False:
                slos_pendentes.append(
                    {
                        "codigo": str(cod_slo),
                        "metrica": st.get("metrica"),
                        "amostras_atuais": st.get("amostras_atuais", 0),
                        "min_amostras": st.get("min_amostras", 0),
                        "amostras_pendentes": st.get("amostras_pendentes", 0),
                        "valor_atual": st.get("valor_atual"),
                        "limiar": st.get("limiar"),
                    }
                )

        uptime_val = _numero_valido(payload.get("uptime_s"))
        janela_curta_volatil = bool(
            isinstance(persistencia_remota, dict)
            and not persistencia_info["sobrevive_reinicio"]
            and uptime_val is not None
            and uptime_val < 300.0
        )
        confiavel_para_normalizacao = not (janela_curta_volatil and bool(slos_pendentes))
        janela_metricas = {
            "janela_desde": payload.get("janela_desde"),
            "janela_duracao_s": _numero_valido(payload.get("janela_duracao_s")),
            "uptime_s": uptime_val,
            "persistencia": persistencia_info,
            "slos_pendentes": slos_pendentes,
            "janela_curta_volatil": janela_curta_volatil,
            "confiavel_para_normalizacao": confiavel_para_normalizacao,
        }
        slos_remotos = payload.get("slos")
        if isinstance(slos_remotos, dict):
            for chave in LIMIARES_PADRAO:
                val_remoto = _numero_valido(slos_remotos.get(chave))
                if val_remoto is not None and (limiares is None or chave not in limiares):
                    tetos[chave] = val_remoto

        alertas_remotos = payload.get("alertas")
        servidor_avaliou_slos = isinstance(alertas_remotos, list)
        codigos_ja_vistos: set[str] = set()

        for alerta_remoto in (alertas_remotos if servidor_avaliou_slos else []):
            if not isinstance(alerta_remoto, dict):
                continue
            cod = str(alerta_remoto.get("codigo") or "slo_remoto")
            codigos_ja_vistos.add(cod)
            alertas.append(
                _alerta(
                    cod,
                    str(alerta_remoto.get("severidade") or "alta"),
                    str(alerta_remoto.get("mensagem") or "Violação de SLO reportada por /metrics."),
                    alerta_remoto.get("valor_atual"),
                    alerta_remoto.get("limiar"),
                )
            )

        # Quando o servidor já retorna `alertas` avaliados com seus próprios SLOs e
        # `min_amostras_taxa` (sem override explícito de `limiares`), confiamos nessa
        # avaliação; `regras_locais` fica como fallback para payloads legados ou
        # quando o chamador fornece `limiares` customizados.
        if not servidor_avaliou_slos or limiares is not None:
            regras_locais = (
                ("slo_erro_5xx", "taxa_erro_5xx", "max_taxa_erro_5xx", "critica", "Taxa de erro 5xx acima do teto"),
                (
                    "slo_latencia_p95_geracao",
                    "geracao_latencia_p95_ms",
                    "max_latencia_p95_geracao_ms",
                    "alta",
                    "Latência p95 da geração acima do SLA (RNF-14)",
                ),
                (
                    "slo_fallback_multiagente",
                    "taxa_fallback_multiagente",
                    "max_taxa_fallback_multiagente",
                    "alta",
                    "Fallback multiagente → regras acima do teto",
                ),
                (
                    "slo_fallback_lexico",
                    "taxa_fallback_lexico",
                    "max_taxa_fallback_lexico",
                    "alta",
                    "Fallback busca vetorial → léxica acima do teto",
                ),
                (
                    "slo_zero_sugestoes",
                    "taxa_zero_sugestoes",
                    "max_taxa_zero_sugestoes",
                    "media",
                    "Taxa de 0 sugestões acima do teto",
                ),
                (
                    "slo_erro_juiz",
                    "taxa_erro_juiz",
                    "max_taxa_erro_juiz",
                    "alta",
                    "Taxa de erro do Juiz LLM acima do teto",
                ),
                (
                    "slo_custo_diario_usd",
                    "custo_diario_usd",
                    "max_custo_diario_usd",
                    "alta",
                    "Custo estimado de LLM em 24 h acima do teto",
                ),
            )
            for codigo, chave_sli, chave_teto, severidade, desc in regras_locais:
                if codigo in codigos_ja_vistos:
                    continue
                val = _numero_valido(slis.get(chave_sli))
                teto = float(tetos[chave_teto])
                if val is not None and val > teto:
                    alertas.append(_alerta(codigo, severidade, f"{desc}: {val} > {teto}.", val, teto))

        if payload.get("status") == "alerta" and not codigos_ja_vistos and not alertas:
            alertas.append(
                _alerta(
                    "prod_metrics_status_alerta",
                    "alta",
                    "/metrics reportou status='alerta'.",
                    "alerta",
                    "ok",
                )
            )

    # 4. Simulação explícita de violação de limiar (critério de aceite da Issue #159)
    if simular_alerta:
        alertas.append(
            _alerta(
                "simulacao_violacao_slo",
                "alta",
                "[SIMULAÇÃO] Violação sintética de limiar acionada via workflow_dispatch "
                "para validar disparo automático de alertas (GitHub Issue + Discord).",
                0.15,
                tetos["max_taxa_erro_5xx"],
                simulado=True,
            )
        )

    status_dados = res_status["dados"] or {}
    health_dados = res_health["dados"] or {}

    return {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "app_url": base_url,
        "status": "alerta" if alertas else "ok",
        "simulado": bool(simular_alerta),
        "total_alertas": len(alertas),
        "alertas": alertas,
        "endpoints": {
            "health": {
                "status_code": res_health["status_code"],
                "latencia_ms": res_health["latencia_ms"],
                "status": health_dados.get("status"),
                "erro": res_health["erro"],
            },
            "status": {
                "status_code": res_status["status_code"],
                "latencia_ms": res_status["latencia_ms"],
                "status": status_dados.get("status"),
                "versao": status_dados.get("versao"),
                "ambiente": status_dados.get("ambiente"),
                "base_lugares_total": (status_dados.get("base_lugares") or {}).get("total"),
                "erro": res_status["erro"],
            },
            "metrics": {
                "status_code": res_metrics["status_code"],
                "latencia_ms": res_metrics["latencia_ms"],
                "status": (res_metrics["dados"] or {}).get("status"),
                "erro": res_metrics["erro"],
            },
        },
        "slis": slis,
        "amostras_por_sli": amostras_por_sli,
        "slos_status": slos_status,
        "janela_metricas": janela_metricas,
        "limiares": tetos,
    }


def formatar_markdown(relatorio: dict[str, Any]) -> str:
    """Formata resumo Markdown limpo para Job Summary e corpo da GitHub Issue."""
    titulo = (
        "# Monitoramento de Produção — ALERTA"
        if relatorio["status"] == "alerta"
        else "# Monitoramento de Produção — SAUDÁVEL"
    )
    if relatorio.get("simulado"):
        titulo += " (SIMULAÇÃO)"

    ep = relatorio["endpoints"]
    linhas = [
        titulo,
        "",
        f"- **Gerado em:** `{relatorio['gerado_em']}`",
        f"- **URL monitorada:** {relatorio['app_url']}",
        f"- **Versão em produção:** `{ep['status'].get('versao') or 'indisponível'}` (`{ep['status'].get('ambiente') or 'desconhecido'}`)",
        f"- **Alertas:** `{relatorio['total_alertas']}`",
        "",
        "## Saúde dos Endpoints",
        "",
        "| Endpoint | HTTP | Status | Latência (ms) |",
        "|---|---:|---|---:|",
        f"| `/health` | `{ep['health']['status_code']}` | `{ep['health']['status'] or ep['health']['erro'] or 'desconhecido'}` | {ep['health']['latencia_ms']} |",
        f"| `/status` | `{ep['status']['status_code']}` | `{ep['status']['status'] or ep['status']['erro'] or 'desconhecido'}` | {ep['status']['latencia_ms']} |",
        f"| `/metrics` | `{ep['metrics']['status_code']}` | `{ep['metrics']['status'] or ep['metrics']['erro'] or 'sem_slis'}` | {ep['metrics']['latencia_ms']} |",
        "",
    ]

    if relatorio["alertas"]:
        linhas.extend(
            [
                "## Alertas Detectados",
                "",
                "| Severidade | Código | Valor Atual | Limiar | Detalhe |",
                "|---|---|---:|---:|---|",
            ]
        )
        for a in relatorio["alertas"]:
            linhas.append(
                f"| `{a['severidade']}` | `{a['codigo']}` | `{a['valor_atual']}` | `{a['limiar']}` | {a['mensagem']} |"
            )
        linhas.append("")

    slis = relatorio.get("slis") or {}
    amostras = relatorio.get("amostras_por_sli") or {}
    janela = relatorio.get("janela_metricas") or {}
    if janela.get("janela_desde") or janela.get("uptime_s") is not None:
        pers = janela.get("persistencia") or {}
        linhas.extend(
            [
                "## Janela de Métricas e Persistência (`/metrics`)",
                "",
                f"- **Modo de persistência:** `{pers.get('modo', 'desconhecido')}` (`sobrevive_reinicio={pers.get('sobrevive_reinicio', False)}`)",
                f"- **Janela desde (UTC):** `{janela.get('janela_desde') or 'não informado'}` (`janela_duracao_s={janela.get('janela_duracao_s')}`, `uptime_s={janela.get('uptime_s')}`)",
                f"- **Confiável para normalização automática:** `{janela.get('confiavel_para_normalizacao', True)}`",
                "",
            ]
        )
        if janela.get("janela_curta_volatil"):
            linhas.extend(
                [
                    "> Aviso: réplica recém-iniciada sem persistência ativa (`uptime_s < 300 s`); SLOs com amostra insuficiente não encerram alertas abertos automaticamente.",
                    "",
                ]
            )
        pendentes = janela.get("slos_pendentes") or []
        if pendentes:
            linhas.extend(
                [
                    "### SLOs com amostra ainda insuficiente",
                    "",
                    "| SLO | Métrica | Amostras | Mínimo | Pendentes | Valor Atual | Limiar |",
                    "|---|---|---:|---:|---:|---:|---:|",
                ]
            )
            for p in pendentes:
                linhas.append(
                    f"| `{p['codigo']}` | `{p.get('metrica')}` | `{p.get('amostras_atuais')}` | `{p.get('min_amostras')}` | `{p.get('amostras_pendentes')}` | `{p.get('valor_atual')}` | `{p.get('limiar')}` |"
                )
            linhas.append("")

    if slis:
        linhas.extend(
            [
                "## SLIs Operacionais (`/metrics` — Zero PII)",
                "",
                "| Indicador | Valor | Amostras |",
                "|---|---:|---:|",
            ]
        )
        for chave, valor in slis.items():
            qtd_amostras = amostras.get(chave, "—")
            linhas.append(f"| `{chave}` | `{valor}` | `{qtd_amostras}` |")
        linhas.append("")

    return "\n".join(linhas)


def formatar_payload_discord(
    relatorio: dict[str, Any],
    *,
    issue_url: str | None = None,
    run_url: str | None = None,
) -> dict[str, Any]:
    """Monta payload JSON seguro (<= 1900 chars, zero PII) para Webhook do Discord."""
    prefixo = "[SIMULAÇÃO DE ALERTA]" if relatorio.get("simulado") else "[ALERTA PRODUÇÃO]"
    linhas = [
        f"**{prefixo}** `{relatorio['total_alertas']}` alerta(s) em {relatorio['app_url']}",
    ]
    for a in (relatorio.get("alertas") or [])[:5]:
        linhas.append(f"- `[{str(a['severidade']).upper()}]` `{a['codigo']}`: {a['mensagem']}")
    if len(relatorio.get("alertas") or []) > 5:
        linhas.append(f"- ... e mais {len(relatorio['alertas']) - 5} alerta(s).")

    slis = relatorio.get("slis") or {}
    if slis:
        linhas.append(
            "**SLIs:** "
            f"5xx=`{slis.get('taxa_erro_5xx')}` | "
            f"p95_geração=`{slis.get('geracao_latencia_p95_ms')}ms` | "
            f"fallback_multi=`{slis.get('taxa_fallback_multiagente')}` | "
            f"erro_juiz=`{slis.get('taxa_erro_juiz')}` | "
            f"custo_24h=`US${slis.get('custo_diario_usd')}`"
        )
    if issue_url:
        linhas.append(f"**Issue:** {issue_url}")
    if run_url:
        linhas.append(f"**Execução:** {run_url}")

    return {"content": "\n".join(linhas)[:1900]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monitoramento sintético de produção (Issue #159).")
    parser.add_argument("--app-url", default=APP_URL_PADRAO, help="URL base da aplicação em produção.")
    parser.add_argument("--timeout", type=float, default=25.0, help="Timeout HTTP em segundos.")
    parser.add_argument("--tentativas", type=int, default=2, help="Tentativas em /health (absorve cold start).")
    parser.add_argument(
        "--simular-alerta",
        action="store_true",
        help="Injeta violação sintética de limiar para validar disparo de alertas.",
    )
    parser.add_argument(
        "--saida-json",
        type=Path,
        default=Path("eval/resultados/monitoramento-producao.json"),
        help="Caminho do relatório JSON.",
    )
    parser.add_argument(
        "--saida-md",
        type=Path,
        default=Path("eval/resultados/monitoramento-producao.md"),
        help="Caminho do resumo Markdown.",
    )
    parser.add_argument(
        "--nao-falhar-em-alerta",
        action="store_true",
        help="Retorna exit code 0 mesmo quando houver alerta.",
    )
    args = parser.parse_args(argv)

    try:
        relatorio = avaliar_producao(
            args.app_url,
            simular_alerta=args.simular_alerta,
            timeout_s=args.timeout,
            tentativas=args.tentativas,
        )
        markdown = formatar_markdown(relatorio)
        args.saida_json.parent.mkdir(parents=True, exist_ok=True)
        args.saida_md.parent.mkdir(parents=True, exist_ok=True)
        args.saida_json.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        args.saida_md.write_text(markdown, encoding="utf-8")
        print(markdown)
    except Exception as exc:
        print(f"Erro no monitoramento de produção ({type(exc).__name__}): {exc}", file=sys.stderr)
        return EXIT_ERRO

    if relatorio["status"] == "alerta" and not args.nao_falhar_em_alerta:
        return EXIT_ALERTA
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
