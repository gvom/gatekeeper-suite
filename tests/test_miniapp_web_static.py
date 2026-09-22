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
        for nome in ("index.html", "app.js", "app.css", "screens_read.js", "empty.svg"):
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
        for nome in ("app.js", "screens_read.js"):
            js = (WEB / nome).read_text(encoding="utf-8")
            for proibido in ("innerHTML", "outerHTML", "eval(", "document.write", "insertAdjacentHTML"):
                self.assertNotIn(proibido, js, f"{nome}: {proibido}")

    def test_ordem_dos_scripts(self):
        # `src="app.js` (sem a aspa final) tolera o `?v=N` de cache-busting entre fases.
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('src="app.js'), html.index('src="screens_read.js'))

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
        # SCREENS.actions, aba nova na navegacao.
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("SCREENS.home = function", js)
        self.assertIn("SCREENS.actions = function", js)
        self.assertIn("'GET', 'dashboard'", js)
        self.assertIn("'actions'", js)
        self.assertIn("empty.svg", js)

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
