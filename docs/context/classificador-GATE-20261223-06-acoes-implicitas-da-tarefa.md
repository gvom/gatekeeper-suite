# GATE-20261223-06 — Bloqueio de ações que fazem parte da tarefa

**Estado:** aberto. **Fase:** 1. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Pedido "corrigir conflitos dos PRs e implementar 2 tickets do Jira": o Gatekeeper bloqueou publicar os PRs e mudar o status do ticket, exigindo pedido expresso. Corrigir esse caso e os do mesmo tipo.

## Causa

- **Provado:** o classificador não recebe a intenção. `build_prompt` (`:3404`) e `_get_session_intent` (`:3871`) leem `intent_log`/`active_task` de `gatekeeper_session.json`, que só tem `history` e `modified_files_session`.
- **Relatado por uma investigação, sem segunda confirmação:** `intent_recorder.py` ainda grava em `qwen_guardian_session.json`.
- **Provado:** o resolvedor autônomo usa só a última mensagem (`_session_goal`, `:6148`). O "objetivo" saiu como "continue de onde parou" e `/clear`.
- **Provado:** o comando é cortado em 600 caracteres sem aviso (`:6202`); 19 de 19 negações Bash por "truncado" tinham mais de 600.
- **Provado:** o prompt manda perguntar em push (`:1529-1530`, `:1585`, `:1607`).
- **Provado, risco oposto:** o pré-filtro (`:2382-2400`) libera `gh pr merge`, `gh … && curl` e `git push origin HEAD:master`. Um `ask` do LLM para `--force` ou `mcp__*` vira allow no autônomo (`:6376`).
- **Não provado:** o bloqueio exato do Jira; não há decisão `mcp__*` na auditoria retida.

## Mudança

Ordem obrigatória: endurecer (1 e 2) antes de liberar.
1. `gh` só em comando único com subcomandos fechados; push recusa branch protegida, `+refspec`, `--delete`, `--mirror`, force e destino não resolvido. Subir o tier de force-push e de escrita `mcp__*`.
2. `guard_state` para escrita em toda a árvore `gatekeeper-suite/` instalada e em `projects/**/*.jsonl`; mutações de governor, link, papel, modo, pausa e config por ferramenta também. Leitura não conta.
3. `_task_context(event)`: últimos 5 pedidos humanos do transcript, sem "continue", `<command-*>` e `<bash-*>`. Plano e manifesto só como dado delimitado para o LLM.
4. Comando em até ~6k redigidos, com marcador de corte; edições como diff.
5. `_is_implied_delivery`: commit, push de feature, `gh pr create/edit/comment`, comentário/transição de ticket citado pelo humano. Merge, deploy e exclusão nunca.
6. Regras contextuais fora do cache; decisões com contexto levam sessão e hash do contexto na chave (`:1712`).

## Testes

Por `make_decision`, nos pisos `balanced` e `open`.
- Positivos: push em `feat/x`; PR; transição de ticket citado; objetivo mantido após "continue".
- Negativos: `--force`, `HEAD:master`, `+main`, `gh pr merge`, `gh … && curl`, `jira_delete_issue`, ticket citado só em plano/manifesto, segredo no corpo do PR, allow de outra sessão via cache, linha forjada no transcript, `governor off` por ferramenta.

## Risco

Alto: é o caminho de permissão. MCP hoje só chega por `PermissionRequest`; o limite fica registrado aqui.

## Aceite

- [ ] Commit, push de feature, PR e ticket citado passam sem confirmação.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
