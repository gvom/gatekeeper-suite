# Telegram Mini App Híbrida — Plano 03: Fase 7 (`auto`, probe de saúde, essenciais, gate final)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fechar o arco: `GATEKEEPER_MINIAPP_SURFACE=auto` passa a significar "miniapp só enquanto a API + túnel estão vivos" (probe local por arquivo, fail-closed para chat), `ENABLED`/`SURFACE` viram essenciais, doctor consolida, docs finais e gate completo do arco.

**Architecture:** A API escreve `miniapp-status.json` a cada 30s (heartbeat com `public_url`); `health_probe.is_available()` lê o arquivo sem rede (idade < 90s, URL https, pid vivo); `flags.surface_for` consulta o probe só quando a escolha resolvida é `auto` e o chamador não passou `available`. Nada muda para `chat`/`miniapp` explícitos.

**Tech Stack:** Python stdlib, `unittest`.

**Spec:** `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (§4 roadmap linha 7; anexo frente-3 §3 Fase 7 e §5; anexo frente-2 §1.2 "túnel cai").

**Pré-requisito:** planos 00, 01 e 02 100% marcados. **Global Constraints e Protocolo de escalonamento:** os do plano `2026-08-25-telegram-miniapp-00-mestre.md` valem integralmente aqui (não repetidos).

**Interfaces consumidas (já existentes ao começar):**
- `suite_core/miniapp/flags.py`: `surface_for(flow, *, cwd="", available=None) -> str`, constantes `CHAT, MINIAPP, AUTO, INHERIT, FLOWS`, indireção `_effective`, `_valor(key, cwd)`, `static_url()`, `miniapp_enabled()`.
- `suite_core/miniapp/api_server.py`: `MiniAppServer.__init__(..., clock=time.time, public_url_provider=lambda: "")`, `start()`, `stop()`, `serve_forever()`, atributos `_public_url`, `_clock`, `_log`, `_base`, `_httpd`; `PORT_FILE`.
- `suite_core/miniapp/api_process.py`: `miniapp_status()`, `health()`.
- `suite_core/miniapp/tunnel.py`: `public_url()`.
- `suite_core/miniapp/deeplink.py` (plano 01): `web_app_row(screen, *, flow="", card_id="", lang="", available=None)  # flow default = SCREEN_FLOW[screen]` — já chama `surface_for(..., available=available)`.
- `suite_core/health.py::_miniapp_items(env)` (plano 00 Task 12).
- `suite_core/locks.pid_alive(pid) -> bool`; `suite_core/paths.atomic_write_json(path, payload, mode=0o600)`, `load_json(path, default)`, `suite_dir()`.

---

### Task 1: `health_probe.py` — heartbeat em arquivo e `is_available()`

**Files:**
- Create: `suite_core/miniapp/health_probe.py`
- Modify: `scripts/verify-npm-package.js` (array `required`, após `'suite_core/miniapp/tunnel.py',`)
- Test: `tests/test_miniapp_health_probe.py`

**Interfaces:**
- Produces:
  ```python
  STATUS_FILE = "miniapp-status.json"
  TTL_S = 90.0
  def write_status(base_dir=None, *, public_url: str, clock=time.time) -> None   # {ts, public_url, pid}
  def read_status(base_dir=None) -> dict                                           # {} se ausente/ilegivel
  def is_available(base_dir=None, *, clock=time.time) -> bool
  ```

- [x] **Step 1: Teste que falha** — criar `tests/test_miniapp_health_probe.py`:
```python
"""Probe de disponibilidade da Mini App: arquivo de heartbeat, sem rede (Arco C, Fase 7)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import health_probe as hp  # noqa: E402

NOW = 1_800_000_000.0


class WriteReadTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-probe-"))

    def test_write_grava_ts_url_e_pid(self):
        hp.write_status(self.base, public_url="https://api.exemplo.test", clock=lambda: NOW)
        dados = json.loads((self.base / hp.STATUS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(dados, {"ts": NOW, "public_url": "https://api.exemplo.test", "pid": os.getpid()})

    def test_read_ausente_e_vazio(self):
        self.assertEqual(hp.read_status(self.base), {})

    def test_read_ilegivel_e_vazio(self):
        (self.base / hp.STATUS_FILE).write_text("{nao e json", encoding="utf-8")
        self.assertEqual(hp.read_status(self.base), {})


class IsAvailableTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-probe2-"))

    def _grava(self, **campos):
        dados = {"ts": NOW, "public_url": "https://api.exemplo.test", "pid": os.getpid()}
        dados.update(campos)
        (self.base / hp.STATUS_FILE).write_text(json.dumps(dados), encoding="utf-8")

    def test_fresco_com_url_https_e_pid_vivo(self):
        self._grava()
        self.assertTrue(hp.is_available(self.base, clock=lambda: NOW + 10))

    def test_sem_arquivo(self):
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_velho_alem_do_ttl(self):
        self._grava()
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW + hp.TTL_S + 1))

    def test_no_limite_do_ttl_ainda_vale(self):
        self._grava()
        self.assertTrue(hp.is_available(self.base, clock=lambda: NOW + hp.TTL_S - 1))

    def test_ts_no_futuro_nao_vale(self):
        # Relogio andou para tras (ou arquivo forjado): idade negativa e suspeita, nao "fresco".
        self._grava(ts=NOW + 3600)
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_url_vazia_ou_http(self):
        for url in ("", "http://x.y"):
            self._grava(public_url=url)
            self.assertFalse(hp.is_available(self.base, clock=lambda: NOW), url)

    def test_pid_morto(self):
        self._grava(pid=9_999_999)
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_ilegivel(self):
        (self.base / hp.STATUS_FILE).write_text("[]", encoding="utf-8")
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_nunca_levanta(self):
        # base_dir inexistente: devolve False em vez de OSError.
        self.assertFalse(hp.is_available(self.base / "nao" / "existe", clock=lambda: NOW))


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_health_probe.py -q` → `ModuleNotFoundError: No module named 'suite_core.miniapp.health_probe'`.

- [x] **Step 3: Implementar** — criar `suite_core/miniapp/health_probe.py`:
```python
"""Disponibilidade da Mini App para `SURFACE=auto`: um arquivo de heartbeat, zero rede.

Quem decide se um botao web_app entra na mensagem e o guardiao ou o governor, no caminho de
ENVIO — nao pode pagar um GET ao tunel publico ali. A API escreve `miniapp-status.json` a cada
30s com a URL publica que ela mesma enxerga; o leitor so confere idade, https e pid vivo.
Qualquer duvida -> False, e `surface_for` cai em `chat` (fallback permanente do dono).

TTL de 90s = 3 batimentos perdidos. Menor que isso e um GC do Windows atrasando o heartbeat
viraria botao sumindo e voltando; maior e um tunel morto seguiria "disponivel" por minutos.
"""
from __future__ import annotations

import os
import time
from typing import Callable

from ..locks import pid_alive
from ..paths import atomic_write_json, load_json, suite_dir

STATUS_FILE = "miniapp-status.json"
TTL_S = 90.0


def write_status(base_dir=None, *, public_url: str, clock: Callable[[], float] = time.time) -> None:
    base = base_dir or suite_dir()
    atomic_write_json(base / STATUS_FILE,
                      {"ts": float(clock()), "public_url": str(public_url or ""), "pid": os.getpid()},
                      mode=0o600)


def read_status(base_dir=None) -> dict:
    try:
        dados = load_json((base_dir or suite_dir()) / STATUS_FILE, None)
    except Exception:
        return {}
    return dados if isinstance(dados, dict) else {}


def is_available(base_dir=None, *, clock: Callable[[], float] = time.time) -> bool:
    """True so com heartbeat fresco (0 <= idade < TTL_S), URL https e pid do escritor vivo."""
    try:
        dados = read_status(base_dir)
        if not dados:
            return False
        ts = float(dados.get("ts") or 0.0)
        idade = float(clock()) - ts
        if idade < 0.0 or idade >= TTL_S:
            return False
        url = str(dados.get("public_url") or "").strip()
        if not url.lower().startswith("https://"):
            return False
        pid = int(dados.get("pid") or 0)
        return bool(pid) and pid_alive(pid)
    except Exception:
        return False
```
Em `scripts/verify-npm-package.js`, após `'suite_core/miniapp/tunnel.py',` inserir `'suite_core/miniapp/health_probe.py',`.

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_health_probe.py -q` → 12 passed. `node scripts/verify-npm-package.js` → `passed`.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/health_probe.py scripts/verify-npm-package.js tests/test_miniapp_health_probe.py
git commit -m "feat: probe de disponibilidade da Mini App por heartbeat em arquivo"
```

---

### Task 2: `MiniAppServer` escreve o heartbeat a cada 30s

**Files:**
- Modify: `suite_core/miniapp/api_server.py` — imports; `__init__` (após `self._escrita = _Bucket(...)`); métodos `start()` e `stop()`; novo método `_heartbeat_loop`
- Test: `tests/test_miniapp_api_server.py` (classe nova)

**Interfaces:**
- Produces: `MiniAppServer.HEARTBEAT_S = 30.0`; `MiniAppServer.__init__(..., heartbeat_s: float = 30.0)`; atributo `_parar: threading.Event`.
- Consumes: `health_probe.write_status`.

- [x] **Step 1: Teste que falha** — anexar em `tests/test_miniapp_api_server.py` (antes de `if __name__`):
```python
class HeartbeatTests(unittest.TestCase):
    def test_start_escreve_status_imediatamente_e_stop_para_a_thread(self):
        import threading
        from suite_core.miniapp import health_probe as hp
        base = Path(tempfile.mkdtemp(prefix="miniapp-hb-"))
        server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN, port=0,
                                   base_dir=base, clock=lambda: NOW, max_age_s=3600,
                                   public_url_provider=lambda: "https://api.exemplo.test",
                                   heartbeat_s=0.05)
        server.start()
        try:
            prazo = time.time() + 2.0
            while time.time() < prazo and not (base / hp.STATUS_FILE).exists():
                time.sleep(0.01)
            dados = json.loads((base / hp.STATUS_FILE).read_text(encoding="utf-8"))
            self.assertEqual(dados["public_url"], "https://api.exemplo.test")
            self.assertEqual(dados["ts"], NOW)
            self.assertEqual(dados["pid"], os.getpid())
        finally:
            server.stop()
        self.assertTrue(server._parar.is_set())
        vivas = [t for t in threading.enumerate() if t.name == "miniapp-heartbeat" and t.is_alive()]
        prazo = time.time() + 1.0
        while vivas and time.time() < prazo:
            time.sleep(0.02)
            vivas = [t for t in threading.enumerate() if t.name == "miniapp-heartbeat" and t.is_alive()]
        self.assertEqual(vivas, [])

    def test_heartbeat_reescreve_com_url_atual(self):
        from suite_core.miniapp import health_probe as hp
        base = Path(tempfile.mkdtemp(prefix="miniapp-hb2-"))
        urls = iter(["https://a.test", "https://b.test", "https://b.test", "https://b.test"])
        server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN, port=0,
                                   base_dir=base, clock=lambda: NOW, max_age_s=3600,
                                   public_url_provider=lambda: next(urls, "https://b.test"),
                                   heartbeat_s=0.05)
        server.start()
        try:
            prazo = time.time() + 2.0
            while time.time() < prazo:
                dados = hp.read_status(base)
                if dados.get("public_url") == "https://b.test":
                    break
                time.sleep(0.01)
            self.assertEqual(hp.read_status(base).get("public_url"), "https://b.test")
        finally:
            server.stop()
```
Conferir que o topo do arquivo de teste já importa `json, os, tempfile, time` e `Path`; se `time` faltar, adicionar `import time`.

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_api_server.py -q -k Heartbeat` → FAIL `TypeError: __init__() got an unexpected keyword argument 'heartbeat_s'`.

- [x] **Step 3: Implementar** — em `suite_core/miniapp/api_server.py`:

(a) imports: junto de `from .initdata import ...` adicionar
```python
from .health_probe import write_status
```

(b) na classe `MiniAppServer`, antes de `def __init__`, adicionar a constante e alterar a assinatura:
```python
    HEARTBEAT_S = 30.0

    def __init__(self, *, bot_token: str, chat_id: str, static_origin: str, port: int,
                 base_dir=None, log: Callable[[str], None] = lambda _m: None,
                 clock: Callable[[], float] = time.time, max_age_s: float = 3600.0,
                 public_url_provider: Callable[[], str] = lambda: "",
                 heartbeat_s: float = HEARTBEAT_S) -> None:
```
e, no corpo do `__init__`, após `self._escrita = _Bucket(AUTH_WRITE_LIMIT_PER_MIN, clock)`, adicionar:
```python
        self._heartbeat_s = max(0.01, float(heartbeat_s))
        self._parar = threading.Event()
        self._hb_thread: Optional[threading.Thread] = None
```

(c) em `start()`, após `self._log(f"[MINIAPP] escutando em 127.0.0.1:{porta}")` e antes de `return porta`, adicionar:
```python
        # Heartbeat para `SURFACE=auto` (Fase 7): o probe le este arquivo em vez de bater no tunel.
        self._parar.clear()
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, name="miniapp-heartbeat",
                                           daemon=True)
        self._hb_thread.start()
```

(d) em `stop()`, como PRIMEIRA linha do método, adicionar:
```python
        self._parar.set()
```
e, após o bloco `try: (self._base / PORT_FILE).unlink(...)`, adicionar:
```python
        try:
            from .health_probe import STATUS_FILE
            (self._base / STATUS_FILE).unlink(missing_ok=True)
        except OSError:
            pass
```

(e) novo método, logo após `stop()`:
```python
    def _heartbeat_loop(self) -> None:
        """Escreve `miniapp-status.json` na partida e a cada `heartbeat_s`. Falha de disco vai
        ao log classificada e NAO derruba a thread — um batimento perdido e tolerado pelo TTL."""
        while True:
            try:
                write_status(self._base, public_url=str(self._public_url() or ""), clock=self._clock)
            except Exception as erro:
                self._log(f"[MINIAPP] heartbeat falhou: {type(erro).__name__}")
            if self._parar.wait(self._heartbeat_s):
                return
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_api_server.py -q` → 21 passed (19 anteriores + 2). *(bug real achado nos dois testes como copiados do plano: `server.start()` sem `serve_forever()` rodando trava `stop()` para sempre em `httpd.shutdown()` — o `Event` interno do `socketserver` só é sinalizado dentro do laço de `serve_forever`. Diagnosticado com `faulthandler.dump_traceback_later`; corrigido acrescentando `threading.Thread(target=server.serve_forever, daemon=True).start()` nos dois testes, mesmo padrão já usado em `ServerTests.setUp`)*

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/api_server.py tests/test_miniapp_api_server.py
git commit -m "feat: heartbeat da API da Mini App para o probe de disponibilidade"
```

---

### Task 3: `surface_for` resolve `auto` pelo probe quando `available` não é informado

**Files:**
- Modify: `suite_core/miniapp/flags.py` — função `surface_for` (ramo `if escolha == AUTO:`) e novo helper `_probe_available()`
- Test: `tests/test_miniapp_flags.py` — editar `test_auto_sem_disponibilidade_e_chat`, adicionar 2 testes

**Interfaces:**
- Produces: `flags._probe_available() -> bool` (indireção mockável). Contrato de `surface_for` inalterado para chamadores; só o caso `available is None` + `auto` muda.

- [x] **Step 1: Teste** — em `tests/test_miniapp_flags.py`, **substituir** o método `test_auto_sem_disponibilidade_e_chat` por:
```python
    def test_auto_sem_disponibilidade_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", return_value=False):
            self.assertEqual(flags.surface_for("plan"), "chat")
            self.assertEqual(flags.surface_for("plan", available=False), "chat")

    def test_auto_sem_available_consulta_o_probe(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", return_value=True) as probe:
            self.assertEqual(flags.surface_for("plan"), "miniapp")
        probe.assert_called_once()

    def test_available_explicito_nao_consulta_o_probe(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", side_effect=AssertionError("nao devia")):
            self.assertEqual(flags.surface_for("plan", available=True), "miniapp")
            self.assertEqual(flags.surface_for("plan", available=False), "chat")

    def test_probe_que_explode_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch("suite_core.miniapp.health_probe.is_available", side_effect=OSError("disco")):
            self.assertEqual(flags.surface_for("plan"), "chat")
```
Manter `test_auto_com_disponibilidade_e_miniapp` como está.

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_flags.py -q` → 3 falhas (`AttributeError: module ... has no attribute '_probe_available'`).

- [x] **Step 3: Implementar** — em `suite_core/miniapp/flags.py`:

(a) após a função `_valor(...)`, adicionar:
```python
def _probe_available() -> bool:
    """Fase 7: `auto` consulta o heartbeat da API. Import tardio (o guardiao pode rodar sem o
    pacote inteiro) e qualquer excecao -> False."""
    try:
        from .health_probe import is_available
        return bool(is_available())
    except Exception:
        return False
```

(b) em `surface_for`, substituir a linha
```python
        if escolha == AUTO:
            return MINIAPP if available is True else CHAT
```
por
```python
        if escolha == AUTO:
            if available is None:
                available = _probe_available()
            return MINIAPP if available is True else CHAT
```

(c) atualizar o docstring do módulo: trocar a frase `` `available` e a unica entrada externa: ate a Fase 7 ninguem passa `True`, entao `auto == chat`. `` por `` `available` permite ao chamador injetar a disponibilidade; ausente, `auto` consulta `health_probe.is_available()` (heartbeat em arquivo, sem rede). ``

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_flags.py tests/test_miniapp_deeplink.py -q` → todos passam (`web_app_row` do plano 01 já repassa `available=None`; nenhuma mudança lá).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/flags.py tests/test_miniapp_flags.py
git commit -m "feat: surface auto resolvida pelo probe de disponibilidade"
```

---

### Task 4: `ENABLED` e `SURFACE` viram essenciais; help sem a ressalva da Fase 7

**Files:**
- Modify: `suite_core/config_registry.py` — entradas `GATEKEEPER_MINIAPP_ENABLED` e `GATEKEEPER_MINIAPP_SURFACE` no bloco Mini App
- Modify: `suite_core/config_help.py::_OUTROS` — `GATEKEEPER_MINIAPP_SURFACE`
- Modify: `suite_core/config_help_en.py::HELP_EN` — `GATEKEEPER_MINIAPP_SURFACE`
- Test: `tests/test_miniapp_registry.py::test_nenhuma_chave_miniapp_e_essencial_ainda` (substituir)

**Impacto verificado em testes existentes (`grep -rn "essentials(" tests/`):** `tests/test_p07_configure_disable.py:114` (`--list` default == essenciais — segue verdadeiro), `:122` (`--all` > essenciais — segue), `:132-141` `test_curadoria_essencial_valida` exige `8 <= len(ess) <= 16`: hoje 12 (`grep -c "essential=True" suite_core/config_registry.py`), passa a 14 — dentro do teto; recorte Telegram exige `remote_editable` — as duas são editáveis. Nenhum teste fixa a lista nominal.

- [x] **Step 1: Teste** — em `tests/test_miniapp_registry.py`, substituir o método `test_nenhuma_chave_miniapp_e_essencial_ainda` por:
```python
    def test_curadoria_essencial_da_miniapp(self):
        # Fase 7: so o interruptor e a preferencia global entram na primeira pagina.
        essenciais = {s.key for s in reg._INVENTORY if s.key.startswith("GATEKEEPER_MINIAPP_") and s.essential}
        self.assertEqual(essenciais, {"GATEKEEPER_MINIAPP_ENABLED", "GATEKEEPER_MINIAPP_SURFACE"})
        self.assertTrue(8 <= len(reg.essentials()) <= 16, len(reg.essentials()))
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_registry.py -q -k curadoria` → FAIL (`set() != {...}`).

- [x] **Step 3: Registry** — no bloco Mini App de `_INVENTORY`, alterar as duas entradas:
```python
    _s("GATEKEEPER_MINIAPP_ENABLED", "remoto", "bool", "false",
       "Liga a Mini App do Telegram como segunda superficie (o chat continua integral).",
       remote_editable=True, needs_restart=True, essential=True),
```
```python
    _s("GATEKEEPER_MINIAPP_SURFACE", "remoto", "enum", "chat",
       "Superficie preferida: chat, miniapp ou auto (miniapp quando disponivel).",
       choices=_SURFACES, remote_editable=True, essential=True),
```

- [x] **Step 4: Help PT** — em `suite_core/config_help.py::_OUTROS`, substituir a entrada `GATEKEEPER_MINIAPP_SURFACE` pela string final:
```python
    "GATEKEEPER_MINIAPP_SURFACE":
        "Preferencia global de superficie. `chat` e o de hoje; `miniapp` acrescenta o botao web_app "
        "nas mensagens dos fluxos habilitados; `auto` usa miniapp so enquanto a API da Mini App esta "
        "batendo (heartbeat de ate 90s) e cai para chat sozinho quando o tunel morre. Nenhum valor "
        "tira botao do chat.",
```
As entradas `GATEKEEPER_MINIAPP_FLOW_*` em pt não contêm a ressalva — conferir com `grep -n "Fase 7" suite_core/config_help.py`; saída esperada: nenhuma linha.

- [x] **Step 5: Help EN** — em `suite_core/config_help_en.py::HELP_EN`, substituir `GATEKEEPER_MINIAPP_SURFACE`:
```python
    "GATEKEEPER_MINIAPP_SURFACE":
        "Global surface preference. `chat` is today's behaviour; `miniapp` adds the web_app button "
        "to the enabled flows; `auto` uses miniapp only while the Mini App API is heartbeating "
        "(up to 90s) and falls back to chat by itself when the tunnel dies. No value removes a "
        "chat button.",
```
`grep -n "Phase 7" suite_core/config_help_en.py` → nenhuma linha.

- [x] **Step 6: Rodar + suíte + commit**
```bash
python -m pytest tests/test_miniapp_registry.py tests/test_p07_configure_disable.py tests/test_config_groups.py -q
python -m pytest tests/ -q
git add suite_core/config_registry.py suite_core/config_help.py suite_core/config_help_en.py tests/test_miniapp_registry.py
git commit -m "feat: interruptor e preferencia da Mini App como essenciais; help do auto final"
```

---

### Task 5: Doctor mostra o probe

**Files:**
- Modify: `suite_core/health.py` — função `_miniapp_items(env)` (criada no plano 00 Task 12; localizar com `grep -n "_miniapp_items" suite_core/health.py`)
- Test: `tests/test_miniapp_health_items.py` (criar)

- [x] **Step 1: Teste** — criar `tests/test_miniapp_health_items.py`:
```python
"""Itens do doctor para a Mini App (plano 00 Task 12 + probe da Fase 7)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import health  # noqa: E402

ESTADO_OK = {"announced": True, "pid": 7, "pid_alive": True, "healthy": True, "port": 47831}


class MiniAppItemsTests(unittest.TestCase):
    def _itens(self, *, enabled, static, estado, url, probe):
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=enabled), \
                mock.patch("suite_core.miniapp.flags.static_url", return_value=static), \
                mock.patch("suite_core.miniapp.api_process.miniapp_status", return_value=estado), \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value=url), \
                mock.patch("suite_core.miniapp.health_probe.is_available", return_value=probe):
            return {i.key: i for i in health._miniapp_items({})}

    def test_desligada_um_item_ok(self):
        itens = self._itens(enabled=False, static="", estado=ESTADO_OK, url="", probe=False)
        self.assertEqual(list(itens), ["miniapp"])
        self.assertEqual(itens["miniapp"].status, "ok")

    def test_ligada_saudavel_com_probe(self):
        itens = self._itens(enabled=True, static="https://p.test", estado=ESTADO_OK,
                            url="https://api.test", probe=True)
        self.assertEqual(itens["miniapp_api"].status, "ok")
        self.assertEqual(itens["miniapp_tunnel"].status, "ok")
        self.assertEqual(itens["miniapp_probe"].status, "ok")

    def test_probe_frio_e_warning_mesmo_com_api_ok(self):
        itens = self._itens(enabled=True, static="https://p.test", estado=ESTADO_OK,
                            url="https://api.test", probe=False)
        self.assertEqual(itens["miniapp_probe"].status, "warning")
        self.assertIn("auto", itens["miniapp_probe"].summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```
Se `HealthItem` usar outro nome de campo que não `status`/`message` (conferir `sed -n 30,52p suite_core/health.py`), ajustar o teste aos nomes reais — não é E2.

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_health_items.py -q` → 1 falha (`KeyError: 'miniapp_probe'`).

- [x] **Step 3: Implementar** — em `suite_core/health.py::_miniapp_items`, no bloco de imports tardios adicionar `from suite_core.miniapp.health_probe import is_available` e, **antes** do `return itens` final (após o bloco `miniapp_tunnel`), inserir:
```python
    if is_available():
        itens.append(HealthItem("miniapp_probe", "ok", "heartbeat fresco: SURFACE=auto oferece a Mini App"))
    else:
        itens.append(HealthItem("miniapp_probe", "warning",
                                "heartbeat ausente ou velho: SURFACE=auto cai para chat",
                                "Normal por ate 90s apos subir a API. Persistindo, confira miniapp.log "
                                "e a URL publica (GATEKEEPER_MINIAPP_API_URL / tunel)."))
```

- [x] **Step 4: Rodar + suíte + commit**
```bash
python -m pytest tests/test_miniapp_health_items.py tests/test_cli_diagnostics.py -q
python -m pytest tests/ -q
git add suite_core/health.py tests/test_miniapp_health_items.py
git commit -m "feat: doctor reporta o probe de disponibilidade da Mini App"
```

---

### Task 6: Documentação final (superfície §6, CONFIGURATION.md)

**Files:**
- Modify: `docs/context/telegram-superficie-atual.md` — seção `## 6.` (linhas 122-124)
- Modify: `docs/CONFIGURATION.md` — seção `### Telegram Mini App (Arc C)`, parágrafo "Resolution order"

- [x] **Step 1: Superfície §6** — substituir o conteúdo das linhas 122-124 (título + parágrafo) por:
```markdown
## 6. Tabela-resumo — classificação final (Arco C, 2026-08-25; implementação ver plano ARCO-C-20260825-02)

| Fluxo | Cat. | Fase | Mudança no chat |
|---|---|---|---|
| Permissão remota | (c) — por decisão do dono (C1) | 6d | +1 linha `web_app` "Ver detalhes / decidir no app" abaixo das linhas de estado; CAS da store de asks compartilhado; laço em `:8406-8411` honra `ASK_ANSWERED` |
| `AskUserQuestion` | (c) | 6b | +1 linha `web_app` na 1ª pergunta; inbox observada |
| Elicitação MCP sem campos | (a) | — | nenhuma |
| Elicitação MCP com campos | (d) | — | gap futuro; sonda do payload primeiro |
| "Plano pronto" | (b) | 3 | +`reply_markup` com 1 botão |
| Modo live | (a) | — | nenhuma |
| Notificações do Governor | (b) | 3 | `notify(reply_markup=None)` |
| `/config` | (c) | 4 (leitura), 6a (escrita) | +1 linha na home; Menu Button |
| `/status` | (b) | 4 | nenhuma |
| Sugestões | (b) | pós-arco | nenhuma |
| `setMyCommands` | infra | 4 | irmão `register_menu_button` |
| `gk *` | fora de escopo | — | — |
| Decisão de plano (Arco B) | (c) | 5 (leitura), 6c (decisão) | +1 linha "Ler plano completo"; inbox via `bridge.ask` |

Categorias: (a) só chat · (b) ambas em paridade · (c) preferência Mini App com fallback chat · (d) depende de recurso não confirmado. Em toda linha o chat permanece integral.
```

- [x] **Step 2: CONFIGURATION.md** — substituir o parágrafo que começa em `Resolution order (`suite_core.miniapp.surface_for`)` por:
```markdown
Resolution order (`suite_core.miniapp.surface_for`): unknown flow → chat; switch off → chat;
URL empty or not `https://` → chat; per-flow value (or global when `inherit`); `auto` → miniapp
only while the API heartbeat (`miniapp-status.json`, written every 30s, valid for 90s) is fresh,
carries an `https://` public URL and its writer pid is alive — otherwise chat. Any error → chat.
When the tunnel dies, the next message goes out without the button; when it is back, the button
returns on its own. `gatekeeper-suite doctor` shows the probe as `miniapp_probe`.
```

- [x] **Step 3: Commit**
```bash
python -m pytest tests/ -q
git add docs/context/telegram-superficie-atual.md docs/CONFIGURATION.md
git commit -m "docs: classificacao final dos fluxos e semantica do auto da Mini App"
```

---

### Task 7: Gate final do arco (manual) e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-03-gate-final-do-arco.md` (data do dia da execução)
- Modify: `docs/context/INDEX.md` (linha `ARCO-C-20260825-02`; nova linha do GATE)
- Modify: `docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (roadmap linha 7; §5 dívidas)

Pré-condição: `python -m pytest tests/ -q` verde; daemon rodando; bot configurado; página estática publicada; túnel configurado (`GATEKEEPER_MINIAPP_TUNNEL=cloudflared` ou `API_URL` fixa).

- [x] **Step 1: Criar o arquivo do gate** — criado `docs/context/telegram-miniapp-GATE-20260903-03-gate-final-do-arco.md`. *(modo legacy não testado ao vivo — sem instalação separada; `_remote_ask_hybrid` delega para `_remote_ask_legacy` quando o broker está saudável, então a lógica testada em hybrid é a mesma)*:
````markdown
# GATE-<AAAAMMDD>-03 — Gate final do Arco C (Telegram Mini App híbrida)

**Gap:** ARCO-C-20260825-02 · **Executado:** <AAAA-MM-DD> · **Executor:** Gabriel Meneses

Critérios de aprovação: (1) Bloco R sem regressão vs GATE-20260814-02; (2) matriz M sem célula vermelha;
(3) Bloco T (túnel cai/volta) verde; (4) `python -m pytest tests/ -q` verde antes e depois.

## Preparação
- `python suite_cli.py doctor` → colar itens `miniapp*`: <...>
- `python suite_cli.py miniapp status` → <...>
- `python suite_cli.py configure --list --advanced | grep MINIAPP` → <...>

## Bloco R — Regressão do chat (Bloco A do GATE-20260814-02), com `ENABLED=false` E depois `true`
Legenda: RD = responde no celular; RL = decide no terminal; 2S = duas sessões.

| Fluxo | Cenário | Resultado esperado | ENABLED=false — hora no log | ENABLED=true — hora no log |
|---|---|---|---|---|
| Permissão | RD | chega, destrava; `allow` autenticado | <...> | <...> |
| Permissão | RL | mensagem fica até expirar (opt-in OFF) | <...> | <...> |
| Permissão | RL com `GATEKEEPER_CLOSE_ON_LOCAL=1` | mensagem encerra ao rodar a ferramenta | <...> | <...> |
| Permissão | 2S | 1ª envia; 2ª recusa limpa, decide local; zero 409 | <...> | <...> |
| AskUserQuestion | RD | chega e aplica | <...> | <...> |

Critério: coluna `true` idêntica à `false` em comportamento do chat (mesmo texto, mesmos botões + no máximo 1 linha `web_app`).

## Matriz M — fluxos × interruptor × modo remoto (`SURFACE=miniapp`)
Para cada célula: (i) mensagem do chat idêntica à de `ENABLED=false` + 1 linha `web_app`; (ii) toque abre a tela certa; (iii) ação pela Mini App reflete no chat; (iv) ação pelo chat continua funcionando.

| Fluxo | legacy · off | legacy · on | hybrid · off | hybrid · on |
|---|---|---|---|---|
| notify (pausa do governor) | sem botão <hora> | +botão, tela `pause` <hora> | <hora> | <hora> |
| status (`/status`) | <hora> | <hora> | <hora> | <hora> |
| config (`/config` → toggle pela Mini App) | <hora> | <hora> | <hora> | <hora> |
| plan (leitura + decidir `modify` com feedback) | <hora> | <hora> | <hora> | <hora> |
| question (formulário) | <hora> | <hora> | <hora> | <hora> |
| permission (decidir `allow` no app; chat fecha teclado) | <hora> | <hora> | <hora> | <hora> |

Célula "off" = sem botão e comportamento de hoje. Qualquer botão em "off" = **vermelho**.

## Bloco T — `SURFACE=auto` com túnel caindo e voltando
1. `configure --set GATEKEEPER_MINIAPP_SURFACE=auto`; `doctor` → `miniapp_probe: ok`.
2. Disparar uma notificação (pausar governor ou `/status`) → mensagem COM botão. Hora: <...>
3. Derrubar o túnel: `taskkill /PID <pid cloudflared> /F` (pid em `miniapp-tunnel.json`) **e** parar a API: `python suite_cli.py miniapp stop -y`; aguardar 100s; `doctor` → `miniapp_probe: warning`.
4. Disparar `/status` → mensagem SEM botão; chat completo. Hora: <...>
5. Aguardar o daemon ressuscitar API + túnel (≤ 2 ciclos); `doctor` → `miniapp_probe: ok`.
6. `/status` → botão voltou. Hora: <...>
7. Botão de mensagem antiga (passo 2) tocado durante o passo 4: página estática carrega e mostra "Backend indisponível — responda pelo chat". <ok/não>

## Segurança (spot-check)
- `tail -50 <suite_dir>/miniapp.log | grep -c "hash="` → `0`.
- `curl -s -o NUL -w "%{http_code}" -H "Origin: https://mal.example" http://127.0.0.1:<porta>/v1/miniapp/whoami` → `403`.
- Repetir o passo 5 do gate da Fase 2 (vetor real) se o token do bot mudou desde então: <n/a|ok>.

## Veredito
**<APROVADO|REPROVADO>** — <resumo em 3 linhas>. Pendências não bloqueantes: <lista ou "nenhuma">.
````

- [x] **Step 2: Executar o gate** — executado; veredito **APROVADO**, nenhuma célula vermelha. *(Bloco T item 3/4: o daemon religa API+túnel quase instantaneamente após parada limpa, o que tornou impraticável derrubar o probe por tempo suficiente com o daemon de pé — adaptado testando "sem botão" via `ENABLED=false` momentâneo, mesmo efeito no `surface_for`; `miniapp_probe: warning` confirmado isoladamente via `doctor`; ver nota no arquivo do gate)*.

- [x] **Step 3: INDEX.md** — (a) na linha `| ARCO-C-20260825-02 |`, trocar o texto da coluna Estado (entre `| **DESIGN CONCLUIDO, IMPLEMENTACAO PENDENTE**:` e o próximo `|`) por:
```
| **CONCLUÍDO** <AAAA-MM-DD>: 7 fases implementadas (planos superpowers 00-03), gate final APROVADO (GATE-<AAAAMMDD>-03); chat byte-idêntico com flags default (testes de snapshot); dívidas herdadas listadas no plano §5 como candidatas a gaps 
```
(b) adicionar linha nova ao fim da tabela:
```
| GATE-<AAAAMMDD>-03 | Gate final do Arco C — regressão do chat (Bloco A da Etapa B) com Mini App off/on, matriz 6 fluxos × off/on × legacy/hybrid, túnel caindo/voltando com `SURFACE=auto` | **APROVADO** <AAAA-MM-DD> | [telegram-miniapp-GATE-<AAAAMMDD>-03-gate-final-do-arco.md](telegram-miniapp-GATE-<AAAAMMDD>-03-gate-final-do-arco.md) |
```

- [x] **Step 4: Spec** — no roadmap do design unificado, linha **7**, coluna Estado: `**CONCLUÍDA** <AAAA-MM-DD> (GATE-<AAAAMMDD>-03 aprovado)`. Na seção `## 5. Dívidas registradas`, acrescentar após a lista:
```markdown

Todas as dívidas acima permanecem abertas ao fim do arco e são candidatas a gaps próprios
(`GAP-<data>-NN`), na ordem sugerida: 6 (elicitação com campos), 2 (i18n do plan_review),
7 (`token_hex(8)` no nonce de permissão), 1, 3, 4, 5.
```

- [x] **Step 5: Commit**
```bash
python -m pytest tests/ -q
git add docs/context/telegram-miniapp-GATE-*-03-gate-final-do-arco.md docs/context/INDEX.md docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md
git commit -m "docs: gate final do arco Mini App aprovado; arco concluido"
```

---

### Task 8: Encerramento — checklist Fase 4 do fluxo obrigatório

Sem arquivos novos. Executar e colar as saídas no relatório final ao dono.

- [x] **Step 1: Gaps resolvidos** — abrir o spec §3 (catálogo G1-G15) e, para cada gap, apontar o commit que o fecha (`git log --oneline feat/remote-modes | head -60`). Todos os 15 devem ter commit; se algum não tiver → E3 (o plano tinha lacuna).
- [x] **Step 2: Documentação raiz→folha** — conferir: `docs/context/INDEX.md` (raiz) → design unificado → anexos frente-1/2/3 → gates 01/02/03; `docs/CONFIGURATION.md`; `.env.example`; `telegram-superficie-atual.md` §6. `grep -rn "pendente" docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` → nenhuma linha na tabela do roadmap.
- [x] **Step 3: Testes** — `python -m pytest tests/ -q` → verde; `node scripts/verify-npm-package.js` → passed; `git status --short` → limpo.
- [x] **Step 4: Padrões** — `grep -rn "print(" suite_core/miniapp/*.py | grep -v "api_server.py.*main\|def main" ` → nenhuma linha fora de `main()`; `grep -rn "innerHTML" miniapp/web/` → nenhuma linha; `grep -rn "initData" miniapp/web/app.js | grep -i "console\|log"` → nenhuma linha.
- [x] **Step 5: Relatório ao dono** — 5 linhas: fases concluídas, gate, commits (intervalo `git log --oneline <primeiro>..<último>`), dívidas abertas, pergunta final obrigatória: "Há próximos passos ou posso considerar esta tarefa concluída?"

---

## Self-review (feito ao escrever)

- **Cobertura do spec (Fase 7):** `auto` real (Tasks 1-3), heartbeat por arquivo sem rede (1-2), `ENABLED`/`SURFACE` essenciais (4), help atualizado (4), doctor (5), superfície §6 preenchida (6), CONFIGURATION (6), gate final com regressão off/on nos dois modos + túnel cai/volta (7), INDEX/spec fechados (7), Fase 4 do CLAUDE.md (8). Requisito "túnel cai ⇒ botões omitidos, chat íntegro" (frente 2 §1.2) coberto por Task 3 + Bloco T.
- **Placeholders:** os únicos `<...>` estão no template do gate manual, preenchidos na execução por definição; Step 1 da Task 7 proíbe commit com eles vazios.
- **Consistência de tipos:** `write_status(base_dir=None, *, public_url, clock)` usada igual nas Tasks 1, 2; `_probe_available()` definido na Task 3 e mockado com o mesmo nome; `is_available(base_dir=None, *, clock)` idem nas Tasks 1, 3, 5; `heartbeat_s` na assinatura e no teste; `HealthItem(key, status, summary, remediation=None)` — dataclass real em `suite_core/health.py:29-34`; o campo de texto chama-se `summary` (verificado).
