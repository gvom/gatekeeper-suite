"""Verificações de observabilidade do caminho de interação e de manifesto.

Existem porque cada peça deste caminho falha em **silêncio**. O hook de bootstrap não registrado não
produz erro nenhum: produz sessões sem manifesto, que são indistinguíveis de sessões sem plano. O
Telegram fora não produz erro: produz delegação ao terminal, que parece funcionamento normal. Uma
interação que nunca fechou não produz erro: produz um turno que se recusa a terminar. Nenhuma dessas
falhas aparece num log que a gente lê para saber se o sistema está vivo — por isso viram itens.

Vocabulário próprio, pedido em §16: `OK`, `DEGRADED`, `BROKEN`, `DISABLED`. Ele é mais expressivo que
o `ok/warning/error` do relatório para este caminho, porque **desligado** e **quebrado** são coisas
diferentes: Telegram desativado por escolha é `DISABLED` e não pede ação; Telegram configurado e fora
do ar é `DEGRADED`, com a consequência dita (as decisões vão para o terminal). Chamar os dois de
`warning` faria a pessoa procurar defeito onde há configuração.

Ficam em módulo separado de `health.py` de propósito: são quatorze itens, e enfiá-los lá dentro
transformaria um arquivo que já é longo no lugar onde ninguém acha nada.
"""
from __future__ import annotations

import os
import time
from typing import Optional, Tuple

from .paths import config_base_dir, load_json, settings_path, suite_dir

OK = "OK"
DEGRADED = "DEGRADED"
BROKEN = "BROKEN"
DISABLED = "DISABLED"

# `level` -> status do relatório. `DISABLED` é `ok`: desligado por escolha não é problema, e
# pintá-lo de aviso treinaria a pessoa a ignorar avisos.
STATUS_BY_LEVEL = {OK: "ok", DEGRADED: "warning", BROKEN: "error", DISABLED: "ok"}


def _settings() -> dict:
    dados = load_json(settings_path(), {}) or {}
    return dados if isinstance(dados, dict) else {}


def policy_hooks() -> dict:
    """Hooks declarados pelo fragmento de politica, ou vazio."""
    try:
        from .managed_settings import fragment_path
        dados = load_json(fragment_path(), {}) or {}
        ganchos = dados.get("hooks")
        return ganchos if isinstance(ganchos, dict) else {}
    except Exception:
        return {}


def _hook_registered(dados: dict, event: str, script: str) -> bool:
    """Registro em QUALQUER fonte valida: `settings.json` ou fragmento de politica.

    Olhar so o `settings.json` era um falso negativo no modo hardened, onde os hooks moram na
    politica de proposito e sao retirados do escopo de usuario para nao executar duas vezes. O
    relatorio anunciava "hooks ausentes" exatamente quando a imposicao estava ativa — dizer que o
    sistema esta quebrado quando ele esta na sua configuracao mais forte e pior que nao dizer nada.
    """
    fontes = [(dados.get("hooks") or {}).get(event, []) or []]
    fontes.append(policy_hooks().get(event, []) or [])
    for blocos in fontes:
        for bloco in blocos:
            if not isinstance(bloco, dict):
                continue
            for gancho in bloco.get("hooks", []) or []:
                if isinstance(gancho, dict) and script in str(gancho.get("command", "")):
                    return True
    return False


def _remote_config(dados: dict) -> Tuple[bool, bool]:
    """(habilitado, credenciais presentes). Lê só a configuração — nunca a rede."""
    ambiente = dados.get("env") if isinstance(dados.get("env"), dict) else {}
    ligado = str(ambiente.get("GATEKEEPER_REMOTE", os.environ.get("GATEKEEPER_REMOTE", ""))
                 ).lower() == "telegram"
    tem_chat = bool(ambiente.get("GATEKEEPER_REMOTE_CHAT_ID")
                    or os.environ.get("GATEKEEPER_REMOTE_CHAT_ID"))
    tem_token = bool(ambiente.get("GATEKEEPER_REMOTE_TOKEN")
                     or os.environ.get("GATEKEEPER_REMOTE_TOKEN"))
    if not tem_token:
        # O token normalmente mora no cofre, não no `env`. Ausência ali não é ausência.
        try:
            from .secrets import list_secret_names
            tem_token = any("TOKEN" in nome.upper() for nome in list_secret_names())
        except Exception:
            tem_token = False
    return ligado, (tem_chat and tem_token)


def _last_event(nome: str, *, limit: int = 800) -> Optional[dict]:
    try:
        from .telemetry import read_events
        for evento in reversed(read_events(limit=limit)):
            if evento.get("event") == nome:
                return evento
    except Exception:
        return None
    return None


def _last_permission_request() -> Optional[dict]:
    try:
        from .telemetry import read_events
        for evento in reversed(read_events(limit=800)):
            if (evento.get("event") == "gatekeeper_decision"
                    and str((evento.get("properties") or {}).get("event")) == "PermissionRequest"):
                return evento
    except Exception:
        return None
    return None


def _manifests() -> list:
    from .run_manifest import RunManifest, runs_dir
    encontrados = []
    try:
        arquivos = sorted(runs_dir().glob("*.json"))
    except OSError:
        return encontrados
    for caminho in arquivos:
        dados = load_json(caminho, None)
        if not isinstance(dados, dict) or not dados.get("sessionId"):
            continue
        try:
            encontrados.append(RunManifest.from_dict(dados))
        except Exception:
            continue
    return encontrados


def checks() -> list:
    """Quatorze verificações de §16, cada uma como `(key, level, summary, remediation)`.

    Quatorze, e não treze: `remote_mode_flow` entrou nesta fase. O número no docstring anterior já
    estava defasado em um antes dela — medido, não deduzido —, então conferir a contagem contra
    `len(list(checks()))` vale mais do que confiar no texto. Duas das quatorze só aparecem com o
    remoto ligado."""
    dados = _settings()
    ligado, credenciais = _remote_config(dados)
    itens: list = []

    def add(chave, nivel, resumo, remedio=""):
        itens.append((chave, nivel, resumo, remedio))

    # ── caminho de permissão ────────────────────────────────────────────────
    if _hook_registered(dados, "PermissionRequest", "gatekeeper.py"):
        add("permission_request_hook_registered", OK, "PermissionRequest hook registered")
    else:
        add("permission_request_hook_registered", BROKEN,
            "PermissionRequest hook is not registered",
            "Reinstall: without it a native ask rule is answered only by the terminal, and the "
            "autonomous resolver never sees the request.")

    if not ligado:
        add("permission_request_remote_enabled", DISABLED,
            "remote approval off by configuration; requests go to the terminal")
    elif not credenciais:
        add("permission_request_remote_enabled", DEGRADED,
            "remote approval enabled but token or chat id is missing; requests will be delegated "
            "to the terminal",
            "Run `gatekeeper-suite configure` and set the bot token and chat id.")
    else:
        add("permission_request_remote_enabled", OK, "remote approval configured")

    # O MODO, como atributo de baixa cardinalidade: dois valores possiveis, nada derivado de sessao,
    # de comando ou de identificador. E o que permite agregar "quantas instalacoes estao em hibrido"
    # sem que a serie exploda — e o que impede alguem de acrescentar aqui o request id ou o comando,
    # que e o erro classico deste tipo de campo.
    if ligado:
        try:
            from suite_core.remote import remote_mode
        except Exception:
            pass
        else:
            # A fonte e o `settings.json`, a MESMA que `ligado` acima e que `health.py` usa — nao
            # `os.environ`. Num terminal comum o bloco `env` do settings.json nao esta exportado, e
            # ler o ambiente faria esta linha dizer `legacy` numa instalacao hibrida: mentir
            # exatamente onde ela foi acrescentada para nao mentir.
            #
            # O settings.json TEM precedencia, mas o ambiente entra por baixo: sem bloco `env`
            # no arquivo, um `{}` puro faria a linha dizer `legacy` numa instalacao que exportou o
            # modo — a mentira na outra direcao. E a mesma composicao que `_remote_config` faz para
            # decidir `ligado`, logo as duas metades do relatorio passam a ler a mesma coisa.
            do_arquivo = dados.get("env") if isinstance(dados.get("env"), dict) else {}
            ambiente = {**os.environ, **do_arquivo}
            # `remote_mode_flow`, nao `remote_mode`: `health._remote_mode_items` ja emite um
            # item com aquela chave, e `report.item()` devolve o primeiro — o aviso desta linha
            # ficaria invisivel, assim como num `{i.key: i for i in ...}`.
            #
            # OK nos DOIS modos desde o GATE-20260814-02 (APROVADO 2026-08-17): o hibrido deixou
            # de ser "incompleto" — o DEGRAD permanente com "legacy e o fluxo estavel" era texto
            # anterior a Etapa B revisada e mentia apos o gate (SUB-ETAPA-B-20260814-01-06). A
            # saude da peca do hibrido tem check proprio (`hybrid_broker`).
            add("remote_mode_flow", OK,
                f"permission flow: {remote_mode(ambiente).value}", "")

    ultimo = _last_permission_request()
    if ultimo is None:
        add("permission_request_last_probe", DEGRADED,
            "no PermissionRequest observed yet; the forwarding path is unproven in this install",
            "Run a command matched by a native `ask` rule, or check that hardening injected the "
            "decision telemetry.")
    else:
        prop = ultimo.get("properties") or {}
        add("permission_request_last_probe", OK,
            f"last PermissionRequest at {ultimo.get('timestamp', '?')} -> {prop.get('decision', '?')}")

    # ── AskUserQuestion ─────────────────────────────────────────────────────
    registrado = _hook_registered(dados, "PreToolUse", "gatekeeper.py")
    if not registrado:
        add("ask_user_question_remote_enabled", BROKEN,
            "no PreToolUse gatekeeper hook, so AskUserQuestion is never intercepted",
            "Reinstall the Gatekeeper component.")
    elif not ligado:
        add("ask_user_question_remote_enabled", DISABLED,
            "questions stay in the terminal by configuration")
    elif not credenciais:
        add("ask_user_question_remote_enabled", DEGRADED,
            "remote questions enabled but credentials are incomplete; the form stays local")
    else:
        add("ask_user_question_remote_enabled", OK, "remote questions configured")

    # ── store de interações remotas ─────────────────────────────────────────
    try:
        alvo = suite_dir()
        alvo.mkdir(parents=True, exist_ok=True)
        sonda = alvo / ".observability-probe"
        sonda.write_text("x", encoding="utf-8")
        sonda.unlink()
        add("interaction_store_available", OK, f"writable at {alvo}")
    except Exception as erro:
        add("interaction_store_available", BROKEN,
            f"interaction store not writable ({type(erro).__name__})",
            f"Check permissions on {config_base_dir()}; without it no remote request can be "
            "recorded, and a decision could be applied twice.")

    # ── manifesto ───────────────────────────────────────────────────────────
    manifestos = _manifests()
    sessao = os.environ.get("CLAUDE_SESSION_ID", "")
    atual = next((m for m in manifestos if m.session_id == sessao), None) if sessao else None
    if not sessao:
        add("active_manifest_present", DISABLED,
            "CLAUDE_SESSION_ID is unset, so the current run cannot be identified")
    elif atual is None:
        add("active_manifest_present", DEGRADED,
            "this session has no manifest; expected when no plan was approved")
    else:
        add("active_manifest_present", OK,
            f"{len(atual.pending())} open phase(s), lifecycle {atual.lifecycle}")

    if _hook_registered(dados, "PostToolUse", "manifest_bootstrap"):
        add("manifest_bootstrap_hook_registered", OK, "bootstrap hook registered")
    else:
        add("manifest_bootstrap_hook_registered", BROKEN,
            "ExitPlanMode can be approved without any manifest being created",
            "Reinstall so PostToolUse|ExitPlanMode opens the manifest; without it the closure "
            "verifier cannot tell an unplanned session from unfinished work.")

    evento = _last_event("manifest_bootstrap")
    if evento is None:
        add("manifest_bootstrap_last_success", DEGRADED,
            "no bootstrap recorded yet; no plan has been approved since installation")
    else:
        desfecho = str((evento.get("properties") or {}).get("outcome") or "")
        nivel = OK if desfecho.startswith(("aberto", "ja aberto")) else DEGRADED
        add("manifest_bootstrap_last_success", nivel,
            f"last bootstrap at {evento.get('timestamp', '?')}: {desfecho[:80] or 'unknown'}")

    # `manifest_cleanup_safe` é a única que **simula**: pergunta ao próprio `prune` o que ele faria.
    # Um item que só lesse configuração não detectaria a falha que importa aqui, que é a limpeza
    # concordando em remover trabalho vivo.
    try:
        from .run_manifest import ACTIVE, ManifestStore
        relatorio = ManifestStore().prune(older_than_days=0, current_session=sessao,
                                          include_completed=True, include_cancelled=True,
                                          dry_run=True)
        vivos = {m.session_id for m in manifestos if m.lifecycle == ACTIVE}
        removeria = {r.get("session") for r in relatorio["removed"]}
        invasao = sorted(vivos & removeria)
        if invasao:
            add("manifest_cleanup_safe", BROKEN,
                f"cleanup would remove {len(invasao)} active manifest(s): {', '.join(invasao)[:80]}",
                "Do not run `manifest prune --apply`; report this, because an active manifest is "
                "the only record of what a run had left to do.")
        else:
            add("manifest_cleanup_safe", OK,
                f"{len(vivos)} active manifest(s) protected from removal")
    except Exception as erro:
        add("manifest_cleanup_safe", DEGRADED,
            f"could not simulate cleanup ({type(erro).__name__})")

    abertas = [(m.session_id, i) for m in manifestos for i in m.open_interactions()]
    if not abertas:
        add("pending_interactions", OK, "no interaction awaiting resolution")
    else:
        descricao = ", ".join(f"{s[:8]}/{i.type}" for s, i in abertas[:4])
        add("pending_interactions", DEGRADED,
            f"{len(abertas)} interaction(s) awaiting resolution: {descricao}",
            "Answer them or let them expire; while one is open the closure verifier reports "
            "WAITING_USER and will not finish the turn.")

    # ── atualizacao ─────────────────────────────────────────────────────────
    # Le APENAS o cache. Um diagnostico que depende de rede fica lento e mente quando a maquina
    # esta offline; quem consulta o registro e o daemon, uma vez por dia.
    try:
        from .update import CACHE_MAX_AGE_S, read_cache
        cache = read_cache()
        idade = time.time() - float(cache.get("checkedAt") or 0) if cache else None
        if not cache or idade is None:
            add("update_available", DEGRADED, "no update check recorded yet",
                "The daemon checks once a day; run `gatekeeper-suite update` to check now.")
        elif idade > CACHE_MAX_AGE_S:
            add("update_available", DEGRADED,
                f"last update check was {idade / 86400:.0f} day(s) ago",
                "The daemon may not be running; `gatekeeper-suite update` checks on demand.")
        elif str(cache.get("error") or "").startswith("not_published"):
            # Instalação de repositório: o pacote não existe no npm e o check não se aplica —
            # DISABLED, não DEGRADED (um aviso que nunca fecha treina a ignorar avisos).
            add("update_available", DISABLED,
                "npm package not published; repository install — check does not apply",
                "Update by pulling the repository and running `python install.py`.")
        elif cache.get("error"):
            add("update_available", DEGRADED, f"last check failed: {str(cache['error'])[:80]}")
        elif cache.get("updateAvailable"):
            add("update_available", DEGRADED,
                f"version {cache.get('latest')} available (installed {cache.get('current')})",
                "Applying is a manual step on purpose: `gatekeeper-suite update --apply`.")
        else:
            add("update_available", OK, f"up to date ({cache.get('current')})")
    except Exception as erro:
        add("update_available", DEGRADED, f"update state unreadable ({type(erro).__name__})")

    # ── verificador de encerramento ─────────────────────────────────────────
    if _hook_registered(dados, "Stop", "stop_verifier"):
        add("stop_verifier_registered", OK, "Stop hook registered")
    else:
        add("stop_verifier_registered", DISABLED,
            "no Stop hook, so completion is never verified")

    decisao = _last_event("completion_verified")
    if decisao is None:
        add("stop_verifier_last_decision", DEGRADED, "no verdict recorded yet")
    else:
        prop = decisao.get("properties") or {}
        add("stop_verifier_last_decision", OK,
            f"last verdict {prop.get('state', '?')} at {decisao.get('timestamp', '?')}")

    return itens
