# Diagnóstico da fidelidade dos cartões em produção (issue #188, 10/12)

## Pergunta

O score online `fidelidade_rag` do Langfuse aparecia em ~0,49 em produção
(06–10/12), contra ~99% de fidelidade factual no benchmark controlado
(#163). A geração degradou em uso real, ou a medição é que está cega?

## Método

- Traces com score `fidelidade_rag`: as 15 salas de 08–10/12 com `trace_url`
  no banco, consultadas na API v3 de scores (média das 15: 0,45; faixa
  0,20–0,75; `privacidade_rnf02 = 1,0` em todas).
- Para cada cartão dos traces, comparação manual contra o registro da base
  (`resumo_sensorial`, `vibes`, RA, custo) do lugar nomeado, mais checagem
  automática: nome presente na base 289+79 e RA citada no resumo × RA do
  registro.
- Leitura dos spans `grafo_sala_multiagente` (raiz) e `llm:comunicacao`
  nos mesmos traces, para ver **o que o avaliador consegue ver**.

## Contagem por tipo de erro (31 cartões em 11 traces com cartões)

| Classe | Resultado |
|---|---|
| Lugar fora da base | **0/31** |
| RA divergente da base | **0/31** |
| Descritores sem apoio no `resumo_sensorial`/`vibes` do lugar | **0/31** na auditoria manual (ex.: "menu de três etapas… entrada, prato principal e sobremesa" = paráfrase literal do resumo do Tete a Tete; "ambiente bonito e arborizado" = Maria Fumaça; "clima praiano e alta gastronomia" = Cerrato; "pratos cremosos… menu de inverno" = Dudu Bar) |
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
3. **Avaliador pontua trace vazio.** Com 0 cartões (fallback ao motor de
   regras), o juiz online ainda gerava um número entre 0,30 e 0,75 — ruído
   de medição, não fidelidade.

A passada 2 do Juiz (código, no grafo) já aprovava esses textos com os
fatos completos em mãos — coerente com a auditoria manual.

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

Mesmos 31 cartões, mesma base: **31/31 com descritores apoiados no
registro do lugar, 0 fora da base, 0 RA divergente — taxa de apoio 1,0**
(meta da issue: média ≥ 0,90), com `privacidade_rnf02` inalterado (1,0 nos
15 traces) e nenhuma mudança de latência (a correção é só telemetria).

Resta a re-medição do score online depois do deploy: o avaliador no
Langfuse precisa mirar um span que agora carrega evidência — o
`llm:comunicacao` (recomendação já registrada em 09/12) ou a raiz com
`evidencia`. Se ele continuar mirando um span sem evidência, o número
continua cego por configuração, não por geração.
