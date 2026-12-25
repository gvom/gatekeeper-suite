"""Sugestões fora do pedido: o agente registra, o dono decide no Telegram ou na aba Ações.

Aprovar envia a sugestão à sessão pelo inbox assinado, como pedido do dono. Por isso o texto é curto e
aparece inteiro nas duas telas: o dono aprova exatamente o que a sessão vai receber.
"""
from __future__ import annotations

import unicodedata
from typing import Callable, List, Optional, Sequence, Tuple

from .i18n import tr
from .run_manifest import ManifestStore, ManifestWriteError, RunManifest, Suggestion

KIND = "suggestion"
DECISIONS = {"run": "approved", "defer": "deferred", "reject": "rejected"}
UNDECIDED = ("pending", "deferred")
MAX_PENDING = 10
_LIMITES = {"title": 120, "why": 240, "impact": 60, "risk": 60, "priority": 30, "effort": 30, "group": 40}


def _limpo(valor: object) -> str:
    """Uma linha, sem caractere invisivel: um que inverte a direcao faria a tela mostrar outro texto."""
    visivel = "".join(c for c in str(valor or "") if unicodedata.category(c) not in ("Cf", "Co", "Cs"))
    return " ".join(visivel.split())


def add(session_id: str, *, store: Optional[ManifestStore] = None, **campos: str) -> Suggestion:
    """Registra uma sugestão desta sessão. ValueError sem título ou com a lista cheia."""
    from .redaction import redact_text
    limpos = {nome: redact_text(_limpo(campos.get(nome)))[:limite]
              for nome, limite in _LIMITES.items()}
    if not limpos["title"]:
        raise ValueError("a suggestion needs a title")
    loja = store or ManifestStore()
    atual = loja.load(session_id)
    if atual is not None and len(atual.pending_suggestions()) >= MAX_PENDING:
        raise ValueError(f"{MAX_PENDING} suggestions already wait for the owner")
    if atual is None:
        loja.open_notes(session_id)
    novo = loja.add_suggestion(session_id, **limpos)
    return next(s for s in novo.suggestions
                if (s.title.lower(), s.group.lower()) == (limpos["title"].lower(), limpos["group"].lower()))


def cards(store: Optional[ManifestStore] = None) -> List[dict]:
    """Sugestões sem decisão final, no formato da aba Ações."""
    return [{"id": s.id, "kind": KIND, "sessionId": m.session_id, "label": s.title, "why": s.why,
             "impact": s.impact, "risk": s.risk, "effort": s.effort, "deferred": s.status == "deferred"}
            for m in (store or ManifestStore()).all_runs() for s in m.suggestions if s.status in UNDECIDED]


def _pedido(alvos: Sequence[Suggestion]) -> str:
    linhas = [f"{n}. {s.title}" + (f" ({s.why})" if s.why else "") for n, s in enumerate(alvos, 1)]
    return tr("Aprovei estas sugestões suas. Faça agora:", "I approved these suggestions of yours. Do them now:") \
        + "\n" + "\n".join(linhas)


def resolve(session_id: str, ids: Sequence[str], decision: str, *, actor: str = "",
            store: Optional[ManifestStore] = None,
            on_sent: Optional[Callable[[dict], None]] = None) -> Tuple[bool, str]:
    """Decisão do dono, uma vez por sugestão. `(True, status)` ou `(False, motivo)`."""
    from . import session_inbox, session_registry
    loja = store or ManifestStore()
    status = DECISIONS.get(decision)
    if status is None:
        return False, "bad_answer"
    manifesto: Optional[RunManifest] = loja.load(session_id)
    alvos = [s for s in (manifesto.suggestions if manifesto else ()) if s.id in ids and s.status in UNDECIDED]
    if not alvos:
        return False, "not_open"
    if status == "approved" and session_registry.find(session_id) is None:
        return False, "no_session"  # continua aguardando: nao ha a quem entregar
    try:
        loja.decide_suggestion(session_id, [s.id for s in alvos], status, chat_id=actor, only=UNDECIDED)
    except KeyError:
        return False, "not_open"
    except ManifestWriteError:
        return False, "write_failed"
    if status == "approved":
        try:
            recibo = session_inbox.post(session_id, "play", _pedido(alvos))
        except (session_inbox.InboxError, OSError) as erro:
            try:
                loja.decide_suggestion(session_id, [s.id for s in alvos], "pending")
            except ManifestWriteError:
                pass  # o motivo da falha ainda chega ao dono
            return False, getattr(erro, "code", "write_failed")
        if on_sent:
            on_sent(recibo)
    return True, status


def failure_text(code: str) -> str:
    frases = {
        "no_session": tr("Essa sessão foi fechada no computador. A sugestão continua aguardando.",
                         "That session was closed on the computer. The suggestion keeps waiting."),
        "not_open": tr("Esta sugestão já foi decidida.", "This suggestion was already decided."),
    }
    return frases.get(code) or tr("Não consegui entregar à sessão ({c}). A sugestão continua aguardando.",
                                  "Could not deliver to the session ({c}). The suggestion keeps waiting.", c=code)
