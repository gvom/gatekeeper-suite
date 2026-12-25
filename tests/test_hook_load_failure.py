"""Gatekeeper que não carrega vira pergunta, não liberação (auditoria 2026-12-25, A3)."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _roda(pasta, evento):
    shutil.copy2(ROOT / "gatekeeper" / "run_gatekeeper.py", pasta)
    (pasta / "gatekeeper.py").write_text("raise RuntimeError('x')\n", encoding="utf-8")
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(pasta), "GATEKEEPER_INSIDE": ""}
    dados = {"hook_event_name": evento, "tool_name": "Bash", "tool_input": {"command": "ls"}}
    return subprocess.run([sys.executable, str(pasta / "run_gatekeeper.py")], input=json.dumps(dados),
                          env=env, capture_output=True, text=True, timeout=60)


def test_pre_tool_use_pergunta(tmp_path):
    saida = _roda(tmp_path, "PreToolUse")
    assert saida.returncode == 0
    assert json.loads(saida.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_outro_evento_so_avisa(tmp_path):
    saida = _roda(tmp_path, "PermissionRequest")
    assert (saida.returncode, saida.stdout.strip()) == (0, "")
    assert "RuntimeError" in saida.stderr
