# GATE-20261227-02 — Aval do dono para a política do projeto

**Estado:** implementado; gate ao vivo pendente (2026-12-27).
**Bloqueado por:** GATE-20261227-01

## Pedido

A política do projeto pode restringir sempre. Para afrouxar o modo da sessão, precisa do aval do dono neste computador. Decisão em [ADR-0001](../adr/0001-aval-para-afrouxar-pelo-projeto.md).

## Mudança

- **O que pede aval:** ligar o autônomo ou abrir o piso. Fixar Manual ou `balanced` vale sem aval.
- **Validade:** por arquivo e por conteúdo. Se o arquivo mudar, o aval perde a validade.
- **Sem aval:** vale o modo da própria sessão, junto com o que a política restringe.
- **Onde o dono responde:** Telegram ou Mini App, até o arquivo mudar; comando `gk` digitado no chat, só naquela sessão. Pode retirar o aval depois.
- **O pedido não bloqueia:** a sessão segue, em qualquer modo. No Autônomo total não há pedido, porque não há o que afrouxar.
- **Recusa:** não pergunta de novo até o arquivo mudar.
- **`policy set` não vale como aval:** o agente também poderia executá-lo.
- **Quem já usa política que afrouxa:** recebe o pedido uma vez; até responder, vale o modo da sessão.
- O registro do aval é assinado e protegido como o estado do autônomo por sessão.
- Comando novo entra em `tests/surface_matrix.py`. `docs/SECURITY.md`, `docs/OPERATIONS.md` e os dois manuais explicam o aval.

## Testes

- Política que afrouxa sem aval, com aval, com aval de conteúdo antigo, com aval adulterado e recusada.
- Política mista: uma parte restringe e outra afrouxa.
- O agente não consegue criar o aval por edição, por comando nem por `policy set`.
- O pedido aparece uma vez, nas três superfícies, e respondido numa fecha nas outras.

## Risco

Médio. Muda o comportamento de quem hoje liga o autônomo pela política: precisa constar nas notas da versão.

## Aceite

- [x] Nenhuma política afrouxa o modo sem aval válido.
- [x] Nenhuma sessão espera pelo aval.
- [x] Suíte completa e autoteste sem falhas.
- [ ] (gate) Dar, recusar e retirar o aval pelo celular.

## Execução

- `suite_core/policy_consent.py` guarda o aval; `session_mode.resolve` e `project_floor` só obedecem ao que afrouxa com ele. Testes em `tests/test_aval_da_politica.py`.
- O pedido sai no primeiro prompt em que a política deixaria a sessão mais solta. O lançador `run_gatekeeper.py` tem atalho próprio e precisou reconhecer o comando e o pedido.
- A revisão de segurança mostrou que o comando do chat pode ser forjado. Por decisão do dono, ele vale só na sessão.
- A trava passou a negar evento entregue ao hook por comando e chamadas a módulos de estado pelo PowerShell.
- Suíte completa: 3526 testes Python, 858 do autoteste e 215 de Node, sem falhas.

## Incluído depois, a pedido do dono

- Mensagem agendada dispara o hook do prompt, então `gk auto on` podia ser agendado. A trava nega `CronCreate` e `ScheduleWakeup` com comando `gk`.
- As políticas das pastas de cima se somam, campo a campo: uma subpasta não esconde mais a restrição de cima.
