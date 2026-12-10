# 0023 — Separação da camada de orquestração, repositório de salas e consolidação do RAG próprio

- **Status:** aceita
- **Data:** 2026-12-09
- **Semana do roadmap:** 6 — Auditoria, refatoração e consolidação final do repositório
- **Relacionados:** [ADR 0005](0005-coleta-automatica-e-base-vetorial.md), [ADR 0012](0012-busca-vetorial-pela-openrouter.md), [ADR 0014](0014-juiz-glm-5.3-flash.md), [ADR 0015](0015-orquestracao-com-langgraph.md), [ADR 0016](0016-estrutura-dos-agentes.md)
- **Requisitos:** RNF-02, RNF-03, RNF-11, RNF-14, RNF-15

## Contexto

Durante a auditoria completa do repositório antes da entrega final, identificamos três acoplamentos e resquícios de prototipação que dificultavam a manutenção e a clareza arquitetural:

1. **Infraestrutura misturada com agentes (`src/agentes/`):** Grafo LangGraph, estado compartilhado/cofre, contratos Pydantic, cliente LLM, wrappers de ferramentas e cenários de teste compartilhavam o mesmo pacote dos agentes de domínio (`pessoal.py`, `pesquisa.py`, `logistica.py`, `validacao.py`, `juiz.py`, `comunicacao.py`).
2. **Repositório de salas na raiz (`src/state.py`):** A camada de persistência das salas (memória e Supabase) ficava na raiz de `src/`, fora do pacote `src/salas/`, diluindo a fronteira do domínio de salas.
3. **Pipeline alternativo de RAG sem uso em produção (`src/rag/pipeline_haystack.py`):** Mantinha a dependência `haystack-ai==3.5.0` no `requirements.txt` apenas para um experimento legado da semana 2, enquanto a produção (`gerenciador_salas.py` / `ferramentas.py`) utiliza exclusivamente o pipeline próprio em `src/rag/` (índice vetorial `gemini-embedding-001` via OpenRouter com fallback léxico; a combinação híbrida RRF existe apenas no comparador A/B).

Além disso, o [ADR 0016](0016-estrutura-dos-agentes.md) registrava o Juiz LLM da Pesquisa como desligado por padrão (`juiz_parecer=False`), mas faltava formalizar no código e na documentação de decisões que a conferência determinística de trechos (`ferramentas.conferir_trecho`) substitui essa passagem online, mantendo o Juiz LLM ativo apenas na validação dos cartões finais da Comunicação.

## Opções consideradas

1. **Manter a estrutura atual para evitar refatorações:** preserva todos os imports antigos, mas mantém responsabilidade mista em `src/agentes/`, `src/state.py` fora do pacote de salas e carrega dependência morta (`haystack-ai`) no build.
2. **Separar `src/orquestracao/`, mover `src/state.py` para `src/salas/repositorio.py` e remover o legado Haystack (escolhida):** isola orquestração/infraestrutura dos agentes de domínio, consolida a persistência dentro de `src/salas/` e elimina código morto sem alterar contratos de API ou regras de negócio.

## Decisão

- **Nova camada `src/orquestracao/`:** mover `grafo.py`, `estado.py`, `contratos.py`, `llm.py`, `ferramentas.py` e `cenarios.py` (com `__init__.py` e `README.md` próprios) de `src/agentes/` para `src/orquestracao/`, mantendo `src/agentes/` restrito aos agentes de domínio e seus prompts.
- **Repositório de salas dedicado:** mover `src/state.py` para `src/salas/repositorio.py` (move puro `R100`), consolidando a camada de persistência (memória e Supabase) dentro do pacote `src/salas/`.
- **Remoção do Haystack:** remover `src/rag/pipeline_haystack.py`, `tests/test_pipeline_haystack.py` e a dependência `haystack-ai==3.5.0`, consolidando o RAG próprio de `src/rag/` como única implementação oficial.
- **Passagem 1 do Juiz (`juiz_parecer=False`):** manter a validação determinística de trechos na Pesquisa em produção (evitando ~10–15 s extras por rodada) e preservar o Juiz LLM ativo na Passagem 2 (cartões finais da Comunicação, RNF-02 e RNF-03).

## Justificativa e evidências

- O experimento de RAG próprio vs. alternativas mostrou que o pipeline próprio em `src/rag/` (índice vetorial `gemini-embedding-001` via OpenRouter com fallback léxico em produção) já atende o SLA e os critérios de fidelidade sem depender do framework `haystack-ai`.
- A separação em `src/orquestracao/` e a consolidação de `src/salas/repositorio.py` tornam explícita no código a fronteira entre orquestração LangGraph, agentes de domínio, persistência de salas e camada HTTP.
- Após a remoção do Haystack e refatoração de imports, toda a suíte offline seguiu passando integralmente (**1274 testes** em `tests/`), assim como o validador de arquitetura (`docs/arquitetura/checar.mjs`: 0 erros, 0 avisos).

## Riscos e limitações

- Branches ou PRs antigos abertos antes da refatoração podem exigir ajuste de imports de `src.agentes.<modulo_infra>` para `src.orquestracao.<modulo>` e de `src.state` para `src.salas.repositorio`.
- Caso no futuro se deseje auditar o parecer da Pesquisa com LLM em produção, basta reativar `juiz_parecer=True` no grafo sem reescrever o módulo `src/agentes/juiz.py`.

## Como vamos validar

- `pytest -q tests` com `ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false` passando 100%.
- `node docs/arquitetura/checar.mjs` com 0 erros e 0 avisos.
- `npm run typecheck && npm run build` no `frontend/` sem erros.
