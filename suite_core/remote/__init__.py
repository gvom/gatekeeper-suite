"""Fachada das funções remotas da suite.

Só a API pública sai daqui. Detalhe interno de broker, de servidor ou de transporte não é
reexportado: quem importa `suite_core.remote` deve conseguir trocar a implementação por baixo sem
que nada quebre, e isso só vale enquanto a superfície for pequena. `reset_active_mode()` fica de
fora de propósito — resetar o modo sem antes soltar `telegram-poll` é o caminho de volta para dois
pollers no mesmo processo. `direct_telegram_api` também: quem quer falar com o Telegram chama
`telegram_api`, que respeita o modo; pedir o caminho direto pelo nome é como se contorna o broker
sem querer.

`__all__` cresce por fase. Hoje ele cobre a seleção de modo, os ajustes do híbrido, o transporte e
o escopo de consumidor. O cliente do broker é interno DE PROPÓSITO e nunca entra em `__all__`:
quem fala com o Telegram chama `telegram_api`, e é o `telegram_transport` que importa o client —
tardiamente, para o legado funcionar numa instalação onde o arquivo nunca foi copiado.

## Remover o híbrido

O procedimento abaixo é verificado por `tests/test_telegram_transport_modes.py`, que falha se um
dos alvos deixar de existir — texto de remoção que envelhece é pior que nenhum.

  0. apagar `broker_protocol.py`, `broker_state.py` e `tests/test_broker_state.py` **inteiros**
     (Fase 2 da ETAPA-B-20260814-01). Nenhum código do legado os importa — o import deles na
     fachada e nos consumidores só entra nas fases seguintes, e cada fase acrescenta o próprio
     passo aqui. Tirar as duas entradas de `required` em `scripts/verify-npm-package.js`;
  0b. apagar `broker_server.py`, `broker_client.py`, `broker_process.py` e
     `tests/test_broker_server.py` **inteiros** (Fase 3), e tirar as três entradas de `required`
     em `scripts/verify-npm-package.js`;
  0c. desfazer as ligações da Fase 4: em `governor/monitor.py`, apagar
     `_ensure_broker_if_hybrid` (e a chamada no topo de `run_once`) e o bloco que grava
     `governor-mode.json` no `run()` — apagar também o arquivo, se existir. Em
     `installer_wizard.py`, o bloco de recusa em `discover_telegram_chat_id` que importa
     `_poll_lease_de_outro` já degrada sozinho (try/except → segue), mas apagá-lo é o correto.
     Em `suite_core/health.py` e `suite_core/remote_health.py`, os ramos do híbrido são
     guardados por `polls_directly`/`_pesca_direto` e viram código inalcançável quando a
     capacidade passa a devolver sempre True — apagá-los é opcional. O corpo de
     `permission_timeout_applies` JÁ é o da remoção (`return True`). Em `suite_core/locks.py`, `FileLease.renew()` **fica**:
     é capacidade genérica de portador de vida longa, não referencia o broker, e apagá-la
     quebraria qualquer futuro portador — o teste dela (`FileLeaseRenewTests`) sai junto com
     `tests/test_broker_server.py`, então quem a mantiver sem broker deve mover os três testes
     de renovação para um arquivo próprio antes deste passo. Apagar também os arquivos de
     runtime, se existirem: `broker-state.json`, `broker-secret.txt`, `broker-port.json` e
     `broker.log` no diretório da suite;

Ele cobre `gatekeeper/gatekeeper.py` a partir do passo 8. A primeira versão não cobria, e executá-la
deixava dois casos vermelhos no harness mais uma delegação quebrada que nenhum teste via.

  1. apagar `hybrid_config.py`;
  2. apagar `telegram_transport.py` **inteiro**: sem o ramo do broker ele vira um repasse de uma
     linha para `direct_telegram_api`, e os chamadores passam a importar o direto;
  3. em `mode.py`, apagar o membro `RemoteMode.HYBRID` **e as quatro capacidades que perguntam por
     ele** — `hybrid_enabled`, `needs_broker`, `loads_channel`, `defers_to_terminal`. Elas não
     colapsam sozinhas: sem o membro, cada uma levanta `AttributeError` na primeira chamada.
     `closes_remote_message_on_local` também **fica** (serve o legado opt-in via
     `GATEKEEPER_CLOSE_ON_LOCAL`): o corpo perde só o ramo do HYBRID e vira a leitura do env.
     `polls_directly` e `permission_timeout_applies` viram `return True` e **ficam**:
     `polls_directly` tem cinco chamadores de producao — `governor/remote.py`,
     `governor/config_trigger.py`, `plan_review/telegram.py`, `gatekeeper._question_lease` e
     `suite_core/remote_health._poll_lease` — mais o wrapper que `scripts/harden_gatekeeper.py`
     injeta. Apagar mata `governor/remote.py` no import. `telegram_consumer` e `current_consumer`
     tambem ficam, pelo mesmo motivo: sao inertes no legado, nao exclusivos do hibrido;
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
  7. apagar `tests/test_telegram_transport_modes.py`, `tests/test_remote_consumers.py` e
     `tests/test_remote_health_modes.py` **inteiros** — o segundo existe so para os dois modos: ele compara lease, escopo, transporte e
     offset entre `legacy` e `hybrid`, e sem o segundo modo nao ha o que comparar. E, de
     `tests/test_remote_mode.py`, tudo que mencione `hybrid_config`, `RemoteMode.HYBRID`,
     `GATEKEEPER_HYBRID_`, `session_frozen`, a string `"hybrid"` ou uma das quatro capacidades —
     na prática todas as classes menos `TestDefault`, mais o import de módulo `hybrid_config as hc`
     no topo. Dois critérios mais estreitos já falharam: "as classes que importam `hybrid_config`"
     deixa passar as que usam `rm.RemoteMode.HYBRID` sem importar o módulo, e sem `session_frozen`
     na lista `TestCongelamentoPorSessao` sobrevive para quebrar no passo 9, que apaga o campo;
  8. em `gatekeeper/gatekeeper.py`: apagar `_remote_ask_hybrid` e a entrada `"hybrid"` de
     `_REMOTE_PERMISSION_HANDLERS`; apagar os três ramos `except _RemoteTransportUnavailable` dos
     laços de polling e a classe local; e trocar a delegação de `_tg_api` por

         from suite_core.remote.telegram_direct import direct_telegram_api

     trocando o BLOCO inteiro: os dois imports (`RemoteTransportUnavailable as _RTU` e
     `telegram_api`), o `except _RTU` e o `raise _RemoteTransportUnavailable`. Trocar só a linha do
     import deixa `_RTU` e `_RemoteTransportUnavailable` sem definição, porque a classe local sai
     neste mesmo passo. O corpo que fica é

         try:
             from suite_core.remote.telegram_direct import direct_telegram_api
         except Exception:
             pass
         else:
             return direct_telegram_api(method, params, timeout,
                                        wall_clock=wall_clock, token=REMOTE_TOKEN)

     **com esse caminho**, não `from suite_core.remote import direct_telegram_api`: a fachada não
     reexporta esse nome de propósito (ver o primeiro parágrafo deste arquivo), então a forma curta
     dá `ImportError`, é engolida pelo `except Exception: pass` de `_tg_api` e o guardião fica
     **permanentemente** no fallback inline — com o harness verde, porque o check de delegação só
     procura texto no fonte;
  8b. em `gatekeeper/test_gatekeeper.py`, apagar tudo entre
     `# >>> BEGIN HYBRID-ONLY HARNESS CHECKS >>>` e `# <<< END HYBRID-ONLY HARNESS CHECKS <<<`,
     inclusive os marcadores. O bloco é autocontido de propósito — nada dentro dele é referenciado
     de fora, e nada fora depende dele. Duas versões anteriores erraram aqui: `import inspect as
     _insp2` morava dentro e era usado 900 linhas abaixo, e o check de delegação procurava no fonte
     o literal que o passo 8 troca. O primeiro abortava o harness sem contagem, o segundo dava um
     FAIL por uma mudança correta. Hoje `_insp2` mora fora e a delegação é verificada por
     comportamento (dublê em `direct_telegram_api`, que é o destino final nos dois modos), então
     apagar o bloco é uma ação só e completa;
  8c. nos CONSUMIDORES, trocar o que aponta para nomes que os passos 2 a 5 apagam. Sao dois, e
     falham em MOMENTOS diferentes — a distincao importa, porque decide o que um teste tem de
     fazer para ver a falha:

       * `governor/remote.py`, no topo: `from suite_core.remote import polls_directly,
         telegram_api, telegram_consumer` perde `telegram_api`. Trocar por

             from suite_core.remote import polls_directly, telegram_consumer
             from suite_core.remote.telegram_direct import direct_telegram_api

         **com o caminho completo**, pela mesma razao do passo 8, e ajustar
         `_builtin_transport` para chamar `direct_telegram_api`. Este quebra no **import**: sem a
         troca morrem `governor.remote`, `governor.monitor`, `RemoteInteractionBridge` (API publica
         v1) e `config_trigger`, e cinco modulos de teste nao coletam;
       * `governor/config_trigger.py`: `_offset_path()` chama `needs_broker()`, apagada no passo 3.
         Reduzir a funcao a `return suite_dir() / OFFSET_NAME` e apagar `OFFSET_NAME_HYBRID` com o
         comentario que o justifica — sem o hibrido nao existe segundo cursor.

         Este quebra na **CHAMADA**, nao no import: o `from suite_core.remote import needs_broker`
         mora dentro da funcao, entao `import governor.config_trigger` passa e so
         `_offset_path()` estoura. Um teste que apenas importe o modulo nao ve nada — e foi assim
         que esta metade do passo ficou sem guarda por uma rodada. O sintoma em producao e
         `poll_once` -> `_read_offset` -> `_offset_path` levantando `ImportError` para o monitor:
         "o /config parou de responder", sem nada no log.

     Ficam como estao, porque perguntam por capacidade que sobrevive: os cinco pontos que chamam
     `polls_directly()`, os escopos `telegram_consumer(...)` e as duas classes `_LeaseInerte`
     (`gatekeeper.py` e `suite_core/remote_health.py`) — estas ultimas viram codigo morto, e
     apaga-las e opcional;
  8d. nos consumidores de DIAGNOSTICO, tirar o que aponta para nomes apagados. Nenhum quebra no
     import — os tres importam de `suite_core.remote` dentro da funcao —, entao so uma CHAMADA os
     revela, e a pior consequencia nao e a suite vermelha:

       * `suite_core/remote_health.py`: `make_transport` importa `telegram_api` da fachada, apagada
         no passo 5. O `except Exception: pass` engole o `ImportError` e o doctor volta
         **permanentemente** ao fallback inline — o terceiro caminho direto a Bot API, que esta fase
         existe para eliminar, de volta em silencio. Trocar por

             from suite_core.remote.telegram_direct import direct_telegram_api

         com o caminho completo, pela razao do passo 8. `_pesca_direto`, `probe_remote` e
         `confirm_receipt` ficam: perguntam `polls_directly()`, que sobrevive;
       * `suite_core/health.py`, `_remote_mode_items`: nada a mudar. Ele ja pergunta
         `polls_directly(env=env)` em vez de comparar `RemoteMode.HYBRID` — uma comparacao com o
         membro apagado derrubaria o relatorio INTEIRO por `AttributeError`, nao um item. As quatro
         linhas `hybrid_*` desaparecem sozinhas quando `polls_directly` passa a devolver sempre True;
       * `suite_core/observability.py`: idem, ja pergunta a capacidade.

     Opcional: apagar as linhas `hybrid_*` de `_remote_mode_items` e o ramo que as emite, que viram
     codigo inalcancavel.

  8e. em `scripts/harden_gatekeeper.py`, nada a mudar — e vale dizer por que, porque a primeira
     versao desta invariante tornou a suite NAO-INSTALAVEL. `_check_remote_mode_invariants` exige que
     todo modo conhecido tenha handler, e le os modos de `RemoteMode`; com o hibrido fora, ela passa a
     exigir so `legacy`. Uma versao anterior exigia os dois literais e fazia `install.py` abortar com
     `despacho sem o modo "hybrid"` — seguir o procedimento de remocao quebrava a instalacao.

  9. tirar `session_frozen=True` de `GATEKEEPER_REMOTE_MODE` em `config_registry.py`: ele existe
     porque trocar o modo a quente cruzaria um poller legado com o broker, e sem o híbrido não há
     broker. Se nenhuma outra chave usar o campo, apagar também o campo em `Setting`, o `continue`
     em `env_snapshot.reconcile()` e o comentário que os justifica — que cita este modo pelo nome;
 10. em `config_registry.py`, tirar `"hybrid"` de `_MODES` (ou reduzir a chave a um só valor) e
     ajustar a descrição de `GATEKEEPER_REMOTE_MODE`, que diz "legado estavel ou hibrido
     experimental". Sem isso o `/config` continua oferecendo `hybrid` como escolha válida —
     `validate()` aceita — enquanto `remote_mode()` degrada para legado e o `diagnostics()` reclama
     de "valor nao reconhecido": um botão que a própria suite depois critica. E nada morde, porque
     o invariante que amarrava `choices` aos membros do enum sai no passo 7;
 11. em `docs/CONFIGURATION.md`, remover a seção `### Permission flow: legacy and hybrid` inteira —
     tabela comparativa e os parágrafos —, não só as linhas das chaves;
 12. remover as cinco chaves `GATEKEEPER_HYBRID_*` de `config_registry.py`, `config_groups.py`
     (regra e rótulo `hibrido`, mais o comentário que conta dez chaves) e `config_help.py`; em
     `.env.example` e `docs/CONFIGURATION.md`, remover a **seção** inteira, não só as linhas das
     chaves — tirar as chaves de uma tabela deixa cabeçalho e separador sem nenhuma linha. Sem
     isto o instalador, o `/config` e o doctor continuam anunciando configuração de um modo que
     não existe mais — e o teste que amarrava esses defaults sai no passo 7.

`consumer.py` fica: é inerte no legado e não custa nada. `telegram_direct.py` fica: é ele que fala
com o Telegram nos dois modos. O pacote `remote/` **não** sai junto.

`otlp_json.py`, `launcher.py` e `shell_integration.py` **não virão nunca**: o desenho que os
justificava (channel + OTel) foi aposentado pela ETAPA-B-20260814-01 depois de a política da
organização desligar channels para qualquer servidor — há teste que falha se um deles aparecer.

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
    closes_remote_message_on_local,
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
    "closes_remote_message_on_local",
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
