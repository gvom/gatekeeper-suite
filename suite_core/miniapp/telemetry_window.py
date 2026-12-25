"""Decisoes das ultimas 24 h a partir da telemetria, lendo so o que ainda nao foi lido.

O arquivo so cresce (12 MB medidos). A primeira leitura vai do fim para o comeco e para na linha
mais velha que a janela; as seguintes leem so o trecho novo. Se o teto de leitura chegar antes, a
contagem sai com `complete=False`: parcial, e dito.
"""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Dict, List, Optional

from ..datetime_format import parse
from ..telemetry import rotated_path

HOURS = 24
HOUR_S = 3600
DECISIONS = ("allow", "deny", "ask")
EVENT = "gatekeeper_decision"


def _instante(registro: dict) -> Optional[float]:
    quando = parse(registro.get("timestamp"))
    return quando.timestamp() if quando else None


def _ler_linha(bruta: bytes):
    """(instante, registro), ou None se a linha nao for um evento legivel."""
    try:
        registro = json.loads(bruta.decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(registro, dict):
        return None
    ts = _instante(registro)
    return None if ts is None else (ts, registro)


class TelemetryWindow:
    def __init__(self, path, *, max_bytes: int = 8 * 1024 * 1024, chunk: int = 256 * 1024) -> None:
        self._path = Path(path)
        self._max = max_bytes
        self._chunk = chunk
        self._lock = threading.Lock()
        self.bytes_read = 0
        self._zerar()

    def _zerar(self) -> None:
        self._offset: Optional[int] = None
        self._desde: Optional[float] = None  # None = lido desde o comeco do arquivo
        self._horas: Dict[int, Dict[str, int]] = {}
        self._latencia: Dict[int, Dict[str, List[float]]] = {}
        self._corrompidas = 0

    # ── leitura ──────────────────────────────────────────────────────────────
    def _cauda(self, handle, tamanho: int, corte: float) -> bytes:
        """Do fim para o comeco ate passar do corte; a linha partida do inicio fica de fora."""
        blocos: List[bytes] = []
        pos, lidos = tamanho, 0
        while pos > 0 and lidos < self._max:
            passo = min(self._chunk, pos, self._max - lidos)
            pos -= passo
            handle.seek(pos)
            bloco = handle.read(passo)
            lidos += len(bloco)
            blocos.insert(0, bloco)
            primeira = next((lida for lida in map(_ler_linha, bloco.split(b"\n")[1:4]) if lida), None)
            if primeira is not None and primeira[0] < corte:
                break
        self.bytes_read += lidos
        dados = b"".join(blocos)
        if pos == 0:
            return dados
        dados = dados[dados.find(b"\n") + 1:]
        primeira = next((lida for lida in map(_ler_linha, dados.split(b"\n", 50)) if lida), None)
        self._desde = primeira[0] if primeira else math.inf
        return dados

    def _anterior(self, corte: float) -> None:
        """O arquivo que o rodizio guardou: sem ele, o dia do rodizio perderia decisoes."""
        velho = rotated_path(self._path)
        try:
            with open(velho, "rb") as handle:
                dados = self._cauda(handle, velho.stat().st_size, corte)
        except OSError:
            return
        for bruta in dados.split(b"\n"):
            if bruta.strip():
                self._somar(bruta, corte)

    def _atualizar(self, corte: float) -> bool:
        try:
            tamanho = self._path.stat().st_size
        except FileNotFoundError:
            self._zerar()
            return False
        if self._offset is not None and (tamanho < self._offset or tamanho - self._offset > self._max):
            self._zerar()
        if self._offset is not None and tamanho == self._offset:
            return True
        with open(self._path, "rb") as handle:
            if self._offset is None:
                dados = self._cauda(handle, tamanho, corte)
                inicio = tamanho - len(dados)
                if inicio == 0:
                    self._anterior(corte)
            else:
                inicio = self._offset
                handle.seek(inicio)
                dados = handle.read(tamanho - inicio)
                self.bytes_read += len(dados)
        fim = dados.rfind(b"\n") + 1  # a ultima linha ainda pode estar sendo escrita
        for bruta in dados[:fim].split(b"\n"):
            if bruta.strip():
                self._somar(bruta, corte)
        self._offset = inicio + fim
        return True

    def _somar(self, bruta: bytes, corte: float) -> None:
        lida = _ler_linha(bruta)
        if lida is None:
            self._corrompidas += 1
            return
        ts, registro = lida
        props = registro.get("properties")
        if ts < corte or registro.get("event") != EVENT or not isinstance(props, dict):
            return
        hora = int(ts // HOUR_S)
        decisao = props.get("decision")
        if decisao in DECISIONS:
            conta = self._horas.setdefault(hora, dict.fromkeys(DECISIONS, 0))
            conta[decisao] += 1
        ms = props.get("latencyMs")
        if isinstance(ms, (int, float)) and not isinstance(ms, bool) and math.isfinite(ms) and props.get("backend"):
            soma = self._latencia.setdefault(hora, {}).setdefault(str(props["backend"]), [0, 0.0, 0.0])
            soma[0] += 1
            soma[1] += float(ms)
            soma[2] = max(soma[2], float(ms))

    # ── retrato ──────────────────────────────────────────────────────────────
    def snapshot(self, now: float) -> Optional[dict]:
        """None quando nao ha arquivo: ausencia de registro nao e zero decisoes."""
        atual = int(now // HOUR_S)
        primeira = atual - HOURS + 1
        corte = float(primeira * HOUR_S)
        with self._lock:
            if not self._atualizar(corte):
                return None
            for tabela in (self._horas, self._latencia):
                for velha in [h for h in tabela if h < primeira]:
                    del tabela[velha]
            horas = [{"start": h * HOUR_S, **self._horas.get(h, dict.fromkeys(DECISIONS, 0))}
                     for h in range(primeira, atual + 1)]
            return {"hours": horas, "latency": self._resumo_latencia(), "corrupt": self._corrompidas,
                    "complete": self._desde is None or self._desde <= corte}

    def _resumo_latencia(self) -> dict:
        somas: Dict[str, List[float]] = {}
        for por_backend in self._latencia.values():
            for nome, (n, total, pior) in por_backend.items():
                antes = somas.get(nome, [0, 0.0, 0.0])
                somas[nome] = [antes[0] + n, antes[1] + total, max(antes[2], pior)]
        return {nome: {"samples": n, "avgMs": round(total / n, 1), "maxMs": pior}
                for nome, (n, total, pior) in somas.items()}
