# Semana 6 — Integração completa, validação com usuários e LLMOps

**Entregável:** aplicação funcional integrada em produção, validada com usuários reais e operada com LLMOps (métricas, drift, retreino com gate e observabilidade).

Registro retroativo consolidado em 11/12/2026 (issue #138) a partir do `STATUS.md`, dos experimentos de 08–10/12 e dos fragmentos de `docs/status/` de 10/12. Os entregáveis detalhados de cada frente ficam nos experimentos e ADRs citados.

## Registro

- 2026-12-08: suíte E2E completa e medição de SLA na OpenRouter (issue #135). O baseline inicial estourou o RNF-14 (p50 = 57,327 s); com orçamento de prazo, 1 tentativa no Juiz, prompt conciso e pesquisa vetorial paralela, as 5 rodadas reais caíram para **p50 = 39,158 s, p90 = 44,911 s, max = 45,070 s**, 0 falhas e 0 vazamentos RNF-02 ([experimento](../experimentos/2026-12-08-e2e-rnf02-sla-multiagente.md)).
- 2026-12-08: detector de drift em 3 camadas com baseline versionado (issue #160). Na base real de 08/12, a camada de conhecimento já sinalizava **20/289 = 6,92%** de eventos/promoções expirados, acima do limite de 5% — sinal que depois virou o expurgo da #171 na semana 7.
- 2026-12-08: pipeline de retreino do RAG com gate de regressão e rollback (issue #162, [ADR 0022](../decisoes/0022-estrategia-retreino-rag-llmops.md)) e avaliação final consolidada da base 289+79 (issue #163, [experimento](../experimentos/2026-12-08-avaliacao-final-consolidada.md)).
- 2026-12-08: serving em produção, TCO e IaC do Azure (issue #158); teste A/B determinístico por sala (issue #161, [ADR 0020](../decisoes/0020-teste-ab-deterministico-por-sala.md)).
- 2026-12-09: auditoria completa do repositório e refatoração estrutural (PR #184): camada `src/orquestracao/` separada dos agentes especialistas, remoção de legados (Haystack, suítes antigas) e [auditoria do repositório](../auditoria_repositorio.md) publicada ([ADR 0023](../decisoes/0023-separacao-orquestracao-e-consolidacao-rag.md)).
- 2026-12-09: análises de observabilidade Langfuse pré e pós-otimização ([pré](../experimentos/2026-12-09-analise-observabilidade-langfuse.md), [pós](../experimentos/2026-12-09-analise-observabilidade-langfuse-pos-otimizacao.md)) e protocolo de validação com usuários em produção (issue #137), com metas fixadas antes da coleta.
- 2026-12-10: piloto com usuários reais — 2 rodadas, 6 pessoas de fora da equipe, em produção ([experimento](../experimentos/2026-12-09-validacao-usuarios-producao.md)): geração dentro do RNF-14 (29 s e 27 s), compreensão 12/12 e 0 vazamentos (RNF-02); clareza 70%, privacidade percebida 44% e satisfação 75%, abaixo da meta de 80%; ninguém usou a voz (4 de 6 não viram a opção). O grafo entregou 1 e 0 cartões — achado que alimentou a #189.
- 2026-12-10: conferência pós-coleta do piloto (issue #202): a anomalia da Rodada 1 (grafo com 2 membros × 3 confirmações) foi concluída como erro de anotação da ficha — a 3ª participante só entrou na sala às 13:03:42Z, depois do grafo (13:02:39–13:03:14Z); `respondeu_em` grava a entrada na sala, não a confirmação.
- 2026-12-10: melhorias dos feedbacks do piloto na sala e nas sugestões (PR #199): gratuitos aceitos no campo 4, geração automática ao completar o número esperado, `participantes_esperados` nunca abaixo de quem já entrou, trava contra geração concorrente e filtro de gratuitos também no multiagente.
- 2026-12-10: rendimento de cartões do multiagente (issue #189, PR #208 mergeado na semana 7): triagem dos vetos certos antes da busca, cartões com o grupo inteiro primeiro, reserva da Pesquisa até 10 candidatos, explicação agregada e fallback com o veto de 75 min ([experimento](../experimentos/2026-12-10-rendimento-cartoes.md), [ADR 0026](../decisoes/0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md)).
- 2026-12-10: Agente Pessoal pós-rolê ponta a ponta (issue #183, PR #187): feedback opt-in com telemetria sem PII, persistência em `usuario_log_pessoal` e Etapa 5 na UI; métricas operacionais persistentes no scale-to-zero (issue #193, PR #201) e confiabilidade do Juiz LLM com alerta de taxa de erro no `/metrics` (issue #191, PR #200).
- 2026-12-10: diagnóstico da fidelidade dos cartões (issue #188): nos 15 traces com score (31 cartões), 0 lugares fora da base e 0 RAs divergentes — o avaliador estava cego porque `mascarar_pii` apagava o prompt inteiro do span de Comunicação e a raiz não carregava os trechos-fonte ([experimento](../experimentos/2026-12-10-fidelidade-rag-diagnostico.md)); correção mergeada no PR #214, re-medição na semana 7.
- 2026-12-10: alinhamento de documentação, arquitetura, ADRs, portal MkDocs e CI/CD (issue #136, PR #211); artefatos finais de release criados em `docs/entregas/semana-07/` — slides e roteiro do vídeo backup (issue #139, PR #212); SSOT do RAG e paridade de schema do Supabase (issue #192, PR #204, [ADR 0024](../decisoes/0024-ssot-base-rag-e-paridade-schema-supabase.md)); ambiente e credenciais (issue #195, decisão no fragmento de 10/12, merge na semana 7); fechamento formal do escopo do MVP e requisitos v1.0 (issue #198, [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md)).

## Decisões da semana

- [ADR 0020](../decisoes/0020-teste-ab-deterministico-por-sala.md): teste A/B determinístico por sala.
- [ADR 0021](../decisoes/0021-serving-producao-custo-e-build-vs-buy.md): serving em produção, custo e construir × comprar.
- [ADR 0022](../decisoes/0022-estrategia-retreino-rag-llmops.md): estratégia de retreino do RAG em dois ciclos fechados (LLMOps/RAGOps).
- [ADR 0023](../decisoes/0023-separacao-orquestracao-e-consolidacao-rag.md): separação entre orquestração (LangGraph) e agentes, e consolidação do RAG.
- [ADR 0024](../decisoes/0024-ssot-base-rag-e-paridade-schema-supabase.md): JSON/RAM como SSOT do RAG curado; Supabase para transacional e base aberta oficial.
- [ADR 0025](../decisoes/0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md): fechamento do escopo do MVP e backlog priorizado pós-entrega (requisitos v1.0).
- [ADR 0026](../decisoes/0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md): funil de cartões — triagem antes da busca, grupo inteiro primeiro e fallback com veto de deslocamento.

## Aprendizados e dúvidas

- O sistema guardou o sigilo no piloto (`privacidade_rnf02 = 1,0`, 0 vazamentos), mas a privacidade **percebida** ficou em 44%: provar não vazar não basta — a interface precisa convencer a pessoa disso.
- O gargalo do piloto não foi o modelo: foi o rendimento de cartões (vetos de horário, orçamento e deslocamento zerando grupos) e o teto de latência do nó de validação/Juiz, medido e reduzido na semana (RNF-14).
- Drift de conhecimento não é hipótese: 6,92% de expirados já em 08/12 pediam o expurgo via pipeline — higiene temporal precisa rodar como gate contínuo, não como faxina manual.
- A voz existia e ninguém a notou (4 de 6 no piloto): descobribilidade é requisito de uso, não detalhe visual — tratado na semana 7 (#197).

## Pendências para a próxima semana

- Expurgar os expirados da base pelo pipeline (sinal de 08/12) e revalidar drift/paridade.
- Re-medir a fidelidade dos cartões após a correção do avaliador (#188) e observar o fallback por causa (#223).
- Preparar o relatório final (#138) e a apresentação (#139) com os números do piloto e da revalidação.
- Decidir, como grupo, a tensão privacidade × coordenação do RF-45 (estágio por nome visível × “sem mostrar quem não respondeu”).
