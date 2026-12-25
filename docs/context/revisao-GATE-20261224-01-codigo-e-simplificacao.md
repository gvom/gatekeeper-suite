# GATE-20261224-01 — Revisão de código e simplificação do repositório inteiro

**Estado:** em andamento. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Achados e situação

"Editado" = código alterado, mas os testes ainda não rodaram. B1, B4, B5, B6, B7, B10 e E3 estão
editados. E1 está editado, menos encerrar os processos; em E2 falta `install.py`. D2 e E4 estão
corrigidos, e os testes do lançador npm passam. O CI passou a compilar `gatekeeper` e `plan_review`.
Em A3, o ajuste final de `plan_gate.py` também espera nova execução dos testes.

| # | Onde | Problema | Situação |
|---|---|---|---|
| A1 | `run_manifest.open_run` | Plano novo no mesmo arquivo herdava as fases do anterior | corrigido |
| A2 | `governor_barrier` | `governor override` não soltava chamada já presa | corrigido |
| A3 | `plan_review` | Espera somada passava do teto de 420 s do gancho | corrigido |
| A4 | `plan_review/store` | Voltar a um plano já aprovado era negado para sempre | corrigido |
| A5 | `plan_review/state_machine` | Painel fora do ar impedia o dono de decidir | corrigido |
| A6 | `completion_check` | Permissão aberta em outra sessão mudava o veredito | corrigido |
| A7 | `locks`, `governor/monitor` | Lock recém-criado e vazio era tomado | corrigido |
| B1 | `gatekeeper.py` (elicitação) | f-string só válida no Python 3.12+ | pendente |
| B2 | `gatekeeper.py` (pré-filtro) | Atalhos liberam a linha inteira vendo só uma parte | pendente |
| B3 | `gatekeeper.py` (risco) | `bash -c`, `xargs`, `find -delete` contam como risco baixo | pendente |
| B4 | `gatekeeper.py` (PowerShell) | "Só leitura" aceita apelidos e `>` | pendente |
| B5 | `guard_policy.writes_state` | Opção antes do `-c` esconde a escrita | pendente |
| B6 | `gatekeeper.py` | `deny` do modelo descartado como inválido | pendente |
| B7 | `gatekeeper.py` | Caminho sensível só com `/` | pendente |
| B8 | `gatekeeper.py` (whitelist) | `sed -Ei`, `sort -o`, `echo x \| python` | pendente |
| B9 | `content_analysis` | Revisão do corpo libera o comando inteiro | pendente |
| B10 | `task_intent` | "Não, por ora, faça push" lido como pedido | pendente |
| B11 | `gatekeeper.py` | Falha ao gravar o pedido deixa botões mortos | pendente |
| B12 | `gatekeeper.py` | Reescrita perde campos; surrogate derruba o gancho; arquivo temporário fixo; `gk floor` sem conferir | pendente |
| C1 | `production_detect` | `$x = Set-Content` não conta como escrita | pendente |
| C2 | `live_mirror` | Corta antes de esconder segredo | pendente |
| C3 | `link_roles.define` | Falha ao enviar o papel ao outro computador é ignorada | pendente |
| C4 | broker, convites, sessão nova | `CursorGap` trava; convite revivido; toque duplo | pendente |
| D1 | Mini App | Resposta atrasada desenha em outra tela | pendente |
| D2 | `bin/gatekeeper-suite.js` | Roda na pasta do pacote; `python -c` sem `-I` | pendente |
| D3 | Mini App | Pedido de mudança longo sempre falha; status antigo; salvar sem rede | pendente |
| D4 | mod `links.mjs` | Envio que lança erro não é desfeito | pendente |
| E1 | `uninstall.py` | Política gerenciada fica; ordem errada; processos vivos | pendente |
| E2 | `settings_writer`, `install.py` | `settings.json` ilegível é sobrescrito | pendente |
| E3 | `session_mod` | `repair` apaga o mod | pendente |
| E4 | `package.json` | Pacote npm sem arquivos obrigatórios | pendente |
| E5 | `redaction` | Pacote de suporte com segredo | pendente |
| E6 | instalador | Perfil perde segredos; assistente zera; bloco misto; manifesto; silêncio | pendente |
| F | vários | Código morto e trabalho repetido | pendente |
