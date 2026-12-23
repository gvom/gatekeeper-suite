# GATE-20261223-18 — "Pausa liberada após o timeout de segurança sem métricas"

**Estado:** aberto. **Fase:** 4. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Corrigir o erro que exibe "Governor: pausa liberada após o timeout de segurança sem métricas; o uso não pode ser verificado."

## Causa

- Origem: `governor/monitor.py:468`, `_metrics_failure`. 58 casos inferidos nos logs.
- **Provado por correlação:** o tempo dormindo conta como tempo sem métrica. Ao acordar, uma falha de rede já passa de 30 min. Dez casos; nos cinco conferidos no log do Windows, a falha veio de 3 a 19 s após despertar.
- **Provado:** com `accessToken missing`, a leitura velha de 100% repausa após liberar: 48 repetições em 19/11. Por que o token faltou não foi apurado.

## Mudança

- Contar só tempo acordado; intervalo > ~3x o esperado é suspensão: zera e tenta em 5 a 10 s.
- Exigir N falhas seguidas, além do tempo. Não repausar com a mesma leitura.
- `expected_reset_at` no passado libera como reset.
- Token ausente: aviso único, "faça login". Registrar a liberação no log.

## Testes

- Relógio salta 46 h com 1 `URLError`: não libera; 30 min acordado: libera uma vez; token ausente não alterna.

## Risco

Pausa um pouco mais longa ao acordar.

## Aceite

- [ ] Acordar o PC não dispara a mensagem.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
