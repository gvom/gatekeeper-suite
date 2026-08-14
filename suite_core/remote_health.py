"""Live verification of the Telegram approval path.

Two levels, because they prove different things and only one of them can run unattended.

``probe_remote`` needs no human. It creates a real message in the owner's chat, edits it,
then deletes it. That proves the token authenticates, the chat id is the right one, the bot
is not blocked by the owner, the message the guard would send actually materialises, and
``editMessageText`` works — the call the expiry path depends on to retract a keyboard. What
it cannot prove is the click: Telegram offers no way to synthesise a ``callback_query``, so
the leg that carries the owner's answer back is out of reach of any unattended check.

``confirm_receipt`` covers exactly that leg, and costs one tap.

The transport is a small local implementation rather than the guard's ``_tg_api``: the guard
is a standalone file copied into ``<config>/hooks/`` and nothing in ``suite_core`` may import
it. Both speak the same ``(method, params, timeout) -> dict`` shape so a test double written
for one works for the other.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from .locks import FileLease
from .paths import suite_dir

API_ROOT = "https://api.telegram.org"

# As mesmas guardas de `suite_core.remote.telegram_direct`, para o fallback inline recusar
# igual. Sem elas, um token com espaco NO MEIO faz `http.client` levantar `InvalidURL` com a
# URL inteira — token incluido — na mensagem, e a ancora de `redact()` exige 30 caracteres
# contiguos, entao o espaco parte o segredo e a regra nao casa.
_TOKEN_OK = re.compile(r"^[A-Za-z0-9_:.-]+\Z")
_METHOD_OK = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,31}\Z")
# Telegram answers an authentication failure in under a second. A request that survives
# authentication and then hangs is the backend for that bot being wedged, which is a
# different diagnosis and needs a ceiling of its own rather than the caller's patience.
STEP_TIMEOUT = 20.0
CONFIRM_TIMEOUT = 300.0
POLL_CHUNK = 25.0
CONFIRM_BUTTON = "✅ Confirmar recebimento"

Transport = Callable[..., dict]


class RemoteUnconfigured(RuntimeError):
    """Raised when there is no token/chat id to check."""


@dataclass(frozen=True)
class RemoteStep:
    name: str
    ok: bool
    latency_ms: Optional[float]
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RemoteProbe:
    configured: bool
    delivered: bool
    poll_ready: bool
    bot: Optional[str]
    steps: Tuple[RemoteStep, ...] = ()
    detail: str = ""
    remediation: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.configured and self.delivered and self.poll_ready

    def to_dict(self) -> dict:
        return {
            "configured": self.configured,
            "delivered": self.delivered,
            "pollReady": self.poll_ready,
            "callbackProven": False,
            "bot": self.bot,
            "ok": self.ok,
            "steps": [step.to_dict() for step in self.steps],
            "detail": self.detail,
            "remediation": self.remediation,
        }


@dataclass(frozen=True)
class ReceiptResult:
    confirmed: bool
    waited_s: float
    message_id: Optional[int]
    detail: str
    steps: Tuple[RemoteStep, ...] = ()

    def to_dict(self) -> dict:
        return {
            "confirmed": self.confirmed,
            "waitedSeconds": round(self.waited_s, 1),
            "messageId": self.message_id,
            "detail": self.detail,
            "steps": [step.to_dict() for step in self.steps],
        }


def credentials(env: Mapping[str, str]) -> Tuple[str, str]:
    """Token and chat id, from the same names the guard reads."""
    token = str(env.get("GATEKEEPER_REMOTE_TOKEN") or "").strip()
    chat = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    return token, chat


def make_transport(token: str) -> Transport:
    """Transporte do doctor. Passa pelo compartilhado, que respeita o modo.

    Ate agora esta funcao montava a propria URL com `urllib`. Era o TERCEIRO caminho direto a Bot
    API, cego ao modo — depois de `gatekeeper._tg_api` e `governor._builtin_transport`, ja migrados.
    Com o broker em long-poll, um `getUpdates` daqui receberia 409 DELE, e o diagnostico culparia
    "outras sessoes abertas" quando a causa seria a propria verificacao.

    O fallback inline continua abaixo para o caso de `suite_core.remote` nao importar, e recusa token
    e metodo malformados como o compartilhado — nao por simetria estetica: e o que evita o
    `InvalidURL` levando a URL, com o token, para o log.
    """
    try:
        from suite_core.remote import telegram_api as _compartilhado
    except Exception:
        pass
    else:
        def call_compartilhado(method: str, params: dict,
                               timeout: float = STEP_TIMEOUT) -> dict:
            # `max(1, ...)`: `int(0.5)` seria 0, e `urlopen(timeout=0)` deixa o socket
            # non-blocking — falha espuria em vez de espera curta.
            return _compartilhado(method, params, max(1, int(timeout)), token=token)
        return call_compartilhado

    limpo = str(token or "").strip()

    def call(method: str, params: dict, timeout: float = STEP_TIMEOUT) -> dict:
        if not limpo or not _TOKEN_OK.match(limpo):
            return {"ok": False, "error_code": None,
                    "description": "local: bot token ausente ou com formato invalido"}
        if not _METHOD_OK.match(str(method or "")):
            # Um metodo com CR/LF reproduz o mesmo `InvalidURL` que a guarda de token fecha.
            return {"ok": False, "error_code": None,
                    "description": "local: nome de metodo invalido"}
        body = json.dumps(params).encode("utf-8")
        request = urllib.request.Request(
            f"{API_ROOT}/bot{limpo}/{method}",
            data=body,
            headers={"Content-Type": "application/json",
                     "User-Agent": "gatekeeper-suite/2 remote-doctor"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Telegram puts the reason in the body even on 4xx/5xx, and the difference
            # between 401 and 502 is the whole diagnosis.
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                if isinstance(payload, dict):
                    return payload
            except Exception:
                pass
            return {"ok": False, "error_code": int(getattr(exc, "code", 0) or 0),
                    "description": f"HTTP {getattr(exc, 'code', '?')}"}

    return call


def _describe(payload: object) -> str:
    if not isinstance(payload, dict):
        return "resposta nao-JSON"
    code = payload.get("error_code")
    description = str(payload.get("description") or "").strip()
    if code and description:
        return f"HTTP {code}: {description}"
    return description or "sem descricao"


def _remediation(payload: object) -> Optional[str]:
    code = payload.get("error_code") if isinstance(payload, dict) else None
    if code == 401:
        return ("Token invalido ou revogado. Gere outro em @BotFather e rode "
                "`gatekeeper-suite configure`.")
    if code in (400, 403):
        return ("Chat id errado ou o bot foi bloqueado/removido. Abra a conversa com o bot, "
                "mande /start e confira GATEKEEPER_REMOTE_CHAT_ID.")
    if code in (502, 503):
        return ("A autenticacao passou e o backend do bot nao respondeu — falha do lado do "
                "Telegram, especifica deste bot. Um token novo recebe outro backend.")
    if code == 409:
        return "Outro processo esta em long-poll no mesmo bot. Feche as outras sessoes."
    return None


def _run(transport: Transport, method: str, params: dict, timeout: float,
         clock: Callable[[], float]) -> Tuple[dict, float]:
    started = clock()
    try:
        payload = transport(method, params, timeout)
    except Exception as exc:  # transporte morto: e um resultado, nao um acidente
        elapsed = max(0.0, (clock() - started) * 1000.0)
        return ({"ok": False, "error_code": 0,
                 "description": f"{type(exc).__name__}: {exc}"}, elapsed)
    return (payload if isinstance(payload, dict) else {"ok": False, "description": "?"},
            max(0.0, (clock() - started) * 1000.0))


class _LeaseInerte:
    """Fica no lugar do lease quando o modo nao pesca. `release()` vazio; `acquire()` sempre cede."""

    def acquire(self, timeout: float = 0.0) -> bool:
        return True

    def release(self) -> None:
        return None


def _poll_lease(env: Optional[Mapping[str, str]] = None):
    """Serializa com os hooks, que fazem long-poll no mesmo bot e receberiam 409.

    So o modo que PESCA precisa disso. No hibrido o unico poller e o broker; tomar `telegram-poll`
    aqui faria o doctor bloquear um pedido de permissao por um recurso que ninguem disputa naquele
    modo. A pergunta vai a capacidade, nao ao enum.

    O que o doctor FAZ no hibrido — nao chamar `getUpdates` direto, checar broker, channel e poller
    unico — e da fase seguinte. Aqui muda so quem toma o lease.
    """
    if not _pesca_direto(env):
        return _LeaseInerte()
    return FileLease("telegram-poll", directory=suite_dir(),
                     stale_after=max(120.0, CONFIRM_TIMEOUT + 60.0))


def _pesca_direto(env: Optional[Mapping[str, str]] = None) -> bool:
    """Se o modo pesca o Telegram por conta propria, segundo o `env` que o doctor recebe.

    O `env` importa, e a primeira versao disto o ignorava — lia `os.environ`. Era defeito, nao
    detalhe: `suite_cli.command_remote` monta o `env` a partir do `settings.json` e do cofre, e num
    terminal comum o bloco `env` do settings.json NAO esta exportado. Numa instalacao hibrida o
    doctor lia `os.environ` sem a chave, concluia "legado", tomava o `telegram-poll` real e entrava
    no laco de `getUpdates`.

    O dano nao era so diagnostico errado: `confirm_receipt` chama `getUpdates` com `offset=`, o que
    CONFIRMA e descarta no servidor os updates pendentes ate ali. Num hibrido de pe, isso drena os
    `callback_query` de aprovacao que o broker ainda nao entregou — cliques do dono desaparecendo em
    silencio, alem do 409 nos dois lados.

    O docstring de `suite_core.remote.mode` ja dizia a regra: `remote_mode(env)` e o que o
    instalador, o doctor e os testes usam, sempre com o mapa explicito.

    O `env` do doctor GANHA, mas `os.environ` entra por baixo: as duas metades do defeito sao
    espelhadas. Ler so o ambiente perdia o modo que mora no settings.json; ler so o `env` perde o
    modo EXPORTADO e ausente do arquivo — e ai o doctor pesca ao lado do broker, com o mesmo
    `offset=` drenando os cliques. `observability` compoe assim pelo mesmo motivo, e `_remote_config`
    ja compunha para decidir se o remoto esta ligado.

    A precedencia — arquivo por cima do shell — nao e arbitraria: e a que bate com o que os HOOKS
    enxergam, porque o Claude Code aplica o bloco `env` do settings.json sobre o ambiente nos
    processos de hook. Nao "consertar" olhando `env_snapshot.effective()`, que documenta a regra
    inversa para a camada de configuracao: e outra pergunta, e inverter aqui faria o doctor discordar
    de quem realmente decide permissao.

    Sem `suite_core.remote` o modo e legado, que pesca — o mesmo default de todos os outros pontos
    que perguntam essa capacidade.
    """
    try:
        from suite_core.remote import polls_directly
    except Exception:
        return True
    if env is None:
        return polls_directly()
    return polls_directly(env={**os.environ, **env})


def probe_remote(
    env: Mapping[str, str],
    *,
    transport: Optional[Transport] = None,
    timeout: float = STEP_TIMEOUT,
    clock: Callable[[], float] = time.monotonic,
) -> RemoteProbe:
    """End-to-end delivery check with no human in the loop."""
    token, chat = credentials(env)
    if not token or not chat:
        missing = " e ".join(
            name for name, value in (("token", token), ("chat_id", chat)) if not value
        )
        return RemoteProbe(
            False, False, False, None, (),
            f"canal remoto nao configurado: falta {missing}",
            "Rode `gatekeeper-suite configure` e escolha o Telegram.",
        )
    if not _pesca_direto(env):
        # A guarda continua sendo a UNICA que segura o probe de pescar ao lado do broker: o
        # transporte compartilhado decide por `needs_broker()`, que le `os.environ` e nao o `env`
        # daqui — numa instalacao hibrida cujo modo mora so no settings.json, ele deixaria passar,
        # e o `offset=` do confirm_receipt drenaria os cliques do dono. O que mudou (ETAPA-B,
        # Fase 4): o broker EXISTE, entao o diagnostico do hibrido e o estado DELE — vivo, ele e
        # quem entrega; morto, o daemon do governor o sobe no proximo ciclo.
        try:
            from suite_core.remote.broker_process import broker_status
            estado = broker_status()
        except Exception:
            estado = {"healthy": False, "pid": None}
        if estado.get("healthy"):
            return RemoteProbe(
                True, True, True, None, (),
                f"modo hibrido: broker saudavel (pid {estado.get('pid')}) — a entrega passa por ele",
                None,
            )
        return RemoteProbe(
            True, False, False, None, (),
            "modo hibrido: broker fora do ar — sem ele nao ha entrega para verificar",
            "O daemon do governor sobe o broker a cada ciclo; confira o governor e o broker.log. "
            "Para o fluxo estavel imediato, grave `GATEKEEPER_REMOTE_MODE=legacy` no settings.json "
            "e abra uma sessao nova.",
        )
    call = transport if transport is not None else make_transport(token)
    steps: List[RemoteStep] = []

    payload, ms = _run(call, "getMe", {}, timeout, clock)
    bot = None
    if payload.get("ok"):
        result = payload.get("result")
        bot = str(result.get("username") or "") if isinstance(result, dict) else None
        steps.append(RemoteStep("getMe", True, ms, f"autenticado como @{bot}"))
    else:
        steps.append(RemoteStep("getMe", False, ms, _describe(payload)))
        return RemoteProbe(True, False, False, None, tuple(steps),
                           "token nao autenticou", _remediation(payload))

    # Antes do envio: um getUpdates que devolve 409 avisa que outro processo esta em
    # long-poll, e e isso que faria a resposta do dono nunca chegar a este processo.
    payload, ms = _run(call, "getUpdates", {"timeout": 0, "limit": 1}, timeout, clock)
    poll_ready = bool(payload.get("ok"))
    steps.append(RemoteStep("getUpdates", poll_ready, ms,
                            "polling disponivel" if poll_ready else _describe(payload)))
    poll_remediation = None if poll_ready else _remediation(payload)

    stamp = time.strftime("%H:%M:%S")
    payload, ms = _run(call, "sendMessage", {
        "chat_id": chat,
        "text": f"🩺 Gatekeeper: verificacao automatica de entrega ({stamp}).\n"
                f"Esta mensagem se apaga em seguida.",
        "disable_notification": True,
    }, timeout, clock)
    if not payload.get("ok"):
        steps.append(RemoteStep("sendMessage", False, ms, _describe(payload)))
        return RemoteProbe(True, False, poll_ready, bot, tuple(steps),
                           "a mensagem nao chegou ao chat", _remediation(payload))
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    message_id = result.get("message_id")
    landed = str(((result.get("chat") or {}) if isinstance(result.get("chat"), dict) else {})
                 .get("id") or "")
    steps.append(RemoteStep("sendMessage", True, ms,
                            f"mensagem {message_id} criada no chat {landed or '?'}"))
    if landed and landed != str(chat):
        # Entregue, mas em outra conversa: o dono nunca veria a pergunta.
        return RemoteProbe(True, False, poll_ready, bot, tuple(steps),
                           f"mensagem criada no chat {landed}, nao em {chat}",
                           "Corrija GATEKEEPER_REMOTE_CHAT_ID.")

    # editMessageText e exatamente a chamada que a expiracao usa para retirar o teclado.
    # Se ela falha, um teclado vivo nunca e retratado, e isso nao aparece em nenhum envio.
    payload, ms = _run(call, "editMessageText", {
        "chat_id": chat, "message_id": message_id,
        "text": f"🩺 Gatekeeper: entrega e edicao confirmadas ({stamp}).",
    }, timeout, clock)
    edited = bool(payload.get("ok"))
    steps.append(RemoteStep("editMessageText", edited, ms,
                            "teclado retratavel" if edited else _describe(payload)))

    payload, ms = _run(call, "deleteMessage",
                       {"chat_id": chat, "message_id": message_id}, timeout, clock)
    steps.append(RemoteStep("deleteMessage", bool(payload.get("ok")), ms,
                            "limpo" if payload.get("ok") else _describe(payload)))

    detail = "entrega confirmada de ponta a ponta; o clique nao e verificavel sem interacao"
    remediation = poll_remediation
    if not edited:
        detail = "entrega ok, mas a mensagem nao pode ser editada"
        remediation = remediation or "A expiracao nao conseguira retirar o teclado."
    return RemoteProbe(True, edited, poll_ready, bot, tuple(steps), detail, remediation)


def confirm_receipt(
    env: Mapping[str, str],
    *,
    transport: Optional[Transport] = None,
    timeout: float = CONFIRM_TIMEOUT,
    nonce: str = "",
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    lease_factory: Optional[Callable[[], object]] = None,
) -> ReceiptResult:
    """Sends one message with a single confirm button and waits for the tap.

    This is the only check that proves the whole loop: message rendered on the owner's
    device, button pressed, ``callback_query`` polled back, and the payload authenticated
    against both the nonce and the sender's chat id.
    """
    token, chat = credentials(env)
    if not token or not chat:
        raise RemoteUnconfigured("canal remoto nao configurado")
    # A unica verificacao que faz o laco COMPLETO: manda o botao e pesca o clique de volta. No
    # hibrido quem pesca e o broker, entao pescar aqui disputaria o token com ele — e o `offset=`
    # do descarte inicial confirmaria no servidor os `callback_query` que o broker ainda nao
    # entregou, apagando cliques do dono.
    if not _pesca_direto(env):
        return ReceiptResult(
            False, 0.0, None,
            "modo hibrido: a confirmacao interativa depende do broker, que ainda nao existe. "
            "Para verificar o laco completo hoje, grave `GATEKEEPER_REMOTE_MODE=legacy` no "
            "settings.json e abra uma sessao nova — exportar a variavel no shell trocaria o modo "
            "entre processos, e um poller legado ao lado de um broker de pe da 409 nos dois.",
            ())
    call = transport if transport is not None else make_transport(token)
    if not nonce:
        import secrets as _secrets
        nonce = _secrets.token_hex(4)
    steps: List[RemoteStep] = []
    started = clock()

    lease = lease_factory() if lease_factory else _poll_lease(env)
    acquired = True
    if hasattr(lease, "acquire"):
        acquired = bool(lease.acquire(timeout=5.0))
    if not acquired:
        return ReceiptResult(False, 0.0, None,
                             "outro processo esta em long-poll neste bot; feche as outras "
                             "sessoes do Claude Code e repita", tuple(steps))
    try:
        # Descarta cliques antigos antes de perguntar, senao um callback de uma execucao
        # anterior confirmaria esta.
        payload, ms = _run(call, "getUpdates", {"timeout": 0, "limit": 100}, STEP_TIMEOUT, clock)
        offset = 0
        if payload.get("ok") and payload.get("result"):
            offset = int(payload["result"][-1]["update_id"]) + 1
        steps.append(RemoteStep("getUpdates", bool(payload.get("ok")), ms,
                                f"offset inicial {offset}"))

        minutos = max(1, int(round(timeout / 60.0)))
        payload, ms = _run(call, "sendMessage", {
            "chat_id": chat,
            "text": ("🩺 Gatekeeper: teste de recebimento\n\n"
                     "Se você está vendo esta mensagem, o envio funciona. "
                     f"Toque no botão para confirmar que ela chegou.\n"
                     f"Expira em {minutos} min."),
            "reply_markup": {"inline_keyboard": [
                [{"text": CONFIRM_BUTTON, "callback_data": f"r:{nonce}"}]
            ]},
        }, STEP_TIMEOUT, clock)
        if not payload.get("ok"):
            steps.append(RemoteStep("sendMessage", False, ms, _describe(payload)))
            return ReceiptResult(False, clock() - started, None,
                                 f"envio falhou: {_describe(payload)}", tuple(steps))
        result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        message_id = result.get("message_id")
        steps.append(RemoteStep("sendMessage", True, ms, f"mensagem {message_id} enviada"))

        deadline = started + max(1.0, float(timeout))
        while clock() < deadline:
            restante = deadline - clock()
            chunk = int(max(1.0, min(POLL_CHUNK, restante)))
            payload, ms = _run(call, "getUpdates", {
                "offset": offset, "timeout": chunk,
                "allowed_updates": ["callback_query"],
            }, chunk + 15.0, clock)
            if not payload.get("ok"):
                steps.append(RemoteStep("getUpdates", False, ms, _describe(payload)))
                if payload.get("error_code") == 409:
                    return ReceiptResult(False, clock() - started, message_id,
                                         "409: outro processo em long-poll no mesmo bot",
                                         tuple(steps))
                sleep(2.0)
                continue
            for update in payload.get("result") or []:
                if not isinstance(update, dict):
                    continue
                offset = max(offset, int(update.get("update_id", 0)) + 1)
                query = update.get("callback_query")
                if not isinstance(query, dict):
                    continue
                sender = str(((query.get("from") or {}) if isinstance(query.get("from"), dict)
                              else {}).get("id") or "")
                if sender != str(chat):
                    # Qualquer um pode achar o bot; so o dono conta.
                    steps.append(RemoteStep("callback", False, None,
                                            f"clique de chat nao autorizado ({sender})"))
                    continue
                if str(query.get("data") or "") != f"r:{nonce}":
                    steps.append(RemoteStep("callback", False, None,
                                            "nonce diferente; clique de outro teste"))
                    continue
                waited = clock() - started
                # Obrigatorio, e com prazo curto: sem isso o cliente fica com o botao girando.
                _run(call, "answerCallbackQuery",
                     {"callback_query_id": query.get("id"), "text": "Recebimento confirmado"},
                     10.0, clock)
                _run(call, "editMessageText", {
                    "chat_id": chat, "message_id": message_id,
                    "text": f"✅ Recebimento confirmado ({time.strftime('%H:%M:%S')}). "
                            f"Ida e volta em {waited:.1f}s.",
                }, STEP_TIMEOUT, clock)
                steps.append(RemoteStep("callback", True, waited * 1000.0,
                                        "clique autenticado pelo nonce e pelo chat"))
                return ReceiptResult(True, waited, message_id,
                                     f"ciclo completo em {waited:.1f}s", tuple(steps))

        _run(call, "editMessageText", {
            "chat_id": chat, "message_id": message_id,
            "text": "⏳ Expirado — recebimento nao confirmado.",
        }, STEP_TIMEOUT, clock)
        steps.append(RemoteStep("callback", False, None, "prazo esgotado sem clique"))
        return ReceiptResult(False, clock() - started, message_id,
                             f"nenhum clique em {int(timeout)}s: a mensagem pode nao ter "
                             f"chegado ao aparelho, ou nao foi tocada", tuple(steps))
    finally:
        if hasattr(lease, "release"):
            try:
                lease.release()
            except Exception:
                pass
