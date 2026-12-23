# GATE-20261223-16 — Painel lateral no Claude Code

**Estado:** aberto. **Fase:** 11. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Exibir no Claude Code um painel do Gatekeeper com início e configurações, minimizável, abrindo no início.

## Causa

- Possível com componentes nativos de mods. **HTML não é suportado.**
- Sidebar só em terminal largo e fullscreen; senão aparece acima do prompt. Não achei minimizar nativo.
- **Provado:** a API atual exige `initData` assinado com o token do bot, que o mod não deve ter.

## Mudança

- `/gatekeeper` abre e fecha; botões Início e Configurações; a faixa do ticket 17 serve de estado minimizado.
- `suite_core/miniapp/local_api.py`: 127.0.0.1, porta separada da publicada pelo túnel, HMAC com domínio próprio e nonce, valida `Host`, recusa `Origin`.
- Escrita só de lista fechada derivada de `remote_editable`, sem governor, modo, piso ou spawn, e não invocável pelo modelo.
- Mod: `hooks/panel.tsx`, `hooks/local_api.mjs`.

## Testes

- Assinatura errada, replay, `Origin` presente e chave fora da lista são recusados; rota ausente na porta do túnel; montagem do painel.

## Risco

Médio: outro mod instalado pode ler os mesmos arquivos. `$.http.fetch` em loopback não foi testado.

## Aceite

- [ ] Abre em Início, navega para Configurações, minimiza.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
