# Decisões técnicas (ADRs)

Cada decisão relevante vira um arquivo numerado (`0001-escolha-do-vector-store.md`, `0002-...`), criado a partir de [0000-template.md](0000-template.md). As seções do template seguem as restrições do desafio: justificar, explicitar riscos, validar com métricas e citar evidências.

Não apague nem reescreva uma decisão antiga: se ela mudar, crie uma nova e marque a anterior como "substituída por NNNN".

## Índice

| Nº | Decisão | Status |
|---|---|---|
| [0001](0001-escolha-do-orquestrador-de-roles.md) | Seguir com o Orquestrador de Rolês | aceita |
| [0002](0002-recorte-do-mvp.md) | Recorte do MVP: só o modo com amigos | aceita |
| [0003](0003-canal-app-web.md) | Canal do MVP: app web próprio | aceita |
| [0004](0004-fonte-e-manutencao-da-base.md) | Fonte e manutenção da base de lugares e eventos | aceita (v2, após [crítica](revisoes/0004-critica.md)); parcialmente substituída por 0005 e, nas fontes, por 0008 |
| [0005](0005-coleta-automatica-e-base-vetorial.md) | Coleta automática e base vetorial (PostgreSQL + pgvector) | substituída por 0008 |
| [0006](0006-transcricao-de-fala.md) | Transcrição de fala: Whisper pelo Groq como padrão, MLX no Mac como opção local | substituída por 0009 (sem voz); retomada no campo de horários por 0017 |
| [0007](0007-interpretador-e-contrato-de-busca.md) | Interpretador de mensagens e contrato da busca usada pelos agentes | aceita (contrato da busca; conversa privada substituída pelos 4 campos de 0009) |
| [0008](0008-base-2fa-de-93-lugares-e-lgpd.md) | Base oficial de 93 lugares (validação em 2 fatores) e conformidade com a LGPD | aceita (base expandida para 289 + 79 e medidas LGPD implementadas) |
| [0009](0009-entrada-pelos-4-campos-de-texto.md) | Entrada pelos 4 campos de texto, interpretados por regras (sem voz) | aceita (voz opcional no campo de horários incorporada por 0017) |
| [0010](0010-baseline-llm-pura-e-guardrails.md) | Baseline LLM pura (DeepSeek V4.1 Flash) e guardrails determinísticos do RAG | aceita |
| [0011](0011-comparativo-ab-com-o-mesmo-llm.md) | Comparativo A/B: o Modo B gera a resposta com o mesmo LLM do Modo A | aceita |
| [0012](0012-busca-vetorial-pela-openrouter.md) | Busca vetorial do Modo B com o gemini-embedding-001 pela OpenRouter | aceita |
| [0013](0013-deslocamento-e-menor-miseria.md) | Deslocamento no DF (Haversine × fator de rota) e nota de justiça da Menor Miséria | aceita |
| [0014](0014-juiz-glm-5.3-flash.md) | Juiz do avaliador: GLM 5.3 Flash no lugar do MiMo-V2.6-Pro | aceita (configurável via `JUIZ_LLM_MODELO`; produção `qwen/qwen3-32b`) |
| [0015](0015-orquestracao-com-langgraph.md) | Orquestração dos agentes com LangGraph | aceita |
| [0016](0016-estrutura-dos-agentes.md) | Estrutura dos agentes: Pessoal, Pesquisa, Logística, Validação e Comunicação | aceita |
| [0017](0017-voz-no-campo-de-horarios.md) | Voz no campo de horários, com o Whisper pela OpenRouter | aceita |
| [0018](0018-frontend-definitivo-react-vite.md) | Frontend definitivo em React + TypeScript (Vite) integrado ao FastAPI | aceita |
| [0019](0019-persistencia-de-contas-e-sessoes.md) | Contas, sessões e histórico de salas persistidos no banco | aceita |
| [0020](0020-teste-ab-deterministico-por-sala.md) | Teste A/B determinístico por sala com telemetria segmentada (Langfuse e `/metrics`) | aceita |
| [0021](0021-serving-producao-custo-e-build-vs-buy.md) | Serving em produção (batch × online), análise de custo (TCO) e construir × comprar | aceita |
| [0022](0022-estrategia-retreino-rag-llmops.md) | Estratégia de retreino contínuo em LLMOps / RAGOps com gate de regressão e rollback | aceita |
| [0023](0023-separacao-orquestracao-e-consolidacao-rag.md) | Separação da camada de orquestração, repositório de salas e consolidação do RAG próprio | aceita |
| [0024](0024-ssot-base-rag-e-paridade-schema-supabase.md) | SSOT da base curada RAG em JSON/RAM e paridade do schema Supabase | aceita |
| [0025](0025-fechamento-escopo-mvp-e-backlog-pos-entrega.md) | Fechamento de escopo do MVP, decisões sobre requisitos pendentes e backlog pós-entrega | aceita |
| [0026](0026-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md) | Funil de cartões: triagem antes da busca, grupo inteiro primeiro e fallback com o veto de distância | aceita, parcialmente substituída por 0030 (sem teto de deslocamento) |
| [0030](0030-sem-teto-maximo-de-deslocamento.md) | Sem teto máximo de deslocamento: distância ordena, não veta | aceita |
| [0027](0027-rls-usuario-log-pessoal-e-opt-in-granular.md) | RLS explícito em `usuario_log_pessoal` (só `service_role`; `anon` negado) e opt-in granular no pós-rolê | aceita |
| [0028](0028-sair-remover-e-apagar-sala.md) | Sair da sala, remover participante e apagar sala: descarte em votação, bloqueios 409 e limpeza de vínculos | aceita |
| [0029](0029-ambiente-e-credenciais-de-conta.md) | Trava de banco remoto fora de produção e credenciais no baseline OWASP (PBKDF2 600 mil, senha de 8, sessão de 7 dias) | aceita |


A pasta [revisoes/](revisoes/) guarda as críticas feitas por outros agentes ou pessoas a um ADR (`NNNN-critica.md`), as respostas do autor e o prompt usado para pedir a crítica.
