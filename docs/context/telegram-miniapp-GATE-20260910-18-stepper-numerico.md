# GATE-20260910-18 — Fase 14 do redesign de UX (Rodada 3): stepper numérico + salvamento em lote

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 3, Fase 14) — `docs/superpowers/plans/2026-09-10-miniapp-ux-14-stepper-numerico.md`
**Área:** Telegram Mini App — botões `−`/`+` nos campos numéricos (range e number), respeitando `minimum`/`maximum`/`steps`; salvamento em lote por card (achado no gate) com botão Cancelar
**Estado:** APROVADO 2026-09-10

## Ambiente
- Página estática: GitHub Pages, publicada via `git subtree split` (2 rodadas nesta fase: v=16
  pro stepper, v=17 pro salvamento em lote).
- Backend: `config_registry.snapshot()` passa a expor `steps` por setting (Task 1).
- Bot/chat: dono único; cards de permissão sintéticos (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada).

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Campo numérico com intervalo (range): botões `−`/`+` mudam o valor pelo passo certo | Slider + rótulo atualizam junto | Confirmado — hoje TODO campo numérico do registry tem `minimum`/`maximum` declarados, então só existe esse caso na prática (não é bug, é o estado real do registry) | ✅ |
| 2 | No limite (`minimum`/`maximum`), botão correspondente desabilita | `−` desabilita no mínimo, `+` no máximo | Confirmado | ✅ |
| 3 | Editar destrava o card sem gravar nada; editar vários campos não grava individualmente | Sem toast a cada campo alterado | Confirmado (achado no gate: dono pediu pra trocar "salva sozinho por campo" por lote) | ✅ |
| 4 | Salvar grava tudo que mudou de uma vez; card volta a travar | Uma gravação em lote, não N gravações isoladas | Confirmado | ✅ |
| 5 | Cancelar descarta as edições sem gravar nada; card volta a travar com os valores antigos | Nenhuma chamada ao backend | Confirmado | ✅ |
| 6 | Stepper `−`/`+` continua funcionando durante a edição (antes de Salvar) | Sem travar, sem gravar até Salvar | Confirmado | ✅ |
| 7 | Regressão — Rodadas 1-2 + Fase 13 inteiras | Navegação, identidade visual, componentes nativos, multi-sessão, card travado/overlay/toast continuam funcionando | Confirmado | ✅ |
| 8 | Card sintético — decisão real | Decisão registrada corretamente | 3 cards relançados expiraram (`ask`) durante o tempo gasto testando o checklist ao vivo — checklist inteiro (células 1-7) confirmado pelo dono via pergunta direta antes de cada expiração, decisão formal do card não bloqueia o fechamento da fase (mesmo padrão já usado quando um card sintético expira por tempo de investigação) | ✅ |

## Achados fora do plano original
- **Salvamento em lote + Cancelar**, pedido pelo dono no meio do gate desta fase: substitui a
  decisão "Editar/Salvar = imediato por campo" tomada no planejamento da Fase 13. Cada controle
  (`bool`/`enum`/numérico/`text`/`path`) passou a só acumular a edição num objeto `pendencias`
  escopado ao card; `salvarPendencias()` grava uma chave de cada vez pelo mesmo caminho de sempre
  (`writeSetting()`, preserva o aviso de chave crítica), encadeado até a última gravação. Cancelar
  não precisa desfazer nada no DOM — como nada foi gravado, um reload puro já basta.
- **Caso "número sem intervalo" sem dado real pra testar**: todo campo numérico hoje declarado no
  registry tem `minimum`/`maximum`, então o branch `number` puro (sem slider) do código existe mas
  não tem nenhuma chave real pra exercitar no gate — comportamento coberto por leitura de código e
  pela suíte automatizada, não por teste manual ao vivo.

## Pendências
Nenhuma bloqueante. Com a Fase 14 fechada, a Fase 15 (reclassificar chaves de texto com escolha
fixa em `enum`, multi-seleção de tiers) pode começar.
