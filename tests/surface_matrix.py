"""Função x superfície: onde cada coisa do Gatekeeper pode ser feita (GATE-20261223-03).

`cli` é o comando no terminal, `chat` é o `gk` digitado na conversa do Claude Code, `bot` é o chat do
Telegram e `app` são as rotas da Mini App. `why` explica cada superfície ausente. O teste
`tests/test_surface_parity.py` falha quando aparece comando ou rota fora desta tabela.
"""
from __future__ import annotations

from typing import NamedTuple, Tuple

SURFACES = ("cli", "chat", "bot", "app")


class Feature(NamedTuple):
    name: str
    cli: Tuple[str, ...] = ()
    chat: Tuple[str, ...] = ()
    bot: Tuple[str, ...] = ()
    app: Tuple[str, ...] = ()
    why: str = ""


_PC = "manutenção da instalação: exige estar no computador"
_CHAT = "o chat do Claude Code só cuida da própria sessão"

FEATURES = (
    Feature("Responder permissão, pergunta e plano", bot=("botões do pedido",),
            app=("cards/", "cards-answer/", "cards-action/", "pending", "plan/current", "plan/session/", "plan/changes/"),
            why="no terminal quem pergunta é o próprio Claude Code"),
    Feature("Decidir sugestões", bot=("botões do pedido",), app=("suggestions/",),
            why="no terminal basta pedir à sessão"),
    Feature("Ver sessões abertas", ("sessions",), ("status",), ("sessions", "status"), ("sessions", "dashboard")),
    Feature("Pausar e retomar sessão", ("sessions",), (), ("sessions",), ("sessions-pause/", "sessions-resume/"),
            "chat: sessão pausada não lê o que é digitado; no terminal do Claude Code, Esc interrompe"),
    Feature("Encerrar sessão", app=("sessions-close/",),
            why="cli e chat: `/exit` na sessão ou `claude stop`; bot: um toque errado encerraria trabalho, então fica "
                "na Mini App, que pede confirmação"),
    Feature("Trocar o modo", ("sessions",), ("auto", "floor"), ("mode",), ("sessions-auto/",)),
    Feature("Dar e retirar o aval da política do projeto", chat=("policy",), bot=("botões do pedido",),
            app=("sessions-policy/", "cards-answer/"),
            why="cli: o agente também poderia executar o comando e dar o aval no lugar do dono"),
    Feature("Espelho do terminal (live)", ("sessions",), ("live",), (), ("live/", "live-toggle/"),
            "bot: o espelho já é uma mensagem no bot; ligar e desligar fica na Mini App"),
    Feature("Mandar pedido a uma sessão", app=("sessions-prompt/",),
            why="cli e chat: basta digitar na sessão; bot: texto livre só na Mini App, por decisão do dono"),
    Feature("Abrir sessão nova, histórico e retomada",
            app=("sessions-new", "sessions-new-dirs", "sessions-history/", "sessions-reopen/"),
            why="cli e chat: `claude` e `claude --resume` já fazem isso; bot: precisa de lista longa e texto"),
    Feature("Vincular sessões e definir papéis", ("link",), (), (),
            ("links", "links-invite", "links-accept", "links-close/", "links-roles/"),
            "chat: a sessão propõe papéis, só o dono define; bot: exige escolher duas sessões e papéis"),
    Feature("Status da suíte e do uso", ("status", "metrics"), ("status",), ("status",),
            ("status", "overview", "diagnostics", "whoami", "changes")),
    Feature("Configurar", ("configure",), (), ("config",), ("config", "config/", "config/undo", "providers/"),
            "chat: a configuração vale para a instalação inteira, não para a sessão"),
    Feature("Ligar e desligar o governor", ("governor",), (), ("config",), ("config/", "daemon/restart"), _CHAT),
    Feature("Backends de LLM", ("providers",), (), ("config",), ("config/", "providers/"), _CHAT),
    Feature("Decisões tomadas e motivo", ("decisions", "explain"), (), (), ("overview", "decisions"),
            _CHAT + "; bot: lista longa, melhor na tela Status"),
    Feature("Dizer que uma decisão errou e comparar modelos", ("eval",), (), (), ("decisions-mark/",),
            _CHAT + "; bot: a lista fica na tela Status; comparar modelos gasta cota e roda no computador"),
    Feature("Lembrar uma permissão neste projeto", ("rules",), (), (), ("decisions-allow/", "rules-revoke/"),
            _CHAT + "; bot: a lista fica na tela Status"),
    Feature("Desligar a suíte inteira", ("disable", "enable"), why="fora do celular de propósito: tira toda a proteção"),
    Feature("Diagnóstico e reparo", ("doctor", "repair", "rollback", "migrate", "update", "logs", "support-bundle"), why=_PC),
    Feature("Segredos", ("secrets",), why="fora do celular de propósito: valor secreto não passa pelo Telegram"),
    Feature("Processos do Telegram", ("broker", "miniapp", "remote", "telegram"), why=_PC + "; parar por ali cortaria o próprio canal"),
    Feature("Perfis e política por projeto", ("profile", "policy", "notifications"), why=_PC),
    Feature("Fases e retomada após limite", ("manifest", "recovery"),
            why="uso interno do verificador; o resultado aparece na tela inicial e no Histórico"),
    Feature("Ajuda", ("--help",), ("help",), (), (), "bot: o menu do Telegram já lista os comandos; app: cada tela explica a si"),
)


def used(surface: str) -> set:
    return {item for f in FEATURES for item in getattr(f, surface)}
