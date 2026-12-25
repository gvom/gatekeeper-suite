"""Uma política só para o horário de silêncio: com som, sem som ou guardar para o resumo."""
from __future__ import annotations

from datetime import datetime
from unittest import mock

import pytest

from governor.config import load_config
from governor.remote import RemoteInteractionBridge
from governor.suggestion_ui import SuggestionSession
from suite_core import notifications as n
from suite_core import quiet_digest
from suite_core.remote import telegram_transport
from suite_core.run_manifest import ManifestStore

NIGHT, DAY = datetime(2026, 1, 1, 23), datetime(2026, 1, 1, 12)


@pytest.fixture(autouse=True)
def _config(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    return tmp_path


def _hours(quiet: bool) -> None:
    hora = datetime.now().hour
    inicio = hora if quiet else (hora + 6) % 24
    n.NotificationPreferenceStore().save(
        n.NotificationPreferences(quiet_start=inicio, quiet_end=(inicio + 3) % 24))


class _Tg:
    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    def __call__(self, method, params, timeout):
        self.sent.append(params)
        return {"ok": self.ok, "result": {"message_id": len(self.sent)}} if self.ok else {"ok": False}


def _bridge(tg):
    return RemoteInteractionBridge(load_config(), enabled=True, transport=tg, chat_id="1")


@pytest.mark.parametrize("prefs,event,critical,when,expected", [
    ({}, "pause", False, DAY, n.SOUND),
    ({}, "pause", False, NIGHT, n.HOLD),
    ({}, "recovery", True, NIGHT, n.SILENT),
    ({}, n.SUGGESTIONS_EVENT, False, NIGHT, n.HOLD),
    ({"pause": False}, "pause", False, NIGHT, n.OFF),
    ({"quiet_end": 22}, "pause", False, NIGHT, n.SILENT),
])
def test_politica(prefs, event, critical, when, expected):
    base = {"quiet_start": 22, "quiet_end": 7, **prefs}
    assert n.NotificationPreferences(**base).delivery(event, critical=critical, now=when) == expected


def test_aviso_no_silencio_fica_guardado_e_chega_uma_vez_no_resumo():
    tg = _Tg()
    _hours(quiet=True)
    assert _bridge(tg).notify("terminou a build", "completion") is True
    assert _bridge(tg).send_digest() is False
    assert tg.sent == []
    _hours(quiet=False)
    ponte = _bridge(tg)
    assert ponte.send_digest() is True
    assert ponte.send_digest() is False
    assert len(tg.sent) == 1 and "terminou a build" in tg.sent[0]["text"]


def test_resumo_que_falhou_volta_para_a_fila():
    _hours(quiet=True)
    _bridge(_Tg()).notify("a", "completion")
    _hours(quiet=False)
    assert _bridge(_Tg(ok=False)).send_digest() is False
    tg = _Tg()
    assert _bridge(tg).send_digest() is True
    assert len(tg.sent) == 1


def test_sugestao_so_chega_junto_do_resumo_com_os_botoes():
    loja = ManifestStore()
    loja.open_run(session_id="s1", goal="g", plan_path="p", phases=[], planned_tests=[], acceptance=[])
    loja.add_suggestion("s1", title="Trocar o cache", why="porque sim")
    tg = _Tg()
    _hours(quiet=True)
    for _ in range(2):
        assert SuggestionSession("1", tg, store=loja).publish(loja.load("s1")) is False
    assert tg.sent == [] and len(quiet_digest._read()) == 1
    _hours(quiet=False)
    _bridge(tg).send_digest()
    assert len(tg.sent) == 1 and "Trocar o cache" in tg.sent[0]["text"]
    assert tg.sent[0]["reply_markup"]["inline_keyboard"]


@pytest.mark.parametrize("quiet", [True, False])
def test_o_que_espera_resposta_sai_na_hora_e_sem_som_no_silencio(quiet):
    _hours(quiet)
    with mock.patch.object(telegram_transport, "needs_broker", return_value=False), \
            mock.patch.object(telegram_transport, "direct_telegram_api", return_value={"ok": True}) as envio:
        telegram_transport.telegram_api("sendMessage", {"text": "posso?"}, 5, token="t")
        telegram_transport.telegram_api("getUpdates", {}, 5, token="t")
    assert envio.call_args_list[0][0][1].get("disable_notification", False) is quiet
    assert "disable_notification" not in envio.call_args_list[1][0][1]


def test_resumo_mostra_os_mais_novos_e_conta_o_resto():
    texto = quiet_digest.render([{"ts": 1, "text": f"aviso-{i:03d}"} for i in range(25)])
    assert "aviso-024" in texto and "aviso-004" not in texto and "5" in texto


def test_resumo_longo_cabe_em_uma_mensagem_do_telegram():
    texto = quiet_digest.render([{"ts": 1, "text": f"{i:03d} " + "🌅" * 300} for i in range(25)])
    assert len(texto.encode("utf-16-le")) // 2 <= 4096
    assert "024" in texto and "000" not in texto


def test_sugestao_guardada_volta_para_a_fila_quando_a_publicacao_falha():
    quiet_digest.add(n.SUGGESTIONS_EVENT, "1", "s1")
    _hours(quiet=False)
    with mock.patch.object(SuggestionSession, "publish", side_effect=OSError):
        _bridge(_Tg()).send_digest()
    assert len(quiet_digest._read()) == 1
