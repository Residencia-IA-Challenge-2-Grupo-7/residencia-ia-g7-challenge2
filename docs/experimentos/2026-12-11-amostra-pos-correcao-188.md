# Amostra controlada pós-correção em produção para a #188 (11/12, v3)

- **Natureza:** salas fictícias geradas em produção sob autorização expressa da usuária (opção
  de correção aprovada em 11/12), com teto rígido — parar em ≥10 salas com cartões **ou** 15
  tentativas, ou Δ de custo no `/metrics` > ~US$ 0,05. Relatório **docs-only** (`Refs #188` —
  não fecha a issue). Nenhum código de produto foi alterado.
- **Produção observada:** versão `a9056dc` (`GET /status` e campo `version` das 10 raízes),
  ambiente `producao`, base runtime 353 (274 curados + 79 oficiais). O merge posterior do
  PR #256 é docs-only e não altera o app.
- **Janela:** baseline `2026-12-11T19:53:59Z` → salas 19:54:00Z–20:00:54Z → `/metrics` final
  20:00:54Z → poll de scores 20:01:11Z–20:11:42Z (11 rodadas) + rechecagem de retomada
  20:12:12Z.

## Veredito

1. **O fluxo anônimo por código bastou** — nenhuma conta foi criada (nem descartável). Criar sala,
   entrar e confirmar participantes e a geração automática ao completar funcionaram só com os
   tokens de sala/participante devolvidos pelo fluxo normal do app. Nenhuma sala precisou do
   `POST /gerar-sugestoes` manual.
2. **10 salas tentadas, 10 com cartões, 0 sem cartões, 0 erros.** A parada foi o teto de sucesso
   (≥10 salas com cartões), antes de 15 tentativas, de qualquer 5xx ou do teto de custo.
   Todas terminaram com motor `multiagente_langgraph` e status `votacao`; 29 cartões no total
   (1–4 por sala).
3. **Δ `/metrics` limpo:** +10 gerações, **todas** multiagente; fallbacks novos = **0**
   (`fallback_por_causa` bruto inalterado em 0/0/25 → Δ categorizado **0/0/0**). A taxa cumulativa
   de fallback cai de 45,45% para 38,46% só por diluição (25/65). Este lote, por desenho
   favorável, **não** observou `erro_grafo` nem `sem_lugar_viavel`.
4. **Os 4 campos novos do span público estão presentes em 29/29 cartões** exportados nas raízes
   (`horario_situacao` 29/29, `custo_medio_rs` 29/29 — incluindo **12/29 com valor 0,0**,
   `tempo_medio_chegada_min` 29/29, `tempo_maximo_chegada_min` 29/29), ao lado de `evidencia`
   em 29/29. Versão das 10 traces: `a9056dc` em 10/10. A correção de telemetria (PR #255)
   está comprovadamente em produção e alimentando o avaliador.
5. **Scores online: 9/10 pousaram; 1 nunca pousou.** A sala 1 (`84b503af`) não tem score
   `fidelidade_rag` algum no trace (os demais scores online — `cartoes_gerados`,
   `privacidade_rnf02`, `clareza_tom_cartoes` etc. — estão presentes): após 11 rodadas de
   poll (teto de ~10 min) e uma rechecagem de retomada às 20:12:12Z (~18 min após o início
   da trace), o score seguia ausente. As outras 9 pousaram entre a 1ª e a 2ª rodada.
   `cartoes_gerados` do Langfuse bate com o painel em 10/10.
6. **Preliminar (n = 9 com `fidelidade_rag`): média 0,6944** (mediana 0,65; mín. 0,45;
   máx. 0,98; desvio-padrão amostral 0,2214; **2/9 ≥ 0,90 = 22,2%**). Pelos critérios
   (evidência + `cartoes_gerados ≥ 1`), **10/10** salas entram; a média é sobre as 9 com
   score. Frente à re-medição v2 anterior (**0,5470**, n = 10, rubrica antiga), são
   **+0,147 de média no sistema inteiro** — código do span (PR #255) **e** rubrica ancorada
   v2 mudaram juntos, então isto é um antes/depois de sistema (código + rubrica), não o
   efeito isolado de nenhum dos dois. Mesmo assim, a média preliminar **segue < 0,90**:
   a meta da #188 continua não provada, e a re-medição formal é tarefa separada com o mesmo
   método da v2.
7. **Privacidade na janela: 1 zero novo em 10** — `privacidade_rnf02 = 0,0` em `01ffa376`
   (sala 9; as outras 9 em 1,0). É o mesmo padrão de 1/10 zero da amostra anterior (trace
   diferente, `c45ceecf` em 11/12). Sem auditoria de conteúdo (não foi lido nesta tarefa),
   fica inconclusivo se é falso-positivo do juiz de privacidade ou sinal real — registrar
   para a re-medição formal, como na v2.
8. **Custo Δ registrado no `/metrics`: US$ 0,025718** (0,028577 → 0,054295; ≈ US$ 0,00257
   por geração nova) — cerca de metade do teto autorizado de ~US$ 0,05, e próximo da
   estimativa do protocolo (~US$ 0,033 para app + juiz; o Δ do `/metrics` cobre só o app).

## Método

### Contratos inspecionados antes (em `a9056dc`)

- `frontend/src/api/salasApi.ts`: `criarSala` sem auth, `entrarSala` com `X-Auth-Token`
  **opcional**, `confirmarDados` com `X-Token` do participante, `gerarSugestoes` com
  `X-Token` do organizador.
- `src/salas/rotas.py` e `src/salas/gerenciador_salas.py`: `POST /api/salas` (201, aceita
  `participantes_esperados`), `POST /api/salas/{codigo}/participantes` (201),
  `POST .../participantes/{id}/confirmar` (200; agenda a geração automática quando o
  esperado completa) e `GET /api/salas/{codigo}` (painel com `motor`, `sugestoes`,
  `gerando_sugestoes` e `trace_url`). O `traceId` foi extraído em memória do `trace_url`
  do painel (`/traces/{id}`), como em `src/main.py`.
- Campos novos do span: `CAMPOS_PUBLICOS_SPAN` em `src/orquestracao/grafo.py` (PR #255) —
  `horario_situacao`, `custo_medio_rs` (incluindo 0,0, que passa pelo filtro do builder) e
  `tempo_medio_chegada_min`/`tempo_maximo_chegada_min`, sempre ao lado da `evidencia`.
- Cenários de referência: `src/orquestracao/cenarios.py` / `data/cenarios_teste_multiagente.json`
  (o `cenario_controle_viavel`).

### Baseline (Δ-zero) — snapshot `GET /metrics` às 19:53:59Z

| Campo (`geracao_sugestoes`/`custo_llm`) | Baseline |
|---|---|
| Total de execuções / tentativas multiagente | 55 / 55 |
| Multiagente / fallback_regras / motor direto | 30 / 25 / 0 |
| `fallback_por_causa` (erro_grafo/sem_lugar_viavel/outra) | **0 / 0 / 25** (legado) |
| Zero sugestões; com 3+ cartões; fallback sem cartões | 0; 6; 0 |
| Latência p50/p95 da geração (ms) | 201,62 / 42.046,48 (n=55) |
| Custo total/diário (USD); médio/geração | 0,028577 / 0,028477; 0,00052 |
| HTTP total / 5xx | 2.748 / 66 |

### Fluxo executado por sala (script auxiliar único só em `/tmp/opencode`, nunca commitado)

1. `POST /api/salas` com `participantes_esperados=3`, organizador fictício
   (`TestePosCorrecaoOrgNN`) e `maior_de_idade=true`; nome da sala obviamente fictício
   (`TesteControladoPosCorrecaoNN`).
2. Três participantes fictícios (`TestePosCorrecao01`…`TestePosCorrecao30`, sequenciais)
   entram com os 4 campos da Tela 2 e confirmam em segredo; a 3ª confirmação dispara a
   geração automática.
3. Poll do painel (`GET /api/salas/{codigo}`) a cada 5 s até `motor` preenchido e geração
   encerrada (timeout de 180 s/sala — nenhum ocorreu; durações de 29–56 s, mediana 39,5 s,
   da criação da sala ao fim da geração). O endpoint manual `gerar-sugestoes` só seria
   usado se a automática falhasse sinalizada — não foi necessário em nenhuma sala.
4. Cartões contados no painel; custo Δ conferido no `/metrics` após cada sala (teto de
   US$ 0,05 nunca ameaçado: Δ final US$ 0,025718). **Códigos de sala, tokens de
   participante/organizador e traceIds completos ficaram apenas em variáveis do processo
   e foram descartados** — este relatório traz só contagens, horários UTC, prefixos de
   8 caracteres e scores numéricos.

### Perfis (4, mesma rotação da amostra do PR #251)

Origens próximas e centrais (Asa Norte, Asa Sul, Águas Claras, Taguatinga), janelas
**amplas e sobrepostas** para o próximo sábado/domingo (núcleo comum no sábado, manhã à
noite, com início/fim levemente variados por participante), tetos moderados de R$ 70–120,
**sem restrição alimentar, sem pedido só-gratuito** e vibes comuns:

| Perfil | Vibe do grupo | Tetos (R$) |
|---|---|---|
| P1-parque | rolê ao ar livre, tipo parque, ônibus/metrô | 80 / 90 / 100 |
| P2-restaurante | comer bem num restaurante caprichado, carro/Uber | 120 / 110 / 100 |
| P3-café | café calmo para conversar, metrô/ônibus | 70 / 80 / 90 |
| P4-passeio | passeio agradável a um lugar bonito, metrô | 80 / 100 / 90 |

### Scores online (somente leitura, GET v2/v3)

Observations v2 (`environment=producao`, `name=grafo_sala_multiagente`,
`fromStartTime` = baseline, `fields=core,basic,io`) casadas pelos traceIds vindos do
painel — exatamente **10 raízes** na janela, todas nossas (o Δ de +10 gerações no
`/metrics` confirma a atribuição; nenhuma orgânica concorrente). Scores v3 por
`traceId` (junção pelo trace, qualquer environment do score — mesmo método das
re-medições #249/#252): último `fidelidade_rag`, `cartoes_gerados` e
`privacidade_rnf02` por trace. Poll de ~1 min em ~1 min: rodada 1 às 20:01:11Z (9 raízes
listadas, sala 10 ainda sem raiz visível e salas 1 e 10 sem fidelidade), rodada 2 às
20:02:11Z (10/10 raízes; só a sala 1 pendente), rodadas 3–11 até 20:11:42Z sem a sala 1
pousar (teto de ~10 min de poll esgotado). Os outputs das raízes foram lidos em memória
só para contagens binárias de presença de campo (nenhum conteúdo de cartão/evidência foi
impresso, copiado ou commitado; as chaves do Langfuse vieram do `.env` do clone principal,
em memória, nunca impressas). Nenhum batch do juiz foi disparado ou forçado.

### Pausa e retomada (reconciliação)

A usuária interrompeu a tarefa para focar na #207 **depois** de a geração + poll já terem
terminado (20:11:42Z) e **antes** de qualquer escrita no repositório. Na retomada:
**0 salas novas** foram geradas (os tetos pré-pausa já estavam atingidos: 10 tentativas,
10 com cartões, Δ US$ 0,025718), um `GET /metrics` de reconciliação às 20:11:54Z confirmou
totais idênticos aos do fechamento da geração (65/40/25, custo 0,054295 — só o contador
HTTP total cresceu, com as próprias consultas) e a rodada 12 de poll às 20:12:12Z
confirmou a pendência da sala 1. Contagens pré-pausa = pós-pausa = totais; o Δ de custo
total é o mesmo do fechamento (US$ 0,025718), sem trecho novo incorrido na retomada.

## Tentativas

| # | Início (UTC) | Perfil | Cartões (painel = `cg`) | Motor | Duração (s) | Trace (prefixo) | `fidelidade_rag` |
|---|---|---|---|---|---|---|---|
| 1 | 19:54:00 | P1-parque | 4 | multiagente | 40 | `84b503af` | — não pousou |
| 2 | 19:54:40 | P2-restaurante | 4 | multiagente | 33 | `b1d1a7cd` | 0,50 |
| 3 | 19:55:14 | P3-café | 1 | multiagente | 32 | `1a791567` | 0,86 |
| 4 | 19:55:47 | P4-passeio | 2 | multiagente | 39 | `c040f006` | 0,45 |
| 5 | 19:56:26 | P1-parque | 3 | multiagente | 43 | `243ae8f6` | 0,98 |
| 6 | 19:57:10 | P2-restaurante | 3 | multiagente | 29 | `b253e47b` | 0,48 |
| 7 | 19:57:40 | P3-café | 2 | multiagente | 52 | `906d99f2` | 0,95 |
| 8 | 19:58:32 | P4-passeio | 3 | multiagente | 45 | `50ad3a8b` | 0,50 |
| 9 | 19:59:18 | P1-parque | 4 | multiagente | 56 | `01ffa376` | 0,88 |
| 10 | 20:00:15 | P2-restaurante | 3 | multiagente | 39 | `b62834b5` | 0,65 |

Sem cartões: 0. Erros: 0. Chamada manual de geração: 0. Cartões com `evidencia`: 29/29.

## Δ `/metrics` (antes → depois, 19:53:59Z → 20:00:54Z)

| Campo | Antes | Depois | Δ |
|---|---|---|---|
| Total de execuções (= tentativas multiagente) | 55 | 65 | **+10** |
| Multiagente | 30 | 40 | **+10** |
| Fallback (regras) / motor direto | 25 / 0 | 25 / 0 | **0 / 0** |
| `fallback_por_causa` (erro/sem/outra) — bruto | 0/0/25 | 0/0/25 | **Δ 0/0/0** |
| Zero sugestões; fallback sem cartões | 0; 0 | 0; 0 | 0; 0 |
| Com 3+ cartões | 6 | 13 | +7 (confere: salas 1, 2, 5, 6, 8, 9, 10) |
| Taxa de fallback (cumulativa) | 45,45% | 38,46% | −6,99 p.p. (só diluição) |
| Latência p50/p95 (ms) | 201,62 / 42.046,48 | 205,68 / 41.822,66 | p50 segue dominada pelo legado rápido; p95 reflete gerações multiagentes reais (29–56 s) |
| Custo total (USD) | 0,028577 | 0,054295 | **+0,025718** (≈0,00257/geração nova) |
| HTTP 5xx na janela | 66/2.748 | 66/2.932 | +0 (184 requisições novas, todas 2xx) |

Reconciliação de retomada às 20:11:54Z: totais de geração e custo **idênticos** ao
depois acima (65/40/25, causas 0/0/25, custo 0,054295, 5xx 66); só o total HTTP subiu
para 2.995 (consultas de poll/monitoramento), sem nenhuma geração nova.

Leitura honesta para a #223: nenhuma das 10 salas caiu em fallback — o sinal `erro_grafo
+ sem_lugar_viavel > 0` acima do baseline **não ocorreu**, e o split de causa segue não
identificável por este lote (como no #251).

## Amostra #188 resultante (preliminar)

- **n = 10** traces pós-correção com `cartoes_gerados ≥ 1` e `evidencia` nos cartões
  (10/10 raízes, versão `a9056dc`); **n = 9 com `fidelidade_rag`** (a sala 1 ficou sem
  score do avaliador — ausência não explicada nesta tarefa).
- **Média preliminar 0,6944** · mediana 0,65 · mín. 0,45 · máx. 0,98 ·
  desvio-padrão amostral 0,2214 · **% ≥ 0,90: 22,2% (2/9)**. Valores: 0,45; 0,48; 0,50;
  0,50; 0,65; 0,86; 0,88; 0,95; 0,98. Preliminar porque as salas são controladas/
  favoráveis, porque um score ficou ausente, e porque a re-medição formal (critérios e
  aceite) é a da issue #188 — não fechar com esta nota.
- **Comparação explícita com a v2** ([re-medição formal](2026-12-11-188-remedicao-v2.md):
  média **0,5470**, mediana 0,55, mín. 0,35, máx. 0,72, dp 0,11, 0/10 ≥ 0,90): a média
  sobe +0,147, a mediana +0,10, o máximo vai de 0,72 para 0,98 e surgem 2/9 ≥ 0,90.
  **Rubrica e código mudaram juntos** (rubrica ancorada v2 publicada no Langfuse + span
  público com os determinísticos do PR #255), então a comparação é antes/depois do
  **sistema inteiro** — não isola o efeito da rubrica nem o do código, e a variância
  entre amostras pequenas (dp 0,22 aqui) é larga. O que dá para afirmar: com os campos
  determinísticos no span, o avaliador ancorado já pontua ≥ 0,90 em parte dos cenários
  favoráveis; a média preliminar, porém, **segue abaixo da meta de 0,90**.

## Limitações

- **Amostra sintética e favorável por desenho** (origens próximas, janelas amplas
  sobrepostas, tetos folgados, nenhuma restrição): 10/10 multiagente **não** estima a
  taxa orgânica de sucesso/fallback nem a fidelidade em uso orgânico — só prova que,
  nestas condições, o grafo entrega cartões com evidência e os derivados no span.
- **n efetivo = 9** para a média (1 trace sem score do avaliador, causa não investigada
  aqui) — pequeno para a média formal da #188 e insuficiente para qualquer conclusão
  sobre o avaliador não ter pontuado a sala 1.
- O custo Δ é o **registrado no `/metrics`** (LLM/embeddings do app): não inclui o custo
  dos avaliadores online do workspace Langfuse (a estimativa do protocolo para app +
  juiz era ~US$ 0,033; o Δ do app ficou em US$ 0,025718, dentro dela).
- **Privacidade:** 1/10 zero (`01ffa376`) — repetição do padrão de 1 zero em 10 da
  amostra anterior; sem ler o conteúdo (fora do escopo: só contagens), é inconclusivo
  se é falso-positivo do juiz ou sinal real. Não declarar "sem regressão" sem a
  investigação da re-medição formal.
- Os textos dos 4 campos foram enviados sem acentuação (ASCII) — divergência menor em
  relação à amostra do #251; o interpretador aceitou todos (10/10 geraram). Registrado
  por transparência; não deve ser lido como texto orgânico típico.
- As 10 salas fictícias permanecem em produção até o expurgo de 30 dias (ADR 0008), com
  nomes obviamente fictícios; nenhum dado pessoal real foi usado.

## Divergências vs. protocolo do #251

- **Score ausente:** no #251, 10/10 scores pousaram na 1ª rodada. Aqui, a sala 1 ficou
  sem `fidelidade_rag` por 11 rodadas + rechecagem (o trace tem os demais scores).
- **Teto de custo menor:** ~US$ 0,05 de Δ (vs. ~US$ 0,20 no #251); o Δ observado
  (US$ 0,025718) ficou a ~51% do teto.
- **Pausa/retomada:** tarefa interrompida pela usuária após geração + poll e retomada
  sem novas salas (teto de sucesso já atingido); rechecagens de reconciliação
  documentadas acima. Nenhum relato de parada consta na sessão — prevalece o estado
  real registrado aqui.
- **Base da branch:** criada sobre `a9056dc`; `origin/main` avançou com o merge
  docs-only do PR #256 (#207) durante a pausa — o app em produção segue `a9056dc`.

## Próximo passo concreto

1. **#188:** o master leva a amostra à re-medição formal (mesmo método da v2), tratando
   explicitamente a trace sem score (`84b503af`) e o zero de privacidade (`01ffa376`);
   se < 0,90 se confirmar, abrir o lote de correção do produto com este baseline
   (média preliminar 0,6944, n=9 com score).
2. **#223:** continuar observando Δ de fallbacks categorizados em tráfego real
   (baseline agora 65/40/25, causas 0/0/25) ou exportar os spans
   `motor_regras_fallback` por `motivo`.

## Como reproduzir

```bash
curl -s https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/metrics
# comparar geracao_sugestoes/custo_llm com o baseline 55/30/25 (causas 0/0/25) e o depois 65/40/25 acima.
# Salas: repetir o fluxo POST /api/salas (participantes_esperados=3) -> 3x POST .../participantes
# -> 3x POST .../participantes/{id}/confirmar com participantes ficticios, janelas amplas de
# sabado/domingo e tetos moderados; a geracao dispara sozinha na 3a confirmacao.
```
