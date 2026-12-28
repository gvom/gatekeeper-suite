# GATE-20261228-01 — Encerrar sessão pela Mini App

**Estado:** implementado; gate ao vivo pendente (2026-12-28).

## Pedido

Encerrar uma sessão aberta pelo celular. Surgiu porque sessões esquecidas em abas do terminal continuavam na lista.

## Mudança

- Botão **Encerrar sessão** em Mais, no card da sessão, com confirmação. Avisa quando há trabalho em andamento.
- Rota `POST sessions-close/<id>`, em `suite_core/session_close.py`. Só responde sucesso depois de ver o processo sair.
- **Segundo plano:** `claude stop <id>`.
- **Terminal:** encerra só o processo da sessão, nunca a árvore. A API da Mini App pode ter nascido de um gancho dela.
- **Identidade antes do sinal:** o programa precisa ser o Claude Code e o nascimento do processo precisa bater com o registro. Se não bater, nada é encerrado.
- A conversa continua no Histórico.
- **Lista de sessões:** o terminal cuja conversa foi para segundo plano não aparece mais como sessão parada. Volta se for usado de novo.

## Limite conhecido

No Windows, a sessão de terminal é encerrada sem aviso: os ganchos de fim de sessão não rodam, e a aba do terminal continua aberta.

## Aceite

- [x] Encerra, confere e tira da lista; falha não vira sucesso.
- [x] PID reaproveitado ou de outro programa não é encerrado.
- [x] Processo filho da sessão continua vivo.
- [ ] (gate) Encerrar pelo celular uma sessão de terminal e uma em segundo plano.
