# Experimento de 10/12: rendimento de cartões do multiagente em salas reais

- **Status:** antes e depois nos cenários e nas salas do piloto (estas em 11/12, ver [diagnóstico do funil do piloto](2026-12-11-207-funil-piloto.md))
- **Issue:** #189
- **Semana do roadmap:** 6 — Aplicação funcional
- **Requisitos envolvidos:** RF-13, RF-17, RF-18, RNF-02, RNF-04; [ADR 0013](../decisoes/0013-deslocamento-e-menor-miseria.md) (Menor Miséria)
- **Instrumento:** [`eval/diagnosticar_funil.py`](../../eval/diagnosticar_funil.py)

Este arquivo começa como **protocolo**. As métricas, as metas e a regra de decisão abaixo foram fixadas **antes** de qualquer mudança nas regras dos agentes: o commit que criou este arquivo prova isso. Mudanças posteriores vão para [Desvios do protocolo](#desvios-do-protocolo), com o motivo, sem apagar o texto original.

## Pergunta

Por que o grafo multiagente entrega menos de 3 cartões em salas reais, e o que dá para mudar sem afrouxar o sigilo (RNF-02), os dados reais (RNF-03) e os cálculos determinísticos (RNF-04)?

## Evidências de partida (produção, 09–10/12)

| Fonte | Número |
|---|---|
| Supabase | 22 salas: 10 geraram pelo multiagente, 4 caíram no motor de regras, 8 nunca geraram. Fallback em **4 de 14** salas que geraram (28,6%) |
| `/metrics`, vetos do Agente 3 | deslocamento 32, horário 30, orçamento 20, restrição 0 (ocorrências; um lugar pode somar mais de um motivo) |
| Langfuse | `cartoes_gerados` com média 1,545 (0 a 4); `convergiu` em 50% |
| [Validação com usuários](2026-12-09-validacao-usuarios-producao.md) | R1 com 1 cartão do grafo; R2 com 0, no motor de regras |

O fallback não é neutro: ele não veta deslocamento acima de 75 min. Na [avaliação de 08/12](2026-12-08-avaliacao-final-consolidada.md), o motor de regras deu 4 cartões no `ROLE-PADR` com trajetos de 148 a 182 min, onde o esperado é nenhum.

## Hipóteses

| # | Hipótese | Como o instrumento mede |
|---|---|---|
| H1 | **Janela travada:** a Logística avalia cada lugar só na primeira janela comum em que ele abre (`logistica._janela`); lugares vetados ali passariam em outra janela | `resgataveis_outra_janela` e `resgataveis_com_todos` |
| H2 | **Estimador pessimista no transporte público:** `transporte_df` usa uma velocidade única de 18 km/h + 15 min para ônibus e metrô, e veta por deslocamento lugares que dão para chegar em até 75 min | `vetado_so_por.deslocamento`; conferência dos tempos com uma fonte externa (a definir com o grupo) |
| H3 | **Orçamento é o gargalo dominante** quando o grupo é viável | `vetado_so_por.orcamento` |
| H4 | **A Pesquisa gasta candidatos com lugares fechados:** vetos por horário ocupam vagas que poderiam ir para lugares viáveis | vetos por horário no grafo × `vetos_por_motivo.horario` na base inteira |

## Método

Para cada sala, o instrumento roda em modo offline (sem LLM, busca léxica, Langfuse desligado):

1. **Base inteira pelas regras:** os 289 lugares da base curada passam pela Logística e pela Validação, como se a Pesquisa fosse perfeita. Dá o teto de cartões (`cartoes_possiveis`).
2. **Motivos por lugar:** todos os motivos de veto de cada lugar, e quantos caíram por um único motivo (`vetado_so_por`).
3. **Contrafactual de janela:** cada lugar vetado é reavaliado em cada janela comum, isoladamente, com as mesmas funções de produção.
4. **Grafo completo:** o grafo roda de ponta a ponta e conta os cartões (`cartoes_grafo_offline`); 0 cartões equivale ao caso em que a sala cairia no motor de regras.

**Conjunto:** os 2 cenários de [`data/cenarios_teste_multiagente.json`](../../data/cenarios_teste_multiagente.json) (sempre) e as 2 salas do piloto, R1 e R2, reprocessadas com o `agora` da criação (feito em 11/12 — ver [`2026-12-11-207-funil-piloto.md`](2026-12-11-207-funil-piloto.md)). Os códigos das salas não entram no repositório.

## Métricas e metas

| Métrica | Definição | Meta |
|---|---|---|
| **M1. Salas atendidas** (principal) | Salas do conjunto com ≥ 3 cartões do grafo **ou** com explicação acionável (diz o que o grupo pode mudar) sem atribuir nada a ninguém | **100% das salas do piloto** |
| **M2. Salas sem cartão** | % de salas com `cartoes_grafo_offline` = 0 | Menor que o "antes", no mesmo conjunto |
| **M3. Fallback em produção** (acompanhamento) | `taxa_fallback` do `/metrics` depois do deploy | Abaixo de 28,6% (não é critério de merge: depende de salas novas) |

**Guarda-corpos (não podem piorar):**

- **RNF-02:** 0 vazamentos nos testes (`test_saida_sem_dado_individual`, varredura dos cartões e `motivo_sem_sugestoes`).
- **Regras inalteradas sem ADR:** o limite de 75 min, o orçamento conferido pessoa por pessoa e a restrição alimentar como veto só mudam com ADR.
- **Cenário padrão continua sem cartão:** o gabarito diz `sem_lugar_viavel`, e a causa estável é a restrição vegetariana com o teto de R$ 40, que independe do deslocamento. Se uma mudança der cartão a ele, a mudança afrouxou uma regra.

**Regra de decisão:** cada mudança entra em commit próprio e é medida com o mesmo instrumento. Só fica se melhorar M1 ou M2 sem quebrar nenhum guarda-corpo.

## Linha de base ("antes")

Commit `201e134` sobre a `main` `26df533`; resultado completo em [`eval/resultados/funil/antes.json`](../../eval/resultados/funil/antes.json).

| Cenário | Janelas | Aprovados (de 289) | Teto de cartões | Cartões do grafo | Vetados só por deslocamento | Vetados só por orçamento | Resgatáveis em outra janela |
|---|---|---|---|---|---|---|---|
| `cenario_padrao_4_amigos` | 2 | 0 | 0 | 0 | 1 | 0 | 0 |
| `cenario_controle_viavel` | 2 | 30 | 4 | 3 | 15 | 60 | 0 |

- **M2 (cenários): 50%** (1 de 2 sem cartão; é o padrão, que deve continuar assim).
- **H1 não se confirma nos cenários:** nenhum lugar é resgatado trocando de janela. Com só 2 janelas por cenário, a hipótese ficou para as salas do piloto — e lá deu 0 nos curados, mas 2 resgatáveis na R1 com os oficiais (11/12; ver o veredito condicional no arquivo de 11/12).
- **H2 tem indício:** no cenário padrão, o deslocamento sozinho já veta os 289 lugares. O estimador dá de 107 a 120 min de ônibus/metrô de Ceilândia Centro ao Plano Piloto, e o lugar com o menor pior trajeto do grupo fica em cerca de 105 min. Falta comparar com tempos de uma fonte externa antes de concluir.
- **H3 se confirma no controle:** dos 91 lugares vetados por um único motivo, 60 caíram por orçamento.
- **Salas do piloto (medidas em 11/12, [#207](2026-12-11-207-funil-piloto.md)):** teto **0** aprovados nas duas salas, nas duas versões e nas duas fontes de lugares (289/274 só curados; 368/353 com os 79 oficiais); orçamento reconstruído domina (R1: vetado em 100% dos lugares nas 4 combinações, 114 → 142 só por orçamento; R2: restrição em 274 → 259 só curados e 353 → 338 com oficiais, sobreposta); `resgataveis_outra_janela` = 2 só na R1 com oficiais (0 com todos presentes; teto qualquer-janela = 2). Detalhes e vereditos no arquivo de 11/12.

## O que mudou (commits da #189)

| Commit | Mudança | Por quê |
|---|---|---|
| `201e134` | Instrumento de diagnóstico | Medir antes de mudar |
| `91bb845` | Triagem: a Validação tira da busca o que vetaria com certeza (horário ou evento, restrição, consumo acima do teto de alguém) | H4: vagas da Pesquisa gastas com vetos certos |
| `bc9a2fd` | Ranking em dois blocos (grupo inteiro primeiro) e convergência só com 3 cartões do grupo inteiro | A triagem expôs um defeito antigo: a pontuação mede só quem vai, e um cartão "3 de 4" passava na frente de um "4 de 4" |
| `82d4ae6` | Reserva da Pesquisa até `MAX_CANDIDATOS` (10) | Mais vagas sem outra volta (efeito só sem LLM ou quando ele falha) |
| `1afa335` | Explicação agregada e acionável quando saem menos de 3 cartões | Segunda metade do critério de aceite (M1) |
| `3b60374` | Fallback do multiagente com o veto de 75 min dos agentes | O fallback mostrava os lugares que os agentes vetaram por distância |
| `ce3f99b` | `/metrics`: causa do fallback, fallback sem cartão e gerações com 3 ou mais cartões | Medir M3 em produção |

As decisões estão no [ADR 0026](../decisoes/0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md).

## Resultado ("depois")

Mesmo instrumento, mesma base (`main` `26df533` + os commits acima); resultado em [`eval/resultados/funil/depois.json`](../../eval/resultados/funil/depois.json). As voltas e os trajetos vieram de execuções offline pelo grafo e pelo `GerenciadorSalas` (o caminho da API), com os scripts de sonda descritos em [Como reproduzir](#como-reproduzir).

**Pelo grafo, só com a base curada:**

| Cenário | Antes | Depois |
|---|---|---|
| Controle | 3 cartões, todos com o grupo inteiro, em 3 voltas da Pesquisa | **4 cartões, todos com o grupo inteiro, em 2 voltas** |
| Padrão | 0 cartões | 0 cartões |

**Pelo gerenciador (base curada + base aberta, como na produção):**

| Sala | Antes | Depois |
|---|---|---|
| Controle | 4 cartões do multiagente, todos com o grupo inteiro, 1 volta extra | igual |
| Padrão | **4 cartões do motor de regras, todos "3 de 4", com o pior trajeto de 148 a 182 min** | **0 cartões e a explicação** ("o que mais pesou: a distância até os lugares e o que o grupo pediu…") |
| Grupo com pessoa vegetariana (`tests/test_salas_backend.py`) | 4 cartões do motor de regras, pior trajeto de 54 a 55 min | igual, agora com a explicação e "confirme no local o que o grupo pediu" |

**Métricas:**

- **M1 (cenários): 2 de 2.** O controle tem 4 cartões; o padrão, sem lugar viável por construção, recebe a explicação acionável. **Salas do piloto (11/12, #207): 2 de 2 pela segunda via.** Sem ≥ 3 cartões nem no teto com Pesquisa perfeita nas 4 combinações (0 aprovados; teto qualquer-janela máximo de 2, só na R1 com oficiais); a explicação acionável registrada é a incompatibilidade teto de orçamento × (consumo + deslocamento) sobre os perfis reconstruídos — que veta 100% na R1 inclusive nos oficiais gratuitos — na R2 somada à restrição declarada, sem atribuir nada a nenhum participante. Ver [`2026-12-11-207-funil-piloto.md`](2026-12-11-207-funil-piloto.md), incluindo por que o teto 0 não contradiz o 1 cartão da R1 em produção.
- **M2 (cenários): 50% → 50%.** A sala sem cartão é o padrão, que deve continuar assim.
- **M3:** depende do deploy; o `/metrics` agora separa `fallback_por_causa` (`erro_grafo`, `sem_lugar_viavel`) e `fallback_sem_cartoes`.
- **Guarda-corpos:** todos mantidos. O limite de 75 min, o orçamento pessoa a pessoa e o veto de restrição na Validação não mudaram; o cenário padrão continua sem cartão, agora também pelo caminho da API; os testes de RNF-02 passam (suíte com 1391 testes).

**Leitura honesta:** nos cenários, o ganho que o grupo vê é principalmente **não receber lugares a 2–3 h e saber o que mudar**. O ganho de cartões e voltas aparece no grafo com a base curada, e no gerenciador a base aberta já compensava. Se o mesmo vale em salas reais, com o LLM escolhendo os candidatos, só as salas do piloto e o `/metrics` em produção vão dizer.

## Limitações

- O log pessoal (Agente Pessoal) não entra: só os 4 campos. Vale igual para o antes e o depois.
- A Pesquisa offline sai por regras, e não pelo LLM; `cartoes_grafo_offline` não é o número de produção, é a comparação entre versões.
- Só a base curada (289 lugares); a base aberta oficial não entra no teto de cartões.
- Dois cenários e duas salas: os números descrevem esses casos e não estimam a produção. M3 é o acompanhamento em produção.
- **Salas do piloto (11/12):** o diagnóstico usa os 3 confirmados persistidos e os perfis salvos, sem o Agente Pessoal nem o log pessoal (fallback documentado no script); em produção a R1 recebeu 2 dos 3 membros e gerou 1 cartão com o perfil efetivo. O teto 0 vale para os perfis reconstruídos — a comparação antes/depois vale, o número absoluto não reproduz o histórico literal. Detalhes no [arquivo de 11/12](2026-12-11-207-funil-piloto.md).

## Desvios do protocolo

1. **H1 descartada antes de virar código.** A linha de base não achou nenhum lugar resgatável em outra janela nos cenários, então a mudança da janela da Logística não foi feita. Reabrir só se as salas do piloto mostrarem `resgataveis_outra_janela` > 0 — conferido em 11/12 (#207): 0 nos curados e na R2, mas **2 na R1 com os oficiais** (`resgataveis_com_todos` = 0; teto qualquer-janela = 2), então H1 **reabre condicionalmente só para a R1 na base completa** — sem prometer ≥ 3 cartões nem cartão com o grupo inteiro. Ver o arquivo de 11/12.
2. **Dois commits fora do plano inicial**, motivados por medição durante o trabalho: a prioridade ao grupo inteiro (`bc9a2fd`), depois que a triagem trocou um cartão "4 de 4" por um "3 de 4", e o veto de distância no fallback (`3b60374`), depois que a explicação apareceu ao lado de cartões a 148–182 min.
3. **Política do fallback.** A primeira proposta era o fallback só para erro do grafo. Ela deixaria quase todo grupo com alguém vegetariano sem cartão (nenhum dos 289 lugares passa para o grupo de `tests/test_salas_backend.py`; para 47, o único veto é a restrição). Ficou o fallback com o veto de 75 min, e a restrição continua como aviso no motor de regras.
4. **Os vetos do `/metrics` deixam de ser comparáveis com os de antes:** a triagem tira os lugares fechados da busca, então os vetos de horário no Agente 3 caem sem que a base tenha mudado.
5. **Voltas e trajetos** não estão no `depois.json`: o instrumento mede cartões e vetos. Eles vieram das sondas descritas abaixo.

## Como reproduzir

```bash
OFFLINE=1 PYTHONPATH=. python eval/diagnosticar_funil.py --saida eval/resultados/funil/depois.json
OFFLINE=1 PYTHONPATH=. python scripts/demo_multiagente.py --offline --cenario todos   # voltas e "N de M podem"
OFFLINE=1 python -m pytest tests/test_explicacao_poucas_opcoes.py -v                 # sala sem lugar e grupo vegetariano
```

Para o "antes", o mesmo em `git checkout 26df533` (o diagnóstico entra com `git checkout 201e134 -- eval/diagnosticar_funil.py`).

## Pendências

- **Salas do piloto (R1 e R2):** ~~reprocessar antes do expurgo (~08/01)~~ **feito em 11/12 (#207)** — resultados nos 4 JSONs [`piloto-antes-curados.json`](../../eval/resultados/funil/piloto-antes-curados.json), [`piloto-depois-curados.json`](../../eval/resultados/funil/piloto-depois-curados.json), [`piloto-antes-oficiais.json`](../../eval/resultados/funil/piloto-antes-oficiais.json) e [`piloto-depois-oficiais.json`](../../eval/resultados/funil/piloto-depois-oficiais.json), com a leitura em [`2026-12-11-207-funil-piloto.md`](2026-12-11-207-funil-piloto.md). É a medição que fecha M1 nas salas do piloto; a reabertura condicional de H1 (R1 com oficiais) fica como decisão de código separada, pela regra de medição deste protocolo.
- **H2, estimador de ônibus/metrô:** comparar os tempos de `transporte_df` com uma fonte oficial (por exemplo, os tempos do Metrô-DF entre estações) antes de qualquer calibração.
- **Motor de regras sozinho** (multiagente desligado) ainda ordena só pela pontuação e não prioriza o grupo inteiro.
- **R1 do piloto:** o grafo recebeu 2 membros com 3 confirmações (issue à parte).
- **Frontend:** conferir como a explicação aparece no painel (`avisos` e `motivo_sem_sugestoes`).
