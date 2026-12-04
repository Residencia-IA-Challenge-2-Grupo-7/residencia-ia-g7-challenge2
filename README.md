# Residência IA UnB · Grupo 7 · Challenge 2

Programa de Residência em IA do Instituto Eldorado em parceria com a UnB (metodologia CBL).

**Big Idea:** Qualidade de Vida — *"Empoderando pessoas com IA para compreender melhor, decidir melhor e viver melhor."*

**Desafio:** projetar e desenvolver uma solução baseada em IA capaz de apoiar a tomada de decisão em um contexto relacionado à qualidade de vida.

## 🚀 Aplicação em Produção (Render)

* **🎭 Aplicação & Chat RAG:** [https://orquestrador-roles.onrender.com/rag](https://orquestrador-roles.onrender.com/rag)
* **📂 Central Interativa de Entregáveis (Semana 2):** [https://orquestrador-roles.onrender.com/entregaveis](https://orquestrador-roles.onrender.com/entregaveis)
* **Status da API:** [https://orquestrador-roles.onrender.com/status](https://orquestrador-roles.onrender.com/status)

---

| Semana | Foco | Entregável |
|---|---|---|
| 1 | Problema, stakeholders, riscos e métricas | Definições do projeto |
| 2 | Base de conhecimento e recuperação | Primeiro mecanismo RAG |
| 3 | Comparação LLM x RAG | Respostas baseadas em evidências |
| 4 | Sistema multiagentes | Primeiro sistema multiagentes |
| 5 | Multimodalidade | Agentes multimodais |
| 6 | Integração completa | Aplicação funcional |
| 7 | Testes e refinamento | Relatório final + apresentação |

## Onde está cada coisa

- **[GUIA_OFICIAL_PROJETO.md](GUIA_OFICIAL_PROJETO.md): GUIA OFICIAL ÚNICO DO PROJETO (arquitetura fechada, telas, banco na nuvem e divisão de tarefas)**
- [STATUS.md](STATUS.md): em que pé o projeto está agora
- [AGENTS.md](AGENTS.md): contexto e regras para agentes de IA (e humanos)
- [docs/desafio/](docs/desafio/): enunciado original do Challenge 2
- [docs/decisoes/](docs/decisoes/): decisões técnicas (ADRs)
- [docs/semanas/](docs/semanas/): registro semanal

## Deploy em Produção (Azure Container Apps) e Rollback

Cada merge na `main` dispara o workflow [`.github/workflows/deploy-azure.yaml`](.github/workflows/deploy-azure.yaml), que executa toda a suíte `pytest` (com build do front-end Vite), constrói a imagem Docker passando `ARG GIT_SHA`, publica no GHCR (`ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha>`) e atualiza o Container App `orquestrador-roles`, validando `/health` e o campo `versao` em `/status`.

- **Configuração necessária no repositório GitHub:**
  - **Secrets (OIDC):** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`
  - **Variable (ou Secret):** `AZURE_RESOURCE_GROUP` (nome do grupo de recursos no Azure)
- **Rollback para versão anterior:** basta apontar o Container App para a tag do commit anterior já publicada no GHCR:
  ```bash
  az containerapp update \
    -n orquestrador-roles \
    -g <AZURE_RESOURCE_GROUP> \
    --image ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha-anterior>
  ```
