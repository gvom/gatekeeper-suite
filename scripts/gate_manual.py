#!/usr/bin/env python3
"""Prepara e restaura o ambiente para o gate manual da §1.1 do GAP de permissões remotas.

O gate valida o relay de permissão do Claude Code com o plugin oficial de Telegram. Ele exige uma
coisa que a suíte não pode ter ao mesmo tempo: **um único consumidor de `getUpdates` no bot**. O
plugin oficial assume isso, e o ask remoto do gatekeeper também pesca — os dois no mesmo token dão
`409` e o teste mede briga de poller em vez de medir o relay.

Daí este script. Ele faz só duas coisas, e as duas de forma reversível:

    python scripts/gate_manual.py --preparar     # confere pré-requisitos e desliga o remoto
    python scripts/gate_manual.py --restaurar    # religa exatamente o que estava lá

O backup não é conveniência: esquecer de religar deixa o remoto desligado **em silêncio**, e o
sintoma aparece dias depois como "o Telegram parou de avisar". O `--restaurar` lê o backup e devolve
o valor original, seja ele qual for.

Nada aqui imprime o token. O `settings.json` inteiro é copiado byte a byte para o backup; o que vai
para a tela é só o nome das chaves e se elas estão presentes.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

VERSAO_MINIMA = (2, 1, 216)
CHAVE = "GATEKEEPER_REMOTE"
SUFIXO = ".gate-manual.bak"


def config_dir() -> Path:
    override = os.getenv("CLAUDE_CONFIG_DIR")
    base = Path(os.path.expanduser(override)) if override else Path.home() / ".claude"
    return base.resolve()


def settings_path() -> Path:
    return config_dir() / "settings.json"


def _versao_do_claude() -> tuple:
    """`(major, minor, patch)` do Claude Code, ou `()` se não der para saber."""
    try:
        saida = subprocess.run(["claude", "--version"], capture_output=True, text=True,
                               timeout=60, errors="replace").stdout
    except Exception:
        return ()
    numeros = saida.strip().split()[0].split(".") if saida.strip() else []
    try:
        return tuple(int(n) for n in numeros[:3])
    except ValueError:
        return ()


def _tem_flag_channels() -> bool:
    """`--channels` não aparece em `claude --help`; só o erro de argumento a revela."""
    try:
        r = subprocess.run(["claude", "--channels"], capture_output=True, text=True,
                           timeout=60, errors="replace")
    except Exception:
        return False
    return "--channels" in (r.stderr or "") + (r.stdout or "")


def preparar() -> int:
    alvo = settings_path()
    if not alvo.exists():
        print(f"ERRO: {alvo} nao existe. Rode `python install.py` antes.")
        return 1

    problemas = []
    versao = _versao_do_claude()
    if not versao:
        problemas.append("nao consegui ler `claude --version`")
    elif versao < VERSAO_MINIMA:
        problemas.append(
            "Claude Code {} e anterior ao minimo {} — a semantica de decisao interrompida "
            "so foi corrigida a partir dele, e o item 5 do gate mediria a coisa errada".format(
                ".".join(map(str, versao)), ".".join(map(str, VERSAO_MINIMA))))
    if not _tem_flag_channels():
        problemas.append("`claude --channels` nao foi reconhecida nesta instalacao")
    if problemas:
        for p in problemas:
            print(f"ERRO: {p}")
        return 1

    backup = alvo.with_suffix(alvo.suffix + SUFIXO)
    if backup.exists():
        print(f"ERRO: ja existe {backup.name}.")
        print("      Ou o gate esta em andamento, ou um `--restaurar` ficou pendente.")
        print("      Rode `--restaurar` antes de preparar de novo.")
        return 1
    shutil.copy2(alvo, backup)

    dados = json.loads(alvo.read_text(encoding="utf-8"))
    env = dados.setdefault("env", {})
    antes = env.get(CHAVE)
    env[CHAVE] = ""
    alvo.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"backup ....... {backup.name}")
    print(f"{CHAVE} ... {antes!r} -> '' (desligado durante o gate)")
    print(f"Claude Code .. {'.'.join(map(str, versao))}")
    print()
    print("O ask remoto da suite esta desligado. Rode o roteiro da secao 10 e, ao terminar:")
    print("    python scripts/gate_manual.py --restaurar")
    return 0


def restaurar() -> int:
    alvo = settings_path()
    backup = alvo.with_suffix(alvo.suffix + SUFIXO)
    if not backup.exists():
        print(f"ERRO: {backup.name} nao existe — nada a restaurar.")
        return 1
    shutil.copy2(backup, alvo)
    backup.unlink()
    dados = json.loads(alvo.read_text(encoding="utf-8"))
    valor = (dados.get("env") or {}).get(CHAVE)
    print(f"{CHAVE} ... restaurado para {valor!r}")
    print("Confira com `python suite_cli.py doctor`.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--preparar", action="store_true",
                   help="confere pre-requisitos e desliga o ask remoto da suite")
    g.add_argument("--restaurar", action="store_true",
                   help="religa o ask remoto a partir do backup")
    args = p.parse_args()
    return preparar() if args.preparar else restaurar()


if __name__ == "__main__":
    sys.exit(main())
