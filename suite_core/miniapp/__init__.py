"""Telegram Mini App (Arco C): segunda superficie, aditiva ao chat.

Regra do pacote: nada aqui e importado no caminho de DECISAO do guardiao; so no caminho de
envio de mensagem, e sempre atras de `surface_for(...) == "miniapp"`.
"""
from .deeplink import web_app_row
from .flags import CHAT, FLOWS, MINIAPP, miniapp_enabled, static_url, surface_for

__all__ = ["CHAT", "FLOWS", "MINIAPP", "miniapp_enabled", "static_url", "surface_for", "web_app_row"]
