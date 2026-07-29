"""Gate de mutação: nada escreve enquanto a revisão do plano está pendente.

Só consulta estado. Sem LLM, sem rede, sem decisão de conteúdo — é a pergunta mais barata que
existe: "há ciclo vivo e não autorizado para este pedido?"

**Uma interação que decide o escopo, e que vale explicar em vez de esconder.** O gate de mutação
só atua no modo estrito (`onUndecided: deny`). No modo `defer`, o gate de plano devolve a decisão
ao prompt nativo do Claude Code — e se você aprovar por lá, o plano **está** aprovado, só não pelo
store. Um ciclo vivo e sem aprovação registrada, nesse modo, não significa "não aprovado";
significa "eu me abstive". Bloquear escrita por isso travaria a sessão inteira depois de uma
aprovação legítima sua. Então no modo `defer` a revisão pendente termina no prompt nativo, e este
gate fica inerte.

Fazer o modo `defer` também bloquear exigiria observar a aprovação nativa por
`PostToolUse|ExitPlanMode`, que **não foi medido**. Enquanto não for, prefiro um gate com escopo
declarado a um gate que aparenta cobrir mais do que cobre.

**O ciclo é procurado por `(session_id, prompt_id)`**, não pela sessão inteira. Um plano abandonado
num pedido anterior não pode bloquear o trabalho do pedido seguinte — isso seria transformar
histórico em prisão.
"""
from __future__ import annotations

from typing import Optional, Sequence

from . import state_machine

# As seis de §15. `Agent` entra porque criar subagente durante revisão pendente é justamente o
# caminho de contornar o gate. `mcp__.*` genérico fica fora por decisão de §26 — ferramenta MCP
# entra por lista explícita.
MUTATING_TOOLS = frozenset({
    "Write", "Edit", "MultiEdit", "NotebookEdit", "Bash", "Agent",
})


def is_mutating(tool_name: str, mutable_mcp_tools: Sequence[str] = ()) -> bool:
    nome = str(tool_name or "")
    if nome in MUTATING_TOOLS:
        return True
    return nome in set(mutable_mcp_tools or ())


def block_reason(payload: dict, *, store, config) -> Optional[str]:
    """Motivo para bloquear, ou `None` para não interferir.

    Devolver `None` é o caminho comum e tem de ser o mais barato: a maioria das chamadas de
    ferramenta acontece sem ciclo de revisão nenhum.
    """
    sessao = str((payload or {}).get("session_id") or "")
    prompt = str((payload or {}).get("prompt_id") or "")
    if not sessao or not prompt:
        # Sem identidade não há ciclo para consultar. Não invento bloqueio a partir de payload
        # incompleto — isso barraria ferramenta em situações que nada têm a ver com plano.
        return None

    from .normalize import cycle_id
    ciclo = store.cycle(cycle_id(sessao, prompt))
    if ciclo is None:
        return None
    if not state_machine.is_live(ciclo.state):
        # `EXECUTION_AUTHORIZED`, `IDLE`, `CANCELLED` e `EXPIRED` não são revisão em andamento.
        return None
    return (f"Revisao de plano pendente ({ciclo.state}, rodada {ciclo.round}). "
            "Nenhuma alteracao pode ser feita antes da decisao sobre o plano.")
