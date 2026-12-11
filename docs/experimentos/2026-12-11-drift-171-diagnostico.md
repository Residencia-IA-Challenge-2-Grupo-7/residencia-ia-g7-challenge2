# Drift de conhecimento (#171) — diagnóstico e tentativa de expurgo via pipeline ADR 0022 (2026-12-11)

## Veredito

**Caminho seguido: só diagnóstico, sem expurgo promovido.** O pipeline
(`scripts/atualizar_e_validar_indice.py --dry-run --remover-expirados-texto`)
rodou 100% offline em staging, removeu 19 registros no staging e passou em
esquema, gate da base oficial, reindexação e invariantes — mas **reprovou no
gate de regressão do Golden Dataset** (`Recall@3` 0,2222 < limiar 0,2278) e,
portanto, abortou com rollback (`promovido=false`, `arquivos_promovidos=[]`),
como o ADR 0022 manda. Nenhuma linha da base foi editada manualmente e nenhum
arquivo de `data/` foi alterado (`git status` limpo em `data/`).

Forçar a promoção — removendo o caso `golden_13` do golden, afrouxando a
tolerância ou editando a base à mão — são decisões do avaliador/master,
registradas na seção "O que falta deliberar". Há ainda uma segunda divergência
encontrada: o detector do pipeline não enxerga 1 dos 20 expirados que o
`checar_drift` enxerga (`Casa Warner`, expirado só via `valido_ate`, sem datas).

Refs #171. **Não fecha a issue**: o aceite (drift <5% re-medido sobre a base
promovida + paridade OK) ainda não está provado porque nada foi promovido.

## Antes (checagem offline)

Comando (exato, na branch `fix/171-drift-expirados`, a partir de
`origin/main@64ca60e`):

```bash
ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. \
  /home/duda/Documentos/residencia/grupo7/residencia-ia-g7-challenge2/.venv-test/bin/python \
  eval/checar_drift.py --data-referencia 2026-12-11 \
  --saida-json /tmp/opencode/drift171-antes.json \
  --saida-md /tmp/opencode/drift171-antes.md
# exit 2 (alerta de drift), 1 alerta
```

Sem `--online` e sem `--metrics-url` (camada knowledge + retrieval offline
léxico). Resultado:

| Indicador | Valor |
|---|---|
| Base 2FA | 289 lugares |
| Vetores válidos / total | 289 / 289 (3.072 dims, norma 1,0–1,0) |
| Paridade IDs 2FA × vetores | OK (0 faltando, 0 sobrando) |
| Eventos expirados 2FA | **20/289 = 6,92%** (limiar: 5,0% — `eval/baseline_drift.json`, `limiares.knowledge.max_pct_eventos_expirados`) |
| Expirados estruturados (`expira_em`/`data_fim`/`fim`) | 0 |
| Expirados via texto (`horario_funcionamento`) | 20 (100%) |
| Base oficial DF | 79 lugares, 0 expirados; gate amostral APROVADO (útil=100%, falso_gratuito=0%, erros_gdf=0) |
| Retrieval offline (antes) | Recall@3 0,2778 (5/18), MRR 0,2130, recusa fora do DF 1,0 |

Lista dos 20 expirados em 2026-12-11 (ordem do relatório JSON do
`checar_drift`; nomes públicos de lugares):

| # | id | Nome | Válido até | Origem | Pipeline remove? |
|---|---|---|---|---|---|
| 1 | `tiktok_7686646042426658068` | Sandô | 2026-09-19 | `horario_funcionamento` | sim |
| 2 | `tiktok_7688822780552400149` | Festival Cidades Criativas | 2026-09-26 | `horario_funcionamento` | sim |
| 3 | `tiktok_7699596390544051464` | Alimenta 2026 | 2026-11-07 | `horario_funcionamento` | sim |
| 4 | `tiktok_7632668779683532040` | Evento Agropecuário Ceilândia | 2026-04-26 | `horario_funcionamento` | sim |
| 5 | `tiktok_7688160904709475604` | Fratello Uno | 2026-10-31 | `horario_funcionamento` | sim |
| 6 | `tiktok_7705140148362677511` | Seu Alimento 2026 (Sebrae) | 2026-11-07 | `horario_funcionamento` | sim |
| 7 | `tiktok_7617855708545043719` | Dunkin' Donuts | 2026-03-18 | `horario_funcionamento` | sim |
| 8 | `tiktok_7626405970796694802` | Mega Drift 2026 | 2026-05-10 | `horario_funcionamento` | sim |
| 9 | `tiktok_7626407620428991752` | Johnny Joy | 2026-04-10 | `horario_funcionamento` | sim |
| 10 | `tiktok_7627268064593153298` | Meatz Asa Norte | 2026-04-11 | `horario_funcionamento` | sim |
| 11 | `tiktok_7637379063002205448` | Anime Summit | 2026-05-10 | `horario_funcionamento` | sim |
| 12 | `tiktok_7637664547679030536` | Anime Summit 2026 | 2026-05-10 | `horario_funcionamento` | sim |
| 13 | `tiktok_7648305273098046727` | Casa Warner | 2026-07-31 | `horario_funcionamento` | **não** (ver divergência 2) |
| 14 | `tiktok_7688858178133527816` | Wellness Life Expo | 2026-09-26 | `horario_funcionamento` | sim |
| 15 | `tiktok_7675508042489810183` | 6ª Bienal Internacional do Livro de Brasília | 2026-08-26 | `horario_funcionamento` | sim |
| 16 | `tiktok_7674374848675712274` | Cine Open Air Iguatemi Brasília | 2026-08-23 | `horario_funcionamento` | sim |
| 17 | `tiktok_7686212704805162248` | ExpoFlores 2026 | 2026-09-27 | `horario_funcionamento` | sim |
| 18 | `tiktok_7686213852823915783` | Brasília Capital Fitness 2026 | 2026-09-27 | `horario_funcionamento` | sim |
| 19 | `tiktok_7686214505340194056` | ExpoFlores 2026 | 2026-09-27 | `horario_funcionamento` | sim |
| 20 | `tiktok_7698914646354447634` | Vale Encantado | 2026-11-06 | `horario_funcionamento` | sim — **e quebra o golden** (ver divergência 1) |

## Pipeline em staging/dry-run (offline)

Inspeção de args primeiro:

```bash
python eval/checar_drift.py --help
python scripts/atualizar_e_validar_indice.py --help
```

A flag `--remover-expirados-texto` existe no script (remove, além de
`expira_em` estruturado, os expirados detectados em `horario_funcionamento`) e
**não** existe no workflow `.github/workflows/retreino-rag.yaml` (linhas 69–76
montam `ARGS` só com `--relatorio`, `--dry-run` e `--online` condicionais).
Este PR **não** altera o workflow (ver recomendação abaixo).

Execução tentada (exata; chaves explicitamente removidas do ambiente para
garantir zero chamada paga — sem `GEMINI_API_KEY`,
`gerar_embedding_gemini` retorna `None` sem rede e o sincronizador preserva o
vetor existente):

```bash
env -u GEMINI_API_KEY -u OPENROUTER_API_KEY \
  ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false PYTHONPATH=. \
  /home/duda/Documentos/residencia/grupo7/residencia-ia-g7-challenge2/.venv-test/bin/python \
  scripts/atualizar_e_validar_indice.py --dry-run --remover-expirados-texto \
  --relatorio /tmp/opencode/retreino171-dry.json
# exit 1 (bloqueado), relatório em /tmp (nada escrito na base real)
```

Gates do relatório de dry-run:

| Gate | Resultado |
|---|---|
| Esquema/expiração | **APROVADO** — entrada 289, removidos 19 (todos via `horario_funcionamento`; `expirados_horario_detectados=19`), ativos 270, 0 erros de esquema/taxonomia |
| Base oficial DF | **APROVADO** — 79, útil=100%, falso_gratuito=0%, erros_gdf=0 (n=30, seed=42) |
| Reindexação (staging) | **APROVADO** (erro `null`) — sincronizador preservou os vetores existentes onde o `documento_indexado` divergia (avisos "Falha ao regenerar embedding … preservando vetor existente", sem nenhuma chamada de rede); removidos saem do índice por construção do sincronizador (só vetoriza quem está aprovado) |
| Invariantes | **APROVADO** — 270 aprovados × 270 vetoriais, mínimo 245, 3.072 dims, 0 sem coordenadas, 0 fora do DF, 0 RA inválida, 0 vetores inválidos, 0 norma fora da faixa, 0 ids sem vetor, 0 órfãos, taxa de vetores únicos 1,0 |
| Regressão no Golden (offline, léxico) | **REPROVADO** — Recall@3 **0,2222 (4/18)** vs baseline 0,2778, limiar 0,2278 (tolerância 0,05; delta −0,0556); MRR 0,1852 vs limiar 0,163 (passa isolado); recusa fora do DF 1,0 |

Promoção: `status=bloqueado`, `promovido=false`, `arquivos_promovidos=[]`,
`rollback_aplicado=true`. Corrida sem `--dry-run` daria o mesmo veredito (o
motivo de reprovação é o gate, não o modo), por isso não foi executada — nada
a promover. Por inspeção do código, se um dia passar, o script promove
atomicamente `data/banco_aprovado_2fa.json` e
`data/banco_vetorial_embeddings.json` versionados (os `.csv` espelhos são
gitignored, `.gitignore` linhas 28–29) e regrava
`data/base_aberta/lugares_oficiais_df.json`; nenhum staging temporário se
comita.

## As duas divergências que bloquearam

### 1. `golden_13` espera um lugar expirado (bloqueio do gate)

O caso `golden_13` de `data/golden_dataset_semana3.json` pergunta por um
parque de Natal em Taguatinga com gabarito `"Vale Encantado"` — exatamente o
registro `tiktok_7698914646354447634` (válido até 2026-11-06) que o expurgo
remove. É o único dos 20 expirados citado como gabarito no golden
(conferido por varredura dos `locais_gabarito`). Sem ele na base de staging, o
retriever léxico deixa de acertar esse caso: 5/18 → 4/18, delta −0,0556,
acima da tolerância de regressão de 0,05 do `baseline_drift.json`. O gate
cumpriu o papel dele: impedir promoção silenciosa de uma base que degrada o
golden. (Os demais casos que falham — `golden_01/02/04/05/06/11/12/14/16` —
já falhavam antes; a diferença 5→4 é só o `golden_13`.)

### 2. O pipeline remove 19, o `checar_drift` conta 20 — `Casa Warner`

`tiktok_7648305273098046727` (Casa Warner) tem
`horario_funcionamento="Somente até o final de julho"`:
`funcionamento_do_lugar` devolve `valido_ate=2026-07-31` e `datas=set()`.
O `checar_drift._validade_do_lugar` usa `valido_ate` e conta o expirado; o
pipeline `_detectar_expiracao_horario` só olha `func.datas` (exige conjunto
não vazio com todas as datas < hoje) e não detecta expiração só-via-
`valido_ate`. Hipoteticamente, promover os 19 deixaria 1/270 = 0,37% pelo
critério do `checar_drift` (< 5%), mas detector e medição de aceite ficariam
divergentes — corrigir exige mudança de código + teste de paridade entre os
dois detectores, fora do escopo "só diagnóstico" deste lote.

## Depois

Sem promoção, a base real está **inalterada**: re-checagem offline pós-tentativa
(comando idêntico ao de "Antes") reproduz **20/289 = 6,92%**, paridade
289×289 OK. O "depois" do staging foi 270 ativos / 270 vetores com gate de
regressão reprovado — não é um artefato promovível.

Validação executada nesta branch (venv do repo principal, `OFFLINE=1` etc.):

```bash
python -m pytest tests/test_checar_drift.py tests/test_retreino_rag.py \
  tests/test_documentacao_integridade.py -q
# 22 passed
python -m pytest tests/test_golden_dataset.py -q
# 79 passed (integridade dos dados/golden localizada)
```

## O que falta deliberar (avaliador/master)

1. **Destino do `golden_13`** — escolher uma:
   (a) remover o caso do golden (e dos 18 casos DF do baseline léxico) e
   recalcular `retrieval_offline_lexica`/`limiares` em
   `eval/baseline_drift.json`, documentando que o gabarito era um evento
   encerrado;
   (b) substituir o gabarito por lugar vigente equivalente, com curadoria 2FA
   do novo alvo (não é edição de pipeline);
   (c) manter o registro `Vale Encantado` como exceção ao expurgo (contradiz a
   meta de drift <5% por remoção, mas 19/270 restantes seria 0,37% se a
   divergência 2 também for tratada);
   (d) afrouxar a tolerância de Recall@3 de 0,05 para ≥0,0556 — **não
   recomendado**: enfraquece o gate para acomodar um único caso sabidamente
   expirado.
2. **Paridade de detectores** — corrigir `_detectar_expiracao_horario` para
   também considerar `func.valido_ate` (caso `Casa Warner`) com teste que
   trave a paridade com `checar_drift._validade_do_lugar`, ou declarar o
   `checar_drift` a única fonte e alinhar o pipeline a ele.
3. **Reexecução após deliberar** — novo `--dry-run --remover-expirados-texto`
   offline; só com todos os gates verdes, corrida sem `--dry-run` (aí sim
   decidindo explicitamente custo de embeddings: sem chave, vetores existentes
   são preservados e nenhuma chamada paga ocorre; com chave, o sincronizador
   tenta regenerar documentos divergentes — dimensionar antes), commit só dos
   JSONs promovidos e re-medição do drift com meta <5%.
4. **Workflow `retreino-rag.yaml`** — **recomendação: não ligar
   `--remover-expirados-texto` no cron ainda.** Ligar antes das decisões 1–2
   faria o job semanal reprovar em toda execução (ou, pior, promover com o
   detector incompleto). Depois que o dry-run passar limpo, ligar a flag num
   PR separado, mantendo o fluxo atual de PR automático para revisão humana.

## Limitações deste diagnóstico

- Data de referência fixada em 2026-12-11 (hoje); expirados são relativos a
  ela — os 20 de `horario_funcionamento` incluem eventos de nov/2026
  recém-encerrados e restaurantes/cards com texto de temporada
  (`Somente até…`, `Estreia dia 6 de novembro`), cuja manutenção ("o lugar
  continua, só o texto está datado") também é juízo curatorial, não do
  pipeline.
- Só a camada léxica offline do golden foi exercida (sem `--online`, sem
  embeddings pagos) — por desenho deste lote. Nada aqui mede recall vetorial.
- Duplicidades de nome na base (ex.: dois `Sandô`, dois `Fratello Uno`, três
  `Dunkin' Donuts` com ids distintos, só alguns expirados) não foram tocadas;
  o expurgo remove ids, não nomes.
