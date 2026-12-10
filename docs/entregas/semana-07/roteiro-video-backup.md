# Roteiro do vídeo backup (issue #139)

Gravação de segurança da demonstração ao vivo, seguindo o
`docs/entregas/roteiro-demo-e-checklist-release.md`. A narração abaixo é o
texto-base de cada tomada — pode ser adaptado, mantendo os tempos.

## Antes de gravar

- [ ] Gravar **depois** do último merge que muda comportamento (conferir `GET /status` → campo `versao` e anotar aqui: `____/____/____` às `____`, versão `__________________`)
- [ ] OBS (ou gravador do sistema): **1920×1080, 30 fps**, fonte só a janela do navegador, notificações do sistema desligadas ("Não perturbe"), zoom do navegador em 100%
- [ ] Duas abas na janela gravada: organizador (logado) e convidado em janela anônima; Langfuse fica para o depoimento final em foto/tela separada se não der tempo — o trace real precisa aparecer
- [ ] Sala de ensaio já criada uma vez (fluxo conhecido, sem senha esquecida): convite da sala de ensaio copiado
- [ ] Microfone testado a 20 s; nenhum dado pessoal real nas telas (nomes fictícios, tetos fictícios)

## Tomadas (alvo total: 4min30–6min)

| # | Tempo | Tela | Narração-base |
|---|---|---|---|
| 0 | 0:00–0:15 | Produção aberta (URL Azure visível) | "Este é o Qual o Plano?, nosso Orquestrador de Rolês em produção, rodando no Azure." |
| 1 | 0:15–1:00 | Criar sala (aba organizador) | "Crio a sala e mando o link no grupo. Quem recebe entra sem criar conta — mostro na janela anônima." |
| 2 | 1:00–2:30 | Tela 2 dos dois lados (alternar abas) | "Cada pessoa preenche quatro campos secretos: de onde sai, horários, teto de gasto e o que anima fazer. O teto de um nunca aparece para o outro — no servidor, ele fica num cofre que só o cálculo acessa." |
| 3 | 2:30–4:00 | Gerar → cartões → votar | "Ao gerar, o grafo multiagente propõe lugares reais do DF que cabem no horário comum, no orçamento do grupo e nas restrições — com a justiça do deslocamento calculada em código, não pela média do LLM. Voto nas duas abas e fecho." |
| 4 | 4:00–5:00 | Resultado → Pós-Rolê → Pix | "Plano fechado: resumo para o WhatsApp e arquivo de agenda. No pós-rolê, lanço a despesa, o sistema divide ao centavo e gera o Pix copia e cola de cada um." |
| 5 | 5:00–5:45 | Langfuse (trace real da sala) | "E isto é o que aconteceu por baixo: o trace completo dos agentes, custo de cerca de um centavo de dólar nesta sala, e a nota de privacidade do avaliador automático: 1,0 — zero vazamento." |

## Depois de gravar (obrigatório — critério de aceite da #139)

- [ ] Assistir ao vídeo **inteiro** com áudio (voz audível, sem corte no Pix nem números ilegíveis)
- [ ] Conferir: URL de produção visível, nenhum dado pessoal real, trace real do Langfuse
- [ ] Nome do arquivo: `demo-qual-o-plano-backup-1080p.mp4`; publicar no mesmo lugar dos slides finais e compartilhar o link com toda a equipe
- [ ] Registrar aqui: data da gravação, responsável, duração final e link

**Registro:** gravado em `____/____/____` por `____________`, duração `____`, link `__________________`.
