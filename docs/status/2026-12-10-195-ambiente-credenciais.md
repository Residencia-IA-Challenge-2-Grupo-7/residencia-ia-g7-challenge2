# Ambiente e credenciais (2026-12-10, issue #195)

- **O que mudou:** branch `fix/195-ambiente-credenciais`, decisões no [ADR 0027](../decisoes/0027-ambiente-e-credenciais-de-conta.md).
  - Com `DATABASE_URL` remoto e `ENVIRONMENT` diferente de `producao`, a API não sobe (salas e contas) e `/metrics` não persiste, a não ser com `ROLES_CONFIRMAR_BANCO_REMOTO=<host>`. O docker-compose (`base-pg`) e o SQLite local seguem liberados.
  - `.env.example` cobre todas as variáveis lidas no código; `tests/test_env_example.py` falha se faltar ou sobrar alguma.
  - Senhas: PBKDF2-HMAC-SHA256 com 600.000 iterações e o custo dentro do hash; contas antigas migram no próximo login; senha mínima de 8 no cadastro; tempo igual para e-mail sem conta e senha errada.
  - Sessões de 7 dias (`AUTH_SESSAO_DIAS`, também em `infra/`), inclusive as abertas antes do deploy, contadas do login.
- **Pendente:** quem tem o `.env` com o banco de produção precisa trocar para `ROLES_REPOSITORIO=memoria` (ou confirmar o host de propósito); conferir `AUTH_SESSAO_DIAS=7` no portal do Azure depois do deploy; contas que nunca mais entrarem ficam no hash antigo (falta fluxo de redefinição de senha).
- **Próximos passos:** acompanhar a migração dos hashes no Supabase (consulta no ADR 0027); limpeza de sessões vencidas por `pg_cron`, sem depender de login (ADR 0019).
