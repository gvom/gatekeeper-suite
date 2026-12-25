"""Despacho único de toda chamada à Bot API — o lugar onde o modo escolhe o caminho.

Um chamador da suite não sabe se fala com o Telegram direto ou através do broker. Ele chama
`telegram_api(...)` e recebe o mesmo dict nos dois casos. É o que permite que `governor/remote.py`,
`plan_review/telegram.py` e o guardião continuem escritos como estão enquanto o modo muda por baixo.

## O que muda entre os modos

No **legado**, a chamada vai direto para `telegram_direct`. É o comportamento de sempre.

No **híbrido**, vai para o broker, que é o único processo autorizado a chamar `getUpdates` — dois
`getUpdates` no mesmo token devolvem `409`. Para os demais métodos o broker apenas encaminha; para
`getUpdates` ele devolve uma visão virtualizada do buffer, no formato do Telegram, avançando só o
cursor **deste** consumidor. Daí `getUpdates` levar o consumidor corrente junto: é o que impede que
o primeiro fluxo a ler consuma o update de todos os outros.

O consumidor é acrescentado aqui e **não** vai para a Bot API real. Ele é um campo do protocolo
local; mandá-lo ao Telegram seria enviar um parâmetro que a API não conhece.

## A assinatura de três argumentos é contrato

`_tg_api` é resolvida por `getattr` em `governor/remote.py` e chamada com três posicionais, e há
dublês de teste com exatamente essa forma. `wall_clock` e `token` são keyword-only por isso: um
parâmetro posicional novo quebraria todos eles de uma vez.

## Remoção

Tirar o híbrido é apagar **este arquivo inteiro**: sem o ramo do broker ele vira um repasse de uma
linha para `direct_telegram_api`, e os chamadores passam a importar o direto. O procedimento
completo está no docstring de `__init__.py`, e há teste que falha quando ele envelhece.

O import de `broker_client` é tardio de propósito — no topo, este módulo passaria a exigir o pacote
do broker para funcionar no legado, e uma instalação legada nunca teve aquele arquivo copiado.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..notifications import quiet_now
from .consumer import current_consumer
from .mode import needs_broker
from .telegram_direct import (
    TG_BENIGN,
    TG_CONFLICT,
    TG_OK,
    TG_RETRY,
    TG_TERMINAL,
    TG_UNKNOWN,
    classify_telegram_response,
    direct_telegram_api,
)

__all__ = [
    "RemoteTransportUnavailable",
    "TG_BENIGN",
    "TG_CONFLICT",
    "TG_OK",
    "TG_RETRY",
    "TG_TERMINAL",
    "TG_UNKNOWN",
    "classify_telegram_response",
    "telegram_api",
]

# Métodos cuja resposta o broker constrói em vez de encaminhar.
_VIRTUALIZADOS = ("getUpdates",)


class RemoteTransportUnavailable(RuntimeError):
    """O modo pede o broker e ele não está disponível.

    Erro tipado, e não `ask` silencioso, porque quem decide o que fazer com um híbrido degradado é
    a política de degradação — e ela vive no chamador, que sabe se está no meio de uma permissão
    (onde delegar ao terminal é correto) ou de uma inicialização (onde falhar alto é correto).

    **Nunca** cai para o transporte direto. Começar a pescar o Telegram enquanto o broker ainda
    pode deter o token é como se produzem dois `getUpdates` no mesmo token.
    """


def telegram_api(method: str, params: dict, timeout: int, *,
                 wall_clock: Optional[float] = None,
                 token: str) -> Dict[str, Any]:
    """Chama `method` na Bot API pelo caminho que o modo corrente determina.

    Devolve sempre um dict, com o mesmo formato do Telegram nos dois modos. Falha de transporte
    levanta; erro HTTP vem no dict. Ver `telegram_direct` para o contrato completo.
    """
    if method == "sendMessage" and "disable_notification" not in params and quiet_now():
        params = {**params, "disable_notification": True}
    if not needs_broker():
        return direct_telegram_api(method, params, timeout,
                                   wall_clock=wall_clock, token=token)

    try:
        from .broker_client import BrokerClient, BrokerUnavailable
        from .broker_protocol import TelegramUnreachable
    except ImportError as e:
        # So o modulo do broker AUSENTE vira "nao instalado". Um `ImportError` de dentro dele —
        # dependencia faltando, arquivo corrompido — e outra coisa, e a politica de degradacao
        # precisa distinguir instalacao legada de broker quebrado para poder decidir.
        if getattr(e, "name", "") not in ("suite_core.remote.broker_client", "broker_client"):
            raise
        raise RemoteTransportUnavailable(
            "modo hibrido ativo mas o cliente do broker nao esta instalado") from e

    payload = dict(params)
    if method in _VIRTUALIZADOS:
        # Campo do protocolo local. Não existe na Bot API e nunca chega nela: para `getUpdates` o
        # broker responde do próprio buffer.
        payload["_consumer"] = current_consumer()
    try:
        return BrokerClient().bot_api(method, payload, timeout, wall_clock=wall_clock)
    except TelegramUnreachable as e:
        raise RemoteTransportUnavailable("o computador não consegue falar com o Telegram") from e
    except BrokerUnavailable as e:
        # Broker instalado mas fora do ar e a MESMA situacao para o chamador que broker nao
        # instalado: o modo pede broker e nao ha broker. A mensagem vem do client (metadado,
        # nunca segredo) e a politica de degradacao decide — sem fallback direto, nunca.
        raise RemoteTransportUnavailable(str(e)) from e
