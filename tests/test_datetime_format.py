"""Data e hora no fuso de quem lê, por extenso.

Dois defeitos concretos no que existia:

  * `datetime.fromisoformat(iso).strftime(...)` **não convertia fuso nenhum**. Um instante gravado em
    UTC saía com os números de UTC, então "reset previsto 16:45" queria dizer 13:45 para quem está em
    GMT-3. Hora errada é pior que hora não formatada — o ISO cru pelo menos declarava o `+00:00`;
  * o heartbeat de "ainda pausado" não formatava nada: mandava `2026-07-31T16:45:00+00:00` para o
    Telegram, carimbo de máquina no meio de uma frase escrita para uma pessoa.

Os meses são tabela escrita à mão de propósito. `%B` usa o locale do processo (C por padrão, daí
"July" com a interface em português), e `locale.setlocale` é global ao processo, não é thread-safe,
tem nome diferente por plataforma (`pt_BR.UTF-8` vs `Portuguese_Brazil`) e levanta quando o locale
não existe. Nenhum desses riscos vale doze palavras.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import datetime_format as df  # noqa: E402


class TestFormatoPedido(unittest.TestCase):
    """Os dois formatos exatos do pedido, com o fuso fixado para o teste ser determinístico."""

    def local(self, iso, deslocamento_h):
        """Formata como se o fuso local fosse `deslocamento_h`, sem depender da máquina."""
        alvo = timezone(timedelta(hours=deslocamento_h))
        original = df.to_local
        df.to_local = lambda v: (df.parse(v).astimezone(alvo) if df.parse(v) else None)
        try:
            return {"pt": df.humanize(iso, lang="pt"), "en": df.humanize(iso, lang="en")}
        finally:
            df.to_local = original

    def test_formato_pt(self):
        # '%d de %B de %Y às %H:%M'
        self.assertEqual(self.local("2026-07-31T16:45:00+00:00", -3)["pt"],
                         "31 de julho de 2026 às 13:45")

    def test_formato_en(self):
        # '%B %d, %Y at %I:%M %p'
        self.assertEqual(self.local("2026-07-31T16:45:00+00:00", -3)["en"],
                         "July 31, 2026 at 01:45 PM")

    def test_meia_noite_e_meio_dia_em_12h(self):
        self.assertIn("12:00 AM", self.local("2026-03-01T00:00:00+00:00", 0)["en"])
        self.assertIn("12:00 PM", self.local("2026-03-01T12:00:00+00:00", 0)["en"])

    def test_todos_os_meses_traduzidos(self):
        for numero in range(1, 13):
            iso = f"2026-{numero:02d}-15T12:00:00+00:00"
            pt = self.local(iso, 0)["pt"]
            self.assertIn(df.MONTHS["pt"][numero - 1], pt, pt)


class TestFuso(unittest.TestCase):
    def test_converte_para_o_fuso_local(self):
        # O defeito original: sem `astimezone()` os numeros eram os de UTC.
        local = df.to_local("2026-07-31T16:45:00+00:00")
        self.assertIsNotNone(local)
        self.assertEqual(local.utcoffset(),
                         datetime.now().astimezone().utcoffset())

    def test_sem_fuso_e_tratado_como_utc(self):
        # E o que a suite grava (`datetime.now(timezone.utc)`); assumir local deslocaria horas.
        self.assertEqual(df.parse("2026-01-05T09:05:00").tzinfo, timezone.utc)

    def test_sufixo_z_aceito(self):
        self.assertEqual(df.parse("2026-01-05T09:05:00Z").tzinfo, timezone.utc)

    def test_datetime_passa_direto(self):
        momento = datetime(2026, 5, 4, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(df.parse(momento), momento)


class TestRobustez(unittest.TestCase):
    def test_le_todo_formato_que_a_suite_grava(self):
        # Antes do Python 3.11 o `+0000` do `%z` era recusado, e sessao inacabada saia como concluida.
        esperado = datetime(2026, 12, 25, 14, 38, 14, tzinfo=timezone.utc)
        for texto in ("2026-12-25T14:38:14+0000", "2026-12-25T11:38:14-0300", "2026-12-25T14:38:14Z",
                      "2026-12-25T14:38:14+00:00", "2026-12-25T14:38:14"):
            self.assertEqual(df.parse(texto), esperado, texto)

    def test_valor_ilegivel_nao_devolve_iso_cru(self):
        # Se o texto existe para ser lido por uma pessoa, carimbo de maquina e ruido.
        self.assertEqual(df.humanize("nao e data"), "unknown")
        self.assertEqual(df.humanize("nao e data", lang="pt"), "desconhecido")

    def test_vazio_e_none(self):
        for valor in ("", None, 0, []):
            self.assertEqual(df.humanize(valor), "unknown")

    def test_rotulo_de_desconhecido_customizavel(self):
        self.assertEqual(df.humanize(None, unknown="sem data"), "sem data")

    def test_idioma_desconhecido_cai_no_en(self):
        self.assertIn("July", df.humanize("2026-07-31T16:45:00+00:00", lang="klingon"))

    def test_forma_curta(self):
        curto = df.short("2026-07-31T16:45:00+00:00", lang="pt")
        self.assertRegex(curto, r"^\d{2}/\d{2} \d{2}:\d{2}$")
        self.assertRegex(df.short("2026-07-31T16:45:00+00:00", lang="en"),
                         r"^\d{2}/\d{2} \d{2}:\d{2} (AM|PM)$")

    def test_nunca_levanta(self):
        for valor in ({}, object(), b"bytes", float("nan")):
            self.assertIsInstance(df.humanize(valor), str)


class TestMonitor(unittest.TestCase):
    def test_clock_text_usa_o_formatador(self):
        from governor.monitor import Monitor
        texto = Monitor._clock_text("2026-07-31T16:45:00+00:00")
        self.assertNotIn("+00:00", texto, "voltou a imprimir ISO cru")
        self.assertNotIn("T16:45", texto)
        self.assertTrue(any(m in texto for m in df.MONTHS["pt"] + df.MONTHS["en"]), texto)

    def test_clock_text_sem_valor(self):
        self.assertIn(Monitor_clock_none(), ("desconhecido", "unknown"))

    def test_heartbeat_nao_manda_iso_cru(self):
        fonte = (RAIZ / "governor" / "monitor.py").read_text(encoding="utf-8")
        trecho = fonte.split("ainda pausado", 1)[1][:400]
        self.assertNotIn("reset={self._reset_at_iso", trecho,
                         "o heartbeat voltou a mandar o ISO cru")
        self.assertIn("_clock_text", trecho)


def Monitor_clock_none():
    from governor.monitor import Monitor
    return Monitor._clock_text(None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
