# GATE-20260916-21 — Fase 17 do redesign de UX (Rodada 3): editor de `GATEKEEPER_BACKEND_CHAIN`

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 3, Fase 17) — `docs/superpowers/plans/2026-09-16-miniapp-ux-17-editor-backend-chain.md`
**Área:** Telegram Mini App — `GATEKEEPER_BACKEND_CHAIN` destravada com controle de reordenar/adicionar/remover (nunca texto livre), validado também no servidor
**Estado:** APROVADO 2026-09-16

## Ambiente
- Página estática: GitHub Pages, publicada via `git subtree split` (v=21).
- Backend: `config_registry.py` (`remote_editable=True` + validação de CSV contra allowlist);
  reinstalado + daemon reiniciado (mudança de backend).
- Bot/chat: dono único; card de permissão sintético (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada).

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Card de `GATEKEEPER_BACKEND_CHAIN` destrava com o editor novo (não mais sempre travado) | Editar mostra lista + botões de reordenar/remover + select de adicionar | Confirmado | ✅ |
| 2 | Reordenar (`▲`/`▼`), remover (`✕`) e adicionar (select) funcionam | Lista atualiza corretamente a cada ação | Confirmado | ✅ |
| 3 | Nenhum campo de texto livre em nenhum momento do controle | Só botões e select | Confirmado | ✅ |
| 4 | Salvar grava o CSV certo, pede confirmação de chave crítica (mesmo aviso de sempre) | Fluxo de escrita padrão preservado | Confirmado | ✅ |
| 5 | Regressão — Rodadas 1-2 + Fases 13-16 inteiras | Continuam funcionando | Confirmado | ✅ |
| 6 | Card sintético — decisão real | Decisão registrada corretamente | `allow` — "[REMOTE] aprovado remotamente pelo dono" | ✅ |

## Achados fora do plano original
- **`GATEKEEPER_BACKEND` (base da allowlist) também é `deprecated`**, então seus `choices` nunca
  chegam na resposta `/config` da Mini App (mesmo achado da Fase 15 com `FALLBACK_BACKEND`) —
  corrigido no próprio planejamento desta fase, antes de implementar: a allowlist do front-end
  (`BACKEND_CHAIN_CONHECIDOS`) precisou ser uma cópia hardcoded, não uma leitura dos `choices` de
  uma chave visível.
- **Validação server-side nova em `validate()`**: `kind="text"` nunca validou nada antes desta
  fase — a restrição do controle novo (só allowlist) seria só de UI sem reforço no servidor, e um
  POST forjado direto na API ainda aceitaria qualquer string. Adicionado um special-case só pra
  esta chave (mesmo padrão de `effective()` pro `GATEKEEPER_AUTO_FLOOR`) validando o CSV contra
  `SETTINGS["GATEKEEPER_BACKEND"].choices`.
- **Controle de número variável de elementos** (reordenar/adicionar/remover muda quantas linhas
  existem) não se encaixava no padrão de travar/destravar já usado por todo outro controle (lista
  fixa de elementos, `.disabled` setado direto) — resolvido com `Object.defineProperty` no wrapper
  devolvido, único uso desse padrão no código até aqui, documentado com comentário explicando o
  motivo.

## Pendências
Nenhuma bloqueante. Com a Fase 17 fechada, a Fase 18 (gate final consolidado da Rodada 3) pode
começar.
