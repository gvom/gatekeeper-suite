"""Normalização do plano e identidade do ciclo.

A assimetria que dita tudo aqui: normalizar **de menos** gera atrito, e normalizar **de mais** é
falha de segurança. Um plano materialmente editado que conservasse o hash aprovado seria liberado
por uma autorização antiga — exatamente o que §7 manda impedir.

Então a normalização toca só o que não altera o que o plano diz:

  * fim de linha (`\\r\\n` e `\\r` viram `\\n`);
  * espaço e tabulação no fim da linha;
  * linhas vazias no fim do arquivo;
  * forma Unicode (NFC).

Não toca em caixa, indentação, linha vazia interna nem ordem — todos são semânticos num plano. E
não trata NBSP como espaço: se eu igualasse os dois, teria de justificar por quê, e não consigo.
"""
from __future__ import annotations

import hashlib
import unicodedata
from typing import Optional

# Domínios distintos no mesmo algoritmo de hash. Sem o prefixo, um `cycle_id` e um `revision_hash`
# poderiam coincidir por acidente de entrada, e a comparação "esta aprovação é deste plano?"
# passaria a depender de sorte.
_DOMAIN_PLAN = b"gatekeeper-plan-revision-v1\x00"
_DOMAIN_CYCLE = b"gatekeeper-plan-cycle-v1\x00"


def normalize_plan(plan: Optional[str]) -> str:
    """Texto canônico do plano. `None` é tratado como vazio, não como erro."""
    texto = "" if plan is None else str(plan)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = "\n".join(linha.rstrip(" \t") for linha in texto.split("\n"))
    texto = texto.rstrip("\n")
    return unicodedata.normalize("NFC", texto)


def revision_hash(plan: Optional[str]) -> str:
    """SHA-256 do plano normalizado, hexadecimal completo.

    Hexadecimal completo, não truncado: este valor é o que amarra uma aprovação a um texto, e
    encurtar para caber numa tela seria trocar margem de colisão por estética.
    """
    return hashlib.sha256(_DOMAIN_PLAN + normalize_plan(plan).encode("utf-8")).hexdigest()


def cycle_id(session_id: str, prompt_id: str) -> str:
    """Identidade do ciclo de revisão.

    A especificação pedia `session_id + root_agent_id + intent_id`, mas **não existe `agent_id`
    no payload** do `ExitPlanMode` — medido. `prompt_id` existe, e é o que separa um pedido do
    seguinte dentro da mesma sessão, que é o papel que o `intent_id` cumpriria.

    Os dois campos são obrigatórios: sem `prompt_id`, todo plano da sessão cairia no mesmo ciclo e
    uma aprovação valeria para o pedido seguinte. O separador `\\x00` impede que ("ab", "c") e
    ("a", "bc") produzam o mesmo ciclo.
    """
    sessao = str(session_id or "")
    prompt = str(prompt_id or "")
    if not sessao or not prompt:
        raise ValueError("cycle_id exige session_id e prompt_id nao vazios")
    material = _DOMAIN_CYCLE + sessao.encode("utf-8") + b"\x00" + prompt.encode("utf-8")
    return hashlib.sha256(material).hexdigest()
