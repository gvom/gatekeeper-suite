"""Sugestões fora do escopo no Telegram: uma mensagem, e a decisão é sua.

O verificador encontra melhorias enquanto trabalha e **não** as executa. Elas ficam no manifesto,
agrupadas por tema e vinculadas à execução que as achou, e esta tela é o único caminho para
autorizar qualquer uma delas.

Três propriedades são deliberadas:

  * **aprovar é o único verbo que autoriza.** Adiar e rejeitar registram a decisão sem marcar
    `authorised`, e nada no teclado consegue marcar essa flag de outro jeito;
  * **a tela age só sobre a execução que ela publicou.** O `callback_data` não carrega o
    identificador da execução — ele carrega o nonce, e o estado persistido diz qual execução é.
    Um clique tardio numa mensagem anterior falha no nonce antes de qualquer coisa acontecer, e
    é por isso que não existe caminho para um callback de uma execução decidir sugestão de outra;
  * **encerrar não decide.** A execução autorizada já fechou como concluída; a sugestão continua
    aguardando você, e o silêncio não a transforma em recusa nem em aprovação.

Mesma mecânica de `config_ui`: uma mensagem editada no lugar, nonce novo por publicação, e o
orçamento de 64 bytes do `callback_data` ditando o formato `s:<nonce>:<verbo>:<arg>`.
"""
from __future__ import annotations

import hashlib
import html
import secrets
import time
from typing import Callable, List, Optional, Tuple

from suite_core import quiet_digest, suggestions
from suite_core.notifications import HOLD, SUGGESTIONS_EVENT, NotificationPreferenceStore
from suite_core.paths import atomic_write_json, load_json, suite_dir
from suite_core.run_manifest import ManifestStore, RunManifest, Suggestion

SESSION_TTL = 24 * 3600.0
STATE_NAME = "suggestion-ui.json"
TELEGRAM_LIMIT = 4096
PAGE_SIZE = 6

_T = {
    "pt": {
        "head": "💡 Sugestões fora do escopo",
        "intro": "Encontrei isto durante o trabalho e não executei. Você decide.",
        "run": "Execução", "why": "Motivo", "impact": "Impacto", "risk": "Risco",
        "priority": "Prioridade", "effort": "Esforço", "group": "Tema",
        "run_one": "▶ Executar", "run_selected": "▶ Executar selecionadas",
        "defer": "⏳ Adiar", "reject": "✕ Rejeitar", "detail": "🔍 Detalhar",
        "close": "✔ Encerrar sem executar", "back": "◀ Voltar", "page": "Página",
        "closed": "💡 Sugestões encerradas. Elas continuam aguardando sua decisão.",
        "expired": "tela expirada — as sugestões continuam no manifesto",
        "invalid": "opção inválida", "nothing": "nenhuma sugestão selecionada",
        "approved": "autorizada", "deferred": "adiada", "rejected": "recusada",
        "truncated": "… (lista truncada)", "none": "não informado",
    },
    "en": {
        "head": "💡 Out-of-scope suggestions",
        "intro": "I found these while working and did not run them. Your call.",
        "run": "Run", "why": "Why", "impact": "Impact", "risk": "Risk",
        "priority": "Priority", "effort": "Effort", "group": "Theme",
        "run_one": "▶ Run", "run_selected": "▶ Run selected",
        "defer": "⏳ Defer", "reject": "✕ Reject", "detail": "🔍 Details",
        "close": "✔ Close without running", "back": "◀ Back", "page": "Page",
        "closed": "💡 Suggestions closed. They are still awaiting your decision.",
        "expired": "screen expired — the suggestions are still in the manifest",
        "invalid": "invalid option", "nothing": "no suggestion selected",
        "approved": "authorised", "deferred": "deferred", "rejected": "rejected",
        "truncated": "… (list truncated)", "none": "not stated",
    },
}
SEP = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"


def _state_path():
    return suite_dir() / STATE_NAME


def _language() -> str:
    try:
        from suite_core.config_registry import effective
        valor, _ = effective("GATEKEEPER_UI_LANGUAGE")
        return valor if valor in ("pt", "en") else "en"
    except Exception:
        return "en"


def _t(chave: str, lang: str) -> str:
    return _T.get(lang, _T["pt"]).get(chave, _T["pt"].get(chave, chave))


def pending_key(pendentes: List[Suggestion]) -> str:
    """Chave de idempotência do aviso: o CONJUNTO pendente, não a execução.

    O `Stop` dispara a cada turno, então prender ao estado republicaria a mesma lista sem fim.
    Prender ao conjunto faz uma sugestão nova reabrir a tela e a mesma lista ficar quieta.
    """
    marca = hashlib.sha256("|".join(sorted(s.id for s in pendentes)).encode()).hexdigest()[:10]
    return f"SUGGESTIONS:{marca}"


def _short(texto: str, limite: int) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"


def _html(texto: str, limite: int) -> str:
    return html.escape(_short(texto, limite), quote=False)


class SuggestionSession:
    """Estado da tela, persistido para sobreviver a um reinício do daemon.

    Uma tela por execução: com um registro só, publicar as sugestões de uma sessão fazia os botões
    da mensagem de outra responderem "tela expirada".
    """

    def __init__(self, chat_id: str, transport: Callable, *,
                 clock: Callable[[], float] = time.time,
                 store: Optional[ManifestStore] = None):
        self.chat_id = str(chat_id)
        self._tg = transport
        self._clock = clock
        self._store = store or ManifestStore()
        self.nonce = ""
        self.message_id: Optional[int] = None
        self.session_id = ""
        self.view = "list"
        self.page = 0
        self.focus = 0
        self.selected: List[str] = []
        self._load()

    # ── persistência ─────────────────────────────────────────────────────────
    def _screens(self) -> dict:
        """Telas vivas, por execução."""
        dados = load_json(_state_path(), {})
        dados = dados if isinstance(dados, dict) else {}
        telas = dados.get("screens")
        if not isinstance(telas, dict):  # formato antigo: uma tela só, na raiz
            telas = {str(dados.get("sessionId") or ""): dados}
        return {sid: t for sid, t in telas.items() if isinstance(t, dict) and t.get("nonce")
                and self._clock() - float(t.get("ts") or 0) <= SESSION_TTL}

    def _load(self, nonce: str = "") -> None:
        """A tela do clique; sem `nonce`, a última publicada."""
        telas = [t for t in self._screens().values() if not nonce or t["nonce"] == nonce]
        if not telas:
            return
        dados = max(telas, key=lambda t: float(t.get("ts") or 0))
        self.nonce = str(dados.get("nonce") or "")
        self.message_id = dados.get("messageId")
        self.session_id = str(dados.get("sessionId") or "")
        self.view = str(dados.get("view") or "list")
        self.page = int(dados.get("page") or 0)
        self.focus = int(dados.get("focus") or 0)
        self.selected = [str(x) for x in (dados.get("selected") or [])]

    def _save(self) -> None:
        try:
            atomic_write_json(_state_path(), {"screens": {**self._screens(), self.session_id: {
                "nonce": self.nonce, "messageId": self.message_id,
                "sessionId": self.session_id, "view": self.view, "page": self.page,
                "focus": self.focus, "selected": self.selected,
                "chatId": self.chat_id, "ts": self._clock(),
            }}}, mode=0o600)
        except Exception:
            pass

    # ── publicação ───────────────────────────────────────────────────────────
    def publish(self, manifest: Optional[RunManifest]) -> bool:
        """Publica as sugestões pendentes. Devolve se algo foi enviado.

        A reivindicação vem antes do envio e é devolvida quando o envio falha — sem isso um
        `sendMessage` perdido calaria as sugestões daquela execução para sempre.
        """
        if manifest is None:
            return False
        pendentes = manifest.pending_suggestions()
        if not pendentes:
            return False
        if self._held(manifest.session_id, len(pendentes)):
            return False
        chave = pending_key(pendentes)
        if not self._store.claim_notification(manifest.session_id, chave):
            return False

        self.nonce = secrets.token_hex(4)
        self.session_id = manifest.session_id
        self.view, self.page, self.focus, self.selected = "list", 0, 0, []
        texto, teclado = self._render(manifest)
        try:
            resposta = self._tg("sendMessage", {
                "chat_id": self.chat_id, "text": texto, "parse_mode": "HTML",
                "reply_markup": teclado, "disable_web_page_preview": True,
            }, 20)
        except Exception:
            self._store.release_notification(manifest.session_id, chave)
            return False
        resultado = resposta.get("result") if isinstance(resposta, dict) else None
        if not isinstance(resultado, dict):
            self._store.release_notification(manifest.session_id, chave)
            return False
        self.message_id = resultado.get("message_id")
        self._save()
        return True

    @staticmethod
    def _held(session_id: str, quantas: int) -> bool:
        """No silêncio a tela fica para o resumo; a reivindicação não é gasta."""
        entrega = NotificationPreferenceStore().load().delivery(SUGGESTIONS_EVENT)
        return entrega == HOLD and quiet_digest.add(SUGGESTIONS_EVENT, str(quantas), session_id)

    # ── callbacks ────────────────────────────────────────────────────────────
    def handle_callback(self, query: dict) -> None:
        remetente = str(((query or {}).get("from") or {}).get("id") or "")
        dado = str((query or {}).get("data") or "")
        if remetente != self.chat_id:
            # Nem responder: um remetente nao autorizado nao recebe sinal de que a tela existe.
            return
        lang = _language()
        partes = dado.split(":")
        if len(partes) < 3 or partes[0] != "s":
            return self._answer(query, _t("invalid", lang))
        if partes[1] != self.nonce:
            self._load(partes[1])
        if not self.nonce or partes[1] != self.nonce:
            # Clique numa tela anterior. Recusar aqui é o que impede um callback antigo de
            # autorizar sugestão de uma execução que não é a desta tela.
            return self._answer(query, _t("expired", lang))

        manifesto = self._store.load(self.session_id)
        if manifesto is None:
            return self._answer(query, _t("expired", lang))
        verbo, argumentos = partes[2], partes[3:]
        try:
            aviso = self._dispatch(manifesto, verbo, argumentos, lang)
        except Exception as erro:
            aviso = f"erro: {type(erro).__name__}"
        self._answer(query, aviso or "ok")
        if verbo == "close":
            self.nonce = ""
            self._save()
            self._replace(_t("closed", lang), {"inline_keyboard": []})
            return
        self._save()
        atualizado = self._store.load(self.session_id)
        if atualizado is not None and atualizado.pending_suggestions():
            texto, teclado = self._render(atualizado)
            self._replace(texto, teclado)
        else:
            self.nonce = ""
            self._save()
            self._replace(_t("closed", lang), {"inline_keyboard": []})

    def _dispatch(self, manifest: RunManifest, verbo: str, argumentos: List[str],
                  lang: str) -> str:
        pendentes = manifest.pending_suggestions()

        # Pelo id, nunca pela posição: uma decisão na Mini App desloca a lista desta mensagem.
        def alvo(identificador: str) -> Optional[Suggestion]:
            return next((s for s in pendentes if s.id == identificador), None)

        def decide(ids: List[str], valor: str, feito: str) -> str:
            ok, codigo = suggestions.resolve(manifest.session_id, ids, valor, actor=self.chat_id,
                                             store=self._store)
            if not ok:
                return suggestions.failure_text(codigo)
            self.selected = [x for x in self.selected if x not in ids]
            self.view = "list"
            return feito

        if verbo == "page":
            self.page = max(0, int(argumentos[0])) if argumentos else 0
            self.view = "list"
            return "ok"
        if verbo == "back":
            self.view = "list"
            return "ok"
        if verbo == "pick":
            escolhida = alvo(argumentos[0]) if argumentos else None
            if escolhida is None:
                return _t("invalid", lang)
            if escolhida.id in self.selected:
                self.selected.remove(escolhida.id)
            else:
                self.selected.append(escolhida.id)
            return "ok"
        if verbo == "det":
            escolhida = alvo(argumentos[0]) if argumentos else None
            if escolhida is None:
                return _t("invalid", lang)
            self.view, self.focus = "detail", pendentes.index(escolhida)
            return "ok"
        if verbo in ("ok", "defer", "rej"):
            escolhida = alvo(argumentos[0]) if argumentos else None
            if escolhida is None:
                return _t("invalid", lang)
            valor = {"ok": "run", "defer": "defer", "rej": "reject"}[verbo]
            return decide([escolhida.id], valor, _t(suggestions.DECISIONS[valor], lang))
        if verbo == "okall":
            marcadas = [s for s in pendentes if s.id in self.selected]
            if not marcadas:
                return _t("nothing", lang)
            return decide([s.id for s in marcadas], "run", f"{len(marcadas)} {_t('approved', lang)}")
        if verbo == "close":
            return "ok"
        return _t("invalid", lang)

    # ── desenho ──────────────────────────────────────────────────────────────
    def _render(self, manifest: RunManifest) -> Tuple[str, dict]:
        lang = _language()
        pendentes = manifest.pending_suggestions()
        if self.view == "detail" and 0 <= self.focus < len(pendentes):
            return self._render_detail(manifest, pendentes[self.focus], lang)
        return self._render_list(manifest, pendentes, lang)

    def _render_list(self, manifest: RunManifest, pendentes: List[Suggestion],
                     lang: str) -> Tuple[str, dict]:
        paginas = max(1, (len(pendentes) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, paginas - 1)
        inicio = self.page * PAGE_SIZE
        fatia = pendentes[inicio:inicio + PAGE_SIZE]

        linhas = [f"<b>{_t('head', lang)}</b>", _t("intro", lang), ""]
        if manifest.goal:
            linhas.append(f"<i>{_t('run', lang)}: {_html(manifest.goal, 80)}</i>")
        linhas.append(SEP)
        tema_atual = None
        for posicao, sugestao in enumerate(fatia, start=inicio):
            if sugestao.group and sugestao.group != tema_atual:
                tema_atual = sugestao.group
                linhas.append(f"\n<b>{_t('group', lang)}: {_html(tema_atual, 40)}</b>")
            marca = "☑" if sugestao.id in self.selected else "☐"
            linhas.append(f"{marca} <b>{posicao + 1}. {_html(sugestao.title, 120)}</b>")
            if sugestao.why:
                linhas.append(f"   {_t('why', lang)}: {_html(sugestao.why, 240)}")
            atributos = [f"{_t(nome, lang)}: {_html(valor, 60)}" for nome, valor in
                         (("impact", sugestao.impact), ("risk", sugestao.risk),
                          ("priority", sugestao.priority), ("effort", sugestao.effort))
                         if valor]
            if atributos:
                linhas.append("   " + " · ".join(atributos))
        if paginas > 1:
            linhas.append(f"\n{_t('page', lang)} {self.page + 1}/{paginas}")

        teclado: List[List[dict]] = []
        for posicao, sugestao in enumerate(fatia, start=inicio):
            marca = "☑" if sugestao.id in self.selected else "☐"
            teclado.append([
                {"text": f"{marca} {posicao + 1}", "callback_data": self._data("pick", sugestao.id)},
                {"text": _t("run_one", lang), "callback_data": self._data("ok", sugestao.id)},
                {"text": _t("defer", lang), "callback_data": self._data("defer", sugestao.id)},
                {"text": _t("reject", lang), "callback_data": self._data("rej", sugestao.id)},
                {"text": _t("detail", lang), "callback_data": self._data("det", sugestao.id)},
            ])
        if self.selected:
            teclado.append([{"text": _t("run_selected", lang),
                             "callback_data": self._data("okall")}])
        if paginas > 1:
            navegacao = []
            if self.page > 0:
                navegacao.append({"text": "◀", "callback_data": self._data("page", self.page - 1)})
            if self.page < paginas - 1:
                navegacao.append({"text": "▶", "callback_data": self._data("page", self.page + 1)})
            teclado.append(navegacao)
        teclado.append([{"text": _t("close", lang), "callback_data": self._data("close")}])
        return self._fit("\n".join(linhas), lang), {"inline_keyboard": teclado}

    def _render_detail(self, manifest: RunManifest, sugestao: Suggestion,
                       lang: str) -> Tuple[str, dict]:
        linhas = [f"<b>{_t('head', lang)}</b>", SEP, f"<b>{_html(sugestao.title, 120)}</b>", ""]
        for nome, valor in (("why", sugestao.why), ("group", sugestao.group),
                            ("impact", sugestao.impact), ("risk", sugestao.risk),
                            ("priority", sugestao.priority), ("effort", sugestao.effort)):
            linhas.append(f"{_t(nome, lang)}: {_html(valor, 240) or _t('none', lang)}")
        indice = sugestao.id
        teclado = [
            [{"text": _t("run_one", lang), "callback_data": self._data("ok", indice)},
             {"text": _t("defer", lang), "callback_data": self._data("defer", indice)},
             {"text": _t("reject", lang), "callback_data": self._data("rej", indice)}],
            [{"text": _t("back", lang), "callback_data": self._data("back")}],
        ]
        return self._fit("\n".join(linhas), lang), {"inline_keyboard": teclado}

    def _fit(self, texto: str, lang: str) -> str:
        if len(texto) <= TELEGRAM_LIMIT:
            return texto
        aviso = _t("truncated", lang)
        return texto[:TELEGRAM_LIMIT - len(aviso) - 1] + "\n" + aviso

    def _data(self, verbo: str, arg: Optional[int] = None) -> str:
        base = f"s:{self.nonce}:{verbo}"
        return base if arg is None else f"{base}:{arg}"

    # ── transporte ───────────────────────────────────────────────────────────
    def _answer(self, query: dict, texto: str) -> None:
        # Obrigatório: sem isso o botão fica girando no cliente do Telegram.
        try:
            self._tg("answerCallbackQuery",
                     {"callback_query_id": (query or {}).get("id"), "text": _short(texto, 190)},
                     10)
        except Exception:
            pass

    def _replace(self, texto: str, teclado: dict) -> None:
        if not self.message_id:
            return
        try:
            self._tg("editMessageText", {
                "chat_id": self.chat_id, "message_id": self.message_id, "text": texto,
                "parse_mode": "HTML", "reply_markup": teclado,
                "disable_web_page_preview": True,
            }, 20)
        except Exception:
            pass
