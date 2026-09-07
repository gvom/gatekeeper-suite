# GATE-20260907-05 — Fase 2 do redesign de UX: paridade do modo autônomo na tela `permission`

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Fase 2) — `docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md`
**Área:** Telegram Mini App — canal de estado (A/U/B/C) no Decision Inbox, rota `POST cards-action`, botões de estado na tela `permission`
**Estado:** APROVADO 2026-09-07

## Ambiente
- Página estática: https://glittery-syrniki-9a40a6.netlify.app/ (republicada duas vezes durante o gate — botões de estado, depois o fix de latência do polling)
- Túnel: cloudflared quick tunnel (URL rotativa; daemon reiniciado três vezes durante o gate — Task 4.5 do plano, Task 4.6 do plano)
- Bot/chat: dono único; cards sintéticos gerados via script isolado (`remote_ask()` com evento sintético, nada executado de verdade) para não interferir na sessão de trabalho

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Pedido de permissão real → Mini App → "Ativar automático" | Autônomo liga, estado bate com o que o chat mostraria | Dono confirmou funcionando após o fix de latência do polling (Task 4.5 desta fase) | ✅ |
| 2 | Com autônomo ativo, "Subir piso"/"Descer piso" | Piso move, refletido na tela sem sair dela | Primeira tentativa "não é utilizável" (latência de polling — Task 4.5); segunda tentativa bateu rate limit por reconsulta rápida demais (refinado); terceira tentativa confirmada: "Sim, atualizou (esperado)" | ✅ (após dois refinos) |
| 3 | "Desligar automático" desliga | Rótulo volta a "Ativar automático" | Primeira tentativa revelou que o botão de abrir a Mini App sumia da mensagem do chat (Task 4.6); após corrigir, dono confirmou: "Sim (esperado)" | ✅ (após fix) |
| 4 | Depois de ações de estado, decisão final (Allow/Deny/Local) continua funcionando | Decide e fecha normalmente | Dono confirmou: "Sim, decidiu e fechou (esperado)" — decisão real via Mini App: `allow` | ✅ |
| 5 | Regressão: chat puro (`GATEKEEPER_MINIAPP_ENABLED=false`) com A/U/B/C do chat inalterado | Nenhuma diferença de texto/comportamento | Aceito via suíte automatizada (mesmo padrão do gate da Fase 4 do Arco C original, item de isolamento) — suíte completa verde em todas as rodadas desta fase (1895 passed, 6 skipped), nenhum teste do caminho do chat regrediu | ✅ (via suíte) |

## Achados fora do plano original (corrigidos durante o gate)
- **Task 4.5a:** `sendState` reconsultava o card uma única vez, logo após o `POST cards-action`,
  mas o laço de `_remote_ask_legacy` só reavalia a ação pendente a cada volta do seu próprio
  polling do Telegram (~5-10s). A tela mostrava estado desatualizado, parecendo travada. Corrigido
  expondo `pending_state_action` em `GET cards/<id>` e fazendo a tela reconsultar com espera.
- **Task 4.5b (refino):** a primeira versão do polling (8 tentativas de 700ms) multiplicava
  requisições o bastante para bater no mesmo rate limit anônimo (`ANON_LIMIT_PER_MIN=30`) que
  motivou o fix. Trocado por 3 tentativas espaçadas (6s/3s/3s).
- **Task 4.6:** `_permission_keyboard` só anexa a linha `web_app` (botão de abrir a Mini App) com
  `card_id`, mas os dois pontos que reeditam o teclado após uma ação de estado — o do callback do
  chat (pré-existente, Arco C original, Task 14/15) e o novo canal da Mini App desta fase —
  chamavam a função sem esse argumento. O botão sumia da mensagem do chat depois do primeiro toque
  em qualquer botão de estado. Corrigido nos dois call sites.

Todos os achados foram tratados como sub-tarefas dentro do escopo já autorizado da Fase 2 (mesma
área já tocada pelas tasks correspondentes), documentados no próprio plano formal, cada um com
suíte completa verde e reteste ao vivo confirmando a correção.

## Pendências
- Nenhuma bloqueante. O rate limit anônimo (`ANON_LIMIT_PER_MIN=30`, `api_server.py`) é
  infraestrutura pré-existente e correta (proteção contra abuso); o ajuste do polling nesta fase
  reduz a chance de uma sequência normal de toques bater nele, mas o limite em si não foi alterado
  — fora do escopo desta fase.
