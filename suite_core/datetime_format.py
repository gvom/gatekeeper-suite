"""Data e hora legíveis, no fuso local de quem lê.

Dois defeitos no que existia. O primeiro era o fuso: `datetime.fromisoformat(iso).strftime(...)`
**não converte nada** — um instante gravado em UTC era impresso com os números de UTC, então "reset
previsto 16:45" queria dizer 13:45 para quem está em GMT-3. O segundo era o heartbeat de "ainda
pausado", que nem formatava: mandava o ISO cru (`2026-07-31T16:45:00+00:00`) para o Telegram.

## Por que os meses estão escritos à mão

`%B` usa o locale do processo, que por padrão é o C — daí "July" mesmo com a interface em português.
A saída óbvia seria `locale.setlocale(LC_TIME, "pt_BR")`, e ela é ruim por três motivos medidos:

  * `setlocale` é **global ao processo** e não é thread-safe. Mudá-lo dentro de um formatador afeta
    todo o resto que formatar número ou data depois;
  * o nome do locale varia por plataforma — `pt_BR.UTF-8` no Linux, `Portuguese_Brazil` no Windows —
    então o mesmo código precisa de tabela de nomes de qualquer forma;
  * locale ausente levanta, e o guardião não pode perder uma notificação por causa do nome de um mês.

Uma tabela de doze palavras não tem nenhum desses problemas.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

DEFAULT = "en"

MONTHS = {
    "pt": ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
           "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"),
    "en": ("January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"),
}

_OFFSET_COLADO = re.compile(r"(T.*[+-]\d{2})(\d{2})$")

UNKNOWN = {"pt": "desconhecido", "en": "unknown"}


def parse(valor: object) -> Optional[datetime]:
    """ISO 8601 para `datetime`, ou `None`. Nunca levanta.

    Instante **sem** fuso é tratado como UTC: é o que a suíte grava (`datetime.now(timezone.utc)`),
    e assumir o fuso local produziria um deslocamento silencioso de horas.
    """
    if isinstance(valor, datetime):
        momento = valor
    else:
        if not valor:
            return None
        try:
            # Antes do Python 3.11, `fromisoformat` recusa `Z` e `+0000`, que é o que `%z` grava.
            momento = datetime.fromisoformat(
                _OFFSET_COLADO.sub(r"\1:\2", str(valor).replace("Z", "+00:00")))
        except (TypeError, ValueError):
            return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento


def to_local(valor: object) -> Optional[datetime]:
    """Converte para o fuso local. É o passo que faltava por completo."""
    momento = parse(valor)
    return None if momento is None else momento.astimezone()


def humanize(valor: object, *, lang: str = DEFAULT, unknown: Optional[str] = None) -> str:
    """Data no fuso local e no formato do idioma.

        pt -> 31 de julho de 2026 às 13:45
        en -> July 31, 2026 at 01:45 PM

    Valor ilegível devolve o rótulo de desconhecido, nunca o ISO cru: se o texto existe para ser
    lido por uma pessoa, um carimbo de máquina no meio dele é ruído, não informação.
    """
    idioma = lang if lang in MONTHS else DEFAULT
    local = to_local(valor)
    if local is None:
        return unknown if unknown is not None else UNKNOWN[idioma]
    mes = MONTHS[idioma][local.month - 1]
    if idioma == "pt":
        return f"{local.day:02d} de {mes} de {local.year} às {local:%H:%M}"
    return f"{mes} {local.day:02d}, {local.year} at {local:%I:%M %p}"


def short(valor: object, *, lang: str = DEFAULT, unknown: Optional[str] = None) -> str:
    """Forma curta, no fuso local — para log e para linha apertada.

        pt -> 31/07 13:45
        en -> 07/31 01:45 PM
    """
    idioma = lang if lang in MONTHS else DEFAULT
    local = to_local(valor)
    if local is None:
        return unknown if unknown is not None else UNKNOWN[idioma]
    return f"{local:%d/%m %H:%M}" if idioma == "pt" else f"{local:%m/%d %I:%M %p}"
