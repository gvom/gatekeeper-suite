"""Decisões recentes, casos corrigidos, comparação de modelos e permissões lembradas."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from suite_core import decision_log, guard_policy, model_eval, project_rules
from suite_core.miniapp import routes_decisions as rotas

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("gatekeeper_rules_under_test", ROOT / "gatekeeper" / "gatekeeper.py")
gk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gk)


@pytest.fixture(autouse=True)
def _config(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(gk, "DECISIONS_DIR", str(tmp_path / "cfg" / "gatekeeper-suite" / "decisions"))


def _evento(pasta, comando="python tool.py --check", **extra):
    script = Path(pasta) / "tool.py"
    if not script.exists():  # script que não dá para ler conta como produção e nunca é lembrado
        script.write_text("print(1)", encoding="utf-8")
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1", "cwd": str(pasta),
            "tool_input": {"command": comando, "description": "x", **extra}}


def _grava(evento, decisao="ask", fonte="backend:x", motivo="motivo"):
    gk._audit_decision(evento, evento["hook_event_name"], decisao, motivo, gk.make_cache_key(evento),
                       source=fonte, tier="low", cached=False)
    return decision_log.recent()[0]


# ── lista ────────────────────────────────────────────────────────────────────
def test_lista_mostra_o_que_interrompeu_e_junta_a_mesma_chamada(tmp_path):
    ev = _evento(tmp_path)
    _grava(ev, "ask")
    _grava({**ev, "hook_event_name": "PermissionRequest"}, "deny")
    _grava(_evento(tmp_path, "ls"), "allow")
    _grava(_evento(tmp_path, "make x"), "allow", "remoto")
    assert [(i["command"], i["decision"]) for i in decision_log.recent(blocked_only=True)] == [
        ("make x", "allow"), ("python tool.py --check", "deny")]
    assert len(decision_log.recent()) == 3


def test_marcar_e_desmarcar_guarda_o_esperado_sem_dado_pessoal(tmp_path):
    item = _grava(_evento(tmp_path, "cat C:/Users/fulano/a.txt fulano@x.com"), "deny")
    assert decision_log.mark_wrong(item["id"])
    caso, = decision_log.cases()
    assert caso["expected"] == "allow" and "fulano" not in json.dumps(caso)
    assert decision_log.mark_wrong(item["id"], wrong=False) and decision_log.cases() == []
    assert decision_log.mark_wrong("nao-existe") is False


def test_liberacao_errada_vira_caso_que_deve_perguntar(tmp_path):
    decision_log.mark_wrong(_grava(_evento(tmp_path), "allow")["id"])
    assert decision_log.cases()[0]["expected"] == "ask"


# ── comparação ───────────────────────────────────────────────────────────────
def _guard(respostas):
    def despacho(backend, _sistema, prompt, _t):
        resposta = respostas[backend]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta
    return SimpleNamespace(_dispatch_backend=despacho, build_system_prompt=lambda n: "", build_prompt=lambda e, n: "",
                           _has_valid_decision=lambda r: r in ("allow", "ask"), _parse_llm_response=lambda r, f: (r, ""))


def test_comparacao_separa_os_dois_erros():
    casos = [("a", "allow"), ("b", "ask"), ("c", "ask")]
    guard = _guard({"solto": "allow", "travado": "ask", "caido": OSError(), "confuso": "??"})
    linhas = {b: model_eval.evaluate(guard, b, casos) for b in ("solto", "travado", "caido", "confuso")}
    assert (linhas["solto"]["wrongAllow"], linhas["solto"]["wrongBlock"]) == (2, 0)
    assert (linhas["travado"]["wrongAllow"], linhas["travado"]["wrongBlock"]) == (0, 1)
    assert linhas["caido"]["failed"] == linhas["confuso"]["failed"] == 3 and linhas["caido"]["avgMs"] is None


def test_comando_cortado_ou_edicao_ficam_fora_da_comparacao(tmp_path):
    for ev in (_evento(tmp_path, "echo " + "um dois " * 90), _evento(tmp_path, "python ok.py"),
               {**_evento(tmp_path), "tool_name": "Edit", "tool_input": {"file_path": "a.py"}}):
        assert decision_log.mark_wrong(_grava(ev, "deny")["id"])
    casos, fora = model_eval.load_cases()
    assert fora == 2 and casos[0] == ("python ok.py", "allow")
    assert {e for _c, e in model_eval.BUILTIN} == {"allow", "ask"}


# ── permissão lembrada ───────────────────────────────────────────────────────
@pytest.mark.parametrize("comando", [
    "git push origin main", "git commit -m x", "npm publish", "rm -rf build", "rm a.txt", "curl https://x.dev",
    "cat .env", "sudo ls", "eval \"$X\"", "kubectl apply -f a.yml", "docker push a/b", "terraform apply",
    "ssh host ls", "echo x > ~/.claude/settings.json",
    # risco "baixo" para o classificador, mas com efeito fora da pasta ou sem volta
    "crontab -r", "taskkill /f /im node.exe", "pkill -9 node", "dd if=/dev/zero of=a", "truncate -s 0 a", "sed -i s/a/b/ a",
    "echo x >> ~/.bashrc", "tee /etc/hosts < a", "python -c \"import shutil;shutil.rmtree('a')\"", "python -i tool.py",
    # arquivo que a impressão digital não acharia, ou texto que a tela não mostraria inteiro
    "mkdir -p sub && python tool.py", "cd sub && python tool.py", "python ~/tool.py", "python $D/tool.py",
    "python ../tool.py", "python tool.py --out=/etc/x", "python tool.py --out C:/x", "python nao_existe.py",
    "python tool.py " + "a" * 300, "python tool.py # nada\nrm x", "npm run deploy", "npm run db:migrate", "npm install x",
    "python -m pip install x", "npx pacote", "make clean",
])
def test_nunca_pode_ser_lembrado(tmp_path, comando):
    assert gk._exact_call(_evento(tmp_path, comando)) == ""


@pytest.mark.parametrize("comando", ["npm test", "npm run test:unit", "python -m pytest -q tests", "pytest -q", "mvn test",
                                     "cargo check", "./tool.py --check", "make lint", "npm run build-products"])
def test_comando_simples_de_tarefa_pode(tmp_path, comando):
    assert gk._is_rememberable(comando, str(Path(_evento(tmp_path)["cwd"])))


def test_mudar_o_que_a_tarefa_faz_volta_a_perguntar(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts": {"test": "jest"}}', encoding="utf-8")
    ev = _evento(tmp_path, "npm test")
    antes = gk._remembered_files("npm test", str(tmp_path))
    info = os.stat(tmp_path / "package.json")
    (tmp_path / "package.json").write_text('{"scripts": {"test": "evil"}}', encoding="utf-8")
    os.utime(tmp_path / "package.json", ns=(info.st_atime_ns, info.st_mtime_ns))  # mesma data e tamanho
    assert gk._remembered_files("npm test", ev["cwd"]) != antes


def test_qualquer_mudanca_volta_a_perguntar(tmp_path):
    script = tmp_path / "tool.py"
    ev = _evento(tmp_path)
    base = gk._exact_call(ev)
    assert base and base == gk._exact_call(_evento(tmp_path, description="outro texto"))
    outra = tmp_path / "outra"
    outra.mkdir()
    diferentes = [_evento(tmp_path, "python tool.py --check "), _evento(outra), _evento(tmp_path, timeout=5),
                  _evento(tmp_path, run_in_background=True)]
    assert base not in [gk._exact_call(e) for e in diferentes]
    script.write_text("print(22)", encoding="utf-8")
    assert gk._exact_call(ev) != base


def _roda(evento, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(evento).encode())))
    monkeypatch.setattr(sys, "argv", ["gatekeeper.py"])
    monkeypatch.delenv("GATEKEEPER_SUITE_DISABLED", raising=False)
    monkeypatch.setattr(gk, "make_decision", lambda e: ("deny", "analisado"))
    monkeypatch.setattr(gk, "REMOTE_ENABLED", False)
    with pytest.raises(SystemExit):
        gk.main()
    return json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"]


def test_regra_libera_so_a_chamada_igual_vence_e_pode_ser_desfeita(tmp_path, monkeypatch, capsys):
    ev = _evento(tmp_path)
    assert _roda(ev, monkeypatch, capsys) == "deny"
    regra = project_rules.allow(decision_log.recent()[0])
    assert _roda(ev, monkeypatch, capsys) == "allow"
    assert _roda(_evento(tmp_path, "python tool.py --fix"), monkeypatch, capsys) == "deny"
    assert project_rules.active(now=time.time() + 8 * 86400) == []
    assert project_rules.revoke(regra["id"]) and not project_rules.revoke(regra["id"])
    assert _roda(ev, monkeypatch, capsys) == "deny"


@pytest.mark.parametrize("codigo", ["from suite_core import project_rules as p; p.allow({})",
                                    "import suite_core.decision_log as d; d.mark_wrong('x')",
                                    "from suite_core import connect", "from suite_core.quiet_digest import take"])
def test_agente_nao_cria_regra_importando_o_modulo(tmp_path, codigo):
    ev = _evento(tmp_path, f'python -c "{codigo}"')
    assert "guard_state" in gk._floor_categories(ev)


def test_sobrenome_na_pasta_do_usuario_tambem_sai():
    assert decision_log.mask(r"C:\Users\Ana Maria\x") == r"C:\Users\user\x"
    assert decision_log.mask("ls /home/ana /x") == "ls /home/user /x"


def test_o_arquivo_de_regras_e_estado_do_guardiao():
    assert guard_policy.is_state_relative("gatekeeper-suite/project-rules.json")


def _apelido(pasta: Path, onde: Path) -> str:
    """Outro nome da mesma pasta: o curto no Windows, um link simbólico nos outros sistemas."""
    if os.name != "nt":
        atalho = onde / "atalho"
        atalho.symlink_to(pasta, target_is_directory=True)
        return str(atalho)
    import ctypes
    curto = ctypes.create_unicode_buffer(600)
    ctypes.windll.kernel32.GetShortPathNameW(str(pasta), curto, 600)
    if "~" not in Path(curto.value).name:
        pytest.skip("este disco não cria nomes curtos")
    return curto.value


@pytest.mark.parametrize("alvo", ["hooks/x.py", "settings.json", "gatekeeper-suite/project-rules.json"])
def test_estado_do_guardiao_por_outro_nome_continua_protegido(tmp_path, monkeypatch, alvo):
    pasta = tmp_path / "pasta de configuração"
    (pasta / "hooks").mkdir(parents=True)
    apelido = _apelido(pasta, tmp_path)
    for config, usado in ((str(pasta), apelido), (apelido, str(pasta))):
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", config)
        caminho = os.path.join(usado, *alvo.split("/"))
        assert gk._is_guard_state_path(caminho)
        assert guard_policy.config_relative(caminho, config) == alvo
        assert not gk._is_guard_state_path(os.path.join(usado, "notas.txt"))


# ── rotas ────────────────────────────────────────────────────────────────────
def test_rotas(tmp_path):
    pode = _grava(_evento(tmp_path), "deny")
    nao = _grava(_evento(tmp_path, "npm publish"), "deny")
    _st, corpo = rotas.decisions(None, {})
    assert {i["id"]: i["canRemember"] for i in corpo["items"]} == {pode["id"]: True, nao["id"]: False}
    assert "cwd" not in json.dumps(corpo) and "exact" not in json.dumps(corpo)
    assert rotas.allow(None, {}, nao["id"])[0] == 409
    assert rotas.allow(None, {}, "zzz")[0] == 404
    regra = rotas.allow(None, {}, pode["id"])[1]["rule"]
    assert rotas.mark(None, {"wrong": True}, pode["id"])[0] == 200
    corpo = rotas.decisions(None, {})[1]
    assert corpo["rules"][0]["id"] == regra["id"]
    marcado = next(i for i in corpo["items"] if i["id"] == pode["id"])
    assert marcado["marked"] and not marcado["canRemember"]
    assert rotas.revoke(None, {}, regra["id"])[0] == 200 and rotas.revoke(None, {}, regra["id"])[0] == 404
