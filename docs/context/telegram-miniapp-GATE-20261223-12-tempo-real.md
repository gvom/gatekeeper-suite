# GATE-20261223-12 — Telas em tempo real

**Estado:** implementado, sem gate ao vivo. **Fase:** 7. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- [x] Mudança aparece em até 5 s, sem redesenhar nem perder rascunho.

## Execução

- Baseline vermelha (23/12/2026): em `tests/test_miniapp_api_server.py`, 60 leituras do dono em um minuto davam 429 (4 testes novos vermelhos, rodados nas duas classes: 8 falhas); `tests/test_miniapp_changes.py` não coletava; na página, 22 de 70 testes vermelhos somando esta tela e a Status.
- Limite: o dono nunca gasta o balde anônimo; quem falha no `initData` ou não é o dono divide um teto global de 30/min, com no máximo 4 esperas de castigo ao mesmo tempo.
- Rota `changes?since=<seção>:<versão>` em `suite_core/miniapp/changes.py`: versão por data e tamanho de arquivo, processo vivo, prazo do pedido e minuto do relógio. Medido com 500 cards: 7 ms por consulta.
- A resposta de cada seção leva a versão lida antes dos dados, então uma mudança no meio aparece na consulta seguinte.
- Página: `miniapp/web/live_sync.js`. Só o nó que mudou é trocado, com foco devolvido. Em edição aparece um aviso. PC sem a rota volta ao intervalo antigo.
- Tokens da Início são amostrados a cada 15 s, para o card não ser trocado a cada linha do transcript.
- Medido no navegador com a API real em localhost: mudança na tela em 1,8 s (Status) e 3,1 s (Início). Pelo túnel não foi medido.
- Commit: `3b51e05`.
- Gate ao vivo: pendente (publicar a página `?v=38`, reiniciar a API da Mini App e abrir no celular).
