# Semana 7 — Relatório final e apresentação (preparação)

Pasta dos artefatos finais do Challenge 2. O **Relatório Técnico Final em ABNT está
gerado** (issue #138, 11/12/2026): texto completo em Markdown, LaTeX compilável e PDF
compilado de verdade, com os números medidos das re-medições de #188 (fidelidade) e
#223 (fallback) já incorporados — sem marcadores pendentes no relatório. Slides binários
e vídeo são da equipe, em paralelo, a partir dos arquivos abaixo.

## Conteúdo

- [`RELATORIO_TECNICO_FINAL.pdf`](RELATORIO_TECNICO_FINAL.pdf) — relatório final em ABNT (capa, sumário, 13 seções + referências), compilado com `latexmk -pdf` (13 páginas; figura do grafo = PNG existente da Semana 4, pois o pdflatex não inclui o SVG de `docs/arquitetura/`).
- [`RELATORIO_TECNICO_FINAL.tex`](RELATORIO_TECNICO_FINAL.tex) — fonte LaTeX recompilável (`latexmk -pdf RELATORIO_TECNICO_FINAL.tex` ou 2–3 passes de `pdflatex`; preâmbulo das semanas anteriores, com `mathptmx` no lugar de `newtxtext`, ausente na instalação local).
- [`RELATORIO_TECNICO_FINAL.md`](RELATORIO_TECNICO_FINAL.md) — texto completo legível, fonte do relatório.
- [`slides.md`](slides.md) — conteúdo dos 11 slides da apresentação final, com bullets na tela e nota de apresentador por slide. Refresh factual de 11/12 (#138): SETUR entre os oficiais (14 de 79) e as features mergeadas em 11/12 (sair/remover/apagar, estágios/`votou`, modal de voto, “Checar lugar”, pulos do Juiz, RLS, rate-limit no cadastro, expurgo de drift). Montagem do PPT/ODP é da equipe, a partir deste arquivo. **Não atualizado por esta entrega** — alinhar os números finais (fidelidade v3, funil, fallback) antes de montar os binários.
- [`roteiro-video-backup.md`](roteiro-video-backup.md) — roteiro de gravação do vídeo backup da demo (issue #139). A gravação em si depende de pessoa narrar diante da tela; o registro de gravação fica no próprio arquivo.
- [`relatorio-final-estrutura.md`](relatorio-final-estrutura.md) — mapa seção ABNT → fonte no repositório → dado que falta (com a issue dona), usado para montar o relatório acima.

## Conclusões medidas que substituem os marcadores anteriores

- **Fidelidade online formal v3 (#188, 11/12/2026):** média **0,6944** (n = 9, amostra controlada favorável; 1 sem score por timeout do juiz), **aceite não provado** — meta de 0,90 não atingida; orgânicas enriquecidas n = 0; privacidade 1/10 inconclusiva (sem absolver nem declarar regressão); SLA amostral 28,1s descritivo. Fonte: experimento `2026-12-11-188-remedicao-v3.md`.
- **Fallback multiagente (#223, snapshot de 11/12/2026):** causa dominante **inconclusiva** — Δ de fallbacks pós-#244 observados = 0; `outra=25` é hidratação da janela legada (taxa cumulativa 55,6% > 30%). Baseline congelado 45/20/25 para diferenças futuras. Fonte: experimento `2026-12-11-223-observacao-fallback.md`.
- **Funil do piloto (#207):** teto 0 nas 4 combinações (antes/depois × curados/oficiais), orçamento dominante; resgatáveis outra-janela = 2 só na R1 com oficiais (0 com todos); M1 cumprida pela explicação acionável. Fonte: experimento `2026-12-11-207-funil-piloto.md`.
- **Sem teto de deslocamento (#259/ADR 0030):** padrão teto 0 → 1; controle (gabarito) 21 → 35; `escolher_meio` mantém 75 como critério de meio. Fonte: experimento `2026-12-11-sem-teto-deslocamento.md`.
- **Base vigente:** 274 curados 2FA + 79 oficiais = **353 em runtime** (289/368 só como evolução histórica); golden vigente de 19 casos no `eval/baseline_drift.json` (2026-12-11).

## Pendências fora desta entrega (equipe, em paralelo)

- Montagem dos slides binários (PPT/ODP/PDF) a partir de `slides.md`, alinhando os números finais acima.
- Gravação do vídeo backup da demo (#139) — depende de pessoa narrar diante da tela.
