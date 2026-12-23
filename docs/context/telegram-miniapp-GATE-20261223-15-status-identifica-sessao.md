# GATE-20261223-15 — Status não identifica a sessão

**Estado:** aberto. **Fase:** 5. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Status diz que não identificou sessão e o relatório cobre globalmente, com sessão em execução.

## Causa

- **Provado:** `default_payload()` (`session_status.py:220-250`) só procura manifestos abertos. Em 23/12 a sessão viva não tinha manifesto e a tela mostrou outra, parada havia 11,8 h, como `running`.
- **Provado:** `_inflight()` conta ferramentas de todas as sessões; `record_start` não grava a sessão e `record_end` remove a mais antiga de qualquer uma (`inflight.py:19-42`).

## Mudança

- Partir de `session_registry.live_sessions()`; manifesto só complementa.
- Rota `status/<sid>` e seletor de sessão.
- Gravar e encerrar por sessão em `inflight.py`, `governor_barrier.py` e `governor_inflight_end.py`.

## Testes

- Viva sem manifesto; viva e manifesto órfão; nenhuma viva; duas vivas; fim de chamada não remove a de outra sessão.

## Risco

O governor usa a contagem total: ela precisa continuar igual.

## Aceite

- [ ] Mostra a sessão viva, mesmo sem plano.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
