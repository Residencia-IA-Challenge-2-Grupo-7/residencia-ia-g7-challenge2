# Re-medição da fidelidade online pós-correção (issue #188, 11/12 — somente leitura)

## Pergunta

Depois da correção do PR #214 (merge em 10/12, `20:32:38Z` — raiz
`grafo_sala_multiagente` enriquecida com `evidencia` por cartão e whitelist
`fatos_publicos` na Comunicação), a média online do avaliador
`fidelidade_rag` já atinge a meta da issue (**≥ 0,90**)?

Resposta curta: **não dá para saber ainda — amostra pós-correção
insuficiente (0 traces incluídos)**. Nenhuma raiz de produção na janela
09–11/12 tem `evidencia` no output, e a única raiz pós-merge com output
teve 0 cartões. Detalhes, método e números abaixo. Esta nota é
somente-leitura (só GET na API do Langfuse; nenhum batch executado) e não
fecha a issue: o aceite exige média ≥ 0,90 provada sobre amostra
suficiente.

## Método

- **Fontes (GET apenas):** API v2 de observations
  (`/api/public/v2/observations`), API v3 de scores
  (`/api/public/v3/scores`) e lista de modelos/preços do projeto
  (`/api/public/models`), conforme o OpenAPI oficial consultado em 11/12.
  Os endpoints v1 de traces/observations foram removidos (HTTP 410 em
  16/11/2026). Nenhuma escrita na API; nenhum batch evaluation ou
  execução nova do juiz foi disparado por esta medição.
- **Janela:** `2026-12-09T00:00:00Z` a `2026-12-12T00:00:00Z` (exclusiva),
  com `environment=producao` para raízes e para o score `fidelidade_rag`.
  A consulta foi feita em 11/12 às 18:22Z (15:22 BRT) — cobre tudo o que
  existia até então.
- **Corte "pós-correção" principal (auditável):** raiz
  `grafo_sala_multiagente` cujo `output` contenha `evidencia` não vazia em
  algum cartão de `cartoes_publicos` (prova de que o payload é pós-#214,
  independente de timestamp de deploy). **Resultado: 0 raízes.**
- **Corte secundário:** `startTime` da raiz ≥ `mergedAt` do PR #214
  (`2026-12-10T20:32:38Z`, via `gh pr view 214`). **Resultado: 4 raízes**
  (detalhadas abaixo); nenhuma delas tem cartão nem `evidencia`.
- **Junção por trace:** (a) score `fidelidade_rag` (NUMERIC) cujo
  `subject` é a observation raiz (`kind=observation`, `id` = raiz);
  (b) score `cartoes_gerados` (NUMERIC, nível de trace) do mesmo
  `traceId`. Amostra incluída = raízes com `fidelidade_rag` **e**
  `cartoes_gerados ≥ 1`. Excluídas: `cartoes_gerados = 0` (contadas e
  listadas) e raízes sem `cartoes_gerados`/sem output (contadas à parte —
  não dá para classificá-las quanto a cartões).
- Registram-se apenas agregados, nomes de modelo, timestamps e prefixos
  de 8 caracteres de IDs. Nenhum conteúdo de pedido/cartão foi impresso
  ou copiado para este relatório.

### Divergência encontrada na junção (importante para reproduzir)

Filtrando `cartoes_gerados` por `environment=producao` vêm só 4 scores,
**nenhum** dos quais pertence às 24 raízes de produção da janela
(interseção vazia). O `cartoes_gerados` das 17 raízes de produção que o
têm está com `environment=default` no score (o registro via API não
passa environment — ver `registrar_score_trace` em
`src/telemetria/langfuse_agentes.py`). Por isso a junção foi feita pelo
`traceId` (raiz em `producao`, score de qualquer environment), e os dois
números são reportados aqui para auditoria: com filtro estrito de
environment no score, a amostra incluída seria 0 também no pré — ou seja,
o filtro estrito mediria a configuração do SDK, não os cartões.

## Amplitude (janela 09–11/12, produção)

| Item | n |
|---|---|
| Raízes `grafo_sala_multiagente` em `producao` | 24 |
| Raízes com exatamente 1 score `fidelidade_rag` (em `producao`) | 24/24 |
| Raízes com `output` presente | 17 (16 com `cartoes_publicos`; 1 só com `cartoes`) |
| Cartões em `cartoes_publicos` | 31 em 16 raízes — **0/31 com `evidencia`** |
| Raízes com `cartoes_gerados` juntável por traceId | 17 (`≥1`: 11; `=0`: 6) |
| Raízes sem `cartoes_gerados` e sem output | 7 (todas com `fidelidade_rag = 0`) |

Distribuição de `cartoes_gerados` nas 17 raízes juntáveis:
`0`×6, `1`×1, `2`×1, `3`×4, `4`×5 (cauda até 4 cartões).

## Resultado pós-correção

| Critério | Raízes | Incluídas (`cg ≥ 1` + fidelidade) | Excluídas (`cg = 0`) | Sem `cg`/sem output |
|---|---|---|---|---|
| `evidencia` no output da raiz | 0 | 0 | 0 | 0 |
| `startTime` ≥ merge do #214 (10/12 20:32:38Z) | 4 | **0** | 1 | 3 |

As 4 raízes pós-merge:

| Trace (prefixo) | Data (UTC) | Cartões | Fidelidade | Situação |
|---|---|---|---|---|
| `521449e1` | 10/12 20:45 | 0 | 0,20 | Output presente, versão `a704bb8a` (o merge do #214), 0 cartões → excluída; sem cartão, `evidencia` não é observável por construção |
| `19de13e7` | 10/12 20:46 | — | 0 | Sem output, sem `cartoes_gerados` → não classificável |
| `a8fceb36` | 10/12 20:46 | — | 0 | Sem output, sem `cartoes_gerados` → não classificável |
| `003609cb` | 11/12 17:07 | — | 0 | Sem output, sem `cartoes_gerados` → não classificável |

**Amostra incluída pós-correção: n = 0 — sem média, sem mediana, sem
mínimo.** A meta ≥ 0,90 não está provada nem refutada: faltam traces
reais pós-deploy com cartões. A consulta foi às 15:22 BRT de 11/12; o uso
de produção da noite de 11/12 ainda não existia nos dados.

## Contexto pré-correção (mesmo filtro analítico, antes)

Raízes antes do merge do #214 e sem `evidencia`: 20 raízes → 11 incluídas
(`cartoes_gerados ≥ 1`), 5 excluídas (`cg = 0`, fidelidades 0,30–0,80) e
4 sem `cg`/sem output na janela do deploy (10/12, 20:16–20:26Z,
fidelidade 0). Estatística das 11 incluídas (o "antes", para evidenciar o
efeito da correção quando a amostra pós existir):

- **Média 0,4318** · mediana 0,35 · mínimo 0,20 · máximo 0,75 ·
  desvio-padrão amostral 0,20 · **% ≥ 0,90: 0%** (valores:
  0,20; 0,20; 0,25; 0,30; 0,35; 0,35; 0,45; 0,60; 0,60; 0,70; 0,75).

Traces incluídos do pré (prefixo, data UTC, nº de cartões, fidelidade):

| Trace | Data | Cartões | Fidelidade |
|---|---|---|---|
| `13ed9f96` | 09/12 | 4 | 0,75 |
| `09fa7902` | 09/12 | 4 | 0,35 |
| `a87d3751` | 09/12 | 4 | 0,30 |
| `038a76f7` | 09/12 | 4 | 0,35 |
| `7cf966f6` | 09/12 | 3 | 0,20 |
| `6c686e08` | 09/12 | 4 | 0,70 |
| `254624fe` | 09/12 | 3 | 0,20 |
| `5b3e1254` | 09/12 | 3 | 0,60 |
| `99be144f` | 10/12 | 1 | 0,45 |
| `b70a4686` | 10/12 | 3 | 0,60 |
| `b6865f5b` | 10/12 | 2 | 0,25 |

Nota: `13ed9f96` (09/12) tem output só com a lista de nomes (versão
anterior a `cartoes_publicos`); entrou na amostra pelo `cartoes_gerados`,
como as demais. Os 31 cartões em `cartoes_publicos` são das outras
10 raízes incluídas; os 4 cartões de `13ed9f96` aparecem só como nomes.

## Custo das execuções do avaliador (somente leitura)

As generations do juiz vivem em `environment=langfuse-llm-as-a-judge`
(não em `producao`), nome `Execute evaluator: fidelidade_rag`, modelo
`deepseek/deepseek-v4.1-flash-1017`. A definição de preço do modelo no
projeto (scope `PROJECT`, criada em 2026-12-10T20:43:02Z) é: entrada
USD 4,5e-08/token, saída USD 2,5e-07/token. Execuções anteriores a essa
definição seguem sem `costDetails` (históricos não recalculam).

| Avaliador (generation do juiz) | Antes da definição | Depois da definição |
|---|---|---|
| `fidelidade_rag` | n=51, com `costDetails` 0, custo USD 0 | n=10, com `costDetails` 10, **custo somado USD 0,004141** |
| `privacidade_rnf02` | n=51, com `costDetails` 0, custo USD 0 | n=10, com `costDetails` 10, custo somado USD 0,004376 |

Total do juiz pós-definição (fidelidade + privacidade): 20 generations,
USD 0,008517. As 10 execuções de `fidelidade_rag` pós-definição incluem
os subjects de produção vazios do pós-merge (10/12 20:45–20:46Z e
11/12 17:07Z) — tokens médios baixos (137,6 entrada / 369,6 saída) porque
a raiz estava vazia; a média geral do avaliador na janela (n=61) é
450,1 entrada / 1.257,2 saída.

**Custo estimado de um batch (não executado)** para obter os 10 traces
com cartões que faltam, sobre a raiz enriquecida — tokens médios gerais
do juiz × preço atual: 450,1 × 4,5e-08 + 1.257,2 × 2,5e-07 ≈
USD 0,000335/execução → **≈ USD 0,0034 para 10**. Com os tokens médios
pós-definição (raízes vazias, subestima): ≈ USD 0,0010 para 10. A raiz
enriquecida adiciona os trechos de evidência ao input, então o valor real
fica acima da base pós-definição e não é medível hoje (não há nenhuma
raiz enriquecida observada); a fórmula acima permite recalcular com os
tokens reais assim que existirem. Ordem de grandeza: milésimos de dólar.

## Suficiência e próximo passo

- **n incluído pós-correção = 0 (< 10) → conclusão: amostra
  insuficiente.** Faltam **10 traces pós-correção com cartões** (com
  `evidencia` no output da raiz, `fidelidade_rag` e
  `cartoes_gerados ≥ 1`) para atingir o mínimo de leitura desta tarefa —
  e, para o aceite da issue, uma média ≥ 0,90 sobre essa amostra.
- Nenhum batch foi executado (proibido nesta tarefa). O master volta à
  usuária para decidir entre: (a) autorizar um batch do juiz sobre as
  raízes enriquecidas quando existirem (custo estimado acima), ou
  (b) aguardar uso real de produção pós-deploy e re-medir com este
  mesmo método.
- **Nada de produto foi corrigido nesta tarefa** — ela é só re-medição.
  Se o batch/uso real mostrar média < 0,90 com a raiz enriquecida, aí
  sim abre-se o lote de correção do produto.

## Limitações

- **Exclusão analítica:** o filtro por score na regra do avaliador não é
  suportado (testado com HTTP 400 pela usuária), então traces com
  `cartoes_gerados = 0` foram excluídos aqui na análise, não na regra —
  as execuções do juiz sobre eles continuam existindo (e custando).
- **7 raízes sem output/sem `cartoes_gerados`** (4 pré-merge na janela do
  deploy de 10/12 à noite, 3 pós) receberam `fidelidade_rag = 0` e não
  são classificáveis quanto a cartões; não contam como `cg = 0` provado.
- **`evidencia` não é observável em raiz com 0 cartões** (lista vazia):
  o corte principal só enxerga pós-correção em traces com cartões — que
  é exatamente a amostra de interesse, mas hoje ela é vazia.
- **Environment do score `cartoes_gerados`** é `default` nas raízes de
  produção (ver "Divergência" acima); reproduzir com filtro estrito de
  environment no score apaga a junção.
- Consulta em 11/12 15:22 BRT: a noite de uso real de 11/12 (e dias
  seguintes) não está nos dados; qualquer conclusão de aceite antes
  disso seria sobre amostra inventada.
- Tokens de um batch sobre a raiz enriquecida são estimados a partir das
  execuções atuais do juiz (sem evidência); o delta de input dos trechos
  não foi medido porque nenhuma raiz enriquecida existe ainda na janela.
