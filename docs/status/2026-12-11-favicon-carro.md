# Favicon do carro (2026-12-11, PR feat/favicon-carro)

- **O que mudou:** aba do navegador e app instalado (PWA) passam a usar o carro amarelo em vez do emblema QP — `frontend/index.html` com `carro_icone_32/64.png` e apple-touch `carro_icone_192.png`; `frontend/public/manifest.webmanifest` com `carro_icone_192/512.png` (`any`); `frontend/public/assets/logos/favicon.ico` regenerado do carro (PIL, tamanhos 16/32/48), para o fallback `/favicon.ico` do servidor também ser o carro. Arquivos `emblema_qp_*` e demais logos ficam intactos (podem seguir no corpo do app).
- **Pendente:** merge aguardando autorização da usuária/master (não mergeado neste PR); conferência visual pós-deploy.
- **Próximos passos:** após o deploy, abrir o app em aba nova e confirmar o carro na aba; se o navegador mostrar o QP antigo, fechar/reabrir a aba (ou limpar cache do favicon), pois favicon tem cache longo por natureza. Reinstalar o PWA, se aplicável, para trocar o ícone instalado.
