"""Cliente do broker: `urllib.request`, retries curtos, erros tipados, e NUNCA inicia o broker.

Hooks são efêmeros e não podem pagar partida de processo (plano, Fase 3): quem garante broker de
pé é `ensure_broker` no ciclo do daemon do governor. Aqui, broker fora do ar é `BrokerUnavailable`
— o chamador aplica `GATEKEEPER_HYBRID_DEGRADED_POLICY`, nunca cai para o transporte direto (o
token tem um consumidor só; fallback automático recriaria o 409).

O client valida o metadado antes de gastar rede: arquivo de porta ausente/ilegível, versão de
protocolo diferente ou PID morto são todos `BrokerUnavailable` com o motivo — e o segredo lido do
arquivo nunca aparece em erro nem em log.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import replace
from typing import Optional, Tuple

from ..locks import pid_alive, pid_reused
from ..paths import load_json, suite_dir
from .broker_protocol import (
    ENDPOINT_BOT_API,
    ENDPOINT_HEALTH,
    ENDPOINT_SHUTDOWN,
    ENDPOINT_UPDATES_READ,
    PROTOCOL_VERSION,
    BrokerProtocolError,
    CursorGap,
    UpdatesReadRequest,
    error_from_code,
)
from .broker_server import PORT_FILE, SECRET_FILE

_RETRIES = 2
_RETRY_GAP_S = 0.1


class BrokerUnavailable(Exception):
    """Broker fora do ar, metadado ilegível, versão errada ou PID morto. Sem fallback direto."""


def _metadata(base_dir=None) -> Tuple[int, str]:
    base = base_dir or suite_dir()
    dados = load_json(base / PORT_FILE, None)
    if not isinstance(dados, dict):
        raise BrokerUnavailable("sem arquivo de porta: o broker nao esta anunciado")
    try:
        porta = int(dados.get("port") or 0)
        pid = int(dados.get("pid") or 0)
        versao = int(dados.get("protocol_version") or 0)
    except (TypeError, ValueError):
        raise BrokerUnavailable("arquivo de porta ilegivel")
    if versao != PROTOCOL_VERSION:
        raise BrokerUnavailable(f"protocolo v{versao} != v{PROTOCOL_VERSION} deste client")
    if porta <= 0 or not pid_alive(pid) or pid_reused(pid, base / PORT_FILE):
        raise BrokerUnavailable("o processo anunciado no arquivo de porta nao esta vivo")
    try:
        segredo = (base / SECRET_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        raise BrokerUnavailable("sem arquivo de segredo")
    if not segredo:
        raise BrokerUnavailable("segredo vazio")
    return porta, segredo


class BrokerClient:
    def __init__(self, base_dir=None, *, sleep=None) -> None:
        self._base = base_dir or suite_dir()
        import time
        self._sleep = sleep or time.sleep

    def _post(self, endpoint: str, corpo: dict, *, timeout: float) -> dict:
        porta, segredo = _metadata(self._base)
        dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{porta}{endpoint}", data=dados, method="POST",
            headers={"Content-Type": "application/json; charset=utf-8",
                     "Authorization": f"Bearer {segredo}"})
        ultimo: Optional[Exception] = None
        for tentativa in range(_RETRIES):
            try:
                with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
                    return json.loads(resposta.read().decode("utf-8"))
            except urllib.error.HTTPError as erro:
                # Status != 2xx com corpo tipado do protocolo: reconstruir, nao mascarar.
                try:
                    payload = json.loads(erro.read().decode("utf-8"))
                except (OSError, ValueError):
                    payload = {}
                codigo = str(payload.get("error_code") or "")
                if codigo:
                    raise error_from_code(
                        codigo, str(payload.get("description") or ""),
                        resume_from=payload.get("resume_from")
                        if isinstance(payload.get("resume_from"), int) else None)
                raise BrokerUnavailable(f"resposta HTTP {erro.code} sem corpo tipado")
            except (urllib.error.URLError, OSError, ValueError) as erro:
                ultimo = erro
                if tentativa < _RETRIES - 1:
                    self._sleep(_RETRY_GAP_S)
        raise BrokerUnavailable(
            f"broker inalcancavel ({type(ultimo).__name__ if ultimo else 'sem detalhe'})")

    # ── API ──────────────────────────────────────────────────────────────────

    def health(self, *, timeout: float = 3.0) -> bool:
        try:
            porta, _segredo = _metadata(self._base)
        except BrokerUnavailable:
            return False
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{porta}{ENDPOINT_HEALTH}", timeout=timeout) as resposta:
                corpo = json.loads(resposta.read().decode("utf-8"))
                return bool(isinstance(corpo, dict) and corpo.get("ok"))
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def bot_api(self, method: str, params: dict, timeout: int, *,
                wall_clock=None) -> dict:
        """A cara do `telegram_api` (contrato do transporte da Etapa A): sempre dict, mesmos
        três posicionais, `wall_clock` keyword-only como teto de parede. Erros tipados do
        protocolo propagam; broker fora do ar é `BrokerUnavailable`.

        `getUpdates` é VIRTUALIZADO aqui: a porta HTTP genérica o recusa (uma porta só), então o
        client o roteia para `/v1/updates/read` com o `_consumer` que o transporte embutiu — e a
        resposta volta na forma do Telegram (`ok`/`result`), que é o que os call sites já leem.
        """
        params = dict(params or {})
        teto = float(timeout)
        if wall_clock is not None:
            try:
                teto = min(teto, max(1.0, float(wall_clock)))
            except (TypeError, ValueError):
                pass
        if method == "getUpdates":
            consumidor = str(params.pop("_consumer", "") or "")
            try:
                espera = min(teto, max(0.0, float(params.get("timeout") or 0)))
            except (TypeError, ValueError):
                espera = 0.0
            return self.updates_read(
                consumidor,
                offset=params.get("offset") or 0,
                allowed_updates=params.get("allowed_updates"),
                timeout_s=espera,
                limit=params.get("limit") or 100)
        return self._post(ENDPOINT_BOT_API, {
            "method": method, "params": params, "timeout": int(timeout),
        }, timeout=max(5.0, teto + 5.0))

    def updates_read(self, consumer: str, *, offset: int = 0,
                     allowed_updates=None, timeout_s: float = 0.0,
                     limit: int = 100) -> dict:
        pedido = UpdatesReadRequest(
            consumer=consumer, offset=int(offset or 0), timeout_s=float(timeout_s or 0.0),
            limit=int(limit), allowed_updates=tuple(allowed_updates or ()))
        try:
            return self._post(ENDPOINT_UPDATES_READ, pedido.to_dict(),
                              timeout=pedido.timeout_s + 10.0)
        except CursorGap as erro:
            if erro.resume_from is None or erro.resume_from <= pedido.offset:
                raise
            # A posicao pedida ja saiu do buffer: quem repete o mesmo offset nunca mais le nada.
            return self._post(ENDPOINT_UPDATES_READ, replace(pedido, offset=erro.resume_from).to_dict(),
                              timeout=pedido.timeout_s + 10.0)

    def shutdown(self, *, timeout: float = 5.0) -> bool:
        try:
            corpo = self._post(ENDPOINT_SHUTDOWN, {}, timeout=timeout)
        except BrokerProtocolError:
            return False
        return bool(corpo.get("ok"))
