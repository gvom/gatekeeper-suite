# Telegram Mini App Híbrida — Plano 02: Fases 5 e 6 (leitura do plano, Decision Inbox, escritas)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fazer a Mini App **ler** o plano integral (Fase 5) e, pela primeira vez, **escrever** — toggles de `/config` (6a), formulário de pergunta (6b), decisão do plano (6c) e permissão remota (6d, decisão do dono C1) — sem que o chat perca nada e com uma única decisão vencedora por pedido.

**Architecture:** As respostas da Mini App nunca decidem nada sozinhas: a API grava num **Decision Inbox** (um JSON por card, CAS `open→answered→consumed`) e o **laço de espera já existente** do hook (`RemoteInteractionBridge.ask`, `_question_ask_remote`, `_remote_ask_legacy`) chama `take()` antes de cada `getUpdates`, com `wait` limitado a `GATEKEEPER_MINIAPP_POLL_CAP_S` só enquanto há card. Para permissão (6d) o laço faz o mesmo `_remote_ask_cas` que o callback do chat faz — a API **não importa** `gatekeeper.py`.

**Tech Stack:** Python stdlib, `unittest`, JS vanilla (`textContent`/`createElement` apenas).

**Spec:** `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (§2 C1, C2, C9; §4 roadmap Fases 5-6) + anexos frente-1 (§3.2, §3.3, §4.3, §4.5), frente-2 (§3.2), frente-3 (§3 Fases 5-6).

**Pré-requisito:** planos 00 e 01 100% concluídos (`docs/superpowers/plans/2026-08-25-telegram-miniapp-00-mestre.md` e `...-01-fases-3-4.md`).

## Global Constraints e Protocolo de Escalonamento

Valem **integralmente** as seções "Global Constraints" (itens 1-12) e "Protocolo de escalonamento para Fable 5" (E1-E6) do plano 00. Cópia dos gatilhos de escalonamento mais prováveis neste plano:
- **E4** — qualquer toque em `gatekeeper/gatekeeper.py` fora dos pontos exatos listados (Tasks 8 e 12-13).
- **E2** — linha citada não contém o código descrito (drift > 30 linhas).
- **E5** — decisão de segurança não escrita aqui.
- **E6** — gate manual reprova.

Formato do bloco de escalonamento: ver plano 00. Frase final obrigatória: `ESCALADO PARA FABLE 5: ESC-<id>`.

## Interfaces consumidas dos planos 00 e 01 (assumidas existentes — verificar com `grep` antes da Task 1; ausência → E2)

Do plano 00:
- `suite_core.miniapp.flags.surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str` (`"chat"|"miniapp"`), `flags.FLOWS`, `flags.miniapp_enabled()`, `flags.static_url()`.
- `suite_core.miniapp.api_server.MiniAppServer.add_route(method: str, path: str, handler: Callable[[VerifiedInitData, dict], Tuple[int, dict]])`, `ROUTE_PREFIX = "/v1/miniapp/"`, `MiniAppServer._rotas: Dict[Tuple[str, str], Handler]`, `MiniAppServer._despachar` (método interno do `Handler`; Task 5 o estende), `main()`.
- `suite_core.miniapp.tunnel.public_url() -> str`.
- Chave `GATEKEEPER_MINIAPP_POLL_CAP_S` (int, default 5, min 2, max 25).

Do plano 01:
- `suite_core.miniapp.deeplink.web_app_row(screen: str, *, flow: str = "", card_id: str = "", lang: str = "", available=None) -> Optional[list]` — devolve **uma linha** de `inline_keyboard` (`[{"text": ..., "web_app": {"url": ...}}]`) ou `None`.
- `governor.remote.RemoteInteractionBridge.notify(text, event="pause", critical=False, reply_markup=None)`.
- `miniapp/web/app.js` com `renderScreen(screen, params)` (roteador de telas) e `apiFetch(path, {method, body})` (já envia `X-Telegram-Init-Data` e `Origin`; devolve `Promise<{status, json}>`); `miniapp/web/index.html` com `<main id="app"></main>`.

## File Structure deste plano

| Arquivo | Ação | Responsabilidade |
|---|---|---|
| `suite_core/miniapp/plan_reader.py` | criar | `current_plan()` — ciclo `WAITING_USER` mais recente + texto lido de `plan_file_path`, conferido pelo hash |
| `suite_core/miniapp/api_server.py` | modificar | `add_prefix_route`; registro das rotas em `main()` |
| `suite_core/miniapp/routes.py` | criar | handlers HTTP (`plan_current`, `config_set`, `config_undo`, `daemon_restart`, `card_get`, `card_answer`) — separados do servidor para testar sem socket |
| `suite_core/miniapp/decision_inbox.py` | criar | cards com CAS |
| `suite_core/miniapp/poll_cap.py` | criar | `poll_cap_s()` — lê `GATEKEEPER_MINIAPP_POLL_CAP_S` fail-safe (25) |
| `governor/remote.py` | modificar | `ask(..., extra_rows=(), inbox_token="")` |
| `governor/monitor.py` | modificar | `restart_daemon()` extraído |
| `governor/config_ui.py` | modificar | `_restart` delega |
| `plan_review/telegram.py` | modificar | `ask_decision(..., context=None)`: linha `web_app`, card, `feedback` |
| `plan_review/manual.py` | modificar | passa `context=` ao canal |
| `gatekeeper/gatekeeper.py` | modificar (pontos exatos) | `_question_keyboard(extra_rows=())`, `_question_ask_remote` (4 pontos), `_permission_keyboard` (1 linha), laço de permissão (2 pontos) |
| `miniapp/web/app.js` | modificar | telas `plan`, `config` (escrita), `question`, `permission` |
| `tests/test_miniapp_plan_reader.py`, `test_miniapp_routes.py`, `test_miniapp_inbox.py`, `test_miniapp_question_remote.py`, `test_miniapp_bridge_ask.py`, `test_miniapp_permission_remote.py` | criar | |
| `tests/test_plan_review_telegram.py` | modificar | `CanalFalso.ask_decision(..., context=None)` |
| `scripts/verify-npm-package.js` | modificar | novos arquivos |

---

# FASE 5 — Leitura do plano integral (`FLOW_PLAN`, read-only)

### Task 1: `plan_reader.current_plan()` — plano atual conferido pelo hash

**Files:**
- Create: `suite_core/miniapp/plan_reader.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_plan_reader.py`

**Contexto verificado:** `plan_review/models.py` **não persiste o texto do plano** (docstring: "O plano não entra em nenhum modelo de propósito"); a store guarda `revision_hash`, `round`, `plan_file_path` (`plan_review/store.py:78-83`). Logo a leitura integral vem do arquivo em `plan_file_path`, **conferida** por `plan_review.normalize.revision_hash(texto) == revision.revision_hash` — texto que não bate com o hash apresentado no chat nunca é servido (é o mesmo princípio de `store.authorizes`).

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class CurrentPlan: cycle_id: str; revision_hash: str; round: int; plan: str; plan_file_path: str; state: str
  class PlanUnavailable(Exception): code: str   # no_cycle | no_revision | no_file | hash_mismatch | unreadable
  def current_plan(store=None) -> CurrentPlan
  ```
- Consumes: `plan_review.store.PlanReviewStore` (`_conexao` SQLite, tabela `review_cycle` colunas `cycle_id,state,round,updated_at`), `store.current_revision(cycle_id)`, `plan_review.normalize.revision_hash`, `plan_review.state_machine.WAITING_USER`.

- [x] **Step 1: Teste que falha** — criar `tests/test_miniapp_plan_reader.py`:
```python
"""Leitura do plano integral para a Mini App: ciclo WAITING_USER + arquivo conferido pelo hash."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from suite_core.miniapp import plan_reader as pr  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa.\n"


class CurrentPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-mini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()
        self.arquivo = self.tmp / "plano.md"
        self.arquivo.write_text(PLANO, encoding="utf-8")

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _captura(self, plano=PLANO, prompt_id="p1", caminho=None):
        ciclo, rev, _novo = self.store.capture(
            session_id="s1", prompt_id=prompt_id, cwd=str(self.tmp), plan=plano,
            plan_file_path=str(self.arquivo if caminho is None else caminho))
        return ciclo, rev

    def test_sem_ciclo_e_no_cycle(self):
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_cycle")

    def test_ciclo_capturado_mas_nao_esperando_e_no_cycle(self):
        self._captura()
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_cycle")

    def test_waiting_user_devolve_o_plano_inteiro(self):
        ciclo, rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        atual = pr.current_plan(self.store)
        self.assertEqual(atual.plan, PLANO)
        self.assertEqual(atual.revision_hash, rev.revision_hash)
        self.assertEqual(atual.round, 1)
        self.assertEqual(atual.state, sm.WAITING_USER)

    def test_arquivo_divergente_do_hash_e_hash_mismatch(self):
        ciclo, _rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.arquivo.write_text(PLANO + "\nlinha nova\n", encoding="utf-8")
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "hash_mismatch")

    def test_sem_caminho_e_no_file(self):
        ciclo, _rev = self._captura(caminho="")
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_file")

    def test_arquivo_sumiu_e_unreadable(self):
        ciclo, _rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.arquivo.unlink()
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "unreadable")

    def test_pega_o_waiting_user_mais_recente(self):
        c1, _ = self._captura(prompt_id="p1")
        self.store.set_state(c1.cycle_id, sm.WAITING_USER)
        outro = self.tmp / "plano2.md"
        outro.write_text(PLANO + "v2\n", encoding="utf-8")
        import time; time.sleep(1.1)  # updated_at tem resolucao de segundo
        c2, r2 = self._captura(plano=PLANO + "v2\n", prompt_id="p2", caminho=outro)
        self.store.set_state(c2.cycle_id, sm.WAITING_USER)
        self.assertEqual(pr.current_plan(self.store).revision_hash, r2.revision_hash)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_plan_reader.py -q` → `ModuleNotFoundError: No module named 'suite_core.miniapp.plan_reader'`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/plan_reader.py`:
```python
"""Plano atual para a tela da Mini App — o TEXTO que o chat mostrou cortado, inteiro.

A store do plan review nao guarda o texto de proposito (privacidade, ver `plan_review/models.py`).
O que ela guarda e o `revision_hash` apresentado no chat e o `plan_file_path`. Este modulo le o
arquivo e SO devolve o texto se o hash bater: servir texto que nao e o hash mostrado ao dono
seria pedir decisao sobre uma coisa mostrando outra — o mesmo erro que `store.authorizes` existe
para impedir.

Fail-closed: qualquer duvida levanta `PlanUnavailable` com um `code` de uma palavra.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


class PlanUnavailable(Exception):
    """`code` em: no_cycle, no_revision, no_file, hash_mismatch, unreadable."""

    def __init__(self, code: str) -> None:
        super().__init__(f"plano indisponivel ({code})")
        self.code = code


@dataclass(frozen=True)
class CurrentPlan:
    cycle_id: str
    revision_hash: str
    round: int
    plan: str
    plan_file_path: str
    state: str


def _latest_waiting_cycle_id(store) -> Optional[str]:
    from plan_review import state_machine
    linha = store._conexao.execute(
        "SELECT cycle_id FROM review_cycle WHERE state = ? ORDER BY updated_at DESC, rowid DESC LIMIT 1",
        (state_machine.WAITING_USER,)).fetchone()
    return None if linha is None else str(linha["cycle_id"])


def current_plan(store=None) -> CurrentPlan:
    from plan_review.normalize import revision_hash
    from plan_review.store import PlanReviewStore

    fechar = store is None
    store = store or PlanReviewStore()
    try:
        cycle_id = _latest_waiting_cycle_id(store)
        if not cycle_id:
            raise PlanUnavailable("no_cycle")
        ciclo = store.cycle(cycle_id)
        revisao = store.current_revision(cycle_id)
        if ciclo is None or revisao is None:
            raise PlanUnavailable("no_revision")
        caminho = str(revisao.plan_file_path or "").strip()
        if not caminho:
            raise PlanUnavailable("no_file")
        try:
            texto = Path(caminho).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise PlanUnavailable("unreadable")
        if revision_hash(texto) != revisao.revision_hash:
            raise PlanUnavailable("hash_mismatch")
        return CurrentPlan(cycle_id=cycle_id, revision_hash=revisao.revision_hash,
                           round=int(revisao.round), plan=texto, plan_file_path=caminho,
                           state=str(ciclo.state))
    finally:
        if fechar:
            store.close()
```
Em `scripts/verify-npm-package.js`, após `'suite_core/miniapp/tunnel.py',` (ou a última entrada `suite_core/miniapp/` presente) inserir `'suite_core/miniapp/plan_reader.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_plan_reader.py -q` → 7 passed.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/plan_reader.py scripts/verify-npm-package.js tests/test_miniapp_plan_reader.py
git commit -m "feat: leitura do plano atual conferida pelo hash para a Mini App"
```

---

### Task 2: Rota `GET /v1/miniapp/plan/current` (+ módulo `routes.py`)

**Files:**
- Create: `suite_core/miniapp/routes.py`
- Modify: `suite_core/miniapp/api_server.py` — função `main()`: após `servidor = MiniAppServer(...)` e antes de `servidor.start()`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_routes.py`

**Interfaces:**
- Produces:
  ```python
  # suite_core/miniapp/routes.py
  def plan_current(verified, body) -> Tuple[int, dict]        # 200 {ok, hash, round, plan, state, plan_file_path} | 404 {ok: False, code}
  def register_all(server, *, authorized_chat_id: str) -> None  # registra TODAS as rotas deste plano (cresce por task)
  ```

- [x] **Step 1: Teste** — criar `tests/test_miniapp_routes.py`:
```python
"""Handlers HTTP da Mini App, testados como funcoes puras (sem socket)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

PLANO = "# Plano\n\nfazer.\n"
UID = 987654321
VERIFIED = VerifiedInitData(user_id=UID, auth_date=1)


class PlanCurrentRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_plano_e_404_com_code(self):
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 404)
        self.assertEqual(corpo, {"ok": False, "code": "no_cycle"})

    def test_com_plano_devolve_texto_e_hash(self):
        arquivo = self.tmp / "p.md"
        arquivo.write_text(PLANO, encoding="utf-8")
        ciclo, rev, _ = self.store.capture(session_id="s", prompt_id="p", cwd="", plan=PLANO,
                                           plan_file_path=str(arquivo))
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.store.close()
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["hash"], rev.revision_hash)
        self.assertEqual(corpo["plan"], PLANO)
        self.assertEqual(corpo["round"], 1)
        self.assertTrue(corpo["ok"])

    def test_register_all_registra_plan_current(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/plan/current"), s.rotas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — FAIL (`ModuleNotFoundError`).

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/routes.py`:
```python
"""Handlers da API da Mini App — funcoes puras `(verified, body) -> (status, corpo)`.

Separados do servidor para serem testados sem socket. Cada handler ja recebe o `initData`
verificado e o dono conferido; o que ele valida e a FORMA do pedido e o ESTADO do recurso.
Nenhum handler decide permissao, aprova plano ou responde pergunta: eles gravam no Decision
Inbox (a partir da Task 7) e o laco do hook e quem consome.
"""
from __future__ import annotations

from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_PLAN_CURRENT = ROUTE_PREFIX + "plan/current"


def plan_current(verified, body: dict) -> Tuple[int, dict]:
    from .plan_reader import PlanUnavailable, current_plan
    try:
        atual = current_plan()
    except PlanUnavailable as erro:
        return 404, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "hash": atual.revision_hash, "round": atual.round,
                 "plan": atual.plan, "state": atual.state, "plan_file_path": atual.plan_file_path}


def register_all(server, *, authorized_chat_id: str) -> None:
    """Registra todas as rotas deste pacote no servidor. Cresce por fase; a ordem nao importa."""
    server.add_route("GET", ROUTE_PLAN_CURRENT, plan_current)
```
Em `api_server.py::main()`, entre `servidor = MiniAppServer(...)` e `try: servidor.start()`, inserir:
```python
    from .routes import register_all
    register_all(servidor, authorized_chat_id=chat)
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/routes.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_routes.py tests/test_miniapp_api_server.py -q` → passa (19 passed).

- [x] **Step 5: Commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/routes.py suite_core/miniapp/api_server.py scripts/verify-npm-package.js tests/test_miniapp_routes.py
git commit -m "feat: rota plan/current da Mini App"
```

---

### Task 3: `RemoteInteractionBridge.ask(extra_rows=())` e botão "Ler plano completo" no chat

**Files:**
- Modify: `governor/remote.py:127` (assinatura de `ask`) e `:146` (montagem de `keyboard`)
- Modify: `plan_review/telegram.py:94-113` (`ask_decision`)
- Modify: `plan_review/manual.py:44-45` (chamada `channel.ask_decision`)
- Modify: `tests/test_plan_review_telegram.py` (`CanalFalso.ask_decision` e `PontoFalso.ask` aceitam kwargs novos)
- Test: `tests/test_miniapp_bridge_ask.py`

**Interfaces:**
- Produces: `RemoteInteractionBridge.ask(prompt, options, *, extra_rows: Sequence[list] = ()) -> Optional[str]` — cada item de `extra_rows` é **uma linha** (lista de botões) acrescentada **após** as linhas de opções. `PlanDecisionChannel.ask_decision(prompt, *, offer_panel=False, context: Optional[dict] = None)` — `context` = `{"plan","revision_hash","round","goal_hint","plan_file_path"}`; usado nesta task só para saber que há plano (a linha `web_app` é `web_app_row("plan")`).
- Consumes: `suite_core.miniapp.flags.surface_for`, `suite_core.miniapp.deeplink.web_app_row`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_bridge_ask.py`:
```python
"""`RemoteInteractionBridge.ask`: linhas extras aditivas; default byte-identico."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governor.remote import RemoteInteractionBridge  # noqa: E402


class TransporteFalso:
    """Responde o callback `execute` no primeiro getUpdates com offset."""

    def __init__(self, chat="42"):
        self.chat = chat
        self.chamadas = []

    def __call__(self, method, params, timeout):
        self.chamadas.append((method, params))
        if method == "getUpdates":
            if "offset" not in params:
                return {"ok": True, "result": []}
            nonce = self._nonce()
            return {"ok": True, "result": [{"update_id": 1, "callback_query": {
                "id": "cq", "from": {"id": int(self.chat)}, "data": f"execute:{nonce}",
                "message": {"message_id": 7}}}]}
        if method == "sendMessage":
            return {"ok": True, "result": {"message_id": 7}}
        return {"ok": True}

    def _nonce(self):
        for m, p in self.chamadas:
            if m == "sendMessage":
                return p["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":", 1)[1]
        return ""

    def teclado(self):
        for m, p in self.chamadas:
            if m == "sendMessage":
                return p["reply_markup"]["inline_keyboard"]
        return None


def _ponte(transporte):
    return RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="42", timeout=5)


class ExtraRowsTests(unittest.TestCase):
    def test_default_sem_linha_extra(self):
        t = TransporteFalso()
        self.assertEqual(_ponte(t).ask("p", [("Executar", "execute"), ("Modificar", "modify")]), "execute")
        self.assertEqual(len(t.teclado()), 2)
        self.assertEqual([r[0]["callback_data"].split(":")[0] for r in t.teclado()], ["execute", "modify"])

    def test_extra_rows_entram_depois_das_opcoes(self):
        t = TransporteFalso()
        linha = [{"text": "Ler", "web_app": {"url": "https://x.y/#screen=plan"}}]
        self.assertEqual(_ponte(t).ask("p", [("Executar", "execute")], extra_rows=[linha]), "execute")
        self.assertEqual(len(t.teclado()), 2)
        self.assertEqual(t.teclado()[1], linha)

    def test_extra_rows_none_e_ignorado(self):
        t = TransporteFalso()
        _ponte(t).ask("p", [("Executar", "execute")], extra_rows=[None, []])
        self.assertEqual(len(t.teclado()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_bridge_ask.py -q` → `TypeError: ask() got an unexpected keyword argument 'extra_rows'` (1 passa, 2 falham).

- [x] **Step 3: `governor/remote.py`** — trocar a assinatura (linha real ~147, deslocada por edições anteriores no mesmo arquivo; conteúdo idêntico ao citado):
```python
    def ask(self, prompt: str, options: Sequence[Tuple[str, str]]) -> Optional[str]:
```
por
```python
    def ask(self, prompt: str, options: Sequence[Tuple[str, str]], *,
            extra_rows: Sequence[list] = ()) -> Optional[str]:
```
e trocar a linha 146:
```python
            keyboard = {"inline_keyboard": [[{"text": label, "callback_data": f"{value}:{nonce}"}] for label, value in options]}
```
por
```python
            linhas = [[{"text": label, "callback_data": f"{value}:{nonce}"}] for label, value in options]
            # Arco C: linhas ADITIVAS (botao web_app da Mini App). Vazio/None ignorado — com as
            # flags no default nada e passado e o teclado e byte-identico ao de antes.
            for extra in extra_rows or ():
                if extra:
                    linhas.append(list(extra))
            keyboard = {"inline_keyboard": linhas}
```

- [x] **Step 4: `plan_review/telegram.py`** — trocar a assinatura e o corpo de `ask_decision` (linhas 94-113) por:
```python
    def ask_decision(self, prompt: str, *, offer_panel: bool = False,
                     context: Optional[dict] = None) -> Answer:
        """Mostra os botões e espera. Sem resposta no prazo devolve `Answer()` vazio.

        `context` (Arco C) traz plano/hash/rodada para a Mini App; `None` = comportamento
        anterior ao arco, byte a byte.
        """
        opcoes = [("▶ Executar", EXECUTE), ("✏ Modificar", MODIFY)]
        if offer_panel:
            # Só é oferecido quando o painel automático existe. Um botão que responde "ainda não
            # disponível" é ruído, e pior: deixaria o ciclo parado em REVIEWING sem revisor.
            opcoes.append(("🔍 Auto revisar", AUTO_REVIEW))
        extra_rows = self._miniapp_rows(context)
        try:
            if extra_rows:
                escolha = self._get_bridge().ask(prompt, opcoes, extra_rows=extra_rows)
            else:
                escolha = self._get_bridge().ask(prompt, opcoes)
        except Exception:
            return Answer()
        if escolha not in (EXECUTE, MODIFY, AUTO_REVIEW):
            return Answer()
        if escolha != MODIFY:
            return Answer(kind=escolha)
        texto = self.ask_text("✏ Escreva o que deve mudar no plano. "
                             "A execução continua bloqueada até você responder.")
        # Sem o texto não há correção a entregar, mas a intenção de modificar já foi registrada:
        # devolver `modify` sem feedback ainda mantém o plano preso, que é o certo.
        return Answer(kind=MODIFY, feedback=texto or "")

    @staticmethod
    def _miniapp_rows(context: Optional[dict]) -> list:
        """Linha 'Ler plano completo' quando a Mini App e a superficie do fluxo `plan`.

        Guarda de import: `suite_core.miniapp` ausente ou qualquer erro -> lista vazia -> o
        teclado de sempre."""
        if not context:
            return []
        try:
            from suite_core.miniapp.deeplink import web_app_row
            from suite_core.miniapp.flags import surface_for
            if surface_for("plan") != "miniapp":
                return []
            linha = web_app_row("plan")
            return [linha] if linha else []
        except Exception:
            return []
```
(Se `ask` da ponte falsa dos testes existentes não aceitar `extra_rows`, o `if extra_rows:` garante que a chamada antiga continua sendo usada quando não há linha — os testes existentes passam sem mudar `PontoFalso.ask`.)

- [x] **Step 5: `plan_review/manual.py`** — trocar (linhas 44-45):
```python
    resposta = channel.ask_decision(prompt, offer_panel=panel_available)
```
por
```python
    resposta = channel.ask_decision(
        prompt, offer_panel=panel_available,
        context={"plan": request.plan, "revision_hash": revisao.revision_hash,
                 "round": int(ciclo.round), "goal_hint": goal_hint,
                 "plan_file_path": request.plan_file_path})
```
Em `tests/test_plan_review_telegram.py`, trocar em `CanalFalso`:
```python
    def ask_decision(self, prompt, *, offer_panel=False):
```
por
```python
    def ask_decision(self, prompt, *, offer_panel=False, context=None):
        self.context = context
```
(mantendo as duas linhas seguintes `self.prompts.append(prompt)` e `self.offer_panel = offer_panel` e o `return`). Se houver outro canal falso em `tests/test_plan_gate*.py` com `ask_decision(self, prompt, *, offer_panel=False)`, aplicar a mesma mudança (`grep -rn "def ask_decision" tests/`).

- [x] **Step 6: Rodar**
```bash
python -m pytest tests/test_miniapp_bridge_ask.py tests/test_plan_review_telegram.py tests/test_plan_gate.py tests/test_plan_gate_fail_closed.py -q
```
Expected: tudo passa (87 passed).

- [x] **Step 7: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/remote.py plan_review/telegram.py plan_review/manual.py tests/test_plan_review_telegram.py tests/test_miniapp_bridge_ask.py
git commit -m "feat: linha web_app 'Ler plano completo' na decisao de plano"
```

---

### Task 4: Tela `plan` (leitura) no `app.js` + gate da Fase 5

**Files:**
- Modify: `miniapp/web/app.js` — dentro de `renderScreen`, novo `case "plan"`; nova função `renderPlan(root)`
- Modify: `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (roadmap Fase 5)

- [x] **Step 1: `app.js`** — adicionar a função (antes de `renderScreen`): *(divergência mecânica: `renderScreen`/`case` não existem no app.js real — Fase 3/4 já usam `window.GK_SCREENS[screen] = function(ctx, root, h)`; aplicado como `SCREENS.plan = function (ctx, root, h) {...}` usando `h.api`/`h.el`/`h.fallback`, ver ESC-20260902-01)*
```javascript
// Render de markdown MINIMO e seguro: paragrafos, titulos (#), listas (-/*) e blocos ```.
// Tudo via textContent/createElement — nunca innerHTML: o plano e texto do dono, mas passa por
// um webview publico e a CSP nao tem unsafe-inline.
function renderMarkdownInto(root, text) {
  const lines = String(text || "").split(/\r?\n/);
  let pre = null;
  let list = null;
  for (const line of lines) {
    if (line.startsWith("```")) {
      if (pre) { root.appendChild(pre); pre = null; }
      else { list = null; pre = document.createElement("pre"); }
      continue;
    }
    if (pre) { pre.textContent += line + "\n"; continue; }
    const h = /^(#{1,6})\s+(.*)$/.exec(line);
    if (h) { list = null; const el = document.createElement("h" + Math.min(6, h[1].length + 1)); el.textContent = h[2]; root.appendChild(el); continue; }
    const li = /^\s*[-*]\s+(.*)$/.exec(line);
    if (li) { if (!list) { list = document.createElement("ul"); root.appendChild(list); } const item = document.createElement("li"); item.textContent = li[1]; list.appendChild(item); continue; }
    list = null;
    if (line.trim() === "") continue;
    const p = document.createElement("p"); p.textContent = line; root.appendChild(p);
  }
  if (pre) root.appendChild(pre);
}

async function renderPlan(root) {
  root.textContent = "";
  const title = document.createElement("h1"); title.textContent = "Plano"; root.appendChild(title);
  const { status, json } = await apiFetch("/v1/miniapp/plan/current", { method: "GET" });
  if (status !== 200 || !json || !json.ok) {
    const p = document.createElement("p");
    p.textContent = status === 404 ? "Nenhum plano aguardando decisão agora. Responda pelo chat." : "Backend indisponível — responda pelo chat.";
    root.appendChild(p);
    return;
  }
  const meta = document.createElement("p");
  meta.className = "meta";
  meta.textContent = "Rodada " + json.round + " · hash " + String(json.hash).slice(0, 12) + " · " + json.plan.length + " caracteres";
  root.appendChild(meta);
  const body = document.createElement("article");
  renderMarkdownInto(body, json.plan);
  root.appendChild(body);
  window.__planCurrent = json;   // Fase 6c acrescenta os botoes de decisao aqui
}
```
Em `renderScreen(screen, params)`, adicionar `case "plan": return renderPlan(document.getElementById("app"));` junto aos outros `case`.

- [x] **Step 2: Publicar a página** (mesmo procedimento do plano 01 — deploy do diretório `miniapp/web/` no host estático configurado em `GATEKEEPER_MINIAPP_STATIC_URL`). Publicado no Netlify (redeploy manual do site já existente).

- [x] **Step 3: Gate manual Fase 5** — com `GATEKEEPER_MINIAPP_ENABLED=true`, `SURFACE=miniapp`, API e túnel de pé:
1. Em uma sessão do Claude Code, entrar em plan mode e sair com um plano > 4096 caracteres. No chat chega a mensagem "📋 Plano aguardando sua decisão" com `… plano truncado aqui.` **e** 4ª linha `📱 Ler plano completo`. **OK** — confirmado pelo dono (mensagem chegou com botão).
2. Tocar → Mini App abre na tela `plan`, mostra `Rodada 1 · hash <12>` **igual** ao hash do chat, texto íntegro (contar caracteres bate com o cabeçalho do chat). **OK** — dono confirmou "abriu e exibiu o plano completo" e hash/rodada visíveis.
3. Tocar `▶ Executar` **no chat** → `ALLOW` no terminal como antes. **OK** — script real (`plan_gate.resolve`) recebeu `decisao: allow - Plano aprovado por voce.`; `miniapp.log` 2026-09-02 13:02:12-13:03:38 mostra 3x `GET whoami -> 200` + 3x `GET plan/current -> 200`.
4. Com `SURFACE=chat` (via `/config`), repetir 1 → mensagem sem a 4ª linha (byte-idêntica). **OK** — dono confirmou "sem botão"; `miniapp.log` sem novas entradas nesse teste (nenhuma chamada à API, consistente com ausência de botão); decisão real recebida `allow - Plano aprovado.` (variante sem "por você" do modo chat).
5. Registrado na linha Fase 5 do roadmap (`docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` §4): `**CONCLUÍDA** 2026-09-02 (gate 1-4 ok)`.

- [x] **Step 4: Commit**
```bash
git add miniapp/web/app.js docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "feat: tela de leitura do plano na Mini App; fase 5 concluida"
```

---

# FASE 6a — Escrita: toggles de `/config` pela Mini App

### Task 5: `add_prefix_route` no servidor

**Files:**
- Modify: `suite_core/miniapp/api_server.py` — classe `MiniAppServer` (`__init__`, novo método após `add_route`) e `Handler._despachar` (passo `# 6. Rota.`)
- Test: `tests/test_miniapp_api_server.py` (nova classe)

**Interfaces:**
- Produces: `MiniAppServer.add_prefix_route(method: str, prefix: str, handler: Callable[[VerifiedInitData, dict, str], Tuple[int, dict]])` — `prefix` termina em `/`; o handler recebe o sufixo (sem barra inicial, URL-decodificado, ≤ 128 chars, só `[A-Za-z0-9_\-.]`; caso contrário 404 `bad_suffix`). Rota exata tem precedência sobre prefixo.

- [x] **Step 1: Teste** — anexar em `tests/test_miniapp_api_server.py` (dentro de `ServerTests`):
```python
    def test_prefix_route_recebe_sufixo(self):
        visto = {}
        def handler(verified, corpo, sufixo):
            visto["s"] = sufixo
            return 200, {"ok": True}
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", handler)
        status, _h, _c = self._req("POST", "/v1/miniapp/eco/GATEKEEPER_LIVE", headers=self._auth(), body={})
        self.assertEqual(status, 200)
        self.assertEqual(visto["s"], "GATEKEEPER_LIVE")

    def test_prefix_route_sufixo_invalido_e_404(self):
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", lambda v, c, s: (200, {"ok": True}))
        status, _h, _c = self._req("POST", "/v1/miniapp/eco/a%2Fb", headers=self._auth(), body={})
        self.assertEqual(status, 404)

    def test_rota_exata_vence_prefixo(self):
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", lambda v, c, s: (200, {"ok": True, "via": "prefix"}))
        self.server.add_route("POST", "/v1/miniapp/eco/undo", lambda v, c: (200, {"ok": True, "via": "exact"}))
        status, _h, corpo = self._req("POST", "/v1/miniapp/eco/undo", headers=self._auth(), body={})
        self.assertEqual(corpo["via"], "exact")
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_api_server.py -q -k prefix` → `AttributeError: 'MiniAppServer' object has no attribute 'add_prefix_route'`.

- [x] **Step 3: Implementar** — em `api_server.py`:

No topo, junto aos imports, adicionar `import re` e `from urllib.parse import unquote, urlsplit` (substituindo o `from urllib.parse import urlsplit` existente). Após as constantes, adicionar:
```python
_SUFFIX_RE = re.compile(r"^[A-Za-z0-9_\-.]{1,128}$")
PrefixHandler = Callable[[VerifiedInitData, dict, str], Tuple[int, dict]]
```
Em `__init__`, após `self._rotas: Dict[Tuple[str, str], Handler] = {}`, adicionar:
```python
        self._prefixos: Dict[Tuple[str, str], PrefixHandler] = {}
```
Após o método `add_route`, adicionar:
```python
    def add_prefix_route(self, method: str, prefix: str, handler: PrefixHandler) -> None:
        """Rota por prefixo (`.../config/<KEY>`). Rota exata sempre vence; sufixo fora da forma
        `[A-Za-z0-9_-.]{1,128}` e 404 — o sufixo vira nome de chave/nonce, nunca caminho."""
        if not prefix.endswith("/"):
            prefix += "/"
        self._prefixos[(method.upper(), prefix)] = handler
```
Em `Handler._despachar`, substituir o bloco:
```python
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
```
por:
```python
                # 6. Rota: exata primeiro, prefixo depois.
                caminho = self._caminho()
                handler = servidor._rotas.get((metodo, caminho))
                sufixo = None
                if handler is None:
                    for (m, prefixo), h in servidor._prefixos.items():
                        if m == metodo and caminho.startswith(prefixo):
                            bruto = unquote(caminho[len(prefixo):])
                            if not _SUFFIX_RE.match(bruto):
                                self._vazio(404, cors=True)
                                self._registrar(404, "bad_suffix")
                                return
                            handler, sufixo = h, bruto
                            break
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
                    if sufixo is None:
                        status, resposta = handler(verified, corpo)
                    else:
                        status, resposta = handler(verified, corpo, sufixo)
```

- [x] **Step 4: Rodar + commit**
```bash
python -m pytest tests/test_miniapp_api_server.py -q
python -m pytest tests/ -q
git add suite_core/miniapp/api_server.py tests/test_miniapp_api_server.py
git commit -m "feat: rotas por prefixo no servidor da Mini App"
```

---

### Task 6: `restart_daemon()` extraído; rotas `config/{key}`, `config/undo`, `daemon/restart`

**Files:**
- Modify: `governor/monitor.py` — nova função de módulo após `stop_running_monitor` (~linha 826+)
- Modify: `governor/config_ui.py:492-498` (`_restart` delega)
- Modify: `suite_core/miniapp/routes.py`
- Test: `tests/test_miniapp_routes.py`

**Contexto verificado:** `settings_writer.set_key(key, valor, *, chat_id="", authorized_chat_id=None, lease_timeout=5.0, require_editable=True)` devolve `WriteResult(ok, key, value, previous, detail, needs_restart, shadowed)` (`settings_writer.py:221-300`); `undo(entrada: dict, *, chat_id, authorized_chat_id)` (`:325`); `recent(limit=10)` (`:109`). `ConfigSession._set` exige confirmação para `critical` (`config_ui.py:459-466`) e `_apply` chama `writer.set_key(..., chat_id=self.chat_id, authorized_chat_id=self.chat_id)` (`:469-470`).

**Interfaces:**
- Produces:
  ```python
  # governor/monitor.py
  def restart_daemon() -> str      # "daemon reiniciado" | "daemon nao reiniciou" | "falha ao reiniciar: <Classe>"
  # suite_core/miniapp/routes.py
  def make_config_set(authorized_chat_id: str) -> PrefixHandler   # POST config/<KEY> body {value, confirm?}
  def make_config_undo(authorized_chat_id: str) -> Handler        # POST config/undo body {index}
  def daemon_restart(verified, body) -> Tuple[int, dict]          # POST daemon/restart
  ROUTE_CONFIG_PREFIX = ROUTE_PREFIX + "config/"; ROUTE_CONFIG_UNDO = ROUTE_PREFIX + "config/undo"; ROUTE_DAEMON_RESTART = ROUTE_PREFIX + "daemon/restart"
  ```

- [x] **Step 1: Teste** — anexar em `tests/test_miniapp_routes.py`:
```python
class ConfigRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cfg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.set = routes.make_config_set(str(UID))
        self.undo = routes.make_config_undo(str(UID))

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_toggle_bool_editavel_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 200, corpo)
        self.assertTrue(corpo["ok"])
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "true")

    def test_chave_nao_editavel_e_403(self):
        status, corpo = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_REMOTE_CHAT_ID")
        self.assertEqual(status, 403)
        self.assertFalse(corpo["ok"])

    def test_chave_desconhecida_e_404(self):
        status, _c = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_NAO_EXISTE")
        self.assertEqual(status, 404)

    def test_critica_sem_confirm_e_409(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced"}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 409)
        self.assertEqual(corpo["code"], "confirm_required")

    def test_critica_com_confirm_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced", "confirm": True}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 200, corpo)

    def test_usuario_diferente_do_autorizado_e_403(self):
        outro = VerifiedInitData(user_id=1, auth_date=1)
        status, _c = self.set(outro, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 403)

    def test_valor_invalido_e_400(self):
        status, corpo = self.set(VERIFIED, {"value": "talvez"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 400)
        self.assertFalse(corpo["ok"])

    def test_undo_reaplica_o_anterior(self):
        self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        status, corpo = self.undo(VERIFIED, {"index": 0})
        self.assertEqual(status, 200, corpo)
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "false")

    def test_undo_indice_invalido_e_404(self):
        status, _c = self.undo(VERIFIED, {"index": 99})
        self.assertEqual(status, 404)

    def test_daemon_restart_chama_monitor(self):
        with mock.patch("governor.monitor.restart_daemon", return_value="daemon reiniciado") as r:
            status, corpo = routes.daemon_restart(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "detail": "daemon reiniciado"}))
        r.assert_called_once()

    def test_register_all_registra_config(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("POST", "/v1/miniapp/config/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/config/undo"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/daemon/restart"), s.rotas)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_routes.py -q` → `AttributeError: module 'suite_core.miniapp.routes' has no attribute 'make_config_set'`.

- [x] **Step 3: `governor/monitor.py`** — após a função `stop_running_monitor` (fim dela), adicionar:
```python
def restart_daemon() -> str:
    """Reinicia o daemon (usado pela tela /config e pela Mini App). Nunca levanta.

    Extraido de `ConfigSession._restart` (Arco C, 6a) para que a API da Mini App reaproveite o
    MESMO gesto sem instanciar a tela de chat."""
    try:
        stop_running_monitor()
        return "daemon reiniciado" if spawn_detached() else "daemon nao reiniciou"
    except Exception as erro:
        return f"falha ao reiniciar: {type(erro).__name__}"
```
(`spawn_detached` e `stop_running_monitor` já são funções de módulo em `governor/monitor.py` — confirmar com `grep -n "^def spawn_detached\|^def stop_running_monitor" governor/monitor.py`; se `spawn_detached` estiver em outro módulo → E2.)

Em `governor/config_ui.py`, trocar o corpo de `_restart` (linhas 492-498):
```python
    def _restart(self) -> str:
        try:
            from .monitor import spawn_detached, stop_running_monitor
            stop_running_monitor()
            return "daemon reiniciado" if spawn_detached() else "daemon nao reiniciou"
        except Exception as erro:
            return f"falha ao reiniciar: {type(erro).__name__}"
```
por
```python
    def _restart(self) -> str:
        try:
            from .monitor import restart_daemon
            return restart_daemon()
        except Exception as erro:
            return f"falha ao reiniciar: {type(erro).__name__}"
```

- [x] **Step 4: `routes.py`** — adicionar constantes e handlers (após `plan_current`, antes de `register_all`):
```python
ROUTE_CONFIG_PREFIX = ROUTE_PREFIX + "config/"
ROUTE_CONFIG_UNDO = ROUTE_PREFIX + "config/undo"
ROUTE_DAEMON_RESTART = ROUTE_PREFIX + "daemon/restart"


def _write_result_payload(resultado) -> dict:
    return {"ok": bool(resultado.ok), "key": resultado.key, "detail": str(resultado.detail)[:300],
            "needs_restart": bool(getattr(resultado, "needs_restart", False)),
            "shadowed": bool(getattr(resultado, "shadowed", False))}


def make_config_set(authorized_chat_id: str):
    """POST config/<KEY> {value, confirm?}. Mesma disciplina da tela de chat: `set_key` com
    `require_editable=True` e o dono como `chat_id`/`authorized_chat_id`; chave critica exige
    `confirm: true` (equivalente ao 'yes' do /config)."""
    def handler(verified, body: dict, key: str):
        from .. import config_registry as reg
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        setting = reg.SETTINGS.get(key)
        if setting is None:
            return 404, {"ok": False, "code": "unknown_key"}
        if not setting.remote_editable:
            return 403, {"ok": False, "code": "not_editable"}
        valor = str(body.get("value", "")).strip()
        if setting.sensitivity == "critical" and body.get("confirm") is not True:
            atual, _origem = reg.effective(key)
            return 409, {"ok": False, "code": "confirm_required", "current": reg.mask(key, atual)}
        resultado = writer.set_key(key, valor, chat_id=str(verified.user_id),
                                   authorized_chat_id=str(authorized_chat_id), require_editable=True)
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def make_config_undo(authorized_chat_id: str):
    """POST config/undo {index} — `index` na lista de `settings_writer.recent()`."""
    def handler(verified, body: dict):
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        try:
            indice = int(body.get("index", 0))
        except (TypeError, ValueError):
            return 400, {"ok": False, "code": "bad_index"}
        recentes = writer.recent(limit=20)
        if not 0 <= indice < len(recentes):
            return 404, {"ok": False, "code": "no_entry"}
        resultado = writer.undo(recentes[indice], chat_id=str(verified.user_id),
                                authorized_chat_id=str(authorized_chat_id))
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def daemon_restart(verified, body: dict):
    from governor.monitor import restart_daemon
    return 200, {"ok": True, "detail": restart_daemon()}
```
E em `register_all`, após a linha do `plan_current`:
```python
    server.add_route("POST", ROUTE_CONFIG_UNDO, make_config_undo(authorized_chat_id))
    server.add_prefix_route("POST", ROUTE_CONFIG_PREFIX, make_config_set(authorized_chat_id))
    server.add_route("POST", ROUTE_DAEMON_RESTART, daemon_restart)
```

- [x] **Step 5: Rodar**
```bash
python -m pytest tests/test_miniapp_routes.py tests/test_config_groups.py tests/test_settings_writer.py -q
```
Se `test_toggle_bool_editavel_grava` falhar por `cw_busy`/lease: o `settings-write` lease usa `directory=alvo.parent` dentro de `CLAUDE_CONFIG_DIR` temporário — não deve colidir. Se falhar por `not_persisted`, verificar que `os.environ` não tem `GATEKEEPER_LIVE` exportada (é `process-env` sombreando) — remover a variável no `setUp` com `os.environ.pop("GATEKEEPER_LIVE", None)`.

- [x] **Step 6: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/monitor.py governor/config_ui.py suite_core/miniapp/routes.py tests/test_miniapp_routes.py
git commit -m "feat: escrita de configuracao pela Mini App via settings_writer"
```

---

### Task 7: Tela `config` com escrita no `app.js` + gate 6a

**Files:**
- Modify: `miniapp/web/app.js` — função `renderConfig` (criada no plano 01, read-only) ganha toggles/enum/confirm/undo
- Modify: spec roadmap (linha 6a)

**Contexto:** o plano 01 entregou `renderConfig(root)` lendo `GET /v1/miniapp/config` (payload `{ok, items: [{key, kind, value, choices, editable, sensitivity, description, help, needs_restart, shadowed}]}`). Se o nome/forma diferirem, abrir `app.js` e adaptar os nomes de campo — não é E2 (é JS do próprio arco).

- [x] **Step 1: `app.js`** — adicionar funções: *(aplicado em `miniapp/web/screens_read.js`, não `app.js` — a tela `config` já existe lá desde a Fase 4/plano 01, `S.config`; sem `apiFetch` real, usado `apiRaw` local para preservar o corpo de erros 409/403, ver nota da Task 4/ESC-20260902-01)*
```javascript
async function setConfig(key, value, confirm) {
  const body = { value: String(value) };
  if (confirm) body.confirm = true;
  return apiFetch("/v1/miniapp/config/" + encodeURIComponent(key), { method: "POST", body });
}

function attachEditor(row, item, onDone) {
  if (!item.editable) return;
  if (item.kind === "bool") {
    const btn = document.createElement("button");
    btn.textContent = item.value === "true" ? "🟢 on" : "🔴 off";
    btn.onclick = async () => {
      btn.disabled = true;
      const { status, json } = await setConfig(item.key, item.value === "true" ? "false" : "true", false);
      await handleWriteResult(status, json, item, onDone);
    };
    row.appendChild(btn);
    return;
  }
  if (item.kind === "enum" && Array.isArray(item.choices)) {
    for (const choice of item.choices) {
      const btn = document.createElement("button");
      btn.textContent = choice === item.value ? "● " + choice : choice;
      btn.onclick = async () => {
        let { status, json } = await setConfig(item.key, choice, false);
        if (status === 409 && json && json.code === "confirm_required") {
          const ok = await new Promise((r) => Telegram.WebApp.showConfirm(
            "Chave crítica. Trocar " + item.key + " de " + (json.current || "?") + " para " + choice + "?", r));
          if (!ok) return;
          ({ status, json } = await setConfig(item.key, choice, true));
        }
        await handleWriteResult(status, json, item, onDone);
      };
      row.appendChild(btn);
    }
  }
}

async function handleWriteResult(status, json, item, onDone) {
  const msg = (json && json.detail) ? json.detail : ("HTTP " + status);
  if (status === 200 && json && json.ok && json.needs_restart) {
    const restart = await new Promise((r) => Telegram.WebApp.showConfirm(msg + "\nReiniciar o daemon agora?", r));
    if (restart) await apiFetch("/v1/miniapp/daemon/restart", { method: "POST", body: {} });
  } else {
    Telegram.WebApp.showAlert(msg);
  }
  if (onDone) await onDone();
}
```
Em `renderConfig`, no laço que cria cada linha de chave (`row`), chamar `attachEditor(row, item, () => renderConfig(root));` após o texto da chave. Adicionar no fim da tela um botão `↶ Desfazer última` com `onclick = async () => { const {status, json} = await apiFetch("/v1/miniapp/config/undo", {method: "POST", body: {index: 0}}); Telegram.WebApp.showAlert(json && json.detail ? json.detail : "HTTP " + status); renderConfig(root); }`.

- [x] **Step 2: Publicar página; gate 6a**
1. Mini App › config › toggle `Live` → `showAlert` com `aplicado: false → true`; no chat, `/config` mostra 🟢 em `Live`; `<suite_dir>/config-audit.jsonl` última linha tem `"chat_id": "<CHAT_ID>"`. **OK** — dono confirmou; audit `14:32:08 GATEKEEPER_LIVE false→true chatId=<CHAT_ID>`.
2. Trocar `Auto Floor` → pede confirmação (`confirm_required`) → confirmar → grava. **OK** — dono confirmou; `miniapp.log` mostra `409` seguido de `200` para `config/GATEKEEPER_AUTO_FLOOR`.
3. Tentar (via curl com initData real do gate da Fase 2) `POST /v1/miniapp/config/GATEKEEPER_REMOTE_CHAT_ID` → `403 not_editable`. **OK** — dono rodou `gate6a_item3.py` (initData real assinado com o token, gerado fora do alcance do guardian por regra de segurança) → HTTP 403.
4. `↶ Desfazer última` → `Live` volta a `false`. **Divergência esperada**: por ordem de execução (item 2 escreveu Auto Floor DEPOIS do item 1), a entrada mais recente do audit era Auto Floor, não Live — `recent()` desfez Auto Floor (balanced→open), confirmando o undo funciona sobre a última alteração real, não sobre uma chave fixa. `Live` foi restaurado manualmente a `false` via CLI para não deixar resíduo do teste.
5. Toggle `Miniapp Enabled` → `needs_restart` → confirmar reinício → `gatekeeper-suite governor status` mostra pid novo. **OK** — audit registrou "requer reiniciar o daemon"; pid do monitor mudou; com `ENABLED=false` a API/túnel corretamente não sobe (fail-closed) — Mini App mostrou "backend indisponível" como esperado. Religado e reiniciado em seguida para deixar o ambiente no estado normal.
Registrado no roadmap (`docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` §4): `6a **CONCLUÍDA** 2026-09-02 (gate 1-5 ok)`.

- [x] **Step 3: Commit**
```bash
git add miniapp/web/screens_read.js docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "feat: edicao de configuracao na tela da Mini App; fase 6a concluida"
```

---

# FASE 6b — Decision Inbox e formulário de pergunta

### Task 8: `decision_inbox.py`

**Files:**
- Create: `suite_core/miniapp/decision_inbox.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_inbox.py`

**Interfaces:**
- Produces:
  ```python
  OPEN, ANSWERED, CONSUMED, CLOSED = "open", "answered", "consumed", "closed"
  @dataclass(frozen=True)
  class Card: id: str; kind: str; payload: dict; options: list; state: str; ts: float; ttl: float
  def cards_dir(base_dir=None) -> Path                      # suite_dir()/miniapp/cards
  def post_card(kind: str, payload: dict, options: list, ttl_s: float, *, base_dir=None, clock=time.time) -> Card
  def read(card_id: str, *, base_dir=None) -> Optional[dict]   # dict completo ou None (inexistente/ilegivel/id fora da forma)
  def answer(card_id: str, payload: dict, actor: str, *, base_dir=None, clock=time.time) -> bool   # CAS open->answered
  def take(card_id: str, *, base_dir=None, clock=time.time) -> Optional[dict]   # CAS answered->consumed; devolve answer payload
  def close(card_id: str, *, base_dir=None, clock=time.time) -> None            # open->closed (answered/consumed ficam)
  def gc(*, base_dir=None, clock=time.time) -> int                              # remove ts+ttl+600 vencidos; devolve quantos
  ```
  Formato do arquivo: `{"id","kind","payload","options","state","ts","ttl","answer": {"payload","actor","ts"}|null,"state_ts"}`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_inbox.py`:
```python
"""Decision Inbox: um JSON por card, CAS open->answered->consumed, fail-closed na leitura."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import decision_inbox as inbox  # noqa: E402


class Relogio:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): return self.t


class InboxTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="inbox-"))
        self.rel = Relogio()

    def _post(self, **kw):
        return inbox.post_card("question", {"q": 1}, [["a", "b"]], 60.0, base_dir=self.base, clock=self.rel, **kw)

    def test_post_cria_arquivo_0600_com_estado_open(self):
        card = self._post()
        caminho = inbox.cards_dir(self.base) / f"{card.id}.json"
        self.assertTrue(caminho.is_file())
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        self.assertEqual(dados["state"], "open")
        self.assertEqual(dados["kind"], "question")
        self.assertIsNone(dados["answer"])
        self.assertGreaterEqual(len(card.id), 16)

    def test_read_devolve_dict_e_none_para_desconhecido(self):
        card = self._post()
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["id"], card.id)
        self.assertIsNone(inbox.read("naoexiste", base_dir=self.base))
        self.assertIsNone(inbox.read("../../etc/passwd", base_dir=self.base))

    def test_answer_take_close(self):
        card = self._post()
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel), "sem resposta nao ha o que tomar")
        self.assertTrue(inbox.answer(card.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel))
        self.assertFalse(inbox.answer(card.id, {"x": 2}, "987", base_dir=self.base, clock=self.rel), "segunda resposta perde")
        self.assertEqual(inbox.take(card.id, base_dir=self.base, clock=self.rel), {"x": 1})
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel), "take e uma vez so")
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["state"], "consumed")

    def test_close_fecha_open_e_nao_mexe_em_answered(self):
        a = self._post(); b = self._post()
        inbox.answer(b.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel)
        inbox.close(a.id, base_dir=self.base, clock=self.rel)
        inbox.close(b.id, base_dir=self.base, clock=self.rel)
        self.assertEqual(inbox.read(a.id, base_dir=self.base)["state"], "closed")
        self.assertEqual(inbox.read(b.id, base_dir=self.base)["state"], "answered")
        self.assertFalse(inbox.answer(a.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel))

    def test_arquivo_corrompido_e_none_e_answer_false(self):
        card = self._post()
        (inbox.cards_dir(self.base) / f"{card.id}.json").write_text("{nao e json", encoding="utf-8")
        self.assertIsNone(inbox.read(card.id, base_dir=self.base))
        self.assertFalse(inbox.answer(card.id, {}, "987", base_dir=self.base, clock=self.rel))
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel))

    def test_gc_remove_vencidos(self):
        card = self._post()
        self.assertEqual(inbox.gc(base_dir=self.base, clock=self.rel), 0)
        self.rel.t += 60.0 + 600.0 + 1
        self.assertEqual(inbox.gc(base_dir=self.base, clock=self.rel), 1)
        self.assertIsNone(inbox.read(card.id, base_dir=self.base))

    def test_concorrencia_uma_resposta_vence(self):
        card = self._post()
        resultados = []
        def tentar(i):
            resultados.append(inbox.answer(card.id, {"i": i}, "987", base_dir=self.base, clock=self.rel))
        threads = [threading.Thread(target=tentar, args=(i,)) for i in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sum(1 for r in resultados if r), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — FAIL (`ModuleNotFoundError`).

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/decision_inbox.py`:
```python
"""Decision Inbox: onde a Mini App deposita respostas e o laco do hook as recolhe.

Um JSON por card em `suite_dir()/miniapp/cards/<id>.json`, `0o600`, escrito com
`atomic_write_json`; toda mutacao roda sob `FileLease("miniapp-inbox")` com read-compare-write
no MESMO closure — e o mesmo desenho do `_remote_ask_cas` do guardiao, e pelo mesmo motivo: duas
autoridades sobre a mesma decisao e o pior defeito possivel aqui.

Estados: open -> answered (pela API, uma vez) -> consumed (pelo laco do hook, uma vez).
open -> closed quando o fluxo termina por outro caminho (chat/prazo). Silencio nunca vira
resposta; arquivo ilegivel vira None.
"""
from __future__ import annotations

import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ..locks import FileLease
from ..paths import atomic_write_json, load_json, suite_dir

OPEN, ANSWERED, CONSUMED, CLOSED = "open", "answered", "consumed", "closed"
LEASE = "miniapp-inbox"
GC_GRACE_S = 600.0
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


@dataclass(frozen=True)
class Card:
    id: str
    kind: str
    payload: dict
    options: list
    state: str
    ts: float
    ttl: float


def cards_dir(base_dir=None) -> Path:
    return (base_dir or suite_dir()) / "miniapp" / "cards"


def _caminho(card_id: str, base_dir) -> Optional[Path]:
    if not isinstance(card_id, str) or not _ID_RE.match(card_id):
        return None
    return cards_dir(base_dir) / f"{card_id}.json"


def _ler(caminho: Path) -> Optional[dict]:
    dados = load_json(caminho, None)
    return dados if isinstance(dados, dict) and dados.get("id") else None


def post_card(kind: str, payload: dict, options: list, ttl_s: float, *, base_dir=None,
              clock: Callable[[], float] = time.time) -> Card:
    pasta = cards_dir(base_dir)
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pasta, 0o700)
    except OSError:
        pass
    card_id = secrets.token_urlsafe(16)
    agora = float(clock())
    registro = {"id": card_id, "kind": str(kind), "payload": dict(payload or {}),
                "options": list(options or []), "state": OPEN, "ts": agora,
                "ttl": max(1.0, float(ttl_s)), "answer": None, "state_ts": agora}
    atomic_write_json(pasta / f"{card_id}.json", registro, mode=0o600)
    return Card(id=card_id, kind=registro["kind"], payload=registro["payload"],
                options=registro["options"], state=OPEN, ts=agora, ttl=registro["ttl"])


def read(card_id: str, *, base_dir=None) -> Optional[dict]:
    caminho = _caminho(card_id, base_dir)
    return _ler(caminho) if caminho is not None else None


def _cas(card_id: str, base_dir, clock, mutate) -> Optional[dict]:
    """Aplica `mutate(dados) -> bool` sob o lease; devolve os dados gravados ou None."""
    caminho = _caminho(card_id, base_dir)
    if caminho is None:
        return None
    lease = FileLease(LEASE, directory=cards_dir(base_dir), stale_after=10.0)
    if not lease.acquire(timeout=3.0):
        return None
    try:
        dados = _ler(caminho)
        if dados is None or not mutate(dados):
            return None
        dados["state_ts"] = float(clock())
        atomic_write_json(caminho, dados, mode=0o600)
        return dados
    except Exception:
        return None
    finally:
        lease.release()


def answer(card_id: str, payload: dict, actor: str, *, base_dir=None,
           clock: Callable[[], float] = time.time) -> bool:
    def _mut(dados: dict) -> bool:
        if dados.get("state") != OPEN:
            return False
        dados["state"] = ANSWERED
        dados["answer"] = {"payload": dict(payload or {}), "actor": str(actor), "ts": float(clock())}
        return True
    return _cas(card_id, base_dir, clock, _mut) is not None


def take(card_id: str, *, base_dir=None, clock: Callable[[], float] = time.time) -> Optional[dict]:
    def _mut(dados: dict) -> bool:
        if dados.get("state") != ANSWERED:
            return False
        dados["state"] = CONSUMED
        return True
    gravado = _cas(card_id, base_dir, clock, _mut)
    if gravado is None:
        return None
    resposta = gravado.get("answer") or {}
    carga = resposta.get("payload")
    return dict(carga) if isinstance(carga, dict) else {}


def close(card_id: str, *, base_dir=None, clock: Callable[[], float] = time.time) -> None:
    def _mut(dados: dict) -> bool:
        if dados.get("state") != OPEN:
            return False
        dados["state"] = CLOSED
        return True
    _cas(card_id, base_dir, clock, _mut)


def gc(*, base_dir=None, clock: Callable[[], float] = time.time) -> int:
    pasta = cards_dir(base_dir)
    if not pasta.is_dir():
        return 0
    agora = float(clock())
    removidos = 0
    for caminho in pasta.glob("*.json"):
        dados = _ler(caminho)
        try:
            vencimento = float((dados or {}).get("ts") or 0) + float((dados or {}).get("ttl") or 0) + GC_GRACE_S
        except (TypeError, ValueError):
            vencimento = 0.0
        if dados is None or agora >= vencimento:
            try:
                caminho.unlink()
                removidos += 1
            except OSError:
                pass
    return removidos
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/decision_inbox.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_inbox.py -q` → 7 passed. (Se `test_concorrencia` falhar com `FileLease` no Windows por `PermissionError` em `unlink` de lock stale: não é stale aqui; se persistir → E1.)

- [x] **Step 5: Commit**
```bash
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/decision_inbox.py scripts/verify-npm-package.js tests/test_miniapp_inbox.py
git commit -m "feat: Decision Inbox com CAS para respostas da Mini App"
```

---

### Task 9: Rotas `cards/{id}` e `cards/{id}/answer`; `poll_cap.py`

**Files:**
- Create: `suite_core/miniapp/poll_cap.py`
- Modify: `suite_core/miniapp/routes.py`
- Modify: `scripts/verify-npm-package.js`
- Test: `tests/test_miniapp_routes.py`

**Interfaces:**
- Produces:
  ```python
  # poll_cap.py
  def poll_cap_s(default: int = 25) -> int   # int(effective("GATEKEEPER_MINIAPP_POLL_CAP_S")) grampeado [2,25]; erro -> default
  # routes.py
  ROUTE_CARDS_PREFIX = ROUTE_PREFIX + "cards/"
  def card_get(verified, body, suffix) -> Tuple[int, dict]      # GET cards/<id>          -> 200 {ok, id, kind, payload, options, state} | 404
  def card_answer(verified, body, suffix) -> Tuple[int, dict]   # POST cards/<id>/answer  -> 200 {ok} | 404 | 409 {code: not_open} | 400 {code: bad_answer}
  ```
  Validação de forma em `card_answer` por `kind`: `question` → `body["answers"]` é dict `{str(indice_pergunta): [int,...]}` com **exatamente** `len(options)` chaves e cada índice em `range(len(options[q]))`; `plan` → `body["value"] in options` e `feedback` string ≤ 4000; `permission` → `body["decision"] in options`. O sufixo de `cards/<id>/answer` chega como `"<id>/answer"` — o `_SUFFIX_RE` do servidor não aceita `/`; por isso **registrar duas rotas de prefixo**: `GET cards/` (sufixo `<id>`) e `POST cards-answer/` (sufixo `<id>`). Rota final: `POST /v1/miniapp/cards-answer/<id>`.

- [x] **Step 1: Teste** — anexar em `tests/test_miniapp_routes.py`:
```python
class CardRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cards-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _card(self, kind="question", options=None, payload=None):
        from suite_core.miniapp import decision_inbox as inbox
        return inbox.post_card(kind, payload or {"questions": [{"header": "H", "options": ["A", "B"]}]},
                               options if options is not None else [["A", "B"]], 60.0)

    def test_get_card_open(self):
        card = self._card()
        status, corpo = routes.card_get(VERIFIED, {}, card.id)
        self.assertEqual(status, 200)
        self.assertEqual((corpo["id"], corpo["kind"], corpo["state"]), (card.id, "question", "open"))

    def test_get_card_inexistente_e_404(self):
        self.assertEqual(routes.card_get(VERIFIED, {}, "x" * 20)[0], 404)

    def test_answer_question_valida_forma(self):
        card = self._card()
        self.assertEqual(routes.card_answer(VERIFIED, {"answers": {"0": [5]}}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"answers": {}}, card.id)[0], 400)
        status, corpo = routes.card_answer(VERIFIED, {"answers": {"0": [1]}}, card.id)
        self.assertEqual((status, corpo["ok"]), (200, True))
        status, corpo = routes.card_answer(VERIFIED, {"answers": {"0": [0]}}, card.id)
        self.assertEqual((status, corpo["code"]), (409, "not_open"))

    def test_answer_plan(self):
        card = self._card(kind="plan", options=["execute", "modify"], payload={})
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "auto_review"}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "modify", "feedback": "x" * 5000}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "modify", "feedback": "trocar y"}, card.id)[0], 200)

    def test_answer_permission(self):
        card = self._card(kind="permission", options=["a", "d", "l"], payload={})
        self.assertEqual(routes.card_answer(VERIFIED, {"decision": "A"}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"decision": "d"}, card.id)[0], 200)

    def test_get_card_answered_mostra_estado(self):
        card = self._card(kind="plan", options=["execute"], payload={})
        routes.card_answer(VERIFIED, {"value": "execute"}, card.id)
        self.assertEqual(routes.card_get(VERIFIED, {}, card.id)[1]["state"], "answered")

    def test_register_all_registra_cards(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/cards/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/cards-answer/*"), s.rotas)


class PollCapTests(unittest.TestCase):
    def test_default_e_grampeado(self):
        from suite_core.miniapp import poll_cap
        with mock.patch("suite_core.config_registry.effective", return_value=("5", "default")):
            self.assertEqual(poll_cap.poll_cap_s(), 5)
        with mock.patch("suite_core.config_registry.effective", return_value=("1", "x")):
            self.assertEqual(poll_cap.poll_cap_s(), 2)
        with mock.patch("suite_core.config_registry.effective", return_value=("99", "x")):
            self.assertEqual(poll_cap.poll_cap_s(), 25)
        with mock.patch("suite_core.config_registry.effective", side_effect=RuntimeError):
            self.assertEqual(poll_cap.poll_cap_s(), 25)
```

- [x] **Step 2: Rodar** — FAIL (`AttributeError: card_get`).

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/poll_cap.py`:
```python
"""Cadencia do getUpdates enquanto ha um card da Mini App aberto (decisao do dono, C2)."""
from __future__ import annotations


def poll_cap_s(default: int = 25) -> int:
    try:
        from ..config_registry import effective
        valor = int(float(effective("GATEKEEPER_MINIAPP_POLL_CAP_S")[0]))
    except Exception:
        return int(default)
    return max(2, min(25, valor))
```
Em `routes.py`, adicionar (antes de `register_all`):
```python
ROUTE_CARDS_PREFIX = ROUTE_PREFIX + "cards/"
ROUTE_CARDS_ANSWER_PREFIX = ROUTE_PREFIX + "cards-answer/"
FEEDBACK_MAX = 4000


def card_get(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    return 200, {"ok": True, "id": dados["id"], "kind": dados.get("kind"), "payload": dados.get("payload") or {},
                 "options": dados.get("options") or [], "state": dados.get("state")}


def _validate_answer(kind: str, options: list, body: dict):
    """Devolve o payload normalizado ou None quando a forma nao bate com as opcoes do card."""
    if kind == "question":
        respostas = body.get("answers")
        if not isinstance(respostas, dict) or len(respostas) != len(options):
            return None
        saida = {}
        for indice_q, opcoes in enumerate(options):
            escolha = respostas.get(str(indice_q))
            if not isinstance(escolha, list) or not escolha:
                return None
            try:
                escolhidos = sorted({int(x) for x in escolha})
            except (TypeError, ValueError):
                return None
            if any(not 0 <= i < len(opcoes) for i in escolhidos):
                return None
            saida[str(indice_q)] = escolhidos
        return {"answers": saida}
    if kind == "plan":
        valor = str(body.get("value") or "")
        feedback = str(body.get("feedback") or "")
        if valor not in options or len(feedback) > FEEDBACK_MAX:
            return None
        return {"value": valor, "feedback": feedback}
    if kind == "permission":
        decisao = str(body.get("decision") or "")
        if decisao not in options:
            return None
        return {"decision": decisao}
    return None


def card_answer(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    if dados.get("state") != inbox.OPEN:
        return 409, {"ok": False, "code": "not_open"}
    carga = _validate_answer(str(dados.get("kind")), list(dados.get("options") or []), body)
    if carga is None:
        return 400, {"ok": False, "code": "bad_answer"}
    if not inbox.answer(card_id, carga, str(verified.user_id)):
        return 409, {"ok": False, "code": "not_open"}
    return 200, {"ok": True}
```
E em `register_all`:
```python
    server.add_prefix_route("GET", ROUTE_CARDS_PREFIX, card_get)
    server.add_prefix_route("POST", ROUTE_CARDS_ANSWER_PREFIX, card_answer)
```
`verify-npm-package.js`: `+ 'suite_core/miniapp/poll_cap.py',`.

- [x] **Step 4: Rodar + commit**
```bash
python -m pytest tests/test_miniapp_routes.py -q
python -m pytest tests/ -q && node scripts/verify-npm-package.js
git add suite_core/miniapp/poll_cap.py suite_core/miniapp/routes.py scripts/verify-npm-package.js tests/test_miniapp_routes.py
git commit -m "feat: rotas de cards do Decision Inbox e poll cap"
```

---

### Task 10: `_question_ask_remote` observa o inbox (4 pontos cirúrgicos em `gatekeeper.py`)

**Files:**
- Modify: `gatekeeper/gatekeeper.py` — `_question_keyboard` (linhas 7286-7300) e `_question_ask_remote` (7398-7565). **Qualquer outra linha → E4.**
- Test: `tests/test_miniapp_question_remote.py`

**Verificação prévia obrigatória (E2 se falhar):**
```bash
grep -n "^def _question_keyboard\|^def _question_ask_remote\|token = secrets.token_hex(3)\|while not answered:\|wait = int(min(25, max(1, remaining)))\|keyboard = _question_keyboard(question, token, index, options, selected)\|resolved = len(chosen) == total" gatekeeper/gatekeeper.py
```
Esperado: 7 linhas, na ordem 7286, 7398, 7415, ~7467, ~7472 (dentro de `_question_ask_remote`; a mesma expressão existe também no laço de permissão ~8226 — **não** tocar nessa), ~7437, ~7553.

**Interfaces:**
- Produces: `_question_keyboard(question, token, index, options, selected, extra_rows=())`; helpers de módulo `_miniapp_question_card(questions, context)`, `_miniapp_take_answers(card_id, questions)`, `_miniapp_close_card(card_id)`, `_miniapp_poll_cap()`; constante `MINIAPP_FLOW_QUESTION = "question"`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_question_remote.py`:
```python
"""`_question_ask_remote` + Decision Inbox: default byte-identico; resposta da Mini App honrada."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location("qg_miniapp_q", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_miniapp_q"] = mod
    spec.loader.exec_module(mod)
    return mod


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.qg = type(self).qg
        self.tmp = Path(tempfile.mkdtemp(prefix="qmini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.salvo = (self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api)
        self.enviados = []
        self.polls = []

        def _tg(m, p, t, **_kw):
            if m == "sendMessage":
                self.enviados.append(p)
                return {"ok": True, "result": {"message_id": 9}}
            if m == "getUpdates":
                self.polls.append(p)
                return {"ok": True, "result": []}
            return {"ok": True}
        self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api = "mock", "123", _tg

    def tearDown(self):
        self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api = self.salvo
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    Q = [{"header": "H", "question": "Q?", "options": [{"label": "A"}, {"label": "B"}]}]


class DefaultTests(Base):
    def test_sem_miniapp_teclado_identico_e_poll_de_25(self):
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            res = self.qg._question_ask_remote(self.Q, time.time() + 0.6, "")
        self.assertIsNone(res)
        linhas = self.enviados[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(linhas), 3)  # A, B, terminal
        self.assertTrue(all("web_app" not in b for r in linhas for b in r))


class MiniAppTests(Base):
    def _ligada(self):
        return mock.patch.multiple("suite_core.miniapp.flags", surface_for=mock.DEFAULT), \
            mock.patch("suite_core.miniapp.deeplink.web_app_row",
                       return_value=[{"text": "📱", "web_app": {"url": "https://x.y/#screen=question&card=ID"}}])

    def test_com_miniapp_teclado_ganha_uma_linha_e_card_e_postado(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 0.6, "")
        self.assertIsNone(res)
        linhas = self.enviados[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(linhas), 4)
        self.assertIn("web_app", linhas[3][0])
        cards = list(inbox.cards_dir().glob("*.json"))
        self.assertEqual(len(cards), 1)
        self.assertEqual(inbox.read(cards[0].stem)["state"], "closed", "prazo vencido fecha o card")
        self.assertTrue(all(p["timeout"] <= 2 for p in self.polls), "poll limitado ao cap com card aberto")

    def test_resposta_da_miniapp_e_honrada(self):
        from suite_core.miniapp import decision_inbox as inbox
        respondido = {"feito": False}
        original_tg = self.qg._tg_api

        def _tg(m, p, t, **_kw):
            if m == "getUpdates" and "offset" in p and not respondido["feito"]:
                card = list(inbox.cards_dir().glob("*.json"))[0].stem
                inbox.answer(card, {"answers": {"0": [1]}}, "123")
                respondido["feito"] = True
            return original_tg(m, p, t)
        self.qg._tg_api = _tg
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 10, "")
        self.assertEqual(res, {0: [1]})

    def test_resposta_malformada_no_card_e_ignorada(self):
        from suite_core.miniapp import decision_inbox as inbox
        original_tg = self.qg._tg_api
        feito = {"x": False}

        def _tg(m, p, t, **_kw):
            if m == "getUpdates" and "offset" in p and not feito["x"]:
                card = list(inbox.cards_dir().glob("*.json"))[0].stem
                # grava direto, pulando a validacao da rota: o hook TEM de revalidar
                inbox.answer(card, {"answers": {"0": [7]}}, "123")
                feito["x"] = True
            return original_tg(m, p, t)
        self.qg._tg_api = _tg
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 1.0, "")
        self.assertIsNone(res)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_question_remote.py -q` → `DefaultTests` passa; `MiniAppTests` falham (teclado com 3 linhas; nenhum card).

- [x] **Step 3: Helpers de módulo** — em `gatekeeper/gatekeeper.py`, **imediatamente antes** da linha `def _question_keyboard(question: dict, token: str, index: int,` (7286), inserir:
```python
MINIAPP_FLOW_QUESTION = "question"


def _miniapp_poll_cap() -> int:
    """Cadencia do getUpdates com card da Mini App aberto (C2). Sem suite_core: 25 (o de hoje)."""
    try:
        from suite_core.miniapp.poll_cap import poll_cap_s
        return int(poll_cap_s(25))
    except Exception:
        return 25


def _miniapp_question_card(questions: List[dict], context: str):
    """(card_id, linha_web_app) quando a Mini App e a superficie do formulario; senao ("", None).

    Guarda de import: o guardiao roda como arquivo unico e `suite_core.miniapp` pode nao existir —
    nesse caso o formulario e exatamente o de antes do arco."""
    try:
        from suite_core.miniapp import decision_inbox as inbox
        from suite_core.miniapp.deeplink import web_app_row
        from suite_core.miniapp.flags import surface_for
        if surface_for(MINIAPP_FLOW_QUESTION) != "miniapp":
            return "", None
        opcoes = [[str(o.get("label") or "") for o in _question_options(q)] for q in questions]
        payload = {"questions": [{"header": str(q.get("header") or ""),
                                  "question": str(q.get("question") or ""),
                                  "multiSelect": bool(q.get("multiSelect")),
                                  "options": [{"label": str(o.get("label") or ""),
                                               "description": str(o.get("description") or "")}
                                              for o in _question_options(q)]} for q in questions],
                   "context": redact(str(context or ""))[:QUESTION_CONTEXT_CHARS or 1500]}
        card = inbox.post_card("question", payload, opcoes, float(REMOTE_TIMEOUT))
        linha = web_app_row(MINIAPP_FLOW_QUESTION, card_id=card.id)
        return card.id, linha
    except Exception as e:
        log(f"[QUESTION] miniapp indisponivel ({type(e).__name__}); formulario so no chat")
        return "", None


def _miniapp_take_answers(card_id: str, questions: List[dict]) -> Optional[dict]:
    """Resposta do card REVALIDADA contra as perguntas: len == total, indices em range, uma
    escolha em pergunta simples. A API ja validou; o hook valida DE NOVO porque e ele quem decide."""
    if not card_id:
        return None
    try:
        from suite_core.miniapp import decision_inbox as inbox
        carga = inbox.take(card_id)
    except Exception:
        return None
    if not isinstance(carga, dict):
        return None
    respostas = carga.get("answers")
    if not isinstance(respostas, dict) or len(respostas) != len(questions):
        return None
    saida: dict = {}
    for indice, question in enumerate(questions):
        options = _question_options(question)
        escolha = respostas.get(str(indice))
        if not isinstance(escolha, list) or not escolha:
            return None
        try:
            picks = sorted({int(x) for x in escolha})
        except (TypeError, ValueError):
            return None
        if any(not 0 <= p < len(options) for p in picks):
            return None
        if not question.get("multiSelect") and len(picks) != 1:
            return None
        saida[indice] = picks
    return saida


def _miniapp_close_card(card_id: str) -> None:
    if not card_id:
        return
    try:
        from suite_core.miniapp import decision_inbox as inbox
        inbox.close(card_id)
    except Exception:
        pass


```
(`_question_options`, `redact`, `log`, `QUESTION_CONTEXT_CHARS`, `REMOTE_TIMEOUT`, `List`, `Optional` já existem no módulo — `tests/test_no_undefined_globals.py` confirma; se `QUESTION_CONTEXT_CHARS` não existir com esse nome, `grep -n "^QUESTION_CONTEXT_CHARS" gatekeeper/gatekeeper.py` e usar o nome real — E2 se ausente.)

- [x] **Step 4: `_question_keyboard`** — trocar a assinatura (linha 7286-7287):
```python
def _question_keyboard(question: dict, token: str, index: int,
                       options: List[dict], selected: set) -> dict:
```
por
```python
def _question_keyboard(question: dict, token: str, index: int,
                       options: List[dict], selected: set, extra_rows=()) -> dict:
```
e, no fim da função, localizar o `return {"inline_keyboard": rows}` (após `rows.append(footer)`) e trocar por:
```python
    for extra in extra_rows or ():
        if extra:
            rows.append(list(extra))
    return {"inline_keyboard": rows}
```
(se a função terminar com `rows.append(footer)` seguido de `return {"inline_keyboard": rows}`, o `for` entra entre os dois.)

- [x] **Step 5: `_question_ask_remote` — 4 pontos**

**(1)** Após a linha `token = secrets.token_hex(3)` (7415), inserir:
```python
    # Arco C (6b): card da Mini App e a linha web_app. Com a flag em `chat`, ("", None) e nada
    # abaixo muda — teclado, cadencia e desfecho identicos aos de antes.
    _card_id, _linha_miniapp = _miniapp_question_card(questions, context)
    _extra_rows = [_linha_miniapp] if _linha_miniapp else []
```
**(2)** Trocar (dentro do `for index, question in enumerate(questions):`, ~7437):
```python
            keyboard = _question_keyboard(question, token, index, options, selected)
```
por
```python
            keyboard = _question_keyboard(question, token, index, options, selected,
                                          extra_rows=_extra_rows if index == 0 else ())
```
**(3)** Logo após `while not answered:` (~7467) e **antes** de `remaining = deadline - time.time()`, inserir:
```python
                # Arco C (6b): resposta depositada pela Mini App vence a espera. Revalidada aqui.
                _da_miniapp = _miniapp_take_answers(_card_id, questions)
                if _da_miniapp is not None:
                    chosen.clear()
                    chosen.update(_da_miniapp)
                    for _i, _q in enumerate(questions):
                        _ops = _question_options(_q)
                        _labels = ", ".join(str(_ops[p].get("label")) for p in _da_miniapp[_i])
                        done.append(f"{_q.get('header') or ''}: {_labels}".strip(": "))
                    log("[QUESTION] respondido pela Mini App")
                    return chosen
```
(O `finally` já faz `_question_finish` com o resumo quando `len(chosen) == len(questions)` — vale para esta saída.)
**(4)** Trocar (~7472, **a ocorrência dentro de `_question_ask_remote`**):
```python
                wait = int(min(25, max(1, remaining)))
```
por
```python
                wait = int(min(_miniapp_poll_cap() if _card_id else 25, max(1, remaining)))
```
**(5)** No `finally` da função, **antes** de `if message_id is not None:`, inserir:
```python
        _miniapp_close_card(_card_id)
```

- [x] **Step 6: Rodar**
```bash
python -m pytest tests/test_miniapp_question_remote.py tests/test_question_context_plan_ready.py tests/test_no_undefined_globals.py tests/test_gatekeeper_hardening.py tests/test_i18n.py -q
```
Expected: tudo passa. `test_i18n::test_fallback_local_cobre_o_catalogo_inteiro` não é afetado (nenhuma chave i18n nova aqui — o rótulo do botão vem de `web_app_row`).

- [x] **Step 7: Suíte + commit** *(verificação prévia: linhas citadas bateram com drift uniforme de +1, sem função renomeada — não é E2. Suíte encontrou 1 falha pré-existente e não relacionada, `ConfigRouteTests::test_forma_e_mascaramento`, causada por `GATEKEEPER_UI_LANGUAGE=pt` real no ambiente desta máquina — commitada separadamente em `d98ff1a` como correção de isolamento de teste, fora do escopo desta task)*
```bash
python -m pytest tests/ -q
git add gatekeeper/gatekeeper.py tests/test_miniapp_question_remote.py
git commit -m "feat: formulario de pergunta observa o Decision Inbox da Mini App"
```

---

### Task 11: Tela `question` no `app.js` + gate 6b

**Files:**
- Modify: `miniapp/web/app.js`

- [x] **Step 1: `app.js`** — adicionar: *(divergência mecânica, mesma família da Task 4: sem `renderScreen(screen, params)`/`case`; aplicado como `SCREENS.question = function (ctx, root, h)`, `ctx.card` no lugar de `params.card`, `h.api`/`h.el` no lugar de `apiFetch`; erro de `h.api` vem como `Error('http_'+status)`, sem corpo — suficiente aqui pois só o status importa (409 vs resto), ver ESC-20260902-01)*
```javascript
async function renderQuestion(root, params) {
  root.textContent = "";
  const cardId = params.card || "";
  const { status, json } = await apiFetch("/v1/miniapp/cards/" + encodeURIComponent(cardId), { method: "GET" });
  if (status !== 200 || !json || !json.ok) { const p = document.createElement("p"); p.textContent = "Pergunta indisponível — responda pelo chat."; root.appendChild(p); return; }
  if (json.state !== "open") { const p = document.createElement("p"); p.textContent = "Esta pergunta já foi respondida."; root.appendChild(p); return; }
  const qs = (json.payload && json.payload.questions) || [];
  if (json.payload && json.payload.context) { const ctx = document.createElement("pre"); ctx.className = "ctx"; ctx.textContent = json.payload.context; root.appendChild(ctx); }
  const form = document.createElement("form");
  qs.forEach((q, qi) => {
    const fs = document.createElement("fieldset");
    const lg = document.createElement("legend"); lg.textContent = (q.header ? q.header + " — " : "") + q.question; fs.appendChild(lg);
    q.options.forEach((o, oi) => {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = q.multiSelect ? "checkbox" : "radio"; input.name = "q" + qi; input.value = String(oi);
      label.appendChild(input); label.appendChild(document.createTextNode(" " + o.label + (o.description ? " — " + o.description : "")));
      fs.appendChild(label);
    });
    form.appendChild(fs);
  });
  root.appendChild(form);
  const mb = Telegram.WebApp.MainButton;
  mb.setText("Enviar resposta"); mb.show();
  mb.onClick(async () => {
    const answers = {};
    let ok = true;
    qs.forEach((q, qi) => {
      const marcados = Array.from(form.querySelectorAll('input[name="q' + qi + '"]:checked')).map((i) => Number(i.value));
      if (!marcados.length) ok = false;
      answers[String(qi)] = marcados;
    });
    if (!ok) { Telegram.WebApp.showAlert("Responda todas as perguntas."); return; }
    mb.showProgress();
    const r = await apiFetch("/v1/miniapp/cards-answer/" + encodeURIComponent(cardId), { method: "POST", body: { answers } });
    mb.hideProgress();
    if (r.status === 200) { Telegram.WebApp.HapticFeedback.notificationOccurred("success"); Telegram.WebApp.close(); }
    else if (r.status === 409) Telegram.WebApp.showAlert("Já respondida pelo chat.");
    else Telegram.WebApp.showAlert("Não foi possível enviar (HTTP " + r.status + "). Responda pelo chat.");
  });
}
```
Em `renderScreen`: `case "question": return renderQuestion(document.getElementById("app"), params);`.

- [x] **Step 2: Publicar; gate 6b** (com `FLOW_QUESTION=miniapp`, testado via script `_question_ask_remote()` real com credenciais reais, sem usar o `AskUserQuestion` da própria sessão — mesmo padrão do gate da Fase 5):
1. Disparar a pergunta → chat mostra com 4ª linha `📱`. **OK** — confirmado pelo dono.
2. Abrir Mini App → marcar opção → Enviar → app fecha; terminal recebe a resposta (`resultado: {0: [1]}`). **OK** — confirmado pelo dono.
3. Repetir 1; responder **no chat**; tentar reabrir a Mini App → **OK** no nível do servidor (card confirmado `closed` no disco); a tela da Mini App em si só busca de novo em load fresco (mesma característica das outras telas, não é bug desta task) — dono viu o formulário antigo ainda renderizado por não ter recarregado a página.
4. Repetir 1 com prazo curto (60s); esperar o prazo → `resultado: None`; card confirmado `closed` no disco. **OK**.
5. `FLOW_QUESTION=chat` → mensagem sem 4ª linha (confirmado pelo dono); `getUpdates` volta a 25s (por código: sem `_card_id`, o `min(...)` cai no ramo `25`, já coberto por `DefaultTests::test_sem_miniapp_teclado_identico_e_poll_de_25`).
Registrado `6b **CONCLUÍDA**` no roadmap do spec (§4).

- [x] **Step 3: Commit**
```bash
git add miniapp/web/app.js docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "feat: formulario de pergunta na Mini App; fase 6b concluida"
```

---

# FASE 6c — Decisão do plano pela Mini App

### Task 12: `RemoteInteractionBridge.ask(inbox_token=)` e `ask_decision` com card

**Files:**
- Modify: `governor/remote.py` — `ask` (assinatura, laço `while time.time() < deadline:`)
- Modify: `plan_review/telegram.py` — `ask_decision`, `_miniapp_rows`
- Test: `tests/test_miniapp_bridge_ask.py`, `tests/test_plan_review_telegram.py`

**Interfaces:**
- Produces: `ask(prompt, options, *, extra_rows=(), inbox_token: str = "") -> Optional[str]` — com `inbox_token`, cada iteração chama `decision_inbox.take(inbox_token)` **antes** do `getUpdates`; se vier `{"value": v, ...}` com `v` entre os `options`, limpa o teclado (`editMessageReplyMarkup` vazio na `message_id` enviada) e devolve `v`; guarda `self._last_inbox_answer = payload` para o chamador ler `feedback`. `wait = min(poll_cap, 25, ...)` só com `inbox_token`. `ask_decision` posta `card kind="plan"` com `options=[EXECUTE, MODIFY, (AUTO_REVIEW)]`, payload `{hash, round, goal_hint, plan_file_path}` (**sem** o texto do plano — a tela lê `plan/current`), passa `inbox_token=card.id`, fecha o card no `finally`; `MODIFY` vindo do card já traz `feedback`.

- [x] **Step 1: Teste** — anexar em `tests/test_miniapp_bridge_ask.py`:
```python
class InboxTokenTests(unittest.TestCase):
    def setUp(self):
        import os, tempfile
        self.tmp = tempfile.mkdtemp(prefix="bridge-inbox-")
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp

    def tearDown(self):
        import os, shutil
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_resposta_do_card_vence_e_limpa_teclado(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = inbox.post_card("plan", {}, ["execute", "modify"], 60.0)

        class T:
            def __init__(self): self.chamadas = []
            def __call__(self, m, p, t):
                self.chamadas.append((m, p))
                if m == "getUpdates":
                    return {"ok": True, "result": []}
                if m == "sendMessage":
                    return {"ok": True, "result": {"message_id": 77}}
                return {"ok": True}
        t = T()
        inbox.answer(card.id, {"value": "modify", "feedback": "trocar x"}, "42")
        ponte = _ponte(t)
        from unittest import mock
        with mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            r = ponte.ask("p", [("E", "execute"), ("M", "modify")], inbox_token=card.id)
        self.assertEqual(r, "modify")
        self.assertEqual(ponte._last_inbox_answer.get("feedback"), "trocar x")
        edits = [p for m, p in t.chamadas if m == "editMessageReplyMarkup"]
        self.assertEqual(edits[0]["message_id"], 77)
        self.assertEqual(edits[0]["reply_markup"], {"inline_keyboard": []})
        polls = [p for m, p in t.chamadas if m == "getUpdates" and "offset" in p]
        self.assertTrue(all(p["timeout"] <= 2 for p in polls))

    def test_valor_fora_das_opcoes_e_ignorado(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = inbox.post_card("plan", {}, ["execute"], 60.0)
        inbox.answer(card.id, {"value": "auto_review"}, "42")
        t = TransporteFalso()  # responde execute pelo chat no 1o poll
        r = _ponte(t).ask("p", [("E", "execute")], inbox_token=card.id)
        self.assertEqual(r, "execute")
```
E em `tests/test_plan_review_telegram.py`, classe nova no fim:
```python
class AskDecisionCardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-card-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_miniapp_chamada_identica(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        canal = tg.PlanDecisionChannel(ponte)
        from unittest import mock
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            r = canal.ask_decision("p", context={"revision_hash": "h", "round": 1})
        self.assertEqual(r.kind, tg.EXECUTE)
        self.assertEqual(list(ponte.perguntas[0].keys()), ["prompt", "options"])

    def test_com_miniapp_posta_card_e_feedback_vem_do_card(self):
        from suite_core.miniapp import decision_inbox as inbox
        from unittest import mock

        class PonteInbox(PontoFalso):
            def ask(self, prompt, options, *, extra_rows=(), inbox_token=""):
                self.perguntas.append({"prompt": prompt, "options": list(options),
                                       "extra_rows": list(extra_rows), "inbox_token": inbox_token})
                inbox.answer(inbox_token, {"value": tg.MODIFY, "feedback": "mude y"}, "42")
                self._last_inbox_answer = inbox.take(inbox_token)
                return tg.MODIFY
        ponte = PonteInbox()
        canal = tg.PlanDecisionChannel(ponte)
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x/"}}]):
            r = canal.ask_decision("p", context={"revision_hash": "h", "round": 1,
                                                 "goal_hint": "", "plan_file_path": ""})
        self.assertEqual((r.kind, r.feedback), (tg.MODIFY, "mude y"))
        self.assertTrue(ponte.perguntas[0]["inbox_token"])
        self.assertEqual(len(ponte.perguntas[0]["extra_rows"]), 1)
        card = inbox.read(ponte.perguntas[0]["inbox_token"])
        self.assertEqual(card["kind"], "plan")
        self.assertEqual(card["options"], [tg.EXECUTE, tg.MODIFY])
        self.assertNotIn("plan", card["payload"], "texto do plano nao vai para o card")
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_bridge_ask.py tests/test_plan_review_telegram.py -q` → falhas `unexpected keyword argument 'inbox_token'`.

- [x] **Step 3: `governor/remote.py`** — assinatura:
```python
    def ask(self, prompt: str, options: Sequence[Tuple[str, str]], *,
            extra_rows: Sequence[list] = (), inbox_token: str = "") -> Optional[str]:
```
Após `if not transport: return None` (início de `ask`), inserir:
```python
        self._last_inbox_answer: dict = {}
        valores = {value for _label, value in options}
```
Após `sent = transport("sendMessage", ...)` / `if not sent.get("ok"): return None` (dentro do `try`), inserir (ainda dentro do `try`, após o `if`):
```python
                _sent_result = sent.get("result") if isinstance(sent.get("result"), dict) else {}
                message_id_enviado = _sent_result.get("message_id")
```
Trocar o laço:
```python
            deadline = time.time() + self._timeout
            while time.time() < deadline:
                wait = int(min(25, max(1, deadline - time.time())))
```
por
```python
            deadline = time.time() + self._timeout
            cap = 25
            if inbox_token:
                try:
                    from suite_core.miniapp.poll_cap import poll_cap_s
                    cap = poll_cap_s(25)
                except Exception:
                    cap = 25
            while time.time() < deadline:
                # Arco C (6c): resposta depositada pela Mini App vence a espera. Valor fora das
                # opcoes e descartado — a API valida, mas quem decide revalida.
                if inbox_token:
                    try:
                        from suite_core.miniapp import decision_inbox as inbox
                        carga = inbox.take(inbox_token)
                    except Exception:
                        carga = None
                    if isinstance(carga, dict) and str(carga.get("value") or "") in valores:
                        self._last_inbox_answer = dict(carga)
                        try:
                            if message_id_enviado:
                                transport("editMessageReplyMarkup", {"chat_id": self._chat_id, "message_id": message_id_enviado, "reply_markup": {"inline_keyboard": []}}, 10)
                        except Exception:
                            pass
                        return str(carga["value"])
                wait = int(min(cap, max(1, deadline - time.time())))
```

- [x] **Step 4: `plan_review/telegram.py`** — substituir `ask_decision` e `_miniapp_rows` (da Task 3) por:
```python
    def ask_decision(self, prompt: str, *, offer_panel: bool = False,
                     context: Optional[dict] = None) -> Answer:
        """Mostra os botões e espera. Sem resposta no prazo devolve `Answer()` vazio.

        `context` (Arco C) liga a Mini App: linha `web_app` e card no Decision Inbox. `None`, ou
        flag em `chat`, = comportamento anterior ao arco, byte a byte.
        """
        opcoes = [("▶ Executar", EXECUTE), ("✏ Modificar", MODIFY)]
        if offer_panel:
            # Só é oferecido quando o painel automático existe. Um botão que responde "ainda não
            # disponível" é ruído, e pior: deixaria o ciclo parado em REVIEWING sem revisor.
            opcoes.append(("🔍 Auto revisar", AUTO_REVIEW))
        card_id, extra_rows = self._miniapp_card(context, [v for _l, v in opcoes])
        try:
            try:
                if card_id:
                    escolha = self._get_bridge().ask(prompt, opcoes, extra_rows=extra_rows,
                                                     inbox_token=card_id)
                else:
                    escolha = self._get_bridge().ask(prompt, opcoes)
            except Exception:
                return Answer()
            if escolha not in (EXECUTE, MODIFY, AUTO_REVIEW):
                return Answer()
            if escolha != MODIFY:
                return Answer(kind=escolha)
            # Vindo da Mini App, o feedback ja chegou no card; do chat, segue a captura de texto.
            do_card = getattr(self._get_bridge(), "_last_inbox_answer", None) or {}
            if card_id and str(do_card.get("value") or "") == MODIFY:
                return Answer(kind=MODIFY, feedback=str(do_card.get("feedback") or ""))
            texto = self.ask_text("✏ Escreva o que deve mudar no plano. "
                                 "A execução continua bloqueada até você responder.")
            # Sem o texto não há correção a entregar, mas a intenção de modificar já foi registrada:
            # devolver `modify` sem feedback ainda mantém o plano preso, que é o certo.
            return Answer(kind=MODIFY, feedback=texto or "")
        finally:
            if card_id:
                try:
                    from suite_core.miniapp import decision_inbox as inbox
                    inbox.close(card_id)
                except Exception:
                    pass

    def _miniapp_card(self, context: Optional[dict], options: list):
        """(card_id, extra_rows) quando a Mini App e a superficie do fluxo `plan`; senao ("", []).

        O card NAO carrega o texto do plano (privacidade — a tela le `plan/current`, que confere
        o hash). Guarda de import: sem `suite_core.miniapp`, teclado de sempre."""
        if not context:
            return "", []
        try:
            from suite_core.miniapp import decision_inbox as inbox
            from suite_core.miniapp.deeplink import web_app_row
            from suite_core.miniapp.flags import surface_for
            if surface_for("plan") != "miniapp":
                return "", []
            card = inbox.post_card("plan", {
                "hash": str(context.get("revision_hash") or ""),
                "round": int(context.get("round") or 0),
                "goal_hint": str(context.get("goal_hint") or ""),
                "plan_file_path": str(context.get("plan_file_path") or ""),
            }, list(options), float(self._timeout))
            linha = web_app_row("plan", card_id=card.id)
            return card.id, ([linha] if linha else [])
        except Exception:
            return "", []
```

- [x] **Step 5: Rodar**
```bash
python -m pytest tests/test_miniapp_bridge_ask.py tests/test_plan_review_telegram.py tests/test_plan_gate.py tests/test_plan_gate_fail_closed.py -q
```

- [x] **Step 6: Suíte + commit**
```bash
python -m pytest tests/ -q
git add governor/remote.py plan_review/telegram.py tests/test_miniapp_bridge_ask.py tests/test_plan_review_telegram.py
git commit -m "feat: decisao de plano pela Mini App via Decision Inbox"
```

---

### Task 13: Decisão na tela `plan` do `app.js` + gate 6c

**Files:**
- Modify: `miniapp/web/app.js` — `renderPlan` (Task 4) ganha botões quando `params.card` existe

- [x] **Step 1: `app.js`** — no fim de `renderPlan(root)`, trocar a assinatura para `renderPlan(root, params)` (e o `case "plan"` para `renderPlan(document.getElementById("app"), params)`) e acrescentar antes de `window.__planCurrent = json;`: *(divergência mecânica, mesma família das Tasks 4/11: `SCREENS.plan` já existe da Task 4, sem `case`/`params`; usado `ctx.card` e `h.api`/`h.el`, buscando `cards/<id>` DENTRO do `.then()` de `plan/current` — ver ESC-20260902-01)*
```javascript
  if (params && params.card) {
    const c = await apiFetch("/v1/miniapp/cards/" + encodeURIComponent(params.card), { method: "GET" });
    if (c.status === 200 && c.json && c.json.ok && c.json.state === "open" && c.json.kind === "plan") {
      if (c.json.payload && c.json.payload.hash && c.json.payload.hash !== json.hash) {
        const w = document.createElement("p"); w.className = "warn";
        w.textContent = "O plano mudou desde que a pergunta foi feita. Decida pelo chat."; root.appendChild(w);
      } else {
        const bar = document.createElement("div"); bar.className = "actions";
        const feedback = document.createElement("textarea"); feedback.placeholder = "O que deve mudar? (para Modificar)"; feedback.maxLength = 4000;
        const send = async (value) => {
          if (value === "modify" && !feedback.value.trim()) { Telegram.WebApp.showAlert("Escreva o que deve mudar."); return; }
          const ok = await new Promise((r) => Telegram.WebApp.showConfirm("Confirmar: " + value + "?", r));
          if (!ok) return;
          const r = await apiFetch("/v1/miniapp/cards-answer/" + encodeURIComponent(params.card), { method: "POST", body: { value, feedback: feedback.value } });
          if (r.status === 200) { Telegram.WebApp.HapticFeedback.notificationOccurred("success"); Telegram.WebApp.close(); }
          else if (r.status === 409) Telegram.WebApp.showAlert("Já decidido pelo chat.");
          else Telegram.WebApp.showAlert("Não foi possível enviar (HTTP " + r.status + "). Decida pelo chat.");
        };
        for (const opt of c.json.options) {
          const b = document.createElement("button");
          b.textContent = opt === "execute" ? "▶ Executar" : opt === "modify" ? "✏ Modificar" : "🔍 Auto revisar";
          b.onclick = () => send(opt);
          bar.appendChild(b);
        }
        root.appendChild(feedback); root.appendChild(bar);
      }
    }
  }
```

- [x] **Step 2: Publicar; gate 6c** (`FLOW_PLAN` inherit → `SURFACE=miniapp`, testado via `plan_gate.resolve()` real com plano/sessão únicos por execução — mesmo padrão do gate da Fase 5; primeira tentativa com sessão/texto fixos devolveu decisão em cache sem reenviar mensagem, corrigido usando nonce único por rodada):
1. Plano longo → chat com 4ª linha → Mini App: texto íntegro + botões. `▶ Executar` → confirmar → app fecha; terminal `ALLOW` (`decisao: allow - Plano aprovado por voce.`). **OK** — confirmado pelo dono.
2. Repetir; `✏ Modificar` com texto → terminal recebeu `deny - O plano requer correcoes antes da execucao.` com `additionalContext: Trocar etapa 3` (texto exato digitado na Mini App, sem passar pelo `ask_text` do chat). **OK**.
3. Repetir; decidir **no chat** e depois tentar na Mini App (já carregada) → popup de confirmação, e ao confirmar: "Já decidido pelo chat." **OK** — confirmado pelo dono (a 1ª tentativa sem confirmar o popup não fez nada, comportamento correto: cancelar não envia).
4. Corrida quase simultânea (chat × Mini App em <2s): não testado ao vivo (inviável sozinho); aceito pelo dono como coberto por `test_concorrencia_uma_resposta_vence` (CAS 8 threads) + `InboxTokenTests` — o laço real é single-thread, mesma proteção vale.
5. Silêncio até o prazo → `defer - Sem resposta no prazo; decisao pelo terminal.`; card confirmado `closed` no disco. **OK**.
Registrado `6c **CONCLUÍDA**` no roadmap do spec (§4).

- [x] **Step 3: Commit**
```bash
git add miniapp/web/app.js docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "feat: decisao do plano na tela da Mini App; fase 6c concluida"
```

---

# FASE 6d — Permissão remota pela Mini App (decisão do dono, C1)

> ✅ **DECIDIDO por Fable 5 em 2026-08-25: Opção A (este plano). NÃO escalar; prosseguir.** Registro da decisão: spec §2 C1 (reescrito) e `escalations.md` ESC-20260825-01. Contexto original: O anexo frente-2 §3.2 propõe que a **API** chame `_remote_ask_cas` diretamente e um patch em `gatekeeper.py:8406-8411`. Isso exigiria o processo da API importar `gatekeeper/gatekeeper.py` (arquivo único de 9.3k linhas, carregável só via `importlib.util.spec_from_file_location` com efeitos de import — ver `tests/test_question_context_plan_ready.py:24-30`) e duplicaria a autoridade sobre a store. **Este plano adota a alternativa coerente com P1 e com as Fases 6b/6c:** a API grava um card `kind="permission"` e o **laço de permissão** (`_remote_ask_legacy`) consome o card e executa **ele mesmo** `_remote_ask_cas(nonce, (ASK_PENDING,), ASK_ANSWERED, outcome=code, via="miniapp")` + `_remote_resolve_message` — exatamente o que faz para um callback do chat. Vantagens: zero import cruzado, uma única autoridade, o patch em `:8406-8411` deixa de ser necessário. Custo: latência = `POLL_CAP_S`. Opções para Fable 5: **A)** este plano (recomendado); **B)** frente-2 literal (extrair store de asks para `suite_core/ask_store.py` primeiro — refactor grande, E4). Decisão já tomada (A); a Task 14 pode começar assim que 6a-6c estiverem verdes.

### Task 14: `_permission_keyboard` + laço de permissão observam o card (pontos cirúrgicos)

**Files:**
- Modify: `gatekeeper/gatekeeper.py` — pontos exatos: (a) `_permission_keyboard` (7867-7932), (b) `_remote_ask_legacy`: logo após `nonce = secrets.token_hex(4)` (~8143) e após `_remote_ask_open(...)` (~8200; localizar `_remote_ask_open(cache_key, nonce, ...)` — E2 se ausente), (c) `wait = int(min(25, max(1, remaining)))` **dentro** de `_remote_ask_legacy` (~8226), (d) início do corpo do `while True:` (~8220), (e) `finally` (~8419). **Qualquer outra linha → E4.**
- Test: `tests/test_miniapp_permission_remote.py`

**Verificação prévia:**
```bash
grep -n "^def _permission_keyboard\|^def _remote_ask_legacy\|nonce = secrets.token_hex(4)\|_remote_ask_open(cache_key, nonce\|            remaining = deadline - time.time()\|decided = True\|if not decided and nonce:" gatekeeper/gatekeeper.py
```
Esperado: uma ocorrência de cada (exceto `decided = True`, que pode aparecer mais de uma vez — usar a de ~8382).

**Interfaces:**
- Produces (helpers de módulo, antes de `_permission_keyboard`): `MINIAPP_FLOW_PERMISSION = "permission"`, `_miniapp_permission_card(nonce, text, tool_name, tier, reason) -> str` (card_id ou ""), `_miniapp_take_permission(card_id) -> str` (código `a|d|l` ou ""), `_miniapp_close_card` (já existe, Task 10). `_permission_keyboard(nonce, session_id="", card_id="")` — última linha `web_app_row("permission", card_id=card_id)` quando `card_id`.

- [x] **Step 1: Teste** — criar `tests/test_miniapp_permission_remote.py`:
```python
"""Permissao remota + Mini App (6d): teclado aditivo, card, decisao do card passa pelo CAS."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location("qg_miniapp_perm", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_miniapp_perm"] = mod
    spec.loader.exec_module(mod)
    return mod


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def test_sem_card_teclado_identico(self):
        kb = self.qg._permission_keyboard("abcd1234")
        self.assertEqual([b["callback_data"] for b in kb["inline_keyboard"][0]], ["a:abcd1234", "d:abcd1234", "l:abcd1234"])
        self.assertTrue(all("web_app" not in b for r in kb["inline_keyboard"] for b in r))

    def test_com_card_ultima_linha_e_web_app(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row",
                        return_value=[{"text": "📱", "web_app": {"url": "https://x/#screen=permission&card=C"}}]):
            kb = self.qg._permission_keyboard("abcd1234", card_id="C" * 20)
        self.assertIn("web_app", kb["inline_keyboard"][-1][0])
        self.assertEqual([b["callback_data"] for b in kb["inline_keyboard"][0]], ["a:abcd1234", "d:abcd1234", "l:abcd1234"])


class CardHelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="perm-mini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flag_chat_nao_posta_card(self):
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            self.assertEqual(self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r"), "")

    def test_flag_miniapp_posta_card_com_opcoes_adl(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n0nce", "texto redigido", "Bash", "high", "motivo")
        self.assertTrue(cid)
        card = inbox.read(cid)
        self.assertEqual(card["options"], ["a", "d", "l"])
        self.assertEqual(card["payload"]["nonce"], "n0nce")
        self.assertEqual(card["payload"]["tool"], "Bash")

    def test_take_devolve_so_codigos_validos(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        inbox.answer(cid, {"decision": "X"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid), "")
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid2 = self.qg._miniapp_permission_card("n2", "t", "Bash", "high", "r")
        inbox.answer(cid2, {"decision": "d"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid2), "d")
        self.assertEqual(self.qg._miniapp_take_permission(""), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
```
> O laço `_remote_ask_legacy` inteiro é exercitado pelo gate manual (Task 15) e pelos testes existentes de hardening; um teste unitário do laço completo exigiria montar `event`/store/lease — se `tests/test_gatekeeper_hardening.py` ou `tests/test_legado_preservado.py` já tiverem um harness para `_remote_ask_legacy`, **acrescentar** lá um caso "card respondido → `deny` autenticado" seguindo o harness existente; se não houver, registrar no gate.

- [x] **Step 2: Rodar** — FAIL (`unexpected keyword argument 'card_id'`, `AttributeError: _miniapp_permission_card`).

- [x] **Step 3: Helpers** — imediatamente **antes** de `def _permission_keyboard(nonce: str, session_id: str = "") -> dict:` (7867), inserir:
```python
MINIAPP_FLOW_PERMISSION = "permission"
_MINIAPP_PERMISSION_CODES = ("a", "d", "l")


def _miniapp_permission_card(nonce: str, text: str, tool_name: str, tier: str, reason: str) -> str:
    """Card da permissao na Mini App (6d, decisao do dono). '' quando a superficie e o chat.

    O texto ja vem redigido (e o mesmo que vai para a store). O card NAO decide nada: o laco de
    permissao consome a resposta e faz o MESMO CAS do callback do chat."""
    try:
        from suite_core.miniapp import decision_inbox as inbox
        from suite_core.miniapp.flags import surface_for
        if surface_for(MINIAPP_FLOW_PERMISSION) != "miniapp":
            return ""
        card = inbox.post_card("permission", {
            "nonce": str(nonce), "tool": str(tool_name), "tier": str(tier),
            "reason": redact(str(reason))[:300], "text": str(text)[:4000],
        }, list(_MINIAPP_PERMISSION_CODES), float(REMOTE_TIMEOUT))
        return card.id
    except Exception as e:
        log(f"[REMOTE] miniapp indisponivel ({type(e).__name__}); permissao so no chat")
        return ""


def _miniapp_take_permission(card_id: str) -> str:
    """Codigo a/d/l depositado pela Mini App, ou ''. Revalidado aqui: o hook e quem decide."""
    if not card_id:
        return ""
    try:
        from suite_core.miniapp import decision_inbox as inbox
        carga = inbox.take(card_id)
    except Exception:
        return ""
    codigo = str((carga or {}).get("decision") or "") if isinstance(carga, dict) else ""
    return codigo if codigo in _MINIAPP_PERMISSION_CODES else ""


```

- [x] **Step 4: `_permission_keyboard`** — assinatura `def _permission_keyboard(nonce: str, session_id: str = "", card_id: str = "") -> dict:`. A função tem **três** `return {"inline_keyboard": rows}`. Substituir **cada um** por `return _miniapp_finish_keyboard(rows, card_id)` e adicionar, logo **antes** de `def _permission_keyboard`, o helper:
```python
def _miniapp_finish_keyboard(rows: list, card_id: str) -> dict:
    """Ultima linha web_app quando ha card (6d). Sem card: o teclado de sempre."""
    if card_id:
        try:
            from suite_core.miniapp.deeplink import web_app_row
            linha = web_app_row(MINIAPP_FLOW_PERMISSION, card_id=card_id)
            if linha:
                rows.append(list(linha))
        except Exception:
            pass
    return {"inline_keyboard": rows}


```

- [x] **Step 5: `_remote_ask_legacy` — pontos (b)-(e)** *(duas divergências mecânicas, não-E2: 1) a verificação prévia não achou `_remote_ask_open(cache_key, nonce` porque o call site usa a variável local `escopo` (não `cache_key` — esse é só o nome do parâmetro na definição); a função e a chamada existem intactas em `:6530`/`:8341`. 2) postar o card ANTES de montar o teclado (não depois de `_remote_ask_open`, como o texto sugeria) — necessário porque `_permission_keyboard(..., card_id=)` precisa do id do card já existente; a ordem real do código já monta o teclado antes de `_remote_ask_open`, então essa é a única sequência que funciona.)*

**(b1)** Após `nonce = secrets.token_hex(4)` (~8143) inserir:
```python
        _miniapp_card = ""
```
e localizar a chamada `_remote_ask_open(cache_key, nonce, <texto>)` (E2 se a assinatura real for outra); **logo após** ela (mesma indentação), inserir:
```python
        _miniapp_card = _miniapp_permission_card(nonce, <mesmo argumento de texto passado a _remote_ask_open>, tool_name, tier, reason)
```
Substituir `<mesmo argumento ...>` pelo nome real da variável (ex.: `_texto_simples` ou `text`). Em seguida, localizar a chamada que monta o teclado do envio — `_permission_keyboard(nonce, event.get("session_id", ""))` ou equivalente na mesma função — e acrescentar `card_id=_miniapp_card` como último argumento. **Também** no ramo de reuso (`_reused = True`, ~8083-8090) garantir `_miniapp_card = ""` (declarar a variável antes do `if _active and ...` em ~8081: inserir `_miniapp_card = ""` logo após `_reused = False`).

**(c)** Dentro de `_remote_ask_legacy`, trocar
```python
            wait = int(min(25, max(1, remaining)))
```
por
```python
            wait = int(min(_miniapp_poll_cap() if _miniapp_card else 25, max(1, remaining)))
```

**(d)** No `while True:` (~8220), **logo após** `if remaining <= 0: break` e **antes** da linha `wait = ...`, inserir:
```python
            # Arco C (6d): decisao depositada pela Mini App. Passa pelo MESMO CAS do callback do
            # chat — uma autoridade so; perdedor e descartado. `decided=True` evita o `expired`
            # do finally. Codigos de estado (A/U/B/C) nao existem no card por construcao.
            _code_miniapp = _miniapp_take_permission(_miniapp_card)
            if _code_miniapp:
                if _remote_ask_cas(nonce, (ASK_PENDING,), ASK_ANSWERED, outcome=_code_miniapp,
                                   via="miniapp"):
                    decided = True
                    _remote_resolve_message(message_id, _remote_stored_text(nonce),
                                            _REMOTE_OUTCOME.get(_code_miniapp, "Resolvido"),
                                            nonce=nonce)
                    dec, rs = _MAP.get(_code_miniapp, ("ask", _t("reason_remote_unknown")))
                    log(f"[REMOTE] decisao remota autenticada pela Mini App: {dec}")
                    return dec, rs
                log("[REMOTE] card da Mini App respondido, mas o pedido ja foi resolvido; ignorado")
```
(`_remote_resolve_message(message_id, base_text, outcome, *, nonce)` — conferir assinatura em 7065; `_remote_stored_text` em ~7052; `_REMOTE_OUTCOME` em 6944; `_MAP` é local da função definido em 8075 — todos existem. Se `_remote_resolve_message` exigir `base_text` HTML e `_remote_stored_text` devolver `""` para o reuso, o próprio `_remote_resolve_message` já trata texto vazio — verificar em 7065-7100; se não tratar → E2.)

**(e)** No `finally` (~8419), **antes** de `if not decided and nonce:`, inserir:
```python
        _miniapp_close_card(_miniapp_card)
```
> `_miniapp_card` precisa existir em todo caminho que chega ao `finally`: por isso (b1) a inicializa em `""` logo após `_reused = False` (antes de qualquer `return`).

- [x] **Step 6: Rodar**
```bash
python -m pytest tests/test_miniapp_permission_remote.py tests/test_gatekeeper_hardening.py tests/test_legado_preservado.py tests/test_no_undefined_globals.py tests/test_i18n.py -q
```
`test_no_undefined_globals` garante que `_miniapp_card` não é lida sem definição no `finally` — se falhar, o (b1) não foi colocado antes do primeiro `return`.

- [x] **Step 7: Suíte + commit**
```bash
python -m pytest tests/ -q
git add gatekeeper/gatekeeper.py tests/test_miniapp_permission_remote.py
git commit -m "feat: permissao remota observa card da Mini App com o mesmo CAS do chat"
```

---

### Task 15: Tela `permission` no `app.js`, gate da Fase 6 e registro

**Files:**
- Modify: `miniapp/web/app.js`
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-02-escritas-e-corridas.md`
- Modify: `docs/context/INDEX.md`, spec roadmap (6d), `docs/context/telegram-superficie-atual.md` §6

- [x] **Step 1: `app.js`**: *(divergência mecânica, mesma família das Tasks 4/11/13: `SCREENS.permission` em vez de `renderPermission`/`case`, `ctx.card` em vez de `params.card`, `h.api`/`h.el` em vez de `apiFetch`, ver ESC-20260902-01. Esquecido o redeploy do Netlify antes do primeiro teste do gate 6d — corrigido, ver nota no gate)*
```javascript
async function renderPermission(root, params) {
  root.textContent = "";
  const cardId = params.card || "";
  const { status, json } = await apiFetch("/v1/miniapp/cards/" + encodeURIComponent(cardId), { method: "GET" });
  if (status !== 200 || !json || !json.ok || json.kind !== "permission") { const p = document.createElement("p"); p.textContent = "Pedido indisponível — decida pelo chat."; root.appendChild(p); return; }
  if (json.state !== "open") { const p = document.createElement("p"); p.textContent = "Este pedido já foi decidido."; root.appendChild(p); return; }
  const h = document.createElement("h1"); h.textContent = "🛡 Guardian pede confirmação"; root.appendChild(h);
  const meta = document.createElement("p"); meta.textContent = "Ferramenta: " + json.payload.tool + " · risco: " + json.payload.tier; root.appendChild(meta);
  const why = document.createElement("p"); why.textContent = "Motivo: " + (json.payload.reason || ""); root.appendChild(why);
  const pre = document.createElement("pre"); pre.textContent = json.payload.text || ""; root.appendChild(pre);
  const bar = document.createElement("div"); bar.className = "actions";
  const labels = { a: "✅ Allow", d: "❌ Deny", l: "🤔 Local" };
  for (const code of json.options) {
    const b = document.createElement("button"); b.textContent = labels[code] || code;
    b.onclick = async () => {
      const ok = await new Promise((r) => Telegram.WebApp.showConfirm("Confirmar " + (labels[code] || code) + "?", r));
      if (!ok) return;
      const r = await apiFetch("/v1/miniapp/cards-answer/" + encodeURIComponent(cardId), { method: "POST", body: { decision: code } });
      if (r.status === 200) { Telegram.WebApp.HapticFeedback.notificationOccurred("success"); Telegram.WebApp.close(); }
      else if (r.status === 409) Telegram.WebApp.showAlert("Já decidido pelo chat.");
      else Telegram.WebApp.showAlert("Não foi possível enviar (HTTP " + r.status + "). Decida pelo chat.");
    };
    bar.appendChild(b);
  }
  root.appendChild(bar);
}
```
`case "permission": return renderPermission(document.getElementById("app"), params);`.

- [x] **Step 2: Doc do gate** — criado `docs/context/telegram-miniapp-GATE-20260903-02-escritas-e-corridas.md`:
```markdown
# Gate manual do Arco C — Fase 6 (escritas e corridas)

**Gap:** ARCO-C-20260825-02 · **Fase:** 6a-6d · **Molde:** GATE-20260814-02

## Antes de cada bloco
`GATEKEEPER_MINIAPP_ENABLED=true`, `SURFACE=miniapp`, `POLL_CAP_S=5`; API e túnel de pé (`gatekeeper-suite miniapp status`); `python scripts/medicao_remota.py --preparar` … `--relatorio`. Rodar nos DOIS modos (`GATEKEEPER_REMOTE_MODE=legacy` e `hybrid`, sessão nova a cada troca).

## Bloco A — Regressão do chat com a Mini App LIGADA
| Fluxo | Cenário | Esperado | Hora no log |
|---|---|---|---|
| Permissão | RD no chat | allow autenticado; teclado com linha 📱 a mais; app depois mostra "já decidido" | |
| Permissão | RL no chat | igual a hoje | |
| AskUserQuestion | RD no chat | aplica; card `closed` | |
| Plano | Executar no chat | ALLOW; card `closed` | |
| /config | toggle no chat | igual a hoje | |

## Bloco B — Escritas pela Mini App
| Fluxo | Cenário | Esperado | Hora no log |
|---|---|---|---|
| 6a | toggle Live | `aplicado`, auditoria com chat_id | |
| 6a | chave crítica | `confirm_required` → confirma → grava | |
| 6a | chave não editável via curl | 403 | |
| 6b | responder formulário | terminal recebe; `[QUESTION] respondido pela Mini App` | |
| 6c | Executar | ALLOW em ≤ POLL_CAP_S+1 s após o toque | |
| 6c | Modificar + texto | deny com additionalContext = texto | |
| 6d | Allow | `[REMOTE] decisao remota autenticada pela Mini App: allow`; teclado do chat removido | |
| 6d | Deny | deny; timeout NÃO envolvido | |
| 6d | Local | `ask` no terminal | |

## Bloco C — Corridas e fail-closed
| Célula | Esperado | Hora no log |
|---|---|---|
| chat e app em < 2 s (permissão) | UMA decisão; perdedor: `ack_already_resolved` (chat) ou 409 (app) | |
| chat e app em < 2 s (plano) | 1 linha em `user_choice` | |
| initData de outro user.id (curl) | 404 sem corpo; log `uid_mismatch` | |
| card reusado (POST 2x) | 409 `not_open` | |
| card com decision "X" (curl) | 400 `bad_answer`; hook não decide | |
| timeout sem toque (permissão) | `ask` local; nunca deny; card `closed` | |
| túnel derrubado no meio | app mostra "responda pelo chat"; chat decide normal | |

## Medição C2
requests `getUpdates`/min durante espera de permissão com card aberto vs sem card: ____ vs ____.

## Veredito
APROVADO / REPROVADO — itens: …
```

- [x] **Step 3: Executar o gate** — executado; veredito **APROVADO** (ver documento do gate). Nenhum E6 disparado.

- [x] **Step 4: Registros**
- `INDEX.md`: nova linha `GATE-20260903-02` e linha `ARCO-C-20260825-02` atualizada para `**FASES 1-6 CONCLUIDAS** — pendente Fase 7`.
- Spec roadmap: `6d **CONCLUÍDA** 2026-09-03 (gate GATE-20260903-02)`.
- `telegram-superficie-atual.md` §6: *(divergência mecânica: seguido o precedente já estabelecido na Task 11/plano 01 — a seção não duplica a tabela do spec §4 por desenho próprio; estendida a nota de status existente em vez de copiar a tabela, para não contradizer esse desenho)*.

- [x] **Step 5: Commit**
```bash
python -m pytest tests/ -q
git add miniapp/web/app.js docs/context/
git commit -m "feat: permissao na tela da Mini App; gate da fase 6 registrado"
```

---

## Handoff

Com a Task 15 marcada e gate APROVADO: abrir `docs/superpowers/plans/2026-08-25-telegram-miniapp-03-fase-7.md`. Interfaces que o plano 03 consome deste: `suite_core.miniapp.decision_inbox.gc()` (chamar no ciclo do daemon), `routes.register_all`, `poll_cap.poll_cap_s`, `flags.surface_for(..., available=)` (o plano 03 passa `available` real).

## Self-review (feito ao escrever)

- Cobertura do spec: Fase 5 (plan/current, linha web_app, tela) ✔; 6a (config set/undo/restart, confirm crítica) ✔; 6b (inbox, rotas de card, `_question_ask_remote` 4 pontos + finally, POLL_CAP) ✔; 6c (`inbox_token`, card plan, feedback, close) ✔; 6d (C1: teclado, card, laço com mesmo CAS, tela, gate de corridas) ✔; C2 (`poll_cap_s`) ✔; C9 (inbox, não endpoint direto) ✔.
- Consistência de nomes: `web_app_row(screen, *, card_id=...)`, `surface_for`, `decision_inbox.{post_card,read,answer,take,close,gc}`, `routes.{plan_current,make_config_set,make_config_undo,daemon_restart,card_get,card_answer,register_all}`, `_miniapp_{poll_cap,question_card,take_answers,close_card,permission_card,take_permission,finish_keyboard}` usados igual em teste e implementação.
- Placeholders: nenhum "TBD"; onde uma linha real precisa ser confirmada, há `grep` de verificação e gatilho E2.
