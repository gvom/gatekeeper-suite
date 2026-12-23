"""Concurrent assisted recovery backed by suite_core.RecoveryJournal."""
from __future__ import annotations

import os
from typing import Callable, Optional

from suite_core.i18n import tr
from suite_core.recovery_journal import RecoveryJournal, RecoveryRecord
from .config import GovernorConfig, load_config

ST_WAITING = "waiting"
ST_ABANDONED = "abandoned"
ST_RESUMED = "resumed"


def _default_notifier(config: GovernorConfig, message: str) -> None:
    try:
        os.makedirs(os.path.dirname(config.log_file_path), exist_ok=True)
        with open(config.log_file_path, "a", encoding="utf-8") as handle:
            handle.write("[recovery] " + message + "\n")
    except Exception:
        pass
    try:
        notice = os.path.join(os.path.dirname(config.checkpoint_path), "recovery_notice.txt")
        with open(notice, "w", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except Exception:
        pass


class SessionRecoveryManager:
    def __init__(self, config: Optional[GovernorConfig] = None, notifier: Optional[Callable[[GovernorConfig, str], None]] = None, journal: Optional[RecoveryJournal] = None, record_id: Optional[str] = None):
        self._config = config or load_config()
        self._notifier = notifier or _default_notifier
        self._journal = journal or RecoveryJournal()
        self._record_id = record_id

    @property
    def checkpoint_path(self) -> str:
        return self._config.checkpoint_path

    def attach(self, record_id: str) -> "SessionRecoveryManager":
        self._record_id = record_id
        return self

    def _latest(self, statuses=None) -> Optional[RecoveryRecord]:
        records = self._journal.list(statuses)
        return records[-1] if records else None

    def read_checkpoint(self) -> Optional[dict]:
        record = self._journal.read(self._record_id) if self._record_id else self._latest()
        return record.to_dict() if record else None

    def mark_abandoned(self) -> Optional[dict]:
        record = self._journal.read(self._record_id) if self._record_id else self._latest({ST_WAITING})
        if not record:
            return None
        changed = self._journal.update(record.record_id, ST_ABANDONED)
        return changed.to_dict() if changed else None

    def mark_resumed(self) -> Optional[dict]:
        record = self._journal.read(self._record_id) if self._record_id else self._latest({ST_WAITING, ST_ABANDONED})
        if not record:
            return None
        changed = self._journal.update(record.record_id, ST_RESUMED)
        return changed.to_dict() if changed else None

    def pending(self) -> Optional[dict]:
        records = self._journal.list({ST_ABANDONED})
        return records[0].to_dict() if records else None

    @staticmethod
    def resume_command(checkpoint: dict) -> Optional[str]:
        session_id = checkpoint.get("sessionId")
        return f"claude --resume {session_id}" if session_id else None

    def build_notice(self, checkpoint: dict) -> str:
        command = self.resume_command(checkpoint) or "claude --resume <session-id>"
        repository = checkpoint.get("repository") or {}
        return tr(
            "Governor: o limite de uso foi renovado, mas uma chamada pausada não pôde ser retomada "
            "automaticamente.\nRetome o contexto com: {comando}\nBranch do repositório: {branch}. "
            "O comando recupera a conversa, não a chamada de ferramenta que estava pendente.",
            "Governor: the usage limit reset, but a paused call could not be resumed automatically.\n"
            "Resume its context with: {comando}\nRepository branch: {branch}. "
            "The command restores conversation history, not the exact pending tool invocation.",
            comando=command, branch=repository.get("branch") or tr("desconhecida", "unknown"))

    def build_grouped_notice(self, checkpoints: list) -> str:
        """Uma mensagem para varias sessoes: um comando por sessao, sem repetir."""
        if len(checkpoints) == 1:
            return self.build_notice(checkpoints[0])
        linhas = [tr(
            "Governor: o limite de uso foi renovado, mas chamadas pausadas nestas sessões não puderam "
            "ser retomadas automaticamente. Retome o contexto com:",
            "Governor: the usage limit reset, but paused calls in these sessions could not be "
            "resumed automatically. Resume their context with:")]
        for checkpoint in checkpoints:
            command = self.resume_command(checkpoint) or "claude --resume <session-id>"
            branch = (checkpoint.get("repository") or {}).get("branch") or tr("desconhecida", "unknown")
            linhas.append(f"- {command} (branch {branch})")
        linhas.append(tr(
            "O comando recupera a conversa, não a chamada de ferramenta que estava pendente.",
            "The command restores conversation history, not the exact pending tool invocation."))
        return "\n".join(linhas)

    def check_and_notify(self, reset_happened: bool) -> Optional[str]:
        """Um aviso por reset, agrupado por sessao (Rodada 11).

        A barreira deixava um registro por chamada presa e cada um virava uma mensagem: 12 iguais
        no reset de 13/10. Agora a sessao aparece uma vez e todos os registros dela sao fechados.
        """
        if not reset_happened:
            return None
        registros = self._journal.list({ST_ABANDONED})
        por_sessao: dict = {}
        for record in registros:
            payload = record.to_dict()
            # Lista ordenada por id (carimbo de tempo): o registro mais recente da sessao vence.
            por_sessao[payload.get("sessionId") or payload.get("recordId")] = payload
        if not por_sessao:
            return None
        message = self.build_grouped_notice(list(por_sessao.values()))
        try:
            self._notifier(self._config, message)
        except Exception:
            pass
        for record in registros:
            self._journal.update(record.record_id, ST_RESUMED,
                                 self.resume_command(record.to_dict()))
        try:
            self._journal.prune()
        except Exception:
            pass
        return message
