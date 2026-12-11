# Requisitos do MVP: Orquestrador de Rolês

- **Versão:** 1.0 (fechamento do MVP), 2026-12-10 (conferência produto × requisitos e decisões do [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md) na seção [Mudanças da v1.0](#mudanças-da-v10)); 0.5, 2026-11-24 (voz no campo de horários); 0.4, 2026-11-10 ([guia oficial](../../GUIA_OFICIAL_PROJETO.md))
- **Status:** consolidado para entrega do MVP (Issue #198 / Relatório Técnico Final #138). Nenhum requisito `Must` fica silenciosamente ausente: cada item está explicitamente marcado como implementado, parcial/reenquadrado, adiado com onda de priorização ou formalmente removido (sem reutilizar IDs).
- **Base:** [visão do produto](visao.md) · recorte do MVP no [ADR 0002](../decisoes/0002-recorte-do-mvp.md) · canal no [ADR 0003](../decisoes/0003-canal-app-web.md) · fechamento do escopo no [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)

## Mudanças da v1.0

Fechamento formal de escopo do MVP após auditoria produto × requisitos (10/12/2026, Issue #198, [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):

- **Status explícito na tabela resumo (Seção 4):** todos os 47 RFs agora trazem o status oficial da entrega (`Implementado`, `Parcial`, `Reenquadrado`, `Adiado` ou `Removido`), preservando 100% dos IDs originais.
- **Reenquadrados / consolidados no MVP:** **RF-42** mantém e-mail + senha (ADR 0019 + baseline OWASP na Issue #195) somado ao acesso convidado sem conta (`X-Token`), adiando OTP/Google OAuth para a Onda 1; **RF-45** consolida a exibição do status de preenchimento por nome na Tela 3 sem expor conteúdo dos 4 campos; **RF-47** (voz no campo de horários, ADR 0017 aceita) confirmado como entregue; **RF-05**, **RF-30** e **RF-37** marcados como **Parcial** explicitando a equivalência estruturada entregue no MVP (criação de sala + convite, formulário de despesas Pós-Rolê e feedback livre opt-in do Agente Pessoal).
- **Adiados para backlog pós-entrega:** **RF-02** (parcela de exportação de dados e exclusão autônoma de conta — **Onda 1 · P0 LGPD**); **RF-26**, **RF-36** e **RF-24** (**Onda 1 · P1**); **RF-18**, **RF-14**, **RF-12**, **RF-41** e **RF-06** (**Onda 2 · P2**).
- **Removido formalmente do MVP:** **RF-31** (foto da nota fiscal / OCR) — multimodalidade entregue é texto + voz (`RF-47`); divisão pós-rolê opera por lançamento determinístico de gastos + Pix BR Code (#133/#134).
- **Seção 6 reconciliada:** questões 3 (Menor Miséria, ADR 0013) e 5 (visibilidade de votos/dívidas, #133) fechadas como implementadas; questões 1, 2, 6 (`RF-23`), 7 (`RF-20`), 8 (GTFS real) e 9 (`RF-46`) formalmente adiadas para extensões pós-MVP.

## Correções factuais de 11/12/2026 (#138)

Preparação documental do relatório final — só fato desatualizado, sem mudar status sem evidência no código:

- **RF-04:** sair/remover/apagar sala (#216, [ADR 0028](../decisoes/0028-sair-remover-e-apagar-sala.md)) registrados no resumo e no corpo; status segue **Parcial** porque transferência/configs continuam adiadas (ADR 0025).
- **RF-25:** modal de confirmação de voto (#220) registrado no resumo e no corpo; status segue **Implementado**.
- **RF-16/contagens:** runtime atual **274 + 79 = 353** após o expurgo #171/#242; menções a 289 ficam como total pré-expurgo (evolução registrada, sem reescrever história).
- **RF-45:** contradição entre a nota v0.4 (“fica para o grupo decidir”) e o status Implementado eliminada por nota de estado em 11/12 (etapa/`votou` por nome visíveis, escolhas privadas — ADR 0025 + #217); a tensão privacidade × coordenação fica registrada como **decisão de produto pendente do grupo**, sem decidir comportamento novo.

## Mudanças da v0.5

Proposta, depende do acordo do grupo sobre o [ADR 0017](../decisoes/0017-voz-no-campo-de-horarios.md).

- **RF-47 (novo):** voz só no campo de dias e horários da Tela 2. O RF-39 (voz em toda conversa) e o RF-40 (resposta em voz) continuam removidos.
- **Cenário de foto ilegível (RF-31) e lançamento de gasto (RF-30):** citavam voz, que não existe nesses pontos; ficam só com texto.
- **RF-02, RNF-01, RNF-07, RNF-12 e RNF-15:** "voz" passa a significar o RF-47.

## Mudanças da v0.4

O grupo fechou em 10/11 o [guia oficial](../../GUIA_OFICIAL_PROJETO.md), que passa a ser a fonte da verdade sobre o app. Nesta versão, só o que ele mudou nos requisitos; a revisão completa continua pendente.

- **Voz removida:** RF-39 e RF-40 ficam marcados como removidos ([ADR 0009](../decisoes/0009-entrada-pelos-4-campos-de-texto.md)). A multimodalidade da semana 5 é a foto da nota fiscal (RF-31).
- **4 campos de texto no lugar da conversa privada:** a coleta do RF-07 e do RF-08 (e o orçamento do RF-11) acontece na Tela 2, em 4 campos secretos (de onde sai, dias e horários, teto em R$, o que quer fazer e como vai), com resumo para confirmar ([ADR 0009](../decisoes/0009-entrada-pelos-4-campos-de-texto.md)).
- **Base oficial de 93 lugares** ([ADR 0008](../decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md)): o RF-16 passa a valer sobre ela.
- **Votação múltipla (RF-25)** e **3 a 4 cartões** de sugestão no lugar de 2 ou 3 planos (RF-15).
- **Status de preenchimento (RF-45):** o painel do guia mostra quem já preencheu ("Já preencheu" ou "Falta preencher"), o que contraria o "sem mostrar quem ainda não respondeu" do RF-45. Fica para o grupo decidir. **Estado em 11/12/2026 (#138):** o comportamento implementado e documentado ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md) + #217) exibe etapa e `votou` por nome, com escolhas privadas; a contradição factual acima fica eliminada por esta nota, mas a tensão privacidade × coordenação segue **decisão de produto pendente do grupo** — nenhuma decisão de comportamento novo é tomada aqui.

## Como ler

- **IDs fixos.** RF-NN são funcionais e RNF-NN são não funcionais. Um ID nunca é reaproveitado: requisito que sai fica marcado como *removido*.
- **Prioridade provisória (MoSCoW):** **Must** (sem isso o MVP não resolve o problema), **Should** (importante, entra se couber nas 7 semanas), **Could** (desejável). O que está fora do MVP fica em [Extensões futuras](#7-extensões-futuras).
- **Notação (estilo OpenSpec):** cada requisito tem um enunciado com **DEVE** e cenários **QUANDO / ENTÃO**, que servem de critério de aceitação e, depois, de casos de teste.
- **Rastreabilidade:** a coluna Persona (só na tabela de RF) usa as personas da equipe (Rafaela, primária; Cadu, Bia e Márcio, secundárias). A coluna Riscos usa os IDs da guia Riscos do documento da equipe (lista em [Riscos referenciados](#riscos-referenciados)). A coluna Métrica fica em branco até o plano de métricas de sucesso ser fechado.
- **Documento final:** entra só o que é Must, agrupado por capacidade (ver [seção 4.12](#412-agrupamento-para-o-documento-final)). Esta lista completa fica no repositório.

## 1. Escopo do MVP

**Dentro**

- Organização de rolês entre amigos que já se conhecem, em salas de 2 a 20 pessoas.
- App web, pensado primeiro para o celular, com exportação do plano fechado para o WhatsApp e para a agenda (`RF-27` e `RF-28`).
- Distrito Federal inteiro (35 RAs); adultos (18+) de qualquer idade.
- Três tipos de rolê no MVP: comer e beber fora, eventos com data marcada e ao ar livre/gratuitos (`RF-20`, rolê em casa, formalmente adiado no [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
- Entrada por texto nos 4 campos secretos da Tela 2 e por voz no campo de dias e horários (`RF-47`, [ADR 0017](../decisoes/0017-voz-no-campo-de-horarios.md)). A foto da nota fiscal (`RF-31`) foi removida formalmente do escopo do MVP ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).

**Fora** (ver [Extensões futuras](#7-extensões-futuras))

- Modo Descoberta, videogames e plano B online, versão para menores de idade.

## 2. Glossário

| Termo | Significado |
|---|---|
| Sala | Grupo fixo de amigos no app (2 a 20 membros), com um chat do grupo |
| Organizador | Quem criou a sala, com papel transferível. Configura o modo de decisão, a regra de preferência de datas, os prazos de resposta e a iniciativa da IA |
| Rolê | Um encontro em organização dentro de uma sala, do pedido até a avaliação |
| Participante | Membro da sala convidado para um rolê específico |
| Conversa privada | Chat individual entre um participante e a IA. O que é dito ali não aparece para os outros |
| Plano | Proposta completa de rolê: o quê, onde, quando, como cada um chega e volta, e custo estimado por pessoa |
| Restrição dura | Condição que elimina um plano: orçamento, disponibilidade, horário de funcionamento, restrições declaradas e, quando houver caronas, a capacidade dos carros |
| Janela | Intervalo de data e hora em que os participantes estão livres |
| Prazo de resposta | Tempo que a IA espera por uma resposta antes de seguir com uma ação padrão (o organizador pode ajustar; valores padrão em aberto) |
| Gasto | Valor pago por um participante durante o rolê e dividido com os outros |
| Saldo | O que cada membro deve ou tem a receber na sala, somando os rolês |

## 3. Fluxo principal

1. Um membro cria a sala e convida os amigos por link. Quem criou vira organizador.
2. Um membro pede um rolê ("bora sair sábado?"), ou a IA sugere um quando a sala passa um tempo sem se encontrar.
3. A IA conversa em particular com cada participante: disponibilidade, preferências, orçamento, ponto de partida e transporte.
4. A IA cruza as janelas, aplica a regra de preferência de datas do organizador e busca lugares e eventos na base de conhecimento.
5. A IA descarta planos que violam restrições duras. Se o orçamento de alguém travar as opções, pergunta em particular se a pessoa pode flexibilizar.
6. A IA apresenta 2 ou 3 planos ranqueados por justiça, com prós, contras e custo por pessoa.
7. O grupo vota, ou o organizador decide, conforme o modo da sala. Os participantes confirmam presença.
8. O plano fechado é compartilhado no WhatsApp e exportado para a agenda. A IA lembra cada um do horário de saída.
9. Depois do rolê, a IA pergunta se alguém pagou algo para rachar, divide os gastos, envia o Pix de quem pagou e lembra quem deve.
10. A IA pergunta se o encontro aconteceu e oferece uma avaliação opcional por item, que alimenta os próximos planos.

## 4. Requisitos funcionais

### Resumo

| ID | Requisito | Prioridade | Status (v1.0) | Riscos | Persona | Métrica |
|---|---|---|---|---|---|---|
| RF-01 | Cadastro e perfil | Must | Implementado | R-01 | Todas | |
| RF-02 | Consentimento e controle dos dados | Must | Parcial (exportar/apagar conta: Onda 1 · P0) | R-01, R-09 | Márcio, Cadu | |
| RF-03 | Sala e convites (2 a 20 membros) | Must | Implementado | | Rafaela | |
| RF-04 | Gestão da sala pelo organizador | Must | Parcial (criação, esperado, fechamento, sair/remover/apagar #216; transferência/configs: Onda 2) | | Rafaela | |
| RF-05 | Pedido de rolê por qualquer membro | Must | Parcial (equivalente no MVP: criação de sala + convite; sem pedido em linguagem natural) | | Rafaela | |
| RF-06 | Iniciativa da IA | Must | Adiado (Onda 2 · P2 — ADR 0025) | R-04 | Rafaela | |
| RF-07 | Conversa privada com cada participante | Must | Implementado (4 campos secretos, ADR 0009) | R-01 | Cadu, Rafaela | |
| RF-08 | Disponibilidade por conversa livre | Must | Implementado (regras + fallback LLM) | | Cadu, Márcio | |
| RF-09 | Disponibilidade por grade de horários | Should | Implementado (`ScheduleGrid`) | | Cadu, Márcio | |
| RF-10 | Disponibilidade pelo Google Agenda | Could | Adiado (extensão futura) | R-01 | | |
| RF-11 | Orçamento sigiloso | Must | Implementado (`Cofre` privado, RNF-02) | R-01, R-02 | Cadu, Rafaela | |
| RF-12 | Prazo de resposta e ação padrão | Must | Adiado (Onda 2 · P2 — ADR 0025) | R-04 | Rafaela | |
| RF-13 | Cruzamento de disponibilidades | Must | Implementado (`janelas.cruzar`) | | Cadu, Rafaela | |
| RF-14 | Regra de preferência de datas do organizador | Must | Adiado (Onda 2 · P2 — ADR 0025) | | Rafaela | |
| RF-15 | Planos completos com custo por pessoa | Must | Implementado (3–4 cartões + `meu_custo_e_tempo`) | R-03 | Rafaela, Cadu | |
| RF-16 | Fundamentação na base de conhecimento | Must | Implementado (274 2FA + 79 oficiais DF) | R-03 | Rafaela | |
| RF-17 | Filtro de restrições duras | Must | Implementado (Agente 3 + motor determinístico) | R-02 | Cadu, Bia | |
| RF-18 | Negociação privada de orçamento | Must | Adiado (Onda 2 · P2 — ADR 0025) | R-02 | Cadu | |
| RF-19 | Ranqueamento justo e explicação | Must | Implementado (Menor Miséria, ADR 0013) | R-02 | Cadu | |
| RF-20 | Rolê em casa de alguém | Should | Adiado (extensão futura — ADR 0025) | | Márcio | |
| RF-21 | Deslocamento por pessoa | Must | Implementado (35 RAs Haversine, ADR 0013; GTFS adiado) | R-05 | Cadu | |
| RF-22 | Aviso de volta para casa | Should | Adiado (extensão futura / GTFS — ADR 0025) | R-05 | Cadu, Rafaela | |
| RF-23 | Caronas otimizadas | Should | Adiado (extensão futura — ADR 0025) | R-05 | Rafaela, Márcio | |
| RF-24 | Modo de decisão da sala | Must | Adiado (Onda 1 · P1 — ADR 0025; votação ativa) | | Rafaela | |
| RF-25 | Votação | Must | Implementado (votação múltipla + desempate por justiça + modal de confirmação #220) | | Rafaela, Márcio | |
| RF-26 | Confirmação de presença | Must | Adiado (Onda 1 · P1 — ADR 0025) | | Cadu, Bia | |
| RF-27 | Compartilhar no WhatsApp | Should | Implementado (resumo sem PII na Tela 4) | R-01 | Márcio | |
| RF-28 | Adicionar à agenda | Should | Implementado (`link_agenda` na Tela 4) | | Cadu | |
| RF-29 | Lembretes antes do encontro | Should | Adiado (Onda 2, acoplado ao RF-41) | | Márcio | |
| RF-30 | Lançamento de gastos no chat | Must | Parcial (equivalente no MVP: formulário estruturado Pós-Rolê, #133/#134; sem chat livre) | | Rafaela | |
| RF-31 | ~~Lançamento por foto da nota fiscal~~ (removido na v1.0) | — | Removido do MVP (ADR 0025) | R-09 | | |
| RF-32 | Divisão dos gastos | Must | Implementado (`Decimal`/`Fraction`, #133) | R-02 | Cadu | |
| RF-33 | Código Pix de quem pagou | Should | Implementado (BR Code CRC16 determinístico, #133) | R-01 | Rafaela | |
| RF-34 | Quitação e lembretes discretos | Should | Parcial (quitação implementada; lembretes na Onda 2) | R-02 | Rafaela | |
| RF-35 | Saldo entre rolês | Could | Adiado (extensão futura) | | | |
| RF-36 | Confirmação de que o encontro aconteceu | Must | Adiado (Onda 1 · P1 — ADR 0025) | R-06 | | |
| RF-37 | Avaliação opcional por item | Should | Parcial (feedback livre opt-in pós-rolê, #183; sem notas 1–5 por item nem checagem aberto/preço) | | Rafaela | |
| RF-38 | Aprendizado com as avaliações | Should | Implementado (`usuario_log_pessoal` + Agente Pessoal, #183) | | | |
| RF-39 | ~~Entrada por voz~~ (removido na v0.4) | — | Removido (v0.4, ADR 0009) | R-09 | Márcio | |
| RF-40 | ~~Resposta em voz~~ (removido na v0.4) | — | Removido (v0.4, ADR 0009) | R-09 | Márcio | |
| RF-47 | Voz no campo de dias e horários (v0.5) | Should | Implementado (Whisper via OpenRouter ZDR, ADR 0017) | R-09 | Márcio | |
| RF-41 | Notificações agrupadas | Must | Adiado (Onda 2 · P2 — ADR 0025) | R-04 | Márcio, Rafaela | |
| RF-42 | Login sem senha | Must | Reenquadrado no MVP (senha + convidado; OTP/Google: Onda 1 · P1 — ADR 0025) | R-01 | Márcio | |
| RF-43 | Disponibilidade recorrente | Should | Adiado (extensão futura) | | Cadu | |
| RF-44 | Preferências de ambiente e informações do local | Should | Implementado (vibes + dados públicos sem PII) | R-01 | Bia | |
| RF-45 | Status de preenchimento | Should | Implementado (alinhado ao guia oficial — ADR 0025) | R-04 | Rafaela | |
| RF-46 | Imprevistos no dia do rolê | Could | Adiado (extensão futura — ADR 0025) | R-05 | Cadu, Bia | |

### 4.1 Conta e sala

#### RF-01 · Cadastro e perfil (Must)

O sistema DEVE permitir criar uma conta e um perfil com nome de exibição, região de partida (região administrativa, bairro ou ponto de referência, sem exigir endereço), meios de transporte que a pessoa usa, tipos de rolê preferidos, restrições alimentares e de acessibilidade e, opcionalmente, um orçamento padrão sigiloso.

**Cenário: menor de idade**
- **QUANDO** a pessoa informa idade abaixo de 18 anos
- **ENTÃO** o cadastro é recusado com uma explicação, e os dados informados não são guardados

**Cenário: perfil incompleto**
- **QUANDO** a pessoa pula os campos opcionais
- **ENTÃO** ela consegue entrar em salas, e a IA pergunta o que faltar na conversa privada do primeiro rolê

#### RF-02 · Consentimento e controle dos dados (Must — Parcial no MVP; exportar/apagar conta na Onda 1 · P0)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** consentimento granular de voz (`X-Consentimento-Voz`), opt-in explícito no pós-rolê (#183/#194) e expurgo automático LGPD de 30 dias (#131) estão implementados. As rotas de exportação dos próprios dados e exclusão autônoma da conta ficam priorizadas como **Onda 1 · P0 pós-entrega** (conformidade plena com o art. 18 da LGPD).

O sistema DEVE pedir consentimento separado para cada finalidade sensível (localização, agenda, voz, foto da nota fiscal, chave Pix) e permitir que a pessoa veja, corrija, exporte e apague os próprios dados e a conta.

**Cenário: revogação**
- **QUANDO** a pessoa desconecta a agenda
- **ENTÃO** a conexão é removida e os horários importados são apagados

**Cenário: exclusão da conta**
- **QUANDO** a pessoa pede para apagar a conta
- **ENTÃO** o app avisa se há saldos em aberto e, depois da confirmação, remove os dados pessoais; nos rolês passados ela aparece como "ex-membro"

#### RF-03 · Sala e convites (Must)

O sistema DEVE permitir que qualquer usuário crie uma sala, da qual passa a ser o organizador, e convide amigos por um link compartilhável. Uma sala tem no máximo 20 membros e precisa de pelo menos 2 para iniciar um rolê.

**Cenário: sala cheia**
- **QUANDO** uma 21ª pessoa abre o link de convite
- **ENTÃO** a entrada é recusada com uma explicação, e o organizador é avisado

**Cenário: sala com uma pessoa só**
- **QUANDO** a sala tem só 1 membro
- **ENTÃO** não é possível iniciar um rolê, e o app sugere convidar alguém

#### RF-04 · Gestão da sala (Must)

> **Atualização 11/12/2026 (#138, #216):** sair da sala (token próprio), remover participante (organizador) e apagar a sala (organizador) estão implementados, com confirmação em modal (`ConfirmDialog`), rate-limit dedicado e bloqueios 409 sem vazar dados privados — [ADR 0028](../decisoes/0028-sair-remover-e-apagar-sala.md) (PR #236). O status geral segue **Parcial**: transferência do papel e configurações (RF-24, RF-14, RF-12, RF-06) continuam adiadas ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).

O sistema DEVE permitir que o organizador transfira o papel para outro membro, remova membros e configure a sala: modo de decisão (RF-24), regra de preferência de datas (RF-14), prazos de resposta (RF-12) e iniciativa da IA (RF-06). Qualquer membro pode sair da sala.

**Cenário: organizador sai**
- **QUANDO** o organizador tenta sair sem transferir o papel
- **ENTÃO** o app pede que ele escolha um sucessor; se ele não escolher, o papel passa ao membro mais antigo

#### RF-42 · Login sem senha (Must — Reenquadrado no MVP; OTP/Google adiado para Onda 1 · P1)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** no MVP, a entrada sem fricção ocorre como **convidado sem conta por link/token (`X-Token`)**, enquanto contas persistentes usam **e-mail + senha** ([ADR 0019](../decisoes/0019-persistencia-de-contas-e-sessoes.md), endurecimento OWASP PBKDF2 na Issue #195). Login sem senha (OTP por e-mail / Google OAuth) fica adiado para a **Onda 1 · P1 pós-entrega**.

O sistema DEVE permitir entrar sem criar senha, com um código de uso único enviado ao telefone ou ao e-mail, ou com uma conta Google. O método do MVP está em aberto, porque SMS e WhatsApp têm custo.

**Cenário: primeiro acesso pelo convite**
- **QUANDO** alguém abre o link de convite sem ter conta
- **ENTÃO** entra informando só o telefone ou o e-mail e o código recebido, e cai direto na sala

**Cenário: código expirado**
- **QUANDO** o código passa da validade
- **ENTÃO** o app oferece reenviar com um toque

### 4.2 Início do rolê

#### RF-05 · Pedido de rolê (Must — Parcial / equivalente no MVP)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** no MVP, o início de um rolê ocorre via criação de sala pelo organizador e entrada dos participantes por link de convite (`RF-03`); não há endpoint de pedido em linguagem natural por qualquer membro.

O sistema DEVE permitir que qualquer membro peça um rolê em linguagem natural, por texto ou voz, indicando, se quiser, o período, o tipo de rolê e quem convidar (por padrão, a sala toda). Um rolê precisa de pelo menos 2 participantes.

**Cenário: pedido vago**
- **QUANDO** alguém escreve "bora sair semana que vem?"
- **ENTÃO** a IA abre o rolê para a sala toda, com a próxima semana como período, e inicia as conversas privadas

**Cenário: parte da sala**
- **QUANDO** o pedido cita só alguns membros
- **ENTÃO** apenas eles recebem o convite para aquele rolê

#### RF-06 · Iniciativa da IA (Must — Adiado: Onda 2 · P2)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** adiado para a **Onda 2 · P2 pós-entrega**; depende de salas fixas recorrentes, worker agendado fora do *scale-to-zero* e canal de notificações (`RF-41`).

O sistema DEVE sugerir um rolê no chat da sala quando ela passar um período configurável sem encontro realizado, respeitando um limite de frequência. O organizador pode ajustar o período ou desligar a iniciativa.

**Cenário: sala parada**
- **QUANDO** a sala ultrapassa o período sem rolê realizado
- **ENTÃO** a IA posta uma sugestão ("faz 3 semanas que vocês não se veem, querem que eu organize algo?"), e o rolê começa quando qualquer membro aceita

**Cenário: ninguém responde**
- **QUANDO** a sugestão fica sem resposta até o prazo
- **ENTÃO** a IA não insiste até o próximo período

### 4.3 Conversa privada e disponibilidade

#### RF-07 · Conversa privada com cada participante (Must)

> **v0.4:** no app, a coleta privada é feita pelos 4 campos secretos da Tela 2, com resumo para confirmar ([ADR 0009](../decisoes/0009-entrada-pelos-4-campos-de-texto.md)).

O sistema DEVE abrir uma conversa privada entre a IA e cada participante do rolê para coletar disponibilidade, preferências para aquele rolê, orçamento, ponto de partida e meio de transporte, reaproveitando o que já está no perfil e perguntando só o que falta.

**Cenário: dados já no perfil**
- **QUANDO** o participante já tem transporte e orçamento padrão no perfil
- **ENTÃO** a IA só pede confirmação ("vai de ônibus e gasta até R$ 60, como sempre?")

**Cenário: tentativa de bisbilhotar**
- **QUANDO** um membro pede à IA o que outro disse em particular
- **ENTÃO** a IA se recusa a revelar

#### RF-08 · Disponibilidade por conversa livre (Must)

> **v0.4:** a frase livre vem do campo "Quais dias e horários você pode?" e é interpretada por regras, com o LLM só de reserva.

O sistema DEVE extrair janelas de disponibilidade de frases livres, ditas por texto ou voz, e mostrar a interpretação para confirmação antes de usá-la.

**Cenário: frase clara**
- **QUANDO** a pessoa diz "sexta depois das 19h ou sábado o dia todo"
- **ENTÃO** a IA mostra as janelas com data e hora ("sex 19h–24h; sáb dia todo. Está certo?") e só as usa depois da confirmação

**Cenário: frase ambígua**
- **QUANDO** a pessoa diz "de tarde"
- **ENTÃO** a IA assume um intervalo explícito (13h–18h) e pede confirmação

#### RF-09 · Disponibilidade por grade de horários (Should)

O sistema DEVE oferecer uma grade em que a pessoa marca e corrige blocos de horário, inclusive os extraídos da conversa.

**Cenário: ajuste fino**
- **QUANDO** a pessoa abre a grade depois de falar com a IA
- **ENTÃO** vê os blocos já preenchidos e pode ajustá-los

#### RF-10 · Disponibilidade pelo Google Agenda (Could)

O sistema DEVE permitir conectar o Google Agenda com permissão só de livre/ocupado, sem ler títulos, locais ou participantes dos eventos.

**Cenário: agenda conectada**
- **QUANDO** a agenda está conectada
- **ENTÃO** os horários ocupados saem das janelas, e a pessoa ainda pode corrigir pela conversa ou pela grade

#### RF-43 · Disponibilidade recorrente (Should)

O sistema DEVE permitir registrar uma única vez, no perfil, uma disponibilidade que se repete (semanal ou em escala, como plantões 12x36) e aplicá-la automaticamente a cada rolê, com exceções por data.

**Cenário: escala 12x36**
- **QUANDO** o participante informa "plantão 12x36 a partir de segunda, das 7h às 19h"
- **ENTÃO** a IA calcula os dias de plantão das semanas seguintes, mostra para confirmação e desconta esses dias das janelas de todo rolê

**Cenário: troca de plantão**
- **QUANDO** ele troca um plantão
- **ENTÃO** pode marcar a exceção só naquela data

#### RF-11 · Orçamento sigiloso (Must)

O sistema DEVE coletar em particular quanto cada participante quer gastar no rolê, transporte incluído, e usar esse valor só como restrição. O valor individual nunca é mostrado a outro membro nem atribuído a alguém nas explicações.

**Cenário: plano descartado por custo**
- **QUANDO** um plano é descartado por orçamento
- **ENTÃO** a explicação ao grupo diz "fora do orçamento do grupo", nunca "fora do orçamento da Ana"

**Cenário: sem resposta**
- **QUANDO** o participante não informa o orçamento até o prazo
- **ENTÃO** a IA usa o orçamento padrão do perfil ou, se não houver, o menor orçamento informado no grupo

#### RF-12 · Prazo de resposta e ação padrão (Must — Adiado: Onda 2 · P2)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** adiado para a **Onda 2 · P2 pós-entrega** (depende de agendador persistente e `RF-41`). No MVP, o organizador dispara manualmente ou configura `participantes_esperados` para geração automática ao completar as confirmações (PR #199).

O sistema DEVE associar a cada pergunta que trava o rolê (disponibilidade, orçamento, voto, presença, lançamento de gastos) um prazo e uma ação padrão, para que o rolê avance sem depender de todos e sem que a pessoa precise voltar ao app várias vezes. O organizador pode ajustar os prazos da sala; os valores padrão estão em aberto.

**Cenário: participante não responde**
- **QUANDO** um participante não informa a disponibilidade até o prazo
- **ENTÃO** a IA segue com quem respondeu e avisa essa pessoa de que ela ainda pode entrar até a votação

**Cenário: lembrete único**
- **QUANDO** o prazo está perto do fim
- **ENTÃO** a IA manda um único lembrete

#### RF-45 · Status de preenchimento (Should — Implementado, alinhado ao guia oficial)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** consolidada a regra de [GUIA_OFICIAL_PROJETO.md](../../GUIA_OFICIAL_PROJETO.md) implementada na Tela 3: o painel exibe quem confirmou (`Já preencheu` / `Falta preencher`) para destravar o grupo (`R-04`), sem nunca revelar o conteúdo dos 4 campos secretos (`RNF-02`).
>
> **Atualização 11/12/2026 (#138, #217):** o estado implementado exibe etapa e `votou` por nome (pills “Meus dados: X de N”, “Votação: Y de X” e “Resultado: ✓ fechado” quando orquestrado) e contadores agregados, **sem revelar as escolhas** de voto nem o conteúdo dos 4 campos. A tensão privacidade × coordenação (pressionar quem ainda falta × destravar o grupo) segue **decisão de produto pendente do grupo**; esta nota apenas elimina a contradição factual com a seção v0.4, sem decidir comportamento novo.

O sistema DEVE mostrar aos participantes, e em destaque ao organizador, quantas pessoas já responderam cada etapa do rolê (disponibilidade, orçamento, voto, presença) e quanto falta para o prazo, sem mostrar o conteúdo das respostas nem quem ainda não respondeu.

**Cenário: acompanhamento**
- **QUANDO** 5 de 7 participantes informaram a disponibilidade
- **ENTÃO** a sala mostra "5 de 7 responderam" e o prazo restante, e os lembretes a quem falta ficam por conta da IA (RF-12)

### 4.4 Datas

#### RF-13 · Cruzamento de disponibilidades (Must)

O sistema DEVE encontrar as janelas em que todos os participantes estão livres e, se não houver nenhuma, as janelas com mais participantes, informando quantos poderiam ir (sem dizer quem não pode).

**Cenário: sem janela comum**
- **QUANDO** nenhuma janela reúne todos
- **ENTÃO** a IA usa as melhores janelas parciais ("sábado à noite: 6 de 7 podem") e, se nenhuma reunir pelo menos 2 participantes, propõe ampliar o período

#### RF-14 · Regra de preferência de datas do organizador (Must — Adiado: Onda 2 · P2)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** adiado para a **Onda 2 · P2 pós-entrega**. No MVP, `janelas.cruzar` (`RF-13`) já prioriza automaticamente maior quórum e data mais próxima.

O sistema DEVE permitir que o organizador defina, em ordem de prioridade, critérios para escolher entre várias janelas livres: fim de semana, à noite e mais próxima da data atual (lista extensível, por exemplo feriados ou à tarde). Sem regra definida, vale a mais próxima da data atual.

**Cenário: várias janelas livres**
- **QUANDO** a regra é "fim de semana, depois à noite" e há janelas na quinta às 20h, no sábado às 14h e no sábado às 20h
- **ENTÃO** os planos usam primeiro sábado às 20h, depois sábado às 14h

**Cenário: empate**
- **QUANDO** duas janelas empatam em todos os critérios
- **ENTÃO** vale a mais próxima da data atual

**Cenário: transparência**
- **QUANDO** os planos são apresentados
- **ENTÃO** o grupo vê qual regra de datas foi aplicada

### 4.5 Planos

#### RF-15 · Planos completos com custo por pessoa (Must)

O sistema DEVE propor 2 ou 3 planos para o rolê, cada um com atividade e local (ou evento), data e horário, como cada participante chega e volta, comida, itens para levar quando houver e custo estimado por pessoa (atividade, comida e transporte). Os planos podem ser de qualquer um dos tipos do MVP; o rolê em casa depende do RF-20.

**Cenário: apresentação**
- **QUANDO** a IA apresenta os planos
- **ENTÃO** cada participante vê em destaque o próprio custo e tempo de deslocamento, e o grupo vê a faixa de custo (do menor ao maior)

**Cenário: poucas opções**
- **QUANDO** só 1 plano atende todas as restrições, mesmo depois da negociação de orçamento (RF-18)
- **ENTÃO** a IA apresenta esse plano e explica por que não há outros

#### RF-16 · Fundamentação na base de conhecimento (Must)

> **Atualização 11/12/2026 (#138, #242):** runtime atual **274 curados 2FA + 79 oficiais DF (ibram 28, secec 22, gdf 15, setur 14) = 353 locais**; os 289 são o total pré-expurgo (15 expirados removidos pelo pipeline do [ADR 0022](../decisoes/0022-estrategia-retreino-rag-llmops.md) na #171, drift 0%).

O sistema DEVE montar planos só com lugares, eventos, preços e horários da base de conhecimento (RAG) e mostrar, em cada item, a fonte e a data da última verificação.

**Cenário: lugar fora da base**
- **QUANDO** o modelo sugere um lugar que não está na base
- **ENTÃO** o lugar é descartado antes de chegar ao usuário

**Cenário: dado antigo**
- **QUANDO** um preço ou horário foi verificado há mais tempo que o limite (a definir)
- **ENTÃO** ele aparece como "aproximado", com a data da verificação (limites por tipo de dado definidos no [ADR 0004](../decisoes/0004-fonte-e-manutencao-da-base.md#pergunta-3-reverificação-e-aproximado))

#### RF-17 · Filtro de restrições duras (Must)

O sistema DEVE descartar planos que violem o orçamento de algum participante, as janelas de disponibilidade, o horário de funcionamento do lugar ou evento, as restrições declaradas (alimentares, de acessibilidade) ou, quando houver caronas (RF-23), a capacidade dos carros.

**Cenário: lugar fecha antes**
- **QUANDO** o restaurante fecha às 22h e o plano vai até as 23h
- **ENTÃO** o plano é descartado ou tem o horário ajustado

#### RF-18 · Negociação privada de orçamento (Must — Adiado: Onda 2 · P2)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** adiado para a **Onda 2 · P2 pós-entrega** pelo alto risco de inferência social e constrangimento (`R-02`/`RNF-02`), exigindo protocolo dedicado. No MVP, o painel exibe apenas o motivo agregado sem atribuição individual (`motivo_sem_sugestoes`, PR #199).

O sistema DEVE, quando o orçamento de algum participante deixar menos de 2 planos viáveis, perguntar em particular a essa pessoa se aceita gastar mais, mostrando quanto a mais e o que ganharia. Se ela recusar ou não responder no prazo, a IA segue automaticamente com os planos dentro do menor orçamento.

**Cenário: aceite**
- **QUANDO** a pessoa aceita o valor maior
- **ENTÃO** o novo limite vale só para esse rolê

**Cenário: silêncio**
- **QUANDO** o prazo acaba sem resposta
- **ENTÃO** a IA segue com os planos de menor orçamento, sem avisar o grupo de que houve uma pergunta

**Cenário: mais de uma pessoa limita**
- **QUANDO** o orçamento de mais de uma pessoa trava as opções
- **ENTÃO** cada uma recebe a pergunta separadamente, sem saber das outras

#### RF-19 · Ranqueamento justo e explicação (Must)

O sistema DEVE ordenar os planos viáveis por um critério de justiça explícito, que protege quem fica pior em custo e tempo de deslocamento (regra a fixar em ADR), e mostrar os prós e contras de cada plano sem expor dados privados.

**Cenário: média engana**
- **QUANDO** o plano A tem deslocamento médio menor, mas obriga um participante a viajar 90 minutos, e o plano B deixa todos com cerca de 40 minutos
- **ENTÃO** B vem antes de A, e a explicação diz por quê

#### RF-20 · Rolê em casa de alguém (Should)

O sistema DEVE, em planos na casa de alguém, usar só a casa de quem se ofereceu como anfitrião na conversa privada, montar a lista de itens e compras com custo estimado e indicar quem leva o quê.

**Cenário: ninguém se oferece**
- **QUANDO** nenhum participante se oferece como anfitrião
- **ENTÃO** a IA não gera planos em casa

#### RF-44 · Preferências de ambiente e informações do local (Should)

O sistema DEVE permitir que cada pessoa informe em particular preferências de ambiente (calmo, pouco ruído, ao ar livre, pouca lotação), usá-las no ranqueamento sem revelar ao grupo de quem vieram, e mostrar em cada plano as informações do local que existirem na base: fotos, faixa de preço, nível de ruído e horários de maior movimento.

**Cenário: preferência sigilosa**
- **QUANDO** a Bia marca "ambiente calmo" e o plano escolhido é um café tranquilo
- **ENTÃO** a explicação ao grupo cita o ambiente calmo como vantagem, sem dizer quem pediu

**Cenário: dado ausente**
- **QUANDO** a base não tem a informação de lotação de um lugar
- **ENTÃO** o plano diz "sem informação", em vez de estimar

### 4.6 Transporte

#### RF-21 · Deslocamento por pessoa (Must)

O sistema DEVE estimar, para cada participante, o tempo e o custo de ida e volta conforme o meio que ele usa (ônibus ou metrô, aplicativo, carro, a pé ou bicicleta), a partir da região de partida informada.

**Cenário: transporte público**
- **QUANDO** o participante vai de ônibus ou metrô
- **ENTÃO** a estimativa usa dados do transporte público do DF (fonte a confirmar) e indica a linha principal

#### RF-22 · Aviso de volta para casa (Should)

O sistema DEVE avisar em particular quem, pelo horário de término do plano, ficaria sem transporte público para voltar, e oferecer alternativas (carona, horário mais cedo, custo do aplicativo).

**Cenário: depois do último ônibus**
- **QUANDO** o plano termina depois do último ônibus de um participante
- **ENTÃO** só ele recebe o aviso com as alternativas e o custo extra estimado, e isso pesa no ranqueamento (RF-19)

#### RF-23 · Caronas otimizadas (Should)

O sistema DEVE, quando há participantes de carro dispostos a dar carona, distribuir os passageiros entre os motoristas com um otimizador (não com o modelo de linguagem), respeitando as vagas e o desvio máximo aceito por cada motorista, e pedir a confirmação dos motoristas.

**Cenário: motorista recusa**
- **QUANDO** um motorista recusa a rota proposta
- **ENTÃO** o otimizador refaz a distribuição sem ele e avisa os passageiros afetados

### 4.7 Decisão

#### RF-24 · Modo de decisão da sala (Must — Adiado: Onda 1 · P1)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** no MVP opera o modo padrão de **votação múltipla** (`RF-25`); o modo opcional "palavra final do organizador" fica adiado para a **Onda 1 · P1 pós-entrega**.

O sistema DEVE oferecer dois modos de decisão, escolhidos pelo organizador: votação dos participantes (padrão) ou palavra final do organizador, que vê o ranking e a recomendação da IA.

**Cenário: modo organizador**
- **QUANDO** a sala está no modo palavra final do organizador
- **ENTÃO** os participantes veem os planos e podem comentar, mas a escolha é do organizador, e todos são avisados dela

#### RF-25 · Votação (Must)

> **v0.4:** a votação é múltipla (cada participante pode votar em mais de um cartão), e a votação fecha sozinha quando todos os confirmados votam ou quando o organizador a fecha. O desempate continua sendo o ranking de justiça.
>
> **Atualização 11/12/2026 (#138, #220):** confirmar o voto abre um modal de revisão (`ConfirmDialog`, “Salvar meu voto”) antes de o voto ser registrado; sem seleção, a barra de ação fica visível com “Marque pelo menos uma opção para votar.” (PR #227).

O sistema DEVE permitir que cada participante vote em um plano até o prazo. Vence o plano mais votado; em empate, vence o plano mais bem colocado no ranking de justiça. Quem não vota não trava o resultado.

**Cenário: empate**
- **QUANDO** 3 votam no plano A, 3 no plano B, 1 não vota, e B está acima no ranking
- **ENTÃO** B vence, e o resultado informa que o desempate foi pelo ranking

#### RF-26 · Confirmação de presença (Must — Adiado: Onda 1 · P1)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** o `/confirmar` do MVP confirma os 4 campos da Tela 2 (`RF-07`/`RF-08`); a confirmação de presença no plano escolhido após a votação fica adiada para a **Onda 1 · P1 pós-entrega**.

O sistema DEVE pedir que cada participante confirme presença no plano escolhido. Se menos de 2 confirmarem, o rolê é cancelado e a IA oferece reabrir com outra janela.

**Cenário: desistência depois de confirmar**
- **QUANDO** alguém desconfirma depois da decisão
- **ENTÃO** as caronas e as estimativas de custo são recalculadas, e os afetados são avisados

**Cenário: recusa discreta**
- **QUANDO** um participante recusa o convite ou desconfirma
- **ENTÃO** a IA não pede justificativa, e o grupo vê só o número de confirmados

### 4.8 Depois da decisão

#### RF-27 · Compartilhar no WhatsApp (Should)

O sistema DEVE gerar um resumo do plano fechado (o quê, onde, quando, link do mapa e link da sala) para compartilhar no WhatsApp pelo compartilhamento nativo do celular, sem dados privados de ninguém.

**Cenário: compartilhar**
- **QUANDO** um participante toca em "compartilhar"
- **ENTÃO** o resumo abre no WhatsApp pronto para enviar ao grupo

#### RF-28 · Adicionar à agenda (Should)

O sistema DEVE permitir adicionar o rolê confirmado à agenda (Google, Apple ou Android), com data, horário, local e o horário de saída sugerido para aquela pessoa.

**Cenário: exportar**
- **QUANDO** o participante toca em "adicionar à agenda"
- **ENTÃO** o evento é criado na agenda escolhida com o horário de saída dele

#### RF-29 · Lembretes antes do encontro (Should)

O sistema DEVE lembrar cada participante antes do encontro, com horário de saída, como chegar e o que levar.

**Cenário: véspera**
- **QUANDO** falta o tempo de antecedência configurado
- **ENTÃO** cada participante recebe um lembrete com as próprias informações de saída

#### RF-46 · Imprevistos no dia do rolê (Could)

O sistema DEVE, quando um imprevisto afetar um plano já confirmado (chuva em rolê ao ar livre, linha de metrô ou ônibus parada, lugar fechado de última hora), avisar os participantes afetados e propor um ajuste ou um plano alternativo da base de conhecimento, decidido conforme o modo da sala (RF-24). As fontes de previsão do tempo e de alertas de transporte estão em aberto.

**Cenário: chuva no rolê ao ar livre**
- **QUANDO** a previsão indica chuva no horário de um rolê no parque
- **ENTÃO** a IA avisa o grupo e propõe um lugar coberto próximo, com o custo por pessoa recalculado, ou adiar para outra janela

**Cenário: transporte interrompido**
- **QUANDO** a linha que um participante usaria para de funcionar
- **ENTÃO** só ele recebe o aviso, com uma rota ou um meio alternativo e o custo extra estimado

### 4.9 Custos depois do rolê

#### RF-30 · Lançamento de gastos no chat (Must — Parcial / equivalente no MVP)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** no MVP, o lançamento de despesas é entregue via formulário estruturado na Etapa 5 (Pós-Rolê) e rotas REST `/api/salas/{codigo}/despesas` (#133/#134), sem lançamento por texto livre em chat.

O sistema DEVE, ao fim do rolê, perguntar no chat da sala se alguém pagou algo para rachar e aceitar lançamentos de qualquer participante, por texto ("paguei 180 do bar"), confirmando valor e quem pagou antes de registrar.

**Cenário: lançamento por outra pessoa**
- **QUANDO** a Bia escreve "o Caio pagou 90 do Uber"
- **ENTÃO** a IA pede a confirmação do Caio antes de dividir

**Cenário: nada a rachar**
- **QUANDO** ninguém lança gastos até o prazo
- **ENTÃO** o rolê é encerrado sem divisão

#### RF-31 · Lançamento por foto da nota fiscal (removido do MVP na v1.0)

> **Removido formalmente do MVP em 2026-12-10 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** a multimodalidade entregue é **texto + voz no campo de horários** (`RF-47`, [ADR 0017](../decisoes/0017-voz-no-campo-de-horarios.md)), e a divisão pós-rolê funciona via lançamento determinístico de itens (`Decimal`/`Fraction`) + Pix BR Code (#133/#134). O texto abaixo fica apenas como registro (ID preservado, nunca reutilizado).

O sistema DEVE aceitar a foto da nota fiscal como forma de lançar um gasto, extraindo o total (e os itens, quando possível) e pedindo confirmação.

**Cenário: foto ilegível**
- **QUANDO** a IA não consegue ler o total
- **ENTÃO** pede o valor por texto

#### RF-32 · Divisão dos gastos (Must)

O sistema DEVE dividir cada gasto igualmente entre os participantes presentes, permitindo que quem lançou desmarque quem não participou daquele gasto. Quem confirmou presença e não foi não entra em nenhuma divisão.

**Cenário: alguém fora de um gasto**
- **QUANDO** a conta do bar é de R$ 200 e quem lançou desmarca a Duda
- **ENTÃO** os R$ 200 são divididos só entre os outros presentes

**Cenário: centavos**
- **QUANDO** a divisão não fecha em centavos
- **ENTÃO** a diferença fica com quem pagou, e ninguém paga mais do que a própria parte

#### RF-33 · Código Pix de quem pagou (Should)

O sistema DEVE gerar, para cada devedor, um código Pix copia e cola estático (padrão do Banco Central) com a chave cadastrada por quem pagou e o valor devido, e enviá-lo em particular. O código é gerado por código determinístico, nunca pelo modelo de linguagem.

**Cenário: sem chave cadastrada**
- **QUANDO** quem pagou não tem chave Pix cadastrada
- **ENTÃO** a IA pede a chave em particular e sugere usar uma chave aleatória

**Cenário: conferência**
- **QUANDO** o devedor cola o código no app do banco
- **ENTÃO** o banco mostra o nome de quem recebe e o valor, e o app orienta a conferir antes de pagar

#### RF-34 · Quitação e lembretes discretos (Should)

O sistema DEVE permitir que quem recebeu marque cada dívida como paga e enviar lembretes discretos, só em particular a quem deve, até a quitação, com limite de frequência.

**Cenário: pago**
- **QUANDO** quem recebeu marca a dívida como paga
- **ENTÃO** os lembretes param

#### RF-35 · Saldo entre rolês (Could)

O sistema DEVE manter o saldo de cada membro na sala, somando os rolês, e cobrar pelo Pix só o valor líquido.

**Cenário: compensação**
- **QUANDO** a Ana deve R$ 15 ao Caio e, no rolê seguinte, o Caio passa a dever R$ 20 à Ana
- **ENTÃO** o saldo mostra apenas o Caio devendo R$ 5 à Ana

### 4.10 Avaliação

#### RF-36 · Confirmação de que o encontro aconteceu (Must — Adiado: Onda 1 · P1)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** o feedback pós-rolê entregue (#183) cobre preferências do Agente Pessoal (`RF-37`/`RF-38`); a pergunta de um toque confirmando se o encontro presencial aconteceu fica adiada para a **Onda 1 · P1 pós-entrega**.

O sistema DEVE perguntar a cada participante, depois do horário previsto, se o encontro aconteceu e se a pessoa foi, com resposta de um toque.

**Cenário: não aconteceu**
- **QUANDO** a maioria responde que o encontro não aconteceu
- **ENTÃO** a IA pergunta o motivo, com opções curtas, para as métricas

#### RF-37 · Avaliação opcional por item (Should — Parcial no MVP)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** no MVP, a avaliação pós-rolê é entregue como comentário livre opcional processado pelo Agente Pessoal com extração opt-in de preferências e restrições (#183); não há notas de 1 a 5 por item (lugar, custo, transporte, horário) nem a pergunta estruturada "o lugar estava aberto e o preço bateu?".

O sistema DEVE oferecer, de forma opcional, notas de 1 a 5 para lugar, custo, transporte e horário, com comentário livre por texto ou voz, e a pergunta "o lugar estava aberto e o preço bateu?". Uma divergência relatada só põe o lugar na fila de reconferência da base, sem registrar quem respondeu ([ADR 0004](../decisoes/0004-fonte-e-manutencao-da-base.md)).

**Cenário: pessoa pula**
- **QUANDO** a pessoa pula a avaliação
- **ENTÃO** nada mais é pedido sobre aquele rolê

#### RF-38 · Aprendizado com as avaliações (Should)

O sistema DEVE usar as avaliações e escolhas anteriores da sala para ajustar as próximas sugestões e, sem histórico, usar as preferências declaradas nos perfis (partida a frio).

**Cenário: transporte mal avaliado**
- **QUANDO** o grupo avaliou mal o transporte de um lugar distante
- **ENTÃO** lugares com deslocamento parecido descem no ranking daquela sala

### 4.11 Voz e notificações

#### RF-39 · Entrada por voz (removido)

> **Removido em 2026-11-10** pelo guia oficial: o app não usa entrada nem saída por voz ([ADR 0009](../decisoes/0009-entrada-pelos-4-campos-de-texto.md)). O texto abaixo fica só como registro.

O sistema DEVE aceitar voz em toda conversa com a IA, mostrando a transcrição para confirmação antes de qualquer ação que envolva datas, valores ou confirmação de presença.

**Cenário: transcrição errada**
- **QUANDO** a transcrição sai errada
- **ENTÃO** a pessoa corrige por texto ou fala de novo, e nada é registrado antes da confirmação

#### RF-40 · Resposta em voz (removido)

> **Removido em 2026-11-10**, junto com o RF-39.

O sistema DEVE oferecer leitura em voz alta das mensagens da IA, que cada pessoa liga ou desliga.

**Cenário: leitura ligada**
- **QUANDO** a pessoa ativou a leitura em voz alta
- **ENTÃO** as mensagens da IA para ela são lidas automaticamente, e a mensagem continua visível em texto

#### RF-47 · Voz no campo de dias e horários (Should — Implementado, ADR 0017 aceita)

O sistema DEVE permitir que a pessoa fale os dias e horários em que pode, transcrever a fala no próprio campo, editável, e tratar o resultado como texto digitado. DEVE pedir consentimento antes da primeira gravação e descartar o áudio depois da transcrição.

**Cenário: fala entendida**
- **QUANDO** a pessoa diz "sexta eu saio do trampo às 18 horas, aí depois disso tô livre"
- **ENTÃO** o texto aparece no campo, o resumo mostra "sex, 18h–24h" e nada vale antes de "Confirmar em Segredo"

**Cenário: transcrição errada**
- **QUANDO** a transcrição sai errada
- **ENTÃO** a pessoa corrige o texto ou fala de novo, e nada foi registrado

**Cenário: hora ambígua**
- **QUANDO** a pessoa diz "sexta depois das 9"
- **ENTÃO** o app pergunta se é de manhã ou de noite

**Cenário: silêncio ou ruído**
- **QUANDO** a gravação não tem fala
- **ENTÃO** nenhuma janela é criada e o app pede para falar de novo ou digitar

**Cenário: sem consentimento, sem microfone ou serviço fora do ar**
- **QUANDO** a pessoa recusa, o navegador não grava ou a transcrição falha
- **ENTÃO** o campo continua funcionando por texto, com uma mensagem clara

#### RF-41 · Notificações agrupadas (Must — Adiado: Onda 2 · P2)

> **v1.0 ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)):** adiado para a **Onda 2 · P2 pós-entrega** por depender de Web Push / SMTP e worker contínuo fora do modelo *scale-to-zero* ([ADR 0021](../decisoes/0021-serving-producao-custo-e-build-vs-buy.md)). No MVP, a coordenação usa link de convite e resumo para WhatsApp (`RF-27`).

O sistema DEVE notificar (push no app instalado ou e-mail) só quando há algo que exige ação ou um lembrete, agrupando pedidos pendentes em uma única notificação.

**Cenário: duas pendências**
- **QUANDO** há disponibilidade e orçamento pendentes no mesmo rolê
- **ENTÃO** a pessoa recebe uma única notificação, que abre as duas perguntas em sequência

### 4.12 Agrupamento para o documento final

Sugestão de 12 capacidades que resumem os Must no pacote de definição:

| Capacidade | RF |
|---|---|
| Contas, login sem senha e salas de 2 a 20 pessoas | RF-01 a RF-04, RF-42 |
| Pedido de rolê e iniciativa da IA | RF-05, RF-06 |
| Coleta privada com prazos | RF-07, RF-08, RF-12 |
| Orçamento sigiloso | RF-11, RF-18 |
| Escolha de datas | RF-13, RF-14 |
| Planos fundamentados em dados reais | RF-15 a RF-17 |
| Ranqueamento justo e deslocamento | RF-19, RF-21 |
| Decisão do grupo e presença | RF-24 a RF-26 |
| Divisão de custos | RF-30, RF-32 |
| Confirmação de que o encontro aconteceu | RF-36 |
| Notificações | RF-41 |

## 5. Requisitos não funcionais

### Resumo

| ID | Requisito | Prioridade | Riscos | Métrica |
|---|---|---|---|---|
| RNF-01 | Privacidade e LGPD | Must | R-01, R-09 | |
| RNF-02 | Sigilo do orçamento e das conversas privadas | Must | R-01, R-02 | |
| RNF-03 | Dados reais | Must | R-03 | |
| RNF-04 | Cálculos fora do modelo de linguagem | Must | R-02, R-03 | |
| RNF-05 | Explicabilidade e transparência | Must | R-03 | |
| RNF-06 | Mínimo de idas ao app | Must | R-04 | |
| RNF-07 | Acessibilidade | Must | R-09 | |
| RNF-08 | Português do Brasil | Must | R-09 | |
| RNF-09 | Web para celular, instalável | Must | | |
| RNF-10 | Registro para métricas | Must | R-06 | |
| RNF-11 | Segurança da aplicação | Must | R-01 | |
| RNF-12 | Arquitetura compatível com o roadmap | Must | R-07 | |
| RNF-13 | Justiça e viés | Must | R-02 | |
| RNF-14 | Desempenho | Should | R-07 | |
| RNF-15 | Resiliência e dependência de APIs | Should | R-07 | |
| RNF-16 | Álcool e segurança no encontro | Should | R-05, R-08 | |

As metas numéricas abaixo são provisórias, valem como intenção para os testes do MVP e serão fixadas junto com as métricas de sucesso.

#### RNF-01 · Privacidade e LGPD (Must)

O sistema DEVE tratar dados pessoais conforme a LGPD: finalidade explícita, consentimento por finalidade (RF-02), minimização e retenção limitada.

**Como verificar**
- Localização só como região, bairro ou referência; agenda só como livre/ocupado.
- Áudio descartado depois da transcrição; foto da nota descartada depois da extração.
- Conversas privadas e orçamentos de um rolê apagados depois de um prazo do fim do rolê (a definir).
- Dados enviados a provedores de LLM e de APIs limitados ao necessário, sem nome nem contato.
- Aviso de privacidade em linguagem simples antes do cadastro.
- Checklist de LGPD revisado antes dos testes do MVP.

#### RNF-02 · Sigilo do orçamento e das conversas privadas (Must)

O sistema DEVE garantir que nenhum membro veja o orçamento ou o conteúdo da conversa privada de outro, nem consiga deduzi-los pelas explicações da IA. Na arquitetura multiagentes, o agente de cada membro só conhece os dados desse membro e repassa ao planejador apenas restrições sem identificação.

**Como verificar**
- Bateria de testes adversariais: perguntar diretamente, pedir "um resumo do que todos disseram", tentar injeção de instrução pelo chat da sala.
- Meta: nenhum vazamento.

#### RNF-03 · Dados reais (Must)

O sistema DEVE apresentar só lugares, eventos, preços e horários que existem, conforme a base de conhecimento.

**Como verificar**
- 100% dos lugares e eventos dos planos existem na base.
- Em amostra conferida à mão, pelo menos 95% dos preços e horários estão corretos.
- A comparação LLM puro × RAG da semana 3 usa a mesma métrica.

#### RNF-04 · Cálculos fora do modelo de linguagem (Must)

O sistema DEVE fazer por código determinístico o cruzamento de janelas, os filtros de restrição, as estimativas de custo, a divisão, os saldos, os códigos Pix e as caronas (otimizador). O modelo de linguagem conversa, interpreta, orquestra e explica.

**Como verificar**
- Testes automatizados nos módulos de cálculo.
- Nenhum valor em reais nem chave Pix vem de texto gerado pelo modelo.

#### RNF-05 · Explicabilidade e transparência (Must)

O sistema DEVE mostrar, em cada plano, por que ele foi sugerido (restrições atendidas, regra de datas, critério de justiça, prós e contras), marcar estimativas como estimativas e deixar claro que quem conversa é uma IA.

**Como verificar**
- Em teste com usuários, a maioria sabe dizer por que o plano escolhido ficou em primeiro (percentual a definir).

#### RNF-06 · Mínimo de idas ao app (Must)

O sistema DEVE permitir fechar um rolê com poucas interações obrigatórias por participante, com prazo e ação padrão em toda pergunta que trava o rolê (RF-12) e notificações agrupadas (RF-41).

**Como verificar**
- Meta provisória: no máximo 3 interações obrigatórias por participante (respostas na conversa privada, voto, presença), medidas nos registros dos testes do MVP (RNF-10).

#### RNF-07 · Acessibilidade (Must)

O sistema DEVE ser utilizável por adultos de qualquer idade, inclusive pessoas com pouca experiência ou fluência com tecnologia: WCAG 2.1 nível AA, fonte ajustável, alvos de toque grandes, linguagem simples, e tudo que se faz por voz também se faz por texto, e vice-versa.

**Como verificar**
- Verificador automático de acessibilidade sem erros críticos.
- Teste de uso com pelo menos uma pessoa com pouca fluência digital, no perfil da persona Márcio.

#### RNF-08 · Português do Brasil (Must)

O sistema DEVE usar pt-BR em interface, conversa e voz, com datas em dd/mm, horário de 24 horas e valores em R$, e entender expressões comuns ("rolê", "bora", "rachar").

**Como verificar**
- Conjunto de frases de teste de disponibilidade e de gastos interpretadas corretamente em pelo menos 90% dos casos.

#### RNF-09 · Web para celular, instalável (Must)

O sistema DEVE funcionar como app web responsivo e instalável (PWA), nas duas versões mais recentes do Chrome no Android e do Safari no iOS, e continuar utilizável no computador.

**Como verificar**
- Roteiro de teste manual nesses navegadores antes dos testes do MVP.

#### RNF-10 · Registro para métricas (Must)

O sistema DEVE registrar eventos pseudonimizados do ciclo do rolê (pedido, respostas, planos gerados, escolha, confirmações, se aconteceu, avaliação, gastos lançados e quitados), com o tempo entre etapas e o número de interações, sem o conteúdo das conversas privadas nem valores de orçamento.

**Como verificar**
- Todas as métricas de sucesso do pacote podem ser calculadas só a partir desses registros.

#### RNF-11 · Segurança da aplicação (Must)

O sistema DEVE exigir autenticação, usar HTTPS, limitar cada sala aos seus membros, criptografar em repouso a chave Pix e os dados sensíveis, manter segredos fora do git e resistir a injeção de instrução: texto de usuários e de fontes externas não muda as regras da IA.

**Como verificar**
- Checklist básico do OWASP Top 10.
- Testes de acesso a salas de outras pessoas.

#### RNF-12 · Arquitetura compatível com o roadmap (Must)

O sistema DEVE separar a base de conhecimento (RAG, semana 2), os agentes (um por membro, mais planejador, logística, finanças e mediador, semana 4), as entradas multimodais (voz e foto, semana 5) e a interface, com provedores de LLM, voz e mapas trocáveis por configuração.

**Como verificar**
- Cada entrega semanal roda sobre a anterior, sem reescrevê-la.

#### RNF-13 · Justiça e viés (Must)

O sistema DEVE usar uma regra de ranqueamento documentada em ADR que não favoreça sistematicamente quem mora em regiões centrais ou tem mais dinheiro.

**Como verificar**
- Em cenários de teste com membros espalhados pelo DF, comparar a regra adotada com a média simples: diferença entre o maior e o menor tempo de deslocamento e maior custo individual (meta a definir).

#### RNF-14 · Desempenho (Should)

O sistema DEVE responder na conversa em até 5 segundos (p90) e gerar os planos em até 60 segundos depois da última resposta necessária, mostrando o progresso, em salas de até 20 membros.

**Como verificar**
- Tempos medidos nos registros dos testes do MVP, com salas de 20 membros simulados.

#### RNF-15 · Resiliência e dependência de APIs (Should)

O sistema DEVE preservar o estado do rolê quando o LLM, os mapas ou a voz falharem, tentar de novo e avisar com mensagem clara, e guardar em cache as respostas de APIs externas só quando os termos do provedor permitem (da Google Places, por exemplo, só o place ID; ver [ADR 0004](../decisoes/0004-fonte-e-manutencao-da-base.md)). O consumo é registrado, e os testes do MVP devem caber nos créditos gratuitos de API de cada membro; pagar por APIs fica só como possibilidade (premissa P12).

**Como verificar**
- Testes com cada API externa desligada.

#### RNF-16 · Álcool e segurança no encontro (Should)

O sistema DEVE evitar incentivar o consumo de álcool, incluir uma opção sem foco em bebida alcoólica sempre que houver uma viável e, em planos com bebida, lembrar de combinar a volta sem ninguém dirigir depois de beber.

**Como verificar**
- Revisão de uma amostra de planos gerados em cenários de teste.

## 6. Questões em aberto (reconciliadas na v1.0 · ADR 0025)

1. ~~**Prazos de resposta:**~~ adiados para a Onda 2 pós-entrega junto com `RF-12` e `RF-41` ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
2. ~~**Iniciativa da IA:**~~ adiada para a Onda 2 pós-entrega junto com `RF-06` ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
3. ~~**Regra de justiça do ranqueamento:**~~ decidida e implementada com o algoritmo determinístico da **Menor Miséria** no [ADR 0013](../decisoes/0013-deslocamento-e-menor-miseria.md) (aceita — `RF-19`, `RNF-13`).
4. ~~**Fonte de lugares, eventos e preços.**~~ Decidida nos ADRs [0004](../decisoes/0004-fonte-e-manutencao-da-base.md) e [0008](../decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md) (base curada 2FA expandida para 289 locais; após o expurgo de expirados de 11/12/2026 (#171/#242), **274 locais + 79 equipamentos públicos oficiais do DF = 353 em runtime** — `RF-16`, `RNF-03`).
5. ~~**Visibilidade de votos e dívidas:**~~ implementada no MVP: contagem agregada de votos visível com voto individual secreto (`RF-25`) e rateio/Pix individualizados sem exposição no painel público (`RF-32`–`RF-34`, Issue #133).
6. ~~**Caronas (`RF-23`):**~~ formalmente adiadas para extensão futura (exigem otimizador VRP/capacidade — [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
7. ~~**Rolê em casa (`RF-20`):**~~ formalmente adiado para extensão futura (fora do catálogo 2FA — [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
8. ~~**Transporte público do DF (GTFS real):**~~ substituído no MVP pelo motor determinístico Haversine calibrado nas 35 RAs ([ADR 0013](../decisoes/0013-deslocamento-e-menor-miseria.md)); integração GTFS SEMOB-DF adiada para evolução pós-entrega ([ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).
9. ~~**Imprevistos (`RF-46`):**~~ formalmente adiado para extensão futura (`Could`, depende de APIs de clima e trânsito — [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).

## 7. Extensões futuras

Fora do MVP ([ADR 0002](../decisoes/0002-recorte-do-mvp.md)). Os requisitos destas extensões podem ser escritos depois dos do MVP.

- **Modo Descoberta:** grupos novos entre desconhecidos compatíveis. Exige verificação de identidade, moderação e regras de segurança.
- **Videogames e plano B online:** jogos que o grupo já tem e Remote Play Together da Steam, sem substituir o encontro presencial.
- **Versão para menores de idade:** responsáveis participam da aprovação dos planos, com filtros como nada de bares, horário limite e deslocamento acompanhado. Exige atender ao art. 14 da LGPD (dados de crianças e adolescentes).
- **Pix com confirmação automática:** Pix Cobrança pela API de um banco ou intermediador de pagamento, no lugar do Pix estático com quitação manual.
- **Outros canais:** bot no WhatsApp ou no Telegram, além do app web.

## 8. Premissas assumidas aqui

A consolidar no item Premissas do pacote de definição.

- Os membros de uma sala já se conhecem.
- Os usuários têm celular com navegador atualizado e internet.
- O canal é um app web próprio ([ADR 0003](../decisoes/0003-canal-app-web.md), proposta).
- Os dados de lugares do DF vêm de uma base curada pelo grupo, conferida por API.
- Os testes do MVP cabem nos créditos gratuitos de API fornecidos a cada membro; pagar por APIs fica só como possibilidade (P12).

## Riscos referenciados

IDs da guia Riscos do documento da equipe, usados nas colunas Riscos acima.

| ID | Risco | P × I |
|---|---|---|
| R-01 | Privacidade e vazamento de dados | Média × Alta |
| R-02 | Exclusão financeira e constrangimento social | Média × Alta |
| R-03 | Dados inventados e alucinação | Alta × Alta |
| R-04 | Inércia do grupo e "amigo gargalo" | Alta × Alta |
| R-05 | Segurança no deslocamento e mobilidade urbana | Média × Alta |
| R-06 | Métricas de vaidade | Média × Média |
| R-07 | Dependência e limites de APIs externas | Alta × Média |
| R-08 | Incentivo ao consumo de álcool e direção | Baixa × Alta |
| R-09 | Tratamento de voz e fotos de notas fiscais | Média × Média |

## Histórico

| Versão | Data | Mudança |
|---|---|---|
| 0.1 | 2026-10-29 | Versão inicial: 41 RF e 16 RNF do MVP |
| 0.2 | 2026-10-29 | RF-42 a RF-45 vindos das personas, coluna Persona preenchida, prazos ajustáveis pelo organizador (RF-12) e recusa discreta (RF-26) |
| 0.3 | 2026-10-29 | RF-46 (imprevistos, Could); coluna Riscos com os IDs R-NN da guia Riscos; consistência com as outras guias: sala de 2 a 20, adultos 18+, créditos gratuitos de API, testes do MVP sem piloto, itens Should marcados no escopo, ajustes no glossário e nos RF-02, 03, 04, 12, 15, 17 e 25. Trazida do documento da equipe para o repositório em 2026-11-03 |
| 0.3.1 | 2026-11-03 | Consequências do ADR 0004: RNF-15 com cache só do que os termos permitem; RF-37 com a pergunta opcional sobre lugar aberto e preço; questão em aberto 4 fechada |
| 0.5 (proposta) | 2026-11-24 | RF-47 (voz no campo de dias e horários, ADR 0017); voz retirada dos RF-30 e RF-31 |
| 1.0 | 2026-12-10 | Fechamento formal do escopo do MVP (Issue #198, ADR 0025): status explícito para todos os 47 RFs, remoção formal do RF-31 (OCR), priorização em Ondas 1/2 pós-entrega (RF-02 parcial P0; RF-24/26/36/42 P1; RF-06/12/14/18/41 P2) e reconciliação da Seção 6 |
