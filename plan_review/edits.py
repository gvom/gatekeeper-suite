"""Plano editado e anotado por você antes de aprovar (GATE-20261223-07).

A página manda só os trechos trocados, por número de linha, e nunca o plano inteiro: assim um texto
mascarado ou desatualizado não tem como sobrescrever o original. Quem aplica é o hook que perguntou,
sobre o texto que ele mesmo mostrou, e o arquivo só é gravado se ainda for esse texto.
"""
from __future__ import annotations

import difflib
import os
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from suite_core.i18n import tr
from suite_core.paths import config_base_dir

from .normalize import revision_hash

MAX_EDITS = 60
# Cabe no limite de 16 KB por pedido do túnel, com folga para o resto do corpo.
MAX_EDIT_CHARS = 12000

Edit = Tuple[int, int, str]


def parse_edits(bruto: Any) -> Optional[List[Edit]]:
    """Trechos validados e em ordem, ou `None` quando a forma não é aceitável."""
    if bruto in (None, []):
        return []
    if not isinstance(bruto, list) or len(bruto) > MAX_EDITS:
        return None
    saida: List[Edit] = []
    for item in bruto:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            return None
        inicio, fim = item.get("from"), item.get("to")
        if type(inicio) is not int or type(fim) is not int or not 0 <= inicio <= fim:
            return None
        saida.append((inicio, fim, item["text"]))
    saida.sort(key=lambda e: (e[0], e[1]))
    if any(b[0] < a[1] or b[0] == a[0] for a, b in zip(saida, saida[1:])):
        return None
    return saida if sum(len(e[2]) for e in saida) <= MAX_EDIT_CHARS else None


def apply(plan: str, edits: Sequence[Edit], note: str = "") -> Optional[str]:
    """O plano com os trechos trocados e a sua nota no fim. `None` se um trecho não existe nele."""
    linhas = plan.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if any(fim > len(linhas) for _i, fim, _t in edits):
        return None
    for inicio, fim, texto in reversed(edits):
        linhas[inicio:fim] = texto.replace("\r\n", "\n").split("\n") if texto else []
    novo = "\n".join(linhas)
    if note.strip():
        titulo = tr("Notas de quem aprovou", "Notes from the approver")
        novo = f"{novo.rstrip()}\n\n## {titulo}\n\n{note.strip()}\n"
    return novo if novo.strip() else None


def _is_plan_file(caminho: Path, cwd: str) -> bool:
    pastas = [config_base_dir() / "plans"] + ([Path(cwd) / ".claude" / "plans"] if cwd else [])
    alvo = os.path.normcase(os.path.realpath(caminho.parent))
    return (caminho.suffix.lower() == ".md" and not caminho.is_symlink()
            and any(alvo == os.path.normcase(os.path.realpath(p)) for p in pastas))


def save(path: str, cwd: str, shown_hash: str, novo: str) -> bool:
    """Grava no arquivo do plano. Só se é um arquivo de plano e ainda tem o texto que você viu."""
    if not path:
        return False
    caminho = Path(path)
    temporario = caminho.with_name(f".{caminho.name}.{os.getpid()}.tmp")
    try:
        if not caminho.is_absolute() or not _is_plan_file(caminho, cwd):
            return False
        with open(caminho, encoding="utf-8", newline="") as f:
            atual = f.read()
        if revision_hash(atual) != shown_hash:
            return False
        with open(temporario, "w", encoding="utf-8", newline="") as f:
            f.write(novo.replace("\n", "\r\n") if "\r\n" in atual else novo)
        os.replace(temporario, caminho)
        return True
    except (OSError, UnicodeError):
        temporario.unlink(missing_ok=True)
        return False


def as_diff(antes: str, depois: str) -> str:
    return "\n".join(difflib.unified_diff(antes.splitlines(), depois.splitlines(), lineterm="", n=2))


def as_text(trechos: Iterable[dict], note: str) -> str:
    """As alterações por extenso, para quando elas não casam com o plano e não há diff possível."""
    partes = [tr("Linhas {i} a {f}, trocar por:\n{t}", "Lines {i} to {f}, replace with:\n{t}",
                 i=e["from"] + 1, f=e["to"], t=e["text"] or tr("(apagar)", "(delete)")) for e in trechos]
    return "\n\n".join(partes + ([note] if note else []))
