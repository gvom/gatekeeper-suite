"""Manifesto de execução: o escopo declarado, gravado enquanto o trabalho acontece.

O verificador de encerramento precisa saber **qual era o escopo** para dizer se acabou, e nada
na suite guardava isso: `TodoWrite` aparece zero vezes no guardião, não existe modelo de plano,
e `active_task` está referenciado no código mas ausente do arquivo de sessão real. Este módulo é
a metade "intenção" do confronto — a outra metade, a evidência, vive em `completion_check`.

A identidade vem do payload do `Stop`, medido em sonda: `session_id` existe, é estável e
sobrevive a reinício. Inventar um identificador paralelo criaria uma segunda verdade para
reconciliar.

Duas propriedades são deliberadas e testadas:

  * o manifesto **não pode ganhar fase nova** por gravação de status. Aceitar isso seria a porta
    por onde o verificador ampliaria o próprio escopo;
  * uma decisão sua sobre uma sugestão é definitiva: readicionar uma sugestão recusada não a
    devolve para `pending`, porque isso ignoraria uma negativa que você já deu.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, Union

from .locks import FileLease
from .paths import atomic_write_json, load_json, suite_dir

# Estados do manifesto. Os finais moram em `completion_check`, que é quem decide; aqui só vive o
# que a execução em si atravessa.
RUNNING = "RUNNING"

# Ciclo de vida do ARQUIVO, distinto de `state` (que é o estado da execução). A separação existe
# porque limpeza é uma pergunta sobre o arquivo — "isto ainda pertence a alguém?" — e responder isso
# lendo `state` obrigaria a limpeza a entender a máquina de estados inteira para não apagar trabalho
# vivo. `closed_at` só é escrito num fechamento lógico, e é ele que autoriza remoção física.
ACTIVE = "ACTIVE"
COMPLETED = "COMPLETED"
CANCELLED = "CANCELLED"
ABANDONED = "ABANDONED"
EXPIRED = "EXPIRED"
CLOSED_LIFECYCLES = (COMPLETED, CANCELLED, ABANDONED, EXPIRED)
PHASE_STATUSES = ("planned", "running", "waiting_user", "done", "blocked", "skipped")
# `waiting_user` conta como ABERTO: uma fase esperando decisao sua tem trabalho por fazer, e
# tratar espera como conclusao faria o turno encerrar exatamente quando ha algo a perguntar.
OPEN_PHASE_STATUSES = ("planned", "running", "waiting_user", "blocked")
TEST_STATUSES = ("not_run", "passed", "failed", "unavailable")
SUGGESTION_STATUSES = ("pending", "approved", "rejected", "deferred", "done")
# Tipos e estados de interacao. Os estados sao os de §4.4 do pedido; o store de perguntas remotas
# do guardiao tem os seus proprios (`pending`, `answered_remote`, ...) e continua sendo a autoridade
# sobre a decisao — estes existem para o manifesto poder DIZER o que esta aberto, nao para decidir.
INTERACTION_TYPES = ("ASK_USER_QUESTION", "PERMISSION_REQUEST", "ELICITATION", "PLAN_APPROVAL",
                     "SCOPE_DECISION")
INTERACTION_STATUSES = ("CREATED", "SENT", "WAITING_REMOTE", "RESOLVED_ALLOW", "RESOLVED_DENY",
                        "DELEGATED_TERMINAL", "TIMED_OUT", "CANCELLED", "EXPIRED")
# `DELEGATED_TERMINAL` NAO conta como aberta, e a escolha é deliberada. O prompt nativo resolve
# dentro da propria chamada de ferramenta, e o `Stop` nao roda enquanto ela esta em voo — entao
# ninguem nunca marcaria essa interacao como resolvida. Conta-la como aberta faria o verificador
# recusar encerrar para sempre por causa de uma pergunta que voce ja respondeu no terminal.
INTERACTION_OPEN_STATUSES = ("CREATED", "SENT", "WAITING_REMOTE")
INTERACTION_CAP = 40
# Interacao aberta ha mais que isto nao pode ser pergunta viva. O `finally` que fecha a interacao
# NAO roda quando o processo e morto — prazo do hook estourado, terminal encerrado, maquina
# reiniciada — e sem expiracao o registro ficaria `WAITING_REMOTE` para sempre, fazendo o
# verificador recusar encerrar todo turno seguinte. Medido: aconteceu nesta base, com uma interacao
# presa enquanto outra criada 14 minutos depois fechava normalmente.
#
# O limite vem dos tetos reais, nao de um numero redondo: o orcamento do hook e de 380s e o prazo
# remoto maximo configuravel e de 420s, entao nada vivo passa de ~800s. 900s da margem e mantem curto
# o tempo em que um registro preso poderia bloquear o encerramento. Uma hora, que foi o primeiro
# valor que escrevi, deixaria o falso `WAITING_USER` durar quatro vezes mais sem nenhum ganho.
INTERACTION_MAX_AGE_S = 900.0
EXPIRED_INTERACTION = "EXPIRED"
SCHEMA_VERSION = 1


class ManifestWriteError(RuntimeError):
    """A gravação não pôde ser confirmada. Nunca é anunciada como feita."""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _signature(texto: str) -> str:
    return hashlib.sha256(str(texto or "").encode("utf-8", "replace")).hexdigest()[:12]


def _fases_esperando(fases: Tuple[Phase, ...]) -> Tuple[Phase, ...]:
    """`running` -> `waiting_user`. Só essa transição.

    `blocked`, `done` e `skipped` ficam intactos: são estados que alguém decidiu, e sobrescrevê-los
    porque apareceu uma pergunta apagaria a decisão. `planned` também fica — fase que nunca começou
    não está esperando você, está esperando ser começada.
    """
    return tuple(replace(f, status="waiting_user", updated_at=_now())
                 if f.status == "running" else f for f in fases)


def _fases_retomadas(fases: Tuple[Phase, ...], ids: Sequence[str]) -> Tuple[Phase, ...]:
    """`waiting_user` -> `running`, só para as fases que a interação pausou (`ids`).

    Antes retomava TODA fase `waiting_user`: uma fase que o agente marcou esperando o dono (por
    exemplo, a instalação manual) voltava a `running` ao fechar qualquer pergunta, e o Stop hook
    recusava encerrar de novo (achado do gate da Rodada 10).
    """
    alvo = set(ids)
    return tuple(replace(f, status="running", updated_at=_now())
                 if f.status == "waiting_user" and f.id in alvo else f for f in fases)


def _slug(texto: str) -> str:
    return hashlib.sha256(str(texto or "").strip().lower().encode("utf-8", "replace")).hexdigest()[:10]


def runs_dir() -> Path:
    return suite_dir() / "runs"


def manifest_path(session_id: str) -> Path:
    return runs_dir() / f"{_slug(session_id)}.json"


# ─── modelo ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Phase:
    id: str
    title: str
    status: str = "planned"
    evidence: Tuple[str, ...] = ()
    attempts: int = 0
    last_error: str = ""
    error_signature: str = ""
    note: str = ""          # por que o item foi dispensado
    updated_at: str = ""

    def is_open(self) -> bool:
        return self.status in OPEN_PHASE_STATUSES

    def to_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "status": self.status,
                "evidence": list(self.evidence), "attempts": self.attempts,
                "lastError": self.last_error, "errorSignature": self.error_signature,
                "note": self.note,
                "updatedAt": self.updated_at}

    @staticmethod
    def from_dict(d: dict) -> "Phase":
        return Phase(
            id=str(d.get("id") or ""), title=str(d.get("title") or ""),
            status=str(d.get("status") or "planned"),
            evidence=tuple(d.get("evidence") or ()),
            attempts=int(d.get("attempts") or 0),
            last_error=str(d.get("lastError") or ""),
            error_signature=str(d.get("errorSignature") or ""), note=str(d.get("note") or ""),
            updated_at=str(d.get("updatedAt") or ""))


@dataclass(frozen=True)
class TestRun:
    command: str
    status: str = "not_run"
    exit_code: Optional[int] = None
    summary: str = ""
    at: str = ""
    # Preenchido quando o resultado foi lido do transcript: o programa que rodou ("pytest").
    runner: str = ""

    def to_dict(self) -> dict:
        return {"command": self.command, "status": self.status,
                "exitCode": self.exit_code, "summary": self.summary, "at": self.at,
                "runner": self.runner}

    @staticmethod
    def from_dict(d: dict) -> "TestRun":
        codigo = d.get("exitCode")
        return TestRun(command=str(d.get("command") or ""),
                       status=str(d.get("status") or "not_run"),
                       exit_code=None if codigo is None else int(codigo),
                       summary=str(d.get("summary") or ""), at=str(d.get("at") or ""),
                       runner=str(d.get("runner") or ""))


@dataclass(frozen=True)
class Suggestion:
    id: str
    title: str
    why: str = ""
    impact: str = ""
    risk: str = ""
    priority: str = ""
    effort: str = ""
    group: str = ""
    status: str = "pending"
    authorised: bool = False
    decided_by: str = ""
    decided_at: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "why": self.why, "impact": self.impact,
                "risk": self.risk, "priority": self.priority, "effort": self.effort,
                "group": self.group, "status": self.status, "authorised": self.authorised,
                "decidedBy": self.decided_by, "decidedAt": self.decided_at}

    @staticmethod
    def from_dict(d: dict) -> "Suggestion":
        return Suggestion(
            id=str(d.get("id") or ""), title=str(d.get("title") or ""),
            why=str(d.get("why") or ""), impact=str(d.get("impact") or ""),
            risk=str(d.get("risk") or ""), priority=str(d.get("priority") or ""),
            effort=str(d.get("effort") or ""), group=str(d.get("group") or ""),
            status=str(d.get("status") or "pending"), authorised=bool(d.get("authorised")),
            decided_by=str(d.get("decidedBy") or ""), decided_at=str(d.get("decidedAt") or ""))


@dataclass(frozen=True)
class Interaction:
    """Uma pergunta que pode interromper ou mudar a execucao.

    `description` e `options` chegam ja redigidos: um manifesto e lido por `doctor`, por bundle de
    suporte e pelo Telegram, e comando completo ou segredo dentro da pergunta viajaria com eles.
    """

    id: str
    type: str
    status: str = "CREATED"
    description: str = ""
    options: Tuple[str, ...] = ()
    channel: str = ""
    resolution: str = ""
    created_at: str = ""
    resolved_at: str = ""
    # Fases que ESTA interação moveu de `running` para `waiting_user`; só elas voltam ao fechar.
    paused_phases: Tuple[str, ...] = ()

    def is_open(self) -> bool:
        return self.status in INTERACTION_OPEN_STATUSES

    def age_s(self, *, now: Optional[float] = None) -> float:
        """Idade em segundos. Carimbo ilegivel devolve `inf`: sem saber quando comecou, o lado
        seguro e tratar como velha — presa para sempre e o defeito que se quer evitar."""
        if not self.created_at:
            return float("inf")
        try:
            from datetime import datetime, timezone
            criada = datetime.fromisoformat(self.created_at.replace("Z", "+00:00"))
            if criada.tzinfo is None:
                criada = criada.replace(tzinfo=timezone.utc)
            return max(0.0, (time.time() if now is None else now) - criada.timestamp())
        except (TypeError, ValueError):
            return float("inf")

    def to_dict(self) -> dict:
        return {"id": self.id, "type": self.type, "status": self.status,
                "description": self.description, "options": list(self.options),
                "channel": self.channel, "resolution": self.resolution,
                "createdAt": self.created_at, "resolvedAt": self.resolved_at,
                "pausedPhases": list(self.paused_phases)}

    @staticmethod
    def from_dict(d: dict) -> "Interaction":
        return Interaction(
            id=str(d.get("id") or ""), type=str(d.get("type") or ""),
            status=str(d.get("status") or "CREATED"),
            description=str(d.get("description") or ""),
            options=tuple(str(o) for o in (d.get("options") or ())),
            channel=str(d.get("channel") or ""), resolution=str(d.get("resolution") or ""),
            created_at=str(d.get("createdAt") or ""),
            resolved_at=str(d.get("resolvedAt") or ""),
            paused_phases=tuple(str(x) for x in (d.get("pausedPhases") or ())))


@dataclass(frozen=True)
class RunManifest:
    session_id: str
    goal: str = ""
    plan_path: str = ""
    plan_signature: str = ""
    state: str = RUNNING
    phases: Tuple[Phase, ...] = ()
    tests: Tuple[TestRun, ...] = ()
    acceptance: Tuple[str, ...] = ()
    suggestions: Tuple[Suggestion, ...] = ()
    notified: Tuple[str, ...] = ()
    last_signatures: Tuple[Tuple[str, str], ...] = ()
    verify_cycles: int = 0
    lifecycle: str = ACTIVE
    closed_at: str = ""
    # Interação que está segurando a execução, ou vazio. É a ÚNICA fonte de `WAITING_USER` no
    # verificador de encerramento: derivar isso de pontuação na última mensagem transformaria
    # qualquer frase interrogativa em bloqueio, e qualquer pergunta sem "?" em conclusão falsa.
    pending_interaction: str = ""
    interactions: Tuple[Interaction, ...] = ()
    # `SHA-256(session_id + agente raiz + hash do plano aprovado)`. É a identidade da APROVAÇÃO, não
    # da sessão: é ela que faz um `PostToolUse|ExitPlanMode` duplicado reconhecer o manifesto que já
    # existe em vez de abrir outro por cima.
    approval_key: str = ""
    # `plan`: plano aprovado. `request`: itens de um pedido em lista, sem plano.
    source: str = "plan"
    # Marca do andamento na ultima devolucao, e quantas devolucoes seguidas nao a mudaram.
    progress: str = ""
    stalled: int = 0
    created_at: str = ""
    updated_at: str = ""

    def signature_map(self) -> dict:
        """Assinatura do erro de cada fase na verificação anterior.

        É o que torna o corte por falha repetida possível: sem memória entre ciclos, "a mesma
        falha de novo" é indistinguível de "primeira falha".
        """
        return dict(self.last_signatures)

    def scope_intact(self) -> bool:
        """A lista de fases ainda é a que foi gravada na abertura da execução.

        Assinatura ausente devolve True: manifesto legado ou construído à mão não tem com o que
        comparar, e `verify()` registra essa limitação em vez de inventar uma conclusão. Em
        produção `open_run` sempre grava, então o caso real coberto aqui é a lista ter mudado
        por fora do store — que é como o verificador ampliaria o próprio escopo.
        """
        if not self.plan_signature:
            return True
        esperado = _signature(f"{self.plan_path}|{'|'.join(p.id for p in self.phases)}")
        return esperado == self.plan_signature

    def phase(self, phase_id: str) -> Optional[Phase]:
        return next((p for p in self.phases if p.id == phase_id), None)

    def test(self, command: str) -> Optional[TestRun]:
        return next((t for t in self.tests if t.command == command), None)

    def pending(self) -> List[Phase]:
        """Fases que ainda têm trabalho. `done` e `skipped` não são pendência."""
        return [p for p in self.phases if p.is_open()]

    def interaction(self, interaction_id: str) -> Optional[Interaction]:
        for i in self.interactions:
            if i.id == interaction_id:
                return i
        return None

    def open_interactions(self, *, now: Optional[float] = None) -> List[Interaction]:
        """Interacoes realmente abertas: estado aberto **e** idade plausivel.

        A idade e parte da pergunta, nao um detalhe: um registro preso por processo morto e
        indistinguivel de uma pergunta viva se olharmos so o estado.
        """
        agora = time.time() if now is None else now
        vivas = []
        for interacao in self.interactions:
            if not interacao.is_open():
                continue
            if interacao.age_s(now=agora) > INTERACTION_MAX_AGE_S:
                continue
            vivas.append(interacao)
        return vivas

    def stale_interactions(self, *, now: Optional[float] = None) -> List[Interaction]:
        """Abertas por tempo demais — candidatas a expirar na varredura."""
        agora = time.time() if now is None else now
        return [i for i in self.interactions
                if i.is_open() and i.age_s(now=agora) > INTERACTION_MAX_AGE_S]

    def pending_suggestions(self) -> List[Suggestion]:
        return [s for s in self.suggestions if s.status == "pending"]

    def to_dict(self) -> dict:
        return {
            "schemaVersion": SCHEMA_VERSION, "sessionId": self.session_id,
            "goal": self.goal, "planPath": self.plan_path,
            "planSignature": self.plan_signature, "state": self.state,
            "phases": [p.to_dict() for p in self.phases],
            "tests": [t.to_dict() for t in self.tests],
            "acceptance": list(self.acceptance),
            "suggestions": [s.to_dict() for s in self.suggestions],
            "notified": list(self.notified),
            "lastSignatures": dict(self.last_signatures),
            "verifyCycles": self.verify_cycles,
            "lifecycle": self.lifecycle, "closedAt": self.closed_at,
            "pendingInteraction": self.pending_interaction,
            "interactions": [i.to_dict() for i in self.interactions],
            "approvalKey": self.approval_key,
            "source": self.source, "progress": self.progress, "stalled": self.stalled,
            "createdAt": self.created_at, "updatedAt": self.updated_at,
        }

    @staticmethod
    def from_dict(d: dict) -> "RunManifest":
        return RunManifest(
            session_id=str(d.get("sessionId") or ""), goal=str(d.get("goal") or ""),
            plan_path=str(d.get("planPath") or ""),
            plan_signature=str(d.get("planSignature") or ""),
            state=str(d.get("state") or RUNNING),
            phases=tuple(Phase.from_dict(x) for x in (d.get("phases") or []) if isinstance(x, dict)),
            tests=tuple(TestRun.from_dict(x) for x in (d.get("tests") or []) if isinstance(x, dict)),
            acceptance=tuple(d.get("acceptance") or ()),
            suggestions=tuple(Suggestion.from_dict(x) for x in (d.get("suggestions") or [])
                              if isinstance(x, dict)),
            notified=tuple(d.get("notified") or ()),
            last_signatures=tuple(sorted((str(k), str(v)) for k, v in
                                         (d.get("lastSignatures") or {}).items())),
            verify_cycles=int(d.get("verifyCycles") or 0),
            lifecycle=str(d.get("lifecycle") or ACTIVE),
            closed_at=str(d.get("closedAt") or ""),
            pending_interaction=str(d.get("pendingInteraction") or ""),
            interactions=tuple(Interaction.from_dict(x) for x in (d.get("interactions") or [])
                               if isinstance(x, dict)),
            approval_key=str(d.get("approvalKey") or ""),
            source=str(d.get("source") or "plan"), progress=str(d.get("progress") or ""),
            stalled=int(d.get("stalled") or 0),
            created_at=str(d.get("createdAt") or ""), updated_at=str(d.get("updatedAt") or ""))


# ─── store ───────────────────────────────────────────────────────────────────

class ManifestStore:
    def load(self, session_id: str) -> Optional[RunManifest]:
        """Manifesto da sessão, ou None. Arquivo corrompido lê como ausente.

        A diferença entre None e um manifesto vazio importa: ausente faz o verificador cair para
        evidência pura, e ele tem de dizer isso. Um vazio pareceria "nada a fazer".
        """
        dados = load_json(manifest_path(session_id), None)
        if not isinstance(dados, dict) or not dados.get("sessionId"):
            return None
        try:
            return RunManifest.from_dict(dados)
        except Exception:
            return None

    def open_runs(self) -> List[RunManifest]:
        """Execuções com trabalho ainda aberto, mais recentes primeiro.

        É o que permite a notificação do governor dizer QUAL tarefa foi interrompida em vez de
        anunciar uma pausa sem contexto. Execução fechada não entra: nomeá-la sugeriria que ela
        voltaria a andar.
        """
        # Rodada 10: fechamento logico vence fase pendente. Um manifesto COMPLETED/ABANDONED com
        # uma fase que o parser criou e ninguem concluiu continuava listado como aberto.
        return [m for m in self.all_runs() if m.pending() and m.lifecycle not in CLOSED_LIFECYCLES]

    def all_runs(self) -> List[RunManifest]:
        """Todos os manifestos legíveis, mais recentes primeiro."""
        try:
            arquivos = sorted(runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime,
                              reverse=True)
        except OSError:
            return []
        lidos = []
        for arquivo in arquivos:
            dados = load_json(arquivo, None)
            if not isinstance(dados, dict) or not dados.get("sessionId"):
                continue
            try:
                lidos.append(RunManifest.from_dict(dados))
            except Exception:
                continue
        return lidos

    def _lease(self, caminho: Path, *, lease_timeout: float = 5.0) -> FileLease:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        lease = FileLease("run-manifest", directory=caminho.parent, stale_after=30.0)
        if not lease.acquire(timeout=max(0.0, lease_timeout)):
            raise ManifestWriteError("outra gravacao do manifesto em andamento")
        return lease

    def _persist(self, manifesto: RunManifest, caminho: Path) -> RunManifest:
        """Grava e confirma. Chamar SEMPRE com o lease na mão."""
        selado = replace(manifesto, updated_at=_now())
        try:
            atomic_write_json(caminho, selado.to_dict(), mode=0o600)
        except Exception as erro:
            raise ManifestWriteError(f"falha ao gravar: {type(erro).__name__}: {erro}") from erro
        # A unica prova de persistencia e reler e comparar o CONTEUDO. Comparar so o carimbo de
        # tempo nao serve: `_now()` tem resolucao de segundo, e uma gravacao que nao fez nada
        # dentro do mesmo segundo passaria por confirmada. `_save_session_full` do guardiao
        # engolia a excecao e devolvia None, e uma gravacao perdida era anunciada como feita.
        confirmado = self.load(manifesto.session_id)
        if confirmado is None or confirmado.to_dict() != selado.to_dict():
            raise ManifestWriteError("o manifesto nao persistiu")
        return confirmado

    def _write(self, manifesto: RunManifest, *, lease_timeout: float = 5.0) -> RunManifest:
        caminho = manifest_path(manifesto.session_id)
        lease = self._lease(caminho, lease_timeout=lease_timeout)
        try:
            return self._persist(manifesto, caminho)
        finally:
            lease.release()

    def _mutate(self, session_id: str, funcao, *, lease_timeout: float = 5.0) -> RunManifest:
        """Load, mutação e escrita sob o MESMO lease.

        O load fora do lease era um lost update real (painel de concorrência, 2026-08-17):
        com o watchdog do daemon e o Stop hook mutando o MESMO manifesto de processos
        diferentes, quem lesse o snapshot antigo e escrevesse por último apagava a transição do
        outro — inclusive o `verify_cycles` que é o freio anti-loop deste arquivo. É o mesmo
        defeito que `gatekeeper.py:_remote_ask_write` documenta e já resolve deste jeito.
        """
        caminho = manifest_path(session_id)
        lease = self._lease(caminho, lease_timeout=lease_timeout)
        try:
            manifesto = self.load(session_id)
            if manifesto is None:
                raise ManifestWriteError(f"nenhum manifesto para a sessao {session_id}")
            novo = funcao(manifesto)
            if novo is manifesto:
                # Mutacao sem efeito nao regrava. `expire_interactions` roda de hora em hora no
                # daemon e devolvia o mesmo objeto; o `_persist` carimbava `updatedAt` mesmo assim,
                # e todo manifesto parecia fresco para sempre (Rodada 10, sessao morta na home).
                return manifesto
            return self._persist(novo, caminho)
        finally:
            lease.release()

    # ── abertura ─────────────────────────────────────────────────────────────
    def open_run(self, *, session_id: str, goal: str, plan_path: str,
                 phases: Sequence[dict], planned_tests: Sequence[str],
                 acceptance: Sequence[str], approval_key: str = "") -> RunManifest:
        """Abre ou reabre a execução. Reabrir o MESMO plano preserva o progresso.

        Reabrir com um plano diferente começa de novo: é execução nova, e carregar status de
        fases de outro plano seria inventar progresso.
        """
        assinatura = _signature(f"{plan_path}|{'|'.join(p.get('id', '') for p in phases)}")
        atual = self.load(session_id)
        # O arquivo e os ids ("fase-1") se repetem entre planos: objetivo e títulos dizem se é o mesmo.
        titulos = [str(p.get("title") or p.get("id")) for p in phases]
        if (atual is not None and atual.plan_signature == assinatura and atual.goal == goal
                and [f.title for f in atual.phases] == titulos):
            # Mesmo plano: o progresso fica. A chave da aprovação é gravada se ainda faltava —
            # manifesto aberto à mão não tem chave, e sem ela o bootstrap reabriria a cada evento.
            if approval_key and atual.approval_key != approval_key:
                return self.bind_approval(session_id, approval_key)
            return atual
        novas = tuple(Phase(id=str(p.get("id")), title=str(p.get("title") or p.get("id")))
                      for p in phases)
        # Sugestões sobrevivem a uma execução nova na mesma sessão: uma decisão sua não deixa de
        # valer porque o plano mudou. O livro de avisos não: a conclusão do plano novo é outra.
        return self._write(RunManifest(
            session_id=session_id, goal=goal, plan_path=plan_path,
            plan_signature=assinatura, state=RUNNING, phases=novas,
            tests=tuple(TestRun(command=c) for c in planned_tests),
            acceptance=tuple(acceptance),
            suggestions=atual.suggestions if atual else (),
            approval_key=approval_key,
            created_at=_now()))

    def open_request(self, session_id: str, items: Sequence[str]) -> Optional[RunManifest]:
        """Abre o controle de um pedido em lista. None quando um plano aprovado está em andamento.

        Um segundo pedido soma ao que o primeiro deixou aberto: pedir mais não cancela o que falta.
        """
        caminho = manifest_path(session_id)
        lease = self._lease(caminho)
        try:
            atual = self.load(session_id)
            ativo = atual is not None and atual.lifecycle == ACTIVE and bool(atual.pending())
            if ativo and atual.source != "request":
                return None
            # Ja entregue ao dono como incompleta: a lista nova nao carrega a antiga.
            ativo = ativo and "PENDING_AFTER_RESUME" not in atual.notified
            titulos = [p.title for p in atual.pending()] if ativo else []
            titulos = list(dict.fromkeys(titulos + [str(i) for i in items]))
            fases = tuple(Phase(id=f"item-{n}", title=t) for n, t in enumerate(titulos, 1))
            return self._persist(RunManifest(
                session_id=session_id, goal=titulos[0], source="request", phases=fases,
                plan_signature=_signature(f"|{'|'.join(p.id for p in fases)}"),
                suggestions=atual.suggestions if atual else (),
                # O que falta comecou antes: a evidencia dele tambem vale.
                created_at=atual.created_at if ativo else _now()), caminho)
        finally:
            lease.release()

    # ── fases ────────────────────────────────────────────────────────────────
    def record_phase(self, session_id: str, phase_id: str, status: str, *,
                     evidence: Sequence[str] = (), error: str = "", note: str = "",
                     lease_timeout: float = 5.0) -> RunManifest:
        if status not in PHASE_STATUSES:
            raise ValueError(f"status invalido: {status}")

        def aplicar(m: RunManifest) -> RunManifest:
            alvo = m.phase(phase_id)
            if alvo is None:
                # Recusar e o ponto: gravar status nao pode CRIAR fase, senao o verificador
                # ganharia como ampliar o proprio escopo.
                raise KeyError(f"fase desconhecida: {phase_id}")
            atualizada = replace(
                alvo, status=status,
                evidence=tuple(evidence) if evidence else alvo.evidence,
                attempts=alvo.attempts + 1 if error else alvo.attempts,
                last_error=error or ("" if status == "done" else alvo.last_error),
                error_signature=_signature(error) if error else (
                    "" if status == "done" else alvo.error_signature),
                note=str(note)[:300],
                updated_at=_now())
            return replace(m, phases=tuple(atualizada if p.id == phase_id else p
                                           for p in m.phases))

        return self._mutate(session_id, aplicar, lease_timeout=lease_timeout)

    # ── testes ───────────────────────────────────────────────────────────────
    def record_test(self, session_id: str, command: str, *, exit_code: Optional[int],
                    summary: str = "", status: str = "", runner: str = "", at: str = "") -> RunManifest:
        """`runner` marca o resultado lido do transcript: a execução nova do mesmo programa substitui a
        anterior, e uma falha dele volta como trabalho a fazer em vez de encerrar como FAILED."""
        if not status:
            status = "passed" if exit_code == 0 else "failed"
        if status not in TEST_STATUSES:
            raise ValueError(f"status invalido: {status}")

        def aplicar(m: RunManifest) -> RunManifest:
            registro = TestRun(command=command, status=status, exit_code=exit_code,
                               summary=summary, at=at or _now(), runner=runner)
            if registro in m.tests:
                return m
            if runner:
                return replace(m, tests=tuple(t for t in m.tests if t.runner != runner) + (registro,))
            if m.test(command) is None:
                # Rodar mais do que o previsto e legitimo.
                return replace(m, tests=m.tests + (registro,))
            return replace(m, tests=tuple(registro if t.command == command else t
                                          for t in m.tests))

        return self._mutate(session_id, aplicar)

    # ── sugestões ────────────────────────────────────────────────────────────
    def open_notes(self, session_id: str) -> None:
        """Sessão sem plano nem lista: um manifesto já fechado, só para guardar as sugestões."""
        caminho = manifest_path(session_id)
        lease = self._lease(caminho)
        try:
            if self.load(session_id) is None:
                self._persist(RunManifest(session_id=session_id, source="suggestions", state=COMPLETED,
                                          lifecycle=COMPLETED, created_at=_now(), closed_at=_now()), caminho)
        finally:
            lease.release()

    def add_suggestion(self, session_id: str, *, title: str, why: str = "",
                       impact: str = "", risk: str = "", priority: str = "",
                       effort: str = "", group: str = "") -> RunManifest:
        identificador = _slug(f"{title}|{group}")

        def aplicar(m: RunManifest) -> RunManifest:
            if any(s.id == identificador for s in m.suggestions):
                # Ja existe. Se voce ja decidiu sobre ela, a decisao vale — readicionar nao
                # devolve para `pending`, porque isso ignoraria uma negativa sua.
                return m
            nova = Suggestion(id=identificador, title=title, why=why, impact=impact,
                              risk=risk, priority=priority, effort=effort, group=group)
            return replace(m, suggestions=m.suggestions + (nova,))

        return self._mutate(session_id, aplicar)

    def decide_suggestion(self, session_id: str, suggestion_id: Union[str, Sequence[str]], decision: str, *,
                          chat_id: str = "", only: Sequence[str] = ()) -> RunManifest:
        """Uma ou varias, todas ou nenhuma. `only`: estados de partida aceitos; fora deles, KeyError."""
        ids = (suggestion_id,) if isinstance(suggestion_id, str) else tuple(suggestion_id)
        if decision not in SUGGESTION_STATUSES:
            raise ValueError(f"decisao invalida: {decision}")

        def aplicar(m: RunManifest) -> RunManifest:
            aceitas = {s.id for s in m.suggestions if not only or s.status in only}
            if not set(ids) <= aceitas:
                raise KeyError(f"sugestao desconhecida ou ja decidida: {sorted(set(ids) - aceitas)}")
            return replace(m, suggestions=tuple(
                replace(s, status=decision, authorised=(decision == "approved"), decided_by=str(chat_id),
                        decided_at=_now()) if s.id in ids else s for s in m.suggestions))

        return self._mutate(session_id, aplicar)

    # ── livro de notificações ────────────────────────────────────────────────
    def claim_notification(self, session_id: str, key: str) -> bool:
        """Reivindica o direito de enviar. False quando já foi reivindicado.

        A reivindicação vem ANTES do envio, deliberadamente: reiniciar entre reivindicar e
        enviar reenvia uma vez, e reiniciar depois não reenvia. Perder a notificação é pior que
        duplicá-la, e `release_notification` existe para o caso em que o envio falha de verdade.
        """
        # Load e escrita sob o MESMO lease (mesmo lost update do `_mutate`, corrigido junto):
        # dois processos reivindicando ao mesmo tempo liam ambos "não reivindicado" e os dois
        # enviavam — ou, pior, um claim concorrente de OUTRA chave era apagado pela escrita
        # baseada no snapshot velho.
        try:
            caminho = manifest_path(session_id)
            lease = self._lease(caminho)
            try:
                manifesto = self.load(session_id)
                if manifesto is None or key in manifesto.notified:
                    return False
                self._persist(replace(manifesto, notified=manifesto.notified + (key,)), caminho)
                return True
            finally:
                lease.release()
        except ManifestWriteError:
            return False

    def release_notification(self, session_id: str, key: str) -> bool:
        """Devolve o direito de reenviar. False quando a chave FICOU PRESA (escrita falhou).

        O False importa (SUB-ETAPA-B-20260814-01-09): uma chave presa cala todos os vereditos
        seguintes daquela família em silêncio — medido: 9 `BLOCKED` mudos numa sessão. O
        chamador decide o que fazer com a falha; engoli-la aqui foi o que a tornou invisível."""
        try:
            self._mutate(session_id, lambda m: replace(
                m, notified=tuple(k for k in m.notified if k != key)))
            return True
        except (ManifestWriteError, KeyError):
            return False

    def record_signatures(self, session_id: str, signatures: dict) -> RunManifest:
        """Guarda as assinaturas desta volta para a próxima poder compará-las."""
        limpas = tuple(sorted((str(k), str(v)) for k, v in (signatures or {}).items() if v))
        return self._mutate(session_id, lambda m: replace(m, last_signatures=limpas))

    def note_progress(self, session_id: str, mark: str) -> int:
        """Compara o andamento com o da última devolução. Devolve quantas seguidas não mudaram nada."""
        return self._mutate(session_id, lambda m: replace(m, stalled=m.stalled + 1) if m.progress == mark
                            else replace(m, progress=mark, stalled=0, verify_cycles=0)).stalled

    def clear_stall(self, session_id: str) -> RunManifest:
        """O dono mandou continuar: as devoluções voltam a valer."""
        return self._mutate(session_id, lambda m: replace(m, progress="", stalled=0)
                            if m.stalled or m.progress else m)

    def bump_verify_cycle(self, session_id: str) -> int:
        manifesto = self._mutate(session_id, lambda m: replace(
            m, verify_cycles=m.verify_cycles + 1))
        return manifesto.verify_cycles

    def set_state(self, session_id: str, state: str) -> RunManifest:
        """Aplica a transição validada pela tabela de `run_state`.

        Uma transição fora da tabela levanta `InvalidTransition` e fica registrada. Gravar o
        estado impossível em silêncio é o que faria o defeito aparecer três telas depois, longe
        de onde ele nasceu.
        """
        from . import run_state

        def registrar(detalhe: dict) -> None:
            try:
                from .telemetry import record_event
                record_event("run_state_invalid_transition",
                             {"sessionId": session_id[:12], "from": detalhe.get("from"),
                              "to": detalhe.get("to")})
            except Exception:
                pass

        def aplicar(m: RunManifest) -> RunManifest:
            return replace(m, state=run_state.transition(m.state, state, recorder=registrar))

        return self._mutate(session_id, aplicar)

    # ── ciclo de vida do arquivo ─────────────────────────────────────────────
    def bind_approval(self, session_id: str, approval_key: str) -> RunManifest:
        """Amarra o manifesto à aprovação que o originou. Idempotente."""
        def aplicar(m: RunManifest) -> RunManifest:
            return m if m.approval_key == approval_key else replace(m, approval_key=approval_key)

        return self._mutate(session_id, aplicar)

    def set_pending_interaction(self, session_id: str, interaction_id: str) -> RunManifest:
        """Marca (ou limpa, com string vazia) a interação que está segurando a execução."""
        def aplicar(m: RunManifest) -> RunManifest:
            return replace(m, pending_interaction=str(interaction_id or ""))

        return self._mutate(session_id, aplicar)

    def record_interaction(self, session_id: str, *, interaction_id: str, type: str,
                           description: str = "", options: Sequence[str] = (),
                           channel: str = "", status: str = "WAITING_REMOTE") -> RunManifest:
        """Abre (ou reabre com novo status) uma interacao. Idempotente pelo id.

        `pending_interaction` passa a apontar para ela quando o status e aberto: e esse ponteiro que
        o verificador de encerramento le, e mante-lo derivado daqui evita duas verdades sobre a
        mesma pergunta.
        """
        if type not in INTERACTION_TYPES:
            raise ValueError(f"tipo de interacao invalido: {type}")
        if status not in INTERACTION_STATUSES:
            raise ValueError(f"estado de interacao invalido: {status}")
        from .redaction import redact_value

        def limpar(texto: str) -> str:
            try:
                return redact_value(str(texto))[:400]
            except Exception:
                # Redacao indisponivel: melhor guardar nada do que guardar o cru.
                return "(descricao omitida)"

        def aplicar(m: RunManifest) -> RunManifest:
            atual = m.interaction(interaction_id)
            nova = Interaction(
                id=interaction_id, type=type, status=status,
                description=limpar(description),
                options=tuple(limpar(o) for o in options), channel=str(channel or ""),
                created_at=(atual.created_at if atual is not None else _now()),
                resolution=(atual.resolution if atual is not None else ""),
                resolved_at=(atual.resolved_at if atual is not None else ""),
                paused_phases=(atual.paused_phases if atual is not None else ())
                + (tuple(f.id for f in m.phases if f.status == "running") if status in INTERACTION_OPEN_STATUSES else ()))
            if atual == nova and m.pending_interaction == (interaction_id if nova.is_open()
                                                          else m.pending_interaction):
                return m
            outras = tuple(i for i in m.interactions if i.id != interaction_id)
            # Cap: o manifesto e lido inteiro a cada `Stop`. Historico ilimitado de interacoes
            # transformaria o caminho mais frequente da suite num arquivo que so cresce.
            mantidas = (outras + (nova,))[-INTERACTION_CAP:]
            pendente = interaction_id if nova.is_open() else m.pending_interaction
            fases = _fases_esperando(m.phases) if nova.is_open() else m.phases
            return replace(m, interactions=mantidas, pending_interaction=pendente, phases=fases)

        return self._mutate(session_id, aplicar)

    def resolve_interaction(self, session_id: str, interaction_id: str, *, status: str,
                            resolution: str = "") -> RunManifest:
        """Fecha a interacao e libera o ponteiro. Idempotente: fechar duas vezes nao muda nada."""
        if status not in INTERACTION_STATUSES:
            raise ValueError(f"estado de interacao invalido: {status}")

        def aplicar(m: RunManifest) -> RunManifest:
            atual = m.interaction(interaction_id)
            if atual is None:
                # Sem registro nao invento interacao. Mas o ponteiro solto e liberado: deixa-lo
                # preso a um id que nao existe travaria o encerramento sem nada a mostrar.
                if m.pending_interaction == interaction_id:
                    return replace(m, pending_interaction="")
                return m
            fechada = replace(atual, status=status, resolution=str(resolution or "")[:200],
                              resolved_at=atual.resolved_at or _now())
            outras = tuple(i for i in m.interactions if i.id != interaction_id)
            pendente = "" if m.pending_interaction == interaction_id else m.pending_interaction
            # Só volta a andar quando NADA mais está esperando. Com duas interações abertas, fechar
            # uma delas não retoma a fase — a outra continua sendo motivo para parar.
            todas = outras + (fechada,)
            restantes = [i for i in todas if i.is_open()]
            if pendente or restantes:
                return replace(m, interactions=todas, pending_interaction=pendente)
            # Retoma só o que as perguntas pausaram, e esquece a lista: uma interação antiga não
            # pode reabrir depois uma fase que alguém marcou como esperando o dono.
            pausadas = [fid for i in todas for fid in i.paused_phases]
            todas = tuple(replace(i, paused_phases=()) if i.paused_phases else i for i in todas)
            return replace(m, interactions=todas, pending_interaction=pendente,
                           phases=_fases_retomadas(m.phases, pausadas))

        return self._mutate(session_id, aplicar)

    def expire_interactions(self, session_id: str, *, now: Optional[float] = None) -> List[str]:
        """Fecha como `EXPIRED` as interacoes abertas ha tempo demais. Devolve os ids fechados.

        A leitura ja as ignora por idade, entao isto nao muda veredito — muda o REGISTRO, que
        continuaria dizendo `WAITING_REMOTE` num relatorio de saude e num support bundle. Estado que
        mente sobre si mesmo custa a proxima investigacao.
        """
        fechados: List[str] = []

        def aplicar(m: RunManifest) -> RunManifest:
            presas = m.stale_interactions(now=now)
            if not presas:
                return m
            ids = {i.id for i in presas}
            fechados.extend(sorted(ids))
            novas = tuple(
                replace(i, status=EXPIRED_INTERACTION, resolved_at=i.resolved_at or _now(),
                        resolution=i.resolution or "expirada: processo encerrado sem fechar")
                if i.id in ids else i
                for i in m.interactions)
            pendente = "" if m.pending_interaction in ids else m.pending_interaction
            return replace(m, interactions=novas, pending_interaction=pendente)

        self._mutate(session_id, aplicar)
        return fechados

    def sweep_abandoned(self, *, idle_days: float = 3.0, current_session: str = "",
                        dry_run: bool = True) -> dict:
        """Marca como ABANDONED execucoes ativas sem atualizacao ha `idle_days`.

        Sem isto nada nunca fecha: `close_run` seria chamado apenas no encerramento bem-sucedido, e
        toda execucao interrompida ficaria ACTIVE para sempre — com `prune` recusando remove-la
        corretamente, e portanto acumulando arquivos sem fim.

        Fechar aqui e logico, nao fisico: o arquivo continua legivel, e `prune` ainda exige retencao.
        """
        limite = time.time() - max(0.0, float(idle_days)) * 86400.0
        marcados: List[dict] = []
        try:
            arquivos = sorted(runs_dir().glob("*.json"))
        except OSError:
            arquivos = []
        for arquivo in arquivos:
            dados = load_json(arquivo, None)
            if not isinstance(dados, dict) or not dados.get("sessionId"):
                continue
            try:
                manifesto = RunManifest.from_dict(dados)
            except Exception:
                continue
            if manifesto.lifecycle != ACTIVE:
                continue
            if current_session and manifesto.session_id == current_session:
                continue
            try:
                if arquivo.stat().st_mtime > limite:
                    continue
            except OSError:
                continue
            marcados.append({"file": arquivo.name, "session": manifesto.session_id,
                             "openPhases": len(manifesto.pending())})
            if not dry_run:
                try:
                    self.close_run(manifesto.session_id, ABANDONED)
                except Exception:
                    marcados.pop()
        return {"dryRun": dry_run, "marked": marcados, "idleDays": idle_days}

    def close_run(self, session_id: str, lifecycle: str) -> RunManifest:
        """Fechamento LÓGICO. É `closed_at` que autoriza remoção física depois.

        Fechar não apaga: uma execução fechada continua legível, e é isso que permite dizer
        "terminou assim" em vez de "não sei, o arquivo não está mais aqui".
        """
        if lifecycle not in CLOSED_LIFECYCLES:
            raise ValueError(f"ciclo de vida de fechamento invalido: {lifecycle}")

        def aplicar(m: RunManifest) -> RunManifest:
            if m.lifecycle in CLOSED_LIFECYCLES:
                # Já fechado: o primeiro fechamento é o que valeu. Reescrever `closed_at` faria a
                # retenção reiniciar a cada chamada repetida.
                return m
            return replace(m, lifecycle=lifecycle, closed_at=_now())

        return self._mutate(session_id, aplicar)

    def reopen(self, session_id: str) -> RunManifest:
        """Volta a ACTIVE. Existe para o caso de fechamento por engano — retomar trabalho fechado
        sem isto exigiria apagar o arquivo, que é justamente o que a proteção impede."""
        def aplicar(m: RunManifest) -> RunManifest:
            return replace(m, lifecycle=ACTIVE, closed_at="")

        return self._mutate(session_id, aplicar)

    def protected(self, manifesto: RunManifest, *, current_session: str = "") -> str:
        """Motivo pelo qual este manifesto NÃO pode ser removido, ou string vazia.

        Uma função só, consultada tanto pela simulação quanto pela remoção: se a simulação e a
        remoção respondessem por caminhos diferentes, `--dry-run` deixaria de ser previsão.
        """
        if manifesto.lifecycle == ACTIVE:
            return "execucao ativa (sem fechamento logico)"
        if not manifesto.closed_at:
            return "sem closed_at: fechamento nao registrado"
        if current_session and manifesto.session_id == current_session:
            return "manifesto da sessao atual"
        if manifesto.pending_interaction:
            return f"interacao pendente ({manifesto.pending_interaction})"
        abertas = manifesto.open_interactions()
        if abertas:
            return f"{len(abertas)} interacao(oes) aberta(s)"
        aguardando = [s for s in manifesto.suggestions if s.status in ("pending", "deferred")]
        if aguardando:
            # Sugestao pendente e decisao sua que ainda nao foi tomada. Apagar o arquivo apagaria
            # a pergunta junto.
            return f"{len(aguardando)} sugestao(oes) pendente(s)"
        if manifesto.pending():
            return f"{len(manifesto.pending())} fase(s) ainda aberta(s)"
        return ""

    def prune(self, *, older_than_days: float = 14.0, current_session: str = "",
              include_completed: bool = False, include_cancelled: bool = False,
              dry_run: bool = True) -> dict:
        """Remove manifestos fechados e vencidos. Por padrão **simula** e não remove nada.

        `dry_run=True` é o default de propósito: uma rotina de limpeza que apaga por omissão é
        exatamente como trabalho vivo desaparece. Quem quer remover diz que quer.
        """
        limite = time.time() - max(0.0, float(older_than_days)) * 86400.0
        permitidos = {ABANDONED, EXPIRED}
        if include_completed:
            permitidos.add(COMPLETED)
        if include_cancelled:
            permitidos.add(CANCELLED)

        removidos: List[dict] = []
        preservados: List[dict] = []
        try:
            arquivos = sorted(runs_dir().glob("*.json"))
        except OSError:
            arquivos = []

        for arquivo in arquivos:
            dados = load_json(arquivo, None)
            if not isinstance(dados, dict) or not dados.get("sessionId"):
                # Arquivo que não é manifesto não é assunto desta rotina. Apagar o desconhecido
                # seria a limpeza decidindo sobre dado que ela não entende.
                preservados.append({"file": arquivo.name, "reason": "nao e manifesto"})
                continue
            try:
                manifesto = RunManifest.from_dict(dados)
            except Exception:
                preservados.append({"file": arquivo.name, "reason": "ilegivel"})
                continue

            motivo = self.protected(manifesto, current_session=current_session)
            if motivo:
                preservados.append({"file": arquivo.name, "session": manifesto.session_id,
                                    "reason": motivo})
                continue
            if manifesto.lifecycle not in permitidos:
                preservados.append({"file": arquivo.name, "session": manifesto.session_id,
                                    "reason": f"{manifesto.lifecycle} exige flag explicita"})
                continue
            try:
                antigo = arquivo.stat().st_mtime <= limite
            except OSError:
                antigo = False
            if not antigo:
                preservados.append({"file": arquivo.name, "session": manifesto.session_id,
                                    "reason": f"dentro da retencao de {older_than_days:g}d"})
                continue

            registro = {"file": arquivo.name, "session": manifesto.session_id,
                        "lifecycle": manifesto.lifecycle, "closedAt": manifesto.closed_at}
            if not dry_run:
                try:
                    arquivo.unlink()
                except OSError as erro:
                    preservados.append({"file": arquivo.name, "session": manifesto.session_id,
                                        "reason": f"falha ao remover: {erro}"})
                    continue
            removidos.append(registro)

        return {"dryRun": dry_run, "removed": removidos, "kept": preservados,
                "olderThanDays": older_than_days}
