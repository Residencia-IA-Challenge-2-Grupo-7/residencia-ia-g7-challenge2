# Mascote 3D Brasília Amarela e nova identidade visual 3D/QP (2026-12-10)

- **O que mudou:**
  - Adicionados os 7 loops otimizados da mascote 3D Volkswagen Brasília amarela com **fundo removido (canal alfa WebM VP9 `yuva420p`, 640×360, 24 fps, + fallback `.mp4` e pôsteres `.webp` transparentes)** em `frontend/public/assets/mascote/`.
  - Criado o componente reutilizável `frontend/src/components/BrasiliaMascote.tsx` (variantes `card`, `medallion` e `inline`, controle manual de pausa/play e fallback para pôster `.webp`), integrado às telas `AuthPage`, `HomePage`, `MeusDadosPage`, `VotacaoPage`, `ResultadoPage`, `PosRoleSection`, `PosRoleFeedbackCard` e `DemoPage` (`/teste`, com Laboratório do Mascote e criação rápida de sala de teste).
  - Atualizados todos os assets de logo em `frontend/public/assets/logos/` (`carro_icone_*`, `logo_completa_horizontal_*`, `logo_badge_*`, `carro_lateral_*`, `favicon.ico`) para o modelo 3D com o emblema da marca **QP**, além dos novos ícones `emblema_qp_256.png` e `emblema_qp_32.png` ligados em `frontend/index.html`.
  - Validado com `npm run typecheck`, `npm run build` (`vite build`), `node docs/arquitetura/checar.mjs` (0 erros) e testes `pytest` (`test_e2e_jornada_completa.py`, `test_smoke.py`, `test_pos_role_feedback.py` — 22 passed).
- **Pendente:** revisão visual e merge do PR na `main` (e validação no deploy de produção após merge).
- **Próximos passos:** acompanhar o CI no PR e consolidar este fragmento no `STATUS.md` na próxima consolidação semanal.
