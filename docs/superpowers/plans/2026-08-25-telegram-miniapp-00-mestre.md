# Telegram Mini App Híbrida — Plano Mestre de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Adicionar uma Telegram Mini App como segunda superfície do Gatekeeper Suite (leitura de plano, formulário de pergunta, `/config`, `/status`, botões `web_app` em notificações e — por decisão do dono — permissão remota), mantendo o bot de chat **byte-idêntico** com todas as flags no default.

**Architecture:** Processo HTTP loopback próprio (`suite_core/miniapp/`) autenticado por `initData` HMAC-SHA256, exposto por túnel; página estática única em `miniapp/web/`; respostas da Mini App chegam ao hook síncrono existente via **Decision Inbox** (cards JSON com CAS) que os laços de espera já existentes releem entre dois `getUpdates`. Nenhum caminho do chat é removido; a Mini App só **acrescenta uma linha** ao `reply_markup` quando `surface_for(flow) == "miniapp"`.

**Tech Stack:** Python 3 stdlib (`http.server`, `hmac`, `hashlib`, `json`, `urllib.parse`), `unittest`, JS vanilla + `telegram-web-app.js`, cloudflared (túnel).

**Spec:** `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (+ anexos frente-1/2/3 no mesmo diretório). Executor lê o spec ANTES da Task 1.

## Divisão em planos (execute NESTA ordem; cada plano só começa quando o anterior está 100% marcado)

| Plano | Arquivo | Fases do spec | Estado |
|---|---|---|---|
| 00 | este arquivo — Fases 1 e 2 (registry, flags, auth, API mínima, processo, túnel, doctor, CLI) | 1-2 | pendente |
| 01 | `2026-08-25-telegram-miniapp-01-fases-3-4.md` — notificações com botão, página shell, telas read-only `/status` e `/config`, Menu Button | 3-4 | pendente |
| 02 | `2026-08-25-telegram-miniapp-02-fases-5-6.md` — leitura do plano, Decision Inbox, escritas (6a config, 6b pergunta, 6c plano, 6d permissão) | 5-6 | pendente |
| 03 | `2026-08-25-telegram-miniapp-03-fase-7.md` — `auto`, health probe, essenciais, gate final | 7 | pendente |

## Global Constraints (valem para TODA task de TODOS os planos)

1. **Requisito inviolável do dono (verbatim):** "IMPORTANTE: NÃO MIGRAR O BOT PARA A MINI APP." Nenhuma task remove, desativa, renomeia ou muda default de comando, botão, mensagem, timeout ou estado do chat.
2. **Byte-idêntico no default:** com `GATEKEEPER_MINIAPP_ENABLED=false` (default), todo payload enviado ao Telegram é igual ao anterior ao arco. Onde um payload é tocado, existe teste de snapshot provando isso.
3. **Aditivo:** o único padrão permitido em código existente é `row = web_app_row(...); if row: rows.append(row)` ou kwarg opcional com default = comportamento atual. Proibido `else: remover`.
4. **Fail-closed:** qualquer exceção/dúvida em resolução de flag → `"chat"`. Qualquer falha de auth → HTTP 404 corpo vazio. Nenhum handler devolve `allow`/aprovação implícita.
5. **Segredos:** token do bot só em memória do processo da API; `initData`, `hash`, `auth_date`, `user.id`, corpo de request **nunca** vão a log. Toda string logada passa por `suite_core.redaction.redact_value`.
6. **Chaves de config:** prefixo `GATEKEEPER_MINIAPP_`, categoria `"remoto"`, declaradas via `_s(...)` no **fim** de `_INVENTORY` em `suite_core/config_registry.py`. Cada chave nova exige entrada em `suite_core/config_registry_en.py::DESCRIPTIONS_EN`, `suite_core/config_help.py::_OUTROS` e `suite_core/config_help_en.py::HELP_EN` (texto de help **mais longo** que a description — teste existente exige).
7. **Regra de editabilidade (teste existente `tests/test_config_registry.py::test_the_editable_rule_is_type_and_sensitivity_not_a_hand_list`):** kind em `{bool,enum,int,float,duration_s,duration_ms}` com `sensitivity="normal"` **DEVE** ter `remote_editable=True`; `text`/`path` nunca; `critical` só `GATEKEEPER_AUTO_FLOOR` pode ser editável.
8. **Testes:** `unittest` (não pytest fixtures). Arquivo novo em `tests/`, header padrão:
   ```python
   from __future__ import annotations
   import sys, unittest
   from pathlib import Path
   sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
   ```
   Rodar sempre: `python -m pytest tests/<arquivo> -q` (teste da task) e, antes de cada commit, `python -m pytest tests/ -q` (suíte inteira, deve estar verde).
9. **Commits:** um por task, mensagem `<type>: <descrição em português sem acento opcional>`, autor Gabriel Meneses, **sem** menção a IA/Claude/co-author. Não fazer push.
10. **Estilo:** seguir o arquivo vizinho (docstrings em pt explicando *por quê*, nomes em pt para locais, en para API pública). Não reformatar código adjacente. Não corrigir dívidas listadas no spec §5.
11. **Novos arquivos `.py` em `suite_core/miniapp/`** entram em `scripts/verify-npm-package.js::required` na mesma task que os cria.
12. **Windows:** caminhos com `Path`, `atomic_write_json(path, payload, mode=0o600)` de `suite_core.paths`, nunca `os.replace` direto.

## Protocolo de escalonamento para Fable 5 (OBRIGATÓRIO)

O executor (Sonnet 5) **para a task e escala** — não decide sozinho — quando ocorrer qualquer item:

- E1. Um teste **pré-existente** falha após a mudança e a causa não é óbvia em 1 tentativa de correção.
- E2. Uma linha citada no plano (`arquivo:linha`) não contém o código descrito (drift > 30 linhas ou função renomeada).
- E3. Duas interpretações do spec levam a código diferente.
- E4. Qualquer mudança que toque `gatekeeper/gatekeeper.py` fora dos pontos exatos listados na task.
- E5. Qualquer decisão sobre segurança não escrita no plano (novo header, novo campo logado, mudar janela de tempo, aceitar host).
- E6. Gate manual reprova.

**Como escalar:** criar/anexar em `docs/superpowers/plans/escalations.md` um bloco:
```markdown
## ESC-<AAAAMMDD>-<seq> — Plano <NN> Task <N> Step <S>
**Gatilho:** E<k>
**O que vi:** <saída literal do comando / trecho de código>
**O que o plano pedia:** <citação>
**Opções que enxergo:** A) ... B) ...
**Estado do worktree:** <git status --short>
```
e encerrar o turno com a frase exata: `ESCALADO PARA FABLE 5: ESC-<id>`. Não commitar código parcial da task escalada (`git stash` é permitido).

## File Structure (planos 00-03)

| Arquivo | Responsabilidade | Plano |
|---|---|---|
| `suite_core/config_registry.py` (modificar, fim de `_INVENTORY`) | 14 chaves `GATEKEEPER_MINIAPP_*` + constantes `_SURFACES`, `_FLOW_SURFACES`, `_TUNNELS` | 00 |
| `suite_core/config_registry_en.py`, `config_help.py`, `config_help_en.py` (modificar) | Paridade de textos | 00 |
| `suite_core/config_groups.py` (modificar `_RULES`, `LABELS`) | Subgrupo `miniapp` em Telegram | 00 |
| `suite_core/miniapp/__init__.py` (criar) | Fachada: `surface_for`, `web_app_row`, `miniapp_enabled` | 00 |
| `suite_core/miniapp/flags.py` (criar) | `surface_for(flow, *, cwd, available)` fail-closed | 00 |
| `suite_core/miniapp/initdata.py` (criar) | `verify_init_data`, `VerifiedInitData`, `InitDataInvalid` | 00 |
| `suite_core/miniapp/api_server.py` (criar) | `MiniAppServer` (`ThreadingHTTPServer` loopback): CORS, pipeline de auth, rotas `health`, `whoami`; rotas seguintes registradas por planos 01-02 | 00 |
| `suite_core/miniapp/api_process.py` (criar) | `ensure_miniapp`, `start_miniapp`, `stop_miniapp`, `miniapp_status` (molde `broker_process.py`) | 00 |
| `suite_core/miniapp/tunnel.py` (criar) | `public_url()`; wrapper cloudflared | 00 |
| `suite_core/miniapp/deeplink.py` (criar) | `web_app_row(screen, card_id, lang)` | 01 |
| `suite_core/miniapp/decision_inbox.py` (criar) | cards: `post_card/answer/take/close/gc` | 02 |
| `suite_core/miniapp/health_probe.py` (criar) | `is_available()` com TTL | 03 |
| `miniapp/web/index.html`, `app.js`, `app.css` (criar) | Página estática única | 01-02 |
| `suite_core/remote/broker_protocol.py` (modificar `BOT_API_METHODS`) | `+ "setChatMenuButton"` | 00 |
| `governor/monitor.py` (modificar) | `_ensure_miniapp_if_enabled()` em `run_once` | 00 |
| `suite_core/health.py` (modificar) | itens `miniapp_*` no doctor | 00 |
| `suite_cli.py` (modificar) | `miniapp status\|stop` | 00 |
| `scripts/verify-npm-package.js` (modificar) | novos arquivos | 00+ |
| `governor/remote.py`, `plan_review/telegram.py`, `governor/config_trigger.py`, `governor/config_ui.py`, `suite_core/session_status.py`, `gatekeeper/gatekeeper.py` (modificar, pontos exatos) | Envolvimentos aditivos | 01-02 |
| `tests/test_miniapp_registry.py`, `test_miniapp_flags.py`, `test_miniapp_initdata.py`, `test_miniapp_api_server.py`, `test_miniapp_api_process.py`, `test_miniapp_tunnel.py`, `test_cli_miniapp.py` (criar) | | 00 |

---

# FASE 1 — Registry, grupo, textos e resolvedor (zero comportamento)

### Task 1: Chaves da Fase 1 no registry, com paridade EN/HELP

**Files:**
- Modify: `suite_core/config_registry.py` (constantes após linha 91 `_INTERVAL_LADDER`; bloco novo antes do `)` que fecha `_INVENTORY`, após `GOVERNOR_RECOVERY_DIR_PATH` ~linha 447)
- Modify: `suite_core/config_registry_en.py` (dict `DESCRIPTIONS_EN`, qualquer posição alfabética)
- Modify: `suite_core/config_help.py` (dict `_OUTROS`, linha 344+)
- Modify: `suite_core/config_help_en.py` (dict `HELP_EN`)
- Test: `tests/test_miniapp_registry.py`

**Interfaces:**
- Produces: `config_registry.SETTINGS["GATEKEEPER_MINIAPP_ENABLED"|"..._STATIC_URL"|"..._SURFACE"|"..._FLOW_NOTIFY"|"..._FLOW_STATUS"|"..._FLOW_CONFIG"|"..._FLOW_PLAN"|"..._FLOW_QUESTION"|"..._FLOW_PERMISSION"]`; constantes `_SURFACES = ("chat","miniapp","auto")`, `_FLOW_SURFACES = ("inherit","chat","miniapp","auto")`.

- [x] **Step 1: Escrever teste que falha**

Criar `tests/test_miniapp_registry.py`:
```python
"""Chaves GATEKEEPER_MINIAPP_* (Arco C, Fase 1): forma, defaults e contrato 'default = chat'."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import config_registry as reg  # noqa: E402

FLOWS = ("NOTIFY", "STATUS", "CONFIG", "PLAN", "QUESTION", "PERMISSION")


class MiniAppKeysTests(unittest.TestCase):
    def test_interruptor_mestre(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_ENABLED"]
        self.assertEqual((s.category, s.kind, s.default), ("remoto", "bool", "false"))
        self.assertTrue(s.remote_editable)
        self.assertTrue(s.needs_restart)
        self.assertEqual(s.sensitivity, "normal")

    def test_url_estatica_e_critica_e_so_cli(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_STATIC_URL"]
        self.assertEqual((s.category, s.kind, s.default), ("remoto", "text", ""))
        self.assertEqual(s.sensitivity, "critical")
        self.assertFalse(s.remote_editable)
        self.assertTrue(s.needs_restart)

    def test_preferencia_global(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_SURFACE"]
        self.assertEqual(s.kind, "enum")
        self.assertEqual(s.choices, ("chat", "miniapp", "auto"))
        self.assertEqual(s.default, "chat")
        self.assertTrue(s.remote_editable)
        self.assertFalse(s.needs_restart)

    def test_uma_flag_por_fluxo_com_inherit(self):
        for fluxo in FLOWS:
            s = reg.SETTINGS[f"GATEKEEPER_MINIAPP_FLOW_{fluxo}"]
            self.assertEqual(s.kind, "enum", fluxo)
            self.assertEqual(s.choices, ("inherit", "chat", "miniapp", "auto"), fluxo)
            self.assertEqual(s.default, "inherit", fluxo)
            self.assertTrue(s.remote_editable, fluxo)
            self.assertEqual(s.category, "remoto", fluxo)

    def test_bloco_fica_no_fim_do_inventario(self):
        chaves = [s.key for s in reg._INVENTORY]
        primeira = chaves.index("GATEKEEPER_MINIAPP_ENABLED")
        self.assertTrue(all(k.startswith("GATEKEEPER_MINIAPP_") for k in chaves[primeira:]),
                        "config_ui.index_of usa a posicao; chaves novas so no fim")

    def test_nenhuma_chave_miniapp_e_essencial_ainda(self):
        # Curadoria so na Fase 7, apos o gate.
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertFalse(s.essential, s.key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar e ver falhar**

Run: `python -m pytest tests/test_miniapp_registry.py -q`
Expected: 6 falhas com `KeyError: 'GATEKEEPER_MINIAPP_ENABLED'` (ou `ValueError` no `index`). (Observado: 5 falhas — `test_nenhuma_chave_miniapp_e_essencial_ainda` passa vacuamente por nao haver chaves `GATEKEEPER_MINIAPP_*` ainda; nao e divergencia.)

- [x] **Step 3: Adicionar constantes e chaves no registry**

Em `suite_core/config_registry.py`, logo após a linha `_INTERVAL_LADDER = ("15000", "30000", "60000", "120000")`, inserir:
```python
# Arco C (Mini App). `inherit` so existe nas flags por fluxo: a global nao tem de quem herdar.
_SURFACES = ("chat", "miniapp", "auto")
_FLOW_SURFACES = ("inherit",) + _SURFACES
```

No fim de `_INVENTORY`, após a entrada `GOVERNOR_RECOVERY_DIR_PATH` e antes do `)` de fechamento, inserir:
```python

    # ─── Mini App (Arco C) ──────────────────────────────────────────────────────
    # Contrato do arco: com TODAS estas chaves no default, o payload enviado ao Telegram e
    # identico ao de antes do arco. Nenhum valor aqui remove botao, comando ou mensagem do
    # chat — a Mini App so ACRESCENTA uma linha de teclado. Bloco no FIM do inventario porque
    # `config_ui.index_of` usa a posicao da chave como callback_data.
    _s("GATEKEEPER_MINIAPP_ENABLED", "remoto", "bool", "false",
       "Liga a Mini App do Telegram como segunda superficie (o chat continua integral).",
       remote_editable=True, needs_restart=True),
    # Critica pelo mesmo motivo de GATEKEEPER_REMOTE: apontar o botao para outra pagina pelo
    # celular e o vetor de phishing mais barato. So CLI.
    _s("GATEKEEPER_MINIAPP_STATIC_URL", "remoto", "text", "",
       "URL HTTPS da pagina da Mini App. Vazia, tudo segue no chat.",
       sensitivity="critical", needs_restart=True),
    _s("GATEKEEPER_MINIAPP_SURFACE", "remoto", "enum", "chat",
       "Superficie preferida: chat, miniapp ou auto (miniapp quando disponivel).",
       choices=_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_NOTIFY", "remoto", "enum", "inherit",
       "Superficie das notificacoes do governor e do aviso de plano pronto.",
       choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_STATUS", "remoto", "enum", "inherit",
       "Superficie do /status.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_CONFIG", "remoto", "enum", "inherit",
       "Superficie do /config.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_PLAN", "remoto", "enum", "inherit",
       "Superficie da leitura e decisao do plano.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_QUESTION", "remoto", "enum", "inherit",
       "Superficie do formulario de pergunta de multipla escolha.",
       choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_PERMISSION", "remoto", "enum", "inherit",
       "Superficie do pedido de permissao remota (decisao do dono, Arco C).",
       choices=_FLOW_SURFACES, remote_editable=True),
```

- [x] **Step 4: Rodar teste da task e a suíte — ver paridade falhar**

Run: `python -m pytest tests/test_miniapp_registry.py -q` → Expected: 6 passed.
Run: `python -m pytest tests/test_config_groups.py tests/test_p07_configure_disable.py -q` → Expected: falhas em `test_todas_as_chaves_tem_ajuda`, `test_descricao_en_para_toda_chave`, `test_help_en_espelha_o_pt...` listando as 9 chaves.

- [x] **Step 5: Descrições EN**

Em `suite_core/config_registry_en.py`, dentro de `DESCRIPTIONS_EN`, adicionar (ordem alfabética entre `GATEKEEPER_LIVE_THROTTLE` e a próxima chave `GATEKEEPER_M...`; se não houver, antes de `GATEKEEPER_NOTIFY_COMPLETION`):
```python
    "GATEKEEPER_MINIAPP_ENABLED": "Enables the Telegram Mini App as a second surface (chat stays intact).",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG": "Surface for /config.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY": "Surface for governor notifications and the plan-ready notice.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION": "Surface for the remote permission request (owner's decision, Arc C).",
    "GATEKEEPER_MINIAPP_FLOW_PLAN": "Surface for reading and deciding the plan.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION": "Surface for the multiple-choice question form.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS": "Surface for /status.",
    "GATEKEEPER_MINIAPP_STATIC_URL": "HTTPS URL of the Mini App page. Empty means everything stays in chat.",
    "GATEKEEPER_MINIAPP_SURFACE": "Preferred surface: chat, miniapp or auto (miniapp when available).",
```

- [x] **Step 6: Help PT**

Em `suite_core/config_help.py`, dentro do dict `_OUTROS` (após a entrada `GATEKEEPER_UI_LANGUAGE`, antes do `}`), adicionar:
```python
    "GATEKEEPER_MINIAPP_ENABLED":
        "Liga a Mini App do Telegram como SEGUNDA forma de usar a suite. Nao remove nada do chat: "
        "os botoes, comandos e mensagens continuam iguais, e a Mini App so acrescenta um botao "
        "'Abrir na Mini App' onde a superficie preferida for miniapp. Sem GATEKEEPER_MINIAPP_STATIC_URL "
        "gravada, ligar aqui nao muda nada. Exige reiniciar o daemon do governor.",
    "GATEKEEPER_MINIAPP_STATIC_URL":
        "Endereco HTTPS da pagina da Mini App (hospedagem estatica). E o destino de todo botao "
        "web_app; por isso so pode ser gravada pelo CLI local — trocar pelo celular seria o vetor "
        "mais barato de phishing. Vazia, a Mini App fica desligada mesmo com o interruptor ligado.",
    "GATEKEEPER_MINIAPP_SURFACE":
        "Preferencia global de superficie. `chat` e o de hoje; `miniapp` acrescenta o botao web_app "
        "nas mensagens dos fluxos habilitados; `auto` usa miniapp so quando a API da Mini App esta "
        "respondendo (ate a Fase 7 do arco, auto equivale a chat). Nenhum valor tira botao do chat.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY":
        "Superficie das notificacoes do governor (pausa, retomada, heartbeat, conclusao) e do aviso "
        "de plano pronto. `inherit` segue GATEKEEPER_MINIAPP_SURFACE; os outros valores sobrepoem "
        "so para este fluxo. O texto da notificacao nao muda; muda se ha um botao web_app abaixo.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS":
        "Superficie do /status. Com miniapp, a resposta do chat ganha um botao para abrir a tela "
        "de status na Mini App; o texto do chat continua completo. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG":
        "Superficie do /config. Com miniapp, a tela paginada do chat continua e ganha um botao "
        "'Abrir no app'; a Mini App mostra as mesmas chaves editaveis. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PLAN":
        "Superficie do plano: leitura integral (o chat corta em 3000 caracteres) e, a partir da "
        "Fase 6 do arco, decisao. Os botoes Executar/Modificar do chat continuam; quem responder "
        "primeiro vence. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION":
        "Superficie do formulario de pergunta (AskUserQuestion). Com miniapp, a primeira pergunta "
        "ganha um botao para abrir o formulario completo; responder pelo chat continua possivel. "
        "`inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION":
        "Superficie do pedido de permissao remota. Com miniapp, a mensagem ganha um botao para ver "
        "detalhes e decidir no app; Allow/Deny/Local do chat continuam e a primeira decisao vence. "
        "Timeout continua caindo no terminal, nunca em negar. `inherit` segue a global.",
```

- [x] **Step 7: Help EN**

Em `suite_core/config_help_en.py`, dentro de `HELP_EN` (ordem alfabética, perto de `GATEKEEPER_LIVE`), adicionar:
```python
    "GATEKEEPER_MINIAPP_ENABLED":
        "Turns on the Telegram Mini App as a SECOND way to use the suite. Removes nothing from "
        "chat: buttons, commands and messages stay the same; the Mini App only adds an 'Open in "
        "Mini App' button where the preferred surface is miniapp. Without "
        "GATEKEEPER_MINIAPP_STATIC_URL set, enabling this changes nothing. Requires a governor "
        "daemon restart.",
    "GATEKEEPER_MINIAPP_STATIC_URL":
        "HTTPS address of the Mini App page (static hosting). It is the target of every web_app "
        "button, which is why only the local CLI can set it — changing it from the phone would be "
        "the cheapest phishing vector. Empty keeps the Mini App off even with the switch on.",
    "GATEKEEPER_MINIAPP_SURFACE":
        "Global surface preference. `chat` is today's behaviour; `miniapp` adds the web_app button "
        "to the enabled flows; `auto` uses miniapp only while the Mini App API is answering (until "
        "Phase 7 of the arc, auto equals chat). No value removes a chat button.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY":
        "Surface for governor notifications (pause, resume, heartbeat, completion) and the "
        "plan-ready notice. `inherit` follows GATEKEEPER_MINIAPP_SURFACE; other values override "
        "this flow only. The notification text does not change; only whether a web_app button "
        "appears below it.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS":
        "Surface for /status. With miniapp the chat reply gains a button opening the status "
        "screen in the Mini App; the chat text stays complete. `inherit` follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG":
        "Surface for /config. With miniapp the paged chat screen stays and gains an 'Open in app' "
        "button; the Mini App shows the same editable keys. `inherit` follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_PLAN":
        "Surface for the plan: full reading (chat truncates at 3000 chars) and, from Phase 6 of "
        "the arc, the decision. Chat's Execute/Modify buttons stay; first answer wins. `inherit` "
        "follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION":
        "Surface for the question form (AskUserQuestion). With miniapp the first question gains a "
        "button opening the full form; answering in chat remains possible. `inherit` follows the "
        "global.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION":
        "Surface for the remote permission request. With miniapp the message gains a button to "
        "see details and decide in the app; chat's Allow/Deny/Local stay and the first decision "
        "wins. Timeout still falls back to the terminal, never to deny. `inherit` follows the "
        "global.",
```

- [x] **Step 8: Suíte inteira verde**

Run: `python -m pytest tests/ -q`
Expected: tudo passa (contagem anterior + 6). Se `tests/test_config_registry.py::test_most_of_the_inventory_is_now_editable` falhar → E1 (não deve: +8 editáveis em +9 chaves). (Observado: intermediariamente `test_config_groups.py::test_nada_cai_em_outros` ficou vermelho ate a Task 2 adicionar a regra de subgrupo — implementada antes deste commit para a suite fechar verde; suite completa 1655 passed, 6 skipped.)

- [x] **Step 9: Commit**

```bash
git add suite_core/config_registry.py suite_core/config_registry_en.py suite_core/config_help.py suite_core/config_help_en.py tests/test_miniapp_registry.py
git commit -m "feat: chaves GATEKEEPER_MINIAPP_* no registry (Arco C, Fase 1)"
```

---

### Task 2: Subgrupo "Mini App" na tela Telegram › Telegram

**Files:**
- Modify: `suite_core/config_groups.py` — tupla `_RULES` (bloco `# ── remoto`, linhas ~86-95) e dict `LABELS` (~linhas 99-124)
- Test: `tests/test_miniapp_registry.py` (adicionar classe)

**Interfaces:**
- Produces: `config_groups.subcategory_for("GATEKEEPER_MINIAPP_<X>", "remoto") == "miniapp"` (assinatura real: `subcategory_for(key, category)`, `config_groups.py:151`); `config_groups.label("miniapp", lang="pt") == "Mini App"`.

- [x] **Step 1: Teste que falha** — anexar em `tests/test_miniapp_registry.py`:
```python
class MiniAppGroupTests(unittest.TestCase):
    def test_toda_chave_miniapp_cai_no_subgrupo_miniapp(self):
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertEqual(cg.subcategory_for(s.key, s.category), "miniapp", s.key)

    def test_rotulo_do_grupo(self):
        from suite_core import config_groups as cg
        self.assertEqual(cg.label("miniapp", lang="pt"), "Mini App")
        self.assertEqual(cg.label("miniapp", lang="en"), "Mini App")

    def test_nenhuma_chave_miniapp_em_outros(self):
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertNotEqual(cg.subcategory_for(s.key, s.category), cg.OTHERS, s.key)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_registry.py -q` → Expected: 3 falhas (`'outros' != 'miniapp'`; `'Miniapp' != 'Mini App'`).

- [x] **Step 3: Regra e rótulo** — em `_RULES`, **antes** da linha `("remoto", r"^GATEKEEPER_HYBRID_", "hibrido"),` inserir:
```python
    # Arco C: a Mini App e Telegram, entao mora dentro de `remoto`; regra ANTES das demais do
    # bloco por seguranca de ordem (nao colide com HYBRID/REMOTE/LIVE, mas primeira que casa vence).
    ("remoto", r"^GATEKEEPER_MINIAPP_", "miniapp"),
```
Em `LABELS`, antes da linha `OTHERS: {...}`, inserir:
```python
    "miniapp": {"pt": "Mini App", "en": "Mini App"},
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_registry.py tests/test_config_groups.py -q` → Expected: todos passam (o teste existente de soma dos grupos = total da categoria continua verde).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/config_groups.py tests/test_miniapp_registry.py
git commit -m "feat: subgrupo Mini App na tela de configuracao do Telegram"
```

---

### Task 3: Resolvedor `surface_for()` fail-closed

**Files:**
- Create: `suite_core/miniapp/__init__.py`
- Create: `suite_core/miniapp/flags.py`
- Modify: `scripts/verify-npm-package.js` (array `required`, após `'suite_core/remote/broker_process.py',`)
- Test: `tests/test_miniapp_flags.py`

**Interfaces:**
- Produces:
  ```python
  # suite_core/miniapp/flags.py
  FLOWS: Tuple[str, ...] = ("notify", "status", "config", "plan", "question", "permission")
  CHAT = "chat"; MINIAPP = "miniapp"; AUTO = "auto"; INHERIT = "inherit"
  def miniapp_enabled(*, cwd: str = "") -> bool
  def static_url(*, cwd: str = "") -> str          # "" se ausente ou nao-https
  def surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str  # "chat"|"miniapp"
  ```
  `suite_core/miniapp/__init__.py` reexporta `surface_for, miniapp_enabled, static_url, FLOWS`.
- Consumes: `config_registry.effective(key, cwd=)`.

- [x] **Step 1: Teste que falha** — criar `tests/test_miniapp_flags.py`:
```python
"""`surface_for`: precedencia e fail-closed para 'chat' (Arco C, Fase 1)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import flags  # noqa: E402


def _effective_factory(valores: dict):
    """Simula config_registry.effective: devolve (valor, origem) do dict ou o default do registry."""
    from suite_core import config_registry as reg

    def _eff(key, *, cwd=""):
        if key in valores:
            return str(valores[key]), "settings.json:env"
        return reg.SETTINGS[key].default, "default"
    return _eff


LIGADA = {"GATEKEEPER_MINIAPP_ENABLED": "true",
          "GATEKEEPER_MINIAPP_STATIC_URL": "https://exemplo.github.io/miniapp/"}


class SurfaceForTests(unittest.TestCase):
    def _com(self, valores):
        return mock.patch.object(flags, "_effective", _effective_factory(valores))

    def test_tudo_default_e_chat_em_todo_fluxo(self):
        with self._com({}):
            for fluxo in flags.FLOWS:
                self.assertEqual(flags.surface_for(fluxo), "chat", fluxo)

    def test_fluxo_desconhecido_e_chat_mesmo_ligada(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
            self.assertEqual(flags.surface_for("elicitation"), "chat")
            self.assertEqual(flags.surface_for(""), "chat")

    def test_interruptor_desligado_vence_flag_do_fluxo(self):
        with self._com({"GATEKEEPER_MINIAPP_STATIC_URL": "https://x.y/",
                        "GATEKEEPER_MINIAPP_FLOW_PLAN": "miniapp"}):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_url_vazia_ou_nao_https_vence(self):
        for url in ("", "http://inseguro.example/", "ftp://x/"):
            with self._com({"GATEKEEPER_MINIAPP_ENABLED": "true",
                            "GATEKEEPER_MINIAPP_STATIC_URL": url,
                            "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
                self.assertEqual(flags.surface_for("plan"), "chat", url)

    def test_inherit_segue_a_global(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
            self.assertEqual(flags.surface_for("plan"), "miniapp")

    def test_flag_do_fluxo_sobrepoe_a_global(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp",
                        "GATEKEEPER_MINIAPP_FLOW_PLAN": "chat"}):
            self.assertEqual(flags.surface_for("plan"), "chat")
            self.assertEqual(flags.surface_for("status"), "miniapp")

    def test_auto_sem_disponibilidade_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}):
            self.assertEqual(flags.surface_for("plan"), "chat")
            self.assertEqual(flags.surface_for("plan", available=False), "chat")

    def test_auto_com_disponibilidade_e_miniapp(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}):
            self.assertEqual(flags.surface_for("plan", available=True), "miniapp")

    def test_valor_invalido_gravado_a_mao_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "banana"}):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_excecao_no_registry_e_chat(self):
        def _explode(key, *, cwd=""):
            raise RuntimeError("disco sumiu")
        with mock.patch.object(flags, "_effective", _explode):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_miniapp_enabled_e_static_url(self):
        with self._com(LIGADA):
            self.assertTrue(flags.miniapp_enabled())
            self.assertEqual(flags.static_url(), "https://exemplo.github.io/miniapp/")
        with self._com({}):
            self.assertFalse(flags.miniapp_enabled())
            self.assertEqual(flags.static_url(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_flags.py -q` → Expected: `ModuleNotFoundError: No module named 'suite_core.miniapp'`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/flags.py`:
```python
"""Resolucao da superficie por fluxo: 'chat' ou 'miniapp', nunca outra coisa, nunca levanta.

Toda duvida resolve para 'chat' — e o comportamento de antes do arco e o fallback permanente
exigido pelo dono. A leitura passa por `config_registry.effective` (seis camadas + retrato do
SessionStart), nao por `os.getenv`: o daemon do governor e longevo e leria o valor de quando
subiu. Custo: algumas leituras de JSON por chamada, so no caminho de ENVIO de mensagem.

`available` e a unica entrada externa: ate a Fase 7 ninguem passa `True`, entao `auto == chat`.
"""
from __future__ import annotations

from typing import Optional, Tuple

FLOWS: Tuple[str, ...] = ("notify", "status", "config", "plan", "question", "permission")
CHAT = "chat"
MINIAPP = "miniapp"
AUTO = "auto"
INHERIT = "inherit"

_KEY_ENABLED = "GATEKEEPER_MINIAPP_ENABLED"
_KEY_STATIC_URL = "GATEKEEPER_MINIAPP_STATIC_URL"
_KEY_SURFACE = "GATEKEEPER_MINIAPP_SURFACE"
_TRUE = ("true", "1", "yes", "on")


def _effective(key: str, *, cwd: str = "") -> Tuple[str, str]:
    # Indirecao de modulo para os testes trocarem a fonte sem tocar no registry real.
    from ..config_registry import effective
    return effective(key, cwd=cwd)


def _valor(key: str, cwd: str) -> str:
    valor, _origem = _effective(key, cwd=cwd)
    return str(valor or "").strip()


def miniapp_enabled(*, cwd: str = "") -> bool:
    try:
        return _valor(_KEY_ENABLED, cwd).lower() in _TRUE
    except Exception:
        return False


def static_url(*, cwd: str = "") -> str:
    """URL da pagina, ou '' se ausente ou sem https:// — sem https nao existe WebAppInfo valido."""
    try:
        url = _valor(_KEY_STATIC_URL, cwd)
    except Exception:
        return ""
    return url if url.lower().startswith("https://") else ""


def surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str:
    """'chat' ou 'miniapp'. Precedencia: fluxo conhecido > interruptor > URL > flag do fluxo
    (ou global) > `auto` resolvido por `available`. Qualquer excecao: 'chat'."""
    try:
        if flow not in FLOWS:
            return CHAT
        if not miniapp_enabled(cwd=cwd):
            return CHAT
        if not static_url(cwd=cwd):
            return CHAT
        escolha = _valor(f"GATEKEEPER_MINIAPP_FLOW_{flow.upper()}", cwd).lower()
        if escolha in ("", INHERIT):
            escolha = _valor(_KEY_SURFACE, cwd).lower()
        if escolha == MINIAPP:
            return MINIAPP
        if escolha == AUTO:
            return MINIAPP if available is True else CHAT
        return CHAT
    except Exception:
        return CHAT
```
Criar `suite_core/miniapp/__init__.py`:
```python
"""Telegram Mini App (Arco C): segunda superficie, aditiva ao chat.

Regra do pacote: nada aqui e importado no caminho de DECISAO do guardiao; so no caminho de
envio de mensagem, e sempre atras de `surface_for(...) == "miniapp"`.
"""
from .flags import CHAT, FLOWS, MINIAPP, miniapp_enabled, static_url, surface_for

__all__ = ["CHAT", "FLOWS", "MINIAPP", "miniapp_enabled", "static_url", "surface_for"]
```
Em `scripts/verify-npm-package.js`, após `'suite_core/remote/broker_process.py',` inserir:
```js
  'suite_core/miniapp/__init__.py',
  'suite_core/miniapp/flags.py',
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_flags.py -q` → Expected: 11 passed. `node scripts/verify-npm-package.js` → Expected: `npm package verification passed`.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/__init__.py suite_core/miniapp/flags.py scripts/verify-npm-package.js tests/test_miniapp_flags.py
git commit -m "feat: resolvedor de superficie surface_for fail-closed para chat"
```

---

### Task 4: Documentação de configuração da Fase 1

**Files:**
- Modify: `.env.example` (após o bloco `# ── Hybrid mode only ...` que termina em `GATEKEEPER_HYBRID_DEGRADED_POLICY=local`, antes de `# ── Governor`)
- Modify: `docs/CONFIGURATION.md` (nova subseção após a tabela "Remote Telegram channel" e a seção "Permission flow")
- Modify: `docs/context/config-audit-20260818.md` (nota de rodapé no fim)

- [x] **Step 1: `.env.example`** — inserir bloco:
```
# ── Telegram Mini App (Arc C; all optional, defaults keep the chat exactly as it is) ──
# Master switch. Adds a second surface; never removes anything from chat. Daemon restart.
GATEKEEPER_MINIAPP_ENABLED=false
# HTTPS URL of the static Mini App page. CLI only. Empty = Mini App off.
GATEKEEPER_MINIAPP_STATIC_URL=
# chat | miniapp | auto
GATEKEEPER_MINIAPP_SURFACE=chat
# Per-flow override: inherit | chat | miniapp | auto
GATEKEEPER_MINIAPP_FLOW_NOTIFY=inherit
GATEKEEPER_MINIAPP_FLOW_STATUS=inherit
GATEKEEPER_MINIAPP_FLOW_CONFIG=inherit
GATEKEEPER_MINIAPP_FLOW_PLAN=inherit
GATEKEEPER_MINIAPP_FLOW_QUESTION=inherit
GATEKEEPER_MINIAPP_FLOW_PERMISSION=inherit

```

- [x] **Step 2: `docs/CONFIGURATION.md`** — após a seção "### Permission flow: `legacy` and `hybrid`" (e suas tabelas), antes da próxima `##`, inserir:
```markdown
### Telegram Mini App (Arc C)

The Mini App is a **second** surface. With every key below at its default, the chat bot sends
exactly the same messages and keyboards it sent before; enabling the Mini App only adds one
`web_app` button row where the preferred surface is `miniapp`. Chat remains the permanent fallback.

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_MINIAPP_ENABLED` | `false` | Master switch. Editable from `/config`. Requires a governor daemon restart (publishes/removes the Menu Button). |
| `GATEKEEPER_MINIAPP_STATIC_URL` | — | HTTPS URL of the static page. **CLI only** (critical): the button target must not be changeable from the phone. Empty keeps the Mini App off. |
| `GATEKEEPER_MINIAPP_SURFACE` | `chat` | Global preference: `chat`, `miniapp`, `auto` (miniapp only while the API is reachable). |
| `GATEKEEPER_MINIAPP_FLOW_NOTIFY` / `_STATUS` / `_CONFIG` / `_PLAN` / `_QUESTION` / `_PERMISSION` | `inherit` | Per-flow override of the global preference. |

Resolution order (`suite_core.miniapp.surface_for`): unknown flow → chat; switch off → chat;
URL empty or not `https://` → chat; per-flow value (or global when `inherit`); `auto` → miniapp
only when the health probe says available (Phase 7; before that `auto` = chat). Any error → chat.
```

- [x] **Step 3: Nota na auditoria** — no fim de `docs/context/config-audit-20260818.md` anexar:
```markdown

---

**Nota 2026-08-25 (Arco C, Fase 1):** +9 chaves `GATEKEEPER_MINIAPP_*` (categoria `remoto`, subgrupo `miniapp`), 8 editáveis remotamente, 1 crítica (`STATIC_URL`). Razão editáveis/total preservada. Ver `telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` §3.
```

- [x] **Step 4: Verificar e commit**
```bash
python -m pytest tests/ -q
git add .env.example docs/CONFIGURATION.md docs/context/config-audit-20260818.md
git commit -m "docs: chaves da Mini App em CONFIGURATION.md e .env.example"
```

---

### Task 5: Gate manual da Fase 1 e registro

**Files:**
- Modify: `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (tabela do roadmap, linha **1**, coluna Estado)

- [x] **Step 1: CLI grava e lê**
```bash
python suite_cli.py configure --advanced --set GATEKEEPER_MINIAPP_STATIC_URL=https://exemplo.github.io/gk/
python suite_cli.py configure --list --advanced | grep MINIAPP
python suite_cli.py configure --advanced --unset GATEKEEPER_MINIAPP_STATIC_URL
```
Expected: 9 linhas `GATEKEEPER_MINIAPP_*`; a URL aparece e depois volta ao default. (`--advanced` é obrigatório para chaves `critical` — `suite_cli.py:276`. Se `--set`/`--unset` tiverem outra grafia, ver `python suite_cli.py configure --help` — não é E2.)

- [x] **Step 2: Telegram** — com bot configurado e daemon rodando: enviar `/config` → `📱 Telegram` → deve existir botão `Mini App` → abrir → 8 chaves (a `STATIC_URL` aparece com 🔒). Tocar toggle de `Miniapp Enabled` → mensagem de reinício do daemon; `python suite_cli.py decisions` ou `cat <suite_dir>/config-audit.jsonl | tail -1` mostra `from/to`. Tocar de novo para voltar a `false`. (Observado: 9 chaves em 2 páginas — bate com o inventário de 9 chaves da Fase 1, não 8; a diferença é textual do plano, não drift de código. Achado durante o gate: `~/.claude/hooks/` tinha uma cópia instalada desatualizada, separada deste repositório git, causando o menu Mini App sumir/reaparecer de forma imprevisível — corrigido com `python install.py --non-interactive --skip-deps --no-config`, que resincroniza o código instalado sem alterar configuração. Nessa mesma investigação achei e corrigi uma corrida pré-existente em `SingleInstanceLock.acquire()` — `governor/monitor.py`, commit `d434fcd`, fora do escopo deste arco. Auditoria confirma o ciclo completo via Telegram: `config-audit.jsonl` linhas 31-34, `chatId=6113579726`, false→true→false→true→false.)

- [x] **Step 3: Registrar** — na tabela do roadmap do spec, linha Fase 1, trocar `pendente` por `**CONCLUÍDA** <AAAA-MM-DD> (gate: CLI ok, /config ok, auditoria ok)`. Se qualquer item do gate falhar → E6.

- [x] **Step 4: Commit**
```bash
git add docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "docs: fase 1 do arco Mini App concluida"
```

---

# FASE 2 — Fundação de backend atrás do interruptor

### Task 6: Chaves da Fase 2 (hospedagem/segurança)

**Files:**
- Modify: `suite_core/config_registry.py` (constante `_TUNNELS`; 5 chaves no fim do bloco Mini App)
- Modify: `config_registry_en.py`, `config_help.py::_OUTROS`, `config_help_en.py`
- Test: `tests/test_miniapp_registry.py`

**Interfaces:**
- Produces: `SETTINGS["GATEKEEPER_MINIAPP_API_PORT"]` (int, `"47831"`, critical, needs_restart, min 1024 max 65535), `["GATEKEEPER_MINIAPP_API_URL"]` (text, `""`, critical), `["GATEKEEPER_MINIAPP_TUNNEL"]` (enum `("none","cloudflared")`, `"none"`, critical, needs_restart), `["GATEKEEPER_MINIAPP_INITDATA_MAX_AGE"]` (duration_s, `"3600"`, min 60, max 86400, critical), `["GATEKEEPER_MINIAPP_POLL_CAP_S"]` (int, `"5"`, min 2, max 25, critical).

- [x] **Step 1: Teste** — anexar em `tests/test_miniapp_registry.py`:
```python
class MiniAppPhase2KeysTests(unittest.TestCase):
    def test_porta_fixa_critica(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_API_PORT"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("int", "47831", "critical"))
        self.assertEqual((s.minimum, s.maximum), (1024, 65535))
        self.assertTrue(s.needs_restart)
        self.assertFalse(s.remote_editable)

    def test_url_publica_da_api(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_API_URL"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("text", "", "critical"))

    def test_tunel(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_TUNNEL"]
        self.assertEqual(s.choices, ("none", "cloudflared"))
        self.assertEqual((s.default, s.sensitivity), ("none", "critical"))
        self.assertTrue(s.needs_restart)

    def test_janela_de_auth_date(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_INITDATA_MAX_AGE"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("duration_s", "3600", "critical"))
        self.assertEqual((s.minimum, s.maximum), (60, 86400))
        self.assertFalse(s.remote_editable)

    def test_poll_cap(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_POLL_CAP_S"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("int", "5", "critical"))
        self.assertEqual((s.minimum, s.maximum), (2, 25))
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_registry.py -q` → 5 `KeyError`.

- [x] **Step 3: Registry** — após `_FLOW_SURFACES = ...` adicionar `_TUNNELS = ("none", "cloudflared")`. No fim do bloco Mini App (após `GATEKEEPER_MINIAPP_FLOW_PERMISSION`):
```python
    # Hospedagem/seguranca (frente 2). Todas criticas: nenhuma e ajustavel pelo celular.
    _s("GATEKEEPER_MINIAPP_API_PORT", "remoto", "int", "47831",
       "Porta loopback da API da Mini App (destino fixo do tunel).",
       minimum=1024, maximum=65535, sensitivity="critical", needs_restart=True),
    _s("GATEKEEPER_MINIAPP_API_URL", "remoto", "text", "",
       "URL HTTPS publica da API (hostname estavel do tunel). Vazia, usa a URL descoberta do tunel.",
       sensitivity="critical"),
    _s("GATEKEEPER_MINIAPP_TUNNEL", "remoto", "enum", "none",
       "Cliente de tunel que o daemon sobe: none ou cloudflared.",
       choices=_TUNNELS, sensitivity="critical", needs_restart=True),
    # Mesma classe de GATEKEEPER_HYBRID_CONTEXT_TTL: esticar a janela de autenticacao pelo celular
    # e afrouxar a autenticacao.
    _s("GATEKEEPER_MINIAPP_INITDATA_MAX_AGE", "remoto", "duration_s", "3600",
       "Idade maxima do initData aceito pela API.",
       minimum=60, maximum=86400, sensitivity="critical"),
    _s("GATEKEEPER_MINIAPP_POLL_CAP_S", "remoto", "int", "5",
       "Intervalo do getUpdates enquanto ha um card da Mini App aberto (decisao do dono, C2).",
       minimum=2, maximum=25, sensitivity="critical"),
```

- [x] **Step 4: EN + HELP** — `DESCRIPTIONS_EN`:
```python
    "GATEKEEPER_MINIAPP_API_PORT": "Loopback port of the Mini App API (fixed tunnel target).",
    "GATEKEEPER_MINIAPP_API_URL": "Public HTTPS URL of the API (stable tunnel hostname). Empty uses the discovered tunnel URL.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE": "Maximum age of the initData accepted by the API.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S": "getUpdates interval while a Mini App card is open (owner's decision, C2).",
    "GATEKEEPER_MINIAPP_TUNNEL": "Tunnel client the daemon starts: none or cloudflared.",
```
`_OUTROS` (pt):
```python
    "GATEKEEPER_MINIAPP_API_PORT":
        "Porta em 127.0.0.1 onde a API da Mini App escuta. Fixa porque o cliente de tunel precisa "
        "de um destino estavel. Mudar exige reiniciar o daemon do governor e reconfigurar o tunel.",
    "GATEKEEPER_MINIAPP_API_URL":
        "Endereco publico da API quando o tunel tem hostname estavel (cloudflared named tunnel). "
        "Vazia, o daemon usa a URL que o cliente de tunel anunciar — que muda a cada subida em "
        "quick tunnel e mata botoes de mensagens antigas.",
    "GATEKEEPER_MINIAPP_TUNNEL":
        "Qual cliente de tunel o daemon do governor sobe junto com a API. `none` significa que voce "
        "gerencia o tunel por fora (ou usa named tunnel como servico). Reinicio do daemon.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE":
        "Por quanto tempo um initData assinado pelo Telegram continua aceito. Curto obriga a reabrir "
        "o app com mais frequencia; longo alarga a janela de replay de um initData vazado. So CLI.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S":
        "Enquanto existe um card da Mini App aguardando resposta, o laco do hook consulta o Telegram "
        "neste intervalo (em vez de ~25s) para honrar a decisao vinda do app mais rapido. Menor = "
        "mais responsivo e mais chamadas a Bot API durante a espera.",
```
`HELP_EN`:
```python
    "GATEKEEPER_MINIAPP_API_PORT":
        "Port on 127.0.0.1 where the Mini App API listens. Fixed because the tunnel client needs "
        "a stable target. Changing it requires a governor daemon restart and tunnel reconfiguration.",
    "GATEKEEPER_MINIAPP_API_URL":
        "Public address of the API when the tunnel has a stable hostname (cloudflared named "
        "tunnel). Empty makes the daemon use whatever URL the tunnel client announces — which "
        "changes on every quick-tunnel start and kills buttons in old messages.",
    "GATEKEEPER_MINIAPP_TUNNEL":
        "Which tunnel client the governor daemon starts alongside the API. `none` means you manage "
        "the tunnel yourself (or run a named tunnel as a service). Daemon restart.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE":
        "How long a Telegram-signed initData stays accepted. Shorter forces reopening the app more "
        "often; longer widens the replay window of a leaked initData. CLI only.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S":
        "While a Mini App card is waiting for an answer, the hook loop polls Telegram at this "
        "interval (instead of ~25s) to honour the app's decision sooner. Lower = more responsive "
        "and more Bot API calls during the wait.",
```

- [x] **Step 4b: Sub-subgrupos do miniapp (decisão ESC-20260826-01, opção A)** — com 14 chaves, o subgrupo flat `miniapp` estoura o teto de 12 do teste pré-existente `test_config_groups.py::TestTamanhoDaTela::test_nenhum_grupo_e_grande_como_a_categoria_era`. Corrigir DENTRO desta task (ajuste documentado da Task 2), usando o aninhamento que `backends` já usa (`provedor/ollama`):
  1. Em `suite_core/config_groups.py::_RULES`, substituir a regra única `("remoto", r"^GATEKEEPER_MINIAPP_", "miniapp")` por (nesta ordem — primeira que casa vence; catch-all por último para chave futura não cair em `outros`):
  ```python
      # Arco C (ESC-20260826-01): 14 chaves nao cabem num grupo so (teto de 12). Mesmo padrao de
      # aninhamento de `provedor/<x>`: o topo de `remoto` continua com um unico botao Mini App.
      ("remoto", r"^GATEKEEPER_MINIAPP_FLOW_", "miniapp/fluxos"),
      ("remoto", r"^GATEKEEPER_MINIAPP_(API_PORT|API_URL|TUNNEL|INITDATA_MAX_AGE|POLL_CAP_S)$",
       "miniapp/hospedagem"),
      ("remoto", r"^GATEKEEPER_MINIAPP_", "miniapp/geral"),
  ```
  2. Em `LABELS`, após a entrada `"miniapp"` (que fica — rotula o segmento pai), adicionar:
  ```python
      "geral": {"pt": "Geral", "en": "General"},
      "fluxos": {"pt": "Fluxos", "en": "Flows"},
      "hospedagem": {"pt": "Hospedagem e seguranca", "en": "Hosting and security"},
  ```
  3. Em `tests/test_miniapp_registry.py::MiniAppGroupTests`, ajustar `test_toda_chave_miniapp_cai_no_subgrupo_miniapp` para afirmar que `cg.subcategory_for(s.key, s.category)` **começa com** `"miniapp/"` (guarda-chuva preservado) e acrescentar asserções do agrupamento exato: as 6 `FLOW_*` em `miniapp/fluxos`; `API_PORT`, `API_URL`, `TUNNEL`, `INITDATA_MAX_AGE`, `POLL_CAP_S` em `miniapp/hospedagem`; `ENABLED`, `STATIC_URL`, `SURFACE` em `miniapp/geral`. `test_rotulo_do_grupo` e `test_nenhuma_chave_miniapp_em_outros` ficam como estão.
  4. Em `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` §3, na linha "Categoria `remoto`, subgrupo `miniapp`...", anexar: `Sub-subgrupos geral/fluxos/hospedagem (ESC-20260826-01).`
  5. Rodar: `python -m pytest tests/test_miniapp_registry.py tests/test_config_groups.py -q` → tudo verde.

- [x] **Step 5: Suíte + commit** — (desbloqueado pelo Step 4b; decisão em ESC-20260826-01)
```bash
python -m pytest tests/ -q
git add suite_core/config_registry.py suite_core/config_registry_en.py suite_core/config_help.py suite_core/config_help_en.py suite_core/config_groups.py tests/test_miniapp_registry.py docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md docs/superpowers/plans/escalations.md docs/superpowers/plans/2026-08-25-telegram-miniapp-00-mestre.md
git commit -m "feat: chaves de hospedagem e seguranca da Mini App"
```

---

### Task 7: `initdata.py` — validação HMAC-SHA256 do `initData`

**Files:**
- Create: `suite_core/miniapp/initdata.py`
- Modify: `scripts/verify-npm-package.js` (+ `'suite_core/miniapp/initdata.py',`)
- Test: `tests/test_miniapp_initdata.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class VerifiedInitData: user_id: int; auth_date: int; start_param: str; query_id: str
  class InitDataInvalid(Exception): code: str   # too_large|dup_key|no_hash|bad_hash|stale|future|no_user
  MAX_RAW_BYTES = 8192
  def verify_init_data(raw: str, *, bot_token: str, now: float, max_age_s: float, future_skew_s: float = 60.0) -> VerifiedInitData
  def sign_init_data(fields: dict, *, bot_token: str) -> str   # SO para testes/ferramentas: monta initData valido
  ```

- [x] **Step 1: Teste** — criar `tests/test_miniapp_initdata.py`:
```python
"""HMAC do initData (Bot API 'Validating data received via the Mini App')."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import initdata as idm  # noqa: E402

TOKEN = "123456789:AAExampleTokenForTests_abcdefghijklmnop"
NOW = 1_800_000_000.0


def _campos(**extra):
    base = {"query_id": "AAH1", "user": json.dumps({"id": 987654321, "first_name": "G"}),
            "auth_date": str(int(NOW) - 10)}
    base.update(extra)
    return base


class SignAndVerifyTests(unittest.TestCase):
    def test_roundtrip_valido(self):
        raw = idm.sign_init_data(_campos(start_param="abc"), bot_token=TOKEN)
        v = idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(v.user_id, 987654321)
        self.assertEqual(v.start_param, "abc")
        self.assertEqual(v.query_id, "AAH1")

    def test_hash_e_conferido_antes_de_qualquer_parse(self):
        raw = idm.sign_init_data(_campos(user="{nao e json"), bot_token=TOKEN)
        # hash valido para esse payload; parse do user falha DEPOIS do hmac -> no_user
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_user")

    def test_token_errado_e_bad_hash(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN + "x", now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "bad_hash")

    def test_campo_alterado_e_bad_hash(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        adulterado = raw.replace("987654321", "111")
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(adulterado, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "bad_hash")

    def test_sem_hash(self):
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data("user=%7B%7D&auth_date=1", bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_hash")

    def test_auth_date_velho_e_stale(self):
        raw = idm.sign_init_data(_campos(auth_date=str(int(NOW) - 7200)), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "stale")

    def test_auth_date_no_futuro_e_future(self):
        raw = idm.sign_init_data(_campos(auth_date=str(int(NOW) + 600)), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "future")

    def test_sem_user_e_no_user(self):
        campos = _campos(); del campos["user"]
        raw = idm.sign_init_data(campos, bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_user")

    def test_chave_duplicada(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN) + "&auth_date=1"
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertIn(cm.exception.code, ("dup_key", "bad_hash"))

    def test_muito_grande(self):
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data("a=" + "x" * 9000, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "too_large")

    def test_signature_entra_no_data_check_string(self):
        # Doc oficial: 'todos os campos exceto hash'. `signature` (Ed25519) fica.
        raw = idm.sign_init_data(_campos(signature="ZZZ"), bot_token=TOKEN)
        v = idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(v.user_id, 987654321)

    def test_mensagem_da_excecao_nao_carrega_o_payload(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        try:
            idm.verify_init_data(raw, bot_token="outro", now=NOW, max_age_s=3600)
        except idm.InitDataInvalid as erro:
            self.assertNotIn("987654321", str(erro))
            self.assertNotIn("hash=", str(erro))


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_initdata.py -q` → `ModuleNotFoundError`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/initdata.py`:
```python
"""Validacao do `initData` da Mini App: HMAC-SHA256 com chave derivada do token do bot.

Algoritmo (core.telegram.org/bots/webapps, "Validating data received via the Mini App"):
  secret_key = HMAC_SHA256(key=b"WebAppData", msg=bot_token)
  data_check_string = "\\n".join(f"{k}={v}" for k, v in sorted(pares_sem_hash))
  hash == hex(HMAC_SHA256(key=secret_key, msg=data_check_string))
mais checagem de `auth_date` contra replay. Ordem importa: o HMAC e conferido ANTES de qualquer
parse de `user` — nada nao autenticado e interpretado.

Modulo puro: sem I/O, sem log. A causa da recusa vai em `InitDataInvalid.code` (uma palavra) e
NUNCA na mensagem, porque a mensagem tende a acabar em log.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode

MAX_RAW_BYTES = 8192
_HASH_HEX_LEN = 64


class InitDataInvalid(Exception):
    """`code` em: too_large, dup_key, no_hash, bad_hash, stale, future, no_user."""

    def __init__(self, code: str) -> None:
        super().__init__(f"initData invalido ({code})")
        self.code = code


@dataclass(frozen=True)
class VerifiedInitData:
    user_id: int
    auth_date: int
    start_param: str = ""
    query_id: str = ""


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()


def _data_check_string(pares: List[Tuple[str, str]]) -> str:
    return "\n".join(f"{k}={v}" for k, v in sorted(pares))


def sign_init_data(fields: Dict[str, str], *, bot_token: str) -> str:
    """Monta um initData valido a partir de campos JA serializados (valores como string).

    Existe para testes e ferramentas de diagnostico; o servidor nunca assina nada."""
    pares = [(str(k), str(v)) for k, v in fields.items() if k != "hash"]
    digest = hmac.new(_secret_key(bot_token), _data_check_string(pares).encode("utf-8"),
                      hashlib.sha256).hexdigest()
    return urlencode(pares + [("hash", digest)])


def verify_init_data(raw: str, *, bot_token: str, now: float, max_age_s: float,
                     future_skew_s: float = 60.0) -> VerifiedInitData:
    if raw is None or len(raw.encode("utf-8", "ignore")) > MAX_RAW_BYTES:
        raise InitDataInvalid("too_large")
    try:
        pares = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise InitDataInvalid("no_hash")
    chaves = [k for k, _ in pares]
    if len(chaves) != len(set(chaves)):
        raise InitDataInvalid("dup_key")
    dados = dict(pares)
    recebido = dados.pop("hash", "")
    if len(recebido) != _HASH_HEX_LEN or any(c not in "0123456789abcdef" for c in recebido):
        raise InitDataInvalid("no_hash")
    esperado = hmac.new(_secret_key(bot_token),
                        _data_check_string(list(dados.items())).encode("utf-8"),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, recebido):
        raise InitDataInvalid("bad_hash")
    # Daqui em diante o conteudo e autentico; agora pode ser interpretado.
    try:
        auth_date = int(dados.get("auth_date") or 0)
    except (TypeError, ValueError):
        raise InitDataInvalid("stale")
    if auth_date <= 0 or (float(now) - auth_date) > float(max_age_s):
        raise InitDataInvalid("stale")
    if (auth_date - float(now)) > float(future_skew_s):
        raise InitDataInvalid("future")
    try:
        usuario = json.loads(dados.get("user") or "")
        user_id = int(usuario["id"])
    except (TypeError, ValueError, KeyError, json.JSONDecodeError):
        raise InitDataInvalid("no_user")
    return VerifiedInitData(user_id=user_id, auth_date=auth_date,
                            start_param=str(dados.get("start_param") or ""),
                            query_id=str(dados.get("query_id") or ""))
```
Em `verify-npm-package.js`, após `'suite_core/miniapp/flags.py',` inserir `'suite_core/miniapp/initdata.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_initdata.py -q` → 12 passed.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/initdata.py scripts/verify-npm-package.js tests/test_miniapp_initdata.py
git commit -m "feat: validacao HMAC do initData da Mini App"
```

---

### Task 8: Allowlist do broker ganha `setChatMenuButton`

**Files:**
- Modify: `suite_core/remote/broker_protocol.py:37-44` (frozenset `BOT_API_METHODS`)
- Test: `tests/test_broker_state.py` (classe que já testa `BOT_API_METHODS`, ~linha 213)

- [x] **Step 1: Teste** — em `tests/test_broker_state.py`, na mesma classe do método que contém `self.assertNotIn("getUpdates", BOT_API_METHODS)`, adicionar:
```python
    def test_menu_button_da_miniapp_esta_na_allowlist(self):
        # Arco C: o daemon publica o Menu Button via broker no hibrido.
        self.assertIn("setChatMenuButton", BOT_API_METHODS)
        self.assertNotIn("answerWebAppQuery", BOT_API_METHODS, "nao usado pelo desenho")
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_broker_state.py -q -k menu_button` → FAIL.

- [x] **Step 3: Implementar** — em `BOT_API_METHODS`, após `"setMyCommands",` inserir:
```python
    # Arco C (Mini App): Menu Button apontando para a pagina estatica. `answerWebAppQuery` NAO
    # entra — a resposta da Mini App vai pela API propria, nunca "em nome do usuario".
    "setChatMenuButton",
```

- [x] **Step 4: Rodar + suíte + commit**
```bash
python -m pytest tests/test_broker_state.py tests/test_broker_server.py -q
python -m pytest tests/ -q
git add suite_core/remote/broker_protocol.py tests/test_broker_state.py
git commit -m "feat: setChatMenuButton na allowlist do broker"
```

---

### Task 9: `api_server.py` — servidor loopback com pipeline de auth, `health` e `whoami`

**Files:**
- Create: `suite_core/miniapp/api_server.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_api_server.py`

**Interfaces:**
- Produces:
  ```python
  PORT_FILE = "miniapp-api.json"; LOG_FILE = "miniapp.log"; PROTOCOL_VERSION = 1
  HEADER_INIT_DATA = "X-Telegram-Init-Data"
  ROUTE_HEALTH = "/v1/miniapp/health"; ROUTE_WHOAMI = "/v1/miniapp/whoami"
  class MiniAppServer:
      def __init__(self, *, bot_token: str, chat_id: str, static_origin: str, port: int,
                   base_dir=None, log=lambda m: None, clock=time.time, max_age_s: float = 3600.0,
                   public_url_provider: Callable[[], str] = lambda: "") -> None
      def add_route(self, method: str, path: str, handler: Callable[[VerifiedInitData, dict], Tuple[int, dict]]) -> None
      def start(self) -> int      # bind + anuncia PORT_FILE {port,pid,protocol_version}; devolve porta
      def stop(self) -> None
      def serve_forever(self) -> None
  def main() -> int               # python -m suite_core.miniapp.api_server
  ```
  Handlers registrados via `add_route` recebem `(verified, body_dict)` e devolvem `(status, corpo)`; o servidor já validou Origin, rate limit, initData e `user_id == chat_id`.
- Consumes: `initdata.verify_init_data`, `paths.atomic_write_json`, `paths.suite_dir`, `redaction.redact_value`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_api_server.py`:
```python
"""Servidor da Mini App: pipeline de autorizacao, CORS e rotas minimas — sem rede externa."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import api_server as srv  # noqa: E402
from suite_core.miniapp import initdata as idm  # noqa: E402

TOKEN = "123456789:AAExampleTokenForTests_abcdefghijklmnop"
CHAT = "987654321"
ORIGIN = "https://exemplo.github.io"
NOW = 1_800_000_000.0


def _init(user_id=987654321, auth_date=None):
    return idm.sign_init_data({"query_id": "Q", "auth_date": str(int(auth_date or NOW) - 5),
                               "user": json.dumps({"id": user_id})}, bot_token=TOKEN)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-srv-"))
        self.logs = []
        self.server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN,
                                        port=0, base_dir=self.base, log=self.logs.append,
                                        clock=lambda: NOW, max_age_s=3600,
                                        public_url_provider=lambda: "https://api.exemplo.test")
        self.port = self.server.start()
        import threading
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.stop()

    def _req(self, method, path, *, headers=None, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        dados = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=dados, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                corpo = resp.read()
                return resp.status, dict(resp.headers), (json.loads(corpo) if corpo else None)
        except urllib.error.HTTPError as erro:
            corpo = erro.read()
            return erro.code, dict(erro.headers), (json.loads(corpo) if corpo else None)

    def _auth(self, init=None):
        return {"Origin": ORIGIN, srv.HEADER_INIT_DATA: init or _init()}

    def test_health_sem_auth(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_HEALTH)
        self.assertEqual((status, corpo), (200, {"ok": True}))

    def test_anuncio_da_porta(self):
        dados = json.loads((self.base / srv.PORT_FILE).read_text())
        self.assertEqual(dados["port"], self.port)
        self.assertEqual(dados["pid"], os.getpid())
        self.assertEqual(dados["protocol_version"], srv.PROTOCOL_VERSION)

    def test_whoami_autenticado(self):
        status, headers, corpo = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["api_url"], "https://api.exemplo.test")
        self.assertEqual(corpo["protocol_version"], srv.PROTOCOL_VERSION)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), ORIGIN)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertNotIn("Server", headers)

    def test_sem_origin_e_403_sem_corpo(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_WHOAMI,
                                      headers={srv.HEADER_INIT_DATA: _init()})
        self.assertEqual((status, corpo), (403, None))

    def test_origin_errada_e_403(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI,
                                   headers={"Origin": "https://mal.example", srv.HEADER_INIT_DATA: _init()})
        self.assertEqual(status, 403)

    def test_initdata_ausente_e_404_sem_corpo(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual((status, corpo), (404, None))

    def test_initdata_forjado_e_404(self):
        forjado = _init().replace(CHAT, "111")
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(forjado))
        self.assertEqual(status, 404)

    def test_outro_usuario_e_404(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(_init(user_id=42)))
        self.assertEqual(status, 404)

    def test_initdata_velho_e_404(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI,
                                   headers=self._auth(_init(auth_date=NOW - 7200)))
        self.assertEqual(status, 404)

    def test_rota_desconhecida_autenticada_e_404(self):
        status, _h, _c = self._req("GET", "/v1/miniapp/nada", headers=self._auth())
        self.assertEqual(status, 404)

    def test_preflight_cors(self):
        status, headers, _c = self._req("OPTIONS", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), ORIGIN)
        self.assertIn("X-Telegram-Init-Data", headers.get("Access-Control-Allow-Headers", ""))
        self.assertNotIn("Access-Control-Allow-Credentials", headers)

    def test_rota_registrada_recebe_verified_e_corpo(self):
        visto = {}

        def handler(verified, corpo):
            visto["uid"] = verified.user_id
            visto["corpo"] = corpo
            return 200, {"ok": True, "eco": corpo.get("x")}
        self.server.add_route("POST", "/v1/miniapp/eco", handler)
        status, _h, corpo = self._req("POST", "/v1/miniapp/eco", headers=self._auth(), body={"x": 1})
        self.assertEqual((status, corpo), (200, {"ok": True, "eco": 1}))
        self.assertEqual(visto["uid"], int(CHAT))

    def test_handler_que_explode_e_500_generico(self):
        def handler(verified, corpo):
            raise RuntimeError("segredo: 987654321")
        self.server.add_route("GET", "/v1/miniapp/boom", handler)
        status, _h, corpo = self._req("GET", "/v1/miniapp/boom", headers=self._auth())
        self.assertEqual((status, corpo), (500, {"ok": False}))

    def test_log_nunca_contem_initdata_nem_token(self):
        self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())
        self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(_init(user_id=42)))
        texto = "\n".join(self.logs)
        self.assertNotIn("hash=", texto)
        self.assertNotIn(TOKEN, texto)
        self.assertNotIn(CHAT, texto)
        self.assertIn("uid_mismatch", texto)

    def test_rate_limit_nao_autenticado(self):
        for _ in range(35):
            status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual(status, 429)

    def test_corpo_grande_e_413(self):
        self.server.add_route("POST", "/v1/miniapp/eco2", lambda v, c: (200, {"ok": True}))
        status, _h, _c = self._req("POST", "/v1/miniapp/eco2", headers=self._auth(),
                                   body={"x": "y" * 70_000})
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_api_server.py -q` → `ModuleNotFoundError`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/api_server.py`: (divergência: `version_string()` sozinho não remove o header `Server` de `BaseHTTPRequestHandler.send_response`; corrigido com override de `send_response` que pula direto para `send_response_only` — causa óbvia, não é E2.)
```python
"""Servidor HTTP da Mini App: um processo, bind 127.0.0.1, porta fixa, sem Bearer.

Diferente do broker, a credencial de cada request e o proprio `initData` (header
`X-Telegram-Init-Data`), verificado por HMAC a cada chamada — sem sessao, sem cookie. Este
processo NUNCA fala com a Bot API; o token do bot so existe aqui como chave do HMAC.

Pipeline por request, nesta ordem (frente 2 §5): Origin exata -> rate limit anonimo ->
initData -> user_id == chat_id -> rate limit autenticado -> handler. Toda falha de auth e 404
SEM corpo (espelho do bot: remetente nao autorizado nao recebe resposta). Toda excecao de handler
e 500 `{"ok": false}`. Log: metodo, path sem query, status, classe do erro — nunca o initData,
nunca ids.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Deque, Dict, Optional, Tuple
from urllib.parse import urlsplit

from ..paths import atomic_write_json, suite_dir
from ..redaction import redact_value
from .initdata import InitDataInvalid, VerifiedInitData, verify_init_data

PROTOCOL_VERSION = 1
PORT_FILE = "miniapp-api.json"
LOG_FILE = "miniapp.log"
HEADER_INIT_DATA = "X-Telegram-Init-Data"
ROUTE_PREFIX = "/v1/miniapp/"
ROUTE_HEALTH = ROUTE_PREFIX + "health"
ROUTE_WHOAMI = ROUTE_PREFIX + "whoami"

MAX_BODY_BYTES = 64 * 1024
ANON_LIMIT_PER_MIN = 30
AUTH_READ_LIMIT_PER_MIN = 120
AUTH_WRITE_LIMIT_PER_MIN = 20
_TARPIT_S = 0.5

Handler = Callable[[VerifiedInitData, dict], Tuple[int, dict]]


class _Bucket:
    """Janela deslizante de 60s em memoria. Reinicia com o processo — e um servidor de um dono."""

    def __init__(self, limite: int, clock: Callable[[], float]) -> None:
        self._limite = limite
        self._clock = clock
        self._marcas: Deque[float] = deque()
        self._lock = threading.Lock()

    def permitir(self) -> bool:
        agora = self._clock()
        with self._lock:
            while self._marcas and agora - self._marcas[0] >= 60.0:
                self._marcas.popleft()
            if len(self._marcas) >= self._limite:
                return False
            self._marcas.append(agora)
            return True


class _ServidorSilencioso(ThreadingHTTPServer):
    daemon_threads = True
    _miniapp_log = staticmethod(lambda _m: None)

    def handle_error(self, request, client_address):  # noqa: D102
        try:
            erro = sys.exc_info()[1]
            self._miniapp_log(f"[MINIAPP] erro nao tratado no handler HTTP: "
                              f"{type(erro).__name__ if erro else 'desconhecida'}")
        except Exception:
            pass


class MiniAppServer:
    def __init__(self, *, bot_token: str, chat_id: str, static_origin: str, port: int,
                 base_dir=None, log: Callable[[str], None] = lambda _m: None,
                 clock: Callable[[], float] = time.time, max_age_s: float = 3600.0,
                 public_url_provider: Callable[[], str] = lambda: "") -> None:
        self._token = str(bot_token)
        self._chat_id = str(chat_id or "").strip()
        self._origin = str(static_origin or "").rstrip("/")
        self._port = int(port)
        self._base = base_dir or suite_dir()
        self._log = log
        self._clock = clock
        self._max_age = float(max_age_s)
        self._public_url = public_url_provider
        self._rotas: Dict[Tuple[str, str], Handler] = {}
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._anon = _Bucket(ANON_LIMIT_PER_MIN, clock)
        self._leitura = _Bucket(AUTH_READ_LIMIT_PER_MIN, clock)
        self._escrita = _Bucket(AUTH_WRITE_LIMIT_PER_MIN, clock)
        self.add_route("GET", ROUTE_WHOAMI, self._whoami)

    # ── rotas ────────────────────────────────────────────────────────────────
    def add_route(self, method: str, path: str, handler: Handler) -> None:
        self._rotas[(method.upper(), path)] = handler

    def _whoami(self, verified: VerifiedInitData, _corpo: dict) -> Tuple[int, dict]:
        return 200, {"ok": True, "api_url": str(self._public_url() or ""),
                     "protocol_version": PROTOCOL_VERSION}

    # ── ciclo de vida ────────────────────────────────────────────────────────
    def start(self) -> int:
        self._httpd = _ServidorSilencioso(("127.0.0.1", self._port), self._handler_factory())
        self._httpd._miniapp_log = self._log
        porta = int(self._httpd.server_address[1])
        atomic_write_json(self._base / PORT_FILE,
                          {"port": porta, "pid": os.getpid(), "protocol_version": PROTOCOL_VERSION},
                          mode=0o600)
        self._log(f"[MINIAPP] escutando em 127.0.0.1:{porta}")
        return porta

    def serve_forever(self) -> None:
        if self._httpd is not None:
            self._httpd.serve_forever(poll_interval=0.5)

    def stop(self) -> None:
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        try:
            (self._base / PORT_FILE).unlink(missing_ok=True)
        except OSError:
            pass

    # ── HTTP ─────────────────────────────────────────────────────────────────
    def _handler_factory(self):
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10
            server_version = ""
            sys_version = ""

            def log_message(self, _fmt, *_args):  # noqa: N802
                return

            def version_string(self):  # sem header Server
                return ""

            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", servidor._origin)
                self.send_header("Vary", "Origin")

            def _padrao(self) -> None:
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")

            def _vazio(self, status: int, *, cors: bool = False) -> None:
                self.send_response(status)
                self._padrao()
                if cors:
                    self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _json(self, status: int, corpo: dict, *, cors: bool = True) -> None:
                dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._padrao()
                if cors:
                    self._cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def _caminho(self) -> str:
                return urlsplit(self.path).path

            def _registrar(self, status: int, causa: str = "") -> None:
                linha = f"[MINIAPP] {self.command} {self._caminho()} -> {status}"
                if causa:
                    linha += f" ({causa})"
                servidor._log(redact_value(linha))

            def do_OPTIONS(self):  # noqa: N802
                if str(self.headers.get("Origin") or "").rstrip("/") != servidor._origin:
                    self._vazio(403)
                    return
                self.send_response(204)
                self._padrao()
                self._cors()
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", f"Content-Type, {HEADER_INIT_DATA}")
                self.send_header("Access-Control-Max-Age", "600")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):  # noqa: N802
                if self._caminho() == ROUTE_HEALTH:
                    self._json(200, {"ok": True}, cors=False)
                    return
                self._despachar("GET")

            def do_POST(self):  # noqa: N802
                self._despachar("POST")

            def _corpo(self) -> Optional[dict]:
                try:
                    tamanho = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    return {}
                if tamanho > MAX_BODY_BYTES:
                    return None
                if tamanho <= 0:
                    return {}
                try:
                    dados = json.loads(self.rfile.read(tamanho).decode("utf-8"))
                    return dados if isinstance(dados, dict) else {}
                except (OSError, ValueError):
                    return {}

            def _despachar(self, metodo: str) -> None:
                # 1. Origin exata, antes de ler qualquer coisa.
                if str(self.headers.get("Origin") or "").rstrip("/") != servidor._origin:
                    self._vazio(403)
                    self._registrar(403, "origin")
                    return
                # 2. Rate limit anonimo + tarpit.
                if not servidor._anon.permitir():
                    time.sleep(_TARPIT_S)
                    self._vazio(429, cors=True)
                    self._registrar(429, "anon_limit")
                    return
                # 3. initData.
                bruto = str(self.headers.get(HEADER_INIT_DATA) or "")
                try:
                    verified = verify_init_data(bruto, bot_token=servidor._token,
                                                now=servidor._clock(), max_age_s=servidor._max_age)
                except InitDataInvalid as erro:
                    self._vazio(404, cors=True)
                    self._registrar(404, erro.code)
                    return
                # 4. Binding ao dono.
                if str(verified.user_id) != servidor._chat_id:
                    self._vazio(404, cors=True)
                    self._registrar(404, "uid_mismatch")
                    return
                # 5. Rate limit autenticado.
                balde = servidor._escrita if metodo == "POST" else servidor._leitura
                if not balde.permitir():
                    self._vazio(429, cors=True)
                    self._registrar(429, "auth_limit")
                    return
                # 6. Rota.
                handler = servidor._rotas.get((metodo, self._caminho()))
                if handler is None:
                    self._vazio(404, cors=True)
                    self._registrar(404, "no_route")
                    return
                corpo = self._corpo()
                if corpo is None:
                    self._vazio(413, cors=True)
                    self._registrar(413, "body_too_large")
                    return
                try:
                    status, resposta = handler(verified, corpo)
                except Exception as erro:
                    self._json(500, {"ok": False})
                    self._registrar(500, type(erro).__name__)
                    return
                self._json(int(status), resposta if isinstance(resposta, dict) else {"ok": False})
                self._registrar(int(status))

        return Handler


def _log_para_arquivo(caminho) -> Callable[[str], None]:
    def _log(mensagem: str) -> None:
        try:
            with open(caminho, "a", encoding="utf-8") as saida:
                saida.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {mensagem}\n")
        except OSError:
            pass
    return _log


def main() -> int:
    """Entry point do processo destacado: `python -m suite_core.miniapp.api_server`."""
    from ..config_registry import effective
    from ..secrets import SecretStore
    from . import flags
    from .tunnel import public_url

    env = dict(os.environ)
    try:
        env.update(SecretStore().read())
    except Exception:
        pass
    token = str(env.get("GATEKEEPER_REMOTE_TOKEN") or "").strip()
    chat = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    if not token or not chat:
        print("miniapp: credenciais ausentes (token/chat)")
        return 1
    if not flags.miniapp_enabled():
        print("miniapp: GATEKEEPER_MINIAPP_ENABLED=false; nada a servir")
        return 1
    origem = flags.static_url()
    if not origem:
        print("miniapp: GATEKEEPER_MINIAPP_STATIC_URL ausente ou sem https")
        return 1
    partes = urlsplit(origem)
    origem_exata = f"{partes.scheme}://{partes.netloc}"
    try:
        porta = int(effective("GATEKEEPER_MINIAPP_API_PORT")[0])
    except (TypeError, ValueError):
        porta = 47831
    try:
        max_age = float(effective("GATEKEEPER_MINIAPP_INITDATA_MAX_AGE")[0])
    except (TypeError, ValueError):
        max_age = 3600.0
    log = _log_para_arquivo(suite_dir() / LOG_FILE)
    servidor = MiniAppServer(bot_token=token, chat_id=chat, static_origin=origem_exata, port=porta,
                             log=log, max_age_s=max_age, public_url_provider=public_url)
    try:
        servidor.start()
    except OSError as erro:
        log(f"[MINIAPP] bind falhou: {type(erro).__name__}")
        return 1
    try:
        servidor.serve_forever()
    finally:
        servidor.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/api_server.py',`.

> Nota para o executor: `main()` importa `.tunnel.public_url`, criado na Task 11. Até lá, o **teste** não chama `main()`, então a suíte passa; mas `python -m suite_core.miniapp.api_server` só funciona após a Task 11. Não reordenar tasks.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_api_server.py -q` → 16 passed (contagem real dos testes do Step 1; texto do plano dizia 17). Se `test_rate_limit_nao_autenticado` demorar > 20s, é o tarpit (0.5s × 5) — esperado.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/api_server.py scripts/verify-npm-package.js tests/test_miniapp_api_server.py
git commit -m "feat: servidor loopback da Mini App com pipeline de autorizacao"
```

---

### Task 10: `api_process.py` — `ensure/start/stop/status` (molde `broker_process.py`)

**Files:**
- Create: `suite_core/miniapp/api_process.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_api_process.py`

**Interfaces:**
- Produces:
  ```python
  START_LEASE = "miniapp-api-start"; START_TIMEOUT_S = 5.0
  def health(base_dir=None, *, timeout: float = 1.0) -> bool          # GET /v1/miniapp/health na porta anunciada
  def announced(base_dir=None) -> Optional[dict]                        # conteudo de PORT_FILE
  def start_miniapp(base_dir=None) -> Optional[int]                     # Popen detached de `python -m suite_core.miniapp.api_server`
  def ensure_miniapp(base_dir=None, *, starter=None, clock=time.time, sleep=time.sleep, prober=None) -> dict   # {ok, code, reason}
  def stop_miniapp(base_dir=None) -> bool                               # SIGTERM/terminate no pid anunciado; limpa PORT_FILE
  def miniapp_status(base_dir=None) -> dict                             # {announced, pid, pid_alive, healthy, port}
  ```
  Códigos de `ensure_miniapp`: `disabled`, `adopted`, `spawned`, `spawn_failed`, `spawn_unhealthy`, `start_lease_busy`, `announced_unhealthy`.

- [ ] **Step 1: Teste** — criar `tests/test_miniapp_api_process.py`:
```python
"""Ciclo de vida do processo da API da Mini App — sem processo real, com starter/prober fakes."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import api_process as ap  # noqa: E402
from suite_core.miniapp import api_server as srv  # noqa: E402


class Relogio:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s


class EnsureTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-proc-"))
        self.rel = Relogio()
        self.ligada = mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True)
        self.ligada.start()

    def tearDown(self):
        self.ligada.stop()

    def _anunciar(self, pid, port=47831):
        (self.base / srv.PORT_FILE).write_text(json.dumps({"port": port, "pid": pid, "protocol_version": 1}))

    def test_desligada_nao_faz_nada(self):
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            r = ap.ensure_miniapp(self.base, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "disabled")
        self.assertFalse(r["ok"])

    def test_saudavel_e_adotado(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: True, starter=lambda: self.fail("nao devia subir"),
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual((r["ok"], r["code"]), (True, "adopted"))

    def test_sobe_e_fica_saudavel(self):
        estado = {"n": 0}
        def prober():
            estado["n"] += 1
            return estado["n"] > 2
        r = ap.ensure_miniapp(self.base, prober=prober, starter=lambda: 4242,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual((r["ok"], r["code"]), (True, "spawned"))
        self.assertIn("4242", r["reason"])

    def test_start_falha(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: False, starter=lambda: None,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawn_failed")

    def test_sobe_mas_nao_responde_no_prazo(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: False, starter=lambda: 1,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawn_unhealthy")

    def test_anunciado_vivo_sem_health_nao_sobe_outro(self):
        self._anunciar(os.getpid())
        r = ap.ensure_miniapp(self.base, prober=lambda: False,
                              starter=lambda: self.fail("nao devia subir com pid vivo anunciado"),
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "announced_unhealthy")

    def test_anunciado_morto_e_limpo_e_sobe(self):
        self._anunciar(999_999_9)
        chamado = {"ok": False}
        def starter():
            chamado["ok"] = True
            return 7
        r = ap.ensure_miniapp(self.base, prober=lambda: chamado["ok"], starter=starter,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawned")


class StatusTests(unittest.TestCase):
    def test_status_sem_anuncio(self):
        base = Path(tempfile.mkdtemp())
        s = ap.miniapp_status(base, prober=lambda: False)
        self.assertEqual(s, {"announced": False, "pid": None, "pid_alive": False,
                             "healthy": False, "port": None})

    def test_status_com_anuncio_vivo(self):
        base = Path(tempfile.mkdtemp())
        (base / srv.PORT_FILE).write_text(json.dumps({"port": 1, "pid": os.getpid(), "protocol_version": 1}))
        s = ap.miniapp_status(base, prober=lambda: True)
        self.assertEqual((s["announced"], s["pid_alive"], s["healthy"], s["port"]), (True, True, True, 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Rodar** — FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implementar** — criar `suite_core/miniapp/api_process.py`:
```python
"""Ciclo de vida do processo da API da Mini App: `ensure/start/stop/status`.

Espelho deliberado de `suite_core.remote.broker_process`, com nomes proprios de lease e arquivo
para nao encostar nos do broker: a Mini App existe nos DOIS modos (legacy/hybrid) e nao pode
depender do broker nem do lease `telegram-poll` — ela nunca pesca o Telegram.

- `FileLease("miniapp-api-start")` serializa so a partida; double-check de health dentro dele;
- orfao que responde health e ADOTADO; anunciado vivo sem health espera o orcamento;
- anunciado MORTO e residuo: limpa e sobe;
- `GATEKEEPER_MINIAPP_ENABLED=false` -> `disabled`, sem tocar em nada.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from typing import Callable, Optional

from ..locks import FileLease, pid_alive
from ..paths import load_json, suite_dir
from . import flags
from .api_server import PORT_FILE, ROUTE_HEALTH

START_LEASE = "miniapp-api-start"
START_TIMEOUT_S = 5.0
_HEALTH_STEP_S = 0.2


def announced(base_dir=None) -> Optional[dict]:
    dados = load_json((base_dir or suite_dir()) / PORT_FILE, None)
    return dados if isinstance(dados, dict) else None


def health(base_dir=None, *, timeout: float = 1.0) -> bool:
    anuncio = announced(base_dir)
    if not anuncio:
        return False
    try:
        porta = int(anuncio.get("port") or 0)
    except (TypeError, ValueError):
        return False
    if porta <= 0:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}{ROUTE_HEALTH}", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_miniapp(base_dir=None) -> Optional[int]:
    """Processo destacado nos dois SOs; stdout/stderr no miniapp.log. Nao espera health."""
    base = base_dir or suite_dir()
    comando = [sys.executable, "-m", "suite_core.miniapp.api_server"]
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    kwargs: dict = {"cwd": raiz, "stdin": subprocess.DEVNULL}
    try:
        saida = open(base / "miniapp.log", "a", encoding="utf-8")
        kwargs["stdout"] = saida
        kwargs["stderr"] = subprocess.STDOUT
    except OSError:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    try:
        return subprocess.Popen(comando, **kwargs).pid
    except OSError:
        return None


def ensure_miniapp(base_dir=None, *, starter: Callable[[], Optional[int]] = None,
                   clock: Callable[[], float] = time.time,
                   sleep: Callable[[float], None] = time.sleep,
                   prober: Callable[[], bool] = None) -> dict:
    """Garante a API viva quando habilitada. Devolve `{ok, code, reason}`."""
    base = base_dir or suite_dir()
    sonda = prober or (lambda: health(base))
    if not flags.miniapp_enabled():
        return {"ok": False, "code": "disabled", "reason": "GATEKEEPER_MINIAPP_ENABLED=false"}
    if sonda():
        return {"ok": True, "code": "adopted", "reason": "api da miniapp saudavel adotada"}
    partida = FileLease(START_LEASE, directory=base, clock=clock, sleep=sleep)
    if not partida.acquire(timeout=START_TIMEOUT_S):
        if sonda():
            return {"ok": True, "code": "adopted", "reason": "api subiu pelo concorrente"}
        return {"ok": False, "code": "start_lease_busy", "reason": "lease de partida ocupado e sem health"}
    try:
        if sonda():
            return {"ok": True, "code": "adopted", "reason": "api saudavel adotada (double-check)"}
        anuncio = announced(base)
        if anuncio is not None:
            try:
                pid = int(anuncio.get("pid") or 0)
            except (TypeError, ValueError):
                pid = 0
            if pid and pid_alive(pid):
                prazo = clock() + START_TIMEOUT_S
                while clock() < prazo:
                    if sonda():
                        return {"ok": True, "code": "adopted", "reason": "api primou dentro do orcamento"}
                    sleep(_HEALTH_STEP_S)
                return {"ok": False, "code": "announced_unhealthy",
                        "reason": f"api anunciada (pid {pid}) viva mas sem health OK"}
            try:
                (base / PORT_FILE).unlink(missing_ok=True)
            except OSError:
                pass
        pid_novo = (starter or (lambda: start_miniapp(base)))()
        if pid_novo is None:
            return {"ok": False, "code": "spawn_failed", "reason": "start do processo falhou"}
        prazo = clock() + START_TIMEOUT_S
        while clock() < prazo:
            if sonda():
                return {"ok": True, "code": "spawned", "reason": f"api iniciada (pid {pid_novo})"}
            sleep(_HEALTH_STEP_S)
        return {"ok": False, "code": "spawn_unhealthy",
                "reason": f"api iniciada (pid {pid_novo}) nao ficou saudavel no orcamento"}
    finally:
        partida.release()


def stop_miniapp(base_dir=None) -> bool:
    """Encerra o processo anunciado (nao ha dreno: a API nao segura decisao nenhuma — o hook
    e quem espera, e ele continua esperando pelo chat)."""
    base = base_dir or suite_dir()
    anuncio = announced(base)
    pid = 0
    if anuncio:
        try:
            pid = int(anuncio.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
    ok = True
    if pid and pid_alive(pid):
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            ok = False
    try:
        (base / PORT_FILE).unlink(missing_ok=True)
    except OSError:
        pass
    return ok


def miniapp_status(base_dir=None, *, prober: Callable[[], bool] = None) -> dict:
    base = base_dir or suite_dir()
    anuncio = announced(base)
    pid = 0
    porta = None
    if anuncio:
        try:
            pid = int(anuncio.get("pid") or 0)
            porta = int(anuncio.get("port") or 0) or None
        except (TypeError, ValueError):
            pid, porta = 0, None
    sonda = prober or (lambda: health(base))
    return {"announced": anuncio is not None, "pid": pid or None,
            "pid_alive": bool(pid and pid_alive(pid)), "healthy": bool(sonda()), "port": porta}
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/api_process.py',`.

- [ ] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_api_process.py -q` → 9 passed. Se `FileLease.acquire(timeout=...)` não existir com essa assinatura (conferir `suite_core/locks.py` ~linha 136+), usar a assinatura real — se divergir do plano em nome/parâmetro → E2.

- [ ] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/api_process.py scripts/verify-npm-package.js tests/test_miniapp_api_process.py
git commit -m "feat: ciclo de vida do processo da API da Mini App"
```

---

### Task 11: `tunnel.py` — URL pública (fixa ou descoberta) e wrapper cloudflared

**Files:**
- Create: `suite_core/miniapp/tunnel.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_tunnel.py`

**Interfaces:**
- Produces:
  ```python
  TUNNEL_FILE = "miniapp-tunnel.json"
  QUICK_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
  def public_url(base_dir=None) -> str            # GATEKEEPER_MINIAPP_API_URL se https; senao url em TUNNEL_FILE; senao ""
  def record_public_url(url: str, base_dir=None) -> None
  def ensure_tunnel(base_dir=None, *, port: int, starter=None, clock=time.time) -> dict   # {ok, code, reason}; codes: disabled|external|running|spawned|spawn_failed
  def start_cloudflared(port: int, base_dir=None) -> Optional[int]   # Popen detached `cloudflared tunnel --url http://127.0.0.1:<port>`; thread le stdout e chama record_public_url no primeiro match
  ```

- [ ] **Step 1: Teste** — criar `tests/test_miniapp_tunnel.py`:
```python
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import tunnel as tn  # noqa: E402


def _eff(valores):
    from suite_core import config_registry as reg
    def f(key, *, cwd=""):
        return (str(valores[key]), "settings.json:env") if key in valores else (reg.SETTINGS[key].default, "default")
    return f


class PublicUrlTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-tn-"))

    def test_url_fixa_vence(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_API_URL": "https://api.fixa.test/"})):
            tn.record_public_url("https://abc.trycloudflare.com", self.base)
            self.assertEqual(tn.public_url(self.base), "https://api.fixa.test")

    def test_url_fixa_sem_https_e_ignorada(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_API_URL": "http://x/"})):
            self.assertEqual(tn.public_url(self.base), "")

    def test_url_descoberta(self):
        with mock.patch.object(tn, "_effective", _eff({})):
            tn.record_public_url("https://abc.trycloudflare.com", self.base)
            self.assertEqual(tn.public_url(self.base), "https://abc.trycloudflare.com")
            dados = json.loads((self.base / tn.TUNNEL_FILE).read_text())
            self.assertEqual(dados["url"], "https://abc.trycloudflare.com")

    def test_regex_do_quick_tunnel(self):
        linha = "INF +--------+ https://gentle-otter-12ab.trycloudflare.com |"
        self.assertEqual(tn.QUICK_URL_RE.search(linha).group(0), "https://gentle-otter-12ab.trycloudflare.com")


class EnsureTunnelTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-tn2-"))

    def test_none_e_external(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "none"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "external")

    def test_cloudflared_sobe_quando_nao_ha_pid_vivo(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: 4242)
        self.assertEqual((r["ok"], r["code"]), (True, "spawned"))
        self.assertEqual(json.loads((self.base / tn.TUNNEL_FILE).read_text())["pid"], 4242)

    def test_cloudflared_com_pid_vivo_e_running(self):
        import os
        (self.base / tn.TUNNEL_FILE).write_text(json.dumps({"pid": os.getpid(), "url": ""}))
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "running")

    def test_start_falha(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: None)
        self.assertEqual(r["code"], "spawn_failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Rodar** — FAIL.

- [ ] **Step 3: Implementar** — criar `suite_core/miniapp/tunnel.py`:
```python
"""Tunel da API da Mini App: de onde vem a URL publica e quem sobe o cliente.

Duas fontes, nesta ordem: `GATEKEEPER_MINIAPP_API_URL` (hostname estavel — named tunnel, o
recomendado) e, na falta, a URL que o cliente de tunel anunciou no stdout (quick tunnel, muda a
cada subida). `cloudflared` e o unico cliente gerido pelo daemon nesta versao; `none` significa
"o dono gerencia o tunel por fora" — ngrok/tailscale entram aqui quando houver pedido.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Callable, Optional, Tuple

from ..locks import pid_alive
from ..paths import atomic_write_json, load_json, suite_dir

TUNNEL_FILE = "miniapp-tunnel.json"
QUICK_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def _effective(key: str, *, cwd: str = "") -> Tuple[str, str]:
    from ..config_registry import effective
    return effective(key, cwd=cwd)


def _https(url: str) -> str:
    url = str(url or "").strip().rstrip("/")
    return url if url.lower().startswith("https://") else ""


def _ler(base) -> dict:
    dados = load_json(base / TUNNEL_FILE, None)
    return dados if isinstance(dados, dict) else {}


def record_public_url(url: str, base_dir=None) -> None:
    base = base_dir or suite_dir()
    atual = _ler(base)
    atual["url"] = _https(url)
    atual["ts"] = time.time()
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)


def public_url(base_dir=None) -> str:
    try:
        fixa = _https(_effective("GATEKEEPER_MINIAPP_API_URL")[0])
    except Exception:
        fixa = ""
    if fixa:
        return fixa
    return _https(_ler(base_dir or suite_dir()).get("url") or "")


def start_cloudflared(port: int, base_dir=None) -> Optional[int]:
    """`cloudflared tunnel --url http://127.0.0.1:<port>`; uma thread le o stdout ate achar a URL.

    stdout via pipe (nao via arquivo) porque a URL do quick tunnel so aparece la; depois de
    capturada o resto vai para o miniapp.log.
    """
    base = base_dir or suite_dir()
    comando = ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{int(port)}", "--no-autoupdate"]
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
                    "stderr": subprocess.STDOUT, "text": True, "errors": "replace"}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(comando, **kwargs)
    except OSError:
        return None

    def _ler_saida() -> None:
        try:
            with open(base / "miniapp.log", "a", encoding="utf-8") as log:
                for linha in proc.stdout:  # type: ignore[union-attr]
                    achado = QUICK_URL_RE.search(linha)
                    if achado:
                        record_public_url(achado.group(0), base)
                        log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [TUNNEL] url publica anunciada\n")
        except Exception:
            pass

    threading.Thread(target=_ler_saida, daemon=True).start()
    return proc.pid


def ensure_tunnel(base_dir=None, *, port: int, starter: Callable[[], Optional[int]] = None,
                  clock: Callable[[], float] = time.time) -> dict:
    base = base_dir or suite_dir()
    try:
        modo = str(_effective("GATEKEEPER_MINIAPP_TUNNEL")[0] or "none").strip().lower()
    except Exception:
        modo = "none"
    if modo != "cloudflared":
        return {"ok": True, "code": "external", "reason": "tunel gerido fora da suite (ou ausente)"}
    atual = _ler(base)
    try:
        pid = int(atual.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid and pid_alive(pid):
        return {"ok": True, "code": "running", "reason": f"cloudflared vivo (pid {pid})"}
    pid_novo = (starter or (lambda: start_cloudflared(port, base)))()
    if pid_novo is None:
        return {"ok": False, "code": "spawn_failed", "reason": "cloudflared nao iniciou (instalado? no PATH?)"}
    atual["pid"] = pid_novo
    atual.setdefault("url", "")
    atual["ts"] = clock()
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)
    return {"ok": True, "code": "spawned", "reason": f"cloudflared iniciado (pid {pid_novo})"}
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/tunnel.py',`.

- [ ] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_tunnel.py -q` → 8 passed.

- [ ] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/tunnel.py scripts/verify-npm-package.js tests/test_miniapp_tunnel.py
git commit -m "feat: descoberta de URL publica e wrapper cloudflared para a Mini App"
```

---

### Task 12: Daemon sobe a API + túnel; doctor e CLI enxergam a Mini App

**Files:**
- Modify: `governor/monitor.py` — método `run_once` (linha ~605: `self._ensure_broker_if_hybrid()`), novo método logo após `_ensure_broker_if_hybrid` (~linha 463)
- Modify: `suite_core/health.py` — nova função `_miniapp_items(env)` após `_remote_mode_items` (~linha 428) e chamada em `build_health_report` onde `_remote_mode_items(env)` é estendido à lista
- Modify: `suite_cli.py` — nova função `command_miniapp` após `command_broker` (~linha 830); parser após bloco `broker` (~linha 1232)
- Test: `tests/test_cli_miniapp.py`; `tests/test_governor_hardening.py` (novo teste na classe existente ou classe nova)

- [ ] **Step 1: Testes**

Criar `tests/test_cli_miniapp.py`:
```python
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import suite_cli  # noqa: E402


def _args(**kw):
    base = {"miniapp_command": "status", "yes": False}
    base.update(kw)
    return argparse.Namespace(**base)


class ParserTests(unittest.TestCase):
    def test_miniapp_sem_subcomando_e_status(self):
        args = suite_cli.build_parser().parse_args(["miniapp"])
        self.assertEqual(args.miniapp_command, "status")
        self.assertIs(args.func, suite_cli.command_miniapp)

    def test_stop_com_yes(self):
        args = suite_cli.build_parser().parse_args(["miniapp", "stop", "-y"])
        self.assertEqual(args.miniapp_command, "stop")
        self.assertTrue(args.yes)


class DispatchTests(unittest.TestCase):
    def test_status(self):
        estado = {"announced": True, "pid": 7, "pid_alive": True, "healthy": True, "port": 47831}
        with mock.patch("suite_core.miniapp.api_process.miniapp_status", return_value=estado), \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value="https://a.b"):
            self.assertEqual(suite_cli.command_miniapp(_args()), 0)

    def test_stop_sem_yes_cancela(self):
        with mock.patch("suite_core.miniapp.api_process.stop_miniapp") as parada, \
                mock.patch("builtins.input", return_value="n"):
            self.assertEqual(suite_cli.command_miniapp(_args(miniapp_command="stop")), 0)
        parada.assert_not_called()

    def test_stop_com_yes(self):
        with mock.patch("suite_core.miniapp.api_process.stop_miniapp", return_value=True) as parada:
            self.assertEqual(suite_cli.command_miniapp(_args(miniapp_command="stop", yes=True)), 0)
        parada.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

Anexar em `tests/test_governor_hardening.py` (fim do arquivo, antes de `if __name__`), classe nova:
```python
class MiniAppEnsureTests(unittest.TestCase):
    def test_desligada_nao_chama_ensure(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp") as ens:
            m._ensure_miniapp_if_enabled()
        ens.assert_not_called()

    def test_ligada_chama_ensure_e_tunel(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp",
                           return_value={"ok": True, "code": "adopted", "reason": "x"}) as ens, \
                mock.patch("suite_core.miniapp.tunnel.ensure_tunnel",
                           return_value={"ok": True, "code": "external", "reason": "y"}) as tun, \
                mock.patch.object(mon, "_log"):
            m._ensure_miniapp_if_enabled()
        ens.assert_called_once()
        tun.assert_called_once()
```
(Se `tests/test_governor_hardening.py` não importar `mock`/`unittest` no topo, adicionar `from unittest import mock` — verificar. Se a classe do daemon não se chamar `Monitor`, ver `grep -n "^class " governor/monitor.py` e usar o nome real; divergência de nome não é E2, mas se `run_once` não existir → E2.)

- [ ] **Step 2: Rodar** — `python -m pytest tests/test_cli_miniapp.py tests/test_governor_hardening.py -q` → falhas `AttributeError: command_miniapp` / `_ensure_miniapp_if_enabled`.

- [ ] **Step 3: monitor.py** — logo após o método `_ensure_broker_if_hybrid` (antes de `def _serve_config_ui`), inserir:
```python
    _MINIAPP_SPAWN_COOLDOWN_S = 120.0

    def _ensure_miniapp_if_enabled(self) -> None:
        """Arco C: o daemon e o unico ponto que sobe a API da Mini App e o cliente de tunel.

        Mesmo desenho de `_ensure_broker_if_hybrid`: adota orfao saudavel, so sobe sob lease, loga
        quando o resultado MUDA, e entra em cooldown apos partida falhada. Desligada: nao toca em
        nada — nenhum processo, nenhum arquivo.
        """
        try:
            from suite_core.miniapp import flags
            if not flags.miniapp_enabled():
                return
        except Exception:
            return
        agora = time.monotonic()
        if agora < getattr(self, "_miniapp_spawn_cooldown_ate", 0.0):
            return
        try:
            from suite_core.miniapp.api_process import ensure_miniapp
            resultado = ensure_miniapp()
        except Exception as erro:
            resultado = {"ok": False, "code": "error", "reason": f"ensure_miniapp falhou: {type(erro).__name__}"}
        if not resultado.get("ok") and str(resultado.get("code") or "") in ("spawn_failed", "spawn_unhealthy"):
            self._miniapp_spawn_cooldown_ate = agora + self._MINIAPP_SPAWN_COOLDOWN_S
        tunel = {"ok": True, "code": "skipped", "reason": ""}
        if resultado.get("ok"):
            try:
                from suite_core.config_registry import effective
                from suite_core.miniapp.tunnel import ensure_tunnel
                porta = int(effective("GATEKEEPER_MINIAPP_API_PORT")[0])
                tunel = ensure_tunnel(port=porta)
            except Exception as erro:
                tunel = {"ok": False, "code": "error", "reason": f"ensure_tunnel falhou: {type(erro).__name__}"}
        atual = (bool(resultado.get("ok")), re.sub(r"\d+", "N", str(resultado.get("reason") or "")),
                 str(tunel.get("code") or ""))
        if atual != getattr(self, "_miniapp_last_reason", None):
            self._miniapp_last_reason = atual
            _log(self._config, f"[MINIAPP] api: {'ok' if atual[0] else 'INDISPONIVEL'} — "
                               f"{resultado.get('reason')}; tunel: {tunel.get('code')} — {tunel.get('reason')}")
```
Em `run_once`, logo após `self._ensure_broker_if_hybrid()`, adicionar linha `self._ensure_miniapp_if_enabled()`.

- [ ] **Step 4: health.py** — após a função `_remote_mode_items`, adicionar:
```python
def _miniapp_items(env) -> list:
    """Arco C: estado da Mini App. Desligada: um item `ok` dizendo isso — omitir faria o dono
    procurar por que a Mini App nao aparece; `error` diria que algo quebrou, e nao quebrou."""
    try:
        from suite_core.miniapp import flags
        from suite_core.miniapp.api_process import miniapp_status
        from suite_core.miniapp.tunnel import public_url
    except Exception:
        return []
    if not flags.miniapp_enabled():
        return [HealthItem("miniapp", "ok", "Mini App desligada (GATEKEEPER_MINIAPP_ENABLED=false)")]
    itens = []
    if not flags.static_url():
        itens.append(HealthItem("miniapp_static_url", "warning",
                                "GATEKEEPER_MINIAPP_STATIC_URL ausente ou sem https",
                                "Grave a URL da pagina estatica pelo CLI: configure --set GATEKEEPER_MINIAPP_STATIC_URL=https://..."))
    try:
        estado = miniapp_status()
    except Exception as erro:
        estado = {"healthy": False, "announced": False, "pid": None, "erro": type(erro).__name__}
    if estado.get("healthy"):
        itens.append(HealthItem("miniapp_api", "ok", f"api saudavel (pid {estado.get('pid')}, porta {estado.get('port')})"))
    else:
        itens.append(HealthItem("miniapp_api", "warning",
                                "api fora do ar" + (" (anunciada)" if estado.get("announced") else ""),
                                "O daemon do governor sobe a API a cada ciclo; confira governor.log e miniapp.log."))
    url = public_url()
    if url:
        itens.append(HealthItem("miniapp_tunnel", "ok", f"url publica: {url}"))
    else:
        itens.append(HealthItem("miniapp_tunnel", "warning", "sem url publica",
                                "Grave GATEKEEPER_MINIAPP_API_URL (named tunnel) ou GATEKEEPER_MINIAPP_TUNNEL=cloudflared."))
    return itens
```
Em `build_health_report`, localizar a linha onde `_remote_mode_items(env)` é adicionado à lista de itens (ex.: `items.extend(_remote_mode_items(env))` ou equivalente) e, logo abaixo, adicionar a mesma forma com `_miniapp_items(env)`. Se a lista for montada por concatenação, seguir o mesmo padrão.

- [ ] **Step 5: suite_cli.py** — após `command_broker`, adicionar:
```python
def command_miniapp(args: argparse.Namespace) -> int:
    """`miniapp status|stop` — Arco C. Sem --hold: o daemon ressuscita a API no ciclo seguinte
    enquanto GATEKEEPER_MINIAPP_ENABLED=true; para parar de verdade, desligue a chave."""
    from suite_core.miniapp import api_process as ap
    from suite_core.miniapp import tunnel as tn

    if args.miniapp_command == "status":
        estado = ap.miniapp_status()
        print("\n".join([
            f"anunciada:   {'sim' if estado['announced'] else 'nao'}",
            f"pid:         {estado['pid'] or '-'} ({'vivo' if estado['pid_alive'] else 'morto/ausente'})",
            f"porta:       {estado['port'] or '-'}",
            f"health:      {'OK' if estado['healthy'] else 'sem resposta'}",
            f"url publica: {tn.public_url() or '-'}",
        ]))
        return 0
    print("A API da Mini App sera encerrada. Com GATEKEEPER_MINIAPP_ENABLED=true o daemon a "
          "ressuscita no proximo ciclo; desligue a chave para parar de verdade.")
    if not getattr(args, "yes", False):
        try:
            resposta = input("Continuar? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 130
        if resposta not in {"y", "yes", "s", "sim"}:
            print("Cancelado.")
            return 0
    if ap.stop_miniapp():
        print("API da Mini App encerrada.")
        return 0
    print("Encerramento NAO confirmado.", file=sys.stderr)
    return 1
```
No `build_parser`, após `broker.set_defaults(func=command_broker, ...)`, adicionar:
```python
    miniapp = sub.add_parser("miniapp", help="inspect and stop the Telegram Mini App API")
    masub = miniapp.add_subparsers(dest="miniapp_command")
    masub.add_parser("status", help="announced/alive/health, port, public url")
    mastop = masub.add_parser("stop", help="terminate the Mini App API process")
    mastop.add_argument("-y", "--yes", action="store_true")
    miniapp.set_defaults(func=command_miniapp, miniapp_command="status", yes=False)
```

- [ ] **Step 6: Rodar** — `python -m pytest tests/test_cli_miniapp.py tests/test_governor_hardening.py tests/test_cli_diagnostics.py -q` → passa. Depois suíte inteira.

- [ ] **Step 7: Commit**
```bash
python -m pytest tests/ -q
git add governor/monitor.py suite_core/health.py suite_cli.py tests/test_cli_miniapp.py tests/test_governor_hardening.py
git commit -m "feat: daemon sobe API e tunel da Mini App; doctor e CLI miniapp"
```

---

### Task 13: Docs da Fase 2 + gate manual

**Files:**
- Modify: `.env.example`, `docs/CONFIGURATION.md` (mesmas seções da Task 4)
- Modify: `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (roadmap linha 2)

- [ ] **Step 1: `.env.example`** — dentro do bloco Mini App, após `GATEKEEPER_MINIAPP_FLOW_PERMISSION=inherit`:
```
# Hosting/security (CLI only)
GATEKEEPER_MINIAPP_API_PORT=47831
# Stable public HTTPS hostname of the API (cloudflared named tunnel). Empty = use discovered URL.
GATEKEEPER_MINIAPP_API_URL=
# none | cloudflared
GATEKEEPER_MINIAPP_TUNNEL=none
GATEKEEPER_MINIAPP_INITDATA_MAX_AGE=3600
GATEKEEPER_MINIAPP_POLL_CAP_S=5
```

- [ ] **Step 2: `docs/CONFIGURATION.md`** — na tabela da seção "Telegram Mini App (Arc C)" acrescentar linhas:
```markdown
| `GATEKEEPER_MINIAPP_API_PORT` | `47831` | Loopback port of the API (fixed tunnel target). CLI only; daemon restart. |
| `GATEKEEPER_MINIAPP_API_URL` | — | Stable public HTTPS URL of the API (named tunnel). Empty uses the URL announced by the tunnel client. CLI only. |
| `GATEKEEPER_MINIAPP_TUNNEL` | `none` | `cloudflared` makes the governor daemon start `cloudflared tunnel --url http://127.0.0.1:<port>`; `none` means you run the tunnel yourself. |
| `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE` | `3600` | Max age (s) of an accepted `initData`. CLI only. |
| `GATEKEEPER_MINIAPP_POLL_CAP_S` | `5` | `getUpdates` interval while a Mini App card is open (Phase 6). CLI only. |

The API process (`python -m suite_core.miniapp.api_server`) binds `127.0.0.1` only, never
talks to the Bot API, and authenticates every request with the Telegram `initData` HMAC
(`X-Telegram-Init-Data` header). Any authentication failure is an empty `404`. `gatekeeper-suite
doctor` reports `miniapp`, `miniapp_api` and `miniapp_tunnel`; `gatekeeper-suite miniapp status`
shows the process and public URL.
```

- [ ] **Step 3: Gate manual (executar e anotar resultados literais)**

1. Com tudo default: `python suite_cli.py doctor` → item `miniapp: ok Mini App desligada`; **nenhum** `miniapp-api.json` em `suite_dir()`; `netstat -ano | findstr 47831` vazio.
2. `python suite_cli.py configure --advanced --set GATEKEEPER_MINIAPP_ENABLED=true --set GATEKEEPER_MINIAPP_STATIC_URL=https://exemplo.github.io/gk/`; reiniciar o daemon: `python suite_cli.py governor restart`. Após ≤ 60s: `python suite_cli.py miniapp status` → `health: OK`, `porta: 47831`.
3. `curl -s -o NUL -w "%{http_code}" http://127.0.0.1:47831/v1/miniapp/health` → `200`.
4. `curl -s -o NUL -w "%{http_code}" -H "Origin: https://exemplo.github.io" -H "X-Telegram-Init-Data: user=%7B%22id%22%3A1%7D&auth_date=1&hash=00" http://127.0.0.1:47831/v1/miniapp/whoami` → `404`; `tail -3 <suite_dir>/miniapp.log` mostra `-> 404 (no_hash)` e **não** mostra `hash=`.
5. **Vetor real (G14):** abrir qualquer Mini App de teste do BotFather deste bot com a página estática mínima que loga `Telegram.WebApp.initData` no console (**não** logar em produção); copiar o valor; rodar:
   ```bash
   python -c "import os,time;from suite_core.secrets import SecretStore;from suite_core.miniapp.initdata import verify_init_data;t=SecretStore().read()['GATEKEEPER_REMOTE_TOKEN'];print(verify_init_data(open('initdata.txt').read().strip(),bot_token=t,now=time.time(),max_age_s=86400))"
   ```
   → imprime `VerifiedInitData(user_id=<seu id>, ...)`. Se levantar `bad_hash` **com** `signature` presente → E5 (decidir com Fable 5 se `signature` sai do data-check-string). Apagar `initdata.txt`.
6. `python suite_cli.py configure --set GATEKEEPER_MINIAPP_ENABLED=false`; `python suite_cli.py governor restart`; `miniapp status` → `health: sem resposta` após `python suite_cli.py miniapp stop -y`; `doctor` volta a `Mini App desligada`.

- [ ] **Step 4: Registrar** — roadmap linha Fase 2 → `**CONCLUÍDA** <data> (gate 1-6 ok; vetor real: <ok|E5>)`.

- [ ] **Step 5: Commit**
```bash
python -m pytest tests/ -q
git add .env.example docs/CONFIGURATION.md docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "docs: fase 2 do arco Mini App concluida"
```

---

## Handoff

Ao terminar a Task 13 com tudo verde e gate aprovado: abrir `docs/superpowers/plans/2026-08-25-telegram-miniapp-01-fases-3-4.md` e começar pela Task 1 dele. Interfaces que o plano 01 consome deste: `suite_core.miniapp.flags.surface_for/static_url/miniapp_enabled`, `suite_core.miniapp.api_server.MiniAppServer.add_route`, `ROUTE_PREFIX`, `suite_core.miniapp.tunnel.public_url`, `suite_core.miniapp.api_process.health`.
