"""Sem disco, a chave que assina o Autônomo não pode ser previsível (auditoria 2026-12-25, A3)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _pasta in (ROOT, ROOT / "gatekeeper"):
    if str(_pasta) not in sys.path:
        sys.path.insert(0, str(_pasta))

import gatekeeper as qg  # noqa: E402


def test_sem_disco_nenhuma_assinatura_confere(tmp_path, monkeypatch):
    monkeypatch.setattr(qg, "_SECRET_KEY_FILE", str(tmp_path / "nao" / "existe.key"))
    assert qg._autonomous_sig("s") != qg._autonomous_sig("s")


def test_chave_gravada_e_reaproveitada(tmp_path, monkeypatch):
    monkeypatch.setattr(qg, "_SECRET_KEY_FILE", str(tmp_path / "teste.key"))
    assert qg._autonomous_sig("s") == qg._autonomous_sig("s")
