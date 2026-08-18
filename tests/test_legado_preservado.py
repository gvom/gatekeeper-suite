"""Promessas do modo LEGADO que têm de sobreviver a tudo — inclusive à remoção do híbrido.

Arquivo separado por um motivo executável, não organizacional: o passo 7 do procedimento em
`suite_core/remote/__init__.py` manda apagar `tests/test_remote_consumers.py` e
`tests/test_telegram_transport_modes.py` **inteiros**, porque eles medem a convivência dos dois
modos e deixam de fazer sentido quando só resta um. Estas duas garantias são o oposto: elas
descrevem o que o legado promete, e o mundo legacy-only é exatamente onde precisam continuar de pé.
Nascidas dentro daquele arquivo, seriam apagadas junto — a guarda se autodestruindo no cenário que
existe para proteger.

Duas garantias:

  * **o prazo do legado vem da configuração.** `GATEKEEPER_REMOTE_TIMEOUT` decide até quando uma
    resposta remota é aceita. Esticá-lo em silêncio alarga a janela em que um `callback_query`
    ainda vale;
  * **quem instala em `legacy` não precisa de Node.** Hoje é grátis: `channels/` nem existe. O
    teste existe para a fase 10, quando existir, e o risco é acoplar o legado ao híbrido por
    descuido — numa máquina de desenvolvimento, que tem Node, a promessa some sem barulho.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath

RAIZ = Path(__file__).resolve().parent.parent
GUARDIAO = RAIZ / "gatekeeper" / "gatekeeper.py"

_CARREGA = (
    "import importlib.util as u, json, sys;"
    "s = u.spec_from_file_location('gk', sys.argv[1]);"
    "m = u.module_from_spec(s);"
    "s.loader.exec_module(m);"
    "print(json.dumps({'timeout': m.REMOTE_TIMEOUT}))"
)


class TestPrazoDoLegadoVemDaConfiguracao(unittest.TestCase):
    """`REMOTE_TIMEOUT` é o valor de `GATEKEEPER_REMOTE_TIMEOUT`, e 60 sem ela.

    Medido no processo, não no texto. A primeira versão disto afirmava sobre `ast.unparse` da
    atribuição — `"GATEKEEPER_REMOTE_TIMEOUT" in texto and "60" in texto` — e era casamento de
    substring: passavam `int(os.getenv(..., "60")) * 60` (prazo 60x maior), default `"600"`,
    `os.getenv(..., "60") and 3`, e `max(3600, int(os.getenv(...)))`. Uma delas foi aplicada ao
    arquivo real e a suíte inteira ficou verde com a janela de aceitação esticada de 60s para uma
    hora. O harness também não vê: ele **substitui** `qg.REMOTE_TIMEOUT` para exercitar o fluxo
    remoto, então nunca observa de onde o valor nasce.

    Subprocesso, e não import direto, porque `gatekeeper.py` lê o ambiente no import: relê-lo
    dentro do pytest exigiria reimportar o guardião inteiro, com todos os efeitos disso, e ainda
    assim o valor já estaria congelado no módulo carregado.
    """

    def _timeout_com(self, valor):
        """Carrega o guardião num processo limpo e devolve o `REMOTE_TIMEOUT` que ele resolveu.

        `CLAUDE_CONFIG_DIR` vai para um diretório temporário sempre. Sem isso o teste lê a
        instalação viva de quem roda: a primeira versão afirmava `60` sem isolar e reprovou com
        `220 != 60` — o valor de um `settings.json` que outro teste tinha deixado no ambiente. Não
        era ruído: `gatekeeper.py` reconcilia o ambiente com o `settings.json` **antes** de definir
        as constantes, então o arquivo é fonte de verdade tanto quanto a variável, e um teste que
        ignora isso mede outra coisa.
        """
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as cfg:
            # Os DOIS prefixos. `gatekeeper._mirror_env_prefixes` espelha `QWEN_GUARDIAN_*` em
            # `GATEKEEPER_*` no import, para não quebrar instalações anteriores ao rename — então
            # limpar só o canônico deixa o legado entrar pela porta dos fundos. Foi o que aconteceu:
            # este caso reprovava com `220 != 60` só na suíte completa, e o 220 vinha de
            # `QWEN_GUARDIAN_REMOTE_TIMEOUT` que outro teste tinha deixado no ambiente.
            env = {k: v for k, v in os.environ.items()
                   if k not in ("GATEKEEPER_REMOTE_TIMEOUT",
                                "QWEN_GUARDIAN_REMOTE_TIMEOUT")}
            # `GATEKEEPER_INSIDE` evita que o guardião tente qualquer coisa de sessão no import.
            env["GATEKEEPER_INSIDE"] = "1"
            env["CLAUDE_CONFIG_DIR"] = cfg
            # `gatekeeper._ensure_httpx()` roda no import e faz `pip install httpx` quando o
            # pacote falta. O CI nao instala `requirements.txt`, entao cada carga daqui viraria
            # ida ao PyPI mais escrita em site-packages, vezes cinco, vezes a matriz de OS.
            # `HAS_HTTPX=False` nao muda `REMOTE_TIMEOUT` — medido.
            # `PIP_NO_INDEX=1` sozinho nao basta: o `pip` ainda e SPAWNADO, so falha rapido —
            # medido em ~8s por carga contra ~1,6s. Um `httpx.py` vazio no `PYTHONPATH` faz o
            # `import httpx` de `_ensure_httpx` ter sucesso e o ramo do pip nem ser alcancado.
            # `HAS_HTTPX` nao entra no calculo de `REMOTE_TIMEOUT`, entao o stub nao muda o que
            # se mede.
            Path(cfg, "httpx.py").write_text("", encoding="utf-8")
            env["PYTHONPATH"] = cfg + os.pathsep + env.get("PYTHONPATH", "")
            env["PIP_NO_INDEX"] = "1"
            if valor is not None:
                env["GATEKEEPER_REMOTE_TIMEOUT"] = valor
            r = subprocess.run([sys.executable, "-c", _CARREGA, str(GUARDIAO)],
                               env=env, capture_output=True, text=True,
                               timeout=300, errors="replace")
        self.assertEqual(r.returncode, 0, f"o guardiao nao carregou: {r.stderr[-400:]}")
        return json.loads(r.stdout.strip().splitlines()[-1])["timeout"]

    def test_o_valor_configurado_e_o_valor_usado(self):
        """Um número que não é múltiplo nem substring do default, de propósito: `120` passaria numa
        guarda que só procurasse `60` no texto, e `* 60` produziria `7380`."""
        self.assertEqual(self._timeout_com("123"), 123)

    def test_sem_configuracao_nenhuma_o_prazo_e_200(self):
        # Default 60→200 em 2026-08-18 (P03, decisão do dono): 60s era menor que a latência do
        # classificador local e toda permissão remota nascia praticamente vencida.
        self.assertEqual(self._timeout_com(None), 200)

    # Nao ha caso afirmando que o `settings.json` sozinho muda o prazo: eu escrevi um, e ele
    # estava ERRADO. `gatekeeper.py` reconcilia o ambiente com o arquivo no import, mas so para
    # chaves que o RETRATO do `SessionStart` reconhece como vindas dele — sem retrato o arquivo nao
    # vence, que e a precedencia de sempre. Essa regra, e a regressao de o export de shell deixar
    # de vencer, sao cobertas por `tests/test_env_snapshot.py`; duplica-las aqui com premissa
    # errada seria pior do que nao te-las.

    def test_o_prazo_nao_e_multiplicado_nem_deslocado(self):
        """Fecha a família inteira de mutações que a versão por substring deixava passar."""
        for texto, esperado in (("1", 1), ("7", 7), ("300", 300)):
            with self.subTest(valor=texto):
                self.assertEqual(self._timeout_com(texto), esperado)


class TestLegadoSemNode(unittest.TestCase):
    """Nenhum arquivo do caminho legado invoca Node nem importa o pacote do channel."""

    BINARIOS = {"node", "npm", "npx", "pnpm", "yarn"}
    # Prefixos de `suite_core/remote/` que pertencem só ao híbrido: podem falar com Node à
    # vontade, é a razão de existirem. A lista acompanha o passo 3 do procedimento de remoção.
    SO_DO_HIBRIDO = ("broker_", "otlp_json", "launcher", "shell_integration")

    def _arquivos_do_legado(self):
        alvos = [
            RAIZ / "gatekeeper" / "gatekeeper.py",
            RAIZ / "governor" / "remote.py",
            RAIZ / "governor" / "config_trigger.py",
            RAIZ / "plan_review" / "telegram.py",
            RAIZ / "suite_core" / "remote_health.py",
            # Os consumidores de diagnóstico que o passo 8d nomeia, mais o endurecimento: todos
            # ficam no caminho legado depois da remoção, e nenhum tem por que tocar Node.
            RAIZ / "suite_core" / "health.py",
            RAIZ / "suite_core" / "observability.py",
            RAIZ / "scripts" / "harden_gatekeeper.py",
        ]
        for caminho in sorted((RAIZ / "suite_core" / "remote").glob("*.py")):
            if not caminho.name.startswith(self.SO_DO_HIBRIDO):
                alvos.append(caminho)
        return [a for a in alvos if a.exists()]

    def test_a_varredura_nao_esta_vazia(self):
        """Uma varredura sobre zero arquivos passa sempre — foi o modo de falha mais comum deste
        trabalho. Os nomes exigidos aqui são os que existem nos DOIS mundos, com e sem híbrido:
        pedir `telegram_transport.py`, que o passo 2 apaga, faria este arquivo ficar vermelho
        justamente depois da remoção."""
        arquivos = self._arquivos_do_legado()
        self.assertGreaterEqual(len(arquivos), 8)
        nomes = {a.name for a in arquivos}
        for obrigatorio in ("gatekeeper.py", "telegram_direct.py", "mode.py",
                            "remote_health.py", "health.py"):
            self.assertIn(obrigatorio, nomes)

    def _acusacoes(self, arvore, rel):
        """Invocação e import, por forma no AST.

        Por AST e não por texto: a versão textual acusou a lista de interpretadores que o guardião
        *reconhece* (onde `"node"` é nome detectado, não invocado) e a prosa do procedimento de
        remoção, que cita `npm run verify:package` ao explicar um passo. Acusar a documentação por
        descrever o que documenta é o mesmo erro de forma que já apareceu na varredura de lease.
        """
        achados = []

        def e_do_channel(nome):
            # Qualquer posição no caminho do módulo, não só o topo. A primeira versão só pegava
            # `channels` e `.channels`; `suite_core.channels` e `suite_core.remote.channels`
            # passavam — e o próprio `suite_core/remote/__init__.py` diz que os módulos Python do
            # híbrido nascem em `suite_core/remote/`, que era justamente a forma não guardada.
            return "channels" in (nome or "").split(".")

        def cabeca_de(no):
            """Nome do executável, quando ele é constante."""
            if isinstance(no, (ast.List, ast.Tuple)) and no.elts:
                if isinstance(no.elts[0], ast.Constant):
                    return str(no.elts[0].value)
            elif isinstance(no, ast.Constant):
                return str(no.value).split(" ")[0]
            return None

        def e_binario_node(texto):
            # `.exe` e caminho completo: `stem` normaliza os dois. No Windows,
            # `shutil.which("node.exe")` é idiomático, e a versão anterior comparava a string crua.
            #
            # As DUAS convenções de barra, porque `Path` no Linux não reconhece `\` como
            # separador: `subprocess.run('C:\nodejs\node.exe')` escapava fora do Windows, e o
            # controle positivo usava barra normal, escondendo isso.
            if not texto:
                return False
            return any(cls(texto).stem.lower() in self.BINARIOS
                       for cls in (PurePosixPath, PureWindowsPath))

        for no in ast.walk(arvore):
            if isinstance(no, ast.ImportFrom):
                # O modulo E os nomes. Checar so `no.module` deixava passar
                # `from suite_core.remote import channels` — a forma que o proprio repositorio usa
                # em todo lugar (`from suite_core.remote import polls_directly, ...`) e a que o
                # `__init__.py` documenta como origem dos modulos Python do hibrido. O controle
                # positivo "import aninhado" dava a impressao de cobrir isso e cobria outra forma.
                if e_do_channel(no.module):
                    achados.append(f"{rel}:{no.lineno}: importa {no.module}")
                for alias in no.names:
                    if e_do_channel(alias.name):
                        achados.append(
                            f"{rel}:{no.lineno}: importa {no.module or '.'}.{alias.name}")
            if isinstance(no, ast.Import):
                for alias in no.names:
                    if e_do_channel(alias.name):
                        achados.append(f"{rel}:{no.lineno}: importa {alias.name}")
            if not isinstance(no, ast.Call):
                continue
            nome = getattr(no.func, "attr", getattr(no.func, "id", ""))
            if nome == "which" and no.args and isinstance(no.args[0], ast.Constant):
                if e_binario_node(str(no.args[0].value)):
                    achados.append(f"{rel}:{no.lineno}: which({no.args[0].value!r})")
            if nome == "import_module" and no.args and isinstance(no.args[0], ast.Constant):
                if e_do_channel(str(no.args[0].value)):
                    achados.append(f"{rel}:{no.lineno}: import_module do channel")
            # `os.system`/`os.exec*`/`os.spawn*` junto com `subprocess`: são as outras formas de
            # chegar num binário, e deixá-las de fora tornava a guarda contornável sem esforço.
            if nome in ("run", "Popen", "check_output", "call", "check_call", "system",
                        "execvp", "execv", "execlp", "spawnv", "create_subprocess_exec"):
                if no.args and e_binario_node(cabeca_de(no.args[0])):
                    achados.append(f"{rel}:{no.lineno}: executa {cabeca_de(no.args[0])}")
        return achados

    def test_nenhum_arquivo_do_legado_fala_com_node(self):
        achados = []
        for caminho in self._arquivos_do_legado():
            rel = caminho.relative_to(RAIZ).as_posix()
            try:
                arvore = ast.parse(caminho.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError as erro:
                # Falhar ALTO. `continue` tirava o arquivo da varredura em silencio — medido: com
                # um erro de sintaxe plantado em `governor/remote.py`, um `shutil.which("node")`
                # no mesmo arquivo passava despercebido. Um arquivo do caminho legado que nao
                # compila ja e problema; silenciar os dois e pior.
                self.fail(f"{rel} nao compila, e por isso saiu da varredura: {erro}")
            achados.extend(self._acusacoes(arvore, rel))
        self.assertEqual(achados, [], f"Node no caminho legado: {achados}")

    def test_a_varredura_reconhece_as_formas_que_promete(self):
        """A guarda acima passa hoje porque não há Node no legado — o que é indistinguível de uma
        varredura que não reconhece nada. Estes fragmentos são o controle positivo."""
        casos = {
            "import de topo": "import channels",
            "import aninhado": "from suite_core.channels import relay",
            "nome importado": "from suite_core.remote import channels",
            "nome no meio da lista": "from suite_core.remote import polls_directly, channels",
            "nome com alias": "from suite_core.remote import channels as ch",
            "import relativo": "from . import channels",
            "import sob remote": "import suite_core.remote.channels",
            "import_module": "importlib.import_module('suite_core.channels')",
            "which simples": "shutil.which('node')",
            "which com .exe": "shutil.which('node.exe')",
            "subprocess lista": "subprocess.run(['npx', 'x'])",
            "subprocess string": "subprocess.run('npm run build')",
            "os.system": "os.system('npx tsc')",
            "caminho completo": "shutil.which('C:/prog/nodejs/node.exe')",
            # Escape DUPLO: o fragmento é código-fonte, e `ast.parse` lê `\n` como newline. A
            # primeira versão passava `C:<newline>odejs<newline>ode.exe`, que não é caminho de
            # binário nenhum — o controle positivo teria "reprovado" por outro motivo.
            "caminho com barra invertida": r"subprocess.run('C:\\nodejs\\node.exe')",
            "pnpm": "subprocess.run(['pnpm', 'i'])",
            "yarn": "subprocess.Popen(['yarn', 'build'])",
            "maiusculas": "shutil.which('NODE.EXE')",
        }
        for rotulo, fragmento in casos.items():
            with self.subTest(forma=rotulo):
                self.assertNotEqual(
                    self._acusacoes(ast.parse(fragmento), "x.py"), [],
                    f"a varredura nao reconhece: {fragmento}")

    def test_a_varredura_nao_acusa_o_que_e_legitimo(self):
        """Falso positivo custa como falso negativo: manda consertar o lugar errado."""
        casos = {
            # Os dois primeiros nao tem `Call` nem `Import`: satisfazem qualquer varredura, ate
            # `return []`. Ficam porque sao os falsos positivos REAIS que a versao textual produziu
            # — mas quem discrimina sao os tres de baixo.
            "nome numa lista de interpretadores": '_SHELLS = {"sh", "node", "perl"}',
            "prosa citando npm": '"""Rode `npm run verify:package` depois."""',
            "chamada com nome parecido": "shutil.which('nodemon-ish')",
            "import de nome parecido": "from suite_core import channelsy",
            "outro binario": "shutil.which('ollama')",
            "outro subprocess": "subprocess.run(['python', '-m', 'pytest'])",
            "palavra dentro de outro nome": "from suite_core.channelsx import y",
        }
        for rotulo, fragmento in casos.items():
            with self.subTest(forma=rotulo):
                self.assertEqual(self._acusacoes(ast.parse(fragmento), "x.py"), [])


if __name__ == "__main__":
    unittest.main()
