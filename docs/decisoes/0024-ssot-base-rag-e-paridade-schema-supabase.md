# 0024 — SSOT da base curada RAG em JSON/RAM e paridade do schema Supabase

- **Status:** aceita
- **Data:** 2026-12-10
- **Semana do roadmap:** 6 — Integração completa e auditoria final (Issue #192)
- **Relacionados:** [ADR 0012](0012-busca-vetorial-pela-openrouter.md), [ADR 0021](0021-serving-producao-custo-e-build-vs-buy.md), [ADR 0022](0022-estrategia-retreino-rag-llmops.md), [ADR 0023](0023-separacao-orquestracao-e-consolidacao-rag.md)
- **Requisitos:** RNF-01, RNF-02, RNF-03, RNF-11, RNF-14, RNF-15

## Contexto

Auditoria realizada em produção em 10/12 (Issue `#192`) identificou dessincronia entre o Supabase e o repositório na `main`:

1. O banco público de produção continha três tabelas herdadas de experimentos iniciais que estavam ausentes de `src/db/schema.sql` e sem nenhuma referência no código atual (`src/`, `scripts/`, `eval/`, `.github/workflows/`): `lugares_rag` (289 linhas), `lugares_rag_historico` (289 linhas) e `base_versoes_rag` (1 linha).
2. A cópia legada em `lugares_rag` ainda possuía **1 embedding nulo** (`288/289` registrado em `base_versoes_rag` de `02/12`), embora a issue `#128` (`08/12`) já tivesse regenerado todos os `289/289` vetores de 3.072 dimensões em `data/banco_vetorial_embeddings.json`.
3. A correção da `#128` não chegou a `lugares_rag` porque `.github/workflows/sync-supabase.yaml` e `scripts/carregar_base_aberta.py` sincronizam exclusivamente `src/db/schema.sql` e a base aberta oficial (`data/base_aberta/lugares_oficiais_df.json`) para a tabela `lugares`, enquanto `retreino-rag.yaml` promove os JSONs curados em `data/` via Pull Request.

Em produção, o app já lê os 289 locais curados e seus vetores diretamente dos JSONs versionados em memória, mas manter uma cópia vetorial obsoleta e tabelas órfãs fora do `schema.sql` gera risco de *dual-source* e divergência silenciosa.

## Opções consideradas

1. **Opção A — Remover tabelas órfãs e formalizar JSON/RAM como SSOT da base curada 2FA (escolhida):** eliminar `lugares_rag`, `lugares_rag_historico` e `base_versoes_rag` de forma idempotente no `schema.sql`, consolidar o Supabase exclusivamente para dados transacionais e base aberta oficial (`lugares`), e impor checagem automática de paridade `schema.sql × banco`.
   - *Prós:* elimina a causa raiz da dessincronia (*dual-source*), remove modelagem duplicada com `lugares`, preserva latência de busca vetorial < 1 ms em RAM (~3,5 MB em `float32`) e mantém rollback atômico via Git/CI (ADRs 0012, 0021 e 0022).
   - *Contras:* atualizações no catálogo curado continuam dependendo de merge/redeploy (já automatizados por `retreino-rag.yaml` + `deploy-azure.yaml`).
2. **Opção B — Ressincronizar `lugares_rag` e incorporá-la ao `schema.sql` e ao `sync-supabase.yaml`:** manter duas cópias da base curada (JSON + Postgres) mesmo sem leitura pelo runtime.
   - *Prós:* preserva as tabelas antigas no Postgres.
   - *Contras:* mantém duas fontes de verdade e duas tabelas de lugares (`lugares` e `lugares_rag`) para dados que o app não consulta, aumentando custo de manutenção e risco recorrente de drift.
3. **Opção C — Unificar tudo em `lugares` e migrar a busca vetorial online para `pgvector`:** carregar 2FA + base aberta em `lugares` e reescrever `busca_vetorial.py`, `integracoes.py` e `retreino-rag.yaml` para consultar o Postgres em runtime.
   - *Prós:* SSOT única no Postgres e atualização de catálogo sem redeploy.
   - *Contras:* adiciona latência de rede entre Azure Container Apps (`northcentralus`) e Supabase (`sa-east-1`) em toda busca, exige lidar com o limite padrão de 2.000 dimensões dos índices `HNSW`/`IVFFlat` do `pgvector` (vetores atuais têm 3.072 dimensões, exigindo `halfvec` ou redução MRL) e traz alto risco de regressão sem ganho real para 289 locais.

## Decisão

Adotamos a **Opção A**:

- **Fronteira explícita de SSOT:**
  - `data/banco_aprovado_2fa.json` e `data/banco_vetorial_embeddings.json` (289 locais, vetores `gemini-embedding-001` de 3.072 dimensões) são a **fonte única de verdade (SSOT)** da base curada 2FA e da busca vetorial em RAM (`src/rag/busca_vetorial.py` e `src/salas/integracoes.py`), governados por `retreino-rag.yaml` e `eval/checar_drift.py`.
  - O **Supabase PostgreSQL** (`src/db/schema.sql`, sincronizado por `sync-supabase.yaml`) é a SSOT dos dados transacionais (`usuarios`, `salas`, `votos`, `despesas_pos_role`, `usuario_log_pessoal`, etc.) e da **base aberta oficial do DF** (`lugares`, alimentada por `data/base_aberta/lugares_oficiais_df.json`).
- **Limpeza idempotente:** `src/db/schema.sql` passa a executar `DROP TABLE IF EXISTS` em bloco `DO $$` para `lugares_rag_historico`, `lugares_rag` e `base_versoes_rag`.
- **Papel de estruturas reservadas no `schema.sql`:**
  - As colunas `lugares.documento_indexado`, `lugares.embedding_json` e `lugares.embedding vector(3072)` permanecem reservadas para eventual migração futura de escala.
  - A tabela `eventos` (atualmente com 0 registros) permanece reservada para futura ingestão estruturada de agenda oficial.
- **Verificação automatizada de paridade:** `SupabaseClient.verificar_paridade_schema()` compara dinamicamente as tabelas declaradas em `src/db/schema.sql` com as tabelas reais do banco e bloqueia divergências em `scripts/carregar_base_aberta.py --verificar` (executado pelo `sync-supabase.yaml`).

### Critério para revisitar esta decisão (gatilho para Opção C)

Reavaliar a migração da busca vetorial para `lugares` + `pgvector` (usando `halfvec(3072)` ou redução dimensional MRL para compatibilidade com índices `HNSW`) apenas se o sistema evoluir para **mais de 5.000–10.000 lugares** (ex.: expansão multi-cidade) ou passar a exigir **ingestão contínua em tempo quase real** sem ciclo de PR/redeploy.

## Justificativa e evidências

- Busca no repositório (`src/`, `scripts/`, `eval/`, `.github/workflows/`) confirma **0 referências** ativas a `lugares_rag`, `lugares_rag_historico` e `base_versoes_rag` (teste `test_carregar_lugares_nao_chama_supabase_inexistente` em `tests/test_db_schema.py`).
- A matriz vetorial atual (`289 × 3.072` em `float32`) ocupa ~3,5 MB em RAM e executa produto escalar via NumPy em < 1 ms, enquanto os ADRs `0012`, `0021`, `0022` e `0023` já consolidaram esse modelo de serving híbrido.
- A validação de integridade da fonte oficial (`data/banco_vetorial_embeddings.json` × `data/banco_aprovado_2fa.json`) confirma **289/289** registros com paridade exata de IDs e **0 embeddings nulos**.

## Riscos e limitações

- **Remoção destrutiva de tabelas legadas em produção:** o `DROP TABLE IF EXISTS` no bloco `DO $$` apaga as tabelas órfãs na primeira execução pós-merge do `sync-supabase.yaml`. Caso se deseje preservar registro histórico dos metadados antigos de `base_versoes_rag` ou `lugares_rag_historico`, basta exportar um dump antes do merge (os dados curados oficiais permanecem versionados no Git).
- **Tabelas futuras:** qualquer nova tabela criada manualmente no Supabase sem estar em `src/db/schema.sql` fará o check de paridade falhar no CI até ser versionada ou removida.

## Como vamos validar

- `SupabaseClient.verificar_paridade_schema()` retornando `paridade_ok=True` (`ausentes == []`, `extras == []`), inclusive após `scripts/carregar_base_aberta.py --exigir-postgres --verificar` no `sync-supabase.yaml`.
- `tests/test_db_schema.py` validando: extração dinâmica de tabelas do `schema.sql`, ausência das 3 tabelas órfãs, detecção de divergência quando há tabela extra, falha do CLI `--verificar` com tabela órfã e integridade `289/289` sem embeddings nulos no JSON SSOT.
