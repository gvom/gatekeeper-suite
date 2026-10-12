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
