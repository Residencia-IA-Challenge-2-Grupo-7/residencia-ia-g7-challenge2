"""Consolida as rodadas da validação com usuários e calcula as métricas M1 a M5 (issue #137).

Lê, de `eval/resultados/validacao-usuarios/`:

- os 4 CSVs da ficha do facilitador (`rodadas`, `participantes`, `voz`, `ajudas`),
  no formato de `docs/pesquisa/ficha-facilitador-rodada.md`;
- `langfuse.csv`, gravado por `eval/coletar_langfuse_validacao.py`;
- `questionario.csv`, as respostas exportadas do Google Forms
  (`docs/pesquisa/questionario-pos-rodada.md`), **sem** a coluna de data e hora.

Confere tudo antes de calcular e lista todos os problemas de uma vez. Grava `resumo.json`
na mesma pasta e imprime as tabelas em Markdown, prontas para o texto do experimento.

Uso:
    python -m eval.consolidar_validacao
    python -m eval.consolidar_validacao --pasta outra/pasta --sem-json
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Mapping

RAIZ = Path(__file__).resolve().parents[1]
PASTA_PADRAO = RAIZ / "eval" / "resultados" / "validacao-usuarios"

# ----------------------------------------------------------------------------- formatos da ficha

COLUNAS_FICHA: dict[str, tuple[str, ...]] = {
    "rodadas": ("rodada", "data", "versao", "experimento_ab", "n_participantes", "role_real", "cold_start",
                "t_ultimo_confirmar", "t_toque_gerar", "t_cartoes", "t_orquestrado", "trace_id"),
    "participantes": ("rodada", "pessoa", "papel", "usou_voz", "compreensao_gasto", "compreensao_tempo",
                      "ajudas", "viu_dado_alheio"),
    "voz": ("rodada", "pessoa", "uso", "resultado"),
    "ajudas": ("rodada", "pessoa", "momento", "tela", "duvida"),
}
VALORES: dict[str, frozenset[str]] = {
    "role_real": frozenset({"sim", "nao"}),
    "cold_start": frozenset({"sim", "nao"}),
    "papel": frozenset({"organizador", "convidado"}),
    "usou_voz": frozenset({"sim", "nao"}),
    "compreensao_gasto": frozenset({"certa", "errada"}),
    "compreensao_tempo": frozenset({"certa", "errada"}),
    "viu_dado_alheio": frozenset({"sim", "nao"}),
    "resultado": frozenset({"certo", "corrigido", "perguntou", "erro_silencioso", "falhou"}),
    "tela": frozenset({"entrada", "meus_dados", "votacao", "resultado"}),
}
RE_RODADA = re.compile(r"^R\d+$")
RE_PESSOA = re.compile(r"^P\d+$")
RE_TEMPO = re.compile(r"^(?:(\d+):)?(\d{1,3}):([0-5]\d)$")

# ----------------------------------------------------------------------------- questionário

ITENS_ESCALA: dict[str, str] = {
    "2.1a": "Entendi por que cada lugar foi sugerido para o grupo.",
    "2.1b": "Ficou claro quanto eu gastaria em cada opção.",
    "2.1c": "Ficou claro quanto tempo eu levaria para chegar.",
    "2.1d": "Fiquei em dúvida sobre o que algum cartão queria dizer.",
    "2.1e": "As informações dos cartões bastaram para eu votar.",
    "3.1a": "Eu me senti seguro(a) informando meu limite de gasto.",
    "3.1b": "Achei que outras pessoas da sala poderiam ver meu limite de gasto.",
    "3.1c": "Achei que outras pessoas da sala poderiam ver de onde eu ia sair.",
    "4.1a": "Eu usaria o app para combinar o próximo rolê com meus amigos.",
    "4.1b": "Combinar pelo app deu menos trabalho do que combinar pelo WhatsApp.",
    "4.1c": "Em algum momento não soube o que fazer no app.",
    "4.1d": "O lugar escolhido combinou comigo.",
    "4.1e": "A escolha pareceu favorecer algumas pessoas do grupo.",
    "5.1a": "O texto que apareceu depois que falei estava certo.",
    "5.1b": "Falar foi mais fácil do que digitar os horários.",
    "5.1c": "Fiquei desconfortável em falar meus horários em voz alta.",
}
INVERTIDOS = frozenset({"2.1d", "3.1b", "3.1c", "4.1c", "4.1e", "5.1c"})
OUTRAS_PERGUNTAS: dict[str, str] = {
    "1.1": "Código da rodada",
    "1.2": "Você já tinha usado este app antes de hoje?",
    "1.3": "Você usou o microfone para dizer seus horários?",
    "6.1": "Pense no último rolê que o seu grupo combinou por mensagens",
    "6.2": "O que mais atrapalhou ou deu trabalho no app hoje?",
    "6.3": "O que mais ajudou?",
}
ESCALA_C = {"discordo totalmente": 1, "discordo": 2, "neutro": 3, "concordo": 4, "concordo totalmente": 5}
NAO_SE_APLICA = "nao se aplica"
RESPOSTAS_1_3 = {"sim": "sim", "nao, preferi digitar": "digitou", "nao vi essa opcao": "nao_viu"}
FAIXAS_6_1 = ("menos de 15 minutos", "de 15 a 60 minutos", "de 1 a 3 horas", "de 3 a 24 horas",
              "mais de 1 dia", "nao lembro")
COLUNAS_PROIBIDAS = ("carimbo de data/hora", "timestamp", "endereco de e-mail", "email address")

# Plano de análise do questionário: blocos com meta e blocos só descritivos.
BLOCOS_META: dict[str, tuple[str, ...]] = {
    "M3_clareza": ("2.1a", "2.1b", "2.1c", "2.1d", "2.1e"),
    "M4_privacidade": ("3.1a", "3.1b", "3.1c"),
    "M4_satisfacao": ("4.1a", "4.1b"),
}
BLOCOS_DESCRITIVOS: dict[str, tuple[str, ...]] = {
    "facilidade": ("4.1c",),
    "justica": ("4.1d", "4.1e"),
    "voz_percebida": ("5.1a", "5.1b", "5.1c"),
}

META_CONCORDANCIA = 0.80
META_COMPREENSAO = 0.80
META_VOZ_SUCESSO = 0.90
META_GERACAO_S = 60


class ErroDados(ValueError):
    """Um ou mais problemas nos arquivos de entrada; a mensagem lista todos."""

    def __init__(self, problemas: list[str]):
        self.problemas = problemas
        super().__init__("\n".join(f"- {p}" for p in problemas))


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, sem espaços repetidos: 'Não  vi' -> 'nao vi'."""
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.lower().split())


# ----------------------------------------------------------------------------- leitura

def ler_csv(caminho: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Lê um CSV salvo pelo Planilhas Google ou pelo Excel em português.

    O Excel em pt-BR salva com `;` e, no formato "CSV (separado por vírgulas)", em Windows-1252;
    o Planilhas salva com `,` em UTF-8. Aceita os dois.
    """
    bruto = caminho.read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252")
    primeira = texto.splitlines()[0] if texto.strip() else ""
    separador = ";" if primeira.count(";") > primeira.count(",") else ","
    # StringIO, e não splitlines(): resposta aberta do Forms pode ter quebra de linha dentro das aspas.
    leitor = csv.DictReader(io.StringIO(texto, newline=""), delimiter=separador)
    cabecalho = [(c or "").strip() for c in (leitor.fieldnames or [])]
    linhas = []
    for linha in leitor:
        if not any((v or "").strip() for v in linha.values() if isinstance(v, str)):
            continue  # linha em branco no fim da planilha
        linhas.append({(k or "").strip(): (v or "").strip() for k, v in linha.items() if k is not None})
    return cabecalho, linhas


def segundos(valor: str) -> int | None:
    """'mm:ss' ou 'h:mm:ss' -> segundos; None se o formato não serve."""
    m = RE_TEMPO.match(valor or "")
    if not m:
        return None
    horas, minutos, segs = (int(g) if g else 0 for g in m.groups())
    return horas * 3600 + minutos * 60 + segs


def _ler_ficha(pasta: Path, problemas: list[str]) -> dict[str, list[dict[str, str]]]:
    tabelas: dict[str, list[dict[str, str]]] = {}
    for nome, colunas in COLUNAS_FICHA.items():
        caminho = pasta / f"{nome}.csv"
        if not caminho.exists():
            problemas.append(f"{nome}.csv não existe em {pasta}.")
            tabelas[nome] = []
            continue
        cabecalho, linhas = ler_csv(caminho)
        faltam = [c for c in colunas if c not in cabecalho]
        if faltam:
            problemas.append(f"{nome}.csv: faltam as colunas {', '.join(faltam)}.")
            tabelas[nome] = []
            continue
        for i, linha in enumerate(linhas, start=2):
            for coluna in colunas:
                if coluna in VALORES:
                    linha[coluna] = normalizar(linha[coluna])
                    if linha[coluna] not in VALORES[coluna]:
                        problemas.append(f"{nome}.csv, linha {i}: '{linha[coluna]}' não vale em {coluna} "
                                         f"(use {', '.join(sorted(VALORES[coluna]))}).")
            if not RE_RODADA.match(linha["rodada"]):
                problemas.append(f"{nome}.csv, linha {i}: rodada '{linha['rodada']}' fora do formato R1, R2, ...")
            if "pessoa" in linha and not RE_PESSOA.match(linha["pessoa"]):
                problemas.append(f"{nome}.csv, linha {i}: pessoa '{linha['pessoa']}' fora do formato P1, P2, ...")
        tabelas[nome] = linhas
    return tabelas


def _mapear_questionario(cabecalho: list[str], problemas: list[str]) -> dict[str, str]:
    """Liga cada coluna do CSV do Forms ao código do item (2.1a, 6.1, ...).

    Aceita o código como cabeçalho ou o cabeçalho que o Forms gera: o texto da pergunta e,
    nas grades, a afirmação entre colchetes.
    """
    mapa: dict[str, str] = {}
    textos = {c: normalizar(t).rstrip(".?") for c, t in {**ITENS_ESCALA, **OUTRAS_PERGUNTAS}.items()}
    for coluna in cabecalho:
        n = normalizar(coluna)
        if any(n.startswith(p) for p in COLUNAS_PROIBIDAS):
            problemas.append(f"questionario.csv: remova a coluna '{coluna}' antes de salvar no repositório "
                             "(junto com a rodada, ela ajuda a identificar quem respondeu).")
            continue
        if coluna in textos:
            mapa[coluna] = coluna
            continue
        colchete = re.search(r"\[(.+)\]\s*$", coluna)
        alvo = normalizar(colchete.group(1)).rstrip(".?") if colchete else n
        achados = [c for c, t in textos.items() if t and (t in alvo if colchete else t in n)]
        if colchete:
            achados = [c for c in achados if c in ITENS_ESCALA]
        if len(achados) == 1:
            mapa[coluna] = achados[0]
        else:
            problemas.append(f"questionario.csv: não reconheci a coluna '{coluna}'. "
                             "Use o texto do questionário ou o código do item (ex.: 2.1a).")
    repetidos = [c for c, n in Counter(mapa.values()).items() if n > 1]
    for codigo in repetidos:
        problemas.append(f"questionario.csv: mais de uma coluna corresponde ao item {codigo}.")
    return mapa


def _ler_questionario(pasta: Path, problemas: list[str], avisos: list[str]) -> list[dict[str, Any]] | None:
    caminho = pasta / "questionario.csv"
    if not caminho.exists():
        avisos.append("questionario.csv não existe: M3 (percepção) e M4 ficam pendentes.")
        return None
    cabecalho, linhas = ler_csv(caminho)
    mapa = _mapear_questionario(cabecalho, problemas)
    if "1.1" not in mapa.values():
        problemas.append("questionario.csv: falta a pergunta 1.1 (código da rodada).")
        return None

    respostas = []
    for i, linha in enumerate(linhas, start=2):
        r: dict[str, Any] = {}
        for coluna, codigo in mapa.items():
            valor = linha.get(coluna, "")
            nv = normalizar(valor)
            if codigo in ITENS_ESCALA:
                if nv in ("", NAO_SE_APLICA):
                    r[codigo] = None
                elif nv in ESCALA_C:
                    r[codigo] = ESCALA_C[nv]
                elif nv in {"1", "2", "3", "4", "5"}:
                    r[codigo] = int(nv)
                else:
                    problemas.append(f"questionario.csv, linha {i}: '{valor}' não é da escala C no item {codigo}.")
            elif codigo == "1.1":
                r[codigo] = valor.upper()
                if not RE_RODADA.match(r[codigo]):
                    problemas.append(f"questionario.csv, linha {i}: rodada '{valor}' fora do formato R1, R2, ...")
            elif codigo == "1.2":
                r[codigo] = {"sim": True, "nao": False}.get(nv)
            elif codigo == "1.3":
                r[codigo] = RESPOSTAS_1_3.get(nv)
            elif codigo == "6.1":
                r[codigo] = nv if nv in FAIXAS_6_1 else (None if not nv else "outra")
            else:
                r[codigo] = bool(valor)  # abertas: só se respondeu; o texto vai à mão para o relatório
        respostas.append(r)
    return respostas


# ----------------------------------------------------------------------------- conferência cruzada

def _conferir(t: Mapping[str, list[dict[str, str]]], questionario: list[dict[str, Any]] | None,
              problemas: list[str], avisos: list[str]) -> None:
    rodadas = {r["rodada"]: r for r in t["rodadas"]}
    if len(rodadas) != len(t["rodadas"]):
        problemas.append("rodadas.csv: há rodada repetida.")
    if len(rodadas) < 2:
        avisos.append(f"Só {len(rodadas)} rodada(s): o protocolo pede pelo menos 2.")

    pessoas = Counter((p["rodada"], p["pessoa"]) for p in t["participantes"])
    for (rodada, pessoa), n in pessoas.items():
        if n > 1:
            problemas.append(f"participantes.csv: {rodada}-{pessoa} aparece {n} vezes.")

    for codigo, r in rodadas.items():
        tempos = [segundos(r[c]) for c in ("t_ultimo_confirmar", "t_toque_gerar", "t_cartoes", "t_orquestrado")]
        if any(x is None for x in tempos):
            problemas.append(f"rodadas.csv, {codigo}: tempos devem estar em mm:ss.")
        elif tempos != sorted(tempos):
            problemas.append(f"rodadas.csv, {codigo}: os tempos têm de crescer na ordem "
                             "confirmar ≤ gerar ≤ cartões ≤ orquestrado.")
        try:
            n_decl = int(r["n_participantes"])
        except ValueError:
            problemas.append(f"rodadas.csv, {codigo}: n_participantes não é inteiro.")
            continue
        do_codigo = [p for p in t["participantes"] if p["rodada"] == codigo]
        if n_decl != len(do_codigo):
            problemas.append(f"{codigo}: rodadas.csv diz {n_decl} participantes, participantes.csv tem {len(do_codigo)}.")
        if not 3 <= n_decl <= 6:
            avisos.append(f"{codigo}: {n_decl} participantes, fora da faixa de 3 a 6 do protocolo.")
        organizadores = [p for p in do_codigo if p["papel"] == "organizador"]
        if len(organizadores) != 1:
            problemas.append(f"{codigo}: precisa de exatamente 1 organizador em participantes.csv.")
        if not any(p["usou_voz"] == "sim" for p in do_codigo):
            avisos.append(f"{codigo}: ninguém usou o microfone; o protocolo pede pelo menos 1 pessoa.")
        if questionario is not None:
            respondidas = sum(1 for q in questionario if q.get("1.1") == codigo)
            if respondidas > n_decl:
                problemas.append(f"{codigo}: {respondidas} questionários para {n_decl} participantes.")
            elif respondidas < n_decl:
                avisos.append(f"{codigo}: {respondidas} de {n_decl} pessoas responderam ao questionário.")

    for nome in ("participantes", "voz", "ajudas"):
        for linha in t[nome]:
            if linha["rodada"] not in rodadas:
                problemas.append(f"{nome}.csv: a rodada {linha['rodada']} não está em rodadas.csv.")
    conhecidas = set(pessoas)
    for nome in ("voz", "ajudas"):
        for linha in t[nome]:
            if (linha["rodada"], linha["pessoa"]) not in conhecidas:
                problemas.append(f"{nome}.csv: {linha['rodada']}-{linha['pessoa']} não está em participantes.csv.")
    if questionario is not None:
        for q in questionario:
            if q.get("1.1") and q["1.1"] not in rodadas:
                problemas.append(f"questionario.csv: a rodada {q['1.1']} não está em rodadas.csv.")

    com_voz = {(p["rodada"], p["pessoa"]) for p in t["participantes"] if p["usou_voz"] == "sim"}
    com_uso = {(v["rodada"], v["pessoa"]) for v in t["voz"]}
    for rodada, pessoa in sorted(com_voz ^ com_uso):
        problemas.append(f"{rodada}-{pessoa}: usou_voz em participantes.csv não bate com voz.csv.")

    ajudas_por_pessoa = Counter((a["rodada"], a["pessoa"]) for a in t["ajudas"])
    for p in t["participantes"]:
        try:
            declaradas = int(p["ajudas"])
        except ValueError:
            problemas.append(f"participantes.csv: ajudas de {p['rodada']}-{p['pessoa']} não é inteiro.")
            continue
        if declaradas != ajudas_por_pessoa[(p["rodada"], p["pessoa"])]:
            problemas.append(f"{p['rodada']}-{p['pessoa']}: participantes.csv diz {declaradas} ajuda(s), "
                             f"ajudas.csv tem {ajudas_por_pessoa[(p['rodada'], p['pessoa'])]}.")


# ----------------------------------------------------------------------------- métricas

def _proporcao(acertos: int, total: int) -> float | None:
    return round(acertos / total, 4) if total else None


def _meta(valor: float | int | None, alvo: float | int, *, menor_melhor: bool = False) -> bool | None:
    if valor is None:
        return None
    return valor <= alvo if menor_melhor else valor >= alvo


def _nota_corrigida(resposta: Mapping[str, Any], item: str) -> int | None:
    nota = resposta.get(item)
    if nota is None:
        return None
    return 6 - nota if item in INVERTIDOS else nota


def concordancia(respostas: Iterable[Mapping[str, Any]], itens: Iterable[str]) -> dict[str, Any]:
    """% de respostas com nota 4 ou 5 depois de inverter os (R), somando pessoas e itens."""
    notas = [n for r in respostas for i in itens if (n := _nota_corrigida(r, i)) is not None]
    concordam = sum(1 for n in notas if n >= 4)
    return {"concordam": concordam, "respostas": len(notas), "proporcao": _proporcao(concordam, len(notas))}


def _suspeita(resposta: Mapping[str, Any]) -> bool:
    """Concorda que se sentiu seguro(a) (3.1a) e que outros veriam o limite (3.1b, sem inverter)."""
    a, b = resposta.get("3.1a"), resposta.get("3.1b")
    return a is not None and b is not None and a >= 4 and b >= 4


def _m1(rodadas: list[dict[str, str]], langfuse: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    por_rodada = {}
    for r in rodadas:
        conf, gerar, cartoes, fim = (segundos(r[c]) for c in
                                     ("t_ultimo_confirmar", "t_toque_gerar", "t_cartoes", "t_orquestrado"))
        geracao = cartoes - gerar
        trace = langfuse.get(r["rodada"], {})
        duracao_trace = float(trace["duracao_s"]) if trace.get("duracao_s") else None
        por_rodada[r["rodada"]] = {
            "total_s": fim,
            "coleta_s": conf,
            "espera_s": gerar - conf,
            "geracao_s": geracao,
            "votacao_s": fim - cartoes,
            "geracao_trace_s": duracao_trace,
            "meta_geracao_atingida": _meta(geracao, META_GERACAO_S, menor_melhor=True),
            "role_real": r["role_real"] == "sim",
            "cold_start": r["cold_start"] == "sim",
        }
    totais = [v["total_s"] for v in por_rodada.values()]
    return {
        "por_rodada": por_rodada,
        "mediana_total_s": median(totais) if totais else None,
        "meta_geracao_s": META_GERACAO_S,
        "meta_geracao_atingida_em_todas": (all(v["meta_geracao_atingida"] for v in por_rodada.values())
                                           if por_rodada else None),
    }


def _m2(voz: list[dict[str, str]]) -> dict[str, Any]:
    contagem = Counter(v["resultado"] for v in voz)
    usos = len(voz)
    sucesso = contagem["certo"] + contagem["corrigido"]
    proporcao = _proporcao(sucesso, usos)
    return {
        "usos": usos,
        "por_resultado": {r: contagem[r] for r in sorted(VALORES["resultado"])},
        "sucesso": sucesso,
        "proporcao_sucesso": proporcao,
        "meta_sucesso": META_VOZ_SUCESSO,
        "meta_sucesso_atingida": _meta(proporcao, META_VOZ_SUCESSO),
        "meta_erro_silencioso_atingida": (contagem["erro_silencioso"] == 0) if usos else None,
    }


def _m3_compreensao(participantes: list[dict[str, str]]) -> dict[str, Any]:
    respostas = [p[c] for p in participantes for c in ("compreensao_gasto", "compreensao_tempo")]
    certas = respostas.count("certa")
    proporcao = _proporcao(certas, len(respostas))
    return {"certas": certas, "respostas": len(respostas), "proporcao": proporcao,
            "meta": META_COMPREENSAO, "meta_atingida": _meta(proporcao, META_COMPREENSAO)}


def _questionario(questionario: list[dict[str, Any]]) -> dict[str, Any]:
    recortes = {
        "todos": questionario,
        "sem_suspeitas": [q for q in questionario if not _suspeita(q)],
        "sem_quem_ja_usou": [q for q in questionario if q.get("1.2") is not True],
    }
    blocos: dict[str, Any] = {}
    for nome, itens in BLOCOS_META.items():
        por_recorte = {rotulo: concordancia(rs, itens) for rotulo, rs in recortes.items()}
        principal = por_recorte["todos"]["proporcao"]
        blocos[nome] = {"itens": list(itens), "meta": META_CONCORDANCIA,
                        "meta_atingida": _meta(principal, META_CONCORDANCIA), **por_recorte}
    for nome, itens in BLOCOS_DESCRITIVOS.items():
        blocos[nome] = {"itens": list(itens), "meta": None, "todos": concordancia(questionario, itens)}

    itens = {}
    for codigo in ITENS_ESCALA:
        brutas = [q.get(codigo) for q in questionario if q.get(codigo) is not None]
        itens[codigo] = {
            "invertido": codigo in INVERTIDOS,
            "distribuicao": {str(n): brutas.count(n) for n in range(1, 6)},
            **concordancia(questionario, [codigo]),
        }
    return {
        "respostas": len(questionario),
        "suspeitas": sum(1 for q in questionario if _suspeita(q)),
        "ja_usaram": sum(1 for q in questionario if q.get("1.2") is True),
        "microfone": dict(Counter(q.get("1.3") or "sem_resposta" for q in questionario)),
        "ultimo_role_por_mensagens": {f: sum(1 for q in questionario if q.get("6.1") == f) for f in FAIXAS_6_1},
        "abertas_respondidas": {c: sum(1 for q in questionario if q.get(c)) for c in ("6.2", "6.3")},
        "blocos": blocos,
        "itens": itens,
    }


def _sigilo(participantes: list[dict[str, str]], langfuse: Mapping[str, Mapping[str, str]],
            rodadas: Iterable[str]) -> dict[str, Any]:
    viram = sum(1 for p in participantes if p["viu_dado_alheio"] == "sim")
    notas = {r: (float(langfuse[r]["privacidade_rnf02"]) if langfuse.get(r, {}).get("privacidade_rnf02") else None)
             for r in rodadas}
    abaixo = [r for r, n in notas.items() if n is not None and n < 1.0]
    pendentes = [r for r, n in notas.items() if n is None]
    return {
        "telas_com_dado_alheio": viram,
        "privacidade_rnf02_por_rodada": notas,
        "rodadas_com_nota_abaixo_de_1": abaixo,
        "rodadas_sem_nota": pendentes,
        "meta_atingida": (viram == 0 and not abaixo) if not pendentes else (False if viram or abaixo else None),
    }


def _m5(langfuse: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    por_rodada = {}
    for rodada, l in sorted(langfuse.items()):
        por_rodada[rodada] = {
            "duracao_s": float(l["duracao_s"]) if l.get("duracao_s") else None,
            "chamadas_llm": int(l["chamadas_llm"]) if l.get("chamadas_llm") else None,
            "erros_llm": int(l["erros_llm"]) if l.get("erros_llm") else None,
            "custo_usd": float(l["custo_usd"]) if l.get("custo_usd") else None,
            "cartoes_gerados": int(l["cartoes_gerados"]) if l.get("cartoes_gerados") else None,
            "motor_inferido": l.get("motor_inferido") or None,
            "clareza_tom_cartoes": float(l["clareza_tom_cartoes"]) if l.get("clareza_tom_cartoes") else None,
            "traces_na_sessao": int(l["traces_na_sessao"]) if l.get("traces_na_sessao") else None,
        }
    custos = [v["custo_usd"] for v in por_rodada.values() if v["custo_usd"] is not None]
    return {"por_rodada": por_rodada, "custo_total_usd": round(sum(custos), 6) if custos else None}


def consolidar(pasta: Path = PASTA_PADRAO) -> dict[str, Any]:
    """Lê e confere os arquivos da pasta e devolve o resumo das métricas. Erros viram `ErroDados`."""
    problemas: list[str] = []
    avisos: list[str] = []
    t = _ler_ficha(pasta, problemas)
    questionario = _ler_questionario(pasta, problemas, avisos)

    langfuse: dict[str, dict[str, str]] = {}
    if (pasta / "langfuse.csv").exists():
        _, linhas = ler_csv(pasta / "langfuse.csv")
        langfuse = {l["rodada"]: l for l in linhas}
    else:
        avisos.append("langfuse.csv não existe: M5 e o sigilo pelo Langfuse ficam pendentes.")

    if not problemas:
        _conferir(t, questionario, problemas, avisos)
    rodadas = [r["rodada"] for r in t["rodadas"]]
    for r in rodadas:
        if langfuse and r not in langfuse:
            avisos.append(f"{r}: sem linha em langfuse.csv.")
    if problemas:
        raise ErroDados(problemas)

    ajudas = t["ajudas"]
    return {
        "rodadas": rodadas,
        "participantes": len(t["participantes"]),
        "avisos": avisos,
        "M1_tempo": _m1(t["rodadas"], langfuse),
        "M2_voz": _m2(t["voz"]),
        "M3_compreensao": _m3_compreensao(t["participantes"]),
        "M3_M4_questionario": _questionario(questionario) if questionario is not None else None,
        "M4_sigilo": _sigilo(t["participantes"], langfuse, rodadas),
        "M5_langfuse": _m5(langfuse),
        "ajudas": {
            "total": len(ajudas),
            "por_tela": dict(Counter(a["tela"] for a in ajudas)),
            "pessoas_ajudadas": len({(a["rodada"], a["pessoa"]) for a in ajudas}),
        },
    }


# ----------------------------------------------------------------------------- Markdown

def _pct(p: float | None) -> str:
    return "—" if p is None else f"{p * 100:.0f}%".replace(".", ",")


def _ok(atingida: bool | None) -> str:
    return {True: "atingida", False: "**não atingida**", None: "pendente"}[atingida]


def _mmss(s: float | int | None) -> str:
    if s is None:
        return "—"
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def markdown(resumo: Mapping[str, Any]) -> str:
    """Tabelas prontas para colar na seção Resultados do experimento."""
    out: list[str] = []
    m1 = resumo["M1_tempo"]
    out += ["### M1. Tempo até a decisão", "",
            "| Rodada | Total | Coleta | Espera | Geração | Geração no trace | Votação | Meta da geração (≤ 60 s) |",
            "|---|---|---|---|---|---|---|---|"]
    for r, v in m1["por_rodada"].items():
        trace = "—" if v["geracao_trace_s"] is None else f"{v['geracao_trace_s']:.1f} s".replace(".", ",")
        out.append(f"| {r} | {_mmss(v['total_s'])} | {_mmss(v['coleta_s'])} | {_mmss(v['espera_s'])} | "
                   f"{v['geracao_s']} s | {trace} | {_mmss(v['votacao_s'])} | {_ok(v['meta_geracao_atingida'])} |")

    m2 = resumo["M2_voz"]
    pr = m2["por_resultado"]
    out += ["", "### M2. Voz no campo de horários", "",
            "| Usos | Certo | Corrigido | Perguntou | Erro silencioso | Falhou | Sucesso | Meta ≥ 90% | Meta 0 erro silencioso |",
            "|---|---|---|---|---|---|---|---|---|",
            f"| {m2['usos']} | {pr['certo']} | {pr['corrigido']} | {pr['perguntou']} | {pr['erro_silencioso']} | "
            f"{pr['falhou']} | {m2['sucesso']} de {m2['usos']} ({_pct(m2['proporcao_sucesso'])}) | "
            f"{_ok(m2['meta_sucesso_atingida'])} | {_ok(m2['meta_erro_silencioso_atingida'])} |"]

    c = resumo["M3_compreensao"]
    out += ["", "### M3. Clareza dos cartões", "",
            f"- Compreensão: {c['certas']} de {c['respostas']} respostas certas ({_pct(c['proporcao'])}); "
            f"meta ≥ 80%: {_ok(c['meta_atingida'])}."]

    q = resumo["M3_M4_questionario"]
    if q:
        out += [f"- Questionário: {q['respostas']} respostas; {q['suspeitas']} suspeita(s); "
                f"{q['ja_usaram']} de quem já tinha usado o app.", "",
                "| Bloco | Concordância | Sem suspeitas | Sem quem já usou | Meta ≥ 80% |", "|---|---|---|---|---|"]
        for nome, b in q["blocos"].items():
            if b["meta"] is None:
                continue
            out.append(f"| {nome} | {b['todos']['concordam']} de {b['todos']['respostas']} ({_pct(b['todos']['proporcao'])}) | "
                       f"{_pct(b['sem_suspeitas']['proporcao'])} | {_pct(b['sem_quem_ja_usou']['proporcao'])} | "
                       f"{_ok(b['meta_atingida'])} |")
        out += ["", "| Item | (R) | 1 | 2 | 3 | 4 | 5 | Concordância |", "|---|---|---|---|---|---|---|---|"]
        for codigo, it in q["itens"].items():
            d = it["distribuicao"]
            out.append(f"| {codigo} | {'sim' if it['invertido'] else ''} | {d['1']} | {d['2']} | {d['3']} | "
                       f"{d['4']} | {d['5']} | {_pct(it['proporcao'])} |")

    s = resumo["M4_sigilo"]
    out += ["", "### M4. Sigilo (RNF-02)", "",
            f"- Telas com dado de outra pessoa: {s['telas_com_dado_alheio']}.",
            f"- `privacidade_rnf02` abaixo de 1: {', '.join(s['rodadas_com_nota_abaixo_de_1']) or 'nenhuma rodada'}; "
            f"sem nota: {', '.join(s['rodadas_sem_nota']) or 'nenhuma'}.",
            f"- Meta de 0 vazamentos: {_ok(s['meta_atingida'])}."]

    m5 = resumo["M5_langfuse"]
    out += ["", "### M5. Langfuse", "",
            "| Rodada | Duração | Chamadas | Erros | Custo (US$) | Cartões | Motor | `clareza_tom_cartoes` | Traces na sessão |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r, v in m5["por_rodada"].items():
        celulas = [v["duracao_s"], v["chamadas_llm"], v["erros_llm"], v["custo_usd"], v["cartoes_gerados"],
                   v["motor_inferido"], v["clareza_tom_cartoes"], v["traces_na_sessao"]]
        out.append(f"| {r} | " + " | ".join("—" if x is None else str(x) for x in celulas) + " |")

    a = resumo["ajudas"]
    out += ["", f"**Ajudas do facilitador:** {a['total']} no total, para {a['pessoas_ajudadas']} pessoa(s); "
            f"por tela: {', '.join(f'{k} {v}' for k, v in sorted(a['por_tela'].items())) or 'nenhuma'}."]
    if resumo["avisos"]:
        out += ["", "**Avisos:**", *[f"- {x}" for x in resumo["avisos"]]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolida as rodadas da validação com usuários (M1 a M5).")
    parser.add_argument("--pasta", type=Path, default=PASTA_PADRAO, help="Pasta com os CSVs das rodadas.")
    parser.add_argument("--sem-json", action="store_true", help="Só imprime o Markdown, sem gravar resumo.json.")
    args = parser.parse_args(argv)

    try:
        resumo = consolidar(args.pasta)
    except ErroDados as exc:
        print("Corrija antes de consolidar:\n" + str(exc), file=sys.stderr)
        return 1

    if not args.sem_json:
        (args.pasta / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    print(markdown(resumo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
