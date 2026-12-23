# GATE-20261223-09 — "Backend indisponível" após queda ou hibernação

**Estado:** aberto. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- [ ] Reconecta sozinha após acordar; texto diz a causa.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
