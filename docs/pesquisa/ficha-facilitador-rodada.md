# Ficha do facilitador: rodada de validação em produção

- **Status:** v1.0 (2026-12-09), fixada antes da primeira rodada
- **Protocolo:** [experimento de 09/12](../experimentos/2026-12-09-validacao-usuarios-producao.md) (métricas M1, M2, M3 e M4)
- **Quem preenche:** o facilitador, durante a rodada, numa planilha ou no papel. No mesmo dia, os dados vão para os 4 arquivos CSV descritos abaixo

## Antes de começar

- [ ] `GET /health` aberto 10 minutos antes (acorda o container)
- [ ] `GET /status` e `GET /metrics` anotados (versão e experimento A/B)
- [ ] Cronômetro do celular pronto, **no modo voltas**: ele começa quando o organizador toca em "Criar sala" e marca uma volta em cada evento da M1
- [ ] Pseudônimos combinados de cabeça: o organizador é sempre `P1`; os demais, na ordem em que entram na sala

**Nunca anote** nomes, orçamentos, bairros, horários ditos ou digitados, nem o que a pessoa falou no microfone. O código da sala (`ROLE-XXXX`) serve só para achar o trace no Langfuse e conferir as datas no Supabase: ele **não vai para o repositório**, porque qualquer pessoa com o código consegue entrar na sala como convidado enquanto ela existir.

## Tempos da M1

Todos em `mm:ss`, contados a partir do toque em "Criar sala".

| Evento | Coluna |
|---|---|
| Última pessoa toca em "Confirmar em Segredo" | `t_ultimo_confirmar` |
| Alguém toca em gerar sugestões | `t_toque_gerar` |
| Cartões aparecem na tela | `t_cartoes` |
| Aparece "Rolê orquestrado com sucesso!" | `t_orquestrado` |

As partes saem dessas colunas: **coleta** = `t_ultimo_confirmar`; **geração** = `t_cartoes − t_toque_gerar`; **votação** = `t_orquestrado − t_cartoes`. O intervalo entre o último "Confirmar" e o toque em gerar fica de fora das partes, mas conta no total.

## Os 4 arquivos

Uma linha por registro, com a coluna `rodada` em todos, para que as rodadas se juntem num arquivo só. Os valores das colunas de escolha são exatamente os listados (minúsculas e sem acento), porque o script de consolidação confere.

### `rodadas.csv`: uma linha por rodada

```csv
rodada,data,versao,experimento_ab,n_participantes,role_real,cold_start,t_ultimo_confirmar,t_toque_gerar,t_cartoes,t_orquestrado,trace_id
```

| Coluna | Valores |
|---|---|
| `rodada` | `R1`, `R2`, … |
| `data` | `AAAA-MM-DD` |
| `versao` | campo `versao` do `GET /status` |
| `experimento_ab` | `desligado`, `ab_busca` ou o que o `GET /metrics` mostrar |
| `n_participantes` | inteiro, de 3 a 6 |
| `role_real` | `sim` se o grupo pretende mesmo sair; `nao` se for simulado |
| `cold_start` | `sim` se a primeira tela demorou mais de 10 s para abrir |
| `t_*` | `mm:ss` (tabela acima) |
| `trace_id` | id do trace `grafo_sala_multiagente` da sessão da sala no Langfuse |

### `participantes.csv`: uma linha por pessoa

```csv
rodada,pessoa,papel,usou_voz,compreensao_gasto,compreensao_tempo,ajudas,viu_dado_alheio
```

| Coluna | Valores |
|---|---|
| `pessoa` | `P1`, `P2`, … (o pseudônimo completo é `rodada-pessoa`, como `R1-P2`) |
| `papel` | `organizador` ou `convidado` |
| `usou_voz` | `sim` ou `nao` |
| `compreensao_gasto` | `certa` ou `errada`: a resposta a "Quanto você gastaria indo a esse lugar?" bate com o cartão? |
| `compreensao_tempo` | `certa` ou `errada`: a resposta a "Quanto tempo levaria para chegar?" bate com o cartão? |
| `ajudas` | inteiro: quantas vezes o facilitador ajudou essa pessoa |
| `viu_dado_alheio` | `sim` se, na tela dessa pessoa, apareceu o orçamento ou o bairro de saída de outra (RNF-02); `nao` se não |

### `voz.csv`: uma linha por uso do microfone

```csv
rodada,pessoa,uso,resultado
```

| Coluna | Valores |
|---|---|
| `uso` | `1`, `2`, … (contagem dentro da pessoa) |
| `resultado` | `certo`, `corrigido`, `perguntou`, `erro_silencioso` ou `falhou` (definições na M2 do protocolo) |

Para separar `certo` de `erro_silencioso`, pergunte depois que a pessoa confirmar: *"O resumo mostrou exatamente os horários que você quis dizer?"*

### `ajudas.csv`: uma linha por ajuda

```csv
rodada,pessoa,momento,tela,duvida
```

| Coluna | Valores |
|---|---|
| `momento` | `mm:ss` no cronômetro |
| `tela` | `entrada`, `meus_dados`, `votacao` ou `resultado` |
| `duvida` | frase curta, entre aspas, sem dado pessoal: o que a pessoa não conseguiu fazer |

## Conversa final

Anote as ideias das três perguntas (o que travou, o que foi mais útil, o que mudariam) numa lista, sem nome nem pseudônimo. Elas entram no texto do experimento, não nos CSVs.
