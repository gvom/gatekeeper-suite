"""Trava contra texto novo em português fora do i18n (GATE-20261223-11).

Todo texto que o dono vê sai de `suite_core.i18n.tr(pt, en)`, de um catálogo pt/en ou do dicionário
de textos do JS. Este teste conta os literais em português que ficaram de fora, por arquivo, e falha
quando um arquivo passa do teto. Baixar um teto é sempre bem-vindo; subir exige um motivo aqui.

O detector é uma heurística: acento ou palavra comum do português, em literal com espaço. Ele ignora
docstring, linha de log e chamada de `tr`. Texto curto sem acento pode escapar.
"""

from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PT = re.compile(
    r"[ãõçáéíóúâêô]|\b(?:nao|sessao|voce|esta|foi|sem|para|pelo|pela|com|uma|decisao|aprovado|"
    r"liberad[ao]|pausa|aguardando|falhou|desligad[ao]|ligad[ao]|ultim[ao]|dono|erro|plano)\b", re.I)
# Os próprios catálogos (bilíngues por construção) e padrões de segredo.
FORA = {"i18n.py", "config_help.py", "config_help_en.py", "config_registry.py",
        "config_registry_en.py", "config_titles.py", "secret_patterns.py"}
LOGS = {"log", "_log", "debug", "info", "warning", "error", "exception", "compile", "add_argument"}
TRADUTORES = {"tr", "_tr"}
CATALOGOS_PT = {"_FALLBACK_PT"}  # espelho do catálogo, conferido chave a chave em test_i18n.py

# O que sobrou nos arquivos já migrados. Motivo ao lado de cada um.
MIGRADOS = {
    # retorno de telemetria do gancho; o dono não vê
    "plan_gate.py": 5,
    # telemetria da retomada
    "stop_verifier.py": 1,
    # notas de evidência: só a quantidade é usada
    "suite_core/completion_check.py": 7,
    # prompt do LLM
    "suite_core/content_analysis.py": 3,
    # retorno de telemetria do bootstrap
    "suite_core/manifest_bootstrap.py": 4,
    # prompts, contexto para o modelo, log, avisos do `validate` e motivos de infra
    # comparados por `_INFRA_REASON_MARKS`
    "gatekeeper/gatekeeper.py": 114,
    # migrados por inteiro
    "plan_review/manual.py": 0,
    "plan_review/mutation.py": 0,
    "plan_review/engine.py": 0,
    "plan_review/autonomy.py": 0,
    "suite_core/remote_health.py": 0,
    "suite_core/health.py": 0,
    "suite_core/session_status.py": 0,
    "suite_core/async_watch.py": 0,
    "suite_core/miniapp/tunnel.py": 0,
    "suite_core/miniapp/api_process.py": 0,
    "suite_core/miniapp/plan_reader.py": 0,
    "suite_core/remote/broker_process.py": 0,
    "suite_cli.py": 0,
}

# Arquivos ainda não migrados: a contagem de hoje é o teto.
PENDENTES = {
    "governor/config_trigger.py": 2,
    "governor/config_ui.py": 3,
    "governor/monitor.py": 6,
    "governor/suggestion_ui.py": 1,
    "install.py": 1,
    "installer_wizard.py": 1,
    "manifest_bootstrap.py": 1,
    "plan_mutation_gate.py": 1,
    "plan_review/arbiter.py": 3,
    "plan_review/backends.py": 3,
    "plan_review/budget.py": 1,
    "plan_review/config.py": 2,
    "plan_review/findings.py": 8,
    "plan_review/migrations.py": 1,
    "plan_review/normalize.py": 1,
    "plan_review/protocol.py": 3,
    "plan_review/reviewers.py": 49,
    "plan_review/revision.py": 13,
    "plan_review/rounds.py": 1,
    "plan_review/state_machine.py": 1,
    "plan_review/store.py": 3,
    "plan_review/transcript.py": 2,
    "suite_core/content_chunking.py": 6,
    "suite_core/instructions.py": 1,
    "suite_core/local_services.py": 1,
    "suite_core/managed_settings.py": 5,
    "suite_core/miniapp/api_server.py": 2,
    "suite_core/miniapp/routes.py": 1,
    "suite_core/path_context.py": 5,
    "suite_core/remote/broker_client.py": 5,
    "suite_core/remote/broker_protocol.py": 7,
    "suite_core/remote/broker_server.py": 3,
    "suite_core/remote/broker_state.py": 1,
    "suite_core/remote/hybrid_config.py": 3,
    "suite_core/remote/mode.py": 2,
    "suite_core/remote/telegram_direct.py": 1,
    "suite_core/remote/telegram_transport.py": 2,
    "suite_core/run_manifest.py": 8,
    "suite_core/run_state.py": 1,
    "suite_core/session_links.py": 1,
    "suite_core/task_intent.py": 2,
}

JS = {
    # envelope e descrição da ferramenta (lidos pelo modelo) e log
    "mods/gatekeeper-session/hooks/register.mjs": 11,
    # catálogo pt/en próprio das anotações prontas
    "miniapp/web/screens_plan.js": 10,
}


def _nome(alvo):
    return alvo.attr if isinstance(alvo, ast.Attribute) else getattr(alvo, "id", "")


def _eh_catalogo(no):
    chaves = {c.value for c in no.keys if isinstance(c, ast.Constant)}
    return {"pt", "en"} <= chaves


def literais_py(fonte: str):
    """Lista (linha, texto) dos literais em português fora do i18n."""
    arvore = ast.parse(fonte)
    fora = set()

    def exclui(no):
        fora.update(id(x) for x in ast.walk(no))

    for no in ast.walk(arvore):
        corpo = getattr(no, "body", None)
        if isinstance(corpo, list) and corpo and isinstance(corpo[0], ast.Expr):
            fora.add(id(corpo[0].value))
        if isinstance(no, ast.Call) and _nome(no.func) in LOGS:
            exclui(no)
        elif isinstance(no, ast.Call) and _nome(no.func) in TRADUTORES:
            for arg in no.args[:2]:  # só o par pt/en; os valores de formato continuam no exame
                exclui(arg)
        elif isinstance(no, ast.Dict) and _eh_catalogo(no):
            exclui(no)
        elif isinstance(no, (ast.Assign, ast.AnnAssign)):
            alvos = no.targets if isinstance(no, ast.Assign) else [no.target]
            if no.value is not None and any(_nome(a) in CATALOGOS_PT for a in alvos):
                exclui(no.value)
        elif isinstance(no, ast.JoinedStr):
            fora.update(id(v) for v in no.values if isinstance(v, ast.Constant))

    achados = []
    for no in ast.walk(arvore):
        if id(no) in fora:
            continue
        if isinstance(no, ast.JoinedStr):
            texto = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in no.values)
        elif isinstance(no, ast.Constant) and isinstance(no.value, str):
            texto = no.value
        else:
            continue
        if " " in texto.strip() and PT.search(texto):
            achados.append((no.lineno, texto))
    return achados


# Comentário, regex ou string: o que vier primeiro. A regex só vale onde uma expressão começa.
_TOKEN_JS = re.compile(
    r"//[^\n]*|/\*.*?\*/"
    r"|(?<=[(,=:\[!&|?{};])\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*"
    r"|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`|[{}]", re.S)
_DICIONARIO_JS = re.compile(r"\b(?:var|const|let)\s+(?:T|TEXTS)\s*=\s*(?=\{)")


def literais_js(fonte: str):
    """O mesmo para JS: strings fora de comentário e fora do dicionário de textos (`T`/`TEXTS`)."""
    inicios = {m.end() for m in _DICIONARIO_JS.finditer(fonte)}
    achados, profundidade = [], 0
    for m in _TOKEN_JS.finditer(fonte):
        t = m.group(0)
        if t in "{}":
            if profundidade or m.start() in inicios:
                profundidade += 1 if t == "{" else -1
        elif t[0] in "'\"`" and not profundidade and " " in t[1:-1].strip() and PT.search(t):
            achados.append((fonte.count("\n", 0, m.start()) + 1, t[1:-1]))
    return achados


def _fontes_py():
    for p in sorted([*ROOT.glob("*.py"), *(ROOT / "governor").glob("*.py"),
                     *(ROOT / "suite_core").rglob("*.py"), *(ROOT / "plan_review").glob("*.py"),
                     ROOT / "gatekeeper" / "gatekeeper.py"]):
        if p.name not in FORA:
            yield p


def _fontes_js():
    yield from sorted((ROOT / "miniapp" / "web").glob("*.js"))
    yield from sorted((ROOT / "mods" / "gatekeeper-session" / "hooks").glob("*.mjs"))


def _contagem(fontes, detector):
    return {p.relative_to(ROOT).as_posix(): detector(p.read_text(encoding="utf-8")) for p in fontes}


class LiteraisForaDoI18n(unittest.TestCase):
    def _confere(self, achados, tetos):
        for arquivo, itens in achados.items():
            teto = tetos.get(arquivo, 0)
            with self.subTest(arquivo=arquivo):
                linhas = "\n".join(f"  {arquivo}:{n}: {' '.join(t.split())[:110]}" for n, t in itens)
                self.assertLessEqual(
                    len(itens), teto,
                    f"{len(itens)} literais em português, teto {teto}. Use "
                    f"suite_core.i18n.tr(pt, en) no texto novo:\n{linhas}")

    def test_python(self):
        self._confere(_contagem(_fontes_py(), literais_py), {**MIGRADOS, **PENDENTES})

    def test_javascript(self):
        self._confere(_contagem(_fontes_js(), literais_js), JS)

    def test_os_tetos_apontam_para_arquivos_que_existem(self):
        for arquivo in (*MIGRADOS, *PENDENTES, *JS):
            self.assertTrue((ROOT / arquivo).is_file(), arquivo)


class Detector(unittest.TestCase):
    def test_pega_literal_novo_em_python(self):
        self.assertEqual(len(literais_py('def f():\n    return "o plano não foi aprovado"\n')), 1)
        self.assertEqual(len(literais_py('x = f"sessão {sid} encerrada"\n')), 1)
        self.assertEqual(len(literais_py('x = tr("ok", "ok", m="valor não traduzido")\n')), 1)

    def test_aceita_o_que_passa_pelo_i18n(self):
        for fonte in ('x = tr("não foi aprovado", "was not approved")\n',
                      'C = {"k": {"pt": "não foi aprovado", "en": "was not approved"}}\n',
                      '_FALLBACK_PT = {"k": "não foi aprovado"}\n',
                      'log("não foi aprovado")\n',
                      'def f():\n    """Não foi aprovado."""\n'):
            self.assertEqual(literais_py(fonte), [], fonte)

    def test_um_literal_a_mais_estoura_o_teto_do_arquivo_real(self):
        p = ROOT / "plan_gate.py"
        fonte = p.read_text(encoding="utf-8")
        antes = len(literais_py(fonte))
        self.assertEqual(len(literais_py(fonte + '\nNOVO = "o plano não foi aprovado"\n')), antes + 1)

    def test_pega_literal_novo_em_js(self):
        self.assertEqual(len(literais_js("toast('Mensagem não enviada')")), 1)
        self.assertEqual(len(literais_js("var r = /['\"]/g; toast(`sessão ${id} encerrada`)")), 1)

    def test_js_ignora_comentario_e_dicionario(self):
        fonte = "// não é texto 'de tela não'\nvar T = { pt: { a: 'não foi enviada' }, en: {} };\n"
        self.assertEqual(literais_js(fonte), [])
        self.assertEqual(len(literais_js(fonte + "x('não foi enviada')")), 1)


if __name__ == "__main__":
    unittest.main()
