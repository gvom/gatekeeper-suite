"""Os consumidores Telegram sob os dois modos: lease, escopo, transporte e offset.

Quatro invariantes, e cada um existe por causa de um defeito concreto:

  * **o lease `telegram-poll` só é tomado por quem pesca.** Ele serializa ciclos de `getUpdates`
    concorrentes. No híbrido quem pesca é o broker; tomá-lo aqui bloquearia o próximo pedido de
    permissão por um recurso que ninguém disputa. Cinco pontos tomavam o lease, e até a fase 3 só o
    wrapper do endurecimento perguntava pela capacidade;
  * **ninguém fala com a Bot API por fora do transporte.** `governor/remote.py::_builtin_transport`
    montava a própria URL com `urllib` e era cego ao modo — e roda no monitor do governor, processo
    onde `sys.modules["gatekeeper"]` nunca existe, então nem o `_lazy_transport` o alcançava. No
    híbrido com broker, era o par de `getUpdates` proibido;
  * **cada fluxo tem seu rótulo de consumidor.** No legado é inerte. No híbrido é o cursor no
    broker: sem ele, o primeiro a ler consome o update dos demais;
  * **o offset do `config-trigger` é por modo.** No legado é o número que vai para a Bot API; no
    híbrido o cursor vive no broker. Compartilhar o arquivo faria uma troca de modo pular ou
    reprocessar updates, e o sintoma seria "o /config parou de responder", sem nada no log.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core.remote import mode as rm  # noqa: E402

LIGADO = {"GATEKEEPER_REMOTE": "telegram"}
# Uma origem so para o fixture. O commit 56c87b9 existe porque copias de token derivaram.
from test_remote_mode import TOKEN_FALSO as TOKEN  # noqa: E402


def _no_modo(modo: str, extra=None):
    """Contexto com o modo dado e o modo do processo re-resolvido."""
    rm.reset_active_mode()
    return mock.patch.dict("os.environ",
                           {**LIGADO, "GATEKEEPER_REMOTE_MODE": modo,
                            "GATEKEEPER_REMOTE_TOKEN": TOKEN,
                            "GATEKEEPER_REMOTE_CHAT_ID": "42", **(extra or {})},
                           clear=False)


class TestLeasePorCapacidade(unittest.TestCase):
    """Nenhum ponto pode tomar `telegram-poll` num modo que não pesca."""

    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def _leases_tomados(self, modo, chamada):
        """Roda `chamada` no modo dado e devolve os nomes de lease pedidos."""
        import importlib
        from suite_core import locks
        pedidos = []
        real = locks.FileLease

        class _Espiao(real):                     # type: ignore[misc,valid-type]
            def __init__(self, nome, *a, **k):
                pedidos.append(nome)
                super().__init__(nome, *a, **k)

        # Substitui o nome em TODO modulo que o ligou no import. `governor/remote.py` e
        # `config_trigger.py` fazem `from suite_core.locks import FileLease` no topo, entao trocar
        # so o atributo de `suite_core.locks` nao alcanca o caminho vivo — o duble ficaria mudo e
        # o teste verde por acidente.
        alvos = [locks]
        for nome in ("governor.remote", "governor.config_trigger", "plan_review.telegram"):
            try:
                alvos.append(importlib.import_module(nome))
            except Exception:
                pass
        salvos = [(m, getattr(m, "FileLease", None)) for m in alvos]
        with _no_modo(modo):
            rm.reset_active_mode()
            for m, orig in salvos:
                if orig is not None:
                    m.FileLease = _Espiao
            try:
                chamada()
            except Exception:
                pass
            finally:
                for m, orig in salvos:
                    if orig is not None:
                        m.FileLease = orig
        return pedidos

    def test_governor_ask_nao_toma_lease_no_hibrido(self):
        from governor.remote import RemoteInteractionBridge

        def chamar():
            ponte = RemoteInteractionBridge(enabled=True, chat_id="42",
                                            transport=lambda *a, **k: {"ok": False})
            ponte.ask("q", [("a", "A")])

        self.assertIn("telegram-poll", self._leases_tomados("legacy", chamar))
        self.assertNotIn("telegram-poll", self._leases_tomados("hybrid", chamar))

    def test_config_trigger_nao_toma_lease_no_hibrido(self):
        from governor import config_trigger

        def chamar():
            config_trigger.poll_once(transport=lambda *a, **k: {"ok": False})

        with mock.patch.object(config_trigger, "_enabled", lambda: True):
            self.assertNotIn("telegram-poll", self._leases_tomados("hybrid", chamar))

    def test_nenhum_ponto_do_projeto_toma_o_lease_sem_perguntar(self):
        """Varredura estrutural: todo `FileLease("telegram-poll"` tem de estar sob uma checagem de
        `polls_directly()`. É o invariante que impede o próximo ponto novo de esquecer."""
        alvos = []
        for caminho in list(RAIZ.rglob("*.py")):
            rel = caminho.relative_to(RAIZ).as_posix()
            if "__pycache__" in rel or rel.startswith("tests/") or "/tests/" in rel:
                continue
            fonte = caminho.read_text(encoding="utf-8", errors="replace")
            # Por AST: a primeira versao desta varredura casava a string no texto e acusava
            # `config_registry.py`, `consumer.py` e `remote_health.py`, que so CITAM o nome do
            # lease em docstring. Procurar mencao em vez de construcao e o mesmo erro que ja
            # apareceu tres vezes neste trabalho.
            import ast
            try:
                arvore = ast.parse(fonte)
            except SyntaxError:
                continue
            # Por FUNCAO, nao por arquivo. A versao anterior aceitava o arquivo inteiro se
            # `polls_directly` aparecesse em qualquer lugar dele — um segundo `FileLease` sem
            # guarda no mesmo arquivo passava verde, embora o docstring prometa que TODA
            # construcao esteja sob a checagem.
            def _constroi(no):
                return any(
                    isinstance(x, ast.Call)
                    and getattr(x.func, "id", getattr(x.func, "attr", "")) == "FileLease"
                    and x.args and isinstance(x.args[0], ast.Constant)
                    and x.args[0].value == "telegram-poll"
                    for x in ast.walk(no))

            def _pergunta(no):
                return any(
                    (isinstance(x, ast.Name) and x.id == "polls_directly")
                    or (isinstance(x, ast.Attribute) and x.attr == "polls_directly")
                    for x in ast.walk(no))

            for escopo in [n for n in ast.walk(arvore)
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                if _constroi(escopo) and not _pergunta(escopo):
                    alvos.append(f"{rel}::{escopo.name}")
            # Construcao fora de funcao: nada pode gate-ar, logo e sempre infracao.
            for no in arvore.body:
                if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if _constroi(no):
                    alvos.append(f"{rel}::<modulo>")
        self.assertEqual(sorted(alvos), [],
                         f"tomam telegram-poll sem perguntar a capacidade: {sorted(alvos)}")


class TestNinguemFalaDireto(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def test_builtin_transport_passa_pelo_compartilhado(self):
        """Era o segundo caminho direto à Bot API, cego ao modo, no processo onde
        `sys.modules["gatekeeper"]` não existe."""
        from governor import remote as gr
        vistos = []
        with _no_modo("legacy"):
            rm.reset_active_mode()
            with mock.patch("suite_core.remote.telegram_direct.direct_telegram_api",
                            lambda *a, **k: vistos.append(k.get("token")) or {"ok": True}):
                with mock.patch("suite_core.remote.telegram_transport.direct_telegram_api",
                                lambda *a, **k: vistos.append(k.get("token")) or {"ok": True}):
                    r = gr._builtin_transport("getMe", {}, 5)
        self.assertTrue(r.get("ok"))
        self.assertEqual(vistos, [TOKEN])

    def test_builtin_transport_nao_toca_a_rede_no_hibrido(self):
        """Sem broker o transporte recusa; o que não pode é ele cair no caminho direto.

        A primeira versão deste teste usava `assertRaises(Exception)` com um sentinela que
        levantava `AssertionError` — subclasse de `Exception`. Ele passava **também** quando o
        híbrido vazava para a rede, que é o único caso que ele existe para pegar. Agora o tipo
        esperado é o do transporte, o sentinela levanta `BaseException` (que `assertRaises` não
        captura) e um sinalizador registra o vazamento de forma independente.
        """
        import urllib.request
        from governor import remote as gr
        from suite_core.remote import RemoteTransportUnavailable

        vazou = []

        def _nao(*_a, **_k):
            vazou.append(True)
            raise BaseException("o hibrido nao pode falar direto com a Bot API")

        with _no_modo("hybrid"):
            rm.reset_active_mode()
            with mock.patch.object(urllib.request, "urlopen", _nao):
                with self.assertRaises(RemoteTransportUnavailable):
                    gr._builtin_transport("getMe", {}, 5)
        self.assertEqual(vazou, [], "o hibrido chegou a rede")

    def test_o_alias_de_urlopen_sumiu(self):
        """`_urlopen` existia "para o teste substituir a camada HTTP" — um dublê num nome que só o
        teste usava. Com a delegação, quem substitui é `urllib.request.urlopen`."""
        from governor import remote as gr
        self.assertFalse(hasattr(gr, "_urlopen"))

    def test_a_forma_de_tres_argumentos_e_preservada(self):
        """`Transport = Callable[[str, dict, int], dict]` é contrato: há dublês de teste com
        exatamente essa assinatura, fora do alcance da trava do harness."""
        import inspect
        from governor import remote as gr
        params = list(inspect.signature(gr._builtin_transport).parameters.values())
        self.assertEqual([p.name for p in params], ["method", "params", "timeout"])
        self.assertTrue(all(p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD for p in params))


class TestEscopoDeConsumidor(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def _consumidor_visto(self, chamada):
        """Rótulo corrente no momento em que o transporte é chamado."""
        from suite_core.remote import consumer as cons
        visto = []
        with _no_modo("legacy"):
            rm.reset_active_mode()
            chamada(lambda *a, **k: visto.append(cons.current_consumer()) or {"ok": False})
        return visto

    def test_governor_marca_o_proprio_fluxo(self):
        from governor.remote import RemoteInteractionBridge
        visto = self._consumidor_visto(
            lambda t: RemoteInteractionBridge(enabled=True, chat_id="42",
                                              transport=t).ask("q", [("a", "A")]))
        self.assertTrue(visto, "o transporte nao foi chamado")
        self.assertTrue(visto[0].startswith("governor:"), visto[0])

    def test_config_trigger_usa_rotulo_estavel(self):
        from governor import config_trigger
        with mock.patch.object(config_trigger, "_enabled", lambda: True):
            visto = self._consumidor_visto(
                lambda t: config_trigger.poll_once(transport=t))
        self.assertEqual(visto[:1], ["config-trigger"])

    def test_os_rotulos_sobrevivem_a_sanitizacao(self):
        """Um rótulo fora da forma é descartado e vira `anonymous:<pid>` — dois fluxos com rótulo
        inválido compartilhariam cursor, que é o defeito que o consumidor existe para impedir."""
        from suite_core.remote import consumer as cons
        for rotulo in ("governor:3f9a1c", "config-trigger", "plan-review-text",
                       "question:ab12", "elicitation:ab12"):
            with self.subTest(rotulo=rotulo):
                self.assertEqual(cons.sanitize_consumer(rotulo), rotulo)


class TestOffsetPorModo(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def test_o_arquivo_de_offset_difere_entre_os_modos(self):
        from governor import config_trigger
        with _no_modo("legacy"):
            rm.reset_active_mode()
            legado = config_trigger._offset_path()
        rm.reset_active_mode()
        with _no_modo("hybrid"):
            rm.reset_active_mode()
            hibrido = config_trigger._offset_path()
        self.assertNotEqual(legado, hibrido)
        self.assertIn("hybrid", hibrido.name)


if __name__ == "__main__":
    unittest.main()
