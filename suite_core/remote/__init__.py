"""Fachada das funções remotas da suite.

Só a API pública sai daqui. Detalhe interno de broker, de servidor ou de transporte não é
reexportado: quem importa `suite_core.remote` deve conseguir trocar a implementação por baixo sem
que nada quebre, e isso só vale enquanto a superfície for pequena. `reset_active_mode()` fica de
fora de propósito — resetar o modo sem antes soltar `telegram-poll` é o caminho de volta para dois
pollers no mesmo processo.

`__all__` cresce por fase. Hoje ele cobre a seleção de modo e os ajustes do híbrido; o transporte,
o consumidor e o cliente do broker entram nas fases seguintes, e a lista é a checagem de que nada
vazou antes da hora.

## Remover o híbrido

Quatro edições, todas neste arquivo mais a deleção de `hybrid_config.py`:

  1. apagar `hybrid_config.py`;
  2. apagar o bloco `from .hybrid_config import (...)`;
  3. apagar `from .hybrid_config import diagnostics as _hybrid_diagnostics` e a parcela dele em
     `diagnostics()`;
  4. tirar `DegradedPolicy`, `HybridSettings`, `degraded_policy` e `hybrid_settings` de `__all__`.

O import é incondicional de propósito: sem os dois blocos, nem `from suite_core.remote import mode`
carrega, porque importar um submódulo executa este arquivo. É preferível quebrar alto na hora da
remoção a esconder a dependência atrás de um `try/except ImportError` que também engoliria um
arquivo corrompido.
"""
from __future__ import annotations

from typing import List, Mapping, Optional

from .hybrid_config import (
    DegradedPolicy,
    HybridSettings,
    degraded_policy,
    hybrid_settings,
)
from .hybrid_config import diagnostics as _hybrid_diagnostics
from .mode import (
    RemoteMode,
    active_mode,
    defers_to_terminal,
    hybrid_enabled,
    legacy_enabled,
    loads_channel,
    needs_broker,
    permission_timeout_applies,
    polls_directly,
    remote_enabled,
    remote_mode,
)
from .mode import diagnostics as _mode_diagnostics


def diagnostics(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Todos os avisos de configuração remota, na ordem em que importam.

    O doctor e o instalador consomem esta função, não as dos módulos — assim eles não precisam
    saber que o híbrido tem um arquivo próprio, nem passar a saber no dia em que ele sair.
    """
    return _mode_diagnostics(env) + _hybrid_diagnostics(env)


__all__ = [
    "DegradedPolicy",
    "HybridSettings",
    "RemoteMode",
    "active_mode",
    "defers_to_terminal",
    "degraded_policy",
    "diagnostics",
    "hybrid_enabled",
    "hybrid_settings",
    "legacy_enabled",
    "loads_channel",
    "needs_broker",
    "permission_timeout_applies",
    "polls_directly",
    "remote_enabled",
    "remote_mode",
]
