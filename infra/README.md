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

Todas as credenciais são **obrigatórias** no provisionamento de produção (`provisionar_azure.sh` falha rápido se alguma faltar, em vez de subir um app pela metade ou manter um valor antigo esquecido) e são registradas como secrets do Container App, expostas às env vars somente via `secretref:<nome>` — nenhum valor é versionado, e reprovisar nunca volta a gravar texto puro ([Issue #209](https://github.com/Residencia-IA-Challenge-2-Grupo-7/residencia-ia-g7-challenge2/issues/209)):

| Env var | Secret no Container App | Classificação |
| :--- | :--- | :--- |
| `DATABASE_URL` | `database-url` | Sensível (credencial do banco) — já estava em `secretRef` |
| `OPENROUTER_API_KEY` | `openrouter-key` | Sensível (chave do provedor de LLM) |
| `SUPABASE_URL` | `supabase-url` | **Sensível por decisão da #209** (ver abaixo) |
| `SUPABASE_KEY` | `supabase-key` | Sensível (chave server-side do Supabase) |
| `LANGFUSE_PUBLIC_KEY` | `langfuse-public-key` | **Sensível por decisão da #209** (ver abaixo) |
| `LANGFUSE_SECRET_KEY` | `langfuse-secret-key` | Sensível (chave secreta do Langfuse) |

- **Classificação de `SUPABASE_URL` e `LANGFUSE_PUBLIC_KEY`:** a URL do projeto Supabase, sozinha, não é uma credencial equivalente à chave, e a `LANGFUSE_PUBLIC_KEY` tem "public" no nome — mas **neste app as duas só são usadas no servidor** (nunca vão ao navegador) e revelam, respectivamente, o ref do projeto e o identificador da conta de telemetria. Registrar as duas como secrets custa zero (já estão assim no `azure-containerapp.yaml` e no script) e mantém o critério simples e auditável: *nenhuma* credencial/identificador de conta em texto puro nas env vars do Container App. Se um dia alguma delas precisar ir ao front-end, ela deixa de ser segredo por definição e esta classificação deve ser revista.
- **Entrada dos valores:** sempre por variáveis de ambiente do operador local (exportadas a partir da fonte segura habitual — cofre/`.env` local/consoles dos provedores) ou, se um dia o provisionamento rodar em CI, por secrets do CI injetados como env vars mascaradas no passo. Nunca colar valor em comando versionado, issue, PR ou log; nunca rodar com `set -x`/`--debug` (ecoaria os valores). O workflow de deploy atual **não** recebe essas chaves nem reconcilia env/secrets: ele só troca a imagem via webhook, então a migração abaixo é um passo operacional único, não contínuo.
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

## Runbook — migração ao vivo para `secretRef` (Issue #209)

> **Estado em 11/12/2026: NÃO executado.** A IaC acima já provisiona tudo via `secretRef`, mas o estado vivo (`orquestrador-roles`, RG `rg-orquestrador-roles-prod`) tinha, na leitura somente-leitura da auditoria, apenas `DATABASE_URL` em `secretRef:database-url`; `OPENROUTER_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`, `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` estavam como `value` em texto puro. Os passos 2 e 4 abaixo são **mutações no Azure** e só devem rodar com permissão explícita da master. Os valores vêm das variáveis de ambiente locais do operador (passo 1) — nenhum comando abaixo imprime valor (`--output none` / consultas só de nomes).

**Passo 0 — leituras de conferência (seguras, não mutam nada).** **Não** redirecione o `az containerapp show` para arquivo: enquanto houver texto puro, esse arquivo contém as credenciais.

```bash
# Nomes + tipo (secretRef/value) de cada env — imprime só o tipo, nunca o valor:
az containerapp show -n orquestrador-roles -g rg-orquestrador-roles-prod -o json \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); env=d["properties"]["template"]["containers"][0]["env"]; [print(e["name"], "secretRef="+e["secretRef"] if e.get("secretRef") else "value") for e in env]; print("secrets:", [s["name"] for s in d["properties"]["configuration"].get("secrets", [])])'

# Revisão viva atual (anotar o nome: é o alvo do rollback). Cold start pode levar segundos para responder.
az containerapp revision list -n orquestrador-roles -g rg-orquestrador-roles-prod --all -o table
curl -fsS https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health
```

**Passo 1 — exportar os valores localmente (shell do operador, fora do git).** Da fonte segura habitual; conferir presença sem imprimir, ex.: `test -n "$OPENROUTER_API_KEY" || echo FALTA`. Se a única cópia vigente for o próprio template vivo, fazer a transferência programática na mesma sessão (ler em variável → `secret set` → limpar a variável), sem `echo`, sem arquivo e sem colar em terminal gravado — nunca copiar o valor impresso de um `show`.

```bash
export OPENROUTER_API_KEY=... SUPABASE_URL=... SUPABASE_KEY=...
export LANGFUSE_PUBLIC_KEY=... LANGFUSE_SECRET_KEY=...
```

**Passo 2 — criar os secrets (mutação; `database-url` já existe e não é tocado).** `secret set` faz upsert por nome e preserva os demais secrets (confirmar no passo 3). A revisão viva ainda referencia os valores antigos em texto puro, então nada muda para o app ainda:

```bash
az containerapp secret set -n orquestrador-roles -g rg-orquestrador-roles-prod --output none \
  --secrets "openrouter-key=${OPENROUTER_API_KEY}" \
            "supabase-url=${SUPABASE_URL}" \
            "supabase-key=${SUPABASE_KEY}" \
            "langfuse-public-key=${LANGFUSE_PUBLIC_KEY}" \
            "langfuse-secret-key=${LANGFUSE_SECRET_KEY}"
```

**Passo 3 — portão de conferência (leitura):** `az containerapp secret list -n orquestrador-roles -g rg-orquestrador-roles-prod -o tsv --query '[].name'` deve listar `database-url`, o secret de registry (`acrorquestradorroles…`) **e** os cinco novos. Se faltar algum pré-existente, parar aqui (nada de app foi trocado) e investigar antes do passo 4.

**Passo 4 — trocar as envs para `secretref:` numa única revisão nova (mutação):**

```bash
az containerapp update -n orquestrador-roles -g rg-orquestrador-roles-prod --output none \
  --set-env-vars "OPENROUTER_API_KEY=secretref:openrouter-key" \
                 "SUPABASE_URL=secretref:supabase-url" \
                 "SUPABASE_KEY=secretref:supabase-key" \
                 "LANGFUSE_PUBLIC_KEY=secretref:langfuse-public-key" \
                 "LANGFUSE_SECRET_KEY=secretref:langfuse-secret-key"
```

`--set-env-vars` faz upsert só nas envs nomeadas: imagem, demais envs, escala e ingress ficam como estão. A nova revisão só provisiona se os cinco secrets existirem (passo 2), por isso a ordem importa.

**Passo 5 — validação pós-troca (leituras; repetir o `curl` por ~1 min por causa do cold start):**

```bash
az containerapp revision list -n orquestrador-roles -g rg-orquestrador-roles-prod --all -o table   # nova revisão Provisioned/healthy
# Repetir o comando do Passo 0: as cinco envs devem aparecer como secretRef=... e nenhuma sensível como "value".
curl -fsS https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health   # supabase/langfuse "conectado", llm_openrouter "configurada"
curl -fsS https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/status    # online, mesma versão (imagem não muda)
# Geração real (1 chamada, sem PII; prova que o valor do secret openrouter-key funciona de ponta a ponta):
curl -fsS -X POST https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/api/comparativo/executar \
  -H 'Content-Type: application/json' \
  -d '{"pergunta": "O que fazer no fim de semana em Brasília?"}'
```

**Rollback (se o passo 5 falhar):** a revisão anterior é um snapshot imutável e continua existindo com as envs como estavam — copiar dela restaura o serviço **sem precisar digitar nenhum valor**:

```bash
az containerapp revision copy -n orquestrador-roles -g rg-orquestrador-roles-prod \
  --from-revision <NOME-DA-REVISAO-ANOTADO-NO-PASSO-0> --revision-suffix rollback-209
# Depois: repetir /health e /status do Passo 5.
```

Os cinco secrets criados podem ficar registrados durante a investigação (a revisão de rollback não os referencia); removê-los é um passo separado (`az containerapp secret remove`), não parte do rollback. Reverter as envs para texto puro digitando valores de novo no CLI é o último recurso — expõe os valores em histórico/processo e não deve ser o caminho normal.

**Resíduo conhecido (não prometer apagamento):** revisões antigas desativadas mantêm o snapshot com as envs em texto puro até o Container Apps limpá-las — o `az` não tem comando de excluir revisão, e o critério auditável da issue é o `az containerapp show` da revisão viva. Após a migração, o risco residual fica restrito a quem já tem leitura no recurso sobre revisões desativadas; a mitigação completa é a rotação das chaves (fora de escopo da #209; abrir issue própria se o grupo quiser) e/ou exclusão das revisões antigas pelo portal/API pela master. Ao terminar, limpar a sessão: `unset OPENROUTER_API_KEY SUPABASE_URL SUPABASE_KEY LANGFUSE_PUBLIC_KEY LANGFUSE_SECRET_KEY`.
