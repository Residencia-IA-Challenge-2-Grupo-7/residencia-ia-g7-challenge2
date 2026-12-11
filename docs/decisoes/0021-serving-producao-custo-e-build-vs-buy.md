# 0021 — Serving em produção (batch × online), análise de custo (TCO) e construir × comprar

- **Status:** aceita (alinhada ao deploy ativo em produção no Azure Container Apps e IaC versionado em `infra/`)
- **Data:** 2026-12-08
- **Semana do roadmap:** 7 — Fechamento, operação em produção e defesa técnica (Issue #158)
- **Requisitos:** RNF-01, RNF-02, RNF-03, RNF-04, RNF-10, RNF-12, RNF-14, RNF-15

## Contexto

O *Orquestrador de Rolês* já opera em container único multi-stage (`Dockerfile` servindo SPA React/Vite + API FastAPI na porta `8000`), com CI/CD no GitHub Actions (`pipeline.yaml`, `deploy-azure.yaml`, `sync-supabase.yaml`) e deploy contínuo no **Azure Container Apps** (`northcentralus`) conectado ao **Supabase PostgreSQL**, **OpenRouter** (ZDR) e **Langfuse Cloud**.

Faltava consolidar em uma única decisão técnica três análises exigidas para operação madura em produção:
1. **Separação explícita entre processamento batch (offline/agendado) e online (síncrono na requisição)**;
2. **Projeção de custo total de propriedade (TCO / Unit Economics)** somando inferência, hospedagem, banco e observabilidade em três faixas de escala (100, 1.000 e 10.000 rolês/mês);
3. **Matriz consolidada de Construir × Comprar (Build vs. Buy)** para cada componente da arquitetura.

> Nota de numeração: este ADR recebeu o número `0021` (em vez do `0020` citado originalmente na Issue #158) porque o número `0020` foi reservado para o ADR do teste A/B determinístico por sala (Issue #161).

---

## Opções consideradas (arquitetura de serving)

1. **100% Online sob demanda (sem pipelines batch):** buscar lugares ao vivo em redes sociais/APIs externas e gerar embeddings a cada sala criada.
   - *Prós:* frescor imediato sem pipelines agendados.
   - *Contras:* estoura o RNF-14 (latência > 60 s), multiplica custo de APIs externas (Google Places/Distance Matrix/scraping), introduz alta taxa de falha e impede auditoria factual 2FA antes da recomendação (RNF-03).
2. **100% Batch (pré-computação de planos):** gerar sugestões offline por região/faixa de preço e entregar listas pré-montadas.
   - *Prós:* latência próxima de zero e custo fixo previsível.
   - *Contras:* inviável para o problema central do produto — cada sala combina 2 a 20 participantes com janelas de horários, origens (35 RAs), tetos sigilosos e restrições combinatórias únicas.
3. **Arquitetura Híbrida (Batch para conhecimento, qualidade e governança × Online para orquestração de salas):** pré-processar catálogo, validação 2FA, embeddings, gates de qualidade e detecção de drift em batch/CI; servir salas, busca vetorial em memória, regras determinísticas e grafo multiagente online.
   - *Prós:* combina resposta dentro do RNF-14, custo unitário mínimo (~US$ 0,0015–0,0035 por rolê), auditoria factual prévia (RNF-03) e isolamento de falhas externas (RNF-15).
   - *Contras:* exige rotina periódica de saneamento/reindexação para conter *knowledge drift* (endereçada pelas Issues #160 e #162).

---

## Decisão

Adotamos a **arquitetura híbrida de serving (Batch + Online)** sobre container único **FastAPI + SPA React** no **Azure Container Apps**, consumindo modelos via **OpenRouter (ZDR)** e serviços gerenciados (**Supabase** + **Langfuse Cloud**), enquanto **construímos internamente** os motores críticos de domínio, cálculo determinístico e privacidade (4 campos, logística das 35 RAs, Menor Miséria, finanças/Pix e `Cofre` RNF-02).

---

## 1. Separação Batch × Online por componente

| Componente / Etapa | Modo | Gatilho / Frequência | Justificativa (Latência, Custo, Frescor e LGPD) |
| :--- | :--- | :--- | :--- |
| **Coleta TikTok 2FA + extração LLM + geocodificação** (`src/rag/coletor_tiktok_2fa.py`) | **Batch** | Sob demanda / semanal (Issue #162) | Demorado (vídeo + áudio Whisper + LLM + geocodificação); precisa passar por quarentena 2FA antes de virar fonte (RNF-03). |
| **Coleta base aberta oficial DF + gate amostral** (`src/rag/coletor_dados_abertos.py`, `eval/gate_base_oficial.py`) | **Batch** | Push na `main` / semanal (`sync-supabase.yaml`) | Equipamentos públicos (GDF/IBRAM/SECEC/SETUR/OSM) mudam lentamente; o gate determinístico bloqueia dados ruins antes do Postgres. |
| **Geração do índice de embeddings** (`data/banco_vetorial_embeddings.json`, 289 × 3.072 dims) | **Batch** | Após alteração do catálogo 2FA | Gera os vetores uma única vez com `gemini-embedding-001`; no runtime o container carrega a matriz (~3,5 MB em float32) em RAM. |
| **Benchmark Golden Dataset & Detector de Drift** (`eval/revalidar_base_expandida.py`, `eval/checar_drift.py` — Issue #160) | **Batch** | Semanal (`checar-drift.yaml`, Issue #160) + PRs críticos | Evita custo e latência no caminho do usuário; detecta eventos vencidos, queda de Recall@3 e drift de provedor antes de degradar produção. |
| **Expurgo LGPD de salas e sessões vencidas** (salas: 30 dias da criação; sessões: 7 dias do login, [ADR 0029](0029-ambiente-e-credenciais-de-conta.md)) | **Batch / Background** | Background em `criar_sala` (1×/h) + limpeza no login | Cumpre RNF-01/ADR 0008 sem bloquear o usuário; evolução recomendada para `pg_cron` no Supabase para independência de tráfego. |
| **Telas SPA, autenticação, criação de sala e votação** (`src/main.py`, `src/auth/`, `src/salas/`) | **Online (síncrono)** | Requisição HTTP | Interação direta do grupo; leitura/escrita transacional no Supabase com latência típica < 200 ms. |
| **Interpretação dos 4 campos da Tela 2** (`src/interpretador/campos.py`) | **Online (regras + fallback LLM)** | Envio do formulário | Regras determinísticas respondem em < 5 ms (custo zero); LLM entra só como fallback de horários livres (p90 ≤ 2,1 s, RNF-14). |
| **Transcrição de voz no campo de horários** (`src/voz/`, ADR 0017) | **Online (em memória, ZDR)** | Clique no microfone | Áudio descartado imediatamente após transcrição (sem retenção em disco); ~1 s via OpenRouter. |
| **Busca RAG vetorial (produto matricial NumPy) + guardrails** (`src/rag/busca_vetorial.py`) | **Online** | Geração de sugestões / comparativo | Apenas 1 chamada de embedding para a consulta (com cache em memória de 512 entradas) + produto matricial local < 1 ms; fallback léxico automático em falha. |
| **Grafo Multiagente LangGraph** (`src/agentes/grafo.py`) | **Online (orquestração síncrona com fallback)** | `POST /api/salas/{codigo}/gerar-sugestoes` | Combinação única por sala (horários × RAs × tetos sigilosos); executa em ~25–45 s (meta RNF-14 ≤ 60 s) com fallback automático para `motor.gerar` em timeout/erro. |
| **Pós-rolê: divisão de conta + Pix BR Code** (`src/financas/`) | **Online (determinístico)** | Requisição HTTP | Cálculo exato com `Decimal`/`Fraction` e CRC16 sem LLM (RNF-04); resposta em < 10 ms e custo zero. |

---

## 2. Análise de Custo Total (TCO / Unit Economics)

### Premissas e dados medidos no repositório
- **Câmbio de referência:** `US$ 1,00 = R$ 5,80` (mesma referência dos benchmarks da Semana 3 e da revalidação #163).
- **Inferência por rolê (grafo multiagente completo):** medido em `US$ 0,0026–0,0045` na Semana 4 (93 locais) e `US$ 0,0011–0,0015` na revalidação #163 (289 locais, DeepSeek V4.1 Flash + GLM 5.3 Flash + `gemini-embedding-001` pela OpenRouter). Para projeção conservadora de TCO, adota-se **`US$ 0,0030` por rolê** (incluindo margem para 2 voltas de pesquisa, fallback pontual de LLM na Tela 2 e embeddings sem cache hit).
- **Observabilidade (Langfuse Cloud):** graças aos spans explícitos do ADR 0015 (**15 observações e ~12 mil caracteres por sala**, redução de 65% em spans e 98% em volume frente às 43 observações / 634 mil caracteres do rastreio automático), o plano gratuito cobre **50.000 observações/mês** (~3.333 rolês/mês). Acima disso, plano Core (`US$ 29/mês` com 100k observações + `US$ 8` por 100k extras).
- **Compute (Azure Container Apps — plano Consumption, `northcentralus`, RG `rg-orquestrador-roles-prod` / `env-orquestrador`):**
  - Grant gratuito mensal da Microsoft Azure: **180.000 vCPU-s**, **360.000 GiB-s** e **2 milhões de requisições**.
  - **Perfil ativo em produção no piloto (`1,0 vCPU / 2,0 GiB RAM`, `minReplicas: 0`, `maxReplicas: 1`, `http-scaler: 10`):** custo **US$ 0/mês** em baixo volume (até ~1.000 rolês/mês com *scale-to-zero*), com *cold start* de ~3–6 s na primeira requisição após ociosidade.
  - **Modo sempre ativo (`minReplicas: 1`, sem *cold start*, 730 h/mês):** recomenda-se reduzir para o perfil enxuto **`0,5 vCPU / 1,0 GiB`** (~1.314.000 vCPU-s e ~2.628.000 GiB-s → descontado o grant gratuito, **~US$ 34/mês**, ou ~US$ 18/mês com `0,25 vCPU / 0,5 GiB`). Mantendo o perfil atual de `1,0 vCPU / 2,0 GiB` em `minReplicas: 1`, o custo *always-on* sobe para **~US$ 68–70/mês**.
- **Banco de Dados (Supabase PostgreSQL + `pgvector`, `sa-east-1`):**
  - **Free tier (`US$ 0/mês`):** 500 MB de armazenamento e 5 GB de egress (adequado ao piloto e até ~1.000 rolês/mês com expurgo LGPD de 30 dias, desde que mantido ativo pelo ping periódico de monitoramento).
  - **Pro tier (`US$ 25/mês`):** 8 GB de disco, sem pausa automática por inatividade e backups diários (recomendado para produção contínua e 10.000 rolês/mês).

### Projeção mensal de TCO em 3 faixas de uso

| Componente de Custo | 100 rolês/mês *(Piloto / Acadêmico)* | 1.000 rolês/mês *(Tração Inicial)* | 10.000 rolês/mês *(Escala DF)* |
| :--- | ---: | ---: | ---: |
| **LLM + Embeddings (OpenRouter ZDR)** (`US$ 0,0030`/rolê) | US$ 0,30 | US$ 3,00 | US$ 30,00 |
| **Azure Container Apps** *(piloto: `1,0 vCPU / 2,0 GiB` em scale-to-zero; always-on: `0,5 vCPU / 1,0 GiB`)* | US$ 0,00 *(scale-to-zero)* | US$ 0,00 *(scale-to-zero)* / US$ 34,00 *(always-on)* | US$ 38,00 *(min 1, auto-scale até 4)* |
| **Supabase PostgreSQL + `pgvector`** | US$ 0,00 *(Free)* | US$ 0,00 *(Free)* / US$ 25,00 *(Pro)* | US$ 25,00 *(Pro)* |
| **Langfuse Cloud** *(15 spans/rolê — ADR 0015)* | US$ 0,00 *(1,5k obs)* | US$ 0,00 *(15k obs)* | US$ 33,00 *(150k obs — Core + excedente)* |
| **GitHub Actions + GHCR** *(CI/CD, sync, drift)* | US$ 0,00 *(plano padrão)* | US$ 0,00 | US$ 0,00–10,00 |
| **Total mensal estimado (USD)** | **US$ 0,30** | **US$ 3,00** *(econômico)* / **US$ 62,00** *(always-on + Pro)* | **US$ 126,00** |
| **Total mensal estimado (BRL, R$ 5,80)** | **R$ 1,74** | **R$ 17,40** *(econômico)* / **R$ 359,60** *(always-on + Pro)* | **R$ 730,80** |
| **Custo unitário efetivo por rolê** | **US$ 0,0030 (R$ 0,02)** | **US$ 0,0030–0,0620 (R$ 0,02–0,36)** | **US$ 0,0126 (R$ 0,07)** |

### Custos evitados por decisões de arquitetura
1. **Google Maps Distance Matrix / Places API (`US$ 0/mês`):** em 10.000 rolês/mês (média de 4 pessoas × 20 lugares candidatos = 800.000 pares origem-destino), o uso de Distance Matrix custaria **> US$ 3.000/mês**. O motor próprio Haversine calibrado por 35 RAs (ADR 0013) reduz esse item a zero.
2. **Vector DB dedicado gerenciado (`US$ 0/mês`):** Pinecone/Qdrant Cloud custariam `US$ 50–70/mês` fixos; a matriz NumPy em memória (~3,5 MB para 289 locais; ~12 MB mesmo com 1.000 locais) executa em < 1 ms dentro do container já pago.
3. **GPU dedicada para LLM self-hosted (`US$ 0/mês`):** uma VM com GPU (L4/A10G) para rodar modelos abertos 24×7 custaria `US$ 500–900/mês`, contra `US$ 30/mês` na OpenRouter mesmo em 10.000 rolês/mês (ponto de equilíbrio só ocorre acima de ~150.000 rolês/mês).
4. **WhatsApp Business API (`US$ 0/mês`):** o modelo PWA + exportação nativa pelo celular (ADR 0003) elimina cobrança por conversa e processo de aprovação comercial da Meta.

---

## 3. Matriz Construir × Comprar (Build vs. Buy)

| Componente | Decisão | Alternativas Avaliadas | Justificativa (Custo, LGPD, Latência e Prazo de 7 Semanas) | Gatilho de Revisão |
| :--- | :--- | :--- | :--- | :--- |
| **Inferência LLM e Juiz** (DeepSeek V4.1 Flash + GLM 5.3 Flash) | **Comprar (API via OpenRouter ZDR)** | Self-host vLLM/Ollama em GPU própria; API direta única | Custo variável ínfimo (~US$ 0,003/rolê), troca de modelo por config (RNF-12), roteamento ZDR (`data_collection: deny`) e zero operação de GPU. | Volume > 150k rolês/mês ou exigência contratual de inferência 100% *on-premise*. |
| **Embeddings** (`gemini-embedding-001`) | **Comprar (API via OpenRouter ZDR)** | BGE/E5 local em CPU no container; OpenAI Embeddings | Evita inflar imagem Docker (> 2 GB com PyTorch) e lentidão em CPU; mesmo espaço vetorial validado com `Recall@3 = 88,9%` na base de 289 locais. | Catálogo > 50k locais ou necessidade de operação 100% offline. |
| **Índice Vetorial em Runtime** (NumPy em memória) | **Construir (simples)** | Pinecone, Qdrant Cloud, Weaviate, `pgvector` online | Para centenas a poucos milhares de locais, produto matricial em RAM leva < 1 ms, custa US$ 0 e elimina um hop de rede; schema já prevê `pgvector` no Supabase para escala. | Catálogo > 10.000 locais ou atualização concorrente em tempo real. |
| **Banco Relacional** (Supabase PostgreSQL) | **Comprar (gerenciado)** | Postgres self-hosted em VM; DynamoDB/Firebase | Managed Postgres na região São Paulo (`sa-east-1`), pooler 6543, RLS, `pgvector` pronto e Free/Pro baratos; economiza semanas de administração de banco. | Requisitos de VPC privada dedicada ou volume > 100 GB. |
| **Hospedagem / Runtime** (Azure Container Apps) | **Comprar (PaaS serverless)** | AKS (Kubernetes), VM EC2/Azure, Render | Scale-to-zero, HTTPS/TLS automático, revisões imutáveis via GHCR e deploy via GitHub Actions sem sobrecarga operacional de cluster Kubernetes. | Necessidade de multi-região ativa ou workloads com GPU no mesmo cluster. |
| **Observabilidade LLM** (Langfuse Cloud v5) | **Comprar (SaaS)** | Langfuse self-hosted (ClickHouse + Redis + Postgres); logs puros | Free tier até 50k spans/mês (suficiente para ~3.300 rolês/mês com ADR 0015), UI pronta de traces/custos/evals sem manter 3 bancos extras. | Exigência estrita de residência de dados de telemetria no Brasil (migrar para Langfuse self-hosted). |
| **Orquestração Multiagente** (LangGraph + `Cofre` próprio) | **Híbrido (Framework OSS + `Cofre` construído)** | CrewAI, AutoGen, código procedural puro | LangGraph dá grafo tipado com ciclos explícitos (`Send` paralelo + convergência); o `Cofre` construído isola 100% os 4 campos secretos fora do estado do grafo (RNF-02). | Troca de padrão de orquestração se o fluxo deixar de ter ciclos. |
| **Parser dos 4 campos, Logística 35 RAs, Menor Miséria e Finanças/Pix** | **Construir (código determinístico puro)** | Delegar ao LLM; Google Distance Matrix; gateways pagos | Requisito explícito de determinismo e privacidade (RNF-02, RNF-04): zero alucinação matemática, latência < 10 ms, custo zero e 100% auditável por testes unitários. | Adicionar GTFS real da SEMOB-DF como camada complementar quando validado. |
| **Canal / Frontend** (SPA React + Vite servida pelo FastAPI) | **Construir (PWA próprio)** | Bot WhatsApp Business; app nativo iOS/Android | Comparação lado a lado de cartões, votação interativa e formulários privados sem taxa da Meta nem loja de aplicativos; container único simplifica CORS e deploy. | Demanda futura de notificações *push* nativas ou integração oficial WhatsApp. |

---

## 4. Provisionamento reproduzível em nuvem (`infra/`)

Para garantir reprodutibilidade ponta a ponta sem dependência de cliques manuais no Portal do Azure, a definição do Azure Container App passa a ficar versionada em [`infra/`](../../infra/README.md):
- `infra/azure-containerapp.yaml`: template declarativo de referência do Container App (imagem GHCR, porta `8000`, perfil ativo `1,0 vCPU / 2,0 GiB`, regra `http-scaler` com `concurrentRequests: 10`, probes HTTP `Startup`/`Readiness`/`Liveness` em `/health`, variáveis de ambiente não sensíveis e mapeamento de `secretRef` sem nenhum valor em texto claro);
- `infra/provisionar_azure.sh`: script idempotente usando Azure CLI (`az containerapp env create` + `az containerapp create/update` com regra de escala HTTP) para recriar do zero o ambiente (`rg-orquestrador-roles-prod` / `env-orquestrador`) e o aplicativo em qualquer assinatura Azure.

### Adendo 11/12/2026 — Alinhamento IaC × vivo (Issue #224)

Auditoria somente-leitura (`az containerapp show` em `orquestrador-roles`/`rg-orquestrador-roles-prod`) encontrou a IaC versionada divergente do estado vivo em quatro pontos, aqui decididos (aplicação ao vivo pendente de permissão expressa + migração de segredos da Issue #209; runbook em [`infra/README.md`](../../infra/README.md)):

1. **11 envs declaradas na IaC ausentes no app vivo** (`PORT`, `ROLES_USAR_MULTIAGENTE`, `AUTH_SESSAO_DIAS`, `LANGFUSE_TRACING_ENVIRONMENT`, `LANGFUSE_PROMPTS_ENABLED`, `RATE_LIMIT_LOGIN_MAX`, `RATE_LIMIT_LOGIN_JANELA_S`, `RATE_LIMIT_COMPARATIVO_MAX`, `RATE_LIMIT_COMPARATIVO_JANELA_S`, `EXPERIMENTO_ATIVO`, `EXPERIMENTO_PERCENTUAL_B`): **declarar explicitamente** — cada valor IaC coincide com o default atual do código (tabela em `infra/README.md` com referência arquivo a arquivo), logo declarar não muda comportamento, só torna o estado auditável/reproduzível.
2. **`JUIZ_LLM_MODELO=qwen/qwen3-32b` no script:** estava no YAML e no app vivo, mas não no `provisionar_azure.sh`; sem declará-lo, reprovisionar voltaria o juiz ao default de código `z-ai/glm-5.3-flash` (ADR 0014). Script passa a declará-lo com esse default (sobrescrevível).
3. **Probes `/health`:** mantidos os limiares do YAML — Startup tolera ~70 s (`initialDelay 10 s + 12 × 5 s`), margem ~8× sobre o cold start medido de ~8,5 s em 11/12/2026 (revê a estimativa de 3–6 s do §2/risco 1); Readiness ~45 s e Liveness ~90 s só após o Startup. Ressalva aceita: `/health` retorna 503 com base/Supabase degradados, acoplando a vida do container a essas dependências — transitórias curtas não derrubam a revisão com esses limiares. Aplicação na revisão viva (`probes: null` hoje) via runbook, após a #209.
4. **Região — divergência aceita:** RG `rg-orquestrador-roles-prod` em `eastus2` × app/environment em North Central US. A região do RG é metadado de agrupamento (não move recursos; `az group create` não realoca RG existente); `northcentralus` na IaC vale para environment/app. Mover exigiria recriar recursos — fora de escopo.
5. **Imagem pinada por SHA:** o vivo usa a tag com o SHA completo do commit (pin do `deploy-azure.yaml` via webhook); `:latest` no YAML/script é só bootstrap. Documentado nos três arquivos de `infra/` para nenhum alinhamento rebaixar a revisão a um `:latest` não rastreável.

---

## 5. Garantias e limites de `/metrics` no scale-to-zero (Issue #193)

Como o Azure Container Apps opera com `minReplicas: 0, maxReplicas: 1`, contadores estritamente em memória zeram a cada *cold start* ou redeploy. Para evitar perda silenciosa de alertas e leituras enganosas de `custo_diario_usd`:

- **O que `/metrics` garante:**
  - **Persistência entre reinícios e redeploys (produção):** com `ROLES_REPOSITORIO=supabase` e `DATABASE_URL` configurada (ou `METRICAS_PERSISTIR=1`), o coletor `src/telemetria/metricas_operacionais.py` hidrata e salva o estado agregado sem PII na tabela `metricas_operacionais_estado` (com RLS ativo no Supabase/PostgreSQL e suporte a SQLite local), preservando contadores, amostras limitadas de latência e a janela móvel de 24 h de `custo_diario_usd` em relógio UTC (sem custo extra de Redis).
  - **Transparência de janela e amostras:** toda resposta de `GET /metrics` declara explicitamente `janela_desde` (UTC), `janela_duracao_s`, `uptime_s`, `persistencia` (`modo`, `persistente`, `sobrevive_reinicio`), `amostras_por_sli` e `slos_status` (com `amostras_atuais`, `min_amostras`, `amostras_pendentes` e `avaliado` por SLO), eliminando o falso silêncio quando o volume ainda está abaixo de `SLO_MIN_AMOSTRAS_TAXA`.
  - **Monitoramento compatível com scale-to-zero:** `.github/workflows/monitorar-producao.yaml` roda a cada 2 h no horário ativo de Brasília (`08h–00h BRT`, reduzindo em ~81% despertares ociosos na madrugada) e evita encerrar alertas abertos automaticamente se uma réplica volátil acabar de subir sem amostras suficientes (`confiavel_para_normalizacao = false`).
- **O que `/metrics` NÃO garante (limites explícitos):**
  - **Concorrência multi-réplica simultânea (`maxReplicas > 1`):** o checkpoint de linha única (`chave = 'global'`) foi projetado para o perfil atual `maxReplicas: 1`; se o serviço escalar horizontalmente para múltiplas réplicas simultâneas, o caminho recomendado é migrar para incrementos atômicos por delta no banco ou coleta externa via Prometheus/OpenTelemetry.
  - **Modo local `ROLES_REPOSITORIO=memoria`:** não persiste entre reinícios e sinaliza explicitamente `persistencia.sobrevive_reinicio = false`.
  - **Auditoria individual / tracing por sala:** `/metrics` é estritamente agregado e sem PII (`RNF-02`); o rastreio detalhado de latência, tokens e custo por trace continua no **Langfuse Cloud**.

---

## Riscos e limitações

1. **Cold start com `minReplicas: 0`:** economiza ~US$ 34/mês no piloto, mas adiciona 3–6 s à primeira requisição após inatividade (mitigável subindo `minReplicas: 1` em produção comercial ou com monitoramento periódico de `/health`).
2. **Pausa automática do Supabase Free após 7 dias sem tráfego:** mitigada em produção pelo monitoramento agendado (Issue #159) e eliminada ao migrar para o plano Pro (`US$ 25/mês`).
3. **Dependência de disponibilidade/preço da OpenRouter:** mitigada pelo contrato de provedor trocável (RNF-12), fallback determinístico `multiagente → regras` e busca vetorial → léxica (RNF-15).
4. **Probes HTTP customizadas pendentes de aplicação via `--yaml`:** a revisão atual em produção foi criada via portal com probes padrão (`probes: null`); as probes `Startup`/`Readiness`/`Liveness` em `/health` estão versionadas em `infra/azure-containerapp.yaml` (limiares validados contra o cold start medido de ~8,5 s — adendo da #224 no §4) prontas para aplicação via runbook em `infra/README.md`, após a migração de segredos da Issue #209 e com permissão expressa para mutar o Azure.
5. **Preços de nuvem sujeitos a variação cambial e reajustes dos provedores:** os valores em BRL usam câmbio fixo de `R$ 5,80/USD` (dezembro/2026) como referência comparativa.

---

## Como vamos validar

- **Reprodutibilidade da infraestrutura:** validação sintática do YAML (`infra/azure-containerapp.yaml`) e do script (`bash -n infra/provisionar_azure.sh`), ausência absoluta de segredos hardcoded e paridade das variáveis com `.env.example`.
- **Aderência de custo unitário:** custo real médio por rolê medido no Langfuse Cloud e em `eval/checar_drift.py --online` (Issue #160) mantido ≤ `US$ 0,0050`/rolê.
- **SLA em produção:** `GET /health` respondendo `200` com probe configurado no Container App e `p95` da geração de sugestões ≤ 60 s (RNF-14).
