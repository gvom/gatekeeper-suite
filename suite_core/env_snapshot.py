"""Retrato do ambiente no início da sessão, para a configuração valer de imediato.

O sintoma: você altera uma chave pelo `/config` ou pelo CLI, o arquivo é gravado, e nada muda até
reiniciar o Claude Code.

A causa é uma precedência **deliberada** em `config_registry.effective()`: variável do processo vence
`settings.json`, documentada como *"Exportada no shell: vence o arquivo, e gravar a config nao teria
efeito"*. A regra está certa — quem exporta no shell quer justamente sobrepor o arquivo.

O que ela não distinguia é a origem. Numa sessão do Claude Code, o `os.environ` do hook **veio do
próprio `settings.json`**: o Claude Code lê o arquivo no início e exporta o bloco `env` para os hooks.
Esse valor não é override de ninguém — é o arquivo chegando por outra rota. Tratá-lo como export de
shell é o que fazia a gravação parecer sem efeito.

## Como o retrato resolve

No `SessionStart`, a suíte registra que valores as chaves gerenciadas tinham no ambiente. Depois:

    os.environ[chave] está no retrato  ->  é o valor do arquivo, possivelmente velho
                                           -> o arquivo ATUAL vence
    os.environ[chave] fora do retrato  ->  alguém exportou no shell
                                           -> o ambiente continua vencendo, como antes

Cada hook é processo novo, então a gravação passa a valer **na próxima chamada de ferramenta**, sem
reiniciar sessão.

## Por que um conjunto de valores, e não um só

Várias sessões coexistem, cada uma com o ambiente que o arquivo tinha quando ela começou. Guardar um
valor só faria a sessão mais antiga ser classificada como "export de shell" assim que a mais nova
começasse. O conjunto acumula os valores que o arquivo já entregou, com teto por chave.

O risco aceito fica declarado: se alguém exportar no shell exatamente um valor que o arquivo já
entregou antes, a suíte seguirá o arquivo. É raro, e a direção do erro é a que você pediu — seguir o
que acabou de ser gravado.
"""
from __future__ import annotations

import os
import time
from typing import Dict, Iterable, List, Optional

SNAPSHOT_NAME = "env-snapshot.json"
# Teto por chave. Sem ele o arquivo cresceria a cada sessão com valor novo, e um histórico infinito
# aumentaria a chance de um export de shell coincidir com algum valor antigo.
MAX_VALUES_PER_KEY = 8
# Retrato velho não descreve mais nenhuma sessão viva. Descartá-lo devolve a precedência antiga, que
# é o lado conservador.
MAX_AGE_S = 7 * 24 * 3600.0


def snapshot_path():
    from .paths import suite_dir
    return suite_dir() / SNAPSHOT_NAME


def read() -> Dict[str, List[str]]:
    """Valores que o arquivo já entregou pelo ambiente, por chave. Nunca levanta."""
    try:
        from .paths import load_json
        dados = load_json(snapshot_path(), {}) or {}
    except Exception:
        return {}
    if not isinstance(dados, dict):
        return {}
    try:
        gravado = float(dados.get("at") or 0)
    except (TypeError, ValueError):
        gravado = 0.0
    # Carimbo ausente ou zerado conta como VELHO, nao como novo: idade desconhecida devolve a
    # precedencia antiga, que e o lado conservador. Tratar `0` como "nao expira" deixaria um
    # retrato de origem duvidosa mandando na precedencia para sempre.
    if not gravado or (time.time() - gravado) > MAX_AGE_S:
        return {}
    valores = dados.get("values")
    if not isinstance(valores, dict):
        return {}
    return {str(k): [str(x) for x in v]
            for k, v in valores.items() if isinstance(v, list)}


def record(keys: Iterable[str], env: Optional[Dict[str, str]] = None) -> int:
    """Registra o ambiente atual das chaves gerenciadas. Devolve quantas foram registradas.

    Idempotente por valor: reexecutar no mesmo ambiente não cresce o arquivo. Falha de escrita é
    silenciosa de propósito — sem retrato a precedência volta a ser a antiga, que é o lado seguro.
    """
    ambiente = os.environ if env is None else env
    atual = read()
    mudou = 0
    for chave in keys:
        valor = ambiente.get(chave)
        if valor is None:
            continue
        vistos = atual.setdefault(str(chave), [])
        if valor in vistos:
            continue
        vistos.append(str(valor))
        del vistos[:-MAX_VALUES_PER_KEY]
        mudou += 1
    if not atual:
        return 0
    # Grava mesmo sem valor novo: o carimbo diz quando foi visto pela última vez. Sem isso, uma
    # configuração parada há mais de `MAX_AGE_S` invalidava o retrato no meio da sessão.
    try:
        from .paths import atomic_write_json
        atomic_write_json(snapshot_path(), {"at": time.time(), "values": atual}, mode=0o600)
    except Exception:
        return 0
    return mudou


def came_from_file(key: str, value: object, *,
                   cache: Optional[Dict[str, List[str]]] = None) -> bool:
    """`True` quando este valor de ambiente foi entregue pelo arquivo, não exportado por alguém.

    É a única pergunta que este módulo existe para responder, e a resposta muda quem vence em
    `effective()`.
    """
    if value is None:
        return False
    dados = read() if cache is None else cache
    return str(value) in dados.get(str(key), ())


def reconcile(env: Optional[Dict[str, str]] = None) -> List[str]:
    """Atualiza no ambiente as chaves cujo valor veio do arquivo e mudou desde então.

    Existe para não converter sessenta constantes, uma a uma. O guardião lê dezenas de
    `os.getenv(...)` em constantes de módulo, e cada invocação de hook é um processo novo — então
    basta o ambiente estar certo **no import** para tudo passar a refletir o arquivo atual. Converter
    constante por constante daria o mesmo resultado com sessenta chances de esquecer uma.

    Só toca chave que o retrato reconhece como vinda do arquivo. Export de shell fica intacto, que é
    a precedência que `effective()` promete e que ninguém pediu para mudar.

    Devolve as chaves alteradas, para o log poder dizer o que mudou.
    """
    ambiente = os.environ if env is None else env
    try:
        from .config_registry import SETTINGS, _settings_env
        do_arquivo = _settings_env()
    except Exception:
        return []
    conhecidas = read()
    if not conhecidas:
        return []

    alteradas: List[str] = []
    for chave in SETTINGS:
        if getattr(SETTINGS[chave], "session_frozen", False):
            # Trocar esta chave a quente muda o comportamento de um processo em andamento. O
            # registry diz quais sao e por que; aqui basta respeitar. Uma sessao nova le o valor
            # novo pelo bloco `env` do settings.json, como sempre.
            continue
        novo = do_arquivo.get(chave)
        if novo is None:
            continue
        atual = ambiente.get(chave)
        if atual is None or atual == novo:
            continue
        if str(atual) not in conhecidas.get(chave, ()):
            continue        # export de shell: nao e nosso para sobrescrever
        ambiente[chave] = str(novo)
        alteradas.append(chave)
    return alteradas


def clear() -> bool:
    """Remove o retrato. A precedência volta a ser a de antes — usado por teste e por reparo."""
    try:
        snapshot_path().unlink()
        return True
    except OSError:
        return False
