"""Optional Telegram bridge shared with Gatekeeper."""
from __future__ import annotations

import json
import os
import secrets
import sys
import time
import urllib.request
from typing import Callable, Mapping, Optional, Sequence, Tuple

from suite_core.notifications import NotificationPreferenceStore, NotificationPreferences
from suite_core.locks import FileLease
from .config import GovernorConfig, load_config

Transport = Callable[[str, dict, int], dict]

TELEGRAM_API_BASE = "https://api.telegram.org"

# Indirection so tests can substitute the HTTP layer without patching urllib globally.
_urlopen = urllib.request.urlopen


def _builtin_transport(method: str, params: dict, timeout: int) -> dict:
    """Self-contained Telegram call, used when the Gatekeeper module is absent.

    Governor is installable without Gatekeeper, so it cannot rely on
    ``gatekeeper._tg_api`` being importable.
    """
    token = os.getenv("GATEKEEPER_REMOTE_TOKEN", "").strip()
    if not token:
        return {}
    request = urllib.request.Request(
        f"{TELEGRAM_API_BASE}/bot{token}/{method}",
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "gatekeeper-suite-governor/2"},
        method="POST",
    )
    with _urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload if isinstance(payload, dict) else {}


def _record_missing_transport() -> None:
    try:
        from suite_core.telemetry import record_event
        record_event("governor_remote_transport_unavailable", {"reason": "no gatekeeper module and no token"})
    except Exception:
        pass


def transport_available(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether a Telegram transport can be resolved for ``env`` (defaults to os.environ)."""
    module = sys.modules.get("gatekeeper")
    if callable(getattr(module, "_tg_api", None)):
        return True
    source = os.environ if env is None else env
    return bool(str(source.get("GATEKEEPER_REMOTE_TOKEN") or "").strip())


def _lazy_transport() -> Optional[Transport]:
    # Reuse Gatekeeper's hardened HTTP path when its module is already loaded in this
    # process. `getattr` is required: from a source checkout `gatekeeper` resolves to a
    # namespace package (no __init__.py) that carries no _tg_api.
    module = sys.modules.get("gatekeeper")
    api = getattr(module, "_tg_api", None)
    if callable(api):
        return api
    if os.getenv("GATEKEEPER_REMOTE_TOKEN", "").strip():
        return _builtin_transport
    _record_missing_transport()
    return None


class RemoteInteractionBridge:
    def __init__(self, config: Optional[GovernorConfig] = None, *, enabled: Optional[bool] = None, transport: Optional[Transport] = None, chat_id: Optional[str] = None, timeout: Optional[int] = None):
        self._config = config or load_config()
        self._enabled = (os.getenv("GATEKEEPER_REMOTE", "").lower() == "telegram") if enabled is None else enabled
        self._transport = transport
        self._chat_id = chat_id if chat_id is not None else os.getenv("GATEKEEPER_REMOTE_CHAT_ID", "")
        try:
            self._timeout = timeout if timeout is not None else int(os.getenv("GATEKEEPER_REMOTE_TIMEOUT", "60"))
        except (TypeError, ValueError):
            self._timeout = 60
        self._preferences = NotificationPreferenceStore().load()

    @property
    def enabled(self) -> bool:
        return bool(self._enabled and self._chat_id)

    def _get_transport(self) -> Optional[Transport]:
        if self._transport is None:
            self._transport = _lazy_transport()
        return self._transport

    def notify(self, text: str, event: str = "pause", critical: bool = False) -> bool:
        if not self.enabled or not self._preferences.allows(event, critical=critical):
            return False
        transport = self._get_transport()
        if not transport:
            return False
        try:
            response = transport("sendMessage", {"chat_id": self._chat_id, "text": text}, 15)
            return bool(response.get("ok"))
        except Exception:
            return False

    def ask(self, prompt: str, options: Sequence[Tuple[str, str]]) -> Optional[str]:
        if not self.enabled or not options:
            return None
        transport = self._get_transport()
        if not transport:
            return None
        # Telegram getUpdates is a shared queue. Serialize full ask cycles so two
        # Claude sessions cannot consume each other's callback updates.
        lease = FileLease("telegram-poll", stale_after=max(120.0, self._timeout + 60.0))
        if not lease.acquire(timeout=min(5.0, max(1.0, self._timeout / 4.0))):
            return None
        try:
            nonce = secrets.token_hex(4)
            keyboard = {"inline_keyboard": [[{"text": label, "callback_data": f"{value}:{nonce}"}] for label, value in options]}
            offset = 0
            try:
                updates = transport("getUpdates", {"timeout": 0, "allowed_updates": ["callback_query"]}, 10)
                if updates.get("ok") and updates.get("result"):
                    offset = updates["result"][-1]["update_id"] + 1
                sent = transport("sendMessage", {"chat_id": self._chat_id, "text": prompt, "reply_markup": keyboard}, 15)
                if not sent.get("ok"):
                    return None
            except Exception:
                return None
            deadline = time.time() + self._timeout
            while time.time() < deadline:
                wait = int(min(25, max(1, deadline - time.time())))
                try:
                    updates = transport("getUpdates", {"offset": offset, "timeout": wait, "allowed_updates": ["callback_query"]}, wait + 10)
                except Exception:
                    return None
                for update in updates.get("result", []) if updates.get("ok") else []:
                    offset = max(offset, update.get("update_id", 0) + 1)
                    query = update.get("callback_query")
                    if not isinstance(query, dict):
                        continue
                    if str(query.get("from", {}).get("id", "")) != str(self._chat_id):
                        continue
                    data = str(query.get("data", ""))
                    if not data.endswith(f":{nonce}"):
                        continue
                    try:
                        transport("answerCallbackQuery", {"callback_query_id": query.get("id"), "text": "OK"}, 10)
                        message = query.get("message") or {}
                        if message.get("message_id"):
                            transport("editMessageReplyMarkup", {"chat_id": self._chat_id, "message_id": message["message_id"], "reply_markup": {"inline_keyboard": []}}, 10)
                    except Exception:
                        pass
                    return data.split(":", 1)[0]
            return None
        finally:
            lease.release()



def combined_notifier(bridge: RemoteInteractionBridge):
    def notify(config: GovernorConfig, message: str) -> None:
        try:
            from .recovery import _default_notifier
            _default_notifier(config, message)
        except Exception:
            pass
        bridge.notify(message, event="recovery", critical=True)
    return notify
