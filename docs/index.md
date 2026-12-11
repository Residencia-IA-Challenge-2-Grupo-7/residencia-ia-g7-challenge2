# Orquestrador de Rolês — Documentação Oficial

**Grupo 7 | Residência em IA (Instituto Eldorado & Universidade de Brasília)**

Bem-vindo à documentação técnica e de engenharia do projeto **Qual o Plano? — Orquestrador de Rolês**, desenvolvido como solução para o Challenge 2 com a metodologia Challenge-Based Learning (CBL).

---

## Acessos Rápidos (Produção & Engenharia)

- **Aplicação Web em Produção (Azure Container Apps):** [https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io](https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io)
- **Documentação da API (Swagger):** [https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/docs](https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/docs)
- **Status, Health e Métricas SLIs/SLOs:** [`/status`](https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/status) · [`/health`](https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health) · [`/metrics`](https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/metrics)
- **Mapa Navegável da Arquitetura:** [residencia-ia-g7-arquitetura](https://residencia-ia-challenge-2-grupo-7.github.io/residencia-ia-g7-arquitetura/)
- **Painel de Telemetria:** [Langfuse Cloud](https://cloud.langfuse.com)
- **Repositório GitHub:** [Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2](https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2)

---

## Arquitetura em Produção

A aplicação opera em container único multi-stage no **Azure Container Apps**, integrando:

- **Front-end SPA/PWA:** React 19 + TypeScript + Vite ([ADR 0018](decisoes/0018-frontend-definitivo-react-vite.md)), servido pelo FastAPI na raiz `/`, com criação de sala (e número opcional de participantes esperados), 4 campos secretos, grade de horários, votação múltipla e **Etapa 5 Pós-Rolê** (divisão de conta, Pix Copia e Cola e aprendizado pessoal).
- **Orquestração Multiagente com Sigilo (`RNF-02`):** grafo **LangGraph** ([`arquitetura/multiagente.md`](arquitetura/multiagente.md), [ADRs 0015](decisoes/0015-orquestracao-com-langgraph.md), [0016](decisoes/0016-estrutura-dos-agentes.md) e [0023](decisoes/0023-separacao-orquestracao-e-consolidacao-rag.md)) com **Cofre do Servidor** fora do `MultiAgentState`, **Regra da Menor Miséria** nas 35 RAs ([ADR 0013](decisoes/0013-deslocamento-e-menor-miseria.md)) e **Juiz LLM** na revisão de cartões com orçamento de SLA (`54 s`) e fallback determinístico sem 5xx ([ADR 0014](decisoes/0014-juiz-glm-5.3-flash.md)).
- **RAG Híbrido e Base Curada do DF (353 locais):** **274 lugares curados 2FA** (`gemini-embedding-001`, 3.072 dimensões) + **79 equipamentos públicos oficiais do DF** (GDF/IBRAM/SECEC) integrados à busca, com fallback léxico e suporte a rolês gratuitos ([ADR 0008](decisoes/0008-base-2fa-de-93-lugares-e-lgpd.md), [ADR 0012](decisoes/0012-busca-vetorial-pela-openrouter.md)).
- **Voz Opcional no Campo de Horários:** transcrição Whisper via OpenRouter sem retenção de áudio (ZDR) e consentimento explícito ([ADR 0017](decisoes/0017-voz-no-campo-de-horarios.md)).
- **Persistência, Segurança e LLMOps:** **Supabase PostgreSQL** (salas, contas/sessões em hash SHA-256, despesas/rateios, `usuario_log_pessoal`, métricas operacionais persistentes e expurgo LGPD de 30 dias — [ADR 0019](decisoes/0019-persistencia-de-contas-e-sessoes.md)), teste A/B determinístico ([ADR 0020](decisoes/0020-teste-ab-deterministico-por-sala.md)), detector de drift em 3 camadas e pipeline automatizado de retreino RAG ([ADR 0022](decisoes/0022-estrategia-retreino-rag-llmops.md)).

---

## Mapa da Documentação

| Seção | Conteúdo |
|---|---|
| **Arquitetura & Decisões** | [Arquitetura Multiagente](arquitetura/multiagente.md) · [Visão do Produto](produto/visao.md) · [Requisitos](produto/requisitos.md) · [ADRs (0001–0023)](decisoes/README.md) · [Auditoria do Repositório](auditoria_repositorio.md) |
| **Dados & RAG** | [Visão Geral](dados/README.md) · [Esquema da Base](dados/esquema-base.md) · [Guia de Curadoria](dados/guia-curadoria.md) · [Golden Dataset](dados/golden-dataset-semana3.md) |
| **Entregas & Experimentos** | [Avaliação Consolidada (289 + 79)](experimentos/2026-12-08-avaliacao-final-consolidada.md) · [E2E, RNF-02 e SLA](experimentos/2026-12-08-e2e-rnf02-sla-multiagente.md) · [Validação com Usuários](experimentos/2026-12-09-validacao-usuarios-producao.md) · [Roteiro de Demo](entregas/roteiro-demo-e-checklist-release.md) |

---

## Equipe Multidisciplinar (Grupo 7)

- **Maria Eduarda (Duda):** DevOps, Infraestrutura, Cloud Deploy & ML/LLMOps
- **Letícia Miti Takahashi:** Engenharia de Dados, Curadoria de Conteúdo & RAG
- **Cauan Soares:** Arquitetura da Solução & Orquestração Multiagentes
- **Maria Carolina:** Front-End & Design de Interação (UI/UX)
- **Samara Letícia:** Engenharia de Dados & Logística Geoespacial
