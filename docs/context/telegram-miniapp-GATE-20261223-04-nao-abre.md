# GATE-20261223-04 — Mini App não abre no Telegram

**Estado:** aberto. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- [ ] Abre pelo menu e por botão antigo do chat.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
