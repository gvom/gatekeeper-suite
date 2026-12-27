"""Decision Inbox: onde a Mini App deposita respostas e o laco do hook as recolhe.

Um JSON por card em `suite_dir()/miniapp/cards/<id>.json`, `0o600`, escrito com
`atomic_write_json`; toda mutacao roda sob `FileLease("miniapp-inbox")` com read-compare-write
no MESMO closure — e o mesmo desenho do `_remote_ask_cas` do guardiao, e pelo mesmo motivo: duas
autoridades sobre a mesma decisao e o pior defeito possivel aqui.

Estados: open -> answered (pela API, uma vez) -> consumed (pelo laco do hook, uma vez).
open -> closed quando o fluxo termina por outro caminho (chat/prazo). Silencio nunca vira
resposta; arquivo ilegivel vira None.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ..locks import FileLease
from ..paths import atomic_write_json, load_json, suite_dir

OPEN, ANSWERED, CONSUMED, CLOSED = "open", "answered", "consumed", "closed"
LEASE = "miniapp-inbox"
GC_GRACE_S = 600.0
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


@dataclass(frozen=True)
class Card:
    id: str
    kind: str
    payload: dict
    options: list
    state: str
    ts: float
    ttl: float
    session_id: str = ""


def cards_dir(base_dir=None) -> Path:
    return (base_dir or suite_dir()) / "miniapp" / "cards"


def _caminho(card_id: str, base_dir) -> Optional[Path]:
    if not isinstance(card_id, str) or not _ID_RE.match(card_id):
        return None
    return cards_dir(base_dir) / f"{card_id}.json"


def _ler(caminho: Path) -> Optional[dict]:
    dados = load_json(caminho, None)
    return dados if isinstance(dados, dict) and dados.get("id") else None


def _vencido(dados: dict, agora: float) -> bool:
    return agora - float(dados.get("ts") or 0.0) > float(dados.get("ttl") or 0.0)


def deadline(dados: dict) -> float:
    return float(dados.get("ts") or 0.0) + float(dados.get("ttl") or 0.0)


def expired(dados: dict) -> bool:
    """Ainda `open`, mas quem esperava ja desistiu."""
    return dados.get("state") == OPEN and _vencido(dados, time.time())


def _resumo(dados: dict) -> dict:
    """O que identifica uma permissao na lista: ferramenta, risco e comeco do comando (ja redigido)."""
    payload = dados.get("payload") or {}
    return {campo: str(payload.get(campo) or "")[:120] for campo in ("tool", "tier", "detail")}


LABEL_MAX = 160


def _rotulo(dados: dict) -> str:
    """O que distingue o pedido na lista: a pergunta, o motivo da parada ou o arquivo do plano."""
    payload = dados.get("payload") or {}
    if dados.get("kind") == "question":
        perguntas = payload.get("questions")
        primeira = perguntas[0] if isinstance(perguntas, list) and perguntas else {}
        texto = primeira.get("question") if isinstance(primeira, dict) else ""
    elif dados.get("kind") == "session_stopped":
        texto = payload.get("reason")
    elif dados.get("kind") == "policy":
        texto = payload.get("project")
    else:
        return re.split(r"[\\/]", str(payload.get("plan_file_path") or ""))[-1][:80]
    from ..redaction import redact_value
    # Mascara antes de cortar: um segredo partido no corte deixaria de ser reconhecido.
    return " ".join(redact_value(str(texto or "")[:4000]).split())[:LABEL_MAX]


def input_hash(entrada: object) -> str:
    """Resumo da entrada da ferramenta: liga o card ao pedido que o terminal mostra."""
    texto = json.dumps(entrada, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8", "surrogatepass")).hexdigest()


def post_card(kind: str, payload: dict, options: list, ttl_s: float, *, base_dir=None,
              clock: Callable[[], float] = time.time, session_id: str = "") -> Card:
    pasta = cards_dir(base_dir)
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pasta, 0o700)
    except OSError:
        pass
    card_id = secrets.token_urlsafe(16)
    agora = float(clock())
    registro = {"id": card_id, "kind": str(kind), "payload": dict(payload or {}),
                "options": list(options or []), "state": OPEN, "ts": agora,
                "ttl": max(1.0, float(ttl_s)), "answer": None, "state_ts": agora,
                "session_id": str(session_id or "")}
    atomic_write_json(pasta / f"{card_id}.json", registro, mode=0o600)
    return Card(id=card_id, kind=registro["kind"], payload=registro["payload"],
                options=registro["options"], state=OPEN, ts=agora, ttl=registro["ttl"],
                session_id=registro["session_id"])


def read(card_id: str, *, base_dir=None) -> Optional[dict]:
    caminho = _caminho(card_id, base_dir)
    return _ler(caminho) if caminho is not None else None


def list_open(base_dir=None, *, clock: Callable[[], float] = time.time) -> list:
    """Cards `open` e dentro do prazo, mais recente primeiro. So leitura — nunca decide, nunca
    consome nada. Um card `open` cujo `ts+ttl` ja passou e um zumbi (gc() ainda nao rodou nesse
    ciclo) — nao deve aparecer como pendente real."""
    pasta = cards_dir(base_dir)
    if not pasta.is_dir():
        return []
    agora = float(clock())
    _gc_periodico(base_dir, agora)
    achados = []
    for caminho in pasta.glob("*.json"):
        dados = _ler(caminho)
        if dados is None or dados.get("state") != OPEN:
            continue
        if _vencido(dados, agora):
            continue
        achados.append({"id": dados["id"], "kind": dados.get("kind"), "ts": float(dados.get("ts") or 0.0),
                        "sessionId": str(dados.get("session_id") or ""), "label": _rotulo(dados),
                        "deadline": deadline(dados), **_resumo(dados)})
    achados.sort(key=lambda c: c["ts"], reverse=True)
    return achados


def _cas(card_id: str, base_dir, clock, mutate) -> Optional[dict]:
    """Aplica `mutate(dados) -> bool` sob o lease; devolve os dados gravados ou None."""
    caminho = _caminho(card_id, base_dir)
    if caminho is None:
        return None
    lease = FileLease(LEASE, directory=cards_dir(base_dir), stale_after=10.0)
    if not lease.acquire(timeout=3.0):
        return None
    try:
        dados = _ler(caminho)
        if dados is None or not mutate(dados):
            return None
        dados["state_ts"] = float(clock())
        atomic_write_json(caminho, dados, mode=0o600)
        return dados
    except Exception:
        return None
    finally:
        lease.release()


def post_state_action(card_id: str, action: str, *, base_dir=None,
                       clock: Callable[[], float] = time.time) -> bool:
    """Enfileira uma acao de ESTADO (A/U/B/C) num card `open`, sem fechar nem decidir nada — canal
    separado do CAS de decisao (answer/take). Sobrescreve uma acao pendente anterior ainda nao
    consumida (o laco que consome roda a cada volta; perder uma acao muito antiga e aceitavel,
    igual ao chat aceita clampar o pior caso)."""
    def _mut(dados: dict) -> bool:
        if dados.get("state") != OPEN:
            return False
        dados["pending_state_action"] = str(action)
        return True
    return _cas(card_id, base_dir, clock, _mut) is not None


def take_state_action(card_id: str, *, base_dir=None,
                       clock: Callable[[], float] = time.time) -> Optional[str]:
    """Le e limpa a acao de estado pendente de um card `open`. Uma vez so; None se nao houver."""
    resultado = {"acao": None}

    def _mut(dados: dict) -> bool:
        acao = dados.get("pending_state_action")
        if not acao:
            return False
        resultado["acao"] = str(acao)
        dados["pending_state_action"] = None
        return True
    _cas(card_id, base_dir, clock, _mut)
    return resultado["acao"]


def update_open_payload(card_id: str, patch: dict, *, base_dir=None,
                         clock: Callable[[], float] = time.time) -> bool:
    """Merge raso no `payload` de um card `open`, sem mudar `state`. Usado para refletir o estado
    autonomo/piso resultante apos uma acao de estado aplicada."""
    def _mut(dados: dict) -> bool:
        if dados.get("state") != OPEN:
            return False
        payload = dict(dados.get("payload") or {})
        payload.update(dict(patch or {}))
        dados["payload"] = payload
        return True
    return _cas(card_id, base_dir, clock, _mut) is not None


def answer(card_id: str, payload: dict, actor: str, *, base_dir=None,
           clock: Callable[[], float] = time.time) -> bool:
    def _mut(dados: dict) -> bool:
        # Vencido: quem esperava ja desistiu, e aceitar mostraria "aprovado" sem nada executar.
        if dados.get("state") != OPEN or _vencido(dados, float(clock())):
            return False
        dados["state"] = ANSWERED
        dados["answer"] = {"payload": dict(payload or {}), "actor": str(actor), "ts": float(clock())}
        return True
    return _cas(card_id, base_dir, clock, _mut) is not None


def take(card_id: str, *, base_dir=None, clock: Callable[[], float] = time.time) -> Optional[dict]:
    def _mut(dados: dict) -> bool:
        if dados.get("state") != ANSWERED:
            return False
        dados["state"] = CONSUMED
        return True
    gravado = _cas(card_id, base_dir, clock, _mut)
    if gravado is None:
        return None
    resposta = gravado.get("answer") or {}
    carga = resposta.get("payload")
    return dict(carga) if isinstance(carga, dict) else {}


def close(card_id: str, *, base_dir=None, clock: Callable[[], float] = time.time) -> None:
    def _mut(dados: dict) -> bool:
        if dados.get("state") != OPEN:
            return False
        dados["state"] = CLOSED
        return True
    _cas(card_id, base_dir, clock, _mut)


# Rodada 11: `gc()` existia e ninguem chamava — 501 cards acumulados, e cada `list_open` (home a
# cada 5s, Acoes) parseava todos. Agora a propria listagem recolhe, no maximo a cada 10 min.
GC_INTERVAL_S = 600.0
_ULTIMO_GC = {"ts": None}


def reset_gc_clock() -> None:
    _ULTIMO_GC["ts"] = None


def _gc_periodico(base_dir, agora: float) -> None:
    ultimo = _ULTIMO_GC["ts"]
    if ultimo is not None and 0 <= agora - ultimo < GC_INTERVAL_S:
        return
    _ULTIMO_GC["ts"] = agora
    try:
        gc(base_dir=base_dir, clock=lambda: agora)
    except Exception:
        pass


def gc(*, base_dir=None, clock: Callable[[], float] = time.time) -> int:
    pasta = cards_dir(base_dir)
    if not pasta.is_dir():
        return 0
    agora = float(clock())
    removidos = 0
    for caminho in pasta.glob("*.json"):
        dados = _ler(caminho)
        try:
            vencimento = float((dados or {}).get("ts") or 0) + float((dados or {}).get("ttl") or 0) + GC_GRACE_S
        except (TypeError, ValueError):
            vencimento = 0.0
        if dados is None or agora >= vencimento:
            try:
                caminho.unlink()
                removidos += 1
            except OSError:
                pass
    return removidos
