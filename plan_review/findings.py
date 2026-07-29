"""Achados estruturados e consolidação. É aqui que "revisão" deixa de ser opinião.

§11 é explícita: um achado bloqueante só é aceito com critério, evidência, seção afetada,
consequência e correção objetiva. E uma resposta contendo apenas `approved` é **inválida**.

A parte que exige decisão de desenho é o que fazer com um achado bloqueante malformado. Descartar
seria o pior caminho: um problema real passaria em silêncio. Aceitar como está bloquearia o plano
sem fundamento. A saída é tratar a **resposta inteira** como inválida — o revisor conta como
abstenção técnica, e §10 proíbe aprovação automática com abstenção pendente. Assim resposta ruim
nunca vira aprovação, e também nunca vira bloqueio inventado.

**Achado bloqueante não é decidido por maioria.** §12 manda arbitrar empate, mas maioria simples
deixaria um achado real de segurança ser derrotado 1×3 por revisores que não estavam olhando
segurança — erro na direção da aprovação, que é a direção que não se pode errar aqui. Então
bloqueante contestado vai para o árbitro; maioria decide o que não bloqueia.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

BLOCKING = "blocking"
MAJOR = "major"
MINOR = "minor"
INFO = "info"
SEVERITIES = (BLOCKING, MAJOR, MINOR, INFO)

PASS = "pass"
FAIL = "fail"
ABSTAIN = "abstain"
STATUSES = (PASS, FAIL, ABSTAIN)

# Campos que um bloqueante precisa ter para ser aceito (§11).
BLOCKING_REQUIRED = ("criterion_id", "evidence", "plan_section", "consequence", "correction")


class FindingError(ValueError):
    """Resposta de revisor fora do schema. Vira abstenção técnica, nunca aprovação."""


@dataclass(frozen=True)
class Finding:
    criterion_id: str
    severity: str
    plan_section: str = ""
    evidence: str = ""
    consequence: str = ""
    correction: str = ""
    requirement_id: str = ""
    confidence: float = 0.0
    reviewer: str = ""

    def blocks(self) -> bool:
        return self.severity == BLOCKING

    def key(self) -> str:
        """Chave de consolidação: o critério normalizado."""
        return self.criterion_id.strip().upper()

    def to_dict(self) -> dict:
        return {"criterionId": self.criterion_id, "severity": self.severity,
                "planSection": self.plan_section, "evidence": self.evidence,
                "consequence": self.consequence, "correction": self.correction,
                "requirementId": self.requirement_id, "confidence": self.confidence,
                "reviewer": self.reviewer}


@dataclass(frozen=True)
class ReviewResult:
    reviewer: str
    status: str
    findings: Tuple[Finding, ...] = ()
    reason: str = ""

    def abstained(self) -> bool:
        return self.status == ABSTAIN

    def blocking(self) -> List[Finding]:
        return [f for f in self.findings if f.blocks()]


def _texto(bruto: dict, *nomes: str) -> str:
    for nome in nomes:
        valor = bruto.get(nome)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return ""


def parse_finding(bruto, *, reviewer: str = "") -> Finding:
    if not isinstance(bruto, dict):
        raise FindingError("achado nao e um objeto")
    criterio = _texto(bruto, "criterionId", "criterion_id")
    if not criterio:
        raise FindingError("achado sem criterionId")
    severidade = _texto(bruto, "severity").lower()
    if severidade not in SEVERITIES:
        raise FindingError(f"severidade invalida: {severidade!r}")
    confianca = bruto.get("confidence", 0.0)
    if isinstance(confianca, bool) or not isinstance(confianca, (int, float)):
        confianca = 0.0
    if not 0.0 <= float(confianca) <= 1.0:
        raise FindingError(f"confidence fora de [0,1]: {confianca!r}")

    achado = Finding(
        criterion_id=criterio, severity=severidade,
        plan_section=_texto(bruto, "planSection", "plan_section"),
        evidence=_texto(bruto, "evidence"),
        consequence=_texto(bruto, "consequence"),
        correction=_texto(bruto, "correction"),
        requirement_id=_texto(bruto, "requirementId", "requirement_id"),
        confidence=float(confianca), reviewer=str(reviewer or ""))

    if achado.blocks():
        faltando = [c for c in BLOCKING_REQUIRED if not getattr(achado, c)]
        if faltando:
            # §11: bloqueante incompleto não é aceito. E não é descartado em silêncio — a
            # exceção sobe, o revisor vira abstenção, e a aprovação automática fica proibida.
            raise FindingError(
                f"achado bloqueante {criterio} sem: {', '.join(faltando)}")
    return achado


def parse_review(reviewer: str, bruto, *, max_findings: int = 40) -> ReviewResult:
    """Valida a resposta de uma lente. Qualquer desvio levanta `FindingError`."""
    if not isinstance(bruto, dict):
        raise FindingError("resposta nao e um objeto")
    if "status" not in bruto:
        # §11: "Uma resposta contendo apenas `approved` ou `rejected` deve ser invalida".
        raise FindingError("resposta sem status (approved/rejected sozinho nao e revisao)")
    status = str(bruto.get("status") or "").strip().lower()
    if status not in STATUSES:
        raise FindingError(f"status invalido: {status!r}")

    lista = bruto.get("findings", [])
    if lista is None:
        lista = []
    if not isinstance(lista, list):
        raise FindingError("findings deve ser lista")
    if len(lista) > max_findings:
        raise FindingError(f"{len(lista)} achados excede o teto de {max_findings}")

    achados = tuple(parse_finding(x, reviewer=reviewer) for x in lista)

    if status == FAIL and not achados:
        # Reprovar sem apontar nada é opinião, não revisão.
        raise FindingError("status fail sem nenhum achado")
    if status == PASS and any(a.blocks() for a in achados):
        # Contradição interna: quem aprova não pode trazer bloqueante.
        raise FindingError("status pass com achado bloqueante")
    if status == ABSTAIN and achados:
        raise FindingError("status abstain com achados")

    return ReviewResult(reviewer=reviewer, status=status, findings=achados,
                        reason=_texto(bruto, "reason"))


# ─── consolidação e votação ──────────────────────────────────────────────────

@dataclass(frozen=True)
class CriterionVote:
    criterion_id: str
    failing: Tuple[str, ...] = ()          # revisores que apontaram
    passing: Tuple[str, ...] = ()          # revisores que não apontaram
    severity: str = INFO                   # a pior severidade apontada
    findings: Tuple[Finding, ...] = ()

    def contested(self) -> bool:
        """Há divergência entre revisores sobre este critério?"""
        return bool(self.failing) and bool(self.passing)

    def needs_arbitration(self) -> bool:
        """Bloqueante contestado, ou empate exato.

        Bloqueante nunca é resolvido por contagem: um achado real de segurança derrotado 1×3 por
        revisores que não olhavam segurança seria erro na direção da aprovação.
        """
        if self.severity == BLOCKING and self.contested():
            return True
        return len(self.failing) == len(self.passing) and bool(self.failing)


def _pior(severidades: Sequence[str]) -> str:
    ordem = {s: i for i, s in enumerate(SEVERITIES)}      # blocking = 0
    return min(severidades, key=lambda s: ordem.get(s, len(SEVERITIES))) if severidades else INFO


def consolidate(results: Sequence[ReviewResult]) -> List[CriterionVote]:
    """Agrupa os achados por critério e apura quem apontou e quem não.

    Só revisores com resultado **válido e não abstido** votam: contar uma abstenção como `pass`
    transformaria falha de backend em voto a favor do plano.
    """
    votantes = [r for r in results if r.status in (PASS, FAIL)]
    por_criterio: Dict[str, List[Finding]] = {}
    for resultado in votantes:
        for achado in resultado.findings:
            por_criterio.setdefault(achado.key(), []).append(achado)

    votos: List[CriterionVote] = []
    for criterio in sorted(por_criterio):
        achados = por_criterio[criterio]
        apontaram = sorted({a.reviewer for a in achados if a.reviewer})
        nao = sorted({r.reviewer for r in votantes if r.reviewer not in apontaram})
        votos.append(CriterionVote(
            criterion_id=criterio, failing=tuple(apontaram), passing=tuple(nao),
            severity=_pior([a.severity for a in achados]), findings=tuple(achados)))
    return votos


def blocking_votes(votes: Sequence[CriterionVote]) -> List[CriterionVote]:
    return [v for v in votes if v.severity == BLOCKING]


def corrections(votes: Sequence[CriterionVote], *, limit: int = 12) -> List[str]:
    """Lista de correções objetivas, para virar `additionalContext` na negativa."""
    linhas = []
    for voto in votes:
        for achado in voto.findings:
            if not achado.correction:
                continue
            linhas.append(f"[{achado.criterion_id}] {achado.plan_section or 'plano'}: "
                          f"{achado.correction}")
            if len(linhas) >= limit:
                return linhas
    return linhas


def with_reviewer(result: ReviewResult, reviewer: str) -> ReviewResult:
    """Reetiqueta o resultado e seus achados. Usado quando o nome vem do orquestrador."""
    return replace(result, reviewer=reviewer,
                   findings=tuple(replace(a, reviewer=reviewer) for a in result.findings))
