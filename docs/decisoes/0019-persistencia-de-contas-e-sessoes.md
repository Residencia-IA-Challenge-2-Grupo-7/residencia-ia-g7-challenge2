# 0019 — Contas, sessões e histórico de salas persistidos no banco

- **Status:** aceita (validada em PostgreSQL real / Supabase em 2026-12-06 — Issue #127)
- **Data:** 2026-12-03
- **Semana do roadmap:** 6

## Contexto

O cadastro e o login com e-mail e senha (`/api/auth/*`, PR #116) guardavam usuários, sessões e o vínculo com as salas em dicionários do processo: tudo sumia quando o servidor reiniciava. A issue #117 pede a camada de banco para contas, sessões e o histórico de salas, no padrão de repositório que já existe para as salas (`ROLES_REPOSITORIO`), sem quebrar o contrato com o React nem o convidado que entra só com o código da sala.

O `schema.sql` (PR #50) já tinha a tabela `usuarios`, mas sem senha nem bairro, e com um `CHECK` em `transporte_padrao` que recusava os rótulos que o front envia (`'Uber / 99'`, `'Metrô DF'`). Também já existia `sala_participantes.usuario_id`, que o `RepositorioSupabase` não grava.

## Opções consideradas

**Vínculo usuário ↔ sala**

1. `sala_participantes.usuario_id`: aproveita a coluna, mas o front vincula a sala antes de a pessoa preencher os 4 campos (antes de existir participante), e o `salvar` da sala reescreve os participantes.
2. Tabela própria `usuario_salas (usuario_id, codigo_sala, papel, vinculado_em)`: independente do ciclo da sala e funciona com as salas em memória. Sem FK para `salas`, um código pode ficar órfão quando a sala expira.

**Transporte padrão**

1. Mapear os rótulos do front para o enum do banco: perde informação ("Ônibus" e "Metrô DF" viram `metro_onibus`).
2. Ampliar o `CHECK`: exige devolver 422 para valores novos e muda a API.
3. Tirar o `CHECK` e validar na API (texto de até 40 caracteres, como já era).

**Onde decidir as regras**

1. Cada repositório filtra por conta própria (SQL e memória): duas cópias da mesma regra.
2. Regra de leitura no domínio (`Sessao.valida_em`) e regra de escrita no comando de gravação, conferidas pelos mesmos testes de contrato nos dois repositórios.

## Decisão

- `GerenciadorAuth` só valida, gera hashes e escolhe o erro HTTP; quem guarda é um `RepositorioAuth` (`src/auth/repositorio.py`), em memória ou no banco (`src/db/repositorio_auth.py`), escolhido pelo mesmo `ROLES_REPOSITORIO` das salas.
- `usuarios` ganha `senha_hash` (PBKDF2-HMAC-SHA256 com salt, `NULL` para perfis sem login) e `bairro_padrao`, e perde o `CHECK` de transporte (opção 3). O id do usuário passa a ser UUID.
- `sessoes_auth` guarda só o SHA-256 do token, com `expira_em` (prazo fixo de `AUTH_SESSAO_DIAS`, padrão 30; 7 desde o [ADR 0027](0027-ambiente-e-credenciais-de-conta.md)) e `revogada_em` (o logout marca em vez de apagar). Cada login apaga as sessões vencidas ou revogadas.
- `usuario_salas` guarda o histórico completo (opção 2); a API devolve as 12 mais recentes, ou até 100 com `GET /api/auth/salas?limite=`. Organizador nunca é rebaixado a participante.
- Bancos já criados recebem as mudanças por um bloco `DO $$` idempotente; as tabelas novas ficam atrás do RLS e são apagadas em cascata com a conta.

## Justificativa e evidências

- **Mesmo desenho das salas:** um interruptor só (`ROLES_REPOSITORIO`) e a mesma forma de trocar o repositório nos testes (`trocar_repositorio_auth`, como `trocar_repositorio`).
- **Sem corrida entre pedidos:** e-mail único pelo `UNIQUE` da coluna, "só a primeira revogação conta" com `UPDATE ... AND revogada_em IS NULL` e "organizador não é rebaixado" com `INSERT ... ON CONFLICT DO UPDATE ... CASE`, cada um num comando só. O front manda os dois vínculos da mesma sala quase juntos (`App.tsx`).
- **Testes de contrato:** os mesmos testes (`tests/test_auth_repositorio.py`) rodam contra a memória e o SQLite; os de ponta a ponta (`tests/test_auth.py`) reiniciam salas e contas no mesmo banco e conferem conta, perfil, sessão, revogação, vínculo e o convidado sem conta. Um teste de mutação (trocar o banco pela memória) derruba o teste de reinício, como esperado.
- **Servidor real:** com `ROLES_REPOSITORIO=supabase` e sem `DATABASE_URL` (SQLite local), cadastro, sala e vínculo sobreviveram a matar e subir o uvicorn; o logout seguiu valendo.
- **LGPD e RNF-02:** o banco não tem senha nem token em claro (há teste que lê as linhas cruas), nenhuma resposta além do cadastro e do login traz o token, nenhuma traz `senha_hash`, e apagar a conta apaga sessões e histórico.

## Riscos e limitações

- **Postgres não executado:** o `schema.sql` e os 10 comandos do repositório passaram pelo analisador do Postgres 17 (`pglast`), mas não rodaram num Postgres de verdade, porque o Docker da máquina do laboratório não estava disponível. Conferir num banco de teste: o nome do `CHECK` antigo (`SELECT conname FROM pg_constraint WHERE conrelid = 'usuarios'::regclass;`, esperado `usuarios_transporte_padrao_check`) e a conversão de `str` para `uuid` e `timestamptz` pelo `psycopg`.
- ~~**Vínculo de organizador sem prova**~~ **(resolvido na issue #131, 08/12):** `POST /api/auth/salas` com `papel=organizador` agora exige o `X-Token` de organizador da sala e responde `403` sem ele, com a mesma mensagem para token ausente, errado ou sala inexistente; o `vincularSalaConta` do front manda o token recebido ao criar a sala. Testes em `tests/test_auth.py`.
- **Token no corpo do cadastro e do login:** é como o React recebe o token hoje. Uma leitura mais estrita da regra "tokens só no cabeçalho" pediria cookie `HttpOnly`, o que muda o front.
- ~~**PBKDF2 com 120.000 iterações**~~ **(resolvido na issue #195, 10/12, [ADR 0027](0027-ambiente-e-credenciais-de-conta.md)):** o hash guarda o número de iterações (`pbkdf2_sha256$600000$salt$hash`), as senhas novas usam 600.000 e as antigas são refeitas no próximo login certo. A senha mínima passou de 6 para 8 caracteres.
- ~~**Sem limite de tentativas de login**~~ **(resolvido na issue #129):** `RATE_LIMIT_LOGIN_MAX` tentativas por `RATE_LIMIT_LOGIN_JANELA_S` segundos por IP. Continua sem bloqueio por conta.
- **Limpeza só no login:** sessões vencidas ficam no banco até alguém entrar. Um job agendado (`pg_cron` no Supabase) resolveria sem depender de tráfego.
- **Uma conexão por repositório, com trava:** uma operação por vez; suficiente para o volume do MVP, um pool de conexões seria o próximo passo.
- **Códigos órfãos:** salas apagadas pela LGPD deixam o código em `usuario_salas`; a leitura os ignora, e o limite de 12 é aplicado antes, então a pessoa pode ver menos de 12 salas. Desde a issue #131 o expurgo das salas roda de verdade (ADR 0008), então esses órfãos passam a aparecer na prática.

## Como vamos validar

- `python -m pytest tests` sem falhas (1106 testes na entrega, 51 deles de auth e banco).
- Num Postgres de teste: subir a API com `ROLES_REPOSITORIO=supabase` e `DATABASE_URL`, cadastrar, criar sala, vincular, reiniciar e conferir `/api/auth/me` e `GET /api/auth/salas`; depois do logout e de outro reinício, `/me` com o token antigo deve dar 401.
- No Supabase, a chave `anon` não lê `usuarios`, `sessoes_auth` nem `usuario_salas` pela API REST (RLS).

## Evidências de validação em PostgreSQL real (2026-12-06 — Issue #127)

Checklist executado contra o PostgreSQL real do Supabase (`Transaction Pooler`, `ROLES_REPOSITORIO=supabase`):

- [x] **Conectividade e zero vazamento:** 5 chamadas consecutivas a `checar_conexao_supabase()` retornaram `{"conectado": True, "tipo": "PostgreSQL"}` com fechamento garantido via `try/finally: cliente.fechar()`.
- [x] **Constraints e tipos no Postgres:** `pg_constraint` em `usuarios` confirmou remoção do `CHECK` antigo de transporte (`[('usuarios_email_key', 'u'), ('usuarios_pkey', 'p')]`); conversão `str` → `UUID` e `TIMESTAMPTZ` validada via `psycopg` com transporte `'Uber / 99'`.
- [x] **Migração idempotente de drift legado:** `src/db/schema.sql` passou a alinhar colunas e relaxar `NOT NULL` legados em `salas`, `sala_participantes` e `sugestoes_role` em bancos criados nas primeiras semanas.
- [x] **Persistência após reinício:** cadastro (`201`), criação de sala (`201`), vínculo organizador (`200`), entrada e confirmação de 2 participantes, geração de sugestões e voto sobreviveram ao descarte completo dos repositórios/conexões e foram reconstruídos em `GET /api/auth/me`, `GET /api/auth/salas` e `GET /api/salas/{codigo}`.
- [x] **Revogação após reinício:** `POST /api/auth/logout` seguido de novo reinício retornou `401` em `GET /api/auth/me` com o token antigo.
- [x] **Bloqueio RLS (`anon`):** `pg_class.relrowsecurity = true` confirmado em `usuarios`, `sessoes_auth`, `usuario_salas`, `salas`, `sala_participantes`, `votos` e `lugares`, sem políticas permissivas em `pg_policies` para a role `anon`.
