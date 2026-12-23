# GATE-20261223-23 — Responder no terminal ou no Gatekeeper, ao mesmo tempo

**Estado:** aberto. **Fase:** 6. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Exibir interações no terminal e no Gatekeeper ao mesmo tempo; responder em qualquer lugar resolve em todos, sem expiração.

## Causa

- A espera acontece no `PreToolUse`, antes de o diálogo existir; por isso há prazo.
- **Medido na 2.1.280** ([GATE-20260923-01](permissoes-remotas-GATE-20260923-01-askuserquestion-280-e-cobertura.md)): o diálogo aparece enquanto o hook `PermissionRequest` roda, e a decisão dele o fecha. Permissão e pergunta.
- **Documentado, não testado:** plano.
- **Não verificado:** o que acontece com o hook se o terminal responder primeiro; teto de timeout.

## Mudança

- `PreToolUse` não espera; `PermissionRequest` espera até 96 h (`install.py:643-647`), só a espera humana. Vencer nunca vira allow; hash e sessão revalidados no clique.
- O mod encerra o card quando o terminal responde primeiro. Card órfão fecha com a sessão.
- Flag `GATEKEEPER_DUAL_SURFACE`, só no modo híbrido: no legado, a espera seguraria o lease do Telegram.
- Ordem: perguntas, permissões, planos. Autônomo não muda.

## Testes

- Remoto primeiro, terminal primeiro, clique duplo, hook morto, card órfão, hash diferente, plano de subagente.

## Risco

Alto: caminho de aprovação. Flag desligada até o gate.

## Aceite

- [ ] Pergunta, permissão e plano: responder em um lugar resolve no outro, nos dois sentidos. Tipo que falhar na sonda fica "parcial".

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
