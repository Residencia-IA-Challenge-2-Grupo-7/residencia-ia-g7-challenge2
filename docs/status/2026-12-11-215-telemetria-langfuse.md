# 2026-12-11 — #215 Lote 1: instrumentação de telemetria (código)

Branch `feat/215-telemetria-langfuse` (base `origin/main@64ca60e`), PR com `Refs #215`, sem merge.

## O que mudou

1. **Privacidade nas generations (#215 item 1):** `ClienteLLM.json` aceita `nomes_proibidos` (e o grafo injeta `cofre.nomes()` no cliente em `construir_grafo`), `OpenRouter.interpretar` aceita `nomes_proibidos` e `interpretar()` repassa membros+autor quando o cliente aceita o parâmetro. Tudo vai para `observar_geracao_llm(..., nomes_proibidos)` → `mascarar_pii`. A exceção do pós-rolê (`ocultar_conteudo_telemetria=True`) está preservada e testada.
2. **Higiene de logs (item 2):** removida a interpolação da mensagem da exceção nos 6 `logger.debug(..., exc)` de `langfuse_agentes.py` e nos 2 `print(f"...{e}")` de `busca_lexica.py` (viraram `logger.warning` só com caminho/rótulo + tipo da exceção).
3. **`fallback_por_causa` (item 3):** `registrar_geracao_sugestoes` agora trata `houve_fallback=True` como tentativa do multiagente mesmo com `tentou_multiagente=False`, e a hidratação de estado legado atribui o déficit (ex.: 25 fallbacks com causas 0/0/0 em produção) a `outra`. A soma das causas fecha com o total; sem schema novo no `/metrics`.
4. **Trace mínimo do motor de regras (item 4):** novo `registrar_motor_regras` em `langfuse_agentes.py` (no-op com tracing desligado) emite span `motor_regras_fallback`/`motor_regras_direto` + scores só com agregados (motor, motivo de conjunto fechado, nº de cartões, latência, custo 0). Chamado pelo gerenciador nos ramos de fallback e de motor direto.
5. **Generation de embedding (item 5):** `vetor_da_pergunta` emite `embedding:busca_vetorial` a cada tentativa real à API, com modelo, latência, tokens e custo, e `entrada`/`saida` None — a pergunta nunca entra na observação. Cobre `similaridades`, `ferramentas.buscar` (onde `embedding_ms` é agregado) e `_etapa_retriever` da busca léxica, que chamam esse caminho.
6. **Taxonomia (item 6):** seção nova em `docs/entregas/semana-04/FERRAMENTAS_E_OBSERVABILIDADE.md` com o mapa legado `no_*` → `agente_*` de `SPANS_AGENTES` e o aviso de que `environment=producao` só existe desde 09/12 (comparações devem filtrar `environment`+`version`).

## Testes

Com `ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false` e o venv do repo:

- `tests/test_langfuse_observabilidade.py tests/test_metricas_operacionais.py tests/test_busca_vetorial.py tests/test_telemetria_agentes.py tests/test_logs_sem_dados_pessoais.py tests/test_interpretador.py tests/test_campos.py` → **260 passed**
- `tests/test_pos_role_feedback.py tests/test_salas_backend.py tests/test_busca_lexica_separacao.py tests/test_guardrails_e_baseline.py tests/test_agente_comunicacao.py tests/test_agente_pesquisa.py tests/test_juiz_agentes.py tests/test_integracao_multiagente_salas.py tests/test_explicacao_poucas_opcoes.py tests/test_experimentos_ab.py tests/test_e2e_jornada_completa.py` → **170 passed**

Novos testes: nome proibido fictício mascarado na generation do `ClienteLLM` e do interpretador (conteúdo normal passa nas chaves não redigidas e na saída), `ocultar_conteudo_telemetria` preservado, span mínimo do motor direto e do fallback sem PII, janela de fallbacks fechando por causa (inclusive estado legado 25×0/0/0) e generation de embedding sem conteúdo com mock do Langfuse.

## Pendente (externo, Lote 2 — só com acesso humano ao workspace Langfuse)

Precificação dos modelos e filtro `cartoes_gerados >= 1` são configuração do workspace, não código: ver os passos exatos no corpo do PR. Nada disso foi tentado por API/código neste lote.
