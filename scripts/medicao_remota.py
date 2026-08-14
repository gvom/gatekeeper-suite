#!/usr/bin/env python3
"""Instrumentação da medição do caminho remoto — fases 2 e 3 do roteiro de remediação.

Diferente do `gate_manual.py`, este script **não desliga nada**: o que se mede aqui é o remoto em
`legacy` funcionando, então ele precisa estar ligado. O papel é outro — garantir que cada execução
comece de um estado conhecido e termine com evidência que se possa citar.

    python scripts/medicao_remota.py --preparar    # confere estado, limpa resíduo, carimba o inicio
    python scripts/medicao_remota.py --relatorio   # extrai do log so o que interessa, ja datado

Por que carimbar o início: as medições anteriores misturaram linhas de execuções diferentes no
mesmo `gatekeeper.log`, e separar depois deu trabalho. O `--preparar` grava a hora; o `--relatorio`
mostra apenas dali para frente.

O log do MCP não vive em arquivo — só aparece no `/mcp` da sessão, ou com `claude --debug`. Para a
fase 3 é ele que decide, então rode a sessão com `--debug` e guarde a saída; o `--relatorio` avisa
disso quando encontra pedido remoto sem desfecho.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

# No PowerShell o stdout e cp1252, e a moldura de box-drawing do relatorio derrubava o script
# inteiro com UnicodeEncodeError — visto em 2026-08-13, no meio de uma coleta. O dado nunca pode
# ser refem da moldura.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

MARCA = "medicao-remota.inicio"
# So o que descreve o ciclo de um pedido. O `gatekeeper.log` mistura pre-filtro, LLM e cache, e
# numa sessao de medicao isso e ruido que esconde as tres ou quatro linhas que importam.
INTERESSE = re.compile(
    r"\[REMOTE\]|\[NATIVA\]|PermissionRequest|AskUserQuestion|Elicitation|"
    r"getUpdates|409|telegram-poll|lease|\[QUESTION\]|\[ELICIT\]|\[PLAN\]|\[CONFIG\]"
)


def config_dir() -> Path:
    override = os.getenv("CLAUDE_CONFIG_DIR")
    base = Path(os.path.expanduser(override)) if override else Path.home() / ".claude"
    return base.resolve()


def log_path() -> Path:
    return config_dir() / "gatekeeper.log"


def marca_path() -> Path:
    return config_dir() / "gatekeeper-suite" / f"{MARCA}.json"


def _estado_remoto() -> dict:
    """Le do settings.json o que a medicao precisa. Nunca devolve o token, so se ele existe."""
    dados = {}
    try:
        bruto = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
        env = bruto.get("env") or {}
    except Exception as erro:
        return {"erro": f"{type(erro).__name__}: {erro}"}
    # O token e o chat NAO moram no settings.json — vao para o cofre. `health.build_health_report`
    # faz esta mesma composicao (`env.update(SecretStore().read())`), e olhar so o arquivo daria
    # "credenciais ausentes" numa instalacao perfeitamente configurada.
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from suite_core.secrets import SecretStore
        env = {**env, **SecretStore().read()}
    except Exception as erro:
        dados["aviso_cofre"] = f"{type(erro).__name__}: {erro}"
    dados["GATEKEEPER_REMOTE"] = env.get("GATEKEEPER_REMOTE")
    dados["GATEKEEPER_REMOTE_MODE"] = env.get("GATEKEEPER_REMOTE_MODE") or "(ausente = legacy)"
    dados["GATEKEEPER_REMOTE_TIMEOUT"] = env.get("GATEKEEPER_REMOTE_TIMEOUT") or "(default 60)"
    dados["token_presente"] = bool(env.get("GATEKEEPER_REMOTE_TOKEN"))
    dados["chat_presente"] = bool(env.get("GATEKEEPER_REMOTE_CHAT_ID"))
    return dados


def preparar() -> int:
    estado = _estado_remoto()
    if "erro" in estado:
        print(f"ERRO: nao consegui ler o settings.json: {estado['erro']}")
        return 1

    problemas = []
    if str(estado.get("GATEKEEPER_REMOTE") or "").lower() != "telegram":
        problemas.append(
            f"GATEKEEPER_REMOTE={estado.get('GATEKEEPER_REMOTE')!r} — a medicao precisa do remoto "
            "LIGADO. Se voce rodou `gate_manual.py --preparar`, rode `--restaurar` antes.")
    if not estado["token_presente"] or not estado["chat_presente"]:
        problemas.append("token ou chat_id ausentes no settings.json")
    if problemas:
        for p in problemas:
            print(f"ERRO: {p}")
        return 1

    # Lease orfao de uma execucao interrompida faria o primeiro pedido cair direto no terminal, e a
    # medicao registraria "nao chegou ao celular" por causa do residuo, nao do comportamento.
    lock = config_dir() / "gatekeeper-suite" / "telegram-poll.lock"
    if lock.exists():
        idade = time.time() - lock.stat().st_mtime
        print(f"AVISO: {lock.name} existe ha {idade:.0f}s.")
        print("       Se nenhuma sessao esta esperando resposta agora, e residuo — apague-o:")
        print(f"       Remove-Item '{lock}'")

    agora = time.time()
    alvo = marca_path()
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps({"inicio": agora, "estado": estado}, indent=2), encoding="utf-8")

    print(f"inicio ............ {datetime.fromtimestamp(agora):%Y-%m-%d %H:%M:%S}")
    for chave in ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_MODE", "GATEKEEPER_REMOTE_TIMEOUT"):
        print(f"{chave:32} {estado[chave]}")
    print(f"{'token / chat':32} presentes")
    print()
    print("Rode os fluxos. Ao terminar cada um:")
    print("    python scripts/medicao_remota.py --relatorio")
    print()
    print("Para a fase 3 (plugin oficial), suba a sessao com `--debug` e guarde a saida — o log do")
    print("MCP nao vai para arquivo, e e ele que diz se o callback casou com um pedido pendente.")
    return 0


def relatorio() -> int:
    alvo = marca_path()
    if not alvo.exists():
        print("ERRO: sem marca de inicio. Rode `--preparar` antes.")
        return 1
    inicio = float(json.loads(alvo.read_text(encoding="utf-8"))["inicio"])
    caminho = log_path()
    if not caminho.exists():
        print(f"ERRO: {caminho} nao existe.")
        return 1

    # O log tem uma linha por evento, prefixada por `[YYYY-MM-DD HH:MM:SS]`. Linhas sem carimbo sao
    # continuacao da anterior (o `reason` do LLM quebra em varias) e vao junto.
    carimbo = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")
    corte = datetime.fromtimestamp(inicio)
    saida, dentro = [], False
    for linha in caminho.read_text(encoding="utf-8", errors="replace").splitlines():
        m = carimbo.match(linha)
        if m:
            try:
                dentro = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") >= corte
            except ValueError:
                pass
            if dentro and not INTERESSE.search(linha):
                continue
        if dentro:
            saida.append(linha)

    if not saida:
        print(f"Nenhum evento remoto desde {corte:%H:%M:%S}. O fluxo chegou a rodar?")
        return 0

    print(f"── eventos desde {corte:%Y-%m-%d %H:%M:%S} ──")
    for linha in saida:
        print(linha[:200])

    texto = "\n".join(saida)
    print()
    print("── leitura rapida ──")
    for rotulo, padrao, nota in (
        ("pedidos remotos abertos", r"pending -> ", ""),
        ("respondidos no celular", r"answered_remote", ""),
        ("expirados sem resposta", r"-> expired", ""),
        ("teclados retirados", r"-> cleaned", ""),
        ("conflitos 409", r"conflito \(409\)", "poller concorrente — nao deveria ocorrer apos 0d088c2"),
        ("recusas por lease", r"outro fluxo esta pescando", "o lease funcionou: decisao ficou local"),
    ):
        n = len(re.findall(padrao, texto))
        extra = f"  <- {nota}" if n and nota else ""
        print(f"  {rotulo:26} {n}{extra}")

    abertos = len(re.findall(r"pending -> ", texto))
    fechados = len(re.findall(r"answered_remote|-> expired", texto))
    if abertos > fechados:
        print()
        print(f"AVISO: {abertos - fechados} pedido(s) sem desfecho no log. Se voce respondeu no")
        print("       TERMINAL, e esperado — o processo do hook e morto e o `finally` nao roda.")
        print("       O desfecho, nesse caso, so aparece na expiracao seguinte.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--preparar", action="store_true",
                   help="confere o estado, avisa de residuo e carimba o inicio da medicao")
    g.add_argument("--relatorio", action="store_true",
                   help="extrai do log so os eventos remotos desde o carimbo")
    a = p.parse_args()
    return preparar() if a.preparar else relatorio()


if __name__ == "__main__":
    sys.exit(main())
