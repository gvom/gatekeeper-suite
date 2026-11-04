"""Rodada 11, Fase 5: Ollama e OmniRoute sobem com sessão viva e descem sem demanda."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import local_services as ls  # noqa: E402

ENV = {"GATEKEEPER_BACKEND_CHAIN": "omniroute,gemini,ollama"}


class _Mundo:
    """Serviços falsos: quem está de pé, quem foi iniciado e parado."""

    def __init__(self, de_pe=()):
        self.de_pe = set(de_pe)
        self.iniciados = []
        self.parados = []
        self.vivos = set()       # pids "nossos" ainda vivos
        self.confirma = True

    def healthy(self, s):
        return s in self.de_pe

    def start(self, s):
        self.iniciados.append(s)
        pid = 4000 + len(self.iniciados)
        self.vivos.add(pid)
        if self.confirma:
            self.de_pe.add(s)
        return {"pid": pid, "procStart": "1"}

    def stop(self, s, marca):
        self.parados.append(s)
        self.de_pe.discard(s)
        self.vivos.discard(marca.get("pid"))
        return True

    def alive(self, marca):
        return marca.get("pid") in self.vivos

    def ciclo(self, estado, *, demanda, agora, env=ENV):
        return ls.reconcile(env, demand=demanda, state=estado, now=agora,
                            healthy=self.healthy, start=self.start, stop=self.stop,
                            confirm=lambda s, m: self.confirma, alive=self.alive)


class ReconcileTests(unittest.TestCase):
    def test_sessao_viva_e_servico_parado_inicia_os_dois(self):
        mundo = _Mundo()
        estado, acoes = mundo.ciclo({}, demanda=True, agora=1000)
        self.assertEqual(sorted(mundo.iniciados), ["ollama", "omniroute"])
        self.assertTrue(estado["ollama"]["startedBySuite"])
        self.assertEqual({a.kind for a in acoes}, {"start"})

    def test_sem_demanda_para_so_depois_da_carencia(self):
        mundo = _Mundo()
        estado, _ = mundo.ciclo({}, demanda=True, agora=1000)
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1010)
        self.assertEqual(mundo.parados, [], "carencia evita oscilar")
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1010 + ls.DEFAULT_IDLE_S)
        self.assertEqual(sorted(mundo.parados), ["ollama", "omniroute"])
        self.assertEqual(estado, {})

    def test_demanda_volta_dentro_da_carencia_cancela_a_parada(self):
        mundo = _Mundo()
        estado, _ = mundo.ciclo({}, demanda=True, agora=1000)
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1010)
        estado, _ = mundo.ciclo(estado, demanda=True, agora=1100)
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1100 + ls.DEFAULT_IDLE_S - 1)
        self.assertEqual(mundo.parados, [])

    def test_servico_de_terceiros_nunca_e_parado(self):
        mundo = _Mundo(de_pe={"omniroute"})  # tarefa agendada ja subiu
        estado, _ = mundo.ciclo({}, demanda=True, agora=1000)
        self.assertEqual(mundo.iniciados, ["ollama"])
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1000)
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1000 + 10 * ls.DEFAULT_IDLE_S)
        self.assertEqual(mundo.parados, ["ollama"])
        self.assertIn("omniroute", mundo.de_pe)

    def test_fora_da_cadeia_nao_inicia(self):
        mundo = _Mundo()
        mundo.ciclo({}, demanda=True, agora=1000, env={"GATEKEEPER_BACKEND_CHAIN": "gemini"})
        self.assertEqual(mundo.iniciados, [])

    def test_manage_false_desliga_o_gerenciamento(self):
        mundo = _Mundo()
        env = dict(ENV, GATEKEEPER_OLLAMA_MANAGE="false")
        mundo.ciclo({}, demanda=True, agora=1000, env=env)
        self.assertEqual(mundo.iniciados, ["omniroute"])

    def test_desativado_pelo_dono_nao_inicia(self):
        mundo = _Mundo()
        env = dict(ENV, GATEKEEPER_BACKEND_DISABLED="omniroute")
        mundo.ciclo({}, demanda=True, agora=1000, env=env)
        self.assertEqual(mundo.iniciados, ["ollama"])

    def test_partida_falhada_espera_antes_de_tentar_de_novo(self):
        mundo = _Mundo()
        mundo.start = lambda s: (mundo.iniciados.append(s), None)[1]
        estado, acoes = mundo.ciclo({}, demanda=True, agora=1000)
        self.assertEqual({a.kind for a in acoes}, {"spawn_failed"})
        mundo.ciclo(estado, demanda=True, agora=1030)
        self.assertEqual(len(mundo.iniciados), 2, "sem nova tentativa dentro de SPAWN_RETRY_S")


class RevisaoMarcaTests(unittest.TestCase):
    """Revisao (HIGH): a marca `startedBySuite` nao pode fazer a suite parar servico alheio."""

    def test_sem_saude_apos_iniciar_nao_grava_marca_e_derruba_o_que_criou(self):
        mundo = _Mundo()
        mundo.confirma = False
        estado, acoes = mundo.ciclo({}, demanda=True, agora=1000)
        self.assertEqual(estado.get("ollama", {}).get("startedBySuite"), None)
        self.assertEqual(sorted(mundo.parados), ["ollama", "omniroute"])
        self.assertEqual({a.kind for a in acoes}, {"spawn_failed"})

    def test_pid_morto_descarta_a_marca_e_nao_para_o_servico_de_outro(self):
        mundo = _Mundo()
        estado, _ = mundo.ciclo({}, demanda=True, agora=1000)
        mundo.vivos.clear()          # o nosso morreu; outro dono subiu o servico
        mundo.de_pe = {"ollama", "omniroute"}
        mundo.parados.clear()
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1010)
        estado, _ = mundo.ciclo(estado, demanda=False, agora=1010 + 10 * ls.DEFAULT_IDLE_S)
        self.assertEqual(mundo.parados, [])
        self.assertEqual(mundo.de_pe, {"ollama", "omniroute"})


class DemandaTests(unittest.TestCase):
    def _s(self, sid):
        return SimpleNamespace(session_id=sid)

    def test_sem_sessao_nao_ha_demanda(self):
        self.assertFalse(ls.has_demand([], governor_paused=False, session_paused=lambda s: False))

    def test_governor_pausado_nao_ha_demanda(self):
        self.assertFalse(ls.has_demand([self._s("a")], governor_paused=True,
                                       session_paused=lambda s: False))

    def test_todas_pausadas_nao_ha_demanda(self):
        self.assertFalse(ls.has_demand([self._s("a"), self._s("b")], governor_paused=False,
                                       session_paused=lambda s: True))

    def test_uma_rodando_basta(self):
        self.assertTrue(ls.has_demand([self._s("a"), self._s("b")], governor_paused=False,
                                      session_paused=lambda s: s == "a"))


class SemJanelaTests(unittest.TestCase):
    """Dono (2026-11-04): iniciar o OmniRoute abria um terminal. DETACHED_PROCESS anula o
    CREATE_NO_WINDOW, e o `omniroute.cmd` (cmd.exe -> node) ganhava console visivel."""

    @unittest.skipUnless(os.name == "nt", "flags do Windows")
    def test_console_oculto_sem_detached(self):
        kw = ls._detached_kwargs()
        self.assertFalse(kw["creationflags"] & 0x00000008, "DETACHED_PROCESS anula o sem-janela")
        self.assertTrue(kw["creationflags"] & 0x08000000)  # CREATE_NO_WINDOW
        self.assertEqual(kw["startupinfo"].wShowWindow, 0)  # SW_HIDE

    def test_omniroute_roda_o_node_direto_sem_cmd(self):
        pasta = Path(tempfile.mkdtemp(prefix="omni-"))
        (pasta / "node_modules" / "omniroute" / "bin").mkdir(parents=True)
        (pasta / "node_modules" / "omniroute" / "bin" / "omniroute.mjs").write_text("", encoding="utf-8")
        cmd = pasta / "omniroute.cmd"
        cmd.write_text("", encoding="utf-8")
        with mock.patch("shutil.which", side_effect=lambda n: {"omniroute": str(cmd), "node": "node.exe"}.get(n)):
            comando = ls._omniroute_command({})
        self.assertEqual(comando[0], "node.exe")
        self.assertTrue(comando[1].endswith("omniroute.mjs"))
        self.assertEqual(comando[2:], ["serve", "--port", "20128", "--no-open"])


class SondaPorPortaTests(unittest.TestCase):
    """Gate ao vivo (2026-11-03): o OmniRoute da tarefa agendada as vezes demora >1,5s no HTTP;
    a sonda o dava por morto e a suite subia outro a cada ~2,5 min (porta ocupada, morria, e
    repetia). "De pe" agora e a porta aceitar conexao — lento nao e morto."""

    def test_enderecos(self):
        self.assertEqual(ls.service_address("ollama", {}), ("localhost", 11434))
        self.assertEqual(ls.service_address("omniroute", {}), ("localhost", 20128))
        self.assertEqual(ls.service_address("omniroute", {"GATEKEEPER_OMNIROUTE_URL": "http://h:9/v1/"}),
                         ("h", 9))

    def test_porta_aberta_conta_como_de_pe_mesmo_sem_responder_http(self):
        import socket
        servidor = socket.socket()
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)  # aceita conexao e nunca responde HTTP
        porta = servidor.getsockname()[1]
        try:
            env = {"GATEKEEPER_OLLAMA_URL": f"http://127.0.0.1:{porta}/api/chat"}
            self.assertTrue(ls.port_open("ollama", env))
        finally:
            servidor.close()
        self.assertFalse(ls.port_open("ollama", env))


if __name__ == "__main__":
    unittest.main()
