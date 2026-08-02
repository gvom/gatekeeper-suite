"""Ajustes exclusivos do modo híbrido — arquivo inteiro deletável no dia em que o modo sair.

Ficam separados de `mode.py` por causa da regra de remoção: tirar o híbrido deve ser apagar
arquivos, não podar metade de um arquivo compartilhado. Aqui está tudo que só existe por causa
dele — a política de degradação, os quatro prazos e o diagnóstico correspondente.

Não moram num `broker_config.py` porque são lidos **antes** de qualquer broker existir: o preflight
do instalador e o `doctor` precisam deles com o híbrido desligado.

## Por que os limites estão duplicados aqui e no registry

`suite_core.config_registry` impõe `minimum`/`maximum` no caminho que passa pelo `/config`:
`settings_writer.set_key` chama `validate()` e recusa fora da faixa. Mas quem edita o
`settings.json` à mão, ou exporta a variável no shell, não passa por lá — e um
`GATEKEEPER_HYBRID_CONTEXT_TTL=inf` é aceito por `float()` sem reclamar, deixando um contexto
antigo elegível para sempre e ligável ao pedido errado. Como `HybridSettings` se apresenta como
"já normalizado", o teto pertence aqui também. Um teste amarra os dois pares de limites para que
não divirjam.

Valor fora da faixa é **grampeado** no limite mais próximo, não descartado: o limite é um valor
declarado como aceitável nos dois lugares, e o diagnóstico diz qual valor acabou valendo. Valor
ilegível é outra coisa — cai no default, e o aviso distingue os dois casos, porque "ilegível" e
"fora da faixa" levam a correções diferentes.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import List, Mapping, Optional, Tuple

from .mode import ENV_REMOTE, remote_enabled

ENV_DEGRADED = "GATEKEEPER_HYBRID_DEGRADED_POLICY"
ENV_MIN_CLAUDE = "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION"
ENV_BROKER_START = "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT"
ENV_CONTEXT_TTL = "GATEKEEPER_HYBRID_CONTEXT_TTL"
ENV_UPDATE_RETENTION = "GATEKEEPER_HYBRID_UPDATE_RETENTION"


class DegradedPolicy(str, Enum):
    """O que fazer quando o híbrido está ativo mas o broker não responde."""

    LOCAL = "local"
    ABORT = "abort"


DEFAULT_DEGRADED = DegradedPolicy.LOCAL
DEFAULT_MIN_CLAUDE_VERSION = "2.1.216"

# `(default, minimo, maximo)`. Os mesmos números que `config_registry` declara.
BROKER_START_TIMEOUT = (5.0, 1.0, 60.0)
CONTEXT_TTL = (120.0, 30.0, 900.0)
UPDATE_RETENTION = (600.0, 60.0, 3600.0)

_FAIXAS = (
    (ENV_BROKER_START, BROKER_START_TIMEOUT),
    (ENV_CONTEXT_TTL, CONTEXT_TTL),
    (ENV_UPDATE_RETENTION, UPDATE_RETENTION),
)


@dataclass(frozen=True)
class HybridSettings:
    """Ajustes do híbrido já normalizados e dentro da faixa. Valor ilegível cai no default."""

    min_claude_version: str = DEFAULT_MIN_CLAUDE_VERSION
    broker_start_timeout: float = BROKER_START_TIMEOUT[0]
    context_ttl: float = CONTEXT_TTL[0]
    update_retention: float = UPDATE_RETENTION[0]
    degraded_policy: DegradedPolicy = DEFAULT_DEGRADED


def _source(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if env is None else env


def _text(env: Optional[Mapping[str, str]], key: str) -> str:
    return str(_source(env).get(key) or "")


def _numero(raw: str) -> Optional[float]:
    """Float finito do texto, ou `None`.

    `float()` aceita `inf`, `-inf` e `nan` sem reclamar, e nenhuma comparação de faixa os contém —
    um `CONTEXT_TTL=inf` passaria por qualquer `min`/`max` e deixaria todo contexto elegível para
    sempre.
    """
    try:
        valor = float(raw)
    except (TypeError, ValueError):
        return None
    if valor != valor or valor in (float("inf"), float("-inf")):
        return None
    return valor


def _bounded(raw: str, faixa: Tuple[float, float, float]) -> float:
    """Número dentro da faixa. Ilegível → default; fora dos limites → o limite mais próximo."""
    padrao, minimo, maximo = faixa
    valor = _numero(raw)
    if valor is None:
        return padrao
    return min(max(valor, minimo), maximo)


def normalize_degraded(value: object) -> Optional[DegradedPolicy]:
    """`DegradedPolicy` do texto, ou `None` quando o valor não é aceito."""
    texto = str(value or "").strip().lower()
    if not texto:
        return None
    for politica in DegradedPolicy:
        if politica.value == texto:
            return politica
    return None


def degraded_policy(env: Optional[Mapping[str, str]] = None) -> DegradedPolicy:
    """Política de degradação. Valor irreconhecível → `local`, o mais seguro dos dois."""
    return normalize_degraded(_text(env, ENV_DEGRADED)) or DEFAULT_DEGRADED


def hybrid_settings(env: Optional[Mapping[str, str]] = None) -> HybridSettings:
    """Ajustes do híbrido já normalizados."""
    dados = dict(_source(env))
    return HybridSettings(
        min_claude_version=_text(dados, ENV_MIN_CLAUDE).strip() or DEFAULT_MIN_CLAUDE_VERSION,
        broker_start_timeout=_bounded(_text(dados, ENV_BROKER_START), BROKER_START_TIMEOUT),
        context_ttl=_bounded(_text(dados, ENV_CONTEXT_TTL), CONTEXT_TTL),
        update_retention=_bounded(_text(dados, ENV_UPDATE_RETENTION), UPDATE_RETENTION),
        degraded_policy=degraded_policy(dados),
    )


def diagnostics(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Avisos sobre os ajustes do híbrido. Lista vazia = nada a dizer.

    Como em `mode.diagnostics()`, nenhum aviso repete um valor que o usuário digitou como texto —
    variável de configuração é onde se cola segredo por engano. Número já parseado é ecoado, que é
    a informação que torna o aviso acionável e não pode ser segredo.
    """
    dados = dict(_source(env))
    avisos: List[str] = []

    bruto = _text(dados, ENV_DEGRADED).strip()
    if bruto and normalize_degraded(bruto) is None:
        aceitos = ", ".join(p.value for p in DegradedPolicy)
        avisos.append(
            f"{ENV_DEGRADED} tem um valor nao reconhecido; usando {DEFAULT_DEGRADED.value}. "
            f"Valores aceitos: {aceitos}."
        )

    for chave, faixa in _FAIXAS:
        cru = _text(dados, chave).strip()
        if not cru:
            continue
        padrao, minimo, maximo = faixa
        pedido = _numero(cru)
        if pedido is None:
            avisos.append(f"{chave} tem um valor ilegivel; usando {padrao:g}.")
        elif pedido != _bounded(cru, faixa):
            avisos.append(
                f"{chave}={pedido:g} esta fora da faixa aceita [{minimo:g}, {maximo:g}]; "
                f"usando {_bounded(cru, faixa):g}."
            )

    if avisos and not remote_enabled(dados):
        avisos.append(
            f"Os ajustes do hibrido estao definidos mas {ENV_REMOTE} esta vazio: nada disso roda."
        )
    return avisos
