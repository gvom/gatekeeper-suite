"""Seleção do modo remoto — o ÚNICO lugar do projeto que interpreta `GATEKEEPER_REMOTE_MODE`.

O gatekeeper tem dois caminhos remotos possíveis e eles não podem coexistir no mesmo token do
Telegram: dois `getUpdates` simultâneos devolvem `409 Conflict`. O modo é a chave que escolhe qual
deles está ativo, e concentrar a leitura aqui é o que impede a alternativa — um `if legacy/hybrid`
espalhado por dez arquivos, onde remover um dos modos vira uma caçada.

Os demais módulos **não** releem a variável. Eles perguntam uma *capacidade*:
`polls_directly()`, `needs_broker()`, `defers_to_terminal()`. A diferença importa na hora de
remover um modo: apagar um ramo de capacidade é local, apagar comparações de enum espalhadas não é.

## O modo é congelado por processo

`active_mode()` resolve uma vez, sob lock, e guarda. Não é otimização — é correção. Reler a cada
chamada faria duas perguntas dentro da mesma operação discordarem num processo longevo (monitor do
governor, plan review, e o broker que virá): uma pega o lease de polling, a outra fala com o
broker, e o resultado são dois `getUpdates` no mesmo token.

O resto do canal remoto já se comporta assim: `REMOTE_ENABLED`, `REMOTE_TOKEN`, `REMOTE_CHAT_ID` e
`REMOTE_TIMEOUT` são constantes de módulo em `gatekeeper.py`, congeladas no import. O modo segue a
mesma regra em vez de inventar uma segunda.

`remote_mode(env)` continua puro e sem cache: é o que o instalador, o doctor e os testes usam,
sempre com o mapa explícito. Quem quer o modo *desta execução* chama `active_mode()`.

**Trocar de modo exige sessão nova.** `suite_core.env_snapshot.reconcile()` só reescreve chave que
já existe no ambiente do processo, e o Claude Code exporta o bloco `env` do `settings.json` no
início da sessão — uma chave gravada depois não está lá para ser reconciliada. Além disso o modo
não é editável pelo Telegram (de propósito: trocar o modo pelo canal que o modo controla seria a
pior origem possível para a troca), então o único caminho de escrita é o arquivo, à mão.

## Não há fallback automático de `hybrid` para `legacy`

Cair para o legado sozinho significaria começar a chamar `getUpdates` direto enquanto o broker
ainda pode deter o token. Quando o híbrido está degradado quem decide é a política de degradação,
que vive em `hybrid_config.py` junto com o resto do que só existe por causa do híbrido. Aprovar
nunca é opção.

## A separação é assimétrica, e isso é consciente

Tirar o híbrido é apagar `hybrid_config.py` e, deste arquivo, o membro `RemoteMode.HYBRID` com as
quatro capacidades que perguntam por ele. O pacote **não** sai junto: `telegram_direct.py` é quem
fala com o Telegram nos dois modos e `consumer.py` é inerte no legado. O procedimento completo, com
os passos na ordem e com os testes que morrem junto, está no docstring de `__init__.py`, e há teste
que falha quando ele envelhece. Tirar o **legado** não é deleção de arquivo: a implementação vive
dentro de
`gatekeeper.py`, e removê-la é apagar `_remote_ask_legacy`, a store de asks, os estados `ASK_*` e
os leases diretos, lá. O que este módulo garante nos dois sentidos é que nenhum *outro* arquivo
precisa ser caçado — e é isso que os testes de centralização prendem.

## Pré-condição das capacidades

Capacidade é sobre o **modo**, não sobre o canal estar ligado: `polls_directly()` devolve `True`
numa instalação com `GATEKEEPER_REMOTE` vazio, porque o modo continua sendo `legacy`. Quem for
adquirir lease ou abrir socket tem de checar `remote_enabled()` antes.
"""
from __future__ import annotations

import os
import threading
from enum import Enum
from typing import List, Mapping, Optional

ENV_REMOTE = "GATEKEEPER_REMOTE"
ENV_MODE = "GATEKEEPER_REMOTE_MODE"
ENV_CLOSE_ON_LOCAL = "GATEKEEPER_CLOSE_ON_LOCAL"
_VERDADEIROS = ("1", "true", "yes", "on")

# O canal remoto continua sendo `telegram` e só. Não existe `telegram-hybrid`: o canal e o modo
# são eixos independentes, e juntá-los num valor só obrigaria toda leitura de `GATEKEEPER_REMOTE`
# a virar um parser.
REMOTE_TELEGRAM = "telegram"


class RemoteMode(str, Enum):
    """Modo do fluxo de permissão remota."""

    LEGACY = "legacy"
    HYBRID = "hybrid"


DEFAULT_MODE = RemoteMode.LEGACY

# Modo desta execução, resolvido na primeira consulta. `None` = ainda não resolvido.
_ACTIVE: Optional[RemoteMode] = None
_ACTIVE_LOCK = threading.Lock()


def _source(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if env is None else env


def _text(env: Optional[Mapping[str, str]], key: str) -> str:
    return str(_source(env).get(key) or "")


def normalize_mode(value: object) -> Optional[RemoteMode]:
    """`RemoteMode` do texto, ou `None` quando o valor não é aceito.

    Devolver `None` em vez do default é o que permite ao chamador distinguir "não configurado" de
    "configurado errado" — só o segundo merece diagnóstico.
    """
    texto = str(value or "").strip().lower()
    if not texto:
        return None
    for modo in RemoteMode:
        if modo.value == texto:
            return modo
    return None


def remote_mode(env: Optional[Mapping[str, str]] = None) -> RemoteMode:
    """Modo resolvido a partir de `env`, sem cache. Ausente, vazio ou irreconhecível → `legacy`."""
    return normalize_mode(_text(env, ENV_MODE)) or DEFAULT_MODE


def active_mode() -> RemoteMode:
    """Modo desta execução, resolvido uma vez e mantido até o processo terminar.

    O lock não é cerimônia: sem ele, duas threads que resolvem ao mesmo tempo enquanto o ambiente
    muda podem devolver valores diferentes, e o processo termina acreditando num modo enquanto uma
    delas já agiu pelo outro — que é exatamente o par de `getUpdates` que o congelamento existe
    para impedir.
    """
    global _ACTIVE
    if _ACTIVE is not None:
        return _ACTIVE
    with _ACTIVE_LOCK:
        if _ACTIVE is None:
            _ACTIVE = remote_mode(None)
        return _ACTIVE


def reset_active_mode() -> None:
    """Esquece o modo congelado.

    Não é API de uso corrente e por isso não sai na fachada: resetar sem antes soltar
    `telegram-poll` é o caminho de volta para dois pollers no mesmo processo. Existe para teste, e
    para o dia em que houver um protocolo explícito de reinício de canal.
    """
    global _ACTIVE
    with _ACTIVE_LOCK:
        _ACTIVE = None


def remote_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """`GATEKEEPER_REMOTE=telegram`. Vazio continua desligando TODAS as funções remotas.

    Sem `strip()`, de propósito: `gatekeeper.py`, `governor/remote.py`, `config_trigger.py` e
    `health.py` comparam com `.lower()` puro. Ser mais tolerante aqui faria este módulo declarar o
    canal ligado enquanto o guardião o considera desligado, e um espaço perdido no `settings.json`
    bastaria para os dois discordarem.
    """
    return _text(env, ENV_REMOTE).lower() == REMOTE_TELEGRAM


def hybrid_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Híbrido de fato ativo: exige o canal ligado **e** o modo `hybrid`.

    Usa o mesmo modo que as capacidades. Reler o ambiente aqui faria `hybrid_enabled()` e
    `needs_broker()`, ambas sem argumento, poderem discordar dentro do mesmo processo.
    """
    dados = dict(_source(env))
    return remote_enabled(dados) and _resolve(None, env) is RemoteMode.HYBRID


def legacy_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Legado de fato ativo. Não é `not hybrid_enabled()`: com o remoto desligado, nenhum dos
    dois está ativo, e tratar isso como legado faria o doctor relatar um modo que não roda."""
    dados = dict(_source(env))
    return remote_enabled(dados) and _resolve(None, env) is RemoteMode.LEGACY


# ── Capacidades ──────────────────────────────────────────────────────────────
# É por aqui que o resto do projeto pergunta, em vez de comparar o enum. Cada função é uma linha
# hoje; o valor está em existirem, porque é o que torna a remoção de um modo uma edição local.

def _resolve(mode: Optional[RemoteMode], env: Optional[Mapping[str, str]]) -> RemoteMode:
    """Modo explícito, senão o de `env`, senão o congelado desta execução.

    `env is not os.environ` fecha a armadilha: `polls_directly(env=os.environ)` é indistinguível
    de `polls_directly()` à leitura, e sem esta guarda contornaria o congelamento em silêncio.
    """
    if mode is not None:
        return mode
    if env is not None and env is not os.environ:
        return remote_mode(env)
    return active_mode()


def polls_directly(mode: Optional[RemoteMode] = None,
                   env: Optional[Mapping[str, str]] = None) -> bool:
    """Se este modo chama `getUpdates` direto — e portanto precisa do lease `telegram-poll`."""
    return _resolve(mode, env) is RemoteMode.LEGACY


def needs_broker(mode: Optional[RemoteMode] = None,
                 env: Optional[Mapping[str, str]] = None) -> bool:
    """Se este modo depende do broker singleton para falar com o Telegram."""
    return _resolve(mode, env) is RemoteMode.HYBRID


def loads_channel(mode: Optional[RemoteMode] = None,
                  env: Optional[Mapping[str, str]] = None) -> bool:
    """Se este modo carrega o channel de permission relay numa sessão interativa."""
    return _resolve(mode, env) is RemoteMode.HYBRID


def permission_timeout_applies(mode: Optional[RemoteMode] = None,
                               env: Optional[Mapping[str, str]] = None) -> bool:
    """Se `GATEKEEPER_REMOTE_TIMEOUT` limita a espera de uma PERMISSÃO. Vale nos DOIS modos.

    Já devolveu False no híbrido: o desenho antigo prometia "ask retorna imediatamente" via
    channel, e o channel morreu com a política da organização (ETAPA-B-20260814-01). No híbrido
    revisado a UX de permissão é a do legado — o hook espera o prazo, pescando pelo broker — e o
    prazo vale igual. A assinatura fica pela compatibilidade dos chamadores e do procedimento de
    remoção, que já previa este corpo.
    """
    del mode, env
    return True


def defers_to_terminal(mode: Optional[RemoteMode] = None,
                       env: Optional[Mapping[str, str]] = None) -> bool:
    """Se o hook devolve `ask` na hora e deixa o diálogo do terminal conduzir a permissão.

    **Capacidade APOSENTADA em produto** (ETAPA-B-20260814-01): o híbrido revisado NÃO defere —
    a UX de permissão é a do legado nos dois modos, e `permission_timeout_applies` devolve True
    incondicional. Nenhum código de produção pergunta isto hoje (só testes de partição); ela sai
    junto com o híbrido no procedimento de remoção, como já estava previsto. O corpo fica como
    está para não mentir sobre o modo enquanto existir.
    """
    return _resolve(mode, env) is RemoteMode.HYBRID


def closes_remote_message_on_local(mode: Optional[RemoteMode] = None,
                                   env: Optional[Mapping[str, str]] = None) -> bool:
    """Se a decisão local (a ferramenta rodou) encerra a mensagem remota pendente (ETAPA-B, F5).

    Híbrido: sim, por padrão — é parte do que o modo promete. Legado: OPT-IN por
    `GATEKEEPER_CLOSE_ON_LOCAL`, default desligado, porque o contrato "legado intocado por
    default" vale e a exceção foi registrada na aprovação do plano (Fase 1). Medido em
    2026-08-13 (P1): sem isto a mensagem só some por expiração, 200s depois de o dono já ter
    decidido no terminal.

    Esta capacidade SOBREVIVE à remoção do híbrido (serve o legado opt-in), como
    `polls_directly`: lá o corpo vira `return True`; aqui vira só a leitura do env.
    """
    if _resolve(mode, env) is RemoteMode.HYBRID:
        return True
    return _text(env, ENV_CLOSE_ON_LOCAL).strip().lower() in _VERDADEIROS


def diagnostics(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Avisos sobre a configuração de modo. Lista vazia = nada a dizer.

    Só reporta o que é *acionável*. Modo ausente não é aviso: é o default documentado.

    **Nenhum aviso repete o valor digitado.** Uma variável de configuração é um lugar onde as
    pessoas colam segredo por engano — o token do bot no campo do modo é o caso óbvio — e o aviso
    viaja para log, para o doctor e para o Telegram. Dizer qual variável está errada e quais
    valores são aceitos já é acionável: quem digitou sabe o que digitou.
    """
    dados = dict(_source(env))
    avisos: List[str] = []
    bruto = _text(dados, ENV_MODE).strip()
    if bruto and normalize_mode(bruto) is None:
        aceitos = ", ".join(m.value for m in RemoteMode)
        avisos.append(
            f"{ENV_MODE} tem um valor nao reconhecido; usando {DEFAULT_MODE.value}. "
            f"Valores aceitos: {aceitos}."
        )
    if bruto and not remote_enabled(dados):
        avisos.append(
            f"{ENV_MODE} esta definido mas {ENV_REMOTE} esta vazio: nenhuma funcao remota roda."
        )
    return avisos
