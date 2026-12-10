# ADR 0022 — Estratégia de Retreino Contínuo em LLMOps / RAGOps

- **Status:** Aceito (2026-12-08)
- **Contexto / Issue:** `#162` — Critério *Monitoramento, drift e retreino (Nível 3)* da rubrica final
- **Módulos:** `scripts/atualizar_e_validar_indice.py`, `eval/baseline_drift.json`, `eval/gate_base_oficial.py`, `src/rag/banco_vetorial.py`, `src/rag/busca_lexica.py`, `src/rag/busca_vetorial.py`, `.github/workflows/retreino-rag.yaml`

## Contexto e Problema
Sistemas de recomendação local em Brasília lidam com fatos altamente dinâmicos: restaurantes fecham ou mudam de endereço, preços sofrem reajuste, horários mudam em feriados e eventos culturais expiram semanalmente. Sem um processo contínuo de atualização, validação e rollback, a base vetorial sofre **drift de conhecimento** (*staleness*) e degrada a qualidade das recomendações.

## Por que NÃO fazemos fine-tuning de pesos de LLM
Em nossa arquitetura (LLMs via API OpenRouter + RAG vetorial/léxico + regras determinísticas em LangGraph), o equivalente legítimo e recomendado de "retreino" em LLMOps/RAGOps **não é fine-tuning de pesos**, pelos seguintes motivos:
1. **Obsolescência rápida:** fatos mutáveis (preços, horários, eventos temporários) envelhecem em dias/semanas; re-treinar pesos para acompanhar agenda local é lento e inviável.
2. **Alucinação factual:** memorizar endereços e valores nos pesos do modelo aumenta a chance de alucinação quando um dado muda, enquanto o RAG ancora a resposta em documentos auditáveis com `fonte_url` e `status_2fa`.
3. **Custo e governança:** reindexar incrementalmente apenas documentos novos/alterados via `models/gemini-embedding-001` (3.072 dimensões) custa frações de centavo e permite **rollback atômico** sem versionar checkpoints de gigabytes.

## Decisão: Dois Ciclos Fechados de Retreino em LLMOps/RAGOps

### Ciclo 1 — Ciclo Automatizado de Conhecimento e Índice Vetorial
Executado semanalmente (ou sob demanda via `workflow_dispatch`) em `.github/workflows/retreino-rag.yaml` por meio do orquestrador `scripts/atualizar_e_validar_indice.py`, sempre em **diretório de staging isolado** antes de tocar nos arquivos de produção:

1. **Higiene temporal e esquema:**
   - Remove automaticamente registros vencidos com campo estruturado `expira_em < hoje` e valida a taxonomia (`src/rag/taxonomia.py`).
   - Reutiliza `src.salas.horario_lugar.funcionamento_do_lugar` (mesmo parser do runtime e de `eval/checar_drift.py`) para auditar eventos encerrados descritos em `horario_funcionamento` (reportados em `expirados_horario_detectados` no JSON; a remoção automática sobre texto livre só ocorre sob a flag explícita `--remover-expirados-texto`, evitando falsos positivos de parser ou remoção inadvertida de locais do Golden Dataset antes da curadoria).
2. **Gate da base oficial e invariantes completos:**
   - Executa `eval/gate_base_oficial.py` (≥ 90% útil, ≤ 3% falso gratuito, 0% erro na semente GDF).
   - Valida 100% dos registros da base principal: coordenadas finitas dentro do polígono do DF (`dentro_do_df`), `resolver_ra` com tratamento de `ValueError`, paridade exata de IDs (`ids_aprovados == ids_vetoriais`, bloqueando tanto faltantes quanto vetores órfãos), vetores de 3.072 dimensões com norma unitária (`|norma - 1| <= norma_vetor_tolerancia`), detecção de degeneração/colapso de embeddings e `min_lugares` derivado de `knowledge.total_2fa` em `eval/baseline_drift.json` com margem de 15% para comportar expurgos legítimos de eventos expirados.
3. **Reindexação incremental não destrutiva:** chama `banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)` sobre o staging (preservando vetores existentes em caso de falha transitória da API, conforme `#128`, e mantendo os arquivos `.csv` espelho atualizados).
4. **Gate de regressão no Golden Dataset com retrievers reais de produção:**
   - Consome diretamente o contrato canônico de `eval/baseline_drift.json` (Issue `#160`).
   - **Modo offline (padrão):** injeta a base de staging no retriever real de fallback (`src/rag/busca_lexica.simular_recuperacao_rag`) e valida `Recall@3`, `MRR` e `recusa_fora_df_taxa` contra `retrieval_offline_lexica` e `limiares.retrieval_offline`, somado à checagem de degeneração dos embeddings do staging.
   - **Modo online (opcional via `--online` com `OPENROUTER_API_KEY`):** valida adicionalmente `src/rag/busca_lexica.recuperar_com_guardrails(..., busca="vetorial")` apontando `busca_vetorial.CAMINHO_VETORES` para o índice do staging contra `retrieval_online_vetorial` e `limiares.retrieval_online`.
5. **Promoção atômica ou rollback automático:**
   - **Aprovado:** em execução local/persistente promove atomicamente `banco_aprovado_2fa.{json,csv}`, `banco_vetorial_embeddings.{json,csv}` e `lugares_oficiais_df.json`. No **runner efêmero do GitHub Actions**, o job valida o staging, publica o relatório JSON como artifact de 30 dias, sincroniza a base oficial no Supabase (`scripts/carregar_base_aberta.py`) e, quando há alterações promovidas em `data/`, abre ou atualiza automaticamente um Pull Request dedicado (`chore/retreino-rag-auto`) para revisão antes do merge na `main`.
   - **Bloqueado (rollback):** aborta com código de saída diferente de zero (`exit 1`), **preserva intacta a versão anterior** de produção (`.json` e `.csv`) e salva o relatório detalhando exatamente quais gates reprovaram.

### Ciclo 2 — Ciclo de Calibração de Prompts e Regras
1. Falhas reais anonimizadas observadas no Langfuse Cloud e `GET /metrics` (vetos recorrentes, fallback na Tela 2, queda na taxa de votos) são convertidas em novos casos de teste em `eval/` e `tests/`.
2. As alterações de prompt ou regra passam por validação automatizada (`pytest` + `evals_semana3.py`).
3. Mudanças aprovadas entram em produção via **teste A/B determinístico por sala** (ADR 0020) e só são promovidas a 100% se cumprirem os critérios de zero vazamento (RNF-02), latência `p95` ≤ SLA (RNF-14) e conversão ≥ controle.

## Consequências
- **Positivas:** previne regressões silenciosas na base RAG, unifica o contrato de baseline entre monitoramento de drift (`#160`) e retreino (`#162`), garante evidência auditável em cada execução e protege a produção com rollback automático.
- **Custo operacional:** baixo (~5 segundos por execução offline/incremental no GitHub Actions, com zero custo adicional de GPU).
