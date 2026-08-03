"""Quem está lendo o Telegram agora — o rótulo que o broker usa para dar um cursor a cada fluxo.

No modo legado é inerte, e de propósito: só um fluxo por vez pesca o Telegram, sob
`FileLease("telegram-poll")`, e o offset é dele. No híbrido o broker é o único chamador real de
`getUpdates`, e os vários fluxos da suite — permissão, pergunta, elicitação, governor, plan review,
gatilho de `/config` — leem de um buffer compartilhado. Cada um precisa do próprio cursor, senão o
primeiro a ler consome o update dos demais.

O rótulo viaja num `ContextVar`, não num parâmetro, porque atravessaria uma dúzia de assinaturas
que não têm nada a ver com o assunto. `ContextVar` também é o que faz a coisa certa sob threads:
cada uma tem o seu valor, e o `reset` no `finally` devolve exatamente o token anterior em vez de
adivinhar um default — aninhar dois escopos e sair do interno tem de restaurar o externo, não o
`anonymous`.

## Valida a forma; não tenta limpar

O rótulo é gravado no estado do broker e aparece em log e diagnóstico, então não pode carregar
token, comando, caminho nem conteúdo de arquivo. A primeira versão disto recortava para um
alfabeto curto — e o alfabeto curto era `[A-Za-z0-9:._-]`, que é **exatamente** o alfabeto de um
token do Telegram, de uma chave `sk-ant-`, de um `ghp_` e de um `AKIA`. Medido:
`sanitize_consumer("question:0000000000:OjwSAlU5Akoj…")` devolvia a string inteira, intacta, e o
teste que deveria pegar isso media outra coisa (comprimento e ausência de espaço).

Filtrar caractere não separa segredo de rótulo, porque os dois usam os mesmos caracteres. O que
separa é a **forma**: `<familia>:<id>`, família em minúsculas com até 24 caracteres, id
alfanumérico com até 16. Um token não cabe — tem dois-pontos a mais e um sufixo de 35 caracteres.
O que não casar com a forma não é recortado: é **descartado**, e o consumidor vira o default. Um
rótulo perdido custa um cursor compartilhado; um token no log custa o bot.

A convenção é `question:3f9a1c`, `governor:7b2e`, `plan-review-buttons:12`, `config-trigger`. A
família diz de que fluxo é; o id separa duas instâncias do mesmo fluxo. Um nonce de **correlação**
serve de id: já é aleatório, já é curto e não carrega significado. Nunca um nonce que também é
controle — o de `build_system_prompt` é a cerca que separa dado do usuário de instrução, e quem o
conhece escapa dela. O teto de 16 caracteres no id existe também para isso: `token_hex(8)` cabe,
`token_hex(16)` não.

Descarte é silencioso hoje. O custo é um cursor compartilhado entre dois fluxos que erraram o
rótulo, e o sintoma aparece longe da causa — "o botão não responde". Emitir o aviso pertence à fase
que trouxer o broker, que é quem tem onde registrá-lo.
"""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

FAMILIA_MAX = 24
# Teto do id em CARACTERES, não "um nonce qualquer": `secrets.token_hex(8)` dá exatamente 16 e
# encosta; `token_hex(16)` dá 32 e é descartado. Quem precisar de um identificador maior — o hash
# de revisão do plan review tem 64 — recorta para 16 no chamador, onde a colisão é visível.
ID_MAX = 16

# `<familia>[:<id>]`. Ancorado nas duas pontas: casar um pedaco deixaria passar o resto.
#
# A familia e minuscula e nao aceita `_`, `.` nem digito inicial — e o que impede que um valor
# opaco (hash, chave, caminho ja mutilado) se passe por familia. O id aceita `_` porque nonce
# hexadecimal e id de revisao ja circulam assim, mas tem teto de 16: a metade secreta de um token
# do Telegram tem 35 e nao cabe, e o par `<digitos>:<35 chars>` tambem falha na familia, que nao
# aceita comecar com digito.
# `\Z`, nao `$`: `$` casa antes de um `\n` final, e um rotulo com quebra de linha terminal
# passaria pelo predicado para virar linha extra no log.
_FORMA = re.compile(
    r"^(?P<familia>[a-z][a-z0-9-]{0," + str(FAMILIA_MAX - 1) + r"})"
    r"(?::(?P<id>[A-Za-z0-9_-]{1," + str(ID_MAX) + r"}))?\Z"
)

_ANONIMO_PREFIXO = "anonymous"

_CONSUMER: ContextVar[str] = ContextVar("gatekeeper_telegram_consumer", default="")


def default_consumer() -> str:
    """Rótulo de quem não se identificou. O pid separa processos concorrentes.

    Calculado na hora, não no import: depois de um `fork()` o filho tem outro pid, e um default
    congelado faria pai e filho compartilharem cursor no broker.
    """
    return f"{_ANONIMO_PREFIXO}:{os.getpid()}"


def is_valid_consumer(name: object) -> bool:
    """Se o texto está na forma `<familia>[:<id>]`.

    Aplica o mesmo `.strip()` de `sanitize_consumer`, para que valha
    `is_valid_consumer(x) == (sanitize_consumer(x) == x.strip())`. Um predicado que discordasse do
    sanitizador seria pior que nenhum: convidaria ao `if is_valid(x): usa(x)` com o valor cru.
    """
    return bool(_FORMA.match(str(name or "").strip()))


def sanitize_consumer(name: object) -> str:
    """Rótulo seguro para log e para o estado do broker.

    Fora da forma → o default deste processo. Não recorta, não corrige, não tenta adivinhar: um
    valor que não é um rótulo provavelmente é outra coisa, e a outra coisa mais provável de acabar
    aqui por engano é um segredo.
    """
    texto = str(name or "").strip()
    return texto if _FORMA.match(texto) else default_consumer()


def current_consumer() -> str:
    """Consumidor do contexto atual, ou o default deste processo."""
    return _CONSUMER.get() or default_consumer()


@contextmanager
def telegram_consumer(name: str) -> Iterator[str]:
    """Marca o bloco como pertencente a um consumidor.

        with telegram_consumer(f"question:{nonce}"):
            ...

    Restaura o valor anterior na saída, inclusive por exceção. O `reset` usa o token do `set`, e
    não um default assumido: sair de um escopo aninhado tem de devolver o externo.
    """
    seguro = sanitize_consumer(name)
    token = _CONSUMER.set(seguro)
    try:
        yield seguro
    finally:
        _CONSUMER.reset(token)
