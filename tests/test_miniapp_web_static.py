"""Guardas estaticas da pagina: sem innerHTML, CSP presente, script oficial, sem hardcode de host."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
WEB = Path(__file__).resolve().parent.parent / "miniapp" / "web"


class WebStaticTests(unittest.TestCase):
    def test_arquivos_existem(self):
        for nome in ("index.html", "app.js", "app.css", "screens_read.js", "empty.svg",
                     "screens_sessions.js", "screens_plan.js", "screens_question.js", "live_sync.js",
                     "screens_status.js"):
            self.assertTrue((WEB / nome).is_file(), nome)

    def test_empty_svg_e_ilustracao_pura_sem_script(self):
        # Rodada 5 (dashboard/Acoes): asset estatico fornecido pelo dono para o estado vazio.
        # Servido via <img src="empty.svg"> (CSP img-src 'self' ja permite) -- nunca inline no
        # DOM, mas ainda precisa ser seguro pra servir: sem <script>, handler on*, foreignObject
        # ou referencia externa.
        svg = (WEB / "empty.svg").read_text(encoding="utf-8", errors="replace")
        self.assertTrue(svg.lstrip().startswith("<svg"))
        baixo = svg.lower()
        for proibido in ("<script", "onload=", "onerror=", "foreignobject", "javascript:"):
            self.assertNotIn(proibido, baixo, proibido)

    def test_sem_innerhtml_nem_eval(self):
        for nome in ("app.js", "screens_read.js", "screens_sessions.js", "screens_plan.js",
                     "screens_question.js", "live_sync.js", "screens_status.js"):
            js = (WEB / nome).read_text(encoding="utf-8")
            for proibido in ("innerHTML", "outerHTML", "eval(", "document.write", "insertAdjacentHTML"):
                self.assertNotIn(proibido, js, f"{nome}: {proibido}")

    def test_ordem_dos_scripts(self):
        # `src="app.js` (sem a aspa final) tolera o `?v=N` de cache-busting entre fases.
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('src="app.js'), html.index('src="screens_read.js'))
        # Rodada 10: as telas novas sobrescrevem/usam o registro de app.js, entao vem depois dele.
        self.assertLess(html.index('src="app.js'), html.index('src="screens_sessions.js'))
        self.assertLess(html.index('src="screens_sessions.js'), html.index('src="screens_plan.js'))
        self.assertLess(html.index('src="app.js'), html.index('src="screens_question.js'))

    def test_csp_no_html(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("script-src 'self' https://telegram.org", html)
        self.assertIn("connect-src https:", html)
        self.assertNotIn("unsafe-inline", html)
        self.assertIn("https://telegram.org/js/telegram-web-app.js", html)

    def test_sem_host_de_api_hardcoded(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"https://[a-z0-9.-]+\.(trycloudflare\.com|ngrok[a-z.-]*|ts\.net)", js))

    def test_initdata_unsafe_so_para_tema(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        # initDataUnsafe nunca e enviado nem decide nada: so pode aparecer na linha de tema/idioma.
        for linha in js.splitlines():
            if "initDataUnsafe" in linha:
                self.assertIn("language_code", linha, linha)

    def test_icone_de_config_e_a_engrenagem(self):
        # Icone de config trocado de placeholder 'edit' pra 'gear' de verdade.
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("gear:", js)
        self.assertRegex(js, r"config:\s*'gear'")

    def test_icone_de_lapis_e_um_poligono_com_area_de_verdade(self):
        # Achado ao vivo: a primeira versao do lapis tinha os pontos deslocados PARALELOS ao
        # eixo do lapis, nao perpendiculares -- o poligono se auto-intersectava e a area
        # liquida (formula do shoelace) dava zero, entao nada era desenhado. Guarda contra essa
        # classe de bug de novo: a area precisa ser claramente positiva.
        js = (WEB / "app.js").read_text(encoding="utf-8")
        m = re.search(r"edit:\s*\[\{\s*t:\s*'polygon',\s*a:\s*\{\s*points:\s*'([^']+)'", js)
        self.assertIsNotNone(m, "icone 'edit' nao e mais um polygon simples -- ajuste este teste")
        pontos = [tuple(float(v) for v in par.split(",")) for par in m.group(1).split()]
        soma = 0.0
        for i in range(len(pontos)):
            x1, y1 = pontos[i]
            x2, y2 = pontos[(i + 1) % len(pontos)]
            soma += x1 * y2 - x2 * y1
        area = abs(soma) / 2
        self.assertGreater(area, 10.0, f"poligono do lapis com area quase nula ({area}): {pontos}")

    def test_dashboard_e_a_tela_inicial_acoes_ganhou_aba_propria(self):
        # Rodada 5: Home vira dashboard (GET dashboard), decisoes pendentes migraram pra
        # SCREENS.actions, aba nova na navegacao. Rodada 10: a home mora em screens_sessions.js.
        js = (WEB / "app.js").read_text(encoding="utf-8")
        sessoes = (WEB / "screens_sessions.js").read_text(encoding="utf-8")
        self.assertIn("S.home = function", sessoes)
        self.assertIn("SCREENS.actions = function", js)
        self.assertIn("'GET', 'dashboard'", sessoes)
        self.assertIn("'actions'", js)
        self.assertIn("empty.svg", js)

    def test_rodada10_sessoes_live_e_botao_central(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        sessoes = (WEB / "screens_sessions.js").read_text(encoding="utf-8")
        self.assertIn("tab-fab", js)                       # "+" central elevado
        self.assertIn("window.GK_NEW_SESSION", sessoes)
        self.assertIn("S.live = function", sessoes)        # tela live por sessao
        self.assertIn("'live/' + encodeURIComponent(sid)", sessoes)
        self.assertIn("sessions-prompt/", sessoes)         # play
        self.assertIn("sessions-auto/", sessoes)           # autonomo/piso por sessao
        self.assertIn("'links'", sessoes)                  # vincular
        self.assertIn("screenTimers.forEach(clearTimeout)", js)  # polling para ao trocar de tela

    def test_rodada10_plannotator_botao_dividido_e_anotacao(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        plano = (WEB / "screens_plan.js").read_text(encoding="utf-8")
        self.assertIn("function decisionControl", js)
        self.assertIn("decision-caret", js)
        self.assertIn("function decisionComposer", js)
        self.assertIn("Copyright 2025-2026 backnotprop", plano)   # atribuicao MIT
        self.assertIn("QUICK_LABELS", plano)
        self.assertIn("function exportFeedback", plano)
        self.assertIn("plan/session/", plano)                     # plano da sessao do card
        self.assertIn("localStorage", plano)                      # rascunho
        self.assertIn("clearDraft", plano)                        # limpo ao enviar

    def test_rodada11_live_e_home_atualizam_e_piso_e_select(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        sessoes = (WEB / "screens_sessions.js").read_text(encoding="utf-8")
        # Polling com token de tela, sem sobreposicao, pausa em segundo plano e recuo.
        self.assertIn("function poll(ms, fn, opcoes)", js)
        self.assertIn("screenToken", js)
        self.assertIn("document.hidden", js)
        self.assertIn("sessionExpired", js)
        # Live: polling nasce sempre (antes so apos o 1o acerto); home usa o mesmo poll.
        self.assertIn("h.poll(3000", sessoes)
        self.assertIn("h.poll(5000, carregar)", sessoes)
        self.assertNotIn("h.every(", sessoes)
        # Ligar o live redesenha a barra do card na hora; checkbox em foco nao trava a home.
        self.assertIn("card.replaceChild(nova, acoes)", sessoes)
        self.assertIn("foco.type === 'checkbox'", sessoes)
        # Decisao: controle compartilhado com a home; sem botoes subir/descer.
        self.assertIn("window.GK_UI", sessoes)
        self.assertNotIn("permFloorUp", js)
        self.assertNotIn("sendState('U')", js)
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("app.js?v=41", html)

    def test_tres_modos_num_controle_so(self):
        # GATE-20261104-03: Manual / Autonomo / Autonomo total no lugar de liga/desliga + piso.
        js = (WEB / "app.js").read_text(encoding="utf-8")
        sessoes = (WEB / "screens_sessions.js").read_text(encoding="utf-8")
        self.assertIn("function modeSelect(", sessoes)
        self.assertIn("modeSelect: modeSelect", sessoes)
        for chave in ("modeManual", "modeAuto", "modeTotal", "modeTotalQ"):
            self.assertIn(chave, sessoes)
        # Nada de strict na interface, nem do select antigo de piso.
        for antigo in ("floorStrict", "floorSelect", "'strict'", "autoSwitch(", "floorControl("):
            self.assertNotIn(antigo, sessoes)
            self.assertNotIn(antigo, js)
        # Manual desliga sem mandar piso; o total manda open; piso fixado nao manda piso.
        self.assertIn("if (modo === 'manual') return { enabled: false };", sessoes)
        self.assertIn("modo === 'total' ? 'open' : 'balanced'", sessoes)
        self.assertIn("if (!(auto && auto.floorPinned))", sessoes)
        # Tela de decisao: select sempre visivel (nao some com o autonomo desligado).
        self.assertIn("ui.modeSelect(", js)
        self.assertNotIn("floorBox.hidden", js)
        self.assertNotIn(".hidden = !estado.", js)

    def test_rodada11_pergunta_no_padrao_do_claude_code(self):
        q = (WEB / "screens_question.js").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("S.question = function", q)
        self.assertNotIn("SCREENS.question = function", js)   # tela antiga saiu do app.js
        self.assertIn("'q-chip'", q)                          # cabecalho como chip
        self.assertIn("L.other", q)                           # "Outro" com texto livre
        self.assertIn("notes: est.note.trim()", q)            # nota por pergunta
        self.assertIn("alvo.preview", q)                      # previa da opcao
        self.assertIn("function abas(", q)                    # uma pergunta por vez + abas
        self.assertIn("function revisao(", q)                 # revisao antes de enviar
        self.assertIn("mb.offClick(aoTocar)", q)              # MainButton limpo ao sair
        self.assertIn("onLeave:", js)
        self.assertIn("q-send'", q)                          # envio sem depender do MainButton

    def test_chips_de_backend_ativado_desativado_existem(self):
        # Rodada 6: GATEKEEPER_BACKEND_DISABLED ganha o mesmo componente de chips da Fase 15
        # (multi-selecao), semantica invertida (chip = ativado, valor gravado = desativados).
        js = (WEB / "screens_read.js").read_text(encoding="utf-8")
        self.assertIn("attachBackendEnabledChips", js)
        self.assertRegex(js, r"GATEKEEPER_BACKEND_DISABLED.*attachBackendEnabledChips")
        # Mesma allowlist canonica de 8 backends ja usada pelo editor da chain (Fase 17) --
        # reaproveitada, nao duplicada com uma lista diferente.
        self.assertIn("BACKEND_CHAIN_CONHECIDOS", js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
