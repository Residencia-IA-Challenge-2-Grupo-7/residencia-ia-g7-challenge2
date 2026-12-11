# Auditoria Completa do Repositório — Orquestrador de Rolês (Grupo 7)

- **Repositório analisado:** `residencia-ia-g7-challenge2` (branch `main`)
- **Período de commits no histórico:** `2026-10-27` a `2026-12-09`
- **Última atualização desta auditoria:** `2026-12-09` (estado **pós-correções** das Partes 1 a 7 — auditoria completa concluída)
- **Objetivo:** Mapear pasta por pasta o que existe no projeto, para que serve, se ainda é necessário, quem criou/alterou e quando, servindo de base para auditoria de desempenho individual e do grupo.

---

## 1. Visão Geral de Commits no Repositório (sem merges)

Contagem obtida via `git shortlog -sn --no-merges` em `2026-12-09`:

| Autor (nome no Git) | Commits (sem merges) | Participação (%) |
| :--- | :---: | :---: |
| `eduarda-ogomes` | 112 | 37,8% |
| `cadasiso` | 81 | 27,4% |
| `Samara Letícia` | 56 | 18,9% |
| `mcznh` | 42 | 14,2% |
| `Letícia Miti Takahashi` | 4 | 1,4% |
| `aluno2` | 1 | 0,3% |
| **Total** | **296** | **100,0%** |

> **Nota de auditoria:** contagem bruta de commits não mede sozinha complexidade nem impacto; as tabelas abaixo e das próximas partes detalham a autoria real por arquivo e módulo.

---

## 2. Parte 1 — Arquivos na Raiz do Repositório (Pós-Correções)

### 2.1 Arquivos versionados na raiz

| Arquivo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / commit) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `README.md` | Documentação principal: URL de produção no Azure, diagrama Mermaid da arquitetura, stack, setup local, testes e guia de deploy/rollback. | `cadasiso` (`2026-10-27`) | `eduarda-ogomes` (`2026-12-08`, `cf14daa`) | **Sim** — porta de entrada do projeto. | Atualizado e alinhado. |
| `STATUS.md` | Documento vivo de acompanhamento do projeto (atualizado até a Semana 6 / 2026-12-08). | `cadasiso` (`2026-10-27`) | `eduarda-ogomes` (`2026-12-08`, `1c11965`) | **Sim** — registro oficial de entregas e status. | Atualizado. |
| `AGENTS.md` | Regras de engenharia, fluxo de sessão e mapa do repositório para agentes de IA e equipe. | `cadasiso` (`2026-10-27`) | `cadasiso` (`2026-12-08`, `cb8a89f`) | **Sim** — guia operacional e mapa do código. | **Corrigido:** mapa atualizado (289 locais 2FA + `base_aberta/`, `GUIA_OFICIAL_PROJETO.md` marcado como marco da Semana 3, adicionados `src/agentes/`, `src/logistica/` e `scripts/`). |
| `CLAUDE.md` | Importa `@AGENTS.md` e define regras específicas de worktree e subpastas para Claude Code. | `cadasiso` (`2026-10-27`) | `cadasiso` (`2026-10-27`, `af05814`) | **Sim** — integração com assistentes. | Sem pendências. |
| `CONTRIBUTING.md` | Fluxo de branches, padrão Conventional Commits e checklist de PR. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `3980671`) | **Sim** — padronização de contribuição. | **Corrigido:** adicionados os prefixos de branch ativos (`refactor/`, `perf/`, `eval/`, `chore/`). |
| `GUIA_OFICIAL_PROJETO.md` | Documento de alinhamento oficial da Semana 3 (arquitetura, regras e organização daquele marco). | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `4c6c4e5`) | **Histórico** — referência da Semana 3 (referenciado por docs). | **Corrigido:** marcado como marco histórico da Semana 3 com nota de atualização da Semana 6 apontando para `README.md`, `STATUS.md` e `docs/decisoes/`. |
| `Dockerfile` | Build multi-stage (`node:24-alpine` para `frontend/dist` + `python:3.12-slim` para FastAPI/uvicorn). | `eduarda-ogomes` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-04`, `bcb57df`) | **Sim** — imagem oficial local e de produção (GHCR/Azure). | **Corrigido:** removida a variável legada `ENV HF_HOME=/cache/huggingface`. |
| `docker-compose.yml` | Sobe ambiente local com PostgreSQL + pgvector (`base-pg`, porta `127.0.0.1:5434:5432`) e aplicação (`app`). | `eduarda-ogomes` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-10`, PR `#184`) | **Sim** — ambiente Docker local reproduzível. | **Corrigido:** removidos o mount e o volume legado `hf-cache`; adicionado `PYTEST_ADDOPTS="-o cache_dir=/tmp/orquestrador-pytest-cache"` para evitar conflito de permissão de cache no container sem afetar Windows. |
| `.dockerignore` | Exclui do contexto Docker de produção `.git`, `.venv*`, `.env`, `site/`, `node_modules/`, `frontend/dist/`, `docs/`, `eval/`, `tests/`, `scripts/` e arquivos não-runtime de `data/`. | `eduarda-ogomes` (`2026-11-06`) | `eduarda-ogomes` (`2026-12-10`, PR `#184`) | **Sim** — enxuga a imagem de produção e evita vazamento de `.env`. | **Corrigido:** excluídos `docs/`, `eval/`, `tests/`, `scripts/` e artefatos não-runtime de `data/` (mantendo os 5 JSONs necessários em runtime, incluindo `data/golden_dataset_semana3.json`; dev local usa bind mount no `docker-compose.yml`). |
| `.env.example` | Modelo das variáveis de ambiente (Supabase, multiagente, auth, OpenRouter/Gemini/Groq, Langfuse v5, rate limits). | `eduarda-ogomes` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-08`, `1f4c025`) | **Sim** — onboarding e contrato de configuração. | **Corrigido:** documentada a variável opcional `BASE_PG_SENHA=base_local` usada pelo `docker-compose.yml`. |
| `Makefile` | Atalhos de terminal (`help`, `test`, `test-local`, `demo-agentes`, `demo-multimodal`, `up`, `down`, `logs`, `clean`). | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-12-08`, `054c3cc`) | **Sim** — produtividade local. | **Corrigido:** substituída a flag morta `ORQ_SEM_TORCH=1` em `test-local` por `ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false`. |
| `mkdocs.yml` | Configuração do site de documentação estática (MkDocs Material, `pt-BR`). | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-12-04`, `08d4b8d`) | **Sim** — gera o site publicado pelo workflow `docs.yaml`. | **Corrigido:** `nav:` atualizado com todos os 26 documentos ativos (`dados/README.md`, semanas 03–05, relatórios, roteiro de demo/release, experimentos e pesquisa). |
| `requirements.txt` | Dependências Python de runtime, testes, RAG/LangGraph, Langfuse e coletores. | `eduarda-ogomes` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-09`, PR `#184`) | **Sim** — usado no `Dockerfile` e em todos os workflows de CI/CD. | **Corrigido:** removido `haystack-ai==3.5.0` junto com `src/rag/pipeline_haystack.py`; mantidos `yt-dlp` e `curl_cffi` (usados pelos coletores/testes). |
| `pytest.ini` *(novo)* | Configuração global do `pytest` (`testpaths = tests`; `cache_dir` em `/tmp` delegado ao container via `PYTEST_ADDOPTS` no `docker-compose.yml`). | `eduarda-ogomes` (`2026-12-09`) | `eduarda-ogomes` (`2026-12-10`, PR `#184`) | **Sim** — padroniza descoberta de testes sem criar `C:\tmp` no Windows. | **Criado e ajustado** no PR `#184`. |
| `.gitignore` | Ignora `.env`, caches Python, ambientes virtuais, `site/`, `node_modules/`, `frontend/dist/`, `data/raw/`, `data/processed/`, `data/telemetria/`, CSVs gerados (`data/banco_aprovado_2fa.csv`, `data/banco_vetorial_embeddings.csv`), `*.db`, `*.faiss`. | `cadasiso` (`2026-10-27`) | `eduarda-ogomes` (`2026-12-04`, `bcb57df`) | **Sim** — higiene do Git. | **Corrigido:** adicionados `data/banco_aprovado_2fa.csv` e `data/banco_vetorial_embeddings.csv` para evitar reversionamento automático. |
| `.gitattributes` | Define `* text=auto` e trata `.pdf`, `.png`, `.jpg` como binários. | `cadasiso` (`2026-10-27`) | `cadasiso` (`2026-10-27`, `af05814`) | **Sim** — normalização de fim de linha e binários. | Sem pendências. |

---

## 3. Parte 2 — Pastas `.github/` e `infra/` (Pós-Correções)

### 3.1 Pasta `.github/` (Governança e CI/CD)

| Arquivo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / commit) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CODEOWNERS` *(removido)* | Atribuía revisão obrigatória automática para `@eduarda-ogomes`. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `ecda30b`) | **Não** — descontinuado pela equipe. | **Removido** em `2026-12-09`. |
| `pull_request_template.md` | Template padrão de PR (descrição, issue, tipo Conventional Commits e checklist de qualidade). | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `c497100`) | **Sim** — padroniza revisões e checklist. | Mantido. |
| `workflows/pipeline.yaml` | CI principal em PR/push na `main`: `pytest -v tests` (Python 3.12), build do `frontend/` (Node 24 + Vite) e `docker build`. | `eduarda-ogomes` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-04`, `bcb57df`) | **Sim** — gate principal de CI. | Mantido. |
| `workflows/deploy-azure.yaml` | CD para produção no Azure Container Apps: testa, builda/publica imagem no GHCR (`<sha>` e `latest`), aciona webhook e valida `/health` e `/status`. | `eduarda-ogomes` (`2026-12-03`) | `eduarda-ogomes` (`2026-12-04`, `bcb57df`) | **Sim** — deploy contínuo oficial. | Mantido. |
| `workflows/docs.yaml` | Publica o site MkDocs Material no GitHub Pages em alterações de `docs/**` ou `mkdocs.yml`. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `c497100`) | **Sim** — documentação pública atualizada. | Mantido. |
| `workflows/sync-supabase.yaml` | Em pushes na `main` que alteram `schema.sql`, `lugares_oficiais_df.json` ou `carregar_base_aberta.py`, roda `eval/gate_base_oficial.py` e sincroniza o Supabase. | `eduarda-ogomes` (`2026-12-06`) | `eduarda-ogomes` (`2026-12-06`, `532c3bc`) | **Sim** — mantém schema e base oficial sincronizados em produção. | Mantido. |
| `workflows/retreino-rag.yaml` | Pipeline semanal (segundas 06h UTC) e manual de atualização/validação contínua do RAG (`scripts/atualizar_e_validar_indice.py`), artifact de relatório e sync no Supabase. | `eduarda-ogomes` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `b367390`) | **Sim** — automação LLMOps (ADR 0022) contra regressões e dados expirados. | **Corrigido:** permissões atualizadas (`contents: write`, `pull-requests: write`) e adicionado passo 7 para abrir/atualizar PR automático (`chore/retreino-rag-auto`) sempre que houver mudanças promovidas em `data/`. *(Obs.: habilitar no GitHub Settings → Actions → "Allow GitHub Actions to create and approve pull requests".)* |
| `workflows/checar-drift.yaml` | Detector semanal (segundas 09h UTC) e manual de drift em 3 camadas (`eval/checar_drift.py`), com artifact, abertura/fechamento automático de issue `alerta:drift` e alerta opcional no Discord. | `cadasiso` (`2026-12-08`) | `cadasiso` (`2026-12-08`, `7abe59b`) | **Sim** — monitoramento contínuo de drift LLMOps. | Mantido. |
| `workflows/desbloquear_issues.yaml` | Ao fechar uma issue, verifica issues abertas com `status:bloqueada`, marca checkboxes `#XX` e libera automaticamente (`status:liberada`) quando todas as dependências fecharem. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `e7a8224`) | **Sim** — mantido por decisão da equipe para gestão de dependências em issues. | Mantido. |

### 3.2 Pasta `infra/` (Infraestrutura como Código — Azure Container Apps)

| Arquivo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / commit) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `README.md` | Documenta a IaC do Azure Container Apps, integração com `deploy-azure.yaml`, variáveis/segredos e modos de escala (piloto *scale-to-zero* vs *always-on*). | `cadasiso` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `0a384dd`) | **Sim** — guia operacional da infra. | Sem pendências. |
| `azure-containerapp.yaml` | Template ARM declarativo do Container App `orquestrador-roles` (GHCR, `1.0 vCPU / 2.0Gi`, `minReplicas: 0`, `maxReplicas: 1`, `http-scaler=10`, probes `/health`, envs e `secretRef`). | `cadasiso` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `1f4c025`) | **Sim** — referência declarativa de produção. | Alinhado (inclui Langfuse v5 e flags A/B). |
| `provisionar_azure.sh` | Script idempotente em Azure CLI (`az`) para criar/atualizar Resource Group, Managed Environment, segredos, regra HTTP e Container App. | `cadasiso` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `0a384dd`) | **Sim** — provisionamento reproduzível do zero. | **Corrigido:** adicionadas `LANGFUSE_TRACING_ENVIRONMENT` e `LANGFUSE_PROMPTS_ENABLED` em `ENV_VARS` para paridade total com `azure-containerapp.yaml`. |

---

## Parte 3 — Pasta `scripts/`

*Auditoria e limpeza realizadas em `2026-12-09`. Os 4 scripts obsoletos/históricos abaixo foram removidos após ajuste dos testes dependentes (`23 passed` na suíte afetada).*

| Arquivo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / commit) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `atualizar_e_validar_indice.py` | Pipeline automatizado de retreino RAG em staging isolado com validação temporal/esquema, gate de regressão e promoção atômica ou rollback. | `eduarda-ogomes` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `b367390`) | **Sim** — núcleo do workflow semanal `retreino-rag.yaml` e testado em `tests/test_retreino_rag.py`. | Mantido. |
| `carregar_base_aberta.py` | Script CLI idempotente para aplicar `schema.sql` e carregar `data/base_aberta/lugares_oficiais_df.json` na tabela `lugares` do Supabase. | `mcznh` (`2026-12-04`) | `eduarda-ogomes` (`2026-12-06`, `395e828`) | **Sim** — usado em `sync-supabase.yaml` e `retreino-rag.yaml`. | Mantido. |
| `medir_sla_multiagente.py` | Medição real de latência ponta a ponta (`RNF-14 <= 60s`) e auditoria de privacidade (`RNF-02`) do fluxo multiagente. | `mcznh` (`2026-12-08`) | `mcznh` (`2026-12-08`, `3e647ab`) | **Sim** — validação E2E/SLA testada em `tests/test_e2e_jornada_completa.py`. | Mantido. |
| `sincronizar_langfuse.py` | Sincroniza prompts versionados (`src/agentes/prompts/*.md`) e o Golden Dataset com o Langfuse Cloud. | `eduarda-ogomes` (`2026-12-08`) | `eduarda-ogomes` (`2026-12-08`, `1f4c025`) | **Sim** — CLI LLMOps testado em `tests/test_langfuse_observabilidade.py`. | Mantido. |
| `demo_multiagente.py` | Demonstração ponta a ponta do grafo multiagente da Semana 4 (cenários padrão e controle, com `--offline`). | `cadasiso` (`2026-11-20`) | `cadasiso` (`2026-11-20`, `2bf2b04`) | **Sim** — ligado a `make demo-agentes`. | Mantido. |
| `demo_multimodal.py` | Demonstração multimodal da Semana 5 (texto + áudio na rota de voz da sala). | `cadasiso` (`2026-11-24`) | `cadasiso` (`2026-11-24`, `0f61cef`) | **Sim** — ligado a `make demo-multimodal`. | Mantido. |
| `testar.sh` | Atalho Linux/macOS para `docker compose run --rm app pytest -v`. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `3980671`) | **Sim** — atalho DevOps citado em `GUIA_OFICIAL_PROJETO.md`. | Mantido. |
| `testar.bat` | Atalho Windows para `docker compose run --rm app pytest -v`. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `3980671`) | **Sim** — atalho DevOps citado em `CONTRIBUTING.md` e `GUIA_OFICIAL_PROJETO.md`. | Mantido. |
| `gerar_catalogo_oficial_df.py` | Gera `data/base_aberta/lugares_oficiais_df.json` combinando `EQUIPAMENTOS_OFICIAIS_GDF` com catálogo curado (IBRAM, SECEC, SETUR). | `mcznh` (`2026-12-04`) | `mcznh` (`2026-12-04`, `d4dd7d7`) | **Opcional / Gerador manual** — sem chamadas em CI/testes, mas serve como fonte para regenerar a base aberta. | Mantido. |
| `gerar_grafo_multiagente_svg.py` | Gera o diagrama vetorial estático `docs/arquitetura/img/grafo_multiagente.svg`. | `mcznh` (`2026-11-17`) | `mcznh` (`2026-11-20`, `697d391`) | **Opcional / Documentação** — útil caso a topologia do grafo mude e o SVG precise ser redesenhado. | Mantido por decisão do grupo. |
| `executar_benchmark_semana3.py` *(removido)* | Benchmark A/B oficial da Semana 3 (20 consultas × 6 configurações). | `Letícia Miti Takahashi` (`2026-11-13`) | `cadasiso` (`2026-11-17`, `b9df815`) | **Não** — experimento histórico da Semana 3 já consolidado em `data/` e `docs/`. | **Removido** em `2026-12-09` (junto com `tests/test_resultados_benchmark.py` na limpeza de `tests/`). |
| `gerar_pacote_semana3.py` *(removido)* | Empacotava o `.zip` da entrega da Semana 3 em `docs/entregas/semana-03/`. | `cadasiso` (`2026-11-17`) | `cadasiso` (`2026-11-17`, `1728615`) | **Não** — entrega da Semana 3 já fechada. | **Removido** em `2026-12-09` (junto com `tests/test_pacote_entrega_semana3.py` na limpeza de `tests/`). |
| `medir_recall_haystack.py` *(removido)* | Script pontual para medir `recall@3` do BM25 (Haystack) no experimento de 13/11. | `eduarda-ogomes` (`2026-11-13`) | `eduarda-ogomes` (`2026-11-13`, `0f8e775`) | **Não** — medição pontual da Semana 3. | **Removido** em `2026-12-09` (junto com `src/rag/pipeline_haystack.py` e `tests/test_pipeline_haystack.py`). |
| `teste_manual_role.py` *(removido)* | Teste manual interativo antigo da integração inicial com `SupabaseClient` e `Decimal`. | `eduarda-ogomes` (`2026-11-10`) | `eduarda-ogomes` (`2026-11-10`, `2a071bf`) | **Não** — legado sem referências, substituído pela suíte `pytest`. | **Removido** em `2026-12-09`. |

---

## 3B. Parte 3b — Pasta `data/` (Pós-Correções)

> Apenas `data/base_aberta/lugares_oficiais_df.json` é sincronizado com o Supabase (`sync-supabase.yaml`), com fallback local. Os demais dados ativos de produção (`banco_aprovado_2fa.json`, `banco_vetorial_embeddings.json`, `regioes_df_gps.json` e `golden_dataset_semana3.json`) são lidos diretamente do disco pela API.

### Arquivos mantidos em `data/`

| Arquivo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / PR) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `data/banco_aprovado_2fa.json` (~951 KB) | Base oficial curada 2FA com 289 locais do DF; fonte principal do RAG lexical/vetorial, salas e evals. | `Letícia Miti Takahashi` (`2026-11-05`) | `mcznh` (`2026-12-08`, `#128`) | **Sim** — runtime essencial. | Mantido e validado (`45 passed` com `test_busca_vetorial.py`, `test_retreino_rag.py` e `test_integracao_base_aberta.py`). |
| `data/banco_vetorial_embeddings.json` (~18,0 MB) | Índice vetorial de 3.072 dimensões (`gemini-embedding-001`) para busca semântica em memória. | `Letícia Miti Takahashi` (`2026-11-05`) | `mcznh` (`2026-12-08`, `#128`) | **Sim** — runtime essencial. | Mantido. |
| `data/base_aberta/lugares_oficiais_df.json` (~142 KB) | Catálogo oficial-primeiro da base aberta do DF; alimenta tabela `lugares` no Supabase, fallback local e gates. | `mcznh` (`2026-12-04`) | `mcznh` (`2026-12-04`, `#142`) | **Sim** — runtime essencial + DB. | Mantido. |
| `data/regioes_df_gps.json` (~4,4 KB) | Coordenadas GPS de referência das 35 RAs do DF para logística e resolução geográfica. | `Samara Letícia` (`2026-11-12`) | `Samara Letícia` (`2026-11-12`) | **Sim** — runtime essencial. | Mantido. |
| `data/golden_dataset_semana3.json` (~13 KB) | 20 casos de referência (`golden_01`–`golden_20`) para regressão, `checar-drift.yaml`, `retreino-rag.yaml`, Langfuse e comparador A/B em runtime (`/api/comparativo/golden` e `/teste`). | `Samara Letícia` (`2026-11-10`) | `Samara Letícia` (`2026-11-12`) | **Sim** — runtime (`/teste`), regressão e drift. | Mantido no Git e na imagem Docker de produção. |
| `data/cenarios_teste_multiagente.json` (~18 KB) | Cenários padrão dos 4 amigos para testes e demos do grafo multiagente (`#66`). | `Samara Letícia` (`2026-11-19`) | `mcznh` (`2026-12-08`, `#128`) | **Sim** — testes e demo. | Mantido no Git; excluído da imagem Docker de produção via `.dockerignore`. |
| `data/catalogo_videos_2026.json` (~155 KB) | Catálogo de vídeos 2026 consumido pelo coletor `coletor_tiktok_2fa.py`. | `Letícia Miti Takahashi` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-01`) | **Sim** — pipeline de coleta 2FA. | Mantido no Git; excluído da imagem Docker de produção via `.dockerignore`. |
| `data/fila_quarentena_2fa.json` (~372 KB) | Fila de quarentena gerada/lida por `coletor_tiktok_2fa.py`. | `Letícia Miti Takahashi` (`2026-11-05`) | `eduarda-ogomes` (`2026-12-01`) | **Sim** — pipeline de coleta 2FA. | Mantido no Git; excluído da imagem Docker de produção via `.dockerignore`. |

- **Item não rastreado (ignorado no `.gitignore`):** `data/telemetria/metricas_execucao.jsonl` — log local de telemetria gerado em runtime por `src/telemetria/logger_metricas.py`.

### Arquivos removidos de `data/` na limpeza (`2026-12-09`)

| Arquivo removido | Motivo da remoção | Ajuste realizado |
| :--- | :--- | :--- |
| `data/banco_vetorial_embeddings.csv` (~12,2 MB) | Espelho CSV 100% redundante de `banco_vetorial_embeddings.json`, não lido em produção. | Removida a validação do CSV em `tests/test_busca_vetorial.py`; caminho adicionado ao `.gitignore`. |
| `data/banco_aprovado_2fa.csv` (~588 KB) | Espelho CSV 100% redundante de `banco_aprovado_2fa.json`, não lido em produção. | Adicionado ao `.gitignore` para não ser recomitado pelo pipeline. |
| `data/base_aberta/lugares_osm.json` (~834 KB) | Saída intermediária do coletor aberto, substituída em runtime/Supabase por `lugares_oficiais_df.json`. | Removido sem impacto em código ou testes. |
| `data/base_aberta/quarentena_osm.json` (~379 KB) | Fila intermediária de quarentena do coletor OSM sem uso em runtime ou testes. | Removido sem impacto em código ou testes. |
| `data/resultados_benchmark_semana3.json` (~2,0 MB) | Snapshot congelado do benchmark da Semana 3 (já preservado no `.zip` histórico e no Git). | Removido na limpeza da Parte 4 junto com `test_resultados_benchmark.py` e `eval/juiz_concordancia.py`. |
| `data/resultados_benchmark_semana3.csv` (~132 KB) | Exportação CSV congelada do benchmark da Semana 3. | Removido na limpeza da Parte 4 junto com `test_resultados_benchmark.py` e `test_pacote_entrega_semana3.py`. |

---

## 3C. Parte 4 — Pastas `eval/` e `tests/` (Pós-Correções)

### 3C.1 Pasta `eval/` (29 arquivos mantidos no Git)

| Item / Grupo | O que é / Para que serve | Criado por (data) | Última alteração no Git (data / PR) | Ainda é necessário? | Estado pós-correções (2026-12-09) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `eval/checar_drift.py` e `eval/baseline_drift.json` | Detector de drift em 3 camadas e baseline de referência; executados semanalmente por `checar-drift.yaml` e usados por `retreino-rag.yaml`. | `cadasiso` (`2026-12-08`) | `cadasiso` (`2026-12-08`, `#160`) | **Sim** — LLMOps ativo. | Mantidos e cobertos por `tests/test_checar_drift.py`. |
| `eval/gate_base_oficial.py` | Gate amostral da base aberta oficial DF; executado em `sync-supabase.yaml` e `atualizar_e_validar_indice.py`. | `mcznh` (`2026-12-04`) | `eduarda-ogomes` (`2026-12-06`, `#124`) | **Sim** — CI/CD ativo. | Mantido. |
| `eval/revalidar_base_expandida.py` | Revalidação atual do RAG e juiz GLM na base expandida (`289 + 79` locais). | `cadasiso` (`2026-12-08`) | `cadasiso` (`2026-12-08`, `#163`); ajuste de imports em `2026-12-09` (PR `#184`) | **Sim** — avaliação atual. | Mantido. |
| `eval/interpretador/` (`frases.jsonl`, `horarios_fala.jsonl`, `sala.json`) | Datasets e gabaritos contínuos usados por `python -m interpretador avaliar`. | `cadasiso` (`2026-11-05`–`24`) | `cadasiso` (`2026-11-26`) | **Sim** — eval do módulo. | Mantidos. |
| `eval/voz/` (`README.md`, `roteiro.md`, `falas.jsonl`) + `eval/README.md` | Roteiro e gabaritos de transcrição usados por `src/voz/medir.py`. | `cadasiso` (`2026-11-05`–`24`) | `cadasiso` (`2026-11-26`) | **Sim** — eval do módulo. | Mantidos. |
| `eval/resultados/` (20 arquivos `.json`/`.txt`) | Evidências experimentais das semanas 2 a 6 referenciadas em `STATUS.md` e `docs/experimentos/`. | `cadasiso` (19 arquivos) e `mcznh` (`sla-multiagente-2026-12-08.json`) | `2026-12-08` (`#135`, `#163`) | **Histórico / Evidência** | Mantidos como registro documental das entregas. |

#### Arquivos removidos de `eval/` (`2026-12-09`)
- `eval/llm_pura_raciocinio.py` (`cadasiso`, `2026-11-10`): experimento único antigo (LLM pura com/sem reasoning).
- `eval/calibrar_busca.py` (`cadasiso`, `2026-11-12`): script avulso antigo da Semana 3.
- `eval/comparativo_ab.py` (`cadasiso`, `2026-11-12`, `#34`): comparativo A/B antigo (substituído na prática por `eval/revalidar_base_expandida.py`).
- `eval/juiz_concordancia.py` (`cadasiso`, `2026-11-17`): dependia do snapshot `data/resultados_benchmark_semana3.json` removido na limpeza.

### 3C.2 Pasta `tests/` (47 arquivos mantidos: `conftest.py` + 46 `test_*.py`)

- **Resultado após a limpeza (`2026-12-09`):** `1274 passed in 32.10s` (`ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false .venv-test/bin/pytest -q tests`), com **0 falhas e 0 warnings**.
- **Distribuição de autoria inicial nos arquivos de `tests/`:**
  - **`cadasiso` (20 arquivos mantidos + 1 removido):** `conftest.py`, `test_agente_pesquisa.py`, `test_agente_pessoal.py`, `test_busca_lexica_separacao.py`, `test_busca_vetorial.py`, `test_campos.py`, `test_checar_drift.py`, `test_comparador_ab.py`, `test_demo_multiagente.py`, `test_demo_multimodal.py`, `test_financas_pix.py`, `test_grafo_multiagente.py`, `test_guardrails_e_baseline.py`, `test_integracao_multiagente_salas.py`, `test_interpretador.py`, `test_logistica_salas.py`, `test_multiagent_state.py`, `test_pos_role_despesas.py`, `test_salas.py`, `test_salas_backend.py`, `test_voz.py` (+ removido `test_pacote_entrega_semana3.py`).
  - **`eduarda-ogomes` (15 arquivos):** `test_agente_validacao_regras.py`, `test_auth.py`, `test_db_schema.py`, `test_evals_semana3.py` *(mantido — testa módulo ativo `src/telemetria/evals_semana3.py`)*, `test_experimentos_ab.py`, `test_fluxo_completo_dois_amigos.py`, `test_juiz_agentes.py`, `test_langfuse_observabilidade.py`, `test_logger_e_cache.py`, `test_observabilidade_e2e.py`, `test_retreino_rag.py`, `test_smoke.py`, `test_telemetria_agentes.py` (e manutenção pesada na suíte; `test_pipeline_haystack.py` removido com `pipeline_haystack.py`).
  - **`Samara Letícia` (7 arquivos):** `test_agente_logistica.py`, `test_auth_repositorio.py`, `test_cenarios_multiagente.py`, `test_expurgo_lgpd.py`, `test_golden_dataset.py`, `test_logs_sem_dados_pessoais.py`, `test_transporte_df.py`.
  - **`mcznh` (5 arquivos):** `test_agente_comunicacao.py`, `test_arquitetura_multiagente.py`, `test_coletor_dados_abertos.py`, `test_e2e_jornada_completa.py`, `test_estrategia_e_esquema.py`.
  - **`Letícia Miti Takahashi` (0 mantidos / 1 removido):** `test_resultados_benchmark.py` *(removido na limpeza por validar apenas o snapshot congelado da Semana 3)*.

#### Arquivos removidos de `tests/` (`2026-12-09`)
- `tests/test_pacote_entrega_semana3.py`: validava apenas o conteúdo do pacote `.zip` histórico da Semana 3.
- `tests/test_resultados_benchmark.py`: validava apenas o snapshot congelado `data/resultados_benchmark_semana3.{json,csv}`.
- `tests/test_pipeline_haystack.py`: testava apenas `src/rag/pipeline_haystack.py` (removido por não ser usado em produção/evals/CI).

---

## 3D. Parte 5 — Pasta `src/` (Pós-Correções e Reorganização Arquitetural)

A pasta `src/` contém **92 arquivos** distribuídos na raiz e em **11 pacotes**, sem código morto evidente. Durante a auditoria (`2026-12-09`), a camada de infraestrutura/grafo foi separada dos agentes especialistas em **`src/orquestracao/`**, `src/state.py` foi movido para **`src/salas/repositorio.py`**, e `src/rag/pipeline_haystack.py` foi removido.

| Pacote / Caminho | Qtd. | Criador(es) inicial(is) | Principais mantenedores / últimas datas | O que faz e estado pós-correções (`2026-12-09`) |
| :--- | :---: | :--- | :--- | :--- |
| **`src/` (raiz)** (`main.py`, `rate_limit.py`) | 2 | `eduarda-ogomes` (`main.py`, `rate_limit.py`) | `eduarda-ogomes` (`2026-12-08`) | App FastAPI principal (`/health` degradado, `/metrics`, `/rag/buscar`, `/api/comparativo/*`) e rate-limit (`src/state.py` movido para `src/salas/repositorio.py`). |
| **`src/orquestracao/`** *(novo pacote)* (`grafo.py`, `estado.py`, `contratos.py`, `ferramentas.py`, `llm.py`, `cenarios.py`, `__init__.py`, `README.md`) | 8 | `cadasiso` (6 módulos, `2026-11-17`), `Samara Letícia` (`cenarios.py`, `2026-11-19`) | `eduarda-ogomes` (`2026-12-09`), `cadasiso` (`2026-12-08`) | **Separado de `src/agentes/` em `2026-12-09`**: grafo LangGraph, `MultiAgentState`, `Cofre` privado (`RNF-02`), conferência literal (`conferir_trecho`), cliente OpenRouter/Langfuse, cenários e `README.md` próprio. |
| **`src/agentes/`** (`pessoal.py`, `pesquisa.py`, `logistica.py`, `validacao.py`, `comunicacao.py`, `juiz.py`, `prompts/*.md`, `README.md`, `__init__.py`) | 13 | `cadasiso` (`pessoal`, `pesquisa`), `Samara Letícia` (`logistica`), `eduarda-ogomes` (`validacao`, `juiz`), `mcznh` (`comunicacao`) | `eduarda-ogomes` (`2026-12-09`), `mcznh` (`2026-12-08`, `#135`), `cadasiso` (`2026-12-08`, `#130`) | Os 5 agentes + Juiz em 2 passagens. **Ajustes (`2026-12-09`):** `README.md` limpo (somente agentes/juiz), `juiz.py` documentado explicando Passagem 1 desligada por padrão e Passagem 2 sempre ativa; aberta **Issue `#183`** para expor `pessoal.depois_do_role`. |
| **`src/salas/`** | 11 | `cadasiso` (10 arquivos incluindo `repositorio.py`, `2026-11-10`), `eduarda-ogomes` (`experimentos.py`, `2026-12-08`) | `eduarda-ogomes` (`2026-12-08`), `mcznh` (`2026-12-08`), `Samara Letícia` (`2026-12-08`), `cadasiso` (`2026-12-08`) | Regras e rotas `/api/salas`, cruzamento de janelas, horários, sugestões determinísticas, experimento A/B (`#161`) e **`repositorio.py`** (ex-`src/state.py`, movido e atualizado em 22 arquivos). |
| **`src/rag/`** | 11 | `cadasiso` (`busca_vetorial`, `comparador_ab`, `guardrails`, `llm_*`), `eduarda-ogomes` (`busca_lexica`), `Letícia Miti Takahashi` (`banco_vetorial`, `coletor_tiktok_2fa`), `mcznh` (`coletor_dados_abertos`, `taxonomia`) | `cadasiso` (`2026-12-08`, `#130`), `mcznh` (`2026-12-08`, `#128`) | Busca léxica + vetorial (`gemini-embedding-001`), fusão RRF, guardrails, taxonomia e coletores 2FA/abertos (`pipeline_haystack.py` + `haystack-ai` removidos em `2026-12-09`). |
| **`src/interpretador/`** | 16 | `cadasiso` (todos os 16 arquivos, `2026-11-05`–`10`) | `eduarda-ogomes` (`2026-12-08`), `mcznh` (`2026-12-01`) | NLU híbrido (regras determinísticas + pseudonimização + LLM) dos 4 campos secretos e intenções. |
| **`src/voz/`** | 9 | `cadasiso` (todos os 9 arquivos, `2026-11-05`–`24`) | `cadasiso` (`2026-11-26`), `eduarda-ogomes` (`2026-12-08`) | Transcrição sem retenção via OpenRouter (`/voz`, `/salas/{codigo}/voz/horarios`), cotas, WER e síntese local. |
| **`src/telemetria/`** | 7 | `eduarda-ogomes` (`telemetria`, `logger_metricas`, `evals_semana3`, `langfuse_agentes`), `Samara Letícia` (`logs_seguros`), `cadasiso` (`_env`) | `eduarda-ogomes` (`2026-12-09`), `Samara Letícia` (`2026-12-08`), `cadasiso` (`2026-12-08`) | Langfuse Cloud v5, logger JSON sem PII, sanitização de tracebacks e avaliador híbrido (`evals_semana3.py` documentado como módulo ativo). |
| **`src/financas/`** | 5 | `cadasiso` (todos os 5 arquivos, `2026-11-12`) | `cadasiso` (`2026-12-08`, `#133`) | Orçamento sigiloso, rateio do pós-rolê e geração/validação de Pix BR Code (100% determinístico). |
| **`src/db/`** | 4 | `eduarda-ogomes` (`schema.sql`, `supabase_client.py`, `__init__.py`), `Samara Letícia` (`repositorio_auth.py`) | `eduarda-ogomes` (`2026-12-09`), `mcznh` (`2026-12-08`), `Samara Letícia` (`2026-12-03`) | DDL PostgreSQL/Supabase, cliente SQL resiliente com fallback local em `lugares_oficiais_df.json` e repositório de auth. |
| **`src/auth/`** | 3 | `eduarda-ogomes` (`rotas.py`, `__init__.py`), `Samara Letícia` (`repositorio.py`) | `Samara Letícia` (`2026-12-08`, `X-Token`) | Cadastro, login, perfil e vínculo de salas (`/api/auth`). |
| **`src/logistica/`** | 2 | `Samara Letícia` (`transporte_df.py`, `__init__.py`, `2026-11-12`) | `Samara Letícia` (`2026-11-19`, `#67`) | Distância Haversine/viária, 35 RAs do DF e escolha determinística do transporte. |

- **Validação pós-refatoração (`2026-12-09`):** `docs/arquitetura/img/grafo_multiagente.svg` regenerado, `AGENTS.md` e `docs/arquitetura/`/`docs/experimentos/` atualizados, e suíte completa aprovada (`1274 passed in 32.10s`).

### 3D.1 Detalhamento de Responsáveis no `src/` (Foco em IA, Agentes, Orquestração e RAG)

> *Nota metodológica:* Os arquivos de `src/agentes/` e `src/orquestracao/` receberam em `2026-12-09` o commit estrutural de reorganização (`32fb474`, `eduarda-ogomes`) que separou a camada de orquestração e atualizou imports. Abaixo constam o **criador original**, a **última edição funcional** (antes ou incluindo melhorias reais) e o **total de commits** via `git log --follow`.

#### `src/agentes/` (Agentes Especialistas, Juiz e Prompts)

| Arquivo | Criado por (data) | Última edição (data) | Commits | Responsabilidade principal |
| :--- | :--- | :--- | :---: | :--- |
| `pessoal.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 5 | Agente 1 Pessoal: pré-rolê (regras) e `depois_do_role` (LLM + divisão Pix; pendente exposição na UI via Issue `#183`). |
| `pesquisa.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 8 | Agente 3 Pesquisa: parecer sobre candidatos ranqueados pelo RAG + filtragem por janela/restrições. |
| `logistica.py` | `Samara Letícia` (`2026-11-19`) | `Samara Letícia` (`2026-11-19`) *(refactor `2026-12-09`)* | 4 | Agente 2 Logística: "Menor Miséria" determinística (distância e transporte via `src/logistica/transporte_df.py`). |
| `validacao.py` | `eduarda-ogomes` (`2026-11-19`) | `mcznh` (`2026-12-08`) *(refactor `2026-12-09`)* | 6 | Agente 5 Validação: verificação determinística de regras (`RNF-01`/`RNF-02`, orçamento secreto, restrições). |
| `comunicacao.py` | `mcznh` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 10 | Agente 4 Comunicação: geração dos 3 cartões finais (Opção A, B e C econômica) sem vazar dados privados. |
| `juiz.py` | `eduarda-ogomes` (`2026-11-19`) | `eduarda-ogomes` (`2026-12-09`) | 7 | Juiz LLM em 2 passagens: Passagem 1 (`julgar_parecer_pesquisa`, desligada por padrão) e Passagem 2 (`julgar_cartoes_comunicacao`, ativa em produção). |
| `prompts/pessoal_pos_role.md` | `cadasiso` (`2026-11-17`) | `cadasiso` (`2026-11-17`) | 1 | Prompt do Agente Pessoal para fechamento pós-rolê. |
| `prompts/pesquisa.md` | `cadasiso` (`2026-11-17`) | `cadasiso` (`2026-12-04`) | 2 | Prompt do Agente de Pesquisa. |
| `prompts/comunicacao.md` | `mcznh` (`2026-11-17`) | `mcznh` (`2026-11-17`) | 2 | Prompt do Agente de Comunicação. |
| `prompts/juiz_pesquisa.md` | `eduarda-ogomes` (`2026-11-19`) | `cadasiso` (`2026-12-04`) | 2 | Prompt da Passagem 1 do Juiz (parecer de pesquisa). |
| `prompts/juiz_comunicacao.md` | `eduarda-ogomes` (`2026-11-19`) | `mcznh` (`2026-12-08`) | 4 | Prompt da Passagem 2 do Juiz (cartões de comunicação). |
| `README.md` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 7 | Documentação dos agentes especialistas e do juiz. |

#### `src/orquestracao/` (Grafo LangGraph, Estado, Contratos e Cliente LLM)

| Arquivo | Criado por (data) | Última edição (data) | Commits | Responsabilidade principal |
| :--- | :--- | :--- | :---: | :--- |
| `grafo.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 14 | Montagem e execução do grafo LangGraph (`executar_grafo`, fluxo multiagente e fallback). |
| `estado.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 6 | `MultiAgentState` e `Cofre` privado (garante `RNF-02`: dados sensíveis nunca vazam entre agentes/cartões). |
| `contratos.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 2 | Contratos tipados (`ParecerPesquisa`, `CartoesComunicacao`, etc.). |
| `ferramentas.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 6 | Ferramentas determinísticas compartilhadas (`conferir_trecho`, normalização e checagens). |
| `llm.py` | `cadasiso` (`2026-11-17`) | `eduarda-ogomes` (`2026-12-09`) | 7 | Cliente OpenRouter compartilhado pelos agentes + instrumentação Langfuse + leitura de `agentes/prompts/`. |
| `cenarios.py` | `Samara Letícia` (`2026-11-19`) | `eduarda-ogomes` (`2026-12-09`) | 2 | Cenários determinísticos/simulados de execução do grafo. |
| `README.md` | `eduarda-ogomes` (`2026-12-09`) | `eduarda-ogomes` (`2026-12-09`) | 1 | Documentação da camada de orquestração separada dos agentes. |

#### `src/rag/` (11 arquivos mantidos — Busca Híbrida, Embeddings, Guardrails e Coletores)

| Arquivo | Criado por (data) | Última edição (data) | Commits | Responsabilidade principal |
| :--- | :--- | :--- | :---: | :--- |
| `busca_lexica.py` | `eduarda-ogomes` (`2026-11-05`) | `cadasiso` (`2026-12-08`) | 11 | Busca léxica/BM25 e ranqueamento por atributos na base. |
| `busca_vetorial.py` | `cadasiso` (`2026-11-12`) | `mcznh` (`2026-12-08`) | 4 | Busca semântica (`gemini-embedding-001`) e fusão RRF híbrida. |
| `banco_vetorial.py` | `Letícia Miti Takahashi` (`2026-11-05`) | `mcznh` (`2026-12-08`) | 9 | Geração/persistência do índice vetorial JSON (`data/banco_vetorial_embeddings.json`). |
| `guardrails.py` | `cadasiso` (`2026-11-10`) | `cadasiso` (`2026-12-08`) | 4 | Guardrails determinísticos contra alucinação, preços e RAs inválidas. |
| `llm_pura.py` | `cadasiso` (`2026-11-10`) | `cadasiso` (`2026-12-08`) | 5 | Baseline sem RAG (LLM pura) usada em benchmarks comparativos. |
| `llm_rag.py` | `cadasiso` (`2026-11-12`) | `cadasiso` (`2026-12-08`) | 5 | Geração aumentada por recuperação (RAG) com contexto da base DF. |
| `comparador_ab.py` | `cadasiso` (`2026-11-12`) | `cadasiso` (`2026-12-04`) | 5 | Comparador automatizado A/B de estratégias de busca e resposta. |
| `taxonomia.py` | `mcznh` (`2026-12-01`) | `mcznh` (`2026-12-04`) | 2 | Taxonomia unificada de categorias/tags compatível entre base 2FA e base aberta. |
| `coletor_dados_abertos.py` | `mcznh` (`2026-12-03`) | `mcznh` (`2026-12-04`) | 2 | Coletor de dados oficiais/abertos do DF (`lugares_oficiais_df.json`). |
| `coletor_tiktok_2fa.py` | `Letícia Miti Takahashi` (`2026-11-05`) | `mcznh` (`2026-12-08`) | 7 | Pipeline de coleta curada 2FA (`banco_aprovado_2fa.json` e quarentena). |

> *Removido em `2026-12-09`:* `src/rag/pipeline_haystack.py` (`eduarda-ogomes`, `2026-11-12`), `tests/test_pipeline_haystack.py` e a dependência `haystack-ai==3.5.0` de `requirements.txt` (demonstrador da Semana 3 sem uso em produção/evals/CI).

#### `src/interpretador/` (NLU dos 4 Campos Secretos + Reserva LLM)

- **Autoria:** Todos os **16 arquivos** foram criados por **`cadasiso`** (`2026-11-05` a `2026-11-10`), com ajustes pontuais posteriores de `eduarda-ogomes` (6 arquivos, `2026-11-10` a `2026-12-08`) e `mcznh` (`campos.py` em `2026-12-01`).
- **Papel atual vs legado:**
  - **Em uso ativo na produção (regras determinísticas, sem LLM):** `campos.py` (8 commits — resolve os 4 campos secretos da Tela 2 localmente para não vazar origem nem teto financeiro), `lugares.py`, `numeros.py`, `tempo.py`, `config.py`, `config.toml` e `pseudonimo.py`.
  - **Reserva / CLI / Eval (`ADR 0007`):** `interpretar.py`, `llm.py`, `esquema.py`, `contrato.py`, `prompts/interpretar.md`, `avaliar.py` e `__main__.py` (interpretador de mensagens livres usado apenas como fallback opcional do campo de horários e em avaliações).

#### `src/telemetria/` (Observabilidade, Langfuse, Métricas e Segurança de Logs)

| Arquivo | Criado por (data) | Última edição (data) | Commits | Responsabilidade principal |
| :--- | :--- | :--- | :---: | :--- |
| `langfuse_agentes.py` | `eduarda-ogomes` (`2026-11-20`) | `eduarda-ogomes` (`2026-12-08`) | 5 | Tracing de spans/gerações dos agentes no Langfuse Cloud v5 (com sanitização de PII). |
| `telemetria.py` | `eduarda-ogomes` (`2026-11-05`) | `cadasiso` (`2026-12-08`) | 11 | Cliente e helpers centrais de observabilidade/métricas da API. |
| `evals_semana3.py` | `eduarda-ogomes` (`2026-11-12`) | `eduarda-ogomes` (`2026-12-09`) | 8 | Avaliador híbrido (regras + juiz) utilizado no CI/CD e em `revalidar_base_expandida.py`. |
| `logger_metricas.py` | `eduarda-ogomes` (`2026-11-10`) | `cadasiso` (`2026-11-12`) | 2 | Gravação local em JSONL (`data/telemetria/metricas_execucao.jsonl`). |
| `logs_seguros.py` | `Samara Letícia` (`2026-12-08`) | `Samara Letícia` (`2026-12-08`) | 2 | Sanitização de tracebacks e remoção de dados pessoais em logs (`LGPD`). |
| `_env.py` | `cadasiso` (`2026-12-08`) | `cadasiso` (`2026-12-08`) | 1 | Carregamento isolado de variáveis de ambiente de telemetria. |

#### Demais pacotes do `src/` (`logistica`, `voz`, `salas`, `financas`, `auth`, `db`, raiz)

- **`src/logistica/transporte_df.py`:** criado e mantido por **`Samara Letícia`** (`2026-11-12`–`2026-11-19`, 7 commits).
- **`src/voz/` (10 arquivos):** criado e mantido integralmente por **`cadasiso`** (`2026-11-05`–`2026-11-26`).
- **`src/financas/` (5 arquivos):** criado e mantido integralmente por **`cadasiso`** (`2026-11-12`–`2026-12-08`).
- **`src/salas/` (11 arquivos):** criado por **`cadasiso`** (10 arquivos em `2026-11-10`, incluindo `repositorio.py` ex-`state.py`), com `experimentos.py` criado por **`eduarda-ogomes`** (`2026-12-08`) e manutenção distribuída entre `eduarda-ogomes`, `mcznh`, `Samara Letícia` e `cadasiso`.
- **`src/auth/` (3 arquivos):** `rotas.py` criado e mantido por **`eduarda-ogomes`** (`2026-12-02`–`2026-12-09`, 10 commits); `repositorio.py` criado por **`Samara Letícia`** (`2026-12-03`, 5 commits com ajustes de `eduarda-ogomes`).
- **`src/db/` (4 arquivos):** `schema.sql` (12 commits) e `supabase_client.py` (14 commits) criados e mantidos por **`eduarda-ogomes`** (`2026-11-10`–`2026-12-09`); `repositorio_auth.py` criado por **`Samara Letícia`** (`2026-12-03`).
- **`src/` raiz (`main.py`, `rate_limit.py`):** criados e mantidos por **`eduarda-ogomes`** (`2026-11-05` e `2026-12-06`).

---

## 4. Parte 6 — Pasta `frontend/` (49 arquivos pós-correções)

- **Stack e build:** React `19.1.0` + TypeScript `5.8.2` + Vite `6.2.6` (`npm run typecheck` e `npm run build` passando sem erros; bundle `367.52 kB` JS + `81.49 kB` CSS).
- **Autoria:** **100% dos arquivos** de `frontend/` foram criados e mantidos por **`eduarda-ogomes`** (`2026-12-01` a `2026-12-09`).

| Subpasta / Grupo | Qtd | Função / Conteúdo | Estado pós-correções (`2026-12-09`) |
| :--- | :---: | :--- | :--- |
| Raiz (`index.html`, `package*.json`, `tsconfig*.json`, `vite.config.ts`) | 6 | Entrypoint HTML, scripts (`dev`, `build`, `typecheck`, `preview`), proxy `/api` → `127.0.0.1:8000` | **Ativo** |
| `public/` (`manifest.webmanifest` + `assets/logos/`) | 18 | Manifesto PWA, favicon, ícones e variações da logo *Qual o Plano?* | **Ativo** |
| `src/` núcleo (`main.tsx`, `App.tsx`, `api/salasApi.ts`, `types/role.ts`, `styles/theme.css`, `data/`) | 7 | Roteamento SPA (`/`, `/como-funciona`, `/teste`, `/meus-dados`, `/votacao`, `/resultado`), cliente HTTP, tipos e RAs do DF | **Ativo** |
| `src/pages/` (`HomePage`, `AuthPage`, `MeusDadosPage`, `VotacaoPage`, `ResultadoPage`, `DemoPage`, `ComoFuncionaPage`) | 7 | 7 páginas do fluxo completo do usuário e modo demo | **Ativo** |
| `src/components/` (`AccountDialogs`, `BrasiliaProgress`, `ConfettiBurst`, `ConfirmDialog`, `ParticipantSwitcher`, `PosRoleSection`, `RegioesDatalist`, `ScheduleGrid`, `Stepper`, `Topbar`, `TurmaPanel`) | 11 | Componentes reutilizáveis da UI; `PosRoleSection.tsx` implementa rateio/PIX e tem lacuna mapeada na **Issue `#183`** (exposição do Agente Pessoal pós-rolê) | **Ativo** |

> *Removido em `2026-12-09`:* `frontend/src/components/MapAndHistoryAccordions.tsx` (`eduarda-ogomes`, `2026-12-01`–`2026-12-04`) — componente legado com 0 referências em todo o projeto; removido com `typecheck` e `build` validados.

---

## 5. Parte 7 — Pasta `docs/` (101 arquivos pós-correções)

| Subpasta | Qtd | Função principal | Autoria predominante (início → último) | Estado pós-correções (`2026-12-09`) |
| :--- | :---: | :--- | :--- | :--- |
| `docs/arquitetura/` | 8 | Mapa interativo (`index.html`), validador (`checar.mjs`), deploy GitHub Pages (`publicar.sh`), `multiagente.md`/`.html` e `grafo_multiagente.svg` | `cadasiso` (11-03), `mcznh` (11-17/19) → `eduarda-ogomes` (12-09) | **Ativo e testado** (`checar.mjs`: 59 cards, 52 setas, 0 erros, 0 avisos) |
| `docs/decisoes/` | 27 | 24 ADRs (`0000`–`0023`), `README.md` e `revisoes/0004-*` registrando decisões técnicas e alternativas | `cadasiso` (`0000`–`0017`, `0021`), `Samara Letícia` (`0008`, `0013`, `0019`), `eduarda-ogomes` (`0018`, `0020`, `0022`, `0023`) | **Essencial** — criado **[ADR 0023](decisoes/0023-separacao-orquestracao-e-consolidacao-rag.md)** formalizando `src/orquestracao/`, `src/salas/repositorio.py`, remoção do Haystack e `juiz_parecer=False` |
| `docs/entregas/` | 33 | Entregáveis das semanas 01–05 (`.md`, `.tex`, `.pdf`, `.docx`, `.zip`, logs, imagens) + `roteiro-demo-e-checklist-release.md` | `cadasiso` (sem. 01, 03–05), `Letícia Miti Takahashi` (sem. 02–03), `eduarda-ogomes` (sem. 02 + roteiro 12-09) | **Histórico documental** (excluído do container Docker) |
| `docs/experimentos/` | 14 | Experimentos de voz, LLM pura, busca vetorial, Haystack, juiz GLM, SLA RNF-02, avaliação consolidada e Langfuse | `cadasiso` (nov + 12-08), `Letícia` (11-13), `mcznh` (12-08), `eduarda-ogomes` (11-13, 12-09) | **Essencial** (evidências e baselines) |
| `docs/semanas/` | 5 | Acompanhamento semanal (`semana-01.md` a `semana-05.md`) | `cadasiso`, `mcznh` (sem. 03), `eduarda-ogomes` (sem. 04) | **Ativo** (referenciado por testes) |
| `docs/dados/` | 4 | Esquema da base, guia de curadoria, README de dados e golden dataset da semana 3 | `cadasiso`, `Letícia`, `Samara Letícia`, `eduarda-ogomes` | **Manter** |
| `docs/atas/` (3), `desafio/` (2), `pesquisa/` (2), `produto/` (2), `index.md` (1) | 10 | Atas iniciais, enunciado, questionário de validação, visão/requisitos e índice | `cadasiso` (10-27 → 11-24), `eduarda-ogomes` (`index.md`, 11-10) | **Manter** |

---

## 6. Contribuição Real no Projeto e Cargos/Funções Desempenhadas

### 6.0 Papéis Definidos no Início do Projeto (`2026-10-29`)

Registrados na [Ata de 29/10/2026](atas/2026-10-29.md) (sugestão inicial do mentor Isaque, antes do início do desenvolvimento):

| Papel Inicial Definido | Integrante |
| :--- | :--- |
| Cientista de Dados | Letícia Miti (`Letícia Miti Takahashi`) |
| Engenheira de Dados | Samara Letícia e Maria Carolina (`mcznh`) |
| Arquiteto da Solução | Cauan Soares (`cadasiso`) |
| ML/LLMOps | Maria Eduarda (`eduarda-ogomes`) |

### 6.1 O que Cada Integrante Realmente Atuou na Prática

> *Diferente da Seção 1 (contagem de commits) e da divisão inicial de 29/10 acima, a tabela abaixo consolida os **cargos/funções reais desempenhados** ao longo do desenvolvimento e a **entrega efetiva por área do sistema**.*

| Integrante (Git) | Cargos / Funções Gerais Desempenhados | Principais Entregas Efetivas no Projeto | Impacto nos Critérios da Banca |
| :--- | :--- | :--- | :--- |
| **`eduarda-ogomes`** | • **Tech Lead & Engenheira Full-Stack**<br>• **Engenheira de DevOps, Cloud & CI/CD**<br>• **Engenheira de LLMOps & Observabilidade**<br>• **Engenheira de Qualidade & Segurança** | Criou 100% do `frontend/` (49 arquivos, 7 páginas, PWA e rateio PIX); criou `src/main.py`, `src/rate_limit.py`, `src/db/` (`schema.sql`, `supabase_client.py`) e `src/auth/rotas.py`; criou `Dockerfile`, `docker-compose.yml`, workflows CI/CD e alinhou `infra/`; implementou Langfuse v5 (`langfuse_agentes.py`), `evals_semana3.py`, Agente Validação (`validacao.py`), Juiz LLM (`juiz.py`), experimento A/B (`experimentos.py`), retreino automatizado e conduziu a auditoria/refatoração final (`src/orquestracao/`, ADR 0023). | Demonstração web funcional, deploy/CI/CD/IaC, monitoramento Langfuse, retreino contínuo e teste A/B. |
| **`cadasiso`** | • **Arquiteto de Sistemas Multiagente & IA**<br>• **Engenheiro de Backend, Voz & NLU**<br>• **Engenheiro de Documentação Técnica (ADRs e Relatórios)** | Projetou e implementou a espinha dorsal multiagente (`src/orquestracao/`: `grafo.py`, `estado.py`/`Cofre`, `contratos.py`, `llm.py`, `ferramentas.py`), Agentes Pessoal e Pesquisa, interpretador (`src/interpretador/`), voz (`src/voz/`), finanças/PIX (`src/financas/`), núcleo de salas (`src/salas/`), busca vetorial, guardrails, `llm_pura`/`llm_rag`, detector de drift (`eval/checar_drift.py`), 20 suítes de testes, `AGENTS.md`, maioria dos ADRs (`0000`–`0017`, `0021`) e relatórios semanais. | Arquitetura multiagente e RAG, privacidade `Cofre` (`RNF-02`), detecção de drift, justificativas de ML vs. LLM e baselines. |
| **`mcznh`** | • **Engenheiro de Dados Abertos & Taxonomia**<br>• **Engenheiro de Agentes, Performance & Privacidade**<br>• **Engenheiro de Frontend v1 & QA E2E** | Criou o primeiro frontend HTML/JS (Telas 1–3, `/comparativo` LLM vs. RAG e Painel Semana 3 antes da migração para React); criou o Agente 4 de Comunicação (`comunicacao.py`) e `grafo_multiagente.svg`; desenvolveu taxonomia (`taxonomia.py`), coletor Overpass/GDF, tabelas `lugares`/`eventos` com RLS, base aberta (`lugares_oficiais_df.json`) e `gate_base_oficial.py`; otimizou SLA (`RNF-14 <= 60s`), blindagem `RNF-02` (`#135`), saneamento `#128`, `medir_sla_multiagente.py` e suíte E2E. | Latência/SLA em produção, zero vazamento de PII na saída, expansão da base oficial, histórico do MVP v1 e testes ponta a ponta. |
| **`Samara Letícia`** | • **Engenheira de Algoritmos & Logística Geoespacial**<br>• **Engenheira de Segurança, LGPD & Persistência**<br>• **Engenheira de Dados de Avaliação (Golden & Cenários)** | Criou 100% da camada de transporte do DF (`transporte_df.py`) e o Agente 2 de Logística / Menor Miséria (`logistica.py`); estruturou datasets de referência em `data/` e `golden-dataset-semana3.md`; implementou `RepositorioAuthSQL` (`src/db/repositorio_auth.py`, `src/auth/repositorio.py`), logs seguros sem PII (`logs_seguros.py`), melhorias de LGPD (`ADR 0008`), cenários multiagente (`cenarios.py`) e 7 suítes de testes. | Justiça de deslocamento (Menor Miséria), persistência segura de contas, conformidade LGPD em logs e testes. |
| **`Letícia Miti Takahashi`** | • **Engenheira de Ingestão de Dados & Benchmark** | Realizou a carga inicial dos coletores e base curada 2FA (`coletor_tiktok_2fa.py`, `banco_vetorial.py`, datasets iniciais em `data/` e `docs/dados/README.md`) e executou o benchmark oficial A/B da Semana 3 (`BENCHMARK_LLM_VS_RAG_LOG.txt`, `2026-11-13-benchmark-semana3.md`). | Base inicial curada (2FA), índice vetorial inicial e evidências empíricas do comparativo LLM pura vs. RAG. |

> *Nota:* A conta `aluno2` aparece com 1 commit pontual no histórico inicial (`git shortlog`), sem autoria em módulos ou entregas ativas do sistema.

---

## 7. Checklist Final das Pastas Auditadas

- [x] **Parte 1:** Raiz do repositório (`README.md`, `STATUS.md`, `AGENTS.md`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `pytest.ini`, etc.)
- [x] **Parte 2:** `.github/` e `infra/` (`CODEOWNERS` removido, `retreino-rag.yaml` e `provisionar_azure.sh` ajustados)
- [x] **Parte 3a:** `scripts/` (4 scripts obsoletos removidos)
- [x] **Parte 3b:** `data/` (arquivos legados removidos, mantidos os 5 JSONs de runtime no container)
- [x] **Parte 4:** `eval/` e `tests/` (47 arquivos de teste ativos pós-limpeza)
- [x] **Parte 5:** `src/` (`src/orquestracao/` e `src/salas/repositorio.py` separados, `pipeline_haystack.py` removido)
- [x] **Parte 6:** `frontend/` (49 arquivos ativos, `MapAndHistoryAccordions.tsx` removido, `typecheck` + `build` OK)
- [x] **Parte 7:** `docs/` (101 arquivos, `ADR 0023` criado, `checar.mjs` com 0 erros/0 avisos)
- **Validação final da suíte completa:** `1274 passed in 32.13s` (`ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false`).

---

## Adendo pós-auditoria — 2026-12-11 (issue #226)

> Este adendo **não reescreve** as tabelas históricas de 09/12 acima. Ele só registra os totais refeitos por comando na `origin/main` conferida em 11/12/2026, para o mapa do `AGENTS.md` e este inventário voltarem a bater com o repositório rastreado.

- **Base conferida:** `origin/main` @ `321920e73445f775636c9961ac235f031f3bcf8c` (`321920e`, merge do PR #205), após `git fetch origin --prune`. Esse hash é **posterior** ao `a704bb8` citado na issue #226, por isso as contagens refeitas abaixo divergem dos números citados na issue — valem os números refeitos, não os da issue.
- **Comandos de contagem (na raiz, sobre arquivos rastreados):**
  - `git ls-files -- src | wc -l`, `git ls-files -- frontend | wc -l`, `git ls-files -- docs | wc -l`, `git ls-files -- tests | wc -l`, `git ls-files -- scripts | wc -l` (e, para detalhar `tests/`, `git ls-files -- 'tests/test_*.py' | wc -l`);
  - `git ls-files -- .github/workflows | wc -l`;
  - fontes oficiais: `python3` com `json.load` em `data/base_aberta/lugares_oficiais_df.json` + `collections.Counter(...["fonte_tipo"])`;
  - deltas: `git diff --name-status 34cc8c4..321920e` (merge do PR #184 → atual) e `git diff --name-status a704bb8..321920e` (base da issue → atual);
  - suíte: `ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false pytest -q tests`.

### Totais refeitos em 11/12

| Área | Histórico nas tabelas de 09/12 | Issue #226 @ `a704bb8` (citado, não refeito aqui) | **Refeito em 11/12 @ `321920e`** |
| :--- | :---: | :---: | :---: |
| `src/` | 92 | 93 | **94** |
| `frontend/` | 49 | 50 | **50** |
| `docs/` | 101 | 114 | **118** |
| `tests/` | 47 (`conftest.py` + 46 `test_*.py`) | 55 (`conftest.py` + 54 `test_*.py`) | **58 (`conftest.py` + 57 `test_*.py`)** |
| `scripts/` | 10 mantidos listados na Parte 3 | 11 | **11** |
| `.github/workflows/` | 7 na Parte 2 | 8 | **8** |

- **Suíte refeita em 11/12:** `1428 passed in 55.09s` (histórico de 09/12: `1274 passed`; issue #226 citava `1378 passed` @ `a704bb8` — divergência explicada pelo hash posterior conferido aqui).
- **79 lugares oficiais conferidos no JSON:** 79 itens, `fonte_tipo` = `ibram` 28 + `secec` 22 + `gdf` 15 + `setur` 14. É esse `setur` (14) que faltava na descrição do mapa do `AGENTS.md` (“GDF/SECEC/IBRAM”), corrigido na issue #226 junto com a linha de `requirements-docs.txt` (raiz, deps do MkDocs usadas pelo `docs.yaml`) e a citação a `.github/workflows/monitorar-producao.yaml` (1 dos 8 workflows).

### O que entrou depois da auditoria (sem reescrever o histórico)

- **Pós-#184 até `321920e`** (`34cc8c4..321920e`): `git diff --name-status` = **45 arquivos adicionados (A), 76 modificados (M), 0 deletados (D)** — 121 caminhos. Entradas por grupo: `.github/workflows/monitorar-producao.yaml` e `requirements-docs.txt`; ADRs `0024`/`0025`/`0026`; `src/telemetria/metricas_operacionais.py` e `src/salas/explicacao.py`; `scripts/checar_producao.py`; `frontend/src/components/PosRoleFeedbackCard.tsx`; `eval/coletar_langfuse_validacao.py`, `eval/consolidar_validacao.py`, `eval/diagnosticar_funil.py` e resultados em `eval/resultados/validacao-usuarios/` + `eval/resultados/funil/`; 11 `tests/test_*.py` novos (langfuse, métricas, feedback pós-rolê, release, documentação, merge-union de status, melhorias do piloto, diagnóstico do funil, explicação de poucas opções e triagem da pesquisa); docs de entregas da Semana 7, experimentos de 09–10/12, pesquisa pós-rodada e fragmentos `docs/status/2026-12-10-*` (+ `docs/status/README.md`). Merges de PR no intervalo incluem #173, #186, #187, #199, #200, #201, #203, #204, #205, #206, #208, #210, #211, #212 e #214.
- **Só depois da base da issue (`a704bb8..321920e`, PRs #189/#198):** **11 A, 20 M, 0 D** — `docs/decisoes/0025-*.md`, `docs/decisoes/0026-*.md`, `docs/experimentos/2026-12-10-rendimento-cartoes.md`, `docs/status/2026-12-10-198-fechamento-escopo-mvp.md`, `eval/diagnosticar_funil.py`, `eval/resultados/funil/antes.json`, `eval/resultados/funil/depois.json`, `src/salas/explicacao.py`, `tests/test_diagnosticar_funil.py`, `tests/test_explicacao_poucas_opcoes.py`, `tests/test_triagem_pesquisa.py`. É esse delta que explica `src` 93→94, `docs` 114→118 e `tests` 55→58 entre a issue e esta conferência.
- **Remoções conferem:** no delta pós-#184 não há `D`, nenhum arquivo removido na limpeza de 09/12 voltou (conferido com `git ls-files -- <path>`: `src/rag/pipeline_haystack.py`, `tests/test_pipeline_haystack.py`, os 4 scripts legados da Parte 3, `frontend/src/components/MapAndHistoryAccordions.tsx`, `data/base_aberta/lugares_osm.json` e `.github/CODEOWNERS` seguem ausentes), e os totais acima são só aditivos em relação às tabelas históricas.
