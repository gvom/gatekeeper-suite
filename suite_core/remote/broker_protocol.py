"""Contrato entre o broker e os seus clientes — versão, endpoints, limites e erros tipados.

Este módulo é declaração pura: nada aqui abre socket, lê arquivo ou fala com o Telegram. O que o
servidor aceita e o que o cliente pode pedir vem DAQUI, dos dois lados, para que uma divergência
apareça como erro de versão no primeiro request — e não como um cursor silenciosamente ignorado.

Decisões que vêm do plano aprovado (ETAPA-B-20260814-01), e não podem ser "escolhidas" na
implementação:

- `getUpdates` tem UMA porta. `BOT_API_METHODS` não o inclui: quem quer updates chama
  `/v1/updates/read`, que exige o identificador de consumidor e aplica o isolamento de cursor. Uma
  regra de isolamento válida numa rota e ausente na outra não protege nada;
- a allowlist de `/v1/bot-api` é a lista dos métodos que a suite REALMENTE usa. Método fora dela é
  recusado — ter o Bearer local não pode ser suficiente para chamar a Bot API inteira;
- os endpoints do desenho antigo (channel/permission/context) **não existem**. Serviam ao relay via
  channel, que a política da organização matou (medido 2026-08-13).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .consumer import is_valid_consumer

# Conferida pelo cliente no /v1/health autenticado e em cada resposta. Bump SEMPRE que a forma de
# um request/response mudar: cliente velho contra servidor novo tem de falhar alto, nunca
# interpretar errado.
PROTOCOL_VERSION = 1

ENDPOINT_HEALTH = "/v1/health"
ENDPOINT_BOT_API = "/v1/bot-api"
ENDPOINT_UPDATES_READ = "/v1/updates/read"
ENDPOINT_SHUTDOWN = "/v1/shutdown"

# Só o que a suite usa hoje, levantado dos call sites reais (gatekeeper, governor, plan review,
# config-trigger, remote_health). `getUpdates` fica FORA de propósito — ver o docstring do módulo.
BOT_API_METHODS = frozenset({
    "sendMessage",
    "editMessageText",
    "editMessageReplyMarkup",
    "answerCallbackQuery",
    "deleteMessage",
    "setMyCommands",
    # Arco C (Mini App): Menu Button apontando para a pagina estatica. `answerWebAppQuery` NAO
    # entra — a resposta da Mini App vai pela API propria, nunca "em nome do usuario".
    "setChatMenuButton",
})

# Tetos de sanidade do /v1/updates/read. O long-poll de verdade continua sendo o do broker contra
# o Telegram; o cliente espera no máximo isto por chamada, e volta.
READ_LIMIT_MAX = 100
READ_TIMEOUT_MAX_S = 30.0

# Tipos de update que um consumidor pode filtrar NA LEITURA. O broker pesca a união (omite
# `allowed_updates` na Bot API): confirmar offset no Telegram apaga inclusive o que o filtro
# escondeu, então filtrar na pesca faria o cursor de um consumidor apagar as mensagens de outro.
KNOWN_UPDATE_KINDS = frozenset({"message", "callback_query"})

_ANONYMOUS_PREFIX = "anonymous"


class BrokerProtocolError(Exception):
    """Base dos erros tipados do protocolo. `code` viaja no corpo HTTP e volta como classe."""

    code = "protocol_error"


class ConsumerRejected(BrokerProtocolError):
    """Rótulo de consumidor ausente, fora da forma, ou o default `anonymous:<pid>`.

    O anônimo é recusado porque no daemon do governor três fluxos dividem o processo: o default
    viraria um cursor COMPARTILHADO entre eles, e o sintoma ("o botão não responde") aparece longe
    da causa. Quem lê updates se identifica.
    """

    code = "consumer_rejected"


class CursorGap(BrokerProtocolError):
    """O cursor pedido já saiu do buffer. Lista vazia aqui seria mentira — o chamador precisa
    saber que PERDEU updates, não que não havia nenhum. `resume_from` diz de onde dá para
    continuar; sem ele o cliente adivinharia."""

    code = "cursor_gap"

    def __init__(self, message: str = "", resume_from: Optional[int] = None) -> None:
        super().__init__(message)
        self.resume_from = resume_from


class MethodNotAllowed(BrokerProtocolError):
    """Método da Bot API fora da allowlist — inclusive `getUpdates`, que tem porta própria."""

    code = "method_not_allowed"


class TelegramUnreachable(BrokerProtocolError):
    """O broker esta de pe, mas o computador nao fala com o Telegram: responda no terminal."""

    code = "telegram_unreachable"


class ProtocolVersionMismatch(BrokerProtocolError):
    """Cliente e servidor discordam de PROTOCOL_VERSION. Falhar alto é o objetivo."""

    code = "protocol_version_mismatch"


_ERRORS_BY_CODE = {
    cls.code: cls
    for cls in (BrokerProtocolError, ConsumerRejected, CursorGap,
                MethodNotAllowed, TelegramUnreachable, ProtocolVersionMismatch)
}


def error_from_code(code: str, message: str = "",
                    *, resume_from: Optional[int] = None) -> BrokerProtocolError:
    """Reconstrói o erro tipado do outro lado do HTTP. Código desconhecido vira a base.

    `resume_from` tem de sobreviver à reconstrução: o cliente que recebe um `CursorGap` sem a
    posição de retomada retentaria com o offset antigo e entraria em laço na mesma lacuna."""
    cls = _ERRORS_BY_CODE.get(str(code or ""), BrokerProtocolError)
    erro = cls(message or code)
    if isinstance(resume_from, int):
        erro.resume_from = resume_from
    return erro


def validate_consumer_label(label: object) -> str:
    """Rótulo válido e NÃO-anônimo, ou `ConsumerRejected`.

    A validação de forma é a de `consumer.py` (a mesma dos dois lados); a recusa do anônimo é
    regra do broker, não do rótulo — no legado o default é inofensivo porque não há cursor.
    """
    texto = str(label or "").strip()
    if not is_valid_consumer(texto):
        # NUNCA ecoar o valor recusado: rotulo fora da forma e exatamente a classe de valor com
        # mais chance de ser um segredo colado por engano — o bug medido em `consumer.py`. So
        # metadado irreversivel; o Bearer do broker tem 43 caracteres e um eco truncado em 40
        # devolveria quase o segredo inteiro para o corpo HTTP e para o log.
        raise ConsumerRejected(f"rotulo de consumidor invalido (tamanho={len(texto)})")
    if texto.split(":", 1)[0] == _ANONYMOUS_PREFIX:
        raise ConsumerRejected("consumidor anonimo nao le updates: identifique o fluxo")
    return texto


def validate_bot_api_method(method: object) -> str:
    """Método permitido em `/v1/bot-api`, ou `MethodNotAllowed`."""
    nome = str(method or "").strip()
    if nome == "getUpdates":
        raise MethodNotAllowed("getUpdates tem porta propria: use /v1/updates/read")
    if nome not in BOT_API_METHODS:
        # Sem eco do valor, pelo mesmo motivo de `validate_consumer_label`.
        raise MethodNotAllowed(f"metodo fora da allowlist (tamanho={len(nome)})")
    return nome


def validate_allowed_updates(kinds: object) -> Tuple[str, ...]:
    """Filtro de leitura normalizado. Vazio ou None = todos os tipos conhecidos."""
    if not kinds:
        return tuple(sorted(KNOWN_UPDATE_KINDS))
    if not isinstance(kinds, (list, tuple, set, frozenset)):
        # `for` num int/bool viraria TypeError cru — e a promessa do modulo e erro tipado sempre.
        raise BrokerProtocolError(
            f"allowed_updates nao e lista (tipo={type(kinds).__name__})")
    resultado = []
    for kind in kinds:
        nome = str(kind or "").strip()
        if nome not in KNOWN_UPDATE_KINDS:
            raise BrokerProtocolError(f"tipo de update desconhecido (tamanho={len(nome)})")
        resultado.append(nome)
    return tuple(sorted(set(resultado)))


@dataclass(frozen=True)
class UpdatesReadRequest:
    """Pedido de leitura de updates: quem lê, de onde, o quê, e por quanto tempo espera."""

    consumer: str
    offset: int = 0
    timeout_s: float = 0.0
    limit: int = READ_LIMIT_MAX
    allowed_updates: Tuple[str, ...] = field(default_factory=tuple)
    protocol_version: int = PROTOCOL_VERSION

    @classmethod
    def from_dict(cls, dados: object) -> "UpdatesReadRequest":
        if not isinstance(dados, dict):
            raise BrokerProtocolError("corpo do read nao e um objeto")
        try:
            versao = int(dados.get("protocol_version") or 0)
        except (TypeError, ValueError):
            # Inclui o teto de digitos do int() do CPython: um corpo com 10k digitos nao pode
            # derrubar a validacao com excecao crua.
            raise BrokerProtocolError("protocol_version nao e inteiro")
        if versao != PROTOCOL_VERSION:
            raise ProtocolVersionMismatch(
                f"cliente v{versao}, servidor v{PROTOCOL_VERSION}")
        try:
            offset = max(0, int(dados.get("offset") or 0))
        except (TypeError, ValueError):
            raise BrokerProtocolError("offset nao e inteiro")
        try:
            timeout_s = min(READ_TIMEOUT_MAX_S, max(0.0, float(dados.get("timeout_s") or 0)))
        except (TypeError, ValueError):
            raise BrokerProtocolError("timeout_s nao e numero")
        try:
            limit = min(READ_LIMIT_MAX, max(1, int(dados.get("limit") or READ_LIMIT_MAX)))
        except (TypeError, ValueError):
            raise BrokerProtocolError("limit nao e inteiro")
        return cls(
            consumer=validate_consumer_label(dados.get("consumer")),
            offset=offset,
            timeout_s=timeout_s,
            limit=limit,
            allowed_updates=validate_allowed_updates(dados.get("allowed_updates")),
            protocol_version=versao,
        )

    def to_dict(self) -> dict:
        return {
            "consumer": self.consumer,
            "offset": self.offset,
            "timeout_s": self.timeout_s,
            "limit": self.limit,
            "allowed_updates": list(self.allowed_updates),
            "protocol_version": self.protocol_version,
        }


@dataclass(frozen=True)
class UpdatesReadResponse:
    """Resposta da leitura, no formato que os call sites já entendem (`ok`/`result`)."""

    updates: Tuple[dict, ...]
    next_offset: int
    protocol_version: int = PROTOCOL_VERSION

    def to_dict(self) -> dict:
        return {
            "ok": True,
            "result": list(self.updates),
            "next_offset": self.next_offset,
            "protocol_version": self.protocol_version,
        }


def error_payload(error: BrokerProtocolError) -> dict:
    """Corpo HTTP de um erro tipado. Sem traceback, sem token, sem corpo bruto de terceiros.

    `resume_from` acompanha o `CursorGap`: sem ele o cliente saberia que perdeu, mas não de onde
    dá para continuar — e adivinharia."""
    corpo = {
        "ok": False,
        "error_code": error.code,
        "description": str(error)[:300],
        "protocol_version": PROTOCOL_VERSION,
    }
    retomada = getattr(error, "resume_from", None)
    if isinstance(retomada, int):
        corpo["resume_from"] = retomada
    return corpo
