"""Handlers da API da Mini App — funcoes puras `(verified, body) -> (status, corpo)`.

Separados do servidor para serem testados sem socket. Cada handler ja recebe o `initData`
verificado e o dono conferido; o que ele valida e a FORMA do pedido e o ESTADO do recurso.
Nenhum handler decide permissao, aprova plano ou responde pergunta: eles gravam no Decision
Inbox (a partir da Task 7) e o laco do hook e quem consome.
"""
from __future__ import annotations

import re
from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_PLAN_CURRENT = ROUTE_PREFIX + "plan/current"


def plan_current(verified, body: dict, session_id: str = "") -> Tuple[int, dict]:
    from .plan_reader import PlanUnavailable, current_plan
    try:
        atual = current_plan(session_id=session_id)
    except PlanUnavailable as erro:
        return 404, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "hash": atual.revision_hash, "round": atual.round,
                 "plan": atual.plan, "state": atual.state, "plan_file_path": atual.plan_file_path,
                 # Este PC sabe comparar versoes. Quem aplica a edicao e o hook que espera, e ele diz
                 # isso no proprio card (`payload.edits`).
                 "editable": True}


def plan_changes(verified, body: dict, session_id: str = "") -> Tuple[int, dict]:
    """O que mudou no plano aberto desta sessao desde a versao anterior."""
    from plan_review import texts
    from .plan_reader import PlanUnavailable, current_plan
    try:
        mudancas = texts.changes(session_id, current_plan(session_id=session_id).revision_hash)
    except PlanUnavailable as erro:
        return 404, {"ok": False, "code": erro.code}
    return (200, {"ok": True, **mudancas}) if mudancas else (404, {"ok": False, "code": "no_previous"})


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
PLAN_FEEDBACK_MAX = 12000  # leva as anotacoes exportadas; o mesmo teto em miniapp/web/screens_plan.js


def _projeto(dados: dict) -> str:
    """Pasta da sessao que pediu: com varias abertas, e o que evita aprovar no lugar errado."""
    guardado = str((dados.get("payload") or {}).get("project") or "")
    if guardado:
        return guardado
    from .. import session_registry
    try:
        viva = session_registry.find(str(dados.get("session_id") or ""))
    except Exception:
        return ""  # sem o nome, o card ainda precisa abrir para ser decidido
    return re.split(r"[\\/]", viva.cwd.rstrip("/\\"))[-1] if viva else ""


def card_get(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    return 200, {"ok": True, "id": dados["id"], "kind": dados.get("kind"), "payload": dados.get("payload") or {},
                 "options": dados.get("options") or [], "state": "expired" if inbox.expired(dados) else dados.get("state"),
                 "pending_state_action": dados.get("pending_state_action"),
                 "deadline": inbox.deadline(dados), "ts": float(dados.get("ts") or 0.0),
                 "project": _projeto(dados),
                 "sessionId": str(dados.get("session_id") or "")}


QUESTION_TEXT_MAX = 2000


def _texto_livre(valor) -> "str | None":
    """Texto do "Outro"/nota: string, sem controles (menos quebra de linha/tab), com teto."""
    if valor is None:
        return ""
    if not isinstance(valor, str) or len(valor) > QUESTION_TEXT_MAX:
        return None
    limpo = "".join(c for c in valor if c in "\n\t" or ord(c) >= 32)
    return limpo.strip()


def _validate_question(options: list, respostas: dict):
    """Rodada 11: cada pergunta aceita a lista antiga de indices OU
    `{options: [...], other: "texto", notes: "texto"}`. "Outro" sozinho vale como resposta."""
    if not isinstance(respostas, dict) or len(respostas) != len(options):
        return None
    saida, outros, notas = {}, {}, {}
    for indice_q, opcoes in enumerate(options):
        escolha = respostas.get(str(indice_q))
        outro = nota = ""
        if isinstance(escolha, dict):
            outro, nota = _texto_livre(escolha.get("other")), _texto_livre(escolha.get("notes"))
            if outro is None or nota is None:
                return None
            escolha = escolha.get("options") or []
        if not isinstance(escolha, list) or (not escolha and not outro):
            return None
        try:
            escolhidos = sorted({int(x) for x in escolha})
        except (TypeError, ValueError):
            return None
        if any(not 0 <= i < len(opcoes) for i in escolhidos):
            return None
        saida[str(indice_q)] = escolhidos
        if outro:
            outros[str(indice_q)] = outro
        if nota:
            notas[str(indice_q)] = nota
    resultado = {"answers": saida}
    if outros:
        resultado["other"] = outros
    if notas:
        resultado["notes"] = notas
    return resultado


def _validate_answer(kind: str, options: list, body: dict, payload=None):
    """Devolve o payload normalizado ou None quando a forma nao bate com as opcoes do card."""
    if kind == "question":
        return _validate_question(options, body.get("answers"))
    if kind == "plan":
        valor = str(body.get("value") or "")
        feedback = str(body.get("feedback") or "")
        if valor not in options or len(feedback) > PLAN_FEEDBACK_MAX:
            return None
        from plan_review.edits import parse_edits
        trechos = parse_edits(body.get("edits"))
        if trechos is None or (trechos and valor != "execute"):
            return None
        if valor == "execute" and (trechos or feedback) and (payload or {}).get("edits") is not True:
            return None  # quem espera este card executaria o original e perderia a alteracao
        return {"value": valor, "feedback": feedback,
                "edits": [{"from": i, "to": f, "text": t} for i, f, t in trechos]}
    if kind == "permission":
        decisao = str(body.get("decision") or "")
        feedback = str(body.get("feedback") or "")
        if decisao not in options or len(feedback) > FEEDBACK_MAX:
            return None
        return {"decision": decisao, "feedback": feedback}
    return None


def _receipt(recibos: list) -> dict:
    return {"receipt": {"nonce": recibos[0]["nonce"], "ts": recibos[0]["ts"]}} if recibos else {}


def card_answer(verified, body: dict, card_id: str):
    from . import decision_inbox as inbox
    dados = inbox.read(card_id)
    if dados is None:
        return 404, {"ok": False, "code": "no_card"}
    if dados.get("state") != inbox.OPEN:
        return 409, {"ok": False, "code": "not_open"}
    if inbox.expired(dados):
        return 409, {"ok": False, "code": "expired"}
    if dados.get("kind") == "session_stopped":
        from .. import stopped_card
        recibos: list = []
        ok, codigo = stopped_card.resolve(card_id, str(body.get("value") or ""), text=body.get("text") or "",
                                          actor=str(verified.user_id), on_sent=recibos.append)
        return (200 if ok else {"bad_answer": 400, "no_key": 503}.get(codigo, 409)), \
            {"ok": ok, "code": codigo, **_receipt(recibos)}
    if dados.get("kind") == "policy":
        from .. import policy_consent
        ok, codigo = policy_consent.resolve_card(card_id, str(body.get("value") or ""))
        return (200 if ok else {"bad_answer": 400, "write_failed": 503}.get(codigo, 409)), {"ok": ok, "code": codigo}
    carga = _validate_answer(str(dados.get("kind")), list(dados.get("options") or []), body,
                             dados.get("payload"))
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
    from ..stopped_card import answerable
    abertos = answerable(inbox.list_open())
    campos = ("id", "kind", "sessionId", "label", "ts", "deadline", "tool", "tier", "detail")
    cards = [{campo: c[campo] for campo in campos} for c in abertos]
    from .. import suggestions
    return 200, {"ok": True, "cards": cards + suggestions.cards()}


ROUTE_SUGGESTIONS_PREFIX = ROUTE_PREFIX + "suggestions/"


def suggestion_decide(verified, body: dict, session_id: str):
    """POST suggestions/<sessão>: `{"id", "value": run|defer|reject}`. Executar manda à sessão."""
    from .. import suggestions
    recibos: list = []
    ok, codigo = suggestions.resolve(session_id, [str(body.get("id") or "")], str(body.get("value") or ""),
                                     actor=str(verified.user_id), on_sent=recibos.append)
    return (200 if ok else {"bad_answer": 400, "no_key": 503, "write_failed": 503}.get(codigo, 409)), \
        {"ok": ok, "code": codigo, **_receipt(recibos)}


ROUTE_SESSIONS = ROUTE_PREFIX + "sessions"


def _fase_corrente(manifesto) -> str:
    pendentes = manifesto.pending()
    corrente = next((f for f in pendentes if f.status == "running"), None)
    if corrente is not None:
        return f"{corrente.id}: {corrente.title}"
    if pendentes:
        return f"{pendentes[0].id} ({pendentes[0].status})"
    return ""


def _manifestos_por_sessao() -> dict:
    from ..run_manifest import ManifestStore
    return {m.session_id: m for m in ManifestStore().open_runs()}


def _pendentes_por_sessao() -> dict:
    from . import decision_inbox
    contagem: dict = {}
    for card in decision_inbox.list_open():
        if card.get("kind") in ("session_stopped", "policy"):
            continue  # nada na sessao espera: ela ja parou (o desfecho diz isso) ou segue sem o aval
        sid = card.get("sessionId") or ""
        contagem[sid] = contagem.get(sid, 0) + 1
    return contagem


def _atividade(viva, pendentes_por_sessao: dict) -> str:
    """`waiting` (pedido aberto esperando o dono), `busy` (turno em andamento) ou `idle`.

    Diferente de pausar/continuar: isto e o que a sessao esta fazendo, nao o que o dono mandou."""
    if pendentes_por_sessao.get(viva.session_id):
        return "waiting"
    if viva.status in ("busy", "idle"):
        return viva.status
    return ""


def sessions(verified, body: dict) -> Tuple[int, dict]:
    """Sessoes abertas agora (Rodada 10): registro de processos vivos do Claude Code, nao
    manifestos. O manifesto, quando existe, so acrescenta objetivo e fase."""
    from .. import session_registry
    manifestos = _manifestos_por_sessao()
    pendentes = _pendentes_por_sessao()
    itens = []
    for viva in session_registry.live_sessions():
        manifesto = manifestos.get(viva.session_id)
        itens.append({"sessionId": viva.session_id, "name": viva.name, "cwd": viva.cwd,
                      "activity": _atividade(viva, pendentes),
                      "goal": manifesto.goal if manifesto else "",
                      "state": manifesto.state if manifesto else "",
                      "pendingInteraction": manifesto.pending_interaction if manifesto else "",
                      "currentPhase": _fase_corrente(manifesto) if manifesto else ""})
    return 200, {"ok": True, "sessions": itens}


ROUTE_DASHBOARD = ROUTE_PREFIX + "dashboard"


def _janela(windows, nome):
    dados = (windows or {}).get(nome) if isinstance(windows, dict) else None
    if not isinstance(dados, dict):
        return None
    return {"utilization": dados.get("utilization"), "resetsAt": dados.get("resetsAt")}


def _desfecho(session_id: str, atividade: str) -> dict:
    """Como terminou o ultimo turno de uma sessao parada; sem veredito, nunca "concluida"."""
    from .. import session_outcome as so
    if atividade != "idle":
        return {"outcome": "", "outcomeReason": "", "outcomePending": []}
    dados = so.load(session_id)
    fim = dados.get("outcome")
    if fim in (None, so.WORKING):
        return {"outcome": so.UNVERIFIED, "outcomeReason": "", "outcomePending": []}
    return {"outcome": fim, "outcomeReason": str(dados.get("reason") or ""),
            "outcomePending": list(dados.get("pending") or [])}


def _extras_por_sessao(vivas) -> dict:
    """Rodada 10: o que o card de cada sessao mostra (autonomo/piso, live, links) numa chamada
    so, em vez de uma requisicao por card a cada polling."""
    from .. import link_context, live_mirror, session_links
    from .routes_sessions import auto_state
    links = [l for l in session_links.all_links() if l.get("active")]
    saida = {}
    for viva in vivas:
        try:
            auto = auto_state(viva.session_id, viva.cwd)
        except Exception:
            auto = None
        try:
            live = live_mirror.session_enabled(viva.session_id)
        except Exception:
            live = False
        meus = [link_context.view(l) for l in links
                if viva.session_id in session_links.sessions_of(l)]
        saida[viva.session_id] = {"auto": auto, "live": live, "links": meus}
    return saida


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
    from .. import session_registry
    from . import session_pause, session_usage

    estado = GlobalPauseStateStore(load_config()).read()
    esperando_reset = estado.is_paused() and estado.state == PAUSED_WAITING_FOR_RESET
    # Desligado, ninguem mede o uso: o ultimo numero gravado seria apresentado como atual.
    janelas = estado.windows if estado.enforced else None
    janela_semanal = _janela(janelas, "seven_day")
    utilizacao_semanal = janela_semanal.get("utilization") if janela_semanal else None

    agora = _time.time()
    # Rodada 10: so o que esta aberto AGORA (processo vivo do Claude Code). Antes era o manifesto
    # com fase aberta, que sobrevive ao terminal fechado: a sessao morta ficava na home.
    vivas = session_registry.live_sessions()
    manifestos = _manifestos_por_sessao()
    pendentes = _pendentes_por_sessao()

    tokens_por_sessao = {v.session_id: session_usage.tokens_for_session(v.session_id).total
                        for v in vivas}
    extras = _extras_por_sessao(vivas)
    total_tokens_ativos = sum(tokens_por_sessao.values())

    sessoes = []
    for viva in vivas:
        manifesto = manifestos.get(viva.session_id)
        if esperando_reset:
            status = "waiting_reset"
        elif session_pause.is_paused(viva.session_id):
            status = "paused"
        else:
            status = "running"
        tokens = tokens_por_sessao.get(viva.session_id, 0)
        pct_estimado = None
        if utilizacao_semanal is not None and total_tokens_ativos > 0:
            pct_estimado = round(tokens / total_tokens_ativos * utilizacao_semanal, 2)
        inicio = viva.started_at_ms / 1000.0 if viva.started_at_ms else None
        atividade = _atividade(viva, pendentes)
        sessoes.append({
            "sessionId": viva.session_id, "name": viva.name, "cwd": viva.cwd,
            "goal": manifesto.goal if manifesto else "",
            "currentPhase": _fase_corrente(manifesto) if manifesto else "",
            "status": status, "activity": atividade, **_desfecho(viva.session_id, atividade),
            "pending": pendentes.get(viva.session_id, 0),
            "elapsedS": max(0.0, agora - inicio) if inicio else None, "tokens": tokens,
            "estimatedPercent": pct_estimado, "estimated": pct_estimado is not None,
            **extras.get(viva.session_id, {}),
        })

    return 200, {"ok": True,
                "usage": {"fiveHour": _janela(janelas, "five_hour"),
                         "sevenDay": janela_semanal},
                "governorEnabled": estado.enforced,
                "waitingReset": esperando_reset, "sessions": sessoes}


ROUTE_SESSIONS_PAUSE_PREFIX = ROUTE_PREFIX + "sessions-pause/"
ROUTE_SESSIONS_RESUME_PREFIX = ROUTE_PREFIX + "sessions-resume/"


def _sessao_existe(session_id: str) -> bool:
    from .. import session_registry
    return session_registry.find(session_id) is not None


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
    encerrado = session_pause.stopped_turn(session_id)  # lido ANTES: resume() regrava o arquivo
    registro = session_pause.resume(session_id)
    if registro is None:
        return 400, {"ok": False, "code": "bad_session_id"}
    return 200, {"ok": True, "continued": encerrado and _continuar_sessao(session_id)}


def _continuar_sessao(session_id: str) -> bool:
    """GATE-20261104-01: a barreira encerrou o turno no teto da pausa. Retomar manda "continue"
    pelo inbox assinado (o mod entrega por `$.prompt.submit`) — so com a sessao ociosa, para
    nunca atropelar um turno em andamento."""
    from .. import session_inbox, session_registry
    viva = session_registry.find(session_id)
    if viva is None or viva.status != "idle":
        return False
    try:
        session_inbox.post(session_id, "play", "continue")
    except Exception:
        return False
    return True


def register_all(server, *, authorized_chat_id: str) -> None:
    """Registra todas as rotas deste pacote no servidor. Cresce por fase; a ordem nao importa."""
    server.add_route("GET", ROUTE_PLAN_CURRENT, plan_current)
    # Rodada 10: plano da sessao do card, nao o mais recente de todas.
    server.add_prefix_route("GET", ROUTE_PREFIX + "plan/session/", plan_current)
    server.add_prefix_route("GET", ROUTE_PREFIX + "plan/changes/", plan_changes)
    server.add_route("POST", ROUTE_CONFIG_UNDO, make_config_undo(authorized_chat_id))
    server.add_prefix_route("POST", ROUTE_CONFIG_PREFIX, make_config_set(authorized_chat_id))
    server.add_route("POST", ROUTE_DAEMON_RESTART, daemon_restart)
    server.add_prefix_route("GET", ROUTE_CARDS_PREFIX, card_get)
    server.add_prefix_route("POST", ROUTE_CARDS_ANSWER_PREFIX, card_answer)
    server.add_prefix_route("POST", ROUTE_CARDS_ACTION_PREFIX, card_action)
    server.add_route("GET", ROUTE_PENDING, pending)
    server.add_prefix_route("POST", ROUTE_SUGGESTIONS_PREFIX, suggestion_decide)
    server.add_route("GET", ROUTE_SESSIONS, sessions)
    server.add_route("GET", ROUTE_DASHBOARD, dashboard)
    server.add_prefix_route("POST", ROUTE_SESSIONS_PAUSE_PREFIX, sessions_pause)
    server.add_prefix_route("POST", ROUTE_SESSIONS_RESUME_PREFIX, sessions_resume)
