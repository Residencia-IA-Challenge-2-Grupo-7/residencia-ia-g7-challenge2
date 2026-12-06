# Qual o Plano? — Orquestrador de Rolês

Aplicação web com IA para ajudar grupos de amigos no Distrito Federal a decidirem **onde, quando e como sair** sem expor o orçamento individual de ninguém.

Desenvolvido no **Programa de Residência em IA** (Instituto Eldorado + Universidade de Brasília · Grupo 7 · Challenge 2 — *Qualidade de Vida*).

---

## Aplicação em Produção (Azure)

- **App Web:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io
- **Documentação da API (Swagger):** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/docs
- **Status da API:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/status
- **Health Check:** https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health

---

## Como funciona

1. **Crie uma sala** e compartilhe o link ou código com o grupo (convidados não precisam criar conta).
2. **Cada participante informa em segredo** seu teto de gasto, de onde sai, transporte, horários (texto ou áudio) e o que prefere fazer.
3. **O sistema multiagente + RAG** cruza horários, filtra opções viáveis dentro do orçamento sigiloso (logística determinística, sem expor tetos) e gera cartões de sugestão com base em dados reais do DF.
4. **Votação rápida** com desempate por justiça de deslocamento e resumo pronto para o WhatsApp e agenda.

---

## Stack

- **Front-end:** React 19, TypeScript, Vite (SPA servido pelo FastAPI)
- **Back-end:** Python 3.12, FastAPI, Pydantic
- **IA & Dados:** LangGraph (sistema multiagente), RAG híbrido (busca léxica + vetorial), OpenRouter (DeepSeek / GLM / Whisper com ZDR / Gemini Embeddings), base curada de locais do DF
- **Persistência & Observabilidade:** Supabase (PostgreSQL + `pgvector`) e Langfuse Cloud
- **Infraestrutura:** Docker, GitHub Actions, GHCR e Azure Container Apps

---

## Execução Local

### Pré-requisitos
- Python 3.12+
- Node.js 20+ (para compilar o front-end)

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

Copie `.env.example` para `.env` e preencha as chaves desejadas (`OPENROUTER_API_KEY`, `LANGFUSE_*`, `DATABASE_URL`).  
Para testar localmente sem banco externo, use `ROLES_REPOSITORIO=memoria` (padrão).

### 3. Subir a aplicação

```bash
ROLES_REPOSITORIO=memoria uvicorn src.main:app --reload --port 8000
```

Acesse em `http://localhost:8000`.

### Via Docker Compose

```bash
docker compose up --build
```

### Testes automatizados

```bash
ROLES_REPOSITORIO=memoria OFFLINE=1 pytest -q tests
```

---

## Documentação do Projeto

- [GUIA_OFICIAL_PROJETO.md](GUIA_OFICIAL_PROJETO.md) — visão fechada do produto, arquitetura e regras
- [STATUS.md](STATUS.md) — estado atual do desenvolvimento
- [AGENTS.md](AGENTS.md) — estrutura do repositório e convenções de engenharia
- [docs/decisoes/](docs/decisoes/) — registros de decisão arquitetural (ADRs)

---

## Deploy e Rollback (Azure Container Apps)

Cada merge na `main` dispara o workflow [`.github/workflows/deploy-azure.yaml`](.github/workflows/deploy-azure.yaml): executa a suíte `pytest` com o build do front-end Vite, publica a imagem no GHCR (`ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha>`), atualiza o Container App `orquestrador-roles` via `AZURE_DEPLOY_WEBHOOK_URL` e valida `/health` e `/status`.

Para rollback de versão:

```bash
az containerapp update \
  -n orquestrador-roles \
  -g <AZURE_RESOURCE_GROUP> \
  --image ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<sha-anterior>
```
