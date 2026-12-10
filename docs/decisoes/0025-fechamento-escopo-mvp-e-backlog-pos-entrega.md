# 0025 — Fechamento de escopo do MVP, decisões sobre requisitos pendentes e backlog pós-entrega

- **Status:** aceita
- **Data:** 2026-12-10
- **Semana do roadmap:** 7 — Fechamento, operação em produção e defesa técnica (Issue #198)
- **Requisitos relacionados:** RF-02, RF-05, RF-06, RF-12, RF-14, RF-18, RF-20, RF-21, RF-22, RF-23, RF-24, RF-26, RF-30, RF-31, RF-36, RF-37, RF-41, RF-42, RF-45, RF-46, RF-47 · RNF-01, RNF-02, RNF-11

## Contexto

Na conferência produto × requisitos realizada em 10/12/2026 sobre [docs/produto/requisitos.md](../produto/requisitos.md) (v0.5), às vésperas da entrega final do Challenge 2 (Relatório Técnico Final, Issue #138), constatou-se que:

1. Nove requisitos marcados originalmente como **Must** na sessão de 29/10 (`RF-06`, `RF-12`, `RF-14`, `RF-18`, `RF-24`, `RF-26`, `RF-36`, `RF-41`, `RF-42`) não foram implementados nos modelos e rotas atuais (`src/salas/modelos.py`, `src/salas/rotas.py`, `src/auth/rotas.py`).
2. No **RF-02** (Consentimento e controle dos dados), o consentimento granular de voz (`X-Consentimento-Voz`), o opt-in pós-rolê (#183/#194) e o expurgo automático LGPD de 30 dias (#131) foram entregues, mas a **exportação de dados** e a **exclusão autônoma de conta** ainda não possuem rotas implementadas.
3. Permaneciam pendentes de registro formal o **RF-31** (foto da nota fiscal / OCR, `Should`), a divergência anotada na v0.4 sobre o **RF-45** (exibição do status de preenchimento por nome na Tela 3) e as questões em aberto da Seção 6 (`RF-20`, `RF-23`, `RF-46` e dados GTFS reais da SEMOB-DF).

Deixar requisitos `Must` silenciosamente ausentes contradiz as restrições do Challenge 2 (explicitar limitações com honestidade e justificar decisões técnicas com evidências).

## Opções consideradas

1. **Implementar todos os 9 RFs pendentes na véspera da entrega:**
   - *Prós:* cobertura literal de 100% da lista inicial de 29/10.
   - *Contras:* inviável com qualidade em menos de 24 h; introduz risco elevado de regressão sobre o MVP validado com usuários reais (#137), risco de vazamento de privacidade (`R-02`/`RNF-02`) na negociação privada de orçamento (`RF-18`) e custos/infraestrutura adicionais de mensageria push/SMTP e workers agendados incompatíveis com o *scale-to-zero* atual (ADR 0021).
2. **Manter `docs/produto/requisitos.md` congelado na v0.5 sem registro formal:**
   - *Prós:* esforço imediato zero.
   - *Contras:* gera desalinhamento entre especificação, código em produção e relatório final (#138), ocultando lacunas reais.
3. **Consolidar o fechamento formal do MVP (v1.0) com matriz de decisão e backlog priorizado pós-entrega:**
   - *Prós:* transparência total para o relatório final (#138); nenhum `Must` silenciosamente ausente; priorização objetiva por **Valor × Esforço × Risco (LGPD/infra)**; preserva todos os IDs sem reutilização e estabelece gate objetivo para cada evolução futura.
   - *Contras:* exige assumir explicitamente as limitações do MVP entregue na defesa final.

## Decisão

Adotamos a **Opção 3**: congelamos o escopo entregue do MVP do *Orquestrador de Rolês* (atualizando [docs/produto/requisitos.md](../produto/requisitos.md) para **v1.0**) e classificamos formalmente cada requisito pendente em **reenquadrado no MVP**, **adiado para Onda 1 / Onda 2 pós-entrega** ou **removido do escopo do MVP** (preservando os IDs originais sem reutilização).

### Matriz de decisões e priorização do backlog

| Prioridade / Onda | ID | Requisito | Status oficial (v1.0) | Justificativa (Valor × Esforço × Risco / LGPD) |
|---|---|---|---|---|
| **MVP (reenquadrado)** | **RF-42** | Login sem senha | **Reenquadrado no MVP; OTP/Google adiado (Onda 1 · P1)** | No MVP, o acesso rápido sem fricção é garantido pelo fluxo de **convidado sem conta por link/token (`X-Token`)**, enquanto contas persistentes usam **e-mail + senha** (ADR 0019), com endurecimento de hash PBKDF2 ao baseline OWASP tratado na Issue #195. Evita custo de SMS/SMTP e dependência OAuth nas 7 semanas; OTP por e-mail / Google OAuth entra na Onda 1 pós-entrega. |
| **MVP (fechado)** | **RF-45** | Status de preenchimento | **Implementado (alinhado ao guia oficial)** | Formaliza a regra de [GUIA_OFICIAL_PROJETO.md](../../GUIA_OFICIAL_PROJETO.md) entregue na Tela 3: exibe quem confirmou (`Já preencheu` / `Falta preencher`) para destravar o grupo (`R-04`), sem nunca expor o conteúdo dos 4 campos secretos (`RNF-02`). |
| **MVP (equivalente / parcial)** | **RF-05, RF-30, RF-37** | Pedido de rolê, lançamento de gastos e avaliação pós-rolê | **Parcial (equivalência entregue no MVP)** | Entregues em forma estruturada/equivalente ao enunciado original de 29/10: `RF-05` opera via criação de sala pelo organizador + convite (sem pedido em linguagem natural); `RF-30` opera via formulário estruturado de despesas em rotas/UI Pós-Rolê (#133/#134, sem lançamento por chat livre); `RF-37` opera como feedback livre pós-rolê com extração opt-in de preferências/restrições pelo Agente Pessoal (#183, sem notas 1–5 por item nem checagem estruturada de aberto/preço). |
| **Onda 1 · P0 (LGPD)** | **RF-02** *(parcial)* | Exportar dados e apagar conta | **Parcial no MVP → P0 pós-entrega** | Consentimento granular de voz (`X-Consentimento-Voz`), opt-in pós-rolê (#183/#194) e expurgo automático de 30 dias (#131) já operam. Rotas de **exportação JSON dos próprios dados** e **exclusão autônoma de conta** com anonimização (`ex-membro`) são a prioridade máxima pós-entrega por conformidade plena com o art. 18 da LGPD (`R-01`). |
| **Onda 1 · P1** | **RF-26** | Confirmação de presença no plano escolhido | **Adiado (Onda 1 pós-entrega)** | Alto valor (reduz *no-show* e alimenta a lista real de presentes na divisão `RF-32`) com baixo esforço sobre `Sala` após o status `orquestrado`. |
| **Onda 1 · P1** | **RF-36** | Confirmação de que o encontro aconteceu | **Adiado (Onda 1 pós-entrega)** | Alto valor para fechar a métrica real de conversão presencial (`R-06`, evitando métrica de vaidade); encaixa em 1 toque na Etapa 5 (Pós-Rolê, #183). |
| **Onda 1 · P1** | **RF-24** | Modo "palavra final do organizador" | **Adiado (Onda 1 pós-entrega)** | Baixo esforço (`modo_decisao` na `Sala`), mas no piloto o modo de votação múltipla (`RF-25`) atendeu 100% dos grupos; entra como configuração opcional pós-entrega. |
| **Onda 2 · P2** | **RF-18** | Negociação privada de orçamento | **Adiado (Onda 2 pós-entrega)** | Alto valor em salas sem opções (#189), porém carrega **alto risco de privacidade e constrangimento social (`R-02`/`RNF-02`)**: abordar um participante isolado exige protocolo formal para nunca permitir que o grupo infira quem travou o teto. No MVP, o sistema exibe apenas o motivo agregado sem atribuição (`motivo_sem_sugestoes`, PR #199). |
| **Onda 2 · P2** | **RF-14** | Regra de preferência de datas do organizador | **Adiado (Onda 2 pós-entrega)** | Valor incremental; o cruzamento atual (`RF-13`) já prioriza maior quórum e data mais próxima. Entra como ordenação configurável sobre `janelas_comuns`. |
| **Onda 2 · P2** | **RF-12** | Prazos de resposta e ação padrão | **Adiado (Onda 2 pós-entrega)** | Exige agendador persistente (`cron`/worker) e notificações (`RF-41`) para avançar etapas automaticamente; no MVP, o organizador pode disparar manualmente ou usar geração automática ao completar `participantes_esperados` (PR #199). |
| **Onda 2 · P2** | **RF-41** | Notificações agrupadas (push/e-mail) | **Adiado (Onda 2 pós-entrega)** | Depende de Web Push / provedor SMTP e worker contínuo fora do modelo *scale-to-zero* (ADR 0021); no MVP, a coordenação usa o link de convite e resumo pronto para WhatsApp (`RF-27`). |
| **Onda 2 · P2** | **RF-06** | Iniciativa proativa da IA | **Adiado (Onda 2 pós-entrega)** | Depende de salas fixas recorrentes, histórico multi-encontro e canal de notificação ativa (`RF-41`) para não virar spam (`R-04`). |
| **Removido do MVP** | **RF-31** | Lançamento por foto da nota fiscal (OCR) | **Removido formalmente do MVP** | A multimodalidade entregue pelo grupo é **texto + voz no campo de horários** (`RF-47`, ADR 0017), enquanto o pós-rolê já entrega lançamento de gastos, rateio exato em `Decimal`/`Fraction` e Pix BR Code (#133/#134) sem risco adicional de retenção de imagens sensíveis (`R-09`). ID preservado sem reutilização. |

### Fechamento das questões em aberto da Seção 6 (`requisitos.md`)

- **Resolvidas e implementadas no MVP:**
  - *Questão 3 (regra de justiça):* adotado o algoritmo determinístico da **Menor Miséria** ([ADR 0013](0013-deslocamento-e-menor-miseria.md), status `aceita`).
  - *Questão 5 (visibilidade de votos e dívidas):* placar agregado público com voto individual secreto (`RF-25`) e rateio/Pix visíveis apenas ao pagador, ao organizador e a cada devedor para a própria parcela (`RF-32`–`RF-34`, Issue #133).
- **Adiadas formalmente para extensões pós-MVP:**
  - *Questões 1 e 2 (valores padrão de prazos e iniciativa da IA):* acopladas aos `RF-06` e `RF-12` (Onda 2).
  - *Questão 6 (`RF-23`, caronas otimizadas):* exige otimizador VRP/capacidade de veículos; mantido fora do MVP.
  - *Questão 7 (`RF-20`, rolê em casa de alguém):* fora do catálogo 2FA de estabelecimentos do DF; mantido fora do MVP.
  - *Questão 8 (GTFS real da SEMOB-DF em `RF-21`/`RF-22`):* substituído no MVP pelo motor determinístico Haversine calibrado nas 35 RAs do DF ([ADR 0013](0013-deslocamento-e-menor-miseria.md)); integração GTFS fica como evolução pós-entrega.
  - *Questão 9 (`RF-46`, imprevistos/meteorologia e alertas em tempo real):* `Could` dependente de APIs externas de clima e mobilidade; adiado para extensões futuras.

## Justificativa e evidências

- **Coerência com o recorte de 7 semanas e com a infraestrutura de custo zero no piloto:** o [ADR 0021](0021-serving-producao-custo-e-build-vs-buy.md) adota Azure Container Apps em *scale-to-zero* (`minReplicas: 0`) e Supabase Free. Funcionalidades dependentes de workers 24×7, disparo de e-mail/SMS ou push (`RF-06`, `RF-12`, `RF-41`, OTP pago do `RF-42`) exigiriam novos serviços externos e orçamento recorrente incompatíveis com a premissa P12.
- **Priorização guiada por privacidade (`RNF-01`/`RNF-02`):** no piloto real (#137), privacidade e confiabilidade das sugestões foram os fatores críticos; por isso, `RF-02` (exportação/exclusão de conta) recebe **P0** e `RF-18` (negociação privada) só entra após especificação dedicada de mitigação de inferência social.
- **Alinhamento com entregas reais já validadas:** o fluxo entregue cobre ponta a ponta criação de sala, entrada privada nos 4 campos (texto + voz `RF-47`), geração multiagente + RAG 2FA/base aberta, votação múltipla (`RF-25`), resumo WhatsApp/agenda (`RF-27`/`RF-28`), divisão de conta com Pix BR Code (`RF-30`/`RF-32`/`RF-33`/`RF-34`) e aprendizado pós-rolê opt-in (`#183`).

## Riscos e limitações

1. **Conformidade LGPD incompleta para autoatendimento (art. 18) até a conclusão do P0 (`RF-02`):** hoje os dados expiram em 30 dias (ADR 0008), mas o usuário ainda não consegue exportar seu histórico em JSON nem apagar a própria conta pela interface sem intervenção operacional.
2. **Métrica de conversão presencial não fechada no app (`RF-36`):** sem a pergunta de um toque pós-encontro, o app mede até a orquestração/votação/despesas, não o comparecimento real (`R-06`).
3. **Autenticação baseada em senha (`RF-42`):** manter e-mail + senha exige cumprir integralmente o baseline OWASP de hash (PBKDF2 ≥ 600.000 iterações ou Argon2id, rastreado na Issue #195) para evitar risco `R-01`.
4. **Salas sem sugestão viável sem renegociação assistida (`RF-18`):** enquanto `RF-18` não entra, o grupo depende de ajuste manual após ler `motivo_sem_sugestoes` agregado.

## Como vamos validar

- **Critério imediato (Issue #198):**
  - 100% dos requisitos em [docs/produto/requisitos.md](../produto/requisitos.md) possuem status explícito (`Implementado`, `Parcial`, `Reenquadrado`, `Adiado` ou `Removido`), sem nenhum `Must` silenciosamente ausente e sem reutilização de IDs;
  - Seção 6 (questões em aberto) reconciliada com as decisões reais do MVP;
  - Relatório Técnico Final (Issue #138) referencia este ADR ao descrever limitações e trabalhos futuros.
- **Critério de entrada para qualquer item promovido das Ondas 1 e 2:**
  - Criação de ADR específico antes da implementação (sem reescrever ADRs anteriores);
  - Testes automatizados de aceitação derivados diretamente dos cenários `QUANDO / ENTÃO` de [docs/produto/requisitos.md](../produto/requisitos.md);
  - Auditoria de zero vazamento `RNF-02` para qualquer fluxo que toque dados privados (`RF-02`, `RF-18`, `RF-42`).
