# Fase 10 do redesign de UX da Mini App (Rodada 2) — feedback nativo

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 10, Rodada 2)
**Fase anterior:** Fase 9 (`GATE-20260909-13`, componentes nativos), aprovada.

## Goal

`tg.showAlert` é uma caixa de diálogo do PRÓPRIO Telegram (renderizada pelo cliente, não pela
nossa página) — usá-la pra toda mensagem informativa de sucesso/falha é exatamente o que faz a
Mini App parecer "o Telegram falando com você" em vez de um app com cara própria (o motivo por
trás de toda a Rodada 2). Troca todo `tg.showAlert` por um toast/snackbar próprio, estilizado com
os tokens fixos da Fase 7, que aparece e some sozinho. `tg.showConfirm` (confirmação bloqueante
antes de uma ação importante) FICA como está — aqui o valor de ser um diálogo nativo do sistema
(não pode ser ignorado/perdido no scroll) supera a preferência estética, decisão já registrada no
plano estratégico.

## Architecture (levantamento completo confirmado por leitura direta)

**10 call sites de `tg.showAlert` a trocar por `showToast(msg, kind)`:**

| # | Arquivo:linha | Contexto | Classificação (`kind`) |
|---|---|---|---|
| 1 | `app.js:289` | `planWriteWhat` — Modificar sem escrever o que muda (validação) | `warning` |
| 2 | `app.js:298` | `planAlreadyChat` — decisão de plano já tomada no chat (409) | `danger` |
| 3 | `app.js:299` | `qSendFail` — falha HTTP ao enviar decisão de plano | `danger` |
| 4 | `app.js:387` | `qAnswerAll` — pergunta sem resposta marcada (validação) | `warning` |
| 5 | `app.js:398` | `qAlreadyChat` — pergunta já respondida no chat (409) | `danger` |
| 6 | `app.js:399` | `qSendFail` — falha HTTP ao enviar resposta de pergunta | `danger` |
| 7 | `app.js:438` | `permAlreadyChat` — permissão já decidida no chat (409) | `danger` |
| 8 | `app.js:439` | `qSendFail` — falha HTTP ao enviar decisão de permissão | `danger` |
| 9 | `app.js:492` | `permStateFail` — ação de estado (auto/piso) não aplicou | `danger` |
| 10 | `screens_read.js:90` | `handleWriteResult` — sucesso OU falha de escrita de config | `json.ok ? 'success' : 'danger'` |

**4 call sites de `tg.showConfirm` que FICAM (confirmação bloqueante, fora do escopo desta fase):**
`app.js:290` (confirmar decisão de plano), `app.js:431` (confirmar decisão de permissão),
`screens_read.js:87` (confirmar reinício do daemon), `screens_read.js:103` (`confirm_required` de
chave crítica em config — Fase 9).

- Papel `warning` (`--warning: #d29922`) já existe nos tokens fixos desde a Fase 7 mas está sem
  uso ativo na UI (`DESIGN.md`: "reservado a estado de atenção... hoje sem uso ativo") — esta fase
  ativa o papel pela primeira vez, exatamente no caso pra que foi reservado (atenção que não é
  aprovação nem bloqueio).
- Nenhuma tela desta lista fica sem `tg` definido — todas já checam `tg`/`window.Telegram.WebApp`
  antes de chegar nesses pontos (Mini App não abre fora do Telegram, `boot()` já barra isso).

## Task 1: Helper `showToast(msg, kind)` compartilhado

**Files:** `miniapp/web/app.js`, `miniapp/web/app.css`

- [x] Novo `function showToast(msg, kind)` em `app.js`, exportado pro objeto `h` (mesmo padrão de
  `skeleton`/`icon`/`iconLabel` — `screens_read.js` já recebe `h` como parâmetro em toda tela e
  precisa chamar o toast pra `handleWriteResult`).
- [x] Implementação: cria (ou reaproveita, se já existir na página) um `<div id="toast">` fixo,
  `position:fixed`, próximo ao rodapé mas ACIMA da barra de navegação (`z-index` maior que
  `#tabs`), `textContent = msg`; some sozinho depois de ~2.5s (`setTimeout` + `hidden = true`).
  Toque duplo antes do timeout reinicia o timer (não deixa dois toasts se sobrepondo).
- [x] CSS `#toast` em `app.css` — fundo `--card`, borda `--border`, texto `--fg`. Redesenho em
  relação ao rascunho original do plano estratégico: a primeira versão usava uma faixa lateral
  grossa colorida (`border-left-width: 4px` por `kind`) — o detector `impeccable` acusou
  `side-tab` (severidade `warning`, não `advisory`: "o tell mais reconhecível de UI gerada por
  IA"). Trocado por ícone semântico (`check`/`x`/`alert-triangle`, mesmo padrão de `iconLabel` já
  usado em todo o resto do app) tingido via `color` (`.toast-icon-success/-danger/-warning`) — a
  cor mora no ícone, nunca em faixa/fundo do card inteiro, mesma disciplina da "Regra da Cor Rara"
  já documentada no `DESIGN.md`.
- [x] Guardas de CSP verdes; `node -c app.js`; detector `impeccable` (zero achados novos após o
  redesenho — só os 3 advisory já aceitos); suíte completa verde (1904 passed, 6 skipped).
- [x] Commit.

## Task 2: Troca dos 10 call sites de `tg.showAlert`

**Files:** `miniapp/web/app.js`, `miniapp/web/screens_read.js`

- [x] Cada um dos 9 pontos de `app.js` (tabela Architecture, itens 1-9) troca `tg.showAlert(msg)`
  por `showToast(msg, kind)` direto — mesmo escopo de módulo, sem precisar de `h`.
- [x] `handleWriteResult` (`screens_read.js`, item 10) decide `kind` a partir de `json && json.ok`
  e chama `h.showToast(msg, kind)`. Como isso exigiu passar `h` por uma cadeia de chamadas
  (`lista()` → `attachEditor()` → `writeSetting()` → `handleWriteResult()`, todas editadas à mão),
  mantida uma rede de segurança sugerida pelo guardião do próprio Gatekeeper: `else if (h &&
  h.showToast) {...} else if (tg) { tg.showAlert(msg); }` — se algum chamador futuro esquecer de
  propagar `h`, a tela não quebra silenciosamente, só volta a mostrar o alerta nativo do Telegram.
- [x] Guardas de CSP verdes; `node -c app.js`/`screens_read.js`; detector `impeccable` (zero
  achados novos); suíte completa verde (1904 passed, 6 skipped).
- [x] Commit.

## Task 3: Gate manual da Fase 10 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-14-feedback-nativo.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify — dono publica manualmente). Netlify ficou sem
  cota no meio do gate; migração definitiva pra GitHub Pages (`git subtree split`,
  `https://gvom.github.io/gatekeeper-suite/`), `GATEKEEPER_MINIAPP_STATIC_URL` atualizado, daemon
  reiniciado — decisão do dono, não volta pro Netlify quando a cota liberar.
- [x] Gate manual com o dono no Telegram real:
  1. Forçar uma validação — toast âmbar aparece, some sozinho, NÃO é a caixa de diálogo do
     Telegram. — [x] confirmado (só após corrigir cache-busting e migrar de host — achado fora do
     plano original, ver gate doc)
  2. Gravar uma config com sucesso — toast verde de sucesso. — [x] confirmado
  3. Confirmação bloqueante CONTINUA sendo o diálogo nativo do Telegram (`tg.showConfirm`) — não
     virou toast. — [x] confirmado
  4. Nenhuma regressão nos fluxos já aprovados (Rodada 1 + Fases 6-9). — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260909-14-feedback-nativo.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 10 fechada: escrever
`docs/superpowers/plans/2026-09-0X-miniapp-ux-11-multi-sessao.md` (Fase 11 — Home lista várias
decisões, Status lista todas as sessões).
