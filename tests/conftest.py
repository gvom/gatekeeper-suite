"""Isolamento da suíte: nada de ler nem escrever a instalação viva de quem roda os testes.

Sem isto, `pytest` herda o ambiente de quem chamou — que, na máquina de quem usa o produto, tem a
configuração real e o **token do bot**. Três consequências medidas:

  * testes resolviam `LOG_FILE`, `SESSION_FILE`, `CACHE_FILE` e `REMOTE_ASK_FILE` dentro de
    `~/.claude`, escrevendo na instalação viva. Dois módulos carregam `gatekeeper.py` inteiro, e
    o comentário do harness registra um caso em que isso destruiu evidência;
  * um caso reprovava só na suíte completa, com `220 != 60`, porque o prazo vinha do
    `settings.json` do dono em vez do default;
  * o token do dono ficava disponível para qualquer teste que chegasse a um transporte real — e
    chegava: até `b7d6e1d`, três casos faziam `getUpdates` contra o bot dele a cada `pytest`.

A limpeza cobre as **duas grafias** do prefixo. `gatekeeper._mirror_env_prefixes` espelha
`QWEN_GUARDIAN_*` em `GATEKEEPER_*` no import, para não quebrar instalações anteriores ao rename;
limpar só o canônico deixa o gêmeo ressuscitar o valor por `setdefault` no próximo carregamento do
guardião. Foi assim que o `220` reapareceu depois de a primeira limpeza parecer suficiente.

Um teste que precise de uma chave específica continua livre para pô-la — com `mock.patch.dict`,
como a suíte já faz. O que muda é o ponto de partida: vazio, e não "o que estiver na máquina".
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import pytest

# O temporário pode chegar por um apelido (`RUNNER~1` no Windows, `/var` no macOS), e o produto resolve
# o caminho: sem isto, comparar os dois reprovava em máquinas em que tudo funciona.
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())
os.environ.update({nome: tempfile.tempdir for nome in ("TEMP", "TMP", "TMPDIR")})

_PREFIXOS = ("GATEKEEPER_", "QWEN_GUARDIAN_", "GOVERNOR_")

# O que veio do ambiente de quem chamou o `pytest`, para `tests/test_isolamento_da_suite.py` poder
# afirmar que nada disso voltou. Sem guardar aqui, aquele teste teria de afirmar "nenhuma chave no
# ambiente", o que e falso durante a sessao: varios testes poem as suas e nem todos restauram.
HERDADAS_DO_DONO: dict = {}


# Já na importação, e não só na fixture: o pytest importa os módulos de teste antes de qualquer
# fixture, e `import gatekeeper` no topo de um deles fixava os caminhos de estado em `~/.claude`.
HERDADAS_DO_DONO.update({k: v for k, v in os.environ.items()
                         if k.startswith(_PREFIXOS) or k == "CLAUDE_CONFIG_DIR"})
for _chave in HERDADAS_DO_DONO:
    os.environ.pop(_chave, None)
_COLETA = tempfile.mkdtemp(prefix="gk-coleta-")
atexit.register(shutil.rmtree, _COLETA, ignore_errors=True)
os.environ["CLAUDE_CONFIG_DIR"] = _COLETA


@pytest.fixture(autouse=True, scope="session")
def _ambiente_isolado():
    salvos = dict(HERDADAS_DO_DONO)
    # `CLAUDE_CONFIG_DIR` decide onde ficam settings.json, cofre, retrato e todos os arquivos de
    # estado. Apontar para um temporário é o que impede a suíte de tocar a instalação viva.
    with tempfile.TemporaryDirectory(prefix="gk-suite-") as base:
        os.environ["CLAUDE_CONFIG_DIR"] = base
        try:
            yield base
        finally:
            for chave in [k for k in os.environ
                          if k.startswith(_PREFIXOS) or k == "CLAUDE_CONFIG_DIR"]:
                os.environ.pop(chave, None)
            os.environ.update(salvos)


@pytest.fixture(autouse=True)
def _sem_memo_do_git():
    """`gatekeeper.main()` liga um memo que vale para um processo, uma decisão. Aqui o processo é a
    suíte inteira: sem desligar, um teste recebia a branch lida por outro."""
    yield
    from suite_core import git_push
    git_push.MEMO = None
