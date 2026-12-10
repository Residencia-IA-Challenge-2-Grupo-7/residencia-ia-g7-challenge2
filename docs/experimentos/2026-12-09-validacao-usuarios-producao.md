# Experimento de 09/12: validação com usuários reais em produção (Azure)

- **Status:** concluído (2 rodadas em 10/12, *n* = 6)
- **Issue:** #137
- **Semana do roadmap:** 6 — Aplicação funcional (alimenta o relatório final da semana 7)
- **Requisitos medidos:** RNF-02, RNF-07, RNF-10, RNF-14, RF-47 (voz no campo de horários)
- **Ambiente:** produção no Azure Container Apps (URL e projeto do Langfuse no [roteiro da demonstração](../entregas/roteiro-demo-e-checklist-release.md), seção 1))

Este arquivo começa como **protocolo** e recebe os resultados depois da coleta. As métricas, as metas e o roteiro abaixo foram fixados **antes** da primeira rodada: o commit que criou este arquivo prova isso. Se algo mudar depois que a coleta começar, a mudança vai para a seção [Desvios do protocolo](#desvios-do-protocolo), com o motivo, e o texto original não é apagado.

## Pergunta

Pessoas reais, num grupo de verdade, conseguem combinar um rolê do início ao fim no app em produção, sem ajuda, entendendo os cartões e confiando que o próprio orçamento fica em segredo?

Os testes até aqui usaram participantes simulados ([E2E de 08/12](2026-12-08-e2e-rnf02-sla-multiagente.md)) ou a própria equipe ([Langfuse de 09/12](2026-12-09-analise-observabilidade-langfuse-pos-otimizacao.md)). Falta medir o uso por quem não construiu o app.

## Desenho

| Item | Definição |
|---|---|
| Rodadas | No mínimo **2**, em dias ou grupos diferentes. Uma rodada = uma sala, da criação até o aviso "Rolê orquestrado com sucesso!" |
| Participantes por rodada | **3 a 6**, todos com 18 anos ou mais, que não participaram do desenvolvimento |
| Quem organiza | Um dos participantes, não alguém da equipe |
| Aparelho | O celular de cada pessoa, com o próprio navegador |
| Equipe na rodada | 1 facilitador (cronometra e anota) por rodada. Não explica as telas |
| Pós-rolê (Tela 4, Pix) | **Fora do escopo** desta medição. Se o grupo quiser usar depois do encontro, anota-se só se funcionou |
| Voz | Opcional no app. Pedimos que **pelo menos 1 pessoa por rodada** use o microfone no campo de horários |

**Ajuda do facilitador:** só depois de **60 s** de alguém travado sem avançar, ou se a pessoa pedir. Toda ajuda é anotada (em que tela, qual dúvida). A ajuda não invalida a rodada, mas entra no resultado.

## Métricas

Cada métrica tem uma fonte principal. Quando houver uma segunda fonte, ela serve para conferir a primeira, não para substituí-la.

### M1. Tempo até a decisão

| | Definição |
|---|---|
| Início | O organizador toca em "Criar sala" |
| Fim | O aviso "Rolê orquestrado com sucesso!" aparece |
| Fonte principal | Cronômetro do facilitador |
| Conferência | `salas.criado_em` e `resultado_json->>'fechado_em'` da sala no Supabase, consultados só como datas, sem outras colunas (consulta abaixo). O `fechado_em` é gravado tanto quando todos votam quanto quando o organizador fecha a votação; o último `votos.votado_em` não mostra quando o organizador fechou a votação |
| Partes | **Coleta** (criar sala → último "Confirmar em Segredo"), **Geração** (tocar em gerar → cartões na tela) e **Votação** (cartões → aviso final) |
| Meta | Só a **geração** tem meta: **≤ 60 s** (RNF-14). O tempo total é descritivo e é comparado com o tempo que o grupo diz ter levado para combinar o último rolê pelo WhatsApp (pergunta do questionário) |

O tempo total depende de quanto o grupo conversa, então fixar uma meta para ele mediria o grupo, e não o app.

Consulta de conferência, que lê só as duas datas (o `resultado_json` também guarda o resumo do WhatsApp, com o nome do rolê):

```sql
SELECT criado_em,
       (resultado_json->>'fechado_em')::timestamptz AS fechado_em,
       (resultado_json->>'fechado_em')::timestamptz - criado_em AS total
FROM salas
WHERE codigo_sala = 'ROLE-XXXX';
```

Esse total começa quando o servidor grava a sala, alguns segundos depois do toque em "Criar sala", então fica um pouco abaixo do cronômetro. Uma diferença de mais de 1 minuto indica erro de anotação.

### M2. Sucesso da transcrição de voz

Cada vez que alguém usa o microfone no campo de horários conta como **1 uso**. O áudio não é gravado pela equipe, e o app não guarda o áudio nem a transcrição ([ADR 0017](../decisoes/0017-voz-no-campo-de-horarios.md)). Por isso, a fonte é a observação, feita na hora.

| Resultado do uso | Como se classifica |
|---|---|
| **Certo** | O resumo do campo 2 mostra os horários que a pessoa disse, sem ela editar o texto |
| **Corrigido** | A pessoa editou o texto transcrito antes de confirmar e o resumo ficou certo |
| **Perguntou** | O app pediu para a pessoa esclarecer (por exemplo, a hora) |
| **Erro silencioso** | O resumo ficou errado e a pessoa confirmou sem perceber |
| **Falhou** | Nenhum texto voltou (erro, silêncio ou tempo esgotado) |

Para separar "certo" de "erro silencioso", o facilitador pergunta à pessoa, depois de ela confirmar: *"O resumo mostrou exatamente os horários que você quis dizer?"*. Anota-se só a classificação, nunca o que foi dito.

**Metas** (as do ADR 0017): erro silencioso **= 0** (cada um é relatado) e **≥ 90%** dos usos em "certo" ou "corrigido". Com poucos usos, o resultado vai com o número absoluto (por exemplo, "4 de 5") e não só a porcentagem.

### M3. Clareza dos cartões

Duas medidas, uma objetiva e uma de percepção:

1. **Compreensão (objetiva):** com os cartões na tela, o facilitador faz a cada pessoa 2 perguntas sobre um cartão escolhido por ela: *"Quanto você gastaria indo a esse lugar?"* e *"Quanto tempo levaria para chegar?"*. A resposta conta como certa se bate com o que o cartão mostra. **Meta: ≥ 80%** de respostas certas.
2. **Percepção:** afirmações na escala de concordância C (1 a 5) do [questionário de validação](../pesquisa/questionario-validacao.md#escalas), com itens invertidos. **Meta: ≥ 80%** de concordância (notas 4 e 5) nos itens de clareza, depois de inverter os itens (R). A regra exata está no plano de análise do questionário.

**Comparação com o juiz automático:** o Langfuse já dá uma nota de clareza para os cartões (`clareza_tom_cartoes`). Registramos as duas e comparamos: se as pessoas acharem os cartões confusos e o juiz der nota alta, o juiz não está medindo o que importa.

### M4. Satisfação e privacidade percebida

Afirmações na escala C, no mesmo questionário, respondido logo após a rodada:

- Privacidade: se a pessoa se sentiu segura ao informar o limite de gasto e se achou que alguém da sala poderia ver esse valor (item invertido).
- Satisfação: se usaria o app para combinar o próximo rolê e se ele deu menos trabalho do que combinar pelo WhatsApp.

**Metas:** ≥ 80% de concordância nos itens de privacidade e de satisfação, depois de inverter os itens (R).

**Conferência objetiva do sigilo (RNF-02):** o facilitador confere, na tela de cada pessoa, que nenhum orçamento ou bairro de saída de outra pessoa aparece. O Langfuse confere o mesmo nos textos gerados (`privacidade_rnf02`). **Meta: 0 vazamentos** nas duas fontes.

### M5. Evidências no Langfuse

Para cada rodada, guardamos da sessão `sala:<CÓDIGO>`:

| Dado | Uso |
|---|---|
| Duração do trace `grafo_sala_multiagente` | Confere a parte "Geração" da M1 |
| Motor usado (`multiagente_langgraph` ou `regras`) | Mostra se houve recurso ao motor de regras |
| Número de chamadas de LLM e quantas deram erro | Estabilidade em produção |
| Custo total da sala (US$) | Compara com o custo medido pela equipe |
| Scores `privacidade_rnf02` e `clareza_tom_cartoes` | M4 e M3 |
| `trace_id` e link do trace | Evidência para o relatório |

Também anotamos, no início de cada rodada, a versão em produção (`GET /status`, campo `versao`) e o experimento A/B ativo (`GET /metrics`, [ADR 0020](../decisoes/0020-teste-ab-deterministico-por-sala.md)), porque o deploy pode mudar entre uma rodada e outra.

## Roteiro de cada rodada

1. **Antes (facilitador, 10 min antes):**
   - abrir `GET /health` para acordar o container (ele escala até zero réplicas e a primeira resposta demora; ver [`infra/`](../../infra/README.md));
   - anotar `GET /status` (versão), `GET /metrics` (experimento A/B) e a hora.
2. **Consentimento (2 min):** ler o texto de consentimento e confirmar que todos têm 18 anos ou mais. Quem não quiser participar não participa.
3. **Instrução (1 frase, sem tutorial):** *"Vocês vão usar este app para combinar um rolê de verdade. Eu não vou explicar as telas: façam como fariam sozinhos."*
4. **Uso:** o organizador cria a sala e manda o link no grupo do WhatsApp. Cada pessoa entra e preenche os dados; pelo menos uma usa o microfone no campo de horários. Alguém gera as sugestões, todos votam e a votação fecha. O facilitador cronometra as partes da M1, classifica os usos de voz (M2) e anota as ajudas.
5. **Compreensão dos cartões (M3.1):** com os cartões na tela, antes de votar, as 2 perguntas a cada pessoa.
6. **Questionário (5 min):** cada pessoa responde sozinha, no próprio celular, sem a equipe olhando.
7. **Conversa final (5 min):** três perguntas abertas: o que travou, o que foi mais útil e o que mudariam. Anota-se a ideia, sem nome.
8. **Depois (facilitador):** registrar os dados do Langfuse (M5) no mesmo dia.

## Privacidade e LGPD

- **Pseudônimos:** rodadas como `R1`, `R2`; pessoas como `R1-P1`, `R1-P2`. A tabela que liga pseudônimo e nome não é criada.
- **O que nunca vai para o repositório:** nomes, telefones, orçamentos, bairros ou endereços de saída, o texto dos 4 campos, áudio ou transcrição, prints com dados de alguém e exportações brutas do Langfuse ou do Supabase.
- **O que vai:** tempos, classificações, notas da escala, respostas abertas sem identificação, `trace_id` e dados agregados do trace.
- **Código da sala:** não vai para o repositório. Enquanto a sala existe, qualquer pessoa com o código entra nela como convidado. O vínculo entre rodada e trace fica pelo `trace_id`.
- **Dados no app:** são salas de produção comuns e seguem as regras já existentes: expurgo em 30 dias ([ADR 0008](../decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md)) e mascaramento de dados pessoais no Langfuse. Cada pessoa pode usar um valor de orçamento fictício, se preferir. O valor real não é necessário para a medição.
- **Consentimento:** verbal, no início, e repetido na primeira tela do questionário. A pessoa pode parar a qualquer momento.

## Ameaças à validade

| Ameaça | Como lidamos |
|---|---|
| Amostra pequena e de conveniência (amigos da equipe) | Resultados descritivos, sempre com o *n*. Sem conclusões de causa e efeito nem generalização |
| Amigos querem agradar quem fez o app | Questionário anônimo, respondido sem a equipe olhando, com itens invertidos; a M1 e a M3.1 são objetivas |
| O facilitador é da equipe e pode ajudar sem perceber | Regra dos 60 s e registro de toda ajuda |
| Primeira resposta lenta porque o container estava parado | Aquecer com `/health` antes e anotar se houve demora fora do comum |
| O LLM não dá a mesma resposta duas vezes | Cada rodada é um caso, com o trace guardado. Não comparamos rodadas como se fossem repetições |
| Deploy diferente entre rodadas | Versão anotada em cada rodada |
| Combinar um rolê "de mentira" muda o comportamento | Preferir grupos com vontade real de sair; anotar se o rolê foi real ou simulado |

## Instrumentos

- [Questionário pós-rodada](../pesquisa/questionario-pos-rodada.md): itens da M3 e da M4 e o plano de análise, com a regra exata de cálculo das metas.
- [Ficha do facilitador](../pesquisa/ficha-facilitador-rodada.md): o que anotar durante a rodada e o formato dos 4 arquivos CSV (`rodadas`, `participantes`, `voz` e `ajudas`).

## Resultados

A coleta aconteceu em 10/12/2026: 2 rodadas (R1 e R2), cada uma com 3 pessoas de fora da equipe, grupos diferentes entre si, todos com vontade real de sair. Os dados ficam em [`eval/resultados/validacao-usuarios/`](../../eval/resultados/validacao-usuarios/), e `python -m eval.consolidar_validacao` refaz o `resumo.json` e as tabelas abaixo a partir deles. Com *n* = 6, cada pessoa vale cerca de 17 pontos percentuais: os números descrevem estas duas rodadas e não servem para generalizar.

### Resumo das metas

| Métrica | Resultado | Meta | Situação |
|---|---|---|---|
| M1, geração (cronômetro) | 29 s (R1) e 27 s (R2) | ≤ 60 s | atingida |
| M1, tempo total | 4:37 (R1) e 9:46 (R2) | descritivo | — |
| M2, voz | nenhum uso | ≥ 90% de sucesso e 0 erro silencioso | sem dados |
| M3, compreensão dos cartões | 12 de 12 respostas certas | ≥ 80% | atingida |
| M3, clareza percebida | 21 de 30 (70%) | ≥ 80% | não atingida |
| M4, privacidade percebida | 8 de 18 (44%) | ≥ 80% | não atingida |
| M4, satisfação | 9 de 12 (75%) | ≥ 80% | não atingida |
| M4, sigilo (RNF-02) | 0 telas com dado de outra pessoa; `privacidade_rnf02` = 1 nas duas rodadas | 0 vazamentos | atingida |
| M5, Langfuse | 2 traces, 14 chamadas de LLM, 0 erros, US$ 0,019 no total | descritivo | ver M5 |

### M1. Tempo até a decisão

| Rodada | Total | Coleta | Espera | Geração (cronômetro) | Geração (trace) | Votação |
|---|---|---|---|---|---|---|
| R1 | 4:37 | 3:40 | 0:20 | 29 s | 35,1 s | 0:08 |
| R2 | 9:46 | 7:36 | 0:27 | 27 s | 16,1 s | 1:16 |

A maior parte do tempo foi a coleta, quando cada pessoa preenche os 4 campos. Na R1, a votação levou 8 s porque só havia 1 cartão para escolher. As duas fontes da geração não batem, e os valores ficam lado a lado (ver os desvios). Como contexto, e não como comparação direta, 5 das 6 pessoas disseram que o último rolê combinado por mensagens levou mais de 1 dia para ser decidido; a outra não lembrava.

### M2. Voz no campo de horários

Ninguém usou o microfone. No questionário, 4 das 6 pessoas responderam que não viram a opção, e as outras 2 preferiram digitar. A M2 não foi avaliada com usuários em produção. O que esta validação mostra sobre a voz é que a opção passa despercebida.

### M3. Clareza dos cartões

Todas as respostas às 2 perguntas de compreensão bateram com o cartão (12 de 12). Na percepção, a concordância ficou em 70%. O item mais fraco foi "Entendi por que cada lugar foi sugerido para o grupo" (2.1a, 50%), e o mais forte, "Ficou claro quanto tempo eu levaria para chegar" (2.1c, 100%). Ou seja, as pessoas leem bem os números do cartão, mas não entendem bem o motivo da sugestão. O juiz automático deu 0,80 de clareza ao único cartão da R1. Com 1 trace, não dá para dizer se ele concorda com as pessoas.

### M4. Satisfação e privacidade

O sigilo funcionou: nenhuma tela mostrou dado de outra pessoa, e o avaliador `privacidade_rnf02` deu 1 nas duas rodadas. A percepção, porém, foi a mais baixa de todas: 4 das 6 pessoas concordaram que outras pessoas da sala poderiam ver o limite de gasto delas (3.1b), e 3 das 6, que poderiam ver de onde iam sair (3.1c). **O app guarda o segredo, mas não convence as pessoas de que guarda.**

Na satisfação, 5 das 6 pessoas usariam o app no próximo rolê (4.1a). Já "deu menos trabalho do que o WhatsApp" (4.1b) ficou em 4 de 6. Nos itens sem meta, a justiça percebida ficou em 50% (4.1d e 4.1e), e a facilidade (4.1c), em 33%.

**Recortes:** 2 respostas foram marcadas como suspeitas, porque concordaram ao mesmo tempo com 3.1a e 3.1b. Sem elas, a clareza fica em 65%, a privacidade em 50% e a satisfação em 62%. Ninguém tinha usado o app antes.

### M5. Langfuse

| Rodada | Duração | Chamadas de LLM | Erros | Custo (US$) | Cartões do grafo | Motor | `clareza_tom_cartoes` |
|---|---|---|---|---|---|---|---|
| R1 | 35,1 s | 8 | 0 | 0,0104 | 1 | multiagente | 0,80 |
| R2 | 16,1 s | 6 | 0 | 0,0089 | 0 | regras | — |

Nas duas rodadas, o agente de pesquisa rodou 3 ciclos, e o validador vetou 10 lugares. Na R1, o grafo entregou 1 cartão. Na R2, não convergiu, e o app usou o motor de regras. Na R1, o grafo recebeu 2 membros (o agente pessoal rodou 2 vezes), embora a facilitadora tenha anotado as 3 confirmações antes do toque em gerar. Na R2, recebeu 3.

### O que as pessoas disseram

Duas pessoas apontaram problemas. Uma disse que o app "só deu uma opção", e a outra, que o lugar escolhido ficou longe da maioria do grupo. Três pessoas elogiaram a interface simples, as informações concisas e a rapidez para achar opções que cabem no gosto e no orçamento de todos.

### Ajustes priorizados

| # | Ajuste | Evidência | Tipo |
|---|---|---|---|
| 1 | Fazer o grafo entregar de 3 a 4 cartões, revendo os 10 vetos por rodada e o caso em que ele não converge | 1 e 0 cartões; R2 no motor de regras; "só deu uma opção"; mesmo sintoma na sala `ROLE-PADR` da [avaliação de 08/12](2026-12-08-avaliacao-final-consolidada.md) | Técnico |
| 2 | Mostrar na tela que o limite de gasto e o local de saída ficam em segredo, por exemplo um aviso junto aos campos e no painel da sala | Privacidade percebida em 44%, com 0 vazamentos | UX |
| 3 | Investigar por que o grafo da R1 recebeu 2 membros com 3 confirmações | Trace da R1 e ficha da facilitadora | Técnico — concluído na #202: erro de anotação da ficha, sem bug (ver adendo) |
| 4 | Deixar visível o botão de voz no campo de horários | 4 de 6 não viram a opção; 0 usos | UX |
| 5 | Explicar no cartão por que o lugar foi escolhido e como ficou a distância para cada parte do grupo | 2.1a em 50%; justiça em 50%; "longe da maioria" | UX e regra da menor miséria |

### Limitações

- Amostra pequena (*n* = 6) e de conveniência. Os resultados descrevem estas rodadas e não estimam o público em geral.
- A divisão do questionário entre R1 e R2 é aproximada: as respostas foram recodificadas pelo horário, e duas podem ser de qualquer uma das rodadas. Por isso os blocos somam as duas rodadas, e não comparamos R1 com R2 pelo questionário.
- Ninguém usou a voz, então a M2 ficou sem dados.
- O Langfuse foi lido à mão no painel. A versão em produção não foi anotada, e o Supabase não foi consultado durante a coleta (ambos conferidos depois, na issue #202 — ver o adendo de conferência pós-coleta).
- A facilitadora é da equipe. Houve 1 dica pontual ao organizador da R1.

### Trecho para o relatório final

> Validamos o app em produção (Azure Container Apps) com 6 pessoas de fora da equipe, em 2 rodadas de 3, com métricas e metas fixadas antes da coleta. As duas salas chegaram à decisão em menos de 10 minutos, a geração das sugestões ficou dentro do RNF-14 (29 s e 27 s) e todas as perguntas de compreensão dos cartões foram respondidas corretamente. O sigilo do orçamento (RNF-02) foi cumprido nas duas fontes de verificação, mas só 44% das respostas indicaram confiança nesse sigilo, e as metas de clareza (70%) e satisfação (75%) não foram atingidas. Os traces do Langfuse mostram a causa técnica mais provável: o grafo multiagente entregou 1 e 0 cartões, e na segunda sala o app recorreu ao motor de regras. A opção de voz não foi usada: 4 de 6 pessoas não a viram. Os ajustes priorizados são aumentar o número de cartões do grafo, comunicar o sigilo na interface e tornar a voz visível.

## Desvios do protocolo

Registrados na ordem em que aconteceram. O texto do protocolo acima continua como foi fixado.

### Rodada 1 (10/12)

1. **Respostas de teste excluídas.** O formulário recebeu 3 respostas às 09:36, 09:38 e 09:40, enviadas para testar o formulário, antes de qualquer rodada. Elas ficaram fora do `questionario.csv`. Só entraram as respostas enviadas depois da R1.
2. **Tempo corrigido pela facilitadora.** A ficha trazia os cartões na tela aos 04:39, depois do aviso final aos 04:37, o que é impossível. A facilitadora corrigiu para 04:29.
3. **Ninguém usou o microfone.** O protocolo pedia pelo menos 1 uso por rodada. No questionário, 2 das 3 pessoas responderam que não viram a opção. A M2 fica sem dados nesta rodada.
4. **Versão e experimento A/B não anotados** no início da rodada (`nao_anotado` no CSV).
5. **Langfuse e Supabase não consultados.** A equipe ficou sem acesso ao Langfuse durante a coleta. A M5, a nota `privacidade_rnf02` e a conferência do tempo pelo `fechado_em` ficam pendentes. O sigilo foi conferido só pela observação nas telas (M4).

### Rodada 2 (10/12)

Outro grupo de 3 pessoas, diferente do da R1, no mesmo dia.

1. **Respostas recodificadas de R1 para R2.** As 3 respostas da R2 chegaram com o código R1, porque o link pré-preenchido da R1 foi usado de novo. Elas foram recodificadas pelo horário de envio (10:25, 10:30 e 10:32, todos depois do fim da R1), e a facilitadora confirmou a divisão.
2. **Tempo corrigido pela facilitadora.** O toque em gerar foi anotado aos 08:25, o que dava 5 s de geração. A facilitadora corrigiu a marca para 08:03, e a geração ficou em 27 s.
3. **Ninguém usou o microfone.** No questionário, 2 das 3 pessoas responderam que não viram a opção. Somando as duas rodadas, a M2 não tem nenhum uso.
4. **Os desvios 4 e 5 da R1 se repetem:** versão e experimento A/B não anotados; Langfuse e Supabase não consultados.

### Langfuse lido depois das rodadas (10/12)

1. **Leitura à mão no painel.** Sem as chaves da API, o coletor não pôde rodar. Os números das duas sessões foram lidos no painel do Langfuse e gravados em `langfuse.csv`, no formato do coletor. Nenhum texto de entrada ou saída foi copiado.
2. **Pendências resolvidas em parte.** O `trace_id` e o experimento A/B (a tag `exp:desligado` aparece nos dois traces) foram preenchidos em `rodadas.csv`. A versão em produção e a conferência pelo Supabase continuam pendentes nesta etapa — conferidas depois na issue #202, ver o adendo [Conferência pós-coleta](#conferência-pós-coleta-issue-202-1012) ao final.
3. **As duas fontes de tempo da geração não batem.** Na R1, o cronômetro deu 29 s e o trace, 35,1 s. Na R2, o cronômetro deu 27 s e o trace, 16,1 s: o grafo não convergiu, e o app passou para o motor de regras depois do trace. Os valores ficam lado a lado, sem ajuste.

### Conferência pós-coleta (issue #202, 10/12)

Em 10/12, depois da coleta, foram conferidos o Supabase (só leitura: `criado_em`, horários dos participantes, `fechado_em` e o `trace_id` na `trace_url`) e os metadados dos traces no Langfuse. Nenhum texto de campo, nome ou orçamento foi consultado ou copiado. As salas foram localizadas pelo `trace_id` de `rodadas.csv`.

**Anomalia da R1 (2 membros no grafo × 3 confirmações anotadas): erro de anotação da ficha, não bug.** Os carimbos do servidor (UTC) são:

| Evento | R1 | R2 (controle) |
|---|---|---|
| Sala criada | 12:59:11 | 13:08:08 |
| Participantes entram na sala (`respondeu_em`) | 13:01:45, 13:02:20, **13:03:42** | 13:09:00, 13:11:49, 13:14:44 |
| Grafo `grafo_sala_multiagente` | 13:02:39–13:03:14 (2× `agente_0_pessoal`) | 13:15:34–13:15:50 (3× `agente_0_pessoal`) |

O detalhe que decide é a semântica de `respondeu_em`: no código, a coluna grava `Participante.criado_em` — o instante em que a pessoa **entrou** na sala (`entrar()`), e `confirmar()` não atualiza esse carimbo. Ou seja, o horário de entrada é um limite inferior para a confirmação. Na R1, a 3ª pessoa só entrou às 13:03:42, **63 s depois do início do grafo e 28 s depois do fim dele** — ela nem estava na sala quando as sugestões foram geradas (entrou a tempo de votar; as 3 votações estão no banco). Na R2, as 3 entradas são anteriores ao grafo, e o grafo recebeu as 3 pessoas. O caminho de código também é o esperado: `adaptar_sala_para_multiagente` monta os membros a partir de `sala.confirmados()` no momento da geração — com 2 pessoas na sala, 2 membros é o comportamento certo. A anotação "3 confirmações antes do toque em gerar" não bate com o servidor (e os tempos de cronômetro da R1 já tinham precisado de correção, no desvio 2 acima). **Conclusão: erro de anotação/tempo da coleta; nenhum bug de contagem no cofre/grafo e nenhuma correção de código aberta por este achado.** A relação com a #189 continua sendo a de contexto (o funil de vetos), não a de causa.

**Versão em produção (reconstruída, não anotada na hora).** O `deploy-azure.yaml` publicou na manhã de 10/12: `34cc8c4` (PR #184, início 12:15:43Z, sucesso 12:19:13Z) e em seguida `aebabca801a8319c287394078b65860da1cc9048` (PR #173, início 12:20:18Z, sucesso 12:23:13Z). A R1 começou às 12:59:11Z e a R2 às 13:08:08Z — as duas depois desse deploy e antes do merge seguinte (#187, 14:48:40Z). Por isso `versao` em `rodadas.csv` foi preenchida com `aebabca801a8319c287394078b65860da1cc9048` nas duas rodadas: é reconstrução a partir do registro de deploy, não a anotação que o protocolo pedia (o campo `/status` devolve esse SHA de 40 caracteres).

**Conferência M1 pelo Supabase.** Cuidado de fuso: `resultado_json->>'fechado_em'` é gravado em hora local (America/Sao_Paulo) **sem** fuso, então a consulta do protocolo precisa converter: `(... )::timestamp AT TIME ZONE 'America/Sao_Paulo'`. Convertido, o total servidor × ficha bate na R2 (10:07 × 9:46, +21 s) e não bate na R1 (7:58 × 4:37) — coerente com o desvio 2: os tempos de cronômetro da R1 já foram corrigidos uma vez e seguem aproximados, enquanto os carimbos do servidor são a fonte da ordenação acima. A meta de geração (RNF-14) continua medida pelo trace.

**Auditoria de endpoints do Langfuse.** Busca no repo por `api/public/` em código e workflows: só restam `v2/observations` e `v3/scores` no coletor do piloto e seus testes. Nenhum uso de `public/traces`, `public/scores` sem versão ou `v1/` em `.py`, `.sh` ou workflows — o endpoint removido não tem outros consumidores.
