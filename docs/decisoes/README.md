# Decisões técnicas (ADRs)

Cada decisão relevante vira um arquivo numerado (`0001-escolha-do-vector-store.md`, `0002-...`), criado a partir de [0000-template.md](0000-template.md). As seções do template seguem as restrições do desafio: justificar, explicitar riscos, validar com métricas e citar evidências.

Não apague nem reescreva uma decisão antiga: se ela mudar, crie uma nova e marque a anterior como "substituída por NNNN".

## Índice

| Nº | Decisão | Status |
|---|---|---|
| [0001](0001-escolha-do-orquestrador-de-roles.md) | Seguir com o Orquestrador de Rolês | aceita |
| [0002](0002-recorte-do-mvp.md) | Recorte do MVP: só o modo com amigos | aceita |
| [0003](0003-canal-app-web.md) | Canal do MVP: app web próprio | proposta |
| [0004](0004-fonte-e-manutencao-da-base.md) | Fonte e manutenção da base de lugares e eventos | aceita (v2, após [crítica](revisoes/0004-critica.md)); parcialmente substituída por 0005 e, nas fontes, por 0008 |
| [0005](0005-coleta-automatica-e-base-vetorial.md) | Coleta automática e base vetorial (PostgreSQL + pgvector) | substituída por 0008 |
| [0006](0006-transcricao-de-fala.md) | Transcrição de fala: Whisper pelo Groq como padrão, MLX no Mac como opção local | substituída por 0009 (sem voz) |
| [0007](0007-interpretador-e-contrato-de-busca.md) | Interpretador de mensagens e contrato da busca usada pelos agentes | proposta; a conversa privada deu lugar aos 4 campos (0009) |
| [0008](0008-base-2fa-de-93-lugares-e-lgpd.md) | Base oficial de 93 lugares (validação em 2 fatores) e conformidade com a LGPD | aceita (medidas de LGPD em proposta) |
| [0009](0009-entrada-pelos-4-campos-de-texto.md) | Entrada pelos 4 campos de texto, interpretados por regras (sem voz) | aceita (escopo); interpretação por regras em proposta |
| [0010](0010-baseline-llm-pura-e-guardrails.md) | Baseline LLM pura (DeepSeek V4.1 Flash) e guardrails determinísticos do RAG | proposta |
| [0011](0011-comparativo-ab-com-o-mesmo-llm.md) | Comparativo A/B: o Modo B gera a resposta com o mesmo LLM do Modo A | proposta |
| [0012](0012-busca-vetorial-pela-openrouter.md) | Busca vetorial do Modo B com o gemini-embedding-001 pela OpenRouter | proposta |
| [0013](0013-deslocamento-e-menor-miseria.md) | Deslocamento no DF (Haversine × fator de rota) e nota de justiça da Menor Miséria | proposta |
| [0014](0014-juiz-glm-5.3-flash.md) | Juiz do avaliador: GLM 5.3 Flash no lugar do MiMo-V2.6-Pro | aceita |
| [0015](0015-orquestracao-com-langgraph.md) | Orquestração dos agentes com LangGraph | aceita |
| [0016](0016-estrutura-dos-agentes.md) | Estrutura dos agentes: Pessoal, Pesquisa, Logística, Validação e Comunicação | proposta |
| [0017](0017-voz-no-campo-de-horarios.md) | Voz no campo de horários, com o Whisper pela OpenRouter | proposta |
| [0018](0018-frontend-definitivo-react-vite.md) | Frontend definitivo em React + TypeScript (Vite) integrado ao FastAPI | aceita |
| [0019](0019-persistencia-de-contas-e-sessoes.md) | Contas, sessões e histórico de salas persistidos no banco | proposta |
| [0020](0020-teste-ab-deterministico-por-sala.md) | Teste A/B determinístico por sala com telemetria segmentada (Langfuse e `/metrics`) | aceita |
| [0021](0021-serving-producao-custo-e-build-vs-buy.md) | Serving em produção (batch × online), análise de custo (TCO) e construir × comprar | proposta |
| [0022](0022-estrategia-retreino-rag-llmops.md) | Estratégia de retreino contínuo em LLMOps / RAGOps com gate de regressão e rollback | aceita |
| [0023](0023-separacao-orquestracao-e-consolidacao-rag.md) | Separação da camada de orquestração, repositório de salas e consolidação do RAG próprio | aceita |
| [0024](0024-funil-de-cartoes-triagem-grupo-inteiro-e-fallback.md) | Funil de cartões: triagem antes da busca, grupo inteiro primeiro e fallback com o veto de distância | proposta |


A pasta [revisoes/](revisoes/) guarda as críticas feitas por outros agentes ou pessoas a um ADR (`NNNN-critica.md`), as respostas do autor e o prompt usado para pedir a crítica.
