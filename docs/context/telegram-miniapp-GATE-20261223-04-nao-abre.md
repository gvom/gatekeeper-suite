# GATE-20261223-04 — Mini App não abre no Telegram

**Estado:** provado ao vivo em 24/12 pelo menu; botão antigo do chat pendente de gate. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

A Mini App não está abrindo no Telegram.

## Causa

- **Provado (23/12, 01:32 a 02:15):** monitor, broker e API vivos; health local 200; Tailscale Funnel responde 200; Pages serve os arquivos do repositório.
- **Provável:** o relato vem do quick tunnel da Cloudflare em loop (170 linhas `[TUNNEL]` em 15/12, 49 em 22/12). O log mostra `external` desde 14:59 de 22/12.
- **Hipótese:** botões antigos do chat levam a URL morta em `#api=` (`deeplink.py:48-54`).
- **Não verificado:** Menu Button real e abertura no celular.

## Mudança

- `boot()` tenta o host estável quando `#api` falha.
- Com `GATEKEEPER_MINIAPP_API_URL`, só esse host exato, publicado em `api.json` no passo de publicação. Sem ela, vale `HOST_ALLOW`.
- Remover o `|| true` de `apiOk` (`app.js:213-221`), que hoje aceita qualquer https.

## Testes

- `#api` morto cai no host estável; host fora da lista é recusado; `api.json` ausente ou inválido é recusado; quick tunnel continua aceito sem URL fixa.

## Risco

O `initData` segue para o host escolhido: por isso a comparação é exata.

## Aceite

- [ ] (gate) Abre pelo menu e por botão antigo do chat.

## Execução

- Baseline vermelha: 19 falhas em `tests-node` e 16 em `tests/test_plan_delivery_r12.py`, somando os tickets 01, 04, 07, 09 e 19.
- Implementado: `originOnly`, `fixedApi` e `apiOk` fechado em `app.js`; nova tentativa em 2/4/8/15 s. `scripts/publish_miniapp.py` monta a página do HEAD com `api.json` e publica sem force (só com `--push`).
- Decisão do dono (23/12/2026): publicar **sem** `api.json`, para não expor o nome do computador e da rede. Botão antigo com endereço vencido mostra a causa e pede o menu do bot. Quem quiser o arquivo usa `--with-api-address`.
- Não provado: a causa exata no celular do dono.
- Gate ao vivo: pendente, após a Reinstalação 1.
