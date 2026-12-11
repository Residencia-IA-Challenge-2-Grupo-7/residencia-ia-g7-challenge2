# src/agentes — Agentes Especialistas e Juiz

Agentes especialistas e prompts do fluxo multiagente ([ADR 0016](../../docs/decisoes/0016-estrutura-dos-agentes.md)).
A camada de orquestração do grafo, estado compartilhado, contratos, `Cofre`, ferramentas e cliente LLM fica separada em [src/orquestracao/](../orquestracao/README.md).

| Arquivo | Agente ou papel | LLM? |
|---|---|---|
| `pessoal.py` | **0. Agente Pessoal** (um por membro, issue #65): `executar_agente_pessoal(campos)` devolve os 4 canais (orçamento, restrições, preferências públicas, logística); log pessoal antes do rolê e `depois_do_role` (pós-rolê, Issue #183) | só depois do rolê |
| `pesquisa.py` | **1. Pesquisa** (issue #70): `executar_agente_pesquisa(perfil_grupo, feedback_validacao)` planeja até 3 consultas, chama `buscar_lugares_rag` / `ferramentas` e escolhe 8 a 10 candidatos com `trecho_citado` conferido | sim (DeepSeek V4.1 Flash) |
| `logistica.py` | **2. Logística e Justiça** (issue #67): `executar_agente_logistica` mede o trajeto de cada um, aplica a Menor Miséria ([ADR 0013](../../docs/decisoes/0013-deslocamento-e-menor-miseria.md)) e ordena; `gerar_parecer` escreve o parecer sem apontar ninguém | não (determinístico) |
| `validacao.py` | **3. Validação** (issue #68 e #71): `validar_candidatos_regras` faz os vetos em código (orçamento, horário e restrições; deslocamento não veta, ADR 0030); `selecionar_cartoes` e a varredura de vazamento (`varrer_cartao`, `verificar_cartoes`) ficam no fim do arquivo | não (determinístico) |
| `comunicacao.py` | **4. Comunicação** (issue #69 e #130): `montar_fatos`, `escrever`, `texto_reserva`, `texto_conforme_regras` e esquema `CartaoSugestaoValidado` | sim (DeepSeek V4.1 Flash) |
| `juiz.py` | **Juiz LLM em 2 passagens** (issue #72, [ADR 0014](../../docs/decisoes/0014-juiz-glm-5.3-flash.md)): Passagem 1 (`julgar_parecer_pesquisa`, desligada por padrão em produção via `juiz_parecer=False`) e Passagem 2 (`julgar_cartoes_comunicacao`, sempre ativa), com fallback em regras | GLM 5.3 Flash |
| `prompts/*.md` | Prompts de sistema dos agentes e do juiz, versionados no topo ([PROMPTS_AGENTES.md](../../docs/entregas/semana-04/PROMPTS_AGENTES.md)) | — |
