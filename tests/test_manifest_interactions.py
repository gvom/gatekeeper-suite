"""Interações registradas no manifesto, fechamento da execução e varredura de abandono.

Fecha o laço que faltava. Antes disto o ciclo de vida existia mas **nada o transicionava**: todo
manifesto ficava `ACTIVE` para sempre, `prune` recusava removê-lo — corretamente — e os arquivos só
acumulavam. E `pending_interaction` era escrito apenas no caminho de permissão, então uma pergunta
do `AskUserQuestion` ou de um servidor MCP não aparecia em estado nenhum.

O ponto de maior risco aqui não é falhar em bloquear: é bloquear para sempre. Uma interação que
nunca fecha faria o verificador recusar encerrar todo turno seguinte por causa de uma pergunta já
respondida — pior que não ter registro. Por isso metade destes testes verifica a **liberação**.

`CLAUDE_CONFIG_DIR` isolado em todos eles: `sweep_abandoned` e `prune` escrevem e apagam, e a sessão
que executa a suíte tem manifesto próprio no diretório real.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import run_manifest as rm  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mi-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = rm.ManifestStore()
        self.store.open_run(session_id="s", goal="g", plan_path="p",
                            phases=[{"id": "f1", "title": "t"}], planned_tests=(), acceptance=())

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_isolamento_real(self):
        self.assertTrue(str(rm.runs_dir()).startswith(str(self.tmp)))

    def abrir(self, ident="i1", tipo="ASK_USER_QUESTION", **kw):
        return self.store.record_interaction("s", interaction_id=ident, type=tipo, **kw)


class TestRegistro(Base):
    def test_abre_e_aponta(self):
        m = self.abrir(description="Qual escopo?", options=["A", "B"], channel="telegram")
        self.assertEqual(m.pending_interaction, "i1")
        self.assertEqual([i.status for i in m.interactions], ["WAITING_REMOTE"])
        self.assertEqual(m.interaction("i1").options, ("A", "B"))
        self.assertEqual(m.interaction("i1").channel, "telegram")
        self.assertTrue(m.interaction("i1").created_at)

    def test_descricao_e_redigida(self):
        m = self.abrir(description="token=ghp_abcdefghijklmnopqrstuvwxyz012345 segue")
        self.assertNotIn("ghp_abcdefghijklmnopqrstuvwxyz012345", m.interaction("i1").description)

    def test_opcoes_sao_redigidas(self):
        m = self.abrir(options=["Bearer sk-ant-api03-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])
        self.assertNotIn("sk-ant-api03", " ".join(m.interaction("i1").options))

    def test_registro_repetido_e_idempotente(self):
        self.abrir(description="d")
        antes = self.store.load("s")
        self.abrir(description="d")
        self.assertEqual(self.store.load("s").to_dict(), antes.to_dict())

    def test_created_at_nao_e_reescrito(self):
        primeiro = self.abrir(description="d").interaction("i1").created_at
        time.sleep(0.01)
        self.abrir(description="d", status="SENT")
        self.assertEqual(self.store.load("s").interaction("i1").created_at, primeiro)

    def test_tipo_invalido_recusado(self):
        with self.assertRaises(ValueError):
            self.abrir(tipo="QUALQUER_COISA")

    def test_estado_invalido_recusado(self):
        with self.assertRaises(ValueError):
            self.abrir(status="TALVEZ")

    def test_todos_os_tipos_do_pedido_existem(self):
        for tipo in ("ASK_USER_QUESTION", "PERMISSION_REQUEST", "ELICITATION", "PLAN_APPROVAL",
                     "SCOPE_DECISION"):
            self.assertIn(tipo, rm.INTERACTION_TYPES)

    def test_historico_tem_teto(self):
        # O manifesto e lido inteiro a cada `Stop`. Historico ilimitado faria o caminho mais
        # frequente da suite crescer sem fim.
        for n in range(rm.INTERACTION_CAP + 10):
            self.store.record_interaction("s", interaction_id=f"x{n}", type="ELICITATION",
                                          status="RESOLVED_ALLOW")
        self.assertEqual(len(self.store.load("s").interactions), rm.INTERACTION_CAP)


class TestLiberacao(Base):
    def test_resolver_libera_o_ponteiro(self):
        self.abrir()
        m = self.store.resolve_interaction("s", "i1", status="RESOLVED_ALLOW", resolution="A")
        self.assertEqual(m.pending_interaction, "")
        self.assertEqual(m.interaction("i1").status, "RESOLVED_ALLOW")
        self.assertEqual(m.interaction("i1").resolution, "A")
        self.assertTrue(m.interaction("i1").resolved_at)
        self.assertEqual(m.open_interactions(), [])

    def test_resolver_duas_vezes_nao_muda(self):
        self.abrir()
        primeira = self.store.resolve_interaction("s", "i1", status="RESOLVED_DENY")
        segunda = self.store.resolve_interaction("s", "i1", status="RESOLVED_DENY")
        self.assertEqual(segunda.interaction("i1").resolved_at,
                         primeira.interaction("i1").resolved_at)

    def test_ponteiro_orfao_e_liberado(self):
        # Ponteiro para id sem registro travaria o encerramento sem nada a mostrar.
        self.store.set_pending_interaction("s", "fantasma")
        m = self.store.resolve_interaction("s", "fantasma", status="TIMED_OUT")
        self.assertEqual(m.pending_interaction, "")

    def test_delegado_ao_terminal_nao_conta_como_aberto(self):
        # O prompt nativo resolve dentro da chamada de ferramenta e o `Stop` nao roda enquanto ela
        # esta em voo: ninguem marcaria a resolucao, e contar como aberta travaria tudo.
        self.abrir(status="DELEGATED_TERMINAL")
        self.assertEqual(self.store.load("s").open_interactions(), [])

    def test_estados_terminais_nao_contam_como_abertos(self):
        for n, estado in enumerate(("RESOLVED_ALLOW", "RESOLVED_DENY", "TIMED_OUT", "CANCELLED",
                                    "EXPIRED", "DELEGATED_TERMINAL")):
            self.store.record_interaction("s", interaction_id=f"t{n}", type="ELICITATION",
                                          status=estado)
        self.assertEqual(self.store.load("s").open_interactions(), [])


class TestVerificadorVe(Base):
    """A interação aberta tem de virar `WAITING_USER` no veredito, e sair quando resolve."""

    def veredito(self):
        from suite_core import completion_check as cc
        return cc.verify(self.store.load("s"), cc.Evidence())

    def test_interacao_aberta_e_waiting_user(self):
        self.abrir(description="Qual escopo?")
        from suite_core import completion_check as cc
        self.assertEqual(self.veredito().state, cc.WAITING_USER)

    def test_resolver_sai_de_waiting_user(self):
        from suite_core import completion_check as cc
        self.abrir()
        self.store.resolve_interaction("s", "i1", status="RESOLVED_ALLOW")
        self.assertNotEqual(self.veredito().state, cc.WAITING_USER)

    def test_fase_waiting_user_tambem_bloqueia(self):
        from suite_core import completion_check as cc
        self.store.record_phase("s", "f1", "waiting_user")
        self.assertEqual(self.veredito().state, cc.WAITING_USER)

    def test_waiting_user_conta_como_fase_aberta(self):
        self.store.record_phase("s", "f1", "waiting_user")
        self.assertEqual([f.id for f in self.store.load("s").pending()], ["f1"])


class TestProtecao(Base):
    def fechar_com_fase_pronta(self):
        self.store.record_phase("s", "f1", "done", evidence=["ok"])
        self.store.close_run("s", rm.ABANDONED)

    def test_interacao_aberta_protege_mesmo_sem_ponteiro(self):
        self.abrir()
        self.store.set_pending_interaction("s", "")
        self.fechar_com_fase_pronta()
        self.assertIn("aberta", self.store.protected(self.store.load("s")))

    def test_sugestao_pendente_protege(self):
        self.store.add_suggestion("s", title="algo")
        self.fechar_com_fase_pronta()
        self.assertIn("sugesta", self.store.protected(self.store.load("s")))

    def test_sem_pendencia_pode_remover(self):
        self.fechar_com_fase_pronta()
        self.assertEqual(self.store.protected(self.store.load("s")), "")


class TestVarreduraDeAbandono(Base):
    def envelhecer(self, sessao="s", dias=10.0):
        caminho = rm.manifest_path(sessao)
        quando = time.time() - dias * 86400.0
        os.utime(caminho, (quando, quando))
        return caminho

    def test_simula_por_padrao(self):
        self.envelhecer()
        relatorio = self.store.sweep_abandoned(idle_days=1)
        self.assertTrue(relatorio["dryRun"])
        self.assertEqual(len(relatorio["marked"]), 1)
        self.assertEqual(self.store.load("s").lifecycle, rm.ACTIVE)

    def test_marca_quando_pedido(self):
        self.envelhecer()
        self.store.sweep_abandoned(idle_days=1, dry_run=False)
        manifesto = self.store.load("s")
        self.assertEqual(manifesto.lifecycle, rm.ABANDONED)
        self.assertTrue(manifesto.closed_at)

    def test_recente_nao_e_marcado(self):
        self.assertEqual(len(self.store.sweep_abandoned(idle_days=1)["marked"]), 0)

    def test_sessao_atual_nunca_e_marcada(self):
        self.envelhecer()
        relatorio = self.store.sweep_abandoned(idle_days=1, current_session="s", dry_run=False)
        self.assertEqual(len(relatorio["marked"]), 0)
        self.assertEqual(self.store.load("s").lifecycle, rm.ACTIVE)

    def test_ja_fechado_nao_e_remarcado(self):
        self.store.close_run("s", rm.COMPLETED)
        self.envelhecer()
        self.store.sweep_abandoned(idle_days=1, dry_run=False)
        self.assertEqual(self.store.load("s").lifecycle, rm.COMPLETED)

    def test_varredura_abre_caminho_para_prune(self):
        # O laco completo: sem a varredura, `prune` nunca teria o que remover.
        self.store.record_phase("s", "f1", "done", evidence=["ok"])
        self.envelhecer(dias=40.0)
        self.assertEqual(len(self.store.prune(older_than_days=30)["removed"]), 0)
        self.store.sweep_abandoned(idle_days=1, dry_run=False)
        self.envelhecer(dias=40.0)
        self.assertEqual(len(self.store.prune(older_than_days=30)["removed"]), 1)


class TestFechamentoPeloVerificador(Base):
    """`stop_verifier` é o único que fecha em execução bem-sucedida."""

    def test_tabela_cobre_os_vereditos_terminais(self):
        import stop_verifier as sv
        from suite_core import completion_check as cc
        for estado in (cc.COMPLETED, cc.COMPLETED_WITH_WARNINGS,
                       cc.COMPLETED_PENDING_SUGGESTIONS, cc.CANCELLED):
            self.assertIn(estado, sv.CLOSING)
        self.assertEqual(sv.CLOSING[cc.CANCELLED], rm.CANCELLED)

    def test_falha_nao_fecha(self):
        # Falha tem trabalho. Marca-la como terminada esconderia isso.
        import stop_verifier as sv
        from suite_core import completion_check as cc
        for estado in (cc.FAILED, cc.BLOCKED, cc.PENDING_WORK, cc.WAITING_USER):
            self.assertNotIn(estado, sv.CLOSING)

    def test_destinos_sao_ciclos_de_fechamento_validos(self):
        import stop_verifier as sv
        for destino in sv.CLOSING.values():
            self.assertIn(destino, rm.CLOSED_LIFECYCLES)


class TestHealth(Base):
    def test_item_de_manifesto_existe(self):
        from suite_core.health import build_health_report
        item = build_health_report().item("manifests")
        self.assertIsNotNone(item, "doctor nao diz nada sobre manifesto")
        self.assertIn(item.status, ("ok", "warning", "error"))

    def test_print_health_cai_no_texto_sem_tty(self):
        """Tabela `rich` redirecionada para arquivo ou pipe viraria borda ANSI dentro do texto de
        outra ferramenta. Sem TTY, o formato de referência continua sendo o de texto."""
        import io

        from suite_core.health import build_health_report, print_health, render_health
        buffer = io.StringIO()
        relatorio = build_health_report()
        usou_rich = print_health(relatorio, color=True, stream=buffer)
        self.assertFalse(usou_rich)
        self.assertIn("gatekeeper-suite health:", buffer.getvalue())
        self.assertEqual(buffer.getvalue().strip(),
                         render_health(relatorio, color=True).strip())

    def test_print_health_respeita_no_color(self):
        import io

        from suite_core.health import build_health_report, print_health
        buffer = io.StringIO()
        buffer.isatty = lambda: True
        self.assertFalse(print_health(build_health_report(), color=False, stream=buffer))

    def test_print_health_nunca_levanta(self):
        # E o diagnostico que se esta tentando ler quando algo esta errado; falha de renderizacao
        # nao pode custa-lo.
        import io

        from suite_core.health import build_health_report, print_health
        class Hostil(io.StringIO):
            def isatty(self):
                return True

        self.assertIsInstance(print_health(build_health_report(), stream=Hostil()), bool)

    def test_os_doze_itens_de_observabilidade_existem(self):
        from suite_core.health import build_health_report
        chaves = {i.key for i in build_health_report().items}
        for esperada in ("permission_request_hook_registered", "permission_request_remote_enabled",
                         "permission_request_last_probe", "ask_user_question_remote_enabled",
                         "interaction_store_available", "active_manifest_present",
                         "manifest_bootstrap_hook_registered", "manifest_bootstrap_last_success",
                         "manifest_cleanup_safe", "stop_verifier_registered",
                         "stop_verifier_last_decision", "pending_interactions"):
            self.assertIn(esperada, chaves)

    def test_vocabulario_de_severidade(self):
        from suite_core import observability as obs
        from suite_core.health import HealthItem
        # `DISABLED` mapeia para `ok`: desligado por escolha nao e problema, e pinta-lo de aviso
        # treinaria a pessoa a ignorar avisos.
        self.assertEqual(obs.STATUS_BY_LEVEL[obs.DISABLED], "ok")
        self.assertEqual(obs.STATUS_BY_LEVEL[obs.BROKEN], "error")
        self.assertEqual(HealthItem("x", "ok", "s").severity, "OK")
        self.assertEqual(HealthItem("x", "warning", "s").severity, "DEGRADED")
        self.assertEqual(HealthItem("x", "ok", "s", level=obs.DISABLED).severity, "DISABLED")

    def test_interacao_aberta_aparece_em_pending_interactions(self):
        self.abrir(description="Qual escopo?")
        from suite_core.health import build_health_report
        item = build_health_report().item("pending_interactions")
        self.assertEqual(item.severity, "DEGRADED")
        self.assertIn("awaiting resolution", item.summary)

    def test_cleanup_safe_reporta_ok_com_ativo_protegido(self):
        from suite_core.health import build_health_report
        item = build_health_report().item("manifest_cleanup_safe")
        self.assertEqual(item.severity, "OK", item.summary)
        self.assertIn("protected", item.summary)

    def test_avisa_quando_o_hook_nao_esta_registrado(self):
        # Sem o hook de abertura a suite fica cega nas sessoes com plano, e nada no doctor diria.
        # As DUAS fontes tem de ser neutralizadas: `settings.json` e o fragmento de politica. O
        # fragmento vive em caminho de sistema, fora do `CLAUDE_CONFIG_DIR` do teste, entao isolar
        # so o diretorio temporario deixava a politica real da maquina responder por ele — e numa
        # maquina em modo hardened este teste passava a afirmar o contrario do que verifica.
        from suite_core import observability as obs
        from suite_core.health import build_health_report
        (self.tmp / "settings.json").write_text('{"hooks": {}}', encoding="utf-8")
        original = obs.policy_hooks
        obs.policy_hooks = lambda: {}
        try:
            item = build_health_report().item("manifests")
        finally:
            obs.policy_hooks = original
        self.assertEqual(item.status, "warning")
        self.assertIn("not registered", item.summary)

    def test_a_politica_conta_como_registro(self):
        """Modo hardened: hook na politica e registro valido, nao ausencia.

        O contraponto do teste acima. Contar so o `settings.json` fazia o relatorio anunciar
        "hooks ausentes" exatamente quando a imposicao estava ativa — dizer que o sistema esta
        quebrado na sua configuracao mais forte e pior que nao dizer nada.
        """
        from suite_core import observability as obs
        from suite_core.health import build_health_report
        (self.tmp / "settings.json").write_text('{"hooks": {}}', encoding="utf-8")
        original = obs.policy_hooks
        obs.policy_hooks = lambda: {"PostToolUse": [{"matcher": "ExitPlanMode", "hooks": [
            {"type": "command", "command": 'py "x/manifest_bootstrap.py"'}]}]}
        try:
            item = build_health_report().item("manifests")
        finally:
            obs.policy_hooks = original
        self.assertEqual(item.status, "ok")
        self.assertIn("bootstrap registered", item.summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
