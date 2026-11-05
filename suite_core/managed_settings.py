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


# Rodada 10: `onFailure: "block"` (2.1.295) fecha a ferramenta quando o hook falha, trava ou
# estoura o prazo. So nos eventos que DECIDEM; num Stop ou SessionStart, bloquear por falha do
# hook travaria a sessao sem proteger nada.
ON_FAILURE_EVENTS = ("PreToolUse", "PermissionRequest")
ON_FAILURE_MIN_VERSION = (2, 1, 295)
ON_FAILURE_SKIP_MATCHERS = ("AskUserQuestion", "ExitPlanMode")
ON_FAILURE_SKIP_SCRIPTS = ("plan_gate", "governor_barrier")


def installed_claude_version(run=None) -> Optional[tuple]:
    """(major, minor, patch) do `claude --version`, ou None."""
    import re
    import shutil
    import subprocess
    binario = shutil.which("claude")
    if not binario:
        return None
    try:
        from suite_core.no_window import run_kwargs
        saida = (run or subprocess.run)([binario, "--version"], capture_output=True, text=True,
                                        timeout=20, encoding="utf-8", errors="replace",
                                        **run_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None
    achado = re.search(r"(\d+)\.(\d+)\.(\d+)", str(getattr(saida, "stdout", "") or ""))
    return tuple(int(x) for x in achado.groups()) if achado else None


def build_fragment(hook_specs, *, block_on_failure: bool = False,
                   plan_review_enabled: bool = True) -> dict:
    """Converte as especificações de hook da suite no formato de managed settings.

    `allowManagedHooksOnly` **não** é escrito aqui, de propósito. Ele derrubaria todo hook de
    `settings.json` — inclusive os de terceiros do usuário — e a medição mostrou que não é
    necessário para o gate ser irremovível: managed já roda sempre.

    `block_on_failure` so deve vir True com Claude Code >= 2.1.295: num fragmento managed, campo
    que a versao nao conhece pode invalidar a politica, e desde a 2.1.285 politica ilegivel para
    TODAS as sessoes.
    """
    hooks: Dict[str, List[dict]] = {}
    for evento, _identificador, bloco, _prepend in hook_specs:
        copia = json.loads(json.dumps(bloco))
        # Pergunta e plano esperam o dono por minutos: um timeout ali deve cair no dialogo do
        # terminal, nao bloquear a ferramenta (revisao da Rodada 10).
        # A barreira do governor tambem e espera: segura a ferramenta durante a pausa e solta no
        # proprio prazo. Timeout dela virando bloqueio quebrou a liberacao (GATE-20261013-01).
        espera_longa = str(copia.get("matcher") or "") in ON_FAILURE_SKIP_MATCHERS or any(
            any(nome in str(g.get("command") or "") for nome in ON_FAILURE_SKIP_SCRIPTS)
            for g in copia.get("hooks") or [] if isinstance(g, dict))
        # Rodada 11 (decisao do dono): revisao de plano desligada = o plan_mutation_gate nao tem
        # o que proteger; um timeout dele num pico de carga bloqueava a edicao.
        if not plan_review_enabled and any(
                "plan_mutation_gate" in str(g.get("command") or "")
                for g in copia.get("hooks") or [] if isinstance(g, dict)):
            espera_longa = True
        if block_on_failure and evento in ON_FAILURE_EVENTS and not espera_longa:
            for gancho in copia.get("hooks") or []:
                if isinstance(gancho, dict) and gancho.get("type") in ("command", "http"):
                    gancho["onFailure"] = "block"
        hooks.setdefault(evento, []).append(copia)
    return {"hooks": hooks}


def validate_fragment(conteudo: str) -> None:
    """Confere a forma antes de substituir o arquivo. Fragmento corrompido para todas as sessoes
    (2.1.285), entao nada que nao seja um mapa de eventos com blocos de hooks chega ao disco."""
    dados = json.loads(conteudo)
    hooks = dados.get("hooks") if isinstance(dados, dict) else None
    if not isinstance(hooks, dict) or not hooks:
        raise ManagedSettingsError("fragmento sem hooks")
    for evento, blocos in hooks.items():
        if not isinstance(blocos, list) or not blocos:
            raise ManagedSettingsError(f"evento {evento} sem blocos")
        for bloco in blocos:
            ganchos = bloco.get("hooks") if isinstance(bloco, dict) else None
            if not isinstance(ganchos, list) or not ganchos or not all(
                    isinstance(g, dict) and g.get("type") and (g.get("command") or g.get("url"))
                    for g in ganchos):
                raise ManagedSettingsError(f"bloco invalido em {evento}")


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
    """O usuário atual consegue escrever aqui? É o que separa `ENFORCED` de `ADVISORY`.

    **Tenta escrever de verdade.** `os.access(..., os.W_OK)` não serve no Windows: ele consulta o
    atributo somente-leitura e ignora ACL, então devolvia `True` para `C:\\Program Files` — onde a
    escrita levanta `PermissionError` no mesmo processo. Medido em 30/07:

        os.access W_OK : True
        escrita real   : False  (PermissionError)

    A consequência era silenciosa e exatamente do tipo que este módulo existe para evitar: com
    `writable_by_user` sempre `True`, `enforcement()` reportava `ADVISORY` mesmo com a política
    protegida pelo sistema. A imposição nunca podia ser confirmada — não porque não funcionasse,
    mas porque a pergunta era feita com a ferramenta errada.

    A sonda não tem efeito colateral: arquivo existente é aberto em modo append, que não altera
    conteúdo; arquivo ausente vira uma sonda temporária no diretório, criada e removida. O
    fragmento **nunca** é criado por acidente aqui.
    """
    alvo = caminho if caminho.exists() else caminho.parent
    while not alvo.exists() and alvo != alvo.parent:
        alvo = alvo.parent
    if not os.access(str(alvo), os.W_OK):
        # Barato e conclusivo quando diz "não": em POSIX é a resposta certa, e no Windows um `False`
        # aqui já vem do atributo somente-leitura.
        return False
    try:
        if alvo.is_dir():
            sonda = alvo / f".gk-write-probe-{os.getpid()}"
            with open(sonda, "w", encoding="utf-8"):
                pass
            try:
                sonda.unlink()
            except OSError:
                pass
            return True
        with open(alvo, "a", encoding="utf-8"):
            pass
        return True
    except OSError:
        return False
    except Exception:
        # Qualquer outra falha inesperada: assumir gravável é o lado conservador, porque
        # `writable_by_user=True` produz `ADVISORY` — nunca uma promessa de imposição.
        return True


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
        # O fragmento E o diretório. Escrita no diretório permite apagar e recriar o arquivo, e uma
        # política que o próprio agente substitui não impõe nada — mesmo que o arquivo atual esteja
        # somente-leitura. `install_fragment` endurece a ACL do arquivo por conta própria, então
        # olhar só para ele diria `ENFORCED` até dentro de um diretório temporário.
        gravavel = _user_can_write(fragmento) or _user_can_write(fragmento.parent)
        return PolicyState(root=raiz, fragment=fragmento, installed=instalado,
                           writable_by_user=gravavel,
                           readable=legivel, error=erro)
    except Exception as erro:
        return PolicyState(root=raiz, fragment=fragmento, error=str(erro))


def install_fragment(hook_specs, *, override: Optional[str] = None,
                     block_on_failure: Optional[bool] = None,
                     plan_review_enabled: bool = True) -> Path:
    """Grava o fragmento. Levanta quando não há permissão — nunca finge que instalou."""
    alvo = fragment_path(override=override)
    if block_on_failure is None:
        versao = installed_claude_version()
        block_on_failure = bool(versao and versao >= ON_FAILURE_MIN_VERSION)
    conteudo = json.dumps(build_fragment(hook_specs, block_on_failure=block_on_failure,
                                         plan_review_enabled=plan_review_enabled),
                          ensure_ascii=False, indent=2) + "\n"
    validate_fragment(conteudo)
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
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
