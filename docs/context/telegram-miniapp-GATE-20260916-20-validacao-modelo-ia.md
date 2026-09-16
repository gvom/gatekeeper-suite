# GATE-20260916-20 — Fase 16 do redesign de UX (Rodada 3): validação real de modelo de IA via API do provedor

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 3, Fase 16) — `docs/superpowers/plans/2026-09-16-miniapp-ux-16-validacao-modelo-ia.md`
**Área:** Telegram Mini App — os 8 campos de modelo de IA buscam a lista real do provedor (`GET /v1/miniapp/providers/<backend>`) antes de aceitar texto livre
**Estado:** APROVADO 2026-09-16

## Ambiente
- Página estática: GitHub Pages, publicada via `git subtree split` (v=19 pra rota+dialog, v=20
  pro fix do indicador de carregamento achado no próprio gate).
- Backend: rota nova `GET /v1/miniapp/providers/<backend>` (`routes_read.py`); reinstalado + daemon
  reiniciado (mudança de backend).
- Bot/chat: dono único; cards de permissão sintéticos (`remote_ask()` real, evento sintético,
  nenhuma ferramenta executada) — 2 relançamentos durante o gate, checklist confirmado via
  pergunta direta ao dono em ambos.

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Campo de modelo com provedor alcançável (Gemini com credencial real) | Diálogo mostra `<select>` com modelos reais | Confirmado (após corrigir o achado abaixo) | ✅ |
| 2 | Campo de modelo sem credencial/inalcançável (Claude sem `ANTHROPIC_API_KEY`, Ollama sem servidor local respondendo) | Diálogo cai pro `<input>` de texto com aviso; edição continua funcionando | Confirmado (após corrigir o achado abaixo) | ✅ |
| 3 | Selecionar/digitar e salvar | Funciona pelo caminho de sempre | Confirmado | ✅ |
| 4 | Regressão — Rodadas 1-2 + Fases 13-15 inteiras | Continuam funcionando | Confirmado | ✅ |

## Achados fora do plano original
- **Indicador de carregamento ausente (bug real, corrigido no próprio gate).** Primeiro relato do
  dono: nenhum select nem aviso aparecia pra nenhum campo de modelo — nem select, nem mensagem de
  falha, nada visível. Investigação: testado o backend por socket real com initData assinado de
  verdade (não só chamada direta de função Python) e simulado o front-end inteiro com um stub de
  DOM em Node rodando o `screens_read.js` de verdade — os dois passaram limpo com os payloads reais
  do `probe_provider()`. A causa real: nenhum sinal visível aparecia ENQUANTO a busca ainda estava
  rodando (`avisoModelo` nascia `hidden=true`, só virava visível na falha) — pra provedores rápidos
  (Gemini, ~0.4s) o dono nem percebia a espera, mas pra provedores lentos (Ollama local, 4s+ na
  medição real) ou aparentemente instantâneos-mas-sem-sinal (Claude sem credencial, que na verdade
  já respondia rápido mas o retest inicial ainda estava em cache do GitHub Pages), parecia que nada
  estava acontecendo. Corrigido: mostra "Buscando modelos reais do provedor..." desde o início,
  troca pro `<select>` (sucesso) ou pro aviso de falha (nunca fica sem nenhum sinal visível).
  Publicado como v=20, confirmado pelo dono.
- **Pergunta do dono sobre `GATEKEEPER_BACKEND_CHAIN` continuar travado**, levantada durante o
  gate: confirmado que a chave nunca foi `remote_editable` (nem a leva de destravamento da Fase 12
  mexeu nela) — risco real explicado ao dono (CSV livre sem validação de formato, governa a cadeia
  PRINCIPAL de decisão do guardião inteiro, um typo só quebra depois, silenciosamente). Diferente
  das duas chaves da Fase 15 (valor único), `BACKEND_CHAIN` é lista ORDENADA — não cabe num
  `<select>` nem nos chips sem ordem já implementados. Decisão do dono: nova fase dedicada em vez
  de deixar travado pra sempre. Registrada como **Fase 17** (reordenar + validar contra allowlist de
  backends conhecidos) no plano estratégico; a antiga Fase 17 (gate final consolidado) virou
  **Fase 18**.

## Pendências
Nenhuma bloqueante pra fechar esta fase. Com a Fase 16 fechada: Fase 17 (editor de
`GATEKEEPER_BACKEND_CHAIN`) começa a seguir.
