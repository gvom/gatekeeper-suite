"""Leitura do fim de um transcript, que cresce sem limite (GATE-20261223-05).

Um unico resultado de ferramenta pode ter mais que a cauda padrao. Por isso a busca aumenta a cauda
ate achar o que procura, ate `CEILING`.
"""
from __future__ import annotations

import json
import os
from typing import Callable, TypeVar

T = TypeVar("T")
START = 262_144
CEILING = 16 * 1024 * 1024


def read_tail(path: str, limit: int = START) -> str:
    with open(path, "rb") as leitor:
        leitor.seek(0, os.SEEK_END)
        leitor.seek(max(0, leitor.tell() - limit))
        return leitor.read().decode("utf-8", errors="replace")


def search_tail(path: str, find: Callable[[str], T], *, start: int = START) -> T:
    """`find(cauda)` com caudas cada vez maiores, ate devolver algo ou acabar o arquivo."""
    tamanho, limite = os.path.getsize(path), start
    while True:
        achado = find(read_tail(path, limite))
        if achado or limite >= min(tamanho, CEILING):
            return achado
        limite *= 4


def _last_text(bruto: str) -> str:
    for linha in reversed(bruto.splitlines()):
        try:
            entrada = json.loads(linha)
        except ValueError:
            continue  # linha vazia, ou a primeira, cortada pelo recuo
        if not isinstance(entrada, dict) or entrada.get("type") != "assistant":
            continue
        conteudo = (entrada.get("message") or {}).get("content")
        blocos = [{"type": "text", "text": conteudo}] if isinstance(conteudo, str) else conteudo
        textos = [str(b.get("text") or "") for b in blocos or [] if isinstance(b, dict) and b.get("type") == "text"]
        texto = "\n".join(t for t in textos if t.strip()).strip()
        if texto:
            return texto  # turno so com ferramenta: o texto esta num turno anterior
    return ""


def last_assistant_text(path: str) -> str:
    """Ultima fala do agente, ou vazio. Levanta `OSError` se nao der para ler."""
    return search_tail(path, _last_text)
