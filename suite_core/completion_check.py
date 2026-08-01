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
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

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
        return veredito(CANCELLED, "a execucao foi cancelada")

    if evidence.governor_paused:
        # Pausa não é fim, nem com fase pendente nem com teste vermelho. E quem retoma da pausa é
        # o governor, então o verificador não se declara retomável aqui.
        motivo = f"pausado pelo governor: {evidence.governor_reason or 'motivo nao informado'}"
        if evidence.governor_reset_at:
            motivo += f" (reset previsto {evidence.governor_reset_at})"
        return veredito(PAUSED_BY_GOVERNOR, motivo)

    if evidence.live_subagents > 0:
        if not evidence.subagent_detection_reliable:
            # A sonda não confirmou `isSidechain`. Enquanto não confirmar, contagem positiva vale
            # como espera e o aviso diz que o número é indicativo.
            avisos.append(f"deteccao de subagente nao confirmada: "
                          f"{evidence.live_subagents} observado(s) por heuristica")
        return veredito(WAITING_SUBAGENT,
                        f"{evidence.live_subagents} subagente(s) ainda em execucao")

    ocupado = tuple(evidence.background_tasks) + tuple(evidence.session_crons)
    if ocupado:
        return veredito(WAITING_TOOL, "trabalho assincrono em andamento: " + ", ".join(ocupado))

    if evidence.pending_permission:
        # Retomar por cima de uma permissão pendente contornaria a autorização.
        return veredito(WAITING_USER,
                        f"aguardando sua decisao: {evidence.pending_permission}")

    # ── a coleta tem de ser confiável antes de qualquer conclusão ────────────
    if not evidence.complete or evidence.failures:
        return veredito(BLOCKED, "a evidencia nao pode ser coletada: "
                        + "; ".join(evidence.failures or ("motivo nao informado",)))

    if evidence.unresolved_errors:
        return veredito(BLOCKED, "erro nao resolvido: " + "; ".join(evidence.unresolved_errors))

    # ── sem manifesto: evidência pura, e o estado diz isso ───────────────────
    if manifest is None:
        avisos.append("sem manifesto de execucao: veredito por evidencia apenas, o escopo "
                      "declarado nao foi verificado")
        avisos.extend(_marker_warnings(evidence))
        return veredito(COMPLETED_WITH_WARNINGS,
                        "nenhum indicio de trabalho pendente no disco")

    # ── manifesto × evidência ────────────────────────────────────────────────
    if not manifest.scope_intact():
        # A lista de fases mudou por fora do store. É exatamente assim que o verificador
        # ampliaria o próprio escopo, então nada é concluído e nada é retomado.
        return veredito(BLOCKED, "a lista de fases nao corresponde ao escopo gravado na abertura "
                        "da execucao: nada e retomado sobre escopo alterado")

    desconhecidas = [f.id for f in manifest.phases if f.status not in PHASE_STATUSES]
    if desconhecidas:
        # Estado desconhecido é BLOCKED, nunca COMPLETED.
        return veredito(BLOCKED, "fase em estado desconhecido: " + ", ".join(desconhecidas))

    reprovados = [t for t in manifest.tests if t.status == "failed"]
    if reprovados:
        # Vem antes da retomada: empilhar fase nova sobre teste vermelho constrói sobre base
        # quebrada.
        return veredito(FAILED, "teste obrigatorio falhou: " + "; ".join(
            f"{t.command} (saida {t.exit_code})" for t in reprovados))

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
        return veredito(WAITING_USER, f"interacao aguardando resolucao: {pendente}")
    if abertas:
        # O ponteiro cobre a interação corrente; a lista cobre o caso de o processo que a abriu ter
        # morrido antes de fechá-la. `DELEGATED_TERMINAL` não conta como aberta, de propósito: o
        # prompt nativo resolve dentro da chamada de ferramenta e ninguém marcaria a resolução.
        return veredito(WAITING_USER, "interacao(oes) sem resolucao: " + ", ".join(
            f"{i.type}:{i.id}" for i in abertas[:4]))
    esperando = [f.id for f in manifest.phases if f.status == "waiting_user"]
    if esperando:
        return veredito(WAITING_USER, "fase aguardando sua decisao: " + ", ".join(esperando))

    contradicoes = _contradictions(manifest, evidence)
    if contradicoes:
        # O manifesto é minha palavra; o disco é o fato. Retomar sozinho esconderia a divergência.
        return veredito(BLOCKED, "fase marcada como concluida sem a evidencia declarada: "
                        + "; ".join(contradicoes))

    pendentes = tuple(manifest.pending())
    orfas = tuple(a for a in evidence.missing_files if not _declared_anywhere(manifest, a))
    if orfas:
        avisos.append("arquivo ausente fora do escopo declarado: " + ", ".join(orfas))

    repetidas = _repeated_failures(pendentes, previous_signatures or {})
    if repetidas:
        return veredito(BLOCKED, "a retomada nao mudou nada, mesma falha repetida em: "
                        + ", ".join(repetidas))

    esgotadas = [f.id for f in pendentes if f.attempts > max_phase_attempts]
    if esgotadas:
        return veredito(BLOCKED, f"teto de tentativa atingido ({max_phase_attempts}) em: "
                        + ", ".join(esgotadas))

    nao_rodados = tuple(t.command for t in manifest.tests if t.status == "not_run")
    if pendentes or nao_rodados:
        if not manifest.plan_signature:
            # A assinatura existe para limitar a RETOMADA. Sem nada pendente não há o que limitar,
            # por isso o aviso só aparece aqui — e ele diz que a conferência não pôde ser feita,
            # em vez de deixar passar como se tivesse sido.
            avisos.append("escopo declarado nao pode ser conferido: manifesto sem assinatura "
                          "de plano")
        if manifest.verify_cycles >= max_run_cycles:
            return veredito(BLOCKED,
                            f"teto de {max_run_cycles} ciclos de verificacao atingido com "
                            "trabalho ainda pendente",
                            pending_phases=pendentes, pending_tests=nao_rodados)
        detalhe = []
        if pendentes:
            detalhe.append("fases " + ", ".join(f"{f.id} ({f.status})" for f in pendentes))
        if nao_rodados:
            detalhe.append("testes nao executados " + ", ".join(nao_rodados))
        return veredito(PENDING_WORK, "trabalho no escopo ainda por fazer: " + "; ".join(detalhe),
                        resumable=True, pending_phases=pendentes, pending_tests=nao_rodados)

    # ── conclusões ───────────────────────────────────────────────────────────
    aguardando = len(manifest.pending_suggestions())
    avisos.extend(f"teste nao pudera ser executado: {t.command}"
                  f"{' — ' + t.summary if t.summary else ''}"
                  for t in manifest.tests if t.status == "unavailable")
    avisos.extend(_marker_warnings(evidence))

    if avisos:
        # A ressalva é sobre o trabalho autorizado, então ela nomeia o estado; a contagem de
        # sugestões viaja junto para caber na mesma mensagem.
        return veredito(COMPLETED_WITH_WARNINGS,
                        "trabalho no escopo concluido, com ressalvas",
                        pending_suggestions=aguardando)
    if aguardando:
        return veredito(COMPLETED_PENDING_SUGGESTIONS,
                        f"trabalho no escopo concluido; {aguardando} sugestao(oes) aguardando "
                        "sua decisao", pending_suggestions=aguardando)
    return veredito(COMPLETED, "todas as fases concluidas e a evidencia confere")


def _marker_warnings(evidence: Evidence) -> list:
    if not evidence.new_markers:
        return []
    return ["marcador temporario adicionado nesta execucao: " + ", ".join(evidence.new_markers)]


def _contradictions(manifest: RunManifest, evidence: Evidence) -> list:
    # Sem caractere fora do ASCII no motivo: ele vai para log e para o Telegram, e um `print`
    # em console cp1252 morre com UnicodeEncodeError em cima de uma seta decorativa.
    ausentes = set(evidence.missing_files)
    return [f"{f.id} falta {', '.join(sorted(set(f.evidence) & ausentes))}"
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


def _pending_permission(now: float) -> str:
    """Pedido de permissão ainda aberto, se houver. Ausência de arquivo não é erro.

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
        try:
            idade = now - float(entrada.get("ts") or 0.0)
        except (TypeError, ValueError):
            continue
        if 0 <= idade <= PENDING_ASK_MAX_AGE_S:
            resumo = " ".join(str(entrada.get("text") or "").split())[:80]
            return resumo or "pedido de permissao aberto"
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
        falhas.append(f"diretorio de trabalho inexistente: {cwd}")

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

    return Evidence(
        complete=not falhas, failures=tuple(falhas), notes=tuple(notas),
        background_tasks=vivas,
        stale_background_tasks=obsoletas,
        session_crons=_ids((payload or {}).get("session_crons")),
        missing_files=tuple(ausentes),
        governor_paused=pausado, governor_reason=motivo, governor_reset_at=reset,
        pending_permission=_pending_permission(agora),
        subagent_detection_reliable=False,
    )
