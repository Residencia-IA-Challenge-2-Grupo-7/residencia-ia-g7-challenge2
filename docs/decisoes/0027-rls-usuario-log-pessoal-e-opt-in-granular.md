# 0027 — RLS explícito em `usuario_log_pessoal` e opt-in granular no pós-rolê

- **Status:** aceita
- **Data:** 2026-12-11
- **Semana do roadmap:** 7

## Contexto

A tabela `usuario_log_pessoal` (memória do Agente Pessoal, #183) tinha RLS habilitado no `src/db/schema.sql`, mas nenhuma policy em `pg_policies`. Funcionava só porque a app conecta como dona do banco via `DATABASE_URL`; qualquer acesso com a chave `anon` do Supabase ficaria bloqueado por omissão, sem intenção registrada — risco silencioso se alguém criasse uma policy permissiva no painel. Ao mesmo tempo, o `PosRoleFeedbackCard` era tudo-ou-nada: confirmar salvava todos os itens detectados ou a proposta inteira era descartada.

## Opções consideradas

1. Policy única para `service_role` + revogar `anon`/`authenticated`, versionada no `schema.sql` (escolhida).
2. Policies por pessoa (`anon`/`authenticated` lendo a própria linha): daria acesso direto ao log via PostgREST, exigindo amarrar o JWT à chave pseudonimizada `usuario_chave` — superfície nova sem necessidade, já que todo acesso legítimo passa pelo backend FastAPI (auth + vínculo com a sala).
3. Manter só o RLS sem policies: é o estado atual, mas deixa a intenção invisível e não derruba policies permissivas criadas manualmente no painel.

Para o opt-in: seleção no front (chips clicáveis) filtrando o payload de confirmação, mantendo o contrato atual da rota — o backend já só grava o que recebe; a mudança torna isso explícito, deduplica a seleção e devolve exatamente o que foi gravado.

## Decisão

Versionar no `schema.sql` uma policy `FOR ALL TO service_role` sobre `usuario_log_pessoal`, com `GRANT` explícito a `service_role`, `REVOKE ALL` de `anon`/`authenticated` e derrubada de qualquer policy legada para esses papéis (bloco idempotente guardado pela existência dos papéis, para não quebrar o PostgreSQL local sem papéis do Supabase). Sem `FORCE ROW LEVEL SECURITY` (quebraria a conexão atual da app como dona). No pós-rolê, a confirmação passa a ser granular: chips ligáveis/desligáveis na revisão, payload só com os marcados, backend deduplicando e respondendo as enumerações gravadas.

## Justificativa e evidências

- Menor privilégio: o log pessoal só é lido/escrito pelo backend (`StoreLogPessoalSupabase`); `anon`/`authenticated` via PostgREST não têm policy nem GRANT — deny-by-default do RLS, agora explícito e recriado a cada sync do schema.
- A guarda por existência dos papéis mantém o mesmo `schema.sql` aplicável no Supabase (sync via push na `main`) e no docker local; o adapter SQLite ignora os statements de policy/grant.
- O backend já era o limite real do opt-in (só grava o que está no payload); o front filtrando a seleção + testes de confirmação parcial travam a regressão "desmarcado chega ao log".

## Riscos e limitações

- Fora do Supabase (PostgreSQL local), os papéis não existem e nenhuma policy é criada — lá a proteção continua sendo a camada de aplicação, como nos testes SQLite.
- Policies em outras tabelas seguem só com RLS habilitado (fora do escopo da #194); este ADR não as altera.
- Aplicar em produção depende do sync do `schema.sql` rodar após o merge (push na `main`); até lá, o estado em `pg_policies` é o anterior.
- Seleção granular errada pela pessoa (desmarcar o que queria salvar) é possível, mas é a escolha dela na revisão — e nada é salvo sem ao menos um item marcado.

## Como vamos validar

- Teste offline: schema contém RLS + única policy para `service_role`, sem policy/GRANT para `anon`/`authenticated`, e o adapter SQLite sobe sem esses statements.
- Teste de integração: proposta com 2 preferências + 1 restrição, confirmação só de um item grava só ele (`preferencias_confirmadas == ["barulho:evita"]`), omitidos ausentes do log, seleção vazia não grava; duplicatas da seleção gravam uma vez.
- Pós-merge: conferir `pg_policies` no Supabase (só a policy de `service_role`) após o sync.
