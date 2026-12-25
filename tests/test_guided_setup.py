"""Configuração guiada: assistente, Telegram e Mini App sem editar arquivo."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import installer_wizard as iw
from suite_core import connect

ROOT = Path(__file__).resolve().parent.parent


def _prompt(*respostas, visual=False):
    fila, telas = list(respostas), []

    class _Visual(iw.Prompt):
        pass
    _Visual.visual = visual
    p = _Visual(input_fn=lambda texto: (telas.append(texto), fila.pop(0) if fila else "")[1],
                secret_fn=lambda _t: "chave", output_fn=telas.append)
    p.telas = telas
    return p


# ── reconfigurar parte do que está gravado ───────────────────────────────────
def test_so_enter_mantem_a_configuracao_atual():
    atual = {"GATEKEEPER_BACKEND_CHAIN": "ollama", "GATEKEEPER_AUTO_FLOOR": "open",
             "GATEKEEPER_FAILOPEN_MAX_RISK": "low", "GATEKEEPER_SMART_REVIEW": "false",
             "GATEKEEPER_THIRD_PARTY_MINIMAL": "false", "GATEKEEPER_CLAUDE_HEADLESS": "false"}
    novo = iw.configure_gatekeeper(_prompt(), atual)
    assert {k: novo[k] for k in atual} == atual
    for nome in ("recommended", "conservative", "relaxed"):
        assert iw.configure_governor(_prompt(), iw.governor_preset(nome)) == iw.governor_preset(nome)
    proprio = {"GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "80", "GOVERNOR_SAFETY_MARGIN_MS": "240000"}
    novo = iw.configure_governor(_prompt(), proprio)
    assert {k: novo[k] for k in proprio} == proprio


def test_na_interface_visual_a_ordem_dos_modelos_e_perguntada():
    p = _prompt("2", "", visual=True)
    assert iw._in_priority_order(p, ["ollama", "gemini", "openai"], []) == ["gemini", "ollama", "openai"]
    assert iw._in_priority_order(_prompt(visual=True), ["ollama", "gemini"], ["gemini", "ollama"]) == ["gemini", "ollama"]


# ── sem modelo ───────────────────────────────────────────────────────────────
def test_reconhece_quando_nao_ha_modelo():
    ruim, bom = iw.CheckResult("x", False, False, ""), iw.CheckResult("x", False, True, "")
    headless = {"GATEKEEPER_CLAUDE_HEADLESS": "true"}
    assert iw.has_analysis_model({}, [bom], which=lambda _n: None)
    assert iw.has_analysis_model(headless, [ruim], which=lambda _n: "claude")
    assert not iw.has_analysis_model(headless, [ruim], which=lambda _n: None)
    assert not iw.has_analysis_model({}, [ruim], which=lambda _n: "claude")


@pytest.mark.parametrize("escolha,claude,esperado", [
    ("1", True, {"GATEKEEPER_BACKEND_CHAIN": "gemini", "GATEKEEPER_GEMINI_API_KEY": "chave"}),
    ("2", True, {"GATEKEEPER_BACKEND_CHAIN": "ollama", "GATEKEEPER_FAILOPEN_MAX_RISK": "low"}),
    ("3", True, {"GATEKEEPER_CLAUDE_HEADLESS": "true"}),
    ("4", True, {"GATEKEEPER_FAILOPEN_MAX_RISK": "low"}),
    ("3", False, {"GATEKEEPER_FAILOPEN_MAX_RISK": "low"}),
])
def test_oferece_saidas_e_risco_medio_nao_passa_sem_analise(escolha, claude, esperado):
    env = iw.offer_analysis_model(_prompt(escolha), {}, which=lambda _n: "claude" if claude else None)
    assert esperado.items() <= env.items()


# ── Telegram ─────────────────────────────────────────────────────────────────
def test_telegram_explica_o_botfather_e_sugere_o_prazo_documentado(monkeypatch):
    monkeypatch.setattr(iw, "telegram_bot_username", lambda *_a, **_k: "meubot")
    monkeypatch.setattr(iw, "discover_telegram_chat_id", lambda *_a, **_k: "123")
    p = _prompt()
    env = iw.configure_telegram(p, {}, ask=False)
    assert env["GATEKEEPER_REMOTE_CHAT_ID"] == "123" and env["GATEKEEPER_REMOTE_TIMEOUT"] == "200"
    assert any("BotFather" in str(t) for t in p.telas)


# ── Mini App ─────────────────────────────────────────────────────────────────
def test_caminho_padrao_usa_a_pagina_oficial_e_o_tunel():
    env = connect.plan(_prompt(), which=lambda _n: "cloudflared")
    assert env["GATEKEEPER_MINIAPP_STATIC_URL"] == connect.OFFICIAL_PAGE
    assert (env["GATEKEEPER_MINIAPP_TUNNEL"], env["GATEKEEPER_MINIAPP_ENABLED"]) == ("cloudflared", "true")


def test_pagina_propria_e_endereco_fixo():
    p = _prompt("2", "http://sem-tls.dev", "https://eu.dev/gk/", "2", "https://pc.eu.dev")
    env = connect.plan(p)
    assert env["GATEKEEPER_MINIAPP_STATIC_URL"] == "https://eu.dev/gk/"
    assert (env["GATEKEEPER_MINIAPP_TUNNEL"], env["GATEKEEPER_MINIAPP_API_URL"]) == ("none", "https://pc.eu.dev")
    direto = connect.plan(_prompt(), page_url="https://eu.dev/", api_url="https://pc.eu.dev")
    assert direto["GATEKEEPER_MINIAPP_API_URL"] == "https://pc.eu.dev"
    with pytest.raises(ValueError):
        connect.plan(_prompt(), page_url="http://eu.dev/")


def test_sem_cloudflared_diz_como_instalar():
    p = _prompt()
    connect.plan(p, which=lambda _n: None)
    assert any(connect.cloudflared_hint() in str(t) for t in p.telas)


@pytest.mark.parametrize("url", ["", "http://a.dev", "https://u:p@a.dev", "https://a.dev/?x=1", "https://a.dev/#x", "https://"])
def test_enderecos_recusados(url):
    assert connect.https_url(url) == ""


def test_espera_termina_quando_responde_ou_no_prazo():
    relogio = iter(range(0, 1000, 10))
    assert not connect.wait_public(lambda: "https://a", lambda _u: False, clock=lambda: next(relogio), sleep=lambda _s: None)
    assert connect.wait_public(lambda: "https://a", lambda _u: True, sleep=lambda _s: None)


def test_exporta_a_pagina_e_recusa_pasta_com_conteudo(tmp_path):
    destino = tmp_path / "site"
    assert connect.export_page(str(destino), ROOT) >= 10
    assert (destino / "index.html").is_file() and not (destino / "README.md").exists()
    with pytest.raises(FileExistsError):
        connect.export_page(str(destino), ROOT)
    with pytest.raises(FileNotFoundError):
        connect.export_page(str(tmp_path / "x"), tmp_path)


@pytest.mark.parametrize("comando", [("telegram", "setup"), ("miniapp", "setup")])
def test_sem_terminal_sai_em_vez_de_esperar(tmp_path, comando):
    ambiente = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path)}
    (tmp_path / "settings.json").write_text('{"env": {"GATEKEEPER_REMOTE": "telegram"}}', encoding="utf-8")
    saida = subprocess.run([sys.executable, str(ROOT / "suite_cli.py"), *comando], stdin=subprocess.DEVNULL,
                           capture_output=True, env=ambiente, timeout=30)
    assert saida.returncode == 2
