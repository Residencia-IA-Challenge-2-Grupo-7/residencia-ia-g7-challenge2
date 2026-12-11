# src/orquestracao — Orquestração LangGraph, Estado, Contratos e LLM

Camada de orquestração do sistema multiagente sobre as salas existentes (`RNF-12`), separada dos agentes especialistas ([src/agentes/](../agentes/README.md)). Decisões arquiteturais em [ADR 0015](../../docs/decisoes/0015-orquestracao-com-langgraph.md) e [ADR 0016](../../docs/decisoes/0016-estrutura-dos-agentes.md).

| Arquivo | Papel na orquestração | LLM? |
|---|---|---|
| `grafo.py` | Orquestrador LangGraph (issue #71): nós `no_*`, aresta `avaliar_convergencia` (volta para a Pesquisa enquanto houver menos de 3 validados, até 2 voltas; sem nenhum validado, vai direto ao fim), reescrita dos cartões, `cofre_da_sala`, `executar_fluxo_multiagente(dados_sala)` e spans do Langfuse | não |
| `estado.py` | `MultiAgentState` (issue #64): estado público do grafo, esquemas de validação e `serializar_estado` em JSON que recusa qualquer dado do `Cofre` (`RNF-02`) | — |
| `contratos.py` | Modelos Pydantic trocados entre os agentes e definição do `Cofre` privado do servidor | — |
| `ferramentas.py` | Busca RAG + base aberta, formatação do documento legível por LLM e conferência literal de trecho (`conferir_trecho`) | — |
| `llm.py` | Cliente da OpenRouter com JSON Schema estrito, delimitador `embrulhar`, roteamento sem retenção e vínculo de prompts no Langfuse | — |
| `cenarios.py` | Adaptador dos cenários de teste de `data/cenarios_teste_multiagente.json` para a entrada do grafo (`#66`) | — |

## Usar

```python
from src.orquestracao.grafo import executar_fluxo_multiagente
from src.orquestracao.llm import ClienteLLM

final = executar_fluxo_multiagente({"codigo": "ROLE-7KQ2", "membros": [
    {"nome": "Bia", "origem": "Ceilândia", "horarios": "sábado depois das 18h", "teto": "80",
     "preferencias": "barzinho animado, vou de metrô"},
    ...                                               # pelo menos 2 membros
]}, cliente=ClienteLLM())                             # ClienteLLM(offline=True): tudo por regras
final["resultado_final_cartoes"], final["mensagens"], final["historico_erros"], final["iteracao_pesquisa"]
```

Com uma sala de `src/salas` (participantes confirmados): `executar(cofre_da_sala(sala, lugares, agora, store), ClienteLLM())`.

Demonstração completa, nos dois cenários da #66: `make demo-agentes` (`OFFLINE=1` sem LLM) ou `PYTHONPATH=. python scripts/demo_multiagente.py`.

## Regras do RNF-02 no código

- O **cofre** (4 campos, teto, origem, nomes) fica fora do estado do grafo; só os nós de código o leem. `serializar_estado` confere isso a cada gravação: chave do cofre ou nome de membro no estado é erro.
- Os agentes LLM recebem só modelos anônimos, e todo dado de usuário ou da base chega marcado como dado (`embrulhar`, com marca aleatória por chamada).
- O que volta de um agente para outro numa repetição (Validação → Pesquisa, Validação → Comunicação) é contagem ou enumeração, nunca texto livre.
- Cada nó registra no Langfuse uma entrada e uma saída escolhidas à mão, nunca o estado inteiro.

## Integração com as salas (issue #94)

- A rota `POST /api/salas/{codigo}/gerar-sugestoes` chama `cofre_da_sala` + `executar` em `src/salas/gerenciador_salas.py` sobre a base oficial de 289 locais usando busca RAG vetorial (`src/rag/busca_vetorial.py`) com fallback determinístico em caso de falha/timeout da OpenRouter ou `OFFLINE=1` (controlada por `ROLES_USAR_MULTIAGENTE=1`).
- As chaves de `por_participante` em `cofre.sugestoes` são remapeadas de `m1..mN` para `Participante.id` apenas no servidor (`RNF-02`).
- Os cartões mapeados (`titulo`, `resumo_acesso`, `por_que_combina`, `custo_medio_rs`, `pontuacao`, `endereco`, `tiktok_url`, `texto_por`), o campo `motor` (`"multiagente_langgraph"` | `"regras"`) e o `trace_url` do Langfuse ficam persistidos na sala e disponíveis em `GET /api/salas/{codigo}`.

## Resiliência do Juiz LLM (issue #191)

- **Retry (`llm.py`):** `ClienteLLM.json` interrompe imediatamente sem retry para erros HTTP `400`, `401`, `402`, `403` e `404` (configuração/roteamento/modelo incompatível); em `no_validacao_textos` (`grafo.py`), o Juiz roda com `tentativas=1` para proteger o SLA de 60 s (`RNF-14`).
- **Timeout e orçamento (`prazo_sla_s`):** `executar` aplica orçamento total `prazo_sla_s = 54.0 s`; em `no_validacao_textos`, o Juiz recebe `timeout_juiz = min(26.0, restante)` e, quando `restante < 5.0 s`, pula a chamada LLM indo direto à conferência determinística — registrando o pulo como `deadline` em `/metrics` (issue #225, via `motivo_pulo_llm`, sem contar como tentativa).
- **Fallback determinístico (`juiz.py`):** qualquer `ErroLLM`, `ValidationError` ou exceção inesperada aciona `_fallback_julgar_cartoes` (regexes de privacidade `RNF-02` + checagem factual contra `fatos`/base) somado à varredura prévia de nomes/RAs do `Cofre` (`validacao.verificar_cartoes`), garantindo entrega sem HTTP 5xx. Na Passagem 1 (`juiz_parecer=False` em produção), a conferência determinística de trechos (`ferramentas.conferir_trecho`) já substitui o LLM por padrão.
- **Observabilidade (`/metrics`):** cada tentativa LLM do Juiz é contabilizada em `metricas_operacionais.registrar_avaliacao_juiz` (exposta em `GET /metrics` sob `juiz`, `slis.taxa_erro_juiz` e `slis.erros_juiz_total`, com categorias fechadas sem PII e alerta `slo_erro_juiz` via `SLO_MAX_TAXA_ERRO_JUIZ`, padrão `0.20`). Caminhos sem tentativa — sem cartões, deadline < 5 s ou LLM indisponível/offline — são registrados à parte em `registrar_pulo_juiz` por motivo canônico (`sem_cartoes`, `deadline`, `llm_indisponivel`, `outro`), expostos em `juiz.pulados_total`/`juiz.pulados_por_motivo` (e `slis.juiz_pulados_total`) **sem** inflar `avaliacoes_total`, a taxa de erro ou as amostras do SLO (issue #225); com 0 tentativas e pulos > 0, `slos_status.slo_erro_juiz` traz `pulados_total`, `pulados_por_motivo` e o campo `leitura` explicando o zero, persistidos junto aos demais contadores (#193).
- **Causa raiz registrada (09/12/2026):** o `JSONDecodeError` às 16h29 UTC decorreu do experimento temporário `ROLE-EEEJ` (`PR #179`, `max_tokens=1800` sobre `z-ai/glm-5.3-flash` com `reasoning_enabled=true` obrigatório, corrigido no `PR #180` para `3500` tokens); os 4 `HTTP 404` entre 17h10–17h27 UTC decorreram de testes controlados de `JUIZ_LLM_MODELO` no Azure contra modelos incompatíveis com o roteamento estrito de `src/interpretador/config.toml` (`zdr=true`, `quantizations=["fp8","fp16","bf16","fp32"]`, `require_parameters=true`), estabilizado em `JUIZ_LLM_MODELO=qwen/qwen3-32b` (`DeepInfra fp8`, ZDR ativo — ver [análise pós-otimização](../../docs/experimentos/2026-12-09-analise-observabilidade-langfuse-pos-otimizacao.md)).
