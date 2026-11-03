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


# Rodada 11: o transcript so cresce (append). A API da Mini App e um processo longo e o dashboard
# chama isto a cada 5s; reler 52MB custava 446ms por chamada. O cache guarda, por arquivo, o
# offset ja somado e a soma — so o trecho novo e lido. Arquivo menor que o offset = recomeca.
_CACHE: dict = {}
_LIDOS = {"bytes": 0}


def reset_cache() -> None:
    _CACHE.clear()
    _LIDOS["bytes"] = 0


def bytes_read() -> int:
    """Total de bytes lidos do disco por este modulo (medicao e teste)."""
    return _LIDOS["bytes"]


def _somar_linhas(bloco: bytes, acc: dict) -> None:
    for bruta in bloco.split(b"\n"):
        if b'"type":"assistant"' not in bruta and b'"type": "assistant"' not in bruta:
            # Filtro barato antes do parse, mesmo truque de plan_review/transcript.py.
            continue
        try:
            registro = json.loads(bruta.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if isinstance(registro, dict) and registro.get("type") == "assistant":
            _soma_usage(registro, acc)


def _acc_incremental(alvo: Path) -> dict:
    chave = str(alvo.resolve())
    tamanho = alvo.stat().st_size
    estado = _CACHE.get(chave)
    if estado is None or tamanho < estado["offset"]:
        estado = {"offset": 0, "acc": {}}
    if tamanho > estado["offset"]:
        with open(alvo, "rb") as handle:
            handle.seek(estado["offset"])
            novo = handle.read(tamanho - estado["offset"])
        _LIDOS["bytes"] += len(novo)
        fim = novo.rfind(b"\n")
        if fim >= 0:
            # So linhas completas; a ultima, ainda sendo escrita, fica para a proxima leitura.
            acc = dict(estado["acc"])
            _somar_linhas(novo[:fim], acc)
            estado = {"offset": estado["offset"] + fim + 1, "acc": acc}
    _CACHE[chave] = estado
    return estado["acc"]


def tokens_for_transcript(transcript_path, *, session_id: str = "") -> SessionTokens:
    """Soma `usage` de TODA linha `assistant` do arquivo — lendo do disco só o trecho novo."""
    alvo = Path(str(transcript_path or ""))
    if not alvo.is_file():
        return SessionTokens(session_id=session_id, available=False)
    try:
        acc = _acc_incremental(alvo)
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
