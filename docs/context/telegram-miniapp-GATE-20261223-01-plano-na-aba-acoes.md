# GATE-20261223-01 — Decisão de plano não aparece na aba Ações

**Estado:** aberto. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

A decisão "executar, modificar ou abrir na Mini App" só aparece no chat; falta na aba Ações.

## Causa

- **Provado:** o card vence em 300 s (`decisionTimeoutSeconds`) e `inbox.close` o remove. Em 22/12 o plano saiu 15:18:29, venceu 15:23:31 e a aba Ações foi aberta às 15:23:53: vazia.
- **Provado:** `plan_gate._so_botoes` chama `_marca_card_enviado` mesmo quando `ask()` falhou. Em 22/12 12:52:55, com o broker inalcançável, o aviso de reserva foi suprimido como "ja enviado".
- **Provado:** `plan_review/telegram.py:169` lê `CLAUDE_SESSION_ID`, que o Claude Code não define. O card sai sem sessão e a tela cai em `plan/current`, global.

## Mudança

- Levar `request.session_id` no `context` em `plan_review/manual.py:49` e usá-lo em `telegram.py:169`.
- `Answer` ganha `delivered`; o dedup só grava quando a entrega aconteceu.
- O fim do prazo de 300 s fica na Fase 6 (ticket 23).

## Testes

- Broker fora: não grava dedup e o aviso de reserva sai.
- Card com a sessão certa; duas sessões com plano ao mesmo tempo não se misturam.

## Risco

Baixo. O dedup mais estrito pode repetir um aviso quando a entrega é incerta.

## Aceite

- [ ] Plano pendente aparece em Ações com Executar, Modificar e Abrir.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
