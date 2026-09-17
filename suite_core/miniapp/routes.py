"""Handlers da API da Mini App — funcoes puras `(verified, body) -> (status, corpo)`.

Separados do servidor para serem testados sem socket. Cada handler ja recebe o `initData`
verificado e o dono conferido; o que ele valida e a FORMA do pedido e o ESTADO do recurso.
Nenhum handler decide permissao, aprova plano ou responde pergunta: eles gravam no Decision
Inbox (a partir da Task 7) e o laco do hook e quem consome.
"""
from __future__ import annotations

from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_PLAN_CURRENT = ROUTE_PREFIX + "plan/current"


def plan_current(verified, body: dict) -> Tuple[int, dict]:
    from .plan_reader import PlanUnavailable, current_plan
    try:
        atual = current_plan()
    except PlanUnavailable as erro:
        return 404, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "hash": atual.revision_hash, "round": atual.round,
                 "plan": atual.plan, "state": atual.state, "plan_file_path": atual.plan_file_path}


ROUTE_CONFIG_PREFIX = ROUTE_PREFIX + "config/"
ROUTE_CONFIG_UNDO = ROUTE_PREFIX + "config/undo"
ROUTE_DAEMON_RESTART = ROUTE_PREFIX + "daemon/restart"


def _write_result_payload(resultado) -> dict:
    return {"ok": bool(resultado.ok), "key": resultado.key, "detail": str(resultado.detail)[:300],
            "needs_restart": bool(getattr(resultado, "needs_restart", False)),
            "shadowed": bool(getattr(resultado, "shadowed", False))}


def make_config_set(authorized_chat_id: str):
    """POST config/<KEY> {value, confirm?}. Mesma disciplina da tela de chat: `set_key` com
    `require_editable=True` e o dono como `chat_id`/`authorized_chat_id`; chave critica exige
    `confirm: true` (equivalente ao 'yes' do /config)."""
    def handler(verified, body: dict, key: str):
        from .. import config_registry as reg
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        setting = reg.SETTINGS.get(key)
        if setting is None:
            return 404, {"ok": False, "code": "unknown_key"}
        if not setting.remote_editable:
            return 403, {"ok": False, "code": "not_editable"}
        valor = str(body.get("value", "")).strip()
        if setting.sensitivity == "critical" and body.get("confirm") is not True:
            atual, _origem = reg.effective(key)
            return 409, {"ok": False, "code": "confirm_required", "current": reg.mask(key, atual)}
        resultado = writer.set_key(key, valor, chat_id=str(verified.user_id),
                                   authorized_chat_id=str(authorized_chat_id), require_editable=True)
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def make_config_undo(authorized_chat_id: str):
    """POST config/undo {index} — `index` na lista de `settings_writer.recent()`."""
    def handler(verified, body: dict):
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        try:
            indice = int(body.get("index", 0))
        except (TypeError, ValueError):
            return 400, {"ok": False, "code": "bad_index"}
        recentes = writer.recent(limit=20)
        if not 0 <= indice < len(recentes):
            return 404, {"ok": False, "code": "no_entry"}
        resultado = writer.undo(recentes[indice], chat_id=str(verified.user_id),
                                authorized_chat_id=str(authorized_chat_id))
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def daemon_restart(verified, body: dict):
    from governor.monitor import restart_daemon
    return 200, {"ok": True, "detail": restart_daemon()}


ROUTE_CARDS_PREFIX = ROUTE_PREFIX + "cards/"
ROUTE_CARDS_ANSWER_PREFIX = ROUTE_PREFIX + "cards-answer/"
FEEDBACK_MAX = 4000


def card_get(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    return 200, {"ok": True, "id": dados["id"], "kind": dados.get("kind"), "payload": dados.get("payload") or {},
                 "options": dados.get("options") or [], "state": dados.get("state"),
                 "pending_state_action": dados.get("pending_state_action")}


def _validate_answer(kind: str, options: list, body: dict):
    """Devolve o payload normalizado ou None quando a forma nao bate com as opcoes do card."""
    if kind == "question":
        respostas = body.get("answers")
        if not isinstance(respostas, dict) or len(respostas) != len(options):
            return None
        saida = {}
        for indice_q, opcoes in enumerate(options):
            escolha = respostas.get(str(indice_q))
            if not isinstance(escolha, list) or not escolha:
                return None
            try:
                escolhidos = sorted({int(x) for x in escolha})
            except (TypeError, ValueError):
                return None
            if any(not 0 <= i < len(opcoes) for i in escolhidos):
                return None
            saida[str(indice_q)] = escolhidos
        return {"answers": saida}
    if kind == "plan":
        valor = str(body.get("value") or "")
        feedback = str(body.get("feedback") or "")
        if valor not in options or len(feedback) > FEEDBACK_MAX:
            return None
        return {"value": valor, "feedback": feedback}
    if kind == "permission":
        decisao = str(body.get("decision") or "")
        feedback = str(body.get("feedback") or "")
        if decisao not in options or len(feedback) > FEEDBACK_MAX:
            return None
        return {"decision": decisao, "feedback": feedback}
    return None


def card_answer(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    if dados.get("state") != inbox.OPEN:
        return 409, {"ok": False, "code": "not_open"}
    carga = _validate_answer(str(dados.get("kind")), list(dados.get("options") or []), body)
    if carga is None:
        return 400, {"ok": False, "code": "bad_answer"}
    if not inbox.answer(card_id, carga, str(verified.user_id)):
        return 409, {"ok": False, "code": "not_open"}
    return 200, {"ok": True}


ROUTE_CARDS_ACTION_PREFIX = ROUTE_PREFIX + "cards-action/"
_STATE_ACTION_CODES = ("A", "U", "B", "C")


def card_action(verified, body: dict, card_id: str):
    """Fase 2 do redesign de UX: canal de estado (A/U/B/C) do card `permission` — NAO decide nada,
    so enfileira; quem aplica e o mesmo laco que ja consome a decisao (`_remote_ask_legacy`)."""
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None or dados.get("kind") != "permission":
        return 404, {"ok": False, "code": "no_card"}
    if dados.get("state") != inbox.OPEN:
        return 409, {"ok": False, "code": "not_open"}
    acao = str(body.get("action") or "")
    if acao not in _STATE_ACTION_CODES:
        return 400, {"ok": False, "code": "bad_action"}
    if not inbox.post_state_action(card_id, acao):
        return 409, {"ok": False, "code": "not_open"}
    return 200, {"ok": True}


ROUTE_PENDING = ROUTE_PREFIX + "pending"


def pending(verified, body: dict) -> Tuple[int, dict]:
    # Fase 11 do redesign de UX (Rodada 2): Home lista TODAS as decisoes pendentes, nao so a mais
    # recente -- list_open() ja devolve a lista completa, mais recente primeiro.
    from . import decision_inbox as inbox
    abertos = inbox.list_open()
    cards = [{"id": c["id"], "kind": c["kind"], "sessionId": c.get("sessionId", "")}
             for c in abertos]
    return 200, {"ok": True, "cards": cards}


ROUTE_SESSIONS = ROUTE_PREFIX + "sessions"


def sessions(verified, body: dict) -> Tuple[int, dict]:
    """Fase 11 do redesign de UX (Rodada 2): todas as execucoes com trabalho aberto, nao so a
    'melhor' entre elas (isso e o que `session_status.default_payload()` faz pro chat, que so
    precisa de uma). `ManifestStore.open_runs()` ja e a lista completa, mais recente primeiro."""
    from ..run_manifest import ManifestStore
    itens = []
    for manifesto in ManifestStore().open_runs():
        pendentes = manifesto.pending()
        corrente = next((f for f in pendentes if f.status == "running"), None)
        if corrente is not None:
            fase = f"{corrente.id}: {corrente.title}"
        elif pendentes:
            fase = f"{pendentes[0].id} ({pendentes[0].status})"
        else:
            fase = ""
        itens.append({"sessionId": manifesto.session_id, "goal": manifesto.goal,
                      "state": manifesto.state, "pendingInteraction": manifesto.pending_interaction,
                      "currentPhase": fase})
    return 200, {"ok": True, "sessions": itens}


ROUTE_DASHBOARD = ROUTE_PREFIX + "dashboard"
# Sessao "aberta" sem atualizacao ha mais de 1 dia nao entra na agregacao -- mesmo achado do
# GATE-20260906-04 (list_open() do Decision Inbox listava card zumbi por gc() nunca ter rodado;
# aqui o risco equivalente e o manifesto de um processo que ja morreu).
_FRESCOR_ATIVO_S = 24 * 3600.0


def _janela(windows, nome):
    dados = (windows or {}).get(nome) if isinstance(windows, dict) else None
    if not isinstance(dados, dict):
        return None
    return {"utilization": dados.get("utilization"), "resetsAt": dados.get("resetsAt")}


def _idade_s(iso: str, agora: float):
    if not iso:
        return None
    from datetime import datetime
    try:
        marcado = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None
    return max(0.0, agora - marcado.timestamp())


def dashboard(verified, body: dict) -> Tuple[int, dict]:
    """Rodada 5, Fase 3: agrega em uma chamada so o que a tela inicial precisa -- janelas de uso
    da CONTA (5h/semanal, real) e sessoes ativas com status/tempo/tokens/% estimado. O calculo da
    estimativa mora aqui, nao no cliente, pra nunca divergir entre telas.

    `estimatedPercent` (Rodada 5, decisao do dono): tokens da sessao dividido pela soma de tokens
    de TODAS as sessoes ativas agora, multiplicado pela utilizacao real da janela semanal -- NAO
    e exato (a API da Anthropic so devolve % da conta, nunca por sessao), por isso o campo
    `estimated: true` viaja sempre junto, nunca escondido."""
    import time as _time
    from governor.config import load_config
    from governor.state_store import GlobalPauseStateStore, PAUSED_WAITING_FOR_RESET
    from ..run_manifest import ManifestStore
    from . import session_pause, session_usage

    estado = GlobalPauseStateStore(load_config()).read()
    esperando_reset = estado.state == PAUSED_WAITING_FOR_RESET
    janela_semanal = _janela(estado.windows, "seven_day")
    utilizacao_semanal = janela_semanal.get("utilization") if janela_semanal else None

    agora = _time.time()
    ativos = []
    for manifesto in ManifestStore().open_runs():
        idade_atualizacao = _idade_s(manifesto.updated_at, agora)
        if idade_atualizacao is not None and idade_atualizacao > _FRESCOR_ATIVO_S:
            continue
        ativos.append(manifesto)

    tokens_por_sessao = {m.session_id: session_usage.tokens_for_session(m.session_id).total
                        for m in ativos}
    total_tokens_ativos = sum(tokens_por_sessao.values())

    sessoes = []
    for manifesto in ativos:
        if esperando_reset:
            status = "waiting_reset"
        elif session_pause.is_paused(manifesto.session_id):
            status = "paused"
        else:
            status = "running"
        tokens = tokens_por_sessao.get(manifesto.session_id, 0)
        pct_estimado = None
        if utilizacao_semanal is not None and total_tokens_ativos > 0:
            pct_estimado = round(tokens / total_tokens_ativos * utilizacao_semanal, 2)
        sessoes.append({
            "sessionId": manifesto.session_id, "goal": manifesto.goal, "status": status,
            "elapsedS": _idade_s(manifesto.created_at, agora), "tokens": tokens,
            "estimatedPercent": pct_estimado, "estimated": pct_estimado is not None,
        })

    return 200, {"ok": True,
                "usage": {"fiveHour": _janela(estado.windows, "five_hour"),
                         "sevenDay": janela_semanal},
                "waitingReset": esperando_reset, "sessions": sessoes}


ROUTE_SESSIONS_PAUSE_PREFIX = ROUTE_PREFIX + "sessions-pause/"
ROUTE_SESSIONS_RESUME_PREFIX = ROUTE_PREFIX + "sessions-resume/"


def _sessao_existe(session_id: str) -> bool:
    from ..run_manifest import ManifestStore
    return any(m.session_id == session_id for m in ManifestStore().open_runs())


def sessions_pause(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """Rodada 5, Fase 1: trava por sessao, aditiva a pausa global do Governor (que nao muda em
    nada aqui). So bloqueia a sessao marcada -- `governor_barrier.py` consulta essa mesma trava."""
    from . import session_pause
    if not _sessao_existe(session_id):
        return 404, {"ok": False, "code": "no_session"}
    registro = session_pause.pause(session_id, reason=str(body.get("reason") or "dono pausou pela Mini App"))
    if registro is None:
        return 400, {"ok": False, "code": "bad_session_id"}
    return 200, {"ok": True}


def sessions_resume(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    from . import session_pause
    if not _sessao_existe(session_id):
        return 404, {"ok": False, "code": "no_session"}
    registro = session_pause.resume(session_id)
    if registro is None:
        return 400, {"ok": False, "code": "bad_session_id"}
    return 200, {"ok": True}


def register_all(server, *, authorized_chat_id: str) -> None:
    """Registra todas as rotas deste pacote no servidor. Cresce por fase; a ordem nao importa."""
    server.add_route("GET", ROUTE_PLAN_CURRENT, plan_current)
    server.add_route("POST", ROUTE_CONFIG_UNDO, make_config_undo(authorized_chat_id))
    server.add_prefix_route("POST", ROUTE_CONFIG_PREFIX, make_config_set(authorized_chat_id))
    server.add_route("POST", ROUTE_DAEMON_RESTART, daemon_restart)
    server.add_prefix_route("GET", ROUTE_CARDS_PREFIX, card_get)
    server.add_prefix_route("POST", ROUTE_CARDS_ANSWER_PREFIX, card_answer)
    server.add_prefix_route("POST", ROUTE_CARDS_ACTION_PREFIX, card_action)
    server.add_route("GET", ROUTE_PENDING, pending)
    server.add_route("GET", ROUTE_SESSIONS, sessions)
    server.add_route("GET", ROUTE_DASHBOARD, dashboard)
    server.add_prefix_route("POST", ROUTE_SESSIONS_PAUSE_PREFIX, sessions_pause)
    server.add_prefix_route("POST", ROUTE_SESSIONS_RESUME_PREFIX, sessions_resume)
