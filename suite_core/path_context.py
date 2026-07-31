"""Fatos calculados sobre os caminhos que um comando cita.

O backend já recebia `cwd`, contexto git e a intenção declarada da sessão — mas nenhum **fato** sobre
os caminhos do comando, e por isso era obrigado a inferir. Media errado de forma previsível:

    cd "C:/Users/gvome/Documents/GitHub/gatekeeper-suite" && python -m pytest tests/test_x.py -q

vinha classificado como *"script externo e sem controle"*, quando `tests/test_x.py` pertence ao
próprio projeto. A causa é mecânica: o comando faz `cd` para a raiz e depois usa caminho
**relativo**. Resolvido contra o `cwd` do evento — que pode ser outro — o caminho parece de fora.

Aqui nada é adivinhado. Calcula-se em Python e entrega-se como fato, para o modelo decidir sobre
fato em vez de sobre pista. Nenhuma chamada de rede, nenhuma LLM, nenhum subprocess: isto roda no
caminho de decisão de **toda** chamada de ferramenta e não pode custar latência.

O que sai daqui é metadado — nome de caminho, dentro/fora do projeto, tipo, sensibilidade. **Nunca**
conteúdo de arquivo. É por isso que estes fatos podem ir também para backend de terceiros, no mesmo
modo `minimal` que proíbe corpo de código.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

# Token que parece caminho: absoluto (Windows ou POSIX), relativo explícito, com separador, ou
# nome com extensão conhecida. Deliberadamente generoso — classificar um token que não é caminho
# custa uma linha de contexto; perder um caminho de verdade custa a análise errada.
_TOKEN_CAMINHO = re.compile(
    r'(?:[A-Za-z]:[\\/]|~[\\/]|\.{1,2}[\\/]|/)[^\s"\'<>|;&()]{1,240}'
    r'|[\w.\-]+[\\/][^\s"\'<>|;&()]{1,240}'
    r'|[\w.\-]{1,80}\.(?:py|pyi|js|mjs|cjs|ts|tsx|sh|bash|ps1|psm1|json|jsonl|md|txt|ya?ml'
    r'|toml|cfg|ini|sql|rs|go|java|rb|php|c|h|cpp|env)\b')

_CD_INICIAL = re.compile(r'^\s*cd\s+(?:"([^"]+)"|\'([^\']+)\'|([^\s;&|]+))')

# Interpretadores cujo alvo importa: `python x.py` diz muito mais que `python` sozinho.
_INTERPRETADORES = ("python", "python3", "py", "node", "deno", "bun", "ruby", "perl", "php",
                    "pwsh", "powershell", "bash", "sh", "zsh")

_ASPAS = "\"'`"
MAX_CAMINHOS = 12


def project_root(cwd: str) -> Tuple[str, str]:
    """`(raiz, como foi detectada)`. Sobe procurando `.git`; sem ele, a raiz é o próprio `cwd`."""
    if not cwd:
        return "", "sem cwd"
    try:
        atual = Path(cwd).resolve()
    except Exception:
        return cwd, "cwd literal"
    for candidato in (atual, *atual.parents):
        try:
            if (candidato / ".git").exists():
                return str(candidato), "repositorio git"
        except OSError:
            break
    return str(atual), "cwd (sem repositorio)"


def effective_cwd(command: str, cwd: str) -> Tuple[str, bool]:
    """`cwd` depois de um `cd` inicial, e se houve `cd`.

    É a correção central: sem isto, caminho relativo é resolvido no diretório errado, e um comando
    do próprio projeto passa por execução externa.
    """
    achado = _CD_INICIAL.match(command or "")
    if not achado:
        return cwd, False
    destino = (achado.group(1) or achado.group(2) or achado.group(3) or "").strip()
    if not destino:
        return cwd, False
    try:
        expandido = os.path.expanduser(destino)
        alvo = Path(expandido) if os.path.isabs(expandido) else Path(cwd or ".") / expandido
        resolvido = alvo.resolve()
        # Só aceita um `cd` que existe: apontar a base para um diretório inventado produziria
        # fatos sobre caminhos que não são os que vão executar.
        return (str(resolvido), True) if resolvido.is_dir() else (cwd, False)
    except Exception:
        return cwd, False


def classify(token: str, base: str, root: str, *,
             is_sensitive: Optional[Callable[[str], bool]] = None) -> Optional[Dict]:
    """Um caminho citado, resolvido contra `base` e comparado com `root`."""
    limpo = (token or "").strip().strip(_ASPAS).rstrip(",;:")
    if not limpo or limpo in (".", "..", "/", "\\"):
        return None
    try:
        expandido = os.path.expanduser(limpo)
        alvo = Path(expandido) if os.path.isabs(expandido) else Path(base or ".") / expandido
        absoluto = alvo.resolve()
    except Exception:
        return None

    dentro = False
    if root:
        try:
            absoluto.relative_to(Path(root))
            dentro = True
        except (ValueError, OSError):
            dentro = False
    try:
        if absoluto.is_dir():
            tipo, existe = "diretorio", True
        elif absoluto.exists():
            tipo, existe = "arquivo", True
        else:
            tipo, existe = "inexistente", False
    except OSError:
        tipo, existe = "ilegivel", False

    sensivel = False
    if is_sensitive is not None:
        try:
            sensivel = bool(is_sensitive(str(absoluto)) or is_sensitive(absoluto.name))
        except Exception:
            sensivel = False

    return {"citado": limpo, "resolvido": str(absoluto), "dentro": dentro, "existe": existe,
            "tipo": tipo, "sensivel": sensivel}


def _interpretador(command: str) -> Optional[str]:
    for palavra in (command or "").strip().split()[:6]:
        nome = os.path.basename(palavra.strip(_ASPAS)).lower()
        if nome.endswith(".exe"):
            nome = nome[:-4]
        if nome in _INTERPRETADORES:
            origem = "caminho absoluto" if os.path.isabs(palavra.strip(_ASPAS)) \
                else "resolvido pelo PATH"
            return f"{nome} ({origem})"
    return None


def facts(event: dict, *, is_sensitive: Optional[Callable[[str], bool]] = None,
          target_path: Optional[Callable[[dict], str]] = None) -> List[str]:
    """Linhas de fato sobre os caminhos citados. Nunca levanta.

    Contexto ausente é análise pior; exceção aqui seria decisão errada — e no guardião uma exceção
    não tratada chega a liberar a ferramenta. Por isso o `except` largo é deliberado.
    """
    try:
        entrada = event.get("tool_input") or {}
        cwd = str(event.get("cwd") or "")
        comando = str(entrada.get("command") or "") if isinstance(entrada, dict) else ""

        alvos: List[str] = []
        if not comando and isinstance(entrada, dict) and target_path is not None:
            try:
                alvo = target_path(entrada)
                if alvo:
                    alvos.append(str(alvo))
            except Exception:
                pass

        base, houve_cd = effective_cwd(comando, cwd)
        raiz, como = project_root(base or cwd)

        linhas = [f"Raiz do projeto: {raiz or '(indeterminada)'} (detectada por: {como})"]
        if houve_cd:
            linhas.append(f"O comando faz `cd` inicial: diretorio efetivo = {base}")
        if cwd and raiz:
            info_cwd = classify(cwd, cwd, raiz, is_sensitive=is_sensitive)
            if info_cwd is not None:
                linhas.append("Diretorio de trabalho esta dentro da raiz do projeto: "
                              + ("sim" if info_cwd["dentro"] else "NAO"))

        vistos, encontrados = set(), []
        for token in list(alvos) + _TOKEN_CAMINHO.findall(comando):
            info = classify(token, base, raiz, is_sensitive=is_sensitive)
            if info is None or info["resolvido"] in vistos:
                continue
            vistos.add(info["resolvido"])
            encontrados.append(info)

        if encontrados:
            dentro = sum(1 for f in encontrados if f["dentro"])
            linhas.append(f"Caminhos citados: {len(encontrados)} | dentro do projeto: {dentro} | "
                          f"fora: {len(encontrados) - dentro}")
            for f in encontrados[:MAX_CAMINHOS]:
                lugar = "DENTRO do projeto" if f["dentro"] else "FORA do projeto"
                extra = " | SENSIVEL" if f["sensivel"] else ""
                linhas.append(f"  - {f['citado']} -> {lugar} | {f['tipo']}{extra}")
            resto = len(encontrados) - MAX_CAMINHOS
            if resto > 0:
                # Cap declarado: prompt e contexto, nao inventario. O total fica na contagem acima,
                # entao truncar aqui nunca faz o backend acreditar que viu tudo.
                linhas.append(f"  - ... e mais {resto} caminho(s) nao listado(s)")
        elif comando:
            linhas.append("Caminhos citados: nenhum reconhecido no comando")

        interp = _interpretador(comando)
        if interp:
            linhas.append(f"Interpretador: {interp}")
        return linhas
    except Exception:
        return []
