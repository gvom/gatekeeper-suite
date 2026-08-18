"""Resolução de idioma e tradução, num lugar só.

`GATEKEEPER_UI_LANGUAGE` já existia e governava **apenas** a tela de configuração do Telegram. As
mensagens que mais aparecem — pedido de permissão do guardião, botões, desfechos — estavam fixas em
português, então mudar o idioma produzia uma tela em inglês e um pedido em português na mesma
conversa.

O problema secundário era de estrutura: `config_ui`, `suggestion_ui`, `stop_verifier` e
`session_status` já tinham cada um o seu dicionário **e a sua própria chamada de resolução**. Um
quinto dicionário no guardião não seria mais um dicionário, seria a quinta cópia da mesma decisão.
Aqui a resolução e o encadeamento de fallback ficam centralizados; os catálogos continuam perto das
suas superfícies, porque texto é domínio de quem o escreve.

## O contrato de compatibilidade

`pt` é o padrão e **todo texto em `pt` é idêntico ao que já existia**, caractere por caractere. Isso
não é elegância: há testes que comparam mensagem literal, e a suíte já quebrou por isso nesta base.
Tradução ausente cai no `pt` em vez de virar vazio ou `KeyError` — mensagem faltando é pior que
mensagem no idioma errado, porque uma decisão sem texto não é decisão.
"""
from __future__ import annotations

import os
from typing import Callable, Dict, Optional

DEFAULT = "pt"
SUPPORTED = ("pt", "en")


def language(*, cwd: str = "", override: Optional[str] = None) -> str:
    """Idioma em vigor.

    A ordem é a do resto da suíte: registro (que já considera `settings.json`, projeto e sessão),
    depois ambiente, depois o padrão. Idioma desconhecido vira `pt` em silêncio — recusar aqui
    deixaria a interface sem texto por causa de um valor de configuração.
    """
    if override:
        candidato = str(override).strip().lower()
        if candidato in SUPPORTED:
            return candidato
    try:
        from .config_registry import effective
        valor, _origem = effective("GATEKEEPER_UI_LANGUAGE", cwd=cwd)
        candidato = str(valor or "").strip().lower()
        if candidato in SUPPORTED:
            return candidato
    except Exception:
        pass
    candidato = os.getenv("GATEKEEPER_UI_LANGUAGE", "").strip().lower()
    return candidato if candidato in SUPPORTED else DEFAULT


def translate(catalog: Dict[str, Dict[str, str]], key: str, *, lang: str = DEFAULT,
              **formato) -> str:
    """Uma entrada do catálogo, no idioma pedido, com fallback para `pt` e depois para a chave.

    Chave inexistente devolve a própria chave em vez de levantar: um rótulo estranho na tela é
    recuperável, uma exceção no caminho de decisão do guardião não é.
    """
    entrada = catalog.get(key)
    if not isinstance(entrada, dict):
        return key
    texto = entrada.get(lang) or entrada.get(DEFAULT) or key
    if not formato:
        return texto
    try:
        return texto.format(**formato)
    except (KeyError, IndexError, ValueError):
        # Placeholder faltando não pode apagar o texto: melhor o rótulo cru que nada.
        return texto


def translator(catalog: Dict[str, Dict[str, str]], *, lang: Optional[str] = None,
               cwd: str = "") -> Callable[..., str]:
    """Fecha um catálogo sobre um idioma. Resolve uma vez, não a cada rótulo."""
    idioma = lang if lang in SUPPORTED else language(cwd=cwd)

    def t(key: str, **formato) -> str:
        return translate(catalog, key, lang=idioma, **formato)

    t.lang = idioma  # type: ignore[attr-defined]
    return t


# ─── catálogo do guardião: o que chega no seu celular ────────────────────────
# `pt` reproduz exatamente o texto anterior. Qualquer divergência aqui é regressão visível, e há
# teste comparando com os literais de antes.
GATEKEEPER = {
    "ask_header": {"pt": "🛡 Guardian pede confirmacao",
                   "en": "🛡 Guardian needs confirmation"},
    "ask_tool": {"pt": "Ferramenta", "en": "Tool"},
    # Sessão de origem + estado do autonômo DAQUELA sessão (P02, decisão do dono 2026-08-18):
    # com várias sessões pedindo ao mesmo chat, sem esta linha o dono não sabe de onde veio o
    # pedido nem que o autonômo que ativou vale só para uma delas.
    "ask_session": {"pt": "Sessao", "en": "Session"},
    "ask_auto_on": {"pt": "autonomo: ativo, piso {floor} · expira ~{min}min",
                    "en": "autonomous: on, {floor} floor · expires ~{min}min"},
    "ask_auto_on_noexp": {"pt": "autonomo: ativo, piso {floor}",
                          "en": "autonomous: on, {floor} floor"},
    "ask_auto_off": {"pt": "autonomo: inativo", "en": "autonomous: off"},
    "ask_risk": {"pt": "Risco", "en": "Risk"},
    "ask_reason": {"pt": "Motivo", "en": "Reason"},

    "btn_allow": {"pt": "✅ Allow", "en": "✅ Allow"},
    "btn_deny": {"pt": "❌ Deny", "en": "❌ Deny"},
    "btn_local": {"pt": "🤔 Local", "en": "🤔 Local"},
    "btn_terminal": {"pt": "⌨️ Terminal", "en": "⌨️ Terminal"},
    "btn_confirm": {"pt": "✔ Confirmar", "en": "✔ Confirm"},
    "btn_terminal_short": {"pt": "✖ Terminal", "en": "✖ Terminal"},
    "btn_accept": {"pt": "✔ Aceitar", "en": "✔ Accept"},
    "btn_decline": {"pt": "✖ Recusar", "en": "✖ Decline"},

    # Botões do modo autônomo. O espaço duplo depois do ícone é intencional: no cliente do
    # Telegram um único espaço deixa emoji e texto colados dentro da cápsula do botão.
    "btn_auto_on": {"pt": "🤖  Allow + Autônomo", "en": "🤖  Allow + Autonomous"},
    "btn_auto_off": {"pt": "🚫  Allow + sair do autônomo",
                     "en": "🚫  Allow + leave autonomous"},
    # `icon` varia com o destino (⬆ subir, ⬇ descer, ⚠ subir para 'open') e por isso entra como
    # parâmetro: um rótulo por direção multiplicaria as chaves sem mudar a frase.
    "btn_floor_to": {"pt": "{icon}  Allow + piso {floor}",
                     "en": "{icon}  Allow + {floor} floor"},

    "outcome_allow": {"pt": "✅ Aprovado por você", "en": "✅ Approved by you"},
    "outcome_deny": {"pt": "❌ Negado por você", "en": "❌ Denied by you"},
    "outcome_local": {"pt": "🤔 Você pediu decisao local", "en": "🤔 You asked to decide locally"},
    "outcome_auto": {"pt": "🤖 Aprovado + modo autonomo ATIVADO",
                     "en": "🤖 Approved + autonomous mode ENABLED"},
    # Variante com ESCOPO, usada pelo callback do botão (P02, relato de 2026-08-18): sem "só
    # nesta sessão X, expira ~N min" no desfecho, o dono ativava numa sessão e estranhava outra
    # pedir de novo. Chave separada da simples: o mapa default de desfechos resolve sem kwargs
    # e um {scope} obrigatório ali quebraria o fallback.
    "outcome_auto_scoped": {
        "pt": "🤖 Aprovado + modo autonomo ATIVADO (so nesta sessao {sid}, expira em ~{min} min)",
        "en": "🤖 Approved + autonomous mode ENABLED (this session {sid} only, expires in ~{min} min)"},
    "outcome_auto_scoped_noexp": {
        "pt": "🤖 Aprovado + modo autonomo ATIVADO (so nesta sessao {sid})",
        "en": "🤖 Approved + autonomous mode ENABLED (this session {sid} only)"},
    "outcome_floor": {"pt": "⬆ Aprovado + piso elevado", "en": "⬆ Approved + floor raised"},
    "outcome_floor_down": {"pt": "⬇ Aprovado + piso reduzido",
                           "en": "⬇ Approved + floor lowered"},
    "outcome_auto_off": {"pt": "🚫 Aprovado + modo autônomo DESLIGADO",
                         "en": "🚫 Approved + autonomous mode DISABLED"},
    "answered_terminal": {"pt": "⌨️ Respondido no terminal", "en": "⌨️ Answered in the terminal"},
    "expired_terminal": {"pt": "⏳ Expirada — responda no terminal",
                         "en": "⏳ Expired — answer in the terminal"},

    "elicit_header": {"pt": "<b>Um servidor MCP pede confirmação</b>",
                      "en": "<b>An MCP server asks for confirmation</b>"},
    "elicit_server": {"pt": "Servidor", "en": "Server"},
    "elicit_tool": {"pt": "Ferramenta", "en": "Tool"},
}
