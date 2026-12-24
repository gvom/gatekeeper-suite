# GATE-20261223-07 — Plano: erro ao abrir, botões, execução e edição

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 2 e 8. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Abrir plano pendente na Mini App dá erro; faltam botões de editar e aprovar; os do chat não funcionam; Executar não inicia a execução. Conferir a tela contra o Plannotator.

## Causa

- **Provado (reproduzido):** `screens_sessions.js:243` faz `window.GK_UI = {...}` e apaga o objeto de `app.js:379`. Com card aberto: `TypeError: window.GK_UI.decisionControl is not a function`. Entrou em `900df42`.
- **Provado:** no vencimento, `governor/remote.py:ask` retorna sem tirar o teclado. Em 22/12, 6 cliques chegaram depois do prazo e nenhum foi lido.
- **Não provado:** por que o terminal segue esperando após Executar. Lacuna conhecida: `gatekeeper.py:10517` sai sem decidir no `PermissionRequest` de `ExitPlanMode`.
- **Deduzido da doc, não testado:** com `planFilePath`, o Claude Code relê o arquivo e ignora o plano do `updatedInput`.

## Mudança

Fase 2:
- `Object.assign(window.GK_UI || {}, {...})`; erro de render separado de erro de rede.
- Ao vencer: editar a mensagem e tirar os botões; responder clique órfão; tolerar falha transitória até o prazo.
- Responder o `PermissionRequest` de `ExitPlanMode` com `build_output` e o input completo, se hash e sessão conferem. Se a sonda mostrar que não basta: o turno termina e a aprovação chega pelo `session_inbox`, com texto fixo e hash.

Fase 8 (referência: Plannotator):
- editar o Markdown em `planFilePath` (após `_is_plan_file` e `realpath`), autorizando o novo hash;
- aprovar com notas; anotar trecho selecionado; diff entre versões; barra de decisão fixa; tabelas e negrito;
- texto guardado 30 dias, redigido por `secret_patterns.py`; o redigido nunca sobrescreve o original.

## Testes

- `tests-node`, com stub de DOM: os 5 scripts na ordem do `index.html`, card aberto exige os botões.
- Clique após o prazo responde "expirou"; uma falha de rede não encerra a espera.
- Reenvio aprovado gera allow; hash diferente e plano de subagente não.
- Limpeza dos textos após 30 dias.

## Risco

Médio a alto na autorização: vínculo com hash e sessão é obrigatório.

## Aceite

- [ ] (gate) Executar fora do terminal inicia a implementação; botões do chat respondem, inclusive vencidos; plano editável.

## Execução

- Baseline vermelha: 19 falhas em `tests-node` e 16 em `tests/test_plan_delivery_r12.py`, somando os tickets 01, 04, 07, 09 e 19.
- Implementado (Fase 2): `GK_UI` deixa de ser sobrescrito, e os botões da tela de plano voltam; card vencido perde os botões e o clique atrasado recebe resposta (`suite_core/ask_registry.py`); falha de rede não encerra a espera; `_approved_plan_output` responde o `PermissionRequest` de `ExitPlanMode` quando hash e sessão conferem.
- Não provado: se esse allow basta para iniciar a execução ao vivo. Depende da sonda da Fase 0.
- Fase 8: `plan_review/edits.py` aplica os trechos editados sobre o texto original e grava em `planFilePath`; `plan_review/texts.py` guarda cada versão por 30 dias, com segredos mascarados; a tela ganhou edição, notas, anotação de trecho, comparação com a versão anterior, tabelas e barra de decisão fixa.
- Edição que não puder ser gravada vira devolução ao agente com os trechos, nunca aprovação do texto antigo. Card sem a marca `payload.edits` recusa edição e nota.
- Baseline vermelha da Fase 8: não registrada. Os 6 achados da revisão (2 altos) foram corrigidos com teste.
- Suíte completa após a última mudança: 3131 passaram, 1 falhou (`test_the_real_transcript_yields_human_messages`, falha anterior à rodada); autoteste 857 OK; Node 101 OK.
- Gate ao vivo: pendente, após a Reinstalação 1.
- Conferência final (`31ba099`): Executar na aba Ações abre o plano, com aviso, quando há edição ou nota guardada no aparelho; antes rodava o plano original.
