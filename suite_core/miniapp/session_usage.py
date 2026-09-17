"""Tokens gastos por sessão (Rodada 5, Fase 2).

Nenhum contador de tokens existia no projeto antes desta fase — a API OAuth de uso
(`governor/metrics.py`) só devolve percentual da CONTA inteira, nunca contagem de tokens, e nunca
por sessão. A única fonte real é `message.usage` nas linhas `type: "assistant"` do
`transcript.jsonl` de cada sessão — soma-se `input_tokens`, `output_tokens`,
`cache_read_input_tokens` e `cache_creation_input_tokens` de todo o arquivo.

Isto é diferente de `plan_review.transcript.read_messages`: aquele guarda só as últimas N
mensagens HUMANAS (para achar a intenção original); este soma TODAS as linhas de assistente do
arquivo inteiro, porque um total parcial seria uma contagem errada, não uma aproximação honesta.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_CAMPOS = (
    ("input_tokens", "input_tokens"),
    ("output_tokens", "output_tokens"),
    ("cache_read_input_tokens", "cache_read_tokens"),
    ("cache_creation_input_tokens", "cache_creation_tokens"),
)


@dataclass(frozen=True)
class SessionTokens:
    """`available=False` quando o transcript não existe ou não pôde ser lido — nunca finge zero."""
    session_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    available: bool = False

    @property
    def total(self) -> int:
        return (self.input_tokens + self.output_tokens
                + self.cache_read_tokens + self.cache_creation_tokens)


def _soma_usage(registro: dict, acc: dict) -> None:
    usage = (registro.get("message") or {}).get("usage")
    if not isinstance(usage, dict):
        return
    for campo_json, campo_acc in _CAMPOS:
        valor = usage.get(campo_json)
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            acc[campo_acc] = acc.get(campo_acc, 0) + int(valor)


def tokens_for_transcript(transcript_path, *, session_id: str = "") -> SessionTokens:
    """Lê o arquivo INTEIRO e soma `usage` de toda linha `assistant` — não só o fim."""
    alvo = Path(str(transcript_path or ""))
    if not alvo.is_file():
        return SessionTokens(session_id=session_id, available=False)
    acc: dict = {}
    try:
        with open(alvo, encoding="utf-8", errors="replace") as handle:
            for linha in handle:
                if '"type":"assistant"' not in linha and '"type": "assistant"' not in linha:
                    # Filtro barato antes do parse, mesmo truque de plan_review/transcript.py.
                    continue
                try:
                    registro = json.loads(linha)
                except ValueError:
                    continue
                if registro.get("type") != "assistant":
                    continue
                _soma_usage(registro, acc)
    except OSError:
        return SessionTokens(session_id=session_id, available=False)
    return SessionTokens(session_id=session_id, input_tokens=acc.get("input_tokens", 0),
                         output_tokens=acc.get("output_tokens", 0),
                         cache_read_tokens=acc.get("cache_read_tokens", 0),
                         cache_creation_tokens=acc.get("cache_creation_tokens", 0),
                         available=True)


def tokens_for_session(session_id: str) -> SessionTokens:
    """Acha o transcript pelo `session_id` (`session_status.transcript_for_session`, já usado
    pelo resto da suite pra esse mesmo fim) e soma os tokens dele."""
    from ..session_status import transcript_for_session
    caminho = transcript_for_session(session_id)
    if caminho is None:
        return SessionTokens(session_id=session_id, available=False)
    return tokens_for_transcript(caminho, session_id=session_id)
