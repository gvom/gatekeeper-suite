# GATE-20261014-07 — Live e home atualizam sozinhas; piso como select (Rodada 11, Fase 6)

**Pai:** [GATE-20261010-12](telegram-miniapp-GATE-20261010-12-ui-plannotator.md) (UI da Rodada 10).

## Sintomas

1. A tela live não mostrava logs novos. Era preciso recarregar.
2. Na home, ligar ou desligar o live não mostrava nem escondia o botão "Ver live" até recarregar.
3. Na tela de decisão, com o autônomo ativo, apareciam botões de subir e descer o piso.

## Causas

**Live**
- O polling de 3s funcionava, mas:
  - `live_mirror.render` só lê entradas `assistant` completas. Durante ferramentas longas e
    subagentes, o texto não muda.
  - O initData vence em 1h, e o 404 vazio era engolido pelo `.catch`.
  - O timer só nascia se a primeira chamada desse certo.
  - Um timer criado depois de trocar de tela vazava para a tela seguinte, porque não havia token.

**Home**
- `liveSwitch` só gravava `s.live` e não redesenhava a barra de ações.
- `ocupado()` considerava o checkbox tocado como "em edição", e o foco continuava nele. Com isso
  a home não redesenhava mais.

**Decisão**
- Os botões U/B do `cards-action` ficavam sempre visíveis e passavam pelo laço do hook, que leva
  6–12s.

## Correção

**`app.js`**
- `poll(ms, fn, {immediate})`:
  - token de tela (`screenToken`, incrementado em `stopTimers`), para não vazar;
  - uma chamada por vez;
  - pausa com `document.hidden`;
  - recuo exponencial até 30s depois de erro.
- Em erro com o initData vencido (`auth_date` lido do próprio `initData` assinado), mostra um toast
  único: "A sessão do app venceu (1h). Feche e reabra…".
- Tela de decisão:
  - sai subir/descer piso;
  - entra o select de piso compartilhado (`window.GK_UI.floorSelect`), **visível só com o autônomo
    ativo**;
  - grava direto em `POST sessions-auto/<sid>`, de forma síncrona e respeitando o piso fixado;
  - baixar o piso pede confirmação.

**`screens_sessions.js`**
- Home e live usam `h.poll`. O live nasce já com `immediate`.
- `liveSwitch` tira o foco e redesenha só a barra de ações do card (`card.replaceChild`).
- `ocupado()` ignora checkbox e select.

**`live_mirror.render(..., activity=True)`**, só na rota `live/<sid>`:
- acrescenta a primeira linha de cada `tool_result` (`  ⎿ …`);
- acrescenta as últimas ferramentas dos subagentes ativos (`<sessao>/subagents/*.jsonl` alterados
  nos últimos 10 min);
- o chat do Telegram chama sem `activity` e **não muda**.

**Cache:** `?v=32`.

## Testes

| Caso | Antes → depois |
|---|---|
| `render` com `tool_result` | ausente → presente só com `activity` |
| Subagente ativo | ausente → `↳ subagente ● Grep(...)` |
| Estático: `poll` com token/hidden/recuo, live sem `h.every`, `replaceChild`, checkbox fora do `ocupado` | — → presente |
| Estático: select de piso só com autônomo, sem `permFloorUp` nem `sendState('U')` | — → presente / ausente |

**Suítes:**
- `test_live_mirror` + `test_live_por_sessao`: 29 passed.
- Estáticos: 14 passed.
- `npm test`: 28 passed.
