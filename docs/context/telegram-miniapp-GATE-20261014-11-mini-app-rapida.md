# GATE-20261014-11 — Mini App rápida (Rodada 11, Fase 10)

**Pais:**
- [GATE-20261014-07](telegram-miniapp-GATE-20261014-07-live-e-home-vivos.md) (o `poll` já resolve a sobreposição, o segundo plano e o recuo);
- investigação de lentidão da Rodada 11.

## Causa (medida)

O `dashboard` levava **720–770ms por chamada, a cada 5s**, e chegou a 22s pelo túnel:
- `session_usage.tokens_for_session` relia o **transcript inteiro** a cada chamada:
  - 446ms com 52MB;
  - 499ms medidos agora, com 61MB.
- `decision_inbox.list_open` parseava todos os cards: o `gc()` existia, mas ninguém chamava, e a
  máquina do dono acumulava **501 cards**.
- Os scripts carregavam sem `defer`, bloqueando o parser.

## Correção

- **`session_usage`:** cache incremental por arquivo, com offset e soma.
  - Só o trecho novo é lido.
  - A última linha incompleta, ainda sendo escrita, espera a próxima leitura.
  - Arquivo menor que o offset recomeça do zero.
  - `bytes_read()` serve para teste e medição.
- **`decision_inbox`:** `list_open` chama `_gc_periodico`, que roda o `gc()` existente no máximo a
  cada 10 min (`GC_INTERVAL_S`). Continuam valendo o prazo do card e a carência de 600s.
- **`index.html`:** todos os scripts passam a usar `defer`. A ordem é preservada, e o `boot`
  continua em `DOMContentLoaded`, depois das telas registradas. Cache `?v=33`.

**Não feito, registrado:**
- `empty.svg` (139KB) é asset fornecido pelo dono e não foi alterado. Só aparece no estado vazio de
  Ações.
- Ações e o sheet de link ainda consultam `pending`/`dashboard` por conta própria. Com o dashboard
  em ~ms, o ganho de reaproveitar é pequeno.

## Medição

| Item | Antes | Depois |
|---|---|---|
| Tokens do transcript de 61MB, 1ª leitura | 499 ms | 499 ms |
| Tokens, leituras seguintes (a cada 5s) | 499 ms | **1,2 ms** |
| Cards relidos por `list_open` | 501, sempre | só os do prazo e da carência (gc a cada 10 min) |

## Testes (`tests/test_miniapp_fast_r11.py`, 6)

- Incremental: só os bytes novos são lidos; a linha incompleta espera; o arquivo encolhido
  recomeça; sem mudança, nada é lido.
- GC: `list_open` remove o vencido e mantém o aberto; não roda a cada chamada; volta a rodar depois
  do intervalo.

**Suítes:**
- pytest: **2174 passed**.
- `npm test`: 28 passed.
- Estáticos: 15 passed (`?v=33`).
- Smoke visual da Fase 7 refeito com `defer`: sem erro de JS, POST correto.
