"""A unica fabrica de botao `web_app` da suite.

Todo ponto de envio que quer oferecer a Mini App chama `web_app_row(...)` e faz
`if row: rows.append(row)`. Devolver `None` e o caminho normal (flags no default), e e o que
garante o contrato do arco: com a Mini App desligada nenhum teclado muda um byte.

A URL carrega tudo no FRAGMENTO (`#screen=&card=&api=`), nunca em query string: o fragmento
nao e enviado ao servidor estatico nem aparece em log de CDN. `card` e um id opaco (Decision
Inbox, plano 02) e `api` e o host publico do tunel — nada sensivel.
"""
from __future__ import annotations

from typing import Optional
from urllib.parse import quote

SCREEN_FLOW = {
    "status": "status",
    "config": "config",
    "plan": "plan",
    "question": "question",
    "permission": "permission",
    "notify": "notify",
}
LABEL_KEY = "btn_open_miniapp"


# Indirecoes de modulo: os testes trocam a fonte sem tocar em registry/tunel reais.
def _surface_for(flow: str, available: Optional[bool] = None) -> str:
    from .flags import surface_for
    return surface_for(flow, available=available)


def _static_url() -> str:
    from .flags import static_url
    return static_url()


def _public_url() -> str:
    from .tunnel import public_url
    return public_url()


def _lang() -> str:
    from ..i18n import language
    return language()


def build_url(screen: str, *, card_id: str = "") -> str:
    base = _static_url()
    if not base:
        return ""
    return (f"{base}#screen={quote(str(screen), safe='')}"
            f"&card={quote(str(card_id or ''), safe='')}"
            f"&api={quote(_public_url(), safe='')}")


def web_app_row(screen: str, *, flow: str = "", card_id: str = "", lang: str = "",
                available: Optional[bool] = None) -> Optional[list]:
    """Linha de teclado `[{"text", "web_app": {"url"}}]`, ou None. Nunca levanta."""
    try:
        fluxo = flow or SCREEN_FLOW.get(str(screen), "")
        if not fluxo or _surface_for(fluxo, available=available) != "miniapp":
            return None
        url = build_url(screen, card_id=card_id)
        if not url:
            return None
        from ..i18n import GATEKEEPER, translate
        idioma = lang or _lang()
        return [{"text": translate(GATEKEEPER, LABEL_KEY, lang=idioma), "web_app": {"url": url}}]
    except Exception:
        return None
