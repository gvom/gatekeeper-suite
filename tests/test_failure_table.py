"""A tabela "What happens when something fails" do README bate com o código, linha por linha."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(ROOT / "gatekeeper"), str(ROOT)) if p not in sys.path]
import gatekeeper as guard  # noqa: E402

README = (ROOT / "README.md").read_text("utf-8")
EVENTO = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ferramenta x"},
          "session_id": "s-falha", "cwd": str(ROOT)}


def _linha(comeco: str) -> list:
    linha = next(li for li in README.splitlines() if li.startswith(f"| {comeco}"))
    return [celula.strip(" *") for celula in linha.strip("|").split("|")][1:]


@pytest.fixture
def sem_modelo(monkeypatch):
    monkeypatch.setattr(guard, "_resolver_llm_call", lambda *_a, **_k: None)
    monkeypatch.setattr(guard, "_headless_last_resort", lambda *_a, **_k: (None, "off"))
    monkeypatch.setattr(guard, "FAILOPEN_MAX_RISK", "medium")
    monkeypatch.setattr(guard, "PARANOID_MODE", False)
    monkeypatch.setattr(guard, "_failopen_count_inc", lambda: None)
    return monkeypatch


@pytest.mark.parametrize("risco,linha", [("medium", "No model answers, risk up to"), ("high", "No model answers, higher")])
def test_sem_modelo(sem_modelo, risco, linha):
    sem_modelo.setattr(guard, "_risk_tier", lambda _e: risco)
    manual, balanced, total = _linha(linha)
    decisao, _motivo = guard._infra_fallback(EVENTO, "ask", "teste")
    assert manual.startswith({"allow": "allows", "ask": "asks"}[decisao])
    for piso, texto in (("balanced", balanced), ("open", total)):
        sem_modelo.setattr(guard, "_auto_floor", lambda *_a, piso=piso, **_k: piso)
        resposta = guard._autonomous_resolve(EVENTO, "ask", "teste")
        assert texto.startswith({"allow": "allows", "deny": "denies"}[resposta[0]]), (piso, resposta)


def test_guardiao_que_nao_carrega_pergunta(tmp_path):
    shutil.copy(ROOT / "gatekeeper" / "run_gatekeeper.py", tmp_path)
    (tmp_path / "gatekeeper.py").write_text("raise RuntimeError('x')", encoding="utf-8")
    saida = subprocess.run([sys.executable, str(tmp_path / "run_gatekeeper.py")], input=json.dumps(EVENTO).encode(),
                           capture_output=True, timeout=30)
    assert json.loads(saida.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert all("asks" in celula for celula in _linha("Gatekeeper itself does not load"))
