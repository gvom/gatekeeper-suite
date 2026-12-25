"""Estados do ciclo de revisão de plano: 11 estados, tabela explícita, transição atômica.

Dois pontos que a tabela existe para impor, e não para lembrar:

  * **`APPROVED` não autoriza.** Entre aprovar e autorizar há um degrau — `EXECUTION_AUTHORIZED` —
    e ele existe porque é ali que o hash do plano apresentado é conferido contra o hash atual. Uma
    aresta direta de `REVIEWING` para `EXECUTION_AUTHORIZED` apagaria essa conferência;
  * **`CANCELLED` é terminal.** O ciclo é identificado por `session_id + prompt_id`, então um plano
    novo do mesmo pedido cairia no mesmo ciclo. Se `CANCELLED` tivesse saída, a sua negativa
    seria revivida por reenvio — o que §10 proíbe em "não ignore uma negativa anterior".

`is_live()` erra deliberadamente para o lado restritivo: estado que não sei ler conta como ciclo
vivo, porque a alternativa é liberar mutação com base em desconhecimento.
"""
from __future__ import annotations

from typing import Callable, Dict, FrozenSet, Optional

IDLE = "IDLE"
PLAN_CAPTURED = "PLAN_CAPTURED"
WAITING_USER = "WAITING_USER"
REVIEWING = "REVIEWING"
ARBITRATING = "ARBITRATING"
CHANGES_REQUIRED = "CHANGES_REQUIRED"
APPROVED = "APPROVED"
EXECUTION_AUTHORIZED = "EXECUTION_AUTHORIZED"
BLOCKED_INFRA = "BLOCKED_INFRA"
CANCELLED = "CANCELLED"
EXPIRED = "EXPIRED"

ALL_STATES: FrozenSet[str] = frozenset({
    IDLE, PLAN_CAPTURED, WAITING_USER, REVIEWING, ARBITRATING, CHANGES_REQUIRED,
    APPROVED, EXECUTION_AUTHORIZED, BLOCKED_INFRA, CANCELLED, EXPIRED,
})

# `CANCELLED` não tem saída; `EXPIRED` tem, porque expirar não é decisão sua.
TERMINAL: FrozenSet[str] = frozenset({CANCELLED, EXPIRED})

# Todo estado vivo aceita voltar para `PLAN_CAPTURED`: é o "plano alterado" de §8, e é o que
# invalida a autorização anterior.
_RECAPTURA = frozenset({PLAN_CAPTURED})
_FIM = frozenset({CANCELLED, EXPIRED})

TRANSITIONS: Dict[str, FrozenSet[str]] = {
    IDLE: _RECAPTURA | frozenset({CANCELLED}),
    PLAN_CAPTURED: frozenset({WAITING_USER, REVIEWING, BLOCKED_INFRA}) | _FIM,
    WAITING_USER: frozenset({APPROVED, CHANGES_REQUIRED, REVIEWING, BLOCKED_INFRA})
                  | _RECAPTURA | _FIM,
    # `WAITING_USER` está aqui porque o painel pode ser **consultivo**: quando o piso ou o `gk auto`
    # não lhe dão autoridade para aprovar, ele revisa, relata e devolve a decisão a você. §8 não
    # previu esse caminho porque não previa painel sem autoridade — mas ele existe, e a tabela
    # descreve a máquina que existe.
    REVIEWING: frozenset({APPROVED, CHANGES_REQUIRED, ARBITRATING, BLOCKED_INFRA, WAITING_USER})
               | _RECAPTURA | _FIM,
    ARBITRATING: frozenset({APPROVED, CHANGES_REQUIRED, BLOCKED_INFRA}) | _RECAPTURA | _FIM,
    CHANGES_REQUIRED: _RECAPTURA | _FIM,
    # Única saída que autoriza. Nada de `APPROVED` para `REVIEWING`: revisar de novo é um ciclo
    # novo a partir de uma captura nova, não um passo para trás com aprovação na mão.
    APPROVED: frozenset({EXECUTION_AUTHORIZED, BLOCKED_INFRA}) | _RECAPTURA | _FIM,
    EXECUTION_AUTHORIZED: _RECAPTURA | _FIM,
    # O painel falhou; o dono ainda pode decidir o mesmo plano.
    BLOCKED_INFRA: frozenset({WAITING_USER}) | _RECAPTURA | _FIM,
    CANCELLED: frozenset(),
    EXPIRED: _RECAPTURA,
}


class InvalidTransition(ValueError):
    """Transição fora da tabela. Levanta em vez de gravar estado impossível."""


def can_go(origem: str, destino: str) -> bool:
    if origem not in ALL_STATES or destino not in ALL_STATES:
        return False
    if origem == destino:
        # O gate reavalia a cada chamada; repetir o estado não é transição.
        return True
    return destino in TRANSITIONS.get(origem, frozenset())


def transition(origem: str, destino: str, *,
               recorder: Optional[Callable[[dict], None]] = None) -> str:
    """Aplica a transição, ou levanta. A recusa é registrada antes de subir."""
    if can_go(origem, destino):
        return destino
    if recorder is not None:
        try:
            recorder({"from": origem, "to": destino,
                      "allowed": sorted(TRANSITIONS.get(origem, ()))})
        except Exception:
            # Telemetria que falha não pode esconder a recusa.
            pass
    raise InvalidTransition(f"transicao nao permitida: {origem} -> {destino}")


def authorizes_execution(estado: Optional[str]) -> bool:
    """Só `EXECUTION_AUTHORIZED` autoriza. Qualquer outra coisa, inclusive desconhecida, não."""
    return estado == EXECUTION_AUTHORIZED


def is_live(estado: Optional[str]) -> bool:
    """Existe ciclo em andamento que ainda não autorizou execução?

    É a pergunta do gate de mutação. Estado desconhecido responde **sim**: liberar escrita por não
    entender o estado seria transformar ignorância em permissão.
    """
    if estado is None or estado == "":
        return False
    if estado in (IDLE, EXECUTION_AUTHORIZED) or estado in TERMINAL:
        return False
    return True
