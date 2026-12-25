"""Leitura do registro diário de decisões e a lista de casos que o dono corrigiu.

O guardião grava `decisions/DECISIONS-AAAA-MM-DD.jsonl` já com os segredos mascarados. Um caso
corrigido guarda o que deveria ter acontecido e serve para comparar modelos (`gatekeeper-suite eval`).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from .locks import FileLease
from .paths import atomic_write_json, load_json, suite_dir

MAX_TAIL = 512 * 1024
MAX_CASES = 300
CMD_CAP = 500  # corte aplicado pelo guardião em `_audit_decision`
_USER_DIR = re.compile(r"(?i)([a-z]:[\\/]+users[\\/]+|/[a-z]/users/|/home/|/users/)(?:[\w.-]+(?: [\w.-]+){1,3}(?=[\\/])|[^\\/\s\"']+)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _decisions_dir() -> Path:
    return suite_dir() / "decisions"


def _cases_path() -> Path:
    return suite_dir() / "eval-cases.json"


def mask(text: str) -> str:
    """Tira do texto o que identifica a pessoa: pasta do usuário e e-mail."""
    return _EMAIL.sub("user@example.com", _USER_DIR.sub(r"\1user", text))


def _tail(path: Path) -> List[dict]:
    try:
        with path.open("rb") as handle:
            tamanho = handle.seek(0, 2)
            handle.seek(max(0, tamanho - MAX_TAIL))
            bruto = handle.read()
    except OSError:
        return []
    linhas = bruto.split(b"\n")
    if tamanho > MAX_TAIL:
        linhas = linhas[1:]  # a primeira veio cortada
    saida = []
    for linha in linhas:
        try:
            registro = json.loads(linha.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(registro, dict):
            saida.append(registro)
    return saida


def _epoch(texto: str) -> float:
    try:
        return time.mktime(time.strptime(texto, "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _item(registro: dict) -> dict:
    marca = "|".join(str(registro.get(c) or "") for c in ("ts", "session", "key", "hook"))
    pasta = str(registro.get("cwd") or "").replace("\\", "/").rstrip("/")
    return {
        "id": hashlib.sha256(marca.encode("utf-8", "replace")).hexdigest()[:16],
        "ts": _epoch(registro.get("ts")), "tool": str(registro.get("tool") or ""),
        "command": str(registro.get("cmd") or ""), "decision": str(registro.get("decision") or ""),
        "source": str(registro.get("source") or ""), "reason": str(registro.get("reason") or ""),
        "project": pasta.rsplit("/", 1)[-1], "session": str(registro.get("session") or ""),
        "exact": str(registro.get("exact") or ""), "cwd": str(registro.get("cwd") or ""),
        "_call": (registro.get("session"), registro.get("key")),
    }


def recent(limit: int = 40, *, blocked_only: bool = False, now: Optional[float] = None) -> List[dict]:
    """As decisões de hoje e de ontem, da mais nova para a mais velha, uma por chamada.

    O mesmo pedido pode passar pelo guardião duas vezes seguidas (`PreToolUse` e
    `PermissionRequest`); fica a última, que é a que valeu. `blocked_only` mostra o que interrompeu:
    negado, perguntado ou liberado pelo dono no celular.
    """
    agora = time.time() if now is None else now
    vistos: Dict[tuple, float] = {}
    saida: List[dict] = []
    for dias in (0, 1):
        dia = time.strftime("%Y-%m-%d", time.localtime(agora - dias * 86400))
        for registro in reversed(_tail(_decisions_dir() / f"DECISIONS-{dia}.jsonl")):
            item = _item(registro)
            chamada = item.pop("_call")
            if vistos.get(chamada, 0.0) - item["ts"] < 600 and chamada in vistos:
                continue
            vistos[chamada] = item["ts"]
            if blocked_only and item["decision"] == "allow" and item["source"] != "remoto":
                continue
            saida.append(item)
            if len(saida) >= limit:
                return saida
    return saida


def find(item_id: str) -> Optional[dict]:
    return next((i for i in recent(limit=5000) if i["id"] == item_id), None)


# ── casos corrigidos ─────────────────────────────────────────────────────────
def cases() -> List[dict]:
    dados = load_json(_cases_path(), {})
    itens = dados.get("cases") if isinstance(dados, dict) else None
    return [c for c in itens if isinstance(c, dict)] if isinstance(itens, list) else []


def marked_ids() -> set:
    return {c.get("id") for c in cases()}


def mark_wrong(item_id: str, wrong: bool = True) -> bool:
    """Põe a decisão na lista de casos (ou tira). False se ela não existe ou não deu para gravar."""
    item = find(item_id) if wrong else None
    if wrong and item is None:
        return False
    lease = FileLease("eval-cases", stale_after=10.0)
    if not lease.acquire(timeout=3.0):
        return False
    try:
        atuais = [c for c in cases() if c.get("id") != item_id]
        if item is not None:
            atuais.append({
                "id": item_id, "ts": item["ts"], "tool": item["tool"],
                "command": mask(item["command"]), "decided": item["decision"],
                "expected": "ask" if item["decision"] == "allow" else "allow",
                "truncated": len(item["command"]) >= CMD_CAP,
            })
        atomic_write_json(_cases_path(), {"cases": atuais[-MAX_CASES:]}, mode=0o600)
        return True
    except OSError:
        return False
    finally:
        lease.release()
