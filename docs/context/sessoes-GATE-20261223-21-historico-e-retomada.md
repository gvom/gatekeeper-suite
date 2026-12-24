# GATE-20261223-21 — Histórico e retomada de sessões

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 9. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Ver o histórico de sessões, concluídas ou não, e retomar as não concluídas mesmo encerradas.

## Causa

- Não existe índice de sessões passadas; todas as rotas exigem sessão viva. `session_spawn.build_argv` não aceita `--resume`.
- Varrer transcripts a cada consulta é inviável: 250 arquivos passaram de 100 s.
- `GATEKEEPER_MINIAPP_SPAWN` está `false` nesta máquina; o dono autorizou ligar.

## Mudança

- `suite_core/session_history.py`: sid, pasta, título redigido, início, fim, resultado; 30 dias; sem prompts. Alimentado por SessionStart e Stop.
- `GET sessions-history` paginado; tela com filtro.
- `POST sessions-reopen/<sid>`: `claude --resume` na pasta do índice, reusando `session_spawn` (lista de pastas, env filtrado, sem shell).
- Recusa sessão viva, concluída, sem transcript ou cuja pasta não existe mais. A pasta vem do índice, nunca do cliente.

## Testes

- Cada recusa; paginação; limpeza aos 30 dias; sessões `sdk-*` e `.claude-mem` fora.

## Risco

Médio: abre processo no PC por comando remoto. Limite de 3/min mantido.

## Aceite

- [ ] Não concluída e fechada reabre; concluída não oferece.

## Execução

- `suite_core/session_history.py`: índice local de 30 dias, sem o texto dos pedidos e com o título mascarado. Começa vazio: sessões anteriores à instalação não aparecem.
- Mini App: tela Histórico com filtro; só a sessão fechada e não concluída oferece Retomar. `session_spawn.reopen` abre `claude --resume` na pasta do índice, nunca na que veio no pedido.
- Recusa sessão viva, concluída, sem transcript ou cuja pasta não existe mais. Não há lista de pastas permitidas aqui: só reabre onde a sessão já rodou. Um segundo toque é recusado.
- Baseline vermelha: não registrada. Achados da revisão corrigidos com teste.
- Suíte completa após a última mudança: 3131 passaram, 1 falhou (`test_the_real_transcript_yields_human_messages`, falha anterior à rodada); autoteste 857 OK; Node 101 OK.
- Falta: ligar `GATEKEEPER_MINIAPP_SPAWN` depois da Reinstalação 3 (autorizado pelo dono).
- Não provado: `claude --resume <sessão> -- "<texto>"` pelo Windows Terminal.
- Gate ao vivo: pendente.
