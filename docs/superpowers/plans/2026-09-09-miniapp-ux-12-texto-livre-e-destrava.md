# Fase 12 do redesign de UX da Mini App (Rodada 2) — texto livre, destravar config, gate final

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 12, Rodada 2)
**Fase anterior:** Fase 11 (`GATE-20260909-15`, multi-sessão), aprovada.
**Última fase da Rodada 2.**

## Goal

Três entregas fecham a Rodada 2: (1) anotação de texto livre opcional junto da decisão de
`permission` — mesmo padrão do `feedback` de `plan`, nunca decide nada, só some junto como
contexto; (2) destravar as chaves de config sem motivo de segurança declarado (exceto URL); (3)
gate final consolidado cobrindo Fases 6-12 + `/impeccable document` de novo (a paleta mudou na
Fase 7, o `DESIGN.md` atual já reflete isso desde `GATE-20260909-11` — conferir se ainda bate).

## Architecture (estado atual confirmado por leitura direta)

**Texto livre em `permission` — zero precedente, `plan` é o modelo a copiar:**
- `_MINIAPP_PERMISSION_CODES = ("a", "d", "l")` (`gatekeeper.py:8043`) — fechado, sem canal de
  texto.
- `_validate_answer()` (`suite_core/miniapp/routes.py:101-131`): branch `plan` (linha 120-125) JÁ
  aceita `feedback` (`FEEDBACK_MAX = 4000`, linha 88); branch `permission` (linha 126-130) só
  aceita `decision`. Estender o branch `permission` pra aceitar `feedback` opcional é uma mudança
  de 2 linhas, mesmo padrão do `plan`.
- `_miniapp_take_permission(card_id) -> str` (`gatekeeper.py:8073-8083`): hoje só extrai
  `carga.get("decision")` e devolve o código; precisa devolver `(codigo, feedback)` — mudança de
  assinatura com 1 chamador (`gatekeeper.py:8498`).
- Chamador (`gatekeeper.py:8487-8508`, dentro do laço de `_remote_ask_legacy`): `dec, rs =
  _MAP.get(_code_miniapp, (...))` — `rs` é a RAZÃO devolvida ao terminal/log, não a decisão. A
  anotação entra ali: se `feedback` não vazio, `rs` vira `rs + " — " + feedback` (ou similar) ANTES
  de `return dec, rs` — nunca influencia `dec` (o código continua vindo só de `_code_miniapp`/
  `_MAP`). Grep de verificação das linhas reais IMEDIATAMENTE antes de editar (protocolo já
  seguido nas Fases 2 e 11 pra este mesmo arquivo).
- Frontend: `SCREENS.plan` (`app.js:285-310`) já tem o padrão exato — `<textarea>` com
  `maxLength = 4000`, placeholder `L.planFeedback`, enviado junto de `value` no corpo do POST.
  `SCREENS.permission` replica: textarea opcional (nunca obrigatória), enviada junto de
  `decision` seja qual for o código escolhido (a/d/l).

**Config a destravar — auditoria refeita nesta fase (56 chaves travadas hoje, `config_registry.py`):**
- **Candidatas confirmadas (14, sem motivo de segurança declarado, sem semântica de URL/caminho):**
  `GATEKEEPER_NOTIFY_QUIET_START`, `GATEKEEPER_NOTIFY_QUIET_END`, `GATEKEEPER_SMART_REVIEW_TIERS`,
  `GATEKEEPER_MODEL`, `GATEKEEPER_GEMINI_MODEL`, `GATEKEEPER_CEREBRAS_MODEL`,
  `GATEKEEPER_CUSTOM_MODEL`, `GATEKEEPER_OPENAI_MODEL`, `GATEKEEPER_OPENROUTER_MODEL`,
  `GATEKEEPER_CLAUDE_MODEL`, `GATEKEEPER_CLAUDE_CLI`, `GATEKEEPER_CLAUDE_HEADLESS_MODEL`,
  `GATEKEEPER_SUITE_LAUNCHED_BY`, `GATEKEEPER_FALLBACK_BACKEND`.
- **Excluídas por serem URL (regra já decidida pelo dono):** `GATEKEEPER_OLLAMA_URL`,
  `GATEKEEPER_GEMINI_URL`, `GATEKEEPER_CEREBRAS_URL`, `GATEKEEPER_CUSTOM_URL`,
  `GATEKEEPER_OPENAI_BASE_URL`, `GATEKEEPER_HF_URL` (6 chaves).
- **Excluídas por serem chave de API/segredo (`sensitivity="sensitive"`):**
  `GATEKEEPER_GEMINI_API_KEY`, `GATEKEEPER_CEREBRAS_API_KEY`, `GATEKEEPER_CUSTOM_API_KEY`,
  `OPENROUTER_API_KEY` (4 chaves) — nunca eram candidatas, ficam travadas.
  ​
- **Achado novo desta auditoria, fora da lista original da Rodada 2 — decisão conservadora
  tomada, não pedida ao dono:** `GATEKEEPER_PROJECT_CWD` e as 6 `GOVERNOR_*_PATH`/
  `GOVERNOR_*_DIR_PATH` (`STATE_FILE_PATH`, `CHECKPOINT_PATH`, `LOCK_FILE_PATH`, `LOG_FILE_PATH`,
  `INFLIGHT_DIR_PATH`, `RECOVERY_DIR_PATH`) são `kind=path`/`sensitivity=normal`, sem motivo
  declarado — TECNICAMENTE bateriam no critério "sem motivo de segurança declarado". Mas
  redirecionar onde o governor lê/escreve estado é um risco análogo ao de URL (a regra do dono foi
  "risco de redirecionamento de chamada de API"; redirecionar arquivo de estado é o mesmo risco,
  só que pra disco em vez de rede) — a lista original da Rodada 2 (achados da revisão) nunca
  incluiu essas 7 chaves como candidatas. Ficam travadas por analogia à regra de URL, não
  destravadas por omissão. Mencionar ao dono no gate final; reverter se ele discordar.
- Todas as 14 candidatas confirmadas ganham `remote_editable=True` — mudança aditiva, uma linha
  por `Setting`, nenhuma outra alterada.

**`/impeccable document`:** `DESIGN.md`/`​.impeccable/design.json` já foram reescritos na Fase 7
(`GATE-20260909-11`) pra paleta fixa. Rodar o detector/gerador de novo aqui é conferência, não
reescrita esperada — a menos que as Fases 8-11 tenham introduzido padrões não documentados (barra
de navegação inferior, switch/select/range/dialog/toast).

## Task 1: Texto livre em `permission`

**Files:** `suite_core/miniapp/routes.py`, `gatekeeper/gatekeeper.py`, `miniapp/web/app.js`

- [x] `_validate_answer()` branch `permission`: aceita `feedback` opcional (mesmo `FEEDBACK_MAX`),
  devolve `{"decision": decisao, "feedback": feedback}`.
- [x] `_miniapp_take_permission()`: devolve `(codigo, feedback)` em vez de só `codigo`.
- [x] Chamador (`gatekeeper.py:8504-8516`, grep de verificação antes de editar): desempacota a
  tupla nova, anexa `feedback` (se não vazio) à razão (`rs`) devolvida com um `—` separador —
  NUNCA ao código de decisão (`dec` continua vindo só de `_MAP.get(_code_miniapp, ...)`).
- [x] `SCREENS.permission` (`app.js`): `<textarea>` opcional, mesmo padrão de `SCREENS.plan`
  (`maxLength=4000`, nunca obrigatória), enviada junto de `decision` no POST.
- [x] Achado fora do escopo original corrigido nesta task: `<textarea>` (usada por `plan` desde a
  Rodada 1 e agora por `permission`) nunca teve NENHUM estilo próprio — o branco padrão do
  navegador só coincidia por acaso com o tema claro antigo do Telegram; ficou visível agora que a
  paleta é fixa (Fase 7). Adicionada regra `textarea` genérica em `app.css`.
- [x] Testes: `tests/test_miniapp_routes.py` (validação de `feedback` no branch `permission`,
  rejeita acima do limite, aceita omitido), `tests/test_miniapp_permission_remote.py` (retorno em
  tupla, feedback nunca influencia o código) — TDD, RED confirmado antes de cada implementação;
  harness próprio de `gatekeeper.py` também conferido (793 OK | 0 FAIL).
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos); suíte completa verde
  (1914 passed, 6 skipped).
- [x] Commit.

## Task 2: Destravar as 14 chaves candidatas

**Files:** `suite_core/config_registry.py`

- [x] **Achado durante a implementação, resolvido com o dono:** um teste de invariante já
  existente (`test_config_registry.py:56`,
  `test_the_editable_rule_is_type_and_sensitivity_not_a_hand_list`) garantia que
  `remote_editable=True` só valia pra `kind` em `{bool, enum, int, float, duration_s,
  duration_ms}` — nunca `text`/`path` — com motivo explícito no docstring: "não aceita texto
  livre para não ter parsing de entrada do usuário". Essa regra é de antes da Fase 9 (só o chat,
  via botões, editava config); a Mini App agora edita `text` por `<dialog>` com limite de
  tamanho, mesma disciplina seguraque o `feedback`. Perguntado ao dono: escolheu destravar 13 das
  14 candidatas e MANTER `GATEKEEPER_CLAUDE_CLI` travada — é o binário/CLI invocado como
  fallback, texto livre ali é redefinir o executável chamado, risco maior que nome de modelo.
- [x] `remote_editable=True` nas 13 chaves restantes — uma linha por `Setting`, aditivo, nenhuma
  outra propriedade muda. `GATEKEEPER_CLAUDE_CLI` permanece com comentário explicando a exclusão.
- [x] Teste de invariante atualizado: `POR_DIALOG_COM_LIMITE = POR_BOTAO | {"text"}` pra
  verificação de "editável implica kind seguro"; a verificação de completude ("normal +
  kind-por-botão implica editável") continua restrita ao conjunto original (bool/enum/numérico),
  já que `text` agora é curado chave a chave, não "todo normal vira editável".
- [x] Testes novos em `tests/test_config_registry.py` confirmando as 13 chaves `remote_editable=True`
  e que as excluídas (URL, API key, `PROJECT_CWD`/`GOVERNOR_*_PATH`, `GATEKEEPER_CLAUDE_CLI`)
  continuam `False` — TDD, RED confirmado antes da implementação.
- [x] Suíte completa verde (1916 passed, 6 skipped).
- [x] Commit.

## Task 3: Gate final consolidado + `/impeccable document`

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-16-gate-final-rodada-2.md`
- Modify: `docs/context/INDEX.md`, possivelmente `DESIGN.md`/`.impeccable/design.json`

- [x] Rodar `/impeccable document` de novo; `DESIGN.md` já existia (Fase 7) — skill exigiu
  confirmação antes de tocar (refresh/overwrite/merge); dono escolheu atualizar. Componentes
  novos documentados (barra inferior, switch/select/range/dialog, toast); referência stale a
  `tg.showAlert` corrigida no Do's/Don'ts; `.impeccable/design.json` espelhado.
- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, cache-busting `?v=12`);
  reinstalar + reiniciar o daemon (mudança de backend nas Tasks 1-2).
- [x] Gate manual com o dono no Telegram real, cobrindo Fases 6-12 juntas:
  1. Permissão com anotação de texto — decisão registrada normalmente (`allow — Teste`), anotação
     aparece na razão, nunca decide nada sozinha. — [x] confirmado
  2. Chave destravada aparece editável em Config (antes travada). — [x] confirmado (dono trouxe
     lista extensa de melhorias de UX pros controles — registrada no gate doc como semente de
     Rodada 3, fora do escopo desta fase)
  3. `GATEKEEPER_PROJECT_CWD`/`GOVERNOR_*_PATH` continuam travadas — dono concorda com a decisão
     conservadora. — [x] confirmado
  4. Regressão completa: navegação, identidade visual, componentes nativos, toasts, multi-sessão
     (Fases 6-11) continuam funcionando. — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260909-16-gate-final-rodada-2.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final; registrar `fase-12 done` no manifesto.

---

## Próximo passo

Com a Fase 12 fechada, a Rodada 2 inteira (Fases 6-12) está concluída. Não há Fase 13 planejada —
qualquer trabalho novo volta a passar por `/plan` do zero.
