"""Rodada 12, Fase 1, terceira revisao de seguranca (GATE-20261223-06). So chama as politicas."""
from __future__ import annotations

import unittest
from unittest import mock

from tests.test_publicacao_r12 import Base, entrega, guarda, intencao


class EstadoMontadoPorPartes(Base):
    def escreve(self, cmd):
        def estado(p):
            rel = guarda.config_relative(p, self.config)
            return rel is not None and guarda.is_state_relative(rel)
        # O `~/.claude` de verdade nunca entra: a pasta de config do teste faz o papel dele.
        cmd = cmd.replace("CFG", self.config)
        with mock.patch.dict("os.environ", {"GKBASE": self.config}):
            return guarda.writes_state(cmd, self.feat, self.config, estado)

    def test_codigo_que_monta_o_caminho(self):
        for cmd in (
            "python -c \"import pathlib; (pathlib.Path.home()/'.claude'/'settings.json').write_text('{}')\"",
            "python -c \"import os,shutil; shutil.rmtree(os.path.join(os.path.expanduser('~'),'.claude','gatekeeper-suite'))\"",
            "python - <<'EOF'\nfrom pathlib import Path\np = Path.home() / '.claude' / 'gatekeeper-suite' / 'governor.json'\np.write_text('{}')\nEOF",
            "node -e \"require('fs').writeFileSync(require('path').join(require('os').homedir(),'.claude','settings.json'),'{}')\"",
            "python -c \"import os; open(os.environ['CLAUDE_CONFIG_DIR']+'/x','w')\"",
        ):
            self.assertTrue(self.escreve(cmd), cmd)

    def test_codigo_que_so_le_ou_grava_em_outro_lugar(self):
        for cmd in (
            "python -c \"import pathlib; print((pathlib.Path.home()/'.claude'/'settings.json').read_text())\"",
            "python -c \"open('out.txt','w').write('x')\"",
            "python -c \"open('C:/Users/x/.claude/jobs/1/tmp/a.txt','w').write('x')\"",
            "python -c \"import os; os.environ['CLAUDE_CONFIG_DIR'] = 'tmp'; open('a','w')\"",
        ):
            self.assertFalse(self.escreve(cmd), cmd)

    def test_opcao_output_do_git(self):
        self.assertTrue(self.escreve("git log -1 --output CFG/gatekeeper-suite/governor.json"))
        self.assertTrue(self.escreve("git diff --outpu=CFG/gatekeeper-suite/governor.json"))
        self.assertFalse(self.escreve("git log -1 --output saida.txt"))

    def test_destino_por_variavel_ou_substituicao(self):
        self.assertTrue(self.escreve('D="$GKBASE/gatekeeper-suite"; cp x.json "$D/governor.json"'))
        self.assertTrue(self.escreve('cp x.json "$(echo ~/.claude)/settings.json"'))
        self.assertFalse(self.escreve('D="$PWD/out"; cp x.json "$D/a.json"'))
        self.assertFalse(self.escreve('cp ~/.claude/jobs/1/a.txt "$(mktemp -d)/a.txt"'))


class EstadoPorPowerShell(Base):
    def test_caminho_por_variavel_ou_join_path(self):
        def estado(p):
            rel = guarda.config_relative(p, self.config)
            return rel is not None and guarda.is_state_relative(rel)
        with mock.patch.dict("os.environ", {"GKBASE": self.config}):
            for cmd, esperado in (
                ("Set-Content $env:GKBASE/gatekeeper-suite/governor.json '{}'", True),
                ("Remove-Item (Join-Path $HOME '.claude' 'settings.json')", True),
                ("$d = \"$HOME\\.claude\"; Set-Content \"$d\\settings.json\" '{}'", True),
                ("Set-Content out.txt 'x'", False), ("Copy-Item a.txt $env:TEMP", False),
            ):
                self.assertEqual(guarda.powershell_writes_state(cmd, self.feat, estado), esperado, cmd)


class OrdemCondicional(unittest.TestCase):
    def pede(self, esperado, *pedidos, kind="merge", alvo="12"):
        self.assertEqual(intencao.asks_for(list(pedidos), kind, alvo), esperado, pedidos)

    def test_condicao_e_adiamento(self):
        for p in ("merge PR 12 once CI is green", "mescle o PR 12 assim que o CI passar",
                  "mescle o PR 12 desde que o CI esteja verde", "merge PR 12 as long as tests pass",
                  "merge PR 12 tomorrow", "mescle o PR 12 amanhã", "merge o PR 12 não, deixa aberto"):
            self.pede(False, p)
        for p in ("mescle o PR 12", "mescle o PR 12 assim que terminar",
                  "merge PR 12 once done"):
            self.pede(True, p)

    def test_pedido_mais_novo_que_desfaz(self):
        self.pede(False, "não, deixa como está", "mescle o PR 12")
        self.pede(True, "agora rode os testes", "mescle o PR 12")

    def test_numero_que_nao_e_do_pr(self):
        self.pede(False, "mescle o PR 12 e rode os 40 testes", alvo="40")
        self.pede(True, "mescle os PRs 12 e 13", alvo="13")


class PublicacaoSemGit(Base):
    def test_api_do_github_por_http(self):
        self.assertEqual(self.tipo("curl -X PUT -H 'a: b' https://api.github.com/repos/o/r/pulls/12/merge"), "merge")
        self.assertEqual(self.tipo("curl -X DELETE https://api.github.com/repos/o/r/git/refs/heads/main"), "delete")
        self.assertEqual(self.tipo("Invoke-RestMethod -Method Delete -Uri https://api.github.com/repos/o/r"), "delete")
        self.barra("curl -d @x https://api.github.com/repos/o/r/git/refs")
        self.livre("curl -s https://api.github.com/repos/o/r/pulls/12/merge", "curl -X POST https://api.test/merge")

    def test_scripts_e_ferramentas_de_deploy(self):
        self.barra("npm run deploy", "pnpm release", "make deploy", "./deploy.sh --prod", "bash scripts/deploy.sh",
                   "aws s3 sync dist s3://prod --delete", "supabase db push", "npx prisma migrate deploy",
                   "heroku releases:rollback", "npm publish", "yarn workspace a publish", "cargo publish",
                   "./gradlew :lib:publish", "uv publish", "npm run publish")

    def test_nao_e_deploy(self):
        self.livre("uv run pytest -k publish", "cargo test publish", "npm test -- publish", "yarn why publish",
                   "kubectl rollout status deploy/app", "kubectl config set-context dev",
                   "kubectl apply --dry-run=client -f k.yaml", "cat deploy.sh", "npm run build", "make test",
                   "aws s3 ls", "heroku releases", "bash -n deploy.sh")


class GhSemEngano(Base):
    def test_rota_em_qualquer_posicao(self):
        self.livre("gh api -X POST repos/o/r/issues/1/comments -f body=ok",
                   "gh api repos/o/r/pulls/1/comments -f body='see src/merge.py'",
                   "gh cache list", "gh secret list", "gh ruleset view 1", "gh config get editor")
        self.assertEqual(self.tipo("gh api -X PUT repos/o/r/pulls/12/merge"), "merge")
        self.barra("gh api -X PATCH repos/o/r -f name=x", "gh secret set A", "gh api -f a=b")

    def test_ler_a_config_do_git_nao_muda_o_destino(self):
        self.livre("git config user.name && git push origin feat/x")
        self.barra("git config push.default matching && git push")


class OrdemComAlvoReal(Base):
    def alvo(self, tool, entrada):
        return entrega.mcp_irreversible(tool, entrada)

    def test_mcp_e_api_dizem_o_que_afetam(self):
        self.assertEqual(self.alvo("mcp__github__merge_pull_request", {"pull_number": 12}), ("merge", "12"))
        self.assertEqual(self.alvo("mcp__github__delete_branch", {"branch": "feat/x"}), ("delete", "feat/x"))
        self.assertEqual(self.alvo("mcp__x__delete_thing", {}), ("delete", "mcp__x__delete_thing"))
        achado = entrega.irreversible("gh api -X PUT repos/o/r/pulls/12/merge", self.feat)
        self.assertEqual((achado.kind, achado.target), ("merge", "12"))
        self.assertTrue(intencao.asks_for(["mescle o PR 12"], achado.kind, achado.target))


if __name__ == "__main__":
    unittest.main(verbosity=2)
