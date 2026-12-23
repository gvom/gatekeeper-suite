"""Persistência do ciclo de revisão de plano.

O que este módulo **impede** importa mais do que o que ele guarda:

  * `has_approval` e `authorizes` são coisas diferentes. Aprovar registra a sua decisão sobre um
    texto; autorizar exige, além disso, que aquele texto ainda seja o plano atual. É esse degrau
    que faz "plano mudou, aprovação não serve" ser mecânico em vez de lembrado;
  * uma captura do **mesmo** plano é idempotente: não avança rodada, não cria revisão, não muda
    estado. É o que faz `PreToolUse` e `PermissionRequest` do mesmo plano contarem como um;
  * um ciclo `CANCELLED` recusa captura nova. Como o ciclo é `session_id + prompt_id`, um reenvio
    cairia no mesmo ciclo, e sem essa recusa a sua negativa seria contornada por reenvio.

Concorrência: dois processos de hook podem capturar ao mesmo tempo — `PreToolUse` e
`PermissionRequest` chegam a dois segundos de distância, e nada garante serialização. Por isso a
captura roda em `BEGIN IMMEDIATE`, que toma a escrita antes de ler.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from typing import List, Optional, Tuple

from . import migrations, state_machine
from .models import PlanCycle, PlanRevision
from .normalize import cycle_id as compute_cycle_id
from .normalize import normalize_plan, revision_hash

DB_NAME = "plan_review.db"


class StoreError(RuntimeError):
    """Operação recusada pelo store. Nunca é resposta vazia disfarçada de estado válido."""


def default_path() -> Path:
    from suite_core.paths import suite_dir
    return suite_dir() / DB_NAME


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


class PlanReviewStore:
    def __init__(self, path: Optional[os.PathLike] = None):
        self.path = Path(path) if path else default_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        novo = not self.path.exists()
        self._conexao = sqlite3.connect(str(self.path), timeout=10.0, isolation_level=None)
        self._conexao.row_factory = sqlite3.Row
        try:
            migrations.migrate(self._conexao)
        except Exception:
            self._conexao.close()
            raise
        if novo:
            # 0600 como o resto do estado da suite. Um banco legível por qualquer conta expõe
            # quais planos foram aprovados e quando.
            try:
                from suite_core.paths import secure_permissions
                secure_permissions(self.path)
            except Exception:
                pass

    def close(self) -> None:
        try:
            self._conexao.close()
        except sqlite3.Error:
            pass

    # ── leitura ──────────────────────────────────────────────────────────────
    def cycle(self, cycle_id: str) -> Optional[PlanCycle]:
        linha = self._conexao.execute(
            "SELECT * FROM review_cycle WHERE cycle_id = ?", (cycle_id,)).fetchone()
        return None if linha is None else PlanCycle(
            cycle_id=linha["cycle_id"], session_id=linha["session_id"],
            prompt_id=linha["prompt_id"], cwd=linha["cwd"], state=linha["state"],
            round=int(linha["round"]), created_at=linha["created_at"],
            updated_at=linha["updated_at"])

    def revisions(self, cycle_id: str) -> List[PlanRevision]:
        return [PlanRevision(
            cycle_id=l["cycle_id"], revision_hash=l["revision_hash"], round=int(l["round"]),
            plan_chars=int(l["plan_chars"]), plan_file_path=l["plan_file_path"],
            created_at=l["created_at"]) for l in self._conexao.execute(
                "SELECT * FROM plan_revision WHERE cycle_id = ? ORDER BY round", (cycle_id,))]

    def current_revision(self, cycle_id: str) -> Optional[PlanRevision]:
        todas = self.revisions(cycle_id)
        return todas[-1] if todas else None

    def approvals(self, cycle_id: str) -> List[dict]:
        return [dict(l) for l in self._conexao.execute(
            "SELECT * FROM approval WHERE cycle_id = ?", (cycle_id,))]

    def choices(self, cycle_id: str) -> List[dict]:
        return [dict(l) for l in self._conexao.execute(
            "SELECT * FROM user_choice WHERE cycle_id = ? ORDER BY id", (cycle_id,))]

    def has_approval(self, cycle_id: str, revision_hash_value: str) -> bool:
        """Você decidiu executar **este texto**? Não diz nada sobre estar autorizado agora."""
        linha = self._conexao.execute(
            "SELECT 1 FROM approval WHERE cycle_id = ? AND revision_hash = ?",
            (cycle_id, revision_hash_value)).fetchone()
        return linha is not None

    def owner_approved(self, cycle_id: str, revision_hash_value: str) -> bool:
        """Foi o dono quem mandou executar este texto? Aprovação do painel automático não conta."""
        linha = self._conexao.execute(
            "SELECT 1 FROM approval WHERE cycle_id = ? AND revision_hash = ? AND kind = 'USER_EXECUTE'",
            (cycle_id, revision_hash_value)).fetchone()
        return linha is not None

    def authorizes(self, cycle_id: str, revision_hash_value: str) -> bool:
        """Este hash está autorizado a executar AGORA?

        Exige as três coisas juntas: aprovação para este hash, estado `EXECUTION_AUTHORIZED`, e
        este hash ainda ser a revisão atual. Se qualquer uma faltar, não autoriza — e é assim que
        um plano alterado invalida a autorização sem ninguém precisar apagar nada.
        """
        ciclo = self.cycle(cycle_id)
        if ciclo is None or not state_machine.authorizes_execution(ciclo.state):
            return False
        atual = self.current_revision(cycle_id)
        if atual is None or atual.revision_hash != revision_hash_value:
            return False
        return self.has_approval(cycle_id, revision_hash_value)

    # ── escrita ──────────────────────────────────────────────────────────────
    def capture(self, *, session_id: str, prompt_id: str, cwd: str, plan: Optional[str],
                plan_file_path: str = "") -> Tuple[PlanCycle, PlanRevision, bool]:
        """Registra o plano apresentado. Devolve `(ciclo, revisao, revisao_e_nova)`.

        Idempotente para o mesmo plano: mesma revisão, mesma rodada, mesmo estado. Plano diferente
        cria revisão, incrementa a rodada do CICLO (§7) e volta o estado para `PLAN_CAPTURED`, o
        que derruba qualquer autorização anterior.
        """
        identificador = compute_cycle_id(session_id, prompt_id)
        hash_atual = revision_hash(plan)
        tamanho = len(normalize_plan(plan))
        agora = _now()

        self._conexao.execute("BEGIN IMMEDIATE")
        try:
            ciclo = self.cycle(identificador)
            if ciclo is None:
                self._conexao.execute(
                    "INSERT INTO review_cycle (cycle_id, session_id, prompt_id, cwd, state,"
                    " round, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (identificador, str(session_id), str(prompt_id), str(cwd or ""),
                     state_machine.IDLE, 0, agora, agora))
                ciclo = self.cycle(identificador)
            if ciclo.state in state_machine.TERMINAL and ciclo.state != state_machine.EXPIRED:
                raise StoreError(f"ciclo {identificador[:12]} esta {ciclo.state}: "
                                 "uma decisao sua nao e revivida por reenvio")

            existente = self._conexao.execute(
                "SELECT * FROM plan_revision WHERE cycle_id = ? AND revision_hash = ?",
                (identificador, hash_atual)).fetchone()
            atual = self.current_revision(identificador)
            if existente is not None and atual is not None and \
                    atual.revision_hash == hash_atual:
                # Mesmo plano, de novo. Nada avança.
                self._conexao.execute("COMMIT")
                return self.cycle(identificador), self.current_revision(identificador), False

            rodada = int(ciclo.round) + 1
            self._conexao.execute(
                "INSERT OR REPLACE INTO plan_revision (cycle_id, revision_hash, round,"
                " plan_chars, plan_file_path, created_at) VALUES (?,?,?,?,?,?)",
                (identificador, hash_atual, rodada, tamanho, str(plan_file_path or ""), agora))
            destino = state_machine.transition(ciclo.state, state_machine.PLAN_CAPTURED)
            self._conexao.execute(
                "UPDATE review_cycle SET state = ?, round = ?, updated_at = ?"
                " WHERE cycle_id = ?", (destino, rodada, agora, identificador))
            self._conexao.execute("COMMIT")
        except Exception:
            try:
                self._conexao.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        return self.cycle(identificador), self.current_revision(identificador), True

    @staticmethod
    def _recorder(cycle_id: str):
        def registrar(detalhe: dict) -> None:
            try:
                from suite_core.telemetry import record_event
                record_event("plan_review_invalid_transition",
                             {"cycleId": cycle_id[:12], "from": detalhe.get("from"),
                              "to": detalhe.get("to")})
            except Exception:
                pass
        return registrar

    def set_state(self, cycle_id: str, state: str) -> PlanCycle:
        """Transição validada pela tabela. Recusa levanta e fica registrada."""
        ciclo = self.cycle(cycle_id)
        if ciclo is None:
            raise StoreError(f"ciclo desconhecido: {cycle_id[:12]}")
        destino = state_machine.transition(ciclo.state, state,
                                           recorder=self._recorder(cycle_id))
        self._conexao.execute(
            "UPDATE review_cycle SET state = ?, updated_at = ? WHERE cycle_id = ?",
            (destino, _now(), cycle_id))
        return self.cycle(cycle_id)

    def record_approval(self, cycle_id: str, revision_hash_value: str, *, kind: str,
                        actor: str = "") -> None:
        """Registra a decisão de executar **este** texto, e leva o ciclo a `APPROVED`.

        Não autoriza: `authorize()` é o degrau seguinte, e é lá que o hash é conferido.
        """
        ciclo = self.cycle(cycle_id)
        if ciclo is None:
            raise StoreError(f"ciclo desconhecido: {cycle_id[:12]}")
        # Valida a transição ANTES de escrever. Gravar a aprovação primeiro deixava linha órfã
        # quando a recusa vinha depois, e `has_approval` passava a relatar uma aprovação que
        # ninguém deu — o pior defeito possível neste módulo.
        destino = state_machine.transition(ciclo.state, state_machine.APPROVED,
                                           recorder=self._recorder(cycle_id))
        self._conexao.execute("BEGIN IMMEDIATE")
        try:
            self._conexao.execute(
                "INSERT OR IGNORE INTO approval (cycle_id, revision_hash, kind, actor,"
                " created_at) VALUES (?,?,?,?,?)",
                (cycle_id, revision_hash_value, str(kind), str(actor), _now()))
            self._conexao.execute(
                "UPDATE review_cycle SET state = ?, updated_at = ? WHERE cycle_id = ?",
                (destino, _now(), cycle_id))
            self._conexao.execute("COMMIT")
        except Exception:
            try:
                self._conexao.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise

    def authorize(self, cycle_id: str, revision_hash_value: str) -> PlanCycle:
        """Confere o hash e autoriza. Recusa quando o hash não é o plano atual.

        É o único caminho para `EXECUTION_AUTHORIZED`, e por isso a conferência não pode ser
        pulada por quem chama.
        """
        if not self.has_approval(cycle_id, revision_hash_value):
            raise StoreError("sem aprovacao registrada para este hash")
        atual = self.current_revision(cycle_id)
        if atual is None or atual.revision_hash != revision_hash_value:
            raise StoreError("o hash aprovado nao e o plano atual")
        return self.set_state(cycle_id, state_machine.EXECUTION_AUTHORIZED)

    def record_choice(self, cycle_id: str, revision_hash_value: str, *, choice: str,
                      feedback: str = "", actor: str = "") -> None:
        self._conexao.execute(
            "INSERT INTO user_choice (cycle_id, revision_hash, choice, feedback, actor,"
            " created_at) VALUES (?,?,?,?,?,?)",
            (cycle_id, revision_hash_value, str(choice), str(feedback), str(actor), _now()))

    def cancel(self, cycle_id: str, *, actor: str = "") -> PlanCycle:
        atual = self.current_revision(cycle_id)
        self.record_choice(cycle_id, atual.revision_hash if atual else "",
                           choice="CANCEL", actor=actor)
        return self.set_state(cycle_id, state_machine.CANCELLED)
