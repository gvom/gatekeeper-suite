"""Gatilho `/config`: o único ponto onde a suite lê mensagens de texto do Telegram.

Até aqui o bot processava apenas `callback_query` — cliques em botões que ele mesmo enviou, com
nonce. Ler `message` é superfície nova, e as defesas são três:

  * autorização por `from.id` contra o chat configurado, e um remetente não autorizado **não
    recebe resposta nenhuma** — responder confirmaria a existência do bot;
  * apenas `/config` e `/config <busca>` são reconhecidos;
  * qualquer outro texto é ignorado em silêncio, para o bot não virar um alvo conversável.

O lease `telegram-poll` é único e compartilhado com o pedido de permissão — **no modo legado**. No
híbrido quem pesca é o broker, e este ciclo não toma o lease: disputá-lo seria bloquear um pedido de
permissão por um recurso que ninguém contesta naquele modo. Quem decide é a capacidade
`polls_directly()`, não uma comparação de modo espalhada. Um long-poll aqui
roubaria a vez de uma aprovação que o dono está esperando na tela, então este caminho usa
`timeout=0` e solta o lease imediatamente. Se o lease estiver ocupado, o ciclo é descartado sem
nem falar com a API.
"""
from __future__ import annotations

import html
import os
import re
import time
from typing import Callable, Optional

from suite_core import ask_registry, i18n
from suite_core.locks import FileLease
from suite_core.paths import atomic_write_json, load_json, suite_dir

from .config import GovernorConfig, load_config

OFFSET_NAME = "config-trigger.json"
# Offset SEPARADO por modo. No legado o cursor e o `offset` que este arquivo guarda e manda para a
# Bot API; no hibrido o cursor vive no broker, por consumidor, e o numero daqui nao significa a
# mesma coisa. Compartilhar o arquivo entre os dois faria uma troca de modo pular ou reprocessar
# updates, e o sintoma seria "o /config parou de responder" sem nada no log.
OFFSET_NAME_HYBRID = "config-trigger-hybrid.json"

# Rotulo estavel: este fluxo e um so por instalacao, entao nao ha id a distinguir.
CONSUMER = "config-trigger"
COMMAND = "/config"
STATUS_COMMAND = "/status"
SESSION_COMMANDS = ("/sessions", "/mode")


# Comandos anunciados no menu do bot. Só o que a suite realmente atende: anunciar `/start` ou
# `/ajuda` publicaria comando morto, e um menu que oferece o que não funciona é pior que um menu
# curto. Verificado contra a API: o endpoint é `https://api.telegram.org/bot<TOKEN>/setMyCommands`
# — o nome aceita apenas [a-z0-9_] e no máximo 32 caracteres.
BOT_COMMANDS = (
    ("config", {"pt": "Ver e alterar configuracoes da suite",
                "en": "View and change suite settings"}),
    ("status", {"pt": "Ver o que a sessao esta fazendo agora",
                "en": "See what the session is doing right now"}),
    ("sessions", {"pt": "Pausar, retomar ou trocar o modo de uma sessão",
                  "en": "Pause, resume or change the mode of a session"}),
    ("mode", {"pt": "Trocar o modo de uma sessão", "en": "Change the mode of a session"}),
)


def command_payload(lang: str = "en") -> dict:
    """Corpo de `setMyCommands`, validado contra as regras de sintaxe do Telegram."""
    comandos = []
    for nome, descricoes in BOT_COMMANDS:
        if not nome.islower() or not all(c.isalnum() or c == "_" for c in nome):
            raise ValueError(f"comando invalido: {nome!r} (apenas a-z, 0-9 e _)")
        if len(nome) > 32:
            raise ValueError(f"comando longo demais: {nome!r} (maximo 32)")
        descricao = descricoes.get(lang) or descricoes["pt"]
        if not 1 <= len(descricao) <= 256:
            raise ValueError(f"descricao invalida para {nome!r}")
        comandos.append({"command": nome, "description": descricao})
    return {"commands": comandos}


def register_commands(transport: Optional[Callable] = None, *, lang: str = "") -> bool:
    """Publica o menu de comandos do bot. Idempotente: reenviar o mesmo conteudo e inofensivo.

    Publica nos TRES escopos que decidem o menu de um chat privado — `chat` (o
    autorizado), `all_private_chats` e `default` — porque a Bot API resolve pelo mais
    especifico. Medido em 2026-08-20: um `all_private_chats` fantasma (start/help de um
    uso antigo do token) VENCIA o default e o /config sumia do menu do dono, mesmo com
    o `setMyCommands` default retornando ok. A suite e dona do menu deste bot.
    """
    if not _enabled():
        return False
    if transport is None:
        from .remote import RemoteInteractionBridge
        transport = RemoteInteractionBridge()._get_transport()
        if transport is None:
            return False
    if not lang:
        try:
            from .config_ui import language
            lang = language()
        except Exception:
            lang = "en"
    escopos = [{"type": "default"}, {"type": "all_private_chats"}]
    chat = _authorized_chat()
    if chat:
        escopos.append({"type": "chat", "chat_id": chat})
    ok = True
    for escopo in escopos:
        corpo = command_payload(lang)
        corpo["scope"] = escopo
        try:
            resposta = transport("setMyCommands", corpo, 15)
        except Exception:
            return False
        ok = ok and bool(isinstance(resposta, dict) and resposta.get("ok"))
    return ok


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
            url = build_url("home")
            if url:
                botao = {"type": "web_app", "text": "Mini App", "web_app": {"url": url}}
    except Exception:
        botao = {"type": "default"}
    try:
        resposta = transport("setChatMenuButton", {"chat_id": chat, "menu_button": botao}, 15)
    except Exception:
        return False
    return bool(isinstance(resposta, dict) and resposta.get("ok"))


def _offset_path():
    from suite_core.remote import needs_broker
    return suite_dir() / (OFFSET_NAME_HYBRID if needs_broker() else OFFSET_NAME)


def _read_offset() -> int:
    dados = load_json(_offset_path(), {})
    try:
        return int(dados.get("offset") or 0) if isinstance(dados, dict) else 0
    except (TypeError, ValueError):
        return 0


def _write_offset(valor: int) -> None:
    try:
        atomic_write_json(_offset_path(), {"offset": int(valor)}, mode=0o600)
    except Exception:
        pass


def _authorized_chat() -> str:
    return str(os.getenv("GATEKEEPER_REMOTE_CHAT_ID", "") or "").strip()


def _enabled() -> bool:
    return (os.getenv("GATEKEEPER_REMOTE", "").lower() == "telegram"
            and bool(_authorized_chat()))


def _parse_command(texto: str) -> Optional[str]:
    """Devolve o termo de busca (possivelmente vazio) ou None se não for o comando.

    Estrito de propósito: `config`, `/configx` e `/start` não contam. Um bot que responde a
    qualquer coisa é um bot conversável, e não é isso que este é.
    """
    bruto = str(texto or "").strip()
    if bruto == COMMAND:
        return ""
    if bruto.lower().startswith(COMMAND + " "):
        return bruto[len(COMMAND) + 1:].strip()
    return None


def _is_status_command(texto: str) -> bool:
    return _is_command(texto, STATUS_COMMAND)


def _is_command(texto: str, comando: str) -> bool:
    """`/status`, com ou sem sufixo de bot (`/status@meubot`). Nada mais.

    Mesma estreiteza de `_parse_command`: um bot que responde a qualquer coisa e um bot conversavel,
    e nao e isso que este e.
    """
    bruto = str(texto or "").strip()
    if not bruto.lower().startswith(comando):
        return False
    resto = bruto[len(comando):]
    return resto == "" or resto.startswith("@")


BURST_WINDOW_S = 25.0
BURST_GAP_S = 0.8
SESSION_ACTIVE_S = 180.0


def session_active(*, clock: Callable[[], float] = time.time) -> bool:
    """Se há uma tela aberta e recém-usada.

    É o que autoriza o daemon a varrer depressa. Fora disso ele volta ao intervalo normal, para
    não gastar chamada de API sem ninguém do outro lado.
    """
    dados = load_json(suite_dir() / "config-ui.json", {})
    if not isinstance(dados, dict) or not dados.get("nonce"):
        return False
    try:
        return (clock() - float(dados.get("ts") or 0)) <= SESSION_ACTIVE_S
    except (TypeError, ValueError):
        return False



def _html_escape(valor: object) -> str:
    """Escapa para o `parse_mode=HTML` do Telegram.

    Sem isto, um objetivo de manifesto contendo `<` ou `&` quebraria a mensagem inteira — e o
    Telegram recusa a mensagem, nao so o trecho.
    """
    return html.escape(str(valor), quote=False)


def _send_status(chat_id: str, transport: Callable) -> None:
    """Responde `/status`. Nunca levanta: um relatorio parcial serve, uma excecao no daemon nao.

    O relatorio e read-only por desenho — nao ha botao e nao ha estado a guardar. Isso o mantem fora
    da maquina de sessao da tela de configuracao, que existe para lidar com toque e expiracao.
    """
    try:
        from suite_core.i18n import language
        from suite_core.session_status import collect, render
        # `language()` e nao `os.getenv`: o idioma escolhido no `/config` e gravado no
        # `settings.json`, nao exportado no ambiente do daemon. Lendo so o ambiente, mudar o idioma
        # pela tela nao afetava o `/status` — a tela em ingles e o relatorio em portugues, que e
        # exatamente a inconsistencia que esta fase existe para acabar.
        idioma = language()
        texto = render(collect(_status_payload()), lang=idioma, escape=_html_escape)
    except Exception as erro:
        texto = f"Nao foi possivel montar o status ({type(erro).__name__})."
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


def _status_payload() -> dict:
    """Delegacao: a logica mora em `suite_core.session_status.default_payload` desde o Arco C,
    para a API da Mini App usar o mesmo criterio (D13) que o `/status` do chat."""
    try:
        from suite_core.session_status import default_payload
        return default_payload()
    except Exception:
        return {}

def serve(*, config: Optional[GovernorConfig] = None,
          transport: Optional[Callable] = None,
          clock: Callable[[], float] = time.monotonic,
          sleep: Callable[[float], None] = time.sleep) -> bool:
    """Um ciclo, e depois rajada enquanto a tela estiver em uso.

    Um único `poll_once` por ciclo de 30s significa esperar até 30 segundos por toque — a tela
    fica inutilizável. Enquanto há sessão aberta e recente, este laço varre a cada 0,8s por até
    25s, o que faz cada toque responder em menos de um segundo. Cada iteração pega e solta o
    lease `telegram-poll`, então um pedido de permissão continua conseguindo a vez entre elas.
    """
    atendeu = poll_once(config=config, transport=transport)
    if not session_active():
        return atendeu
    limite = clock() + BURST_WINDOW_S
    while clock() < limite:
        sleep(BURST_GAP_S)
        if poll_once(config=config, transport=transport):
            atendeu = True
            limite = clock() + BURST_WINDOW_S      # ainda navegando: estende a janela
        elif not session_active():
            break
    return atendeu


def poll_once(*, config: Optional[GovernorConfig] = None,
              transport: Optional[Callable] = None) -> bool:
    """Um ciclo de leitura. Devolve se algo foi processado. Nunca levanta."""
    if not _enabled():
        return False
    config = config or load_config()
    from suite_core.remote import polls_directly, telegram_consumer
    # O lease so serializa quem PESCA. No hibrido o unico poller e o broker, e tomar
    # `telegram-poll` aqui bloquearia um pedido de permissao por um motivo que nao existe.
    lease = None
    if polls_directly():
        lease = FileLease("telegram-poll", directory=suite_dir(), stale_after=60.0)
        if not lease.acquire(timeout=0.0):
            # Um pedido de permissao esta usando a fila. Ele tem prioridade: o dono espera.
            return False
    # Escopo criado ANTES do `try` para o `finally` sempre o ter. Um `with` aqui obrigaria a
    # reindentar o corpo inteiro; o par `__enter__`/`__exit__` e explicito e esta na mesma funcao,
    # a duas linhas de distancia.
    escopo = telegram_consumer(CONSUMER)
    escopo.__enter__()
    try:
        if transport is None:
            from .remote import RemoteInteractionBridge
            transport = RemoteInteractionBridge(config)._get_transport()
            if transport is None:
                return False
        offset = _read_offset()
        parametros = {"timeout": 0, "allowed_updates": ["message", "callback_query"]}
        if offset:
            parametros["offset"] = offset
        try:
            resposta = transport("getUpdates", parametros, 10)
        except Exception:
            return False
        if not isinstance(resposta, dict) or not resposta.get("ok"):
            return False
        updates = resposta.get("result") or []
    finally:
        escopo.__exit__(None, None, None)
        if lease is not None:
            lease.release()

    processou = False
    maior = offset
    for update in updates:
        if not isinstance(update, dict):
            continue
        try:
            identificador = int(update.get("update_id", 0))
        except (TypeError, ValueError):
            identificador = 0
        maior = max(maior, identificador + 1)
        # A marca d'agua e verificada, nao apenas avancada. O Telegram reentrega um update
        # quando o `getUpdates` e interrompido antes de ele ser confirmado, e um `/config`
        # reprocessado abriria uma segunda tela — com nonce novo, invalidando a primeira.
        if offset and identificador < offset:
            continue
        if _handle(update, transport):
            processou = True
    if maior != offset:
        # A marca d'agua avanca sempre, inclusive para updates ignorados: sem isso um texto
        # qualquer ficaria na fila para sempre, e um `/config` reprocessado abriria duas telas.
        _write_offset(maior)
    return processou


# Botoes de `RemoteInteractionBridge.ask`: `<valor>:<nonce>`. Os demais fluxos tem outra forma.
_ASK_CALLBACK = re.compile(r"(?:execute|modify|auto_review):([0-9a-f]{8})")
# Mensagem sem registro (enviada antes de ele existir) so conta como vencida depois disto.
_ORPHAN_AGE_S = 600


def _answer_orphan(consulta: dict, autorizado: str, transport: Callable) -> bool:
    """Clique num pedido que ninguem mais espera: avisa e tira os botoes. O resto nao e nosso."""
    achado = _ASK_CALLBACK.fullmatch(str(consulta.get("data") or ""))
    remetente = consulta.get("from") if isinstance(consulta.get("from"), dict) else {}
    if not achado or str(remetente.get("id") or "") != autorizado:
        return False
    mensagem = consulta.get("message") if isinstance(consulta.get("message"), dict) else {}
    situacao = ask_registry.state(achado.group(1))
    idade = time.time() - float(mensagem.get("date") or time.time())
    if situacao in (ask_registry.OPEN, ask_registry.ANSWERED) or (not situacao and idade < _ORPHAN_AGE_S):
        return False
    transport("answerCallbackQuery", {
        "callback_query_id": consulta.get("id"), "show_alert": True,
        "text": i18n.translate(i18n.REMOTE, "ask_orphan", lang=i18n.language())}, 10)
    if mensagem.get("message_id"):
        transport("editMessageReplyMarkup", {"chat_id": autorizado, "message_id": mensagem["message_id"],
                                             "reply_markup": {"inline_keyboard": []}}, 10)
    return True


def _handle(update: dict, transport: Callable) -> bool:
    autorizado = _authorized_chat()
    mensagem = update.get("message")
    if isinstance(mensagem, dict):
        remetente = str(((mensagem.get("from") or {}) if isinstance(
            mensagem.get("from"), dict) else {}).get("id") or "")
        if remetente != autorizado:
            return False
        if _is_status_command(mensagem.get("text")):
            _send_status(autorizado, transport)
            return True
        if any(_is_command(mensagem.get("text"), c) for c in SESSION_COMMANDS):
            from .sessions_ui import send
            send(autorizado, transport)
            return True
        termo = _parse_command(mensagem.get("text"))
        if termo is None:
            return False
        from .config_ui import ConfigSession
        ConfigSession(chat_id=autorizado, transport=transport).open(query=termo)
        return True

    consulta = update.get("callback_query")
    if isinstance(consulta, dict):
        dado = str(consulta.get("data") or "")
        if dado.startswith("c:"):
            from .config_ui import ConfigSession
            ConfigSession(chat_id=autorizado, transport=transport).handle_callback(consulta)
            return True
        if dado.startswith("s:"):
            from .suggestion_ui import SuggestionSession
            SuggestionSession(chat_id=autorizado, transport=transport).handle_callback(consulta)
            return True
        if dado.startswith("g:"):
            from .sessions_ui import answer_callback as sessao_callback
            return sessao_callback(consulta, autorizado, transport)
        if dado.startswith("z:"):
            from suite_core.stopped_card import answer_callback
            return answer_callback(consulta, autorizado, transport)
        if dado.startswith("y:"):
            from suite_core.policy_consent import answer_callback as aval_callback
            return aval_callback(consulta, autorizado, transport)
        return _answer_orphan(consulta, autorizado, transport)
    return False
