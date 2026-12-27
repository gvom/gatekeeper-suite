"""Modo autônomo e piso por sessão (Rodada 10, Fase 4).

Antes o estado vivia em `gatekeeper_session.json`, um arquivo único com um só `session_id`. Com
duas sessões abertas, quem gravava por último vencia, e a assinatura HMAC da outra deixava de
casar: ligar o autônomo numa sessão desligava na outra, sem aviso.

Agora o estado fica em `gatekeeper_session_auto.json`, um mapa `sid -> {enabled, sig, ts,
floor}`:
* O nome continua na família `gatekeeper_session*`, que o `guard_state` já protege. O agente
  não consegue reescrevê-lo pela sessão.
* `sig` é o mesmo `HMAC(chave, sid)` do formato antigo. A chave fica em
  `gatekeeper_secret.key`, que tem regra de deny no Read.
* As escritas usam lease e escrita atômica, porque agora há dois escritores: o hook e a API da
  Mini App.

Uma sessão sem registro aqui cai no formato antigo (`gatekeeper_session.json`). Por isso a
migração não desliga quem já estava ligado.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Callable, Optional

from .paths import atomic_write_json, config_base_dir, load_json

FILE_NAME = "gatekeeper_session_auto.json"
SECRET_NAME = "gatekeeper_secret.key"
FLOORS = ("balanced", "open")
# `strict` saiu em 2026-11-04 (GATE-20261104-03) e vale como `balanced`: registros, chamadas e
# politicas antigas continuam funcionando.
LEGACY_FLOORS = {"strict": "balanced"}
_MAX_SESSIONS = 200


def store_path() -> str:
    return os.path.join(str(config_base_dir()), FILE_NAME)


def _secret(create: bool) -> Optional[bytes]:
    caminho = os.path.join(str(config_base_dir()), SECRET_NAME)
    try:
        with open(caminho, "rb") as handle:
            chave = handle.read().strip()
        if len(chave) >= 32:
            return chave
    except OSError:
        pass
    if not create:
        return None
    chave = secrets.token_hex(32).encode()
    try:
        fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _secret(create=False)
    with os.fdopen(fd, "wb") as handle:
        handle.write(chave)
    return chave


def sign(session_id: str, *, create: bool = False) -> str:
    chave = _secret(create)
    if chave is None:
        return ""
    return hmac.new(chave, session_id.encode("utf-8"), hashlib.sha256).hexdigest()


def load() -> dict:
    dados = load_json(store_path(), {})
    return dados if isinstance(dados, dict) else {}


def state_for(session_id: str) -> Optional[dict]:
    """Registro desta sessão, ou None quando ela nunca foi gravada aqui (cai no formato antigo)."""
    if not session_id:
        return None
    registro = load().get(session_id)
    return dict(registro) if isinstance(registro, dict) else None


def is_enabled(session_id: str) -> Optional[bool]:
    """True/False quando há registro desta sessão; None quando não há.

    Assinatura inválida conta como desligado, nunca como "sem registro": um
    registro adulterado não pode fazer a leitura cair no formato antigo e herdar o estado dele.
    """
    return enabled_in(state_for(session_id), session_id)


def enabled_in(registro: Optional[dict], session_id: str) -> Optional[bool]:
    """`is_enabled` para um registro já lido."""
    if registro is None or "enabled" not in registro:
        # Sem registro, ou registro só com piso (trocar o piso não pode desligar o autônomo
        # que vem do formato antigo): quem decide é o formato antigo.
        return None
    if not registro.get("enabled"):
        return False
    esperado = sign(session_id)
    if not esperado or not hmac.compare_digest(str(registro.get("sig", "")), esperado):
        return False
    # Liga/desliga, sem prazo (Rodada 11): fica ligado até alguém desligar.
    return True


def _read_or_raise(caminho: str) -> dict:
    """Conteúdo do arquivo; vazio só quando ele não existe. "Não consegui ler" não é "sem registro"."""
    for tentativa in range(3):
        try:
            with open(caminho, encoding="utf-8") as handle:
                dados = json.load(handle)
            break
        except FileNotFoundError:
            return {}
        except OSError:
            # No Windows, a leitura pode cair no instante em que outro processo troca o arquivo.
            if tentativa == 2:
                raise
            time.sleep(0.02)
    if not isinstance(dados, dict):
        raise ValueError(f"unexpected content: {os.path.basename(caminho)}")
    return dados


def read_state(session_id: str) -> Optional[dict]:
    """Como `state_for`, mas levanta quando o arquivo existe e não pode ser lido."""
    registro = _read_or_raise(store_path()).get(session_id) if session_id else None
    if registro is not None and not isinstance(registro, dict):
        raise ValueError("invalid session record")
    return registro


def legacy_record(session_id: str) -> dict:
    """Registro mais recente desta sessão no formato antigo, ou vazio. Levanta se não puder ler.

    São dois arquivos, como em `_load_session` do guarda: o da sessão e o da última que gravou.
    """
    base = str(config_base_dir())
    nome = hashlib.sha256(str(session_id).encode("utf-8", "replace")).hexdigest()[:32]
    lidos = [_read_or_raise(caminho) for caminho in (
        os.path.join(base, "gatekeeper-suite", "session-actions", nome + ".json"),
        os.path.join(base, "gatekeeper_session.json"))]
    return max((d for d in lidos if d.get("session_id") == session_id),
               key=lambda d: float(d.get("ts") or 0), default={})


def legacy_valid(session_id: str, registro: dict) -> bool:
    """Autônomo ligado no formato antigo, com a assinatura desta sessão."""
    auto = registro.get("autonomous")
    if not session_id or not isinstance(auto, dict) or not auto.get("enabled"):
        return False
    esperado = sign(session_id)
    return bool(esperado) and hmac.compare_digest(str(auto.get("sig", "")), esperado)


def normalize_floor(floor: object) -> Optional[str]:
    """Piso valido, com `strict` legado mapeado para `balanced`; None se desconhecido."""
    piso = LEGACY_FLOORS.get(str(floor or ""), str(floor or ""))
    return piso if piso in FLOORS else None


def floor_for(session_id: str) -> Optional[str]:
    registro = state_for(session_id)
    return normalize_floor((registro or {}).get("floor"))


def _lease():
    from .locks import FileLease
    from pathlib import Path
    return FileLease("session-auto", directory=Path(str(config_base_dir())), stale_after=10.0)


def update(session_id: str, mutate: Callable[[dict], dict], *, lease_timeout: float = 5.0) -> dict:
    """Aplica `mutate(registro_atual) -> registro_novo` sob o lease e grava de forma atômica."""
    if not session_id or session_id in (".", "..") or "/" in session_id or "\\" in session_id:
        raise ValueError("session_id invalido")
    lease = _lease()
    if not lease.acquire(timeout=lease_timeout):
        raise TimeoutError("outra gravacao do estado autonomo em andamento")
    try:
        dados = load()
        novo = dict(mutate(dict(dados.get(session_id) or {})))
        novo["updatedAt"] = time.time()
        dados[session_id] = novo
        if len(dados) > _MAX_SESSIONS:
            mais_velhos = sorted(dados, key=lambda k: float((dados[k] or {}).get("updatedAt") or 0))
            for chave in mais_velhos[: len(dados) - _MAX_SESSIONS]:
                dados.pop(chave, None)
        atomic_write_json(store_path(), dados, mode=0o600)
        return novo
    finally:
        lease.release()


def set_enabled(session_id: str, enabled: bool, *, floor: Optional[str] = None) -> dict:
    def aplicar(registro: dict) -> dict:
        if enabled:
            registro.update(enabled=True, sig=sign(session_id, create=True), ts=time.time())
        else:
            registro.update(enabled=False, sig="", ts=time.time())
        if normalize_floor(floor):
            registro["floor"] = normalize_floor(floor)
        return registro
    return update(session_id, aplicar)


def set_floor(session_id: str, floor: str) -> dict:
    if not normalize_floor(floor):
        raise ValueError(f"piso invalido: {floor}")
    floor = normalize_floor(floor)

    def aplicar(registro: dict) -> dict:
        registro["floor"] = floor
        return registro
    return update(session_id, aplicar)
