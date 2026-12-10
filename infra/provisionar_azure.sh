#!/usr/bin/env bash
# Provisionamento reproduzível do Azure Container App — Orquestrador de Rolês (Issue #158 / ADR 0021).
#
# Pré-requisitos:
#   - Azure CLI (`az`) autenticado (`az login`) com extensão `containerapp` instalada
#   - Variáveis sensíveis exportadas no ambiente local (nunca commitadas no git):
#       DATABASE_URL, OPENROUTER_API_KEY
#     Opcionais recomendadas:
#       SUPABASE_URL, SUPABASE_KEY, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY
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

# Monta lista de segredos e env vars sem imprimir valores no stdout
SECRETS=(
  "database-url=${DATABASE_URL}"
  "openrouter-api-key=${OPENROUTER_API_KEY}"
)
ENV_VARS=(
  "PORT=8000"
  "ENVIRONMENT=producao"
  "ROLES_REPOSITORIO=supabase"
  "ROLES_USAR_MULTIAGENTE=1"
  "AUTH_SESSAO_DIAS=30"
  "LANGFUSE_BASE_URL=${LANGFUSE_BASE_URL:-https://cloud.langfuse.com}"
  "LANGFUSE_TRACING_ENVIRONMENT=${LANGFUSE_TRACING_ENVIRONMENT:-producao}"
  "LANGFUSE_PROMPTS_ENABLED=${LANGFUSE_PROMPTS_ENABLED:-true}"
  "RATE_LIMIT_LOGIN_MAX=${RATE_LIMIT_LOGIN_MAX:-10}"
  "RATE_LIMIT_LOGIN_JANELA_S=${RATE_LIMIT_LOGIN_JANELA_S:-60}"
  "RATE_LIMIT_COMPARATIVO_MAX=${RATE_LIMIT_COMPARATIVO_MAX:-5}"
  "RATE_LIMIT_COMPARATIVO_JANELA_S=${RATE_LIMIT_COMPARATIVO_JANELA_S:-60}"
  "EXPERIMENTO_ATIVO=${EXPERIMENTO_ATIVO:-desligado}"
  "EXPERIMENTO_PERCENTUAL_B=${EXPERIMENTO_PERCENTUAL_B:-0}"
  "DATABASE_URL=secretref:database-url"
  "OPENROUTER_API_KEY=secretref:openrouter-api-key"
)

if [ -n "${SUPABASE_URL:-}" ]; then
  SECRETS+=("supabase-url=${SUPABASE_URL}")
  ENV_VARS+=("SUPABASE_URL=secretref:supabase-url")
fi
if [ -n "${SUPABASE_KEY:-}" ]; then
  SECRETS+=("supabase-key=${SUPABASE_KEY}")
  ENV_VARS+=("SUPABASE_KEY=secretref:supabase-key")
fi
if [ -n "${LANGFUSE_PUBLIC_KEY:-}" ]; then
  SECRETS+=("langfuse-public-key=${LANGFUSE_PUBLIC_KEY}")
  ENV_VARS+=("LANGFUSE_PUBLIC_KEY=secretref:langfuse-public-key")
fi
if [ -n "${LANGFUSE_SECRET_KEY:-}" ]; then
  SECRETS+=("langfuse-secret-key=${LANGFUSE_SECRET_KEY}")
  ENV_VARS+=("LANGFUSE_SECRET_KEY=secretref:langfuse-secret-key")
fi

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
