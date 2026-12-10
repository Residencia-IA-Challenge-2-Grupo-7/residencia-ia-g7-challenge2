# Fragmentos de status (para não conflitar no `STATUS.md`)

Cada sessão/PR registra o que mudou num arquivo **próprio** aqui, em vez de
editar o `STATUS.md` direto. Dois PRs em paralelo criam arquivos diferentes
e nunca conflitam entre si.

## Como escrever

Crie `docs/status/AAAA-MM-DD-<tema-curto>.md` (tema = slug da branch ou do PR)
seguindo o modelo:

```markdown
# <Tema> (AAAA-MM-DD, issue/PR #NNN)

- **O que mudou:** …
- **Pendente:** …
- **Próximos passos:** …
```

## Consolidação semanal

Na sessão de fechamento da semana (ou um único responsável designado), os
fragmentos são movidos para o topo do `STATUS.md` (mais recente primeiro),
os bullets antigos são podados para `docs/semanas/semana-NN.md` e o cabeçalho
(`Atualizado em` / `Semana do roadmap`) é atualizado — uma pessoa só, uma
vez por semana. Os fragmentos consolidados podem ser removidos (o histórico
fica no `STATUS.md`, em `docs/semanas/` e no `git log`).

## Rede de segurança

O `.gitattributes` declara `STATUS.md merge=union`: se alguém editar o
`STATUS.md` num PR mesmo assim, inserções de bullets dos dois lados são
mantidas pelo Git em vez de virarem conflito. Editar a **mesma linha**
(cabeçalho, contagem de testes dentro de um bullet) continua conflitando —
é o sinal de que a consolidação devia ter sido semanal.

## Ajuste pendente no avaliador de PRs

`scripts/avaliar_prs.py` (ainda não mergeado; vive no stash
`wip: avaliador de PRs`) penaliza PR com código e sem `STATUS.md` no diff
(linhas ~355–368: `if mexeu_codigo and "STATUS.md" not in nomes`). Quando o
script entrar na `main`, a regra deve aceitar também um fragmento novo em
`docs/status/` — caso contrário o avaliador continua incentivando a edição
direta que esta convenção elimina.
