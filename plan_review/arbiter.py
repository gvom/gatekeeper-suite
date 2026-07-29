"""Árbitro: decide um achado bloqueante contestado. Indisponível significa **manter o achado**.

§12 diz o que o árbitro recebe, e uma frase merece atenção: "O árbitro não deve usar somente a
seção `Context` escrita pelo próprio plano como fonte da intenção original". Um plano que descreve
mal o próprio objetivo passaria por coerente se a única referência fosse ele mesmo. Por isso o
`ArbitrationRequest` carrega a intenção vinda do transcript, separada do plano.

A regra de segurança: **na dúvida, o achado permanece.** Árbitro que não responde, responde fora do
schema ou não está disponível não dissolve o bloqueio — porque dissolver seria aprovar por ausência
de opinião, que é o mesmo erro de interpretar silêncio como aprovação.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from .findings import CriterionVote, Finding

UPHELD = "upheld"        # o achado vale: o plano precisa mudar
DISMISSED = "dismissed"  # o achado não se sustenta
VERDICTS = (UPHELD, DISMISSED)


class ArbitrationError(ValueError):
    """Veredito fora do schema. Mantém o achado, nunca o dissolve."""


@dataclass(frozen=True)
class ArbitrationRequest:
    criterion_id: str
    severity: str
    plan: str
    original_intent: str
    clarifications: Tuple[str, ...]
    findings: Tuple[Finding, ...]
    failing: Tuple[str, ...]
    passing: Tuple[str, ...]
    project_excerpts: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "criterionId": self.criterion_id,
            "severity": self.severity,
            "plan": self.plan,
            # Separado do plano de propósito: a intenção vem do transcript, não da seção
            # `Context` que o próprio plano escreveu sobre si.
            "originalIntent": self.original_intent,
            "clarifications": list(self.clarifications),
            "conflictingFindings": [f.to_dict() for f in self.findings],
            "flaggedBy": list(self.failing),
            "notFlaggedBy": list(self.passing),
            "projectExcerpts": list(self.project_excerpts),
        }


@dataclass(frozen=True)
class Arbitration:
    criterion_id: str
    verdict: str
    rationale: str
    correction: str = ""
    available: bool = True

    def upholds(self) -> bool:
        return self.verdict == UPHELD


def build_request(vote: CriterionVote, *, plan: str, original_intent: str,
                  clarifications: Sequence[str] = (),
                  project_excerpts: Sequence[str] = ()) -> ArbitrationRequest:
    return ArbitrationRequest(
        criterion_id=vote.criterion_id, severity=vote.severity, plan=plan,
        original_intent=str(original_intent or ""),
        clarifications=tuple(clarifications), findings=tuple(vote.findings),
        failing=tuple(vote.failing), passing=tuple(vote.passing),
        project_excerpts=tuple(project_excerpts))


def parse_verdict(criterion_id: str, bruto) -> Arbitration:
    """Valida o veredito. Qualquer desvio levanta, e o motor mantém o achado."""
    if not isinstance(bruto, dict):
        raise ArbitrationError("veredito nao e um objeto")
    veredito = str(bruto.get("verdict") or "").strip().lower()
    if veredito not in VERDICTS:
        raise ArbitrationError(f"veredito desconhecido: {veredito!r}")
    justificativa = str(bruto.get("rationale") or "").strip()
    if not justificativa:
        # Dissolver um bloqueante sem dizer por quê seria a decisão menos auditável possível — e
        # manter sem justificativa também não ajuda ninguém a corrigir.
        raise ArbitrationError("veredito sem rationale")
    correcao = str(bruto.get("correction") or "").strip()
    if veredito == UPHELD and not correcao:
        raise ArbitrationError("veredito upheld sem correction objetiva")
    return Arbitration(criterion_id=str(criterion_id), verdict=veredito,
                       rationale=justificativa, correction=correcao)


def unavailable(criterion_id: str, reason: str) -> Arbitration:
    """Árbitro fora do ar. O achado **permanece**, e o motivo fica registrado."""
    return Arbitration(criterion_id=str(criterion_id), verdict=UPHELD,
                       rationale=f"arbitro indisponivel: {reason}",
                       correction="Resolver o achado ou decidir manualmente.",
                       available=False)
