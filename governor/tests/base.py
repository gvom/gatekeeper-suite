"""Base de teste: tmp dir + env de caminhos isolados + config fresca."""
import os
import shutil
import tempfile
import unittest

from governor.config import load_config

_PATH_ENVS = (
    "GOVERNOR_STATE_FILE_PATH",
    "GOVERNOR_CHECKPOINT_PATH",
    "GOVERNOR_LOG_FILE_PATH",
    "GOVERNOR_LOCK_FILE_PATH",
    "GOVERNOR_INFLIGHT_DIR_PATH",
)
# Fora do prefixo `GOVERNOR_`, então não é pego pela varredura abaixo.
# `GATEKEEPER_REMOTE_MODE` entrou em 2026-08-17: numa máquina com `hybrid` exportado (o bloco
# `env` do settings.json injetado no shell), os testes que resolvem transporte de verdade
# herdavam o modo e exigiam um BROKER vivo — quatro testes de `test_remote.py` reprovavam na
# máquina do dono e passavam no CI, o mesmo modo de falha documentado abaixo para GOVERNOR_*.
_TUNING_ENVS = ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_MODE",
                "GATEKEEPER_OLLAMA_MANAGE", "GATEKEEPER_OMNIROUTE_MANAGE",
                "GATEKEEPER_UI_LANGUAGE")
# Rodada 11: o monitor sobe Ollama/OmniRoute de verdade quando ve sessao viva. Em teste, nunca.
_SERVICOS_LOCAIS_DESLIGADOS = ("GATEKEEPER_OLLAMA_MANAGE", "GATEKEEPER_OMNIROUTE_MANAGE")


def _envs_a_neutralizar():
    """Todo `GOVERNOR_*` do ambiente, não uma lista escrita à mão.

    A lista enumerada que existia aqui cobria cinco chaves e ficou para trás quando
    `GOVERNOR_MAX_USAGE_SEVEN_DAY` nasceu: quem configurasse esse teto no `settings.json` via
    ambiente injetado herdava o valor dentro do teste e via `test_each_window_carries_its_own_ceiling`
    reprovar com o número da própria máquina — 99 no lugar do 97 que o teste declara. Passava no CI,
    reprovava na máquina de quem usa o produto, e a lista não tinha como avisar que estava incompleta.

    Varrer o prefixo não tem esse modo de falha: chave de sintonia nova já nasce isolada.
    """
    return tuple(k for k in os.environ if k.startswith("GOVERNOR_")) + _TUNING_ENVS


class GovernorTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="gov-test-")
        # Suite state (Telegram lease, notification preferences) resolves through
        # CLAUDE_CONFIG_DIR. Without an isolated one the tests share the lease with a
        # live Gatekeeper approval and read the user's real preferences.
        self._previous_config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(self.tmpdir, "claude")
        os.environ["GOVERNOR_STATE_FILE_PATH"] = os.path.join(self.tmpdir, "state.json")
        os.environ["GOVERNOR_CHECKPOINT_PATH"] = os.path.join(self.tmpdir, "checkpoint.json")
        os.environ["GOVERNOR_LOG_FILE_PATH"] = os.path.join(self.tmpdir, "governor.log")
        os.environ["GOVERNOR_LOCK_FILE_PATH"] = os.path.join(self.tmpdir, "monitor.lock")
        os.environ["GOVERNOR_INFLIGHT_DIR_PATH"] = os.path.join(self.tmpdir, "inflight")
        # Guardar antes de remover: o processo de teste herda a sintonia real de quem roda, e
        # devolvê-la no fim evita que a primeira classe de teste a apague para todas as seguintes.
        self._env_anterior = {}
        for k in _envs_a_neutralizar():
            if k in _PATH_ENVS:
                continue  # o setUp define esses logo abaixo, apontando para o tmpdir
            self._env_anterior[k] = os.environ.pop(k, None)
        # O modo remoto é CONGELADO por processo (`active_mode`): sem o reset, o primeiro teste
        # que resolveu transporte congela o modo da máquina para toda a suíte, e neutralizar o
        # env acima não desfaz nada.
        for k in _SERVICOS_LOCAIS_DESLIGADOS:
            os.environ[k] = "false"
        # Os textos conferidos aqui sao os em portugues; sem fixar, valia o idioma de quem roda.
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        self._reset_remote_mode()
        self.cfg = load_config()

    @staticmethod
    def _reset_remote_mode():
        # `mode`, não a fachada: `reset_active_mode` não é exportado de propósito (docstring
        # dele) — e o try/except NÃO pode engolir ImportError daqui, senão o reset vira no-op
        # silencioso e o isolamento morre sem aviso (foi exatamente o primeiro rascunho).
        from suite_core.remote.mode import reset_active_mode
        reset_active_mode()

    def reload_cfg(self):
        self.cfg = load_config()
        return self.cfg

    def tearDown(self):
        for k in _envs_a_neutralizar():
            os.environ.pop(k, None)
        for k, valor in getattr(self, "_env_anterior", {}).items():
            if valor is not None:
                os.environ[k] = valor
        # Devolvido o ambiente real, o congelamento volta a refletir a máquina — não o teste.
        self._reset_remote_mode()
        if self._previous_config_dir is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._previous_config_dir
        shutil.rmtree(self.tmpdir, ignore_errors=True)
