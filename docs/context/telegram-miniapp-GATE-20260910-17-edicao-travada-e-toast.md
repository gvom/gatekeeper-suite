# GATE-20260910-17 — Fase 13 do redesign de UX (Rodada 3): edição travada por card + toast reposicionado

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 3, Fase 13) — `docs/superpowers/plans/2026-09-10-miniapp-ux-13-edicao-travada-e-toast.md`
**Área:** Telegram Mini App — cada card de config nasce travado (botão Editar/Salvar), toast reposicionado pro topo com 5s de duração
**Estado:** APROVADO 2026-09-10

## Ambiente
- Página estática: GitHub Pages, publicada via `git subtree split` (5 rodadas de publicação nesta
  fase: v=13 a v=15, cada uma investigando/corrigindo um achado do gate).
- Backend: nenhuma mudança nesta fase (só `miniapp/web/`).
- Bot/chat: dono único; cards de permissão sintéticos (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada) — vários expiraram durante as investigações longas do gate,
  recriados a cada vez.

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Card de config nasce travado, botão Editar aparece | Controles não respondem, botão visível no topo-direita | Confirmado (após identificar que o teste inicial caiu dentro da janela de cache de 10min do GitHub Pages) | ✅ |
| 2 | Editar destrava; editar UM campo salva imediato sem re-travar sozinho | Card continua destravado pro próximo campo | Confirmado | ✅ |
| 3 | Salvar re-trava; controles travados ficam cinza; camada de desfoque sobre o conteúdo (exceto botão) | Visual de bloqueio claro, ainda legível atrás | Confirmado | ✅ |
| 4 | Toast aparece no topo da tela, ~5s de duração | Reposicionado, não mais perto da barra de navegação | Confirmado | ✅ |
| 5 | Categoria expandida não fecha mais sozinha ao editar campo dentro dela | Permanece aberta | Confirmado (após corrigir a causa real, ver Achados) | ✅ |
| 6 | Barra de categoria: seta na direita, gira ao expandir/colapsar; conteúdo em caixa visual | Redesenho conforme pedido | Confirmado | ✅ |
| 7 | Regressão — Rodadas 1-2 inteiras | Navegação, identidade visual, componentes nativos, multi-sessão continuam funcionando | Confirmado | ✅ |
| 8 | Card sintético — decisão real | Decisão registrada corretamente | `allow` — "[REMOTE] aprovado remotamente pelo dono" | ✅ |

## Achados fora do plano original
- **Diagnóstico errado corrigido a tempo.** O primeiro relato do dono ("a Mini App fecha sozinha
  ao editar qualquer campo") foi investigado com a hipótese de o Telegram Android interpretar a
  reconstrução do DOM como gesto de fechar — corrigido com `setTimeout(onDone, 0)`. O dono
  esclareceu depois: não era a Mini App fechando, era a categoria (`<details>`) colapsando. O fix
  errado foi revertido; a causa real — `<details>` sempre nasce fechado a cada reconstrução total
  da tela que `onDone` dispara após CADA escrita — foi corrigida com `categoryOpenState`
  (persistência análoga a `cardEditState`, mesmo padrão já usado pro card travado).
- **Redesenho da barra de categoria**, pedido pelo dono no mesmo gate: marcador nativo do
  `<details>` removido, ícone de seta próprio (gira 180° via CSS) posicionado à direita da barra;
  conteúdo expandido ganha caixa visual própria (`.cat-content`).
- **Acabamento visual da trava por card**, pedido no mesmo gate: controles travados (switch,
  range) ficam cinza em vez do acento de marca; nova camada `.card-lock-overlay` com leve desfoque
  cobre o `.card-body` quando travado (nunca o cabeçalho com o botão Editar/Salvar).
- **Múltiplos ciclos de cache do GitHub Pages** (10 minutos, `Cache-Control: max-age=600`)
  atrasaram a validação de cada achado — vários "não funciona" reportados eram, na prática, código
  antigo ainda em cache. Confirmado pedindo pro dono checar se a APARÊNCIA mudou antes de aceitar
  um "não funciona" como bug real.

## Pendências
Nenhuma bloqueante. Com a Fase 13 fechada, a Fase 14 (stepper numérico) pode começar.
