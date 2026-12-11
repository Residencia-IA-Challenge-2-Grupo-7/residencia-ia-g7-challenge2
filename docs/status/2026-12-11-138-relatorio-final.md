# Relatório Técnico Final ABNT gerado (#138, 11/12/2026)

- **O que mudou:** gerados `RELATORIO_TECNICO_FINAL.md/.tex/.pdf` em `docs/entregas/semana-07/`
  (capa, sumário, 13 seções + referências; PDF compilado com `latexmk -pdf`, 13 páginas,
  sem referências `??`). Todos os números vêm das fontes datadas: fidelidade online formal
  v3 (#188) 0,6944 com n = 9 e aceite não provado; fallback (#223) inconclusivo com Δ = 0
  pós-#244; funil do piloto (#207) teto 0 com explicação acionável; sem-teto (#259/ADR 0030)
  0 → 1 e 21 → 35; piloto n = 6 (cartões 1/0, clareza 70%, privacidade percebida 44%,
  satisfação 75%, voz 0 usos); base vigente 274 + 79 = 353; golden/baseline de drift vigente
  no `eval/baseline_drift.json` de 2026-12-11. README da pasta atualizado sem marcadores
  pendentes no relatório.
- **Decisões/contornos:** preâmbulo das semanas anteriores com `mathptmx` no lugar de
  `newtxtext` (ausente na instalação local do TeX Live); figura do grafo = PNG existente da
  Semana 4 (o pdflatex não inclui o SVG atual de `docs/arquitetura/img/`), sem fabricar
  figura nem gráfico. Matriz honesta de requisitos: parciais/adiados declarados como tais
  (RF-02/RNF-01 exportar-apagar Onda 1 · P0, RF-36 adiado, RNF-07 sem leitor de tela
  testado, RNF-09 sem service worker), sem promover parcial a implementado.
- **Pendente (fora desta entrega):** slides binários e vídeo backup são da equipe em
  paralelo (`slides.md`/`roteiro-video-backup.md` não tocados aqui); alinhar os números
  finais ao montar os slides. Re-medição orgânica da fidelidade (#188 segue aberta) e
  observação categorizada do fallback (#223) continuam como trabalhos futuros declarados
  no relatório (§12).
