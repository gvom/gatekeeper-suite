"""Validacao do `initData` da Mini App: HMAC-SHA256 com chave derivada do token do bot.

Algoritmo (core.telegram.org/bots/webapps, "Validating data received via the Mini App"):
  secret_key = HMAC_SHA256(key=b"WebAppData", msg=bot_token)
  data_check_string = "\\n".join(f"{k}={v}" for k, v in sorted(pares_sem_hash))
  hash == hex(HMAC_SHA256(key=secret_key, msg=data_check_string))
mais checagem de `auth_date` contra replay. Ordem importa: o HMAC e conferido ANTES de qualquer
parse de `user` — nada nao autenticado e interpretado.

Modulo puro: sem I/O, sem log. A causa da recusa vai em `InitDataInvalid.code` (uma palavra) e
NUNCA na mensagem, porque a mensagem tende a acabar em log.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode

MAX_RAW_BYTES = 8192
_HASH_HEX_LEN = 64


class InitDataInvalid(Exception):
    """`code` em: too_large, dup_key, no_hash, bad_hash, stale, future, no_user."""

    def __init__(self, code: str) -> None:
        super().__init__(f"initData invalido ({code})")
        self.code = code


@dataclass(frozen=True)
class VerifiedInitData:
    user_id: int
    auth_date: int
    start_param: str = ""
    query_id: str = ""


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()


def _data_check_string(pares: List[Tuple[str, str]]) -> str:
    return "\n".join(f"{k}={v}" for k, v in sorted(pares))


def sign_init_data(fields: Dict[str, str], *, bot_token: str) -> str:
    """Monta um initData valido a partir de campos JA serializados (valores como string).

    Existe para testes e ferramentas de diagnostico; o servidor nunca assina nada."""
    pares = [(str(k), str(v)) for k, v in fields.items() if k != "hash"]
    digest = hmac.new(_secret_key(bot_token), _data_check_string(pares).encode("utf-8"),
                      hashlib.sha256).hexdigest()
    return urlencode(pares + [("hash", digest)])


def verify_init_data(raw: str, *, bot_token: str, now: float, max_age_s: float,
                     future_skew_s: float = 60.0) -> VerifiedInitData:
    if raw is None or len(raw.encode("utf-8", "ignore")) > MAX_RAW_BYTES:
        raise InitDataInvalid("too_large")
    try:
        pares = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise InitDataInvalid("no_hash")
    chaves = [k for k, _ in pares]
    if len(chaves) != len(set(chaves)):
        raise InitDataInvalid("dup_key")
    dados = dict(pares)
    recebido = dados.pop("hash", "")
    if len(recebido) != _HASH_HEX_LEN or any(c not in "0123456789abcdef" for c in recebido):
        raise InitDataInvalid("no_hash")
    esperado = hmac.new(_secret_key(bot_token),
                        _data_check_string(list(dados.items())).encode("utf-8"),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, recebido):
        raise InitDataInvalid("bad_hash")
    # Daqui em diante o conteudo e autentico; agora pode ser interpretado.
    try:
        auth_date = int(dados.get("auth_date") or 0)
    except (TypeError, ValueError):
        raise InitDataInvalid("stale")
    if auth_date <= 0 or (float(now) - auth_date) > float(max_age_s):
        raise InitDataInvalid("stale")
    if (auth_date - float(now)) > float(future_skew_s):
        raise InitDataInvalid("future")
    try:
        usuario = json.loads(dados.get("user") or "")
        user_id = int(usuario["id"])
    except (TypeError, ValueError, KeyError, json.JSONDecodeError):
        raise InitDataInvalid("no_user")
    return VerifiedInitData(user_id=user_id, auth_date=auth_date,
                            start_param=str(dados.get("start_param") or ""),
                            query_id=str(dados.get("query_id") or ""))
