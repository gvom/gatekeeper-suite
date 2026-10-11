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

# Idioma-PADRÃO do produto (pedido do dono, 2026-08-20): instalação sem
# GATEKEEPER_UI_LANGUAGE gravada fala inglês. Quem configurou continua respeitado —
# `language()` consulta o valor efetivo antes de cair aqui.
DEFAULT = "en"
# Língua-FONTE dos catálogos: papel separado do DEFAULT de propósito. Toda chave nasce
# em pt (os testes "pt idêntico" prendem isso), então tradução ausente cai no pt — o
# fallback de tradução não pode seguir o idioma do produto, senão chave sem `en`
# devolveria a chave crua.
SOURCE = "pt"
SUPPORTED = ("pt", "en")


def language(*, cwd: str = "", override: Optional[str] = None) -> str:
    """Idioma em vigor.

    A ordem é a do resto da suíte: registro (que já considera `settings.json`, projeto e sessão),
    depois ambiente, depois o padrão do produto (`en`). Idioma desconhecido cai no padrão em
    silêncio — recusar aqui deixaria a interface sem texto por causa de um valor de configuração.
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
    """Uma entrada do catálogo, no idioma pedido, com fallback para a FONTE (pt) e depois a chave.

    Chave inexistente devolve a própria chave em vez de levantar: um rótulo estranho na tela é
    recuperável, uma exceção no caminho de decisão do guardião não é.
    """
    entrada = catalog.get(key)
    if not isinstance(entrada, dict):
        return key
    # Fallback pela FONTE (pt), não pelo padrão do produto: com DEFAULT=en, uma chave
    # ainda sem tradução devolveria a chave crua na tela.
    texto = entrada.get(lang) or entrada.get(SOURCE) or key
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
    "btn_url_done": {"pt": "✔ Já concluí no navegador", "en": "✔ Done in the browser"},
    # Arco C: unico rotulo novo da Mini App no chat (a linha aditiva de teclado).
    "btn_open_miniapp": {"pt": "📱 Abrir na Mini App", "en": "📱 Open in Mini App"},

    # Botões do modo autônomo (P06): ações de ESTADO, sem "Allow +" — mudar autônomo/piso
    # não decide mais a permissão; a decisão terminal fica só com Allow/Deny/Local.
    # O espaço duplo depois do ícone é intencional: no cliente do Telegram um único espaço
    # deixa emoji e texto colados dentro da cápsula do botão.
    "btn_auto_on": {"pt": "🤖  Autônomo", "en": "🤖  Autonomous"},
    "btn_auto_off": {"pt": "🚫  Sair do autônomo",
                     "en": "🚫  Leave autonomous"},
    # `icon` varia com o destino (⬆ subir, ⬇ descer, ⚠ subir para 'open') e por isso entra como
    # parâmetro: um rótulo por direção multiplicaria as chaves sem mudar a frase.
    "btn_floor_to": {"pt": "{icon}  piso {floor}",
                     "en": "{icon}  {floor} floor"},

    "outcome_allow": {"pt": "✅ Aprovado por você", "en": "✅ Approved by you"},
    "outcome_deny": {"pt": "❌ Negado por você", "en": "❌ Denied by you"},
    "outcome_local": {"pt": "🤔 Você pediu decisao local", "en": "🤔 You asked to decide locally"},
    # P06: os desfechos dos códigos de estado (A/U/B/C) saíram do fechamento da mensagem —
    # clique de estado não decide nem encerra; o resultado vai no answerCallbackQuery.
    # ── Acks do laço de pesca (revisão i18n 2026-08-20): eram hardcoded desde antes
    # do P06; o dono pediu cobertura total do que ele lê. pt idêntico ao literal antigo.
    "ack_already_resolved": {"pt": "Já resolvida", "en": "Already resolved"},
    "ack_received": {"pt": "Recebido pelo Guardian", "en": "Received by the Guardian"},
    "ack_state_duplicate": {"pt": "Já aplicado ou pedido resolvido",
                            "en": "Already applied or request resolved"},
    "ack_state_unavailable": {"pt": "Nao consegui registrar agora; toque de novo",
                              "en": "Could not record it now; tap again"},
    "ack_auto_on": {
        "pt": "🤖 Autonomo ATIVADO (sessao {sid}, expira em ~{min} min). Decida: Allow/Deny/Local.",
        "en": "🤖 Autonomous ENABLED (session {sid}, expires in ~{min} min). Decide: Allow/Deny/Local."},
    "ack_auto_on_noexp": {
        "pt": "🤖 Autonomo ATIVADO (so nesta sessao {sid}). Decida: Allow/Deny/Local.",
        "en": "🤖 Autonomous ENABLED (this session {sid} only). Decide: Allow/Deny/Local."},
    "ack_auto_on_fail": {"pt": "Falha ao ativar o autonomo: {msg}",
                         "en": "Failed to enable autonomous: {msg}"},
    "ack_auto_on_error": {"pt": "Falha ao ativar: {err}", "en": "Failed to enable: {err}"},
    "ack_auto_still_on": {"pt": "⚠ O modo autonomo NAO desligou",
                          "en": "⚠ Autonomous mode did NOT turn off"},
    "ack_auto_off": {"pt": "🚫 Autonomo DESLIGADO. Decida: Allow/Deny/Local.",
                     "en": "🚫 Autonomous DISABLED. Decide: Allow/Deny/Local."},
    "ack_auto_off_error": {"pt": "Falha ao desligar: {err}", "en": "Failed to disable: {err}"},
    "ack_floor_moved": {"pt": "{icon} Piso agora: {floor}. Decida: Allow/Deny/Local.",
                        "en": "{icon} Floor now: {floor}. Decide: Allow/Deny/Local."},
    "ack_floor_stuck": {"pt": "Piso segue {floor} — {motivo}",
                        "en": "Floor stays {floor} — {motivo}"},

    # ── Formulário de pergunta (AskUserQuestion) ──
    "question_title": {"pt": "Claude precisa de uma decisão",
                       "en": "Claude needs a decision"},
    "question_default_header": {"pt": "Decisão", "en": "Decision"},
    "question_progress": {"pt": "Pergunta {i} de {n}", "en": "Question {i} of {n}"},
    "question_nth": {"pt": "Pergunta {i}", "en": "Question {i}"},
    "question_multi_hint": {"pt": "Marque quantas quiser e toque em Confirmar.",
                            "en": "Pick as many as you want and tap Confirm."},
    "question_done_title": {"pt": "Decisão respondida", "en": "Decision answered"},

    # ── Respostas `gk` no chat (terminal) ──
    "gk_session_read_error": {"pt": "[ERRO] nao foi possivel ler a sessao: {err}",
                              "en": "[ERROR] could not read the session: {err}"},
    "gk_no_session": {"pt": "[!] Nenhuma sessao ativa. Rode um comando no Claude Code primeiro.",
                      "en": "[!] No active session. Run a command in Claude Code first."},
    "gk_auto_on_not_persisted": {
        "pt": "[ERRO] o modo autonomo nao persistiu; segue inativo. Verifique permissao de escrita em {path}.",
        "en": "[ERROR] autonomous mode did not persist; still off. Check write permission on {path}."},
    "gk_auto_on_ok": {
        "pt": "[OK] Modo autonomo ATIVADO (sessao {sid}{ttl}) -- piso '{floor}': {legend}. Troque com 'gk floor <nivel>'.",
        "en": "[OK] Autonomous mode ENABLED (session {sid}{ttl}) -- floor '{floor}': {legend}. Change it with 'gk floor <level>'."},
    "gk_auto_ttl": {"pt": " (expira em ~{min} min)", "en": " (expires in ~{min} min)"},
    "gk_auto_off_not_persisted": {
        "pt": "[ERRO] o modo autonomo NAO desligou; segue ATIVO. Verifique permissao de escrita em {path}.",
        "en": "[ERROR] autonomous mode did NOT turn off; still ACTIVE. Check write permission on {path}."},
    "gk_auto_off_ok": {"pt": "[OK] Modo autonomo DESATIVADO para a sessao {sid}.",
                       "en": "[OK] Autonomous mode DISABLED for session {sid}."},
    "gk_auto_status": {"pt": "Modo autonomo: {estado} (sessao {sid}) | piso '{floor}'.",
                       "en": "Autonomous mode: {estado} (session {sid}) | floor '{floor}'."},
    "gk_state_on": {"pt": "ATIVO", "en": "ACTIVE"},
    "gk_state_off": {"pt": "inativo", "en": "off"},
    "gk_floor_show": {"pt": "Piso atual: '{floor}' -- {legend}.\nNiveis: {niveis}",
                      "en": "Current floor: '{floor}' -- {legend}.\nLevels: {niveis}"},
    "gk_floor_set": {"pt": "[OK] Piso de execucao definido: '{floor}' -- {legend}.",
                     "en": "[OK] Execution floor set: '{floor}' -- {legend}."},
    "gk_floor_pinned": {
        "pt": "[!] Piso fixado em .gatekeeper-suite.json ('{floor}'); a sessao nao pode sobrepor.",
        "en": "[!] Floor pinned by .gatekeeper-suite.json ('{floor}'); the session cannot override it."},
    "gk_floor_at_edge": {"pt": "[!] Piso ja esta no {extremo} ('{floor}').",
                         "en": "[!] Floor is already at the {extremo} ('{floor}')."},
    "gk_edge_max": {"pt": "maximo", "en": "maximum"},
    "gk_edge_min": {"pt": "minimo", "en": "minimum"},
    "gk_floor_not_persisted": {
        "pt": "[ERRO] o piso nao persistiu; segue '{floor}'. Verifique permissao de escrita em {path}.",
        "en": "[ERROR] the floor did not persist; still '{floor}'. Check write permission on {path}."},
    "gk_floor_shifted": {"pt": "[OK] Piso {verbo} para '{floor}' -- {legend}.",
                         "en": "[OK] Floor {verbo} to '{floor}' -- {legend}."},
    "gk_verb_up": {"pt": "subiu", "en": "went up"},
    "gk_verb_down": {"pt": "desceu", "en": "went down"},
    "gk_no_session_short": {"pt": "[!] Nenhuma sessao ativa.", "en": "[!] No active session."},
    "floor_legend_strict": {
        "pt": "resolve o rotineiro; para em exfiltracao, segredos, sudo/sistema e destruicao fora do projeto",
        "en": "handles the routine; stops at exfiltration, secrets, sudo/system and destruction outside the project"},
    "floor_legend_balanced": {
        "pt": "resolve mais; para so em exfiltracao e destruicao fora do projeto",
        "en": "handles more; stops only at exfiltration and destruction outside the project"},
    "floor_legend_open": {
        "pt": "resolve tudo, exceto mudanca no estado do proprio guard -- use com consciencia",
        "en": "handles everything except changes to the guard's own state -- use consciously"},
    "gk_help_title": {"pt": "Gatekeeper -- comandos (digite no chat):",
                      "en": "Gatekeeper -- commands (type in the chat):"},
    "gk_help_status": {"pt": "  gk status              visao geral (backend, uso, piso)",
                       "en": "  gk status              overview (backend, usage, floor)"},
    "gk_help_auto_on": {"pt": "  gk auto on [nivel]     liga o modo autonomo (default: strict)",
                        "en": "  gk auto on [level]     enables autonomous mode (default: strict)"},
    "gk_help_auto_off": {"pt": "  gk auto off | status   desliga / consulta",
                         "en": "  gk auto off | status   disables / shows"},
    "gk_help_floor": {"pt": "  gk floor [nivel|up]    mostra, troca ou sobe um nivel do piso de execucao",
                      "en": "  gk floor [level|up]    shows, sets or raises the execution floor one level"},
    "gk_help_live": {"pt": "  gk live on|off|status  espelho do terminal no Telegram (1 msg por sessao)",
                     "en": "  gk live on|off|status  terminal mirror on Telegram (1 msg per session)"},
    "gk_help_help": {"pt": "  gk help                esta ajuda", "en": "  gk help                this help"},
    "gk_help_floors_title": {"pt": "Pisos de execucao (modo autonomo):",
                             "en": "Execution floors (autonomous mode):"},
    "gk_help_aliases": {"pt": "Aliases: 1/2/3, safe->strict, yolo|unsafe->open",
                        "en": "Aliases: 1/2/3, safe->strict, yolo|unsafe->open"},
    "gk_status_title": {"pt": "📊 Gatekeeper — status", "en": "📊 Gatekeeper — status"},
    "gk_status_backend": {"pt": "  Backend: {backend} | cadeia: {chain}",
                          "en": "  Backend: {backend} | chain: {chain}"},
    "gk_status_none": {"pt": "(nenhuma)", "en": "(none)"},
    "gk_status_usage_unavailable": {"pt": "  Uso: indisponivel ({err})",
                                    "en": "  Usage: unavailable ({err})"},
    "gk_status_usage": {"pt": "  Uso {label}: {pct}% (reset {reset})",
                        "en": "  Usage {label}: {pct}% (reset {reset})"},
    "gk_status_auto": {"pt": "  Modo autonomo: {estado} | piso '{floor}' ({legend})",
                       "en": "  Autonomous mode: {estado} | floor '{floor}' ({legend})"},
    "gk_live_usage": {"pt": "uso: gk live on|off|status", "en": "usage: gk live on|off|status"},
    "gk_live_status_on": {"pt": "[LIVE] ativo — cada sessao mantem sua mensagem no Telegram",
                          "en": "[LIVE] active — each session keeps its own Telegram message"},
    "gk_live_status_off": {"pt": "[LIVE] inativo", "en": "[LIVE] off"},
    "gk_live_write_fail": {"pt": "[LIVE] falha ao gravar o toggle: {err}",
                           "en": "[LIVE] failed to write the toggle: {err}"},
    "gk_live_env_wins": {
        "pt": "[LIVE] toggle gravado ({sub}), mas GATEKEEPER_LIVE={env!r} esta exportada e vence ate sair do ambiente",
        "en": "[LIVE] toggle written ({sub}), but GATEKEEPER_LIVE={env!r} is exported and wins until it leaves the environment"},
    "gk_live_on": {"pt": "[LIVE] ligado — espelho por sessao no Telegram",
                   "en": "[LIVE] on — per-session mirror on Telegram"},
    "gk_live_off": {"pt": "[LIVE] desligado", "en": "[LIVE] off"},

    # ── Motivos de decisão: literais fixos (o texto do LLM segue a nota de idioma
    # nos prompts; ver _llm_lang_note no gatekeeper). Marcadores estruturais como
    # [FAIL-OPEN]/[CONTEUDO] ficam nos dois idiomas — _INFRA_REASON_MARKS cobre ambos.
    "reason_remote_allow": {"pt": "[REMOTE] aprovado remotamente pelo dono",
                            "en": "[REMOTE] approved remotely by the owner"},
    "reason_remote_deny": {"pt": "[REMOTE] negado remotamente pelo dono",
                           "en": "[REMOTE] denied remotely by the owner"},
    "reason_remote_local": {"pt": "[REMOTE] dono pediu decisao local",
                            "en": "[REMOTE] owner asked to decide locally"},
    "reason_remote_unknown": {"pt": "[REMOTE] resposta desconhecida",
                              "en": "[REMOTE] unknown response"},
    "reason_reused": {"pt": "{reason} (reusada no re-ask da regra nativa)",
                      "en": "{reason} (reused on the native rule re-ask)"},
    "reason_edit_safe": {
        "pt": "[Edicao segura] cosmetica ou arquivo novo sem conteudo perigoso",
        "en": "[Safe edit] cosmetic or new file without dangerous content"},
    "reason_edit_project": {
        "pt": "[Edicao no projeto] arquivo nao-sensivel, analise estatica passou",
        "en": "[Project edit] non-sensitive file, static analysis passed"},
    "reason_content_deny": {
        "pt": "[CONTEUDO] o script faz o que nao deveria ({feicoes}): {motivos}",
        "en": "[CONTEUDO] the script does what it should not ({feicoes}): {motivos}"},
    "reason_content_allow": {
        "pt": "[CONTEUDO] conteudo conferido e alinhado ao objetivo: {motivos}",
        "en": "[CONTEUDO] content checked and aligned with the goal: {motivos}"},
    "reason_content_floor": {
        "pt": "[CONTEUDO] conteudo conferido, mas o piso nao libera esta acao (dai o risco exibido): {motivos}",
        "en": "[CONTEUDO] content checked, but the floor does not clear this action (hence the risk shown): {motivos}"},
    "reason_content_unclear": {"pt": "[CONTEUDO] analise inconclusiva: {motivos}",
                               "en": "[CONTEUDO] inconclusive analysis: {motivos}"},
    "reason_no_detail": {"pt": "sem detalhe", "en": "no detail"},
    "reason_content_uncorroborated": {
        "pt": ("[CONTEUDO] a analise apontou risco, mas a analise estatica do comando nao "
               "encontrou a feicao correspondente (tier '{tier}'): {motivos}"),
        "en": ("[CONTEUDO] the analysis flagged risk, but static analysis of the command "
               "found no matching feature (tier '{tier}'): {motivos}")},
    "reason_backend_preliminary": {
        "pt": "{nota} | opiniao preliminar do backend: {reason}",
        "en": "{nota} | backend's preliminary opinion: {reason}"},
    "reason_failopen": {
        "pt": "[FAIL-OPEN] sem veredito de LLM; comando de risco {tier} auto-aprovado ({detail})",
        "en": "[FAIL-OPEN] no LLM verdict; {tier}-risk command auto-approved ({detail})"},
    "reason_exhausted": {
        "pt": "sem veredito de LLM e risco {tier}; confirmacao necessaria ({detail})",
        "en": "no LLM verdict and {tier} risk; confirmation required ({detail})"},
    "reason_chain_exhausted": {"pt": "cadeia esgotada", "en": "chain exhausted"},
    "reason_native_ask": {
        "pt": "{reason} | [NATIVA] a plataforma exige decisao para esta chamada (regra 'ask' sobrepoe o allow do hook)",
        "en": "{reason} | [NATIVA] the platform requires a decision for this call (an 'ask' rule overrides the hook's allow)"},
    "reason_question_free": {
        "pt": "[QUESTION] decisao interativa liberada (sem efeito colateral)",
        "en": "[QUESTION] interactive decision released (no side effects)"},
    "reason_question_answered": {"pt": "[QUESTION] respondido pelo dono via Telegram",
                                 "en": "[QUESTION] answered by the owner via Telegram"},
    "hint_autonomous": {
        "pt": ("\n💡 Para nao perguntar mais nesta sessao (acoes de risco alto/vetado continuam "
               "pedindo):\n   • digite no chat:  gk auto on\n"
               "   • ou rode nesta sessao (prefixo !):  !python \"{path}\" autonomous on"),
        "en": ("\n💡 To stop asking in this session (high/vetoed-risk actions still ask):\n"
               "   • type in the chat:  gk auto on\n"
               "   • or run in this session (! prefix):  !python \"{path}\" autonomous on")},

    # P09 (revisão da sessão): mensagem NOVA de Telegram segue o padrão do catálogo —
    # o rótulo nasceu hardcoded e destoava do fluxo de permissão.
    "plan_ready_notice": {
        "pt": "📋 Sessao {sid} ({projeto}): plano pronto — aguardando sua aprovacao no terminal",
        "en": "📋 Session {sid} ({projeto}): plan ready — waiting for your approval in the terminal"},
    "answered_terminal": {"pt": "⌨️ Respondido no terminal", "en": "⌨️ Answered in the terminal"},
    "expired_terminal": {"pt": "⏳ Expirada — responda no terminal",
                         "en": "⏳ Expired — answer in the terminal"},

    "elicit_header": {"pt": "<b>Um servidor MCP pede confirmação</b>",
                      "en": "<b>An MCP server asks for confirmation</b>"},
    "elicit_server": {"pt": "Servidor", "en": "Server"},
    "elicit_tool": {"pt": "Ferramenta", "en": "Tool"},

    # Rodada 7: resposta autonoma ao AskUserQuestion e aviso de terminal esperando.
    "reason_question_autonomous": {"pt": "[QUESTION] respondido pelo modo autonomo ({fonte})",
                                   "en": "[QUESTION] answered by autonomous mode ({fonte})"},
    "question_autonomous_notice": {
        "pt": "🤖 Sessao {sid} ({projeto}): o modo autonomo respondeu por voce\n{linhas}",
        "en": "🤖 Session {sid} ({projeto}): autonomous mode answered for you\n{linhas}"},
    "terminal_waiting_notice": {
        "pt": "⌨️ Sessao {sid} ({projeto}): o terminal esta esperando voce — {mensagem}",
        "en": "⌨️ Session {sid} ({projeto}): the terminal is waiting for you — {mensagem}"},
    "terminal_waiting_elicitation": {
        "pt": ("⌨️ Sessao {sid} ({projeto}): o pedido MCP expirou no Telegram "
               "e agora espera no terminal — {mensagem}"),
        "en": ("⌨️ Session {sid} ({projeto}): the MCP request expired on Telegram "
               "and is now waiting in the terminal — {mensagem}")},
}

# Catálogo do `settings_writer` (revisão i18n 2026-08-20): os `detail` aparecem no
# /config do Telegram e no CLI `configure`. Catálogo PRÓPRIO de propósito: as chaves
# do GATEKEEPER exigem espelho no fallback do hook (teste chave-a-chave), e estas só
# existem dentro de `suite_core` — espelhá-las lá seria peso morto no arquivo único.
# Nota registrada: o `detail` também vai à auditoria (config-audit.jsonl), que passa
# a acompanhar o idioma vigente no momento da alteração.
CONFIG_WRITER = {
    "cw_unauthorized": {"pt": "chat nao autorizado", "en": "unauthorized chat"},
    "cw_busy": {"pt": "outra alteracao em andamento; tente de novo",
                "en": "another change in progress; try again"},
    "cw_write_fail": {"pt": "falha ao gravar: {err}", "en": "failed to write: {err}"},
    "cw_rollback_ok": {"pt": " — rollback aplicado", "en": " — rollback applied"},
    "cw_rollback_fail": {"pt": " — rollback FALHOU", "en": " — rollback FAILED"},
    "cw_not_persisted": {"pt": "a alteracao nao persistiu; segue '{val}'",
                         "en": "the change did not persist; still '{val}'"},
    "cw_applied": {"pt": "aplicado: {de} → {para}", "en": "applied: {de} → {para}"},
    "cw_shadowed": {
        "pt": " — sem efeito enquanto a variavel de ambiente {chave} estiver exportada no processo",
        "en": " — no effect while the {chave} environment variable is exported in the process"},
    "cw_needs_restart": {"pt": " — requer reiniciar o daemon do governor",
                         "en": " — requires restarting the governor daemon"},
    "cw_takes_effect": {"pt": " — vale na proxima chamada de ferramenta",
                        "en": " — takes effect on the next tool call"},
    "cw_unknown_key": {"pt": "chave desconhecida: {chave}", "en": "unknown key: {chave}"},
    "cw_removed": {"pt": "removida; volta ao default do registry",
                   "en": "removed; back to the registry default"},
    "cw_absent": {"pt": "nao estava no settings; nada a remover",
                  "en": "was not in settings; nothing to remove"},
    "cw_remove_fail": {"pt": "falha ao remover: {err}", "en": "failed to remove: {err}"},
    "cw_undo_invalid": {"pt": "entrada de auditoria invalida",
                        "en": "invalid audit entry"},
    "cw_undo_nothing": {"pt": "alteracao nao aplicada; nada a desfazer",
                        "en": "change was not applied; nothing to undo"},
    "cw_undo_masked": {
        "pt": "valor anterior esta mascarado na auditoria; desfazer escreveria a mascara",
        "en": "previous value is masked in the audit; undoing would write the mask"},
}

# Catálogo do `plan_review` (Rodada 4, dívida registrada no Arco C: este módulo é de outro
# arco (B) e nunca ganhou i18n quando o resto da UX remota ganhou). `pt` reproduz exatamente o
# texto anterior de `plan_review/telegram.py`.
PLAN_REVIEW = {
    "pr_header": {"pt": "📋 Plano aguardando sua decisão",
                  "en": "📋 Plan awaiting your decision"},
    "pr_round_info": {"pt": "Rodada {round} · hash {hash} · {chars} caracteres",
                       "en": "Round {round} · hash {hash} · {chars} characters"},
    "pr_origin": {"pt": "Origem: {goal_hint}", "en": "Origin: {goal_hint}"},
    "pr_truncated": {"pt": "\n\n… plano truncado aqui.", "en": "\n\n… plan truncated here."},
    "pr_complete_at": {"pt": "\nCompleto em: {path}", "en": "\nFull plan at: {path}"},
    "pr_btn_execute": {"pt": "▶ Executar", "en": "▶ Run"},
    "pr_btn_modify": {"pt": "✏ Modificar", "en": "✏ Modify"},
    "pr_btn_auto_review": {"pt": "🔍 Auto revisar", "en": "🔍 Auto review"},
    "pr_modify_prompt": {
        "pt": "✏ Escreva o que deve mudar no plano. A execução continua bloqueada até você "
              "responder.",
        "en": "✏ Write what should change in the plan. Execution stays blocked until you "
              "reply."},
}
