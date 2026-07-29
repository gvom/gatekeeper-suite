"""Máquina de estados da execução: 15 estados, transições declaradas, agregação de subagente.

Isto é sobre o **ciclo de vida do trabalho**, não sobre cota. O governor tem a própria máquina em
`governor/state_store.py`, com seis estados e outro dono — fundir as duas conflaria "parei porque
o trabalho acabou" com "parei porque a cota acabou", que é justamente a distinção que o
verificador existe para não perder.

Duas propriedades que uma máquina sem tabela não dá:

  * transição não declarada **levanta** e fica registrada, em vez de gravar um estado impossível
    que só aparece três telas adiante;
  * o estado global de vários agentes é o **pior** deles. Um subagente bloqueado impede a
    conclusão mesmo com o agente principal pronto, e ausência de agente nenhum não é conclusão —
    "ninguém executando" foi exatamente o defeito de origem.
"""
from __future__ import annotations

from typing import Callable, Dict, FrozenSet, Iterable, Optional

PLANNED = "PLANNED"
RUNNING = "RUNNING"
WAITING_TOOL = "WAITING_TOOL"
WAITING_SUBAGENT = "WAITING_SUBAGENT"
WAITING_USER = "WAITING_USER"
PAUSING = "PAUSING"
PAUSED_BY_GOVERNOR = "PAUSED_BY_GOVERNOR"
RESUMING = "RESUMING"
VERIFYING_COMPLETION = "VERIFYING_COMPLETION"
PENDING_AUTOMATIC_WORK = "PENDING_AUTOMATIC_WORK"
WAITING_SUGGESTION_DECISION = "WAITING_SUGGESTION_DECISION"
BLOCKED = "BLOCKED"
FAILED = "FAILED"
COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
COMPLETED = "COMPLETED"

ALL_STATES: FrozenSet[str] = frozenset({
    PLANNED, RUNNING, WAITING_TOOL, WAITING_SUBAGENT, WAITING_USER, PAUSING,
    PAUSED_BY_GOVERNOR, RESUMING, VERIFYING_COMPLETION, PENDING_AUTOMATIC_WORK,
    WAITING_SUGGESTION_DECISION, BLOCKED, FAILED, COMPLETED_WITH_WARNINGS, COMPLETED,
})

# Estados de espera: o trabalho não avançou, mas também não parou por definitivo.
_ESPERA = frozenset({WAITING_TOOL, WAITING_SUBAGENT, WAITING_USER})
# A pausa pode acontecer a qualquer momento — inclusive no meio da verificação, que é uma corrida
# real e não hipotética.
_PAUSAVEL = frozenset({RUNNING, VERIFYING_COMPLETION, PENDING_AUTOMATIC_WORK}) | _ESPERA

TRANSITIONS: Dict[str, FrozenSet[str]] = {
    PLANNED: frozenset({RUNNING, PAUSING, FAILED, BLOCKED}),
    RUNNING: frozenset(_ESPERA | {PAUSING, VERIFYING_COMPLETION, BLOCKED, FAILED}),
    WAITING_TOOL: frozenset({RUNNING, PAUSING, VERIFYING_COMPLETION, BLOCKED, FAILED}),
    WAITING_SUBAGENT: frozenset({RUNNING, PAUSING, VERIFYING_COMPLETION, BLOCKED, FAILED}),
    WAITING_USER: frozenset({RUNNING, PAUSING, VERIFYING_COMPLETION, BLOCKED, FAILED}),
    PAUSING: frozenset({PAUSED_BY_GOVERNOR, RUNNING, FAILED}),
    PAUSED_BY_GOVERNOR: frozenset({RESUMING, FAILED}),
    RESUMING: frozenset({RUNNING, PAUSING, BLOCKED, FAILED}),
    VERIFYING_COMPLETION: frozenset({
        PENDING_AUTOMATIC_WORK, WAITING_SUGGESTION_DECISION, COMPLETED,
        COMPLETED_WITH_WARNINGS, BLOCKED, FAILED, PAUSING} | _ESPERA),
    PENDING_AUTOMATIC_WORK: frozenset({RUNNING, PAUSING, VERIFYING_COMPLETION, BLOCKED, FAILED}),
    # Sugestão aguardando decisão não prende a execução: o trabalho autorizado fecha por conta
    # dele, e a decisão sobre o que está fora do escopo segue em paralelo.
    WAITING_SUGGESTION_DECISION: frozenset({
        COMPLETED, COMPLETED_WITH_WARNINGS, RUNNING, BLOCKED, FAILED}),
    # Bloqueado é recuperável: você resolve e a execução volta a andar. O que ele não faz é ir
    # direto para concluído — isso exigiria uma verificação nova.
    BLOCKED: frozenset({RUNNING, VERIFYING_COMPLETION, PAUSING, FAILED}),
    FAILED: frozenset(),
    COMPLETED_WITH_WARNINGS: frozenset(),
    COMPLETED: frozenset(),
}

# Severidade para a agregação: maior vence. `FAILED` no topo porque falha de um agente é falha da
# execução, e desconhecido cai aqui também — estado que não sei ler nunca vira conclusão.
_SEVERITY: Dict[str, int] = {
    COMPLETED: 0,
    COMPLETED_WITH_WARNINGS: 1,
    WAITING_SUGGESTION_DECISION: 2,
    PLANNED: 3,
    RUNNING: 4,
    RESUMING: 5,
    WAITING_TOOL: 6,
    WAITING_SUBAGENT: 7,
    WAITING_USER: 8,
    VERIFYING_COMPLETION: 9,
    PENDING_AUTOMATIC_WORK: 10,
    PAUSING: 11,
    PAUSED_BY_GOVERNOR: 12,
    BLOCKED: 13,
    FAILED: 14,
}


class InvalidTransition(ValueError):
    """Transição fora da tabela. Levanta em vez de gravar estado impossível."""


def can_go(origem: str, destino: str) -> bool:
    if origem not in ALL_STATES or destino not in ALL_STATES:
        return False
    if origem == destino:
        # O monitor reavalia a cada ciclo; repetir o mesmo estado não é transição.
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


def path_to(origem: str, destino: str) -> list:
    """Menor sequência de transições declaradas de `origem` a `destino`, ou lista vazia.

    Existe porque um observador — o verificador, ao fim do turno — vê o **resultado** e não cada
    degrau. Ele observa "pausado pelo governor" sem ter visto `PAUSING`, e a alternativa seria
    afrouxar a tabela com uma aresta direta que apagaria o degrau intermediário para todo mundo.
    Preencher o caminho mantém a tabela estrita e o registro fiel.
    """
    if origem == destino:
        return []
    if origem not in ALL_STATES or destino not in ALL_STATES:
        return []
    fila = [(origem, [])]
    vistos = {origem}
    while fila:
        atual, caminho = fila.pop(0)
        for seguinte in sorted(TRANSITIONS.get(atual, ())):
            if seguinte in vistos:
                continue
            adiante = caminho + [seguinte]
            if seguinte == destino:
                return adiante
            vistos.add(seguinte)
            fila.append((seguinte, adiante))
    return []


def aggregate(states: Iterable[str]) -> str:
    """Estado global de vários agentes: o pior deles.

    Sem agente nenhum o resultado é `VERIFYING_COMPLETION`, nunca `COMPLETED`: "ninguém está
    executando" é o começo da verificação, não o fim dela.
    """
    lista = list(states)
    if not lista:
        return VERIFYING_COMPLETION
    return max(lista if all(e in _SEVERITY for e in lista) else
               [e if e in _SEVERITY else FAILED for e in lista],
               key=lambda e: _SEVERITY[e])


def from_verdict(verdict_state: str) -> str:
    """Traduz o veredito do verificador para o vocabulário da máquina.

    Veredito desconhecido vira `BLOCKED`, nunca `COMPLETED` — mesma regra do `completion_check`.
    """
    mapa = {
        "COMPLETED": COMPLETED,
        "COMPLETED_WITH_WARNINGS": COMPLETED_WITH_WARNINGS,
        "COMPLETED_PENDING_SUGGESTIONS": WAITING_SUGGESTION_DECISION,
        "PENDING_WORK": PENDING_AUTOMATIC_WORK,
        "WAITING_SUBAGENT": WAITING_SUBAGENT,
        "WAITING_TOOL": WAITING_TOOL,
        "WAITING_USER": WAITING_USER,
        "PAUSED_BY_GOVERNOR": PAUSED_BY_GOVERNOR,
        "BLOCKED": BLOCKED,
        "FAILED": FAILED,
        "CANCELLED": BLOCKED,
    }
    return mapa.get(verdict_state, BLOCKED)
