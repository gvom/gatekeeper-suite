"""Itens de um pedido em lista (GATE-20261223-14): "faca 1, 2 e 3" vira tres itens a conferir.

So listas de primeiro nivel, fora de bloco de codigo e de texto colado. Sem LLM: abrir o controle nao
pode depender de rede.
"""
from __future__ import annotations

import re
from typing import List

MIN_ITEMS, MAX_ITEMS = 2, 40
_COLADO = re.compile(r"<pasted_content\b.*?</pasted_content[^>]*>|<system-reminder>.*?</system-reminder>",
                     re.DOTALL | re.IGNORECASE)
_BLOCO = re.compile(r"^\s*(?:```|~~~).*?(?:^\s*(?:```|~~~)\s*$|\Z)", re.DOTALL | re.MULTILINE)
_ITEM = re.compile(r"^ {0,3}(?:\d{1,2}[.)]|[-*+•])\s+(?:\[(?P<feito>[ xX])\]\s+)?(?P<texto>\S.*?)\s*$")


def without_blocks(texto: str) -> str:
    """O texto sem blocos de codigo nem trechos colados: lista ali dentro e exemplo, nao tarefa."""
    return _BLOCO.sub("", _COLADO.sub("", str(texto or "").replace("\r\n", "\n")))


def extract(prompt: str) -> List[str]:
    """Itens do pedido, ou `[]` quando ele nao e uma lista de tarefas."""
    texto = str(prompt or "").replace("\r\n", "\n").strip()
    if not texto or texto.startswith(("/", "<", "!")):
        return []
    itens = []
    for linha in without_blocks(texto).split("\n"):
        achado = _ITEM.match(linha)
        if achado and achado.group("feito") not in ("x", "X"):
            itens.append(" ".join(achado.group("texto").split()))
    # Lista de arquivos, nomes ou versoes e contexto, nao tarefa: tarefa tem mais de uma palavra.
    frases = [i for i in itens if len(i.split()) >= 2]
    if not MIN_ITEMS <= len(itens) <= MAX_ITEMS or len(frases) * 3 < len(itens) * 2:
        return []
    return [i[:200] for i in itens]
