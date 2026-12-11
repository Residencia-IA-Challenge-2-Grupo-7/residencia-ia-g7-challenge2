# 0028 — Sair da sala, remover participante e apagar sala

- **Status:** aceita
- **Data:** 2026-12-11
- **Semana do roadmap:** 7

## Contexto

A issue #216 (teste interno de 10/12) registrou que não havia nenhuma forma de sair de uma sala, de o organizador remover alguém ou de apagar uma sala criada: quem entrava por engano ficava preso até o expurgo LGPD de 30 dias. Era preciso definir os efeitos colaterais sobre contadores, votos, sugestões já geradas, geração automática, despesas do pós-rolê, vínculos de conta (`usuario_salas`) e log pessoal — sem vazar dado individual (RNF-02).

## Opções consideradas

1. **Remoção em votação mantém as sugestões e só tira o voto de quem saiu.** Pró: menos destrutiva. Contra: os cartões, a janela comum e a nota de justiça foram calculados com o grupo antigo (teto do grupo, horários e deslocamento de quem saiu); manter a votação mediria preferências de um grupo que já não é o da sala.
2. **Remoção em votação volta para coleta, descartando sugestões, janela, votos, resultado e motor.** Pró: a pergunta volta a ser feita ao grupo real; o painel avisa genericamente que houve descarte. Contra: exige regenerar, e quem já tinha votado precisa votar de novo.
3. **Decrementar `participantes_esperados` a cada saída.** Pró: o número voltaria a fechar sozinho. Contra: mudaria a meta que só o organizador define e poderia disparar geração automática com um grupo menor que o pretendido, sem ninguém pedir.
4. **Permitir remoção mesmo após o rolê orquestrado, limpando referências nas despesas.** Pró: saída sempre possível. Contra: rateios já calculados perderiam pagador/devedor e a soma deixaria de fechar; desfazer ponta de divisão financeira é pior que bloquear e oferecer apagar a sala.

## Decisão

`DELETE /api/salas/{codigo}/participantes/{pid}` com o token do próprio participante (sair) ou do organizador (remover outro), e `DELETE /api/salas/{codigo}` só com o token do organizador — ambos com rate-limit dedicado. Em votação, a Opção 2: volta para `coletando` com sugestões/votos/resultado descartados e aviso genérico no painel. `participantes_esperados` não muda sozinho: saem dos contadores derivados (`confirmados_total`, `preencheram`, `votaram`, `pode_gerar_sugestoes` e a avaliação de geração automática), e o organizador ajusta a meta pela rota que já existe. Remoção é bloqueada (409) durante geração em andamento, após `orquestrado` e para pagador/devedor de despesa já lançada. O organizador não se remove por esta rota (mesmo nome da participante dele): sai com o token de participante ou apaga a sala.

Apagar a sala remove o agregado inteiro e os vínculos em `usuario_salas` (sem FK para `salas`, saem na mesma operação no banco e pela limpeza de contas na rota). Despesas/rateios vão junto pela cascata da sala. O `usuario_log_pessoal` não é tocado — é a memória opt-in da conta entre salas, como no expurgo LGPD; a chave por sala (`sala:<cod>:<pid>`) nunca volta a ser usada porque uma nova entrada gera pid novo.

## Justificativa e evidências

Os cartões são calculados sobre o conjunto de confirmados (janela comum, teto do grupo e Menor Miséria), então manter sugestões após uma saída responderia por um grupo que não existe mais. Não mexer em `participantes_esperados` preserva a única fonte da meta (o organizador) e evita disparo automático não pedido — a remoção só diminui confirmados, nunca completa o esperado. Bloquear após `orquestrado` e com despesa lançada mantém íntegros o Pix/rateio do pós-rolê, que guardam nome e valor por participante; para esses casos o caminho explícito é apagar a sala pelo organizador. Auth sem sondagem segue o padrão vigente: 403 genérico para token alheio/ausente, 404 para sala inexistente e, só para o organizador autenticado (que já vê o painel público), 404 para participante inexistente.

## Riscos e limitações

- Quem já votou em votação descartada precisa votar de novo após regenerar — custo aceito e avisado no painel e no modal.
- A guarda "organizador não se remove" compara nome normalizado do alvo com o nome de quem criou a sala; é a única identidade disponível entre os dois papéis e pode barrar um homônimo raro, que ainda pode sair com o próprio token.
- Remover outro participante pelo organizador não desliga o vínculo `usuario_salas` do removido (o organizador não prova qual conta é a dele sem o token dela); o vínculo deixa de ser hidratado quando a sala é apagada. Na própria partida com conta logada, o vínculo de participante é desligado — mas o papel de organizador da mesma conta, se houver, é preservado (apagar a sala limpa todos).
- No aparelho, sair limpa a credencial de participante; o token de organizador salvo pela mesma pessoa fica, por ser credencial distinta para gerir/apagar a sala. Apagar a sala limpa tudo.

## Como vamos validar

`tests/test_salas_remocao.py` (memória e SQLite): partida com o próprio token, remoção pelo organizador, não-remoção de si mesmo, erros sem sondagem, descarte em votação com contadores consistentes, geração automática pendente invalidada, bloqueios com 409 (orquestrado, pagador/devedor), apagar só com organizador derrubando sala/despesas/vínculos, rate-limit (429) e ausência de teto/origem/horário/token nas respostas novas.
