"""A mesma versão em todo lugar que a anuncia (auditoria, A1)."""
import json
from pathlib import Path

from suite_core.constants import SUITE_VERSION

ROOT = Path(__file__).resolve().parent.parent


def test_pacote_e_codigo_anunciam_a_mesma_versao():
    pacote = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert pacote["version"] == SUITE_VERSION


def test_changelog_tem_a_versao():
    assert f"## [{SUITE_VERSION}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
