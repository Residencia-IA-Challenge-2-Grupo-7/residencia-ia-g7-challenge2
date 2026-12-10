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
