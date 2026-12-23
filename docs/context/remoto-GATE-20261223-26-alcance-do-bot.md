# GATE-20261223-26 — Bot inalcançável vai direto ao terminal

**Estado:** aberto. **Fase:** 4. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
