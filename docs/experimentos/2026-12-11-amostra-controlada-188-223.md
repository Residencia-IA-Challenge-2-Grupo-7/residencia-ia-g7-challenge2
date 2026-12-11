# Amostra controlada em produção para destravar #188/#223 (11/12, Lote 3)

- **Natureza:** salas fictícias geradas em produção sob autorização expressa da usuária, com teto
  rígido (parar em ≥10 salas com cartões **ou** 15 tentativas, erro de infra repetido, ou custo
  Δ ≈ US$ 0,20). Relatório **docs-only** (`Refs #188`, `Refs #223` — não fecha nenhuma das duas).
  Nenhum código de produto foi alterado.
- **Produção observada:** versão `0063273` (`GET /status`), ambiente `producao`.
- **Janela:** baseline `2026-12-11T18:38:14Z` → salas 18:39:09Z–18:47:30Z → `/metrics` final
  18:47:37Z → poll de scores 18:48:08Z.

## Veredito

1. **O fluxo anônimo por código bastou** — nenhuma conta foi criada (nem descartável). Criar sala,
   entrar e confirmar participantes e a geração automática ao completar funcionaram só com os
   tokens de sala/participante devolvidos pelo fluxo normal do app.
2. **10 salas tentadas, 10 com cartões, 0 sem cartões, 0 erros.** A parada foi o teto de sucesso
   (≥10 salas com cartões), antes de 15 tentativas, de qualquer 5xx ou do teto de custo.
   Todas as 10 terminaram com motor `multiagente_langgraph` e status `votacao`; 27 cartões no
   total (1–4 por sala). Nenhuma precisou do `POST /gerar-sugestoes` manual do organizador.
3. **Δ `/metrics` é limpo:** +10 gerações, **todas** multiagente; fallbacks novos = **0**
   (`fallback_por_causa` bruto inalterado em 0/0/25 → Δ categorizado **0/0/0**). A taxa cumulativa
   cai de 55,56% para 45,45% só por diluição (25/55). Este lote, por desenho favorável, **não**
   observou nem `erro_grafo` nem `sem_lugar_viavel`: a causa dominante do fallback (#223) segue
   **não identificável** por estas 10 salas.
4. **Scores online já pousados na 1ª rodada do poll** (18:48:08Z, sem esperar os ~15 min):
   10/10 traces com `fidelidade_rag`; `cartoes_gerados` do Langfuse bate com o painel em 10/10;
   `evidencia` presente em **27/27 cartões** (10/10 raízes, versão `0063273` — payload pós-#214).
5. **Amostra #188 resultante (preliminar): n = 10** com `cg ≥ 1` + fidelidade + evidência;
   **média preliminar 0,547** (mediana 0,55; mín. 0,35; máx. 0,72; desvio-padrão amostral 0,112;
   0/10 ≥ 0,90). Fica acima da média pré-correção de 0,4318 (n=11, ver
   [re-medição de 11/12](2026-12-11-188-remedicao-fidelidade.md)), mas **longe da meta ≥ 0,90**.
   A média formal é a da issue #188 — não fechar com esta nota.
6. **Custo Δ registrado no `/metrics`: US$ 0,021891** (0,006686 → 0,028577; ≈ US$ 0,00219 por
   geração nova) — cerca de um décimo do teto autorizado de ~US$ 0,20.

## Método

### Contratos inspecionados antes (em `origin/main`)

- `frontend/src/api/salasApi.ts` (o caminho real no repo; a tarefa citava `src/services/`, que não
  existe): `criarSala` sem auth, `entrarSala` com `X-Auth-Token` **opcional**, `confirmarDados`
  com `X-Token` do participante, `gerarSugestoes` com `X-Token` do organizador.
- `src/salas/rotas.py`: `POST /api/salas` (201, aceita `participantes_esperados`), 
  `POST /api/salas/{codigo}/participantes` (201), `POST .../participantes/{id}/confirmar` (200;
  agenda a geração automática quando o esperado completa) e `GET /api/salas/{codigo}` (painel com
  `motor`, `sugestoes`, `gerando_sugestoes` e `trace_url`).
- Cenários de referência: `src/orquestracao/cenarios.py` / `data/cenarios_teste_multiagente.json`
  (em especial o `cenario_controle_viavel`: origens centrais, transporte público/carro, sem a
  restrição que inviabiliza o cenário padrão).

### Baseline (Δ-zero) — snapshot `GET /metrics` às 18:38:14Z

| Campo (`geracao_sugestoes`/`custo_llm`) | Baseline |
|---|---|
| Total de execuções / tentativas multiagente | 45 / 45 |
| Multiagente / fallback_regras / motor direto | 20 / 25 / 0 |
| `fallback_por_causa` (erro_grafo/sem_lugar_viavel/outra) | **0 / 0 / 25** (legado, idêntico ao baseline da #223) |
| Zero sugestões; com 3+ cartões; fallback sem cartões | 0; 0; 0 |
| Latência p50/p95 da geração (ms) | 199,07 / 4.973,2 (n=45) |
| Custo total/diário (USD); médio/geração | 0,006686; 0,000149 |

### Fluxo executado por sala (script auxiliar só em `/tmp/opencode`, nunca commitado)

1. `POST /api/salas` com `participantes_esperados=3`, organizador fictício (`TesteControladoOrgNN`)
   e `maior_de_idade=true`.
2. Três participantes fictícios (`TesteControlado01`…`TesteControlado30`, sequenciais) entram com
   os 4 campos da Tela 2 e confirmam em segredo; a 3ª confirmação dispara a geração automática.
3. Poll do painel (`GET /api/salas/{codigo}`) a cada 5 s até `motor` preenchido e geração
   encerrada (timeout de 150 s/sala — nenhum timeout ocorreu; durações de 36–69 s, mediana 51,5 s).
   O endpoint manual `gerar-sugestoes` só seria usado se a automática falhasse sinalizada —
   não foi necessário em nenhuma sala.
4. Cartões contados no painel; classificação por sala: com cartões (≥1), sem cartões
   (fallback do motor ou multiagente sem lugar) ou erro. **Códigos de sala, tokens de
   participante/organizador e traceIds completos ficaram apenas em variáveis do processo e foram
   descartados** — este relatório traz só contagens, horários UTC e prefixos de 8 caracteres.

Regras de parada conferidas a cada sala: ≥10 com cartões (atingida na sala 10), 15 tentativas,
5xx em ≥2 salas seguidas (nenhum 5xx ocorreu; todos os códigos foram 201/200) e custo Δ > US$ 0,20
checados contra o `/metrics` após cada sala (Δ final US$ 0,021891).

### Perfis (4, rodados em rotação para não repetir a mesma amostra)

Origens próximas e centrais (Asa Norte, Asa Sul, Águas Claras, Taguatinga), janelas **amplas e
sobrepostas** para o próximo sábado/domingo (núcleo comum no sábado, manhã à noite, com início/fim
levemente variados por participante), tetos moderados de R$ 70–120, **sem restrição alimentar,
sem pedido só-gratuito** e vibes comuns:

| Perfil | Vibe do grupo | Tetos (R$) |
|---|---|---|
| P1-parque | rolê ao ar livre, tipo parque, ônibus/metrô | 80 / 90 / 100 |
| P2-restaurante | comer bem num restaurante caprichado, carro/Uber | 120 / 110 / 100 |
| P3-café | café calmo para conversar, metrô/ônibus | 70 / 80 / 90 |
| P4-passeio | passeio agradável a um lugar bonito, metrô | 80 / 100 / 90 |

### Scores online (somente leitura, GET v2/v3)

Na 1ª rodada do poll (18:48:08Z): observations v2 (`environment=producao`,
`name=grafo_sala_multiagente`, `fromStartTime` = baseline) casadas com os prefixos vindos do
painel — exatamente **10 raízes** na janela, todas nossas (nenhuma geração orgânica concorrente
detectável; o Δ de +10 gerações no `/metrics` confirma a atribuição). Scores v3 por `traceId`
(junção pelo trace, qualquer environment do score — mesma divergência já documentada na
re-medição de 11/12 para o `cartoes_gerados`): último `fidelidade_rag` e `cartoes_gerados` por
trace. Como bônus de auditoria, contou-se **só a presença** de `evidencia` nos cartões de
`cartoes_publicos` da raiz (output lido em memória e descartado; nenhum conteúdo foi impresso,
copiado ou commitado). Nenhum batch do juiz foi disparado ou forçado.

## Tentativas

| # | Início (UTC) | Perfil | Cartões (painel = `cg`) | Motor | Duração (s) | Trace (prefixo) | `fidelidade_rag` |
|---|---|---|---|---|---|---|---|
| 1 | 18:39:09 | P1-parque | 2 | multiagente | 52 | `c45ceecf` | 0,70 |
| 2 | 18:40:02 | P2-restaurante | 3 | multiagente | 57 | `6473d624` | 0,55 |
| 3 | 18:40:59 | P3-café | 1 | multiagente | 69 | `4b518827` | 0,45 |
| 4 | 18:42:09 | P4-passeio | 3 | multiagente | 54 | `766c0111` | 0,55 |
| 5 | 18:43:03 | P1-parque | 2 | multiagente | 39 | `efb60fe6` | 0,60 |
| 6 | 18:43:42 | P2-restaurante | 4 | multiagente | 40 | `b3f727dd` | 0,55 |
| 7 | 18:44:24 | P3-café | 1 | multiagente | 41 | `2d8e4984` | 0,45 |
| 8 | 18:45:05 | P4-passeio | 4 | multiagente | 51 | `f0075fa5` | 0,55 |
| 9 | 18:45:57 | P1-parque | 4 | multiagente | 56 | `58e60d20` | 0,35 |
| 10 | 18:46:54 | P2-restaurante | 3 | multiagente | 36 | `cddfcea3` | 0,72 |

Sem cartões: 0. Erros: 0. Chamada manual de geração: 0. Cartões com `evidencia`: 27/27.

## Δ `/metrics` (antes → depois, 18:38:14Z → 18:47:37Z)

| Campo | Antes | Depois | Δ |
|---|---|---|---|
| Total de execuções (= tentativas multiagente) | 45 | 55 | **+10** |
| Multiagente | 20 | 30 | **+10** |
| Fallback (regras) / motor direto | 25 / 0 | 25 / 0 | **0 / 0** |
| `fallback_por_causa` (erro/sem/outra) — bruto | 0/0/25 | 0/0/25 | **Δ 0/0/0** |
| Zero sugestões; fallback sem cartões | 0; 0 | 0; 0 | 0; 0 |
| Com 3+ cartões | 0 | 6 | +6 (confere: salas 2, 4, 6, 8, 9, 10) |
| Taxa de fallback (cumulativa) | 55,56% | 45,45% | −10,11 p.p. (só diluição) |
| Latência p50/p95 (ms) | 199,07 / 4.973,2 | 201,62 / 42.046,48 | p50 segue dominada pelo legado rápido; p95 agora reflete gerações multiagentes reais (36–69 s) |
| Custo total (USD) | 0,006686 | 0,028577 | **+0,021891** (≈0,00219/geração nova) |
| HTTP 5xx na janela | 66/2.236 | 66/2.448 | +0 (212 requisições novas, todas 2xx) |

Leitura honesta para a #223: o sinal limpo pós-#244 seria `erro_grafo + sem_lugar_viavel > 0`
acima do baseline — **não ocorreu** porque nenhuma das 10 salas caiu em fallback. O critério do
Lote 2 (≥20 fallbacks categorizados e ≥40 tentativas) **não** é atingido por este lote; o split de
causa continua dependendo de tráfego real com fallbacks ou do export de spans
`motor_regras_fallback` do workspace.

## Amostra #188 resultante

- **n = 10** traces pós-#214 com `cartoes_gerados ≥ 1`, `fidelidade_rag` presente e `evidencia`
  nos cartões (10/10 raízes; valores na tabela de tentativas).
- **Média preliminar 0,547** · mediana 0,55 · mín. 0,35 · máx. 0,72 · desvio-padrão amostral
  0,112 · **% ≥ 0,90: 0% (0/10)**. Preliminar porque as salas são controladas/favoráveis e a
  re-medição formal (critérios e aceite) é a da issue #188.
- Comparação de contexto (mesmo filtro analítico): pré-correção n=11, média 0,4318, também 0%
  ≥ 0,90 ([re-medição de 11/12](2026-12-11-188-remedicao-fidelidade.md)). Ou seja: a amostra que
  faltava agora **existe**, e ela **não** comprova a meta — se a média formal confirmar < 0,90
  sobre a raiz enriquecida, o próximo passo é o lote de correção do produto (fidelidade do
  avaliador/da Comunicação), não mais amostragem.

## Limitações

- **Amostra sintética e favorável por desenho** (origens próximas, janelas amplas sobrepostas,
  tetos folgados, nenhuma restrição): 10/10 multiagente **não** estima a taxa orgânica de
  sucesso/fallback — só prova que, nestas condições, o grafo entrega cartões com evidência.
- **n = 10 é pequeno** para a média formal da #188 e insuficiente para qualquer split de causa
  da #223 (0 eventos de fallback observados).
- O custo Δ é o **registrado no `/metrics`** (LLM/embeddings do app): não inclui o custo dos
  avaliadores online do workspace Langfuse nem tentativas faturadas sem registro (limitação já
  registrada no perfil de custo da #190). Mesmo assim, a margem até o teto de ~US$ 0,20 é larga.
- As 10 salas fictícias permanecem em produção até o expurgo de 30 dias (ADR 0008), com nomes
  obviamente fictícios; nenhum dado pessoal real foi usado.

## Próximo passo concreto

1. **#188:** o master leva a amostra à re-medição formal; se < 0,90 se confirmar, abrir o lote de
   correção do produto (com esta amostra como baseline pós-#214: média preliminar 0,547, n=10).
2. **#223:** seguir observando Δ de fallbacks categorizados em tráfego real (baseline agora
   55/30/25, causas 0/0/25) até o critério de parada do Lote 2, ou exportar os spans
   `motor_regras_fallback` do workspace contados por `motivo`.

## Como reproduzir

```bash
curl -s https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/metrics
# comparar geracao_sugestoes/custo_llm com o baseline 45/20/25 (causas 0/0/25) e o depois 55/30/25 acima.
# Salas: repetir o fluxo POST /api/salas (participantes_esperados=3) -> 3x POST .../participantes
# -> 3x POST .../participantes/{id}/confirmar com participantes ficticios, janelas amplas de
# sabado/domingo e tetos moderados; a geracao dispara sozinha na 3a confirmacao.
```
