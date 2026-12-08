# ADR 0020 — Teste A/B determinístico por sala com telemetria segmentada

- **Status:** Aceito (2026-12-08)
- **Contexto / Issue:** `#161` — Critério *Monitoramento, drift e retreino (Nível 3)* da rubrica final
- **Módulos:** `src/salas/experimentos.py`, `src/salas/gerenciador_salas.py`, `src/agentes/grafo.py`, `src/telemetria/langfuse_agentes.py`, `src/main.py` (`GET /metrics`)

## Contexto e Problema
Até este marco, o comparativo `/api/comparativo/executar` atuava apenas como benchmark sob demanda (fora do fluxo real das salas), e `ROLES_USAR_MULTIAGENTE` funcionava como flag global binária (0% ou 100%). Faltava um mecanismo seguro em produção para comparar duas variantes em tráfego real, medir impacto em métricas operacionais e de negócio (latência, fallback, custo, conversão em votos) e reverter instantaneamente sem redeploy em caso de degradação.

## Decisão
Adotamos **teste A/B determinístico por sala** diretamente no back-end, controlado por variáveis de ambiente:

1. **Atribuição determinística (`src/salas/experimentos.py`):**
   - `atribuir_variante(codigo_sala)` calcula `SHA-256(codigo_sala.upper())` em um bucket uniforme `0..99`.
   - A mesma sala sempre cai na mesma variante, evitando inconsistência entre rodadas ou entre participantes.
2. **Controle por variáveis de ambiente (rollback sem redeploy):**
   - `EXPERIMENTO_ATIVO`:
     - `desligado` *(padrão)* — preserva 100% de retrocompatibilidade e marca a variante como `"padrao"`.
     - `ab_busca` — Braço A (`controle_A`) usa busca **léxica** (baseline) e Braço B (`tratamento_B`) usa busca **vetorial** no Agente Pesquisa.
   - `EXPERIMENTO_PERCENTUAL_B`: inteiro `0..100` (ex.: `20` para 80/20, `50` para 50/50).
3. **Telemetria segmentada:**
   - **Langfuse Cloud:** via `langfuse.propagate_attributes` (SDK v5) envolvendo a execução do grafo em `src/agentes/grafo.py`, os metadados `experimento_ativo`, `experimento_variante` e `experimento_busca` e as tags `exp:<experimento>` e `variante:<variante>` são propagados no nível do trace e de todos os spans filhos (além do span raiz `grafo_sala_multiagente`), permitindo filtrar e comparar latência, custo e vetos por braço diretamente no painel do Langfuse.
   - **`GET /metrics`:** expõe métricas agregadas em memória segmentadas por `controle_A`, `tratamento_B` e `padrao`: `execucoes`, `salas_unicas`, `latencia_p50_ms`, `latencia_p95_ms`, `taxa_fallback`, `taxa_zero_sugestoes`, `custo_medio_usd` e `taxa_votos`. Apenas execuções em que o grafo multiagente de fato roda (`usar_grafo` e `janelas_comuns` não vazia) são contabilizadas, evitando contaminação estatística. *(Nota de coordenação com a Issue `#159`: o endpoint `GET /metrics` será estendido com `status`/`slis`/`slos` sem duplicar rota.)*

## Critério Objetivo de Decisão (Promoção vs. Rollback)
O braço de tratamento (`tratamento_B`) **só pode ser promovido a 100%** se atender simultaneamente a todos os critérios abaixo em janela representativa de produção:

| Dimensão | Critério de Promoção (`tratamento_B`) | Ação se Violado |
| :--- | :--- | :--- |
| **Privacidade (RNF-02)** | **0 vazamentos** de PII ou teto individual | Rollback imediato |
| **Estabilidade / Fallback** | `taxa_fallback(B) <= taxa_fallback(A)` | Rollback imediato |
| **Latência (RNF-14)** | `latencia_p95_ms(B) <= 60000 ms` (SLA de geração em grupo) | Rollback imediato |
| **Qualidade / Conversão** | `taxa_votos(B) >= taxa_votos(A)` e `taxa_zero_sugestoes(B) <= taxa_zero_sugestoes(A)` | Manter em análise ou rollback |

### Procedimento de Rollback Imediato (sem redeploy de código)
Caso qualquer guardrail seja violado no Azure Container Apps:
1. Definir `EXPERIMENTO_PERCENTUAL_B=0` (100% do tráfego volta ao `controle_A`) **ou** `EXPERIMENTO_ATIVO=desligado` (volta ao comportamento padrão fora de experimento).
2. Validar em `GET /metrics` que `percentual_b == 0` (ou `experimento_ativo == "desligado"`) e monitorar novos traces no Langfuse Cloud.

## Consequências
- **Positivas:** zero custo adicional de infraestrutura, 100% testável offline/unitariamente, determinismo por sala, observabilidade nativa no Langfuse e `/metrics`, rollback em segundos.
- **Limitações conhecidas:**
  - Os contadores de `GET /metrics` ficam em memória por réplica do container (com janela limitada por `deque` e evicção FIFO de salas rastreadas para evitar crescimento ilimitado de RAM, reiniciando no restart); a fonte histórica durável para análise de longo prazo continua sendo o **Langfuse Cloud**, filtrado por `experimento_variante` e tags `variante:<braço>`.
  - Em produção com `ROLES_REPOSITORIO=supabase`, os campos `Sala.experimento_ativo` e `Sala.experimento_variante` ainda não são persistidos em colunas dedicadas da tabela `salas`. Caso ocorra restart/troca de réplica ou rollback (`EXPERIMENTO_PERCENTUAL_B=0`) entre `gerar_sugestoes` e `votar`, a variante em memória não estará mais disponível localmente e o voto poderá ser reatribuído pelo fallback determinístico com as novas variáveis de ambiente. Para experimentos críticos de longa duração, recomenda-se adicionar essas duas colunas à tabela `salas`.
