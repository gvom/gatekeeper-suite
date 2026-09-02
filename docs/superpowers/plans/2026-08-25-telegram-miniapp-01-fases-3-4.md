# Telegram Mini App Híbrida — Plano 01: Fases 3 e 4 (botões aditivos, página shell, telas read-only)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Primeiro consumidor real das flags: botão `web_app` aditivo nas notificações do governor e no "plano pronto" (Fase 3), página estática shell que roteia pelo fragmento da URL, e telas read-only `/status` e `/config` servidas pela API loopback + Menu Button (Fase 4). Chat byte-idêntico com flags default.

**Architecture:** `suite_core/miniapp/deeplink.web_app_row()` monta a linha de teclado só quando `surface_for(flow) == "miniapp"`; todo ponto de envio existente faz `if row: rows.append(row)` ou passa `reply_markup=`. Rotas GET novas registradas em `api_server.main()` via `MiniAppServer.add_route`. Página estática única (`miniapp/web/`) lê `#screen=&card=&api=`, chama a API com `X-Telegram-Init-Data` e degrada para "responda no chat".

**Tech Stack:** Python 3 stdlib, `unittest`; HTML/CSS/JS vanilla + `https://telegram.org/js/telegram-web-app.js`.

**Spec:** `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (§1 P2, §4 roadmap Fases 3-4) e anexos `...-frente-1-divisao-e-api.md` §3.2/§3.4, `...-frente-2-hospedagem-e-seguranca.md` §1.2/§5, `...-frente-3-fases-e-flags.md` §3 Fases 3-4.

**Pré-requisito:** plano `2026-08-25-telegram-miniapp-00-mestre.md` 100% marcado (Tasks 1-13, gate Fase 2 aprovado).

## Global Constraints e Protocolo de escalonamento

Idênticos ao plano 00 (seções "Global Constraints" e "Protocolo de escalonamento para Fable 5"). **Ler antes de começar.** Repetindo os que mais mordem aqui: (2) byte-idêntico no default com teste de snapshot em cada payload tocado; (3) só padrões aditivos; (4) fail-closed → `chat`/`None`; (8) testes `unittest` com header `sys.path`; (9) um commit por task, sem menção a IA; E4 = qualquer toque em `gatekeeper/gatekeeper.py` fora dos pontos exatos listados.

## Interfaces consumidas do plano 00

- `suite_core.miniapp.flags.surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str` (`"chat"|"miniapp"`), `static_url() -> str`, `miniapp_enabled() -> bool`, `FLOWS = ("notify","status","config","plan","question","permission")`.
- `suite_core.miniapp.api_server.MiniAppServer.add_route(method: str, path: str, handler)` com `handler(verified: VerifiedInitData, corpo: dict) -> Tuple[int, dict]`; `ROUTE_PREFIX = "/v1/miniapp/"`; `main()` monta `servidor = MiniAppServer(...)` e depois `servidor.start()`.
- `suite_core.miniapp.tunnel.public_url() -> str`.
- `suite_core.miniapp.api_process.health(base_dir=None, *, timeout=1.0) -> bool`.

## File Structure deste plano

| Arquivo | Ação | Responsabilidade |
|---|---|---|
| `suite_core/miniapp/deeplink.py` | criar | `web_app_row()` — única fábrica de botão `web_app` |
| `suite_core/i18n.py` (`GATEKEEPER`, ~linha 121) | modificar | rótulo `btn_open_miniapp` |
| `gatekeeper/gatekeeper.py::_FALLBACK_PT` (~6595-6731) | modificar | espelho pt do rótulo |
| `governor/remote.py` (`notify` 106-125; nova função `miniapp_notify_row`) | modificar | kwarg `reply_markup` |
| `governor/monitor.py` (`_notify` 170-178; linha 570) | modificar | passa `reply_markup` |
| `gatekeeper/gatekeeper.py::_notify_plan_ready` (7731-7782) | modificar | `reply_markup` no `sendMessage` da linha 7764 |
| `miniapp/web/index.html`, `app.js`, `app.css` | criar | página estática única |
| `suite_core/session_status.py` | modificar | `default_payload()` (movido de `config_trigger._status_payload`) |
| `governor/config_trigger.py` (`_send_status` 195-217; `_status_payload` 237-271; `register_commands` 71-106) | modificar | usa `default_payload`; `register_menu_button`; botão no `/status` |
| `suite_core/miniapp/routes_read.py` | criar | handlers `GET status`, `GET config` |
| `suite_core/miniapp/api_server.py::main()` | modificar | registra rotas |
| `governor/monitor.py::_publicar_menu_do_bot` (805-822) | modificar | chama `register_menu_button` |
| `governor/config_ui.py::_render_home` (552-566) | modificar | linha `web_app_row("config")` |
| `scripts/verify-npm-package.js` | modificar | novos `.py` |
| `tests/test_miniapp_deeplink.py`, `test_miniapp_notify_button.py`, `test_miniapp_routes_read.py`, `test_miniapp_menu_button.py`, `test_session_status.py` (+), `test_question_context_plan_ready.py` (+), `test_i18n.py` (já cobre paridade) | criar/modificar | |

---

# FASE 3 — Botão `web_app` aditivo em notificações

### Task 1: `deeplink.web_app_row()` + rótulo i18n com espelho no guardião

**Files:**
- Create: `suite_core/miniapp/deeplink.py`
- Modify: `suite_core/i18n.py` — dict `GATEKEEPER`, logo após a linha `"btn_decline": {"pt": "✖ Recusar", "en": "✖ Decline"},` (linha 121)
- Modify: `gatekeeper/gatekeeper.py` — dict `_FALLBACK_PT`, logo após a linha `"btn_decline": ...` (procurar com `grep -n '"btn_decline"' gatekeeper/gatekeeper.py`; está entre 6595 e 6731)
- Modify: `scripts/verify-npm-package.js` (+ `'suite_core/miniapp/deeplink.py',` após `'suite_core/miniapp/tunnel.py',`)
- Modify: `suite_core/miniapp/__init__.py` (reexporta `web_app_row`)
- Test: `tests/test_miniapp_deeplink.py`

**Interfaces:**
- Produces:
  ```python
  # suite_core/miniapp/deeplink.py
  SCREEN_FLOW = {"status": "status", "config": "config", "plan": "plan",
                 "question": "question", "permission": "permission", "notify": "notify"}
  def build_url(screen: str, *, card_id: str = "") -> str          # "" se static_url() vazio
  def web_app_row(screen: str, *, flow: str = "", card_id: str = "", lang: str = "",
                  available: Optional[bool] = None) -> Optional[list]
  # -> [{"text": <btn_open_miniapp no idioma>, "web_app": {"url": <build_url>}}] ou None
  ```
  Regra: `flow = flow or SCREEN_FLOW.get(screen, "")`; `None` quando `surface_for(flow, available=available) != "miniapp"` ou `build_url()` vazio. URL: `f"{static_url()}#screen={quote(screen)}&card={quote(card_id)}&api={quote(public_url(), safe='')}"`.
- Consumes: `flags.surface_for`, `flags.static_url`, `tunnel.public_url`, `i18n.translate(GATEKEEPER, "btn_open_miniapp", lang=...)`, `i18n.language()`.

- [x] **Step 1: Teste que falha** — criar `tests/test_miniapp_deeplink.py`:
```python
"""`web_app_row`: a UNICA fabrica de botao web_app. None sempre que o chat deve ficar como esta."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import deeplink as dl  # noqa: E402

STATIC = "https://exemplo.github.io/gk/"
API = "https://abc.trycloudflare.com"


class WebAppRowTests(unittest.TestCase):
    def _ligada(self, surface="miniapp"):
        return mock.patch.multiple(
            dl,
            _surface_for=lambda flow, available=None: surface,
            _static_url=lambda: STATIC,
            _public_url=lambda: API,
            _lang=lambda: "pt",
        )

    def test_chat_devolve_none(self):
        with self._ligada(surface="chat"):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_sem_url_estatica_devolve_none_mesmo_miniapp(self):
        with self._ligada(), mock.patch.object(dl, "_static_url", lambda: ""):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_linha_com_url_no_fragmento(self):
        with self._ligada():
            row = dl.web_app_row("plan", card_id="abc123")
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["text"], "📱 Abrir na Mini App")
        url = row[0]["web_app"]["url"]
        self.assertTrue(url.startswith(STATIC + "#"), url)
        self.assertIn("screen=plan", url)
        self.assertIn("card=abc123", url)
        self.assertIn("api=https%3A%2F%2Fabc.trycloudflare.com", url)
        self.assertNotIn("?", url, "nada em query string: fragmento nunca chega ao servidor estatico")

    def test_flow_explicito_vence_o_mapa(self):
        vistos = []
        def sf(flow, available=None):
            vistos.append(flow)
            return "miniapp"
        with self._ligada(), mock.patch.object(dl, "_surface_for", sf):
            dl.web_app_row("status", flow="notify")
        self.assertEqual(vistos, ["notify"])

    def test_screen_desconhecida_sem_flow_devolve_none(self):
        with self._ligada():
            self.assertIsNone(dl.web_app_row("banana"))

    def test_idioma_en(self):
        with self._ligada(), mock.patch.object(dl, "_lang", lambda: "en"):
            self.assertEqual(dl.web_app_row("status")[0]["text"], "📱 Open in Mini App")

    def test_excecao_devolve_none(self):
        def explode(*a, **k):
            raise RuntimeError("x")
        with self._ligada(), mock.patch.object(dl, "_surface_for", explode):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_available_e_repassado(self):
        vistos = {}
        def sf(flow, available=None):
            vistos["available"] = available
            return "miniapp"
        with self._ligada(), mock.patch.object(dl, "_surface_for", sf):
            dl.web_app_row("plan", available=True)
        self.assertIs(vistos["available"], True)


class RotuloTests(unittest.TestCase):
    def test_catalogo_tem_o_rotulo_nos_dois_idiomas(self):
        from suite_core import i18n
        self.assertEqual(i18n.GATEKEEPER["btn_open_miniapp"],
                         {"pt": "📱 Abrir na Mini App", "en": "📱 Open in Mini App"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_deeplink.py -q` → `ModuleNotFoundError: suite_core.miniapp.deeplink`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/deeplink.py`:
```python
"""A unica fabrica de botao `web_app` da suite.

Todo ponto de envio que quer oferecer a Mini App chama `web_app_row(...)` e faz
`if row: rows.append(row)`. Devolver `None` e o caminho normal (flags no default), e e o que
garante o contrato do arco: com a Mini App desligada nenhum teclado muda um byte.

A URL carrega tudo no FRAGMENTO (`#screen=&card=&api=`), nunca em query string: o fragmento
nao e enviado ao servidor estatico nem aparece em log de CDN. `card` e um id opaco (Decision
Inbox, plano 02) e `api` e o host publico do tunel — nada sensivel.
"""
from __future__ import annotations

from typing import Optional
from urllib.parse import quote

SCREEN_FLOW = {
    "status": "status",
    "config": "config",
    "plan": "plan",
    "question": "question",
    "permission": "permission",
    "notify": "notify",
}
LABEL_KEY = "btn_open_miniapp"


# Indirecoes de modulo: os testes trocam a fonte sem tocar em registry/tunel reais.
def _surface_for(flow: str, available: Optional[bool] = None) -> str:
    from .flags import surface_for
    return surface_for(flow, available=available)


def _static_url() -> str:
    from .flags import static_url
    return static_url()


def _public_url() -> str:
    from .tunnel import public_url
    return public_url()


def _lang() -> str:
    from ..i18n import language
    return language()


def build_url(screen: str, *, card_id: str = "") -> str:
    base = _static_url()
    if not base:
        return ""
    return (f"{base}#screen={quote(str(screen), safe='')}"
            f"&card={quote(str(card_id or ''), safe='')}"
            f"&api={quote(_public_url(), safe='')}")


def web_app_row(screen: str, *, flow: str = "", card_id: str = "", lang: str = "",
                available: Optional[bool] = None) -> Optional[list]:
    """Linha de teclado `[{"text", "web_app": {"url"}}]`, ou None. Nunca levanta."""
    try:
        fluxo = flow or SCREEN_FLOW.get(str(screen), "")
        if not fluxo or _surface_for(fluxo, available=available) != "miniapp":
            return None
        url = build_url(screen, card_id=card_id)
        if not url:
            return None
        from ..i18n import GATEKEEPER, translate
        idioma = lang or _lang()
        return [{"text": translate(GATEKEEPER, LABEL_KEY, lang=idioma), "web_app": {"url": url}}]
    except Exception:
        return None
```
Em `suite_core/i18n.py`, dict `GATEKEEPER`, após `"btn_decline": {...},` inserir:
```python
    # Arco C: unico rotulo novo da Mini App no chat (a linha aditiva de teclado).
    "btn_open_miniapp": {"pt": "📱 Abrir na Mini App", "en": "📱 Open in Mini App"},
```
Em `gatekeeper/gatekeeper.py`, dict `_FALLBACK_PT`, após a linha `"btn_decline": "✖ Recusar",` inserir:
```python
    "btn_open_miniapp": "📱 Abrir na Mini App",
```
Em `suite_core/miniapp/__init__.py` trocar o import/`__all__` por:
```python
from .deeplink import web_app_row
from .flags import CHAT, FLOWS, MINIAPP, miniapp_enabled, static_url, surface_for

__all__ = ["CHAT", "FLOWS", "MINIAPP", "miniapp_enabled", "static_url", "surface_for", "web_app_row"]
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/deeplink.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_deeplink.py tests/test_i18n.py -q` → todos passam (`test_fallback_local_cobre_o_catalogo_inteiro` confirma paridade do espelho).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/deeplink.py suite_core/miniapp/__init__.py suite_core/i18n.py gatekeeper/gatekeeper.py scripts/verify-npm-package.js tests/test_miniapp_deeplink.py
git commit -m "feat: fabrica de botao web_app e rotulo da Mini App"
```

---

### Task 2: `RemoteInteractionBridge.notify(reply_markup=)` e call sites do governor

**Files:**
- Modify: `governor/remote.py` — método `notify` (linhas 106-125) e nova função de módulo `miniapp_notify_row` antes de `class RemoteInteractionBridge`
- Modify: `governor/monitor.py` — método `_notify` (170-178) e linha 570 (`self._remote.notify(texto, event="completion")`)
- Modify: `governor/remote.py::combined_notifier` (191-199)
- Test: `tests/test_miniapp_notify_button.py`

**Interfaces:**
- Produces: `RemoteInteractionBridge.notify(text, event="pause", critical=False, reply_markup: Optional[dict] = None) -> bool`; `governor.remote.miniapp_notify_row(screen: str = "status") -> Optional[dict]` (devolve `{"inline_keyboard": [row]}` ou `None`).
- Call sites verificados (grep 2026-08-25): `governor/monitor.py:172,175` (`_notify`), `governor/monitor.py:570` (completion), `governor/remote.py:198` (`combined_notifier`, recovery). `plan_review/telegram.py:186` (`PlanDecisionChannel.notify`) é código morto — **não tocar**.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_notify_button.py`:
```python
"""notify(): sem reply_markup o sendMessage e byte-identico ao de antes; com, ganha o teclado."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class NotifyTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="notify-")
        from governor.remote import RemoteInteractionBridge
        self.chamadas = []

        def transporte(metodo, params, timeout):
            self.chamadas.append((metodo, params, timeout))
            return {"ok": True}
        self.bridge = RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="123", timeout=5)

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def test_snapshot_sem_reply_markup(self):
        self.assertTrue(self.bridge.notify("oi", event="pause"))
        self.assertEqual(self.chamadas, [("sendMessage", {"chat_id": "123", "text": "oi"}, 15)])

    def test_reply_markup_none_explicito_e_identico(self):
        self.bridge.notify("oi", event="pause", reply_markup=None)
        self.assertEqual(self.chamadas[0][1], {"chat_id": "123", "text": "oi"})

    def test_com_reply_markup(self):
        teclado = {"inline_keyboard": [[{"text": "x", "web_app": {"url": "https://a/#s"}}]]}
        self.bridge.notify("oi", event="pause", reply_markup=teclado)
        self.assertEqual(self.chamadas[0][1], {"chat_id": "123", "text": "oi", "reply_markup": teclado})


class MiniappNotifyRowTests(unittest.TestCase):
    def test_none_quando_web_app_row_e_none(self):
        from governor import remote
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            self.assertIsNone(remote.miniapp_notify_row("status"))

    def test_embrulha_a_linha(self):
        from governor import remote
        linha = [{"text": "x", "web_app": {"url": "https://a/#s"}}]
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=linha) as war:
            self.assertEqual(remote.miniapp_notify_row("status"), {"inline_keyboard": [linha]})
        war.assert_called_once_with("status", flow="notify")

    def test_import_falhando_devolve_none(self):
        from governor import remote
        with mock.patch.dict(sys.modules, {"suite_core.miniapp.deeplink": None}):
            self.assertIsNone(remote.miniapp_notify_row("status"))


class MonitorNotifyTests(unittest.TestCase):
    def test_monitor_notify_passa_reply_markup(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._remote = mock.MagicMock()
        teclado = {"inline_keyboard": [[{"text": "x", "web_app": {"url": "https://a/#s"}}]]}
        with mock.patch("governor.remote.miniapp_notify_row", return_value=teclado):
            m._notify("texto", "pause", critical=False)
        m._remote.notify.assert_called_once_with("texto", event="pause", critical=False, reply_markup=teclado)

    def test_monitor_notify_sem_miniapp_passa_none(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._remote = mock.MagicMock()
        with mock.patch("governor.remote.miniapp_notify_row", return_value=None):
            m._notify("texto", "pause")
        m._remote.notify.assert_called_once_with("texto", event="pause", critical=False, reply_markup=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_notify_button.py -q` → falhas: `TypeError: notify() got an unexpected keyword argument 'reply_markup'`, `AttributeError: miniapp_notify_row`.

- [x] **Step 3: Implementar em `governor/remote.py`** — antes de `class RemoteInteractionBridge:` inserir:
```python
def miniapp_notify_row(screen: str = "status") -> Optional[dict]:
    """Teclado com a linha `web_app` da Mini App para notificacoes, ou None.

    Arco C. `flow="notify"` porque a flag que governa o botao nas notificacoes e
    GATEKEEPER_MINIAPP_FLOW_NOTIFY, independente da tela de destino. Import atrasado e engolido:
    o Governor e instalavel sem `suite_core.miniapp`, e None e o comportamento de antes.
    """
    try:
        from suite_core.miniapp.deeplink import web_app_row
        linha = web_app_row(screen, flow="notify")
    except Exception:
        return None
    return {"inline_keyboard": [linha]} if linha else None
```
Substituir a assinatura e o `sendMessage` de `notify`:
```python
    def notify(self, text: str, event: str = "pause", critical: bool = False,
               reply_markup: Optional[dict] = None) -> bool:
```
e a linha `response = transport("sendMessage", {"chat_id": self._chat_id, "text": text}, 15)` por:
```python
            params = {"chat_id": self._chat_id, "text": text}
            # Arco C: aditivo. Sem reply_markup o payload e o mesmo de sempre.
            if reply_markup:
                params["reply_markup"] = reply_markup
            response = transport("sendMessage", params, 15)
```
Em `combined_notifier`, trocar `bridge.notify(message, event="recovery", critical=True)` por:
```python
        bridge.notify(message, event="recovery", critical=True, reply_markup=miniapp_notify_row("status"))
```

- [x] **Step 4: Implementar em `governor/monitor.py`** — substituir o corpo de `_notify` (linhas reais deslocadas para ~182/~626 por inserções da Task 12 no mesmo arquivo; conteúdo idêntico ao citado, sem drift de fato):
```python
    def _notify(self, text: str, event: str, critical: bool = False) -> None:
        try:
            from .remote import miniapp_notify_row
            teclado = miniapp_notify_row("status")
        except Exception:
            teclado = None
        try:
            self._remote.notify(text, event=event, critical=critical, reply_markup=teclado)
        except TypeError:
            try:
                self._remote.notify(text)
            except Exception:
                pass
        except Exception:
            pass
```
Linha 570: trocar `enviado = bool(self._remote.notify(texto, event="completion"))` por:
```python
                    from .remote import miniapp_notify_row
                    enviado = bool(self._remote.notify(texto, event="completion",
                                                       reply_markup=miniapp_notify_row("status")))
```

- [x] **Step 5: Rodar** — `python -m pytest tests/test_miniapp_notify_button.py tests/test_governor_hardening.py tests/test_remote_consumers.py -q` → 28 passed, sem quebra (nenhum teste existente afirmou args posicionais exatos).

- [x] **Step 6: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/remote.py governor/monitor.py tests/test_miniapp_notify_button.py
git commit -m "feat: notificacoes do governor aceitam teclado web_app aditivo"
```

---

### Task 3: "Plano pronto" com botão `web_app` (guardião)

**Files:**
- Modify: `gatekeeper/gatekeeper.py::_notify_plan_ready` — **somente** a linha `resp = _tg_api("sendMessage", {"chat_id": REMOTE_CHAT_ID, "text": texto}, 10)` (~7764) e uma função auxiliar nova imediatamente acima de `def _notify_plan_ready` (~7731). Qualquer outra linha do arquivo → E4.
- Test: `tests/test_question_context_plan_ready.py` (classe existente que testa `_notify_plan_ready`, com `self.enviados`)

**Interfaces:**
- Produces: `gatekeeper._miniapp_row(screen: str, **kw) -> Optional[list]` (guarda de import, padrão `_t`).

- [x] **Step 1: Teste** — na classe de `tests/test_question_context_plan_ready.py` que contém `test_um_rotulo_por_sessao_plano`, adicionar:
```python
    def test_snapshot_sem_miniapp_nao_tem_reply_markup(self):
        self.qg._notify_plan_ready(self._ev())
        self.assertEqual(set(self.enviados[0]), {"chat_id", "text"})

    def test_com_miniapp_ganha_uma_linha_web_app(self):
        linha = [{"text": "📱 Abrir na Mini App", "web_app": {"url": "https://a/#screen=plan&card=&api="}}]
        original = self.qg._miniapp_row
        self.qg._miniapp_row = lambda screen, **kw: linha if screen == "plan" else None
        try:
            self.qg._notify_plan_ready(self._ev())
        finally:
            self.qg._miniapp_row = original
        self.assertEqual(self.enviados[0]["reply_markup"], {"inline_keyboard": [linha]})
        self.assertIn("plano pronto", self.enviados[0]["text"])
```
(Confirmar que `self.enviados` guarda o dict `params` do `sendMessage` — ver `_tg` no `setUp` da classe, ~linha 175-180. Se guardar outra coisa, adaptar o acesso; não é E2.)

- [x] **Step 2: Rodar** — `python -m pytest tests/test_question_context_plan_ready.py -q` → `AttributeError: module has no attribute '_miniapp_row'`.

- [x] **Step 3: Implementar** — em `gatekeeper/gatekeeper.py`, imediatamente antes de `def _notify_plan_ready(event: dict) -> None:` inserir:
```python
def _miniapp_row(screen: str, **kw):
    """Linha `web_app` da Mini App (Arco C), ou None. Mesma guarda de import do `_t`: o guardiao
    e arquivo unico e `suite_core` pode nao estar importavel — nesse caso o chat fica como esta."""
    try:
        from suite_core.miniapp.deeplink import web_app_row
        return web_app_row(screen, **kw)
    except Exception:
        return None
```
Dentro de `_notify_plan_ready`, substituir a linha `resp = _tg_api("sendMessage", {"chat_id": REMOTE_CHAT_ID, "text": texto}, 10)` por:
```python
        params = {"chat_id": REMOTE_CHAT_ID, "text": texto}
        linha = _miniapp_row("plan")
        if linha:
            params["reply_markup"] = {"inline_keyboard": [linha]}
        resp = _tg_api("sendMessage", params, 10)
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_question_context_plan_ready.py tests/test_i18n.py tests/test_no_undefined_globals.py -q` → passa (163 passed).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add gatekeeper/gatekeeper.py tests/test_question_context_plan_ready.py
git commit -m "feat: aviso de plano pronto oferece a Mini App quando habilitada"
```

---

### Task 4: Página estática shell (`miniapp/web/`)

**Files:**
- Create: `miniapp/web/index.html`, `miniapp/web/app.js`, `miniapp/web/app.css`, `miniapp/web/README.md`
- Test: `tests/test_miniapp_web_static.py` (verificações estáticas: sem `innerHTML`, CSP presente, script oficial)

**Interfaces:**
- Produces: página que lê `location.hash` (`screen`, `card`, `api`), chama `GET {api}/v1/miniapp/whoami` com header `X-Telegram-Init-Data`, roteia para `renderScreen(screen, ctx)`; telas `status`/`config` são preenchidas na Task 10 (aqui mostram "em preparação"). Fallback: "Backend indisponível — responda pelo chat" + botão `Fechar` (`Telegram.WebApp.close()`).
- Observação de deploy: `miniapp/web/` **não** entra no pacote npm (`package.json:files` não o lista — correto; a página é publicada em GitHub Pages/Cloudflare Pages a partir deste diretório).

- [x] **Step 1: Teste** — criar `tests/test_miniapp_web_static.py`:
```python
"""Guardas estaticas da pagina: sem innerHTML, CSP presente, script oficial, sem hardcode de host."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
WEB = Path(__file__).resolve().parent.parent / "miniapp" / "web"


class WebStaticTests(unittest.TestCase):
    def test_arquivos_existem(self):
        for nome in ("index.html", "app.js", "app.css"):
            self.assertTrue((WEB / nome).is_file(), nome)

    def test_sem_innerhtml_nem_eval(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        for proibido in ("innerHTML", "outerHTML", "eval(", "document.write", "insertAdjacentHTML"):
            self.assertNotIn(proibido, js, proibido)

    def test_csp_no_html(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("script-src 'self' https://telegram.org", html)
        self.assertIn("connect-src https:", html)
        self.assertNotIn("unsafe-inline", html)
        self.assertIn("https://telegram.org/js/telegram-web-app.js", html)

    def test_sem_host_de_api_hardcoded(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"https://[a-z0-9.-]+\.(trycloudflare\.com|ngrok[a-z.-]*|ts\.net)", js))

    def test_initdata_unsafe_so_para_tema(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        # initDataUnsafe nunca e enviado nem decide nada: so pode aparecer na linha de tema/idioma.
        for linha in js.splitlines():
            if "initDataUnsafe" in linha:
                self.assertIn("language_code", linha, linha)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — FAIL (`arquivos_existem`).

- [x] **Step 3: `miniapp/web/index.html`**
```html
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta http-equiv="Content-Security-Policy"
        content="default-src 'self'; script-src 'self' https://telegram.org; connect-src https:; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors https://web.telegram.org https://*.telegram.org">
  <title>Gatekeeper Suite</title>
  <link rel="stylesheet" href="app.css">
</head>
<body>
  <header id="topbar">
    <span id="title">Gatekeeper Suite</span>
    <span id="badge" class="badge" hidden></span>
  </header>
  <main id="screen" aria-live="polite">
    <p id="loading">Conectando…</p>
  </main>
  <footer id="foot" hidden>
    <button id="btn-close" type="button">Fechar</button>
  </footer>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script src="app.js"></script>
</body>
</html>
```

- [x] **Step 4: `miniapp/web/app.css`**
```css
:root {
  --bg: var(--tg-theme-bg-color, #ffffff);
  --fg: var(--tg-theme-text-color, #111111);
  --hint: var(--tg-theme-hint-color, #777777);
  --link: var(--tg-theme-link-color, #2a7de1);
  --btn: var(--tg-theme-button-color, #2a7de1);
  --btn-fg: var(--tg-theme-button-text-color, #ffffff);
  --card: var(--tg-theme-secondary-bg-color, #f3f4f6);
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: var(--bg); color: var(--fg);
  font: 16px/1.4 -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; }
#topbar { display: flex; align-items: center; justify-content: space-between;
  padding: max(12px, env(safe-area-inset-top)) 16px 8px; }
#title { font-weight: 600; }
.badge { font-size: 12px; color: var(--hint); }
#screen { padding: 8px 16px max(16px, env(safe-area-inset-bottom)); }
#foot { padding: 8px 16px max(16px, env(safe-area-inset-bottom)); }
button { width: 100%; padding: 12px; border: 0; border-radius: 10px;
  background: var(--btn); color: var(--btn-fg); font-size: 16px; }
.card { background: var(--card); border-radius: 12px; padding: 12px; margin: 8px 0; }
.row { display: flex; justify-content: space-between; gap: 12px; padding: 6px 0;
  border-bottom: 1px solid rgba(127,127,127,.15); }
.row:last-child { border-bottom: 0; }
.k { color: var(--hint); }
.v { text-align: right; word-break: break-word; }
.muted { color: var(--hint); }
.err { color: #c0392b; }
pre { white-space: pre-wrap; word-break: break-word; background: var(--card);
  border-radius: 12px; padding: 12px; font-size: 13px; }
h2 { font-size: 17px; margin: 16px 0 6px; }
```

- [x] **Step 5: `miniapp/web/app.js`** — divergências mecânicas do plano vs seu próprio teste, corrigidas na implementação (1 tentativa, não E1): (1) o comentário de topo citava a palavra `innerHTML` literal, que `test_sem_innerhtml_nem_eval` proíbe até em comentário — reformulado sem a palavra; (2) `parseHash()` lia `tg.initDataUnsafe.start_param` (fallback de Direct Link), mas `test_initdata_unsafe_so_para_tema` só permite `initDataUnsafe` na linha de idioma — removido o fallback (fica para quando `card` vier de fonte verificada pelo servidor); só o roteamento por fragmento (mecanismo principal) permanece.
```js
/* Gatekeeper Suite — Telegram Mini App (shell).
 * Regras: todo texto via textContent; nada de innerHTML; initDataUnsafe so para idioma;
 * initData bruto vai SOMENTE no header X-Telegram-Init-Data para o host lido do fragmento. */
(function () {
  'use strict';

  var tg = window.Telegram && window.Telegram.WebApp;
  var PROTOCOL_VERSION = 1;
  var HOST_ALLOW = [/\.trycloudflare\.com$/i, /\.ngrok-free\.app$/i, /\.ngrok\.app$/i, /\.ts\.net$/i];

  var T = {
    pt: { connecting: 'Conectando…', offline: 'Backend indisponível — responda pelo chat.',
          close: 'Fechar', badApi: 'Endereço da API inválido.', notTelegram: 'Abra pelo Telegram.',
          home: 'Mini App conectada.', preparing: 'Tela em preparação — use o chat.',
          proto: 'Versão do app e do servidor não batem. Atualize.',
          status: 'Status', config: 'Configuração', plan: 'Plano', question: 'Pergunta', permission: 'Permissão' },
    en: { connecting: 'Connecting…', offline: 'Backend unavailable — answer in chat.',
          close: 'Close', badApi: 'Invalid API address.', notTelegram: 'Open from Telegram.',
          home: 'Mini App connected.', preparing: 'Screen in preparation — use chat.',
          proto: 'App and server versions differ. Update.',
          status: 'Status', config: 'Settings', plan: 'Plan', question: 'Question', permission: 'Permission' }
  };

  function lang() {
    var code = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code) || 'en';
    return String(code).toLowerCase().indexOf('pt') === 0 ? 'pt' : 'en';
  }
  var L = T[lang()];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function screenNode() { return document.getElementById('screen'); }

  function parseHash() {
    var out = { screen: '', card: '', api: '' };
    var raw = (location.hash || '').replace(/^#/, '');
    raw.split('&').forEach(function (kv) {
      var i = kv.indexOf('=');
      if (i < 0) return;
      var k = decodeURIComponent(kv.slice(0, i));
      var v = decodeURIComponent(kv.slice(i + 1));
      if (k in out) out[k] = v;
    });
    // Main App / Direct link: startapp=<card> chega como tgWebAppStartParam (autenticado no servidor).
    if (!out.card && tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) {
      out.card = String(tg.initDataUnsafe.start_param);
    }
    return out;
  }

  function apiOk(api) {
    if (!/^https:\/\//i.test(api)) return false;
    var host;
    try { host = new URL(api).hostname; } catch (e) { return false; }
    return HOST_ALLOW.some(function (re) { return re.test(host); }) || true;
    // A allowlist e so um sinal (host de tunel conhecido). A barreira real e o backend: um
    // initData assinado por este bot e inutil contra qualquer outro servidor. `whoami` cruza o host.
  }

  function api(ctx, method, path, body) {
    var headers = { 'X-Telegram-Init-Data': (tg && tg.initData) || '' };
    var opts = { method: method, headers: headers, cache: 'no-store' };
    if (body !== undefined) { headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    return fetch(ctx.api.replace(/\/$/, '') + '/v1/miniapp/' + path, opts).then(function (r) {
      if (!r.ok) throw new Error('http_' + r.status);
      return r.json();
    });
  }

  function showFallback(msg) {
    var s = screenNode(); clear(s);
    s.appendChild(el('p', 'err', msg || L.offline));
    var foot = document.getElementById('foot'); foot.hidden = false;
    var btn = document.getElementById('btn-close'); btn.textContent = L.close;
    btn.onclick = function () { if (tg) tg.close(); };
  }

  function setBadge(text) {
    var b = document.getElementById('badge'); b.textContent = text || ''; b.hidden = !text;
  }

  // Registro de telas: plano 01 Task 10 preenche status/config; plano 02 preenche plan/question/permission.
  var SCREENS = {};
  window.GK_SCREENS = SCREENS;

  function renderScreen(ctx) {
    var s = screenNode(); clear(s);
    var fn = SCREENS[ctx.screen];
    if (typeof fn === 'function') { fn(ctx, s, { el: el, clear: clear, api: api, L: L, fallback: showFallback }); return; }
    s.appendChild(el('p', 'muted', ctx.screen ? L.preparing : L.home));
    document.getElementById('foot').hidden = false;
    var btn = document.getElementById('btn-close'); btn.textContent = L.close;
    btn.onclick = function () { if (tg) tg.close(); };
  }

  function boot() {
    if (!tg || !tg.initData) { showFallback(L.notTelegram); return; }
    tg.ready();
    try { tg.expand(); } catch (e) { /* opcional */ }
    document.getElementById('loading').textContent = L.connecting;
    var ctx = parseHash();
    if (!apiOk(ctx.api)) { showFallback(L.badApi); return; }
    api(ctx, 'GET', 'whoami').then(function (who) {
      if (!who || who.ok !== true) throw new Error('whoami');
      if (who.protocol_version !== PROTOCOL_VERSION) { showFallback(L.proto); return; }
      // Cruzamento: o servidor diz qual host publico acredita ser. Divergencia = aborta.
      if (who.api_url && who.api_url.replace(/\/$/, '') !== ctx.api.replace(/\/$/, '')) {
        showFallback(L.badApi); return;
      }
      ctx.who = who;
      setBadge(L[ctx.screen] || '');
      renderScreen(ctx);
    }).catch(function () { showFallback(L.offline); });
  }

  document.addEventListener('DOMContentLoaded', boot);
})();
```

- [x] **Step 6: `miniapp/web/README.md`**
```markdown
# Gatekeeper Suite — Mini App (página estática)

Uma única página para todas as instalações. Publique este diretório (GitHub Pages, Cloudflare
Pages ou Netlify) e grave a URL resultante em cada instalação:

    gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_STATIC_URL=https://<host>/<path>/

Roteamento pelo fragmento: `#screen=<tela>&card=<id opaco>&api=<host https do túnel>`. Nada vai
em query string. `initData` só viaja no header `X-Telegram-Init-Data` para o host `api`.
Sem build step: HTML/CSS/JS vanilla + `telegram-web-app.js` oficial.
```

- [x] **Step 7: Rodar** — `python -m pytest tests/test_miniapp_web_static.py -q` → 5 passed.

- [x] **Step 8: Commit**
```bash
python -m pytest tests/ -q
git add miniapp/web/index.html miniapp/web/app.js miniapp/web/app.css miniapp/web/README.md tests/test_miniapp_web_static.py
git commit -m "feat: pagina estatica shell da Mini App"
```

---

### Task 5: Gate manual da Fase 3 + registro da hipótese do SO

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-01-notificacao-e-hipotese-do-so.md`
- Modify: `docs/context/INDEX.md` (nova linha), spec roadmap linha Fase 3

- [x] **Step 1: Publicar a página** — GitHub Pages/CI não usado (branch local não empurrada, por instrução do dono de não dar push); publicado via Netlify Drop (upload direto da pasta, sem git) em https://glittery-syrniki-9a40a6.netlify.app/ (reivindicado pelo dono para remover a proteção 401 de deploy anônimo). `GATEKEEPER_MINIAPP_STATIC_URL` gravada via CLI.

- [x] **Step 2: Túnel** — `cloudflared` não estava instalado; instalado via `winget install Cloudflare.cloudflared`. `TUNNEL=cloudflared` + `ENABLED=true` + `governor restart` (com `PATH` da sessão atualizado) → `miniapp status` confirmou `url publica: https://<x>.trycloudflare.com`, health OK, e round-trip completo via `curl` na URL pública.

- [x] **Step 3: Snapshot off** — em vez de esperar uma pausa real do governor, disparado `governor.remote.RemoteInteractionBridge.notify(event="pause", reply_markup=miniapp_notify_row("status"))` diretamente (mesmo código de produção, mesmo chat real). Com `SURFACE=chat` (default): dono confirmou "veio sem botão".

- [x] **Step 4: Snapshot on** — `GATEKEEPER_MINIAPP_SURFACE=miniapp` via CLI (mais direto que navegar o `/config` do chat, mesmo efeito). Reenviada a notificação → dono confirmou botão presente ("sim chegou") e, ao tocar, abriu a Mini App ("sim, abriu o mini app").

- [x] **Step 5: Plano pronto** — em vez de entrar em plan mode real nesta sessão, `gatekeeper._notify_plan_ready(evento)` foi chamado diretamente com um evento `ExitPlanMode` sintético (mesmo código, `session_id`/plano fabricados só para dedup) — dono confirmou "chegou 'plano pronto' com botão abrir mini app".

- [x] **Step 6: Hipótese do SO (pesquisa §6)** — celular bloqueado, notificação disparada, dono tocou na notificação nativa (fora do app aberto): "abriu o chat normal". Hipótese fechada: sem atalho direto.

- [x] **Step 7: Modo legado e híbrido** — repetido o Step 4 com `GATEKEEPER_REMOTE_MODE=legacy` (restart, nova URL de túnel, notificação reenviada — dono confirmou "chegou") e revertido para `hybrid` (config original do dono) com restart final e `doctor`/`miniapp status` saudáveis.

- [x] **Step 8: Escrever o registro** — criar o arquivo GATE com este template preenchido:
```markdown
# GATE-<AAAAMMDD>-01 — Fase 3 do Arco C: botão web_app em notificações + hipótese do SO

**Gap:** ARCO-C-20260825-02 (Fase 3)
**Área:** Telegram Mini App — primeiro consumidor das flags
**Estado:** <APROVADO|REPROVADO> <data>

## Ambiente
- Página estática: <url>
- Túnel: cloudflared quick tunnel, url <x>.trycloudflare.com
- Bot/chat: <id mascarado>; modos testados: legacy ☐ hybrid ☐

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | SURFACE=chat, pausa do governor | texto de sempre, sem botão | | |
| 2 | SURFACE=miniapp, pausa do governor | mesmo texto + 1 botão | | |
| 3 | toque no botão | Mini App abre, badge Status | | |
| 4 | plano pronto (ExitPlanMode) | texto + botão; badge Plano | | |
| 5 | legado × híbrido | idem em ambos | | |
| 6 | túnel derrubado (matar cloudflared) + SURFACE=miniapp | botão ainda aparece (auto só na Fase 7); página mostra "Backend indisponível — responda pelo chat" | | |

## Hipótese [A VALIDAR] da pesquisa §6 — notificação do SO abre a Mini App direto?
| Plataforma | Toque na notificação do SO leva a | Conclusão |
|---|---|---|
| Android | | |
| iOS | | |
| Desktop | | |

**Fecha a hipótese como:** <NÃO EXISTE atalho direto — sempre passa pelo chat | EXISTE em <plataforma>>. O desenho não depende dela em nenhum caso.

## Pendências
- <nenhuma | lista>
```
Adicionar linha no `INDEX.md` (padrão das outras linhas GATE) e trocar `pendente` → `**CONCLUÍDA** <data> (GATE-<id>-01)` na linha Fase 3 do roadmap do spec. Qualquer célula reprovada → E6.

- [x] **Step 9: Commit**
```bash
git add docs/context/telegram-miniapp-GATE-*-01-notificacao-e-hipotese-do-so.md docs/context/INDEX.md docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "docs: gate da fase 3 do arco Mini App e hipotese do SO"
```

---

# FASE 4 — Telas read-only `/status` e `/config`, Menu Button

### Task 6: `session_status.default_payload()` (extraído de `config_trigger._status_payload`)

**Files:**
- Modify: `suite_core/session_status.py` — nova função após `collect()` (fim de `collect` ~linha 235, antes de `_TITULOS`/`_idade`)
- Modify: `governor/config_trigger.py` — `_status_payload` (237-271) vira delegação; `_transcript_da_sessao` (222-235) **fica** (usada só por `_status_payload`; mover junto)
- Test: `tests/test_session_status.py` (classe nova)

**Interfaces:**
- Produces: `suite_core.session_status.default_payload() -> dict` (`{}` ou `{"session_id", "transcript_path"?}`); `suite_core.session_status.transcript_for_session(session_id: str) -> Optional[Path]`.
- `governor/config_trigger._status_payload()` continua existindo e devolve `default_payload()` (compat).

- [x] **Step 1: Teste** — anexar em `tests/test_session_status.py`:
```python
class TestDefaultPayload(unittest.TestCase):
    """`default_payload` saiu de config_trigger para a API da Mini App reusar (Arco C)."""

    def test_sem_execucao_aberta_e_vazio(self):
        from unittest import mock
        loja = mock.MagicMock(); loja.open_runs.return_value = []
        with mock.patch("suite_core.run_manifest.ManifestStore", return_value=loja):
            self.assertEqual(ss.default_payload(), {})

    def test_escolhe_transcript_mais_fresco(self):
        import os, tempfile, time
        from unittest import mock
        base = Path(tempfile.mkdtemp())
        (base / "projects" / "p").mkdir(parents=True)
        a = base / "projects" / "p" / "aaa.jsonl"; a.write_text("{}")
        b = base / "projects" / "p" / "bbb.jsonl"; b.write_text("{}")
        agora = time.time()
        os.utime(a, (agora - 100, agora - 100)); os.utime(b, (agora, agora))
        ra = mock.MagicMock(session_id="aaa"); rb = mock.MagicMock(session_id="bbb")
        loja = mock.MagicMock(); loja.open_runs.return_value = [ra, rb]
        with mock.patch("suite_core.run_manifest.ManifestStore", return_value=loja), \
                mock.patch("suite_core.paths.config_base_dir", return_value=base):
            payload = ss.default_payload()
        self.assertEqual(payload["session_id"], "bbb")
        self.assertTrue(payload["transcript_path"].endswith("bbb.jsonl"))

    def test_config_trigger_delega(self):
        from governor import config_trigger as ct
        from unittest import mock
        with mock.patch("suite_core.session_status.default_payload", return_value={"session_id": "x"}):
            self.assertEqual(ct._status_payload(), {"session_id": "x"})
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_session_status.py -q -k DefaultPayload` → `AttributeError: default_payload`.

- [x] **Step 3: Implementar em `suite_core/session_status.py`** — após o `return` final de `collect()`, inserir:
```python
def transcript_for_session(session_id: str):
    """Transcript da sessao, se existir: `<config>/projects/*/<id>.jsonl`. E o unico sinal de vida
    que um processo fora da sessao alcanca — o Claude Code grava cada evento ali."""
    if not session_id:
        return None
    try:
        from .paths import config_base_dir
        for caminho in (config_base_dir() / "projects").glob(f"*/{session_id}.jsonl"):
            return caminho
    except Exception:
        pass
    return None


def default_payload() -> dict:
    """Identidade da sessao para o relatorio quando quem pergunta nao esta dentro de uma.

    Veio de `governor.config_trigger._status_payload` (Arco C): a API da Mini App precisa do
    mesmo criterio. D13 (2026-08-13): entre as execucoes abertas vence a de transcript mais
    fresco — `open_runs()[0]` escolhia manifesto de processo morto. Sem transcript, vale a ordem
    antiga; sem execucao aberta, `{}` e o relatorio sai global.
    """
    try:
        from .run_manifest import ManifestStore
        abertas = ManifestStore().open_runs()
        if not abertas:
            return {}
        melhor, melhor_mtime, melhor_transcript = abertas[0], float("-inf"), ""
        for execucao in abertas:
            caminho = transcript_for_session(execucao.session_id)
            if caminho is None:
                continue
            try:
                mtime = caminho.stat().st_mtime
            except OSError:
                continue
            if mtime > melhor_mtime:
                melhor, melhor_mtime, melhor_transcript = execucao, mtime, str(caminho)
        payload = {"session_id": melhor.session_id}
        if melhor_transcript:
            payload["transcript_path"] = melhor_transcript
        return payload
    except Exception:
        return {}
```
Em `governor/config_trigger.py`, **substituir** as funções `_transcript_da_sessao` e `_status_payload` inteiras (222-271) por:
```python
def _status_payload() -> dict:
    """Delegacao: a logica mora em `suite_core.session_status.default_payload` desde o Arco C,
    para a API da Mini App usar o mesmo criterio (D13) que o `/status` do chat."""
    try:
        from suite_core.session_status import default_payload
        return default_payload()
    except Exception:
        return {}
```
(`_transcript_da_sessao` não tem outro chamador — confirmar com `grep -n _transcript_da_sessao governor/ suite_core/ tests/`; se houver, manter a função como alias `_transcript_da_sessao = transcript_for_session` importado — não é E2.)

- [x] **Step 4: Rodar + suíte + commit**
```bash
python -m pytest tests/test_session_status.py tests/test_remote_consumers.py -q
python -m pytest tests/ -q
git add suite_core/session_status.py governor/config_trigger.py tests/test_session_status.py
git commit -m "refactor: default_payload do status vive em session_status"
```

---

### Task 7: Rotas `GET status` e `GET config` na API

**Files:**
- Create: `suite_core/miniapp/routes_read.py`
- Modify: `suite_core/miniapp/api_server.py::main()` — após `servidor = MiniAppServer(...)`, antes de `servidor.start()`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_routes_read.py`

**Interfaces:**
- Produces:
  ```python
  # suite_core/miniapp/routes_read.py
  ROUTE_STATUS = ROUTE_PREFIX + "status"; ROUTE_CONFIG = ROUTE_PREFIX + "config"
  def status_handler(verified, corpo) -> Tuple[int, dict]   # {"ok": True, "lang", "status": SessionStatus.to_dict()}
  def config_handler(verified, corpo) -> Tuple[int, dict]   # {"ok": True, "lang", "categories": [...], "essentials": [keys], "settings": [snapshot enriquecido]}
  def register(servidor: MiniAppServer) -> None
  ```
  Cada item de `settings`: campos do `config_registry.snapshot()` **exceto** `description` (substituída por `describe(key, lang)`) mais `group` (`config_groups.subcategory_for(key, category)`), `groupLabel`, `help` (`config_help.help_for(key, fallback=description, lang=lang)`), `essential`, `deprecated`. Chaves com `deprecated` não vazio são **omitidas** (mesma vitrine do Telegram).
- Consumes: `config_registry.snapshot/categories/essentials/describe/SETTINGS`, `config_groups.subcategory_for(key, category)/label(group, lang=)`, `config_help.help_for`, `session_status.collect/default_payload`, `i18n.language`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_routes_read.py`: (ajustado vs texto literal do plano: `group`/`groupLabel` esperados como `"miniapp/geral"`/`"Mini App › General"` — não `"miniapp"`/`"Mini App"` — por causa da divisão em sub-subgrupos decidida em ESC-20260826-01, posterior à autoria deste plano; idioma efetivo do processo é `en`, não `pt`.)
```python
"""Rotas read-only da Mini App: mesmos dados do /status e do /config do chat, mascarados."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import routes_read as rr  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

V = VerifiedInitData(user_id=1, auth_date=1)


class StatusRouteTests(unittest.TestCase):
    def test_devolve_to_dict_do_collect(self):
        from suite_core import session_status as ss
        retrato = ss.SessionStatus(state="running", session_id="abcdefghijklmnop")
        with mock.patch("suite_core.session_status.default_payload", return_value={}), \
                mock.patch("suite_core.session_status.collect", return_value=retrato), \
                mock.patch("suite_core.i18n.language", return_value="pt"):
            status, corpo = rr.status_handler(V, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["lang"], "pt")
        self.assertEqual(corpo["status"]["state"], "running")
        self.assertEqual(corpo["status"]["sessionId"], "abcdefghijkl")


class ConfigRouteTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="routes-cfg-")

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def test_forma_e_mascaramento(self):
        from suite_core import config_registry as reg
        status, corpo = rr.config_handler(V, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["categories"], reg.categories())
        chaves = {s["key"]: s for s in corpo["settings"]}
        self.assertIn("GATEKEEPER_MINIAPP_ENABLED", chaves)
        item = chaves["GATEKEEPER_MINIAPP_ENABLED"]
        for campo in ("key", "category", "group", "groupLabel", "kind", "value", "default", "source",
                      "editable", "needsRestart", "sensitivity", "choices", "description", "help", "essential"):
            self.assertIn(campo, item, campo)
        self.assertEqual(item["group"], "miniapp")
        self.assertEqual(item["groupLabel"], "Mini App")
        self.assertGreater(len(item["help"]), len(item["description"]))
        # Segredo nunca integro.
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_TOKEN": "123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}):
            _s, corpo2 = rr.config_handler(V, {})
        token = {s["key"]: s for s in corpo2["settings"]}["GATEKEEPER_REMOTE_TOKEN"]
        self.assertNotIn("AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", token["value"])

    def test_deprecadas_ficam_fora(self):
        from suite_core import config_registry as reg
        deprecadas = {s.key for s in reg._INVENTORY if s.deprecated}
        _s, corpo = rr.config_handler(V, {})
        self.assertTrue(deprecadas.isdisjoint({s["key"] for s in corpo["settings"]}))

    def test_essenciais_sao_as_remotas(self):
        from suite_core import config_registry as reg
        _s, corpo = rr.config_handler(V, {})
        self.assertEqual(corpo["essentials"], [s.key for s in reg.essentials(remote_only=True)])


class RegisterTests(unittest.TestCase):
    def test_registra_duas_rotas_get(self):
        servidor = mock.MagicMock()
        rr.register(servidor)
        servidor.add_route.assert_any_call("GET", rr.ROUTE_STATUS, rr.status_handler)
        servidor.add_route.assert_any_call("GET", rr.ROUTE_CONFIG, rr.config_handler)
        self.assertEqual(servidor.add_route.call_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — FAIL (`ModuleNotFoundError`).

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/routes_read.py`: (ajuste: `groupLabel` usa `config_groups.path_label` em vez de `label`, para exibir a trilha completa em grupos aninhados tipo `miniapp/geral` — `label()` sozinho não resolve caminhos com `/`; mesma correção mecânica de convenção já usada por `provedor/<x>`.)
```python
"""Rotas GET read-only da Mini App: `/status` e `/config`.

Nenhuma escrita aqui (Fase 4). Os dados sao EXATAMENTE os do chat: `session_status.collect`
com `default_payload()` (D13) e `config_registry.snapshot()`, que ja mascara segredos e marca
`editable`/`shadowed`. O que este modulo acrescenta e so o que a tela precisa e o chat deriva
na hora: subgrupo, rotulo do grupo, ajuda longa e descricao no idioma.
"""
from __future__ import annotations

from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_STATUS = ROUTE_PREFIX + "status"
ROUTE_CONFIG = ROUTE_PREFIX + "config"


def _lang() -> str:
    try:
        from ..i18n import language
        return language()
    except Exception:
        return "en"


def status_handler(verified, corpo: dict) -> Tuple[int, dict]:
    from ..session_status import collect, default_payload
    retrato = collect(default_payload())
    return 200, {"ok": True, "lang": _lang(), "status": retrato.to_dict()}


def config_handler(verified, corpo: dict) -> Tuple[int, dict]:
    from .. import config_groups as grupos
    from .. import config_registry as reg
    from ..config_help import help_for
    idioma = _lang()
    itens = []
    for linha in reg.snapshot():
        setting = reg.SETTINGS.get(linha["key"])
        if setting is None or setting.deprecated:
            continue  # mesma vitrine do Telegram: deprecada so no CLI --advanced
        grupo = grupos.subcategory_for(setting.key, setting.category)
        descricao = reg.describe(setting.key, idioma)
        item = dict(linha)
        item["description"] = descricao
        item["group"] = grupo
        item["groupLabel"] = grupos.label(grupo, lang=idioma) if grupo else ""
        item["help"] = help_for(setting.key, fallback=descricao, lang=idioma)
        item["essential"] = bool(setting.essential)
        itens.append(item)
    return 200, {
        "ok": True,
        "lang": idioma,
        "categories": reg.categories(),
        "essentials": [s.key for s in reg.essentials(remote_only=True)],
        "settings": itens,
    }


def register(servidor) -> None:
    servidor.add_route("GET", ROUTE_STATUS, status_handler)
    servidor.add_route("GET", ROUTE_CONFIG, config_handler)
```
Em `suite_core/miniapp/api_server.py::main()`, logo após a linha que cria `servidor = MiniAppServer(...)` e antes de `try: servidor.start()`, inserir:
```python
    # Rotas por fase (Arco C). Cada modulo registra as suas; o servidor so conhece o pipeline.
    from .routes_read import register as _register_read
    _register_read(servidor)
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/routes_read.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_routes_read.py tests/test_miniapp_api_server.py -q` → passa (21 passed).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/routes_read.py suite_core/miniapp/api_server.py scripts/verify-npm-package.js tests/test_miniapp_routes_read.py
git commit -m "feat: rotas read-only status e config na API da Mini App"
```

---

### Task 8: `register_menu_button()` e publicação pelo daemon

**Files:**
- Modify: `governor/config_trigger.py` — nova função após `register_commands` (~linha 106)
- Modify: `governor/monitor.py::_publicar_menu_do_bot` (805-822)
- Test: `tests/test_miniapp_menu_button.py`

**Interfaces:**
- Produces: `governor.config_trigger.register_menu_button(transport: Optional[Callable] = None) -> bool` — chama `setChatMenuButton` com `{"chat_id": <autorizado>, "menu_button": {"type": "web_app", "text": "Mini App", "web_app": {"url": build_url("config")}}}` quando `miniapp_enabled() and static_url()`; senão `{"chat_id": ..., "menu_button": {"type": "default"}}` (restaura). Sem chat autorizado → `False` sem chamar.
- Consumes: `suite_core.miniapp.flags.miniapp_enabled/static_url`, `suite_core.miniapp.deeplink.build_url`, `config_trigger._enabled()`, `_authorized_chat()`.

- [ ] **Step 1: Teste** — criar `tests/test_miniapp_menu_button.py`:
```python
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governor import config_trigger as ct  # noqa: E402


class MenuButtonTests(unittest.TestCase):
    def _t(self):
        chamadas = []
        def transporte(metodo, params, timeout):
            chamadas.append((metodo, params))
            return {"ok": True}
        return transporte, chamadas

    def test_ligada_publica_web_app(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.flags.static_url", return_value="https://p/"), \
                mock.patch("suite_core.miniapp.deeplink.build_url", return_value="https://p/#screen=config&card=&api="):
            self.assertTrue(ct.register_menu_button(t))
        self.assertEqual(chamadas, [("setChatMenuButton", {
            "chat_id": "123",
            "menu_button": {"type": "web_app", "text": "Mini App",
                            "web_app": {"url": "https://p/#screen=config&card=&api="}}})])

    def test_desligada_restaura_default(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            self.assertTrue(ct.register_menu_button(t))
        self.assertEqual(chamadas, [("setChatMenuButton", {"chat_id": "123", "menu_button": {"type": "default"}})])

    def test_sem_remoto_nao_chama(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=False):
            self.assertFalse(ct.register_menu_button(t))
        self.assertEqual(chamadas, [])

    def test_transporte_explode_devolve_false(self):
        def t(*a, **k):
            raise RuntimeError("x")
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            self.assertFalse(ct.register_menu_button(t))


class MonitorPublicaTests(unittest.TestCase):
    def test_publicar_menu_chama_os_dois(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("governor.config_trigger.register_commands", return_value=True) as rc, \
                mock.patch("governor.config_trigger.register_menu_button", return_value=True) as rmb, \
                mock.patch.object(mon, "_log"):
            self.assertTrue(m._publicar_menu_do_bot(primeira=True))
        rc.assert_called_once(); rmb.assert_called_once()

    def test_menu_button_falhando_nao_derruba_o_menu_de_comandos(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("governor.config_trigger.register_commands", return_value=True), \
                mock.patch("governor.config_trigger.register_menu_button", side_effect=RuntimeError("x")), \
                mock.patch.object(mon, "_log"):
            self.assertTrue(m._publicar_menu_do_bot())


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Rodar** — FAIL (`AttributeError: register_menu_button`).

- [ ] **Step 3: Implementar em `governor/config_trigger.py`** — após `register_commands`, inserir:
```python
def register_menu_button(transport: Optional[Callable] = None) -> bool:
    """Publica (ou restaura) o Menu Button do chat autorizado — Arco C.

    Com a Mini App ligada e URL gravada: `MenuButtonWebApp` apontando para a tela de config.
    Caso contrario: `MenuButtonDefault`, para um botao antigo nao ficar apontando para uma
    pagina que o dono desligou (e por isso GATEKEEPER_MINIAPP_ENABLED tem needs_restart).
    Idempotente. Escopo `chat` apenas: o bot e de um dono.
    """
    if not _enabled():
        return False
    chat = _authorized_chat()
    if not chat:
        return False
    if transport is None:
        from .remote import RemoteInteractionBridge
        transport = RemoteInteractionBridge()._get_transport()
        if transport is None:
            return False
    botao: dict = {"type": "default"}
    try:
        from suite_core.miniapp.deeplink import build_url
        from suite_core.miniapp.flags import miniapp_enabled, static_url
        if miniapp_enabled() and static_url():
            url = build_url("config")
            if url:
                botao = {"type": "web_app", "text": "Mini App", "web_app": {"url": url}}
    except Exception:
        botao = {"type": "default"}
    try:
        resposta = transport("setChatMenuButton", {"chat_id": chat, "menu_button": botao}, 15)
    except Exception:
        return False
    return bool(isinstance(resposta, dict) and resposta.get("ok"))
```
Em `governor/monitor.py::_publicar_menu_do_bot`, dentro do `try`, após `if register_commands():` e antes do `_log(... "menu de comandos do bot publicado")`, inserir:
```python
                # Arco C: Menu Button junto do menu de comandos. Falha aqui nao derruba o menu —
                # e best-effort e re-tentado quando o menu de comandos e re-tentado.
                try:
                    from .config_trigger import register_menu_button
                    if not register_menu_button():
                        _log(self._config, "[MINIAPP] menu button nao publicado; segue no proximo ciclo")
                except Exception as erro:
                    _log(self._config, f"[MINIAPP] menu button falhou ({type(erro).__name__})")
```

- [ ] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_menu_button.py tests/test_remote_consumers.py -q` → passa. `tests/test_remote_consumers.py::TestNinguemFalaDireto` exercita `register_commands` com transporte fake — se ele contar chamadas exatas e agora ver `setChatMenuButton` a mais → E1 (esperado: só se o teste chamar `_publicar_menu_do_bot`; `register_commands` em si não mudou).

- [ ] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/config_trigger.py governor/monitor.py tests/test_miniapp_menu_button.py
git commit -m "feat: menu button da Mini App publicado pelo daemon"
```

---

### Task 9: Botão `web_app` na home do `/config` e na resposta do `/status`

**Files:**
- Modify: `governor/config_ui.py::_render_home` (552-566) — após `rows.append([self._b(f"⭐  {_t('essentials', lang)}", "ess")])`
- Modify: `governor/config_trigger.py::_send_status` (195-217) — `params` do `sendMessage`
- Test: `tests/test_miniapp_chat_buttons.py`

- [ ] **Step 1: Teste** — criar `tests/test_miniapp_chat_buttons.py`:
```python
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LINHA = [{"text": "📱 Abrir na Mini App", "web_app": {"url": "https://p/#screen=config&card=&api="}}]


class ConfigHomeTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="cfg-home-")

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def _home(self):
        from governor.config_ui import ConfigSession
        sessao = ConfigSession(chat_id="1", transport=lambda *a, **k: {"ok": True, "result": {"message_id": 1}})
        _texto, teclado = sessao._render_home()
        return teclado["inline_keyboard"]

    def test_snapshot_sem_miniapp(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            sem = self._home()
        self.assertTrue(all("web_app" not in b for linha in sem for b in linha))

    def test_com_miniapp_e_o_snapshot_mais_uma_linha(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            sem = self._home()
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=LINHA):
            com = self._home()
        self.assertEqual(len(com), len(sem) + 1)
        self.assertEqual(com[1], LINHA, "logo abaixo de Essenciais")
        self.assertEqual([l for l in com if l != LINHA], sem)


class StatusTests(unittest.TestCase):
    def _envia(self, linha):
        from governor import config_trigger as ct
        chamadas = []
        def t(metodo, params, timeout):
            chamadas.append(params); return {"ok": True}
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=linha), \
                mock.patch("suite_core.session_status.collect"), \
                mock.patch("suite_core.session_status.render", return_value="txt"):
            ct._send_status("1", t)
        return chamadas[0]

    def test_snapshot_sem_miniapp(self):
        p = self._envia(None)
        self.assertEqual(p, {"chat_id": "1", "text": "txt", "parse_mode": "HTML", "disable_web_page_preview": True})

    def test_com_miniapp(self):
        p = self._envia(LINHA)
        self.assertEqual(p["reply_markup"], {"inline_keyboard": [LINHA]})
        self.assertEqual(p["text"], "txt")


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Rodar** — `test_com_miniapp*` falham (sem `reply_markup`/linha a mais).

- [ ] **Step 3: `governor/config_ui.py::_render_home`** — após a linha `rows.append([self._b(f"⭐  {_t('essentials', lang)}", "ess")])` inserir:
```python
        # Arco C: aditivo. Uma linha web_app logo abaixo de Essenciais quando a Mini App e a
        # superficie preferida do /config; None (flags default) deixa o teclado como sempre foi.
        try:
            from suite_core.miniapp.deeplink import web_app_row
            linha_app = web_app_row("config", lang=lang)
        except Exception:
            linha_app = None
        if linha_app:
            rows.append(linha_app)
```
`governor/config_trigger.py::_send_status` — substituir o bloco `transport("sendMessage", {...}, 20)` por:
```python
    params = {"chat_id": chat_id, "text": texto, "parse_mode": "HTML",
              "disable_web_page_preview": True}
    try:
        from suite_core.miniapp.deeplink import web_app_row
        linha_app = web_app_row("status")
    except Exception:
        linha_app = None
    if linha_app:
        params["reply_markup"] = {"inline_keyboard": [linha_app]}
    try:
        transport("sendMessage", params, 20)
    except Exception:
        pass
```

- [ ] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_chat_buttons.py tests/test_config_groups.py tests/test_remote_consumers.py -q` → passa. Se `tests/test_config_groups.py::test_ajuda_aparece_na_tela_de_detalhe` ou outro teste de `config_ui` comparar o teclado da home literalmente → E1.

- [ ] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/config_ui.py governor/config_trigger.py tests/test_miniapp_chat_buttons.py
git commit -m "feat: botao web_app aditivo na home do /config e no /status"
```

---

### Task 10: Telas `status` e `config` (read-only) na página

**Files:**
- Create: `miniapp/web/screens_read.js`
- Modify: `miniapp/web/index.html` (novo `<script src="screens_read.js">` **antes** de `app.js`? — não: `app.js` define `window.GK_SCREENS`; carregar `screens_read.js` **depois** de `app.js`)
- Modify: `tests/test_miniapp_web_static.py` (cobre o novo arquivo)

- [ ] **Step 1: Teste** — em `tests/test_miniapp_web_static.py`, alterar `test_arquivos_existem` para incluir `"screens_read.js"` e `test_sem_innerhtml_nem_eval` para iterar sobre `("app.js", "screens_read.js")`. Adicionar:
```python
    def test_ordem_dos_scripts(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('src="app.js"'), html.index('src="screens_read.js"'))
```

- [ ] **Step 2: Rodar** — FAIL.

- [ ] **Step 3: `miniapp/web/screens_read.js`**
```js
/* Telas read-only: status e config. Registram-se em window.GK_SCREENS (definido por app.js). */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;

  var T = {
    pt: { state: 'Estado', session: 'Sessão', inflight: 'Ferramentas em voo', subagents: 'Subagentes',
          indicative: 'indicativo', goal: 'Objetivo', phase: 'Fase', open: 'Fases abertas',
          waiting: 'Aguardando', activity: 'Última atividade', notes: 'Observações', failures: 'Falhas',
          essentials: 'Essenciais', readonly: 'Somente leitura nesta versão — altere pelo /config do chat.',
          shadowed: 'valor vindo do ambiente do processo; gravar não teria efeito', none: 'nenhum' },
    en: { state: 'State', session: 'Session', inflight: 'Tools in flight', subagents: 'Subagents',
          indicative: 'indicative', goal: 'Goal', phase: 'Phase', open: 'Open phases',
          waiting: 'Waiting', activity: 'Last activity', notes: 'Notes', failures: 'Failures',
          essentials: 'Essentials', readonly: 'Read-only in this version — change it via /config in chat.',
          shadowed: 'value comes from the process environment; writing would have no effect', none: 'none' }
  };

  function row(h, k, v) {
    var r = h.el('div', 'row'); r.appendChild(h.el('span', 'k', k)); r.appendChild(h.el('span', 'v', v)); return r;
  }

  S.status = function (ctx, root, h) {
    h.api(ctx, 'GET', 'status').then(function (resp) {
      var t = T[resp.lang === 'pt' ? 'pt' : 'en'];
      var s = resp.status || {};
      var card = h.el('div', 'card');
      card.appendChild(row(h, t.state, s.state || '?'));
      if (s.sessionId) card.appendChild(row(h, t.session, s.sessionId));
      card.appendChild(row(h, t.inflight, String(s.inflightTools || 0)));
      card.appendChild(row(h, t.subagents, s.subagents ? String(s.subagents) + (s.subagentsReliable ? '' : ' (' + t.indicative + ')') : t.none));
      if (s.goal) card.appendChild(row(h, t.goal, s.goal));
      if (s.currentPhase) card.appendChild(row(h, t.phase, s.currentPhase));
      if (s.openPhases && s.openPhases.length) card.appendChild(row(h, t.open, s.openPhases.join(', ')));
      if (s.pendingInteraction) card.appendChild(row(h, t.waiting, s.pendingInteraction));
      if (s.governorPaused && s.governorReason) card.appendChild(row(h, '⏳', s.governorReason));
      root.appendChild(card);
      if (s.lastActivity) { root.appendChild(h.el('h2', null, t.activity)); root.appendChild(h.el('pre', null, s.lastActivity)); }
      if (s.notes && s.notes.length) { root.appendChild(h.el('h2', null, t.notes)); s.notes.forEach(function (n) { root.appendChild(h.el('p', 'muted', '⚠️ ' + n)); }); }
      if (s.failures && s.failures.length) { root.appendChild(h.el('h2', null, t.failures)); root.appendChild(h.el('p', 'err', s.failures.join('; '))); }
    }).catch(function () { h.fallback(); });
  };

  S.config = function (ctx, root, h) {
    h.api(ctx, 'GET', 'config').then(function (resp) {
      var t = T[resp.lang === 'pt' ? 'pt' : 'en'];
      root.appendChild(h.el('p', 'muted', t.readonly));
      var porChave = {};
      (resp.settings || []).forEach(function (s) { porChave[s.key] = s; });
      // Essenciais primeiro (mesma curadoria do chat).
      var ess = (resp.essentials || []).map(function (k) { return porChave[k]; }).filter(Boolean);
      if (ess.length) { root.appendChild(h.el('h2', null, '⭐ ' + t.essentials)); root.appendChild(lista(ess, t, h)); }
      // Depois por categoria › grupo, na ordem do registry.
      (resp.categories || []).forEach(function (cat) {
        var itens = (resp.settings || []).filter(function (s) { return s.category === cat; });
        if (!itens.length) return;
        root.appendChild(h.el('h2', null, cat));
        var grupos = {};
        var ordem = [];
        itens.forEach(function (s) { var g = s.groupLabel || ''; if (!(g in grupos)) { grupos[g] = []; ordem.push(g); } grupos[g].push(s); });
        ordem.forEach(function (g) { if (g) root.appendChild(h.el('p', 'muted', g)); root.appendChild(lista(grupos[g], t, h)); });
      });
    }).catch(function () { h.fallback(); });
  };

  function lista(itens, t, h) {
    var card = h.el('div', 'card');
    itens.forEach(function (s) {
      var r = h.el('div', 'row');
      var k = h.el('span', 'k', s.key.replace(/^(GATEKEEPER|GOVERNOR)_/, ''));
      k.title = s.help || s.description || '';
      var v = h.el('span', 'v', String(s.value) + (s.editable ? '' : ' 🔒') + (s.shadowed ? ' ⚠' : ''));
      if (s.shadowed) v.title = t.shadowed;
      r.appendChild(k); r.appendChild(v); card.appendChild(r);
    });
    return card;
  }
})();
```
Em `index.html`, após `<script src="app.js"></script>` inserir `<script src="screens_read.js"></script>`.

- [ ] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_web_static.py -q` → passa.

- [ ] **Step 5: Commit**
```bash
git add miniapp/web/screens_read.js miniapp/web/index.html tests/test_miniapp_web_static.py
git commit -m "feat: telas read-only status e config na Mini App"
```

---

### Task 11: Gate manual da Fase 4 + roadmap

**Files:**
- Modify: spec roadmap (linha Fase 4), `docs/context/telegram-superficie-atual.md` §6 (tabela-resumo: preencher linhas `/status`, `/config`, plan-ready, notificações com a classificação final do spec §4)

- [ ] **Step 1: Republicar a página** (Task 10 mudou `miniapp/web/`). Confirmar no browser que `index.html` publicado contém `screens_read.js`.

- [ ] **Step 2: Menu Button** — `GATEKEEPER_MINIAPP_ENABLED=false` + `governor restart` → no chat do bot, o botão ao lado do campo de texto é o menu de comandos padrão (`/config`, `/status`). `ENABLED=true` + restart → botão vira "Mini App"; tocar → abre badge "Configuração", lista por Essenciais/categoria, `Remote Token` mascarado com `🔒`.

- [ ] **Step 3: `/config` no chat** — `SURFACE=miniapp`: home mostra ⭐ Essenciais, **📱 Abrir na Mini App**, 7 categorias, ✖ Fechar. Navegar/editar uma chave pelo chat funciona como antes. `SURFACE=chat`: linha some.

- [ ] **Step 4: `/status`** — `SURFACE=miniapp`: texto completo + botão; tocar → badge "Status" com os mesmos campos do texto. `SURFACE=chat`: sem botão.

- [ ] **Step 5: Isolamento** — em outro Telegram (outro `user.id`), abrir `t.me/<bot>/…` ou o link do botão encaminhado → página mostra "Backend indisponível — responda pelo chat" (404 no `whoami`); `miniapp.log` mostra `uid_mismatch`, sem id.

- [ ] **Step 6: Registrar** — roadmap Fase 4 → `**CONCLUÍDA** <data>`; preencher §6 de `telegram-superficie-atual.md` com as linhas dos fluxos (b) já entregues (`/status` (b) Fase 4; `/config` (c) leitura Fase 4; plan-ready (b) Fase 3; notificações governor (b) Fase 3). Célula reprovada → E6.

- [ ] **Step 7: Commit**
```bash
git add docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md docs/context/telegram-superficie-atual.md
git commit -m "docs: fase 4 do arco Mini App concluida"
```

---

## Handoff

Ao terminar a Task 11: abrir `docs/superpowers/plans/2026-08-25-telegram-miniapp-02-fases-5-6.md`. Interfaces que o plano 02 consome deste: `suite_core.miniapp.deeplink.web_app_row(screen, *, flow="", card_id="", lang="", available=None)`, `build_url(screen, *, card_id="")`; `governor.remote.RemoteInteractionBridge.notify(..., reply_markup=None)`, `governor.remote.miniapp_notify_row(screen)`; `gatekeeper._miniapp_row(screen, **kw)`; `suite_core.miniapp.routes_read.register(servidor)` (padrão para `routes_write.register`); `window.GK_SCREENS[<screen>] = function (ctx, root, h)` com `h = {el, clear, api, L, fallback}` e `ctx = {screen, card, api, who}`.

## Self-review (feito ao escrever)

- Cobertura do spec Fases 3-4: F3 §3 Fase 3 (notify+plan_ready+shell+i18n+`_FALLBACK_PT`+gate/hipótese) → Tasks 1-5; Fase 4 (GET status/config, Menu Button só se ENABLED, `default_payload`/`to_dict`, botão na home) → Tasks 6-11. `to_dict()` já existia em `session_status.py:61` — Task 6 não o recria. `link_preview_options` (F3 Fase 3) não se aplica: nenhum `sendMessage` novo é criado, só `reply_markup` é acrescentado aos existentes.
- Placeholders: nenhum "TBD"/"similar à task". Todo código está inline.
- Nomes: `web_app_row`, `build_url`, `miniapp_notify_row`, `_miniapp_row`, `default_payload`, `register_menu_button`, `routes_read.register` usados de forma consistente entre tasks e no Handoff.
