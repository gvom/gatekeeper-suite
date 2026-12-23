# GATE-20261223-26 — Bot inalcançável vai direto ao terminal

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 4. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Monitorar se o dispositivo do bot está ligado e com internet, para ir direto ao terminal quando não estiver. Sugestão do dono: ping periódico do bot ao backend.

## Causa

- **Provado no código, tempos não medidos:** internet fora antes do envio custa até ~15 s por pedido (`gatekeeper.py:9509-9511`); caindo depois, a espera gasta os 200 s inteiros, porque o broker responde vazio e "ok".
- Bot, broker e hooks rodam na mesma máquina: ping HTTP externo é dispensável. O próprio broker toma a iniciativa, como pedido, gravando um batimento local.

## Mudança

- `_poll_loop` grava `telegram-reach.json` (hora, último sucesso, falhas seguidas, classe do erro).
- `suite_core/remote/reachability.py`: inalcançável = broker que não sobe após uma tentativa, 2+ falhas seguidas ou > 45 s sem sucesso.
- Consultar antes de enviar e durante a espera; ir ao terminal com o motivo. Nunca gera allow. Card aberto continua se a Mini App responder.

## Testes

- Bot morto; sem internet; uma falha isolada não desvia; retorno da rede; volta de hibernação; autônomo inalterado.

## Risco

Oscilações curtas são comuns: por isso 2 falhas. Não avisa o celular que o PC desligou.

## Aceite

- [ ] Já inalcançável: terminal em até 5 s. Queda durante a espera: até 50 s.

## Execução

- Baseline vermelha: o módulo de teste não importava (`TelegramUnreachable` não existia).
- **Desvio do desenho:** não há `telegram-reach.json` nem `reachability.py`. O broker já sabe se fala com o Telegram e já desconta a hibernação; ele mesmo recusa o pedido com `telegram_unreachable`, inclusive no meio de uma leitura. Um arquivo seria uma segunda verdade, velha ao acordar.
- O batimento pedido é a própria pesca do broker (a cada 25 s; depois de uma falha, confirmação em 5 s).
- Fora de alcance: 2+ falhas de rede por 5 s ou mais, ou 45 s de silêncio acordado. Resposta de erro do Telegram prova que há rede e não desvia.
- No modo legado, sem broker, a espera desiste após 30 s de falhas seguidas. Queda silenciosa ali pode levar cerca de 70 s, acima dos 50 s do aceite, que vale para o híbrido.
- Card aberto não continua só pela Mini App: sem internet no computador, o túnel dela também cai.
- Testes: `tests/test_alcance_telegram_r12.py`, com broker e cliente reais.
- Gate ao vivo: pendente (desligar o Wi-Fi com um pedido aberto).
- Revisão: queda confirmada desiste na hora; broker fora do ar tem 30 s para voltar. A sonda cresce de 5 s até o tempo de uma leitura longa.
- Botões que não puderam ser retirados na queda entram numa fila (`suite_core/stale_buttons.py`) e saem na próxima conversa com o Telegram.
