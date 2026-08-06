"""O isolamento de `tests/conftest.py` está de pé — e ninguém o apagou sem perceber.

Um `conftest.py` é invisível: ele não aparece em nenhum relatório, e apagá-lo ou enfraquecê-lo
deixa a suíte **verde**, só que lendo e escrevendo a instalação viva de quem roda. Foi assim antes
dele existir, e o custo foi medido: escritas em `~/.claude`, um caso reprovando com `220 != 60`
porque o prazo vinha do `settings.json` do dono, e o token dele disponível a qualquer teste que
chegasse a um transporte real.

Estes casos falham alto se o isolamento sair.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path


class TestASuiteNaoEnxergaAInstalacaoViva(unittest.TestCase):
    def test_o_config_aponta_para_um_temporario(self):
        base = os.environ.get("CLAUDE_CONFIG_DIR")
        self.assertTrue(base, "CLAUDE_CONFIG_DIR nao esta definido: o isolamento saiu")
        real = (Path.home() / ".claude").resolve()
        atual = Path(base).resolve()
        self.assertNotEqual(atual, real)
        self.assertNotIn(real, atual.parents,
                         f"o config da suite esta DENTRO da instalacao viva: {atual}")

    def test_nenhuma_chave_do_dono_sobreviveu(self):
        """Nenhum valor do ambiente de quem chamou o `pytest` está de pé.

        Comparado contra o que o conftest guardou, e não contra "o ambiente está vazio": vários
        testes põem as suas chaves durante a sessão e nem todos restauram, então a versão absoluta
        reprovava por lixo de terceiros — media a coisa errada, ainda que na direção certa.

        As duas grafias importam. `gatekeeper._mirror_env_prefixes` espelha `QWEN_GUARDIAN_*` em
        `GATEKEEPER_*` no import, então limpar só o canônico deixa o gêmeo ressuscitar o valor por
        `setdefault` — foi assim que um `220` do `settings.json` do dono reapareceu depois de a
        primeira limpeza parecer bastar.
        """
        from conftest import HERDADAS_DO_DONO
        sobreviventes = sorted(
            chave for chave, valor in HERDADAS_DO_DONO.items()
            if os.environ.get(chave) == valor
        )
        self.assertEqual(sobreviventes, [],
                         f"configuracao do dono vazou para a suite: {sobreviventes}")

    def test_o_token_do_dono_nao_esta_no_ambiente(self):
        """O caso que importa dos três: até `b7d6e1d`, três testes faziam `getUpdates` real contra
        o bot do dono porque o token estava aqui."""
        for grafia in ("GATEKEEPER_REMOTE_TOKEN", "QWEN_GUARDIAN_REMOTE_TOKEN"):
            with self.subTest(chave=grafia):
                self.assertIsNone(os.environ.get(grafia))


if __name__ == "__main__":
    unittest.main()
