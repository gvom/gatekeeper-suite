# GATE-20260909-13 — Fase 9 do redesign de UX (Rodada 2): componentes nativos em `config`

**Gap:** Plano `pure-hatching-cloud` (redesign de UX da Mini App, Rodada 2, Fase 9) — `docs/superpowers/plans/2026-09-09-miniapp-ux-09-componentes-nativos.md`
**Área:** Telegram Mini App — switch/select/range/number/dialog nativos em `config`, `minimum`/`maximum` expostos no backend, fluxo de escrita unificado com tratamento de `confirm_required`
**Estado:** APROVADO 2026-09-09

## Ambiente
- Página estática: https://glittery-syrniki-9a40a6.netlify.app/ (republicada pelo dono com os componentes nativos)
- Backend: `config_registry.snapshot()` mudou (expõe `minimum`/`maximum`) — daemon reinstalado e reiniciado nesta fase (`governor.monitor.restart_daemon()`), versão confirmada em `gatekeeper-suite governor status`
- Bot/chat: dono único; card sintético gerado via script isolado (`remote_ask()` real, evento sintético, nenhuma ferramenta executada)

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Chave booleana em Config | Switch (trilho+círculo), tocar liga/desliga | Dono confirmou: "Sim, funciona (esperado)" | ✅ |
| 2 | Chave enum em Config | `<select>` nativo, não mais botões empilhados | Dono confirmou: "Sim, funciona (esperado)" | ✅ |
| 3 | Chave numérica com intervalo | Slider (range) com valor ao vivo | Dono confirmou: sliders funcionando | ✅ |
| 4 | Chave numérica sem intervalo | Campo de número simples | Nenhuma chave editável hoje é numérica sem `minimum`/`maximum` (auditoria: 0 de 92 chaves editáveis) — aceito via revisão de código, mesmo padrão da Fase 3 | ✅ (via revisão) |
| 5 | Chave de texto/caminho | Chip que abre `<dialog>` com Cancelar/Salvar | Nenhuma chave `text`/`path` é `remote_editable` hoje (0 de 92) — código correto mas inalcançável até a Fase 12 destravar candidatas; aceito via revisão de código | ✅ (via revisão) |
| 6 | Chave crítica (`confirm_required`) | Ainda pede confirmação com os novos controles | Dono não encontrou chave crítica editável pra testar ao vivo — aceito via revisão de código: `writeSetting()` é o único caminho de escrita, compartilhado por switch/select/range/number/dialog | ✅ (via revisão) |
| 7 | Regressão — Rodada 1 + Fases 6-8 | Navegação, layout, paleta fixa continuam funcionando | Dono confirmou: "Tudo funciona (esperado)" | ✅ |
| 8 | Card de permissão sintético — decisão real | Decisão registrada corretamente pelo backend | Card decidido: `allow` — "[REMOTE] aprovado remotamente pelo dono" | ✅ |

## Achados fora do plano original
- `<select>`/`<input type=number|range>` não eram atingidos pela regra global `button{width:100%}`
  (só vale pra `<button>`) e não tinham NENHUM estilo próprio — corrigido na Task 4 antes de
  chegar ao gate (fundo/borda/`accent-color` adicionados).
- Variável órfã `valorAnterior` (nunca usada, sobra da conversão enum→select feita antes de um
  reinício de sessão) — removida na Task 3.
- Nenhuma chave `text`/`path` nem numérica-sem-intervalo é `remote_editable` hoje — os 2 caminhos
  de UI existem e passam por revisão de código, mas ficam inalcançáveis em uso real até a Fase 12
  destravar candidatas do levantamento já feito na Rodada 2.

## Pendências
Nenhuma bloqueante. Itens 4, 5 e 6 aceitos via revisão de código (mesmo padrão de gates anteriores
deste arco pra cenários sem dado real disponível pra testar ao vivo) — ficam re-verificáveis ao
vivo assim que a Fase 12 destravar as chaves candidatas. Com a Fase 9 fechada, a Fase 10 (feedback
nativo: popups próprios no lugar de `tg.showAlert`) pode começar.
