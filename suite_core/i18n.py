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
    "ask_header": {"pt": "🛡 Guardian pede confirmação",
                   "en": "🛡 Guardian needs confirmation"},
    "ask_tool": {"pt": "Ferramenta", "en": "Tool"},
    # Sessão de origem + estado do autonômo DAQUELA sessão (P02, decisão do dono 2026-08-18):
    # com várias sessões pedindo ao mesmo chat, sem esta linha o dono não sabe de onde veio o
    # pedido nem que o autonômo que ativou vale só para uma delas.
    "ask_session": {"pt": "Sessão", "en": "Session"},
    "ask_auto_on_noexp": {"pt": "modo: {floor}",
                          "en": "mode: {floor}"},
    # Nomes dos tres modos (GATE-20261104-03). Internamente `balanced`/`open`; o dono le estes.
    "mode_manual": {"pt": "Manual", "en": "Manual"},
    "mode_auto": {"pt": "Autônomo", "en": "Autonomous"},
    "mode_total": {"pt": "Autônomo total", "en": "Full autonomous"},
    "ask_auto_off": {"pt": "modo: Manual", "en": "mode: Manual"},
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
    # `⚠` marca o modo que resolve tudo: nenhum botão de estado leva cor, e o ícone é o que o
    # distingue do Autônomo.
    "btn_auto_total": {"pt": "⚠  Autônomo total", "en": "⚠  Full autonomous"},
    "btn_auto_off": {"pt": "🚫  Manual",
                     "en": "🚫  Manual"},

    "outcome_allow": {"pt": "✅ Aprovado por você", "en": "✅ Approved by you"},
    "outcome_deny": {"pt": "❌ Negado por você", "en": "❌ Denied by you"},
    "outcome_local": {"pt": "🤔 Você pediu decisão local", "en": "🤔 You asked to decide locally"},
    # P06: os desfechos dos códigos de estado (A/U/B/C) saíram do fechamento da mensagem —
    # clique de estado não decide nem encerra; o resultado vai no answerCallbackQuery.
    # ── Acks do laço de pesca (revisão i18n 2026-08-20): eram hardcoded desde antes
    # do P06; o dono pediu cobertura total do que ele lê. pt idêntico ao literal antigo.
    "ack_already_resolved": {"pt": "Já resolvida", "en": "Already resolved"},
    "ack_received": {"pt": "Recebido pelo Guardian", "en": "Received by the Guardian"},
    "ack_state_duplicate": {"pt": "Já aplicado ou pedido resolvido",
                            "en": "Already applied or request resolved"},
    "ack_state_unavailable": {"pt": "Não consegui registrar agora; toque de novo",
                              "en": "Could not record it now; tap again"},
    "ack_mode_now": {
        "pt": "{icon} Modo agora: {mode} (só nesta sessão {sid}). Decida: Allow/Deny/Local.",
        "en": "{icon} Mode now: {mode} (this session {sid} only). Decide: Allow/Deny/Local."},
    "ack_auto_on_fail": {"pt": "Falha ao ativar o autônomo: {msg}",
                         "en": "Failed to enable autonomous: {msg}"},
    "ack_auto_on_error": {"pt": "Falha ao ativar: {err}", "en": "Failed to enable: {err}"},
    "ack_auto_still_on": {"pt": "⚠ O modo autônomo NÃO desligou",
                          "en": "⚠ Autonomous mode did NOT turn off"},
    "ack_auto_off": {"pt": "🚫 Modo agora: Manual. Decida: Allow/Deny/Local.",
                     "en": "🚫 Mode now: Manual. Decide: Allow/Deny/Local."},
    "ack_auto_off_error": {"pt": "Falha ao desligar: {err}", "en": "Failed to disable: {err}"},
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
    "gk_session_read_error": {"pt": "[ERRO] não foi possível ler a sessão: {err}",
                              "en": "[ERROR] could not read the session: {err}"},
    "gk_no_session": {"pt": "[!] Nenhuma sessão ativa. Rode um comando no Claude Code primeiro.",
                      "en": "[!] No active session. Run a command in Claude Code first."},
    "gk_auto_on_not_persisted": {
        "pt": "[ERRO] o modo autônomo não persistiu; segue inativo. Verifique permissão de escrita em {path}.",
        "en": "[ERROR] autonomous mode did not persist; still off. Check write permission on {path}."},
    "gk_auto_on_ok": {
        "pt": "[OK] Modo autônomo ATIVADO (sessão {sid}{ttl}) -- piso '{floor}': {legend}. Troque com 'gk floor <nível>'.",
        "en": "[OK] Autonomous mode ENABLED (session {sid}{ttl}) -- floor '{floor}': {legend}. Change it with 'gk floor <level>'."},
    "gk_auto_off_not_persisted": {
        "pt": "[ERRO] o modo autônomo NÃO desligou; segue ATIVO. Verifique permissão de escrita em {path}.",
        "en": "[ERROR] autonomous mode did NOT turn off; still ACTIVE. Check write permission on {path}."},
    "gk_auto_off_ok": {"pt": "[OK] Modo autônomo DESATIVADO para a sessão {sid}.",
                       "en": "[OK] Autonomous mode DISABLED for session {sid}."},
    "gk_auto_status": {"pt": "Modo: {estado} (sessão {sid}) | piso '{floor}'.",
                       "en": "Mode: {estado} (session {sid}) | floor '{floor}'."},
    "auto_since": {"pt": " · ligado há {dur}", "en": " · on for {dur}"},
    "gk_floor_show": {"pt": "Piso atual: '{floor}' -- {legend}.\nNiveis: {niveis}",
                      "en": "Current floor: '{floor}' -- {legend}.\nLevels: {niveis}"},
    "gk_floor_set": {"pt": "[OK] Piso de execução definido: '{floor}' -- {legend}.",
                     "en": "[OK] Execution floor set: '{floor}' -- {legend}."},
    "gk_floor_pinned": {
        "pt": "[!] Piso fixado em .gatekeeper-suite.json ('{floor}'); a sessão não pode sobrepor.",
        "en": "[!] Floor pinned by .gatekeeper-suite.json ('{floor}'); the session cannot override it."},
    "gk_floor_at_edge": {"pt": "[!] Piso já está no {extremo} ('{floor}').",
                         "en": "[!] Floor is already at the {extremo} ('{floor}')."},
    "gk_edge_max": {"pt": "máximo", "en": "maximum"},
    "gk_edge_min": {"pt": "mínimo", "en": "minimum"},
    "gk_floor_not_persisted": {
        "pt": "[ERRO] o piso não persistiu; segue '{floor}'. Verifique permissão de escrita em {path}.",
        "en": "[ERROR] the floor did not persist; still '{floor}'. Check write permission on {path}."},
    "gk_floor_shifted": {"pt": "[OK] Piso {verbo} para '{floor}' -- {legend}.",
                         "en": "[OK] Floor {verbo} to '{floor}' -- {legend}."},
    "gk_verb_up": {"pt": "subiu", "en": "went up"},
    "gk_verb_down": {"pt": "desceu", "en": "went down"},
    "gk_no_session_short": {"pt": "[!] Nenhuma sessão ativa.", "en": "[!] No active session."},
    "floor_legend_balanced": {
        "pt": "resolve quase tudo; para só em exfiltração e destruição fora do projeto",
        "en": "handles almost everything; stops only at exfiltration and destruction outside the project"},
    "floor_legend_open": {
        "pt": "resolve tudo, exceto mudança no estado do próprio guard -- use com consciência",
        "en": "handles everything except changes to the guard's own state -- use consciously"},
    "gk_help_title": {"pt": "Gatekeeper -- comandos (digite no chat):",
                      "en": "Gatekeeper -- commands (type in the chat):"},
    "gk_help_status": {"pt": "  gk status              visão geral (backend, uso, piso)",
                       "en": "  gk status              overview (backend, usage, floor)"},
    "gk_help_auto_on": {"pt": "  gk auto on | total     liga o Autônomo ou o Autônomo total",
                        "en": "  gk auto on | total     enables Autonomous or Full autonomous"},
    "gk_help_auto_off": {"pt": "  gk auto off | status   desliga / consulta",
                         "en": "  gk auto off | status   disables / shows"},
    "gk_help_floor": {"pt": "  gk floor [nivel|up]    mostra, troca ou sobe um nível do piso de execução",
                      "en": "  gk floor [level|up]    shows, sets or raises the execution floor one level"},
    "gk_help_live": {"pt": "  gk live on|off|status  espelho do terminal no Telegram (1 msg por sessão; --aqui = só esta)",
                     "en": "  gk live on|off|status  terminal mirror on Telegram (1 msg per session; --here = this one)"},
    "gk_help_policy": {"pt": "  gk policy allow|deny   dá aval à política do projeto só nesta sessão, ou o retira",
                       "en": "  gk policy allow|deny   consents to the project policy in this session only, or withdraws it"},
    "gk_policy_fail": {"pt": "[POLÍTICA] Não consegui gravar a resposta ({err}). Nada mudou.",
                       "en": "[POLICY] Could not save the answer ({err}). Nothing changed."},
    "gk_help_help": {"pt": "  gk help                esta ajuda", "en": "  gk help                this help"},
    "gk_help_floors_title": {"pt": "Pisos de execução (modo autônomo):",
                             "en": "Execution floors (autonomous mode):"},
    "gk_help_aliases": {"pt": "Aliases: auto|1|2|strict->balanced, total|3|yolo->open",
                        "en": "Aliases: auto|1|2|strict->balanced, total|3|yolo->open"},
    "gk_status_title": {"pt": "📊 Gatekeeper — status", "en": "📊 Gatekeeper — status"},
    "gk_status_backend": {"pt": "  Backend: {backend} | cadeia: {chain}",
                          "en": "  Backend: {backend} | chain: {chain}"},
    "gk_status_none": {"pt": "(nenhuma)", "en": "(none)"},
    "gk_status_usage_unavailable": {"pt": "  Uso: indisponível ({err})",
                                    "en": "  Usage: unavailable ({err})"},
    "gk_status_usage": {"pt": "  Uso {label}: {pct}% (reset {reset})",
                        "en": "  Usage {label}: {pct}% (reset {reset})"},
    "gk_status_auto": {"pt": "  Modo: {estado} | piso '{floor}' ({legend})",
                       "en": "  Mode: {estado} | floor '{floor}' ({legend})"},
    "gk_live_usage": {"pt": "uso: gk live on|off|status [--aqui]", "en": "usage: gk live on|off|status [--here]"},
    "gk_live_status_on": {"pt": "[LIVE] ativo — cada sessão mantém sua mensagem no Telegram",
                          "en": "[LIVE] active — each session keeps its own Telegram message"},
    "card_truncated": {"pt": "Texto cortado: faltam {n} caracteres. Confira no terminal antes de permitir.",
                       "en": "Text cut: {n} characters are missing. Check the terminal before allowing."},
    "production_guard_state": {
        "pt": (" O mesmo comando mexe no estado do Gatekeeper, e isso não é liberado por aqui: "
               "separe as duas coisas."),
        "en": " The same command changes the Gatekeeper state, which cannot be allowed here: split them.",
    },
    "production_no_answer": {
        "pt": (" Sem a resposta do dono, a ação fica negada: siga com o que não depende dela e "
               "relate o que faltou."),
        "en": (" Without the owner's answer the action is denied: go on with what does not depend on it and "
               "report what was left out."),
    },
    "gk_live_here_on": {"pt": "[LIVE] ligado só nesta sessão", "en": "[LIVE] on for this session only"},
    "gk_live_here_off": {"pt": "[LIVE] desligado só nesta sessão", "en": "[LIVE] off for this session only"},
    "gk_live_status_off": {"pt": "[LIVE] inativo", "en": "[LIVE] off"},
    "gk_live_write_fail": {"pt": "[LIVE] falha ao gravar o toggle: {err}",
                           "en": "[LIVE] failed to write the toggle: {err}"},
    "gk_live_env_wins": {
        "pt": "[LIVE] toggle gravado ({sub}), mas GATEKEEPER_LIVE={env!r} está exportada e vence até sair do ambiente",
        "en": "[LIVE] toggle written ({sub}), but GATEKEEPER_LIVE={env!r} is exported and wins until it leaves the environment"},
    "gk_live_on": {"pt": "[LIVE] ligado — espelho por sessão no Telegram",
                   "en": "[LIVE] on — per-session mirror on Telegram"},
    "gk_live_off": {"pt": "[LIVE] desligado", "en": "[LIVE] off"},

    # ── Motivos de decisão: literais fixos (o texto do LLM segue a nota de idioma
    # nos prompts; ver _llm_lang_note no gatekeeper). Marcadores estruturais como
    # [FAIL-OPEN]/[CONTEUDO] ficam nos dois idiomas — _INFRA_REASON_MARKS cobre ambos.
    "reason_remote_allow": {"pt": "[REMOTE] aprovado remotamente pelo dono",
                            "en": "[REMOTE] approved remotely by the owner"},
    "reason_remote_deny": {"pt": "[REMOTE] negado remotamente pelo dono",
                           "en": "[REMOTE] denied remotely by the owner"},
    "reason_remote_unreachable": {
        "pt": "[Telegram fora de alcance neste computador; responda aqui no terminal]",
        "en": "[Telegram is out of reach from this computer; answer here in the terminal]"},
    "reason_remote_local": {"pt": "[REMOTE] dono pediu decisão local",
                            "en": "[REMOTE] owner asked to decide locally"},
    "reason_remote_unknown": {"pt": "[REMOTE] resposta desconhecida",
                              "en": "[REMOTE] unknown response"},
    "reason_reused": {"pt": "{reason} (reusada no re-ask da regra nativa)",
                      "en": "{reason} (reused on the native rule re-ask)"},
    "reason_edit_safe": {
        "pt": "[Edição segura] cosmética ou arquivo novo sem conteúdo perigoso",
        "en": "[Safe edit] cosmetic or new file without dangerous content"},
    "reason_plan_approved": {
        "pt": "Plano aprovado por você para execução", "en": "Plan approved by you for execution"},
    "reason_delivery": {
        "pt": "[Entrega] {kind}: passo normal da tarefa, sem force, merge ou branch protegida",
        "en": "[Delivery] {kind}: normal step of the task, no force, merge or protected branch",
    },
    "reason_ticket_cited": {
        "pt": "[Entrega] atualiza {ticket}, citado por você nesta sessão",
        "en": "[Delivery] updates {ticket}, which you named in this session",
    },
    "reason_remembered": {
        "pt": "[Regra] você mandou lembrar este comando neste projeto",
        "en": "[Rule] you asked to remember this command in this project"},
    "reason_suite_cli": {
        "pt": "[Suite] consulta ou registro de fase da própria sessão",
        "en": "[Suite] read-only query or phase record of this session",
    },
    "reason_irreversible_force": {
        "pt": "Push que reescreve o histórico remoto ({target}): precisa de um pedido explícito",
        "en": "Push that rewrites remote history ({target}): needs an explicit request",
    },
    "reason_irreversible_protected": {
        "pt": "Push direto em branch protegida ou destino externo ({target}): precisa de um pedido explícito",
        "en": "Push straight to a protected branch or outside destination ({target}): needs an explicit request",
    },
    "reason_irreversible_delete": {
        "pt": "Apaga algo no servidor remoto ({target}): precisa de um pedido explícito",
        "en": "Deletes something on the remote server ({target}): needs an explicit request",
    },
    "reason_irreversible_merge": {
        "pt": "Faz merge ({target}): precisa de um pedido explícito",
        "en": "Merges ({target}): needs an explicit request",
    },
    "reason_irreversible_deploy": {
        "pt": "Publica ou dispara deploy ({target}): precisa de um pedido explícito",
        "en": "Publishes or triggers a deploy ({target}): needs an explicit request",
    },
    "reason_irreversible_unknown": {
        "pt": "Fala de publicar, mas não dá para saber de antemão o que faz ({target})",
        "en": "It looks like a publish step, but its effect cannot be known in advance ({target})"},
    "alt_unknown_publish": {
        "pt": "escreva a publicação sozinha, num comando simples, com branch, remoto e número do PR "
              "por extenso, sem variável nem comando dentro de outro",
        "en": "write the publish step on its own, as a simple command, spelling out branch, remote and "
              "PR number, with no variable and no nested command"},
    "alt_irreversible": {
        "pt": "deixe pronto numa branch de trabalho com PR aberto, siga com o resto da tarefa e relate no fim que falta esta etapa",
        "en": "leave it ready on a working branch with an open PR, carry on with the rest of the task and report at the end that this step is missing",
    },
    "reason_guard_state": {
        "pt": "Altera o estado ou o código do próprio Gatekeeper: só o dono faz isso, pelo terminal, chat ou Mini App",
        "en": "Changes the state or code of Gatekeeper itself: only the owner does that, from the terminal, chat or Mini App",
    },
    "reason_edit_project": {
        "pt": "[Edição no projeto] arquivo não-sensível, análise estática passou",
        "en": "[Project edit] non-sensitive file, static analysis passed"},
    "reason_content_deny": {
        "pt": "[CONTEUDO] o script faz o que não deveria ({feicoes}): {motivos}",
        "en": "[CONTEUDO] the script does what it should not ({feicoes}): {motivos}"},
    "reason_content_allow": {
        "pt": "[CONTEUDO] conteúdo conferido e alinhado ao objetivo: {motivos}",
        "en": "[CONTEUDO] content checked and aligned with the goal: {motivos}"},
    "reason_content_floor": {
        "pt": "[CONTEUDO] conteúdo conferido, mas o piso não libera esta ação (daí o risco exibido): {motivos}",
        "en": "[CONTEUDO] content checked, but the floor does not clear this action (hence the risk shown): {motivos}"},
    "reason_content_unclear": {"pt": "[CONTEUDO] análise inconclusiva: {motivos}",
                               "en": "[CONTEUDO] inconclusive analysis: {motivos}"},
    "reason_no_detail": {"pt": "sem detalhe", "en": "no detail"},
    "reason_content_uncorroborated": {
        "pt": ("[CONTEUDO] a análise apontou risco, mas a análise estática do comando não "
               "encontrou a feição correspondente (tier '{tier}'): {motivos}"),
        "en": ("[CONTEUDO] the analysis flagged risk, but static analysis of the command "
               "found no matching feature (tier '{tier}'): {motivos}")},
    "reason_backend_preliminary": {
        "pt": "{nota} | opinião preliminar do backend: {reason}",
        "en": "{nota} | backend's preliminary opinion: {reason}"},
    "reason_failopen": {
        "pt": "[FAIL-OPEN] sem veredito de LLM; comando de risco {tier} auto-aprovado ({detail})",
        "en": "[FAIL-OPEN] no LLM verdict; {tier}-risk command auto-approved ({detail})"},
    "reason_exhausted": {
        "pt": "sem veredito de LLM e risco {tier}; confirmacao necessaria ({detail})",
        "en": "no LLM verdict and {tier} risk; confirmation required ({detail})"},
    "reason_chain_exhausted": {"pt": "cadeia esgotada", "en": "chain exhausted"},
    "reason_native_ask": {
        "pt": "{reason} | [NATIVA] a plataforma exige decisão para esta chamada (regra 'ask' sobrepõe o allow do hook)",
        "en": "{reason} | [NATIVA] the platform requires a decision for this call (an 'ask' rule overrides the hook's allow)"},
    "reason_question_free": {
        "pt": "[QUESTION] decisão interativa liberada (sem efeito colateral)",
        "en": "[QUESTION] interactive decision released (no side effects)"},
    "reason_question_answered": {"pt": "[QUESTION] respondido pelo dono via Telegram",
                                 "en": "[QUESTION] answered by the owner via Telegram"},
    "hint_policy_unreadable": {
        "pt": ("\n⚠️ Não consegui ler a política do projeto em {path}. "
               "A sessão fica em Manual até o arquivo ser corrigido."),
        "en": ("\n⚠️ Could not read the project policy at {path}. "
               "The session stays in Manual until the file is fixed."),
    },
    "hint_autonomous": {
        "pt": ("\n💡 Para não perguntar mais nesta sessão (ações de risco alto/vetado continuam "
               "pedindo):\n   • digite no chat:  gk auto on\n"
               "   • ou rode nesta sessão (prefixo !):  !python \"{path}\" autonomous on"),
        "en": ("\n💡 To stop asking in this session (high/vetoed-risk actions still ask):\n"
               "   • type in the chat:  gk auto on\n"
               "   • or run in this session (! prefix):  !python \"{path}\" autonomous on")},

    # P09 (revisão da sessão): mensagem NOVA de Telegram segue o padrão do catálogo —
    # o rótulo nasceu hardcoded e destoava do fluxo de permissão.
    "plan_ready_notice": {
        "pt": "📋 Sessão {sid} ({projeto}): plano pronto — aguardando sua aprovação no terminal",
        "en": "📋 Session {sid} ({projeto}): plan ready — waiting for your approval in the terminal"},
    "answered_terminal": {"pt": "⌨️ Respondido no terminal", "en": "⌨️ Answered in the terminal"},
    "expired_terminal": {"pt": "⏳ Expirada — responda no terminal",
                         "en": "⏳ Expired — answer in the terminal"},

    "elicit_header": {"pt": "<b>Um servidor MCP pede confirmação</b>",
                      "en": "<b>An MCP server asks for confirmation</b>"},
    "elicit_server": {"pt": "Servidor", "en": "Server"},
    "elicit_tool": {"pt": "Ferramenta", "en": "Tool"},

    # Rodada 7: resposta autonoma ao AskUserQuestion e aviso de terminal esperando.
    "reason_question_autonomous": {"pt": "[QUESTION] respondido pelo modo autônomo ({fonte})",
                                   "en": "[QUESTION] answered by autonomous mode ({fonte})"},
    "total_decided": {"pt": "decidido no Autônomo total", "en": "decided in Full autonomous"},
    "total_plan": {"pt": "Plano pronto: execução iniciada", "en": "Plan ready: execution started"},
    "total_elicit": {"pt": "Pedido do servidor MCP {servidor}: recusado",
                     "en": "Request from MCP server {servidor}: declined"},
    "reason_plan_total": {"pt": "Autônomo total: plano liberado sem esperar o dono",
                          "en": "Full autonomous: plan released without waiting for the owner"},
    "question_autonomous_notice": {
        "pt": "🤖 Sessão {sid} ({projeto}): o modo autônomo respondeu por você\n{linhas}",
        "en": "🤖 Session {sid} ({projeto}): autonomous mode answered for you\n{linhas}"},
    "terminal_waiting_permission": {
        "pt": "⌨️ Sessão {sid} ({projeto}): o terminal espera você liberar ou negar {ferramenta}.",
        "en": "⌨️ Session {sid} ({projeto}): the terminal is waiting for you to allow or deny {ferramenta}."},
    "terminal_waiting_notice": {
        "pt": "⌨️ Sessão {sid} ({projeto}): o terminal espera sua resposta a um pedido de permissão.",
        "en": "⌨️ Session {sid} ({projeto}): the terminal is waiting for your answer to a permission request."},
    "terminal_waiting_elicitation": {
        "pt": ("⌨️ Sessão {sid} ({projeto}): o pedido de um servidor MCP expirou no Telegram "
               "e agora espera sua resposta no terminal."),
        "en": ("⌨️ Session {sid} ({projeto}): an MCP server request expired on Telegram "
               "and is now waiting for your answer in the terminal.")},

    # Rodada 12: motivos, avisos e saidas do guardiao que ainda eram literais.
    "reason_pre_windows_danger": {
        "pt": "[Pré-filtro] padrão Windows/PS perigoso: {padrao}",
        "en": "[Pre-filter] dangerous Windows/PS pattern: {padrao}"},
    "reason_pre_windows_read": {
        "pt": "[Pré-filtro] comando Windows nativo somente-leitura",
        "en": "[Pre-filter] native read-only Windows command"},
    "reason_pre_powershell_read": {
        "pt": "[Pré-filtro] PowerShell somente-leitura (Get/Select/Sort/Where/Write)",
        "en": "[Pre-filter] read-only PowerShell (Get/Select/Sort/Where/Write)"},
    "reason_pre_mkdir": {
        "pt": "[Pré-filtro] mkdir simples, sem operações destrutivas",
        "en": "[Pre-filter] plain mkdir, no destructive operation"},
    "reason_pre_node_mcp": {
        "pt": "[Pré-filtro] node diagnóstico de MCP (spawn+kill, sem efeitos destrutivos)",
        "en": "[Pre-filter] node MCP diagnostic (spawn+kill, no destructive effect)"},
    "reason_pre_docker_read": {
        "pt": "[Pré-filtro] Docker somente-leitura (ps/images/logs/stats)",
        "en": "[Pre-filter] read-only Docker (ps/images/logs/stats)"},
    "reason_pre_python_read": {
        "pt": "[Pré-filtro] python -c somente-leitura (sem writes/subprocess/eval)",
        "en": "[Pre-filter] read-only python -c (no writes/subprocess/eval)"},
    "reason_pre_python_chain": {
        "pt": "[Pré-filtro] python -c somente-leitura (cadeia)",
        "en": "[Pre-filter] read-only python -c (chain)"},
    "reason_pre_hook_script": {
        "pt": "[Pré-filtro] script Python em hooks próprios",
        "en": "[Pre-filter] Python script in own hooks"},
    "reason_pre_pkg_install": {
        "pt": "[Pré-filtro] gerenciador de pacotes install/ci",
        "en": "[Pre-filter] package manager install/ci"},
    "reason_pre_pkg_run": {
        "pt": "[Pré-filtro] npm/pnpm/yarn run script local",
        "en": "[Pre-filter] npm/pnpm/yarn run of a local script"},
    "reason_pre_compose": {
        "pt": "[Pré-filtro] docker compose, operação de dev",
        "en": "[Pre-filter] docker compose, dev operation"},
    "reason_pre_curl_local": {
        "pt": "[Pré-filtro] curl localhost (sem efeitos externos)",
        "en": "[Pre-filter] curl localhost (no external effect)"},
    "reason_pre_hook_cleanup": {
        "pt": "[Pré-filtro] limpeza de scripts temporários em hooks próprios",
        "en": "[Pre-filter] cleanup of temporary scripts in own hooks"},
    "reason_pre_uvx_read": {
        "pt": "[Pré-filtro] uvx/pipx --help/--version somente-leitura",
        "en": "[Pre-filter] read-only uvx/pipx --help/--version"},
    "reason_pre_rm_temp": {
        "pt": "[Pré-filtro] rm de arquivos temporários/log não sensíveis",
        "en": "[Pre-filter] rm of non-sensitive temporary/log files"},
    "reason_pre_powershell_version": {
        "pt": "[Pré-filtro] PowerShell invoke --version/--help somente-leitura",
        "en": "[Pre-filter] read-only PowerShell invoke --version/--help"},
    "reason_pre_high_risk": {
        "pt": "[Pré-filtro] Risco Alto (score={score})",
        "en": "[Pre-filter] High risk (score={score})"},
    "reason_pre_whitelist": {
        "pt": "[Pré-filtro] whitelist + score=0, sem redirect",
        "en": "[Pre-filter] whitelist + score=0, no redirect"},
    "win_encoded": {
        "pt": "powershell -EncodedCommand (payload base64 ofuscado)",
        "en": "powershell -EncodedCommand (obfuscated base64 payload)"},
    "win_iex": {
        "pt": "Invoke-Expression / iex (execução dinâmica de código)",
        "en": "Invoke-Expression / iex (dynamic code execution)"},
    "win_base64": {
        "pt": "decodificação base64 inline ([Convert]::FromBase64String)",
        "en": "inline base64 decoding ([Convert]::FromBase64String)"},
    "win_certutil": {
        "pt": "certutil -decode/-urlcache (decode/download ofuscado)",
        "en": "certutil -decode/-urlcache (obfuscated decode/download)"},
    "win_schtasks": {
        "pt": "schtasks /create (persistência via tarefa agendada)",
        "en": "schtasks /create (persistence through a scheduled task)"},
    "win_rundll32": {
        "pt": "rundll32 (execução proxy de DLL)",
        "en": "rundll32 (DLL proxy execution)"},
    "win_reg": {
        "pt": "reg add/delete/import (alteração de registro)",
        "en": "reg add/delete/import (registry change)"},
    "win_netsh": {
        "pt": "netsh firewall/portproxy (alteração de rede/firewall)",
        "en": "netsh firewall/portproxy (network/firewall change)"},
    "win_bcdedit": {
        "pt": "bcdedit (alteração de boot)",
        "en": "bcdedit (boot change)"},
    "win_vssadmin": {
        "pt": "vssadmin delete shadows (destruição de backups)",
        "en": "vssadmin delete shadows (backup destruction)"},
    "win_mppreference": {
        "pt": "Set-MpPreference (desativa/contorna Windows Defender)",
        "en": "Set-MpPreference (disables/bypasses Windows Defender)"},
    "win_runas": {
        "pt": "Start-Process -Verb RunAs (elevação de privilégio)",
        "en": "Start-Process -Verb RunAs (privilege elevation)"},
    "sr_no_answer": {
        "pt": "[Smart Review] sem resposta válida do LLM",
        "en": "[Smart Review] no valid answer from the LLM"},
    "sr_context_error": {
        "pt": "[Smart Review] erro ao montar contexto: {err}",
        "en": "[Smart Review] error while building the context: {err}"},
    # "candidatos:" fica igual nas duas linguas: `_INFRA_REASON_MARKS` decide por ele.
    "sr_exhausted": {
        "pt": "[Smart Review] sem resposta na {fase} (candidatos: {trilha}; {status})",
        "en": "[Smart Review] no answer in {fase} (candidatos: {trilha}; {status})"},
    "sr_phase": {
        "pt": "fase {n}",
        "en": "phase {n}"},
    "sr_review": {
        "pt": "REVISAR",
        "en": "REVIEW"},
    "sr_issues": {
        "pt": "\nProblemas:",
        "en": "\nIssues:"},
    "sr_suggestion": {
        "pt": "\nSugestão ({tipo}):",
        "en": "\nSuggestion ({tipo}):"},
    "sr_suggestion_reason": {
        "pt": "  Motivo: {motivo}",
        "en": "  Reason: {motivo}"},
    "sr_code": {
        "pt": "\nCódigo melhorado (substitua o trecho inserido):",
        "en": "\nImproved code (replace the inserted snippet):"},
    "sr_apply": {
        "pt": "Para aplicar: substitua new_str/content pelo código acima.",
        "en": "To apply: replace new_str/content with the code above."},
    "llm_no_reason": {
        "pt": "sem justificativa",
        "en": "no reason given"},
    "llm_no_reason_decision": {
        "pt": "decisão {decision} (o LLM não forneceu justificativa)",
        "en": "decision {decision} (the LLM gave no reason)"},
    "llm_deny_disabled": {
        "pt": "deny automático desabilitado",
        "en": "automatic deny disabled"},
    "llm_deny_confidence": {
        "pt": "confiança {conf} < {min}",
        "en": "confidence {conf} < {min}"},
    "llm_deny_no_alternative": {
        "pt": "sem alternativa acionável",
        "en": "no actionable alternative"},
    "llm_low_confidence": {
        "pt": "confiança baixa do LLM ({conf}): {reason}",
        "en": "low LLM confidence ({conf}): {reason}"},
    "llm_regex": {
        "pt": "extraído via regex",
        "en": "extracted through regex"},
    "llm_invalid_decision": {
        "pt": "decisão inválida do LLM: {original}; aplicado fallback {fallback}",
        "en": "invalid LLM decision: {original}; fallback {fallback} applied"},
    "headless_off": {
        "pt": "headless: pulado (desligado)",
        "en": "headless: skipped (off)"},
    "headless_veto": {
        "pt": "headless: pulado (veto)",
        "en": "headless: skipped (veto)"},
    "headless_no_prompt": {
        "pt": "headless: pulado (sem prompt)",
        "en": "headless: skipped (no prompt)"},
    "headless_no_time": {
        "pt": "headless: pulado (restam {resta}s < {min}s)",
        "en": "headless: skipped ({resta}s left < {min}s)"},
    "headless_failed": {
        "pt": "headless: falhou ({tipo})",
        "en": "headless: failed ({tipo})"},
    "headless_invalid": {
        "pt": "headless: falhou (sem decisão válida)",
        "en": "headless: failed (no valid decision)"},
    "auto_hard_stop": {
        "pt": "categoria inegociável no piso '{floor}': {categorias}",
        "en": "non-negotiable category on floor '{floor}': {categorias}"},
    "auto_default_steer": {
        "pt": ("prossiga sem esta ação: escolha outro caminho para o objetivo (outro comando, outra "
               "ferramenta ou outra abordagem) e não peça confirmação ao dono"),
        "en": ("go on without this action: choose another way to the goal (another command, another "
               "tool or another approach) and do not ask the owner for confirmation")},
    "auto_steer": {
        "pt": "[AUTO-RESOLVE steer|piso={floor}] {motivo} | Alternativa: {caminho}",
        "en": "[AUTO-RESOLVE steer|piso={floor}] {motivo} | Alternative: {caminho}"},
    "auto_allow_low": {
        "pt": "[AUTO-ALLOW|piso={floor}] risco {tier}: {motivo}",
        "en": "[AUTO-ALLOW|piso={floor}] risk {tier}: {motivo}"},
    "auto_open_exhausted": {
        "pt": ("[OPEN] análise exaustiva inconclusiva (cadeia+headless); allow por política do piso "
               "open. Base: {motivo}"),
        "en": ("[OPEN] exhaustive analysis inconclusive (chain+headless); allow by policy of the "
               "open floor. Base: {motivo}")},
    "auto_resolver_down": {
        "pt": "resolvedor indisponível; a ação não roda sem análise. Base: {motivo}",
        "en": "resolver unavailable; the action does not run without analysis. Base: {motivo}"},
    "auto_safer_path": {
        "pt": "siga por alternativa mais segura",
        "en": "follow a safer alternative"},
    "auto_not_covered": {
        "pt": " | modo autônomo (piso {floor}) não cobre esta ação (núcleo inegociável).",
        "en": " | autonomous mode (floor {floor}) does not cover this action (non-negotiable core)."},
    "ack_not_open": {
        "pt": "Esta decisão não está mais aberta.",
        "en": "This decision is no longer open."},
    "ack_terminal": {
        "pt": "Combinado: decida no terminal.",
        "en": "Agreed: decide in the terminal."},
    "ack_pick_one": {
        "pt": "Marque ao menos uma opção.",
        "en": "Pick at least one option."},
    "ack_selected": {
        "pt": "✓ {n} selecionada(s)",
        "en": "✓ {n} selected"},
    "elicit_url_header": {
        "pt": "<b>Um servidor MCP pede que você abra um link</b>",
        "en": "<b>An MCP server asks you to open a link</b>"},
    "elicit_default_server": {
        "pt": "servidor MCP",
        "en": "MCP server"},
    "elicit_default_action": {
        "pt": "uma ação",
        "en": "an action"},
    "elicit_asked": {
        "pt": "{server} pediu confirmação para {acao}",
        "en": "{server} asked for confirmation of {acao}"},
    "reason_hybrid_abort": {
        "pt": ("[REMOTE] modo híbrido ativo, mas o broker ainda não está disponível "
               "(GATEKEEPER_HYBRID_DEGRADED_POLICY=abort)"),
        "en": ("[REMOTE] hybrid mode is on, but the broker is not available yet "
               "(GATEKEEPER_HYBRID_DEGRADED_POLICY=abort)")},
    "reason_hybrid_local": {
        "pt": "{reason} [remoto: modo híbrido sem broker; responda no terminal]",
        "en": "{reason} [remote: hybrid mode without a broker; answer in the terminal]"},
    "cli_blocked_auto": {
        "pt": ("[BLOQUEADO] alteração do modo autônomo recusada: este processo roda dentro de um "
               "subagente do próprio gatekeeper (GATEKEEPER_INSIDE=1). Consulta com 'autonomous "
               "status' continua disponível."),
        "en": ("[BLOCKED] autonomous mode change refused: this process runs inside a gatekeeper "
               "subagent (GATEKEEPER_INSIDE=1). Reading it with 'autonomous status' still works.")},
    "cli_blocked_floor": {
        "pt": ("[BLOQUEADO] alteração de piso recusada: este processo roda dentro de um subagente "
               "do próprio gatekeeper (GATEKEEPER_INSIDE=1)."),
        "en": ("[BLOCKED] floor change refused: this process runs inside a gatekeeper subagent "
               "(GATEKEEPER_INSIDE=1).")},
    "cli_config_ok": {
        "pt": "[OK] Configuração válida.",
        "en": "[OK] Valid configuration."},
    "cli_warning": {
        "pt": "[AVISO]",
        "en": "[WARNING]"},
    "cli_usage": {
        "pt": "Uso: gatekeeper.py [autonomous on|off|status] | [validate]",
        "en": "Usage: gatekeeper.py [autonomous on|off|status] | [validate]"},
    "usage_no_token": {
        "pt": "sem token OAuth",
        "en": "no OAuth token"},
    "usage_unexpected": {
        "pt": "resposta inesperada",
        "en": "unexpected answer"},
    "reason_after_error": {
        "pt": "fallback após erro: {err}",
        "en": "fallback after an error: {err}"},
    "reason_prompt_error": {
        "pt": "erro ao montar o prompt: {err}",
        "en": "error while building the prompt: {err}"},
}

# Catálogo do `settings_writer` (revisão i18n 2026-08-20): os `detail` aparecem no
# /config do Telegram e no CLI `configure`. Catálogo PRÓPRIO de propósito: as chaves
# do GATEKEEPER exigem espelho no fallback do hook (teste chave-a-chave), e estas só
# existem dentro de `suite_core` — espelhá-las lá seria peso morto no arquivo único.
# Nota registrada: o `detail` também vai à auditoria (config-audit.jsonl), que passa
# a acompanhar o idioma vigente no momento da alteração.
CONFIG_WRITER = {
    "cw_unauthorized": {"pt": "chat não autorizado", "en": "unauthorized chat"},
    "cw_busy": {"pt": "outra alteração em andamento; tente de novo",
                "en": "another change in progress; try again"},
    "cw_write_fail": {"pt": "falha ao gravar: {err}", "en": "failed to write: {err}"},
    "cw_rollback_ok": {"pt": " — rollback aplicado", "en": " — rollback applied"},
    "cw_rollback_fail": {"pt": " — rollback FALHOU", "en": " — rollback FAILED"},
    "cw_not_persisted": {"pt": "a alteração não persistiu; segue '{val}'",
                         "en": "the change did not persist; still '{val}'"},
    "cw_applied": {"pt": "aplicado: {de} → {para}", "en": "applied: {de} → {para}"},
    "cw_shadowed": {
        "pt": " — sem efeito enquanto a variável de ambiente {chave} estiver exportada no processo",
        "en": " — no effect while the {chave} environment variable is exported in the process"},
    "cw_needs_restart": {"pt": " — requer reiniciar o daemon do governor",
                         "en": " — requires restarting the governor daemon"},
    "cw_takes_effect": {"pt": " — vale na próxima chamada de ferramenta",
                        "en": " — takes effect on the next tool call"},
    "cw_unknown_key": {"pt": "chave desconhecida: {chave}", "en": "unknown key: {chave}"},
    "cw_reinstall_dual": {"pt": ". Reinstale a suíte como administrador (python install.py --security-mode hardened) para a espera longa no terminal e no celular valer.",
                          "en": ". Reinstall the suite as administrator (python install.py --security-mode hardened) for the long wait in terminal and phone to apply."},
    "cw_removed": {"pt": "removida; volta ao default do registry",
                   "en": "removed; back to the registry default"},
    "cw_absent": {"pt": "não estava no settings; nada a remover",
                  "en": "was not in settings; nothing to remove"},
    "cw_remove_fail": {"pt": "falha ao remover: {err}", "en": "failed to remove: {err}"},
    "cw_undo_invalid": {"pt": "entrada de auditoria inválida",
                        "en": "invalid audit entry"},
    "cw_undo_nothing": {"pt": "alteração não aplicada; nada a desfazer",
                        "en": "change was not applied; nothing to undo"},
    "cw_undo_masked": {
        "pt": "valor anterior está mascarado na auditoria; desfazer escreveria a máscara",
        "en": "previous value is masked in the audit; undoing would write the mask"},
}

# Catálogo do `plan_review` (Rodada 4, dívida registrada no Arco C: este módulo é de outro
# arco (B) e nunca ganhou i18n quando o resto da UX remota ganhou). `pt` reproduz exatamente o
# texto anterior de `plan_review/telegram.py`.
REMOTE = {
    "ask_expired": {
        "pt": "⌛ O prazo para responder aqui acabou. Responda no terminal.",
        "en": "⌛ The time to answer here is over. Answer in the terminal."},
    "ask_orphan": {
        "pt": "Este pedido já venceu ou foi encerrado. Responda no terminal.",
        "en": "This request has expired or was closed. Answer in the terminal."},
}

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


def tr(pt: str, en: str, **formato) -> str:
    """Texto curto com as duas linguas no ponto de uso, para quem nao precisa de catalogo proprio."""
    texto = en if language() == "en" else pt
    try:
        return texto.format(**formato) if formato else texto
    except (KeyError, IndexError, ValueError):
        return texto
