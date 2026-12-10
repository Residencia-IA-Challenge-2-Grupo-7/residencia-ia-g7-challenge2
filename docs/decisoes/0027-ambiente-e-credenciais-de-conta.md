# 0027 — Trava de banco remoto fora de produção e credenciais no baseline OWASP

- **Status:** proposta (implementada na issue #195; aceitar na revisão do PR)
- **Data:** 2026-12-10
- **Semana do roadmap:** 6

## Contexto

A issue #195 registrou três riscos observados em 10/12:

1. Um `.env` de desenvolvimento com `ROLES_REPOSITORIO=supabase` e `DATABASE_URL` do banco de produção, com `ENVIRONMENT=desenvolvimento`. Nada no código impedia: a API local subia e gravava salas e contas em produção. A persistência de `/metrics` também gravava no `DATABASE_URL` com `METRICAS_PERSISTIR=1`, mesmo com `ROLES_REPOSITORIO=memoria`.
2. O `.env.example` não listava 27 das variáveis que o código lê, entre elas o rate limit do pós-rolê (PR #187).
3. Senhas com PBKDF2-HMAC-SHA256 de 120.000 iterações e mínimo de 6 caracteres, abaixo da recomendação da OWASP (600.000 iterações e 8 caracteres), pendência anotada no ADR 0019. As sessões valiam 30 dias.

O `docker-compose.yml` usa `ROLES_REPOSITORIO=supabase` com o Postgres local `base-pg`, então "supabase fora de produção" não é, por si só, um erro.

## Opções consideradas

**Trava do banco**

1. Bloquear `ROLES_REPOSITORIO=supabase` sempre que `ENVIRONMENT` não for `producao`: quebra o docker-compose local.
2. Só avisar no log: o aviso some no meio dos outros, e o risco é justamente não perceber.
3. Olhar o host do `DATABASE_URL`: host local passa; host remoto fora de produção derruba a subida, a não ser que uma variável de confirmação traga exatamente esse host.

**Onde a trava roda**

1. Dentro do `SupabaseClient`: pega tudo, mas bloqueia também as leituras da base aberta que `pesquisa.py` e `ferramentas.py` fazem.
2. Nas fábricas de repositório (salas e auth) e na persistência de `/metrics`: os pontos que gravam.

**Custo do PBKDF2**

1. Trocar o número fixo e forçar todo mundo a redefinir a senha: o app não tem fluxo de redefinição.
2. Guardar o custo dentro do hash (`pbkdf2_sha256$<iterações>$<salt>$<hash>`) e refazer o hash no próximo login certo.
3. Trocar de algoritmo (Argon2id, primeiro na lista da OWASP): exige dependência nova e o mesmo caminho de migração da opção 2.

## Decisão

- **Trava (opção 3, nas fábricas e em `/metrics`):** `src/db/guarda_ambiente.py`. Locais: sem `DATABASE_URL` (SQLite), `localhost`, loopback, socket Unix, `base-pg` e `host.docker.internal`; qualquer outro host é remoto (falha fechada). Remoto exige `ENVIRONMENT=producao` ou `ROLES_CONFIRMAR_BANCO_REMOTO=<host>`. Mensagens e logs mostram só o host.
- **`.env.example` completo**, conferido por `tests/test_env_example.py` (leitura por AST do código; falha se faltar variável ou sobrar uma que ninguém lê).
- **PBKDF2 (opção 2):** 600.000 iterações em `src/auth/senhas.py`; contas antigas migram no login, e uma falha ao gravar o hash novo não impede o login. Quando o e-mail não tem conta, o login confere a senha contra um hash fictício do mesmo custo, para o tempo de resposta não revelar quem tem conta.
- **Senha mínima de 8 caracteres** no cadastro (backend e front). O login não confere tamanho, e as contas com 6 ou 7 caracteres continuam entrando.
- **Sessões de 7 dias** (`AUTH_SESSAO_DIAS`, inclusive na infra do Azure). As sessões abertas com 30 dias passam a valer até `criada_em + 7 dias`: vale o que vencer primeiro (`Sessao.valida_em(agora, prazo_maximo)`).

## Justificativa e evidências

- OWASP Password Storage Cheat Sheet: 600.000 iterações para PBKDF2-HMAC-SHA256. Medido no Mac do laboratório: ~0,08 s por hash; no container de testes, ~0,1 s.
- A migração em duas fases (primeiro o código aprende a ler o formato novo, depois passa a gravá-lo) deixa reverter qualquer um dos dois commits sem trancar ninguém para fora.
- Tempo de resposta medido depois da mudança: 125 ms para "e-mail sem conta" e 125 ms para "senha errada".
- O teste do `.env.example` achou uma variável que a revisão manual não tinha achado (`PORT`, do docker-compose e do Dockerfile).
- Cada regra nova tem teste que falha quando a regra é removida (conferido à mão, removendo cada uma).

## Riscos e limitações

- A trava não cobre scripts que gravam direto pelo `SupabaseClient` (carga de base); os workflows deles já usam `ENVIRONMENT=producao`.
- Quem puser `ENVIRONMENT=producao` no `.env` local passa pela trava. É uma escolha explícita, não um acidente.
- Conta que nunca mais fizer login fica com o hash de 120.000 iterações. Resolver exige um fluxo de redefinição de senha.
- Enquanto houver contas no hash antigo, o login delas com senha errada responde mais rápido (~25 ms) que o de um e-mail sem conta. A diferença some conforme as contas migram, e o rate limit do login dificulta medir.
- O mínimo de senha está escrito em dois lugares (Python e TypeScript). Um teste confere que são iguais.
- Continuam do ADR 0019: token no corpo do cadastro e do login, limpeza de sessões só no login (sem `pg_cron`) e uma conexão por repositório.

## Como vamos validar

- `make test-local` sem falhas (1459 testes no PR).
- Depois do deploy, no Supabase: `SELECT CASE WHEN senha_hash LIKE 'pbkdf2_sha256$600000$%' THEN 'migrada' ELSE 'legada' END, count(*) FROM usuarios WHERE senha_hash IS NOT NULL GROUP BY 1;`. A parcela migrada deve crescer a cada semana.
- No portal do Azure, `AUTH_SESSAO_DIAS=7` no Container App.
- Numa máquina de desenvolvimento com o `DATABASE_URL` de produção, `uvicorn src.main:app` deve recusar subir e mostrar o host.
