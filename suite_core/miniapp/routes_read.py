"""Rotas GET read-only da Mini App: `/status` e `/config`.

Nenhuma escrita aqui (Fase 4). Os dados sao EXATAMENTE os do chat: `session_status.collect`
com `default_payload()` (D13) e `config_registry.snapshot()`, que ja mascara segredos e marca
`editable`/`shadowed`. O que este modulo acrescenta e so o que a tela precisa e o chat deriva
na hora: subgrupo, rotulo do grupo, ajuda longa e descricao no idioma.
"""
from __future__ import annotations

from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_STATUS = ROUTE_PREFIX + "status"
ROUTE_CONFIG = ROUTE_PREFIX + "config"


def _lang() -> str:
    try:
        from ..i18n import language
        return language()
    except Exception:
        return "en"


def status_handler(verified, corpo: dict) -> Tuple[int, dict]:
    from ..session_status import collect, default_payload
    retrato = collect(default_payload())
    return 200, {"ok": True, "lang": _lang(), "status": retrato.to_dict()}


def config_handler(verified, corpo: dict) -> Tuple[int, dict]:
    from .. import config_groups as grupos
    from .. import config_registry as reg
    from ..config_help import help_for
    idioma = _lang()
    itens = []
    for linha in reg.snapshot():
        setting = reg.SETTINGS.get(linha["key"])
        if setting is None or setting.deprecated:
            continue  # mesma vitrine do Telegram: deprecada so no CLI --advanced
        grupo = grupos.subcategory_for(setting.key, setting.category)
        descricao = reg.describe(setting.key, idioma)
        item = dict(linha)
        item["description"] = descricao
        item["group"] = grupo
        item["groupLabel"] = grupos.path_label(grupo, lang=idioma) if grupo else ""
        item["help"] = help_for(setting.key, fallback=descricao, lang=idioma)
        item["essential"] = bool(setting.essential)
        itens.append(item)
    return 200, {
        "ok": True,
        "lang": idioma,
        "categories": reg.categories(),
        "essentials": [s.key for s in reg.essentials(remote_only=True)],
        "settings": itens,
    }


def register(servidor) -> None:
    servidor.add_route("GET", ROUTE_STATUS, status_handler)
    servidor.add_route("GET", ROUTE_CONFIG, config_handler)
