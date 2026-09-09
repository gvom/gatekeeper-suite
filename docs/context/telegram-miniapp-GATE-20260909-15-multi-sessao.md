# GATE-20260909-15 — Fase 11 do redesign de UX (Rodada 2): multi-sessão

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 2, Fase 11) — `docs/superpowers/plans/2026-09-09-miniapp-ux-11-multi-sessao.md`
**Área:** Telegram Mini App — `session_id` no Decision Inbox, `pending()`/`sessions` como listas completas, Home lista várias decisões, Status lista todas as sessões
**Estado:** APROVADO 2026-09-09

## Ambiente
- Página estática: GitHub Pages (`https://gvom.github.io/gatekeeper-suite/`), publicada via
  `git subtree split --prefix=miniapp/web` + push pra `gh-pages` (feito diretamente nesta sessão,
  sem pedir publicação manual — ver memória `miniapp-host-github-pages`). Cache-busting bump pra
  `?v=11`.
- Backend: mudança real (`decision_inbox.py`, `routes.py`, `gatekeeper.py`,
  `plan_review/telegram.py`) — reinstalado e daemon reiniciado antes do gate.
- Bot/chat: dono único; dois cards de permissão sintéticos abertos em paralelo (`remote_ask()`
  real, evento sintético, nenhuma ferramenta executada) pra testar a listagem múltipla.

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Dois cards de permissão sintéticos abertos ao mesmo tempo → aba Home | Dois avisos de decisão pendente, não só o mais recente | Dono confirmou: "Dois avisos (esperado)" | ✅ |
| 2 | Aba Status, com mais de uma sessão com fase aberta | Seção "Sessões ativas" lista mais de uma sessão | Dono confirmou: "Aparece com várias sessões" | ✅ |
| 3 | Regressão — Rodada 1 + Fases 6-10 | Navegação, componentes, toasts, paleta continuam funcionando | Dono confirmou: "Tudo funciona (esperado)" | ✅ |
| 4 | Cards sintéticos — decisões reais | Decisões registradas corretamente pelo backend, cada card independente | Card 1: `deny` — "[REMOTE] negado remotamente pelo dono"; Card 2: `allow` — "[REMOTE] aprovado remotamente pelo dono" | ✅ |

## Achados fora do plano original
Uma regressão encontrada e corrigida DURANTE a Task 1 (não sobreviveu até o gate): o fixture
`_falso` do harness próprio de `gatekeeper.py` (`gatekeeper/test_gatekeeper.py`) mockava
`_question_ask_remote` com a assinatura antiga, sem `session_id` — quebrava 8 checks do harness
(`AskUserQuestion: answers, acentos, manifesto`). Corrigido antes de fechar a Task 1; suíte
completa e harness próprio voltaram a verde antes de qualquer commit daquele ponto em diante.

## Pendências
Nenhuma bloqueante. Com a Fase 11 fechada, a Fase 12 (texto livre em `permission`, destravar
config, gate final consolidado) pode começar — última fase da Rodada 2.
