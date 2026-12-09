# Relatório de Análise LLMOps (Fase 2 — Pós-Otimização) — Langfuse Cloud

**Projeto:** *Qual o Plano? — Orquestrador de Rolês* (Residência IA UnB / Instituto Eldorado · Grupo 7)  
**Responsável LLMOps:** Maria Eduarda (`@eduarda-ogomes`)  
**Data da Análise:** 09/12/2026  
**Escopo:** Validação comparativa em produção após os PRs `#179` e `#180` e a troca do modelo juiz via `JUIZ_LLM_MODELO=qwen/qwen3-32b` na Azure Container Apps (`versao: 7de0eb5b`, ambiente `producao`).  
**Sessões analisadas:** `sala:ROLE-7G66` (baseline) → `sala:ROLE-EEEJ` (pós-PR `#179`) → `sala:ROLE-PFPB` (pós-PR `#180`, GLM-5.3) → `sala:ROLE-922C` (pós-PR `#180`, Qwen3 32B).

---

## 1. Resumo Executivo (Antes × Depois)

Aplicando o ciclo contínuo de LLMOps (**medir → hipótese → otimizar → revalidar em produção**), eliminamos o gargalo de latência identificado no [relatório inicial](./2026-12-09-analise-observabilidade-langfuse.md), atingimos **100% de rastreabilidade de prompts versionados no Langfuse** e derrubamos o tempo total da sala para **27,61 s** — mais de 50% abaixo do SLA de 60 segundos (RNF-14) e **51,9% mais barato**.

| Indicador de Produção | Baseline `ROLE-7G66` (antes) | Pós-PR `#180` `ROLE-PFPB` (`glm-5.3`) | **Final `ROLE-922C` (`qwen3-32b`)** | Variação (Baseline → Final) |
|---|---:|---:|---:|---|
| **Latência total do grafo** | 60,99 s ⚠️ | 84,01 s ⚠️ | **27,61 s** ✅ | **-54,7%** (dentro do SLA ≤ 60 s) |
| **Latência `llm:juiz_comunicacao`** | 35,63 s | 61,49 s | **19,07 s** ✅ | **-46,5%** (e -69,0% vs `ROLE-PFPB`) |
| **Tokens de saída do juiz** | 3.247 | 3.231 | **688** ✅ | **-78,8%** |
| **Custo do juiz (USD)** | US\$ 0,002385 | US\$ 0,002303 | **US\$ 0,000793** ✅ | **-66,8%** |
| **Custo total da sala (USD)** | US\$ 0,005775 | US\$ 0,010453 | **US\$ 0,002776** ✅ | **-51,9%** |
| **Taxa de erro de LLM** | 0% | 0% | **0%** (`0/4`) ✅ | Mantida estável |
| **Prompts vinculados no Langfuse** | 0% (`0/8`) | 100% (`6/6`) | **100%** (`4/4`) ✅ | Cobertura total |
| **`cartoes_publicos` no span raiz** | Ausente | 4 cartões (sem PII) | **3 cartões (sem PII)** ✅ | Habilitado com RNF-02 |
| **Privacidade (`privacidade_rnf02`)** | `1,0` | `1,0` | **`1,0`** ✅ | Zero vazamento |
| **Clareza e tom (`clareza_tom_cartoes`)** | `0,75` | `0,85` | **`0,79`** ✅ | Acima da baseline |

---

## 2. Decomposição Técnica do Trace Final `sala:ROLE-922C`

- **Sessão Langfuse:** `sala:ROLE-922C` (`trace_id: 5b3e1254...`)
- **Configuração ativa:** `MODELO_AGENTES = deepseek/deepseek-v4.1-flash-1017` (executor) · `JUIZ_LLM_MODELO = qwen/qwen3-32b` (juiz independente via DeepInfra `fp8`, ZDR ativo, `reasoning.enabled=false`).

```mermaid
flowchart LR
    P["agente_0_pessoal x2 (0,01s · US$ 0)"] --> C["consolidar (0,00s · US$ 0)"]
    C --> P1["Pesquisa DeepSeek (5,36s · 7.664 tok)"]
    P1 --> V1["Logística + Validação (0,01s · 7 vetos)"]
    V1 --> COM["Comunicação DeepSeek (2,73s · 2.709 tok)"]
    COM --> JUIZ["Juiz Comunicação Qwen3-32B (19,19s · 4.886 tok)"]
    JUIZ --> FIM["Finalizar (0,00s · US$ 0)"]
```

### Distribuição de Tempo, Tokens, Prompts e Custo (`ROLE-922C`)

| Componente | Modelo / Motor | Prompt Langfuse | Latência | % Tempo | Tokens (In / Out) | Custo (USD) | Status |
|---|---|---|---:|---:|---:|---:|---|
| **Nós determinísticos** (`pessoal`, `consolidar`, `logistica`, `validacao`, `finalizar`) | Python puro | — | **0,02 s** | 0,07% | 0 | \$0,000000 | `DEFAULT` |
| `llm:pesquisa_planejar` | `deepseek-v4.1-flash-1017` | `orquestrador-pesquisa:1` | **1,77 s** | 6,41% | 1.533 / 176 | \$0,000142 | `DEFAULT` |
| `llm:pesquisa_selecionar` | `deepseek-v4.1-flash-1017` | `orquestrador-pesquisa:1` | **1,87 s** | 6,77% | 5.027 / 928 | \$0,001496 | `DEFAULT` |
| `llm:comunicacao` | `deepseek-v4.1-flash-1017` | `orquestrador-comunicacao:1` | **2,44 s** | 8,84% | 2.313 / 396 | \$0,000344 | `DEFAULT` |
| `llm:juiz_comunicacao` | `qwen/qwen3-32b` (`DeepInfra fp8`) | `orquestrador-juiz_comunicacao:1` | **19,07 s** | 69,07% | 4.198 / 688 | \$0,000793 | `DEFAULT` |
| **Total (`grafo_sala_multiagente`)** | **Híbrido (DeepSeek + Qwen3)** | **100% vinculados** | **27,61 s** | **100%** | **15.259** (`13.071 / 2.188`) | **\$0,002776** | `DEFAULT` |

---

## 3. Evolução Experimental e Descobertas de LLMOps

Durante a bateria de testes controlados em produção (4 sessões reais), documentamos aprendizados técnicos relevantes sobre roteamento OpenRouter, modelos *reasoning* e calibração de avaliadores:

### 3.1. Efeito de `reasoning_enabled=true` sobre `max_tokens` (PR `#179` → PR `#180`)
- **Experimento `ROLE-EEEJ` (PR `#179`, `max_tokens=1800` no `z-ai/glm-5.3-flash`):** o modelo exige `reasoning_enabled=true` na OpenRouter; como os tokens de raciocínio consomem o mesmo orçamento de saída, o JSON foi truncado antes de fechar (`JSONDecodeError`). O fallback estruturado garantiu entrega normal ao usuário (`convergiu=True`, 4 cartões), mas sem o parecer completo do juiz LLM.
- **Correção (PR `#180`, `max_tokens=3500`):** na sessão `ROLE-PFPB`, o `glm-5.3-flash` completou o JSON sem erros (`3.231` tokens de saída, `lvl=DEFAULT`), porém mantendo latência alta (**61,49 s** só no juiz).

### 3.2. Roteamento Estrito da OpenRouter (ADR 0007 + `config.toml`)
Ao testar alternativas mais rápidas para `JUIZ_LLM_MODELO`, validamos na prática como os 4 filtros de governança de [src/interpretador/config.toml](../../src/interpretador/config.toml) protegem o sistema:
1. `zdr = true` e `data_collection = "deny"` (Zero Data Retention — RNF-01 / ADR 0007);
2. `quantizations = ["fp8", "fp16", "bf16", "fp32"]` (bloqueia `fp4` e provedores sem quantização declarada — modelos proprietários fechados como Gemini/GPT reportam `unknown` e retornam HTTP 404 com `require_parameters=true`);
3. `require_parameters = true` exigindo suporte a `structured_outputs` e `reasoning`.

Consultando o endpoint oficial `/api/v1/endpoints/zdr` da OpenRouter, selecionamos **`qwen/qwen3-32b`** (`DeepInfra`, quantização `fp8`, ZDR ativo, `structured_outputs=true` e `reasoning.enabled=false`), atendendo simultaneamente:
- **ADR 0007:** Zero Data Retention, sem coleta para treino, sem `fp4` e JSON Schema estrito;
- **ADR 0014:** juiz de família independente (Alibaba Qwen3) do modelo executor (DeepSeek V4.1 Flash);
- **RNF-14:** latência total reduzida para **27,61 s** e custo total de **US\$ 0,002776** por sala.

### 3.3. Rastreabilidade Total de Prompts (PR `#180`)
- Antes do PR `#180`, apenas `juiz.py` utilizava `prompt_com_cliente(...)`, deixando `pesquisa_planejar`, `pesquisa_selecionar`, `comunicacao` e `pessoal_pos_role` sem vínculo de versão no Langfuse.
- Após atualizar `pesquisa.py`, `comunicacao.py` e `pessoal.py`, **100% das chamadas LLM** passaram a registrar `promptName:promptVersion` no Langfuse (`orquestrador-pesquisa:1`, `orquestrador-comunicacao:1`, `orquestrador-juiz_comunicacao:1`).

### 3.4. Calibração do Avaliador `fidelidade_rag`
- Ao enriquecer o span raiz `grafo_sala_multiagente` com `cartoes_publicos` (PR `#179`), o avaliador `privacidade_rnf02` manteve **1,0** com visibilidade completa dos textos públicos (sem PII).
- Em contrapartida, observamos que o avaliador `fidelidade_rag` deve filtrar o span de geração **`name:"llm:comunicacao"`** (onde `{{input}}` contém os fatos recuperados da base RAG e `{{output}}` contém os cartões gerados), e não o span raiz (cujo `input` contém apenas `{"membros": 2, "busca": "vetorial"}`).

---

## 4. Conclusão e Status de Prontidão

Com as otimizações dos PRs `#179`, `#180` e a configuração de produção `JUIZ_LLM_MODELO=qwen/qwen3-32b` na Azure Container Apps:
- **SLA de latência (RNF-14):** atendido com ampla margem (**27,61 s** vs meta de ≤ 60 s);
- **Eficiência financeira:** **US\$ 0,002776/sala** (~R\$ 0,016/sala — projeção de US\$ 2,78 para 1.000 salas/mês);
- **Privacidade (RNF-02):** `1,0` em todas as execuções;
- **Observabilidade LLMOps:** 100% dos prompts vinculados, zero erros de LLM e evidência auditável no Langfuse Cloud.
