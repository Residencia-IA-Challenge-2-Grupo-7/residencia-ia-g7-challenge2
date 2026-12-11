# Diagnóstico das causas da fidelidade < 0,90 pós-correção (issue #188, 11/12 — somente leitura)

## Pergunta

Depois da re-medição formal v2 ([PR #252](2026-12-11-188-remedicao-v2.md):
controladas n=10, média **0,5470**, 0% ≥ 0,90, teto 0,72, com `evidencia`
em 27/27 cartões), o que explica a nota baixa: cartões mal-fundados (i),
rubrica/prompt holístico do juiz sem âncoras (ii) ou input renderizado
incompleto/truncado (iii)? E o que explica o `privacidade_rnf02 = 0,0` de
`c45ceecf`?

Resposta curta: **o input chega completo e íntegro ao juiz (iii como
truncamento/mapping está refutada), mas ele é semanticamente vazio de
pedido; os cartões não contradizem a base em nenhum campo estruturado
(i refutada como explicação principal); e a rubrica sem âncoras, cobrando
aderência a um pedido invisível e coerência factual de campos cujos
valores-fonte não estão nos trechos, é compatível com o teto de 0,72
mesmo em cartões totalmente fundados (ii confirmada como compatível —
a prova causal exige a intervenção de rubrica, que não foi feita).**
Nenhuma correção foi aplicada: isto é diagnóstico docs-only, só GETs.

| Hipótese | Veredito |
|---|---|
| (iii) Mapping/renderização/truncamento do input do juiz | **Refutada** (10/10 completos em JSON compacto) |
| (iii′) Input completo, mas vazio de pedido (`{membros, busca}`) | **Confirmada como fato** (32 chars na forma compacta, 10/10, por desenho RNF-02) |
| (i) Cartões mal-fundados explicam 0,35–0,72 | **Refutada como causa principal** (0/27 contradiz a base; ver §2) |
| (ii) Rubrica holística sem âncoras + campos derivados sem rastro | **Compatível/explicativa** (teto em cartões fundados; §3) |
| Anomalia `privacidade_rnf02=0` em `c45ceecf` | **Inconclusiva** via metadados (§4) |

## Método

- **Fontes (GET apenas):** observations v2 com `io`
  (`/api/public/v2/observations`), scores v3 (`/api/public/v3/scores`),
  definition dos avaliadores (`/api/public/v2/evaluators`) e regras
  (`/api/public/v2/evaluation-rules`). Nenhuma escrita, nenhum batch.
  As chaves do `.env` do clone principal foram lidas só em memória;
  o relatório traz apenas agregados, contagens, tamanhos, nomes de
  modelo/campos e prefixos de 8 caracteres de IDs. Nenhum conteúdo
  integral de input/output/prompt foi copiado.
- **Janela:** raízes `grafo_sala_multiagente` em `producao` com
  `startTime` em `[2026-12-11T18:38:00Z, 2026-12-11T18:49:00Z)` — as
  mesmas 10 controladas da v2 (27 cartões).
- **Ligação juiz → trace (tripla conferência):** (a) ordem cronológica
  (generation do juiz imediatamente após o fim da raiz, em sequência);
  (b) score da generation = score v3 da raiz (10/10 fidelidade,
  10/10 privacidade); (c) contagem de `evidencia` no prompt renderizado
  = nº de cartões da raiz pareada (10/10). A contenção foi testada
  contra 7 serializações candidatas (JSON com/sem espaços, ASCII,
  `repr` Python etc.).
- **Auditoria dos cartões:** cada cartão confrontado com (a) os trechos
  da sua própria `evidencia` e (b) o registro por `lugar_id` na base
  local do checkout `bc0937a` (274 curados 2FA + 79 oficiais DF = 353
  registros indexados, 0 duplicados por id). Campos estruturados
  verificados por igualdade normalizada; janela de horário proposta
  testada contra `horario_funcionamento`/`horarios[]` da base
  (dentro / fora / genérico / desconhecido); faixa de gasto testada
  contra `custo_medio_rs` e contra a derivação em código
  (consumo + transporte de ida/volta por membro —
  `src/orquestracao/grafo.py:431,449`). Classes por cartão:
  *totalmente fundado* (todos os campos verificáveis fundados),
  *um detalhe não-fundado*, *múltiplos detalhes*, *contradiz a base*,
  *sem como verificar* por campo.
- **Privacidade:** contagens de conceitos (léxicos fechados) nas
  explicações e nos cartões, sem leitura de frases; busca do padrão de
  nomes fictícios da amostra (`TesteControlado`) só como contagem.

## 1. Input renderizado — completo, mas vazio de pedido

### O que o juiz efetivamente recebeu

| Item (10 traces) | Resultado |
|---|---|
| Serialização que casa verbatim no prompt renderizado | **`json_compact`** (10/10 `input` e 10/10 `output`) |
| `{{input}}`/`{{output}}` substituídos (sem sobra) | 10/10 e 10/10 |
| Truncamento (reticências finais / placeholders / corte) | **0/10** |
| Trechos de `evidencia` presentes verbatim | **53/53** |
| `nome` presente | 27/27 cartões |
| `horario` (janela proposta) presente | 27/27 |
| Marcadores de campo por cartão (`evidencia`, `nome`, `horario`, `faixa_gasto_rs`, `titulo`, `vibes`, `regiao_administrativa`, `lugar_id`, `resumo_acesso`, `por_que_combina`) | cada um = nº de cartões do trace (10/10 traces) |
| Tamanho do conteúdo renderizado (fidelidade) | 1.335–4.038 chars; tokens de entrada do juiz 437–1.341/execução (média ≈ 966, como na v2) |
| Tamanho do `output` da raiz | 1.148–4.131 chars (JSON com espaços; o compacto é o mesmo objeto) |

Ou seja: **não há perda, truncagem nem formato ilegível** — o juiz lê o
JSON compacto integral da raiz (`cartoes` + `cartoes_publicos` com
`evidencia`). A hipótese (iii) na forma “o mapping/renderização perde
dados” está **refutada**.

### O achado: o `{{input}}` tem 32 caracteres (forma compacta) e não contém o pedido

```
input da raiz (10/10): len=32  {"membros":3,"busca":"vetorial"}  (forma compacta; a forma com espaços tem 35)
```

Em código, a raiz registra como input apenas a contagem de membros e o
modo de busca (`grafo.py:551`) — minimização deliberada RNF-02, com os
detalhes do grupo (origens, janelas, tetos, vibes, restrições) no
`Cofre` privado, fora do span. O juiz, cujo prompt pede avaliar
“respeitar o pedido do grupo”, recebe portanto um pedido **invisível**:
não há como creditar nem como penalizar com justiça a aderência a
teto/janela/vibe/origem a partir do que ele vê. Nas explicações dos
juízes (contagens de conceitos, 10 gens), os temas horário (21 menções),
preço/teto (31) e pedido/grupo (24) aparecem em 9–10 das 10 explicações,
e conceitos de input vazio/ausente em 9/10 — o juiz está, de fato,
tentando julgar dimensões que o input não contém.

**Veredito (iii): mapping/renderização/truncamento refutados; esvaziamento
semântico do input confirmado (10/10, 32 chars na forma compacta, por desenho).** É um fato
do payload, não um bug de entrega — corrigir exige decisão de produto
sobre o que pode entrar no span (ver plano, §5).

## 2. Auditoria dos 27 cartões — majoritariamente fundados, zero contradições

### Campos estruturados vs base (por campo, 27 cartões)

| Campo | Fundado na base | Contradiz | Não verificável no registro |
|---|---|---|---|
| `nome` (+`lugar_id` localizado) | 27/27 | 0 | 0 |
| `tipo` | 27/27 | 0 | 0 |
| `regiao_administrativa` | 27/27 | 0 | 0 |
| `vibes` (conjunto exato) | 27/27 | 0 | 0 |
| `horario` (janela proposta dentro do horário do lugar) | 18/27 | **0** | 9 (7 registro genérico “Almoço e Jantar”/turno, 2 “Consultar no local”) |
| `faixa_gasto_rs` (consumo + transporte) | 17 rastreáveis* | 0 | 10 intervalos sem rastro direto† |

\* rastreável = igual ao `custo_medio_rs` (2, os dois `Açaí Bistro`,
16,00) ou exatamente `custo + 11,00` (15: os 10 lugares oficiais
gratuitos `0 → 11,00` e 5 curados; 11,00 = ida/volta de transporte
público em `grafo.py:431`). Os 10 restantes são intervalos entre
transportes distintos por membro (mín./máx. entre origens/modais),
cuja fórmula é essa, mas cujos extremos não constam literalmente nem
na base nem nos trechos — ver abaixo.
† Universal (×3), Cerrato (×3), Saguari (×3), Farol (×1): faixas como
57,74–89,60 sobre custo-base 50,00. Não contradizem o registro (não
afirmam um preço de cardápio), mas também não são *citáveis* dele.

### Suporte dentro da própria `evidencia`

| Sinal nos trechos (53) | Cartões |
|---|---|
| Menciona o nome do lugar (primeiros 20 chars normalizados) | 16/27 |
| Contém “gratuito/grátis” | 10/27 (exatamente os 10 oficiais) |
| Contém horário (`\d+h` ou `HH:MM`) | **0/27** |
| Contém preço (`R$` ou “reais”) | **0/27** |
| Limite de 240 chars/trecho atingido | trecho mais longo em 26/27 cartões (a base truncada pela coleta, não pelo juiz) |

O ponto estrutural: **os trechos não contêm horários nem preços em
nenhum cartão**. Horário e faixa são campos determinísticos derivados
(janela comum ∩ funcionamento; consumo + transporte) acrescentados ao
cartão — corretos contra a base (§ anterior), mas *inverificáveis a
partir dos trechos*. Quem lê só trechos + prompt holístico vê duas
alegações numéricas por cartão sem fonte aparente.

### Deslocamento e textos gerados

- Campos `tempo_*` do cartão completo **não** são exportados para
  `cartoes_publicos` (27/27 ausentes) — deslocamento é **sem como
  verificar** a partir do que o juiz e o público veem; internamente os
  tempos existem por membro (`por_participante`, não exportado).
- `titulo`/`resumo_acesso`/`por_que_combina`: 0 dígitos, 0 “min/km/R$”
  em 10/10 traces (regra `texto_conforme_regras` em código) — **não há
  alegação numérica de texto para auditar**; restrições aparecem só
  como atenção genérica, sem atribuição individual detectável por
  contagem (0 menções aos padrões fictícios de nome).

### Classe por cartão (todos os campos verificáveis)

| Classe | Cartões | O que é |
|---|---|---|
| Totalmente fundado | **15/27** | nome/tipo/região/vibes exatos, janela dentro do funcionamento, faixa rastreável |
| Um detalhe não-fundado | 5/27 | 1 campo: janela sobre registro genérico/desconhecido (2× Crioula Café) ou faixa intervalar (3× Saguari) |
| Múltiplos detalhes | 7/27 | janela genérica + faixa intervalar (Universal ×3, Cerrato ×3, Farol ×1) |
| Contradiz a base | **0/27** | — |
| Sem como verificar (campo) | horário 9/27; deslocamento 27/27 (ausente) | limitação da base/payload, não invenção |

### O teste que derruba (i) como explicação principal

| Trace | Fidelidade | Cartões por classe |
|---|---|---|
| `58e60d20` | **0,35** (a menor) | 4/4 totalmente fundados (oficiais gratuitos, janela dentro de 24h/6–18h) |
| `c45ceecf` | 0,70 | 2/2 totalmente fundados |
| `efb60fe6` | 0,60 | 2/2 totalmente fundados |
| `766c0111` | 0,55 | 3/3 totalmente fundados |
| `f0075fa5` | 0,55 | 4/4 totalmente fundados |
| `cddfcea3` | **0,72** (a maior) | 0 totalmente fundados (2 múltiplos + 1 um detalhe) |
| `6473d624`, `b3f727dd` | 0,55 | 0 fundados |
| `4b518827`, `2d8e4984` | 0,45 | 1 um detalhe cada (Crioula, horário desconhecido no registro) |

A trace com a **menor** nota é toda de cartões fundados; a com a
**maior** não tem nenhum totalmente fundado; a média ponderada por
cartão é 0,523 (fundados) vs 0,576 (demais) — sem relação monotônica
(n=10, descritivo). **Veredito (i): refutada como causa principal do
teto 0,72.** Restam dois detalhes reais e corrigíveis de *rastreabilidade*
(faixa intervalar sem extremos citáveis; janela sobre registro genérico
da base) — são de exposição/derivação, não erros factuais contra a base.

## 3. Rubrica — sem âncoras, dois alvos impossíveis no payload atual

Confirmação estrutural (GET `/v2/evaluators`, id prefixo `5c86f9a5`,
v1, ativa, criada 09/12 03:04:55Z): 1 mensagem `user`, **296 chars,
5 linhas**, modelo `deepseek/deepseek-v4.1-flash-1017` (openrouter),
`{{input}}` e `{{output}}` 1× cada, **0 números decimais, 0 ocorrências
de “faixa”/âncora/`>=`**; `outputDefinition` = texto-padrão da
plataforma (236 chars). O prompt (paráfrase) pede nota única 0–1 pela
comparação input×output: aderência ao pedido do grupo **e** coerência
factual (horário, tipo, região) sem contradições/alucinações evidentes.

À luz de §1–§2, três incompatibilidades com a meta ≥ 0,90:

1. **Aderência injulgável:** o `{{input}}` não contém pedido (§1). Um
   juiz diligente não pode dar ≥ 0,90 em “respeitou o pedido” sem vê-lo;
   um juiz liberal ignora o critério. Nos dois casos a nota mede
   disposição do modelo, não o cartão.
2. **Factualidade com fonte errada:** os trechos têm 0 horários e 0
   preços (§2); horário/faixa corretos são derivados determinísticos
   sem instrução de tratamento. Sem dizer “campos estruturados valem
   pela base, trechos valem para descrição”, o juiz tende a cobrar
   fonte de trecho para tudo e estacionar em ~0,5.
3. **Sem escala:** com 0 âncoras, “0,5 vs 0,9” é gosto do modelo por
   execução — coerente com a dispersão observada (0,35–0,72) sobre
   cartões de qualidade auditada homogênea (15 fundados, 0 contradições).

**Veredito (ii): compatível e explicativa do teto — a hipótese
principal restante.** Não é prova causal (não houve intervenção);
confirmar exige aplicar a rubrica ancorada (§6) sob autorização e
re-medir (§5).

## 4. Anomalia `privacidade_rnf02 = 0,0` em `c45ceecf` — inconclusiva

Fatos (GET agregados, sem conteúdo reproduzido): generation de
privacidade ligada a `c45ceecf` por score+ordem (score 0, explicação
358 chars); padrão de nomes fictícios (`TesteControlado`) = **0** no
output da raiz, no input e no prompt renderizado, nos 10 traces.
Contagens de conceitos na explicação de `c45ceecf` vs faixa dos outros
9: teto 1 (1–2), campo de faixa 1 (0–2), origem 1 (1 em todos),
atribuição individual 2 (2–3), membro 0 (1–3); nos cartões, `c45ceecf`
tem os menores/iguais valores de todos os conceitos (teto 0, origem 0).
Controle quase-gêmeo: `efb60fe6` (mesmos 2 parques oficiais, mesmo
perfil rotativo) recebeu privacidade **1,0** com explicação do mesmo
tamanho (231 chars).

**Veredito: inconclusiva via metadados.** Não há assinatura distinta
de disparo (nome em campo indevido: excluído por contagem; origem/teto
exposto: sinais iguais aos dos 1,0). O padrão é **compatível com
falso positivo/variância do juiz** sobre conteúdo da mesma classe que
passa em `efb60fe6` — mas compatível não é provado. Falta, para
fechar: (a) leitura autorizada da `scoreExplanation` integral (358
chars; os metadados indicam ausência de dado pessoal nela), ou
(b) re-execução comparativa autorizada (batch = mutação/custo, fora
desta tarefa). Até lá: **não declarar regressão de privacidade nem
absolver o zero.**

## 5. Plano de correção recomendado (ordenado; nada aplicado aqui)

Em ordem de custo/decisão — cada passo de mutação exige autorização
expressa da usuária, por passo:

1. **Rubrica ancorada no Langfuse (mutação externa ao repo;
   autorização necessária).** Publicar nova versão de `fidelidade_rag`
   com o rascunho do §6 (ou ajuste dele): critérios observáveis por
   campo, tratamento explícito de campos derivados e de input vazio.
   É o teste direto de (ii), o mais barato (1 execução ≈ US$ 0,0006;
   ver custo abaixo) e reversível por versão.
2. **Payload do span raiz (mudança de código, PR futuro;
   autorização + revisão de privacidade).** Exportar em
   `cartoes_publicos` os campos já públicos e determinísticos que
   explicam horário/faixa — `consumo_rs` (custo-base público),
   `horario_situacao` (aberto/provável/incerto) e tempos agregados
   (médio/máx) — hoje presentes no cartão completo e omitidos do span
   (`grafo.py:561-573`). Opcional e mais sensível: enriquecer o
   `input` da raiz com agregados do grupo (teto mínimo aplicado,
   janela comum, vibes do grupo) sem nomes/origens individuais —
   exige desenho RNF-02 próprio; não fazer por atalho.
3. **Prompt dos agentes de cartões: sem mudança justificada agora.**
   A auditoria achou 0 contradições e textos sem números/atribuição;
   o defeito não está na geração dos cartões. Reavaliar só se (1)+(2)
   subirem a média e restar resíduo atribuível a texto.
4. **Base (curadoria separada):** trocar horários genéricos
   (“Almoço e Jantar”, “Consultar no local” — 9/27 cartões) por faixas
   por dia quando confirmáveis; sem isso, esses cartões seguirão
   “não verificáveis” mesmo corretos.
5. **Privacidade:** autorizar (a) ou (b) do §4 antes de qualquer
   afirmação de “sem regressão”.

Separação para a decisão: **(1) é configuração no Langfuse**
(autorização da usuária, sem PR); **(2)–(4) são código/dados do repo**
(PR próprio, com testes). Este diagnóstico não executa nenhum dos dois.

### Protocolo de re-medição pós-correção (pré-registrado)

- **Amostra:** nova controlada anônima de ~10 salas pelo fluxo normal
  (mesma rotação de perfis do PR #251, nomes fictícios, sem contas),
  parada em ≥10 salas com cartões ou 15 tentativas, teto de custo
  rígido; só GETs na medição (sem batch forçado — scores online).
- **Critério de aceite (o da issue):** média ≥ 0,90 sobre n ≥ 10
  traces com `cartoes_gerados ≥ 1` e `evidencia`, sem zero de
  privacidade não explicado; reportar também mediana/mín/máx e o
  conjunto orgânico separado quando existir (como na v2).
- **Custo estimado** (perfil #190/#252): app Δ **US$ 0,021891**/10
  salas (#251) + juiz online na janela (fidelidade US$ 0,005904/10 na
  v2; privacidade ≈ US$ 0,003/10; clareza ≈ US$ 0,002/10) ⇒
  **≈ US$ 0,033 no total (faixa US$ 0,03–0,05)**. Se em vez disso se
  optar por batch sobre os 10 traces: ~966 tokens de entrada e
  ~2.188 de saída por execução a USD 4,5e-08/2,5e-07 ⇒
  ≈ US$ 0,0006/execução, **≈ US$ 0,006** — mas batch exige
  autorização própria e não substitui o online.

## 6. Rascunho de rubrica ancorada — TEXTO NÃO APLICADO

> **NÃO APLICADO.** Aplicar (criar versão no Langfuse) exige
> autorização expressa da usuária. Rascunho para deliberação:
>
> Avalie cada cartão independentemente e depois agregue. Campos
> estruturados (`nome`, `tipo`, `regiao_administrativa`, `vibes`,
> `horario`, `faixa_gasto_rs`) são determinísticos: confira-os entre
> si e com os trechos de `evidencia`; **não** exija que horário ou
> faixa apareçam literalmente nos trechos — eles são derivados
> (janela comum; consumo + transporte), não citações. Descreva como
> não-fundado apenas o que contradiz outro campo visível ou afirma
> fato novo ausente de todos os campos e trechos. Se o `input` não
> trouxer o pedido (ex.: só contagem de membros/modo de busca), não
> penalize aderência subjetiva: julgue apenas coerência factual
> visível. Paráfrase fiel não é alucinação.
>
> - **0,90–1,00:** nenhum campo contradiz outro; toda alegação com
>   fonte visível (campo estruturado ou trecho); textos sem números
>   novos nem atribuição individual.
> - **0,75–0,89:** no máximo um detalhe sem fonte visível por trace,
>   sem contradição (ex.: janela sobre registro genérico).
> - **0,55–0,74:** detalhes sem fonte em dois ou mais cartões, ou um
>   campo estruturado inconsistente com os trechos.
> - **0,35–0,54:** contradição factual em um cartão (nome/tipo/região
>   divergentes entre campos) ou alegação numérica inventada em texto.
> - **0,00–0,34:** contradições em vários cartões, lugar inexistente
>   nos campos, ou atribuição individual de restrição/orçamento/origem.

## Limitações

- Amostra única, favorável por desenho (n=10, 27 cartões, 12 lugares
  distintos repetidos) — os vereditos valem para este conjunto; a
  orgânica pós-correção segue sem dados.
- (ii) é compatibilidade forte, não causalidade provada: sem a
  intervenção (§5.1) não se distingue “rubrica” de “disposição do
  modelo” em definitivo.
- A auditoria de horário usa parser simples sobre texto livre da base
  (classes genérico/desconhecido absorvem a imprecisão); a faixa
  intervalar foi conferida pela fórmula em código + padrão numérico,
  sem recomputar por membro (origens são privadas por desenho).
- Contagens de conceitos nas explicações são proxy lexical, não
  leitura das frases (por desenho desta tarefa).
- Nenhum batch foi executado e nenhuma escrita foi feita na API;
  custos citados são das execuções já existentes (#190/#251/#252).
