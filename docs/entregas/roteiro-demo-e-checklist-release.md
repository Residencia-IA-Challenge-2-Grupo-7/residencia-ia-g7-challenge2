# Roteiro de Demonstração ao Vivo e Checklist de Release (Issue #139)

**Projeto:** Qual o Plano? — Orquestrador de Rolês DF (Grupo 7 · Challenge 2)  
**Produção (Azure Container Apps):** `https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io`  
**Observabilidade (Langfuse Cloud EU):** `https://cloud.langfuse.com/project/cmw59be2y01d8ad0jqbgsjut6`  
**Última validação de produção:** `10/12/2026` (commit `1758758`, via `GET /status`) — revalidar no dia da demo: o `versao` muda a cada merge na `main`

---

## 1. Validação do Deploy em Produção (Azure)

| Verificação | Endpoint / Recurso | Status (`10/12/2026`) |
| --- | --- | --- |
| Saúde da API | `GET /health` | `healthy` |
| Metadados de release | `GET /status` | `online` · `ambiente: producao` · `versao: 1758758…` |
| Persistência (Supabase) | `componentes.supabase_conectado` | `true` (PostgreSQL persistente) |
| LLM (OpenRouter) | `componentes.llm_openrouter_configurada` | `true` |
| Telemetria (Langfuse Cloud) | `componentes.langfuse_conectado` | `true` |
| Base curada do DF | `base_lugares` | `289 / 289` (`ok: true`) |

---

## 2. Checklist de Responsividade Mobile & Acessibilidade (WCAG 2.2 AA)

- [x] **Landmarks e Skip Link:** `<main id="conteudo-principal">` presente em todas as rotas (`AuthPage`, `HomePage`, `MeusDadosPage`, `VotacaoPage`, `ResultadoPage`, `ComoFuncionaPage`, `DemoPage`) + link *"Pular para o conteúdo principal"* visível ao foco por teclado.
- [x] **Títulos dinâmicos da SPA:** `document.title` atualizado automaticamente conforme a rota e o código da sala (WCAG 2.4.2).
- [x] **Navegação completa por teclado:** grade de horários (`ScheduleGrid`) operável via `Tab` + `Enter`/`Espaço`; abas de Resultado/Pós-Rolê com `ArrowLeft`/`ArrowRight`; modais nativos `<dialog>` com `Escape` e foco gerenciado.
- [x] **Semântica de formulários e grupos:** `autoComplete` em login/cadastro/perfil, `<label>` explícito no código de convidado, `aria-label` no link de convite, `role="group"` e `aria-pressed` nos chips de transporte.
- [x] **Alvos de toque e layout mobile:** `min-height: 38px–44px` em botões, chips e abas em telas `<= 720px` e dispositivos `pointer: coarse`, `flex-wrap` em barras de ação e modais para evitar overflow horizontal.
- [x] **Auditoria #139 (10/12):** Lighthouse em produção = **100/100/100** (acessibilidade, boas práticas, SEO) na tela inicial; varredura de alvos encontrou o botão "Mostrar" da senha com 20px — corrigido para o mínimo de 44×44px (`frontend/src/styles/theme.css`).

---

## 3. Roteiro da Demonstração ao Vivo (5 a 7 minutos)

### Preparação (5 min antes da apresentação)
1. Abrir 3 abas no navegador (modo janela limpa, zoom 100%):
   - **Aba 1 (Organizador):** URL de produção logada como organizador.
   - **Aba 2 (Convidado — janela anônima):** pronta para abrir o link `?sala=<CODIGO>` sem login.
   - **Aba 3 (Langfuse Cloud):** aberta no Dashboard **`Orquestrador de Roles - LLMOps`** e pronta para abrir *Sessions*.
2. Confirmar que `GET /health` retorna `healthy` (evita cold start durante a fala).

### Ato 1 — Criação da sala e entrada sem fricção (1 min)
- Na **Aba 1**, criar uma nova sala (ex.: *"Sexta da Residência"*), copiar o link de convite.
- Na **Aba 2 (anônima)**, abrir o link de convite e mostrar que o convidado entra direto sem precisar criar conta (e permanece na sala mesmo se der `F5`).

### Ato 2 — Preenchimento secreto e privacidade RNF-02 (1,5 min)
- Preencher orçamento individual, bairro de origem no DF, meio de transporte e horários na grade (destacar também a opção de voz/teclado).
- Confirmar os dados nos dois participantes.
- **Ponto-chave para enfatizar:** nenhum participante vê o teto financeiro ou o bairro de saída do outro — a privacidade é garantida no backend e auditada continuamente no Langfuse.

### Ato 3 — Orquestração multiagente e votação justa (1,5 min)
- Acionar a geração de sugestões e mostrar o progresso dos agentes em tempo real.
- Na tela de **Votação**, destacar os cartões públicos (faixa de preço do estabelecimento, justificativa sem vazamento de PII e critério de justiça *Menor Miséria*).
- Registrar votos nas duas abas e encerrar a votação.

### Ato 4 — Resultado fechado e Pós-Rolê com Pix (1 min)
- Mostrar o destino vencedor, resumo pronto para WhatsApp e download `.ics`.
- Clicar em **Finalizar rolê → Pós-Rolê**, lançar uma despesa com item compartilhado parcialmente (ex.: bebida apenas para parte do grupo) e mostrar o cálculo exato de centavos + **Pix copia e cola** individual.

### Ato 5 — Observabilidade LLMOps no Langfuse Cloud (1,5 min)
- Ir para a **Aba 3 (Langfuse Cloud)** e abrir a sessão `sala:<CODIGO>` recém-executada.
- Mostrar a árvore hierárquica `grafo_sala_multiagente → agentes → llm:* (generations)`.
- Destacar os números reais do piloto (10/12, conferidos na #202):
  - **Custo por sala:** US\$ 0,0104 na R1 (multiagente LangGraph) e US\$ 0,0089 na R2 (fallback ao motor de regras) — a geração do trace custa centavos; o custo médio em produção está em diagnóstico na #190.
  - **Zero vazamento de PII:** avaliador online LLM-as-a-Judge `privacidade_rnf02 = 1,0` nas duas rodadas.
  - **Arquitetura híbrida:** cálculo determinístico (horários, deslocamento, vetos) em código + LLM só onde há valor semântico; 0 erros de LLM nas duas rodadas.
  - **Dashboard executivo:** custo por modelo, tokens de entrada/saída, latência e scores automáticos.

---

## 4. Checklist do Vídeo Backup

Roteiro de gravação tomado a tomada, com texto de narração e registro, em
[`semana-07/roteiro-video-backup.md`](semana-07/roteiro-video-backup.md). Resumo do esperado:

- [ ] Resolução **1080p (1920×1080)**, 30 fps, áudio limpo e sem notificações na tela.
- [ ] Duração alvo entre **4 min 30 s e 6 min**.
- [ ] Mostrar URL de produção real no Azure (não `localhost`) e o trace real no Langfuse.
- [ ] Testar reprodução completa do arquivo final (vídeo + áudio) e compartilhar link/arquivo com toda a equipe.

Slides finais prontos em [`semana-07/slides.md`](semana-07/slides.md) (11 slides com nota de apresentador e fonte de cada número).
