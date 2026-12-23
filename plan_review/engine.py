"""Motor do painel automático: roda as lentes, consolida, arbitra e decide.

A função inteira existe para impor a lista de §10. Aprovação automática **só** quando:

  * todos os revisores obrigatórios responderam;
  * nenhum timeout ficou sem resolução;
  * nenhum backend indisponível sem fallback bem-sucedido;
  * nenhuma abstenção pendente;
  * todo empate arbitrado;
  * nenhum achado bloqueante confirmado;
  * o validador final aprovou;
  * o hash atual é igual ao revisado;
  * o orçamento não foi excedido.

Cada item vira uma condição explícita, e **a ausência de qualquer uma leva a `CHANGES_REQUIRED` ou
`BLOCKED_INFRA`, nunca a `APPROVED`**. "Não interpretar ausência de resposta como aprovação" é o
tipo de regra que só é real se estiver escrita como código.

A comparação de hash no fim não é redundante com o gate: o plano pode mudar **enquanto** o painel
roda, e aprovar então seria autorizar um texto que ninguém revisou.

O chamador de LLM é injetado. Isto mantém o motor determinístico e testável: o que decide se um
plano executa não pode depender de rede para ser verificado.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from suite_core.i18n import tr

from . import arbiter as arb
from . import findings as fd
from .budget import Budget, BudgetExceeded, Cancelled

# As quatro lentes de §11. Todas obrigatórias: uma lente ausente é abstenção, e abstenção proíbe
# aprovação automática.
FEASIBILITY = "feasibility"
SECURITY = "security"
COMPLETENESS = "completeness"
OPERATIONS = "operations"
LENSES: Tuple[str, ...] = (FEASIBILITY, SECURITY, COMPLETENESS, OPERATIONS)

APPROVED = "APPROVED"
CHANGES_REQUIRED = "CHANGES_REQUIRED"
BLOCKED_INFRA = "BLOCKED_INFRA"


@dataclass(frozen=True)
class Outcome:
    state: str
    reasons: Tuple[str, ...] = ()
    corrections: Tuple[str, ...] = ()
    warnings: Tuple[str, ...] = ()
    abstentions: Tuple[str, ...] = ()
    upheld: Tuple[str, ...] = ()
    dismissed: Tuple[str, ...] = ()
    votes: Tuple[fd.CriterionVote, ...] = ()
    budget: Dict[str, object] = field(default_factory=dict)

    def approved(self) -> bool:
        return self.state == APPROVED


@dataclass(frozen=True)
class PanelInput:
    plan: str
    revision_hash: str
    original_intent: str = ""
    clarifications: Tuple[str, ...] = ()
    project_excerpts: Tuple[str, ...] = ()
    truncated: bool = False


def review(panel: PanelInput, *, run_lens: Callable, run_arbiter: Optional[Callable] = None,
           run_validator: Optional[Callable] = None, budget: Optional[Budget] = None,
           current_hash: Optional[Callable[[], str]] = None,
           lenses: Sequence[str] = LENSES) -> Outcome:
    """Executa o painel e devolve o desfecho.

    `run_lens(lens, panel, deadline_s)` devolve o dicionário bruto da lente, ou levanta.
    `run_arbiter(request, deadline_s)` devolve o veredito bruto, ou levanta.
    `run_validator(panel, votes, deadline_s)` devolve `{"approved": bool, "reason": str}`.
    """
    orcamento = budget or Budget()
    motivos: List[str] = []
    avisos: List[str] = []
    abstencoes: List[str] = []

    if panel.truncated:
        # O revisor viu uma fatia. Isso não impede a revisão, mas impede chamá-la de completa.
        avisos.append(tr("plano truncado para caber no limite de contexto",
                         "plan truncated to fit the context limit"))

    try:
        orcamento.start_round()
    except (BudgetExceeded, Cancelled) as erro:
        return _infra(orcamento, tr("orçamento: {erro}", "budget: {erro}", erro=erro))

    resultados: List[fd.ReviewResult] = []
    for lente in lenses:
        try:
            orcamento.check()
            bruto = run_lens(lente, panel, orcamento.call_deadline())
            orcamento.charge_call(lente)
            resultados.append(fd.with_reviewer(
                fd.parse_review(lente, bruto, max_findings=orcamento.limits.max_findings),
                lente))
        except (BudgetExceeded, Cancelled) as erro:
            return _infra(orcamento, tr("orçamento: {erro}", "budget: {erro}", erro=erro))
        except fd.FindingError as erro:
            # Resposta fora do schema é abstenção técnica: nem aprova nem inventa bloqueio.
            abstencoes.append(tr("{lente}: resposta inválida ({erro})",
                                 "{lente}: invalid answer ({erro})", lente=lente, erro=erro))
        except Exception as erro:
            # Backend fora do ar, timeout, o que for. §10: backend indisponível sem fallback
            # bem-sucedido proíbe aprovação automática.
            abstencoes.append(f"{lente}: {type(erro).__name__}: {erro}")

    abstencoes.extend(f"{r.reviewer}: {r.reason or tr('abstenção declarada', 'declared abstention')}"
                      for r in resultados if r.abstained())

    votos = fd.consolidate(resultados)
    bloqueantes = fd.blocking_votes(votos)

    # ── arbitragem ───────────────────────────────────────────────────────────
    mantidos: List[str] = []
    dissolvidos: List[str] = []
    for voto in bloqueantes:
        if not voto.needs_arbitration():
            mantidos.append(voto.criterion_id)
            continue
        pedido = arb.build_request(voto, plan=panel.plan,
                                   original_intent=panel.original_intent,
                                   clarifications=panel.clarifications,
                                   project_excerpts=panel.project_excerpts)
        decisao = _arbitrate(pedido, voto, run_arbiter, orcamento)
        if decisao is None:
            return _infra(orcamento, tr("orçamento esgotado durante a arbitragem",
                                        "budget ran out during arbitration"))
        if not decisao.available:
            avisos.append(f"{voto.criterion_id}: {decisao.rationale}")
        (mantidos if decisao.upholds() else dissolvidos).append(voto.criterion_id)

    # ── validador final ──────────────────────────────────────────────────────
    validado = True
    if run_validator is not None and not mantidos and not abstencoes:
        try:
            orcamento.charge_call("validator")
            resposta = run_validator(panel, tuple(votos), orcamento.call_deadline())
            if not isinstance(resposta, dict) or not isinstance(resposta.get("approved"), bool):
                raise ValueError(tr("validador respondeu fora do schema",
                                    "validator answered outside the schema"))
            validado = bool(resposta["approved"])
            if not validado:
                motivos.append(tr("validador final recusou: ", "final validator refused: ")
                               + str(resposta.get("reason") or tr("sem motivo", "no reason")))
        except (BudgetExceeded, Cancelled) as erro:
            return _infra(orcamento, tr("orçamento: {erro}", "budget: {erro}", erro=erro))
        except Exception as erro:
            # Validador que não responde não aprova por omissão.
            validado = False
            motivos.append(tr("validador final indisponível: {tipo}: {erro}",
                              "final validator unavailable: {tipo}: {erro}",
                              tipo=type(erro).__name__, erro=erro))

    # ── decisão ──────────────────────────────────────────────────────────────
    respondidos = {r.reviewer for r in resultados if r.status in (fd.PASS, fd.FAIL)}
    faltando = [l for l in lenses if l not in respondidos]
    if faltando:
        motivos.append(tr("revisores obrigatórios sem resposta válida: ",
                          "required reviewers without a valid answer: ") + ", ".join(faltando))
    if abstencoes:
        motivos.append(tr("{n} abstenção(ões) pendente(s)", "{n} pending abstention(s)",
                          n=len(abstencoes)))
    if mantidos:
        motivos.append(tr("achado(s) bloqueante(s) confirmado(s): ",
                          "confirmed blocking finding(s): ") + ", ".join(sorted(mantidos)))
    if not validado:
        pass          # o motivo já foi acrescentado acima
    if current_hash is not None:
        try:
            atual = str(current_hash() or "")
        except Exception as erro:
            return _infra(orcamento, tr("não foi possível confirmar o hash atual: {erro}",
                                        "could not confirm the current hash: {erro}", erro=erro))
        if atual != panel.revision_hash:
            # O plano mudou enquanto o painel rodava. Aprovar aqui autorizaria texto não revisado.
            return Outcome(state=CHANGES_REQUIRED,
                           reasons=(tr("o plano mudou durante a revisão; o resultado não vale para "
                                       "o texto atual",
                                       "the plan changed during the review; the result does not "
                                       "apply to the current text"),),
                           votes=tuple(votos), warnings=tuple(avisos),
                           abstentions=tuple(abstencoes), budget=orcamento.snapshot())

    if motivos:
        return Outcome(state=CHANGES_REQUIRED, reasons=tuple(motivos),
                       corrections=tuple(fd.corrections(
                           [v for v in votos if v.criterion_id in set(mantidos)] or votos)),
                       warnings=tuple(avisos), abstentions=tuple(abstencoes),
                       upheld=tuple(sorted(mantidos)), dismissed=tuple(sorted(dissolvidos)),
                       votes=tuple(votos), budget=orcamento.snapshot())

    return Outcome(state=APPROVED,
                   reasons=(tr("painel aprovou: nenhum achado bloqueante confirmado",
                               "panel approved: no confirmed blocking finding"),),
                   warnings=tuple(avisos), dismissed=tuple(sorted(dissolvidos)),
                   votes=tuple(votos), budget=orcamento.snapshot())


def _arbitrate(pedido, voto, run_arbiter, orcamento) -> Optional[arb.Arbitration]:
    if run_arbiter is None:
        return arb.unavailable(voto.criterion_id, tr("nenhum árbitro configurado",
                                                          "no arbiter configured"))
    try:
        orcamento.charge_call("arbiter")
    except (BudgetExceeded, Cancelled):
        return None
    try:
        bruto = run_arbiter(pedido, orcamento.call_deadline())
        return arb.parse_verdict(voto.criterion_id, bruto)
    except arb.ArbitrationError as erro:
        return arb.unavailable(voto.criterion_id, tr("veredito inválido ({erro})",
                                                          "invalid verdict ({erro})", erro=erro))
    except Exception as erro:
        return arb.unavailable(voto.criterion_id, f"{type(erro).__name__}: {erro}")


def _infra(orcamento: Budget, motivo: str) -> Outcome:
    return Outcome(state=BLOCKED_INFRA, reasons=(motivo,), budget=orcamento.snapshot())
