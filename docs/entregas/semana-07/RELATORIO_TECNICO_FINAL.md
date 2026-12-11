# Relatório Técnico Final — Orquestrador de Rolês (Challenge 2)

Instituto de Pesquisas Eldorado · Universidade de Brasília — Residência em Inteligência Artificial
Grupo 07: Letícia Miti Takahashi, Maria Eduarda, Maria Carolina, Cauan Soares, Samara Letícia
Brasília, 2026

> **Nota de leitura.** Este arquivo é a fonte legível do relatório; o PDF em ABNT é
> `RELATORIO_TECNICO_FINAL.pdf`, gerado de `RELATORIO_TECNICO_FINAL.tex` na mesma pasta.
> Todos os números vêm de fontes datadas do repositório (experimentos, ADRs, `eval/baseline_drift.json`),
> citados com método e amostra. RF/RNF são os requisitos de `docs/produto/requisitos.md` v1.0 (2026-12-10);
> ADR = registro de decisão de arquitetura (`docs/decisoes/`).

## Resumo

O Orquestrador de Rolês é um app web para o Distrito Federal que ajuda grupos de amigos
(2 a 20 pessoas) a combinar um encontro justo para todos: cada participante preenche, em
segredo, quatro campos — de onde sai, quais dias e horários pode, quanto pode gastar e o que
quer fazer — e um sistema multiagente devolve de 3 a 4 cartões de lugares fundamentados em
base de conhecimento real, ranqueados pela regra da Menor Miséria, para votação do grupo,
com divisão de despesas e Pix no pós-rolê.

O sistema está em produção no Azure Container Apps (React/Vite + FastAPI + LangGraph,
Supabase, Langfuse), com base vigente de **274 lugares curados 2FA + 79 equipamentos
oficiais = 353 em runtime**. A avaliação final é honesta sobre o que foi e o que não foi
provado: o retrieval vetorial offline sobre o golden dataset vigente cumpre fidelidade
factual alta (0,9902, 0 alucinações; §8), mas a **fidelidade online formal v3 em produção
ficou em 0,6944 (n = 9, amostra controlada favorável, 11/12/2026) — a meta de 0,90 não foi
atingida e o aceite não foi provado**, sem nenhuma sala orgânica enriquecida observada.
O piloto com usuários reais (n = 6) atingiu compreensão dos cartões e sigilo objetivo,
mas não as metas de clareza percebida (70%), privacidade percebida (44%) e satisfação
(75%), todas com meta de 80%. O funil de cartões do piloto entregou teto 0 nas salas
reconstruídas — com explicação acionável registrada — e a causa dominante do fallback em
produção permanece **inconclusiva** na janela observada. Este relatório declara limites,
parciais e adiados, em vez de maquiá-los.

**Palavras-chave:** multiagentes; RAG; privacidade; Menor Miséria; LLMOps.

## 1. Introdução

O Challenge 2 do programa de Residência em IA (Instituto Eldorado + UnB), sob a Big Idea
"Qualidade de Vida", pediu uma solução de IA para apoiar a tomada de decisão. O grupo
definiu sua Essential Question em dois níveis (docs/produto/visao.md): "Como a IA pode
aproximar as pessoas?" e, operacionalmente, "Como sistemas de IA podem ajudar amigos a
transformar a vontade de se encontrar em encontros reais, de forma justa para todos?"

O recorte do MVP (ADR 0002, 2026-10-29) é deliberadamente estreito: só o modo com amigos
que já se conhecem, em salas fechadas, no DF inteiro (35 RAs), adultos (18+), com três
tipos de rolê — comer/beber fora, eventos com data marcada e ao ar livre/gratuitos.
Modo Descoberta com desconhecidos, menores de idade, videogames e rolê em casa ficaram
fora (extensões futuras). O guia oficial do projeto (GUIA_OFICIAL_PROJETO.md, marco da
Semana 3, 10/11) fixou as 4 telas e os 4 campos secretos; ele é citado aqui como histórico
da definição inicial, não como estado atual — as evoluções posteriores vivem nos ADRs e
em requisitos.md v1.0.

## 2. Problema, stakeholders, riscos e métricas

Combinar um rolê entre amigos falha por coordenação, não por falta de opções: cada pessoa
tem origem, janela de horário, teto de gasto e restrições próprios, e o custo social de
expor qualquer um deles ao grupo (quem pode gastar pouco, quem mora longe, quem tem
restrição alimentar) faz as pessoas aceitarem planos ruins ou desistirem. O problema
central é, portanto, **decidir em conjunto sem expor ninguém** — e sem inventar lugares,
preços ou horários.

Stakeholders: os membros da sala (persona primária Rafaela; secundárias Cadu, Bia e
Márcio, com atenção a baixa fluência digital), o organizador da sala e, indiretamente,
os estabelecimentos/eventos da base. Os riscos guias do projeto (requisitos.md) são:
R-01 privacidade/vazamento, R-02 exclusão financeira e constrangimento, R-03 dados
inventados/alucinação, R-04 inércia e "amigo gargalo", R-05 segurança no deslocamento,
R-06 métricas de vaidade, R-07 dependência de APIs, R-08 álcool/direção e R-09 voz/foto.
Cada requisito funcional carrega seus riscos, e as seções seguintes declaram, para cada
meta, se ela foi atingida, parcial ou não provada — métrica sem denominador não é
resultado (R-06).

## 3. Requisitos e escopo do MVP

A matriz vigente é requisitos.md v1.0 (fechamento de escopo de 10/12/2026, ADR 0025),
com correções factuais de 11/12 (#138). Não há requisito Must silenciosamente ausente:
cada ID está implementado, parcial/reenquadrado, adiado por onda, ou removido.

**Implementados (seleção).** Cadastro/perfil (RF-01), sala e convites (RF-03), coleta
privada pelos 4 campos (RF-07/RF-08, grade RF-09), orçamento sigiloso no `Cofre`
(RF-11), cruzamento de janelas (RF-13), cartões com custo por pessoa (RF-15),
fundamentação na base (RF-16: 274 + 79 = 353), filtros de restrições duras (RF-17),
ranqueamento justo (RF-19), deslocamento por pessoa (RF-21), votação múltipla com
desempate e modal de confirmação (RF-25), WhatsApp/agenda (RF-27/RF-28), divisão de
gastos e Pix determinísticos (RF-32/RF-33), voz no campo de horários (RF-47, ADR 0017)
e status de preenchimento por etapa (RF-45).

**Parciais — declaração honesta, sem promover a "implementado".**

- RF-02 (consentimento/controle): consentimento granular, opt-in de feedback e expurgo
  LGPD de 30 dias existem; **exportar/apagar conta fica para a Onda 1 · P0** pós-entrega.
- RF-04 (gestão da sala): criação, participantes esperados e sair/remover/apagar sala
  (#216, ADR 0028) estão implementados; transferência do papel e configurações, adiados.
- RF-05 (pedido de rolê): equivalente no MVP é criar sala + convite; não há pedido em
  linguagem natural por qualquer membro.
- RF-30 (gastos): formulário estruturado pós-rolê + rotas REST, sem chat livre.
- RF-34: quitação implementada; lembretes adiados.
- RF-37 (avaliação): feedback livre opt-in com extração de preferências (#183), sem
  notas 1–5 por item. Por consequência, **RF-38 (aprendizado com avaliações)** está
  implementado na matriz via `usuario_log_pessoal` + Agente Pessoal, mas sua evidência é
  limitada: só alimenta o sistema quem faz o feedback opt-in, e ele não foi medido com
  usuários em abrangência.
- RF-44 (ambiente/info do local): *vibes* declaradas em segredo entram no ranqueamento;
  fotos e nível de ruído/lotação dependem de campos da base frequentemente ausentes —
  nesses casos o cartão diz "sem informação", em vez de estimar (evidência fraca nesses
  campos).

**Adiados (ADR 0025, com onda).** Onda 1: RF-24 (modo de decisão além da votação),
RF-26 (confirmação de presença pós-votação), **RF-36 (confirmar se o encontro
aconteceu)**, parte LGPD do RF-02, OTP/Google do RF-42 (reenquadrado no MVP como
e-mail+senha e convidado por link). Onda 2: RF-06 (iniciativa da IA), RF-12 (prazos e
ação padrão), RF-14 (regra de datas do organizador), RF-18 (negociação privada de
orçamento), RF-41 (notificações), RF-29. Extensões futuras: RF-20 (rolê em casa),
RF-23 (caronas), RF-22/RF-46 (GTFS real/imprevistos). **Removidos:** RF-31 (foto da nota
fiscal/OCR — a multimodalidade entregue é texto + voz) e RF-39/RF-40 (voz na conversa
inteira/resposta em voz).

**RNFs com lacuna declarada.** RNF-01 (LGPD) depende do RF-02 adiado (exportar/apagar
conta). RNF-05 (explicabilidade): clareza percebida de 70% < 80% no piloto (§9). RNF-06
(mínimo de idas ao app) depende de RF-12/RF-41, adiados — hoje o organizador dispara a
geração manual ou configura geração automática ao completar as confirmações. RNF-07
(acessibilidade, auditoria headless de 11/12, #139): contraste/teclado/toque corrigidos,
mas as 84 células `.cal-slot` da grade ficam em 28px (acima do mínimo WCAG 2.5.8, abaixo
dos 44px das demais ações, com voz/atalhos ≥ 44px para a mesma tarefa), um passo de Tab
no modal de encerramento pousa em `BODY`, e **nenhum leitor de tela real foi testado**.
RNF-09 (PWA instalável): app web responsivo entregue, **sem service worker** (auditoria
de headers, #262) — instalabilidade/offline completos não são afirmados. RNF-10
(registro para métricas): telemetria agregada existe (§10), mas sem RF-36 o ciclo
"aconteceu?" não entra no registro — a métrica é incompleta por desenho adiado.

## 4. Arquitetura do sistema

Produção (main em 11/12/2026): container único no Azure Container Apps com SPA
React 19 + TypeScript + Vite (ADR 0018) servida pelo FastAPI; grafo LangGraph
(`src/orquestracao/grafo.py`, ADRs 0015/0023) com o `Cofre` privado (RNF-02) fora do
estado do grafo; Supabase/PostgreSQL (salas, contas, despesas, métricas persistentes);
Langfuse para tracing e juízes online; `/metrics` persistente no banco (sobrevive a
*cold start* em *scale-to-zero*, ADR 0021 §5). A figura abaixo é a versão PNG existente
no repositório (`docs/entregas/semana-04/img/grafo_multiagente_relatorio.png`, gerada a
partir do SVG em `docs/arquitetura/img/grafo_multiagente.svg`; o pdflatex não inclui SVG
diretamente).

**Figura 1 — Grafo multiagente.** PNG existente no repositório:
`docs/entregas/semana-04/img/grafo_multiagente_relatorio.png` (incluída no PDF).
Fonte: elaborada pelo grupo a partir de `docs/arquitetura/img/grafo_multiagente.svg`;
mapa navegável em `docs/arquitetura/index.html`.

A fronteira determinístico × LLM é a decisão estrutural do sistema (RNF-04): cruzamento
de janelas, logística das 35 RAs, filtros, Menor Miséria, divisão de despesas e Pix são
código puro, testado e com custo zero; o LLM entra para interpretar texto livre, planejar
e selecionar candidatos da RAG, gerar a comunicação e julgar textos — sempre com fallback
determinístico. Hardening recente de produção, sem inflar escopo: voto que salva ao tocar
(#258), headers de segurança (#262) e ícone de carro (#260).

## 5. Base de conhecimento e RAG

A base vigente em runtime é **274 lugares curados 2FA + 79 equipamentos públicos oficiais
do DF = 353 locais** (fonte: `eval/baseline_drift.json` gerado em 2026-12-11 e experimento
de drift #171). A evolução é histórica e datada: 93 locais (ADR 0008, nov/2026) → 289
curados + 79 oficiais = 368 (expansão de 08/12, #128/#142) → 274 + 79 = 353 após o expurgo
de 15 eventos expirados (#171/#242; 0 eventos expirados no baseline vigente; idade mediana
137,5 dias). Citar 289/368 como estado atual seria erro — são marcos do caminho.

Curadoria em 2 fatores (ADR 0008): o lugar precisa de evidência em fonte oficial **e**
conferência em fonte secundária (ex.: TikTok com extração por LLM + geocodificação,
quarentena antes de entrar). Os 79 oficiais vêm de GDF/IBRAM/SECEC/SETUR (14 SETUR),
com gate amostral determinístico (100% úteis, 0% falso gratuito no baseline vigente).
Embeddings de 3.072 dimensões (`gemini-embedding-001`) gerados em batch (ADR 0022);
em runtime a busca vetorial é produto matricial em memória no container, com fallback
léxico automático (RNF-15). Limitação declarada: ligar `--remover-expirados-texto` no
cron exige PR separado (#171) — o expurgo vale para o pipeline, não como rotina automática
completa; e ligar/desligar a remoção de expirados é trabalho futuro, não número novo.

## 6. Sistema multiagente e fronteira determinístico × LLM

Agentes: Pessoal (por membro, determinístico no grafo, lê o perfil efetivo e o log
pessoal), Pesquisa (planeja e seleciona candidatos da RAG em voltas), Logística
(janelas, tempos e custos pelas regras), Validação (vetos duros + juiz de textos) e
Comunicação (cartões públicos, sem dados individuais). A consolidação da Comunicação e a
separação busca léxica × vetorial seguem os ADRs 0023/0024.

**Justiça — Menor Miséria (ADR 0013).** O ranking protege quem fica pior: ordena pelo pior
tempo/custo individual do grupo, não pela média. Deslocamento é estimado por Haversine
sobre os centroides das 35 RAs (`escolher_meio` mantém 75 como o critério que define o
meio de transporte usado no cálculo — não um teto de veto).

**Funil de cartões (ADR 0026, experimento de 10/12, #189).** Triagem antes da busca
(retira o que a Validação vetaria com certeza), grupo inteiro primeiro no ranking e
explicação agregada quando saem menos de 3 cartões; o fallback para o motor de regras
mantém o sigilo (RNF-02) e não atribui veto a ninguém.

**Sem teto de deslocamento (ADR 0030/#259, 11/12).** O veto de 75 min foi removido de
todos os caminhos: distância ordena, não veta. Medido antes/depois (offline, 274 lugares):
no cenário padrão o teto com Pesquisa perfeita foi de **0 → 1 cartão** (o lugar que só
caía por deslocamento); no controle, o gabarito de janela comum foi de **21 → 35 viáveis**
(+14) e o diagnóstico de aprovados de **30 → 47**. Honestidade: remover o teto não destrava
o piloto (§8) — deslocamento não era o motivo único lá; e, como o fallback só dispara com
0 cartões do grafo, uma sala pode passar de 3–4 cartões do fallback com veto para só o
1 cartão do grafo sem descarte por tempo. Trajetos longos podem aparecer como melhor
esforço do conjunto pesquisado (ex.: 122 min no padrão; 101/170 min no controle), com o
tempo visível no cartão — é ordenação, não aval.

**Fallback (#223).** Na janela cumulativa pública `/metrics` (snapshot de 11/12/2026,
17:47Z) a taxa de fallback era 55,6% (25/45, limite 30%): os 25 são o déficit legado
hidratado como `outra=25` na correção de contagem do #244, e **nenhum fallback novo foi
observado entre os snapshots pré/pós-merge (Δ = 0)**. Logo, a causa dominante
(`erro_grafo` × `sem_lugar_viavel`) era **inconclusiva** naquele snapshot — o baseline
congelado (45/20/25, causas 0/0/25) exige Δ categorizado ≥ 20 para afirmar dominância.
Não se declara causa sem esse volume.

## 7. Interface, voz/multimodal e pós-rolê

A coleta privada são os 4 campos da Tela 2 (ADR 0009), com resumo confirmável em segredo.
A voz (RF-47, ADR 0017 **aceita**) entra **só no campo de dias e horários**: Whisper
large-v3-turbo via OpenRouter com retenção zero (ZDR) por pedido, áudio só em memória,
texto transcrito editável no campo e interpretado pelas mesmas regras do texto digitado —
datas/horas nunca vêm do LLM (RNF-04). Consentimento prévio granular, cotas e descarte
do áudio são obrigatórios; o teste cego da Semana 5 mediu transcrição forte (WER 0,7%)
e leitura de fala livre fraca (4/10, com erros silenciosos) — registrado como histórico
do desenho, não como número atual de produção.

Decisão e pós-rolê: votação múltipla na Tela 3 com status por etapa sem revelar escolhas
(RF-25/RF-45), modal de confirmação de voto; plano fechado compartilhável no WhatsApp e
na agenda sem PII (RF-27/RF-28). Na Etapa 5, formulário estruturado de despesas com
divisão em `Decimal`/`Fraction` e Pix BR Code determinístico (CRC16) — sem LLM, sem foto
de nota (RF-31 removido). Feedback livre opt-in do pós-rolê alimenta o Agente Pessoal
(RF-37/RF-38, #183). O polling da votação pausa com a aba oculta e usa backoff até 32s
(#196, reteste da #219 em 11/12): 0 GETs/min com a aba oculta contra 15 GETs/min antes,
medido localmente (Chromium headless via CDP) — é economia de requisições, não métrica
de usuário.

## 8. Experimentos e avaliação

**Retrieval offline (golden vigente, `eval/baseline_drift.json`, gerado em 2026-12-11).**
Golden de 19 casos (17 do DF). Busca léxica: Recall@3 0,2353 (4/17), MRR 0,1961.
Busca vetorial online no harness do benchmark: Recall@3 **0,8824 (15/17)**, MRR 0,8235,
**fidelidade factual (RNF-03) 0,9902, alucinação 0,0%, 0 lugares inventados**, recusa
fora do DF 100%, latência p50 4,09s / p90 5,40s. É a medida do retrieval com gabarito —
**distinta da fidelidade online de cartões em produção** abaixo; as duas não se
substituem. (O headline histórico de 20 casos de 08/12 pertence à base pré-expurgo e não
é citado como estado atual.)

**Fidelidade online formal v3 (#188, 11/12/2026, somente leitura no Langfuse).** Com a
correção em produção (rubrica `fidelidade_rag` v2 ancorada + span público com 4 campos
novos em 29/29 cartões), a amostra controlada — 10 salas **desenhadas favoráveis** —
teve **média 0,6944 (n = 9 com score; mediana 0,65; mín. 0,45; máx. 0,98; 2/9 ≥ 0,90)**.
Uma sala (1/10) ficou sem score porque a generation do juiz abortou por timeout.
**Aceite não provado:** nenhuma sala orgânica enriquecida existia até a consulta
(n = 0) — o número descreve o teto em cenário favorável, não o uso real. O diagnóstico
prévio (#188, 11/12) havia mostrado que o input do juiz chegava completo, mas sem o
pedido (minimização RNF-02), e que os cartões não contradiziam a base nos campos
estruturados — a rubrica sem âncoras era compatível com o teto observado; a correção
(rubrica v2 + campos no span) é um antes/depois de sistema inteiro, não efeito isolado.
Privacidade online: 1 zero em 10 (`privacidade_rnf02 = 0,0` num trace) contra 0/11 no
pré-correção incluído — **inconclusivo**: não se absolve nem se declara regressão sem
auditoria de conteúdo. SLA amostral pós-correção: média 28,1s (n = 9, máx. 41,8s) —
sinal descritivo em cenário favorável, não prova de SLO. Contexto de SLA: a suíte E2E de
08/12/2026 (5 rodadas reais) mediu p50 39,158s / p90 44,911s / máx. 45,070s (meta
RNF-14 ≤ 60s), após otimização que tirou o p90 de 81,651s do baseline.

**Funil do piloto (#207, 11/12/2026).** Reprocessando R1/R2 em 4 combinações
(antes/depois × só curados/curada + oficiais), o **teto foi 0 nas 4 combinações** —
nem com Pesquisa perfeita — e o grafo offline também 0. O gargalo é anterior à busca:
orçamento reconstruído (consumo + transporte individual contra o teto de cada perfil
salvo) veta 100% dos lugares na R1, inclusive oficiais gratuitos; na R2 soma-se a
restrição declarada (~96% dos lugares). Resgatáveis em outra janela: **2, só na R1 com
oficiais, e 0 com o grupo inteiro** (teto qualquer-janela = 2 < 3). **M1 cumprida pela
segunda via:** explicação acionável registrada (incompatibilidade teto × consumo +
deslocamento, sem atribuir nada a ninguém), não por ≥ 3 cartões. O "0" não contradiz o
1 cartão da R1 em produção: o diagnóstico usa perfis salvos reconstruídos (sem Agente
Pessoal/log pessoal) e os 3 confirmados, enquanto o runtime viu o perfil efetivo e o
conjunto presente (2 de 3) — a comparação antes/depois vale, o absoluto não reproduz o
histórico literal.

**Drift.** O baseline vigente (acima) congela conhecimento e retrieval com limiares:
0 eventos expirados, idade mediana 137,5 dias (limite 270), gates da base aberta
100%/0%. O detector (`eval/checar_drift.py`) roda em batch/semanal (ADR 0022); queda de
Recall@3 > 0,10 ou fidelidade < 0,95 no harness online dispara investigação — a fidelidade
online de produção (§ acima) é outro instrumento, com outro veredito.

## 9. Validação com usuários reais (piloto)

Piloto em produção (Azure), protocolo fixado antes da coleta (experimento de 09/12/2026,
coleta em 10/12/2026): **n = 6 pessoas de fora da equipe, 2 rodadas de 3**, com vontade
real de sair. Cada pessoa vale ~17 pontos percentuais — tudo aqui é descritivo.

- **Tempo de geração (RNF-14):** 29s (R1) e 27s (R2) pelo cronômetro; meta ≤ 60s atingida.
  Tempo total 4:37 e 9:46, majoritariamente coleta.
- **Cartões:** R1 = 1 cartão do grafo; R2 = 0 do grafo → motor de regras. "Só deu uma
  opção" foi a crítica registrada.
- **Compreensão objetiva:** 12/12 respostas (custo e tempo do cartão escolhido) certas —
  meta de 80% atingida. **Clareza percebida: 70%** (21/30) — não atingida; o item fraco
  é "entendi por que cada lugar foi sugerido" (50%).
- **Privacidade percebida: 44%** (8/18) — não atingida, **apesar de 0 vazamentos**
  objetivos nas telas e `privacidade_rnf02 = 1` nas duas rodadas: o app guarda o segredo,
  mas não convence. **Satisfação: 75%** (9/12) — não atingida (meta 80%); justiça
  percebida 50%.
- **Voz (RF-47): 0 usos** — 4/6 não viram a opção, 2/6 preferiram digitar. Sem dados de
  M2 em produção; a evidência de voz continua sendo a da Semana 5 (§7).
- Custo das 2 rodadas no Langfuse: US$ 0,019 no total (14 chamadas LLM, 0 erros).

A anomalia "R1 com 2 membros no grafo × 3 confirmações anotadas" foi concluída como
**erro de anotação da coleta** (#202): a 3ª pessoa só entrou na sala 63s depois do início
do grafo, pelos carimbos do servidor — nenhum bug de contagem. Limitações do piloto:
amostra de conveniência, facilitador da equipe (1 dica pontual registrada), divisão de
questionário R1/R2 aproximada por horário, versão reconstruída do registro de deploy.

## 10. LLMOps, observabilidade e custo

Serving híbrido (ADR 0021, 2026-12-08): batch para conhecimento (coleta 2FA, embeddings,
drift, gates) e online para salas (busca em memória, grafo, finanças). Custo projetado
no ADR (câmbio R$ 5,80/US$): inferência de referência **US$ 0,0030 por rolê**; TCO mensal
estimado de US$ 0,30 (100 rolês) a US$ 3,00 (1.000, modo econômico *scale-to-zero*) e
US$ 126,00 (10.000 rolês) — projeção com data e premissas, não medição. Medido: piloto
US$ 0,019 em 2 salas; amostra controlada v3, Δ `/metrics` de US$ 0,025718 em 10 gerações
(~US$ 0,00257/geração, só app) e juiz v2 custando US$ 0,012902 em 10 execuções
(9 com custo, ~US$ 0,00143 cada). O perfil de custo por etapa (#190, 11/12) reconcilia os
denominadores: quem pesa é Pesquisa (planejar+selecionar por volta) e o juiz; Pessoal é
determinístico (US$ 0) e embeddings são centavos de centavo por consulta. Sem
precificação do workspace por etapa, nenhum número único de "custo por geração" é
afirmado sem denominador.

Observabilidade sem PII (RNF-02/RNF-10): spans explícitos no Langfuse (15 observações
por sala), avaliadores online (`fidelidade_rag`, `privacidade_rnf02`,
`clareza_tom_cartoes`), `/metrics` persistente com SLIs/SLOs declarando janela e
amostras, e monitoramento agendado compatível com *scale-to-zero* (ADR 0021 §5). O alerta
`taxa_fallback_multiagente` seguia aberto na janela cumulativa legada (§6) — risco de
observabilidade (janela que não distingue legado de presente), mitigado pelo fato de o
fallback entregar sugestões (0/45 sem sugestões no snapshot de 11/12).

## 11. Segurança, privacidade e LGPD

O `Cofre` (RNF-02) guarda origem e teto de cada participante fora do estado do grafo e
fora dos spans públicos; agentes veem só os dados do próprio membro e repassam ao grupo
apenas restrições agregadas sem identificação (`motivo_sem_sugestoes`). Testes adversariais
e a bateria E2E de 08/12 registraram 0 vazamentos nos cartões públicos; o piloto conferiu
0 vazamentos em tela e `privacidade_rnf02 = 1` nas duas rodadas. LGPD: finalidade e
consentimento granular (voz, feedback opt-in), minimização (região/bairro, nunca endereço
preciso; áudio descartado após transcrever; logs sem PII), expurgo de salas em 30 dias e
de sessões em 7 dias, RLS no Supabase (`usuario_log_pessoal`, ADR 0027), sair/remover/
apagar sala com bloqueios sem vazar dados (ADR 0028), rate-limits (cadastro, login, voz)
e guarda de conexão por host. **Limite principal:** exportar/apagar a própria conta segue
**Onda 1 · P0** (RF-02/RNF-01) — a conformidade plena do art. 18 da LGPD não é afirmada
como entregue. A tensão privacidade × coordenação do RF-45 (mostrar quem já preencheu/
votou por nome, sem expor escolhas) está implementada (#217), mas segue **decisão de
produto pendente do grupo**.

## 12. Limitações e trabalhos futuros

1. **Fidelidade online não provada** (0,6944, n = 9 controlada favorável; orgânicas
   enriquecidas n = 0): exige nova coleta orgânica e tratamento do timeout do juiz
   (1/10 sem score) antes de qualquer afirmação sobre uso real.
2. **Funil do piloto:** teto 0 reconstruído e explicação acionável, sem ≥ 3 cartões;
   H1 (janela travada) reabre só condicionalmente para R1 com oficiais (2 resgatáveis,
   0 com todos). A exibição da explicação na interface real é pendência de conferência.
3. **Fallback:** causa dominante inconclusiva na janela legada; decidir reset/segmentação
   da janela cumulativa e observar Δ categorizado ≥ 20 (critério do #223).
4. **Sem teto de deslocamento:** estimador de transporte público não calibrado contra
   fonte externa (H2 aberta); GTFS real é extensão futura — trajetos longos podem ser
   entregues como melhor esforço visível.
5. **Piloto pequeno** (n = 6, conveniência): clareza/privacidade/satisfação abaixo da
   meta e voz invisível (0 usos) pedem rodada externa pós-deploy, com sigilo comunicado
   na interface (privacidade percebida 44% com 0 vazamentos).
6. **Matriz de requisitos:** RF-02/RNF-01 (exportar/apagar conta, Onda 1 · P0), RF-36 e
   RNF-10 incompleto, RF-12/RF-41 (prazos/notificações, Onda 2) — ver §3. Acessibilidade
   sem leitor de tela testado e PWA sem service worker (RNF-07/RNF-09).
7. **Operação:** `--remover-expirados-texto` no cron (PR separado, #171), precificação
   Langfuse por etapa (#190), republicação do mapa público de arquitetura (#237).

## 13. Considerações finais

O MVP entregue resolve o problema que importava — decidir um rolê justo sem expor
ninguém — com a fronteira certa: contas, justiça e dinheiro em código determinístico;
LLM só onde há linguagem. A base real e o retrieval vetorial sustentam fidelidade
factual alta no harness com gabarito (0,9902 offline; 0 alucinações), o sigilo objetivo
(RNF-02) se sustentou em teste adversarial, E2E e piloto, e o custo por rolê medido
permanece na casa de milésimos de dólar. O que o relatório não esconde: a fidelidade dos
cartões em produção ainda não bateu a própria meta (0,6944 contra 0,90; aceite não
provado), o funil entrega explicação em vez de cartões nas salas do piloto, a causa do
fallback segue inconclusiva na janela disponível, e a confiança do usuário no sigilo
(44%) está atrás do sigilo real (0 vazamentos). Cada uma dessas dívidas tem dono, critério
de parada e próximo experimento registrados — é esse o estado honesto da entrega.

## Referências

ABNT (formato simples, como nos relatórios semanais).

- BRASIL. Lei nº 13.709, de 14 de agosto de 2018 (LGPD). Diário Oficial da União, 2018.
- GRUPO 07 (UnB/Eldorado). Requisitos do MVP v1.0 (`docs/produto/requisitos.md`, 2026-12-10); ADRs 0002 (2026-10-29), 0008 (2026-11-10), 0013 (2026-11-12), 0015 (2026-11-17), 0017 (2026-11-24), 0021 (2026-12-08), 0025 (2026-12-10), 0026 (2026-12-10) e 0030 (2026-12-11), em `docs/decisoes/`.
- GRUPO 07. Experimentos: avaliação consolidada e E2E/SLA (2026-12-08); validação com usuários (coleta 2026-12-10, #137/#202); rendimento de cartões (2026-12-10, #189); diagnóstico do funil do piloto (2026-12-11, #207); re-medição formal v3 da fidelidade (2026-12-11, #188); observação do fallback (2026-12-11, #223); sem teto de deslocamento (2026-12-11, #259); perfil de custo (2026-12-11, #190); polimento de acessibilidade (2026-12-11, #139); polling (2026-12-11, #196), em `docs/experimentos/`.
- GRUPO 07. `eval/baseline_drift.json` (gerado em 2026-12-11): baseline de drift — golden 19 casos, retrieval offline/online e conhecimento 274 + 79.
- RADFORD, A. et al. Robust speech recognition via large-scale weak supervision. ICML, 2023 (Whisper).
- Repositório: https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2 (código, dados e evidências citados).

## Reprodução

```bash
# PDF (desta pasta): 2–3 passes do pdflatex ou latexmk
latexmk -pdf RELATORIO_TECNICO_FINAL.tex
# Testes citados
ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false pytest -q tests
```
