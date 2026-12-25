"""Tunel da API da Mini App: de onde vem a URL publica e quem sobe o cliente.

Duas fontes, nesta ordem: `GATEKEEPER_MINIAPP_API_URL` (hostname estavel — named tunnel, o
recomendado) e, na falta, a URL que o cliente de tunel anunciou no stdout (quick tunnel, muda a
cada subida). `cloudflared` e o unico cliente gerido pelo daemon nesta versao; `none` significa
"o dono gerencia o tunel por fora" — ngrok/tailscale entram aqui quando houver pedido.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Callable, Optional, Tuple

from ..i18n import tr
from ..locks import FileLease, pid_alive, pid_reused
from ..no_window import run_kwargs
from ..paths import atomic_write_json, load_json, suite_dir

TUNNEL_FILE = "miniapp-tunnel.json"
QUICK_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
# Achado ao vivo (Rodada 5): `ensure_tunnel()` nao tinha NENHUMA trava -- so `ensure_miniapp()`
# (api_process.py) usa FileLease. Sob concorrencia (varias chamadas quase simultaneas -- medido:
# 27 `cloudflared.exe` ao mesmo tempo, todos escutando o mesmo túnel na pratica um por vez, o
# resto zumbi), cada chamada lia o mesmo pid "morto" antes de qualquer uma escrever o novo, e
# todas subiam a sua propria copia. Mesmo nome de padrao que `api_process.START_LEASE`, arquivo
# proprio pra nao competir pela MESMA lease por engano.
START_LEASE = "miniapp-tunnel-start"
START_TIMEOUT_S = 5.0

# Achado ao vivo (2026-09-29): depois de hibernacoes seguidas o `cloudflared` seguia VIVO, a API
# local respondia 200, mas o hostname do quick tunnel ja nao existia (NXDOMAIN). "pid vivo" era o
# unico criterio de saude do tunel, entao o daemon nunca o recriava e a Mini App ficava presa em
# "Backend indisponivel" por dias. A URL publica agora e sondada de verdade.
PROBE_INTERVAL_S = 60.0
PROBE_FAILS_TO_RESTART = 2
PROBE_TIMEOUT_S = 6.0
# Intervalo de relogio de parede entre sondas muito maior que o do ciclo = a maquina dormiu. Nesse
# caso uma unica falha ja basta: o quick tunnel raramente sobrevive a uma suspensao longa.
SUSPEND_GAP_S = 300.0
# Processo vivo que nunca anunciou URL (thread de leitura morreu, saida mudou de formato).
URL_ANNOUNCE_GRACE_S = 120.0
# GATE-20261222-01: com a Cloudflare sem publicar o DNS do quick tunnel, tunel novo nasce morto e
# reciclar nao cura. Cada reciclagem sem uma sonda boa no meio dobra a espera ate a proxima.
RECYCLE_BACKOFF_BASE_S = 120.0
RECYCLE_BACKOFF_CAP_S = 1800.0
PROBE_ROUTE = "/v1/miniapp/health"
CLOUDFLARED_LOG = "cloudflared.log"


def _effective(key: str, *, cwd: str = "") -> Tuple[str, str]:
    from ..config_registry import effective
    return effective(key, cwd=cwd)


def _https(url: str) -> str:
    url = str(url or "").strip().rstrip("/")
    return url if url.lower().startswith("https://") else ""


def _ler(base) -> dict:
    dados = load_json(base / TUNNEL_FILE, None)
    return dados if isinstance(dados, dict) else {}


def record_public_url(url: str, base_dir=None) -> None:
    base = base_dir or suite_dir()
    atual = _ler(base)
    atual["url"] = _https(url)
    atual["ts"] = time.time()
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)


def public_url(base_dir=None) -> str:
    try:
        fixa = _https(_effective("GATEKEEPER_MINIAPP_API_URL")[0])
    except Exception:
        fixa = ""
    if fixa:
        return fixa
    base = base_dir or suite_dir()
    return _https(_ler(base).get("url") or "") or _https(discover_url(base))


def start_cloudflared(port: int, base_dir=None) -> Optional[int]:
    """`cloudflared tunnel --url http://127.0.0.1:<port> --logfile <base>/cloudflared.log`.

    Antes a URL vinha de uma thread lendo o stdout por pipe. Achado ao vivo (2026-09-29): essa
    thread vive no processo que SUBIU o tunel. Se ele sai (monitor reiniciado, CLI de uma vez so),
    a URL nunca e gravada e o cloudflared fica escrevendo num pipe sem leitor. O log em arquivo
    nao depende de quem subiu; `discover_url()` le a URL de la a qualquer momento.
    """
    base = base_dir or suite_dir()
    arquivo = base / CLOUDFLARED_LOG
    try:
        arquivo.write_text("", encoding="utf-8")  # a URL de uma subida anterior nao pode valer
    except OSError:
        pass
    comando = ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{int(port)}", "--no-autoupdate",
               "--logfile", str(arquivo)]
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL}
    # Console oculto, nao DETACHED_PROCESS: sem console, cada filho (claude, taskkill) abria janela.
    from suite_core.no_window import service_kwargs
    kwargs.update(service_kwargs())
    try:
        return subprocess.Popen(comando, **kwargs).pid
    except OSError:
        return None


def discover_url(base_dir=None) -> str:
    """URL do quick tunnel lida do log do cloudflared; grava no arquivo do tunel quando acha."""
    base = base_dir or suite_dir()
    try:
        texto = (base / CLOUDFLARED_LOG).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    achados = QUICK_URL_RE.findall(texto)
    if not achados:
        return ""
    url = achados[-1]
    if url != _https(_ler(base).get("url") or ""):
        record_public_url(url, base)
        _log_tunel(base, "url publica anunciada")
    return url


def probe_public(url: str, *, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """GET real na URL publica (DNS + borda + tunel + API). Qualquer falha -> False."""
    import urllib.request
    try:
        with urllib.request.urlopen(url.rstrip("/") + PROBE_ROUTE, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _kill_pid(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                           **run_kwargs())
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _log_tunel(base, texto: str) -> None:
    try:
        with open(base / "miniapp.log", "a", encoding="utf-8") as log:
            log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [TUNNEL] {texto}\n")
    except OSError:
        pass


def _em_recuo(estado: dict, agora: float) -> bool:
    """True enquanto a espera depois da ultima reciclagem sem sucesso nao venceu."""
    reciclagens = int(estado.get("recycles") or 0)
    if not reciclagens:
        return False
    espera = min(RECYCLE_BACKOFF_CAP_S, RECYCLE_BACKOFF_BASE_S * 2 ** min(reciclagens, 10))
    return 0 <= agora - float(estado.get("recycled_ts") or 0.0) < espera


def _tunel_zumbi(base, *, clock: Callable[[], float],
                 prober: Callable[[str], bool]) -> str:
    """Motivo se o cloudflared vivo nao serve mais a URL publica; '' se esta saudavel ou se ainda
    nao e hora de sondar. Grava o estado da sonda no proprio arquivo do tunel."""
    try:
        if _https(_effective("GATEKEEPER_MINIAPP_API_URL")[0]):
            return ""  # hostname fixo (named tunnel): nao e o quick tunnel efemero
    except Exception:
        pass
    if not _https(_ler(base).get("url") or ""):
        discover_url(base)
    atual = _ler(base)
    url = _https(atual.get("url") or "")
    agora = clock()
    if not url:
        ts = float(atual.get("ts") or 0.0)
        if ts and agora - ts > URL_ANNOUNCE_GRACE_S and not _em_recuo(atual, agora):
            return tr("cloudflared vivo há {n}s sem anunciar URL",
                      "cloudflared alive for {n}s without announcing a URL", n=int(agora - ts))
        return ""
    ultima = float(atual.get("probe_ts") or 0.0)
    salto = bool(ultima) and (agora - ultima) > SUSPEND_GAP_S
    if ultima and not salto and agora - ultima < PROBE_INTERVAL_S:
        return ""
    ok = prober(url)
    falhas = 0 if ok else int(atual.get("probe_fails") or 0) + 1
    atual["probe_ts"] = agora
    atual["probe_fails"] = falhas
    if ok:
        atual["recycles"] = 0
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)
    if ok:
        return ""
    if salto or (falhas >= PROBE_FAILS_TO_RESTART and not _em_recuo(atual, agora)):
        causa = (tr("após retomada da suspensão", "after resuming from suspension") if salto
                 else tr("{n} sondas seguidas", "{n} probes in a row", n=falhas))
        return tr("url pública não responde ({causa})", "public url does not answer ({causa})",
                  causa=causa)
    return ""


def _pid_vivo_no_arquivo(base) -> int:
    """0 se ninguem anunciado ou anunciado morto; o pid, se vivo."""
    atual = _ler(base)
    try:
        pid = int(atual.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    return pid if (pid and pid_alive(pid) and not pid_reused(pid, base / TUNNEL_FILE)) else 0


def stop_tunnel(base_dir=None) -> bool:
    """Encerra o cloudflared anunciado, se ainda for o mesmo processo."""
    pid = _pid_vivo_no_arquivo(base_dir or suite_dir())
    if pid:
        _kill_pid(pid)
    return True


def ensure_tunnel(base_dir=None, *, port: int, starter: Callable[[], Optional[int]] = None,
                  clock: Callable[[], float] = time.time,
                  sleep: Callable[[float], None] = time.sleep,
                  prober: Callable[[str], bool] = None,
                  killer: Callable[[int], None] = None) -> dict:
    base = base_dir or suite_dir()
    try:
        modo = str(_effective("GATEKEEPER_MINIAPP_TUNNEL")[0] or "none").strip().lower()
    except Exception:
        modo = "none"
    if modo != "cloudflared":
        return {"ok": True, "code": "external", "reason": tr("túnel gerido fora da suíte (ou ausente)",
                             "tunnel managed outside the suite (or absent)")}
    pid = _pid_vivo_no_arquivo(base)
    reciclado = ""
    if pid:
        motivo = _tunel_zumbi(base, clock=clock, prober=prober or probe_public)
        if not motivo:
            return {"ok": True, "code": "running", "reason": tr("cloudflared vivo (pid {pid})", "cloudflared alive (pid {pid})", pid=pid)}
        # Tunel zumbi: encerra e deixa o caminho normal de partida subir outro (URL nova; o
        # daemon reregistra o Menu Button quando `public_url()` muda).
        _log_tunel(base, f"reciclando cloudflared pid {pid}: {motivo}")
        (killer or _kill_pid)(pid)
        atual = _ler(base)
        atual.update({"pid": 0, "url": "", "probe_ts": 0.0, "probe_fails": 0,
                      "recycles": int(atual.get("recycles") or 0) + 1, "recycled_ts": clock()})
        atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)
        reciclado = motivo
    # Trava de partida (achado ao vivo, Rodada 5) -- sem isto, duas chamadas quase simultaneas
    # liam o mesmo pid morto e subiam cloudflared cada uma a sua conta, e nenhuma tratava a outra
    # como concorrente porque nada aqui serializava.
    partida = FileLease(START_LEASE, directory=base, clock=clock, sleep=sleep)
    if not partida.acquire(timeout=START_TIMEOUT_S):
        pid = _pid_vivo_no_arquivo(base)
        if pid:
            return {"ok": True, "code": "running", "reason": tr("cloudflared subiu pelo concorrente",
                                 "cloudflared was started by the concurrent process")}
        return {"ok": False, "code": "start_lease_busy",
                "reason": tr("lease de partida do túnel ocupado e sem túnel vivo",
                             "tunnel start lease is taken and no tunnel is alive")}
    try:
        pid = _pid_vivo_no_arquivo(base)  # double-check sob o lease
        if pid:
            return {"ok": True, "code": "running", "reason": tr("cloudflared vivo (pid {pid}, double-check)",
                                 "cloudflared alive (pid {pid}, double-check)", pid=pid)}
        pid_novo = (starter or (lambda: start_cloudflared(port, base)))()
        if pid_novo is None:
            return {"ok": False, "code": "spawn_failed", "reason": tr("cloudflared não iniciou (instalado? no PATH?)",
                                 "cloudflared did not start (installed? on PATH?)")}
        atual = _ler(base)
        # URL e sonda eram do tunel anterior; `recycles` fica, porque o recuo atravessa partidas.
        atual.update({"pid": pid_novo, "url": "", "probe_ts": 0.0, "probe_fails": 0})
        atual["ts"] = clock()
        atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)
        if reciclado:
            return {"ok": True, "code": "respawned",
                    "reason": tr("cloudflared recriado (pid {pid}): {motivo}",
                                 "cloudflared recreated (pid {pid}): {motivo}",
                                 pid=pid_novo, motivo=reciclado)}
        return {"ok": True, "code": "spawned", "reason": tr("cloudflared iniciado (pid {pid})", "cloudflared started (pid {pid})",
                             pid=pid_novo)}
    finally:
        partida.release()
