# GATE-20260909-16 — Fase 12 do redesign de UX (Rodada 2): gate final consolidado

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 2, Fase 12) — `docs/superpowers/plans/2026-09-09-miniapp-ux-12-texto-livre-e-destrava.md`
**Área:** Telegram Mini App — anotação de texto livre em `permission`, 13 chaves de config destravadas, `DESIGN.md`/`.impeccable/design.json` atualizados, gate final cobrindo Fases 6-12
**Estado:** APROVADO 2026-09-09 — **fecha a Rodada 2 inteira (Fases 6-12).**

## Ambiente
- Página estática: GitHub Pages (`https://gvom.github.io/gatekeeper-suite/`), publicada via
  `git subtree split` diretamente nesta sessão; cache-busting `?v=12`.
- Backend: mudança real nas Tasks 1-2 desta fase (`routes.py`, `gatekeeper.py`,
  `config_registry.py`) — reinstalado e daemon reiniciado antes do gate.
- Bot/chat: dono único; card de permissão sintético (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada).

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Anotação de texto livre no card de permissão | Campo aparece, aceita texto, decisão funciona normal | Dono confirmou: "Sim, funciona (esperado)". Decisão real: `allow` — "[REMOTE] aprovado remotamente pelo dono — Teste" (anotação anexada à razão, nunca ao código de decisão) | ✅ |
| 2 | Chave destravada editável em Config | Ao menos uma das 13 chaves aparece editável, antes travada | Dono confirmou: "sim, apareceu" — acompanhado de uma lista extensa de melhorias de UX pra esses controles (ver Achados) | ✅ |
| 3 | `GATEKEEPER_PROJECT_CWD`/`GOVERNOR_*_PATH` continuam travadas | Dono concorda com a decisão conservadora (analogia ao risco de URL) | Dono confirmou: "Sim, concordo, deixa travado (Recomendado)" | ✅ |
| 4 | Regressão completa — Rodada 1 + Fases 6-11 | Navegação, identidade visual, componentes nativos, toasts, multi-sessão continuam funcionando | Dono confirmou: "Tudo funciona (esperado)" | ✅ |

## Achados fora do plano original
O dono trouxe uma lista extensa e concreta de melhorias de UX pros controles de config, MAIORES
que o escopo desta fase — registrada aqui verbatim pra virar ponto de partida de uma Rodada 3, não
implementada nesta fase:
- Validação por campo: numérico valida número; texto com valor esperado específico valida contra
  isso; nome de modelo de IA valida se é um nome válido/disponível.
- Campos com opções predeterminadas devem virar `<select>` em vez de input livre.
- Input numérico: mostra valor inicial mesmo vazio; ganha botões `+`/`-` além de digitação;
  com min/max, bloqueia escrita/incremento/decremento fora do intervalo.
- Padrão de edição por card: card nasce travado; botão "Editar" (topo-direita do card) destrava
  os campos; enquanto edita, só o botão "Salvar" aparece (nunca os dois ao mesmo tempo) — evita
  gravação acidental ao tocar num campo sem querer.
- Toast de config: reposicionar pro TOPO da tela (hoje fica perto da barra de navegação, embaixo)
  e aumentar a duração de 2.5s pra 5s.

## Pendências
Nenhuma bloqueante pra fechar a Fase 12/Rodada 2 — os achados acima são escopo NOVO (não uma
correção de algo que esta fase deveria ter entregado), tratados como proposta de Rodada 3.
