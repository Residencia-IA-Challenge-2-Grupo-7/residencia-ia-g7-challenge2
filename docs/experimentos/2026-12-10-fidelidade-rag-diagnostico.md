# Diagnóstico da fidelidade dos cartões em produção (issue #188, 10/12)

## Pergunta

O score online `fidelidade_rag` do Langfuse aparecia em ~0,49 em produção
(amostra da issue #188, 06–10/12), contra 99,1% de fidelidade factual na
busca vetorial do benchmark controlado ([revalidação de 08/12](2026-12-08-avaliacao-final-consolidada.md),
#163). A geração degradou em uso real, ou a medição é que está cega?

## Método

- Traces com score `fidelidade_rag`: as 15 salas de 08–10/12 com `trace_url`
  no banco, consultadas na API v3 de scores (média das 15: 0,44 — amostra
  diferente da da issue, por isso o número não é 0,49; faixa 0,20–0,75;
  `privacidade_rnf02 = 1,0` em todos).
- Para cada cartão, auditoria manual dos campos **gerados por LLM**
  (`titulo`, `resumo_acesso`, `por_que_combina`) contra o registro da base
  (`resumo_sensorial`, `vibes`, RA, custo) do lugar nomeado — base 289
  curados 2FA + 79 oficiais DF. Os campos determinísticos (`faixa_gasto_rs`,
  `horario`) vieram do cálculo do sistema, não foram auditados como texto.
  Checagem automática complementar: nome presente na base e RA citada no
  resumo × RA do registro; e um classificador de sobreposição de palavras
  (tokens com 5+ letras dos campos de texto do cartão contidos nos campos
  textuais do registro), usado só como triagem — a auditoria manual é a
  evidência.
- Leitura dos spans `grafo_sala_multiagente` (raiz) e `llm:comunicacao`
  nos mesmos traces, para ver **o que o avaliador consegue ver**.

## Contagem por tipo de erro (31 cartões em 11 traces com cartões)

| Classe | Resultado |
|---|---|
| Lugar fora da base | **0/31** |
| RA divergente da base | **0/31** |
| Descritores sem apoio no `resumo_sensorial`/`vibes` do lugar | **0/31** na auditoria manual (ex.: "menu de três etapas… entrada, prato principal e sobremesa" é paráfrase fiel do resumo do Tete a Tete; idem "ambiente bonito e arborizado" = Maria Fumaça, "clima praiano e alta gastronomia" = Cerrato, "pratos cremosos… menu de inverno" = Dudu Bar) |
| Afirmação sem evidência **no span que o avaliador lê** | **31/31** (ver causas) |
| Traces sem nenhum cartão ainda assim pontuados | 4 traces com 0 cartões receberam 0,30–0,75 de "fidelidade" |

Um classificador automático ingênuo de sobreposição de palavras aprova
24/31 com limiar 0,30 — o resto é paráfrase com sinônimos, conferida
manualmente acima. Conclusão direta: **os cartões de produção são fiéis à
base; quem estava cego era o avaliador.**

## Causas (nenhuma é geração/recuperação)

1. **Colisão de chave no mascaramento (dominante).** `ClienteLLM.json`
   registra a entrada do span como `{"sistema": …, "usuario": …}`, e
   `mascarar_pii` (`src/telemetria/langfuse_agentes.py`) trata a chave
   `usuario` como dado privado e a substitui por `[DADO_PRIVADO_REMOVIDO]`
   **inteira**. Nos traces, o input de `llm:comunicacao` é literalmente esse
   placeholder — os fatos dos lugares que o agente recebeu (e usou) nunca
   chegam ao Langfuse.
2. **Span raiz sem evidência.** O `output` de `grafo_sala_multiagente`
   trazia os campos públicos do cartão, mas nenhum trecho-fonte da base:
   o avaliador via a afirmação sem a evidência para conferi-la.
3. **Avaliador pontua trace sem cartões do grafo.** Com
   `resultado_final_cartoes` vazio (o fallback ao motor de regras roda
   depois, no gerenciador, e não entra neste span), o juiz online ainda
   gerava um número entre 0,30 e 0,75 — ruído de medição, não fidelidade.
   **Follow-up (configuração no Langfuse, fora do repo):** condicionar a
   regra a traces com cartões (ex.: score `cartoes_gerados >= 1`, já
   registrado pelo grafo) antes de tirar média.

Verificação da configuração real do avaliador (API pública do Langfuse,
10/12): `fidelidade_rag` (id `5c86f9a5…`, v1, modelo
`deepseek/deepseek-v4.1-flash-1017`, variáveis `input`/`output` sem
mapeamento) está na regra **"Trace filter: names containing
grafo_sala_multiagente"** — alvo observation cujo nome contém
`grafo_sala_multiagente`, ou seja, o **span raiz**. É esse span que a
correção enriquece com evidência. (O avaliador `clareza_tom_cartoes`, em
outra regra, mira `llm:comunicacao` — por isso os `fatos_publicos` ali
também foram destravados.) Nota: não conferimos os vereditos da passada 2
do Juiz por trace — cartão final presente não prova aprovação do texto
original, pois reprovados voltam como texto-reserva.

## Correção (esta branch)

- `llm:comunicacao` agora grava como entrada do span **só os fatos
  públicos dos lugares** (`entrada_telemetria={"fatos_publicos": …}`, novo
  parâmetro de `ClienteLLM.json`) — sem o pedido do grupo, sem trechos
  livres. O restante dos agentes mantém o mascaramento de hoje.
- O span raiz inclui **`evidencia`** por cartão: os
  `trechos_do_documento` que `montar_fatos` entregou à Comunicação.
- Testes: `test_escrever_registra_so_fatos_publicos_na_telemetria` (fatos
  presentes, marcador de trecho livre ausente) e o teste do span raiz
  passando a exigir `evidencia` não vazia e nenhum nome de membro no output.

## Reavaliação no mesmo conjunto

Auditoria manual inalterada: **31/31 cartões com descritores apoiados no
registro do lugar (0 fora da base, 0 RA divergente)** — é a mesma auditoria
de antes da correção, porque a correção não altera os cartões, só a
telemetria. A meta da issue (média **online** ≥ 0,90) só pode ser verificada
depois do deploy, com o avaliador mirando o span raiz — que agora carrega
`evidencia` (configuração conferida acima) — e com o filtro de traces sem
cartões. Latência de geração inalterada por construção (nenhuma chamada
nova; só muda o payload de telemetria, que cresce modestamente e não foi
re-medido). Sobre privacidade do canal novo: a telemetria da Comunicação
passou a gravar uma whitelist de campos da base (sem
`motivo_da_pesquisa`, sem pedido do grupo) — os traces antigos com
`privacidade_rnf02 = 1,0` são pré-correção e não medem este canal; os
testes novos travam nome de membro fora do span raiz e trecho livre fora
da telemetria da Comunicação.
