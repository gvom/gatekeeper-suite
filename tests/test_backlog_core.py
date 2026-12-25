import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from suite_core.manifest import ManifestStore
from suite_core.profiles import ProfileStore
from suite_core.secrets import SecretStore, split_secret_env
from suite_core.project_policy import load_project_policy, write_project_policy
from suite_core.backend_health import BackendCircuitStore
from suite_core.notifications import NotificationPreferenceStore, NotificationPreferences
from suite_core.recovery_journal import RecoveryJournal
from suite_core.redaction import redact_object
from suite_core.transaction import InstallationTransaction, rollback_transaction
from scripts.harden_gatekeeper import harden_text


class CoreBacklogTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="gk-core-"))
        self.old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.temp / "claude")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.old
        shutil.rmtree(self.temp, ignore_errors=True)

    def test_transaction_rolls_back_overwrite_and_new_file(self):
        target = self.temp / "target.txt"
        target.write_text("before", encoding="utf-8")
        new_file = self.temp / "new.txt"
        tx = InstallationTransaction(self.temp / "transactions")
        tx.write_bytes(target, b"after")
        tx.write_bytes(new_file, b"created")
        tx.commit()
        self.assertEqual(target.read_text(), "after")
        self.assertTrue(rollback_transaction(tx.directory))
        self.assertEqual(target.read_text(), "before")
        self.assertFalse(new_file.exists())

    def test_transaction_context_rolls_back_on_error(self):
        target = self.temp / "data.txt"
        target.write_text("original", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            with InstallationTransaction(self.temp / "tx") as tx:
                tx.write_bytes(target, b"changed")
                raise RuntimeError("boom")
        self.assertEqual(target.read_text(), "original")

    def test_manifest_detects_drift(self):
        installed = self.temp / "claude" / "hooks" / "sample.py"
        installed.parent.mkdir(parents=True)
        installed.write_text("one", encoding="utf-8")
        store = ManifestStore(self.temp / "claude" / "gatekeeper-suite" / "installation.json")
        manifest = store.create(("governor",), (installed,), origin="test")
        self.assertEqual(store.drift(manifest)["modified"], [])
        installed.write_text("two", encoding="utf-8")
        self.assertTrue(store.drift(manifest)["modified"])

    def test_profiles_never_persist_secrets(self):
        store = ProfileStore(self.temp / "profiles")
        profile = store.save("work", ("gatekeeper",), {
            "GATEKEEPER_AUTO_FLOOR": "strict",
            "OPENAI_API_KEY": "secret-value",
            "GATEKEEPER_REMOTE_TOKEN": "bot-token",
        })
        self.assertEqual(profile.env, {"GATEKEEPER_AUTO_FLOOR": "strict"})
        disk = json.loads((self.temp / "profiles" / "work.json").read_text())
        self.assertNotIn("secret-value", json.dumps(disk))

    def test_recovery_journal_keeps_concurrent_sessions(self):
        journal = RecoveryJournal(self.temp / "recovery")
        first = journal.create(session_id="session-a", tool="Bash")
        second = journal.create(session_id="session-b", tool="Edit")
        self.assertNotEqual(first.record_id, second.record_id)
        self.assertEqual(len(journal.pending()), 2)
        journal.update(first.record_id, "resumed")
        self.assertEqual([record.session_id for record in journal.pending()], ["session-b"])

    def test_redaction_handles_nested_secrets_and_tokens(self):
        value = redact_object({"token": "abc", "nested": {"text": "Bearer super-secret-token"}})
        self.assertEqual(value["token"], "<redacted>")
        self.assertNotIn("super-secret-token", json.dumps(value))

    def test_secret_store_keeps_credentials_outside_public_env(self):
        public, secret = split_secret_env({
            "GATEKEEPER_AUTO_FLOOR": "strict",
            "OPENAI_API_KEY": "secret-value",
        })
        self.assertEqual(public, {"GATEKEEPER_AUTO_FLOOR": "strict"})
        store = SecretStore(self.temp / "secrets.json")
        store.write(secret)
        self.assertEqual(store.read()["OPENAI_API_KEY"], "secret-value")
        secret_path = self.temp / "secrets.json"

        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(secret_path.stat().st_mode), 0o600)
        else:
            # Windows não representa ACLs NTFS por meio dos bits POSIX de st_mode.
            # Neste sistema, validamos que o arquivo dedicado foi criado corretamente;
            # a restrição de acesso depende das ACLs herdadas do perfil do usuário.
            self.assertTrue(secret_path.is_file())
            self.assertFalse(secret_path.is_symlink())

    def test_project_policy_resolves_nearest_parent(self):
        root = self.temp / "project"
        child = root / "src" / "module"
        child.mkdir(parents=True)
        path = write_project_policy(str(root), floor="balanced", autonomous=True, profile="work")
        policy = load_project_policy(str(child))
        self.assertEqual(policy.path, path)
        self.assertEqual(policy.floor, "balanced")
        self.assertTrue(policy.autonomous)

    def test_backend_circuit_is_isolated_per_provider(self):
        store = BackendCircuitStore(self.temp / "cb.json")
        for _ in range(3):
            store.failure("gemini", threshold=3, reset_seconds=60)
        self.assertTrue(store.is_open("gemini"))
        self.assertFalse(store.is_open("ollama"))
        store.success("gemini")
        self.assertFalse(store.is_open("gemini"))

    def test_circuit_update_reports_when_the_lease_is_unavailable(self):
        # Both mutators used to return None whether or not they wrote. Two concurrent hook
        # processes therefore silently lost updates: a dropped success() keeps a recovered
        # backend in cooldown for the whole window, a dropped failure() keeps retrying a
        # dead one, and nothing anywhere recorded either.
        from suite_core.locks import FileLease
        store = BackendCircuitStore(self.temp / "cb.json")
        self.assertTrue(store.failure("gemini", threshold=1, reset_seconds=60))
        self.assertTrue(store.is_open("gemini"))
        blocker = FileLease("gatekeeper-circuit-state", directory=self.temp, stale_after=30.0)
        self.assertTrue(blocker.acquire())
        try:
            self.assertFalse(store.success("gemini"))
            self.assertTrue(store.is_open("gemini"), "state must stay untouched when dropped")
        finally:
            blocker.release()
        self.assertTrue(store.success("gemini"))
        self.assertFalse(store.is_open("gemini"))

    def test_circuit_update_survives_a_dead_lease_owner(self):
        # The two defects compounded: a process that died holding the store lease made every
        # other process's update vanish until the 30s age window elapsed.
        store = BackendCircuitStore(self.temp / "cb.json")
        (self.temp / "gatekeeper-circuit-state.lock").write_text(
            json.dumps({"pid": _dead_pid(), "createdAt": time.time()}), encoding="utf-8"
        )
        self.assertTrue(store.failure("gemini", threshold=1, reset_seconds=60))
        self.assertTrue(store.is_open("gemini"))

    def test_notification_preferences_persist_and_honor_quiet_hours(self):
        store = NotificationPreferenceStore(self.temp / "notifications.json")
        prefs = NotificationPreferences(heartbeat=False, quiet_start=0, quiet_end=0)
        store.save(prefs)
        loaded = store.load()
        self.assertFalse(loaded.heartbeat)
        self.assertTrue(loaded.in_quiet_hours())


    def test_health_report_does_not_claim_hooks_when_not_installed(self):
        # A politica tambem conta como registro desde o modo hardened, e o fragmento vive em caminho
        # de sistema, fora do `CLAUDE_CONFIG_DIR` isolado deste teste. Sem neutraliza-la, a politica
        # real da maquina responde por "nao instalado" e o teste afirma o contrario do que verifica.
        from suite_core import observability as obs
        from suite_core.health import build_health_report
        original = obs.policy_hooks
        obs.policy_hooks = lambda: {}
        self.addCleanup(lambda: setattr(obs, "policy_hooks", original))
        report = build_health_report()
        item = report.item("hooks")
        self.assertIsNotNone(item)
        self.assertEqual(item.status, "warning")
        self.assertIn("not installed", item.summary)


    def test_governor_remote_uses_saved_notification_preferences(self):
        from governor.remote import RemoteInteractionBridge
        store = NotificationPreferenceStore()
        store.save(NotificationPreferences(pause=False, resume=True, recovery=True, heartbeat=True))
        calls = []
        def transport(method, params, timeout):
            calls.append((method, params))
            return {"ok": True}
        bridge = RemoteInteractionBridge(enabled=True, transport=transport, chat_id="1")
        self.assertFalse(bridge.notify("pause", event="pause"))
        self.assertTrue(bridge.notify("resume", event="resume"))
        self.assertEqual(len(calls), 1)

    # Every anchor the hardener requires must be present: it refuses to patch a drifted
    # source rather than silently skipping an injection.
    HARDENER_SOURCE = r'''import os
def _ensure_httpx():
    try:
        import httpx as _h
        return _h, True
    except ImportError:
        pass
    import subprocess as _sp
    _sp.run(["pip", "install", "httpx"])
    return None, False
httpx, HAS_HTTPX = _ensure_httpx()
def _gatekeeper_config_dir() -> str:
    override = os.getenv("CLAUDE_CONFIG_DIR")
    base = os.path.expanduser(override) if override else os.path.expanduser("~/.claude")
    return os.path.abspath(base)


def _gatekeeper_path(name: str) -> str:
    return os.path.join(_gatekeeper_config_dir(), name)


HOOK_VERSION      = "8.2"
LOG_FILE = _gatekeeper_path("gatekeeper.log")
SESSION_FILE = _gatekeeper_path("gatekeeper_session.json")
CACHE_FILE = _gatekeeper_path("gatekeeper_cache.json")
REMOTE_ASK_FILE = _gatekeeper_path("gatekeeper_remote_asks.json")
_FAILOPEN_STATE = _gatekeeper_path("gatekeeper_failopen.json")
_HTTP_CACHE_PATH = _gatekeeper_path("gatekeeper_http_cache.json")
_SECRET_KEY_FILE = _gatekeeper_path("gatekeeper_secret.key")
SENSITIVE_STATE = (
    re.compile(r'(?:gatekeeper|qwen_guardian)_(?:session|secret|failopen|cache|http_cache|cb|remote_asks)', re.IGNORECASE),
)
GIT_READ_ONLY = {
    "status",
    "add",
}
def _status_report(event):
    lines = ["status"]
    return "\n".join(lines)
def _is_autonomous(session_id, data=None):
    if not session_id:
        return False
    return True
def _auto_floor(session_id="", data=None):
    val = data.get("auto_floor") if isinstance(data, dict) else None
    return val or "strict"
def _provider_fixture(body):
    log(f"Ollama raw (stream): {body[:200]}")
def smart_review(event):
    # Sem `backend` no escopo: e exatamente a funcao onde a injecao por backend produzia
    # NameError, e o fixture existe para provar que o hardener nao a alcanca.
    def _call_sr(full_p, min_p):
        try:
            content_str = _dispatch_backend(LLM_BACKEND, full_p, min_p, 30)
        except Exception:
            return None
def _backend_circuit_is_open(backend: str) -> bool:
    return False
def _backend_circuit_success(backend: str) -> None:
    pass
def _backend_circuit_failure(backend: str) -> None:
    pass
def query_llm(event):
    chain = ["ollama"]
    deadline = time.time() + 10
    _chain = [backend for backend in chain if not _backend_circuit_is_open(backend)]
    for backend in _chain:
        _backend_started_at = time.time()
        remaining = deadline - time.time()
        try:
            content_str = "{}"
            _backend_circuit_success(backend)
            decision, reason = _parse_llm_response(content_str, _fallback)
            globals()["_GATEKEEPER_LAST_BACKEND"] = backend
            return decision, f"[{backend}] {reason}"
        except Exception:
            _backend_circuit_failure(backend)
def main():
    decision = "allow"
    try:
        raw = sys.stdin.buffer.read()
        event = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        sys.exit(0)
    try:
        record_decision(event, decision)
    except Exception:
        pass

# ─── CLI (toggle mid-sessao, sem stdin) ──────────────────────────────────────
def _apply_autonomous(sid, sub, floor=None):
    return "ok"
'''
    def test_gatekeeper_hardener_removes_runtime_pip_and_requires_config_dir_paths(self):
        # The hardener used to rewrite eight `~/.claude/...` literals itself, with blind
        # `str.replace` calls, so the repo source kept writing to the home directory when
        # run directly. Resolution now lives in the source and the hardener only verifies it.
        hardened = harden_text(self.HARDENER_SOURCE)
        self.assertNotIn('"pip", "install"', hardened)
        self.assertIn("CLAUDE_CONFIG_DIR", hardened)
        self.assertEqual(hardened.count("def _gatekeeper_config_dir"), 1)
        with self.assertRaises(RuntimeError):
            harden_text(self.HARDENER_SOURCE.replace(
                '_gatekeeper_path("gatekeeper_cache.json")',
                'os.path.expanduser("~/.claude/gatekeeper_cache.json")'))
        self.assertIn("load_secrets_into_environ", hardened)
        self.assertIn("project_floor", hardened)
        self.assertNotIn("Ollama raw (stream)", hardened)
        self.assertIn("ollama stream response received", hardened)
        self.assertIn("_backend_circuit_is_open", hardened)
        readonly = hardened.split("GIT_READ_ONLY", 1)[1]
        self.assertNotIn('"add"', readonly)
        self.assertEqual(harden_text(hardened), hardened)
        # The per-backend breaker belongs to the chain loop; _call_sr has no `backend`
        # variable, so patching it there would raise NameError at runtime.
        smart_review, chain = hardened.split("def query_llm(", 1)
        self.assertNotIn("_backend_circuit_success(backend)", smart_review)
        self.assertIn("_backend_circuit_success(backend)", chain)
        self.assertIn("_backend_circuit_failure(backend)", chain)
        # Anchored injections that used to be skipped in silence.
        self.assertIn('os.environ["GATEKEEPER_PROJECT_CWD"]', hardened)
        self.assertIn("_gatekeeper_remote_ask_impl = remote_ask", hardened)

    def test_gatekeeper_hardener_fails_loudly_on_a_drifted_anchor(self):
        # A drifted anchor must raise instead of degrading silently: that is how the
        # GATEKEEPER_PROJECT_CWD setter went missing from the installed copy.
        drifted = self.HARDENER_SOURCE.replace(
            'event = json.loads(raw.decode("utf-8", errors="replace"))',
            "event = json.loads(raw)",
        )
        with self.assertRaises(RuntimeError):
            harden_text(drifted)


if __name__ == "__main__":
    unittest.main()

class ProviderDiscoveryTests(unittest.TestCase):
    class _Response:
        def __init__(self, payload):
            self._payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def read(self):
            return json.dumps(self._payload).encode("utf-8")

    def test_openai_provider_discovers_selected_model(self):
        from suite_core.providers import probe_provider
        seen = []
        def opener(request, timeout=0):
            seen.append((request.full_url, dict(request.headers), timeout))
            return self._Response({"data": [{"id": "gpt-test"}, {"id": "gpt-other"}]})
        probe = probe_provider("openai", {
            "OPENAI_API_KEY": "secret-value",
            "GATEKEEPER_OPENAI_MODEL": "gpt-test",
        }, opener=opener, clock=iter((1.0, 1.05)).__next__)
        self.assertTrue(probe.reachable)
        self.assertTrue(probe.selected_available)
        self.assertIn("gpt-test", probe.models)
        self.assertEqual(seen[0][0], "https://api.openai.com/v1/models")
        self.assertNotIn("secret-value", probe.detail)

    def test_gemini_model_names_are_normalized(self):
        from suite_core.providers import probe_provider
        def opener(_request, timeout=0):
            return self._Response({"models": [{"name": "models/gemini-test", "baseModelId": "gemini-test"}]})
        probe = probe_provider("gemini", {
            "GATEKEEPER_GEMINI_API_KEY": "secret-value",
            "GATEKEEPER_GEMINI_MODEL": "gemini-test",
        }, opener=opener)
        self.assertEqual(probe.models, ("gemini-test",))
        self.assertTrue(probe.selected_available)

    def test_missing_provider_credential_is_actionable(self):
        from suite_core.providers import probe_provider
        probe = probe_provider("openrouter", {})
        self.assertFalse(probe.configured)
        self.assertFalse(probe.reachable)
        self.assertIn("OPENROUTER_API_KEY", probe.detail)

def _dead_pid() -> int:
    """A pid that has certainly run and certainly exited."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


class PidLivenessTests(unittest.TestCase):
    """Regression: the probe answered True for every pid that had ever existed on Windows.

    ``OpenProcess`` succeeds against an already-terminated process — the kernel keeps the
    process object queryable — so a successful open proved nothing. That left
    ``FileLease._stale`` with only its age branch, so an orphaned ``telegram-poll`` lease
    held the remote-approval poller for its full 180s window, and
    ``SingleInstanceLock.acquire`` refused to start a replacement governor after a crash.
    """

    def test_running_process_is_alive(self):
        from suite_core.locks import pid_alive
        self.assertTrue(pid_alive(os.getpid()))

    def test_exited_process_is_not_alive(self):
        from suite_core.locks import pid_alive
        self.assertFalse(pid_alive(_dead_pid()))

    def test_invalid_pids_are_not_alive(self):
        from suite_core.locks import pid_alive
        for pid in (0, -1, 999999):
            self.assertFalse(pid_alive(pid), f"pid={pid}")

    def test_every_caller_shares_one_implementation(self):
        # It was copied verbatim into three modules, so fixing one left two broken.
        import governor.monitor as monitor
        import suite_core.health as health
        from suite_core.locks import pid_alive
        self.assertIs(health._pid_alive, pid_alive)
        self.assertIs(monitor._pid_alive, pid_alive)

    def test_lease_of_a_dead_owner_is_reclaimed_before_its_age_window(self):
        from suite_core.locks import FileLease
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "orphan.lock").write_text(
                json.dumps({"pid": _dead_pid(), "createdAt": time.time()}), encoding="utf-8"
            )
            lease = FileLease("orphan", directory=directory, stale_after=3600.0)
            self.assertTrue(lease.acquire())
            lease.release()

    def test_lease_of_a_live_owner_is_still_honoured(self):
        from suite_core.locks import FileLease
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "held.lock").write_text(
                json.dumps({"pid": os.getpid(), "createdAt": time.time()}), encoding="utf-8"
            )
            lease = FileLease("held", directory=directory, stale_after=3600.0)
            self.assertFalse(lease.acquire())


class SingleInstanceLockAtomicityTests(unittest.TestCase):
    """Regression: `acquire()` checked ``is_another_instance_running()`` and only afterwards
    wrote the pid file, a non-atomic check-then-write. Concurrent restarts (a needs-restart
    config key toggled while another restart was already in flight) could all pass the check
    and each overwrite the file, leaving more than one monitor believing it holds the lock.
    """

    def test_acquire_of_a_dead_owner_is_reclaimed(self):
        from governor.monitor import SingleInstanceLock
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / "orphan.lock")
            Path(path).write_text(str(_dead_pid()), encoding="utf-8")
            lock = SingleInstanceLock(path)
            self.assertTrue(lock.acquire())
            self.assertEqual(Path(path).read_text(encoding="utf-8"), str(os.getpid()))

    def test_acquire_of_a_live_owner_is_refused(self):
        from governor.monitor import SingleInstanceLock
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / "held.lock")
            live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
            try:
                Path(path).write_text(str(live.pid), encoding="utf-8")
                lock = SingleInstanceLock(path)
                self.assertFalse(lock.acquire())
                # A recusa nao pode ter apagado nem sobrescrito o dono legitimo.
                self.assertEqual(Path(path).read_text(encoding="utf-8"), str(live.pid))
            finally:
                live.terminate()
                live.wait()

    def test_creation_is_exclusive_even_without_a_prior_file(self):
        # O antigo "checa depois escreve" deixava, entre as duas etapas, uma janela onde um
        # segundo `acquire()` (de outro processo) tambem via "ninguem detem o lock" e escrevia
        # por cima. `O_EXCL` fecha essa janela: a criacao do arquivo e a unica fonte de verdade.
        from governor.monitor import SingleInstanceLock
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / "fresh.lock")
            lock = SingleInstanceLock(path)
            self.assertTrue(lock.acquire())
            fd = None
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                self.fail("O_EXCL deveria recusar um arquivo ja existente")
            except FileExistsError:
                pass
            finally:
                if fd is not None:
                    os.close(fd)


class FileLeaseTests(unittest.TestCase):
    def test_lease_serializes_and_recovers_stale_file(self):
        from pathlib import Path
        from suite_core.locks import FileLease
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            first = FileLease("telegram", directory=directory)
            second = FileLease("telegram", directory=directory)
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
            first.release()
            self.assertTrue(second.acquire())
            second.release()

            path = directory / "telegram.lock"
            path.write_text(json.dumps({"pid": 999999, "createdAt": 0}), encoding="utf-8")
            recovered = FileLease("telegram", directory=directory, stale_after=1)
            self.assertTrue(recovered.acquire())
            recovered.release()

class UpdateAndMigrationTests(unittest.TestCase):
    class _Response:
        def __init__(self, payload): self.payload = payload
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def read(self): return json.dumps(self.payload).encode("utf-8")

    def test_update_semver_and_registry_check(self):
        from suite_core.update import is_newer, check_npm_latest
        self.assertTrue(is_newer("2.1.0", "2.0.9"))
        self.assertTrue(is_newer("2.0.0", "2.0.0-beta.1"))
        self.assertFalse(is_newer("2.0.0-beta.1", "2.0.0"))
        info = check_npm_latest("2.0.0", opener=lambda _request, timeout=0: self._Response({"version": "2.1.0"}))
        self.assertTrue(info.update_available)
        self.assertEqual(info.latest, "2.1.0")

    def test_settings_env_prefers_the_vault_and_exposes_nothing(self):
        import contextlib
        import io
        from unittest import mock
        import suite_cli
        from suite_core.miniapp import routes_read
        from suite_core.secrets import settings_env_with_secrets
        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": temp}):
            path = Path(temp) / "settings.json"
            self.assertEqual(settings_env_with_secrets(), {})
            path.write_text(json.dumps({"env": {"OPENAI_API_KEY": "old", "N": 3}}), encoding="utf-8")
            SecretStore().write({"OPENAI_API_KEY": "from-vault"})
            before, output = path.read_bytes(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                values = settings_env_with_secrets()
            self.assertEqual(values, {"OPENAI_API_KEY": "from-vault", "N": "3"})
            self.assertEqual((output.getvalue(), path.read_bytes()), ("", before))
            self.assertEqual(suite_cli._settings_env(), values)
            self.assertEqual(routes_read._settings_env(), values)

    def test_migration_moves_secrets_out_of_settings(self):
        from pathlib import Path
        from suite_core.migrations import migrate_installation
        from suite_core.secrets import SecretStore
        from suite_core.paths import settings_path
        with tempfile.TemporaryDirectory() as temp:
            old = os.environ.get("CLAUDE_CONFIG_DIR")
            os.environ["CLAUDE_CONFIG_DIR"] = temp
            try:
                path = settings_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"env": {"OPENAI_API_KEY": "top-secret", "GATEKEEPER_BACKEND": "openai"}, "hooks": {}}), encoding="utf-8")
                result = migrate_installation(origin="python")
                migrated = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("OPENAI_API_KEY", migrated["env"])
                self.assertEqual(SecretStore().read()["OPENAI_API_KEY"], "top-secret")
                self.assertTrue(result.changed)
            finally:
                if old is None: os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else: os.environ["CLAUDE_CONFIG_DIR"] = old

class SupportBundlePrivacyTests(unittest.TestCase):
    def test_support_bundle_excludes_raw_logs_by_default(self):
        import zipfile
        from suite_core.support import create_support_bundle
        with tempfile.TemporaryDirectory() as temp:
            old = os.environ.get("CLAUDE_CONFIG_DIR")
            os.environ["CLAUDE_CONFIG_DIR"] = temp
            try:
                root = Path(temp)
                (root / "governor").mkdir(parents=True)
                (root / "gatekeeper.log").write_text("Ollama raw: proprietary source code\\n[CHAIN] backend failed token=supersecretvalue123456\\n", encoding="utf-8")
                bundle = create_support_bundle(root / "support.zip")
                with zipfile.ZipFile(bundle) as archive:
                    names = set(archive.namelist())
                    self.assertNotIn("gatekeeper-full-redacted.log", names)
                    summary = archive.read("gatekeeper-log-summary.json").decode("utf-8")
                    self.assertNotIn("proprietary source code", summary)
                    self.assertNotIn("supersecretvalue123456", summary)
            finally:
                if old is None: os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else: os.environ["CLAUDE_CONFIG_DIR"] = old
