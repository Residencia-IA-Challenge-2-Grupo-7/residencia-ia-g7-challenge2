# Experimento de 08/12: Suíte E2E, Auditoria RNF-02 e SLA Multiagente (RNF-14)

**Executado em:** 2026-12-08T15:57:33 · **Modo:** `openrouter_real` · **Modelos:** `deepseek/deepseek-v4.1-flash-1017` (agentes) e `z-ai/glm-5.3-flash` (juiz)

## 1. Resumo de Latência Ponta a Ponta (RNF-14 <= 60 s)

| Métrica | Valor | Meta RNF-14 | Status |
|---|---:|---:|---|
| Rodadas executadas | 5 | >= 5 (produção) | Registrado |
| Mínimo | 33.578 s | <= 60.0 s | PASS |
| **p50 (mediana)** | **39.158 s** | <= 60.0 s | PASS |
| **p90** | **44.911 s** | <= 60.0 s | PASS |
| Máximo | 45.070 s | <= 60.0 s | PASS |
| Média | 40.214 s | <= 60.0 s | PASS |

## 2. Detalhamento por Rodada

| Rodada | Latência | Motor | Chamadas LLM (falhas) | Tokens | Custo (US$) | Cartões (fontes) | RNF-02 | RNF-14 |
|---:|---:|---|---:|---:|---:|---|---|---|
| 1 | 38.591 s | `multiagente_langgraph` | 4 (0) | 14807 | 0.002245 | 3 (ibram, secec) | 0 vazamentos | PASS |
| 2 | 45.070 s | `multiagente_langgraph` | 6 (0) | 23674 | 0.003106 | 4 (ibram, secec, tiktok) | 0 vazamentos | PASS |
| 3 | 39.158 s | `multiagente_langgraph` | 4 (0) | 14223 | 0.001984 | 3 (ibram, secec) | 0 vazamentos | PASS |
| 4 | 33.578 s | `multiagente_langgraph` | 4 (0) | 15039 | 0.002358 | 3 (ibram, secec) | 0 vazamentos | PASS |
| 5 | 44.672 s | `multiagente_langgraph` | 4 (0) | 14471 | 0.002061 | 3 (ibram, secec) | 0 vazamentos | PASS |

### Breakdown Médio por Nó do Grafo

| Nó do Grafo | Tempo médio | Participação |
|---|---:|---:|
| `no_validacao_textos` | 23.658 s | 58.8% |
| `no_pesquisa` | 13.180 s | 32.8% |
| `no_comunicacao` | 2.859 s | 7.1% |
| `no_pessoal` | 0.072 s | 0.2% |
| `no_consolidar_grupo` | 0.027 s | 0.1% |
| `no_logistica` | 0.017 s | 0.0% |
| `no_finalizar` | 0.006 s | 0.0% |
| `no_validacao` | 0.004 s | 0.0% |

### Otimização de SLA Aplicada (Antes × Depois)

| Execução na OpenRouter | p50 | p90 | Máximo | Meta RNF-14 |
|---|---:|---:|---:|---|
| Baseline inicial (juiz sem orçamento/truncamento + busca sequencial) | 57.327 s | 81.651 s | 92.086 s | FAIL (p90 > 60 s) |
| Otimizado (orçamento SLA 54 s, 1 tentativa no juiz, truncamento 400 chars, prompt conciso e pesquisa vetorial paralela) | 39.158 s | 44.911 s | 45.070 s | PASS |

## 3. Cobertura E2E e Hardening RNF-02 (Issue #135)

- **Suíte E2E (`tests/test_e2e_jornada_completa.py`):** cobre Cadastro/Login (`POST /api/auth/cadastro`, `/login`, `/me`), criação e vínculo de sala (`POST /api/salas`, `POST /api/auth/salas`), entrada de 3 participantes (2 em texto + 1 via `POST /api/salas/{codigo}/voz/horarios` mockada com consentimento LGPD), geração multiagente integrando RAG curado + base aberta oficial, votação múltipla e fechamento (manual e automático), Pós-Rolê (`/despesas`, rateio em `Decimal`/`Fraction`, `/pix` BR Code CRC16, baixa individual) e persistência real em SQLite sobrevivendo a reinício do servidor.
- **Hardening RNF-02 aplicado:**
  - `src/agentes/pessoal.py` (`sanitizar_pedido`): filtro único pré-compilado com fronteira de palavra removendo apelidos de RAs (mesmo com pontuação colada), siglas de quadras do DF (`_QUADRAS`), termos pessoais de restrição alimentar/acessibilidade e frases de aperto financeiro antes de enviar o perfil anônimo à Pesquisa;
  - `src/salas/sugestoes.py` (`_explicacao`) e `src/orquestracao/grafo.py` (`no_finalizar`): substituída a listagem explícita da restrição faltante por aviso neutro de grupo, evitando inferência de restrição privada nos cartões públicos;
  - `src/agentes/validacao.py` (`varrer_cartao`): bloqueio explícito de atribuição de restrição privada a indivíduos nos textos da Comunicação;
  - `src/db/supabase_client.py`: eliminação de consultas N+1 em `participante_janelas` usando `JOIN` único em `listar_participantes_sala` e `RepositorioSupabase._obter_sem_trava`.

## 4. Como Reproduzir

```bash
PYTHONPATH=. pytest -v tests/test_e2e_jornada_completa.py
PYTHONPATH=. python scripts/medir_sla_multiagente.py --rodadas 5
```
