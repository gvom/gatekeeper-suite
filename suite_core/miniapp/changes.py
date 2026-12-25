"""Rota `changes?since=home:<v>,card:<v>`: o que mudou desde a versao que a pagina ja tem.

A pagina consulta a cada 3 s e busca so a secao em `changed`. As versoes saem de data e tamanho de
arquivo mais o que muda sem gravar nada (processo que morreu, prazo de card, minuto do relogio).
"""
from __future__ import annotations

import re
import time
from typing import Callable, Dict, Optional, Tuple

from . import fingerprint, overview, routes, routes_read
from .api_server import ROUTE_PREFIX
from .fingerprint import digest, dir_marks, file_mark, live, live_marks

ROUTE_CHANGES = ROUTE_PREFIX + "changes"
BASICAS = ("home", "actions", "status", "config")
SINCE_MAX = 512
# Os tokens da Home crescem a cada linha do transcript; amostrar evita redesenhar a cada 3 s.
TOKENS_SAMPLE_S = 15
_PEDIDO = re.compile(r"^([a-z]{1,16}):([0-9a-f]{0,40})$")

_now = time.time
_CARDS: Dict[tuple, Optional[dict]] = {}
_TOKENS: dict = {"balde": None, "marcas": []}


def reset_cache() -> None:
    fingerprint.reset_cache()
    _CARDS.clear()
    _TOKENS.update(balde=None, marcas=[])


def _abertos() -> list:
    """Cards abertos e no prazo. So rele o arquivo que mudou."""
    from . import decision_inbox as inbox
    global _CARDS
    pasta, agora = inbox.cards_dir(), _now()
    antes, novo, saida = _CARDS, {}, []
    for marca in dir_marks(pasta):
        chave = (str(pasta), *marca)
        dados = antes[chave] if chave in antes else inbox._ler(pasta / marca[0])
        novo[chave] = dados
        if dados and dados.get("state") == inbox.OPEN and not inbox._vencido(dados, agora):
            saida.append((dados["id"], dados.get("kind"), dados.get("session_id")))
    _CARDS = novo
    return saida


def _transcripts() -> list:
    from ..session_status import transcript_for_session
    balde = (int(_now() // TOKENS_SAMPLE_S), tuple(s.session_id for s in live()))
    if _TOKENS["balde"] != balde:
        marcas = [file_mark(transcript_for_session(sid) or "") for sid in balde[1]]
        _TOKENS.update(balde=balde, marcas=marcas)
    return _TOKENS["marcas"]


def _actions(_alvo: dict) -> str:
    from ..run_manifest import runs_dir
    return digest(_abertos(), live_marks(), dir_marks(runs_dir()))  # as sugestoes moram nos manifestos


def _home(_alvo: dict) -> str:
    from governor.config import load_config
    from .. import link_state, live_mirror, session_links
    from ..paths import config_base_dir, settings_path, suite_dir
    from ..run_manifest import runs_dir
    base = suite_dir()
    pastas = (runs_dir(), base / "miniapp" / "session_pause", base / "session-outcome", session_links.links_dir(),
              *(link_state._root() / tipo for tipo in ("role", "proposal", "request")))
    arquivos = (settings_path(), config_base_dir() / "gatekeeper_session_auto.json", live_mirror.flags_path(),
                load_config().state_file_path)
    return digest(_abertos(), live_marks(), _transcripts(), [dir_marks(p) for p in pastas],
                  [file_mark(a) for a in arquivos], int(_now() // 60))


def _status(_alvo: dict) -> str:
    return overview.version()


def _config(_alvo: dict) -> str:
    from ..paths import settings_path, suite_dir
    base = suite_dir()
    return digest([file_mark(a) for a in (settings_path(), base / "secrets.json", base / "notifications.json")])


def _history(_alvo: dict) -> str:
    from ..paths import suite_dir
    return digest([dir_marks(suite_dir() / p) for p in ("session-history", "session-outcome")],
                  [s.session_id for s in live()])


def _card(alvo: dict) -> str:
    from . import decision_inbox as inbox
    card_id = str(alvo.get("card") or "")
    caminho = inbox._caminho(card_id, None)
    if caminho is None:
        return digest(None)
    return digest(card_id, file_mark(caminho), any(c[0] == card_id for c in _abertos()))


def _live(alvo: dict) -> str:
    from .. import live_mirror
    from ..session_status import transcript_for_session
    viva = next((s for s in live() if s.session_id == alvo.get("session")), None)
    if viva is None:
        return digest(None)
    transcript = transcript_for_session(viva.session_id)
    filhos = dir_marks(transcript.with_suffix("") / "subagents", ".jsonl") if transcript else []
    return digest(viva.session_id, viva.status, file_mark(live_mirror.flags_path()),
                  file_mark(transcript or ""), filhos)


def _decisions(_alvo: dict) -> str:
    from ..paths import suite_dir
    base = suite_dir()
    return digest([dir_marks(base / "decisions")],
                  [file_mark(base / nome) for nome in ("eval-cases.json", "project-rules.json")])


_SECOES: Dict[str, Callable[[dict], str]] = {
    "home": lambda alvo: _home(alvo), "actions": lambda alvo: _actions(alvo), "status": _status,
    "config": _config, "card": _card, "live": _live, "history": _history,
    "decisions": _decisions}


def _versao(secao: str, alvo: dict) -> str:
    """'' quando nao deu para ler: a secao fica fora da resposta em vez de derrubar as outras."""
    try:
        return _SECOES[secao](alvo)
    except Exception:
        return ""


def _pedido(since: str) -> Dict[str, str]:
    if not since:
        return dict.fromkeys(BASICAS, "")
    if len(since) > SINCE_MAX:
        return {}
    achados = (_PEDIDO.match(parte) for parte in since.split(","))
    return {m.group(1): m.group(2) for m in achados if m and m.group(1) in _SECOES}


def changes_handler(verified, corpo: dict) -> Tuple[int, dict]:
    pedido = _pedido(str(corpo.get("since") or ""))
    lidas = ((secao, _versao(secao, corpo)) for secao in pedido)
    versoes = {secao: v for secao, v in lidas if v}
    return 200, {"ok": True, "versions": versoes,
                 "changed": [s for s, v in versoes.items() if v != pedido[s]]}


def _com_versao(secao: str, alvo_de: Callable[..., dict] = lambda *_s: {}):
    """A versao e lida ANTES dos dados: uma mudanca no meio aparece na consulta seguinte."""
    def envolver(handler):
        def com_versao(verified, corpo: dict, *sufixo):
            versao = _versao(secao, alvo_de(*sufixo))
            status, resposta = handler(verified, corpo, *sufixo)
            return status, ({**resposta, "version": versao} if status == 200 and versao else resposta)
        return com_versao
    return envolver


def register(servidor) -> None:
    from .routes_decisions import ROUTE_DECISIONS
    from .routes_sessions import ROUTE_LIVE_PREFIX, ROUTE_SESSIONS_HISTORY_PREFIX
    servidor.add_route("GET", ROUTE_CHANGES, changes_handler)
    for rota, secao in ((routes.ROUTE_DASHBOARD, "home"), (routes.ROUTE_PENDING, "actions"),
                        (routes_read.ROUTE_CONFIG, "config"), (overview.ROUTE_OVERVIEW, "status")):
        servidor.wrap_route("GET", rota, _com_versao(secao))
    servidor.wrap_route("GET", routes.ROUTE_CARDS_PREFIX, _com_versao("card", lambda sid: {"card": sid}))
    servidor.wrap_route("GET", ROUTE_SESSIONS_HISTORY_PREFIX, _com_versao("history"))
    servidor.wrap_route("GET", ROUTE_DECISIONS, _com_versao("decisions"))
    servidor.wrap_route("GET", ROUTE_LIVE_PREFIX, _com_versao("live", lambda sid: {"session": sid}))
