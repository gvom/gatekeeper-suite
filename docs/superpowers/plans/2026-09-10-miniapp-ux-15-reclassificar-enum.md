# Fase 15 do redesign de UX da Mini App (Rodada 3) — reclassificar chaves de texto com escolha fixa

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 15, Rodada 3)
**Fase anterior:** Fase 14 (`GATE-20260910-18`, stepper numérico + salvamento em lote), aprovada.

## Goal

`GATEKEEPER_SUITE_LAUNCHED_BY` e `GATEKEEPER_FALLBACK_BACKEND` viram `kind=enum` com `choices`
explícitos — ganham `<select>` automaticamente (Fase 9), nenhuma UI nova. `GATEKEEPER_SMART_REVIEW_TIERS`
ganha um seletor dedicado de múltipla escolha (chips), gravado como CSV — continua `kind=text` no
registry, front-end novo. `GATEKEEPER_NOTIFY_QUIET_START`/`_END` ganham validação de formato (vazio
OU inteiro 0-23) no diálogo de texto já existente, sem virar `kind` novo nem mudar contrato de API.

## Architecture (estado atual confirmado por leitura direta)

- `GATEKEEPER_SUITE_LAUNCHED_BY` (`config_registry.py:288`, hoje `kind=text`, default `"python"`):
  único lugar que GRAVA essa variável é `bin/gatekeeper-suite.js:214` (`'npm'`, wrapper do pacote
  npm) — o resto do código só LÊ (`suite_cli.py`, `install.py --origin` é um parâmetro DIFERENTE,
  não escreve nesta chave). Domínio real confirmado por grep: só `"python"` (default/CLI direta) e
  `"npm"` (wrapper) — `choices=("python", "npm")`.
- `GATEKEEPER_FALLBACK_BACKEND` (`config_registry.py:299`, hoje `kind=text`, default `""`,
  `deprecated="GATEKEEPER_BACKEND_CHAIN"`): mesmo domínio de valores que `GATEKEEPER_BACKEND`
  (`config_registry.py:292`, `choices=("ollama","gemini","cerebras","custom","claude","openai",
  "openrouter","huggingface")`), mais `""` (vazio = sem fallback, valor mais comum hoje) —
  `choices=("", "ollama","gemini","cerebras","custom","claude","openai","openrouter","huggingface")`.
- **Correção sobre o planejamento original desta fase**: `GATEKEEPER_SMART_REVIEW_TIERS`
  (`config_registry.py:233`) é comparado contra `_edit_tier` em `gatekeeper.py:4003`
  (`if SMART_REVIEW_ENABLED and tier in SMART_REVIEW_TIERS`), e `tier` vem de `_classify_edit()`
  (`gatekeeper.py:2467-2537`) — essa função só devolve 3 valores possíveis: `"safe"`, `"project"`,
  `"suspicious"`. Os "~7 tiers" do rascunho original do plano eram de `_RISK_ORDER`
  (`gatekeeper.py:5104`, `zero/low/medium/high/veto` — domínio DIFERENTE, não relacionado a esta
  chave). Chips ficam com 3 opções, não 7.
- `GATEKEEPER_NOTIFY_QUIET_START`/`_END` (`config_registry.py:134-139`, `kind=text`, default `""`):
  `NotificationPreferences.from_env()` (`suite_core/notifications.py:28-33`) já trata qualquer valor
  fora de "vazio ou inteiro 0-23" como `None` (silenciosamente desligado) — a validação pedida é só
  de UX no diálogo (evita o dono digitar algo que é aceito mas não faz nada), não muda o contrato
  do backend nem precisa de mudança em `notifications.py`.
- Enum já ganha `<select>` automaticamente via `attachEditor()` (`screens_read.js:185-201`, branch
  `item.kind === 'enum' && Array.isArray(item.choices)`) — reclassificar as duas chaves de `text`
  pra `enum` com `choices` é a ÚNICA mudança necessária pra elas, zero código novo de UI.
- Validação server-side de `choices` em escrita de enum já é feita por `settings_writer.set_key()`
  (chamado por `make_config_set()` em `suite_core/miniapp/routes.py:38-59`) — mesmo caminho
  compartilhado com `/config` do chat, nada novo a escrever no backend pra essas duas chaves.
- Teste de invariante `test_the_editable_rule_is_type_and_sensitivity_not_a_hand_list`
  (`tests/test_config_registry.py:66-75`) já aceita `kind=enum` remoto-editável (`POR_BOTAO`
  inclui `enum`) — nenhuma mudança necessária nesse teste pra esta fase.

## Task 1: Reclassificar `GATEKEEPER_SUITE_LAUNCHED_BY` e `GATEKEEPER_FALLBACK_BACKEND` pra enum

**Files:** `suite_core/config_registry.py`, `tests/test_config_registry.py`

- [ ] `GATEKEEPER_SUITE_LAUNCHED_BY`: `kind="text"` → `kind="enum"`, `choices=("python", "npm")`.
- [ ] `GATEKEEPER_FALLBACK_BACKEND`: `kind="text"` → `kind="enum"`,
  `choices=("", "ollama", "gemini", "cerebras", "custom", "claude", "openai", "openrouter", "huggingface")`
  (mesmo conjunto de `GATEKEEPER_BACKEND`, mais vazio).
- [ ] Teste novo (RED antes da implementação): `snapshot()` devolve `kind: "enum"` e a lista de
  `choices` certa pras duas chaves; escrita de um valor fora de `choices` continua rejeitada
  (`settings_writer` já valida, só confirma que a reclassificação não regrediu isso).
- [ ] Suíte completa verde.
- [ ] Commit.

## Task 2: Chips de múltipla escolha pra `GATEKEEPER_SMART_REVIEW_TIERS`

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] Sinal que `attachEditor()` usa pra saber que uma chave `text` quer chips em vez de diálogo de
  texto livre: checa `item.key === 'GATEKEEPER_SMART_REVIEW_TIERS'` direto (é a ÚNICA chave com esse
  padrão hoje; um mecanismo genérico de "chave de multi-seleção" seria abstração sem segundo uso).
- [x] Nova função `attachTiersChips()`: 3 chips (`safe`, `project`, `suspicious`), estado
  marcado/desmarcado vem do CSV atual (`item.value.split(',')`), toque alterna e acumula em
  `pendencias` (mesmo mecanismo da Fase 14 — só grava no Salvar do card) como CSV.
- [x] CSS pros chips de multi-seleção (`.chip-group`/`.tier-chip`/`.tier-chip.selected` — estado
  marcado usa o mesmo acento de marca que switch/select já usam; Regra da Cor Rara do DESIGN.md).
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (mesmos 5 achados advisories já
  aceitos, nada novo); suíte completa verde.
- [x] Commit.

## Task 3: Validação de formato em `GATEKEEPER_NOTIFY_QUIET_START`/`_END`

**Files:** `miniapp/web/screens_read.js`

- [x] Diálogo de texto (`attachEditor()`, branch `text`/`path`): quando `item.key` é uma dessas duas
  chaves, valida `inp.value` (vazio OU inteiro 0-23) antes de aceitar — igual ao que
  `notifications.py` já faz silenciosamente, só que avisando o dono na hora em vez de aceitar e
  descartar sem dizer nada. Mensagem de erro inline no diálogo (`aplicaValidacaoHora()`); botão
  Salvar do diálogo (que hoje só fecha e acumula em `pendencias`, Fase 14) fica desabilitado
  enquanto o valor for inválido.
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (mesmos 5 achados advisories já
  aceitos, nada novo); suíte completa verde.
- [x] Commit.

## Task 4: Gate manual da Fase 15 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-19-reclassificar-enum.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting pra v=18).
- [x] Gate manual com o dono no Telegram real:
  1. `GATEKEEPER_SUITE_LAUNCHED_BY` e `GATEKEEPER_FALLBACK_BACKEND` aparecem como `<select>` com as
     opções certas. **Achado**: `GATEKEEPER_FALLBACK_BACKEND` não aparece na tela — já era
     `deprecated` antes desta fase, e chave deprecada é escondida da Mini App por regra
     pré-existente (`routes_read.py:40`, mesma coisa já feita pro chat do Telegram). Não é
     regressão; confirmado com o dono.
  2. `GATEKEEPER_SMART_REVIEW_TIERS`: 3 chips (safe/project/suspicious), marca/desmarca, salva como
     CSV no Salvar do card (mesmo salvamento em lote da Fase 14).
  3. `GATEKEEPER_NOTIFY_QUIET_START`/`_END`: digitar algo fora de 0-23 (ou não-número) mostra erro
     e bloqueia o Salvar do diálogo; vazio e 0-23 continuam aceitos.
  4. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fases 13-14).
- [x] Registrar gate (`GATE-20260916-19`); atualizar `docs/context/INDEX.md`.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 15 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-16-validacao-modelo-ia.md` (Fase 16 — validação real
de modelo de IA via API do provedor, `providers.probe_provider()`).
