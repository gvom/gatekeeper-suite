# GATE-20261222-03 — Resposta perdida em pergunta com prévia

**Estado:** corrigido no código, com testes. Falta reinstalar e conferir ao vivo.

## O que aconteceu
- 22/12, 15:35:49: o Claude fez uma pergunta com `preview` nas opções, na sessão `563bf1c0`.
- 15:37:58: o dono respondeu pela Mini App.
- 15:37:59: o Claude Code 2.1.355 recusou a chamada ("Only an option's label and description are shown here,
  not previews") e descartou a resposta. O dono respondeu tudo de novo às 15:39.

## Causa
O hook devolvia a pergunta inteira em `updatedInput`, com as respostas e também com o `preview`. A recusa veio
logo depois dessa devolução.

## Correção
`_question_without_previews`, chamada em `_emit_question_output`, tira o `preview` só da saída do hook. Vale para
`PreToolUse` e `PermissionRequest`. A prévia continua indo para a Mini App, e a chave que liga pergunta e
resposta não usa esse campo.

## Não confirmado
- Se o Claude Code confere a pergunta devolvida pelo hook ou a original. O horário da recusa aponta para a
  devolvida. Se for a original, a correção não basta, e o hook terá de recusar a pergunta antes de enviá-la.
- Se a recusa vale sempre ou depende de configuração: só havia uma pergunta com prévia no histórico recente.

## Conferir ao vivo
22/12, segunda tentativa: não deu para testar. O Claude informou que o `AskUserQuestion` daquela sessão só aceita
`label` e `description`, e perguntou sem prévia. A resposta chegou. O caso original surgiu porque o roteiro de
teste mandava preencher `preview`; no uso normal, com esse formato, ele não deve aparecer. A correção fica como
proteção, coberta por testes e sem prova ao vivo.
