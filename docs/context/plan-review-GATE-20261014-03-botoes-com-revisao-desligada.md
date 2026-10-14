# GATE-20261014-03 — Plano pronto com botões no Telegram, mesmo com a revisão desligada (Rodada 11, Fase 2)

## Sintoma

Quando o plano ficava pronto, o dono recebia só o aviso "plano pronto", sem Executar, Pedir mudanças
ou Auto revisar.

## Causa

- `~/.claude/gatekeeper-suite/plan_review.json` tinha `enabled: false`. A reinstalação de 13/10
  manteve esse valor (`install.py:apply_plan_review` mantém o valor atual quando não há flag).
- Com isso, `plan_gate.py` saía inerte (`if not configuracao.is_active(): return 0`). Sobrava só
  `_notify_plan_ready` do gatekeeper, que manda o aviso com um botão para a Mini App.
- `plan_review.db` não registrava ciclo desde 02/09.

## Correção (decisão do dono: botões sempre)

- `PlanReviewConfig.remote_buttons` (`remoteButtons` no JSON, padrão `true`) e `buttons_only()`.
- `plan_gate._so_botoes`: com a revisão desligada e o canal Telegram disponível, roda
  `resolve_manual`:
  - Executar → `allow` + `updatedInput`;
  - Pedir mudanças → `deny` com o texto em `additionalContext`;
  - Auto revisar → só aparece se `panelEnabled`;
  - sem resposta → `defer`: o terminal decide.
- Nesse modo nada é fail-closed. Payload estranho, canal fora ou erro devolvem o caso ao prompt
  nativo, e PostToolUse continua inerte.
- `suite_core/plan_notice.mark_buttons_sent` grava a mesma chave do dedup de
  `_notify_plan_ready` (sha256 de `sid:plano`, 16 hex, em `gatekeeper_plan_notify.json`), para o
  aviso solto não sair depois do card.
- `install.py` preserva `remoteButtons` e, com a revisão desligada, avisa que os botões continuam
  saindo.

## Testes (`tests/test_plan_gate.py::RemoteButtonsTests`)

| Caso | Antes | Depois |
|---|---|---|
| Revisão off + canal, Executar | sem saída (inerte) | `allow` + `updatedInput` |
| Revisão off, sem resposta, `onUndecided: deny` | inerte | `defer` (nunca bloqueia) |
| Pedir mudanças | inerte | `deny` com o texto |
| `remoteButtons: false` | — | inerte, nenhuma pergunta |
| Canal indisponível | — | inerte, sem criar o banco |
| Card enviado | aviso solto também saía | chave de dedup gravada (contrato com o gatekeeper) |

Suítes de plano: 477 passed. Instalador: 37 passed.
