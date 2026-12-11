# AGENTS.md — Residência IA UnB · Grupo 7 · Challenge 2

Instruções para qualquer agente de IA (Claude Code, Codex, Cursor, Copilot, Gemini…) e para as pessoas que trabalham neste repositório. Mantenha este arquivo curto e estável: o que muda toda hora vai em `STATUS.md`.

## O projeto

Programa de Residência em IA (Instituto Eldorado + UnB), metodologia CBL (Challenge Based Learning).

- **Big Idea:** Qualidade de Vida — *"Empoderando pessoas com IA para compreender melhor, decidir melhor e viver melhor."*
- **Desafio:** projetar e desenvolver uma solução baseada em IA que apoie a tomada de decisão em um contexto de qualidade de vida. O grupo define a própria Essential Question.
- **Restrições (valem para toda decisão):** entender o problema antes da solução · justificar decisões técnicas · explicitar riscos e limitações · validar com métricas objetivas · usar evidências confiáveis.
- Enunciado completo e roadmap de 7 semanas: [docs/desafio/challenge-2.md](docs/desafio/challenge-2.md)

## Comece por aqui (toda sessão)

1. Leia [STATUS.md](STATUS.md): semana atual, o que está em andamento e próximos passos.
2. Leia apenas os documentos relevantes para a tarefa (mapa abaixo). Não carregue tudo.
3. Antes de tomar uma decisão técnica relevante, confira [docs/decisoes/](docs/decisoes/) para não contradizer algo já decidido.

## Sessões simultâneas (worktrees)

Com mais de uma pessoa ou agente trabalhando no mesmo clone, **uma árvore de trabalho por branch/sessão** — nunca trocar de branch numa árvore com trabalho não commitado de outra sessão (o Git carrega as modificações para a branch errada ou bloqueia o switch). Para abrir outra árvore:

```bash
git worktree add ../residencia-ia-g7-challenge2-<slug> <branch>
```

Cada worktree tem índice e `HEAD` próprios (branches diferentes ao mesmo tempo, sem interferência); a lista de `stash` é compartilhada entre todas — não use `stash pop` numa árvore que não é a sua. A árvore principal continua em `residencia-ia-g7-challenge2/`; as demais ficam em pastas irmãs sufixadas pelo slug da branch.

## Mapa do repositório

| Caminho | Conteúdo |
|---|---|
| `STATUS.md` | Estado vivo do projeto: a fonte da verdade sobre o "agora" (consolidado 1×/semana; PRs não editam direto — ver `docs/status/`) |
| `docs/status/` | Fragmentos de status por sessão/PR (`AAAA-MM-DD-tema.md`), consolidados no `STATUS.md`; regras em `docs/status/README.md` |
| `docs/desafio/` | Enunciado do Challenge 2 (PDF original + versão em Markdown) |
| `docs/produto/` | Visão do produto escolhido (Orquestrador de Rolês) e requisitos do MVP |
| `docs/decisoes/` | ADRs: decisões técnicas e suas justificativas; críticas e respostas em `revisoes/` |
| `docs/dados/` | Esquema da base de lugares e regras de curadoria e validação em 2 fatores (ADR 0008) |
| `docs/arquitetura/` | Mapa navegável da arquitetura (HTML único), publicado num repositório público à parte; guia de edição no `AGENTS.md` da pasta |
| `docs/entregas/` | Entregáveis semanais (relatórios .docx) e o plano de cada um, uma pasta por semana |
| `docs/semanas/` | Registro semanal alinhado ao roadmap (alimenta o relatório final) |
| `docs/experimentos/` | Relatos de experimentos (o que foi medido, resultados, impactos), um por data e tema (`AAAA-MM-DD-tema.md`) |
| `docs/atas/` | Atas das reuniões do grupo, uma por data (`AAAA-MM-DD.md`) |
| `GUIA_OFICIAL_PROJETO.md` | Marco histórico do grupo (10/11, Semana 3): definição inicial do app e das 4 telas; evoluções posteriores vivem em `README.md`, `STATUS.md` e `docs/decisoes/` |
| `requirements-docs.txt` | Dependências só de documentação (`mkdocs-material>=9.5,<10`), instaladas pelo workflow `docs.yaml` para gerar/validar o site MkDocs; separado do `requirements.txt` de runtime/testes |
| `data/` | Base curada 2FA de 289 lugares (`banco_aprovado_2fa.json`), vetores 3.072d (`banco_vetorial_embeddings.json`), 79 equipamentos públicos oficiais do DF (`base_aberta/lugares_oficiais_df.json` — GDF/SECEC/IBRAM/SETUR, `fonte_tipo` ibram 28 + secec 22 + gdf 15 + setur 14; 368 locais em runtime), `regioes_df_gps.json`, golden dataset e cenários multiagente; `data/raw/` e `data/processed/` ficam fora do git |
| `src/agentes/` | Agentes especialistas e prompts (`pessoal`, `pesquisa`, `logistica`, `validacao`, `comunicacao`, `juiz`) |
| `src/orquestracao/` | Grafo LangGraph (`grafo.py`), `estado.py`, `contratos.py` (`Cofre` privado `RNF-02`), `ferramentas.py`, `llm.py` e `cenarios.py` |
| `src/logistica/` | Cálculo determinístico de distância, tempo e transporte nas 35 RAs do DF e regra da Menor Miséria (ADR 0013) |
| `src/rag/`, `src/telemetria/` | Coleta 2FA, busca léxica (`busca_lexica.py`) e vetorial (`busca_vetorial.py`), guardrails, logs sem PII (`logs_seguros.py`), métricas SLIs/SLOs (`metricas_operacionais.py`) e Langfuse (`langfuse_agentes.py`) |
| `src/interpretador/` | Os 4 campos da Tela 2 (`campos.py`, ADR 0009) e o interpretador de mensagens livres (ADR 0007), com o contrato da busca em `contrato.py` |
| `src/main.py`, `src/rate_limit.py` | API FastAPI (SPA React, rotas `/api/salas`, `/api/auth`, `/api/voz`, RAG, comparativo, `/health`, `/status` e `/metrics` com A/B + SLIs/SLOs + juiz) e limitador de taxa |
| `src/auth/` | Cadastro, login, perfil e histórico de salas da conta (`/api/auth`); regras no `rotas.py`, armazenamento no `repositorio.py` (ADR 0019) |
| `src/db/` | Banco (Supabase/PostgreSQL, SQLite nos testes): `schema.sql`, cliente e repositórios de salas, contas, despesas, `usuario_log_pessoal` e métricas |
| `src/financas/` | Orçamento sigiloso, divisão da conta do pós-rolê e código Pix (BR Code), sem LLM; detalhes no `README.md` da pasta |
| `src/salas/` | Salas (`participantes_esperados`, geração automática ao completar, sair/remover/apagar #216), cruzamento de horários, cartões (fonte verificável `fonte_url`/`tiktok_url` #221), votação (`votou`/estágios #217), pós-rolê (`despesas`/Pix + feedback pessoal na Etapa 5), experimento A/B e `repositorio.py`; rotas em `/api/salas` |
| `src/voz/` | Voz no campo de horários da Tela 2 (ADR 0017, aceita): transcrição Whisper sem retenção (ZDR), rota com consentimento e cotas, medição; botão integrado em `frontend/`. Regras no `README.md` da pasta |
| `frontend/` | Interface definitiva do aplicativo em React 19 + TypeScript + Vite (ADR 0018), compilada no container e servida pelo FastAPI na raiz `/` |
| `infra/` | Infraestrutura como código reproduzível do Azure Container App (`azure-containerapp.yaml`, `provisionar_azure.sh` e `README.md`, ADR 0021) |
| `.github/workflows/monitorar-producao.yaml` | Monitoramento LLMOps de produção (`/health`, `/status` e `/metrics` via `scripts/checar_producao.py`, a cada 2h no horário ativo de Brasília + disparo manual, com alerta em issue `alerta:producao`/Discord); 1 dos 8 workflows versionados em `.github/workflows/` |
| `scripts/` | Automações de LLMOps/dados, retreino RAG (`atualizar_e_validar_indice.py`), monitoramento (`checar_producao.py`), carga no Supabase, medição de SLA, gerador SVG (`gerar_grafo_multiagente_svg.py`) e demos (`demo_multiagente.py`, `demo_multimodal.py`) |
| `eval/` | Conjuntos de teste com gabarito (50 frases, 57 frases coloquiais de horários falados, 83 falas de voz: 83 linhas em `voz/falas.jsonl`, 60 textos não-vazios distintos), detector de drift (`checar_drift.py`, `baseline_drift.json`), revalidação (`revalidar_base_expandida.py`), scripts de piloto (`coletar_langfuse_validacao.py`, `consolidar_validacao.py`) e resultados |
| `tests/` | Suíte automatizada (`ROLES_REPOSITORIO=memoria OFFLINE=1 LANGFUSE_TRACING_ENABLED=false pytest -q tests`; o `conftest.py` ajusta o caminho) |
| `docs/pesquisa/` | Instrumentos de pesquisa com usuários (questionários, roteiros de entrevista) e o script que gera o Google Forms |

Atualize esta tabela ao criar pastas novas (ex.: `src/`, `data/`, `notebooks/`, `eval/`).

## Convenções

- Documentação em português; código e identificadores podem ser em inglês.
- Commits no padrão do [CONTRIBUTING.md](CONTRIBUTING.md): `tipo(escopo): descrição no imperativo e em minúsculas`, com os tipos `feat`, `fix`, `docs`, `ci`, `refactor`, `test` e `chore` (ex.: `feat(agentes): ...`; experimentos: `docs(experimentos): ...`).
- Nunca commitar segredos (`.env`, chaves de API) nem dados pessoais. O tema envolve dados de qualidade de vida/saúde: trate LGPD como requisito.
- Datasets e índices vetoriais grandes ficam fora do git (ver `.gitignore`); registre a origem e como reproduzi-los na documentação.
- Prefira linkar a duplicar: um fato vive em um lugar só.

## Ao terminar uma sessão

1. **Não edite o `STATUS.md` direto num PR de feature** (era a fonte de conflito de merge em todo PR): crie um fragmento em `docs/status/AAAA-MM-DD-<tema>.md` com o que mudou, o que ficou pendente e os próximos passos. O `STATUS.md` é consolidado 1×/semana a partir dos fragmentos (ver `docs/status/README.md`); o `.gitattributes` com `merge=union` é só a rede de segurança.
2. Tomou uma decisão técnica? Crie um ADR em `docs/decisoes/` a partir de `0000-template.md`.
3. Registre o progresso relevante em `docs/semanas/semana-NN.md`.
4. Mudou algo que aparece no mapa da arquitetura (decisão, componente, fluxo, situação de algo planejado)? Atualize `docs/arquitetura/index.html` seguindo [docs/arquitetura/AGENTS.md](docs/arquitetura/AGENTS.md).
