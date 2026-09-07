# Fase 2 do redesign de UX da Mini App — paridade do modo autônomo na tela `permission`

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 2)
**Fase anterior:** `docs/superpowers/plans/2026-09-04-miniapp-ux-01-navegacao-e-home.md` (Fase 1,
gate `GATE-20260906-04` aprovado)

## Goal

A tela `permission` da Mini App hoje só oferece Allow/Deny/Local (`_MINIAPP_PERMISSION_CODES =
("a","d","l")`). O chat, na mesma decisão, também oferece ações de **estado** — ativar modo
autônomo, subir/descer piso, cancelar (códigos `A`/`U`/`B`/`C`) — que NÃO decidem a permissão,
só mudam o comportamento de decisões futuras na sessão. Fechar essa lacuna: mesmas quatro ações
disponíveis na Mini App, mesma autoridade única (`gatekeeper.py`), zero import cruzado.

## Architecture

**Verificação prévia (feita antes de escrever este plano, linhas reais confirmadas):**
- `gatekeeper.py:8392-8536` — laço `while True` de `_remote_ask_legacy`: a cada volta,
  `_miniapp_take_permission(_miniapp_card)` (linha 8402) é chamado ANTES do `getUpdates`; se vazio,
  segue pro polling do Telegram. Dentro do polling, `code in ("A","U","B","C")` (linha 8457) trata
  ação de estado: dedup via `_remote_ask_mark_state_click` (linha 6999, grava em `state_cbs` do
  MESMO store/lease do nonce), depois `_apply_autonomous`/`_raise_floor`/`_lower_floor` (linhas
  8483/8503/8514), depois `answerCallbackQuery` + reedição do teclado.
- `gatekeeper.py:7988-8018` — `_miniapp_permission_card` (posta o card `kind=permission`,
  `options=("a","d","l")` fixo) e `_miniapp_take_permission` (consome `inbox.take(card_id)`,
  CAS terminal `answered→consumed`, só aceita a/d/l).
- `suite_core/miniapp/decision_inbox.py` — `post_card`/`read`/`answer`/`take`/`close`/`gc` são
  todos CAS terminal (`open→answered→consumed` ou `open→closed`) via `_cas` (linha 102) sob
  `FileLease`. **Nenhuma função hoje escreve num card `open` sem fechá-lo** — é exatamente essa
  peça que falta para uma ação de estado repetível.
- `suite_core/miniapp/routes.py:133-145` — `card_answer` é a rota CAS terminal (`POST
  cards-answer/<id>`), correta pra a decisão final, errada pra ação de estado (chamá-la de novo no
  mesmo card falha com 409 depois da primeira resposta).
- `miniapp/web/app.js:275-309` — `SCREENS.permission`: renderiza allow/deny/local a partir de
  `json.options`, cada botão chama `POST cards-answer/<id>` e fecha a Mini App.

**Desenho (sem import cruzado, uma autoridade só — `ESC-20260825-01`):**
1. Canal de estado separado do CAS de decisão: uma ação de estado (`A`/`U`/`B`/`C`) escrita pela
   API/Mini App num campo do MESMO card (`pending_state_action`), sob o MESMO `FileLease`, SEM
   fechar o card (`state` continua `open`) e SEM tocar no CAS `answer`/`take` existente.
2. O laço de `_remote_ask_legacy` (já dono exclusivo da decisão) passa a também consumir esse
   campo a cada volta, chamando o MESMO helper que já aplica `_apply_autonomous`/`_raise_floor`/
   `_lower_floor` para o clique do chat — extraído do bloco `code in ("A","U","B","C")` pra não
   duplicar lógica de segurança em dois lugares.
3. Depois de aplicar, o laço grava o estado resultante (autônomo ativo?, piso atual) de volta no
   `payload` do MESMO card `open` (nova função de escrita não-terminal em `decision_inbox`), pra
   a tela poder reconsultar via `GET cards/<id>` (rota já existente, sem mudança) e mostrar o
   estado atualizado.
4. A API da Mini App nunca chama `_apply_autonomous` nem importa `gatekeeper.py` — só enfileira a
   intenção no card; quem decide e aplica continua sendo o mesmo laço de sempre.

**Diferença de dedup vs. o chat:** o clique do chat chega via `getUpdates`, que pode reentregar o
mesmo update em replay de poll (por isso o dedup por `cq_id` em `state_cbs`). O POST da Mini App é
uma chamada HTTP direta, autenticada por HMAC do `initData`, sem esse reaproveitamento de poll —
não precisa do mesmo dedup por id de clique. Continua existindo uma janela pequena: dois toques
rápidos no MESMO botão antes do laço consumir o primeiro. Aceito como o pior caso é idempotente ou
clampado (ativar duas vezes = mesmo estado; subir piso além do topo = clampado, mensagem "não
mudou"), igual ao chat.

## Tech Stack

Mesma pilha da Fase 1: Python (`gatekeeper.py`, `suite_core/miniapp/`), vanilla JS/CSS
(`miniapp/web/`), TDD com `pytest`, mesma CSP (sem CDN, sem `innerHTML`, guardada por
`tests/test_miniapp_web_static.py`).

## Global Constraints

- Nenhum import de `gatekeeper.py` a partir da API da Mini App (processo separado) — `ESC-20260825-01`.
- Uma autoridade só sobre estado autônomo: `_apply_autonomous`/`_raise_floor`/`_lower_floor`
  continuam chamados só de dentro do laço de `_remote_ask_legacy`, nunca de `suite_core/miniapp/`.
- Card `permission` continua CAS terminal pra decisão final (a/d/l) — o canal de estado é
  aditivo, nunca substitui nem reabre o CAS existente.
- Qualquer edição em `gatekeeper.py:8392-8536` (a área de segurança já tocada duas vezes no Arco C
  — Task 10, Task 14): grep de verificação das linhas/assinaturas reais IMEDIATAMENTE ANTES de
  editar (código muda de linha a cada commit); qualquer divergência de estrutura vs. o que este
  plano descreve vira escalonamento ao dono, não decisão solo.
- Com as flags `GATEKEEPER_MINIAPP_*` no default (chat puro), o payload ao chat continua
  byte-idêntico — nenhuma task deste plano deve tocar esse caminho quando a Mini App está
  desligada. Testes de snapshot existentes continuam a garantia.
- `python -m pytest tests/ -q` verde antes e depois de cada task.

## Gap Analysis

| ID | Gap | Estado atual | Estado desejado |
|---|---|---|---|
| GAP-20260906-01 | Sem canal de estado não-terminal no Decision Inbox | Todo card `open` só sai do estado `open` fechando (`answer`/`close`) | Nova dupla `post_state_action`/`take_state_action`, mais `update_open_payload`, todas sob o mesmo `FileLease`, sem tocar `state` |
| GAP-20260906-02 | Card `permission` tem `options` fixo em a/d/l, sem estado autônomo atual | Front-end não sabe se o autônomo já está ligado nem o piso | Payload do card ganha `auto`/`floor` no momento da criação, atualizados pelo laço a cada ação |
| GAP-20260906-03 | Lógica de aplicar A/U/B/C só existe inline no bloco do callback do Telegram | Duplicar essa lógica pra Mini App reabriria risco de dessincronia entre os dois caminhos | Extrair helper único (`_apply_remote_state_action` ou nome equivalente após grep), chamado pelos dois caminhos |
| GAP-20260906-04 | Sem rota HTTP para ação de estado | Só existe `POST cards-answer/<id>` (CAS terminal) | Nova rota `POST cards-action/<id>` (enfileira, não decide) |
| GAP-20260906-05 | Tela `permission` da Mini App sem botões de estado | Só Allow/Deny/Local | Botões equivalentes a A/U/B/C, com texto do estado atual (ativo?/piso) |

## Task 1: Canal de estado no Decision Inbox

**Files:** `suite_core/miniapp/decision_inbox.py`, `tests/test_miniapp_inbox.py`

- [x] Teste que falha primeiro, em nova classe `StateActionTests`:
  - `post_state_action` grava a ação (`"A"`/`"U"`/`"B"`/`"C"`) num card `open` sem mudar `state`;
    devolve `True`.
  - `post_state_action` em card `answered`/`consumed`/`closed`/inexistente devolve `False`, não
    escreve nada.
  - `take_state_action` devolve a ação e limpa o campo (uma vez só — segunda chamada devolve
    `None`); card continua `open`.
  - `update_open_payload(card_id, patch)` faz merge raso no `payload` de um card `open` sem mudar
    `state`; devolve `False` se o card não estiver mais `open`.
- [x] Implementado: as três funções seguem o padrão de `_cas` (mesmo `FileLease`, mesmo
  `atomic_write_json`), mas sem transição de `state` — mutação condicional a `dados.get("state")
  == OPEN`.
- [x] Suíte do arquivo verde (19 passed); suíte completa verde (1876 passed, 6 skipped).
- [x] Commit:
```bash
git add suite_core/miniapp/decision_inbox.py tests/test_miniapp_inbox.py docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "feat: canal de estado nao-terminal no Decision Inbox da Mini App"
```

## Task 2: Estado inicial no card + rota HTTP de ação

**Files:** `gatekeeper/gatekeeper.py` (`_miniapp_permission_card`), `suite_core/miniapp/routes.py`,
`tests/test_miniapp_routes.py`, `tests/test_miniapp_permission_remote.py`

**Grep de verificação antes de editar `gatekeeper.py`:** confirmado — linhas 7988/8338 inalteradas
desde a escrita deste plano.

- [x] Teste que falha: `_miniapp_permission_card` passa a incluir `auto` (bool) e `floor` (str) no
  payload do card, lidos via `_is_autonomous(session_id)`/`_auto_floor(session_id)` no momento da
  criação — `session_id` novo parâmetro opcional (`""` por default, testes existentes intactos),
  passado pelo call site com `event.get("session_id", "")` (linha 8338).
- [x] Teste que falha (`tests/test_miniapp_routes.py`): `POST cards-action/<id>` com
  `{"action": "A"}` (ou U/B/C) num card `permission` aberto devolve `200 {"ok": true}` e chama
  `inbox.post_state_action`; ação fora de `("A","U","B","C")` devolve `400`; card não `permission`
  ou inexistente devolve `404`; card não `open` devolve `409`.
- [x] Implementado: `ROUTE_CARDS_ACTION_PREFIX`/`card_action` em `routes.py`, registrado em
  `register_all`; ajuste do payload em `_miniapp_permission_card`.
- [x] Suíte completa verde (1883 passed, 6 skipped).
- [x] Commit:
```bash
git add gatekeeper/gatekeeper.py suite_core/miniapp/routes.py tests/test_miniapp_permission_remote.py tests/test_miniapp_routes.py docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "feat: estado autonomo inicial no card de permissao e rota de acao da Mini App"
```

## Task 3: Consumir a ação de estado no laço de `_remote_ask_legacy`

**Risco mais alto do pacote — mesma área tocada nas Tasks 10/14 do Arco C original.**

**Files:** `gatekeeper/gatekeeper.py`

**Grep de verificação IMEDIATAMENTE antes de editar:** confirmado — estrutura do bloco
`code in ("A","U","B","C")` intacta (linhas deslocadas por +8 desde a Task 2, mesmo conteúdo).

Nenhum teste existente cobria o comportamento inline do bloco A/U/B/C antes desta task (grep
confirmou: só `test_remote_health_modes.py` toca `_remote_ask_legacy`, e não nesse ramo) — TDD
aplicado à extração em si, com testes novos por código (A/C/U/B) mockando
`_apply_autonomous`/`_raise_floor`/`_lower_floor`/`_is_autonomous`.

- [x] Extraído o corpo do bloco `code in ("A","U","B","C")` para `_apply_remote_state_code(code,
  sid_estado) -> str`, colocada logo após `_remote_ask_mark_state_click` — preserva byte a byte
  o comportamento original (mensagens de log, textos de ack, tratamento de exceção). O bloco
  inline no callback do chat vira uma chamada única a esse helper.
- [x] Teste que falha primeiro, em `tests/test_miniapp_permission_remote.py`
  (`ApplyRemoteStateCodeTests`, 7 casos: A liga com TTL, A com erro, C desliga, C ainda ligado
  após falha, U sobe piso, B desce piso preso, U com exceção não propaga).
- [x] Novos helpers `_miniapp_take_state_action(card_id)` e `_miniapp_reflect_state(card_id,
  session_id)` (mesmo padrão de `_miniapp_take_permission`), com testes próprios
  (`MiniappStateChannelTests`, 4 casos).
- [x] Laço principal: logo após o bloco de `_miniapp_take_permission` (antes do cálculo de
  `wait`), nova chamada consome `_miniapp_take_state_action(_miniapp_card)`; se vier
  `A`/`U`/`B`/`C`, aplica via `_apply_remote_state_code`, reflete o estado no card via
  `_miniapp_reflect_state`, e reedita o MESMO teclado do chat (`_permission_keyboard` +
  `_remote_edit_keyboard`) com a mesma releitura TOCTOU (`_remote_ask_by_nonce`) já usada pelo
  caminho do chat — chat e Mini App ficam sincronizados no mesmo teclado. O laço não decide nada
  e não sai do `while True`.
- [x] Suíte completa verde (1894 passed, 6 skipped) — nenhum teste de comportamento byte-idêntico
  do chat quebrou.
- [x] Commit:
```bash
git add gatekeeper/gatekeeper.py tests/test_miniapp_permission_remote.py docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "refactor: extrai aplicacao de acao de estado A/U/B/C e liga o canal da Mini App"
```

## Task 4: Botões de estado na tela `permission`

**Files:** `miniapp/web/app.js`, `tests/test_miniapp_web_static.py` (guardas de CSP/segurança, se
aplicável)

- [x] `SCREENS.permission` (linha ~275) ganha uma segunda barra de ações (`.state-actions`) com
  os equivalentes a A/U/B/C: botão único de toggle ("Ativar automático"/"Desligar automático"
  conforme `estado.auto`), mais "Subir piso"/"Descer piso" sempre visíveis, com um rótulo à parte
  mostrando o piso atual. Cada botão chama `POST cards-action/<id>` (sem `showConfirm` — ação
  reversível e repetível, ao contrário da decisão final) e, ao terminar, reconsulta `GET
  cards/<id>` pra atualizar os rótulos com o novo `auto`/`floor`, sem fechar a Mini App
  (`tg.close()` continua só no allow/deny/local). Falha de rede vira `tg.showAlert` (mesmo padrão
  de erro honesto do chat), não um sucesso silencioso.
- [x] i18n pt/en para os novos rótulos (`permAutoOn`/`permAutoOff`/`permFloorUp`/`permFloorDown`/
  `permFloorNow`/`permStateFail`).
- [x] CSS (`app.css`): `.state-actions` sem cor semântica (transparente, borda neutra) — mesma
  regra do chat (`_permission_keyboard`: ações de estado não levam cor, reservada ao terminal).
- [x] `node C:\Users\gvome\.claude\skills\impeccable\scripts\detect.mjs --json` sobre
  `miniapp/web/app.js`/`app.css` — nenhum achado.
- [x] Guardas de CSP (`tests/test_miniapp_web_static.py`) verdes; `node -c app.js` confirma
  sintaxe.
- [x] Suíte completa verde (1894 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/app.js miniapp/web/app.css docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "feat: botoes de estado A/U/B/C na tela permission da Mini App"
```

### Task 4.5 (achada durante o gate, fora do plano original): latência de polling deixava o estado parecendo travado

**Contexto:** ao testar o item 2 do gate (subir/descer piso), o toque em "Subir piso" funcionou
no laço do daemon (log confirmou: `[OK] Modo autonomo ATIVADO` / `Piso ja esta no maximo`), mas a
tela não refletiu — o dono relatou "muito lenta a interação, desta forma não é utilizável". Causa
raiz: `sendState` fazia UMA reconsulta (`GET cards/<id>`) imediatamente após o `POST
cards-action/<id>`, mas o laço de `_remote_ask_legacy` só reavalia `_miniapp_take_state_action` a
cada volta do seu próprio polling do Telegram (até `_miniapp_poll_cap()`, ~5s por padrão) — a
reconsulta única quase sempre pegava o card ainda com a ação pendente, mostrando o estado antigo
como se nada tivesse acontecido. Um teste paralelo com toques rápidos também bateu um rate limit
pré-existente (`ANON_LIMIT_PER_MIN=30`, `api_server.py`) — não é bug, é proteção correta contra
abuso, só evidenciada pelo ritmo de teste, não pelo uso normal.

**Decisão de escopo:** expor `pending_state_action` na resposta de `GET cards/<id>` (campo já
existente no card, só não retornado) e fazer a tela reconsultar em intervalos curtos até a ação
sumir (aplicada) ou esgotar tentativas — sem tocar no laço do daemon (`gatekeeper.py`, área de
risco mais alto já fechada na Task 3).

**Files:** `suite_core/miniapp/routes.py` (`card_get`), `tests/test_miniapp_routes.py`,
`miniapp/web/app.js`.

- [x] Teste que falha: `test_get_card_expoe_acao_de_estado_pendente` — `GET cards/<id>` devolve
  `pending_state_action` (`None` sem ação pendente, o código depois de `post_state_action`).
- [x] Implementado: `card_get` inclui `"pending_state_action": dados.get("pending_state_action")`
  na resposta.
- [x] `sendState` (app.js) ganha `pollAteAplicar` e `setBusy` (desabilita os botões de estado e
  mostra "Aplicando…" durante a espera). **Refinado em seguida:** a primeira versão reconsultava
  a cada 700ms por até 8 tentativas — no reteste ao vivo, a aplicação real levou 5-11s (várias
  voltas do polling do daemon), e as reconsultas rápidas multiplicaram requisições a ponto de
  bater no MESMO rate limit (`ANON_LIMIT_PER_MIN=30`) que motivou este fix, sem resolver a
  lentidão percebida. Versão final: 3 tentativas espaçadas (6s, depois +3s, depois +3s — até 12s
  no pior caso), cobrindo a latência real observada com poucas requisições extras.
- [x] i18n `permApplying` pt/en.
- [x] Guardas de CSP verdes; `node -c app.js` confirma sintaxe; detector `impeccable` sem achados.
- [x] Suíte completa verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add suite_core/miniapp/routes.py tests/test_miniapp_routes.py miniapp/web/app.js docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "fix: tela de permissao espera o daemon aplicar a acao de estado antes de exibir"
```

### Task 4.6 (achada durante o gate, fora do plano original): botão de abrir a Mini App sumia do chat após ação de estado

**Contexto:** ao retestar o item 3 (Desligar automático), o dono relatou que o botão de abrir a
Mini App sumiu da mensagem do pedido no chat depois de interagir. Causa raiz: `_permission_keyboard`
só anexa a linha `web_app` quando recebe `card_id` (via `_miniapp_finish_keyboard`), mas os DOIS
pontos que reeditam o teclado depois de aplicar uma ação de estado — o do callback do chat
(pré-existente, Arco C original, Task 14/15) e o novo canal da Mini App (Task 3 deste plano) —
chamavam `_permission_keyboard(nonce, sid)` sem passar `card_id`. Bug pré-existente desde antes
desta fase (a extração da Task 3 preservou o comportamento byte a byte, herdando o defeito), só
evidenciado agora porque o fluxo desta fase é o primeiro a exercitar ações de estado repetidamente
com a Mini App aberta pela mesma mensagem.

**Files:** `gatekeeper/gatekeeper.py` (dois call sites de `_permission_keyboard` dentro do laço de
`_remote_ask_legacy`).

- [x] Grep de verificação imediatamente antes de editar: linhas 8520/8610 confirmadas.
- [x] Implementado: os dois call sites passam `card_id=_miniapp_card`, preservando o botão
  `web_app` na mensagem do chat depois de qualquer ação de estado, tanto vinda do chat quanto da
  Mini App.
- [x] Sem teste automatizado direto (mesma limitação da Task 3 — laço sem harness de teste,
  `_permission_keyboard` já testada isoladamente em `KeyboardTests`); verificação por suíte
  completa + reteste ao vivo do gate.
- [x] Suíte completa verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add gatekeeper/gatekeeper.py docs/superpowers/plans/2026-09-06-miniapp-ux-02-permissao-autonomo.md
git commit -m "fix: preserva o botao web_app no teclado apos acao de estado A/U/B/C"
```

---

## Task 5: Gate manual da Fase 2 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-05-permissao-autonomo.md`
- Modify: `docs/context/INDEX.md`

Pré-condição: suíte verde; página estática publicada; daemon reiniciado.

- [x] **Gate manual** (confirmado pelo dono no Telegram real, cards sintéticos via script isolado
  pra não interferir na sessão de trabalho):
  1. Pedido de permissão real → abrir pela Mini App → botão "Ativar automático" → autônomo liga.
     — [x] confirmado (após Task 4.5)
  2. Com autônomo ativo, "Subir piso"/"Descer piso" na Mini App movem o piso, refletido na tela
     sem sair dela. — [x] confirmado ("Sim, atualizou (esperado)", após dois refinos do polling)
  3. "Desligar automático" desliga; rótulo volta a "Ativar automático". — [x] confirmado ("Sim
     (esperado)", após Task 4.6)
  4. Depois de qualquer ação de estado, a decisão final (Allow/Deny/Local) continua funcionando
     normalmente no mesmo card. — [x] confirmado ("Sim, decidiu e fechou (esperado)" — `allow`)
  5. Regressão: com `GATEKEEPER_MINIAPP_ENABLED=false` (chat puro), os botões A/U/B/C do chat
     continuam funcionando exatamente como antes. — [x] aceito via suíte automatizada (1895
     passed, 6 skipped, em todas as rodadas desta fase), mesmo padrão do gate da Fase 4 do Arco C
     original.
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260907-05-permissao-autonomo.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Commit final.

---

## Próximo passo

Com a Fase 2 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-03-sistema-de-design.md`
(Fase 3 do plano estratégico — tokens visuais, ícones SVG inline, variantes semânticas de botão,
skeleton de carregamento, fallback com "tentar de novo").
