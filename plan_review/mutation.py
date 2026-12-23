"""Gate de mutação: nada escreve enquanto a revisão do plano está pendente.

Só consulta estado. Sem LLM, sem rede, sem decisão de conteúdo — é a pergunta mais barata que
existe: "há ciclo vivo e não autorizado para este pedido?"

**Atua nos dois modos, e isso mudou.** Antes era só no estrito, porque no modo `defer` um ciclo vivo
sem aprovação registrada podia significar "eu me abstive e você aprovou no prompt nativo", e
bloquear aí travaria a sessão depois de uma aprovação legítima sua.

Isso deixou de valer com a medição de `PostToolUse|ExitPlanMode`: ele **dispara**, e o
`tool_response` traz `['filePath', 'isAgent', 'plan']` — o plano aprovado. Então a aprovação que você
dá no terminal fica gravada, o ciclo chega a `EXECUTION_AUTHORIZED`, e um ciclo vivo volta a
significar o que diz: ninguém decidiu ainda.

A consequência fica declarada: se o registrador falhar, o ciclo continua vivo e a escrita fica
bloqueada **depois** de uma aprovação sua. É a direção fail-closed, o motivo aparece na negativa, e a
saída é desligar a funcionalidade — mas é bloqueio possível por falha de registro, não só por falta
de decisão.

**O ciclo é procurado por `(session_id, prompt_id)`**, não pela sessão inteira. Um plano abandonado
num pedido anterior não pode bloquear o trabalho do pedido seguinte — isso seria transformar
histórico em prisão.
"""
from __future__ import annotations

from typing import Optional, Sequence

from suite_core.i18n import tr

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
    return tr("Revisão de plano pendente ({estado}, rodada {rodada}). "
              "Nenhuma alteração pode ser feita antes da decisão sobre o plano.",
              "Plan review pending ({estado}, round {rodada}). "
              "No change can be made before the decision on the plan.",
              estado=ciclo.state, rodada=ciclo.round)
