#!/usr/bin/env bash
# Provisionamento reproduzível do Azure Container App — Orquestrador de Rolês (Issue #158 / ADR 0021).
#
# Pré-requisitos:
#   - Azure CLI (`az`) autenticado (`az login`) com extensão `containerapp` instalada
#   - Variáveis sensíveis exportadas no ambiente local (nunca commitadas no git;
#     nunca imprimir com echo/`set -x`, que vazaria os valores para log/histórico):
#       obrigatórias em produção: DATABASE_URL, OPENROUTER_API_KEY, SUPABASE_URL,
#       SUPABASE_KEY, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY
#     Todas são registradas como secrets do Container App e expostas às env vars
#     apenas via `secretref:<nome>` (Issue #209) — reutilizar este script nunca
#     volta a gravar credencial em texto puro. SUPABASE_URL e LANGFUSE_PUBLIC_KEY
#     são tratadas como sensíveis neste app server-side (ver infra/README.md).
#
# Uso:
#   AZURE_RESOURCE_GROUP=rg-orquestrador-roles-prod \
#   AZURE_LOCATION=northcentralus \
#   AZURE_CONTAINERAPP_ENV=env-orquestrador \
#   AZURE_CONTAINERAPP_NAME=orquestrador-roles \
#   ./infra/provisionar_azure.sh
#
# Nota: probes HTTP customizadas em `/health` não são expostas como flags diretas
# em `az containerapp create/update`; para aplicá-las, utilize `infra/azure-containerapp.yaml`
# com `az containerapp update --yaml` após configurar os segredos via este script.
# Ver runbook de alinhamento IaC × vivo (#224) em `infra/README.md` — não executado
# automaticamente por este script.
#
# Região (#224): `AZURE_LOCATION` (default `northcentralus`) vale para o Managed
# Environment e o Container App. A região do Resource Group é metadado de agrupamento
# e não precisa coincidir: o RG vivo `rg-orquestrador-roles-prod` está em `eastus2`
# (divergência aceita e documentada no ADR 0021); `az group create` sobre RG existente
# não o realoca. Greenfield: usar a mesma região no RG e no environment.
#
# Imagem (#224): o default `:latest` abaixo é só para bootstrap/manual. Em produção o
# deploy contínuo (`.github/workflows/deploy-azure.yaml`) pina a revisão pela tag com o
# SHA completo do commit (`:<git_sha>`, publicada também como `:latest` no GHCR, mas a
# revisão do ACA usa a tag SHA). Ao reprovisionar produção, passe explicitamente
# `AZURE_IMAGE=ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:<GIT_SHA>`
# com o SHA da revisão viva antes de rodar este script.

set -euo pipefail

RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-orquestrador-roles-prod}"
LOCATION="${AZURE_LOCATION:-northcentralus}"
ENV_NAME="${AZURE_CONTAINERAPP_ENV:-env-orquestrador}"
APP_NAME="${AZURE_CONTAINERAPP_NAME:-orquestrador-roles}"
IMAGE="${AZURE_IMAGE:-ghcr.io/residencia-ia-challenge-2-grupo-7/residencia-ia-g7-challenge2:latest}"
CPU="${AZURE_CPU:-1.0}"
MEMORY="${AZURE_MEMORY:-2.0Gi}"
MIN_REPLICAS="${AZURE_MIN_REPLICAS:-0}"
MAX_REPLICAS="${AZURE_MAX_REPLICAS:-1}"
HTTP_CONCURRENCY="${AZURE_HTTP_CONCURRENCY:-10}"

exigir_var() {
  local nome="$1"
  if [ -z "${!nome:-}" ]; then
    echo "Erro: defina a variável de ambiente obrigatória $nome antes de executar." >&2
    exit 1
  fi
}

command -v az >/dev/null 2>&1 || {
  echo "Erro: Azure CLI (az) não encontrado no PATH." >&2
  exit 1
}

exigir_var "DATABASE_URL"
exigir_var "OPENROUTER_API_KEY"
exigir_var "SUPABASE_URL"
exigir_var "SUPABASE_KEY"
exigir_var "LANGFUSE_PUBLIC_KEY"
exigir_var "LANGFUSE_SECRET_KEY"

echo "[1/5] Garantindo extensão containerapp na Azure CLI..."
az extension add --name containerapp --upgrade --only-show-errors >/dev/null

echo "[2/5] Garantindo Resource Group ($RESOURCE_GROUP em $LOCATION)..."
az group create \
  --name "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

echo "[3/5] Garantindo Container Apps Environment ($ENV_NAME)..."
if ! az containerapp env show --name "$ENV_NAME" --resource-group "$RESOURCE_GROUP" >/dev/null 2>&1; then
  az containerapp env create \
    --name "$ENV_NAME" \
    --resource-group "$RESOURCE_GROUP" \
    --location "$LOCATION" \
    --output none
fi

# Monta lista de segredos e env vars sem imprimir valores no stdout.
# Os comandos `secret set`/`create`/`update` abaixo usam `--output none`
# justamente para não ecoar nenhum valor de volta ao terminal/log.
# Nomes de secret alinhados à Issue #209 e a infra/azure-containerapp.yaml.
SECRETS=(
  "database-url=${DATABASE_URL}"
  "openrouter-key=${OPENROUTER_API_KEY}"
  "supabase-url=${SUPABASE_URL}"
  "supabase-key=${SUPABASE_KEY}"
  "langfuse-public-key=${LANGFUSE_PUBLIC_KEY}"
  "langfuse-secret-key=${LANGFUSE_SECRET_KEY}"
)
ENV_VARS=(
  "PORT=8000"
  "ENVIRONMENT=producao"
  "ROLES_REPOSITORIO=supabase"
  "ROLES_USAR_MULTIAGENTE=1"
  # Juiz independente (#191/#224): sem isto o script divergia do YAML e do app vivo
  # (qwen/qwen3-32b, ZDR+fp8); o default de código é z-ai/glm-5.3-flash (ADR 0014).
  "JUIZ_LLM_MODELO=${JUIZ_LLM_MODELO:-qwen/qwen3-32b}"
  "AUTH_SESSAO_DIAS=7"
  "LANGFUSE_BASE_URL=${LANGFUSE_BASE_URL:-https://cloud.langfuse.com}"
  "LANGFUSE_TRACING_ENVIRONMENT=${LANGFUSE_TRACING_ENVIRONMENT:-producao}"
  "LANGFUSE_PROMPTS_ENABLED=${LANGFUSE_PROMPTS_ENABLED:-true}"
  "RATE_LIMIT_LOGIN_MAX=${RATE_LIMIT_LOGIN_MAX:-10}"
  "RATE_LIMIT_LOGIN_JANELA_S=${RATE_LIMIT_LOGIN_JANELA_S:-60}"
  "RATE_LIMIT_CADASTRO_MAX=${RATE_LIMIT_CADASTRO_MAX:-10}"
  "RATE_LIMIT_CADASTRO_JANELA_S=${RATE_LIMIT_CADASTRO_JANELA_S:-60}"
  "RATE_LIMIT_COMPARATIVO_MAX=${RATE_LIMIT_COMPARATIVO_MAX:-5}"
  "RATE_LIMIT_COMPARATIVO_JANELA_S=${RATE_LIMIT_COMPARATIVO_JANELA_S:-60}"
  "EXPERIMENTO_ATIVO=${EXPERIMENTO_ATIVO:-desligado}"
  "EXPERIMENTO_PERCENTUAL_B=${EXPERIMENTO_PERCENTUAL_B:-0}"
  "DATABASE_URL=secretref:database-url"
  "OPENROUTER_API_KEY=secretref:openrouter-key"
  "SUPABASE_URL=secretref:supabase-url"
  "SUPABASE_KEY=secretref:supabase-key"
  "LANGFUSE_PUBLIC_KEY=secretref:langfuse-public-key"
  "LANGFUSE_SECRET_KEY=secretref:langfuse-secret-key"
)

echo "[4/5] Criando ou atualizando Container App ($APP_NAME)..."
if az containerapp show --name "$APP_NAME" --resource-group "$RESOURCE_GROUP" >/dev/null 2>&1; then
  az containerapp secret set \
    --name "$APP_NAME" \
    --resource-group "$RESOURCE_GROUP" \
    --secrets "${SECRETS[@]}" \
    --output none

  az containerapp update \
    --name "$APP_NAME" \
    --resource-group "$RESOURCE_GROUP" \
    --image "$IMAGE" \
    --cpu "$CPU" \
    --memory "$MEMORY" \
    --min-replicas "$MIN_REPLICAS" \
    --max-replicas "$MAX_REPLICAS" \
    --scale-rule-name http-scaler \
    --scale-rule-type http \
    --scale-rule-http-concurrency "$HTTP_CONCURRENCY" \
    --set-env-vars "${ENV_VARS[@]}" \
    --output none
else
  az containerapp create \
    --name "$APP_NAME" \
    --resource-group "$RESOURCE_GROUP" \
    --environment "$ENV_NAME" \
    --image "$IMAGE" \
    --ingress external \
    --target-port 8000 \
    --cpu "$CPU" \
    --memory "$MEMORY" \
    --min-replicas "$MIN_REPLICAS" \
    --max-replicas "$MAX_REPLICAS" \
    --scale-rule-name http-scaler \
    --scale-rule-type http \
    --scale-rule-http-concurrency "$HTTP_CONCURRENCY" \
    --secrets "${SECRETS[@]}" \
    --env-vars "${ENV_VARS[@]}" \
    --output none
fi

FQDN="$(az containerapp show \
  --name "$APP_NAME" \
  --resource-group "$RESOURCE_GROUP" \
  --query 'properties.configuration.ingress.fqdn' \
  --output tsv)"

echo "[5/5] Provisionamento concluído!"
echo "URL pública: https://${FQDN}"
echo "Validação rápida:"
echo "  curl -fsS https://${FQDN}/health"
echo "  curl -fsS https://${FQDN}/status"
echo "  # Geração real (1 chamada; exerce OpenRouter/LLM via secretRef):"
echo "  curl -fsS -X POST https://${FQDN}/api/comparativo/executar \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d '{\"pergunta\": \"O que fazer no fim de semana em Brasília?\"}'"
