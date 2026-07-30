"""Managed settings: o único lugar onde o gate fica fora do alcance do agente.

**A medição que define o que aqui é verificável.** A coleta de hooks do Claude Code lê
`policySettings` como fonte **separada** de `settings.json` (função `OF_` no build 2.1.220), e essa
fonte roda sempre — não depende de `allowManagedHooksOnly`. Por isso pôr o gate aqui já o torna
irremovível por edição de `~/.claude/settings.json`, sem precisar da flag que derrubaria os hooks de
terceiros do usuário.

**E a medição que limita o que eu posso prometer.** Tentei validar isso sem elevação: a flag
`--managed-settings <arquivo>` **é** reconhecida pelo CLI (flag inventada dá erro, essa não), aceita
caminho inexistente em silêncio, e num experimento controlado — hook gerenciado e hook de usuário no
mesmo matcher — **só o de usuário rodou**. A leitura mais provável é deliberada: hook de política
exige o caminho protegido, porque senão qualquer processo se auto-elevaria passando uma flag.

Consequência que fica registrada em vez de escondida: o **conteúdo** e os **caminhos** aqui são
testados; a **eficácia da imposição** só se confirma com instalação elevada, e o nível de
enforcement reportado diz exatamente em que estado a máquina está.

Caminhos extraídos do binário 2.1.220:

    windows  C:\\Program Files\\ClaudeCode          + managed-settings.d
    macos    /Library/Application Support/ClaudeCode
    linux    /etc/claude-code
    registro HKLM\\SOFTWARE\\Policies\\ClaudeCode  e  HKCU\\...  (HKCU é escrevível pelo usuário)
    wsl      lê o lado Windows quando `wslInheritsWindowsSettings` está ligado
"""
from __future__ import annotations

import json
import os
import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Nome com prefixo numérico: `managed-settings.d` é lido em ordem, e um prefixo mantém a suite
# previsível no meio de outras políticas.
FRAGMENT_NAME = "40-gatekeeper-suite.json"

ENFORCED = "ENFORCED"
ADVISORY = "ADVISORY"
BROKEN = "BROKEN"
DISABLED = "DISABLED"


class ManagedSettingsError(RuntimeError):
    """Não foi possível escrever ou remover a política. Nunca é silenciado."""


def platform_key() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def is_wsl() -> bool:
    """WSL lê a política do lado Windows quando `wslInheritsWindowsSettings` está ligado."""
    if sys.platform != "linux":
        return False
    try:
        return "microsoft" in platform.uname().release.lower()
    except Exception:
        return False


def policy_root(*, override: Optional[str] = None) -> Path:
    if override:
        return Path(override)
    chave = platform_key()
    if chave == "windows":
        return Path(r"C:\Program Files\ClaudeCode")
    if chave == "macos":
        return Path("/Library/Application Support/ClaudeCode")
    return Path("/etc/claude-code")


def fragment_path(*, override: Optional[str] = None) -> Path:
    """Fragmento da suite dentro de `managed-settings.d`.

    Fragmento, não `managed-settings.json`: aquele arquivo pode pertencer a outra política, e
    sobrescrevê-lo apagaria configuração que não é nossa. §19 pede preservar o que é de terceiro.
    """
    return policy_root(override=override) / "managed-settings.d" / FRAGMENT_NAME


def build_fragment(hook_specs) -> dict:
    """Converte as especificações de hook da suite no formato de managed settings.

    `allowManagedHooksOnly` **não** é escrito aqui, de propósito. Ele derrubaria todo hook de
    `settings.json` — inclusive os de terceiros do usuário — e a medição mostrou que não é
    necessário para o gate ser irremovível: managed já roda sempre.
    """
    hooks: Dict[str, List[dict]] = {}
    for evento, _identificador, bloco, _prepend in hook_specs:
        hooks.setdefault(evento, []).append(json.loads(json.dumps(bloco)))
    return {"hooks": hooks}


@dataclass(frozen=True)
class PolicyState:
    root: Path
    fragment: Path
    installed: bool = False
    writable_by_user: bool = True
    readable: bool = False
    error: str = ""

    def enforcement(self, *, feature_enabled: bool) -> str:
        """Nível honesto de imposição.

        `ENFORCED` só quando a política está instalada **e** o usuário comum não consegue
        reescrevê-la. Política num lugar que o próprio agente edita é `ADVISORY`, e chamá-la de
        imposta seria prometer proteção que não existe.
        """
        if not feature_enabled:
            return DISABLED
        if self.error:
            return BROKEN
        if not self.installed:
            return ADVISORY
        return ADVISORY if self.writable_by_user else ENFORCED


def _user_can_write(caminho: Path) -> bool:
    """O usuário atual consegue escrever aqui? É o que separa `ENFORCED` de `ADVISORY`."""
    alvo = caminho if caminho.exists() else caminho.parent
    while not alvo.exists() and alvo != alvo.parent:
        alvo = alvo.parent
    return os.access(str(alvo), os.W_OK)


def inspect(*, override: Optional[str] = None) -> PolicyState:
    raiz = policy_root(override=override)
    fragmento = fragment_path(override=override)
    try:
        instalado = fragmento.is_file()
        legivel = False
        erro = ""
        if instalado:
            try:
                dados = json.loads(fragmento.read_text(encoding="utf-8"))
                legivel = isinstance(dados, dict) and isinstance(dados.get("hooks"), dict)
                if not legivel:
                    erro = "fragmento sem bloco hooks"
            except (OSError, ValueError) as leitura:
                erro = f"fragmento ilegivel: {type(leitura).__name__}"
        return PolicyState(root=raiz, fragment=fragmento, installed=instalado,
                           writable_by_user=_user_can_write(fragmento),
                           readable=legivel, error=erro)
    except Exception as erro:
        return PolicyState(root=raiz, fragment=fragmento, error=str(erro))


def install_fragment(hook_specs, *, override: Optional[str] = None) -> Path:
    """Grava o fragmento. Levanta quando não há permissão — nunca finge que instalou."""
    alvo = fragment_path(override=override)
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        conteudo = json.dumps(build_fragment(hook_specs), ensure_ascii=False, indent=2) + "\n"
        temporario = alvo.with_suffix(".tmp")
        temporario.write_text(conteudo, encoding="utf-8")
        os.replace(temporario, alvo)
    except OSError as erro:
        raise ManagedSettingsError(
            f"nao foi possivel escrever {alvo}: {erro}. "
            "O modo hardened exige privilegio de administrador ou root.") from erro
    _harden_permissions(alvo)
    return alvo


def remove_fragment(*, override: Optional[str] = None) -> bool:
    """Remove só o fragmento da suite. Devolve se havia algo para remover.

    Nunca toca `managed-settings.json` nem outros fragmentos: §19 manda preservar configuração de
    outros produtos, e apagar a política alheia seria dano colateral irreversível.
    """
    alvo = fragment_path(override=override)
    try:
        if not alvo.is_file():
            return False
        alvo.unlink()
        pai = alvo.parent
        try:
            if pai.is_dir() and not any(pai.iterdir()):
                pai.rmdir()
        except OSError:
            # Diretório compartilhado com outra política: deixar é o certo.
            pass
        return True
    except OSError as erro:
        raise ManagedSettingsError(f"nao foi possivel remover {alvo}: {erro}") from erro


def _harden_permissions(alvo: Path) -> None:
    """Deixa o arquivo somente-leitura para usuário comum, quando o sistema permite.

    Melhor esforço declarado: a proteção real vem de o diretório pertencer ao sistema. Se isto
    falhar, `inspect()` continua reportando `ADVISORY`, então a falha não fica invisível.
    """
    try:
        if sys.platform == "win32":
            import subprocess
            subprocess.run(["icacls", str(alvo), "/inheritance:r",
                            "/grant:r", "*S-1-5-18:(F)",      # SYSTEM
                            "/grant:r", "*S-1-5-32-544:(F)",  # Administradores
                            "/grant:r", "*S-1-5-32-545:(RX)"],  # Usuários: leitura/execução
                           capture_output=True, timeout=30, check=False)
        else:
            os.chmod(str(alvo), 0o644)
    except Exception:
        pass
