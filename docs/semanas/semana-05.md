# Semana 5 — Agentes multimodais

**Entregável:** assistente de IA multimodal, com pelo menos duas modalidades, documentação (modalidades, limitações, casos de falha e mitigação) e demonstração com evidência de uso.

**Escolha:** texto e áudio. A voz volta só no campo de horários da Tela 2 ([ADR 0017](../decisoes/0017-voz-no-campo-de-horarios.md), proposta). A foto da nota fiscal, prevista no guia, fica para depois. O trabalho é do Cauan; as demais integrantes cuidam do design e da usabilidade.

**Entrega:** [ASSISTENTE_MULTIMODAL.md](../entregas/semana-05/ASSISTENTE_MULTIMODAL.md) e [log da demonstração](../entregas/semana-05/DEMO_MULTIMODAL_LOG.txt).

## 24/11 (Cauan)

- **Diagnóstico:** nenhum conteúdo enviado pelo usuário era processado além de texto. A transcrição de 05/11 (ADR 0006) ainda existia numa branch local e funciona.
- **Interpretador do campo 2:** era o gargalo, com erros silenciosos. Texto do gabarito de 16 para 17 de 17; transcrições reais de 05/11, de 4 para 6 de 6 ([experimento](../experimentos/2026-11-24-horarios-fala.md)). Hora não usada vira pergunta. A lista do resumo passou a dizer quando a pessoa **não** pode.
- **Voz:** `src/voz/` (OpenRouter com ZDR, Groq e DeepInfra de reserva), rota com consentimento, limites e cotas; componente `voz.js` na Tela 2.
- **Medição:** 46 de 46 com voz sintética; o vocabulário com horas fazia o modelo ouvir "19h" em "nove" e foi trocado ([experimento](../experimentos/2026-11-24-voz-horarios.md)).
- **Demonstração:** `make demo-multimodal`. Trocar só a fala de uma pessoa muda a janela do grupo.
- **Para julgar mais áudios:** [eval/voz/README.md](../../eval/voz/README.md). Só arquivo e gabarito, sem mexer no código.
- **26/11, voz real da m2** ([experimento](../experimentos/2026-11-26-voz-real-m2.md)): transcrição sem erro nas frases lidas, mas o interpretador acertou 12 de 18 lidas e 1 de 10 falas livres, com 12 erros silenciosos no total (data dita como "6 de novembro" apaga o horário sem perguntar). O interpretador e o backend da voz foram para a main no PR #92: nas mesmas falas, 15 certas contra 10 do antigo. Depois, as regras foram corrigidas para datas ditas, "sem hora pra voltar", "ir embora às 20h" e "quer dizer" (30 de 30, mas agora são frases de desenvolvimento), e a m3 ganhou 10 falas livres novas.
- **26/11, voz real da m3** (gravada antes da correção): nas 17 frases lidas que nenhuma correção viu, 13 certas e 3 erros silenciosos (o antigo tinha 5 e 11). As falas livres novas e 18 lidas inéditas ficaram para uma quarta pessoa (m4).
- **26/11, voz real da m4** (primeiro conjunto cego de verdade): lidas inéditas, 16 de 18 com a correção (11 no interpretador antigo); falas livres, 4 de 10, com 5 erros silenciosos: "sábado dia 14" vira dois sábados, "de segunda a quinta" inclui hoje e "quinta" dita numa quinta é ambígua. **Esse é o resultado do teste cego no relatório.** Depois, as regras foram corrigidas para esses casos e para os da m3 ("sexta dia 13", dias seguidos, hoje dito pelo nome, "não posso, das 7 em diante", "eu almoço", "fim do dia"); um novo número de acerto precisa de falas novas.
- **Roteiro de gravação:** 30 gravações para cada uma de duas pessoas ([roteiro](../../eval/voz/roteiro.md)): 18 frases lidas, 10 falas livres (conjunto cego) e 2 testes de falha. O gabarito foi escrito sem rodar o interpretador sobre elas.

### Pendências

- Acordo do grupo sobre o ADR 0017; depois, atualizar o `GUIA_OFICIAL_PROJETO.md` (ainda diz "sem voz") e a situação do ADR 0009.
- Gravações de `m2` e `m3`, com o termo novo, e revisão do gabarito por outra pessoa; confirmação de quem gravou em 05/11.
- Teste com microfone real no Android e no iPhone.
- Chave da OpenRouter no servidor publicado: sem ela, o botão não aparece.
- RNF-14: os agentes passaram de 60 s em uma rodada (64,9 s). O juiz dos cartões precisa de limite de tempo com reserva por regras.
- A lista do resumo da Tela 2 mostra o código da macrorregião ("oeste_proximo") em "Saindo de" (`perfil.js`), para quem cuida da tela.
