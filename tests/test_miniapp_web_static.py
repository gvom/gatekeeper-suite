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
        for nome in ("index.html", "app.js", "app.css", "screens_read.js"):
            self.assertTrue((WEB / nome).is_file(), nome)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
