"""Avisos guardados durante o horário de silêncio e entregues juntos quando ele termina.

Só entra aqui o que não espera resposta. Permissão, pergunta e plano continuam saindo na hora,
sem som (`remote/telegram_transport.py`).
"""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .i18n import tr
from .locks import FileLease
from .paths import atomic_write_json, load_json, suite_dir

MAX_STORED = 100
MAX_SHOWN = 20
_LINE = 220
MAX_TEXT = 3800  # o Telegram recusa mensagem acima de 4096, e o resumo ficaria preso na fila


def _path() -> Path:
    return suite_dir() / "quiet-digest.json"


def _read() -> List[dict]:
    dados = load_json(_path(), {})
    itens = dados.get("items") if isinstance(dados, dict) else None
    return [i for i in itens if isinstance(i, dict)] if isinstance(itens, list) else []


def _update(change) -> Optional[List[dict]]:
    """Aplica `change(itens)` com exclusividade. None se não conseguiu a vez ou gravar."""
    lease = FileLease("quiet-digest", stale_after=10.0)
    if not lease.acquire(timeout=3.0):
        return None
    try:
        antes = _read()
        atomic_write_json(_path(), {"items": change(antes)[-MAX_STORED:]}, mode=0o600)
        return antes
    except OSError:
        return None
    finally:
        lease.release()


def add(event: str, text: str, session_id: str = "", now: Optional[float] = None) -> bool:
    """Guarda um aviso. False quando não foi possível: aí quem chama envia sem som."""
    novo = {"ts": time.time() if now is None else now, "event": event, "text": str(text)[:2000],
            "session": session_id}

    def acrescenta(itens: List[dict]) -> List[dict]:
        if session_id:  # a sessão conta uma vez: na entrega vale o que estiver pendente
            itens = [i for i in itens if (i.get("event"), i.get("session")) != (event, session_id)]
        return [*itens, novo]

    return _update(acrescenta) is not None


def take() -> List[dict]:
    """Retira tudo o que está guardado."""
    return (_update(lambda _itens: []) or []) if _read() else []


def put_back(items: List[dict]) -> None:
    """Devolve o que não pôde ser entregue."""
    if items:
        _update(lambda atuais: [*items, *atuais])


def render(items: List[dict]) -> str:
    linhas: List[str] = []
    livre = MAX_TEXT
    for item in reversed(items[-MAX_SHOWN:]):
        hora = datetime.fromtimestamp(float(item.get("ts") or 0)).strftime("%H:%M")
        texto = " ".join(str(item.get("text") or "").split())
        linha = f"• {hora} {texto if len(texto) <= _LINE else texto[:_LINE - 1] + '…'}"
        livre -= len(linha.encode("utf-16-le")) // 2 + 1  # a conta do Telegram: emoji vale dois
        if livre < 0:
            break
        linhas.insert(0, linha)
    restantes = len(items) - len(linhas)
    if restantes:
        linhas.insert(0, tr("(mais {n} avisos antes destes)", "({n} more before these)",
                            n=restantes))
    return "\n".join([tr("🌅 Enquanto estava em silêncio", "🌅 While it was quiet"), *linhas])
