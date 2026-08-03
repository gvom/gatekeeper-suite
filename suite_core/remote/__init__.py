"""Fachada das funções remotas da suite.

Só a API pública sai daqui. Detalhe interno de broker, de servidor ou de transporte não é
reexportado: quem importa `suite_core.remote` deve conseguir trocar a implementação por baixo sem
que nada quebre, e isso só vale enquanto a superfície for pequena. `reset_active_mode()` fica de
fora de propósito — resetar o modo sem antes soltar `telegram-poll` é o caminho de volta para dois
pollers no mesmo processo. `direct_telegram_api` também: quem quer falar com o Telegram chama
`telegram_api`, que respeita o modo; pedir o caminho direto pelo nome é como se contorna o broker
sem querer.

`__all__` cresce por fase. Hoje ele cobre a seleção de modo, os ajustes do híbrido, o transporte e
o escopo de consumidor; o cliente do broker entra nas fases seguintes, e a lista é a checagem de
que nada vazou antes da hora.

## Remover o híbrido

O procedimento abaixo é verificado por `tests/test_telegram_transport_modes.py`, que falha se um
dos alvos deixar de existir — texto de remoção que envelhece é pior que nenhum.

  1. apagar `hybrid_config.py`;
  2. apagar `telegram_transport.py` **inteiro**: sem o ramo do broker ele vira um repasse de uma
     linha para `direct_telegram_api`, e os chamadores passam a importar o direto;
  3. em `mode.py`, apagar o membro `RemoteMode.HYBRID` **e as quatro capacidades que perguntam por
     ele** — `hybrid_enabled`, `needs_broker`, `loads_channel`, `defers_to_terminal`. Elas não
     colapsam sozinhas: sem o membro, cada uma levanta `AttributeError` na primeira chamada.
     `polls_directly` e `permission_timeout_applies` viram `return True` e podem ficar ou sair;
  4. neste arquivo, apagar **três blocos de import** — os dois de `hybrid_config` e o de
     `telegram_transport` — e, **dentro do bloco `from .mode import (...)`, as quatro capacidades
     do passo 3**. Esquecer estas quatro é o erro fácil: o pacote deixa de importar inteiro, com
     `ImportError: cannot import name 'defers_to_terminal'`, e nada mais funciona;
  5. neste arquivo, apagar a parcela híbrida de `diagnostics()` (` + _hybrid_diagnostics(env)`) e
     tirar de `__all__`: `DegradedPolicy`, `HybridSettings`, `degraded_policy`, `hybrid_settings`,
     `RemoteTransportUnavailable`, `telegram_api`, `hybrid_enabled`, `needs_broker`,
     `loads_channel`, `defers_to_terminal`;
  6. em `scripts/verify-npm-package.js`, tirar de `required` as entradas
     `suite_core/remote/hybrid_config.py` e `suite_core/remote/telegram_transport.py` — senão
     `npm run verify:package` reprova a instalação por falta de arquivo que se apagou de propósito;
  7. apagar `tests/test_telegram_transport_modes.py` **inteiro** e, de
     `tests/test_remote_mode.py`, tudo que mencione `hybrid_config`, `RemoteMode.HYBRID`,
     `GATEKEEPER_HYBRID_` ou uma das quatro capacidades — na prática todas as classes menos
     `TestDefault`. O critério "as classes que importam `hybrid_config`" **não** basta: metade das
     que quebram referencia `rm.RemoteMode.HYBRID` sem importar aquele módulo;
  8. remover as cinco chaves `GATEKEEPER_HYBRID_*` de `config_registry.py`, `config_groups.py`
     (regra e rótulo `hibrido`, mais o comentário que conta dez chaves) e `config_help.py`; em
     `.env.example` e `docs/CONFIGURATION.md`, remover a **seção** inteira, não só as linhas das
     chaves — tirar as chaves de uma tabela deixa cabeçalho e separador sem nenhuma linha. Sem
     isto o instalador, o `/config` e o doctor continuam anunciando configuração de um modo que
     não existe mais — e o teste que amarrava esses defaults sai no passo 7.

`consumer.py` fica: é inerte no legado e não custa nada. `telegram_direct.py` fica: é ele que fala
com o Telegram nos dois modos. O pacote `remote/` **não** sai junto.

Nas fases seguintes a lista ganha `broker_*.py`, `otlp_json.py`, `launcher.py` e
`shell_integration.py`, que ainda não existem — e há teste que falha quando um deles passar a
existir sem entrar aqui.

O import de `hybrid_config` é incondicional de propósito: sem os dois blocos, nem
`from suite_core.remote import mode` carrega, porque importar um submódulo executa este arquivo. É
preferível quebrar alto na hora da remoção a esconder a dependência atrás de um
`try/except ImportError` que também engoliria um arquivo corrompido. O de `broker_client` é o
oposto — tardio, porque o legado tem de funcionar numa instalação onde aquele arquivo nunca foi
copiado.
"""
from __future__ import annotations

from typing import List, Mapping, Optional

from .consumer import current_consumer, sanitize_consumer, telegram_consumer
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
from .telegram_direct import (
    TG_BENIGN,
    TG_CONFLICT,
    TG_OK,
    TG_RETRY,
    TG_TERMINAL,
    TG_UNKNOWN,
    classify_telegram_response,
)
from .telegram_transport import RemoteTransportUnavailable, telegram_api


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
    "RemoteTransportUnavailable",
    "TG_BENIGN",
    "TG_CONFLICT",
    "TG_OK",
    "TG_RETRY",
    "TG_TERMINAL",
    "TG_UNKNOWN",
    "active_mode",
    "classify_telegram_response",
    "current_consumer",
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
    "sanitize_consumer",
    "telegram_api",
    "telegram_consumer",
]
