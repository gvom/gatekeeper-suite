# GATE-20260916-19 — Fase 15 do redesign de UX (Rodada 3): reclassificar chaves de texto com escolha fixa

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 3, Fase 15) — `docs/superpowers/plans/2026-09-10-miniapp-ux-15-reclassificar-enum.md`
**Área:** Telegram Mini App — `GATEKEEPER_SUITE_LAUNCHED_BY`/`GATEKEEPER_FALLBACK_BACKEND` viram `enum` com `choices`; `GATEKEEPER_SMART_REVIEW_TIERS` ganha chips de multi-seleção; `GATEKEEPER_NOTIFY_QUIET_START`/`_END` ganham validação de formato no diálogo
**Estado:** APROVADO 2026-09-16

## Ambiente
- Página estática: GitHub Pages, publicada via `git subtree split` (v=18).
- Backend: `config_registry.py` reclassifica as duas chaves pra `enum`; reinstalado + daemon
  reiniciado (mudança de backend).
- Bot/chat: dono único; card de permissão sintético (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada).

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | `GATEKEEPER_SUITE_LAUNCHED_BY` aparece como `<select>` com as opções certas | Dropdown, não campo de texto livre | Confirmado | ✅ |
| 2 | `GATEKEEPER_FALLBACK_BACKEND` aparece como `<select>` | Não aparece na Mini App | Achado: chave já era `deprecated="GATEKEEPER_BACKEND_CHAIN"` desde antes da Fase 15 — `config_handler()` (`routes_read.py:40`) esconde toda chave deprecada da tela (mesma regra já aplicada ao chat do Telegram, visível só no CLI `--advanced`). Não é regressão da Fase 15; confirmado com o dono que o comportamento está correto | ✅ |
| 3 | `GATEKEEPER_SMART_REVIEW_TIERS`: 3 chips (safe/project/suspicious), marca/desmarca, salva como CSV no Salvar do card | Chips de multi-seleção, salvamento em lote (Fase 14) | Confirmado | ✅ |
| 4 | `GATEKEEPER_NOTIFY_QUIET_START`/`_END`: valor fora de 0-23 (ou não-número) mostra erro e bloqueia Salvar; vazio e 0-23 continuam aceitos | Validação inline no diálogo | Confirmado | ✅ |
| 5 | Regressão — Rodadas 1-2 + Fases 13-14 inteiras | Navegação, identidade visual, componentes nativos, multi-sessão, edição travada/lote, stepper continuam funcionando | Confirmado | ✅ |

## Achados fora do plano original
- **`GATEKEEPER_FALLBACK_BACKEND` nunca fica visível na Mini App**, mesmo depois de virar `enum`:
  já era `deprecated` antes desta fase (substituída por `GATEKEEPER_BACKEND_CHAIN`), e chave
  deprecada é filtrada da tela de config por regra pré-existente (`routes_read.py:40`), a mesma que
  já esconde chaves deprecadas do chat do Telegram. A reclassificação pra `enum` ainda vale — valida
  o valor no CLI/`configure --set` — só não produz um `<select>` visível na Mini App por essa chave
  específica estar deprecada. Não bloqueou o gate.
- **Correção sobre o planejamento original** (já registrada no plano formal da Fase 15 e no plano
  estratégico antes da implementação): `GATEKEEPER_SMART_REVIEW_TIERS` tem só 3 tiers reais
  (`safe`/`project`/`suspicious`, de `_classify_edit()`), não os ~7 do rascunho original.

## Pendências
Nenhuma bloqueante. Com a Fase 15 fechada, a Fase 16 (validação real de modelo de IA via API do
provedor) pode começar.
