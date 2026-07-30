"""Intenção original vinda do transcript, não da seção `Context` do próprio plano.

§12 é explícita: o árbitro não pode usar só o que o plano escreveu sobre si. Um plano que descreve
mal o próprio objetivo passaria por coerente se ele fosse a única referência.

A forma do transcript foi **medida**, não suposta. Numa sessão real com 9439 registros:

  * `type: "user"` cobre três coisas diferentes — 1279 resultados de ferramenta (têm
    `toolUseResult`), 11 metarregistros (`isMeta`) e **81 mensagens humanas**;
  * mensagens humanas trazem `promptId`, o mesmo identificador que chega no payload do hook, o que
    permite casar exatamente o pedido deste ciclo;
  * `promptSource` distingue `typed` e `suggestion_accepted` (você) de `system` (texto injetado por
    hook, que não é sua intenção).

E um caso que a medição tornou óbvio: a mensagem casada pode ser só **"sim"**. Tomar isso como a
intenção original seria inútil, então uma continuação faz a busca andar para trás até o último
pedido substantivo.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

# Fontes que representam você. `system` é texto injetado por hook — não é intenção sua.
HUMAN_SOURCES = ("typed", "suggestion_accepted", None)

# Continuações: mensagens que autorizam seguir sem dizer o que fazer. A intenção está antes delas.
CONTINUATIONS = frozenset({
    "sim", "s", "ok", "okay", "continue", "continua", "prossiga", "siga", "vai", "manda",
    "yes", "y", "go", "proceed", "faca", "faça", "isso",
})

INITIAL_REQUEST = "initial_request"
CLARIFICATION = "clarification"
MODIFICATION_FEEDBACK = "modification_feedback"
COMMAND = "command"
ANSWER = "answer"
CONTINUATION = "continuation"

MAX_MESSAGE_CHARS = 4000


@dataclass(frozen=True)
class Message:
    prompt_id: str
    text: str
    kind: str
    source: str = ""

    def substantive(self) -> bool:
        return self.kind in (INITIAL_REQUEST, CLARIFICATION, MODIFICATION_FEEDBACK)


@dataclass(frozen=True)
class Intent:
    original_request: str = ""
    clarifications: Tuple[str, ...] = ()
    available: bool = False
    note: str = ""


def _texto(mensagem) -> str:
    """Conteúdo textual. `content` é `str` nas mensagens digitadas, lista de blocos no resto."""
    if isinstance(mensagem, str):
        return mensagem
    if isinstance(mensagem, list):
        partes = [b.get("text", "") for b in mensagem
                  if isinstance(b, dict) and b.get("type") == "text"]
        return "\n".join(p for p in partes if p)
    return ""


def classify(texto: str) -> str:
    limpo = " ".join(str(texto or "").split())
    if not limpo:
        return CONTINUATION
    baixo = limpo.lower().strip(".!,;: ")
    if baixo.startswith(("gk ", "/")):
        return COMMAND
    # Continuação é a mensagem que **só** autoriza seguir. "faça a fase 5" começa com uma palavra
    # de continuação mas nomeia o trabalho — tratá-la como continuação apagaria a instrução, que é
    # justamente o que o árbitro precisa ler.
    if all(palavra in CONTINUATIONS for palavra in baixo.split()):
        return CONTINUATION
    if any(p in baixo for p in ("modifique", "troque", "corrija", "mude", "ajuste", "refaca",
                                "refaça")):
        return MODIFICATION_FEEDBACK
    return CLARIFICATION


def read_messages(transcript_path: str, *, limit: int = 40) -> List[Message]:
    """Últimas mensagens humanas do transcript, em ordem cronológica.

    Lê o arquivo inteiro porque o JSONL não tem índice, mas guarda só as últimas `limit`: um
    transcript real desta sessão tem 19 MB, e carregar tudo em memória para pegar 40 mensagens
    seria desperdício.
    """
    alvo = Path(str(transcript_path or ""))
    if not alvo.is_file():
        return []
    mensagens: List[Message] = []
    try:
        with open(alvo, encoding="utf-8", errors="replace") as handle:
            for linha in handle:
                if '"type":"user"' not in linha and '"type": "user"' not in linha:
                    # Filtro barato antes do parse: 8069 dos 9439 registros não são `user`.
                    continue
                try:
                    registro = json.loads(linha)
                except ValueError:
                    continue
                if registro.get("type") != "user":
                    continue
                if registro.get("toolUseResult") is not None or registro.get("isMeta"):
                    continue
                fonte = registro.get("promptSource")
                if fonte not in HUMAN_SOURCES:
                    continue
                texto = _texto((registro.get("message") or {}).get("content"))[:MAX_MESSAGE_CHARS]
                if not texto.strip():
                    continue
                mensagens.append(Message(prompt_id=str(registro.get("promptId") or ""),
                                         text=texto.strip(), kind=classify(texto),
                                         source=str(fonte or "")))
                if len(mensagens) > limit:
                    mensagens.pop(0)
    except OSError:
        return []
    return mensagens


def extract_intent(transcript_path: str, prompt_id: str, *,
                   max_clarifications: int = 3) -> Intent:
    """Pedido original e esclarecimentos deste ciclo.

    Quando a mensagem casada é uma continuação — "sim", "faça a fase 5" — a busca anda para trás
    até o último pedido substantivo, porque é ele que carrega a intenção.
    """
    mensagens = read_messages(transcript_path)
    if not mensagens:
        return Intent(available=False, note="transcript indisponivel ou sem mensagens humanas")

    alvo = str(prompt_id or "")
    indice = next((i for i in range(len(mensagens) - 1, -1, -1)
                   if mensagens[i].prompt_id == alvo), None)
    if indice is None:
        # Sem casamento por `promptId`: uso a última mensagem e digo que foi aproximação.
        indice = len(mensagens) - 1
        nota = f"promptId {alvo[:8]} nao encontrado; usando a ultima mensagem humana"
    else:
        nota = ""

    original = indice
    while original >= 0 and not mensagens[original].substantive():
        original -= 1
    if original < 0:
        original = indice
        nota = (nota + "; " if nota else "") + \
            "nenhum pedido substantivo encontrado antes da continuacao"

    anteriores = [m.text for m in mensagens[max(0, original - max_clarifications):original]
                  if m.substantive()]
    return Intent(original_request=mensagens[original].text,
                  clarifications=tuple(anteriores), available=True, note=nota)
