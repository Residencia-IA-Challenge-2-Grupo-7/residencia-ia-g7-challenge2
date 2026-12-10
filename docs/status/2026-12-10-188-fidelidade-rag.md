# #188 — Fidelidade dos cartões diagnosticada (2026-12-10)

- **O que mudou:** diagnóstico completo em `docs/experimentos/2026-12-10-fidelidade-rag-diagnostico.md`: nos 15 traces com score (31 cartões), 0 lugares fora da base, 0 RAs divergentes e descritores apoiados pelo `resumo_sensorial` — os cartões são fiéis; o avaliador estava cego porque (1) `mascarar_pii` apaga o prompt inteiro do span `llm:comunicacao` (colisão da chave `usuario`) e (2) o span raiz não carregava os trechos-fonte. Correção: Comunicação grava só `fatos_publicos` na telemetria (sem trechos livres do grupo) e o span raiz ganha `evidencia` por cartão; testes de regressão nos dois pontos.
- **Pendente:** re-medição do score online após o deploy (o avaliador do Langfuse precisa mirar `llm:comunicacao` ou a raiz com evidência — configuração fora do repo).
- **Próximos passos:** revisão por outro agente + merge; observar os próximos traces em produção.
