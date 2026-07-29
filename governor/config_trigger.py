"""Gatilho `/config`: o único ponto onde a suite lê mensagens de texto do Telegram.

Até aqui o bot processava apenas `callback_query` — cliques em botões que ele mesmo enviou, com
nonce. Ler `message` é superfície nova, e as defesas são três:

  * autorização por `from.id` contra o chat configurado, e um remetente não autorizado **não
    recebe resposta nenhuma** — responder confirmaria a existência do bot;
  * apenas `/config` e `/config <busca>` são reconhecidos;
  * qualquer outro texto é ignorado em silêncio, para o bot não virar um alvo conversável.

O lease `telegram-poll` é único e compartilhado com o pedido de permissão. Um long-poll aqui
roubaria a vez de uma aprovação que o dono está esperando na tela, então este caminho usa
`timeout=0` e solta o lease imediatamente. Se o lease estiver ocupado, o ciclo é descartado sem
nem falar com a API.
"""
from __future__ import annotations

import os
import time
from typing import Callable, Optional

from suite_core.locks import FileLease
from suite_core.paths import atomic_write_json, load_json, suite_dir

from .config import GovernorConfig, load_config

OFFSET_NAME = "config-trigger.json"
COMMAND = "/config"


# Comandos anunciados no menu do bot. Só o que a suite realmente atende: anunciar `/start` ou
# `/ajuda` publicaria comando morto, e um menu que oferece o que não funciona é pior que um menu
# curto. Verificado contra a API: o endpoint é `https://api.telegram.org/bot<TOKEN>/setMyCommands`
# — o nome aceita apenas [a-z0-9_] e no máximo 32 caracteres.
BOT_COMMANDS = (
    ("config", {"pt": "Ver e alterar configuracoes da suite",
                "en": "View and change suite settings"}),
)


def command_payload(lang: str = "pt") -> dict:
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
    """Publica o menu de comandos do bot. Idempotente: reenviar o mesmo conteudo e inofensivo."""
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
            lang = "pt"
    try:
        resposta = transport("setMyCommands", command_payload(lang), 15)
    except Exception:
        return False
    return bool(isinstance(resposta, dict) and resposta.get("ok"))


def _offset_path():
    return suite_dir() / OFFSET_NAME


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
    lease = FileLease("telegram-poll", directory=suite_dir(), stale_after=60.0)
    if not lease.acquire(timeout=0.0):
        # Um pedido de permissao esta usando a fila. Ele tem prioridade: o dono esta esperando.
        return False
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


def _handle(update: dict, transport: Callable) -> bool:
    autorizado = _authorized_chat()
    mensagem = update.get("message")
    if isinstance(mensagem, dict):
        remetente = str(((mensagem.get("from") or {}) if isinstance(
            mensagem.get("from"), dict) else {}).get("id") or "")
        if remetente != autorizado:
            return False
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
        # Callback de outra coisa — pedido de permissao, formulario. Nao e nosso.
        return False
    return False
