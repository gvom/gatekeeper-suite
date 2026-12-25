"""Canal de decisão do plano no Telegram: três botões e, no "Modificar", uma resposta em texto.

**O que é reusado, e por quê.** `RemoteInteractionBridge.ask()` já faz o round-trip inteiro com
lease, nonce, `answerCallbackQuery` e limpeza do teclado, e está testado. Duplicar isso seria
copiar um caminho de rede difícil para ganhar isolamento nenhum.

**O que é compartilhado de propósito:** o lease `telegram-poll` — **no modo legado**. No híbrido
quem pesca é o broker e este fluxo não toma o lease; a decisão vem da capacidade
`polls_directly()`. §2.4 pede para não reusar o
`FileLease` atual, e eu não o uso como estado da revisão — isso vive no SQLite. Mas o `getUpdates`
é **uma fila** para três consumidores (pedido de permissão do guardião, `/config` do governor, e
agora a decisão de plano), e o lease é a exclusão mútua dessa fila. Ignorá-lo faria a decisão de
plano consumir o callback de uma aprovação pendente do guardião — regressão numa funcionalidade
existente, que §26 proíbe explicitamente. Então compartilhar aqui é o oposto de descuido.

O `offset` começa no último `update_id` no momento do envio: consome só o que chega **depois** da
pergunta, sem confirmar o acumulado que pertence a outro consumidor.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Callable, Optional

from suite_core import i18n as _i18n

EXECUTE = "execute"
MODIFY = "modify"
AUTO_REVIEW = "auto_review"

TELEGRAM_LIMIT = 4096
# Sobra para o cabeçalho, o hash e o aviso de truncamento.
PLAN_EXCERPT_CHARS = 3000


def _t(key: str, **fmt) -> str:
    """Texto deste modulo no idioma em vigor (Rodada 4, Fase 2: dívida do Arco C -- este modulo
    e de outro arco (B) e nunca ganhou i18n quando o resto da UX remota ganhou). Mesmo padrao de
    `suite_core/settings_writer.py::_cw`."""
    try:
        lang = _i18n.language()
    except Exception:
        lang = _i18n.DEFAULT
    return _i18n.translate(_i18n.PLAN_REVIEW, key, lang=lang, **fmt)


@dataclass(frozen=True)
class Answer:
    kind: str = ""          # execute | modify | auto_review | "" (sem resposta)
    feedback: str = ""
    edits: tuple = ()       # trechos do plano trocados na Mini App, junto do Executar

    def answered(self) -> bool:
        return bool(self.kind)


def build_prompt(*, goal_hint: str, plan: str, revision_hash: str, round_number: int,
                 plan_file_path: str) -> str:
    """Mensagem da decisão.

    Mostra o **plano**, não um resumo dele: §9.1 manda autorizar somente o hash apresentado a
    você, e apresentar um resumo seria pedir aprovação de uma coisa para autorizar outra. Quando o
    plano não cabe nos 4096 do Telegram, o corte é declarado e o caminho do arquivo vai junto para
    você poder ler o resto.
    """
    cabecalho = [
        _t("pr_header"),
        _t("pr_round_info", round=round_number, hash=revision_hash[:12], chars=len(plan)),
    ]
    if goal_hint:
        cabecalho.append(_t("pr_origin", goal_hint=goal_hint))
    cabecalho.append("─" * 20)

    corpo = plan.rstrip()
    disponivel = TELEGRAM_LIMIT - len("\n".join(cabecalho)) - 200
    limite = min(PLAN_EXCERPT_CHARS, max(200, disponivel))
    if len(corpo) > limite:
        corpo = corpo[:limite].rstrip() + _t("pr_truncated")
        if plan_file_path:
            corpo += _t("pr_complete_at", path=plan_file_path)
    return "\n".join(cabecalho + [corpo])


# Depois do toque em Modificar no chat, quanto esperar o texto.
TEXT_WAIT_S = 600.0


class PlanDecisionChannel:
    """Pergunta a decisão do plano. Sem canal disponível, quem decide é o terminal."""

    def __init__(self, bridge=None, *, timeout_s: float = 300.0,
                 clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep,
                 budget_s: Optional[float] = None):
        self._limit = None if budget_s is None else clock() + float(budget_s)
        self._bridge = bridge
        self._timeout = max(5.0, float(timeout_s))
        self._clock = clock
        self._sleep = sleep
        self._wait = self._answer = None

    def _get_bridge(self):
        if self._bridge is None:
            from governor.remote import RemoteInteractionBridge
            self._bridge = RemoteInteractionBridge(timeout=int(self._timeout))
        return self._bridge

    def remaining(self) -> Optional[float]:
        """Segundos que o gancho ainda tem; `None` quando não há teto."""
        return None if self._limit is None else max(0.0, self._limit - self._clock())

    def beside_dialog(self, wait, answer) -> None:
        """O diálogo do terminal está aberto ao lado: registra a espera e larga se ele responder."""
        self._wait, self._answer = wait, answer

    def _beside(self) -> dict:
        if self._wait is None:
            return {}
        return {"stop": self._answer.given, "on_sent": lambda mid: self._wait.note(message_id=mid)}

    def available(self) -> bool:
        try:
            ponte = self._get_bridge()
            return bool(ponte.enabled and ponte._get_transport() is not None)
        except Exception:
            return False

    @property
    def delivered(self) -> bool:
        """A ultima pergunta chegou ao Telegram."""
        return bool(getattr(self._bridge, "last_ask_delivered", False))

    def ask_decision(self, prompt: str, *, offer_panel: bool = False,
                     context: Optional[dict] = None) -> Answer:
        """Mostra os botões e espera. Sem resposta no prazo devolve `Answer()` vazio.

        `context` (Arco C) liga a Mini App: linha `web_app` e card no Decision Inbox. `None`, ou
        flag em `chat`, = comportamento anterior ao arco, byte a byte.
        """
        opcoes = [(_t("pr_btn_execute"), EXECUTE), (_t("pr_btn_modify"), MODIFY)]
        if offer_panel:
            # Só é oferecido quando o painel automático existe. Um botão que responde "ainda não
            # disponível" é ruído, e pior: deixaria o ciclo parado em REVIEWING sem revisor.
            opcoes.append((_t("pr_btn_auto_review"), AUTO_REVIEW))
        card_id, extra_rows = self._miniapp_card(context, [v for _l, v in opcoes])
        try:
            try:
                if card_id:
                    escolha = self._get_bridge().ask(prompt, opcoes, extra_rows=extra_rows,
                                                     inbox_token=card_id, **self._beside())
                else:
                    escolha = self._get_bridge().ask(prompt, opcoes, **self._beside())
            except Exception:
                return Answer()
            if escolha not in (EXECUTE, MODIFY, AUTO_REVIEW):
                return Answer()
            # Vindo da Mini App, o feedback ja chegou no card; do chat, segue a captura de texto.
            do_card = getattr(self._get_bridge(), "_last_inbox_answer", None) or {}
            if escolha == EXECUTE and card_id and str(do_card.get("value") or "") == EXECUTE:
                return Answer(kind=EXECUTE, feedback=str(do_card.get("feedback") or ""),
                              edits=tuple(do_card.get("edits") or ()))
            if escolha != MODIFY:
                return Answer(kind=escolha)
            if card_id and str(do_card.get("value") or "") == MODIFY:
                return Answer(kind=MODIFY, feedback=str(do_card.get("feedback") or ""))
            resta = self.remaining()
            espera = min(self._timeout, TEXT_WAIT_S if resta is None else resta)
            texto = self.ask_text(_t("pr_modify_prompt"), timeout_s=espera) if espera >= 10 else ""
            # Sem o texto não há correção a entregar, mas a intenção de modificar já foi registrada:
            # devolver `modify` sem feedback ainda mantém o plano preso, que é o certo.
            return Answer(kind=MODIFY, feedback=texto or "")
        finally:
            if card_id:
                try:
                    from suite_core.miniapp import decision_inbox as inbox
                    inbox.close(card_id)
                except Exception:
                    pass

    def _miniapp_card(self, context: Optional[dict], options: list):
        """(card_id, extra_rows) quando a Mini App e a superficie do fluxo `plan`; senao ("", []).

        O card NAO carrega o texto do plano (privacidade — a tela le `plan/current`, que confere
        o hash). Guarda de import: sem `suite_core.miniapp`, teclado de sempre."""
        if not context:
            return "", []
        try:
            from suite_core.miniapp import decision_inbox as inbox
            from suite_core.miniapp.deeplink import web_app_row
            from suite_core.miniapp.flags import surface_for
            if surface_for("plan") != "miniapp":
                return "", []
            card = inbox.post_card("plan", {
                "hash": str(context.get("revision_hash") or ""),
                "round": int(context.get("round") or 0),
                "goal_hint": str(context.get("goal_hint") or ""),
                "plan_file_path": str(context.get("plan_file_path") or ""),
                # Quem espera a resposta sabe aplicar edicao e nota. Um hook antigo ainda vivo nao grava isto.
                "edits": True,
            }, list(options), float(self._timeout),
                session_id=str(context.get("session_id") or ""))
            if self._wait is not None:
                self._wait.note(card=card.id)
            linha = web_app_row("plan", card_id=card.id)
            return card.id, ([linha] if linha else [])
        except Exception:
            return "", []

    def ask_text(self, prompt: str, *, timeout_s: Optional[float] = None) -> str:
        """Espera uma mensagem de texto sua. Devolve string vazia se não vier."""
        prazo = self._timeout if timeout_s is None else max(5.0, float(timeout_s))
        try:
            ponte = self._get_bridge()
            transporte = ponte._get_transport()
            if transporte is None or not ponte.enabled:
                return ""
            chat = str(ponte._chat_id)
        except Exception:
            return ""

        from suite_core.locks import FileLease
        from suite_core.remote import polls_directly, telegram_consumer

        # O lease serializa quem PESCA. No hibrido o unico poller e o broker, e tomar
        # `telegram-poll` aqui bloquearia um pedido de permissao por um motivo que nao existe
        # naquele modo. A pergunta vai a capacidade, nao ao enum.
        lease = None
        if polls_directly():
            lease = FileLease("telegram-poll", stale_after=max(120.0, prazo + 60.0))
            if not lease.acquire(timeout=min(5.0, max(1.0, prazo / 4.0))):
                return ""
        # Um rotulo por FLUXO: `ask_text` captura texto e `ask` (em `RemoteInteractionBridge`) le
        # callback. Sao dois cursores no broker, e junta-los faria um consumir o update do outro.
        #
        # Com o id sorteado, dois planos pedindo mudancas ao mesmo tempo nao dividem o cursor.
        escopo = telegram_consumer(f"plan-review-text:{secrets.token_hex(4)}")
        escopo.__enter__()
        try:
            offset = 0
            try:
                atual = transporte("getUpdates", {"timeout": 0,
                                                  "allowed_updates": ["message"]}, 10)
                if atual.get("ok") and atual.get("result"):
                    offset = atual["result"][-1]["update_id"] + 1
                enviado = transporte("sendMessage", {"chat_id": chat, "text": prompt}, 15)
                if not enviado.get("ok"):
                    return ""
            except Exception:
                return ""
            fim = self._clock() + prazo
            while self._clock() < fim:
                espera = int(min(25, max(1, fim - self._clock())))
                try:
                    updates = transporte("getUpdates", {
                        "offset": offset, "timeout": espera,
                        "allowed_updates": ["message"]}, espera + 10)
                except Exception:
                    return ""
                for update in (updates.get("result") or []) if updates.get("ok") else []:
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                    mensagem = update.get("message")
                    if not isinstance(mensagem, dict):
                        continue
                    if str((mensagem.get("from") or {}).get("id", "")) != chat:
                        continue
                    texto = str(mensagem.get("text") or "").strip()
                    if texto:
                        return texto
            return ""
        finally:
            escopo.__exit__(None, None, None)
            if lease is not None:
                lease.release()

