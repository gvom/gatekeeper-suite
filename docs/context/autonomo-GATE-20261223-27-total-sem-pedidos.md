# GATE-20261223-27 — Autônomo total sem pedidos ao dono

**Estado:** implementado; gate ao vivo pendente. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

No Autônomo total, nada deve esperar o dono, exceto ação em produção. Estar vinculada a outra sessão não torna uma sessão de produção: quem informa isso é o dono.

## Mudança

| Situação | Antes | Agora, no Autônomo total |
|---|---|---|
| Plano pronto | Cartão e diálogo no terminal | Liberado no `PermissionRequest`, com aviso sem botões. `allowedPrompts` sai: cada comando segue pelo guardião |
| Servidor MCP pede confirmação ou dados | Pergunta remota ou terminal | `decline` e aviso |
| Sessão insiste na pergunta, ou para com lista incompleta | Cartão com botões | Só aviso; o desfecho fica `incomplete` |
| Produção em vínculo comum | Cartão | Fluxo normal do guardião |
| Produção em vínculo com papel `production` | Cartão | Igual, em qualquer modo |

- Autônomo total é ligado com piso `open`. Manual e Autônomo (`balanced`) não mudam nas três primeiras linhas; a regra de produção muda em todos os modos.
- Revisão de plano ligada, ou com configuração ilegível: a revisão continua decidindo.
- Papel adulterado conta como produção.

## Limites

- Em vínculo comum, deploy pedido por par passa pelas mesmas regras de qualquer deploy: no autônomo, é negado se o dono não pediu.
- Erro interno na regra de produção, numa sessão vinculada, ainda vira pergunta.
- Não provado ao vivo: precisa de reinstalação.
