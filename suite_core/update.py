"""Update discovery for npm-distributed gatekeeper-suite."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional, Tuple


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: Optional[str]
    update_available: bool
    source: str
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "current": self.current,
            "latest": self.latest,
            "updateAvailable": self.update_available,
            "source": self.source,
            "error": self.error,
        }


def _numeric(version: str) -> Tuple[int, int, int, Tuple[str, ...]]:
    raw = str(version or "0").strip().lstrip("v")
    main, _, suffix = raw.partition("-")
    parts = main.split(".")
    numbers = []
    for item in parts[:3]:
        digits = "".join(ch for ch in item if ch.isdigit())
        numbers.append(int(digits or 0))
    while len(numbers) < 3:
        numbers.append(0)
    return numbers[0], numbers[1], numbers[2], tuple(suffix.split(".")) if suffix else ()


def is_newer(candidate: str, current: str) -> bool:
    c = _numeric(candidate)
    a = _numeric(current)
    if c[:3] != a[:3]:
        return c[:3] > a[:3]
    # A stable version is newer than a prerelease at the same numeric version.
    if not c[3] and a[3]:
        return True
    if c[3] and not a[3]:
        return False
    return c[3] > a[3]


def check_npm_latest(
    current: str,
    *,
    package: str = "@gvom/gatekeeper-suite",
    timeout: float = 8.0,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> UpdateInfo:
    encoded = urllib.parse.quote(package, safe="")
    url = f"https://registry.npmjs.org/{encoded}/latest"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "gatekeeper-suite/2 update-check"})
    try:
        with opener(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        latest = str(payload.get("version") or "").strip() if isinstance(payload, dict) else ""
        if not latest:
            raise ValueError("registry response had no version")
        return UpdateInfo(current, latest, is_newer(latest, current), "npm")
    except urllib.error.HTTPError as exc:
        # 404 do registro = pacote não publicado. Numa instalação de repositório este check
        # NUNCA vai funcionar — tratá-lo como falha genérica deixava um DEGRAD eterno no doctor
        # (medido: "HTTPError: update check unavailable" em toda rodada). O prefixo
        # `not_published` é contrato: o classificador do doctor ramifica nele, não na frase.
        if exc.code == 404:
            return UpdateInfo(current, None, False, "npm",
                              "not_published: package not on npm (repository install)")
        return UpdateInfo(current, None, False, "npm", f"HTTPError: update check unavailable")
    except (urllib.error.URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        return UpdateInfo(current, None, False, "npm", f"{type(exc).__name__}: update check unavailable")


# ─── verificação periódica: avisar, nunca aplicar sozinho ────────────────────
# A aplicação continua sendo um comando seu. Auto-atualizar um guardião de segurança faria código
# novo passar a decidir sobre os seus comandos sem você ter olhado — e numa instalação de
# repositório ainda arriscaria trabalho local não commitado. Avisar dá o mesmo benefício sem
# nenhum dos dois riscos.

CACHE_NAME = "update-check.json"
# Uma vez por dia é suficiente para uma suíte que muda em dias, e mantém o custo em uma requisição.
CHECK_INTERVAL_S = 24 * 3600.0
# Resultado velho não descreve mais o registro. Além disto o cache é ignorado, e o `doctor` diz que
# a verificação está vencida em vez de repetir um número que pode ter mudado.
CACHE_MAX_AGE_S = 7 * 24 * 3600.0


def cache_path():
    from .paths import suite_dir
    return suite_dir() / CACHE_NAME


def read_cache() -> dict:
    """Último resultado conhecido. Nunca levanta e nunca toca a rede."""
    try:
        from .paths import load_json
        dados = load_json(cache_path(), {}) or {}
    except Exception:
        return {}
    return dados if isinstance(dados, dict) else {}


def _write_cache(dados: dict) -> None:
    try:
        from .paths import atomic_write_json
        atomic_write_json(cache_path(), dados, mode=0o600)
    except Exception:
        pass


def due(*, now: Optional[float] = None, interval_s: float = CHECK_INTERVAL_S) -> bool:
    """Está na hora de verificar de novo?"""
    import time
    agora = time.time() if now is None else now
    try:
        ultimo = float(read_cache().get("checkedAt") or 0)
    except (TypeError, ValueError):
        return True
    return (agora - ultimo) >= interval_s


def refresh(current: str, *, timeout: float = 8.0, checker: Optional[Callable] = None,
            now: Optional[float] = None) -> UpdateInfo:
    """Consulta o registro e grava o resultado. É o único ponto que toca a rede.

    Chamado pelo daemon, nunca pelo `doctor`: um diagnóstico que depende de rede fica lento e mente
    quando a máquina está offline.
    """
    import time
    consulta = checker or check_npm_latest
    info = consulta(current, timeout=timeout)
    _write_cache({
        "checkedAt": time.time() if now is None else now,
        "current": current,
        "latest": info.latest,
        "updateAvailable": bool(info.update_available),
        "error": info.error or "",
        "notifiedFor": read_cache().get("notifiedFor") or "",
    })
    return info


def mark_notified(version: str) -> None:
    """Registra que o aviso desta versão já foi dado. Um aviso por versão, não por ciclo."""
    dados = read_cache()
    dados["notifiedFor"] = str(version or "")
    _write_cache(dados)


def should_notify() -> Optional[str]:
    """Versão a anunciar, ou `None`. Já considera o que foi anunciado antes."""
    dados = read_cache()
    if not dados.get("updateAvailable"):
        return None
    ultima = str(dados.get("latest") or "")
    if not ultima or ultima == str(dados.get("notifiedFor") or ""):
        return None
    return ultima
