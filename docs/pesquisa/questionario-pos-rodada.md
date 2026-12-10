# Questionário pós-rodada: validação do app em produção

- **Status:** v1.0 (2026-12-09), fixado antes da primeira rodada
- **Protocolo:** [experimento de 09/12](../experimentos/2026-12-09-validacao-usuarios-producao.md) (métricas M3 e M4)
- **Quem responde:** cada participante de uma rodada, logo depois do aviso "Rolê orquestrado com sucesso!"
- **Duração estimada:** 5 minutos
- **Formato:** Google Forms, anônimo, sem coleta de e-mail, respondido no próprio celular e sem a equipe olhando

As escalas, os itens invertidos **(R)** e a coluna "Não se aplica" seguem o [questionário de validação](questionario-validacao.md#escalas). Aqui só se usa a escala **C** (concordância, de 1 = "Discordo totalmente" a 5 = "Concordo totalmente").

## Configuração no Google Forms

- Uma seção por bloco. Não ativar "Coletar e-mails" nem "Limitar a 1 resposta" (essa opção exige login no Google).
- Blocos 2, 3, 4 e 5: **"Grade de múltipla escolha"**, com os 5 pontos rotulados e a coluna "Não se aplica". Ativar "Embaralhar ordem das linhas" e não exigir resposta em todas as linhas.
- A pergunta **1.3** fica **no fim da seção do bloco 4**, e não no bloco 1. O Forms só desvia quando a seção termina: no bloco 1, o "Sim" pularia os blocos 2 a 4. Ela é do tipo "Múltipla escolha" com **desvio de seção**: "Sim" vai para o bloco 5; as outras respostas vão para o bloco 6. O código continua 1.3, e o consolidador a reconhece pelo texto.
- A pergunta **1.1** é obrigatória (sem ela, a resposta não se liga a uma rodada). As demais são opcionais.
- A marca (R) e os códigos dos itens não aparecem no formulário.
- Exportar as respostas em CSV pelo Planilhas Google, **sem** a coluna "Carimbo de data/hora" ao salvar no repositório: junto com o código da rodada, o horário exato ajuda a identificar quem respondeu.

---

## Texto de abertura

> Obrigado por testar o app! Este questionário faz parte de um projeto acadêmico e leva cerca de 5 minutos.
>
> As respostas são anônimas: não pedimos nome, e-mail nem dados que identifiquem você, e os resultados serão apresentados só de forma agregada. Não pergunte nem informe aqui seu limite de gasto, seu endereço ou seus horários. Você pode pular perguntas ou parar a qualquer momento.
>
> Ao continuar, você declara ter 18 anos ou mais e concorda em participar.

## Bloco 1: Sobre a rodada

**1.1** Código da rodada (o facilitador informa)
R1 · R2 · R3 · R4

**1.2** Você já tinha usado este app antes de hoje?
Sim · Não

**1.3** Você usou o microfone para dizer seus horários? *(no Forms, fica no fim do bloco 4: ver "Configuração no Google Forms")*
Sim · Não, preferi digitar · Não vi essa opção

## Bloco 2: Os cartões de sugestão (C)

**2.1** Sobre os cartões com as sugestões de lugar:
- a. Entendi por que cada lugar foi sugerido para o grupo.
- b. Ficou claro quanto eu gastaria em cada opção.
- c. Ficou claro quanto tempo eu levaria para chegar.
- d. **(R)** Fiquei em dúvida sobre o que algum cartão queria dizer.
- e. As informações dos cartões bastaram para eu votar.

## Bloco 3: Privacidade (C)

**3.1** Sobre o que você informou no app:
- a. Eu me senti seguro(a) informando meu limite de gasto.
- b. **(R)** Achei que outras pessoas da sala poderiam ver meu limite de gasto.
- c. **(R)** Achei que outras pessoas da sala poderiam ver de onde eu ia sair.

## Bloco 4: A experiência (C)

**4.1** Sobre combinar o rolê pelo app:
- a. Eu usaria o app para combinar o próximo rolê com meus amigos.
- b. Combinar pelo app deu menos trabalho do que combinar pelo WhatsApp.
- c. **(R)** Em algum momento não soube o que fazer no app.
- d. O lugar escolhido combinou comigo.
- e. **(R)** A escolha pareceu favorecer algumas pessoas do grupo.

## Bloco 5: O microfone (C)

Só para quem respondeu "Sim" na 1.3.

**5.1** Sobre usar o microfone:
- a. O texto que apareceu depois que falei estava certo.
- b. Falar foi mais fácil do que digitar os horários.
- c. **(R)** Fiquei desconfortável em falar meus horários em voz alta.

## Bloco 6: Como vocês combinam hoje

**6.1** Pense no último rolê que o seu grupo combinou por mensagens (WhatsApp ou outro). Quanto tempo passou entre a primeira mensagem e a decisão de onde e quando ir?
Menos de 15 minutos · De 15 a 60 minutos · De 1 a 3 horas · De 3 a 24 horas · Mais de 1 dia · Não lembro

**6.2** O que mais atrapalhou ou deu trabalho no app hoje? (resposta aberta, opcional)

**6.3** O que mais ajudou? (resposta aberta, opcional)

## Encerramento

> Obrigado! Suas respostas ajudam a melhorar o app antes da entrega final.

---

## Plano de análise

Fixado junto com o questionário, antes da primeira rodada.

**Preparação dos dados**

1. Inverter os itens (R) antes de qualquer conta: nota invertida = 6 − nota.
2. "Não se aplica" e respostas em branco ficam fora, sem virar "Neutro".
3. Marcar como suspeita a resposta que concorda (4 ou 5) com 3.1a e também com 3.1b sem inverter, porque as duas dizem o contrário. Reportar quantas foram e se o resultado muda sem elas.
4. Quem marcou "Sim" na 1.2 conta no total, mas o resultado também é mostrado sem essas pessoas.

**Indicadores e metas**

A **concordância de um bloco** é a porcentagem de respostas com nota 4 ou 5, depois de inverter os itens (R), somando todas as pessoas e todos os itens do bloco que têm meta. Cada item também é reportado sozinho, com a distribuição completa das notas.

| Métrica do protocolo | Itens | Meta |
|---|---|---|
| M3, clareza percebida | 2.1a–e | ≥ 80% de concordância |
| M4, privacidade percebida | 3.1a–c | ≥ 80% de concordância |
| M4, satisfação | 4.1a–b | ≥ 80% de concordância |
| Facilidade de uso, sem meta | 4.1c | Descritivo; cruzar com as ajudas anotadas na ficha |
| Justiça percebida (RNF-13), sem meta | 4.1d–e | Descritivo |
| Voz percebida, sem meta | 5.1a–c | Descritivo; a medida principal da voz é a observação (M2) |
| Referência para a M1 | 6.1 | Distribuição das respostas |

**Cuidados na interpretação**

- Sempre reportar o *n* junto com as porcentagens. Com 10 pessoas, cada uma vale 10 pontos percentuais.
- A 6.1 mede o tempo **corrido** de uma conversa espalhada ao longo de horas; a M1 mede uma sessão concentrada, com todos juntos. Servem de contexto uma para a outra, não de comparação direta.
- Amostra de conveniência: os resultados não representam o público em geral.
