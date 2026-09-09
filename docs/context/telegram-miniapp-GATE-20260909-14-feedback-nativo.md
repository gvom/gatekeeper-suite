# GATE-20260909-14 — Fase 10 do redesign de UX (Rodada 2): feedback nativo

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 2, Fase 10) — `docs/superpowers/plans/2026-09-09-miniapp-ux-10-feedback-nativo.md`
**Área:** Telegram Mini App — toast próprio (`showToast`) no lugar de `tg.showAlert` nos 10 pontos identificados; `tg.showConfirm` continua nativo (confirmação bloqueante)
**Estado:** APROVADO 2026-09-09

## Ambiente
- Página estática: hospedagem trocada NO MEIO do gate — Netlify ficou sem cota
  (`glittery-syrniki-9a40a6.netlify.app`), migrado pra GitHub Pages
  (`https://gvom.github.io/gatekeeper-suite/`, branch `gh-pages` via `git subtree split
  --prefix=miniapp/web`). `GATEKEEPER_MINIAPP_STATIC_URL` atualizado, daemon reiniciado. Decisão
  do dono: GitHub Pages vira o host definitivo desta instalação, não volta pro Netlify quando a
  cota liberar.
- Backend: nenhuma mudança nesta fase (só `miniapp/web/` e `tests/`).
- Bot/chat: dono único; card sintético gerado via script isolado (`remote_ask()` real, evento
  sintético, nenhuma ferramenta executada).

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Forçar validação (Modificar plano sem escrever, pergunta sem marcar) | Toast âmbar próprio, não a caixa do Telegram | Primeira tentativa (Netlify): "Nao/ainda o alerta do Telegram" — investigado, causa provável cache stale de `app.js` no CDN/WebView (o toast de sucesso, código novo em `screens_read.js`, já funcionava). Corrigido cache-busting (`?v=10` em `app.js`/`screens_read.js`/`app.css`). Retestado após migrar pra GitHub Pages: "Agora sim, toast próprio" | ✅ |
| 2 | Gravar config com sucesso | Toast verde de sucesso | Dono confirmou: "Sim, funciona (esperado)" | ✅ |
| 3 | Confirmação bloqueante (Allow/Deny, restart daemon, chave crítica) | Continua `tg.showConfirm` nativo, não virou toast | Dono confirmou: "Sim, continuam nativas (esperado)" | ✅ |
| 4 | Regressão — Rodada 1 + Fases 6-9 | Navegação, layout, componentes continuam funcionando | Dono confirmou: "Tudo funciona (esperado)" | ✅ |
| 5 | Card de permissão sintético — decisão real | Decisão registrada corretamente pelo backend | Card decidido: `allow` — "[REMOTE] aprovado remotamente pelo dono" | ✅ |

## Achados fora do plano original
- **Cache stale de `app.js` no CDN/WebView.** Um dos 10 pontos convertidos pra toast não refletiu
  a mudança mesmo após o dono fechar e reabrir a Mini App — a outra mudança (toast de sucesso,
  em `screens_read.js`) já funcionava, isolando o problema a `app.js` especificamente. Corrigido
  com cache-busting via query string de versão (`?v=N`) nos três arquivos referenciados em
  `index.html`, bump manual a cada fase publicada daqui pra frente.
- **Netlify sem cota durante o gate → migração de host.** Publicado `miniapp/web/` na branch
  `gh-pages` deste repositório via `git subtree split`, GitHub Pages habilitado
  (`https://gvom.github.io/gatekeeper-suite/`), `GATEKEEPER_MINIAPP_STATIC_URL` e o Menu Button do
  bot atualizados. Decisão do dono, entre as opções apresentadas (aceitar via revisão, esperar,
  trocar de host): GitHub Pages fica como host definitivo, não é uma migração temporária.

## Pendências
Nenhuma bloqueante. Com a Fase 10 fechada, a Fase 11 (multi-sessão) pode começar.
