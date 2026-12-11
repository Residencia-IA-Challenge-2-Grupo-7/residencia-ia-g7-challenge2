# 0026 — Funil de cartões: triagem antes da busca, grupo inteiro primeiro e fallback com o veto de distância

- **Status:** aceita, parcialmente substituída por [0030](0030-sem-teto-maximo-de-deslocamento.md)
- **Data:** 2026-12-10
- **Semana do roadmap:** 6

> **Nota (0030, 2026-12-11):** a parte desta decisão que dava ao fallback o mesmo veto de distância de 75 min dos agentes está substituída: não há mais teto máximo de deslocamento em nenhum caminho — a distância ordena pela Menor Miséria, não veta. O restante (triagem antes da busca, grupo inteiro primeiro e a explicação com menos de 3 cartões) segue valendo. O corpo abaixo fica intacto como registro da decisão original.

## Contexto

Em produção (09–10/12), o multiagente entregou em média 1,5 cartão, convergiu em metade das salas e caiu no motor de regras em 4 de 14 salas que geraram; no piloto com usuários, 1 e 0 cartões (issue #189). O [experimento de 10/12](../experimentos/2026-12-10-rendimento-cartoes.md) mediu as causas:

- a Pesquisa gastava vagas de candidato com lugares que a Validação vetaria de qualquer jeito (30 das 82 ocorrências de veto eram de horário);
- a pontuação da Logística mede só quem vai: um lugar numa janela "3 de 4 podem" pontua mais que um em que todos cabem (0,90 contra 0,67 no cenário de controle) e tomava a vaga dele;
- quando o grafo concluía que nenhum lugar passa, o motor de regras assumia como fallback sem o veto de distância e mostrava os lugares que os agentes vetaram (pior trajeto de 148 a 182 min no cenário padrão).

A restrição da issue: elevar os cartões sem afrouxar sigilo (RNF-02), dados reais (RNF-03) e cálculos determinísticos (RNF-04).

## Opções consideradas

1. **Afrouxar limiares** (subir os 75 min, tratar orçamento pelo teto médio): mais cartões, mas contra a Menor Miséria ([ADR 0013](0013-deslocamento-e-menor-miseria.md)) e contra a restrição da issue. Descartada.
2. **Avaliar cada lugar na melhor janela, e não na primeira em que abre:** nenhum lugar resgatado nos cenários (H1 do experimento). Adiada até as salas do piloto.
3. **Fallback só quando o grafo falha (erro):** respeita os vetos, mas deixaria quase todo grupo com alguém vegetariano sem cartão, porque a base quase não comprova a opção.
4. **Usar melhor os vetos que já existem (escolhida):** triagem antes da busca, prioridade ao grupo inteiro e o mesmo veto de distância no fallback.

## Decisão

- **Triagem:** antes da primeira busca, a Validação tira da base os lugares que vetaria com certeza sem calcular deslocamento: fechado ou encerrado em todas as janelas, sem comprovação da restrição, ou consumo acima do teto de alguém presente na janela que a Logística vai usar (`validacao.triagem_sem_deslocamento`).
- **Grupo inteiro primeiro:** a Logística ordena em dois blocos (todos podem; janela parcial), cada um pela pontuação. O grafo só para de pesquisar com 3 cartões do grupo inteiro; os de janela parcial completam as vagas quando as voltas acabam.
- **Fallback com o veto de distância:** como fallback do multiagente, o motor de regras descarta o lugar que deixa alguém a mais de 75 min (`vetar_deslocamento=True`). Sozinho, com o multiagente desligado, continua usando a distância só na nota, como na Tela 3. A restrição continua como aviso nele ("confirme no local").
- **Explicação:** com menos de 3 cartões, a sala recebe os até 2 motivos que mais pesaram e uma ação para cada, sem citar ninguém.

## Justificativa e evidências

- **Nenhum limiar mudou.** A triagem só antecipa vetos certos: o transporte nunca é negativo, então consumo acima do teto implica consumo mais transporte acima do teto. Um teste confere, lugar a lugar nos 289 da base, que nada tirado da busca passaria na Validação completa.
- **Grupo inteiro primeiro** é a Menor Miséria aplicada a quem nem pode ir: deixar alguém de fora é o pior trajeto possível. No grafo com a base curada, o controle passou de 3 cartões em 3 voltas para 4 cartões em 2, todos com o grupo inteiro.
- **O fallback deixou de contradizer os agentes:** no cenário padrão, de 4 cartões a 148–182 min para 0 cartões com a explicação. O grupo com pessoa vegetariana continua recebendo cartões, todos a até 75 min.
- Números completos no experimento.

## Riscos e limitações

- **Mais salas sem cartão** em grupos muito espalhados, onde antes apareciam lugares a 2–3 h. É o comportamento desejado, mas pode frustrar; a explicação diz o que mudar.
- **Mais voltas** quando não há 3 lugares com o grupo inteiro: até as 2 voltas extras de sempre (`MAX_VOLTAS_PESQUISA`). Observar o RNF-14 em produção.
- **A restrição continua sem comprovação no fallback:** o cartão pede para confirmar no local. Resolver isso é cobertura da base, não regra.
- **Sigilo da explicação:** cita o motivo só com 3 ou mais pessoas e quando ele atingiu mais de 1 lugar; o texto passa pelas mesmas frases que reprovam um cartão. Com 3 pessoas, "a distância pesou" ainda diz que alguém mora longe, sem dizer quem.
- **Os vetos do `/metrics` mudam de escala:** os de horário caem porque esses lugares nem chegam à Validação.
- O motor de regras sozinho ainda não prioriza o grupo inteiro.

## Como vamos validar

- **Critério de aceite da #189:** as salas do piloto, reprocessadas com `eval/diagnosticar_funil.py`, têm 3 ou mais cartões ou recebem a explicação.
- **Produção:** `taxa_3_ou_mais_cartoes`, `fallback_por_causa` e `fallback_sem_cartoes` no `/metrics`; a meta de fallback do experimento é ficar abaixo de 28,6%.
- **Regressão:** a suíte cobre a segurança da triagem, a ordem em dois blocos, a convergência, o anonimato da explicação e o fallback sem trajeto acima de 75 min.
