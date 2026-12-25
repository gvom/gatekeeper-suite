"""Optional Telegram bridge shared with Gatekeeper."""
from __future__ import annotations

import contextlib
import os
import secrets
import sys
import time
from typing import Callable, Mapping, Optional, Sequence, Tuple

from suite_core.notifications import HOLD, OFF, SOUND, SUGGESTIONS_EVENT, NotificationPreferenceStore
from suite_core.locks import FileLease
from suite_core import ask_registry, i18n, quiet_digest, stale_buttons
from suite_core.remote import polls_directly, telegram_api, telegram_consumer
from suite_core import remote as _remote_pkg
from .config import GovernorConfig, load_config

# So existe com o hibrido instalado; no pacote so-legado nada levanta este erro.
RemoteTransportUnavailable = getattr(_remote_pkg, "RemoteTransportUnavailable", ())

Transport = Callable[[str, dict, int], dict]
TELEGRAM_LIMIT = 4096
BROKER_RESTART_S = 30.0


def _builtin_transport(method: str, params: dict, timeout: int) -> dict:
    """Chamada ao Telegram usada quando o modulo do Gatekeeper nao esta carregado.

    O Governor e instalavel sem o Gatekeeper, entao nao pode depender de `gatekeeper._tg_api`
    existir — e no monitor, que roda em processo proprio, ele nunca esta em `sys.modules`.

    Ate agora esta funcao montava a propria URL com `urllib`. Era um SEGUNDO caminho direto a Bot
    API, cego ao modo: no hibrido, enquanto o broker pescasse o token, este aqui pescaria junto e
    os dois receberiam 409. Delegar ao transporte compartilhado e o que fecha isso — la o modo
    escolhe entre a chamada direta e o broker, e a validacao de forma do token vale nos dois
    caminhos.

    Some com ela a indirecao `_urlopen`, que existia "para o teste substituir a camada HTTP sem
    mexer no urllib global". Era um duble num alias que o codigo de producao nao usa mais; o teste
    agora substitui `urllib.request.urlopen`, que e a fronteira de verdade.

    Mantem a forma de TRES argumentos porque `Transport` e contrato: `RemoteInteractionBridge`
    aceita transporte injetado e ha dubles de teste com exatamente essa assinatura.
    """
    token = os.getenv("GATEKEEPER_REMOTE_TOKEN", "").strip()
    if not token:
        return {}
    return telegram_api(method, params, timeout, token=token)


def _record_missing_transport() -> None:
    try:
        from suite_core.telemetry import record_event
        record_event("governor_remote_transport_unavailable", {"reason": "no gatekeeper module and no token"})
    except Exception:
        pass


def _trace_notify_failure(event: str, cause: str) -> None:
    """Telemetria de entrega falhada (SUB-09). Só classificação: nome do evento + classe da
    causa — nunca o texto da mensagem, que pode carregar rótulo de sessão."""
    try:
        from suite_core.telemetry import record_event
        record_event("remote_notify_failed", {"event": str(event), "cause": str(cause)[:80]})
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


class RemoteInteractionBridge:
    def __init__(self, config: Optional[GovernorConfig] = None, *, enabled: Optional[bool] = None, transport: Optional[Transport] = None, chat_id: Optional[str] = None, timeout: Optional[int] = None):
        self._config = config or load_config()
        self._enabled = (os.getenv("GATEKEEPER_REMOTE", "").lower() == "telegram") if enabled is None else enabled
        self._transport = transport
        self._chat_id = chat_id if chat_id is not None else os.getenv("GATEKEEPER_REMOTE_CHAT_ID", "")
        try:
            # Default canonico e 200 (suite_core/config_registry.py, decisao do dono em
            # 2026-08-18/P03: 60s era menor que a latencia do classificador local e toda
            # permissao remota nascia praticamente vencida) -- aqui divergia em "60", sozinho.
            self._timeout = timeout if timeout is not None else int(os.getenv("GATEKEEPER_REMOTE_TIMEOUT", "200"))
        except (TypeError, ValueError):
            self._timeout = 200
        self._preferences = NotificationPreferenceStore().load()
        self._retry_wait_s = 3.0
        # A ultima pergunta chegou ao Telegram? Sem resposta e nao enviada sao casos diferentes.
        self.last_ask_delivered = False

    @property
    def enabled(self) -> bool:
        return bool(self._enabled and self._chat_id)

    def reload_preferences(self) -> None:
        self._preferences = NotificationPreferenceStore().load()

    def _get_transport(self) -> Optional[Transport]:
        if self._transport is None:
            self._transport = _lazy_transport()
        return self._transport

    def notify(self, text: str, event: str = "pause", critical: bool = False,
               reply_markup: Optional[dict] = None) -> bool:
        # Falha de entrega COM TRAÇO (SUB-ETAPA-B-20260814-01-09): a investigação do SUB-03
        # mediu 6 de 24 conclusões entregues e zero telemetria — o `except Exception: False`
        # apagava a diferença entre "desligado por escolha" (as duas primeiras saídas, sem
        # traço de propósito) e "quis enviar e não consegui" (as de baixo, agora rastreadas).
        if not self.enabled:
            return False
        entrega = self._preferences.delivery(event, critical=critical)
        if entrega == OFF:
            return False
        if entrega == HOLD and quiet_digest.add(event, text):
            return True
        if entrega == SOUND:
            self.send_digest()
        return self._send(text, event, reply_markup)

    def send_digest(self) -> bool:
        """Entrega o que ficou guardado no silêncio. Chamado fora dele, pelo monitor e por `notify`."""
        if not self.enabled or self._preferences.in_quiet_hours():
            return False
        itens = quiet_digest.take()
        if not itens:
            return False
        cards = [i for i in itens if i.get("event") == SUGGESTIONS_EVENT]
        avisos = [i for i in itens if i not in cards]
        if avisos and not self._send(quiet_digest.render(avisos), "digest", miniapp_notify_row("status")):
            quiet_digest.put_back(itens)
            return False
        for card in cards:
            recente = time.time() - float(card.get("ts") or 0) < 86400
            if not self._publish_held_suggestions(str(card.get("session") or "")) and recente:
                quiet_digest.put_back([card])
        return True

    def _publish_held_suggestions(self, session_id: str) -> bool:
        """False se não deu para tentar: aí o cartão volta para a fila."""
        try:
            from suite_core.run_manifest import ManifestStore
            from .suggestion_ui import SuggestionSession
            transporte = self._get_transport()
            if transporte is not None:
                loja = ManifestStore()
                SuggestionSession(self._chat_id, transporte, store=loja).publish(loja.load(session_id))
                return True
        except Exception as erro:
            _trace_notify_failure(SUGGESTIONS_EVENT, type(erro).__name__)
        return False

    def _send(self, text: str, event: str, reply_markup: Optional[dict]) -> bool:
        transport = self._get_transport()
        if not transport:
            _trace_notify_failure(event, "no_transport")
            return False
        try:
            params = {"chat_id": self._chat_id, "text": text}
            # Arco C: aditivo. Sem reply_markup o payload e o mesmo de sempre.
            if reply_markup:
                params["reply_markup"] = reply_markup
            response = transport("sendMessage", params, 15)
            ok = bool(response.get("ok"))
            if not ok:
                _trace_notify_failure(event, "api_not_ok")
            return ok
        except Exception as erro:
            _trace_notify_failure(event, type(erro).__name__)
            return False

    def ask(self, prompt: str, options: Sequence[Tuple[str, str]], *,
            extra_rows: Sequence[list] = (), inbox_token: str = "",
            stop: Optional[Callable[[], bool]] = None,
            on_sent: Optional[Callable[[Optional[int]], None]] = None) -> Optional[str]:
        self.last_ask_delivered = False
        if not self.enabled or not options:
            return None
        transport = self._get_transport()
        if not transport:
            return None
        self._last_inbox_answer: dict = {}
        valores = {value for _label, value in options}
        nonce = secrets.token_hex(4)
        # `getUpdates` e fila compartilhada: dois ciclos de ask concorrentes consomem o callback um
        # do outro. O lease serializa — mas so faz sentido para quem PESCA de fato. No hibrido quem
        # pesca e o broker, e tomar `telegram-poll` aqui bloquearia o proximo pedido por um motivo
        # que nao existe naquele modo. A pergunta vai a capacidade, nao ao enum.
        #
        # `ExitStack` porque sao duas coisas a desfazer com condicoes diferentes — o escopo sempre,
        # o lease so se foi tomado — e um `finally` com dois `if` erra na primeira edicao distraida.
        with contextlib.ExitStack() as pilha:
            # No legado o escopo e inerte. No hibrido identifica o cursor deste fluxo no broker:
            # sem ele, o primeiro consumidor a ler consumiria o update dos demais.
            pilha.enter_context(telegram_consumer(f"governor:{nonce}"))
            if polls_directly():
                lease = FileLease("telegram-poll",
                                  stale_after=max(120.0, self._timeout + 60.0))
                if not lease.acquire(timeout=min(5.0, max(1.0, self._timeout / 4.0))):
                    return None
                pilha.callback(lease.release)
            linhas = [[{"text": label, "callback_data": f"{value}:{nonce}"}] for label, value in options]
            # Arco C: linhas ADITIVAS (botao web_app da Mini App). Vazio/None ignorado — com as
            # flags no default nada e passado e o teclado e byte-identico ao de antes.
            for extra in extra_rows or ():
                if extra:
                    linhas.append(list(extra))
            keyboard = {"inline_keyboard": linhas}
            offset = 0
            try:
                updates = transport("getUpdates", {"timeout": 0, "allowed_updates": ["callback_query"]}, 10)
                if updates.get("ok") and updates.get("result"):
                    offset = updates["result"][-1]["update_id"] + 1
                sent = transport("sendMessage", {"chat_id": self._chat_id, "text": prompt, "reply_markup": keyboard}, 15)
                if not sent.get("ok"):
                    return None
                _sent_result = sent.get("result") if isinstance(sent.get("result"), dict) else {}
                message_id = _sent_result.get("message_id")
            except Exception:
                return None
            self.last_ask_delivered = True
            if on_sent is not None:
                on_sent(message_id)
            stale_buttons.sweep(lambda antiga: self._clear(transport, antiga), limit=1)
            deadline = time.time() + self._timeout
            ask_registry.opened(nonce, deadline)
            resposta = None
            try:
                resposta = self._wait_answer(transport, nonce, offset, deadline, message_id, inbox_token, valores, stop)
            finally:
                ask_registry.closed(nonce, ask_registry.ANSWERED if resposta else ask_registry.EXPIRED)
            if resposta is None:
                self._expire_message(transport, message_id, prompt)
            return resposta

    def _wait_answer(self, transport: Transport, nonce: str, offset: int, deadline: float,
                     message_id: Optional[int], inbox_token: str, valores: set,
                     stop: Optional[Callable[[], bool]] = None) -> Optional[str]:
        """Espera o clique ou a resposta da Mini App ate o prazo. Falha de rede nao encerra."""
        cap = 25
        if inbox_token:
            try:
                from suite_core.miniapp.poll_cap import poll_cap_s
                cap = poll_cap_s(25)
            except Exception:
                cap = 25
        fora_desde = None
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
                    self._drop_buttons(transport, message_id)
                    return str(carga["value"])
            if stop is not None and stop():
                return None
            wait = int(min(cap, max(1, deadline - time.time())))
            try:
                updates = transport("getUpdates", {"offset": offset, "timeout": wait, "allowed_updates": ["callback_query"]}, wait + 10)
                fora_desde = None
            except RemoteTransportUnavailable as erro:
                # Queda confirmada pelo broker: o terminal assume ja. Broker fora do ar pode so estar
                # reiniciando, e ganha um prazo para voltar.
                updates = {}
                fora_desde = time.monotonic() if fora_desde is None else fora_desde
                if (type(erro.__cause__).__name__ == "TelegramUnreachable"
                        or time.monotonic() - fora_desde >= BROKER_RESTART_S):
                    return None
            except Exception:
                updates = {}
            if not isinstance(updates, dict) or not updates.get("ok"):
                # Rede caiu, broker reiniciando, 5xx: a pergunta segue de pe no celular.
                time.sleep(max(0.0, min(self._retry_wait_s, deadline - time.time())))
                continue
            for update in updates.get("result") or []:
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
                except Exception:
                    pass
                self._drop_buttons(transport, (query.get("message") or {}).get("message_id"))
                return data.split(":", 1)[0]
        return None

    def clear_stale_buttons(self, limit: int = 4) -> None:
        transport = self._get_transport() if self.enabled else None
        if transport:
            with telegram_consumer("governor:clean"):
                stale_buttons.sweep(lambda antiga: self._clear(transport, antiga), limit=limit)

    def _drop_buttons(self, transport: Transport, message_id: Optional[int]) -> None:
        if message_id and not self._clear(transport, message_id):
            stale_buttons.later(message_id)

    def _clear(self, transport: Transport, message_id: int) -> bool:
        """False so quando a rede falhou: recusa do Telegram nao melhora tentando de novo."""
        try:
            transport("editMessageReplyMarkup", {"chat_id": self._chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}}, 10)
            return True
        except Exception:
            return False

    def _expire_message(self, transport: Transport, message_id: Optional[int], prompt: str) -> None:
        """Prazo vencido: a mensagem diz onde responder e perde os botoes, que nao tem mais dono."""
        texto = prompt + "\n\n" + i18n.translate(i18n.REMOTE, "ask_expired", lang=i18n.language())
        if not message_id or len(texto) > TELEGRAM_LIMIT:
            self._drop_buttons(transport, message_id)
            return
        try:
            transport("editMessageText", {"chat_id": self._chat_id, "message_id": message_id,
                                          "text": texto, "reply_markup": {"inline_keyboard": []}}, 10)
        except Exception:
            self._drop_buttons(transport, message_id)


def combined_notifier(bridge: RemoteInteractionBridge):
    def notify(config: GovernorConfig, message: str) -> None:
        try:
            from .recovery import _default_notifier
            _default_notifier(config, message)
        except Exception:
            pass
        bridge.notify(message, event="recovery", critical=True, reply_markup=miniapp_notify_row("status"))
    return notify
