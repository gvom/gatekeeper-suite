#!/usr/bin/env python3
"""Checks the Gatekeeper runtime before the installed copy starts to decide permissions.

It only verifies: the file in the repository is the file that is installed and tested. The name is
from when it also rewrote the installed copy.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

# What the installed hook must never lose. Everything here used to be written into the installed copy
# by text substitution, so the file that decided permissions was not the file under test.
REQUIRED = (
    ("from suite_core.secrets import load_secrets_into_environ", "saved credentials would not be loaded"),
    ("(?:^|/)\\.gatekeeper-suite\\.json$", "the project policy file would be writable"),
    ('os.environ["GATEKEEPER_PROJECT_CWD"] =', "the project policy would be read from the wrong folder"),
    ('_gk_load_project_policy(os.getenv("GATEKEEPER_PROJECT_CWD"))', "the project could not turn autonomy off"),
    ('_gk_project_floor(os.getenv("GATEKEEPER_PROJECT_CWD"))', "the project could not set its floor"),
    ('FileLease("telegram-poll"', "two sessions would read Telegram at the same time"),
    ('_gk_record_event("gatekeeper_decision"', "decisions would leave no trace"),
    ("def _backend_circuit_is_open(", "one failing backend would take the others down"),
    ("_backend_circuit_failure(backend)", "backend failures would not be recorded"),
    ('globals()["_GATEKEEPER_LAST_BACKEND"]', "the backend that decided would be unknown"),
)
STATE_FILES = ("gatekeeper.log", "gatekeeper_session.json", "gatekeeper_cache.json", "gatekeeper_remote_asks.json",
               "gatekeeper_failopen.json", "gatekeeper_http_cache.json", "gatekeeper_secret.key")
FORBIDDEN = (
    (re.compile(r'"pip",\s*"install"'), "a hook must not install packages"),
    (re.compile(r'os\.path\.expanduser\("~/\.claude/'), "literal ~/.claude path; use _gatekeeper_path"),
    (re.compile(r'log\(f"[^"\n]* raw[^"\n]*\{'), "a provider answer, which can hold code, would go to the log"),
    (re.compile(r'GIT_READ_ONLY\s*=\s*\{[^}]*"add"'), "`git add` changes the index; it is not read-only"),
)


def harden_text(source: str) -> str:
    """Returns ``source`` unchanged, or raises when a guarantee is missing."""
    missing = [f"{needle!r}: {why}" for needle, why in REQUIRED if needle not in source]
    missing += [f"{name} does not go through _gatekeeper_path and would ignore CLAUDE_CONFIG_DIR"
                for name in STATE_FILES if f'_gatekeeper_path("{name}")' not in source]
    missing += [why for pattern, why in FORBIDDEN if pattern.search(source)]
    if missing:
        raise RuntimeError("Gatekeeper guarantees missing: " + "; ".join(missing))
    _check_remote_mode_invariants(source)
    return source


def _check_remote_mode_invariants(source: str) -> None:
    """Recusa endurecer um `gatekeeper.py` que perdeu a separacao dos modos remotos.

    O endurecimento roda na INSTALACAO (`install.py`), depois de copiar o arquivo. E o ultimo ponto
    em que uma regressao estrutural pode ser barrada antes de a copia instalada passar a decidir
    permissoes. Cada invariante abaixo custou um defeito real:

      * o despacho tem de ser uma TABELA com os dois modos. Uma cadeia de `if` espalhada e o que a
        fase 1 existe para impedir, e um modo sem entrada seria `KeyError` em tempo de decisao;
      * `_tg_api` tem de manter os tres parametros obrigatorios: `governor/remote.py` a resolve por
        `getattr` e a chama com tres posicionais, e ha dubles de teste com essa forma exata;
      * o legado tem de continuar existindo e ser o default. Um default trocado por descuido muda o
        comportamento de toda instalacao ja gravada, que e a garantia numero um deste trabalho;
      * o hibrido nao pode acessar a URL da Bot API por conta propria. `_remote_ask_hybrid` falando
        direto seria o par de `getUpdates` que o modo existe para evitar.

    Fail-loud como todo o resto deste arquivo: `install.py` aborta e a copia instalada nao e
    substituida por uma que perdeu a garantia.

    Nao se aplica a fonte SEM fluxo remoto: um fragmento sintetico de teste que nunca teve
    `remote_ask` nao tem o que proteger.
    """
    # Duas ancoras, nao uma: so `def remote_ask(` era evadivel por rename, e a copia endurecida
    # saia com a tabela sem `"hybrid"` e sem invariante nenhuma verificada.
    if "def remote_ask(" not in source and "_REMOTE_PERMISSION_HANDLERS" not in source:
        return

    faltando = []

    # A tupla e delimitada pela linha `}` no inicio da coluna, nao pelo primeiro `}`: um valor com
    # dict aninhado truncaria o corpo e abortaria a instalacao por refactor legitimo.
    inicio_tab = source.find("_REMOTE_PERMISSION_HANDLERS = {")
    if inicio_tab == -1:
        faltando.append("tabela _REMOTE_PERMISSION_HANDLERS ausente")
    else:
        fim_tab = source.find("\n}", inicio_tab)
        corpo = source[inicio_tab:fim_tab if fim_tab != -1 else inicio_tab + 2000]
        # TODO modo que o pacote conhece tem de ter handler — nao "os dois", que faria a remocao do
        # hibrido tornar a suite nao-instalavel. Os modos vem do enum, quando ele e legivel.
        for modo in _modos_conhecidos():
            if f'"{modo}"' not in corpo:
                faltando.append("despacho sem o modo " + modo)

    inicio_sig = source.find("def _tg_api(")
    if inicio_sig == -1:
        faltando.append("_tg_api ausente")
        obrigatorios = []
    else:
        # Ate o `)` que fecha a assinatura, contando parenteses — `[^)]*` pararia num default como
        # `timeout: int = int(5)`.
        i = source.index("(", inicio_sig)
        nivel, j = 0, i
        while j < len(source):
            if source[j] == "(":
                nivel += 1
            elif source[j] == ")":
                nivel -= 1
                if nivel == 0:
                    break
            j += 1
        # Split no nivel ZERO de colchetes: `params: Dict[str, Any]` tem virgula DENTRO da
        # anotacao, e um `split(",")` cru a quebraria em dois parametros — `install.py` abortando
        # por um refactor de tipagem legitimo, o mesmo defeito de classe que a busca do `}` curou.
        bruto, nivel, atual = [], 0, ""
        for ch in source[i + 1:j]:
            if ch in "[({":
                nivel += 1
            elif ch in "])}":
                nivel -= 1
            if ch == "," and nivel == 0:
                bruto.append(atual)
                atual = ""
            else:
                atual += ch
        bruto.append(atual)
        obrigatorios = [p.split(":")[0].strip()
                        for p in bruto
                        if "=" not in p and p.strip() not in ("", "*")]
    if inicio_sig != -1:
        if obrigatorios[:3] != ["method", "params", "timeout"]:
            faltando.append("_tg_api perdeu os tres parametros obrigatorios: %r"
                            % (obrigatorios[:3],))

    if "def _remote_ask_legacy(" not in source:
        faltando.append("_remote_ask_legacy ausente: o legado deixou de existir")
    if 'REMOTE_MODE = "legacy"' not in source:
        faltando.append("o default do modo deixou de ser legacy")

    inicio = source.find("def _remote_ask_hybrid(")
    if inicio != -1:
        fim = source.find("\n_REMOTE_PERMISSION_HANDLERS", inicio)
        corpo_hibrido = source[inicio:fim if fim != -1 else inicio + 4000]
        if "api.telegram.org" in corpo_hibrido:
            faltando.append("_remote_ask_hybrid acessa a URL da Bot API diretamente")

    if faltando:
        raise RuntimeError("Gatekeeper remote-mode invariants broken: " + "; ".join(faltando))


def _modos_conhecidos() -> tuple:
    """Modos que o pacote declara, ou `("legacy",)` quando ele nao esta importavel.

    Ler do enum e o que faz a invariante sobreviver a remocao de um modo. A primeira versao exigia
    `"legacy"` e `"hybrid"` literais, e por isso remover o hibrido fazia `install.py` abortar com
    `despacho sem o modo "hybrid"` — a suite ficava nao-instalavel por seguir o proprio procedimento
    de remocao.

    O fallback e `("legacy",)` e nao vazio de proposito: sem o pacote o unico modo possivel e o
    legado, e uma tupla vazia desligaria a invariante em silencio.
    """
    try:
        from suite_core.remote import RemoteMode
        return tuple(m.value for m in RemoteMode)
    except Exception as erro:
        # Em voz alta: se um empacotamento futuro deixar `suite_core` nao-importavel na hora do
        # endurecimento, a invariante do hibrido some sem ninguem saber — a classe exata de defeito
        # que este arquivo existe para barrar.
        print(f"[harden] aviso: RemoteMode ilegivel ({erro}); invariante limitada a `legacy`")
        return ("legacy",)


def harden_file(path: Path) -> None:
    harden_text(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    harden_file(args.path)
    print("all guarantees present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
