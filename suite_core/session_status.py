"""Estado da sessão: o agente principal está andando ou parado, e o que ele está fazendo agora.

Existe porque nenhum dos sinais que respondem isso estava reunido em lugar nenhum. Havia
contabilidade de chamadas em voo no governor, contagem de subagentes no verificador de encerramento,
fase corrente no manifesto e estado de pausa no governor — cada um sabendo um pedaço, e nenhum
respondendo "e aí, está rodando?".

## A honestidade que este módulo tem de manter

A contagem de subagentes vem de **heurística não confirmada**. Medi antes: a sonda de `isSidechain`
nunca confirmou, e o próprio `completion_check` carrega essa ressalva em
`subagent_detection_reliable`. Um relatório de status que apresentasse esse número como fato seria
pior que não ter o número — quem lê toma decisão em cima dele. Então o rótulo viaja junto, sempre.

Mesma disciplina para "o que está pensando": o que existe é a última atividade observável no
transcript e as chamadas em voo. Não há acesso a raciocínio, e chamar a última mensagem de
"pensamento atual" seria vender inferência como leitura.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .i18n import tr

# Acima disto a sessão não deu sinal recente. Não é "morta" — é "sem sinal", e a diferença aparece
# no texto: um turno longo de raciocínio não produz chamada de ferramenta.
IDLE_AFTER_S = 90.0
STALE_AFTER_S = 900.0

RUNNING = "running"
IDLE = "idle"
WAITING_USER = "waiting_user"
PAUSED = "paused"
STALE = "stale"
UNKNOWN = "unknown"


@dataclass
class SessionStatus:
    """Retrato do momento. Todo campo incerto vem acompanhado da sua ressalva."""

    state: str = UNKNOWN
    session_id: str = ""
    inflight_tools: int = 0
    inflight_age_s: float = 0.0
    subagents: int = 0
    subagents_reliable: bool = False
    goal: str = ""
    current_phase: str = ""
    open_phases: Tuple[str, ...] = ()
    pending_interaction: str = ""
    governor_paused: bool = False
    governor_reason: str = ""
    background_tasks: Tuple[str, ...] = ()
    last_activity: str = ""
    last_activity_age_s: Optional[float] = None
    notes: Tuple[str, ...] = ()
    failures: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "state": self.state, "sessionId": self.session_id[:12],
            "inflightTools": self.inflight_tools, "inflightAgeS": round(self.inflight_age_s, 1),
            "subagents": self.subagents, "subagentsReliable": self.subagents_reliable,
            "goal": self.goal, "currentPhase": self.current_phase,
            "openPhases": list(self.open_phases), "pendingInteraction": self.pending_interaction,
            "governorPaused": self.governor_paused, "governorReason": self.governor_reason,
            "backgroundTasks": list(self.background_tasks),
            "lastActivity": self.last_activity,
            "lastActivityAgeS": (None if self.last_activity_age_s is None
                                 else round(self.last_activity_age_s, 1)),
            "notes": list(self.notes), "failures": list(self.failures),
        }


def _inflight(session_id: str) -> Tuple[int, float, List[str]]:
    """`(quantas, idade da mais antiga, falhas)`. O governor já conta isso para a barreira."""
    try:
        from governor.inflight import InflightTracker
        rastreador = InflightTracker()
        # Sem sessao, o relatorio e global; com ela, a ferramenta de outra sessao nao entra.
        alvo = session_id or None
        return int(rastreador.count(alvo)), float(rastreador.total_age_s(session_id=alvo)), []
    except Exception as erro:
        return 0, 0.0, [tr("contagem em voo indisponível ({tipo})",
                             "in-flight count unavailable ({tipo})", tipo=type(erro).__name__)]


def _governor() -> Tuple[bool, str, List[str]]:
    try:
        from governor.state_store import GlobalPauseStateStore
        estado = GlobalPauseStateStore().read()
        # `is_paused()` e o metodo, nao um atributo `paused`: ele considera `synthetic_fail_open` e
        # o override ativo. Ler um campo cru diria "pausado" com a pausa ja suspensa por voce.
        pausado = bool(estado.is_paused())
        return pausado, str(getattr(estado, "reason", "") or ""), []
    except Exception as erro:
        return False, "", [tr("estado do governor indisponível ({tipo})",
                              "governor state unavailable ({tipo})", tipo=type(erro).__name__)]


def _manifest(session_id: str):
    try:
        from suite_core.run_manifest import ManifestStore
        return ManifestStore().load(session_id), []
    except Exception as erro:
        return None, [tr("manifesto indisponível ({tipo})", "manifest unavailable ({tipo})",
                         tipo=type(erro).__name__)]


def _subagents(payload: dict, manifest) -> Tuple[int, bool, List[str]]:
    """Contagem de subagentes, com a ressalva de confiabilidade que a coleta já carrega."""
    try:
        from suite_core import completion_check as cc
        evidencia = cc.collect(payload=payload, manifest=manifest)
        return (int(evidencia.live_subagents),
                bool(evidencia.subagent_detection_reliable),
                list(evidencia.background_tasks) + list(evidencia.session_crons))
    except Exception:
        return 0, False, []


def _last_activity(transcript_path: str) -> Tuple[str, Optional[float]]:
    """Última atividade observável e a idade do arquivo de transcript.

    Deliberadamente descrito como *atividade*, não como "pensamento": o que se lê é a última
    mensagem registrada, e apresentá-la como raciocínio corrente seria vender inferência por leitura.
    """
    if not transcript_path:
        return "", None
    idade = None
    try:
        idade = max(0.0, time.time() - os.path.getmtime(transcript_path))
    except OSError:
        return "", None
    try:
        from plan_review.transcript import read_messages
        mensagens = read_messages(transcript_path, limit=6)
        for mensagem in reversed(mensagens):
            texto = " ".join(str(mensagem.text or "").split())
            if texto:
                return texto[:220], idade
    except Exception:
        pass
    return "", idade


def collect(payload: Optional[dict] = None) -> SessionStatus:
    """Reúne o estado. Nunca levanta: relatório incompleto é útil, exceção não é."""
    dados = payload or {}
    sessao = str(dados.get("session_id") or os.environ.get("CLAUDE_SESSION_ID") or "")
    falhas: List[str] = []
    notas: List[str] = []

    em_voo, idade_voo, f1 = _inflight(sessao)
    falhas.extend(f1)
    pausado, motivo_pausa, f2 = _governor()
    falhas.extend(f2)
    manifesto, f3 = _manifest(sessao)
    falhas.extend(f3)
    subagentes, confiavel, assincronos = _subagents(dados, manifesto)
    atividade, idade_atividade = _last_activity(str(dados.get("transcript_path") or ""))

    objetivo, fase_corrente, abertas, pendente = "", "", (), ""
    if manifesto is not None:
        objetivo = manifesto.goal
        pendentes = manifesto.pending()
        abertas = tuple(f.id for f in pendentes)
        corrente = next((f for f in pendentes if f.status == "running"), None)
        if corrente is not None:
            fase_corrente = f"{corrente.id}: {corrente.title}"
        elif pendentes:
            fase_corrente = f"{pendentes[0].id} ({pendentes[0].status})"
        pendente = manifesto.pending_interaction

    if subagentes and not confiavel:
        notas.append(tr("contagem de subagentes é indicativa: a detecção por `isSidechain` nunca foi "
                        "confirmada nesta máquina",
                        "subagent count is indicative: detection through `isSidechain` was never "
                        "confirmed on this machine"))
    if manifesto is None and sessao:
        notas.append(tr("sem manifesto: esta sessão não teve plano aprovado",
                        "no manifest: this session had no approved plan"))
    if not sessao:
        notas.append(tr("sem identificação de sessão: o relatório cobre o estado global",
                        "no session id: the report covers the global state"))

    # A ordem é a resposta. Pausa e espera vencem "rodando" porque descrevem por que **não** anda;
    # `running` exige sinal ativo, não ausência de problema.
    if pausado:
        estado = PAUSED
    elif pendente:
        estado = WAITING_USER
    elif em_voo > 0 or assincronos or dados.get("live_status") == "busy":
        estado = RUNNING
    elif dados.get("live_status") == "idle":
        estado = IDLE
    elif idade_atividade is not None and idade_atividade > STALE_AFTER_S:
        estado = STALE
    elif idade_atividade is not None and idade_atividade > IDLE_AFTER_S:
        estado = IDLE
    elif idade_atividade is not None:
        estado = RUNNING
    else:
        estado = UNKNOWN

    return SessionStatus(
        state=estado, session_id=sessao, inflight_tools=em_voo, inflight_age_s=idade_voo,
        subagents=subagentes, subagents_reliable=confiavel, goal=objetivo,
        current_phase=fase_corrente, open_phases=abertas, pending_interaction=pendente,
        governor_paused=pausado, governor_reason=motivo_pausa,
        background_tasks=tuple(assincronos), last_activity=atividade,
        last_activity_age_s=idade_atividade, notes=tuple(notas), failures=tuple(falhas))


def transcript_for_session(session_id: str):
    """Transcript da sessao, se existir: `<config>/projects/*/<id>.jsonl`. E o unico sinal de vida
    que um processo fora da sessao alcanca — o Claude Code grava cada evento ali."""
    if not session_id:
        return None
    try:
        from .paths import config_base_dir
        for caminho in (config_base_dir() / "projects").glob(f"*/{session_id}.jsonl"):
            return caminho
    except Exception:
        pass
    return None


def _live_payload() -> dict:
    """Sessao aberta agora, com plano ou sem: a que trabalha primeiro, depois a mais recente."""
    from .session_registry import live_sessions
    candidatas = []
    for viva in live_sessions():
        caminho = transcript_for_session(viva.session_id)
        try:
            mtime = caminho.stat().st_mtime if caminho is not None else 0.0
        except OSError:
            mtime = 0.0
        candidatas.append(((viva.status == "busy", mtime), viva, caminho))
    if not candidatas:
        return {}
    _ordem, viva, caminho = max(candidatas, key=lambda c: c[0])
    return {"session_id": viva.session_id, "cwd": viva.cwd or os.getcwd(), "live_status": viva.status,
            **({"transcript_path": str(caminho)} if caminho is not None else {})}


def default_payload() -> dict:
    """Identidade da sessao para o relatorio quando quem pergunta nao esta dentro de uma.

    Veio de `governor.config_trigger._status_payload` (Arco C): a API da Mini App precisa do
    mesmo criterio. D13 (2026-08-13): entre as execucoes abertas vence a de transcript mais
    fresco — `open_runs()[0]` escolhia manifesto de processo morto. Sem transcript, vale a ordem
    antiga; sem execucao aberta, `{}` e o relatorio sai global. As sessoes vivas vem antes disso:
    uma sessao sem plano nao tem manifesto, e o relatorio dizia que nao havia sessao.
    """
    try:
        viva = _live_payload()
        if viva:
            return viva
    except Exception:
        pass  # registro ilegivel: vale o criterio antigo, pelos manifestos
    try:
        from .run_manifest import ManifestStore
        abertas = ManifestStore().open_runs()
        if not abertas:
            return {}
        melhor, melhor_mtime, melhor_transcript = abertas[0], float("-inf"), ""
        for execucao in abertas:
            caminho = transcript_for_session(execucao.session_id)
            if caminho is None:
                continue
            try:
                mtime = caminho.stat().st_mtime
            except OSError:
                continue
            if mtime > melhor_mtime:
                melhor, melhor_mtime, melhor_transcript = execucao, mtime, str(caminho)
        payload = {"session_id": melhor.session_id}
        if melhor_transcript:
            payload["transcript_path"] = melhor_transcript
        return payload
    except Exception:
        return {}


_TITULOS = {
    "pt": {
        RUNNING: "▶️ Executando", IDLE: "⏸ Sem atividade recente",
        WAITING_USER: "❓ Aguardando sua decisão", PAUSED: "⏳ Pausado pelo governor",
        STALE: "💤 Sessão sem sinal", UNKNOWN: "❔ Estado indeterminado",
        "session": "Sessão", "inflight": "Ferramentas em voo", "subagents": "Subagentes",
        "goal": "Objetivo", "phase": "Fase", "open": "Fases abertas",
        "waiting": "Interação pendente", "async": "Trabalho assíncrono",
        "activity": "Última atividade", "ago": "há", "notes": "Ressalvas",
        "failures": "Não foi possível ler", "none": "nenhum", "indicative": "indicativo",
    },
    "en": {
        RUNNING: "▶️ Running", IDLE: "⏸ No recent activity",
        WAITING_USER: "❓ Waiting for your decision", PAUSED: "⏳ Paused by the governor",
        STALE: "💤 Session idle", UNKNOWN: "❔ State undetermined",
        "session": "Session", "inflight": "Tools in flight", "subagents": "Subagents",
        "goal": "Goal", "phase": "Phase", "open": "Open phases",
        "waiting": "Pending interaction", "async": "Async work",
        "activity": "Last activity", "ago": "", "notes": "Caveats",
        "failures": "Could not read", "none": "none", "indicative": "indicative",
    },
}


def _idade(segundos: Optional[float]) -> str:
    if segundos is None:
        return "?"
    if segundos < 60:
        return f"{int(segundos)}s"
    if segundos < 3600:
        return f"{int(segundos // 60)}min"
    return f"{segundos / 3600:.1f}h"


def render(status: SessionStatus, *, lang: str = "en", escape=None) -> str:
    """Texto para o Telegram. `escape` recebe o escapador de HTML de quem envia."""
    t = _TITULOS.get(lang, _TITULOS["en"])
    esc = escape if escape is not None else (lambda x: str(x))
    linhas = [f"<b>{t.get(status.state, t[UNKNOWN])}</b>", ""]

    if status.session_id:
        linhas.append(f"{t['session']}: <code>{esc(status.session_id[:12])}</code>")
    linhas.append(f"{t['inflight']}: {status.inflight_tools}"
                  + (f" ({_idade(status.inflight_age_s)})" if status.inflight_tools else ""))
    if status.subagents:
        marca = "" if status.subagents_reliable else f" — {t['indicative']}"
        linhas.append(f"{t['subagents']}: {status.subagents}{marca}")
    else:
        linhas.append(f"{t['subagents']}: {t['none']}")
    if status.governor_paused and status.governor_reason:
        linhas.append(f"⏳ {esc(status.governor_reason)}")
    if status.goal:
        linhas.append(f"{t['goal']}: {esc(status.goal[:120])}")
    if status.current_phase:
        linhas.append(f"{t['phase']}: {esc(status.current_phase[:120])}")
    if status.open_phases:
        linhas.append(f"{t['open']}: {esc(', '.join(status.open_phases[:6]))}")
    if status.pending_interaction:
        linhas.append(f"{t['waiting']}: <code>{esc(status.pending_interaction)}</code>")
    if status.background_tasks:
        linhas.append(f"{t['async']}: {esc(', '.join(status.background_tasks[:4]))}")
    if status.last_activity:
        linhas.append("")
        linhas.append(f"{t['activity']} ({t['ago']} {_idade(status.last_activity_age_s)}):")
        linhas.append(f"<blockquote expandable>{esc(status.last_activity)}</blockquote>")
    if status.notes:
        linhas.append("")
        linhas.extend(f"⚠️ {esc(n)}" for n in status.notes)
    if status.failures:
        linhas.append("")
        linhas.append(f"{t['failures']}: {esc('; '.join(status.failures))}")
    return "\n".join(linhas)
