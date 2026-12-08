# Infraestrutura como Código (Azure Container Apps)

Esta pasta versiona a especificação e o script reproduzível para recriar do zero o ambiente de produção do **Orquestrador de Rolês** no **Azure Container Apps**, sem nenhum segredo no repositório (ver [ADR 0021](../docs/decisoes/0021-serving-producao-custo-e-build-vs-buy.md)).

## Arquivos

| Arquivo | Função |
| :--- | :--- |
| `azure-containerapp.yaml` | Template declarativo de referência do Container App (imagem GHCR, porta `8000`, perfil ativo `1.0 vCPU / 2.0Gi`, regra `http-scaler` com `concurrentRequests: 10`, probes `/health`, env vars e `secretRef`). |
| `provisionar_azure.sh` | Script idempotente em Azure CLI (`az`) para criar/atualizar Resource Group (`rg-orquestrador-roles-prod`), Managed Environment (`env-orquestrador`), segredos, regra de escala HTTP e Container App. |

## Relação com o CI/CD

1. **Provisionamento inicial / alteração de recursos ou segredos:** executado via `infra/provisionar_azure.sh`. Para aplicar também as probes HTTP customizadas em `/health` via `az containerapp update --yaml`, preencha os placeholders da assinatura/RG/environment no `infra/azure-containerapp.yaml`, configure antes os segredos com `az containerapp secret set` e remova o bloco `secrets:` sem `value` (a API ARM exige `value` ou `keyVaultUrl` quando `secrets` é enviado no YAML).
2. **Deploy contínuo de código:** a cada push na `main`, [.github/workflows/deploy-azure.yaml](../.github/workflows/deploy-azure.yaml) roda a suíte completa de testes, compila o container multi-stage (`Dockerfile`: Node 24 Vite + Python 3.12 FastAPI), publica a imagem imutável no GHCR (`ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<git_sha>`) e aciona o webhook de nova revisão no Container App, validando `/health` e `/status` com o commit esperado.

## Variáveis e Segredos

- **Segredos obrigatórios** (injetados via `secretRef`, nunca commitados): `DATABASE_URL`, `OPENROUTER_API_KEY`.
- **Segredos recomendados em produção:** `SUPABASE_URL`, `SUPABASE_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`.
- **Variáveis não sensíveis:** alinhadas a [`.env.example`](../.env.example), incluindo `ENVIRONMENT=producao`, `ROLES_REPOSITORIO=supabase`, `ROLES_USAR_MULTIAGENTE=1`, `AUTH_SESSAO_DIAS=30`, rate limits e flags de experimento A/B (`EXPERIMENTO_ATIVO`, `EXPERIMENTO_PERCENTUAL_B`).

## Modos de Escala (Custo × Latência)

- **Piloto / Econômico (ativo em produção — `AZURE_CPU=1.0`, `AZURE_MEMORY=2.0Gi`, `AZURE_MIN_REPLICAS=0`, `AZURE_MAX_REPLICAS=1`, `AZURE_HTTP_CONCURRENCY=10`):** ativa *scale-to-zero* dentro do grant gratuito mensal do Azure Container Apps (US$ 0/mês em baixo volume, com *cold start* de ~3–6 s).
- **Produção sem *cold start* (`AZURE_CPU=0.5`, `AZURE_MEMORY=1.0Gi`, `AZURE_MIN_REPLICAS=1`, `AZURE_MAX_REPLICAS=3`):** mantém 1 réplica ativa 24×7 no perfil enxuto (~US$ 34/mês; com `1.0 vCPU / 2.0Gi` sempre ativo seria ~US$ 68–70/mês).

## Exemplo de execução

```bash
az login

export DATABASE_URL="postgresql://..."
export OPENROUTER_API_KEY="sk-or-..."
export SUPABASE_URL="https://seu-projeto.supabase.co"
export SUPABASE_KEY="..."
export LANGFUSE_PUBLIC_KEY="pk-lf-..."
export LANGFUSE_SECRET_KEY="sk-lf-..."

AZURE_MIN_REPLICAS=0 ./infra/provisionar_azure.sh
```
