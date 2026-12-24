# GATE-20261223-16 — Painel lateral no Claude Code

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 11. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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
- Mod: `hooks/panel.mjs`, `hooks/local_api.mjs`, `hooks/suite.mjs` (chave, idioma e assinatura, antes em `register.mjs`).

## Testes

- Assinatura errada, replay, `Origin` presente e chave fora da lista são recusados; rota ausente na porta do túnel; montagem do painel.

## Risco

Médio: outro mod instalado pode ler os mesmos arquivos.

## Aceite

- [ ] Abre em Início, navega para Configurações, minimiza.

## Execução

- Baseline vermelha: `tests/test_local_api_r12.py` não coletava (módulo ausente); os 4 primeiros testes do painel falhavam no motor do Claude Code.
- `$.http.fetch` em loopback: provado numa sessão `claude -p` com mod de sonda. `Host` correto, sem `Origin`, cabeçalho da resposta legível.
- O mod confere a assinatura da resposta: a porta é sorteada e outro programa pode ocupar a que ficou livre.
- Escrita: `writable()` só tem avisos, idioma e espelhamento. As demais chaves essenciais aparecem só para leitura.
- O painel depende da API da Mini App; com ela parada, diz isso.
- Testes: `claude plugin test mods/gatekeeper-session` e cliente JS contra o servidor Python de verdade.
- Revisão de segurança: passou, com 2 médios e 6 baixos, corrigidos. Limite aceito: um programa local sem a chave consegue ocupar as 16 conexões e deixar o painel fora do ar; nada é liberado.
- Commit: `a0ea47d`.
- Gate ao vivo: pendente. Falta ver o painel num terminal de verdade, largo e estreito.
