# Drift #171 — expurgo de expirados executado via pipeline ADR 0022 (2026-12-11)

> Histórico: a primeira versão deste arquivo (commit `94a8267`, PR #242)
> registrou só o diagnóstico — o gate do pipeline reprovava o expurgo porque o
> caso `golden_13` tinha gabarito num lugar expirado, e o detector do pipeline
> não enxergava 1 dos 20 expirados. O avaliador decidiu a **opção A** na issue
> #171 (aprovar o diagnóstico e executar a sequência abaixo). Este relatório é
> a versão pós-expurgo, com antes/depois e evidências por passo.

## Veredito

**Expurgo promovido pelo pipeline, aceite provado.** Base final: **274
registros, 0 expirados (0,0%)**, paridade **274×274**, vetores válidos
274/274. `eval/checar_drift.py` offline pós-expurgo: **exit 0, 0 alertas**
(limiar de expirados: 5%). Suíte completa: **1586 passed**. Nenhuma chamada
online/paga (pipeline rodado com `GEMINI_API_KEY`/`OPENROUTER_API_KEY`
explicitamente removidas do ambiente); o expurgo em si é 100% saída do script
em staging — a única edição manual de dados é a reescrita curatorial do
passo 3 (campos `horario_funcionamento` dos 5 permanentes, antes do pipeline).

## Antes (diagnóstico, já aprovado no PR #242)

Checagem offline em 2026-12-11 sobre a base de 289: **20/289 = 6,92%**
expirados (limiar 5%), 100% via texto de `horario_funcionamento`, 0
estruturados, paridade 289×289. Os 20 e o bloqueio do gate (Recall@3
0,2222 < 0,2278 no staging) estão detalhados no histórico do PR #242; a
disposição final de cada um: 5 reescritos (permanentes, passo 3) e 15 removidos
(passo 4). `<5%` era a meta; o resultado re-medido é 0%.

## Passo 1 — paridade de detectores (código + teste)

`scripts/atualizar_e_validar_indice.py:_detectar_expiracao_horario` passou a
espelhar `eval/checar_drift.py:_validade_do_lugar`: última data válida =
`valido_ate` combinada com `max(datas)` (menor dos dois); expirado se
`< hoje`. Antes o pipeline só olhava `func.datas` e perdia expirados
só-via-`valido_ate` — o divergente único era **Casa Warner**
(`tiktok_7648305273098046727`, `"Somente até o final de julho"` →
`datas=set()`, `valido_ate=2026-07-31`).

Testes novos em `tests/test_retreino_rag.py`:
`test_paridade_detectores_expiracao_casos_escritos` (caso `valido_ate`,
caso por data, futuro, permanente, sem horário + remoção via
`filtrar_expirados_e_validar_esquema`) e
`test_paridade_detectores_expiracao_na_base_real` (concordância nos registros
da base real versionada — 289 antes do expurgo, 274 depois; o teste lê o
arquivo vigente). Pós-correção, o detector do pipeline flagra os mesmos 20
da base pré-expurgo (com Casa Warner).

## Passo 2 — `golden_13` removido + baselines recalculadas

Caso removido de `data/golden_dataset_semana3.json`: **`golden_13`**
(gabarito `Vale Encantado`, `tiktok_7698914646354447634`, expirado em
2026-11-06). Contadores: total de casos **20 → 19**; casos avaliáveis DF
(recall/MRR) **18 → 17** (os 2 `fora_de_escopo_df` nunca entraram nesses
denominadores — o contador de `checar_drift`/pipeline conta só casos com
`recall_at_k` não nulo).

Baselines derivadas dos artefatos reais de
`eval/resultados/revalidacao-base-expandida-2026-12-08.json`
(config. 3 léxico e config. 6 vetorial), excluindo o `golden_13` — que era
hit nos dois modos (léxico: posição 2, MRR 0,5, score 0,98; vetorial:
posição 1, MRR 1,0, cosseno 0,7955). Conferido rodando o retriever léxico
real sobre a base pré-expurgo: 4/17 e MRR 0,1961 exatos.

| Série | Antes (20 casos / 18 DF) | Depois (19 / 17) |
|---|---|---|
| Léxico Recall@3 | 5/18 = 0,2778 | **4/17 = 0,2353** |
| Léxico MRR | 0,213 | **0,1961** |
| Léxico score médio DF | 0,9182 | **0,9144** (mín 0,62 inalterado) |
| Vetorial Recall@3 | 16/18 = 0,8889 | **15/17 = 0,8824** |
| Vetorial MRR | 0,8333 | **0,8235** |
| Vetorial cosseno médio/p50/mín | 0,7641 / 0,7796 / 0,6395 | **0,7622 / 0,7773 / 0,6395** |
| Fidelidade RNF-03 / alucinação | 0,9907 / 0,0 | **0,9902 / 0,0** |
| Latência p50/p90 (s) | 4,07 / 5,4 | **4,09 / 5,4** |

`eval/baseline_drift.json` também teve o snapshot `knowledge` recalculado
para o estado final (274/274, 0 expirados, idade mediana 137,5 dias em
2026-12-11). **A série histórica muda a partir deste PR**: comparações com
baselines anteriores à #171 (ex.: Recall vetorial 0,8889 sobre 18 casos DF)
não são como-mesmo denominador. Espelho `docs/dados/golden-dataset-semana3.md`
e testes que travavam contagens (`test_golden_dataset` 20→19 e
`precisao_financeira` 5→4 na parte 2; `test_langfuse_observabilidade`
20→19) atualizados só no efeito da remoção.

## Passo 3 — reescrita dos 5 permanentes (fonte, antes do pipeline)

Somente `horario_funcionamento` de `data/banco_aprovado_2fa.json`; nenhum
outro campo tocado, nenhum horário/data novo inventado. Nenhum dos 5 tinha
validade estrutural (`expira_em` etc.) — todos os trechos datados eram
separáveis, então nenhum item parou:

| Registro | Trecho datado removido | `horario_funcionamento` resultante |
|---|---|---|
| Sandô `tiktok_7686646042426658068` | `19/09 ` | `das 18h até 22h30` |
| Fratello Uno `tiktok_7688160904709475604` | `Disponível de 21/09 a 31/10` (campo inteiro era a janela) | *(vazio)* |
| Dunkin' Donuts `tiktok_7617855708545043719` | ` dia 18 de Março` | `Quarta-feira` |
| Johnny Joy `tiktok_7626407620428991752` | `Dia 10 de abril` (campo inteiro era a data) | *(vazio)* |
| Meatz Asa Norte `tiktok_7627268064593153298` | `(11/04)` | `Válido o dia todo. DJ Gustavo das 18h30 às 22h30. Degustação de sorvete das 18h30 às 23h30.` |

Limitação honesta: os textos descritivos (`resumo_sensorial`, legenda,
transcrição) seguem mencionando as promoções/eventos datados — preservados
por instrução ("só o trecho que causa a expiração"). E os horários residuais
(Sandô 18h–22h30, Dunkin' às quartas, Meatz com faixas) são leitura do
parser sobre o texto sem data, não horários novos afirmados pela curadoria.

## Passo 4 — expurgo via pipeline (dry-run + promoção)

```bash
env -u GEMINI_API_KEY -u OPENROUTER_API_KEY ROLES_REPOSITORIO=memoria OFFLINE=1 \
  LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. <venv>/python \
  scripts/atualizar_e_validar_indice.py --dry-run --remover-expirados-texto \
  --relatorio /tmp/opencode/retreino171-dry2.json          # exit 0, aprovado
env -u GEMINI_API_KEY -u OPENROUTER_API_KEY ROLES_REPOSITORIO=memoria OFFLINE=1 \
  LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. <venv>/python \
  scripts/atualizar_e_validar_indice.py --remover-expirados-texto \
  --relatorio /tmp/opencode/retreino171-promocao.json      # exit 0, promovido=true
```

Gates (dry-run e promoção idênticos): esquema/expiração **aprovado**
(289 → 274, 15 removidos, 0 erros), base oficial **aprovado** (79, útil 100%),
reindexação **aprovada**, invariantes **aprovado** (274×274, mínimo 245,
3072 dims, 0 inválidos/órfãos/sem-vetor), regressão golden offline
**aprovado** (Recall@3 **0,2353 = baseline**, limiar 0,1853; MRR 0,1961;
recusa fora do DF 1,0). `arquivos_promovidos` do script: os dois JSONs
versionados (`banco_aprovado_2fa.json`, `banco_vetorial_embeddings.json` —
commitados), os CSVs espelho (gitignored, não commitados) e
`lugares_oficiais_df.json` (repromovido idêntico, sem diff). Sem chaves, o
sincronizador **preservou os vetores existentes** (avisos "preservando vetor
existente") — nenhum embedding foi regenerado nem pago; os horários
reescritos dos 5 propagaram para o documento indexado sobre o vetor preservado.

Removidos pelo pipeline (15, todos `horario_funcionamento`, nenhum estruturado):

| id | Nome | Válido até |
|---|---|---|
| `tiktok_7688822780552400149` | Festival Cidades Criativas | 2026-09-26 |
| `tiktok_7699596390544051464` | Alimenta 2026 | 2026-11-07 |
| `tiktok_7632668779683532040` | Evento Agropecuário Ceilândia | 2026-04-26 |
| `tiktok_7705140148362677511` | Seu Alimento 2026 (Sebrae) | 2026-11-07 |
| `tiktok_7626405970796694802` | Mega Drift 2026 | 2026-05-10 |
| `tiktok_7637379063002205448` | Anime Summit | 2026-05-10 |
| `tiktok_7637664547679030536` | Anime Summit 2026 | 2026-05-10 |
| `tiktok_7648305273098046727` | Casa Warner | 2026-07-31 |
| `tiktok_7688858178133527816` | Wellness Life Expo | 2026-09-26 |
| `tiktok_7675508042489810183` | 6ª Bienal Internacional do Livro de Brasília | 2026-08-26 |
| `tiktok_7674374848675712274` | Cine Open Air Iguatemi Brasília | 2026-08-23 |
| `tiktok_7686212704805162248` | ExpoFlores 2026 | 2026-09-27 |
| `tiktok_7686214505340194056` | ExpoFlores 2026 | 2026-09-27 |
| `tiktok_7686213852823915783` | Brasília Capital Fitness 2026 | 2026-09-27 |
| `tiktok_7698914646354447634` | Vale Encantado | 2026-11-06 |

## Passo 5 — pós-expurgo e varredura de contagens

```bash
ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. \
  <venv>/python eval/checar_drift.py --data-referencia 2026-12-11 \
  --saida-json /tmp/opencode/drift171-final.json --saida-md /tmp/opencode/drift171-final.md
# exit 0 — OK (SEM DRIFT), 0 alertas
```

| Indicador | Final |
|---|---|
| Base 2FA / vetores | **274 / 274 válidos**, paridade OK, norma 1,0–1,0 |
| Expirados | **0 (0,0%)** — os 5 reescritos e nenhum outro flagrado pelos dois detectores |
| Geo / cobertura | 0 erros RA/coords; 18 RAs 2FA, 26 oficial, 27 unificadas |
| Retrieval offline | Recall@3 **0,2353 (4/17)**, delta **+0,0000** vs nova baseline; MRR 0,1961; recusa 1,0 |
| Base oficial DF | 79, 0 expirados, gate APROVADO |

O esperado do `/health` (`src/main.py:BASE_LUGARES_ESPERADO`) e todos os
locks de contagem 289→274 / 368→353 em testes e docs vivos (README, AGENTS,
portal, `docs/produto/requisitos.md`, roteiro de demo, mapa da arquitetura e
SVG gerado) foram atualizados para o novo tamanho; menções históricas datadas
(experimentos de 08/12, entregas, ADRs, revalidação #163 no mapa) preservadas.
Validação: `tests/test_checar_drift.py` + `test_retreino_rag.py` +
`test_documentacao_integridade.py` + `test_golden_dataset.py` e suíte
completa — **1586 passed** (`-p no:cacheprovider`, envs offline do lote);
`node docs/arquitetura/checar.mjs` 0 erros/0 avisos.

## Workflow `retreino-rag.yaml` — recomendação (não tocado neste PR)

Com os detectores em paridade e o gate verde, **recomendo ligar
`--remover-expirados-texto` no cron num PR separado**, mantendo o fluxo atual
(PR automático para revisão humana). Ressalva a deliberar nesse PR: o
workflow tem `GEMINI_API_KEY`, e o sincronizador tenta regenerar embeddings de
documentos divergentes (custo) — ou se aceita esse custo, ou a flag entra
acompanhada da decisão explícita sobre regeneração.

## Limitações

- Baseline vetorial recalculada a partir dos artefatos de 08/12 (sem rodar
  modo online — zero chamada paga por desenho); se o golden vetorial for
  re-medido, os agregados podem divergir dos derivados aqui.
- Vetores preservados (não regenerados) para os 274 — inclusive nos 5
  registros reescritos, cujo texto mudou após a vetorização original.
- Duplicidades de nome pré-existentes (ex.: dois Sandô) não foram tocadas;
  o expurgo remove ids expirados, não nomes.
- Data de referência 2026-12-11: novos textos datados que entrarem na base
  voltam a gerar drift até o próximo expurgo — daí a recomendação do cron acima.
