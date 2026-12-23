# GATE-20261223-12 — Telas em tempo real

**Estado:** aberto. **Fase:** 7. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Todas as telas atualizam sozinhas enquanto abertas, só no que mudou.

## Causa

- **Provado:** só Home (5 s) e Live (3 s) atualizam, redesenhando tudo. Ações, Status, Config, Plano, Pergunta e Permissão leem uma vez.
- **Provado:** o balde anônimo de 30/min roda antes da autenticação (`api_server.py:336`) e conta as chamadas do dono; os 120/min nunca são alcançados.

## Mudança

- `_anon` só conta quando o `initData` falha, com teto global.
- Rota `changes?since=` com versão por seção; uma consulta de ~3 s por tela.
- DOM por chave, sem `clear()`. Tela em edição não é redesenhada: só avisa "mudou" ou "já decidido".
- Sem SSE: `EventSource` não envia o cabeçalho do `initData`.

## Testes

- 60 leituras/min autenticadas sem 429; rascunho e foco preservados; seção igual não é buscada de novo.

## Risco

Tirar o freio do HMAC: mitigado pelo teto global.

## Aceite

- [ ] Mudança aparece em até 5 s, sem redesenhar nem perder rascunho.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
