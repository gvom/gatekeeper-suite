"""`explain` diz o resultado em cada modo, com acentos corretos (auditoria 2026-12-25, Q4)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _explain(pasta, *args, idioma="pt"):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(pasta), "GATEKEEPER_UI_LANGUAGE": idioma}
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    saida = subprocess.run([sys.executable, str(ROOT / "suite_cli.py"), "explain", *args],
                           cwd=ROOT, env=env, capture_output=True, timeout=60)
    assert saida.returncode == 0, saida.stderr[-400:]
    return saida.stdout.decode("utf-8")


def test_mostra_os_dois_modos_autonomos(tmp_path):
    texto = _explain(tmp_path, "ls")
    assert "Autônomo:" in texto and "Autônomo total:" in texto


def test_json_traz_a_parada_de_cada_modo(tmp_path):
    dados = json.loads(_explain(tmp_path, "--json", "ls"))
    assert dados["stops_by_mode"] == {"balanced": False, "open": False}


def test_em_ingles(tmp_path):
    assert "Fully autonomous:" in _explain(tmp_path, "ls", idioma="en")
