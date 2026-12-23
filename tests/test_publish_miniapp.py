"""Publicacao da Mini App (GATE-20261223-04): pagina do HEAD mais `api.json`, sem reescrever historico."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import publish_miniapp as pub  # noqa: E402


def _git(pasta, *args):
    return subprocess.run(["git", "-C", str(pasta), *args], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


class PublicarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pub-mini-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, remoto = self.tmp / "repo", self.tmp / "remoto.git"
        _git(self.tmp, "init", "-q", "--bare", str(remoto))
        _git(self.tmp, "init", "-q", "-b", "feat/x", str(self.repo))
        for k, v in (("user.name", "t"), ("user.email", "t@t"), ("core.autocrlf", "false")):
            _git(self.repo, "config", k, v)
        web = self.repo / "miniapp" / "web"
        web.mkdir(parents=True)
        (web / "index.html").write_text("v1", encoding="utf-8")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-q", "-m", "a")
        _git(self.repo, "remote", "add", "origin", str(remoto))
        self.remoto = remoto

    def publicado(self, arquivo):
        return _git(self.remoto, "show", f"gh-pages:{arquivo}")

    def test_publica_com_endereco_fixo_e_sem_tocar_na_branch_local(self):
        antes = _git(self.repo, "rev-parse", "HEAD")
        pub.publish(self.repo, "https://pc.tail1.ts.net/", push=True)
        self.assertEqual(self.publicado("index.html"), "v1")
        self.assertEqual(json.loads(self.publicado("api.json")), {"api": "https://pc.tail1.ts.net"})
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), antes)
        self.assertEqual(_git(self.repo, "status", "--porcelain"), "")

    def test_segunda_publicacao_avanca_e_retira_endereco_que_saiu(self):
        pub.publish(self.repo, "https://pc.tail1.ts.net", push=True)
        primeiro = _git(self.remoto, "rev-parse", "gh-pages")
        (self.repo / "miniapp" / "web" / "index.html").write_text("v2", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "b")
        pub.publish(self.repo, "", push=True)
        self.assertEqual(self.publicado("index.html"), "v2")
        self.assertEqual(_git(self.remoto, "ls-tree", "--name-only", "gh-pages"), "index.html")
        self.assertEqual(_git(self.remoto, "rev-parse", "gh-pages^"), primeiro, "sem force: um commit em cima do outro")

    def test_sem_push_nada_sai(self):
        pub.publish(self.repo, "", push=False)
        self.assertEqual(_git(self.remoto, "branch"), "")

    def test_recusa_alteracao_nao_commitada_e_endereco_invalido(self):
        for ruim in ("http://pc.ts.net", "https://pc.ts.net/caminho", "https://u:p@pc.ts.net", "https://pc.ts.net/?a=1"):
            with self.assertRaises(pub.PublishError, msg=ruim):
                pub.publish(self.repo, ruim, push=False)
        (self.repo / "miniapp" / "web" / "index.html").write_text("sujo", encoding="utf-8")
        with self.assertRaises(pub.PublishError):
            pub.publish(self.repo, "", push=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
