"""Resolucao da superficie por fluxo: 'chat' ou 'miniapp', nunca outra coisa, nunca levanta.

Toda duvida resolve para 'chat' — e o comportamento de antes do arco e o fallback permanente
exigido pelo dono. A leitura passa por `config_registry.effective` (seis camadas + retrato do
SessionStart), nao por `os.getenv`: o daemon do governor e longevo e leria o valor de quando
subiu. Custo: algumas leituras de JSON por chamada, so no caminho de ENVIO de mensagem.

`available` permite ao chamador injetar a disponibilidade; ausente, `auto` consulta
`health_probe.is_available()` (heartbeat em arquivo, sem rede).
"""
from __future__ import annotations

from typing import Optional, Tuple

FLOWS: Tuple[str, ...] = ("notify", "status", "config", "plan", "question", "permission")
CHAT = "chat"
MINIAPP = "miniapp"
AUTO = "auto"
INHERIT = "inherit"

_KEY_ENABLED = "GATEKEEPER_MINIAPP_ENABLED"
_KEY_STATIC_URL = "GATEKEEPER_MINIAPP_STATIC_URL"
_KEY_SURFACE = "GATEKEEPER_MINIAPP_SURFACE"
_TRUE = ("true", "1", "yes", "on")


def _effective(key: str, *, cwd: str = "") -> Tuple[str, str]:
    # Indirecao de modulo para os testes trocarem a fonte sem tocar no registry real.
    from ..config_registry import effective
    return effective(key, cwd=cwd)


def _valor(key: str, cwd: str) -> str:
    valor, _origem = _effective(key, cwd=cwd)
    return str(valor or "").strip()


def _probe_available() -> bool:
    """Fase 7: `auto` consulta o heartbeat da API. Import tardio (o guardiao pode rodar sem o
    pacote inteiro) e qualquer excecao -> False."""
    try:
        from .health_probe import is_available
        return bool(is_available())
    except Exception:
        return False


def miniapp_enabled(*, cwd: str = "") -> bool:
    try:
        return _valor(_KEY_ENABLED, cwd).lower() in _TRUE
    except Exception:
        return False


def static_url(*, cwd: str = "") -> str:
    """URL da pagina, ou '' se ausente ou sem https:// — sem https nao existe WebAppInfo valido."""
    try:
        url = _valor(_KEY_STATIC_URL, cwd)
    except Exception:
        return ""
    return url if url.lower().startswith("https://") else ""


def surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str:
    """'chat' ou 'miniapp'. Precedencia: fluxo conhecido > interruptor > URL > flag do fluxo
    (ou global) > `auto` resolvido por `available`. Qualquer excecao: 'chat'."""
    try:
        if flow not in FLOWS:
            return CHAT
        if not miniapp_enabled(cwd=cwd):
            return CHAT
        if not static_url(cwd=cwd):
            return CHAT
        escolha = _valor(f"GATEKEEPER_MINIAPP_FLOW_{flow.upper()}", cwd).lower()
        if escolha in ("", INHERIT):
            escolha = _valor(_KEY_SURFACE, cwd).lower()
        if escolha == MINIAPP:
            return MINIAPP
        if escolha == AUTO:
            if available is None:
                available = _probe_available()
            return MINIAPP if available is True else CHAT
        return CHAT
    except Exception:
        return CHAT
