# 0018 — Frontend definitivo em React + TypeScript (Vite) integrado ao FastAPI

- **Status:** aceita
- **Data:** 2026-12-02
- **Semana do roadmap:** 6

## Contexto

Até a Semana 5, o projeto mantinha dois frontends paralelos:
1. `src/telas/` (HTML/JS estático antigo, já integrado às rotas `/api/salas`, servido em `/app` e `/sala/{codigo}`);
2. `frontend/` (nova identidade visual *Qual o Plano?*, inicialmente em páginas HTML estáticas sem chamadas à API).

Manter dois frontends dobrava o esforço de manutenção e impedia avançar na integração End-to-End (issues #97, #99, #101 e #106). A issue #113 exigiu definir design, base de código, rotas, integração de voz (ADR 0017) e estados de UI antes da entrega da Semana 6.

## Opções consideradas

1. **Aplicar o novo visual sobre `src/telas/` (HTML/JS puro):** reaproveitava os scripts antigos, mas dificultava gerenciar estado reativo do calendário arrastável, modais, autenticação e polling da sala em múltiplas etapas.
2. **Adotar `frontend/` em React + TypeScript (Vite) compilado em container único com o FastAPI:** permite tipagem forte nos contratos com a API (`/api/salas`, `/api/voz`, `/api/auth`), separação clara do ambiente de testes (`/teste`) e build estático em `frontend/dist` servido diretamente pelo `src/main.py` na raiz `/`.

## Decisão

Adotamos **React + TypeScript (Vite)** em `frontend/` como o frontend definitivo do *Qual o Plano?*, empacotado no `Dockerfile` multi-stage (`node:24-alpine` → `python:3.12-slim`) e servido pelo FastAPI em `/` e nas rotas SPA (`/como-funciona`, `/meus-dados`, `/votacao`, `/resultado`), mantendo `/app`, `/sala/{codigo}`, `/hub`, `/rag`, `/comparativo` e `/entregaveis` preservados no servidor.

## Justificativa e evidências

- **Design e usabilidade:** identidade visual *Qual o Plano?* em paleta pastel/índigo, cartões minimalistas sem fotos, calendário semanal interativo de 30 minutos com seleção por arraste, zero-scroll no desktop e separação explícita da aba `/teste` apenas em ambiente local (`localhost` / `?teste=1`).
- **Conformidade com `RNF-02` e LGPD:** tokens da sala e de sessão ficam exclusivamente em `localStorage`/`sessionStorage` no navegador e trafegam apenas nos cabeçalhos `X-Token` e `X-Auth-Token` (nunca na URL). O servidor entrega apenas o HTML estático da SPA, sem injetar dados privados.
- **Voz (ADR 0017):** campo de horários integrado a `GET /api/voz` e `POST /api/salas/{codigo}/voz/horarios` com consentimento explícito (`X-Consentimento-Voz: 1`).
- **Autenticação opcional para convidados:** tela inicial de cadastro/login (`/api/auth/*`) para salvar histórico e preferências do usuário, preservando entrada rápida por código de sala (`/?codigo=ROLE-XXXX`) sem login obrigatório para convidados.

## Riscos e limitações

- O build em produção depende da etapa `node:24-alpine` no `Dockerfile` (ou `npm run build` em `frontend/`).
- A etapa multimodal de Pós-Rolê (leitura de nota fiscal e Pix na Tela 4) depende da conclusão das rotas de backend da issue #95 para ser plugada na `ResultadoPage` (issue #99).

## Como vamos validar

- `npm run build` (`tsc -b && vite build`) com zero erros de tipagem e bundle gerado em `frontend/dist`.
- Suíte automatizada `pytest` validando contratos de API (`/api/auth`, `/api/salas`, `/api/voz`), `RNF-02` (não vazamento de dados no HTML) e preservação das rotas existentes (`/hub`, `/comparativo`, `/entregaveis`, `/app`, `/sala/{codigo}`).
