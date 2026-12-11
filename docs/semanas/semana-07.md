# Semana 7 — Testes e refinamento: relatório final e apresentação (preparação)

**Entregável:** relatório final + apresentação. Este registro cobre a preparação documental de 11/12/2026 (issue #138, Lote 3); o PDF final em ABNT e os slides finais só fecham na onda final, com os números de #188/#223 — ver [estrutura do relatório](../entregas/semana-07/relatorio-final-estrutura.md).

Registro consolidado em 11/12/2026 a partir dos 27 fragmentos de `docs/status/` (10–11/12), do `git log` da `main` e do estado vivo público (`GET /status`).

## Registro

- 2026-12-11: merges da manhã/tarde na `main` (ordem do log): fechamento de escopo/requisitos v1.0 (#198, PR #205 `321920e`), rendimento de cartões (#189, PR #208 `4b1baf0`), ambiente e credenciais (#195, PR #213 `64ca60e`), sair/remover/apagar sala (#216, PR #236 `760b3e0`), estágios/`votou` por participante (#217, PR #230 `6bed11a`), participantes esperados visível (#218, PR #229 `5836cbb`), modal de confirmação de voto (#220, PR #227 `ffc05d2`), “Checar lugar” só com fonte verificável (#221, PR #235 `79c696b`), contador de pulos do Juiz (#225, PR #231 `51c984b`), RLS do pós-rolê (#194, PR #233 `aa78e02`), inventário pós-auditoria (#226, PR #228 `4680286`) e os passos ao vivo de `secretRef` (#209, PR #234 `46b201c`) e de alinhamento IaC/probes (#224, PR #232 `59d42c7`).
- 2026-12-11 (Lote 1): guarda `hostaddr=` (#239, PR #240 `f0c9f8f`), rate-limit no cadastro (#238, PR #241 `849aae1`), telemetria Langfuse (#215, PR #244 `13783c0`), pequenos erros de docs (#237, PR #243 `86da7c1`), expurgo de expirados (#171, PR #242 `ac0a50f`) e polling com aba oculta/backoff (#196, PR #245 `72ff6c1`).
- 2026-12-11 (expurgo #171/#242): 15 eventos expirados removidos pelo pipeline (ADR 0022) — base curada **289 → 274**, `golden_13` removido do golden (20 → 19 casos), baselines recalculadas, paridade 274×274 e `checar_drift` com **0 alertas (0,0%)**. Runtime atual: **274 + 79 oficiais = 353 locais**; a base oficial inclui SETUR (14 de 79; ibram 28, secec 22, gdf 15).
- 2026-12-11 (Lote 2): mascote Brasília 3D/QP (PR #222 `81c72c9`), observação somente-leitura do fallback pós-#244 (#223, PR #246 `c5ced2c`), perfil de custo por etapa (#190, PR #247 `2a0553c`), resumo de privacidade nas Telas 2/3 e botão de voz de 44px (#197, PR #248 `f3489f6`) e re-medição da fidelidade (#188, PR #249 `0063273`).
- 2026-12-11 (medições finais ainda abertas): a re-medição da fidelidade (#188) encontrou **amostra insuficiente** para provar a meta ≥ 0,90 (0/31 cartões com `evidencia` nas raízes de 09–11/12); a observação do fallback (#223) não identificou a causa dominante (janela legada 45 gerações/20 multiagente/25 fallback, causas 0/0/25, Δ=0 pós-#244). Ambos ficam como **[PENDENTE re-medição]** para a onda final — nenhum número deles entra como fechado em slides ou relatório.
- 2026-12-11 (estado vivo): `origin/main` em `0063273`; `GET /status` público conferido nesta consolidação responde `versao=006327370d3f71e3a0864729c6297c0e004e70a1`, `/health` `healthy` e `base_lugares.total=274` (`ok=true`).
- 2026-12-11 (Lote 3 parcial, esta issue #138): consolidação dos fragmentos no `STATUS.md`, criação desta semana e da semana 06, correções factuais na matriz de requisitos (RF-04, RF-16, RF-25, RF-45), refresh factual dos slides da semana 07 (sem números finais pendentes) e mapa seção ABNT → fonte → dado faltante em [`relatorio-final-estrutura.md`](../entregas/semana-07/relatorio-final-estrutura.md). Nenhum LaTeX/PDF gerado neste lote.

## Decisões da semana

- [ADR 0027](../decisoes/0027-rls-usuario-log-pessoal-e-opt-in-granular.md): RLS explícito em `usuario_log_pessoal` e opt-in granular no pós-rolê (#194).
- [ADR 0028](../decisoes/0028-sair-remover-e-apagar-sala.md): sair, remover participante e apagar sala — descarte em votação, bloqueios 409 e limpeza de vínculos (#216).
- [ADR 0029](../decisoes/0029-ambiente-e-credenciais-de-conta.md): trava de banco remoto fora de produção e credenciais no baseline OWASP (#195).

## Aprendizados e dúvidas

- Medir depois de corrigir o instrumento importa tanto quanto medir o produto: em #188 os cartões já eram fiéis, mas o avaliador não enxergava a evidência; em #223 o contador legado escondia a causa. Número final exige re-medição com o instrumento corrigido.
- Higiene de base é contínua: o expurgo via pipeline (gate + rollback) substituiu a faxina manual e ainda assim o cron precisa deliberar a remoção automática de expirados em texto (PR separado, #171).
- A tensão do RF-45 continua aberta como decisão de produto: mostrar etapa/`votou` por nome destrava a coordenação do grupo, mas pode pressionar quem ainda não respondeu — o estado implementado está documentado; a escolha final é do grupo, não desta consolidação.

## Pendências para a onda final

- **[PENDENTE re-medição #188]** ≥ 10 traces pós-correção com cartões para concluir a meta de fidelidade ≥ 0,90 (ou abrir o lote de correção se < 0,90).
- **[PENDENTE re-medição #223]** Re-coletar `/metrics` por diferença até Δfallbacks categorizados ≥ 20 (baseline C: 45/20/25, causas 0/0/25) e só então corrigir a causa certa do fallback.
- Gerar o PDF final ABNT do relatório (#138) e montar os slides binários a partir de [`slides.md`](../entregas/semana-07/slides.md), substituindo os marcadores `[PENDENTE re-medição]`.
- Gravar o vídeo backup (#139) seguindo o [roteiro](../entregas/semana-07/roteiro-video-backup.md) — depende de pessoa narrar diante da tela — e republicar manualmente o site público do mapa de arquitetura (#237).
