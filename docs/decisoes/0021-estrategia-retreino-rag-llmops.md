# ADR 0021 — Estratégia de Retreino Contínuo em LLMOps / RAGOps

- **Status:** Aceito (2026-12-08)
- **Contexto / Issue:** `#162` — Critério *Monitoramento, drift e retreino (Nível 3)* da rubrica final
- **Módulos:** `scripts/atualizar_e_validar_indice.py`, `eval/baseline_drift.json`, `eval/gate_base_oficial.py`, `src/rag/banco_vetorial.py`, `.github/workflows/retreino-rag.yaml`

## Contexto e Problema
Sistemas de recomendação local em Brasília lidam com fatos altamente dinâmicos: restaurantes fecham ou mudam de endereço, preços sofrem reajuste, horários mudam em feriados e eventos culturais expiram semanalmente. Sem um processo contínuo de atualização, validação e rollback, a base vetorial sofre **drift de conhecimento** (*staleness*) e degrada a qualidade das recomendações.

## Por que NÃO fazemos fine-tuning de pesos de LLM
Em nossa arquitetura (LLMs via API OpenRouter + RAG vetorial/léxico + regras determinísticas em LangGraph), o equivalente legítimo e recomendado de "retreino" em LLMOps/RAGOps **não é fine-tuning de pesos**, pelos seguintes motivos:
1. **Obsolescência rápida:** fatos mutáveis (preços, horários, eventos com `expira_em`) envelhecem em dias/semanas; re-treinar pesos para acompanhar agenda local é lento e inviável.
2. **Alucinação factual:** memorizar endereços e valores nos pesos do modelo aumenta a chance de alucinação quando um dado muda, enquanto o RAG ancora a resposta em documentos auditáveis com `fonte_url` e `status_2fa`.
3. **Custo e governança:** reindexar incrementalmente apenas documentos novos/alterados via `models/gemini-embedding-001` (3.072 dimensões) custa frações de centavo e permite **rollback atômico** sem versionar checkpoints de gigabytes.

## Decisão: Dois Ciclos Fechados de Retreino em LLMOps/RAGOps

### Ciclo 1 — Ciclo Automatizado de Conhecimento e Índice Vetorial
Executado semanalmente (ou sob demanda via `workflow_dispatch`) em `.github/workflows/retreino-rag.yaml` por meio do orquestrador `scripts/atualizar_e_validar_indice.py`, sempre em **diretório de staging isolado** antes de tocar nos arquivos de produção:

1. **Higiene temporal e esquema:** remove registros expirados (`expira_em < hoje`) e valida a taxonomia (`src/rag/taxonomia.py`).
2. **Gate da base oficial e invariantes 289/289:**
   - Executa `eval/gate_base_oficial.py` (≥ 90% útil, ≤ 3% falso gratuito, 0% erro na semente GDF).
   - Valida 100% dos registros da base principal (`lat`/`lng` válidos, `resolver_ra` válido, vetores de 3.072 dimensões finitas e norma > 0).
3. **Reindexação incremental não destrutiva:** chama `banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)` sobre o staging (preservando vetores existentes em caso de falha transitória da API, conforme `#128`).
4. **Gate de regressão no Golden Dataset:** mede `Recall@3` sobre o staging contra `data/golden_dataset_semana3.json` e compara com `eval/baseline_drift.json`, exigindo:
   - `Recall@3 >= baseline - 0.02` (`>= 0.7578`)
   - zero falhas de integridade.
5. **Promoção atômica ou rollback automático:**
   - **Aprovado:** promove os arquivos de staging para produção de forma atômica, gera relatório JSON de evidência e dispara a sincronização com o Supabase (`scripts/carregar_base_aberta.py`).
   - **Bloqueado (rollback):** aborta com código de saída diferente de zero, **preserva intacta a versão anterior** de produção e salva o relatório detalhando exatamente quais gates reprovaram.

### Ciclo 2 — Ciclo de Calibração de Prompts e Regras
1. Falhas reais anonimizadas observadas no Langfuse Cloud e `GET /metrics` (vetos recorrentes, fallback na Tela 2, queda na taxa de votos) são convertidas em novos casos de teste em `eval/` e `tests/`.
2. As alterações de prompt ou regra passam por validação automatizada (`pytest` + `evals_semana3.py`).
3. Mudanças aprovadas entram em produção via **teste A/B determinístico por sala** (ADR 0020) e só são promovidas a 100% se cumprirem os critérios de zero vazamento (RNF-02), latência `p95` ≤ SLA (RNF-14) e conversão ≥ controle.

## Consequências
- **Positivas:** previne regressões silenciosas na base RAG, garante evidência auditável em cada execução (artifact do GitHub Actions) e protege a produção com rollback automático.
- **Custo operacional:** baixo (~10 segundos por execução offline/incremental no GitHub Actions, com zero custo adicional de GPU).
