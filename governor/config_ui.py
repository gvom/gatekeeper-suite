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
from suite_core import config_groups as groups
from suite_core import settings_writer as writer
from suite_core.paths import atomic_write_json, load_json, suite_dir

PAGE_SIZE = 8
SESSION_TTL = 30 * 60.0
STATE_NAME = "config-ui.json"

_ORDER: Tuple[str, ...] = tuple(registry.SETTINGS)


def index_of(key: str) -> int:
    """Índice global e estável de uma chave. É o que vai no `callback_data`."""
    return _ORDER.index(key)


def _build_group_catalog() -> Tuple[Tuple[str, str], ...]:
    """Catálogo achatado `(categoria, caminho)` de todos os grupos, em ordem estável.

    O índice nesta tupla é o que viaja no `callback_data` — nunca o caminho. O orçamento é de 64
    bytes, e `provedor/openrouter` já consumiria 20 deles antes do nonce e do verbo. Com índice, a
    profundidade do aninhamento não custa byte nenhum, o que é o que permite sub-subcategoria.

    Ordem estável importa pelo mesmo motivo dos índices globais de chave: um callback de uma tela
    antiga não pode passar a apontar para outro grupo depois de alguém acrescentar uma configuração.
    """
    catalogo = []
    for categoria in registry.categories():
        caminhos = {groups.subcategory_for(s.key, categoria)
                    for s in registry.by_category(categoria)}
        caminhos.discard("")
        # Cada nível intermediário também é um destino navegável: `provedor` existe como tela,
        # mesmo que nenhuma chave tenha exatamente esse caminho.
        completos = set()
        for caminho in caminhos:
            partes = caminho.split("/")
            for fim in range(1, len(partes) + 1):
                completos.add("/".join(partes[:fim]))
        for caminho in sorted(completos):
            catalogo.append((categoria, caminho))
    return tuple(catalogo)


_GROUPS: Tuple[Tuple[str, str], ...] = _build_group_catalog()


def group_index(categoria: str, caminho: str) -> int:
    try:
        return _GROUPS.index((categoria, caminho))
    except ValueError:
        return -1


def group_at(index: object) -> Optional[Tuple[str, str]]:
    try:
        posicao = int(index)
    except (TypeError, ValueError):
        return None
    return _GROUPS[posicao] if 0 <= posicao < len(_GROUPS) else None


def key_at(index: object) -> Optional[str]:
    try:
        posicao = int(index)
    except (TypeError, ValueError):
        return None
    return _ORDER[posicao] if 0 <= posicao < len(_ORDER) else None


def _state_path():
    return suite_dir() / STATE_NAME


# ─── idioma ──────────────────────────────────────────────────────────────────
# Duas linguas, escolhidas na propria tela. As chaves sao curtas porque muitas viram texto de
# botao, e botao com texto longo e cortado pelo Telegram sem aviso.
_T = {
    "pt": {
        "title": "Configuração", "choose": "Escolha uma área:", "back": "Voltar",
        "close": "Fechar", "value": "atual", "default": "padrão", "source": "origem",
        "accepts": "aceita", "range": "faixa", "readonly": "somente leitura pelo Telegram",
        "shadowed": "fixado por variável de ambiente do processo; gravar aqui não teria efeito",
        "confirm_title": "Confirmação necessária", "confirm_body": "Esta chave é crítica.",
        "confirm_btn": "Confirmar", "restart": "Reiniciar o daemon",
        "closed": "Configuração encerrada.", "expired": "tela expirada — mande /config",
        "on": "ligado", "off": "desligado", "applied": "aplicado", "page": "pág.",
        "invalid": "comando inválido", "unknown": "comando desconhecido",
        "nokey": "índice fora do inventário", "confirm_ask": "confirme",
        "lang_changed": "Idioma alterado.",
        "essentials": "Essenciais",
    },
    "en": {
        "title": "Settings", "choose": "Pick an area:", "back": "Back",
        "close": "Close", "value": "current", "default": "default", "source": "source",
        "accepts": "accepts", "range": "range", "readonly": "read-only from Telegram",
        "shadowed": "pinned by a process environment variable; writing here would do nothing",
        "confirm_title": "Confirmation required", "confirm_body": "This key is critical.",
        "confirm_btn": "Confirm", "restart": "Restart the daemon",
        "closed": "Settings closed.", "expired": "screen expired — send /config",
        "on": "on", "off": "off", "applied": "applied", "page": "page",
        "invalid": "invalid command", "unknown": "unknown command",
        "nokey": "index outside the inventory", "confirm_ask": "confirm",
        "lang_changed": "Language changed.",
        "essentials": "Essentials",
    },
}

_CATEGORY_META = {
    "interface":    ("🌐", {"pt": "Interface", "en": "Interface"}),
    "notificacoes": ("🔔", {"pt": "Notificações", "en": "Notifications"}),
    "remoto":       ("📱", {"pt": "Telegram", "en": "Telegram"}),
    "guardiao":     ("🛡", {"pt": "Guardião", "en": "Guardian"}),
    "backends":     ("🧠", {"pt": "Modelos", "en": "Models"}),
    "http":         ("🌍", {"pt": "Rede", "en": "Network"}),
    "governor":     ("⏱", {"pt": "Limites de uso", "en": "Usage limits"}),
}


def language() -> str:
    valor, _ = registry.effective("GATEKEEPER_UI_LANGUAGE")
    return valor if valor in ("pt", "en") else "en"


def _t(chave: str, lang: str = "") -> str:
    idioma = lang or language()
    return _T.get(idioma, _T["pt"]).get(chave, _T["pt"].get(chave, chave))


def _category_label(categoria: str, lang: str) -> Tuple[str, str]:
    icone, nomes = _CATEGORY_META.get(categoria, ("•", {"pt": categoria, "en": categoria}))
    return icone, nomes.get(lang, categoria)


def _short(key: str) -> str:
    """Rótulo curto e legível para botão. Telegram corta texto longo sem avisar."""
    nome = key.replace("GATEKEEPER_", "").replace("GOVERNOR_", "")
    nome = nome.replace("_MS", "").replace("MAXIMUM_", "MAX_").replace("MINIMUM_", "MIN_")
    partes = [p.capitalize() for p in nome.split("_")]
    rotulo = " ".join(partes)
    return rotulo if len(rotulo) <= 22 else rotulo[:21] + "…"


# ─── formatação ──────────────────────────────────────────────────────────────

def _is_on(valor: object) -> bool:
    return str(valor).strip().lower() in registry.BOOL_TRUE


def _bool_label(valor: str, lang: str) -> str:
    return f"🟢 {_t('on', lang)}" if _is_on(valor) else f"🔴 {_t('off', lang)}"


def _shown(setting: registry.Setting, valor: str, lang: str = "") -> str:
    idioma = lang or language()
    return (_bool_label(valor, idioma) if setting.kind == "bool"
            else registry.mask(setting.key, valor))


SEP = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"


def _fmt(valor: float, inteiro: bool) -> str:
    return str(int(round(valor))) if inteiro else f"{valor:g}"


def _compact(passo: int, inteiro: bool) -> str:
    """`15000` num botão vira `15s`. Rótulo comprido é rótulo cortado."""
    if inteiro and passo >= 60000 and passo % 60000 == 0:
        return f"{passo // 60000}min"
    if inteiro and passo >= 1000 and passo % 1000 == 0:
        return f"{passo // 1000}s"
    return str(passo)


def _line(setting: registry.Setting, lang: str = "") -> str:
    """Uma configuração por bloco.

    Antes era compacto ao ponto de não se ver onde uma acabava e a outra começava: nome,
    valor e origem numa sequência de linhas indistinguíveis.
    """
    idioma = lang or language()
    valor, origem = registry.effective(setting.key)
    marca = "✎" if setting.remote_editable else "🔒"
    linhas = [f"{marca} <b>{_short(setting.key)}</b>",
              f"      {_shown(setting, valor, idioma)}"]
    if str(valor) != str(setting.default):
        linhas.append(f"      <i>{_t('default', idioma)}: "
                      f"{_shown(setting, setting.default, idioma)} · "
                      f"{_t('source', idioma)}: {origem}</i>")
    else:
        linhas.append(f"      <i>({_t('default', idioma)})</i>")
    if registry.shadowed_by_process_env(setting.key):
        linhas.append(f"      ⚠ <i>{_t('shadowed', idioma)}</i>")
    return "\n".join(linhas)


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
        # Caminho da subcategoria corrente ("" = topo da categoria).
        self.group = ""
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
        self.group = str(dados.get("group") or "")
        self.category = int(dados.get("category") or 0)
        self.page = int(dados.get("page") or 0)
        self.query = str(dados.get("query") or "")

    def _save(self) -> None:
        try:
            atomic_write_json(_state_path(), {
                "nonce": self.nonce, "messageId": self.message_id, "view": self.view,
                "group": self.group,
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
            # Argumento opcional: o rodape despacha `cat` sem indice para dizer "volte para a
            # lista onde eu estava". Antes `argumentos[0]` levantava IndexError, o `except`
            # generico engolia, e o botao Voltar do detalhe simplesmente nao fazia nada.
            anterior = self.category
            if argumentos:
                try:
                    self.category = int(argumentos[0])
                except (TypeError, ValueError):
                    return _t("invalid")
            self.view = "cat"
            if self.category != anterior:
                self.page = 0
            # Entrar numa categoria sempre comeca no topo dela. Sem isto, voltar de um detalhe
            # devolveria para o ultimo grupo visitado de OUTRA categoria.
            if argumentos:
                self.group = ""
            return "ok"
        if verbo == "grp":
            # Argumento vazio sobe um nivel; com indice, entra no grupo. O indice vem do catalogo
            # achatado, entao o `callback_data` nao cresce com a profundidade.
            if not argumentos or argumentos[0] == "":
                self.group = self.group.rsplit("/", 1)[0] if "/" in self.group else ""
                self.page = 0
                return "ok"
            destino = group_at(argumentos[0])
            if destino is None:
                return _t("invalid")
            categoria, caminho = destino
            categorias = registry.categories()
            if categoria in categorias:
                self.category = categorias.index(categoria)
            self.group, self.page, self.view = caminho, 0, "cat"
            return "ok"
        if verbo == "ess":
            # Lista curada (plano 2026-08-20): mostra as essenciais DIRETO, sem
            # categoria/grupo no meio do caminho.
            self.view, self.group, self.query, self.page = "ess", "", "", 0
            return "ok"
        if verbo == "page":
            self.page = max(0, int(argumentos[0]))
            return "ok"
        if verbo == "key":
            key = key_at(argumentos[0])
            if key is None:
                return _t("nokey")
            self._focus = key
            # De onde a chave foi aberta: e para la que o Voltar do detalhe devolve.
            self._origem_key = ("ess" if self.view == "ess"
                                else "home" if self.view == "search" else "cat")
            # Sincroniza a categoria com a chave. Os indices sao globais no registry — e o que
            # impede um callback antigo de acertar outra configuracao — mas isso significa que
            # dar para abrir uma chave sem passar pela categoria dela. Sem esta linha o
            # breadcrumb nomeava a area da tela anterior e o "Voltar" devolvia para uma lista
            # que nao continha a chave visitada.
            if self.view not in ("search", "ess"):
                categorias = registry.categories()
                categoria = registry.SETTINGS[key].category
                if categoria in categorias:
                    self.category = categorias.index(categoria)
                # O grupo tambem e sincronizado, pelo mesmo motivo da categoria: sem isto o
                # breadcrumb nomearia o grupo da tela anterior e o "Voltar" devolveria para uma
                # lista que nao contem a chave aberta.
                self.group = groups.subcategory_for(key, categoria)
                # Depois de fixar categoria E grupo: a pagina e relativa a lista filtrada.
                self.page = self._page_of(key)
            self.view = "key"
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

    def _page_of(self, key: str) -> int:
        """Página em que a chave aparece na lista que a contém.

        Voltar para a página 1 quando a chave está na quarta é tão desorientador quanto voltar
        para a categoria errada.

        A lista é a da **subcategoria** quando a categoria é subdividida. Contar sobre a categoria
        inteira daria uma página que não existe na tela filtrada, e o "Voltar" cairia num lugar que
        não contém a chave — exatamente o defeito que este método existe para evitar.
        """
        categoria = registry.SETTINGS[key].category
        itens = [s for s in registry.by_category(categoria) if not s.deprecated]
        if categoria in groups.SUBDIVIDED:
            alvo = groups.subcategory_for(key, categoria)
            itens = [s for s in itens if groups.subcategory_for(s.key, categoria) == alvo]
        for posicao, setting in enumerate(itens):
            if setting.key == key:
                return posicao // PAGE_SIZE
        return 0

    def _crumb(self, key: Optional[str] = None) -> str:
        """Breadcrumb da tela. Vindo da busca, o lugar do usuário é a busca, não a categoria."""
        lang = language()
        if self.view == "ess" or (key is not None
                                  and getattr(self, "_origem_key", "") == "ess"):
            return f"⚙ <b>{_t('title', lang)}</b> › ⭐ {_t('essentials', lang)}"
        if self.view == "search" or (key is None and self.view == "search"):
            return f"⚙ <b>{_t('title', lang)}</b> › 🔍 “{self.query}”"
        categoria = (registry.SETTINGS[key].category if key
                     else self._current_items()[0])
        icone, nome = _category_label(categoria, lang)
        trilha = f"⚙ <b>{_t('title', lang)}</b> › {icone} {nome}"
        # O caminho do grupo entra no breadcrumb: sem ele, duas telas diferentes teriam o mesmo
        # titulo e nao daria para saber onde se esta.
        if self.group:
            trilha += f" › {groups.path_label(self.group, lang=lang)}"
        return trilha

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
        aviso = ""
        if resultado.ok and setting.needs_restart:
            # O daemon e longevo: ao contrario dos hooks, ele nao releria o arquivo sozinho. Sem
            # reiniciar, a chave ficaria gravada e sem efeito ate a proxima sessao — que e
            # exatamente o sintoma que este trabalho existe para acabar.
            reiniciou = self._restart()
            self.view = "result"
            aviso = f"\n♻ {reiniciou}"
        return ("✅ " if resultado.ok else "✖ ") + resultado.detail[:180] + aviso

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
        lang = language()
        # Dentro de uma subcategoria, "Voltar" sobe UM nivel em vez de saltar para a home. Sem isto
        # a folha ficaria presa: o `cat` sem argumento nao mexe no grupo, entao a tela se
        # redesenharia igual e o botao pareceria quebrado.
        if voltar == "home" and self.group and self.view == "cat":
            return [self._b(f"⬅ {_t('back', lang)}", "grp", ""),
                    self._b(f"✖ {_t('close', lang)}", "close")]
        return [self._b(f"⬅ {_t('back', lang)}", voltar),
                self._b(f"✖ {_t('close', lang)}", "close")]

    def _render(self) -> Tuple[str, dict]:
        if self.view == "confirm":
            return self._render_confirm()
        if self.view == "result":
            return self._render_result()
        if self.view == "key":
            return self._render_key()
        if self.view in ("cat", "search", "ess"):
            return self._render_list()
        return self._render_home()

    def _render_home(self) -> Tuple[str, dict]:
        lang = language()
        linhas = [f"⚙ <b>{_t('title', lang)}</b>", "", _t("choose", lang)]
        # Uma categoria por linha. Com duas por linha o Telegram corta os nomes mais longos sem
        # aviso, e um rotulo truncado nao diz para onde o botao leva.
        rows = []
        # Curadoria primeiro (plano 2026-08-20): as chaves que o dono realmente ajusta,
        # um toque acima das 7 categorias. Verbo próprio — não entra em `_GROUPS` nem em
        # `categories()`, então nenhum índice de callback existente se desloca.
        rows.append([self._b(f"⭐  {_t('essentials', lang)}", "ess")])
        # Arco C: aditivo. Uma linha web_app logo abaixo de Essenciais quando a Mini App e a
        # superficie preferida do /config; None (flags default) deixa o teclado como sempre foi.
        try:
            from suite_core.miniapp.deeplink import web_app_row
            linha_app = web_app_row("config", lang=lang)
        except Exception:
            linha_app = None
        if linha_app:
            rows.append(linha_app)
        for i, categoria in enumerate(registry.categories()):
            icone, nome = _category_label(categoria, lang)
            rows.append([self._b(f"{icone}  {nome}", "cat", i)])
        rows.append([self._b(f"✖ {_t('close', lang)}", "close")])
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _current_items(self) -> Tuple[str, List[registry.Setting]]:
        if self.view == "ess":
            # Recorte do Telegram: só o que o canal pode editar (text/critical da
            # curadoria aparecem no CLI `configure --list`).
            return "essentials", registry.essentials(remote_only=True)
        if self.view == "search":
            return (f"busca “{self.query}”",
                    [s for s in registry.search(self.query) if not s.deprecated])
        categorias = registry.categories()
        indice = min(max(0, self.category), len(categorias) - 1)
        categoria = categorias[indice]
        # Fase 3 do plano 2026-08-20: deprecada sai da vitrine do Telegram (continua
        # lida/gravavel por alias; edicao avancada e pelo CLI --advanced).
        itens = [s for s in registry.by_category(categoria) if not s.deprecated]
        if categoria in groups.SUBDIVIDED:
            # Dentro de um grupo, so as chaves DELE. `startswith` cobre o aninhamento: estar em
            # `provedor` mostraria as chaves de todos os provedores se este fosse uma folha — e nao
            # e, porque `_current_groups` desvia para os filhos antes de chegar aqui.
            alvo = self.group
            itens = [s for s in itens
                     if alvo and groups.subcategory_for(s.key, categoria) == alvo]
        return categoria, itens

    def _render_groups(self, caminhos: List[str]) -> Tuple[str, dict]:
        """Tela de grupos: um botao por subcategoria, com a contagem de chaves dentro.

        A contagem existe para a escolha ser informada: "Por provedor (25)" diz que ali dentro ha
        mais niveis, enquanto "Privacidade (1)" diz que e um toque so.
        """
        lang = language()
        categoria = registry.categories()[min(max(0, self.category),
                                             len(registry.categories()) - 1)]
        todas = [s for s in registry.by_category(categoria) if not s.deprecated]
        linhas = [self._crumb(), "", f"<i>{_t('choose', lang)}</i>", ""]
        rows = []
        for caminho in caminhos:
            prefixo = caminho + "/"
            quantas = sum(1 for s in todas
                          if (lambda c: c == caminho or c.startswith(prefixo))(
                              groups.subcategory_for(s.key, categoria)))
            rotulo = groups.label(caminho.rsplit("/", 1)[-1], lang=lang)
            rows.append([self._b(f"{rotulo} ({quantas})", "grp",
                                 group_index(categoria, caminho))])
            linhas.append(f"• <b>{rotulo}</b> — {quantas}")
        rodape = []
        if self.group:
            rodape.append(self._b(f"‹ {_t('back', lang)}", "grp", ""))
        else:
            rodape.append(self._b(f"‹ {_t('back', lang)}", "home", ""))
        rodape.append(self._b(f"✖ {_t('close', lang)}", "close", ""))
        rows.append(rodape)
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _current_groups(self) -> List[str]:
        """Grupos a mostrar nesta tela, ou vazio quando a tela mostra chaves.

        Regra: a tela mostra grupos OU chaves, nunca os dois. Misturar e o que deixa a categoria
        pesada — foi o motivo de existir a subcategoria.
        """
        if self.view in ("search", "ess"):
            return []
        categorias = registry.categories()
        indice = min(max(0, self.category), len(categorias) - 1)
        categoria = categorias[indice]
        if categoria not in groups.SUBDIVIDED:
            return []
        caminhos = sorted({groups.subcategory_for(s.key, categoria)
                           for s in registry.by_category(categoria)} - {""})
        return groups.children(caminhos, self.group)

    def _render_list(self) -> Tuple[str, dict]:
        subgrupos = self._current_groups()
        if subgrupos:
            return self._render_groups(subgrupos)
        titulo, itens = self._current_items()
        paginas = max(1, (len(itens) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, paginas - 1)
        fatia = itens[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]
        lang = language()
        cabecalho = self._crumb()
        if paginas > 1:
            cabecalho += f"\n<i>{_t('page', lang)} {self.page + 1}/{paginas}</i>"
        corpo = []
        for setting in fatia:
            corpo.append(_line(setting, lang))
            corpo.append(SEP)
        linhas = [cabecalho, ""] + corpo
        rows = []
        for setting in fatia:
            editavel = (setting.remote_editable
                        and not registry.shadowed_by_process_env(setting.key))
            if editavel and setting.kind == "bool":
                # A cor do botao segue o estado ATUAL e vira ao alternar: o proprio botao diz em
                # que estado a configuracao esta, sem precisar reler o texto acima.
                valor, _ = registry.effective(setting.key)
                rows.append([self._b(f"{'🟢' if _is_on(valor) else '🔴'} {_short(setting.key)}",
                                     "tog", index_of(setting.key))])
            else:
                rows.append([self._b(f"{'✎' if editavel else '🔒'} {_short(setting.key)}",
                                     "key", index_of(setting.key))])
        navegacao = []
        if self.page > 0:
            navegacao.append(self._b("« 1", "page", 0))
            navegacao.append(self._b(f"‹ {self.page}", "page", self.page - 1))
        if self.page < paginas - 1:
            navegacao.append(self._b(f"{self.page + 2} ›", "page", self.page + 1))
            if self.page < paginas - 2:
                navegacao.append(self._b(f"{paginas} »", "page", paginas - 1))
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
        lang = language()
        # A `description` diz o que a chave E, e cabe num botao. Nao basta para decidir: "Teto por
        # backend na cadeia" nao conta que baixa-lo faz backend lento ser pulado. A ajuda diz o que
        # MUDA, e vai em citacao expansivel — completa, sem empurrar os botoes para fora da tela.
        ajuda = ""
        try:
            from suite_core.config_help import help_for
            texto_ajuda = help_for(key, lang=lang)
            # Dedup no MESMO idioma (ressalva do painel): comparar ajuda EN com a
            # descrição PT nunca deduplicava em inglês.
            if texto_ajuda and texto_ajuda != registry.describe(key, lang):
                ajuda = ("<blockquote expandable>"
                         + texto_ajuda.replace("&", "&amp;").replace("<", "&lt;")
                                      .replace(">", "&gt;") + "</blockquote>")
        except Exception:
            ajuda = ""
        linhas = [self._crumb(key), "",
                  f"<b>{_short(key)}</b>",
                  f"<i>{registry.describe(key, lang)}</i>"]
        if ajuda:
            linhas.append(ajuda)
        linhas += ["",
                  f"{_t('value', lang)}:  <code>{_shown(setting, valor, lang)}</code>",
                  f"{_t('default', lang)}: {_shown(setting, setting.default, lang)}",
                  f"{_t('source', lang)}: {origem}"]
        if setting.minimum is not None or setting.maximum is not None:
            linhas.append(f"{_t('range', lang)}:  {registry._faixa(setting)}")
        sombreado = registry.shadowed_by_process_env(key)
        if sombreado:
            linhas += ["", f"⚠ {_t('shadowed', lang)}"]
        elif not setting.remote_editable:
            linhas += ["", f"🔒 {_t('readonly', lang)}"]
        rows = []
        if setting.remote_editable and not sombreado:
            rows.extend(self._value_rows(setting, valor, lang))
        rows.append(self._footer(voltar=getattr(self, "_origem_key", None)
                                 or ("home" if self.view == "search" else "cat")))
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _value_rows(self, setting: registry.Setting, valor: str, lang: str) -> list:
        """Botões de valor: presets marcados, e para número também soma e subtração.

        Os presets cobrem a escolha comum num toque; os passos cobrem o ajuste fino sem exigir
        que nada seja digitado, que é o que mantém este caminho livre de entrada de texto.
        """
        indice = index_of(setting.key)
        rows: list = []
        opcoes = ("true", "false") if setting.kind == "bool" else (
            setting.choices or setting.ladder)
        atual: list = []
        for opcao in opcoes:
            marca = "🟢" if (setting.kind == "bool" and _is_on(opcao) == _is_on(valor)) else (
                "●" if str(valor) == str(opcao) else "○")
            rotulo = opcao or "(vazio)"
            if setting.kind == "bool":
                rotulo = _t("on" if _is_on(opcao) else "off", lang)
                marca = ("🟢" if _is_on(opcao) else "🔴") if _is_on(opcao) == _is_on(valor) else "○"
            if str(opcao) == str(setting.default):
                rotulo += f" ({_t('default', lang)})"
            atual.append(self._b(f"{marca} {rotulo}", "set", indice, opcao))
            # Tres por linha e o limite antes de o Telegram comecar a cortar.
            if len(atual) == 3:
                rows.append(atual); atual = []
        if atual:
            rows.append(atual)
        passos = registry.steps_for(setting)
        if passos and setting.kind in ("int", "float", "duration_s", "duration_ms"):
            try:
                base = float(valor)
            except (TypeError, ValueError):
                base = float(setting.default or 0)
            inteiro = setting.kind != "float"
            menos, mais = [], []
            for passo in passos:
                menos.append(self._b(f"−{_compact(passo, inteiro)}", "set", indice,
                                     _fmt(base - passo, inteiro)))
                mais.append(self._b(f"+{_compact(passo, inteiro)}", "set", indice,
                                    _fmt(base + passo, inteiro)))
            # Decrescente à esquerda, crescente à direita: a ordem espelha uma régua.
            rows.append(list(reversed(menos)) + mais)
        return rows

    def _render_confirm(self) -> Tuple[str, dict]:
        indice, valor, atual = getattr(self, "_pending", (0, "", ""))
        key = key_at(indice) or "?"
        lang = language()
        crumb = self._crumb(key if key in registry.SETTINGS else None)
        linhas = [crumb, "", f"⚠ <b>{_t('confirm_title', lang)}</b>", "",
                  f"<b>{_short(key)}</b>",
                  f"<code>{atual}</code>  →  <code>{valor}</code>", "",
                  f"<i>{registry.describe(key, lang)}</i>" if key in registry.SETTINGS else "",
                  "", _t("confirm_body", lang)]
        rows = [[self._b(f"✔ {_t('confirm_btn', lang)}: {atual} → {valor}",
                         "yes", indice, valor)],
                self._footer()]
        return "\n".join(linhas), {"inline_keyboard": rows}

    def _render_result(self) -> Tuple[str, dict]:
        resultado = getattr(self, "_result", None)
        if resultado is None:
            return self._render_home()
        marca = "✅" if resultado.ok else "✖"
        crumb = self._crumb(resultado.key if resultado.key in registry.SETTINGS else None)
        linhas = [crumb, "", f"{marca} <b>{_short(resultado.key)}</b>", "", resultado.detail]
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
