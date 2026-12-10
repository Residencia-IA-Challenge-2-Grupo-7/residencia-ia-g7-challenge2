# Slides finais — Semana 7 (issue #139)

Conteúdo pronto para montar a apresentação (PPT/ODP/Google Slides) da demo final.
Cada slide traz o título, os bullets na tela e a nota de apresentador. Os números
citados são os medidos no projeto — fonte indicada em cada slide.

---

## Slide 1 — Abertura

**Na tela**
- Qual o Plano? — Orquestrador de Rolês
- "Empoderando pessoas com IA para compreender melhor, decidir melhor e viver melhor."
- Residência em IA · Instituto Eldorado + UnB · Grupo 7 · Challenge 2 (Qualidade de Vida)

**Nota:** apresentar o problema em uma frase: amigos querem se encontrar, mas a combinação morre no dinheiro sem graça de falar, no "onde?" e no deslocamento desigual.

## Slide 2 — Essential Question e recorte

**Na tela**
- Como sistemas de IA podem ajudar amigos a transformar a vontade de se encontrar em encontros reais, de forma justa para todos?
- Recorte do MVP: grupos que já se conhecem, no DF, pelo navegador (nada para instalar)

**Nota:** o Modo Descoberta (grupos de desconhecidos) foi desenhado na visão do produto, mas ficou fora do MVP — decisão no ADR 0002.

## Slide 3 — A jornada em 5 atos

**Na tela**
1. Criar sala e convidar (link/código; convidado entra sem conta)
2. Cada pessoa preenche os **4 campos secretos**: de onde sai, horários, teto de gasto, o que anima fazer
3. IA gera 3–4 cartões viáveis (lugar real, custo e tempo por pessoa)
4. Votação e plano fechado (WhatsApp + agenda .ics)
5. Pós-rolê: divisão da conta e Pix copia e cola + aprendizado pessoal

**Nota:** a demo ao vivo percorre exatamente esses atos (roteiro em `docs/entregas/roteiro-demo-e-checklist-release.md`).

## Slide 4 — Privacidade por construção (RNF-02)

**Na tela**
- Tetos individuais ficam no **Cofre** privado do servidor — nunca em prompt, resposta da API ou log
- Cartão público mostra só agregado ("cabe no orçamento do grupo"), nunca o teto de ninguém
- Medido no piloto: `privacidade_rnf02 = 1,0` nas 2 rodadas, 0 vazamentos observados

**Nota:** ser honesto sobre o outro número: a privacidade **percebida** foi de 44% no piloto — o sistema guarda o segredo, mas a interface ainda precisa convencer disso (issue #197).

## Slide 5 — Multiagente determinístico primeiro

**Na tela**
- 5 agentes em grafo LangGraph: Pessoal → Pesquisa (RAG) → Logística → Validação → Comunicação + Juiz
- O que é cálculo fica em código determinístico: horários, deslocamento nas 35 RAs, Menor Miséria, veto por orçamento/restrição
- LLM só onde há linguagem: planejar a busca, escrever o cartão, revisar tom e sigilo
- Fallback determinístico total se o LLM falhar

**Nota:** a fronteira ML × LLM × código determinístico é a tese técnica do relatório final (#138).

## Slide 6 — Base de conhecimento

**Na tela**
- 289 lugares curados em 2 fatores (vídeo TikTok do DF + conferência: preço, horário, GPS) com embeddings
- 79 equipamentos oficiais do DF (GDF/SECEC/IBRAM) somados à busca
- Retreino semanal com gate de regressão e rollback (#162); drift monitorado em 3 camadas (#160)

**Nota:** lugar inventado é o erro que não pode acontecer (RNF-03) — por isso preço/horário/link são preenchidos por código, nunca gerados pelo LLM.

## Slide 7 — Benchmarks que decidimos com números

**Na tela**
- LLM pura × RAG (Semana 3): LLM pura acertou 0/18 perguntas do DF e inventou lugares; a vencedora por critério objetivo foi **RAG sem gerar texto** (0 alucinação, custo zero), e para linguagem natural usamos **RAG + busca vetorial** (18/20, Recall@3 16/18, MRR 0,83)
- É por isso que a recuperação importa mais que o modelo

**Nota:** tabela completa na revalidação consolidada de 08/12 (#163).

## Slide 8 — Piloto com usuários reais (10/12)

**Na tela**
- 6 pessoas de fora da equipe, 2 rodadas, em produção
- Geração dentro do SLA (RNF-14): trace de 35,1 s (R1) e 16,1 s (R2)
- Compreensão dos cartões: 12/12 respostas certas
- Clareza percebida 70%, satisfação 75%, privacidade percebida 44% (meta 80%)

**Nota:** o piloto também achou o gargalo honesto: o grafo entregou 1 e 0 cartões (vetos de deslocamento/horário/orçamento) — é a issue #189, não um slide escondido.

## Slide 9 — Custo e operação

**Na tela**
- Custo medido no piloto: US$ 0,0104 na R1 (multiagente, 1 cartão) + US$ 0,0089 na R2 (fallback) — HTTP `/metrics` expõe custo, latência p95 e SLOs sem PII (#159/#193)
- Deploy a cada merge na `main`: testes → imagem GHCR → Azure Container Apps (scale-to-zero)
- Observabilidade: Langfuse (traces por sala, custo por chamada, scores do Juiz)

**Nota:** custo em produção foi 4–10× o dos experimentos controlados — diagnosticado e em tratamento na #190.

## Slide 10 — Limitações assumidas

**Na tela**
- Rendimento de cartões em salas reais (vetos duros zeram grupos com teto baixo + restrição + deslocamento longo)
- Fidelidade dos cartões em produção abaixo do benchmark (#188)
- Voz no campo de horários existe, mas passou despercebida no piloto (#197)
- Sem OCR de nota fiscal: o pós-rolê é lançamento manual com Pix BR Code (conforme)

**Nota:** limitação documentada vale mais que número bonito — todas têm issue aberta com critério de aceite.

## Slide 11 — Encerramento

**Na tela**
- O que o projeto provou: é viável orquestrar um rolê com IA mediadora, sem expor o orçamento de ninguém, com custo de centavos por sala em produção
- Próximos passos mapeados: rendimento de cartões (#189), privacidade percebida (#197), backlog de produto (#198)

**Nota:** fechar convidando a banca para a demo ao vivo (ou o vídeo backup, se a rede falhar).
