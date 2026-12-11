# 0030 — Sem teto máximo de deslocamento: distância ordena, não veta

- **Status:** aceita
- **Data:** 2026-12-11
- **Semana do roadmap:** 6

## Contexto

A Validação vetava qualquer lugar em que alguém levasse mais de 75 min de trajeto (`TEMPO_ACEITAVEL_MIN`), e o fallback do motor de regras fazia o mesmo quando o grafo não entregava cartão ([ADR 0026](0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md)). O lugar sem nenhuma estimativa de trajeto (sem coordenadas) também era vetado no caminho do grafo, embora o fallback já o admitisse — a nota de justiça é 30 nesse caso e o cartão diz "tempo de chegada ainda não calculado".

A evidência do funil (#189/#207) não sustenta o veto como gargalo: nas 8 células do diagnóstico do piloto, deslocamento **nunca** foi o motivo único de um veto (0/8), e o orçamento domina — na sala R1 ele reconstrói como veto de 100% dos lugares avaliados. Remover o veto de deslocamento, portanto, **não garante** ≥ 3 cartões no piloto; ele só deixa de descartar, por tempo puro, lugares que passam nos vetos que continuam vivos (horário, orçamento com transporte, restrição).

## Opções consideradas

1. **Teto de 90 ou 120 min:** continuaria vetando lugares só pelo tempo, com um limiar igualmente arbitrário e calibrado pelo estimador atual; trocaria um corte sem evidência por outro.
2. **Manter o veto de 75 min:** preserva o comportamento anterior, mas mantém a contradição com o fallback solo (que já admitia trajetos longos só ordenando pela nota) e com o caso sem estimativa.
3. **Teto por texto livre** (ex.: a pessoa declara até quanto tempo topa viajar): a Tela 2 não coleta esse campo hoje; criá-lo é mudança de produto e de contrato, fora desta decisão.
4. **Remover o veto só em um dos caminhos** (grafo ou fallback): deixaria os dois motores discordando sobre o mesmo lugar — o fallback continuaria mostrando o que o grafo vetou, ou o inverso.
5. **Sem teto máximo (escolhida):** a distância sai dos vetos nos dois caminhos e passa a valer só na ordenação (Menor Miséria, [ADR 0013](0013-deslocamento-e-menor-miseria.md), que segue intacta).

## Decisão

- **Não há máximo de viagem.** Nenhum lugar é descartado só porque o trajeto de alguém passa de 75 min — nem quando há estimativa, nem quando não há (todos `None`/sem coordenadas, alinhando o grafo ao fallback, que já admitia esse caso com nota 30 e o aviso "tempo não calculado").
- Vale a melhor opção mais perto: a Menor Miséria ordena (pior trajeto e desigualdade penalizam a nota), e o trajeto de 120 min dentro de horário, orçamento e restrição passa, ordenando depois de um de 40 min.
- `escolher_meio` fica **intacto**: os 75 min continuam sendo só o critério de escolha do meio de cada pessoa (o mais barato que chega em até 75 min; se nenhum chega, o mais rápido). Não é teto de entrega.
- Orçamento (consumo + transporte contra o teto secreto de cada um), horário e restrição continuam vetando, nos dois caminhos.

## Justificativa e evidências

- **O veto nunca decidiu sozinho no piloto** (#207): deslocamento como motivo único é 0 nas 8 células; o gargalo é o orçamento (100% na R1 reconstruída). Sem teto, o padrão dos cenários de teste sai de 0 para 1 lugar viável e o controle passa de 21 para mais de 21 no gabarito por janela comum — ganho real, mas ainda sem promessa de ≥ 3 cartões onde o orçamento fecha tudo.
- **Coerência entre caminhos:** solo, o motor de regras já usava a distância só na nota; com o veto removido, grafo e fallback passam a concordar, e "sem estimativa" deixa de ser veto num caminho e admissão noutro.
- **A ordenação já trata o problema certo:** a Menor Miséria pune o pior trajeto, então um lugar longe demais perde para um mais perto sempre que os dois passam nos vetos vivos; vetar por tempo além disso só esvazia a sala.
- Números antes/depois desta mudança estão no experimento da tarefa, com o mesmo instrumento (`eval/diagnosticar_funil.py`) mais a sonda do fallback.

## Riscos e limitações

- **O fallback pode entregar trajetos longos como melhor esforço.** Sem o veto, um grupo espalhado pode receber cartões de 2–3 h quando é isso que a base oferece dentro de horário e orçamento. É a melhor opção disponível, não uma recomendação de que o trajeto é bom; a nota de justiça e os tempos seguem visíveis no cartão. Calibrar o estimador de tempo (hipótese H2 do experimento de 10/12) continua pendente e pode mudar os tempos sem mudar esta decisão.
- **A chave `deslocamento` zera no `/metrics`:** o conjunto canônico da telemetria mantém a chave pela série histórica, mas ela deixa de receber vetos — quem ler a série precisa saber que o zero é a decisão, não ausência de medida. No diagnóstico do funil, o motivo sai da lista.
- **Sem estimativa continua sem saber:** admitir o lugar sem coordenadas não aprova o trajeto; aprova a ausência de veto por tempo. A nota 30 e o aviso no cartão já existem para esse caso.
- **Não destrava o piloto:** onde o orçamento (consumo + transporte) veta tudo, nada muda — a explicação acionável continua sendo a do orçamento/restrição, como no #207.

## Como vamos validar

- **Testes:** um trajeto de 120 min dentro dos vetos vivos passa nos dois caminhos e ordena depois de um de 40 min; o caso todos-`None` passa no grafo; orçamento continua vetando trajeto longo e curto; `escolher_meio` inalterado.
- **Diagnóstico:** `eval/diagnosticar_funil.py` antes/depois nos cenários padrão e controle, comparado às expectativas declaradas antes da mudança (padrão 0 → 1; controle 21 → mais de 21 no gabarito; piloto sem destravar).
- **Produção:** `vetos_por_motivo.deslocamento` no `/metrics` tende a zero a partir da mudança, e `taxa_3_ou_mais_cartoes`/`fallback_sem_cartoes` são acompanhados sem promessa de salto onde o orçamento domina.
