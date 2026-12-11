# Observação do fallback multiagente pós-#244 — janela somente-leitura (#223, Lote 2)

- **Status:** diagnóstico/janela de observação, **somente leitura**; nenhum código de produto, mutação em produção/Langfuse/banco ou segredo envolvido. Referencia #223 (`Refs`, não fecha: causa-raiz/correção são Lote 3).
- **Issues/PRs relacionados:** #223 (alerta `slo_fallback_multiagente`) · #244/`13783c0` em `main` (correção da contagem `fallback_por_causa` e trace mínimo do motor de regras, via #215).
- **Pergunta:** com a correção da causa já em produção, o que os agregados públicos atuais permitem afirmar sobre a causa dominante do fallback — e o que ainda é ruído da janela legada pré-#244?

## Veredito

**Causa dominante: não identificável neste snapshot.** A coleta atual (17:47Z) tem **zero gerações novas em relação ao registro anterior (~17:00Z, pré-merge do #244)**: os mesmos 45 totais / 20 multiagente / 25 fallback. Logo **zero fallbacks pós-#244 foram observados** entre os dois snapshots — todo o `outra=25` é compatível com o déficit legado hidratado (25×0/0/0 → `outra=25`), e `erro_grafo=0`/`sem_lugar_viavel=0` **não provam ausência dessas causas**: provam apenas que nenhum fallback novo categorizado entrou na janela desde o baseline anterior. O alerta segue aberto (55,6% > 30%) sobre a janela cumulativa legada; se a taxa pós-#244 já caiu, o cumulativo só sai do alerta por diluição (ver §Conclusão).

## Método (o que foi feito — e o que não foi)

- Somente GETs públicos ao endpoint já registrado no corpo da #223: `/health` (17:47:27–17:47:29Z), `/status` (17:47:29–17:47:31Z) e `/metrics` (17:47:31.242158Z–17:47:33.495557Z; payload traz `atualizado_em=2026-12-11T17:47:33.321655+00:00`). Nenhum POST, nenhuma credencial, nenhuma consulta ao Langfuse (workspace externo — export fica para o Lote 3, §Conclusão).
- Código cruzado em `origin/main` @ `72ff6c1` (confirmado com `git fetch origin --prune`).
- Os snapshots A e B abaixo são **registros anteriores** (corpo da #223; comentários de auditoria/plano de lotes na própria issue), citados como fonte histórica — não são medições desta sessão. Só o snapshot C é medição desta sessão.

## Snapshots comparados

| Indicador | A — corpo da #223 (09:39:08Z) | B — registro ~17:00Z (comentários 16:36Z/17:03Z) | C — esta coleta (17:47:33Z) |
|---|---|---|---|
| Versão (`/status`/fonte) | `a704bb8` | `64ca60e` (citado no comentário das 17:03Z) | `72ff6c1` (inclui #244 `13783c0`, merge 17:30:30Z) |
| `janela_desde` / `janela_duracao_s` / `uptime_s` | `2026-12-10T18:27:29.469913Z` / 54.698,87 / 6,58 | mesma janela (persistida) | mesma janela / 84.003,85 (~23,3 h) / 127,92 |
| Gerações (total/tentativas) | 31 | 45 | 45 |
| Multiagente / fallback / direto | 14* / 17* / — | 20* / 25 / — | 20 / 25 / 0 |
| `taxa_fallback_multiagente` | 0,5484 (54,8%) | 0,5556 (55,6%), limite 0,30 | 0,5556 (55,6%), limite 0,30 |
| `fallback_por_causa` (erro/sem/outra) | não consta no corpo | zerado com 25 fallbacks (0/0/0, comentário 17:03Z) | 0 / 0 / 25 |
| Latência geração p50/p95 (ms, n) | 198,89 / 5.690,45 (31) | — | 199,07 / 4.973,2 (45) |
| `taxa_zero_sugestoes` / `fallback_sem_cartoes` | 0,0 | — | 0,0 (0/45) / 0 |
| Custo total/diário (USD) | 0,006486 / 0,006486 | — | 0,006686 / 0,006686 (médio/geração 0,000149) |
| `taxa_erro_5xx` (amostras) | 0,0467 (942) | — | 0,0331 (1.993) |
| Vetos agente 3 (taxa / total / amostras) | 1,5792 / 818 / 518 | — | 1,6032 / 1.196 / 746 |
| Juiz: avaliações / erros / pulados | 0 / 0 / — | 0 (campos presentes, zerados) | 0 / 0 / 0 |
| Alertas | `slo_fallback_multiagente` (alta) | idem (auditoria 16:36Z) | único alerta: `slo_fallback_multiagente` (alta, avaliado, 45 amostras ≥ mín. 5) |

\* Derivado aritmeticamente da taxa arredondada × amostras (17/31 = 0,5484; 45−25 = 20) — única derivação numérica dos snapshots históricos, sinalizada como tal.

**Agregados completos de C (contexto):** `/health` healthy (LLM configurada, Langfuse/Supabase conectados, base 274/274); HTTP 1.993 requisições (2xx 1.670, 4xx 229, 5xx 66, outros 28; latência p50/p95 572,88/674,56 ms, 269 amostras); geração com 3+ cartões 0/45; RAG 252 buscas (vetorial_ok 9, fallback_lexico 0, lexica_direta 243); vetos por motivo — restrição 408, orçamento 347, deslocamento 343, horário 96, outro 2, juiz_parecer 0; juiz por tipo/motivo de pulo: tudo 0 (SLO `slo_erro_juiz` não avaliável, 0 < 5 amostras — coerente com juiz desligado por padrão); experimento A/B desligado, variantes zeradas.

## Legado × pós-#244: o que é derivável e o que não é

**Não derivável dos campos da janela:** `janela_desde`/`janela_duracao_s` são o início da janela persistida (10/12 18:27Z), não do deploy; `uptime_s=127,92` só diz que o processo atual subiu ~17:45:25Z (derivado: 17:47:33 − 128 s) — nenhum campo carimba geração ou causa no tempo. Não existe no payload público um contador "desde o deploy". O merge do #244 é `13783c0` em 2026-12-11T17:30:30Z, e C roda `72ff6c1` (merge 17:42:43Z): o código corrigido estava certamente vivo em C, mas o **instante exato do deploy não consta no payload**.

**Derivável por diferença entre snapshots (B → C):** totais idênticos (45/20/25 → 45/20/25) ⇒ **Δgerações = 0, Δfallbacks = 0** entre ~17:00Z (pré-merge do #244) e 17:47Z. Como B antecede o merge, o intervalo cobre a virada do deploy: **nenhum fallback pós-#244 foi contado até C**. Já A → B teve +14 gerações (+8 fallback, +6 multiagente, derivado) — temperatura pré-#244, não sinal novo.

**Bounds honestos sobre `fallback_por_causa` em C (0/0/25):**

- `outra=25` é exatamente o fechamento por hidratação da janela legada (`metricas_operacionais.py:354-359`: déficit `fallback_regras − Σcausas` vai para `outra`, sem inventar causa retroativa). Não interpretar como "25 fallbacks novos sem causa".
- `erro_grafo=0` e `sem_lugar_viavel=0` são **esperados** neste ponto: sem fallback novo, nada há para incrementar. Não são evidência de que essas causas não ocorram em produção.
- A prova de causa real pós-fix será, em snapshot futuro, `erro_grafo + sem_lugar_viavel > 0` **acima do baseline C (0)** — a janela legada só sabe produzir `outra` na hidratação (contexto do merge #244: 25×0/0/0 → `outra=25`; comentário 17:03Z na #223). Genericamente, `outra` futuro mistura legado + eventuais causas fora do conjunto fechado; pelo caminho atual do gerenciador (§abaixo) fallback novo sempre nasce `erro_grafo`/`sem_lugar_viavel`, então Δ dessas duas é o sinal limpo a observar (sempre por diferença vs. C).

## Cruzamento com o código atual (`origin/main` @ `72ff6c1`)

Onde a causa é decidida — `src/salas/gerenciador_salas.py`:

- **Motor direto não é fallback:** com `ROLES_USAR_MULTIAGENTE=0/false/off/...` (`_flag_multiagente_ativa`, linhas 445–451; `_deve_usar_multiagente`, 475–476), o ramo `elif not usar_grafo` (944–949) roda só o motor de regras, `houve_fallback` segue `False`, `causa_fallback=None` e o span é `motor_regras_direto`/`motor_direto`. Em `registrar_geracao_sugestoes` isso conta como `regras_direto`, nunca como fallback. Em C, `motor_regras_direto=0`: a flag não estava desligada nas gerações contadas.
- **Decisão da causa (linha ~1024):** se o grafo foi tentado e terminou sem sugestões (`if not sugestoes`), `causa_fallback = "erro_grafo" if erro_grafo is not None else "sem_lugar_viavel"` — exceção capturada de `executar(...)` (971–978) ⇒ `erro_grafo`; grafo rodou sem <i>capturar exceção</i> mas sem fechar cartões mínimos ⇒ `sem_lugar_viavel`. O span do motor passa a `motor_regras_fallback` com esse motivo (1026) e é emitido junto ao registro em `/metrics` (1063–1079).
- **Contagem (`src/telemetria/metricas_operacionais.py:631-664`):** `houve_fallback` implica tentativa do multiagente (correção do "25×0/0/0"); causa fora de `CAUSAS_FALLBACK` cai em `outra` (conjunto fechado, nenhum texto livre no `/metrics`).
- **Trace mínimo (`src/telemetria/langfuse_agentes.py:408-463`):** spans `motor_regras_fallback`/`motor_regras_direto` com motivo de conjunto fechado, nº de cartões, latência e custo 0.0; `input`/`output` = `None` (só agregados, RNF-02). Consultá-los exige o workspace Langfuse — fora do alcance somente-leitura desta sessão e **não tentado com credencial alguma**.

**Por que os vetos altos (1,6032; 1.196/746) são só sugestivos:** o contador de vetos do agente 3 acumula todas as gerações da janela (746 avaliações para 45 gerações), incluindo as 20 que o multiagente resolveu sozinho — filtrar candidatos é o trabalho normal do agente, não evidência de colapso. É compatível com `sem_lugar_viavel` (grafo roda e veta até não sobrar lugar), mas também ocorre em sucessos (muitos vetos até fechar 3–4 cartões) e não distingue, no agregado público, geração-com-fallback de geração-com-sucesso nem erro no meio do grafo (que pode truncar vetos). Sem ligação geração→causa no payload, veto alto não elege causa dominante.

## Conclusão operacional

### (a) Causa dominante já identificável?

**Não.** Motivo único e suficiente: **Δfallbacks pós-#244 observados = 0** (B→C invariante). Não há um único evento `erro_grafo`/`sem_lugar_viavel` novo contado para dividir; `outra=25` é artefato de hidratação da janela legada, explicitamente não interpretável como causa. Afirmar qualquer dominante agora seria inventar evidência que o payload não contém.

### (b) Quanto falta observar — janela mínima e o que coletar

Baseline congelado de C para toda diferença futura: **total 45 · multiagente 20 · fallback 25 · direto 0 · erro_grafo 0 · sem_lugar_viavel 0 · outra 25**.

Critério de parada recomendado (Lote 3): observar até **Δfallbacks categorizados (erro+sem) ≥ 20** e **Δtentativas ≥ 40**, re-coletando só GET `/metrics` (diferença vs. baseline acima); só afirmar "causa dominante" quando a divisão for conclusiva nesse volume (p. ex. ≥15/20 na mesma causa, ou ≥21/30 — limite inferior do IC95 de Wilson acima de 50%). Split perto de 50/50 aos 20 eventos ⇒ estender até 30. Em ordem de grandeza: ao ritmo histórico A→B (~14 gerações em ~7,3 h ≈ 2/h, tráfego intermitente de auditoria/piloto — não é previsão), 20 fallbacks novos esperados a ~55% de taxa ⇒ ~36 tentativas (≈18 h de tráfego naquele ritmo); a 30% ⇒ ~67 tentativas. Se o tráfego parar, o prazo é calendário, não amostra — registrar Δt junto de cada snapshot.

Caminho mais rápido (paralelo): **export do workspace Langfuse** feito pelo dono do workspace, filtrando spans `motor_regras_fallback` com timestamp ≥ 2026-12-11T17:30:30Z (merge do #244) e contando o metadado `motivo` — os spans só existem pós-fix e já nascem separados por causa, sem depender de diluição da janela. Segue a regra de parada acima (contagem de spans ≠ afirmação antes do volume mínimo).

### (c) Risco de o alerta seguir aberto

É **misto — breach real na janela legada, artefato de leitura no cumulativo**: os 25 fallbacks aconteceram (a correção do #244 era de atribuição de causa, não do total), e 25/45 (IC95 ≈ 41%–69%) está acima dos 30% mesmo descontada a imprecisão — naquela janela e naquele tráfego (composição não identificada no agregado: piloto/auditoria podem não representar uso orgânico). Mas, a partir de C, o cumulativo **não se auto-corrige rápido**: para voltar a ≤30% sem nenhum fallback novo são precisos **+39 sucessos multiagente** (25/84 = 29,8%); com +5 fallbacks novos, +50 sucessos; com +10, +62. Ou seja, o alerta pode persistir por pura inércia da janela mesmo se a taxa pós-fix já estiver ≤30% — e persistência longa gera fadiga de alerta e mascara uma recaída real. Impacto ao usuário, porém, está mitigado no dado: fallback devolve sugestões (`zero_sugestoes` 0/45, `fallback_sem_cartoes` 0) pelo motor determinístico com as mesmas travas; os outros SLOs estão verdes (`erro_5xx` 3,31% < 5%, latência/custo folgados). Risco principal = observabilidade (SLO que não distingue legado de presente), não indisponibilidade.

## Próximo passo concreto (Lote 3)

1. Re-coletar `/metrics` em janelas sucessivas e aplicar a diferença vs. baseline C até o critério de parada de (b); em paralelo, pedir ao workspace Langfuse o export de `motor_regras_fallback` pós-17:30:30Z contado por `motivo`.
2. Com o split observado, atacar a causa certa — são correções diferentes: `erro_grafo` ⇒ exceção/timeout/provedor no grafo; `sem_lugar_viavel` ⇒ travas/base/cobertura (e aí os vetos por motivo fecham o diagnóstico).
3. Deliberar no Lote 3 o destino da janela cumulativa (reset/segmentação pós-deploy da correção de contagem), para o SLO voltar a medir o presente — decisão de produto/métrica, fora do escopo somente-leitura deste lote.

## Limitações

- Um único snapshot novo (C) mais dois registros históricos citados; B é "registro anterior" (comentários na #223), não re-medição desta sessão, e A não traz `fallback_por_causa` nem o recorte direto.
- Payload público sem timestamps por geração/causa e sem origem do tráfego: não separa sala real de auditoria/piloto, nem carimba o instante do deploy (só merge e `uptime` derivado).
- Langfuse não consultado (exige workspace): os spans `motor_regras_fallback` pós-fix, se existirem, não foram vistos por este lote.
- Custos/latências são agregados da janela inteira (legado + presente misturados), úteis só como diferença futura vs. C.

## Como reproduzir

```bash
curl -s https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/health
curl -s https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/status
curl -s https://orquestrador-roles.livelymushroom-c97826bd.northcentralus.azurecontainerapps.io/metrics
# anotar data/hora UTC exata da coleta e o campo atualizado_em do payload;
# comparar geracao_sugestoes (total/multiagente/fallback_regras/fallback_por_causa) com o baseline C acima
```
