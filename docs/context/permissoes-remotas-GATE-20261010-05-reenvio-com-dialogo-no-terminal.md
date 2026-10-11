# GATE-20261010-05 — Permissões e decisões voltam ao Telegram (Rodada 10, Fase 2)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 2.
**Decisão do dono:** reenviar com botões quando o pedido remoto venceu e o diálogo ficou no terminal.

## Sintoma

Algumas permissões e decisões pararam de chegar no Telegram e apareciam só no terminal.

## Causas (log de 30/09 a 10/10)

O mesmo tool call chega duas vezes: primeiro como `PreToolUse` e, se for perguntar, como
`PermissionRequest`, que é quando o diálogo nativo já está aberto no terminal.

1. **Permissão.**
   - O pedido do `PreToolUse` vence `GATEKEEPER_REMOTE_TIMEOUT` (200s) sem resposta.
   - O `PermissionRequest` seguinte registrava `pedido recente desta chamada ja venceu; ask local
     sem reenviar`.
   - Do Telegram só saía o `[TERMINAL-WAIT]`, em texto puro e sem botões.
   - Ocorrências: 15 timeouts e 5 "já venceu".
2. **Pergunta (`AskUserQuestion`).**
   - O formulário remoto vence e o `PermissionRequest` registra `sem resposta gravada; terminal
     decide`.
   - Ocorrências: 4 casos, seguidos de `[TERMINAL-WAIT]`.

Fora do escopo desta fase, mas registrado:
- **Modo autônomo no piso `open`:** resolve sem perguntar a ninguém, como projetado
  (`[AUTO-RESOLVE]`).
- **Matcher do `PreToolUse`:** não cobre PowerShell, WebFetch e `mcp__*`. Essas ferramentas só
  chegam ao Telegram pelo `PermissionRequest`. O dono não escolheu ampliar a cobertura.
- **Plano (`ExitPlanMode`):** o `[PLAN-READY]` é só um aviso; a decisão fica com o `plan_gate`.

## O que mudou (`gatekeeper/gatekeeper.py`)

- **`_remote_ask_legacy`:** no `PermissionRequest`, um pedido vencido é encerrado (teclado retirado
  com `_remote_ask_expire`) e sai um card **novo** com botões. A espera usa um prazo novo. A resposta
  decide o diálogo nativo. O card ainda vivo continua reaproveitado sem segundo envio, que é a
  proteção contra pergunta dupla. No `PreToolUse` nada muda.
- **`_question_resend_on_dialog`:** no `PermissionRequest` de `AskUserQuestion` sem resposta gravada,
  o formulário é reenviado. O prazo é `min(REMOTE_TIMEOUT, resto do hook − 15s)`, e o reenvio só
  acontece se houver pelo menos 10s. A resposta sai em `decision.updatedInput`.
- **Exceções:** não há reenvio quando o dono tocou "decidir no terminal" (`_QUESTION_LAST_EXIT`
  grava `local` e o registro fica com `source=dono-local`), nem quando a sessão está em modo
  autônomo.

## Verificação

| Caso | Antes → depois |
|---|---|
| `PermissionRequest` com pedido vencido | `ask` sem envio → card novo, clique decide `allow` |
| card antigo | sem mudança → teclado retirado (mensagem 900 editada) |
| `PermissionRequest` com card vivo | sem reenvio → sem reenvio (preservado) |
| pergunta sem resposta no `PermissionRequest` | se abstém sem envio → reenvia; resposta vira `allow` com `answers` |
| dono escolheu terminal | — → não reenvia, se abstém |

- `gatekeeper/test_gatekeeper.py`: 840 OK / 0 FAIL. Com o código antigo: 5 FAIL nos casos novos.
- Dois testes antigos fixavam o comportamento que o dono pediu para mudar ("2a passagem nao reenviou
  mensagem" e "PermissionRequest nao reenvia formulario"). As expectativas foram atualizadas, com
  comentário.
- `python -m pytest tests/`: 2070 passed. O teste ambiental do transcript real ficou de fora.
