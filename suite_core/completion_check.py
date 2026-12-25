"""Veredito de encerramento: confronto entre o manifesto e o disco.

`verify()` é pura e não tem rede nem LLM. Ela recebe o manifesto (o que eu disse que ia fazer) e
uma `Evidence` (o que o disco mostra) e devolve estado, motivos e a lista do que foi olhado. A
LLM pode propor sugestões e redigir texto; ela não pode declarar conclusão, porque o estado sai
desta função.

O caso que justifica o módulo:

    manifesto=done  +  evidência confirma   →  COMPLETED
    manifesto=done  +  evidência nega       →  BLOCKED
    fase aberta                             →  PENDING_WORK
    manifesto ausente                       →  só evidência, e `mode` diz isso

Precedência é deliberada e vem antes de qualquer conclusão: cancelamento, pausa do governor,
subagente vivo, tarefa em segundo plano e permissão pendente. Nenhum deles é fim de trabalho, e
tratar "ninguém está executando" como conclusão é exatamente o defeito que este verificador
existe para não repetir.

**Uma evidência prevista no plano não foi implementada, de propósito.** A varredura do log do
guardião por erro não resolvido: das 43 linhas com marcador de falha no log real desta máquina,
todas as 148 ocorrências de "falhou" são `[CHAIN]`/`[SR]` — queda de backend por quota, com
fallback bem-sucedido em seguida. Popular `unresolved_errors` a partir disso daria `BLOCKED` em
toda execução. O campo continua existindo e `verify()` o respeita, para que o hook possa injetar
erro de verdade quando tiver um; `collect()` não o inventa a partir de ruído de fallback.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

from .i18n import tr
from .paths import config_base_dir
from .run_manifest import PHASE_STATUSES, Phase, RunManifest

# ─── estados ─────────────────────────────────────────────────────────────────
COMPLETED = "COMPLETED"
COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
COMPLETED_PENDING_SUGGESTIONS = "COMPLETED_PENDING_SUGGESTIONS"
PENDING_WORK = "PENDING_WORK"
WAITING_SUBAGENT = "WAITING_SUBAGENT"
WAITING_TOOL = "WAITING_TOOL"
WAITING_USER = "WAITING_USER"
PAUSED_BY_GOVERNOR = "PAUSED_BY_GOVERNOR"
BLOCKED = "BLOCKED"
FAILED = "FAILED"
CANCELLED = "CANCELLED"

ALL_STATES = frozenset({
    COMPLETED, COMPLETED_WITH_WARNINGS, COMPLETED_PENDING_SUGGESTIONS, PENDING_WORK,
    WAITING_SUBAGENT, WAITING_TOOL, WAITING_USER, PAUSED_BY_GOVERNOR, BLOCKED, FAILED,
    CANCELLED,
})
TERMINAL_SUCCESS = frozenset({COMPLETED, COMPLETED_WITH_WARNINGS, COMPLETED_PENDING_SUGGESTIONS})

MODE_MANIFEST = "manifest"
MODE_EVIDENCE_ONLY = "evidence_only"

# Tetos contra o laço `execução → verificação → retomada → mesma falha`. A assinatura do erro
# corta antes disto: repetir a mesma falha não precisa esgotar tentativa.
MAX_PHASE_ATTEMPTS = 2
MAX_RUN_CYCLES = 5
# Um pedido de permissão mais velho que isto não está mais sendo esperado — o guardião já teria
# expirado o teclado. Sem o corte, um registro `pending` esquecido travaria o veredito para sempre.
PENDING_ASK_MAX_AGE_S = 900.0


# ─── evidência ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Evidence:
    """Fatos do disco e do payload. Nada aqui é opinião, e nada aqui vem de LLM."""

    complete: bool = True
    failures: Tuple[str, ...] = ()          # impediram a coleta: o veredito não é confiável
    notes: Tuple[str, ...] = ()             # limitações de detecção, para auditoria
    background_tasks: Tuple[str, ...] = ()   # já filtradas: só as que ainda dão sinal de vida
    # Reportadas pelo harness mas sem sinal de vida dentro da janela. Ficam registradas para o
    # aviso poder dizer o que foi ignorado — descartar em silêncio seria trocar um modo de falha
    # invisível por outro.
    stale_background_tasks: Tuple[str, ...] = ()
    session_crons: Tuple[str, ...] = ()
    missing_files: Tuple[str, ...] = ()
    changed_files: Tuple[str, ...] = ()
    new_markers: Tuple[str, ...] = ()
    unresolved_errors: Tuple[str, ...] = ()
    governor_paused: bool = False
    governor_reason: str = ""
    governor_reset_at: str = ""
    live_subagents: int = 0
    subagent_detection_reliable: bool = False
    pending_permission: str = ""
    cancelled: bool = False
    # Fases `done` cuja prova nao se confirma, com o motivo; e codigo mudado sem verificacao depois.
    unproven: Tuple[Tuple[str, str], ...] = ()
    unverified_edit: bool = False
    actions: int = 0                         # edicoes, commits e chamadas externas desde a abertura
    tests: Tuple[Tuple[str, str, bool, float], ...] = ()   # ver `run_evidence.RunEvidence.tests`


@dataclass(frozen=True)
class Verdict:
    state: str
    mode: str = MODE_MANIFEST
    reasons: Tuple[str, ...] = ()
    warnings: Tuple[str, ...] = ()
    evidence_considered: Tuple[str, ...] = ()
    pending_phases: Tuple[Phase, ...] = ()
    pending_tests: Tuple[str, ...] = ()
    pending_suggestions: int = 0
    changed_files: Tuple[str, ...] = ()
    resumable: bool = False

    def is_success(self) -> bool:
        return self.state in TERMINAL_SUCCESS


# ─── veredito ────────────────────────────────────────────────────────────────

def verify(manifest: Optional[RunManifest], evidence: Evidence, *,
           previous_signatures: Optional[Dict[str, str]] = None,
           max_phase_attempts: int = MAX_PHASE_ATTEMPTS,
           max_run_cycles: int = MAX_RUN_CYCLES) -> Verdict:
    """Estado final da execução, com motivo e evidência listados.

    `previous_signatures` mapeia fase → assinatura do erro da volta anterior. Assinatura igual
    significa que a retomada não mudou nada, e insistir seria o laço infinito.
    """
    olhado = list(_audit_lines(manifest, evidence))
    modo = MODE_MANIFEST if manifest is not None else MODE_EVIDENCE_ONLY
    avisos = []
    if evidence.stale_background_tasks:
        # Declarar o encerramento enquanto o harness ainda jura que ha tarefa rodando e uma
        # afirmacao forte, e quem le "concluido" precisa saber sobre o que ela passou por cima.
        # Descartar em silencio trocaria um modo de falha invisivel por outro.
        from .async_watch import describe as _descrever_obsoletas
        avisos.append(_descrever_obsoletas(evidence.stale_background_tasks))
    base = dict(mode=modo, evidence_considered=tuple(olhado),
                changed_files=tuple(evidence.changed_files))

    def veredito(state: str, *motivos: str, resumable: bool = False, **extra) -> Verdict:
        return Verdict(state=state, reasons=tuple(m for m in motivos if m),
                       warnings=tuple(avisos), resumable=resumable, **base, **extra)

    # ── o que não é fim, em ordem de precedência ─────────────────────────────
    if evidence.cancelled:
        return veredito(CANCELLED, tr("a execução foi cancelada", "the run was cancelled"))

    if evidence.governor_paused:
        # Pausa não é fim, nem com fase pendente nem com teste vermelho. E quem retoma da pausa é
        # o governor, então o verificador não se declara retomável aqui.
        motivo = (tr("pausado pelo governor: ", "paused by the governor: ")
                  + (evidence.governor_reason or tr("motivo não informado", "no reason given")))
        if evidence.governor_reset_at:
            motivo += tr(" (reset previsto {quando})", " (expected reset {quando})",
                         quando=evidence.governor_reset_at)
        return veredito(PAUSED_BY_GOVERNOR, motivo)

    if evidence.live_subagents > 0:
        if not evidence.subagent_detection_reliable:
            # A sonda não confirmou `isSidechain`. Enquanto não confirmar, contagem positiva vale
            # como espera e o aviso diz que o número é indicativo.
            avisos.append(tr("detecção de subagente não confirmada: {n} observado(s) por heurística",
                             "subagent detection not confirmed: {n} seen by heuristic",
                             n=evidence.live_subagents))
        return veredito(WAITING_SUBAGENT,
                        tr("{n} subagente(s) ainda em execução", "{n} subagent(s) still running",
                           n=evidence.live_subagents))

    ocupado = tuple(evidence.background_tasks) + tuple(evidence.session_crons)
    if ocupado:
        return veredito(WAITING_TOOL, tr("trabalho assíncrono em andamento: ",
                                         "async work in progress: ") + ", ".join(ocupado))

    if evidence.pending_permission:
        # Retomar por cima de uma permissão pendente contornaria a autorização.
        return veredito(WAITING_USER,
                        tr("aguardando sua decisão: ", "waiting for your decision: ")
                        + evidence.pending_permission)

    # ── a coleta tem de ser confiável antes de qualquer conclusão ────────────
    if not evidence.complete or evidence.failures:
        return veredito(BLOCKED, tr("a evidência não pôde ser coletada: ",
                                    "the evidence could not be collected: ")
                        + "; ".join(evidence.failures
                                    or (tr("motivo não informado", "no reason given"),)))

    if evidence.unresolved_errors:
        return veredito(BLOCKED, tr("erro não resolvido: ", "unresolved error: ")
                        + "; ".join(evidence.unresolved_errors))

    # ── sem manifesto: evidência pura, e o estado diz isso ───────────────────
    if manifest is None:
        avisos.append(tr("sem manifesto de execução: veredito por evidência apenas, o escopo "
                         "declarado não foi verificado",
                         "no run manifest: verdict from evidence only, the declared scope was "
                         "not checked"))
        avisos.extend(_marker_warnings(evidence))
        return veredito(COMPLETED_WITH_WARNINGS,
                        tr("nenhum indício de trabalho pendente no disco",
                           "no sign of pending work on disk"))

    # ── manifesto × evidência ────────────────────────────────────────────────
    if not manifest.scope_intact():
        # A lista de fases mudou por fora do store. É exatamente assim que o verificador
        # ampliaria o próprio escopo, então nada é concluído e nada é retomado.
        return veredito(BLOCKED, tr(
            "a lista de fases não corresponde ao escopo gravado na abertura da execução: nada é "
            "retomado sobre escopo alterado",
            "the phase list does not match the scope recorded when the run opened: nothing is "
            "resumed on a changed scope"))

    desconhecidas = [f.id for f in manifest.phases if f.status not in PHASE_STATUSES]
    if desconhecidas:
        # Estado desconhecido é BLOCKED, nunca COMPLETED.
        return veredito(BLOCKED, tr("fase em estado desconhecido: ",
                                    "phase in unknown state: ") + ", ".join(desconhecidas))

    reprovados = [t for t in manifest.tests if t.status == "failed" and not t.runner]
    if reprovados:
        # Vem antes da retomada: empilhar fase nova sobre teste vermelho constrói sobre base
        # quebrada.
        return veredito(FAILED, tr("teste obrigatório falhou: ", "required test failed: ") + "; ".join(
            tr("{comando} (saída {codigo})", "{comando} (exit {codigo})",
               comando=t.command, codigo=t.exit_code) for t in reprovados))

    # Espera declarada no manifesto. Vem depois de escopo e teste vermelho — que sao mais graves —
    # e antes da retomada, porque retomar sozinho sobre uma pergunta aberta responderia por voce.
    # As duas fontes sao estruturadas de proposito: `pending_interaction` e um id gravado por quem
    # criou a interacao, e `waiting_user` e um status de fase. Nenhuma delas le a ultima mensagem do
    # assistente nem procura "?" — heuristica de prosa transformaria qualquer frase interrogativa em
    # bloqueio, e qualquer pergunta sem interrogacao em conclusao falsa.
    abertas = manifest.open_interactions()
    # O PONTEIRO so bloqueia se apontar para uma interacao que ainda esta viva. Ele sozinho ja
    # bloqueou indevidamente: o `finally` que fecha a interacao nao roda quando o processo e morto,
    # e o ponteiro ficava apontando para um registro preso — WAITING_USER para sempre, que e
    # literalmente pior que nao ter registro nenhum.
    pendente = manifest.pending_interaction
    if pendente and any(i.id == pendente for i in abertas):
        return veredito(WAITING_USER, tr("interação aguardando resolução: {id}",
                                         "interaction awaiting resolution: {id}", id=pendente))
    if abertas:
        # O ponteiro cobre a interação corrente; a lista cobre o caso de o processo que a abriu ter
        # morrido antes de fechá-la. `DELEGATED_TERMINAL` não conta como aberta, de propósito: o
        # prompt nativo resolve dentro da chamada de ferramenta e ninguém marcaria a resolução.
        return veredito(WAITING_USER, tr("interação(ões) sem resolução: ",
                                         "unresolved interaction(s): ") + ", ".join(
            f"{i.type}:{i.id}" for i in abertas[:4]))
    esperando = [f.id for f in manifest.phases if f.status == "waiting_user"]
    if esperando:
        return veredito(WAITING_USER, tr("fase aguardando sua decisão: ",
                                         "phase waiting for your decision: ") + ", ".join(esperando))

    contradicoes = _contradictions(manifest, evidence)
    if contradicoes:
        # O manifesto é minha palavra; o disco é o fato. Retomar sozinho esconderia a divergência.
        return veredito(BLOCKED, tr("fase marcada como concluída sem a evidência declarada: ",
                                    "phase marked done without the declared evidence: ")
                        + "; ".join(contradicoes))

    motivos = dict(evidence.unproven)
    pendentes = tuple(replace(f, status="running", last_error=motivos[f.id]) if f.id in motivos else f
                      for f in manifest.phases if f.is_open() or f.id in motivos)
    orfas = tuple(a for a in evidence.missing_files if not _declared_anywhere(manifest, a))
    if orfas:
        avisos.append(tr("arquivo ausente fora do escopo declarado: ",
                         "missing file outside the declared scope: ") + ", ".join(orfas))

    repetidas = _repeated_failures(pendentes, previous_signatures or {})
    if repetidas:
        return veredito(BLOCKED, tr("a retomada não mudou nada, mesma falha repetida em: ",
                                    "resuming changed nothing, same failure again in: ")
                        + ", ".join(repetidas))

    esgotadas = [f.id for f in pendentes if f.attempts > max_phase_attempts]
    if esgotadas:
        return veredito(BLOCKED, tr("teto de tentativas atingido ({n}) em: ",
                                    "attempt limit reached ({n}) in: ", n=max_phase_attempts)
                        + ", ".join(esgotadas))

    nao_rodados = tuple(t.command for t in manifest.tests if t.status == "not_run")
    if evidence.unverified_edit and not pendentes:
        nao_rodados += (tr("rodar a verificação do projeto: o código mudou depois da última; a última "
                           "edição ainda não foi testada",
                           "run the project's checks: the code changed after the last run, and the latest "
                           "edit is untested"),)
    # Falha lida do transcript: o agente conserta e roda de novo; so o que nao anda chega ao dono.
    falhando = tuple(tr("{programa}: a última execução falhou; corrija e rode de novo",
                        "{programa}: the last run failed; fix it and run it again", programa=t.runner)
                     for t in manifest.tests if t.status == "failed" and t.runner)
    if pendentes or nao_rodados or falhando:
        if not manifest.plan_signature:
            # A assinatura existe para limitar a RETOMADA. Sem nada pendente não há o que limitar,
            # por isso o aviso só aparece aqui — e ele diz que a conferência não pôde ser feita,
            # em vez de deixar passar como se tivesse sido.
            avisos.append(tr("escopo declarado não pôde ser conferido: manifesto sem assinatura "
                             "de plano",
                             "the declared scope could not be checked: manifest without a plan "
                             "signature"))
        a_fazer = nao_rodados + falhando
        if manifest.verify_cycles >= max_run_cycles:
            return veredito(BLOCKED,
                            tr("teto de {n} ciclos de verificação atingido com trabalho ainda "
                               "pendente",
                               "limit of {n} verification cycles reached with work still "
                               "pending", n=max_run_cycles),
                            pending_phases=pendentes, pending_tests=a_fazer)
        detalhe = []
        if pendentes:
            detalhe.append(tr("fases ", "phases ") + ", ".join(f"{f.id} ({f.status})" for f in pendentes))
        if nao_rodados:
            detalhe.append(tr("testes não executados ", "tests not run ") + ", ".join(nao_rodados))
        detalhe.extend(falhando)
        return veredito(PENDING_WORK, tr("trabalho no escopo ainda por fazer: ",
                                         "work in scope still to do: ") + "; ".join(detalhe),
                        resumable=True, pending_phases=pendentes, pending_tests=a_fazer)

    # ── conclusões ───────────────────────────────────────────────────────────
    aguardando = len(manifest.pending_suggestions())
    avisos.extend(tr("teste não pôde ser executado: ", "test could not run: ") + t.command
                  + (" — " + t.summary if t.summary else "")
                  for t in manifest.tests if t.status == "unavailable")
    avisos.extend(_marker_warnings(evidence))

    if avisos:
        # A ressalva é sobre o trabalho autorizado, então ela nomeia o estado; a contagem de
        # sugestões viaja junto para caber na mesma mensagem.
        return veredito(COMPLETED_WITH_WARNINGS,
                        tr("trabalho no escopo concluído, com ressalvas",
                           "work in scope finished, with caveats"),
                        pending_suggestions=aguardando)
    if aguardando:
        return veredito(COMPLETED_PENDING_SUGGESTIONS,
                        tr("trabalho no escopo concluído; {n} sugestão(ões) aguardando sua decisão",
                           "work in scope finished; {n} suggestion(s) awaiting your decision",
                           n=aguardando), pending_suggestions=aguardando)
    return veredito(COMPLETED, tr("todas as fases concluídas e a evidência confere",
                                  "all phases done and the evidence matches"))


_COMMIT_ID = re.compile(r"(?<![0-9a-zA-Z])[0-9a-f]{7,40}(?![0-9a-zA-Z])")


def _is_run_commit(ident: str, work, cwd: str, since: float) -> bool:
    """Commit desta execucao: o git o informou ao criar, ou o repositorio o tem com data posterior."""
    if any(feito.startswith(ident) or ident.startswith(feito) for feito in work.commit_ids):
        return True
    import subprocess
    from .no_window import run_kwargs
    try:
        saida = subprocess.run(["git", "show", "-s", "--format=%ct", ident + "^{commit}"], cwd=cwd or None,
                               capture_output=True, text=True, timeout=5, **run_kwargs())
        return saida.returncode == 0 and int(saida.stdout.strip() or 0) >= int(since)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _proves(item: str, work, *, cwd: str, since: float, reads: bool) -> bool:
    """A evidencia declarada aponta para algo que aconteceu depois da abertura da execucao?"""
    if work.touched(item) or work.ran(item) or (reads and work.saw(item)):
        return True
    if work.commits and any(_is_run_commit(i, work, cwd, since) for i in _COMMIT_ID.findall(item)):
        return True
    try:
        # Gerado por script ou por comando: nao passa por ferramenta de edicao.
        return _looks_like_path(item) and os.path.getmtime(os.path.join(cwd, item)) >= since
    except (OSError, ValueError):
        return False


def _unproven(manifest: RunManifest, work, cwd: str, since: float) -> Tuple[Tuple[str, str], ...]:
    vistas, saida = {}, []
    for fase in manifest.phases:
        if fase.status != "done":
            continue
        chave = frozenset(fase.evidence)
        if not any(_proves(e, work, cwd=cwd, since=since, reads=manifest.source == "request")
                   for e in fase.evidence):
            saida.append((fase.id, tr(
                "marcada como feita, mas a evidência não aponta arquivo alterado, commit ou comando "
                "desta execução",
                "marked as done, but the evidence points to no changed file, commit or command from this "
                "run")))
        elif len(chave) == 1 and chave in vistas:
            saida.append((fase.id, tr("a mesma evidência única já foi usada em {id}",
                                      "the same single evidence was already used in {id}", id=vistas[chave])))
        vistas.setdefault(chave, fase.id)
    return tuple(saida)


def _marker_warnings(evidence: Evidence) -> list:
    if not evidence.new_markers:
        return []
    return [tr("marcador temporário adicionado nesta execução: ",
               "temporary marker added in this run: ") + ", ".join(evidence.new_markers)]


def _contradictions(manifest: RunManifest, evidence: Evidence) -> list:
    # Sem caractere fora do ASCII no motivo: ele vai para log e para o Telegram, e um `print`
    # em console cp1252 morre com UnicodeEncodeError em cima de uma seta decorativa.
    ausentes = set(evidence.missing_files)
    return [tr("{id} falta ", "{id} lacks ", id=f.id)
            + ", ".join(sorted(set(f.evidence) & ausentes))
            for f in manifest.phases
            if f.status == "done" and set(f.evidence) & ausentes]


def _declared_anywhere(manifest: RunManifest, caminho: str) -> bool:
    return any(caminho in f.evidence for f in manifest.phases)


def _repeated_failures(pendentes: Sequence[Phase], anteriores: Dict[str, str]) -> list:
    return [f.id for f in pendentes
            if f.error_signature and anteriores.get(f.id) == f.error_signature]


def _audit_lines(manifest: Optional[RunManifest], evidence: Evidence) -> list:
    """O que o veredito olhou. Um veredito sem isto não é auditável."""
    linhas = []
    if manifest is None:
        linhas.append("manifesto: ausente")
    else:
        feitas = sum(1 for f in manifest.phases if f.status == "done")
        linhas.append(f"fases: {len(manifest.phases)} ({feitas} concluida(s), "
                      f"{len(manifest.pending())} aberta(s))")
        linhas.append("testes: " + (", ".join(f"{t.command}={t.status}" for t in manifest.tests)
                                    or "nenhum previsto"))
        linhas.append(f"criterios de aceite declarados: {len(manifest.acceptance)}")
        linhas.append(f"sugestoes aguardando decisao: {len(manifest.pending_suggestions())}")
        linhas.append(f"ciclos de verificacao: {manifest.verify_cycles}")
    linhas.append(f"tarefas em segundo plano: {len(evidence.background_tasks)}")
    linhas.append(f"crons da sessao: {len(evidence.session_crons)}")
    linhas.append(f"arquivos declarados ausentes: {len(evidence.missing_files)}")
    linhas.append(f"arquivos alterados: {len(evidence.changed_files)}")
    linhas.append(f"marcadores adicionados: {len(evidence.new_markers)}")
    linhas.append("governor: " + ("pausado" if evidence.governor_paused else "livre"))
    linhas.append(f"subagentes: {evidence.live_subagents} observado(s), deteccao "
                  + ("confiavel" if evidence.subagent_detection_reliable else "nao confirmada"))
    linhas.extend(f"limitacao: {n}" for n in evidence.notes)
    return linhas


# ─── coletor ─────────────────────────────────────────────────────────────────

def _ids(bruto) -> Tuple[str, ...]:
    if not isinstance(bruto, (list, tuple)):
        return ()
    saida = []
    for item in bruto:
        if isinstance(item, dict):
            saida.append(str(item.get("id") or item.get("name") or item.get("taskId") or item))
        elif item:
            saida.append(str(item))
    return tuple(saida)


def _looks_like_path(texto: str) -> bool:
    """Evidência também é comando e critério de aceite.

    Cobrar existência de "pytest tests/ passou" daria `BLOCKED` falso em toda execução, então só
    entra o que tem forma de caminho: sem espaço, e com separador ou extensão.
    """
    if not texto or any(c.isspace() for c in texto):
        return False
    return "/" in texto or "\\" in texto or bool(Path(texto).suffix)


def _pending_permission(now: float, session_id: str = "") -> str:
    """Pedido de permissão desta sessão ainda aberto, se houver. Ausência de arquivo não é erro.

    O registro real do guardião guarda `state`, `ts`, `attempts`, `message_id`, `cache_key` e
    `text` — **não** guarda o nome da ferramenta, então o rótulo sai de `text`. O corte de idade
    não é decoração: nesta máquina há dois registros `pending` de 42h e 66h, e sem o corte o
    veredito ficaria em `WAITING_USER` para sempre.
    """
    caminho = config_base_dir() / "gatekeeper_remote_asks.json"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    for entrada in (dados.get("asks") or {}).values():
        if not isinstance(entrada, dict) or entrada.get("state") != "pending":
            continue
        dona = entrada.get("session_id")
        if dona and session_id and dona != session_id:
            continue
        try:
            idade = now - float(entrada.get("ts") or 0.0)
        except (TypeError, ValueError):
            continue
        if 0 <= idade <= PENDING_ASK_MAX_AGE_S:
            resumo = " ".join(str(entrada.get("text") or "").split())[:80]
            return resumo or tr("pedido de permissão aberto", "open permission request")
    return ""


def _governor_pause() -> Tuple[bool, str, str, Tuple[str, ...]]:
    """Pausa do governor pelo `state.json`, nunca por inferência.

    O import é tardio de propósito: `governor` importa `suite_core`, e o caminho inverso no topo
    do módulo fecharia o ciclo. Governor não instalado não é falha de coleta — é ausência de
    pausa, e a nota registra que não foi possível olhar.
    """
    try:
        from governor.state_store import GlobalPauseStateStore
    except Exception as erro:
        return False, "", "", (f"estado do governor nao consultado ({type(erro).__name__})",)
    try:
        estado = GlobalPauseStateStore().read()
    except Exception as erro:
        return False, "", "", (f"estado do governor ilegivel ({type(erro).__name__})",)
    return (estado.is_paused(), str(estado.reason or ""),
            str(estado.expected_reset_at or ""), ())


def _work_evidence(payload: dict, manifest: Optional[RunManifest], cwd: str, sessao: str) -> tuple:
    """`(checagens, trabalho)` de cada fase feita contra o transcript. `({}, None)` quando ele nao pode ser lido."""
    if manifest is None:
        return {}, None
    from .run_evidence import _instante, scan
    from .session_status import transcript_for_session
    caminho = str(payload.get("transcript_path") or transcript_for_session(sessao) or "")
    desde = _instante(manifest.created_at)
    feito = scan(caminho, desde) if desde else None
    if feito is None or not feito.readable:
        return {}, None
    return {"unproven": _unproven(manifest, feito, cwd, desde), "unverified_edit": feito.unverified_edit(),
            "actions": feito.actions + int(feito.last_check), "tests": feito.tests}, feito


def _peer_waits(session_id: str, now: float) -> Tuple[str, ...]:
    """Pedidos que esta sessão fez a uma vinculada e ainda têm prazo: a resposta abre turno novo."""
    try:
        from .link_protocol import waiting_on_peer
        return tuple(tr("resposta da sessão vinculada {p} ao pedido {id}",
                        "answer from linked session {p} to request {id}", p=str(p["peer"])[:8], id=p["id"])
                     for p in waiting_on_peer(session_id, now=now)) if session_id else ()
    except Exception:
        return ()


def collect(*, payload: dict, manifest: Optional[RunManifest],
            now: Optional[float] = None) -> Evidence:
    """Coleta a evidência. O único ponto deste módulo que toca disco.

    Uma falha aqui vira `complete=False`, e `verify()` responde `BLOCKED`. Coleta que não deu
    certo nunca vira conclusão.
    """
    agora = time.time() if now is None else now
    falhas, notas = [], []

    cwd = str((payload or {}).get("cwd") or os.getcwd())
    if not os.path.isdir(cwd):
        # Sem diretório de trabalho não há como conferir arquivo declarado: o veredito seria
        # adivinhação.
        falhas.append(tr("diretório de trabalho inexistente: ",
                         "working directory does not exist: ") + cwd)

    ausentes = []
    if manifest is not None and not falhas:
        for fase in manifest.phases:
            if fase.status != "done":
                continue
            for item in fase.evidence:
                if not _looks_like_path(item):
                    continue
                caminho = item if os.path.isabs(item) else os.path.join(cwd, item)
                if not os.path.exists(caminho):
                    ausentes.append(item)

    pausado, motivo, reset, notas_gov = _governor_pause()
    notas.extend(notas_gov)
    # `isSidechain` e `SubagentStop` não foram observados nesta máquina — a sonda desta sessão não
    # gerou subagente. Até haver medição, o coletor não finge contar: informa que não sabe.
    notas.append("deteccao de subagente nao verificada nesta instalacao")

    # Trabalho assíncrono passa por triagem de idade e prova de vida antes de poder calar o
    # verificador. Sem isso, um único ID que o harness esqueça de retirar da lista mantém a
    # execução em `WAITING_TOOL` para sempre — sem aviso e sem retomada. Medido: aconteceu por
    # dois dias seguidos com a mesma tarefa, já concluída. Ver `suite_core/async_watch.py`.
    from . import async_watch
    sessao = str((payload or {}).get("session_id") or "")
    try:
        vivas, obsoletas = async_watch.partition(
            _ids((payload or {}).get("background_tasks")), session_id=sessao, now=agora)
    except Exception as erro:
        # Triagem que falhou não pode inventar conclusão: mantém tudo como estava antes dela.
        vivas, obsoletas = _ids((payload or {}).get("background_tasks")), ()
        notas.append(f"triagem de trabalho assincrono falhou ({type(erro).__name__})")
    if obsoletas:
        notas.append(async_watch.describe(obsoletas))

    provas, feito = _work_evidence(payload or {}, manifest, cwd, sessao)
    # Caminho relativo a outro repositorio ou worktree: a edicao no transcript prova que existe.
    ausentes = [a for a in ausentes if feito is None or not feito.touched(a)]
    if manifest is not None and not provas:
        notas.append(tr("transcript não lido: a evidência das fases não foi conferida",
                        "transcript not read: the evidence of the phases was not checked"))

    return Evidence(
        complete=not falhas, failures=tuple(falhas), notes=tuple(notas),
        background_tasks=vivas,
        stale_background_tasks=obsoletas,
        session_crons=_ids((payload or {}).get("session_crons")) + _peer_waits(sessao, agora),
        missing_files=tuple(ausentes),
        governor_paused=pausado, governor_reason=motivo, governor_reset_at=reset,
        pending_permission=_pending_permission(agora, sessao),
        subagent_detection_reliable=False, **provas,
    )
