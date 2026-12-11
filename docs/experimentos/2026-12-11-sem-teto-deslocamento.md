# Sem teto máximo de deslocamento — antes/depois do veto de 75 min (ADR 0030, 2026-12-11)

- **Status:** medição antes/depois concluída nos cenários padrão e controle (grafo + fallback); piloto R1/R2 **não** reprocessado — ver honestidade abaixo
- **Decisão:** [ADR 0030](../decisoes/0030-sem-teto-maximo-de-deslocamento.md) (substitui parcialmente a [ADR 0026](../decisoes/0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md) no fallback); ADR 0013 (Menor Miséria) intacta
- **Semana do roadmap:** 6 — Aplicação funcional
- **Instrumentos:** [`eval/diagnosticar_funil.py`](../../eval/diagnosticar_funil.py) nos 2 cenários (274 lugares, offline, sem LLM) + sonda offline do fallback via `GerenciadorSalas` (mesmo padrão de `tests/test_explicacao_poucas_opcoes.py::_sala_do_cenario`; scripts só em `/tmp/opencode`, fora do repo)
- **Resultados (só contagens):** [`sem-teto75-antes.json`](../../eval/resultados/funil/sem-teto75-antes.json) · [`sem-teto75-depois.json`](../../eval/resultados/funil/sem-teto75-depois.json)

## Expectativas declaradas antes da mudança

Registradas antes de editar, a partir do plano da tarefa:

| Cenário | Expectativa |
|---|---|
| Padrão (teto com Pesquisa perfeita) | 0 → 1 (o lugar que só caía por deslocamento) |
| Controle (gabarito na janela comum) | 21 → mais de 21 (Lefit e Hamburgueria Espacial só caíam por deslocamento; Cachorrão da 5 segue fora por horário) |
| Piloto R1/R2 (#207) | **Não destrava**: deslocamento foi motivo único 0/8 células e o orçamento reconstrói como veto de 100% na R1 — remover o veto não garante ≥ 3 cartões |

Medido antes (diagnóstico): padrão 0 aprovados / 0 cartões possíveis, 1 vetado só por deslocamento; controle 30 aprovados, 17 só por deslocamento. No gabarito de janela comum comum aos testes: padrão 0, controle 21.

## Resultados — diagnóstico do funil (grafo, Pesquisa perfeita)

| Cenário | Medida | Antes | Depois |
|---|---|---:|---:|
| Padrão | Aprovados (teto) | 0 | **1** |
| Padrão | Cartões possíveis (teto) | 0 | **1** |
| Padrão | Grafo offline | 0 | **1** |
| Controle | Aprovados (teto) | 30 | **47** |
| Controle | Cartões possíveis (teto, máx. 4) | 4 | 4 |
| Controle | Grafo offline | 4 | 4 |

Os vetos por motivo perdem a chave `deslocamento` no diagnóstico (o motivo saiu da lista); os 17 do controle que eram só-deslocamento viram aprovados (30 + 17 = 47), e no padrão o único só-deslocamento é o novo aprovado. Os demais vetados por deslocamento mais outro motivo passam a contar só no outro motivo (ex.: no padrão, `vetado_so_por.restricao` sobe para 46 e `orcamento` para 12).

## Resultados — gabarito de janela comum (`data/cenarios_teste_multiagente.json`)

| Cenário | Viáveis antes | Viáveis depois |
|---|---:|---:|
| Padrão | 0 | **1** (o que só caía por deslocamento) |
| Controle | 21 | **35** (+14) |

Entre os 14 novos do controle estão os dois citados que só caíam por deslocamento; eles saem dos citados e entram nos viáveis. O citado fechado na janela comum segue vetado por horário, agora sem nenhum veto por membro. São contadores diferentes do diagnóstico acima (janela comum fixa × primeira janela aberta; base do arquivo do gabarito × 274 avaliados) — os dois sobem, os números não são comparáveis entre si.

## Resultados — fallback (sonda via `GerenciadorSalas`, offline)

| Cenário | Antes | Depois |
|---|---|---|
| Padrão (painel) | 0 cartões (grafo 0 + fallback com veto 0; motivo citava a distância) | **1 cartão do grafo** (tempo máximo 122 min) + explicação curta nos avisos |
| Padrão (motor solo × fallback) | Solo: 4 cartões (122–182 min); fallback com veto: 0 (220 descartes por deslocamento, numa ordem em que o deslocamento era checado antes do orçamento) | Solo e fallback são a **mesma chamada** (sem parâmetro de veto): mesmos 4 cartões, mesmos descartes, sem descarte por deslocamento |
| Controle (painel) | 4 do grafo (máx. 55–67 min) | 4 do grafo, com cartões de 101 e 170 min entre eles |

O grafo offline entrega o cartão do padrão: a Pesquisa léxica o encontra entre os candidatos e ele passa horário, orçamento e restrição — o tempo só conta na pontuação. No controle, o conjunto aprovado maior muda quais cartões a busca limitada entrega; um trajeto de 170 min pode aparecer quando é o candidato que a pesquisa traz e passa nos vetos vivos, porque a ordenação é dentro do conjunto pesquisado (8–10 por volta), não da base inteira.

## Honestidade R1/R2 (piloto) e limites

- **O piloto não destrava com esta mudança.** No [#207](2026-12-11-207-funil-piloto.md), deslocamento nunca foi motivo único (0 nas 8 células) e o orçamento reconstruído veta 100% na R1; sem mexer em orçamento/restrição, R1 e R2 seguem sem ≥ 3 cartões. Não reprocessamos R1/R2 aqui (sem códigos, só cenários): a afirmação é a do #207 aplicada à decisão — quem quiser o número novo precisa rodar o diagnóstico com as salas, como em 11/12.
- **Grafo com 1 cartão não dispara fallback** (a regra anterior — fallback só com 0 — não mudou): uma sala que antes recebia 3–4 cartões do fallback com veto agora pode receber só o 1 do grafo. É o comportamento esperado pelo critério desta tarefa (padrão 0 → 1), mas é uma troca visível: menos cartões, porém nenhum descartado só pelo tempo.
- **Sem estimativa continua sem saber:** lugar sem coordenadas não é mais vetado por tempo em nenhum caminho; segue com nota 30 e "tempo não calculado" no cartão/parecer, como o fallback já fazia.
- **Estimador não calibrado (H2):** os tempos são os do estimador atual (18 km/h + espera no público); recalibrar muda os tempos e as pontuações, não a decisão de não vetar.
- Offline e determinístico: grafo sem LLM, busca léxica, 2 cenários. Não mede produção nem satisfação — para isso, `/metrics` (a chave `deslocamento` da telemetria foi mantida e deve zerar) e o acompanhamento do #189.
- Front: só texto em `ComoFuncionaPage` ("evitar deslocamento inviável" → ordenar pelo pior trajeto); `node_modules` ausente no worktree, typecheck/build não rodados.
