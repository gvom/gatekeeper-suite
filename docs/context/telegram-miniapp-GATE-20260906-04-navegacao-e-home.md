# GATE-20260906-04 — Fase 1 do redesign de UX: shell de navegação + Home

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Fase 1) — `docs/superpowers/plans/2026-09-04-miniapp-ux-01-navegacao-e-home.md`
**Área:** Telegram Mini App — shell de navegação por abas, tela Home, atalho de decisão pendente, botão Voltar em telas contextuais
**Estado:** APROVADO 2026-09-06

## Ambiente
- Página estática: https://glittery-syrniki-9a40a6.netlify.app/ (republicada com o shell de navegação e a tela Home)
- Túnel: cloudflared quick tunnel (URL rotativa; daemon reiniciado durante o gate, build `73b619117ba7`)
- Bot/chat: dono único; cards sintéticos gerados via script isolado para não interferir na sessão de trabalho

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Abrir a Mini App pelo Menu Button, sem card nenhum | Cai na tela Home, não mais no texto morto | Dono confirmou: "Sim, abriu a Home" (após corrigir Task 4.5 — Menu Button reregistra ao mudar a URL do túnel, e abre em `home` em vez de `config`) | ✅ |
| 2 | Na Home, tocar na aba Config | Abre a tela de config sem reabrir a página | Dono confirmou: "Sim, trocou de tela" | ✅ |
| 3 | Voltar pra aba Status | Funciona, sem re-navegação externa | Dono confirmou: "Sim, funcionou" | ✅ |
| 4 | Com decisão pendente real aberta, abrir pelo Menu Button | Home mostra atalho "Continuar decisão pendente" levando à tela certa | Dono confirmou: "Sim, apareceu o atalho" | ✅ |
| 5 | Sem decisão pendente, abrir pelo Menu Button | Home não mostra o atalho | Falhou na primeira tentativa — card zumbi (`open` vencido, `gc()` nunca rodado em produção) reaparecia como pendente (Task 4.6). Corrigido via TTL em `list_open()`; após reiniciar o daemon, dono confirmou: "Não, sumiu (esperado)" | ✅ (após fix) |
| 6 | Numa tela contextual (`plan`/`question`/`permission`) com card aberto, tocar "Voltar" | Volta pra Home sem fechar o app e sem resolver a decisão | Dono confirmou: "Voltou pra Home" | ✅ |

## Achados fora do plano original (corrigidos durante o gate)
- **Task 4.5a:** Menu Button registrava a URL do túnel uma única vez no boot do daemon, antes do túnel existir — nunca reregistrava com URL nova. Corrigido em `governor/monitor.py::_ensure_miniapp_if_enabled`.
- **Task 4.5b:** Menu Button sempre abria em `#screen=config` (hardcoded desde a Fase 4 original do Arco C), não "sem tela" como a Fase 1 assumiu. Corrigido em `governor/config_trigger.py::register_menu_button` para `build_url("home")`.
- **Task 4.6:** `decision_inbox.list_open()` listava qualquer card `state == OPEN`, sem checar `ts+ttl` — cards vencidos e nunca coletados por `gc()` (que existe mas nunca é chamado em produção) reapareciam como pendentes reais. Corrigido com filtro de TTL usando `clock` injetável, mesmo padrão das demais funções do módulo.

Todos os três achados foram tratados como sub-tarefas dentro do escopo já autorizado da Fase 1 (mesmo arquivo/área já tocada pelas tasks correspondentes), documentados no próprio plano formal, cada um com teste-vermelho-antes, commit próprio e suíte completa verde.

## Pendências
- Nenhuma bloqueante. `decision_inbox.gc()` seguir nunca sendo chamado por nenhum laço de produção é uma dívida pré-existente e conhecida (não introduzida por esta fase); o filtro de TTL em `list_open()` resolve o sintoma para a Mini App sem fechar essa lacuna maior — fica registrado, não é escopo desta fase.
