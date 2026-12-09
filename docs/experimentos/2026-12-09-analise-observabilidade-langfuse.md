# Relatório de Análise LLMOps — Langfuse Cloud

**Projeto:** *Qual o Plano? — Orquestrador de Rolês* (Residência IA UnB / Instituto Eldorado · Grupo 7)  
**Responsável LLMOps:** Maria Eduarda (`@eduarda-ogomes`)  
**Data da Análise:** 09/12/2026  
**Escopo:** Trace real de produção `sala:ROLE-7G66` (`trace_id: 13ed9f96f2356bd40cbfb8d03fc86f3c`, commit `10ada5d2`, ambiente `producao`) + Painel Executivo de 30 dias (*Orquestrador de Roles - LLMOps*).

---

## 1. Resumo Executivo

A instrumentação avançada no **Langfuse Cloud v5 (`langfuse 5.3.0`)** validou em produção que o sistema multiagente está **operacional, econômico e 100% aderente à privacidade (RNF-02)**, mas revelou **um gargalo claro de latência** que explica por que o pior caso encostou no SLA de 60 segundos.

| Indicador (Trace Real `ROLE-7G66`) | Valor Medido | Meta / Referência | Diagnóstico |
|---|---:|---:|---|
| **Latência total do grafo** | **60,99 s** | ≤ 60,0 s (RNF-14) | ⚠️ **Ponto crítico** (0,99 s acima da meta) |
| **Custo total por sala** | **US$ 0,005775** (~R$ 0,03) | ≤ US$ 0,05 | ✅ Excelente (1.000 salas/mês ≈ US$ 5,78) |
| **Tokens consumidos (8 chamadas)** | **31.321** | — | ✅ Controlado, mas otimizável (-35% possível) |
| **Taxa de erro de LLM** | **0%** (`0/8` falhas) | < 2% | ✅ Estável |
| **Privacidade (RNF-02)** | **`1,0`** (`exposicoes: 0`) | `1,0` (zero vazamento) | ✅ 100% conforme |
| **Fidelidade RAG (30 dias)** | **`0,71`** | ≥ `0,85` | ⚠️ Revisar contexto enviado ao avaliador |
| **Convergência do grafo** | **Sim** (3 voltas, 0 reescritas) | Convergir em ≤ 3 voltas | ✅ Loop condicional funcionou |

---

## 2. Decomposição Técnica do Trace `sala:ROLE-7G66`

```mermaid
flowchart LR
    P["agente_0_pessoal x2 (0,003s · US$ 0)"] --> C["consolidar (0,000s · US$ 0)"]
    C --> P1["Volta 1: Pesquisa DeepSeek (8,76s · 7.784 tok)"]
    P1 --> V1["Logística + Validação (0,008s · 8 vetos)"]
    V1 -->|"loop 1"| P2["Volta 2: Pesquisa DeepSeek (7,60s · 7.145 tok)"]
    P2 --> V2["Logística + Validação (0,006s · 9 vetos)"]
    V2 -->|"loop 2"| P3["Volta 3: Pesquisa DeepSeek (5,20s · 4.944 tok)"]
    P3 --> V3["Logística + Validação (0,005s · 3 vetos OK)"]
    V3 --> COM["Comunicação DeepSeek (3,32s · 3.127 tok)"]
    COM --> JUIZ["Juiz Comunicação GLM-5.3 (35,75s · 8.321 tok · 58% tempo)"]
    JUIZ --> FIM["Finalizar (0,003s · US$ 0)"]
```

### Distribuição de Tempo, Tokens e Custo por Componente

| Componente | Modelo / Motor | Chamadas | Tempo Total | % do Tempo | Tokens (In / Out) | Custo (USD) | % do Custo |
|---|---|---:|---:|---:|---:|---:|---:|
| **Nós determinísticos** (`pessoal`, `consolidar`, `logistica`, `validacao`, `finalizar`) | Python puro | 0 | **0,025 s** | **0,04%** | 0 | $0,00000 | 0% |
| **Pesquisa RAG (3 voltas)** (`llm:pesquisa_planejar` + `selecionar`) | `deepseek-v4.1-flash` (`InferenceNet`) | 6 | **21,56 s** | **35,35%** | 19.873 (`16.740 / 3.133`) | $0,00287 | 49,7% |
| **Comunicação** (`llm:comunicacao`) | `deepseek-v4.1-flash` (`InferenceNet`) | 1 | **3,32 s** | **5,45%** | 3.127 (`2.635 / 492`) | $0,00052 | 9,1% |
| **Juiz de Comunicação** (`llm:juiz_comunicacao`) | `z-ai/glm-5.3-flash` (`BaseTen`) | 1 | **35,75 s** | **58,61%** | 8.321 (`5.074 / 3.247`) | $0,00238 | 41,3% |
| **Total (`grafo_sala_multiagente`)** | **Híbrido** | **8** | **60,99 s** | **100%** | **31.321 (`24.449 / 6.872`)** | **$0,00578** | **100%** |

---

## 3. Interpretação LLMOps

### Por que `agente_0_pessoal` e `agente_2_logistica` não gastaram tempo?
- **Decisão arquitetural intencional (Privacidade por Construção — RNF-02):** ambos operam 100% em código determinístico sobre o **Cofre Privado**.
- O `agente_0_pessoal` (`1–3 ms`) isola tetos, origens e restrições sensíveis no cofre e libera apenas preferências anônimas; o `agente_2_logistica` (`4–7 ms`) calcula deslocamento e orçamento sem risco de alucinação matemática.
- **Ganho comprovado:** toda a camada de privacidade, cálculo financeiro e validação de regras custa **$0,00** e consome **0,04% do tempo total**.

### O que o loop condicional provou?
- O grafo executou **3 ciclos de pesquisa** (`iteracao_pesquisa = 2`), descartando **20 candidatos inválidos** (8 na volta 1, 9 na volta 2, 3 na volta 3) até convergir com opções válidas.
- Na auditoria final, o Juiz LLM confirmou **4/4 afirmações corretas**, **0 exposições de privacidade** e **0 reescritas necessárias**.

---

## 4. Pontos Críticos Identificados

> [!CAUTION]
> ### Crítico 1 (Severidade Alta) — Gargalo de Latência no Juiz GLM (`35,63 s` = 58,4% do tempo total)
> Uma única chamada (`llm:juiz_comunicacao` em `z-ai/glm-5.3-flash` via `BaseTen`) consumiu **35,63 s** e gerou **3.247 tokens de saída** (47% de todos os tokens de saída do trace!), empurrando a sala para **60,99 s** (acima da meta de 60 s do RNF-14).
> - **Causa raiz:** o modelo `z-ai/glm-5.3-flash` exige *reasoning* ligado (`RACIOCINIO_OBRIGATORIO` em [`src/agentes/llm.py`](../../src/agentes/llm.py)) e recebe `max_tokens=4000`, gastando ~30 s em cadeia de pensamento interna antes de devolver o JSON final.

> [!WARNING]
> ### Crítico 2 (Severidade Média) — Alta Taxa de Vetos nas Voltas 1 e 2 (17 vetos → +2 voltas de LLM)
> Nas duas primeiras voltas da Pesquisa, **17 candidatos foram vetados** pela Logística/Validação, forçando 2 iterações adicionais de `llm:pesquisa_planejar` + `llm:pesquisa_selecionar` (+12,8 s e +12.089 tokens).
> - **Causa raiz:** a busca vetorial retorna locais semanticamente parecidos, mas que ainda não foram pré-filtrados por janela de funcionamento ou compatibilidade agregada antes de irem para o `llm:pesquisa_selecionar`.

> [!WARNING]
> ### Crítico 3 (Severidade Média) — Score `fidelidade_rag` em `0,71` (abaixo de `0,85`)
> O avaliador online `fidelidade_rag` pontuou `0,71` na janela de 30 dias.
> - **Causa raiz:** o `output` registrado no span raiz `grafo_sala_multiagente` envia hoje apenas os **nomes** dos cartões (`{"cartoes": ["Lugar A", "Lugar B", ...]}`), sem os campos públicos de horário, região e justificativa — deixando o avaliador LLM-as-a-Judge com informação incompleta para verificar coerência factual.

> [!NOTE]
> ### Crítico 4 (Severidade Baixa) — Alta Proporção de Tokens de Entrada na Seleção (`5:1`)
> Em `llm:pesquisa_selecionar`, foram enviados **12.022 tokens de entrada** nas 3 voltas (média de 4.007 tokens/chamada) devido ao tamanho dos documentos recuperados no contexto RAG. Embora barato no DeepSeek ($0,0023), aumenta o *time-to-first-token* e o consumo em escala.

---

## 5. Plano de Melhorias Priorizado

| Prioridade | Melhoria Proposta | Problema Resolvido | Impacto Estimado | Esforço |
|---|---|---|---|---|
| **P0** | **Otimizar o Juiz de Comunicação:** testar no Langfuse (via experimento A/B) reduzir `max_tokens` do juiz GLM para `1800` **ou** usar `deepseek/deepseek-v4.1-flash-1017` com `reasoning.enabled=False` como juiz (mantendo varredura determinística RNF-02) | Crítico 1 (SLA > 60s) | Latência total cai de **61 s → ~25–28 s** (-55%) e custo cai **~35%** | Baixo (~15 min) |
| **P1** | **Pré-filtro determinístico antes do `llm:pesquisa_selecionar`:** descartar na busca candidatos claramente fechados na janela comum antes de enviar ao LLM | Crítico 2 (17 vetos / 3 voltas) | Reduz voltas de 3 → 1–2 (-10 a -13 s e -10k tokens) | Médio (~1 h) |
| **P1** | **Enriquecer `output` do span raiz (sem PII):** incluir `{id, nome, regiao, horario, por_que_combina}` no output de `grafo_sala_multiagente` | Crítico 3 (`fidelidade_rag = 0,71`) | Avaliação LLM-as-a-Judge passa a refletir a fidelidade real dos cartões | Baixo (~10 min) |
| **P2** | **Compactar contexto RAG no `selecionar`:** enviar apenas campos relevantes (nome, RA, categoria, horário, preço público, trecho curto) | Crítico 4 (tokens de entrada) | Reduz ~30–40% dos tokens de input | Baixo (~30 min) |
| **P2** | **Alertas de Qualidade & Drift no Langfuse:** configurar alerta para `privacidade_rnf02 < 1.0` ou latência p95 > 45 s + rodar experimentos no dataset `golden-dataset-brasilia-2fa` a cada mudança de prompt | Governança contínua | Previne regressão silenciosa em produção | Baixo (~20 min) |

---

## 6. Roteiro Rápido para a Apresentação Final (Sexta 11/12)

1. **Arquitetura Híbrida & Privacidade (`Sessions → sala:ROLE-7G66`):**
   `agente_0_pessoal` e `agente_2_logistica` levam menos de 10 ms e custam zero — privacidade (RNF-02) e matemática de orçamento são 100% determinísticas no Cofre Privado (`privacidade_rnf02 = 1,0`).
2. **Por que Multiagente com LangGraph (Árvore de Spans):**
   O sistema vetou 17 candidatos nas duas primeiras voltas e se autocorrigiu automaticamente em 3 iterações até convergir com opções válidas aprovadas de primeira pelo Juiz.
3. **FinOps Real (`Generations` + Dashboard):**
   Uma sala completa com 8 chamadas de LLM, busca vetorial e auditoria de juiz custa **US$ 0,0058 (~3 centavos de real)** — escalável para 1.000 rolês/mês por menos de US$ 6.
4. **Observabilidade que gera decisão:**
   As `generations` nativas revelaram que **58% da latência total (`35,6s` de `61s`)** veio do raciocínio interno do juiz GLM, dando evidência objetiva para derrubar o SLA de 61s para ~26s.
