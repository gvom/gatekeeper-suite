# GATE-20261223-19 — `crypto.subtle.importKey is not a function`

**Estado:** implementado, pendente de gate. **Fase:** 2. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Erro "inbox falhou (TypeError: crypto.subtle.importKey is not a function)" na sessão 29dc9028, projeto Langgo.

## Causa

- **Provado:** o runtime de mods só tem `crypto.subtle.digest`, `randomUUID` e `getRandomValues`. `register.mjs:41-43` usa `importKey` e `sign`. No Node os testes passam porque a API é completa.
- Primeiro erro nos transcripts: 01/12, na 2.1.330.
- Para: play e continuar pela Mini App, links remotos. Segue: `link_send` local e gravação de uso.

## Mudança

- HMAC-SHA256 sobre `digest`, em `hmacHex`.

## Testes

- Vetores RFC 4231, chave > 64 bytes, igualdade com `node:crypto`, `crypto.subtle` reduzido a `digest`.

## Risco

Baixo. Vale depois de reinstalar o mod.

## Aceite

- [ ] (gate) Play da Mini App chega à sessão, sem erro.

## Execução

- Baseline vermelha: 19 falhas em `tests-node` e 16 em `tests/test_plan_delivery_r12.py`, somando os tickets 01, 04, 07, 09 e 19.
- Implementado: HMAC-SHA256 sobre `crypto.subtle.digest` em `register.mjs`, conferido com `node:crypto`; mod 1.0.1.
- Gate ao vivo: pendente, após a Reinstalação 1.
