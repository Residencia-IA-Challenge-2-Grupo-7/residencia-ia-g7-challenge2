"""Diagnóstico agregado do funil de vetos do multiagente (issue #189).

Pergunta que este script responde, sala por sala: **por que o grafo entrega menos de 3 cartões?** Ele separa três
causas que o trace do Langfuse mistura:

1. **Teto da base:** passando *todos* os lugares da base pela Logística e pela Validação (como se a Pesquisa fosse
   perfeita), quantos cartões seriam possíveis? Se nem assim chega a 3, o gargalo são as regras, não a busca.
2. **Gargalo dominante:** dos lugares vetados, quantos caíram por **um único** motivo. É esse motivo que, se
   resolvido, libera lugares; um lugar vetado por 3 motivos não volta por mexer em um só.
3. **Janela travada:** quantos vetados passariam em **outra** janela comum. A Logística hoje avalia cada lugar só
   na primeira janela em que ele abre (`logistica._janela`); este número mede o ganho de testar as outras.

Por fim, roda o grafo inteiro em modo offline (sem LLM, Pesquisa por regras) e conta os cartões, para a taxa de
"0 cartões" (o caso em que a sala cai no motor de regras).

Tudo é determinístico (RNF-04) e a saída só tem **contagens** (RNF-02): nenhum nome, origem, teto, marcador de
membro ou id de lugar. Salas reais entram com um rótulo (`R1=CODIGO`); o código da sala não aparece na saída.

Uso:
    PYTHONPATH=. python eval/diagnosticar_funil.py                       # cenários de data/cenarios_teste_multiagente.json
    ROLES_REPOSITORIO=supabase PYTHONPATH=. python eval/diagnosticar_funil.py --sala R1=CODIGO --sala R2=CODIGO
    PYTHONPATH=. python eval/diagnosticar_funil.py --saida eval/resultados/funil/antes.json

O grafo roda sem LLM, com busca léxica e com o Langfuse desligado: o diagnóstico não gera custo nem traces. Com
`--sala`, só lê o banco: não aplica o schema nem grava a sala (o grafo roda sobre uma cópia em memória).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from src.agentes import logistica, validacao
from src.orquestracao.cenarios import carregar_cenarios, para_entrada_do_grafo
from src.orquestracao.contratos import Cofre
from src.orquestracao.grafo import cofre_da_sala, cofre_dos_dados, executar
from src.orquestracao.llm import ClienteLLM
from src.salas import integracoes as integ
from src.salas.janelas import JanelaComum
from src.salas.modelos import FUSO_BRASILIA

MOTIVOS = ("horario", "encerrado", "restricao", "deslocamento", "orcamento")
RE_ROTULO = re.compile(r"^[A-Z][A-Z0-9_-]{0,15}$")


@dataclass
class DiagnosticoSala:
    rotulo: str
    membros: int
    janelas: int
    lugares_avaliados: int
    aprovados: int                          # passam hoje, na janela que a Logística escolhe
    cartoes_possiveis: int                  # teto de cartões com a regra de hoje (Pesquisa perfeita)
    vetos_por_motivo: dict[str, int]        # cada lugar conta em todos os motivos que infringe
    vetado_so_por: dict[str, int]           # lugares vetados por exatamente um motivo
    resgataveis_outra_janela: int           # vetados hoje que passam em alguma outra janela comum
    resgataveis_com_todos: int              # ... numa janela em que o grupo inteiro pode
    cartoes_possiveis_qualquer_janela: int  # teto de cartões se cada lugar pudesse usar a melhor janela
    cartoes_grafo_offline: int              # o que o grafo entrega de fato, sem LLM


def _perfis(cofre: Cofre) -> dict:
    """Os 4 campos de cada membro. Sem rodar o Agente Pessoal, o log pessoal não entra: é uma aproximação que
    vale igual para o antes e o depois."""
    return cofre.perfis_efetivos or {m.id: m.perfil for m in cofre.membros.values()}


def _motivos(cand: dict, cofre: Cofre, janelas: list[JanelaComum], analises: dict) -> list[str]:
    """Todos os motivos de veto de um lugar (a Validação devolve só o primeiro em `vetos`; a contagem tem todos)."""
    rel = validacao.validar_candidatos_regras([cand], janelas=janelas, analises_completas=analises, cofre=cofre)
    return [m for m in MOTIVOS if rel.contagem.get(m)]


def _passa_em(cand: dict, cofre: Cofre, perfis: dict, jc: JanelaComum) -> bool:
    """O lugar passa em todos os vetos se a Logística o avaliar só nesta janela?"""
    analises: dict = {}
    logistica.executar_agente_logistica([cand], perfis, lugares=cofre.lugares, janelas=[jc], agora=cofre.agora,
                                        analises=analises)
    return not _motivos(cand, cofre, [jc], analises)


def _cartoes_do_grafo(cofre_novo: Cofre) -> int:
    final = executar(cofre_novo, ClienteLLM(offline=True), busca="lexica", thread_id="diagnostico", prazo_sla_s=None)
    return len(cofre_novo.sugestoes) or len(final.get("resultado_final_cartoes") or [])


def diagnosticar(rotulo: str, montar_cofre) -> DiagnosticoSala:
    """`montar_cofre()` devolve um Cofre novo a cada chamada: o grafo escreve nele, e a análise não pode herdar."""
    cofre = montar_cofre()
    perfis = _perfis(cofre)
    cofre.perfis_efetivos = perfis
    candidatos = [{"id": i} for i in cofre.lugares]
    analises: dict = {}
    ranking = logistica.executar_agente_logistica(candidatos, perfis, lugares=cofre.lugares, janelas=cofre.janelas,
                                                  agora=cofre.agora, analises=analises)

    aprovados: set[str] = set()
    vetos, so_por = Counter(), Counter()
    resgataveis, com_todos = set(), 0
    for r in ranking:
        cand = {"id": r["id"]}
        motivos = _motivos(cand, cofre, cofre.janelas, analises)
        if not motivos:
            aprovados.add(r["id"])
            continue
        vetos.update(motivos)
        if len(motivos) == 1:
            so_por[motivos[0]] += 1
        janelas_ok = [jc for jc in cofre.janelas if _passa_em(cand, cofre, perfis, jc)]
        if janelas_ok:
            resgataveis.add(r["id"])
            com_todos += any(jc.contagem == len(cofre.membros) for jc in janelas_ok)

    return DiagnosticoSala(
        rotulo=rotulo, membros=len(cofre.membros), janelas=len(cofre.janelas), lugares_avaliados=len(ranking),
        aprovados=len(aprovados),
        cartoes_possiveis=len(validacao.selecionar_cartoes(ranking, aprovados)),
        vetos_por_motivo={m: vetos[m] for m in MOTIVOS}, vetado_so_por={m: so_por[m] for m in MOTIVOS},
        resgataveis_outra_janela=len(resgataveis), resgataveis_com_todos=com_todos,
        cartoes_possiveis_qualquer_janela=len(validacao.selecionar_cartoes(ranking, aprovados | resgataveis)),
        cartoes_grafo_offline=_cartoes_do_grafo(montar_cofre()),
    )


def resumir(salas: list[DiagnosticoSala]) -> dict:
    """Os números da issue: % de salas com >= 3 cartões e % de salas em que o grafo não entrega nada."""
    n = len(salas)
    return {
        "salas": n,
        "pct_salas_3_cartoes": round(sum(s.cartoes_grafo_offline >= 3 for s in salas) / n, 4) if n else 0.0,
        "pct_salas_0_cartoes": round(sum(s.cartoes_grafo_offline == 0 for s in salas) / n, 4) if n else 0.0,
        "vetos_por_motivo": {m: sum(s.vetos_por_motivo[m] for s in salas) for m in MOTIVOS},
        "vetado_so_por": {m: sum(s.vetado_so_por[m] for s in salas) for m in MOTIVOS},
        "resgataveis_outra_janela": sum(s.resgataveis_outra_janela for s in salas),
    }


def _cofres_dos_cenarios(lugares: list[dict]):
    for c in carregar_cenarios():
        dados = para_entrada_do_grafo(c)
        yield f"cenario:{c['id']}", (lambda d=dados: cofre_dos_dados(d, lugares=lugares))


def _somente_leitura(repo) -> None:
    """Impede o repositório de aplicar o `schema.sql` ao ler a sala. `SupabaseClient.obter_sala` chama
    `garantir_schema()`, que roda CREATE/ALTER no banco: contra produção, o diagnóstico mudaria o schema com a
    versão da branch de quem roda. O schema de produção já existe; um diagnóstico só lê."""
    cliente = getattr(repo, "cliente", None)
    if cliente is not None and hasattr(cliente, "_schema_inicializado"):
        cliente._schema_inicializado = True


def _cofres_das_salas(pares: list[str], lugares: list[dict]):
    from src.salas.repositorio import obter_repositorio
    repo = obter_repositorio()
    _somente_leitura(repo)
    for par in pares:
        rotulo, _, codigo = par.partition("=")
        if not RE_ROTULO.match(rotulo) or not codigo or rotulo == codigo.upper():
            raise SystemExit("--sala espera RÓTULO=CÓDIGO com rótulo curto e diferente do código (ex.: R1=...).")
        sala = repo.obter(codigo)
        if sala is None:
            raise SystemExit(f"Sala do rótulo {rotulo} não encontrada (confira ROLES_REPOSITORIO e o .env).")
        yield rotulo, (lambda s=sala: cofre_da_sala(s, lugares, _agora_da_sala(s)))


def _agora_da_sala(sala) -> datetime:
    """O "agora" da criação, no horário de Brasília e sem fuso, como o `relogio()` do gerenciador. Assim as janelas
    e os dias de ônibus grátis ficam como no dia da sala. O Supabase devolve com fuso (UTC); só tirar o fuso
    adiantaria 3 h e poderia trocar o dia de uma janela."""
    c = sala.criado_em
    return c.astimezone(FUSO_BRASILIA).replace(tzinfo=None) if c.tzinfo else c


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sala", action="append", default=[], metavar="RÓTULO=CÓDIGO",
                    help="sala real a reprocessar (repetível); sem --sala, usa os cenários de teste")
    ap.add_argument("--saida", type=Path, help="grava o JSON aqui (só contagens)")
    args = ap.parse_args(argv)
    # Antes de tudo: o diagnóstico não pode virar trace nem score no Langfuse, senão contamina as métricas que ele
    # mede (`cartoes_gerados`, `convergiu`). O `.env` carregado pelo Supabase não sobrescreve uma variável já posta.
    os.environ["LANGFUSE_TRACING_ENABLED"] = "false"

    lugares = list(integ.carregar_lugares())
    fontes = _cofres_das_salas(args.sala, lugares) if args.sala else _cofres_dos_cenarios(lugares)
    salas = [diagnosticar(rotulo, montar) for rotulo, montar in fontes]
    saida = {"gerado_em": datetime.now().replace(microsecond=0).isoformat(),
             "resumo": resumir(salas), "salas": [asdict(s) for s in salas]}
    texto = json.dumps(saida, ensure_ascii=False, indent=2)
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(texto + "\n", encoding="utf-8")
    print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
