"""Número inválido na configuração vira o padrão, em vez de derrubar o hook (auditoria 2026-12-25, A3)."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODIGO = "import gatekeeper as g; print(g.REQUEST_TIMEOUT, g.CB_THRESHOLD)"


def _importa(pasta, timeout, limite):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(pasta), "PYTHONPATH": str(ROOT),
           "GATEKEEPER_TIMEOUT": timeout, "GATEKEEPER_CB_THRESHOLD": limite}
    return subprocess.run([sys.executable, "-c", CODIGO], cwd=ROOT / "gatekeeper", env=env,
                          capture_output=True, text=True, timeout=60)


def test_valor_invalido_vira_o_padrao(tmp_path):
    assert _importa(tmp_path, "180s", "").stdout.split() == ["180", "3"]


def test_valor_valido_continua_valendo(tmp_path):
    assert _importa(tmp_path, "42", "9").stdout.split() == ["42", "9"]
