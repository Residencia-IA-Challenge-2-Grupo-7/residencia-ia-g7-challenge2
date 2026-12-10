# Qual o Plano? — Orquestrador de Rolês

Aplicação web com IA para ajudar grupos de amigos no Distrito Federal a decidirem **onde, quando e como sair** sem expor o orçamento individual de ninguém.

Desenvolvido no **Programa de Residência em IA** (Instituto Eldorado + Universidade de Brasília · Grupo 7 · Challenge 2 — *Qualidade de Vida*).

---

## Aplicação em Produção (Azure Container Apps)

- **App Web:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io
- **Documentação da API (Swagger):** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/docs
- **Status da API:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/status
- **Health Check:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health
- **Métricas (A/B e saúde):** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/metrics *(sem PII; expõe `janela_desde`, `persistencia`, `amostras_por_sli` e `slos_status` — com `ROLES_REPOSITORIO=supabase` + `DATABASE_URL` persiste no PostgreSQL entre cold starts/redeploys; detalhes e limites no [ADR 0021](docs/decisoes/0021-serving-producao-custo-e-build-vs-buy.md#5-garantias-e-limites-de-metrics-no-scale-to-zero-issue-193))*

---

## Como funciona

1. **Crie uma sala** e compartilhe o link ou código com o grupo (convidados entram sem precisar criar conta).
2. **Cada participante informa em segredo** seu teto de gasto, de onde sai, transporte, horários (por texto ou áudio) e o que prefere fazer.
3. **O sistema multiagente + RAG** cruza horários, filtra opções viáveis dentro do orçamento sigiloso (logística determinística, sem expor tetos individuais) e gera cartões de sugestão baseados em locais reais do DF.
4. **Votação rápida e pós-rolê** com desempate por justiça de deslocamento, resumo pronto para WhatsApp/agenda e avaliação da experiência.

---

## Arquitetura de Alto Nível

```mermaid
flowchart LR
    U["Web App (React 19 + Vite)"] --> API["API FastAPI (Python 3.12)"]
    API --> VOZ["Voz (Whisper via OpenRouter ZDR)"]
    API --> COFRE["Cofre Privado (RNF-02: tetos e dados isolados)"]
    COFRE --> GRAFO["Grafo Multiagente (LangGraph)"]

    subgraph GRAFO["Orquestração Multiagente"]
        direction TB
        P["Agente Pessoal (preferências)"] --> R["Pesquisa RAG Híbrido (léxico + vetorial)"]
        R --> L["Logística Determinística (orçamento e deslocamento)"]
        L --> J["Juiz de Comunicação (revisão de tom e privacidade)"]
    end

    GRAFO --> OR["OpenRouter (DeepSeek / GLM / Gemini Embeddings)"]
    API --> DB["Supabase (PostgreSQL + pgvector)"]
    GRAFO --> LF["Langfuse Cloud (traces, custos e métricas)"]
```

- **Privacidade por construção (RNF-02):** tetos individuais de gasto e dados pessoais ficam no cofre privado no servidor; nenhum prompt, resposta da API ou log expõe quanto cada participante pode gastar.
- **RAG híbrido com base curada do DF:** combina busca léxica + busca vetorial (embeddings Gemini) sobre 289 lugares curados 2FA do TikTok (`data/banco_aprovado_2fa.json` + embeddings de 3.072 dimensões conferidos) e 79 lugares oficiais do DF (GDF/SECEC/IBRAM) versionados e integrados à busca (`data/base_aberta/lugares_oficiais_df.json`) — 368 locais no total. **Nota:** uma coleta OSM com 719 lugares aprovados existiu na branch `feat/coleta-dados-abertos-df` (03/12) e foi removida na auditoria de 09–10/12; ela **não** é a base de runtime nem está versionada na `main`.
- **Resiliência e LLMOps:** fallback determinístico automático em caso de indisponibilidade de LLM, teste A/B determinístico por sala (`ADR 0020`), detecção automatizada de drift (`eval/checar_drift.py`) e pipeline de retreino RAG (`scripts/atualizar_e_validar_indice.py`).

---

## Stack Tecnológica

- **Front-end:** React 19, TypeScript, Vite (SPA servido pelo FastAPI em container único)
- **Back-end:** Python 3.12, FastAPI, Pydantic
- **IA & Dados:** LangGraph (sistema multiagente), RAG híbrido (busca léxica + vetorial), OpenRouter (`DeepSeek`, `GLM`, `Whisper` com ZDR e `Gemini Embeddings`), base curada de locais do DF
- **Persistência & Observabilidade:** Supabase (PostgreSQL + `pgvector`) e Langfuse Cloud
- **Infraestrutura & CI/CD:** Docker (multi-stage), GitHub Actions, GHCR e Azure Container Apps (IaC em [`infra/`](infra/README.md))

---

## Execução Local

### Pré-requisitos

- **Python 3.12+**
- **Node.js 20+** (para compilar o front-end; o `Dockerfile` utiliza Node 24)
- **Docker + Docker Compose** *(opcional, para subir a stack com PostgreSQL + `pgvector` local)*

### 1. Instalar dependências e compilar o front-end

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm ci
npm run build
cd ..
```

### 2. Configurar variáveis de ambiente

Copie [`.env.example`](.env.example) para `.env` e preencha as chaves conforme necessário:

```bash
cp .env.example .env
```

- Para rodar localmente **sem banco externo**, mantenha `ROLES_REPOSITORIO=memoria` (padrão).
- Para habilitar os agentes LLM, voz e observabilidade, configure `OPENROUTER_API_KEY` e `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`.
- Para persistência em nuvem, configure `ROLES_REPOSITORIO=supabase` com `DATABASE_URL` (e `SUPABASE_URL` / `SUPABASE_KEY`).

### 3. Subir a aplicação

```bash
ROLES_REPOSITORIO=memoria uvicorn src.main:app --reload --port 8000
```

Acesse em `http://localhost:8000` (Swagger em `http://localhost:8000/docs`).

### Via Docker Compose (App + PostgreSQL `pgvector`)

```bash
docker compose up --build
```

### Testes automatizados

```bash
ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false pytest -q tests
```

---

## Documentação do Projeto

- [GUIA_OFICIAL_PROJETO.md](GUIA_OFICIAL_PROJETO.md) — visão consolidada do produto, arquitetura e regras de negócio
- [STATUS.md](STATUS.md) — estado atual das entregas e histórico de evolução
- [AGENTS.md](AGENTS.md) — estrutura do repositório e convenções de engenharia
- [docs/decisoes/](docs/decisoes/) — registros de decisão arquitetural (ADRs)
- [infra/README.md](infra/README.md) — infraestrutura como código (IaC) no Azure Container Apps

---

## Deploy e Rollback (Azure Container Apps)

Cada merge na `main` dispara o workflow [`.github/workflows/deploy-azure.yaml`](.github/workflows/deploy-azure.yaml): executa a suíte `pytest` com o build do front-end Vite, publica a imagem imutável no GHCR (`ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha>`), atualiza o Container App `orquestrador-roles` via `AZURE_DEPLOY_WEBHOOK_URL` e valida `/health` e `/status`.

Para provisionamento via IaC, consulte [`infra/README.md`](infra/README.md). Para rollback de versão:

```bash
az containerapp update \
  -n orquestrador-roles \
  -g <AZURE_RESOURCE_GROUP> \
  --image ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha-anterior>
```
