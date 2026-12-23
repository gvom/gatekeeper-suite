"""Quanto tempo uma tarefa em segundo plano pode calar o verificador de encerramento.

`completion_check` confiava na lista `background_tasks` do payload do `Stop` sem limite nenhum:
qualquer ID ali presente virava `WAITING_TOOL`, que não é estado de conclusão e não é retomável.
Sem aviso no Telegram e sem retomada automática, os dois pelo mesmo motivo.

Medido nesta instalação: a tarefa `b17xfx2i9` terminou em 30/07 às 12:05 — o arquivo de saída dela
não foi tocado depois disso e contém resultado completo. O harness continuou reportando essa tarefa
como viva em **todo** `Stop` de 30/07 17:15 até 01/08 17:15: 24 vereditos seguidos, todos calados
pelo mesmo ID morto. Nos dois vereditos que escaparam, a máquina funcionou — um bloqueou e retomou,
o outro avisou a conclusão. Não era um defeito da lógica de encerramento; era uma entrada podre que
a lógica não tinha como questionar.

A consequência é a que mais importa num guardião: **qualquer sessão longa que vaze uma tarefa fica
muda para sempre**, e mudez não se parece com defeito nenhum — parece que não havia nada a dizer.

Duas evidências independentes, e as duas precisam apontar para "morta":

  * **idade** — desde quando este ID aparece. Um ID visto pela primeira vez agora nunca é
    descartado, por mais que o resto indique;
  * **prova de vida** — o arquivo de saída da tarefa mudou dentro da janela? Enquanto ele cresce, a
    tarefa está viva por mais horas que leve.

Exigir as duas é o que separa "tarefa longa e quieta" de "tarefa morta". Um `pytest` de cinco
minutos que não imprime nada tem idade curta e sobrevive; o `b17xfx2i9` tem dois dias de idade e
dois dias sem escrever, e não sobrevive.

Quando a prova de vida não pode ser obtida — o layout de diretório do harness não é contrato — a
idade sozinha decide, depois do teto. A alternativa seria manter o bloqueio por não conseguir
confirmar a morte, que é exatamente o silêncio permanente que este módulo existe para impedir.
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

from .i18n import tr
from .paths import atomic_write_json, load_json, suite_dir

# Teto padrão. Acima da execução mais longa que esta suíte realmente tem (a suíte completa leva
# ~5 min) com folga larga, e muito abaixo das horas que o defeito produziu. Registrado em
# `config_registry`, então também é ajustável pelo `/config` e pelo CLI.
MAX_QUIET_S = float(os.getenv("GATEKEEPER_ASYNC_MAX_QUIET_S", "1800") or "1800")

# Piso de sanidade: um teto minúsculo transformaria toda tarefa longa em "morta" e devolveria
# execuções ao dono no meio do trabalho.
MIN_QUIET_S = 120.0


def _slug(session_id: str) -> str:
    from .run_manifest import _slug as slug_do_manifesto
    return slug_do_manifesto(session_id)


def state_path(session_id: str) -> Path:
    """Vizinho do manifesto, mas arquivo separado de propósito.

    O manifesto é assinado e comparado campo a campo; enfiar aqui um dicionário que muda a cada
    `Stop` faria toda verificação de encerramento parecer uma alteração do plano.
    """
    return suite_dir() / "runs" / f"{_slug(session_id)}.async.json"


def _limite() -> float:
    return max(MIN_QUIET_S, MAX_QUIET_S)


def _tasks_dir(session_id: str) -> Optional[Path]:
    """Diretório onde o harness grava a saída das tarefas, se der para achar.

    O caminho é `<temp>/claude/<projeto>/<sessao>/tasks`, e o pedaço do projeto não é derivável
    daqui. Procurar pelo id da sessão resolve sem embutir o formato. Nada disso é contrato do
    Claude Code, então falha em silêncio: ausência de prova de vida não pode virar exceção dentro
    de um hook de encerramento.
    """
    if not session_id:
        return None
    raiz = Path(tempfile.gettempdir()) / "claude"
    try:
        if not raiz.is_dir():
            return None
        for projeto in raiz.iterdir():
            alvo = projeto / session_id / "tasks"
            if alvo.is_dir():
                return alvo
    except OSError:
        return None
    return None


def _ultimo_sinal(tasks_dir: Optional[Path], task_id: str) -> Optional[float]:
    """Instante da última escrita na saída da tarefa, ou None se não deu para saber."""
    if tasks_dir is None or not task_id:
        return None
    try:
        arquivo = Path(tasks_dir) / f"{task_id}.output"
        return arquivo.stat().st_mtime if arquivo.is_file() else None
    except (OSError, TypeError, ValueError):
        return None


def _sinal_do_subagente(session_id: str, task_id: str) -> Optional[float]:
    """Ultima escrita do transcript do subagente: o `.output` dele fica vazio e nunca muda."""
    try:
        from .session_status import transcript_for_session
        principal = transcript_for_session(session_id)
        if principal is None:
            return None
        return (principal.with_suffix("") / "subagents" / f"agent-{task_id}.jsonl").stat().st_mtime
    except (OSError, TypeError, ValueError):
        return None


def _carregar(session_id: str) -> Dict[str, float]:
    dados = load_json(state_path(session_id), None)
    if not isinstance(dados, dict):
        return {}
    vistos = dados.get("firstSeen")
    if not isinstance(vistos, dict):
        return {}
    saida: Dict[str, float] = {}
    for chave, valor in vistos.items():
        try:
            saida[str(chave)] = float(valor)
        except (TypeError, ValueError):
            continue
    return saida


def _gravar(session_id: str, vistos: Dict[str, float]) -> None:
    try:
        atomic_write_json(state_path(session_id), {"firstSeen": vistos})
    except OSError:
        # Sem persistência todo ID parece novo e nada é descartado. Degrada para o comportamento
        # anterior — conservador — em vez de derrubar o encerramento.
        pass


def partition(task_ids: Iterable[str], *, session_id: str,
              now: Optional[float] = None,
              tasks_dir: Optional[Path] = None) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Separa (ativas, obsoletas). Só as ativas podem calar o verificador.

    Registra o primeiro avistamento de cada ID e esquece os que sumiram da lista, para o arquivo
    não crescer com o histórico inteiro de uma sessão longa.
    """
    ids = tuple(dict.fromkeys(str(t) for t in task_ids if t))
    if not ids:
        if session_id:
            _gravar(session_id, {})
        return (), ()

    agora = time.time() if now is None else now
    vistos = _carregar(session_id) if session_id else {}
    # Só os IDs desta rodada seguem no arquivo: um ID que saiu da lista do harness e voltar depois
    # é tarefa nova, e herdar a idade da anterior a mataria no nascimento.
    atualizado = {i: vistos.get(i, agora) for i in ids}
    if session_id:
        _gravar(session_id, atualizado)

    limite = _limite()
    pasta = tasks_dir if tasks_dir is not None else _tasks_dir(session_id)
    ativas, obsoletas = [], []
    for tid in ids:
        idade = agora - atualizado[tid]
        if idade < limite:
            ativas.append(tid)
            continue
        sinal = max(filter(None, (_ultimo_sinal(pasta, tid), _sinal_do_subagente(session_id, tid))), default=None)
        if sinal is not None and (agora - sinal) < limite:
            ativas.append(tid)   # escreveu dentro da janela: viva, por mais horas que leve
            continue
        obsoletas.append(tid)
    return tuple(ativas), tuple(obsoletas)


def describe(stale: Iterable[str]) -> str:
    """Texto do aviso. Nomeia os IDs: 'algo ficou para trás' não dá para investigar."""
    ids = [str(t) for t in stale if t]
    if not ids:
        return ""
    minutos = int(_limite() // 60)
    return (tr("{n} tarefa(s) em segundo plano sem sinal de vida há mais de {minutos} min "
               "e por isso ignorada(s) na verificação: ",
               "{n} background task(s) with no sign of life for more than {minutos} min, "
               "so ignored in the check: ", n=len(ids), minutos=minutos)
            + ", ".join(ids[:6]) + (" ..." if len(ids) > 6 else ""))
