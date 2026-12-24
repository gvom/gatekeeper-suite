# GATE-20261223-09 — "Backend indisponível" após queda ou hibernação

**Estado:** provado ao vivo em 24/12, com hibernação. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Depois de queda de conexão ou hibernação, a Mini App mostra "Backend indisponível - responda pelo chat". Corrigir e explicar o que acontece.

## Causa

- **Provado:** `boot()` tem um único `catch` (`app.js:726`) para rede, sessão vencida, limite e erro interno, sem nova tentativa e sem timeout no `fetch` (`:223-231`).
- **Provado:** ao acordar, o broker se encerra porque o relógio saltou mais de 300 s (`broker_server.py:300-303`): 74 linhas no log. Afeta chat e hooks, não a API.
- **Hipótese:** o Funnel volta sozinho após hibernar. Não houve hibernação desde a troca.

## Mudança

- `api()` com timeout de 8 s e erro tipado; `boot` tenta em 2/4/8/15 s e em `online`/`visibilitychange`.
- Textos por causa: celular sem rede; PC desligado, hibernando ou sem internet; botão antigo; sessão vencida; limite; erro interno.
- Broker: salto de relógio vira suspensão; poller travado ainda encerra.

## Testes

- Cada causa gera o texto certo; duas falhas e um sucesso abrem a tela; salto de relógio não encerra; poller travado encerra.

## Risco

O navegador não distingue PC desligado de PC sem internet: o texto cita os dois.

## Aceite

- [ ] (gate) Reconecta sozinha após acordar; texto diz a causa.

## Execução

- Baseline vermelha: 19 falhas em `tests-node` e 16 em `tests/test_plan_delivery_r12.py`, somando os tickets 01, 04, 07, 09 e 19.
- Implementado: timeout de 8 s e erro com causa em `app.js`, textos por causa em pt/en; `broker_server.py` trata salto de relógio como suspensão.
- Gate ao vivo: pendente, após a Reinstalação 1.
- Limite conhecido, visto em 24/12: se o serviço cai com uma pergunta aberta, ela segue só no terminal depois da volta; o celular recebe o aviso em texto, sem botões.
