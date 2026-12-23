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

from .i18n import tr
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
                    "description": tr("local: bot token ausente ou com formato inválido",
                                      "local: bot token missing or malformed")}
        if not _METHOD_OK.match(str(method or "")):
            # Um metodo com CR/LF reproduz o mesmo `InvalidURL` que a guarda de token fecha.
            return {"ok": False, "error_code": None,
                    "description": tr("local: nome de método inválido", "local: invalid method name")}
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
        return tr("resposta não-JSON", "non-JSON answer")
    code = payload.get("error_code")
    description = str(payload.get("description") or "").strip()
    if code and description:
        return f"HTTP {code}: {description}"
    return description or tr("sem descrição", "no description")


def _remediation(payload: object) -> Optional[str]:
    code = payload.get("error_code") if isinstance(payload, dict) else None
    if code == 401:
        return tr("Token inválido ou revogado. Gere outro em @BotFather e rode "
                  "`gatekeeper-suite configure`.",
                  "Token invalid or revoked. Create another one in @BotFather and run "
                  "`gatekeeper-suite configure`.")
    if code in (400, 403):
        return tr("Chat id errado ou o bot foi bloqueado/removido. Abra a conversa com o bot, "
                  "mande /start e confira GATEKEEPER_REMOTE_CHAT_ID.",
                  "Wrong chat id, or the bot was blocked/removed. Open the conversation with the "
                  "bot, send /start and check GATEKEEPER_REMOTE_CHAT_ID.")
    if code in (502, 503):
        return tr("A autenticação passou e o backend do bot não respondeu — falha do lado do "
                  "Telegram, específica deste bot. Um token novo recebe outro backend.",
                  "Authentication passed and the bot backend did not answer — a failure on the "
                  "Telegram side, specific to this bot. A new token gets another backend.")
    if code == 409:
        return tr("Outro processo está em long-poll no mesmo bot. Feche as outras sessões.",
                  "Another process is long-polling the same bot. Close the other sessions.")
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
        missing = tr(" e ", " and ").join(
            name for name, value in (("token", token), ("chat_id", chat)) if not value
        )
        return RemoteProbe(
            False, False, False, None, (),
            tr("canal remoto não configurado: falta {falta}",
               "remote channel not configured: missing {falta}", falta=missing),
            tr("Rode `gatekeeper-suite configure` e escolha o Telegram.",
               "Run `gatekeeper-suite configure` and choose Telegram."),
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
                tr("modo híbrido: broker saudável (pid {pid}) — a entrega passa por ele",
                   "hybrid mode: broker healthy (pid {pid}) — delivery goes through it",
                   pid=estado.get("pid")),
                None,
            )
        return RemoteProbe(
            True, False, False, None, (),
            tr("modo híbrido: broker fora do ar — sem ele não há entrega para verificar",
               "hybrid mode: broker down — without it there is no delivery to check"),
            tr("O daemon do governor sobe o broker a cada ciclo; confira o governor e o broker.log. "
               "Para o fluxo estável imediato, grave `GATEKEEPER_REMOTE_MODE=legacy` no settings.json "
               "e abra uma sessão nova.",
               "The governor daemon starts the broker on every cycle; check the governor and "
               "broker.log. For the stable flow right away, set `GATEKEEPER_REMOTE_MODE=legacy` in "
               "settings.json and open a new session."),
        )
    call = transport if transport is not None else make_transport(token)
    steps: List[RemoteStep] = []

    payload, ms = _run(call, "getMe", {}, timeout, clock)
    bot = None
    if payload.get("ok"):
        result = payload.get("result")
        bot = str(result.get("username") or "") if isinstance(result, dict) else None
        steps.append(RemoteStep("getMe", True, ms, tr("autenticado como @{bot}", "authenticated as @{bot}", bot=bot)))
    else:
        steps.append(RemoteStep("getMe", False, ms, _describe(payload)))
        return RemoteProbe(True, False, False, None, tuple(steps),
                           tr("token não autenticou", "the token did not authenticate"), _remediation(payload))

    # Antes do envio: um getUpdates que devolve 409 avisa que outro processo esta em
    # long-poll, e e isso que faria a resposta do dono nunca chegar a este processo.
    payload, ms = _run(call, "getUpdates", {"timeout": 0, "limit": 1}, timeout, clock)
    poll_ready = bool(payload.get("ok"))
    steps.append(RemoteStep("getUpdates", poll_ready, ms,
                            tr("polling disponível", "polling available") if poll_ready else _describe(payload)))
    poll_remediation = None if poll_ready else _remediation(payload)

    stamp = time.strftime("%H:%M:%S")
    payload, ms = _run(call, "sendMessage", {
        "chat_id": chat,
        "text": tr("🩺 Gatekeeper: verificação automática de entrega ({hora}).\n"
                   "Esta mensagem se apaga em seguida.",
                   "🩺 Gatekeeper: automatic delivery check ({hora}).\n"
                   "This message deletes itself right after.", hora=stamp),
        "disable_notification": True,
    }, timeout, clock)
    if not payload.get("ok"):
        steps.append(RemoteStep("sendMessage", False, ms, _describe(payload)))
        return RemoteProbe(True, False, poll_ready, bot, tuple(steps),
                           tr("a mensagem não chegou ao chat", "the message did not reach the chat"), _remediation(payload))
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    message_id = result.get("message_id")
    landed = str(((result.get("chat") or {}) if isinstance(result.get("chat"), dict) else {})
                 .get("id") or "")
    steps.append(RemoteStep("sendMessage", True, ms,
                            tr("mensagem {id} criada no chat {chat}",
                               "message {id} created in chat {chat}",
                               id=message_id, chat=landed or "?")))
    if landed and landed != str(chat):
        # Entregue, mas em outra conversa: o dono nunca veria a pergunta.
        return RemoteProbe(True, False, poll_ready, bot, tuple(steps),
                           tr("mensagem criada no chat {criada}, não em {chat}",
                              "message created in chat {criada}, not in {chat}",
                              criada=landed, chat=chat),
                           tr("Corrija GATEKEEPER_REMOTE_CHAT_ID.", "Fix GATEKEEPER_REMOTE_CHAT_ID."))

    # editMessageText e exatamente a chamada que a expiracao usa para retirar o teclado.
    # Se ela falha, um teclado vivo nunca e retratado, e isso nao aparece em nenhum envio.
    payload, ms = _run(call, "editMessageText", {
        "chat_id": chat, "message_id": message_id,
        "text": tr("🩺 Gatekeeper: entrega e edição confirmadas ({hora}).",
                   "🩺 Gatekeeper: delivery and editing confirmed ({hora}).", hora=stamp),
    }, timeout, clock)
    edited = bool(payload.get("ok"))
    steps.append(RemoteStep("editMessageText", edited, ms,
                            tr("teclado retratável", "keyboard can be removed") if edited else _describe(payload)))

    payload, ms = _run(call, "deleteMessage",
                       {"chat_id": chat, "message_id": message_id}, timeout, clock)
    steps.append(RemoteStep("deleteMessage", bool(payload.get("ok")), ms,
                            tr("limpo", "clean") if payload.get("ok") else _describe(payload)))

    detail = tr("entrega confirmada de ponta a ponta; o clique não é verificável sem interação",
                "delivery confirmed end to end; the tap cannot be checked without interaction")
    remediation = poll_remediation
    if not edited:
        detail = tr("entrega ok, mas a mensagem não pôde ser editada",
                    "delivery ok, but the message could not be edited")
        remediation = remediation or tr("A expiração não conseguirá retirar o teclado.",
                                        "Expiration will not be able to remove the keyboard.")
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
        raise RemoteUnconfigured(tr("canal remoto não configurado", "remote channel not configured"))
    # A unica verificacao que faz o laco COMPLETO: manda o botao e pesca o clique de volta. No
    # hibrido quem pesca e o broker, entao pescar aqui disputaria o token com ele — e o `offset=`
    # do descarte inicial confirmaria no servidor os `callback_query` que o broker ainda nao
    # entregou, apagando cliques do dono.
    if not _pesca_direto(env):
        return ReceiptResult(
            False, 0.0, None,
            tr("modo híbrido: a confirmação interativa depende do broker, que ainda não existe. "
               "Para verificar o laço completo hoje, grave `GATEKEEPER_REMOTE_MODE=legacy` no "
               "settings.json e abra uma sessão nova — exportar a variável no shell trocaria o modo "
               "entre processos, e um poller legado ao lado de um broker de pé dá 409 nos dois.",
               "hybrid mode: the interactive confirmation depends on the broker, which does not "
               "exist yet. To check the full loop today, set `GATEKEEPER_REMOTE_MODE=legacy` in "
               "settings.json and open a new session — exporting the variable in the shell would "
               "split the mode between processes, and a legacy poller next to a running broker "
               "gives 409 on both."),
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
                             tr("outro processo está em long-poll neste bot; feche as outras "
                                "sessões do Claude Code e repita",
                                "another process is long-polling this bot; close the other "
                                "Claude Code sessions and try again"), tuple(steps))
    try:
        # Descarta cliques antigos antes de perguntar, senao um callback de uma execucao
        # anterior confirmaria esta.
        payload, ms = _run(call, "getUpdates", {"timeout": 0, "limit": 100}, STEP_TIMEOUT, clock)
        offset = 0
        if payload.get("ok") and payload.get("result"):
            offset = int(payload["result"][-1]["update_id"]) + 1
        steps.append(RemoteStep("getUpdates", bool(payload.get("ok")), ms,
                                tr("offset inicial {n}", "initial offset {n}", n=offset)))

        minutos = max(1, int(round(timeout / 60.0)))
        payload, ms = _run(call, "sendMessage", {
            "chat_id": chat,
            "text": tr("🩺 Gatekeeper: teste de recebimento\n\n"
                       "Se você está vendo esta mensagem, o envio funciona. "
                       "Toque no botão para confirmar que ela chegou.\n"
                       "Expira em {n} min.",
                       "🩺 Gatekeeper: receipt test\n\n"
                       "If you are seeing this message, sending works. "
                       "Tap the button to confirm that it arrived.\n"
                       "Expires in {n} min.", n=minutos),
            "reply_markup": {"inline_keyboard": [
                [{"text": tr("✅ Confirmar recebimento", "✅ Confirm receipt"), "callback_data": f"r:{nonce}"}]
            ]},
        }, STEP_TIMEOUT, clock)
        if not payload.get("ok"):
            steps.append(RemoteStep("sendMessage", False, ms, _describe(payload)))
            return ReceiptResult(False, clock() - started, None,
                                 tr("envio falhou: ", "sending failed: ") + _describe(payload), tuple(steps))
        result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        message_id = result.get("message_id")
        steps.append(RemoteStep("sendMessage", True, ms, tr("mensagem {id} enviada", "message {id} sent", id=message_id)))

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
                                         tr("409: outro processo em long-poll no mesmo bot",
                                            "409: another process is long-polling the same bot"),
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
                                            tr("clique de chat não autorizado ({chat})",
                                               "tap from an unauthorized chat ({chat})", chat=sender)))
                    continue
                if str(query.get("data") or "") != f"r:{nonce}":
                    steps.append(RemoteStep("callback", False, None,
                                            tr("nonce diferente; clique de outro teste",
                                               "different nonce; tap from another test")))
                    continue
                waited = clock() - started
                # Obrigatorio, e com prazo curto: sem isso o cliente fica com o botao girando.
                _run(call, "answerCallbackQuery",
                     {"callback_query_id": query.get("id"), "text": tr("Recebimento confirmado", "Receipt confirmed")},
                     10.0, clock)
                _run(call, "editMessageText", {
                    "chat_id": chat, "message_id": message_id,
                    "text": tr("✅ Recebimento confirmado ({hora}). Ida e volta em {s}s.",
                               "✅ Receipt confirmed ({hora}). Round trip in {s}s.",
                               hora=time.strftime("%H:%M:%S"), s=f"{waited:.1f}"),
                }, STEP_TIMEOUT, clock)
                steps.append(RemoteStep("callback", True, waited * 1000.0,
                                        tr("clique autenticado pelo nonce e pelo chat",
                                           "tap authenticated by nonce and chat")))
                return ReceiptResult(True, waited, message_id,
                                     tr("ciclo completo em {s}s", "full loop in {s}s", s=f"{waited:.1f}"), tuple(steps))

        _run(call, "editMessageText", {
            "chat_id": chat, "message_id": message_id,
            "text": tr("⏳ Expirado — recebimento não confirmado.",
                       "⏳ Expired — receipt not confirmed."),
        }, STEP_TIMEOUT, clock)
        steps.append(RemoteStep("callback", False, None, tr("prazo esgotado sem clique", "time ran out without a tap")))
        return ReceiptResult(False, clock() - started, message_id,
                             tr("nenhum clique em {n}s: a mensagem pode não ter chegado ao "
                                "aparelho, ou não foi tocada",
                                "no tap in {n}s: the message may not have reached the device, "
                                "or it was not tapped", n=int(timeout)), tuple(steps))
    finally:
        if hasattr(lease, "release"):
            try:
                lease.release()
            except Exception:
                pass
