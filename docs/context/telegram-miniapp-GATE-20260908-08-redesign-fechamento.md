# GATE-20260908-08 — Fechamento do redesign de UX pós-arco da Mini App

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Fase 5 — fechamento)
**Área:** Telegram Mini App — consolidação final das 4 fases de redesign, `DESIGN.md`
**Estado:** APROVADO 2026-09-08

## Resumo do arco

Com o Arco C (`ARCO-C-20260825-02`) encerrado e aprovado (`GATE-20260903-03`), o dono pediu uma
auditoria de UX/UI: a Mini App competia em paridade com o chat, navegava como um app real, era
responsiva, tinha boa UX? A resposta (análise registrada em `pure-hatching-cloud.md`): não em
vários pontos. O dono autorizou redesign mais a fundo, incluindo fechar a lacuna de paridade do
modo autônomo, em 5 fases sequenciais gateadas — mesmo rigor do Arco C original.

| Fase | Escopo | Gate |
|---|---|---|
| 1 | Shell de navegação por abas, tela Home, atalho de decisão pendente, botão Voltar | `GATE-20260906-04` |
| 2 | Paridade do modo autônomo (A/U/B/C) na tela `permission`, canal de estado no Decision Inbox | `GATE-20260907-05` |
| 3 | Sistema de design: tokens, cores semânticas, ícones SVG inline, skeleton, fallback com retry, largura máxima, transições | `GATE-20260907-06` |
| 4 | Componentes de interação: categorias expansíveis, ajuda tocável, validação inline + progresso, atalho de decisão | `GATE-20260908-07` |
| 5 | Este gate — consolidação final, `DESIGN.md` | `GATE-20260908-08` |

## Verificação final consolidada

- [x] `python -m pytest tests/ -q` verde: **1895 passed, 6 skipped, 483 subtests passed**.
- [x] Guardas estáticas do JS (`tests/test_miniapp_web_static.py`) verdes — 6/6, cobrindo CSP,
  ausência de `innerHTML`/`eval`, ordem de scripts, ausência de host de API hardcoded.
- [x] Detector `impeccable` sobre `app.js`/`screens_read.js`/`app.css`/`index.html`: zero achados
  de código proibido; 2 achados advisory de tamanho de fonte fora da escala (badge 12px,
  back-link 14px) — tamanhos únicos, deliberadamente não promovidos a token, documentados no
  `DESIGN.md` §Typography.
- [x] `DESIGN.md` (raiz) + `.impeccable/design.json` gerados a partir do código real das 4 fases,
  confirmados pelo dono ("O Painel de Confiança", plano por design, decisivo e comedido).
- [x] `docs/context/telegram-superficie-atual.md` atualizado com nota de fechamento — não altera
  a classificação de superfície (chat/Mini App/ambas) de nenhum fluxo, só a qualidade da
  experiência.

## Bugs pré-existentes achados e corrigidos ao longo do arco (fora do plano original)

Nenhum destes bloqueou o fechamento — todos corrigidos dentro do escopo já autorizado da fase em
que foram achados, com teste-vermelho-antes quando aplicável e suíte completa verde a cada fix:

- **Fase 1:** Menu Button preso numa URL de túnel antiga (nunca reregistrava); Menu Button
  hardcoded na tela `config` em vez de abrir na Home; `list_open()` listando cards `open` já
  vencidos (zumbis) por `gc()` nunca ser chamado em produção.
- **Fase 2:** latência de polling deixando a tela de estado autônomo parecer travada (corrigida,
  depois refinada pra não bater no rate limit anônimo); botão de abrir a Mini App sumindo do
  teclado do chat após qualquer ação de estado (bug do Arco C original, Task 14/15, só evidenciado
  agora).
- **Fases 3/4:** nenhum bug funcional novo.

## Pendências conhecidas, fora do escopo deste arco (registradas, não bloqueantes)

- `decision_inbox.gc()` segue nunca sendo chamado por nenhum laço de produção — o filtro de TTL
  em `list_open()` (Fase 1) resolve o sintoma pra Mini App, mas não fecha essa lacuna maior.
- O rate limit anônimo (`ANON_LIMIT_PER_MIN=30`, `api_server.py`) é infraestrutura pré-existente
  correta; o ajuste do polling na Fase 2 reduz a chance de bater nele, não o limite em si.
- Ícones SVG cobrem os pontos de uso enumerados nas Fases 3/4; não houve varredura exaustiva de
  todo emoji remanescente em código não tocado por este arco (ex. `.err`, `governorPaused`).

## Conclusão

Redesign de UX da Mini App concluído: 4 fases de implementação + este gate de fechamento, todos
aprovados pelo dono ao vivo no Telegram real (com itens difíceis de simular ao vivo aceitos via
revisão de código, mesmo padrão usado em todo o Arco C original). `DESIGN.md` fica como
referência viva para qualquer tela nova manter a mesma linguagem visual.
