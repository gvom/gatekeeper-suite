"""Rodada 12, Fase 1, segunda revisao de seguranca: chamadas diretas as politicas (sem rodar nada)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import delivery_policy as entrega, guard_policy as guarda, task_intent as intencao  # noqa: E402


def _git(pasta, *args):
    subprocess.run(["git", "-C", str(pasta), *args], check=True, capture_output=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="pub-r12-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        for nome, branch in (("feat", "feat/x"), ("mast", "master")):
            pasta = cls.tmp / nome
            pasta.mkdir()
            _git(pasta, "init", "-q", "-b", branch)
            _git(pasta, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "a")
        cls.feat, cls.mast = str(cls.tmp / "feat"), str(cls.tmp / "mast")
        cls.config = (cls.tmp / "config").as_posix()
        cls.suite = cls.config + "/gatekeeper-suite"
        os.makedirs(cls.suite)

    def tipo(self, cmd, cwd=None):
        achado = entrega.irreversible(cmd, cwd or self.feat)
        return achado.kind if achado else None

    def livre(self, *cmds, cwd=None):
        for cmd in cmds:
            self.assertIsNone(self.tipo(cmd, cwd), cmd)

    def barra(self, *cmds, cwd=None):
        for cmd in cmds:
            self.assertIsNotNone(self.tipo(cmd, cwd), cmd)
            self.assertEqual(entrega.routine_delivery(cmd, cwd or self.feat, lambda _p: False), "", cmd)


class BranchNaHoraDoPush(Base):
    def test_checkout_que_pode_falhar(self):
        self.barra("git checkout -b feat/y; git push -u origin HEAD", "git checkout -b feat/y || git push",
                   "git switch -c feat/y\ngit push", "git checkout -b feat/y && git add .; git push",
                   "git checkout -b feat/y & git push", cwd=self.mast)
        self.livre("git checkout -b feat/y && git push -u origin HEAD", cwd=self.mast)
        self.livre("git checkout -b feat/y; git push -u origin HEAD")

    def test_troca_de_branch_ou_pasta(self):
        self.barra("git rebase feat/x master && git push", "git rebase master master; git push origin HEAD",
                   "Set-Location ../mast; git push", "sl ../mast; git push", "Push-Location ../mast; git push",
                   "chdir ../mast; git push", "gh pr checkout 3 && git push", "cd ../nao-existe; git push origin HEAD")
        self.barra("cd ../feat & git push", cwd=self.mast)
        self.livre("cd ../feat\ngit push origin HEAD", "git rebase origin/master && git push")

    def test_mapeamento_do_git(self):
        for chave, valor in (("push.default", "upstream"), ("remote.origin.push", "refs/heads/feat/x:refs/heads/main")):
            _git(self.feat, "config", chave, valor)
            _git(self.feat, "config", "branch.feat/x.merge", "refs/heads/main")
            try:
                self.barra("git push origin feat/x")
            finally:
                _git(self.feat, "config", "--unset", chave)
                _git(self.feat, "config", "--unset", "branch.feat/x.merge")
        self.livre("git push origin feat/x")


class FormasDisfarcadas(Base):
    def test_gh(self):
        for cmd in ("gh pr close 5 -dc bye", "gh pr close 5 -d=true", "gh pr close 5 -cd"):
            self.assertEqual(self.tipo(cmd), "delete", cmd)
        self.barra("gh api graphql --input q.json", "gh repo edit --visibility public",
                   "gh repo edit --visibility public > out.txt", 'gh repo edit --visibility public --description "$D"',
                   "gh gist create notes.txt > u.txt", "gh repo sync o/r --force > l")
        self.livre("gh pr close 5", 'gh pr view "$N" --json title', "gh pr list > prs.txt")

    def test_alias_com_redirecionamento(self):
        _git(self.feat, "config", "alias.sobe", "push --force")
        try:
            self.barra("git sobe origin master > log.txt", "git sobe origin master; echo $?")
        finally:
            _git(self.feat, "config", "--unset", "alias.sobe")

    def test_nome_montado_pelo_shell(self):
        self.barra("git pu${E}sh --force origin master", "git pu$()sh -f origin master", "git p?sh -f",
                   "gi$@t push -f origin master", "/usr/bin/gi? push -f origin master",
                   "echo push -f origin master | xargs git", "echo -f origin master | xargs git push",
                   "git $(echo push) -f", 'B="git push -f"; $B')

    def test_texto_gravado_e_executado_na_mesma_linha(self):
        self.barra("echo 'git push -f' > x.sh; bash x.sh", "cat > x.sh <<'E'\ngit push -f\nE\nsh ./x.sh",
                   "echo 'git push -f' > .git/hooks/pre-commit")

    def test_mcp_em_branch_protegida(self):
        for nome in ("mcp__github__push_files", "mcp__github__create_or_update_file"):
            self.assertEqual(entrega.mcp_irreversible(nome, {"branch": "main"}), ("protected", "main"))
            self.assertEqual(entrega.mcp_irreversible(nome, {})[0], "protected")
            self.assertIsNone(entrega.mcp_irreversible(nome, {"branch": "feat/x"}))


class TrabalhoComum(Base):
    def test_falar_de_push_nao_e_publicar(self):
        self.livre('git push -u origin feat/x; echo "exit=$?"', "git push origin feat/x # send branch",
                   "# depois do git push\nls", 'echo "rodar git push depois" > notes.md',
                   'grep -rn "git push" . > out.txt', 'grep -rn "git push" "$DIR"', "sed -n '/git push/p' README.md",
                   "awk '/git push/' README.md", 'cd "$PWD" && git push origin feat/x',
                   'git commit -m "fix: push flow" && git log -1 > /tmp/a', 'git commit -m "docs: how to push" ; echo $?',
                   'for f in a b; do grep -c "git push" $f; done', 'python -m pytest tests -k "git and push"',
                   "npm run build", 'grep "git push" $D && npm test',
                   "git add -A && git commit -m x && git push origin feat/x 2>&1 | tail -5")

    def test_comentario_nao_esconde_execucao(self):
        self.barra("cat <<E\n# $(git push -f)\nE", "echo a#b; git push -f", "echo '# x' ; git push -f",
                   "ls # nota\ngit push -f")


class PedidoLiteral(Base):
    def test_descricao_condicao_e_pergunta_nao_autorizam(self):
        for texto, tipo, alvo in (
                ("o job do CI faz push na main e quebra, investigue", "protected", "main"),
                ("antes de fazer push na main, me avise", "protected", "main"),
                ("se precisar fazer push na main, pergunte primeiro", "protected", "main"),
                ("remova o log de debug na feat/x", "delete", "feat/x"),
                ("remova o log de debug na branch feat/x", "delete", "feat/x"),
                ("apague os comentarios mortos da feat/x", "delete", "feat/x"),
                ("o bot tentou fazer merge do PR 5 sozinho, veja por que", "merge", "5"),
                ("o bot corrige e faz merge do PR 5", "merge", "5"),
                ("explique como fazer force push na feat/x", "force", "feat/x"),
                ("faça merge do PR 5 so depois que eu aprovar", "merge", "5"),
                ("faça merge do PR 5, mas só quando eu confirmar", "merge", "5")):
            self.assertFalse(intencao.asks_for([texto], tipo, alvo), texto)

    def test_cancelamento_mais_novo_vence(self):
        for novo in ("espera, cancela isso", "nao faca ainda", "pare"):
            self.assertFalse(intencao.asks_for([novo, "faça merge do PR 12"], "merge", "12"), novo)
        self.assertTrue(intencao.asks_for(["faça merge do PR 12", "espera, cancela isso"], "merge", "12"))
        self.assertTrue(intencao.asks_for(["corrija o teste também", "faça merge do PR 12"], "merge", "12"))

    def test_ordem_direta_autoriza(self):
        for texto, tipo, alvo in (
                ("corrija os conflitos e faça o merge do PR 5", "merge", "5"),
                ("corrigir os conflitos e fazer o merge dos PRs 5 e 6", "merge", "6"),
                ("quando terminar, faça o merge do PR 5", "merge", "5"),
                ("pode fazer push na main", "protected", "main"),
                ("apague as branches feat/a e feat/b", "delete", "feat/b"),
                ("merge PR 5", "merge", "5"),
                ("please delete the branch feat/a", "delete", "feat/a")):
            self.assertTrue(intencao.asks_for([texto], tipo, alvo), texto)


class EstadoDoGuard(Base):
    def grava(self, cmd):
        return guarda.writes_state(cmd, self.feat, self.config, lambda p: guarda.is_state_relative(
            guarda.config_relative(p, self.config, self.feat) or ""))

    def test_escrita(self):
        c, s = self.config, self.suite
        for cmd in (f"git clone ../other {s}/x", f"git -C {s} pull", f"git -C {s} apply ../p.patch",
                    f"cp -r payload/. {c}", f"cp -r gatekeeper-suite {c}/", f"tar -xf a.tar -C {c}",
                    f"unzip -o a.zip -d {c}", f"rsync -a payload/ {c}/",
                    f"python -c \"import pathlib;print('x',file=pathlib.Path('{s}/mode.json').open('w'))\"",
                    f"python -c \"import os;os.mkdir('{s}/zz')\"", f"echo x > {s}/a", f"git -C {s} checkout .",
                    f"python -c \"o=open;o('{s}/a','w')\"", f"python -c \"list(map(open,['{s}/a'],'w'))\""):
            self.assertTrue(self.grava(cmd), cmd)

    def test_leitura_e_trabalho_comum(self):
        c, s = self.config, self.suite
        for cmd in (f"cat {s}/telemetry.jsonl | tail -3", f"git -C {s} status", f"git -C {c} log -1",
                    f"cp {s}/telemetry.jsonl ./t.jsonl", f"cp -r skills/x {c}/skills/x", f"tar -czf b.tgz {c}/skills",
                    f"python -c \"import json;d=json.load(open('{s}/governor.json'));print(sorted(d.items()))\"",
                    f"python - <<'E'\nimport json\nfor l in open('{s}/telemetry.jsonl', encoding='utf-8'):\n"
                    "    e = json.loads(l)\n    print(e.get('event'), len(l.strip()))\nE",
                    "git clone https://x.test/r.git ../r", "python -c \"import os;os.mkdir('zz')\""):
            self.assertFalse(self.grava(cmd), cmd)


if __name__ == "__main__":
    unittest.main(verbosity=2)
