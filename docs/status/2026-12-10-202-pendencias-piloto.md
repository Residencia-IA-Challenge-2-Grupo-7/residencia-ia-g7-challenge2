# Pendências do piloto quitadas (2026-12-10, issue #202)

- **O que mudou:** conferência pós-coleta do piloto concluída e registrada no documento do experimento (adendo "Conferência pós-coleta (issue #202)"): anomalia da R1 concluída como erro de anotação da ficha — a 3ª participante só entrou na sala às 13:03:42Z, depois do grafo (13:02:39–13:03:14Z); `respondeu_em` grava a entrada na sala, não a confirmação. Versão das rodadas reconstruída do registro de deploy (`aebabca…`, PR #173) e preenchida em `rodadas.csv`. Auditoria de endpoints: só restam `v2/observations` e `v3/scores` no repo.
- **Pendente:** nada nesta issue (o PR do coletor v2, #203, já estava mergeado). Critério "sem `nao_anotado`" travado por teste em `tests/test_consolidar_validacao.py`.
- **Próximos passos:** revisão e merge desta branch; na consolidação semanal, resumir o adendo no `STATUS.md`.
