"""Interface de configuração no Telegram: uma mensagem, editada no lugar.

Duas decisões moldam tudo aqui.

**Valores são escolhidos por botão, nunca digitados.** Boolean alterna num toque; enum e
duração abrem uma linha de botões. Isso atende ao pedido de interface simples e tem
consequência de segurança: nenhum valor chega por texto livre, então não existe parsing de
entrada do usuário neste caminho.

**Os índices em `callback_data` são globais no registry**, não relativos à tela. Se fossem
relativos, um callback antigo de outra tela apontaria para uma configuração diferente — o tipo
de defeito que só aparece em produção, quando alguém volta a uma mensagem de dez minutos atrás.

O orçamento de 64 bytes do `callback_data` é o que dita o formato compacto
`c:<nonce>:<verbo>:<arg>`.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from typing import Callable, List, Optional, Tuple

from suite_core import config_registry as registry
from suite_core import settings_writer as writer
from suite_core.paths import atomic_write_json, load_json, suite_dir

PAGE_SIZE = 8
SESSION_TTL = 30 * 60.0
STATE_NAME = "config-ui.json"

_ORDER: Tuple[str, ...] = tuple(registry.SETTINGS)


def index_of(key: str) -> int:
    """Índice global e estável de uma chave. É o que vai no `callback_data`."""
    return _ORDER.index(key)


def key_at(index: object) -> Optional[str]:
    try:
        posicao = int(index)
    except (TypeError, ValueError):
        return None
    return _ORDER[posicao] if 0 <= posicao < len(_ORDER) else None


def _state_path():
    return suite_dir() / STATE_NAME


# ─── formatação ──────────────────────────────────────────────────────────────

def _bool_label(valor: str) -> str:
    return "✅ ligado" if str(valor).strip().lower() in registry.BOOL_TRUE else "❌ desligado"


def _shown(setting: registry.Setting, valor: str) -> str:
    return _bool_label(valor) if setting.kind == "bool" else registry.mask(setting.key, valor)


def _line(setting: registry.Setting) -> str:
    valor, origem = registry.effective(setting.key)
    atual = _shown(setting, valor)
    padrao = _shown(setting, setting.default)
    nome = setting.key.replace("GATEKEEPER_", "").replace("GOVERNOR_", "")
    linha = f"• <b>{nome}</b>\n    {atual}"
    if registry._canonical_equal(setting, valor, setting.default) if hasattr(
            registry, "_canonical_equal") else (str(valor) == str(setting.default)):
        linha += "   (padrão)"
    else:
        linha += f"   (padrão: {padrao})"
    if origem not in ("default",):
        linha += f"\n    origem: {origem}"
    if registry.shadowed_by_process_env(setting.key):
        linha += "\n    ⚠ fixado por variavel de ambiente do processo"
    return linha


# ─── sessão ──────────────────────────────────────────────────────────────────

class ConfigSession:
    """Estado da tela de configuração, persistido para sobreviver a um reinício do daemon."""

    def __init__(self, chat_id: str, transport: Callable, *,
                 clock: Callable[[], float] = time.time):
        self.chat_id = str(chat_id)
        self._tg = transport
        self._clock = clock
        self.nonce = ""
        self.message_id: Optional[int] = None
        self.view = "home"
        self.category = 0
        self.page = 0
        self.query = ""
        self.notice = ""
        self._load()

    # ── persistência do estado da tela ───────────────────────────────────────
    def _load(self) -> None:
        dados = load_json(_state_path(), {})
        if not isinstance(dados, dict) or not dados.get("nonce"):
            return
        if self._clock() - float(dados.get("ts") or 0) > SESSION_TTL:
            return
        self.nonce = str(dados.get("nonce") or "")
        self.message_id = dados.get("messageId")
        self.view = str(dados.get("view") or "home")
        self.category = int(dados.get("category") or 0)
        self.page = int(dados.get("page") or 0)
        self.query = str(dados.get("query") or "")

    def _save(self) -> None:
        try:
            atomic_write_json(_state_path(), {
                "nonce": self.nonce, "messageId": self.message_id, "view": self.view,
                "category": self.category, "page": self.page, "query": self.query,
                "chatId": self.chat_id, "ts": self._clock(),
            }, mode=0o600)
        except Exception:
            pass

    def _close_state(self) -> None:
        self.nonce = ""
        self._save()

    # ── entrada ──────────────────────────────────────────────────────────────
    def open(self, query: str = "") -> None:
        """Abre uma tela nova. Um nonce novo invalida callbacks da tela anterior."""
        self.nonce = secrets.token_hex(4)
        self.view = "search" if query else "home"
        self.query = str(query or "")
        self.category = 0
        self.page = 0
        self.notice = ""
        texto, teclado = self._render()
        resposta = self._tg("sendMessage", {
            "chat_id": self.chat_id, "text": texto, "parse_mode": "HTML",
            "reply_markup": teclado, "disable_web_page_preview": True,
        }, 20)
        resultado = resposta.get("result") if isinstance(resposta, dict) else None
        self.message_id = resultado.get("message_id") if isinstance(resultado, dict) else None
        self._save()

    def handle_callback(self, query: dict) -> None:
        remetente = str(((query or {}).get("from") or {}).get("id") or "")
        dado = str((query or {}).get("data") or "")
        if remetente != self.chat_id:
            # Nem responder: um remetente nao autorizado nao recebe sinal de que a tela existe.
            return
        partes = dado.split(":")
        if len(partes) < 3 or partes[0] != "c":
            return self._answer(query, "comando invalido")
        if not self.nonce or partes[1] != self.nonce:
            return self._answer(query, "tela expirada — mande /config de novo")
        verbo, argumentos = partes[2], partes[3:]
        self.notice = ""
        try:
            aviso = self._dispatch(verbo, argumentos)
        except Exception as erro:
            aviso = f"erro: {type(erro).__name__}"
        self._answer(query, aviso or "ok")
        if verbo == "close":
            self._close_state()
            self._replace("⚙ Configuração encerrada.", {"inline_keyboard": []})
            return
        self._save()
        self._redraw()

    # ── despacho ─────────────────────────────────────────────────────────────
    def _dispatch(self, verbo: str, argumentos: List[str]) -> str:
        if verbo == "home":
            self.view, self.query, self.page = "home", "", 0
            return "ok"
        if verbo == "cat":
            self.view, self.category, self.page = "cat", int(argumentos[0]), 0
            return "ok"
        if verbo == "page":
            self.page = max(0, int(argumentos[0]))
            return "ok"
        if verbo == "key":
            self.view, self.category = "key", self.category
            self._focus = key_at(argumentos[0])
            return "ok"
        if verbo == "recent":
            self.view = "recent"
            return "ok"
        if verbo == "tog":
            return self._toggle(argumentos[0])
        if verbo == "set":
            return self._set(argumentos[0], ":".join(argumentos[1:]), confirmed=False)
        if verbo == "yes":
            return self._set(argumentos[0], ":".join(argumentos[1:]), confirmed=True)
        if verbo == "undo":
            return self._undo(argumentos[0])
        if verbo == "restart":
            return self._restart()
        if verbo == "close":
            return "encerrado"
        return "comando desconhecido"

    def _resolve(self, indice: object) -> Tuple[Optional[registry.Setting], str]:
        key = key_at(indice)
        if key is None:
            return None, "indice fora do inventario"
        return registry.SETTINGS[key], ""

    def _toggle(self, indice: object) -> str:
        setting, erro = self._resolve(indice)
        if setting is None:
            return erro
        atual, _ = registry.effective(setting.key)
        novo = "false" if str(atual).strip().lower() in registry.BOOL_TRUE else "true"
        return self._apply(setting, novo)

    def _set(self, indice: object, valor: str, *, confirmed: bool) -> str:
        setting, erro = self._resolve(indice)
        if setting is None:
            return erro
        if setting.sensitivity == "critical" and not confirmed:
            atual, _ = registry.effective(setting.key)
            self.view = "confirm"
            self._pending = (index_of(setting.key), valor, atual)
            return "confirme"
        return self._apply(setting, valor)

    def _apply(self, setting: registry.Setting, valor: str) -> str:
        resultado = writer.set_key(setting.key, valor, chat_id=self.chat_id,
                                   authorized_chat_id=self.chat_id)
        self.view = "result"
        self._result = resultado
        return ("✅ " if resultado.ok else "✖ ") + resultado.detail[:180]

    def _undo(self, indice: object) -> str:
        recentes = writer.recent(limit=PAGE_SIZE)
        try:
            entrada = recentes[int(indice)]
        except (TypeError, ValueError, IndexError):
            return "entrada inexistente"
        resultado = writer.undo(entrada, chat_id=self.chat_id, authorized_chat_id=self.chat_id)
        self.view = "result"
        self._result = resultado
        return ("✅ " if resultado.ok else "✖ ") + resultado.detail[:180]

    def _restart(self) -> str:
        try:
            from .monitor import spawn_detached, stop_running_monitor
            stop_running_monitor()
            return "daemon reiniciado" if spawn_detached() else "daemon nao reiniciou"
        except Exception as erro:
            return f"falha ao reiniciar: {type(erro).__name__}"

    # ── desenho ──────────────────────────────────────────────────────────────
    def _answer(self, query: dict, texto: str) -> None:
        try:
            self._tg("answerCallbackQuery", {
                "callback_query_id": (query or {}).get("id"), "text": texto[:190],
            }, 10)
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

    def _redraw(self) -> None:
        texto, teclado = self._render()
        self._replace(texto, teclado)

    def _b(self, rotulo: str, verbo: str, *argumentos) -> dict:
        alvo = ":".join([str(a) for a in argumentos])
        dado = f"c:{self.nonce}:{verbo}" + (f":{alvo}" if alvo else "")
        return {"text": rotulo, "callback_data": dado}

    def _footer(self, voltar: str = "home") -> list:
        return [self._b("⬅ Voltar", voltar), self._b("🕘 Recentes", "recent"),
                self._b("✖ Fechar", "close")]

    def _render(self) -> Tuple[str, dict]:
        if self.view == "confirm":
            return self._render_confirm()
        if self.view == "result":
            return self._render_result()
        if self.view == "key":
            return self._render_key()
        if self.view == "recent":
            return self._render_recent()
        if self.view in ("cat", "search"):
            return self._render_list()
        return self._render_home()

    def _render_home(self) -> Tuple[str, dict]:
        linhas = ["⚙ <b>Configuração</b>", "",
                  f"{len(registry.SETTINGS)} chaves · {len(registry.editable())} editaveis aqui",
                  "", "Escolha uma categoria:"]
        rows, atual = [], []
        for i, categoria in enumerate(registry.categories()):
            total = len(registry.by_category(categoria))
            editaveis = sum(1 for s in registry.by_category(categoria) if s.remote_editable)
            marca = "✎" if editaveis else "·"
            atual.append(self._b(f"{marca} {categoria} ({total})", "cat", i))
            if len(atual) == 2:
                rows.append(atual); atual = []
        if atual:
            rows.append(atual)
        rows.append([self._b("🕘 Recentes", "recent"), self._b("✖ Fechar", "close")])
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _current_items(self) -> Tuple[str, List[registry.Setting]]:
        if self.view == "search":
            return f"busca “{self.query}”", registry.search(self.query)
        categorias = registry.categories()
        indice = min(max(0, self.category), len(categorias) - 1)
        return categorias[indice], registry.by_category(categorias[indice])

    def _render_list(self) -> Tuple[str, dict]:
        titulo, itens = self._current_items()
        paginas = max(1, (len(itens) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, paginas - 1)
        fatia = itens[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]
        cabecalho = f"⚙ <b>Configuração</b> › {titulo}    ({self.page + 1}/{paginas})"
        linhas = [cabecalho, ""] + [_line(s) for s in fatia]
        rows, atual = [], []
        for setting in fatia:
            nome = setting.key.replace("GATEKEEPER_", "").replace("GOVERNOR_", "")[:18]
            if setting.remote_editable and setting.kind == "bool" and \
                    not registry.shadowed_by_process_env(setting.key):
                atual.append(self._b(f"⇄ {nome}", "tog", index_of(setting.key)))
            else:
                atual.append(self._b(f"› {nome}", "key", index_of(setting.key)))
            if len(atual) == 2:
                rows.append(atual); atual = []
        if atual:
            rows.append(atual)
        navegacao = []
        if self.page > 0:
            navegacao.append(self._b("◀", "page", self.page - 1))
        if self.page < paginas - 1:
            navegacao.append(self._b("▶", "page", self.page + 1))
        if navegacao:
            rows.append(navegacao)
        rows.append(self._footer())
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _render_key(self) -> Tuple[str, dict]:
        key = getattr(self, "_focus", None)
        if key is None:
            return self._render_home()
        setting = registry.SETTINGS[key]
        valor, origem = registry.effective(key)
        titulo, _ = self._current_items()
        linhas = [f"⚙ <b>Configuração</b> › {titulo} › <b>{key}</b>", "",
                  setting.description, "",
                  f"valor:  {_shown(setting, valor)}",
                  f"padrão: {_shown(setting, setting.default)}",
                  f"origem: {origem}"]
        if setting.choices:
            linhas.append("aceita: " + " | ".join(c or "(vazio)" for c in setting.choices))
        if setting.minimum is not None or setting.maximum is not None:
            linhas.append(f"faixa:  {registry._faixa(setting)}")
        sombreado = registry.shadowed_by_process_env(key)
        if sombreado:
            linhas += ["", "⚠ Uma variavel de ambiente do processo fixa este valor; "
                           "gravar aqui nao teria efeito."]
        elif not setting.remote_editable:
            linhas += ["", "🔒 somente leitura pelo Telegram."]
        rows = []
        if setting.remote_editable and not sombreado:
            opcoes = setting.choices or setting.ladder
            if setting.kind == "bool":
                opcoes = ("true", "false")
            atual = []
            for opcao in opcoes:
                marca = "●" if str(valor) == str(opcao) else "○"
                sufixo = " (padrão)" if str(opcao) == str(setting.default) else ""
                atual.append(self._b(f"{marca} {opcao or '(vazio)'}{sufixo}",
                                     "set", index_of(key), opcao))
                if len(atual) == 3:
                    rows.append(atual); atual = []
            if atual:
                rows.append(atual)
        rows.append(self._footer(voltar="cat" if self.view != "search" else "home")
                    if self.view != "search" else self._footer())
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _render_confirm(self) -> Tuple[str, dict]:
        indice, valor, atual = getattr(self, "_pending", (0, "", ""))
        key = key_at(indice) or "?"
        linhas = ["⚠ <b>Confirmação necessária</b>", "",
                  f"<b>{key}</b>", f"{atual}  →  {valor}", "",
                  registry.SETTINGS[key].description if key in registry.SETTINGS else "",
                  "", "Esta chave e critica. Toque para confirmar."]
        rows = [[self._b(f"✔ Confirmar {atual} → {valor}", "yes", indice, valor)],
                self._footer()]
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _render_result(self) -> Tuple[str, dict]:
        resultado = getattr(self, "_result", None)
        if resultado is None:
            return self._render_home()
        marca = "✅" if resultado.ok else "✖"
        linhas = [f"{marca} <b>{resultado.key}</b>", "", resultado.detail]
        rows = []
        if resultado.ok and resultado.needs_restart and not resultado.shadowed:
            rows.append([self._b("🔄 Reiniciar o daemon", "restart")])
        rows.append(self._footer(voltar="cat"))
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _render_recent(self) -> Tuple[str, dict]:
        entradas = writer.recent(limit=PAGE_SIZE)
        linhas = ["⚙ <b>Configuração</b> › Recentes", ""]
        if not entradas:
            linhas.append("nenhuma alteracao registrada.")
        rows = []
        for i, entrada in enumerate(entradas):
            marca = "✅" if entrada.get("ok") else "✖"
            linhas.append(f"{marca} <b>{entrada.get('key')}</b>  "
                          f"{entrada.get('from')} → {entrada.get('to')}"
                          f"\n    {str(entrada.get('ts'))[:19]}")
            if entrada.get("ok"):
                rows.append([self._b(f"↩ desfazer {entrada.get('key')}"[:40], "undo", i)])
        rows.append([self._b("⬅ Voltar", "home"), self._b("✖ Fechar", "close")])
        return "\n".join(linhas), {"inline_keyboard": rows}
