# Experimento de 10/12: rendimento de cartões do multiagente em salas reais

- **Status:** protocolo + linha de base dos cenários (salas do piloto pendentes)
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

**Conjunto:** os 2 cenários de [`data/cenarios_teste_multiagente.json`](../../data/cenarios_teste_multiagente.json) (sempre) e as 2 salas do piloto, R1 e R2, reprocessadas com o `agora` da criação (pendente: precisa de acesso ao Supabase antes do expurgo de 30 dias, por volta de 08/01). Os códigos das salas não entram no repositório.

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
- **H1 não se confirma nos cenários:** nenhum lugar é resgatado trocando de janela. Com só 2 janelas por cenário, a hipótese fica para as salas do piloto.
- **H2 tem indício:** no cenário padrão, o deslocamento sozinho já veta os 289 lugares. O estimador dá de 107 a 120 min de ônibus/metrô de Ceilândia Centro ao Plano Piloto, e o lugar com o menor pior trajeto do grupo fica em cerca de 105 min. Falta comparar com tempos de uma fonte externa antes de concluir.
- **H3 se confirma no controle:** dos 91 lugares vetados por um único motivo, 60 caíram por orçamento.
- **Salas do piloto:** pendentes.

## Limitações

- O log pessoal (Agente Pessoal) não entra: só os 4 campos. Vale igual para o antes e o depois.
- A Pesquisa offline sai por regras, e não pelo LLM; `cartoes_grafo_offline` não é o número de produção, é a comparação entre versões.
- Só a base curada (289 lugares); a base aberta oficial não entra no teto de cartões.
- Dois cenários e duas salas: os números descrevem esses casos e não estimam a produção. M3 é o acompanhamento em produção.

## Desvios do protocolo

Nenhum até aqui.
