# Status do projeto

> Arquivo vivo. Toda sessão (humana ou de agente) lê no início e atualiza no fim.
> Mantenha curto: o histórico fica em `docs/semanas/` e no `git log`.

**Atualizado em:** 2026-12-10
**Semana do roadmap:** 6 — Aplicação Funcional End-to-End (Integração Completa e Auditoria Final)

## Agora

- **Divergência dos 719 lugares OSM corrigida no README (10/12), mesma branch `fix/coletor-langfuse-v2` (issue #202):** a base de runtime versionada é **289 curados 2FA** (`banco_aprovado_2fa.json` + embeddings 3.072d conferidos) **+ 79 oficiais DF** (GDF/SECEC/IBRAM em `data/base_aberta/lugares_oficiais_df.json`), 368 no total; a coleta OSM de 719 lugares aprovados (branch `feat/coleta-dados-abertos-df`, 03/12) foi removida na auditoria de 09–10/12 e não é runtime — o registro histórico dela permanece no `STATUS.md` de 03/12, sem editá-lo. Teste novo trava contagens e a ausência de `lugares_osm.json`.

- **Correção pós-merge do PR #186 (10/12), branch `fix/coletor-langfuse-v2`:**
  - `eval/coletar_langfuse_validacao.py` migrado da API v1 de traces (removida pelo Langfuse Cloud em 16/11/2026) para **v2 observations + v3 scores**, com paginação por cursor, filtro da observação raiz `grafo_sala_multiagente` e scores booleanos (`convergiu: true`) convertidos — sem escrever de novo os dados do piloto, só a ferramenta;
  - smoke real contra o trace da R1 (`99be144f…`) reproduz a linha colhida à mão em `langfuse.csv`: 35,075 s, 8 chamadas, US$ 0,010439, 1 cartão, motor `multiagente_langgraph`, `privacidade_rnf02` 1,0 e `clareza_tom_cartoes` 0,8;
  - página do experimento incluída na navegação do MkDocs; os 37 testes do piloto seguem verdes. A anomalia da R1 (grafo com 2 membros e 3 confirmações) continua em investigação na #189.

- **Correções da revisão técnica do PR #199 (Cauan, 10/12) na branch `feat/melhorias-feedbacks-piloto`:**
  - trava por sala (`_gerando` + lock por código em `GerenciadorSalas`) impede geração concorrente manual/automática; falha da automática grava aviso no painel e libera o botão manual (sem estado preso em "gerando"); front desabilita o botão enquanto `gerando_sugestoes`/`gerar_automaticamente`;
  - filtro de gratuitos também no multiagente: com pedido explícito ou teto do grupo = 0, os lugares são filtrados antes do cofre e a saída do grafo é pós-filtrada por consumo 0 (a Pesquisa não reintroduz pago); registro com `custo_medio_rs` ausente não conta como gratuito;
  - `participantes_esperados` nunca fica abaixo de quem já entrou na sala (não só dos confirmados), no backend e no botão − do front;
  - docstrings de `CriarSala`/`confirmar` alinhadas (sem esperado definido, geração é manual). Suíte completa **1306 passed** + front `typecheck`/`build` OK.

- **Melhorias dos feedbacks do piloto na sala e nas sugestões (10/12), branch `feat/melhorias-feedbacks-piloto`:**
  - **Rolês gratuitos aceitos:** "gratuito/grátis/de graça/sem gastar" no campo 4 vira vibe `Baratinho` (`src/interpretador/campos.py`); o motor determinístico filtra só lugares gratuitos (custo 0) quando o pedido é explícito e, nesse caso, o fallback soma a base aberta oficial do DF (`integracoes.carregar_lugares_oficiais`) — os 289 curados 2FA não têm nenhum gratuito (PRODUTO #189);
  - **Geração automática ao completar:** `POST /participantes/{id}/confirmar` e `PUT /participantes-esperados` agendam `gerar_automatico_se_completo` em background quando o número esperado terminou de confirmar — sem esperar o clique do organizador (o botão manual segue para regenerar; sem esperado definido não há disparo prematuro); se nada atender, o painel traz `motivo_sem_sugestoes` agregado por motivo (horário/orçamento/não gratuito), sem atribuir a ninguém (RNF-02);
  - **Sala com número de pessoas:** criação aceita `participantes_esperados` (2–20, opcional), entrada além do esperado devolve 409 até o organizador aumentar (`PUT /participantes-esperados`, só organizador); painel expõe `participantes_esperados`, `confirmados_total` e `gerar_automaticamente`; front: campo na criação (HomePage) e seletor −/+ do organizador na Tela 3 (VotacaoPage);
  - **Front:** fim do dia exibido como `00h00` (nunca `24h00`) no resumo/grade do ScheduleGrid (o texto enviado à API mantém `24h00`, que o interpretador converte para o dia seguinte); botão "TikTok" dos cartões virou "Checar lugar";
  - **Persistência:** colunas `salas.participantes_esperados` e `salas.motivo_sem_sugestoes` no `schema.sql` (+ migração idempotente PG) e nos upserts/leitura do `supabase_client.py` (PG e SQLite, com migração de colunas no SQLite legado);
  - **Validação:** `tests/test_melhorias_feedbacks_piloto.py` (7 testes: esperado inválido/bloqueio/aumento, automático ao completar, sem-esperado manual, motivo sem lugar, gratuitos no motor/campos e round-trip SQLite) + suíte completa **1301 passed** e `frontend` (`typecheck` + `build` OK).

- **Agente Pessoal Pós-Rolê ponta a ponta — API, persistência, telemetria sem PII e Etapa 5 na UI (Maria Eduarda, 10/12), issue #183, branch `feat/183-agente-pessoal-pos-role` (PR #187):**
  - `src/salas/rotas.py`, `src/salas/gerenciador_salas.py`, `src/salas/repositorio.py` e `src/db/supabase_client.py` + `src/db/schema.sql`: endpoints `POST /api/salas/{codigo}/pos-role/feedback` e `/confirmar` (exigindo `sala.status == ORQUESTRADO`, rate-limit dedicado, validação de vínculo com a sala sem sondagem `404`/`403`, fallback gracioso de `X-Auth-Token` expirado quando `X-Token` é válido, opt-in explícito e tabela `usuario_log_pessoal` com RLS integrada ao `cofre_da_sala`);
  - privacidade e observabilidade (`RNF-02` / LGPD): `ClienteLLM.json(..., ocultar_conteudo_telemetria=True)` ativado em `src/agentes/pessoal.py:depois_do_role` (registrando apenas modelo, tokens, custo e latência no Langfuse sem enviar comentário bruto ou PII) e contabilização de custo via `metricas_operacionais.registrar_custo_llm`;
  - frontend (`frontend/src/components/Stepper.tsx`, `ResultadoPage.tsx`, `PosRoleSection.tsx`, `PosRoleFeedbackCard.tsx`): Etapa 5 **Pós-Rolê** no `Stepper` liberada ao finalizar o rolê, painel lateral destacado de aprendizado pessoal com exemplos rápidos e sinalização de login para memória entre salas, e clareza na divisão de contas/Pix;
  - `tests/test_pos_role_feedback.py`: cobertura completa do fluxo proposta/confirmação/leitura na sala seguinte, descarte, prompt injection, modo offline, autorização/vínculo, status `409`, fallback de `X-Auth-Token` expirado, ausência de PII em `observar_geracao_llm` e persistência SQL/Supabase.

- **Validação com usuários reais em produção (Samara Letícia, 09–10/12), issue #137, branch `docs/137-validacao-usuarios-producao`:**
  - protocolo com métricas e metas fixadas antes da coleta, questionário pós-rodada, ficha do facilitador e scripts `eval/coletar_langfuse_validacao.py` e `eval/consolidar_validacao.py` (com testes), em [2026-12-09-validacao-usuarios-producao.md](docs/experimentos/2026-12-09-validacao-usuarios-producao.md);
  - 2 rodadas em 10/12 com 6 pessoas de fora da equipe (dados em `eval/resultados/validacao-usuarios/`): geração dentro do RNF-14 (29 s e 27 s), 12 de 12 respostas de compreensão certas e 0 vazamentos (RNF-02); clareza (70%), privacidade percebida (44%) e satisfação (75%) abaixo da meta de 80%; ninguém usou a voz (4 de 6 não viram a opção);
  - achados para o relatório final (#138): o grafo entregou 1 e 0 cartões (R2 caiu no motor de regras), o app guarda o sigilo mas não convence as pessoas disso, e o grafo da R1 recebeu 2 membros com 3 confirmações (a investigar).

- **Métricas operacionais (`GET /metrics` SLIs/SLOs sem PII) e monitoramento/alertas automatizados de produção (Cauan Soares, 08–10/12), issue #159, branch `feat/159-metrics-operacionais-alertas` (PR #173):**
  - `src/telemetria/metricas_operacionais.py`: coletor thread-safe em memória (janelas limitadas por `deque`, zero PII / RNF-02) medindo requisições HTTP (`2xx`/`4xx`/`5xx`, `p50`/`p95`), geração de sugestões (`p50`/`p95`, `multiagente_langgraph` vs fallback `regras`, 0 sugestões), busca RAG (`vetorial` vs fallback `lexica`), vetos do Agente 3 (por motivo canônico fechado + reprovações de texto separadas), custo USD acumulado e em janela móvel de 24 h, e avaliação automática de SLOs configuráveis (`SLO_MAX_*`, `SLO_MIN_AMOSTRAS_TAXA=5`) com status agregado (`ok` / `alerta`);
  - integração em `src/main.py` (middleware HTTP + extensão retrocompatível de `GET /metrics` preservando todos os campos do teste A/B da #161 e alinhado 1:1 ao detector de drift da #160), `src/salas/gerenciador_salas.py`, `src/orquestracao/ferramentas.py` e `src/orquestracao/grafo.py`;
  - `scripts/checar_producao.py` + `.github/workflows/monitorar-producao.yaml`: monitoramento sintético a cada 30 min e via `workflow_dispatch` (com opção `simular_alerta` para validar disparo), consultando `/health`, `/status` e `/metrics` (com retry curto para cold start no Azure e respeitando SLOs/alertas autoritativos do servidor), abrindo/atualizando/fechando automaticamente GitHub Issue com label `alerta:producao` (filtrando PRs) e notificando Discord opcional via `DISCORD_ALERT_WEBHOOK_URL`;
  - `tests/test_metricas_operacionais.py`: 10 testes cobrindo `p50`/`p95`, fallbacks, vetos, janela 24 h de custo, SLOs, cold start (`min_amostras_taxa`), ausência absoluta de PII (RNF-02), retrocompatibilidade com #161/#160, monitoramento sintético e validação do YAML do workflow.

- **Auditoria completa do repositório, refatoração estrutural e limpeza de legados (Maria Eduarda, 09–10/12), branch `chore/auditoria-limpeza-repositorio` (PR #184):**
  - **Separação arquitetural no `src/`:** extraída a camada `src/orquestracao/` (`grafo.py`, `estado.py`, `contratos.py`, `llm.py`, `ferramentas.py`, `cenarios.py`, `README.md`) de `src/agentes/`, mantendo `src/agentes/` restrito aos 5 agentes especialistas + `juiz.py` (Passagem 1 `juiz_parecer=False` documentada como substituída pela conferência determinística de trechos; Passagem 2 ativa); movido `src/state.py` para `src/salas/repositorio.py`;
  - **Remoção de legados e enxugamento de container/CI:** removidos `src/rag/pipeline_haystack.py`, `tests/test_pipeline_haystack.py`, `haystack-ai==3.5.0` de `requirements.txt`, `frontend/src/components/MapAndHistoryAccordions.tsx`, `.github/CODEOWNERS`, 4 scripts obsoletos em `scripts/`, arquivos não-runtime de `data/` e 3 suítes legadas em `tests/`; criados `pytest.ini` (com `PYTEST_ADDOPTS` no `docker-compose.yml` para evitar `PytestCacheWarning` no container) e `.dockerignore` enxuto (mantendo os 5 JSONs de runtime, incluindo `golden_dataset_semana3.json`); corrigidos `.github/workflows/retreino-rag.yaml` (PR automático `chore/retreino-rag-auto`) e `infra/provisionar_azure.sh` (`LANGFUSE_*`);
  - **Documentação, decisões e pendência mapeada:** criado [ADR 0023](docs/decisoes/0023-separacao-orquestracao-e-consolidacao-rag.md), atualizados `docs/arquitetura/` (`checar.mjs`: 59 cards, 52 setas, 0 erros), `AGENTS.md`, `CONTRIBUTING.md`, `Makefile`, `mkdocs.yml`, `.env.example`, `.gitignore` e publicada a auditoria completa em [docs/auditoria_repositorio.md](docs/auditoria_repositorio.md); aberta a **Issue #183** para expor o fluxo do Agente Pessoal pós-rolê (`depois_do_role`) na API e em `PosRoleSection.tsx` após a auditoria;
  - **Validação:** `1274 passed in 32.13s` (`ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false`) + `frontend` (`npm run typecheck && npm run build` OK).

- **Entregas de LLMOps, Pós-Rolê UI e Release (Maria Eduarda, 08–09/12), issues #134, #161 e #139:**
  - **Teste A/B determinístico por sala (#161):** `src/salas/experimentos.py` + [ADR 0020](docs/decisoes/0020-teste-ab-deterministico-por-sala.md) com segmentação determinística entre variantes e contadores iniciais expostos no Langfuse e em `/metrics`;
  - **Frontend Pós-Rolê (#134):** `frontend/src/components/PosRoleSection.tsx` na Tela 4 (`ResultadoPage.tsx`) para lançamento de despesas, rateio por participante e Pix Copia e Cola;
  - **Observabilidade Langfuse e Release (#139):** análises de custo/latência pós-otimização em `docs/experimentos/2026-12-09-analise-observabilidade-langfuse*.md` e roteiro oficial em [docs/entregas/roteiro-demo-e-checklist-release.md](docs/entregas/roteiro-demo-e-checklist-release.md).

- **Pipeline automatizado de retreino RAG com gate de regressão e rollback (Maria Eduarda, 08/12), issue #162, branch `feat/162-pipeline-retreino-rag`:**
  - `scripts/atualizar_e_validar_indice.py`: opera em diretório isolado de staging validando higiene temporal (`expira_em < hoje` + auditoria de `horario_funcionamento` via `funcionamento_do_lugar`), esquema/taxonomia (`src/rag/taxonomia.py`), gate amostral da base oficial (`eval/gate_base_oficial.py`), invariantes completos (`dentro_do_df`, `resolver_ra` com tratamento de `ValueError`, paridade exata `ids_aprovados == ids_vetoriais`, vetores 3.072 dims com norma unitária e detecção de degeneração, `min_lugares` com margem de 15% sobre `knowledge.total_2fa`) e gate de regressão usando os retrievers reais de produção (`src/rag/busca_lexica.simular_recuperacao_rag` offline e `busca_vetorial` opcional via `--online`) sobre o contrato canônico de `eval/baseline_drift.json`; promove atomicamente `.json` e `.csv` em aprovação ou aborta com `exit 1` e rollback completo em reprovação;
  - `.github/workflows/retreino-rag.yaml`: execução semanal (`cron: "0 6 * * 1"`) e manual (`workflow_dispatch` com `dry_run` passado via `env: INPUT_DRY_RUN`), publicação do relatório JSON como artifact de 30 dias e sincronização condicional da base oficial no Supabase;
  - [ADR 0022](docs/decisoes/0022-estrategia-retreino-rag-llmops.md) (indexado em `docs/decisoes/README.md`) formalizando os dois ciclos fechados de retreino em LLMOps/RAGOps e o escopo do runner efêmero do GitHub Actions;
  - `tests/test_retreino_rag.py`: suíte unitária isolada de rede cobrindo promoção atômica (`.json` + `.csv`), rollback por queda de Recall@3/MRR, vetor corrompido, RA inválida, vetor órfão, coordenada fora do DF, embeddings degenerados e integridade da base real.

- **Suíte E2E completa, auditoria zero vazamento (`RNF-02`), otimização de SLA (`RNF-14`) e CI/CD (08/12), issue #135, branch `feat/135-suite-e2e-rnf02-sla`:**
  - `tests/test_e2e_jornada_completa.py`: suíte E2E 100% offline/determinística cobrindo `POST /api/auth/cadastro` + `/login` + `/me`, criação e vínculo de sala, entrada de 3 participantes (texto + voz mockada em `/voz/horarios` com consentimento e sem retenção), geração multiagente integrando RAG curado + base aberta oficial (`tiktok`, `ibram`, `secec`), votação múltipla e fechamento (manual e automático), Pós-Rolê (`/despesas`, rateio `Decimal`/`Fraction`, `/pix` BR Code CRC16 e baixa individual) e persistência real em SQLite sobrevivendo a reinício do servidor;
  - hardening `RNF-02` e otimização SQL: `src/agentes/pessoal.py` (`sanitizar_pedido` com regex único pré-compilado removendo RAs mesmo com pontuação colada, quadras `_QUADRAS`, termos de restrições privadas e aperto financeiro), `src/salas/sugestoes.py` (`_explicacao`) e `src/agentes/grafo.py` (`no_finalizar`) com aviso neutro sem expor restrição faltante específica, `src/agentes/validacao.py` (`varrer_cartao` bloqueando atribuição individual de restrição) e `src/db/supabase_client.py` eliminando consultas N+1 em `participante_janelas` via `JOIN` único;
  - medição real de SLA na OpenRouter (`scripts/medir_sla_multiagente.py`, 5 rodadas, `eval/resultados/sla-multiagente-2026-12-08.json` e `docs/experimentos/2026-12-08-e2e-rnf02-sla-multiagente.md`): o baseline inicial estourou o `RNF-14` (`p50 = 57,327 s`, `p90 = 81,651 s`, `max = 92,086 s`) devido ao nó `no_validacao_textos` (`z-ai/glm-5.3-flash`); com orçamento `prazo_sla_s = 54.0` em `src/agentes/grafo.py`, 1 tentativa no juiz + truncamento de campos longos em `src/agentes/juiz.py`/`llm.py`, prompt conciso (`juiz_comunicacao.md` `2026-12-08.1`) e pesquisa vetorial paralela (`src/agentes/pesquisa.py`), as 5 rodadas reais caíram para **`p50 = 39,158 s`**, **`p90 = 44,911 s`**, **`max = 45,070 s`** (22 chamadas LLM, 0 falhas, 0 vazamentos `RNF-02`, 100% dentro de `<= 60 s`);
  - `1.270` testes passam no modo CI/CD (`pytest -v tests`).

- **Detector de drift em 3 camadas + baseline versionado + workflow agendado (Cauan Soares, 08/12), issue #160, branch `feat/160-detector-drift`:**
  - `eval/baseline_drift.json`: baseline versionado sobre a base consolidada (289 locais 2FA + 79 oficiais DF = 368 locais, 27 RAs canônicas unificadas) com métricas offline/online da revalidação #163 e limiares objetivos para cada camada;
  - `eval/checar_drift.py`: detector em 3 camadas gerando JSON + resumo Markdown e código de saída `2` em alerta (`--nao-falhar-em-drift` opcional):
    - **Knowledge Drift (offline, custo zero):** valida 100% dos vetores (3.072 dims, norma unitária, paridade de IDs com `banco_aprovado_2fa.json`), integridade geográfica (`resolver_ra` + `dentro_do_df`), cobertura de RAs, idade dos registros, gate amostral da base oficial DF e eventos/promoções expirados via `src.salas.horario_lugar.funcionamento_do_lugar` (na base real em `08/12/2026`, já detecta **20/289 = 6,92%** eventos vencidos acima do limite de 5%, fornecendo sinal concreto para o pipeline de reindexação da issue #162);
    - **Retrieval & Quality Drift:** compara `Recall@3`, `MRR`, recusa fora do DF e scores no Golden Dataset (offline léxico por padrão; `--online` roda busca vetorial `gemini-embedding-001` + Juiz híbrido RNF-03/RNF-04/RNF-14, validado ponta a ponta com `Recall@3 = 16/18`, `MRR = 0,8333`, fidelidade `100%`, `0%` alucinação, `p90 = 5,12 s`, `US$ 0,00135`);
    - **Input & Feedback Drift (opcional via `--metrics-url`):** consome `GET /metrics` (issue #159) e alerta em picos de fallback multiagente/léxico/Tela 2, salas com 0 sugestões, vetos do Agente 3 ou erros `5xx`;
  - `.github/workflows/checar-drift.yaml`: execução semanal (`cron: "0 9 * * 1"`) e manual (`workflow_dispatch`), publicação de artefatos e resumo no Job Summary, abertura/atualização automática de GitHub Issue com label `alerta:drift` (sem duplicar e fechando automaticamente ao normalizar) e notificação opcional via `DISCORD_ALERT_WEBHOOK_URL`;
  - `tests/test_checar_drift.py`: 9 testes unitários cobrindo cenário estável, knowledge/retrieval/quality/input-feedback drift, CLI e smoke test real; `1.257` testes passam no total.

- **Serving em produção (batch × online), TCO, construir × comprar e IaC do Azure (Cauan Soares, 08/12), issue #158, branch `docs/158-serving-custo-build-buy-iac`:**
  - [ADR 0021](docs/decisoes/0021-serving-producao-custo-e-build-vs-buy.md) (numeração 0021 para evitar colisão com o ADR 0020 do teste A/B na issue #161): formaliza a arquitetura híbrida batch × online por componente, projeta o TCO mensal em 3 faixas de uso (100 / 1.000 / 10.000 rolês/mês: `US$ 0,30` / `US$ 3–62` / `US$ 126`, diferenciando o perfil atual em produção `1 vCPU / 2.0 GiB` em `scale-to-zero` do perfil enxuto recomendado `0,5 vCPU / 1.0 GiB` para *always-on*, com custo unitário efetivo de `R$ 0,02–0,36`/rolê e custos evitados em Distance Matrix, Vector DB dedicado e GPU self-hosted) e consolida a matriz Construir × Comprar com gatilhos objetivos de revisão;
  - `infra/azure-containerapp.yaml`, `infra/provisionar_azure.sh` e `infra/README.md`: provisionamento declarativo e reproduzível do Azure Container App alinhado à produção real (`rg-orquestrador-roles-prod`, `env-orquestrador`, imagem GHCR, porta 8000, `1.0 vCPU / 2.0Gi`, auto-scale HTTP `minReplicas: 0..1` / `concurrentRequests: 10`, probes `/health` versionadas no YAML, zero segredos hardcoded via `secretRef`, alinhado a `.env.example` e `deploy-azure.yaml`);
  - atualizados `docs/decisoes/README.md`, `AGENTS.md` e `docs/arquitetura/index.html` (`node docs/arquitetura/checar.mjs` com 0 erros).

- **Revalidação consolidada na base expandida 289 + 79 (Cauan Soares, 08/12), issue #163, branch `eval/163-revalidacao-base-expandida`:**
  - `eval/revalidar_base_expandida.py` + [2026-12-08-avaliacao-final-consolidada.md](docs/experimentos/2026-12-08-avaliacao-final-consolidada.md): revalidação do Golden Dataset (20 casos, Juiz GLM 5.3 Flash, sem cache) e dos 2 cenários multiagente sobre a base atual pós-#128/#130/#142 (289 locais 2FA + 79 equipamentos públicos oficiais DF);
  - **achado principal:** com o crescimento 3,1× da base (93 → 289), a busca léxica caiu de 12/20 para 7/20 (`Recall@3`: 55,6% → 27,8%), enquanto a **busca vetorial (`gemini-embedding-001`) manteve 18/20 (90,0%), `Recall@3 = 16/18`, `MRR = 0,8333`, 99,1% de fidelidade factual, 0,0% de alucinação, 0 lugares inventados, `p90 = 5,40 s` e R\$ 0,00056/consulta**; a híbrida RRF 50/50 marcou 13/20 com 100% de fidelidade e `p90 = 4,84 s`;
  - **base aberta oficial DF (79 locais, 26 RAs):** gate `eval/gate_base_oficial.py` aprovado (`100,0%` útil, `0,0%` falso gratuito, `0` erros GDF);
  - **multiagente na base 289:** 0 vazamentos `RNF-02` e custo ~US\$ 0,0011–0,0015/sala; `ROLE-PADR` acertou 0 cartões em 35,8 s (léxica) / 43,1 s (vetorial); no `ROLE-CTRL`, 2 falhas consecutivas de `JSONDecodeError` no juiz `GLM 5.3 Flash` (65–75 s só no juiz) levaram o total a 93–95 s (fallback determinístico segurou os cartões válidos sem vazamento), evidenciando a necessidade de monitoramento de drift (#160) e timeout menor no juiz;
  - inclui análise detalhada de erros/limitações ligadas aos RNFs e síntese da fronteira **ML × LLM × Código Determinístico** para o Relatório Final (#138) e slides (#139).

- **Integridade da base 2FA, embeddings e TLS (Maria Carolina, 08/12), issue #128, branch `fix/128-dados-embeddings-tls` (PR #157):**
  - regeneração do embedding vazio de `tiktok_7676106621365259538` (*Boutique Cara Preta*) e dos registros atualizados via `models/gemini-embedding-001` (289/289 vetores de 3.072 dimensões e norma > 0 em `data/banco_vetorial_embeddings.json` e `.csv`), preservando o `documento_indexado` original dos registros inalterados e confirmando 0 ocorrências de `text-embedding-3-large`;
  - saneamento de 23 inconsistências em `data/banco_aprovado_2fa.json` (20 do lote inicial + 3 residuais da revisão: *Cabiburger* e *Faro Restaurante* padronizados para `"Sudoeste/Octogonal"`, e *Tradicional Restaurante* com centróide oficial de Planaltina `(-15.619, -47.6515)` até geocodificação exata), atingindo 289/289 registros com coordenadas válidas e RAs resolvidas via `resolver_ra`, mantendo o Golden Dataset da Semana 3 intacto;
  - restauração da verificação TLS padrão em `src/rag/banco_vetorial.py` e `src/rag/coletor_tiktok_2fa.py`, envio de `x-goog-api-key` no header, retry exponencial incluindo `http.client.HTTPException`, validação estrita de vetor (sem `bool`/NaN/norma zero), preservação do vetor existente em falhas de regeneração, fechamento de `HTTPError` e guardas de norma zero em `src/rag/busca_vetorial.py`;
  - **ressalva factual (RNF-03) / pendência de curadoria:** em *Golden Black* (`tiktok_7626407354786925831`), a retirada do preço promocional (`R$ 1,99`) eliminou o falso positivo no `cenario_controle_viavel` (22 → 21 aprovados), aplicando o valor padrão `custo_medio_rs: 50.0` da faixa `"Moderado ($$)"` (mesmo critério dos registros legados sem preço citado no áudio); o valor não consta na transcrição do vídeo e aguarda confirmação de cardápio em rodada futura de curadoria;
  - `1.230` testes passam (`python -m pytest tests`).

- **Separação da busca léxica e consolidação da Comunicação (Cauan Soares, 08/12), issue #130, branch `refactor/130-separar-busca-lexica`:**
  - `src/rag/busca_lexica.py`: extraídos `carregar_base_oficial_leticia`, `calcular_similaridade_leticia`, `fundir_rankings`, `recuperar_com_guardrails` e `simular_recuperacao_rag` de `src/telemetria/telemetria.py` (mantendo re-exports limpos para compatibilidade e carregador compartilhado `src/telemetria/_env.py`);
  - remoção de registros falsos de geração/tokens/custo (`texto-fixo-sem-llm`) no Langfuse em `_etapa_generation`, `simular_recuperacao_rag` e `llm_rag._registrar_langfuse` (usando apenas `span` com `usa_llm=False`);
  - `src/agentes/comunicacao.py`: removida a implementação duplicada fora do grafo (`executar_agente_comunicacao` / `no_comunicacao` legado), mantendo `montar_fatos`, `escrever`, `texto_reserva`, `texto_conforme_regras` e `CartaoSugestaoValidado` (preservando `custo_medio_rs`, `fonte_tipo` e `texto_por` dos PRs #140 e #145); removidas menções hardcoded a `"93 lugares"`/`"93 locais"`/`"93 rolês"` em prompts ativos e guardrails;
  - `tests/test_busca_lexica_separacao.py`, `tests/test_agente_comunicacao.py` e `tests/test_integracao_base_aberta.py`: suíte completa verde após sincronização com `origin/main`.

- **Rotas REST de Pós-Rolê: divisão de conta + Pix BR Code (Cauan Soares, 08/12), issue #133, branch `feat/133-pos-role-despesas-pix`:**
  - `src/salas/modelos.py`, `src/salas/gerenciador_salas.py`, `src/salas/rotas.py`: modelos `ItemDespesa`, `RateioDespesa` e `DespesaPosRole` integrados à `Sala`, expondo 5 rotas autenticadas via `X-Token` sob `/api/salas/{codigo}/despesas` (`POST /`, `GET /`, `GET /{despesa_id}`, `GET /{despesa_id}/pix`, `POST /{despesa_id}/rateios/{devedor_id}/pagar`), reutilizando `dividir_despesa` (`Decimal`/`Fraction`) e `gerar_pix` (BR Code com CRC16) de `src/financas/` (sem OCR de nota, fora do escopo);
  - privacidade por ator (`RF-33`, `RF-34`, `RNF-02`): painel público nunca expõe chaves Pix nem dívidas individuais; pagador e organizador veem os rateios completos; cada devedor vê apenas o próprio rateio e o próprio código Pix com aviso de conferência; participante isento vê somente metadados mínimos; baixa do rateio restrita ao pagador ou organizador e idempotente;
  - `src/db/supabase_client.py`: persistência e leitura de `despesas_pos_role` e `despesa_rateios` nos caminhos PostgreSQL (com transação atômica na baixa) e SQLite, sem N+1; `src/financas/divisao_conta.py`: endurecimento contra `bool`, `Infinity`/`NaN` e estouro de `NUMERIC(10, 2)`;
  - `tests/test_pos_role_despesas.py` + `tests/test_smoke.py`: suíte completa passando (cobrindo memória e SQLite com reabertura em disco).

- **Segurança e LGPD em auth/salas (Samara Letícia, 08/12), issue #131, branch `fix/131-seguranca-auth-salas`:**
  - `POST /api/auth/salas` como `organizador` exige o `X-Token` da sala (`403` sem ele); o front manda o token ao criar a sala. Fecha a pendência do [ADR 0019](docs/decisoes/0019-persistencia-de-contas-e-sessoes.md);
  - o expurgo LGPD de 30 dias ([ADR 0008](docs/decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md)) passa a rodar: em segundo plano ao criar sala, no máximo uma vez por hora, pelo método novo `Repositorio.apagar_expiradas` (memória e Supabase). Os testes acharam e corrigiram um bug no SQLite, que apagava a sala até 3h antes por comparar datas como texto;
  - logs de erro sem dados pessoais: tracebacks sem a mensagem da exceção, no nosso logger e no do uvicorn (`src/telemetria/logs_seguros.py`); 503/504 logam só o tipo do erro;
  - 1210 testes passam (`python -m pytest tests`);
  - **pendências:** o grupo confirmar se os 30 dias contam da criação da sala (como está) ou do rolê; os códigos de salas apagadas ficam órfãos em `usuario_salas`; auditar o que o fluxo multiagente manda ao Langfuse e ao LLM; o expurgo depende de alguém criar sala (um `pg_cron` daria garantia por relógio).

- **Integração do Grafo Multiagente + RAG Vetorial na rota de sugestões (Cauan Soares, 04/12), issue #94, branch `feat/94-integracao-multiagente`:**
  - `src/salas/gerenciador_salas.py`: `gerar_sugestoes` ligado diretamente a `cofre_da_sala` + `executar` (`src/agentes/grafo.py`) sobre a base de 289 locais (sem reinterpretar texto bruto, ADR 0008), remapeando `s.por_participante` (`m1..mN` → `Participante.id`) para preservar `meu_custo_e_tempo`; controlada por `ROLES_USAR_MULTIAGENTE` (padrão ativo; `0` força motor de regras) e fallback determinístico resiliente (`motor.gerar`) em erro/timeout externo ou 0 lugares nas travas estritas;
  - `POST /api/salas/{codigo}/gerar-sugestoes` executa busca RAG vetorial (`src/rag/busca_vetorial.py` via `src/agentes/pesquisa.py` e `ferramentas.py`), com fallback determinístico automático para busca léxica em caso de falha/timeout da OpenRouter ou `OFFLINE=1`;
  - `src/salas/modelos.py`, `src/agentes/comunicacao.py`, `src/agentes/grafo.py`, `src/db/schema.sql` e `src/db/supabase_client.py`: campos de cartão `titulo`, `resumo_acesso`, `por_que_combina`, `custo_medio_rs`, `pontuacao`, `texto_por`, além de `Sala.motor` (`"multiagente_langgraph"` | `"regras"`) e `Sala.trace_url` (para destravar a #132 no React), persistidos em memória e PostgreSQL/SQLite (com migração idempotente no SQLite legado e truncamento seguro `titulo[:200]`); `no_finalizar` preparado para múltiplas fontes (`tiktok_url or fonte_url` e `fonte_tipo`, #124);
  - observabilidade: spans dos agentes no Langfuse Cloud recebem `nomes_proibidos=cofre.nomes()` para mascaramento de PII e métricas isoladas por execução (`chamadas[n0:]`), `trace_url` vai no painel da sala e `flush_telemetria()` roda no `finally` da rota;
  - `tests/test_integracao_multiagente_salas.py`: 16 testes de integração cobrindo `cofre_da_sala` + `executar`, remap `m1..mN → p.id`, flag `ROLES_USAR_MULTIAGENTE`, campo `motor`, lugar OSM em `no_finalizar`, LGPD/datas relativas, `OFFLINE=1` (memória e SQLite/Supabase), busca vetorial + Comunicação LLM, fallback em timeout/503/offline pela rota HTTP, migração de SQLite legado, spans/flush do Langfuse e varredura contra vazamento do `Cofre`.

- **Contas e sessões no banco (Samara Letícia, 03/12), issue #117, branch `feat/117-auth-persistente`:**
  - cadastro, login, perfil, logout e o histórico de salas da conta sobrevivem a reinícios com `ROLES_REPOSITORIO=supabase` (o mesmo interruptor das salas); o padrão continua `memoria` ([ADR 0019](docs/decisoes/0019-persistencia-de-contas-e-sessoes.md), proposta);
  - `schema.sql`: `usuarios` com `senha_hash` e `bairro_padrao` e sem o `CHECK` de transporte; tabelas novas `sessoes_auth` (só o SHA-256 do token, expiração e revogação) e `usuario_salas`; migração idempotente para bancos antigos;
  - sessões valem `AUTH_SESSAO_DIAS` (padrão 30); o logout revoga; organizador não é mais rebaixado a participante ao abrir a própria sala; rota nova `GET /api/auth/salas?limite=`;
  - 1106 testes passam (`python -m pytest tests`), com os de contrato rodando em memória e SQLite e os de ponta a ponta reiniciando salas e contas no mesmo banco;
  - **pendências:** rodar num Postgres de verdade (checklist no ADR 0019); issue separada para exigir o token de organizador ao vincular como `organizador`; iterações do PBKDF2 abaixo da OWASP; sem limite de tentativas de login.

- **Coleta de dados abertos no DF — Estratégia A (Maria Carolina, 03/12), na branch `feat/coleta-dados-abertos-df` (derivada de `feat/expansao-base-esquema`):**
  - `src/rag/coletor_dados_abertos.py`: extração determinística via Overpass API no polígono oficial `ISO3166-2 = BR-DF` (licença `ODbL-1.0` com atribuição e sem dados pessoais) combinada e deduplicada com o catálogo auditável de equipamentos públicos do GDF (Centros Olímpicos e Paralímpicos da SEL-DF e museus/complexos culturais da SECEC-DF), com filtro anti-ruído colaborativo;
  - `data/base_aberta/lugares_osm.json` e `data/base_aberta/quarentena_osm.json`: **719 lugares aprovados** com coordenadas GPS exatas (`natureza`: 416, `esporte`: 188, `arte_cultura`: 62, `turismo`: 53), cobrindo **34 das 35 RAs do DF** (**89,2% fora do Plano Piloto**: 641 de 719) e mantendo a base oficial de 93 lugares intacta para reprodutibilidade do golden dataset da Semana 3;
  - `tests/test_coletor_dados_abertos.py`: 10 testes unitários offline cobrindo consulta Overpass QL, higienização de ruídos, regra de gratuidade, semente oficial do GDF, `opening_hours` e deduplicação; **1.078 testes passam** no total.

- **Infraestrutura de expansão da base de rolês — Estratégia E (Maria Carolina, 01/12), na branch `feat/expansao-base-esquema`:**
  - `src/rag/taxonomia.py`: fonte única da verdade da taxonomia em dois níveis (`macro_categoria` + `subcategoria` cobrindo gastronomia, esporte, arte/cultura, turismo, natureza, vida noturna e família), dos 8 rótulos `TIPOS_DE_ROLE_PERMITIDOS` (preservando os 5 legados e adicionando `Esporte / Lazer Ativo`, `Arte / Cultura` e `Turismo / Patrimônio`), esquemas Pydantic estritos (`ExtracaoFator1`, `LugarValidado`, `EventoValidado`) e deduplicação por `place_id` ou distância Haversine + nome normalizado;
  - `src/rag/coletor_tiktok_2fa.py`: remoção do viés exclusivo de gastronomia, suporte a gratuidade confirmada na Trava 2 (`custo_medio_rs = 0.0`, `faixa_de_preco = "Gratuito"`), remoção da nota padrão inventada (`4.7`, RNF-03), registro de `coord_precisao` e proveniência, e parametrização de perfis curadores;
  - `src/agentes/ferramentas.py`, `src/agentes/pesquisa.py`, `src/interpretador/campos.py`, `src/rag/banco_vetorial.py`, `src/salas/horario_lugar.py` e `src/salas/sugestoes.py`: centralização dos mapas de tipos, detecção de preferências de esporte/cultura/turismo, leitura de horários estruturados (`horarios[]`) e expiração automática de eventos (`expira_em`);
  - `src/db/schema.sql`: novas tabelas `lugares` e `eventos` com proveniência, RLS habilitado e migração condicional para `pgvector`;
  - `tests/test_estrategia_e_esquema.py`: nova suíte validando taxonomia, gratuidade, deduplicação, horários estruturados e tabelas SQL; **1.068 testes passam** (`pytest tests --ignore=tests/test_smoke.py`).

- **Semana 5, multimodal (Cauan, 24/11), branch `feat/semana5-voz`:** texto e áudio. Registro em [semana-05.md](docs/semanas/semana-05.md), entrega em [ASSISTENTE_MULTIMODAL.md](docs/entregas/semana-05/ASSISTENTE_MULTIMODAL.md) e relatório técnico em [RELATORIO_TECNICO_SEMANA_05.md](docs/entregas/semana-05/RELATORIO_TECNICO_SEMANA_05.md).
  - **Voz só no campo de horários** da Tela 2 ([ADR 0017](docs/decisoes/0017-voz-no-campo-de-horarios.md), **proposta: falta o acordo do grupo**; o guia oficial ainda diz "sem voz"). Whisper pela OpenRouter com ZDR, áudio só em memória, consentimento e cotas; backend e medição em `src/voz/` e botão integrado no React (`frontend/`).
  - **Campo 2 corrigido** ([experimento](docs/experimentos/2026-11-24-horarios-fala.md)): hora que as regras não usam vira pergunta, em vez de "dia todo".
  - **Medido só com voz sintética:** 46 de 46 ([experimento](docs/experimentos/2026-11-24-voz-horarios.md)). m2 gravou em 26/11: transcrição sem erro, mas 12 de 30 com erro silencioso do interpretador ([experimento](docs/experimentos/2026-11-26-voz-real-m2.md)). Backend da voz e interpretador na main (PR #92), sem o botão. Regras corrigidas no mesmo dia, com o vocabulário da transcrição que tinha ido errado para a main. m3 gravou o roteiro antigo: 13 de 17 lidas inéditas certas, 3 erros silenciosos ("almoço" e "fim do dia"). m4 gravou o roteiro novo: 16 de 18 lidas inéditas certas, mas só 4 de 10 falas livres, com 5 erros silenciosos ("sábado dia 14", "de segunda a quinta", "quinta" numa quinta, positivo dentro de negativo). Esse é o teste cego do relatório ([ASSISTENTE_MULTIMODAL.md](docs/entregas/semana-05/ASSISTENTE_MULTIMODAL.md)). Os casos já foram corrigidos e estão na main (PR #93); medir a correção pede outro conjunto cego ([roteiro](eval/voz/roteiro.md), com o conjunto cego), a revisão do gabarito delas por outra pessoa e o teste no celular.
  - **Demonstração:** `make demo-multimodal` (`OFFLINE=1` sem rede).
  - **RNF-14:** os agentes levaram 64,9 s em uma das rodadas da demonstração; o juiz dos cartões é a etapa lenta.

- **Relatório técnico da semana 4 (Cauan, 20/11), issue #76, branch `docs/76-relatorio-semana4`:** concluído e entregue; por acordo do grupo, o relatório ficou com o Cauan.
  - [RELATORIO_TECNICO_SEMANA_04.md](docs/entregas/semana-04/RELATORIO_TECNICO_SEMANA_04.md), com o `.tex` em ABNT para o Overleaf, o PDF e o ZIP, no formato da semana 3;
  - o demo foi rodado de novo depois dos merges dos PRs #85 (diagrama, #75) e #89 (telemetria, #73): o padrão termina sem cartões em 19,5 s (US$ 0,0045) e o controle com 3 cartões viáveis em 24,6 s (US$ 0,0034); registro na Seção 8.13 do [semana-04.md](docs/semanas/semana-04.md);
  - os prints do Langfuse viraram figuras geradas das observações lidas pela API, porque a conta do Cauan no Langfuse não tem acesso ao projeto do grupo; dá para trocar por prints reais depois;
  - PR #90 (refinamentos da telemetria pedidos na revisão do #89) mesclado; 906 testes passam;
  - mapa da arquitetura atualizado: os 5 agentes e as etapas do grafo como prontos, e o rastreio decidido pelo ADR 0015; falta publicar no site.
- **Diagrama Visual da Arquitetura do Grafo Multiagente (Maria Carolina, 20/11), issue #75, PR #85 mesclado em 20/11:**
  - Documentação técnica em `docs/arquitetura/multiagente.md` e página web `docs/arquitetura/multiagente.html` atualizadas para refletir o grafo real implementado em `src/agentes/grafo.py` (`grafo_agentes.mmd`) e o contrato de `src/agentes/estado.py`;
  - Diagrama vetorial `docs/arquitetura/img/grafo_multiagente.svg` (gerado por `scripts/gerar_grafo_multiagente_svg.py`) e Mermaid com fan-out dos Agentes Pessoais (`Send`) + `no_consolidar_grupo`, `Cofre` do servidor fora do `MultiAgentState` (Canais 1, 2 e 4 no Cofre; Canal 3 como único público), saídas diretas para `no_finalizar` (sem janela comum ou sem lugar viável), laço `avaliar_convergencia` (até 2 voltas), reescrita seletiva em `no_validacao_textos` (máximo 1 vez), Juiz LLM em 2 passagens (#72), preenchimento de preços/tempos/`tiktok_url` em `no_finalizar`, spans reais do Langfuse e SLA do RNF-14 ($\le 60\text{ s}$ para gerar planos);
  - Removido o botão para `multiagente.html` do `docs/arquitetura/index.html` (evitando 404 no site público) e mantida a página no `mkdocs.yml`;
  - Suíte de 6 testes em `tests/test_arquitetura_multiagente.py`; 890 testes passam no total (`pytest tests`).
- **Semana 4, issues do Cauan (17/11):** #64 concluída (PR [#77](https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2/pull/77) mesclado: `MultiAgentState` em `src/agentes/estado.py`). #65 (Agente Pessoal), #70 (Pesquisa) e #71 (grafo) entraram com o PR [#80](https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2/pull/80), e o juiz da #72 com o #86. A #74 (demo, PR #88 mesclado em 20/11) liga o juiz no grafo e roda os dois cenários da #66 com LLM: o padrão termina sem cartões (15 s, US$ 0,0026) e o de controle com 3 cartões viáveis (25 s, US$ 0,0035), com os traces no Langfuse; números e links na Seção 8.11 do [semana-04.md](docs/semanas/semana-04.md). Pendências: o juiz dos cartões pode estourar o RNF-14 quando a 1ª chamada esgota o tempo (uma rodada levou 74 s); a #73 (forma do rastreio) segue em aberto; sem LLM, a Pesquisa acha só 1 dos 5 viáveis do controle (a nota léxica satura); juntar a Comunicação do grafo com o `executar_agente_comunicacao` da #69. As Seções 2 a 4 do `semana-04.md` já descrevem o grafo implementado e servem de base ao diagrama da #75.
- **Dataset de cenários do multiagente (Samara Letícia, 19/11), issue #66, PR na branch `feat/semana4-dataset-cenarios` (revisão atendida):**
  - `data/cenarios_teste_multiagente.json` com dois cenários dos 4 amigos: o padrão da issue (Ceilândia, Águas Claras, Asa Norte e Sobradinho), **sem lugar viável** na base atual, e o de controle (m1 sem vegetariano, m4 saindo de Taguatinga), com 5 lugares viáveis para o caminho feliz;
  - a causa estável do "sem lugar viável" é a restrição vegetariana com o teto de R$ 40 (só 3 lugares da base comprovam opção vegetariana); o deslocamento também veta tudo com o estimador atual, mas isso depende da calibração (#67);
  - `src/agentes/cenarios.py` converte um cenário na entrada do grafo (`para_entrada_do_grafo`), para a #74 e os testes da #67 e da #68 usarem a mesma conversão;
  - achados para a #67, a #68 e a curadoria: o gerador de cartões das salas não descarta trajetos acima de 75 min (sugere o Cachorrão da 5 com mais de 3 h para Sobradinho), a Hamburgueria Espacial tem RA contraditória (Taguatinga no registro, Sobradinho no endereço e na coordenada) e o R$ 1,99 do Golden Black é preço de promoção;
  - 97 testes em `tests/test_cenarios_multiagente.py`; detalhes na Seção 8.3 de [docs/semanas/semana-04.md](docs/semanas/semana-04.md).
- **Agente 4 (Comunicação): Prompt do Anfitrião e Formatação de Cartões em JSON (Maria Carolina, 17/11), issue #69, na branch `feat/semana4-agente-comunicacao`:**
  - Implementação de `src/agentes/comunicacao.py` (`executar_agente_comunicacao(candidatos_validados) -> list[dict]`) e do nó `no_comunicacao` para o LangGraph;
  - System prompt configurado com a persona "Anfitrião de Brasília" em `src/agentes/prompts/comunicacao.md` gerando estritamente `titulo`, `resumo_acesso` e `por_que_combina`;
  - Preço médio, tempos de chegada, endereço oficial e links do TikTok preenchidos deterministicamente fora da LLM no esquema `Sugestao` (RF-06, RNF-04);
  - Zero citação ou vazamento de orçamentos, origens ou restrições individuais (RNF-02);
  - Validação estrita dos cartões via Pydantic (`CartaoSugestaoValidado`) e fallback determinístico offline;
  - 10 testes unitários em `tests/test_agente_comunicacao.py`; 625 testes passam no total (`make test-local`).
- **Agente 2 (Logística & Justiça) (Samara Letícia, 19/11), issue #67, na branch `feat/semana4-agente-logistica`:**
  - `src/agentes/logistica.py`: `executar_agente_logistica` avalia cada candidato da Pesquisa em código puro (RNF-04): primeira janela comum em que o lugar abre, trajeto de cada membro pelo meio mais barato que chega em até 75 min, `nota_menor_miseria` e pontuação 45% aderência, 35% justiça, 20% horário;
  - saída em `CandidatoAvaliado` só com agregados; o trajeto de cada pessoa fica em `Cofre.analises` (RNF-02); a Logística não veta, a Validação (#68) decide;
  - `gerar_parecer`: texto feito por regra ("pior trajeto 85 min de ônibus/metrô; média 62 min"), sem marcador nem RA de origem; o meio só aparece quando pelo menos 2 presentes o usam (RNF-02);
  - `escolher_meio` passou de `src/salas/sugestoes.py` para `src/logistica/transporte_df.py`, compartilhado com a Tela 3;
  - 47 testes novos (40 em `tests/test_agente_logistica.py`, 19 deles rodando os cenários da #66 com a base real; 7 em `tests/test_transporte_df.py`); 789 testes passam no total (`make test-local`, com a `main` do #82 mesclada). Detalhes na Seção 8.4 de [docs/semanas/semana-04.md](docs/semanas/semana-04.md).
- **Telas 1 a 3 do aplicativo (Maria Carolina, 17/11), issue #42, PR #79 (revisão atendida):** implementadas em [src/telas/](src/telas/rotas.py) (branch `feat/frontend-issue-42`): navegação unificada por 3 abas superiores interativas (`1. Criar Sala`, `2. Meus Dados`, `3. Painel e Votação`), alternância dinâmica com histórico e modo demonstração (`DEMO`) com lugares reais de Brasília do catálogo TikTok quando acessado em `/sala/demo`. Revisão da issue #42 / PR #79 totalmente atendida: modo dev oculto por padrão (ativo apenas com `?dev=1` ou `DEMO`), remoção de `onclick` inline (CSP compliance), tratamento de erros 404/5xx sem fallback cego para demo, datas dinâmicas de fim de semana e teste automatizado de RNF-02 cobrindo HTML estático. Suíte de testes de interface passa (`tests/test_interface_app.py`).
- **Juiz do avaliador trocado (Cauan, 17/11):** `z-ai/glm-5.3-flash` no lugar do `xiaomi/mimo-v2.6-pro` ([ADR 0014](docs/decisoes/0014-juiz-glm-5.3-flash.md)). Nas mesmas 94 respostas da rodada 2 da semana 3: US$ 0,057 contra US$ 0,731, p90 de 10,1 s contra 18,8 s, concordância de 90 de 94 sobre haver contradição ([experimento](docs/experimentos/2026-11-17-juiz-glm.md)). O GLM é mais leniente no caso limite do golden_15. Os resultados da semana 3 continuam os do MiMo.
- **Relatório da Semana 3 (Cauan, 13/11), issue #40, branch `feat/40-relatorio-semana3`:**
  - texto em [docs/entregas/semana-03/RELATORIO_TECNICO_SEMANA_03.md](docs/entregas/semana-03/RELATORIO_TECNICO_SEMANA_03.md) e `.tex` (preâmbulo ABNT da semana 2), com as 6 configurações, o critério, a escolha, 6 casos e as limitações da medição da LLM pura;
  - PDF compilado com o Tectonic (`tectonic -X compile docs/entregas/semana-03/RELATORIO_TECNICO_SEMANA_03.tex`; o Overleaf também serve) e pacote `Entregavel_Grupo7_Semana_03.zip`, com o nome que a rota de download do PR #62 procura, gerado por `python scripts/gerar_pacote_semana3.py`. Mudou o `.md`? Atualize o `.tex`, recompile e gere o ZIP de novo;
  - os links do PDF (`/comparativo` e `/entregaveis` em `orquestrador-roles.onrender.com`) são provisórios: trocar pelo endereço do deploy antes da correção dos mentores (segunda, 16/11).
- **Central de Entregáveis da Semana 3 (Maria Carolina, 13/11), issue #39, na branch `feat/frontend-issue-39`:**
  - Interface `/entregaveis` evoluída com o painel da Semana 03 (Comparação LLM Pura vs. RAG) e botão de destaque para `/comparativo`, mantendo os 7 módulos da Semana 02 100% preservados (`RNF-12`);
  - Placar comparativo preenchido dinamicamente a partir de `/api/entregaveis/dados?colecao=benchmark_semana3` para as configurações #1, #3, #4 e #6 (alucinação, afirmações fora da base, acerto do gabarito, precisão de RA, RNF-03 e RNF-14);
  - Visualizador interativo do Golden Dataset com 20 casos (`colecao=golden_semana3`) com filtros por categoria e busca textual;
  - Visualizador dos resultados auditados do Benchmark A/B (`colecao=benchmark_semana3`) com seletor para comparar as 6 configurações avaliadas, notas (`scores`) do avaliador híbrido e escape HTML (`escapeHtml`) contra XSS;
  - Novas rotas em `src/main.py` com helper `_primeiro_arquivo`: `/visualizar/relatorio-semana3-pdf`, `/download/relatorio-semana3-pdf` e `/download/entregavel-semana3-zip`;
  - Nova suíte de testes em `tests/test_entregaveis_semana3.py` (cobrindo integridade da Semana 2, coleções da Semana 3, códigos 200/400/404, elementos HTML da interface e escape de `<script>`).
- **Benchmark oficial A/B das 20 consultas (Letícia Miti, 13/11), issue #38 (revisão da @cadasiso atendida):**
  - `scripts/executar_benchmark_semana3.py` executa as 20 perguntas de `data/golden_dataset_semana3.json` nas 6 configurações da Semana 3 em 2 rodadas, aciona o avaliador híbrido (`src/telemetria/evals_semana3.py`) e registra os 6 experimentos no dataset `golden_dataset_semana3` do Langfuse Cloud via `run_experiment`;
  - resultados detalhados salvos em `data/resultados_benchmark_semana3.json`, `data/resultados_benchmark_semana3.csv`, `docs/entregas/semana-03/BENCHMARK_LLM_VS_RAG_LOG.txt` e documentados em [docs/experimentos/2026-11-13-benchmark-semana3.md](docs/experimentos/2026-11-13-benchmark-semana3.md);
  - **configuração vencedora pelo critério estrito da #38** (p90 <= 5 s, 0 lugares inventados, maior acerto do gabarito, menor custo no desempate): **#3 — RAG sem LLM, texto fixo (`3_rag_sem_llm_texto_fixo`)**, que empata em acerto com a **#4** (**12 de 20** no geral e **10 de 18** no DF), tem **99,2% de fidelidade factual**, **0,0% de alucinação**, **p50 de 0,02 s / p90 de 0,03 s** e vence no desempate por ter **custo real zero (R$ 0,00 e 0 tokens)**. Como decisão de produto à parte para síntese em linguagem natural, usa-se a **#4 — RAG + LLM, busca léxica (`4_rag_llm_busca_lexica`)** (**98,7% de fidelidade**, **0,0% de alucinação na Rodada 1**, **p50 de 3,15 s / p90 de 3,61 s**, **R$ 0,00081/consulta**), evidenciando que na busca por palavras o LLM não aumenta o acerto porque o gargalo está na recuperação (`Recall@3 = 10 de 18`);
  - a **#6 — RAG + LLM, busca vetorial** alcança **18 de 20 (90,0%)** de acerto (16 de 18 no DF, Recall@3 de 88,9% e MRR de 0,8333) e **96,8% de fidelidade factual** (0,7% de alucinação: 1 afirmação em `golden_15`), mas o embedding adiciona ~1,5 s e leva o p90 a **5,83 s**; a **#1 — LLM pura sem raciocínio** acerta **0 de 18** no DF e inventa **32 lugares em 13 de 20 casos**;
  - `tests/test_resultados_benchmark.py` adicionado (10 testes validando completude dos 20 casos × 6 configurações, métricas, CSV, respostas da Rodada 2 e log TXT).
- **Fonte da verdade sobre o app: [GUIA_OFICIAL_PROJETO.md](GUIA_OFICIAL_PROJETO.md)** (10/11). Resumo do que ele fechou:
  - ciclo completo do rolê: sala, 4 campos secretos, 3 a 4 cartões, votação múltipla e, depois, foto da nota fiscal, divisão e Pix;
  - **sem voz** ([ADR 0009](docs/decisoes/0009-entrada-pelos-4-campos-de-texto.md)); a multimodalidade da semana 5 é a foto da nota fiscal;
  - **base oficial de 93 lugares** do TikTok com validação em 2 fatores ([ADR 0008](docs/decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md)); `src/base/` (Overture) e `src/voz/` saíram do repositório, e os ADRs 0005 e 0006 ficaram como substituídos;
  - distância e transporte pelas 35 RAs com a regra da Menor Miséria; banco das salas no Supabase.
  - As tarefas da semana de cada integrante estão na seção 4 do guia.
- **Comparação LLM pura × RAG (Cauan, 12/11), issue #34, na branch `feat/34-comparador-ab`:**
  - `POST /api/comparativo/executar` roda a mesma pergunta nos dois modos, em paralelo, e devolve o contrato JSON da issue, com o gabarito quando a pergunta vem do golden; `GET /api/comparativo/golden` lista as perguntas ([ADR 0011](docs/decisoes/0011-comparativo-ab-com-o-mesmo-llm.md));
  - **Modo A:** DeepSeek V4.1 Flash sem documentos ([ADR 0010](docs/decisoes/0010-baseline-llm-pura-e-guardrails.md), PR #49). **Modo B:** busca com guardrails e o mesmo modelo com os lugares recuperados (`src/rag/llm_rag.py`). Antes, o Modo B era um texto fixo sem LLM;
  - prévia com os 10 casos do golden: o lugar do gabarito veio nas fontes do Modo B em 6 de 8 casos do DF, e as 2 perguntas fora do DF foram recusadas sem chamar o LLM. p90 de 5,1 s no Modo A e 4,8 s no Modo B. Os 2 erros são da busca: o VBQ (Samambaia) não foi recuperado, e o golden_06 foi bloqueado com aderência 0,62;
  - com o raciocínio alto ligado nos dois modos ([experimento](docs/experimentos/2026-11-12-comparativo-raciocinio.md)), o Modo B acertou os mesmos 6 de 8, mas o p90 foi a 7,3 s; a LLM pura passou a recusar em 6 de 10. O Modo B sem raciocínio continua a melhor configuração;
  - PRs #52 (tela) e #53 (motor) na `main`.
- **Busca vetorial e raciocínio no comparativo (Cauan, 12/11), PR #56 na `main`:**
  - busca vetorial com o `gemini-embedding-001` pela OpenRouter, a mesma chave do resto do projeto (vetores idênticos aos da base, cosseno 1,0), e híbrida ([ADR 0012](docs/decisoes/0012-busca-vetorial-pela-openrouter.md));
  - prévia com 10 casos ([experimento](docs/experimentos/2026-11-12-busca-vetorial.md)): lugar certo em 7 de 8 com a vetorial (6 de 8 por palavras), mas o p90 do Modo B vai a 6,1 s por causa do embedding (1,6 s). O padrão segue sendo a busca por palavras até a #38 escolher;
  - a rota e a tela do comparativo ganharam a escolha do raciocínio (dois modos) e da busca (Modo B);
  - a base tem lugares repetidos (Espaguete, Dunkin' Donuts, Johnny Joy, Anime Summit, ExpoFlores 2026; Filomenambúrguer com duas grafias), para a curadoria;
  - 208 testes no PR.
- **Golden dataset completo (Samara, 12/11), issue #32, PR #57 na `main`:**
  - os 20 casos em `data/golden_dataset_semana3.json`: 5 geoespaciais, 3 de horário, 2 fora do DF, 5 de preço exato, 3 de ambiência e restrição alimentar e 2 de conflito e gírias;
  - catálogo, regras e limitações conhecidas em [docs/dados/golden-dataset-semana3.md](docs/dados/golden-dataset-semana3.md); `tests/test_golden_dataset.py` trava os 20 casos, as 6 categorias e o preço contra o `custo_medio_rs`;
  - a prévia do comparativo usou só os 10 primeiros; os casos 11 a 20 já aparecem em `GET /api/comparativo/golden`.
- **Avaliação automatizada híbrida e Haystack (Eduarda, 12/11), issue #36, PR #60 (revisão da @cadasiso atendida em 13/11):**
  - `src/telemetria/evals_semana3.py`: checagem em código (RNF-04) + juiz MiMo-V2.6-Pro (`xiaomi/mimo-v2.6-pro`, temperatura 0, sem retenção), com fallback offline. Detalhe de regras e notas no docstring do módulo;
  - notas (`None` = não avaliado): `fidelidade_factual_rnf03`, `taxa_alucinacao` (só o que a base desmente), `taxa_fora_da_base` (não verificável), `precisao_geoespacial_ra`, `acerto_gabarito`, `abstencao` e `sla_latencia_rnf14`. Recusa e "não sei" valem igual nos dois modos; sem piso fixo; o juiz vê os mesmos campos do Modo B e não vê o veredito do código;
  - `POST /api/comparativo/avaliar` recebe só o `id_comparativo` devolvido por `/executar` (resultado guardado 15 min em memória, avaliado uma vez por id); erros viram 404 ou 500 sem a mensagem da exceção;
  - Langfuse: `input` e `output` nas gerações, scores no trace, sem a nota fixa `fidelidade_rnf03_zero_alucinacao`;
  - Haystack (`src/rag/pipeline_haystack.py`) com os campos reais da base: recall@3 de 2 para 14 de 18 ([experimento](docs/experimentos/2026-11-13-haystack-recall.md));
  - **565 testes passam** (`PYTHONPATH=. pytest tests`, fora o `test_smoke`, que precisa do `torch`).
- **Back-end das salas (Cauan, 10/11), PR #48 na `main`:**
  - `src/interpretador/campos.py`: os 4 campos viram RA (apelidos, quadras como SQN e QNM, estações de metrô), janelas pelo `tempo.py`, teto pelo `numeros.py` e tags com os rótulos da base. Tudo por regras; o LLM do ADR 0007 só entra se as regras não acharem nenhum dia ([ADR 0009](docs/decisoes/0009-entrada-pelos-4-campos-de-texto.md));
  - `src/state.py` (repositório em memória, pronto para trocar pelo Supabase) e `src/salas/` (gerenciador, cruzamento de horários, horário de funcionamento dos lugares, cartões, votação);
  - rotas em `/api/salas`: criar, painel, participantes (entrar, corrigir, confirmar, própria visão), gerar sugestões, votar e fechar votação. Contrato e exemplo em [src/salas/README.md](src/salas/README.md);
  - **110 testes passam** (`python -m pytest tests`), entre eles o fluxo de 3 participantes da issue #43 (`tests/test_salas_backend.py`) e uma varredura das respostas públicas atrás do teto de cada um; o CI e o `make test` passaram a rodar todos os testes;
  - códigos de sala no formato `ROLE-7KQ2`; issue #43 fechada.
- **Banco das salas (Eduarda), PR #50 na `main`:** `RepositorioSupabase` com `ROLES_REPOSITORIO=supabase`; o caminho do Postgres ainda não roda em nenhum teste, então o padrão continua `memoria`.
- **Finanças (Cauan, 12/11), issue #45, na branch `feat/45-financas`:** `src/financas/` com o orçamento sigiloso (só respostas sim ou não para fora), a divisão da conta com itens que só parte consumiu e centavos com quem pagou (RF-32), e o código Pix copia e cola estático (BR Code com CRC16, RF-33). O gerador reproduz um exemplo de código estático que tomamos como do manual do Banco Central (não conferido na fonte). `teto_seguro_grupo` já encaixa nas salas. Faltam as rotas da Tela 4 (lançar gasto, ver dívida, marcar como pago) e a criptografia da chave Pix no banco. 236 testes.
- **Encaixes pendentes** (o código usa uma reserva simples até chegarem; assinaturas em [src/salas/README.md](src/salas/README.md#encaixe-das-peças-das-colegas)):
  - Eduarda: `teto_seguro_grupo` em `src/financas/`;
  - Samara: **entregue na issue #44** (`estimar_deslocamento`, `nota_menor_miseria` e `calcular_score_justica_espacial` em `src/logistica/transporte_df.py`, pontos das 35 RAs em `data/regioes_df_gps.json`); as salas já usam o módulo no lugar da reserva. Regra, números e pendências no [ADR 0012](docs/decisoes/0012-deslocamento-e-menor-miseria.md);
  - Letícia: a busca com filtros, que hoje entra pela `calcular_similaridade_leticia`;
  - Maria Carolina: as Telas 1 a 3 chamando as rotas acima (tokens no cabeçalho `X-Token`).
- **Problemas achados na base** (para a Letícia, registrados no [ADR 0008](docs/decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md#riscos-e-limitações)):
  - os 2 eventos do Gama têm coordenadas no Plano Piloto, e o lugar de Planaltina não tem coordenadas;
  - 14 itens são eventos ou promoções com datas que já passaram e saem das sugestões;
  - 21 lugares só dizem "Consultar no local";
  - a Lefit tem `custo_medio_rs = 28.0` e `trava_2_preco_ok = true`, mas o vídeo não cita preço; o `horario_funcionamento` do Saguari é o do happy hour, não o de abertura.
- **Risco aberto:** os termos do TikTok e o direito autoral do perfil de origem. O app mostra só fatos curtos e o link do vídeo; para uso além do acadêmico, pedir permissão por escrito ao autor.
- **Requisitos v0.4** em [docs/produto/requisitos.md](docs/produto/requisitos.md): voz removida (RF-39, RF-40), 4 campos no lugar da conversa privada, votação múltipla. A revisão completa com o grupo continua pendente.
- **Mapa da arquitetura** atualizado com o guia oficial (base de 93, 4 campos, sem voz, Supabase, salas e pós-rolê) em [docs/arquitetura/index.html](docs/arquitetura/index.html). **Falta publicar** com `publicar.sh`.
- **Plano do MVP navegável** ([docs/produto/plano-mvp.md](docs/produto/plano-mvp.md), rascunho local, fora do git): propõe Jinja2 + HTMX e voz, o que o guia oficial mudou. Revisar antes de usar.
- Histórico da semana 2 (pipeline da Overture, voz, interpretador medido com 97,1% no RNF-08): [docs/semanas/semana-02.md](docs/semanas/semana-02.md) e [docs/experimentos/](docs/experimentos/2026-11-05-voz-e-interpretador.md).
- Relatórios: semana 1 em [docs/entregas/semana-01/](docs/entregas/semana-01/), semana 2 em [docs/entregas/semana-02/](docs/entregas/semana-02/).
- Mapa da arquitetura publicado em [residencia-ia-challenge-2-grupo-7.github.io/residencia-ia-g7-arquitetura](https://residencia-ia-challenge-2-grupo-7.github.io/residencia-ia-g7-arquitetura/); como editar: [docs/arquitetura/AGENTS.md](docs/arquitetura/AGENTS.md).
- Repositório na organização do grupo: [Residencia-IA-Challenge-2-Grupo-7](https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2) (privado).

## Próximos passos (Cauan, conforme o guia)

- Abrir o PR da issue #34, que destrava a #36 (Eduarda), a #37 (Maria Carolina) e a #38 (Letícia Miti). O PR #52 (interface do comparativo) precisa passar a usar estas rotas.
- Melhorar a busca do Modo B (filtro por RA; o golden_06 bloqueado pelo limiar), sem misturar com a avaliação da #38.
- Quinta: ligar as peças da Eduarda, da Samara e da Letícia quando chegarem e apoiar a Maria Carolina na integração das telas.
- Sexta: rodar o fluxo de uma sala inteira com as peças reais e o Supabase; revisar os ADRs 0008 e 0009 com o grupo.
- Ainda faltam no back-end das salas: prazos de resposta (RF-12), confirmação de presença (RF-26), modo "palavra final do organizador" (RF-24) e regra de datas do organizador (RF-14).

## Pacote de definição do projeto (entregável da semana 1)

- [x] Cenário escolhido
- [x] Problema
- [x] Essential Question
- [x] Mapa de stakeholders (PDF da equipe; precisa tirar jogos)
- [x] Personas (PDF da equipe; limite de sala a corrigir para 20)
- [ ] Requisitos funcionais e não funcionais (v0.3; falta revisão do grupo e coluna Métrica)
- [x] Riscos (PDF da equipe; R-01 a R-09 na numeração nova, no relatório os 6 de maior P × I)
- [x] Premissas (PDF da equipe)
- [x] Métricas de sucesso (PDF da equipe; 7 métricas, no relatório as 3 de resultado)
- [x] Guiding questions (PDF da equipe)
- [x] Montar o relatório .docx a partir do plano (falta completar os sobrenomes na capa e conferir duas referências)

## Próximos passos dos requisitos

- Revisar a v0.4 com o grupo, principalmente as escolhas de comportamento de 29/10 e a seção "Questões em aberto" do documento.
- Preencher a coluna Métrica (M-NN) quando o plano de métricas fechar. O resultado do formulário ajusta as prioridades, e as métricas dão os números dos RNF.
- No documento final, só os Must, agrupados nas 12 capacidades sugeridas no próprio arquivo.
- Escrever os requisitos das extensões futuras (Modo Descoberta, videogames, versão para menores), se sobrar tempo.
- Quando houver código (semana 2), avaliar `openspec init` e migrar cada capacidade para `openspec/specs/`.

## Em aberto

- Convidar os integrantes do grupo para a organização no GitHub
- Confirmar as datas do roadmap
- Combinar com o grupo a convenção de IDs (RF, RNF, R, M) para a rastreabilidade
- Confirmar com o grupo o canal do MVP (ADR 0003)
- No documento da equipe: criar a P19 e a P20 na guia Premissas e alinhar a numeração das guias à do relatório (4 Stakeholders, 8 Riscos, 9 Métricas, 10 Guiding Questions)
- Decidir se o RF-37 (avaliação) sobe para Must, já que a métrica M-03 depende dele
- Painel da sala: o guia mostra quem já preencheu, e o RF-45 dizia para não mostrar quem falta (requisitos v0.4)
- LGPD das salas (ADR 0008): região do Supabase (`sa-east-1`) e prazo para apagar as salas (proposta: 30 dias depois do rolê)

## Integrantes

Papéis definidos em 29/10 ([ata](docs/atas/2026-10-29.md)); a divisão mais detalhada (DevOps, UX/UI e front-end, back-end, testes, engenharia de IA) segue em discussão.

- Cauan Soares: Arquiteto da Solução
- Letícia Miti: Cientista de Dados
- Maria Carolina: Engenheira de Dados
- Maria Eduarda: ML/LLMOps
- Samara Letícia: Engenheira de Dados
