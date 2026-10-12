# GATE-20261010-13 — Gate ao vivo da Rodada 10 (Fase 11)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 11.
**Estado:** pendente. Os passos 1 e 2 dependem do dono.

## Suítes (antes do gate)

| Suíte | Resultado |
|---|---|
| `python -m pytest tests/` | 2188 passed, 6 skipped. A falha ambiental conhecida do transcript real ficou de fora. |
| `gatekeeper/test_gatekeeper.py` | 867 OK / 0 FAIL |
| `npm test` (inclui o mod) | 27 passed |
| Smoke visual headless (12 telas) | sem erro de JS |

## 1. Instalação (dono)

Com o autônomo ligado, o `guard_state` impede o agente de gravar em `~/.claude/hooks`. Rode você:

```
python install.py --non-interactive --skip-deps --security-mode hardened
```

Para gravar o fragmento managed, o modo hardened precisa de um terminal de administrador. A
instalação também instala o mod `gatekeeper-session` (`claude plugin install`). As sessões que já
estão abertas carregam o mod depois de `/reload-plugins` ou de reiniciar.

O botão "+" vem desligado. Para ligá-lo, rode:

```
gatekeeper-suite configure --set GATEKEEPER_MINIAPP_SPAWN=true
```

Residual de segurança opcional: acrescente `"Read(~/.claude/gatekeeper-suite/links/**)"` ao `deny`
do `settings.json`.

## 2. Publicação da Mini App (dono)

`miniapp/web` mudou para `?v=31` e ganhou `screens_sessions.js` e `screens_plan.js`. Publique:

```
git subtree split --prefix=miniapp/web -b gh-pages-tmp
git push origin gh-pages-tmp:gh-pages --force
git branch -D gh-pages-tmp
```

O push está adiado pelo Push Protection na `feat/remote-modes`, então a decisão é sua.

## 3. Checklist ao vivo (baseline → esperado)

| # | Item | Baseline | Esperado |
|---|---|---|---|
| a | Home | sessão velha aparece | só sessões abertas; fechar um terminal some em ≤10s; abrir aparece |
| b | Chip de atividade | inexistente | Executando/Parada coerentes com o terminal |
| c | Play | inexistente | "continue" enviado a uma sessão parada inicia um turno nela |
| d | Autônomo/piso no card | global | mudar numa sessão não muda a outra; o hook respeita |
| e | Live | só no chat | "Ver live" abre só a sessão tocada; o chat continua igual |
| f | Botão "+" | inexistente | abre o Windows Terminal com o pedido; a sessão nova aparece em modo manual |
| g | Link local | inexistente | `link_send` de A chega em B com o envelope e vice-versa; "Desvincular" fecha |
| h | Link entre máquinas | inexistente | só se houver um segundo host com túnel |
| i | Retomada | repetidas | nenhuma "execução retomada" sem reset ou teto maior em 24h |
| j | Permissão vencida | texto puro no Telegram | card com botões que decide o diálogo do terminal |
| k | Elicitation form/url | Aceitar vazio, sem URL | form fica no terminal; URL aparece com "Já concluí no navegador" |
| l | Plano | só feedback em texto | anotar por toque e "Pedir mudanças" envia o feedback numerado |
| m | Permissão (UI) | 3 botões | botão dividido; "Negar com motivo" envia a nota |

## Achado durante o gate: fase "aguardando o dono" reaberta ao fechar uma pergunta

**Sintoma:** a fase 11 foi marcada como `waiting_user`, porque esperava a instalação manual. Depois
de qualquer `AskUserQuestion`, ela voltava a `running`, e o Stop hook recusava encerrar com "Fases
pendentes".

**Causa:** `resolve_interaction` chamava `_fases_retomadas`, que movia **toda** fase `waiting_user`
para `running`, inclusive as que a interação não tinha pausado.

**Correção (`suite_core/run_manifest.py`):**
- A interação guarda `paused_phases`, as fases que ela mesma moveu de `running` para `waiting_user`.
- Ao fechar a última interação aberta, só essas fases voltam a `running`, e a lista é zerada.
- Uma fase marcada manualmente com `manifest phase … waiting_user` continua como está.

**Testes:** `tests/test_manifest_interactions.py::TestFaseAguardandoDono`.

| Caso | Antes → depois |
|---|---|
| fase marcada pelo agente | reaberta → continua `waiting_user` (RED → verde) |
| fase pausada pela própria pergunta | volta a rodar (preservado) |
| duas perguntas | só o fechamento da última retoma |

Suítes do manifesto: 374 passed; `gatekeeper/test_gatekeeper.py`: 867 OK.

## Resultado do gate: parte conferida pelo agente (2026-10-12)

**Instalação** (dono, 2026-10-11 19:20):
- Arquivos novos estão em `~/.claude/hooks/suite_core`.
- O fragmento hardened tem 5 hooks com `onFailure: "block"` e o matcher com
  `elicitation_url_dialog`.
- `claude plugin list` mostra `gatekeeper-session@gatekeeper-suite-mods` como ✔ enabled.
- A API da Mini App (pid 243380) e o monitor (pid 242748) foram iniciados às 00:28 de 12/10, depois
  da instalação, então rodam o código novo.
- **Mini App:** o GitHub Pages serve `screens_sessions.js?v=31`.

| # | Item | Resultado |
|---|---|---|
| a | Home | **OK.** O `dashboard`, pelo código instalado, lista só as 2 sessões abertas: `d0c57859` (gatekeeper-suite) e `e9380c74` (Langgo). As 2 de observação do claude-mem ficaram ocultas, e a sessão velha que aparecia antes sumiu. |
| b | Chip de atividade | **OK.** As duas sessões aparecem como `busy`, o que bate com os terminais. |
| d | Autônomo/piso | **OK** na leitura: `auto` e `floor` vêm por sessão. |
| g | Ferramenta `link_send` | **OK.** Registrada pelo mod nesta sessão interativa. Sem link, responde "Nenhum link ativo para esta sessão." |
| i | Retomada | **OK.** Desde 00:28 houve 4 `RESUME condition_cleared` (oscilação da janela semanal em 95–100%). Nenhuma deveria ir ao Telegram, e o dono confirma no chat. |

**Achado lateral (fora do escopo):** com a janela semanal em 95–100%, o governor alterna `PAUSE
metrics_unavailable_near_limit` e `RESUME condition_cleared` a cada ~5 min. Não notifica mais, mas a
pausa é real.

**Pendente de reinstalação:** a correção `paused_phases` (commit `6eb5ea9`) veio depois da instalação.

**Itens que dependem do dono no celular:**
- c: play
- e: live
- f: botão "+"
- g: link entre duas sessões
- j: permissão vencida
- k: elicitation
- l: plano anotado
- m: botão dividido

## Resultado do dono no celular (2026-10-12)

| # | Item | Resultado |
|---|---|---|
| a | Home só com as sessões abertas e o chip de atividade | **APROVADO** |
| e | Switch Live e "Ver live" abrindo só a sessão tocada | **APROVADO** |
| c | "Continuar" numa sessão parada inicia o turno (`$.prompt.submit` interativo, que a sondagem não cobria) | **APROVADO** |
| d, g | Autônomo/piso por card; link entre duas sessões | não testado |
| f | Botão "+" (precisa de `GATEKEEPER_MINIAPP_SPAWN=true`) | não testado |
| j, k, l, m | Permissão vencida, elicitation, plano anotado, botão dividido | não testado. Depende de surgir um pedido real. |

**Estado:** parcial. Os itens a, b, c, e e i foram aprovados ao vivo. O restante fica para quando a
situação real aparecer.
