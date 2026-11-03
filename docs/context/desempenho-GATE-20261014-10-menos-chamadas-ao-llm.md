# GATE-20261014-10 — Menos chamadas ao LLM (Rodada 11, Fase 9)

**Pai:** [GATE-20261014-09](desempenho-GATE-20261014-09-hooks-mais-leves.md).

## Causa (log de 3 dias, 743 decisões)

- **Whitelist:** metade dos Bash caía em "Whitelist rejeitou" e ia ao LLM. Entre os motivos mais
  frequentes, que eram inofensivos: `sleep`, `timeout`, `awk`, `git -C`, e substituição de comando
  (`$(git rev-parse …)`).
- **Headless (`claude -p`):** 28 de 29 tentativas estouravam o tempo, entre 101 e 179s. O filho
  carregava os plugins e hooks de **usuário** (claude-mem etc.).

## Correção

**Whitelist (`SafeVisitor` + `WRAPPER_RULES`)**, cada forma nova com o caso perigoso testado:

| Forma liberada | Continua no LLM |
|---|---|
| `sleep 5`, `sleep 0.5s` | `sleep $(…)`, `sleep abc` |
| `timeout [-k N] [-s SIG] DUR cmd`, com `cmd` julgado pela mesma regra | `timeout 30 rm -rf …`, `timeout 30 git push origin master`, `timeout 30` sem comando |
| `awk`/`gawk` só leitura | `system(`, `\|`, `>`, `getline`, `@include`/`@load`, `-f`, `-i`, `-l`, `-E`/`--exec` |
| `git -C <dir> …`, `git --no-pager …` | `git -c chave=valor …` (pager/sshCommand executam programa); `git -C … push` |
| `$(cmd)` / `` `cmd` ``: o visitor julga os comandos de dentro | `echo $(touch x)`, `$(echo rm) -rf` (posição de comando), `<(…)` (process substitution) |

**Headless:**
- `--setting-sources project,local`: as settings de usuário e os plugins habilitados nelas não
  sobem no filho. O OAuth não vem de settings, então continua valendo. Medido no mesmo prompt:
  **62,1s → 17,8s** (API 1,0–1,8s), rc=0 nos dois.
- Novos padrões: `GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT` 180 → **60** e `…_MIN_BUDGET` 100 → **45**.
  - Também mudaram em `config_registry`, `hook_budget` e `CONFIGURATION.md`.
  - O env do dono continua valendo.
  - Os checks de piso em `test_gatekeeper.py` foram atualizados para a medição nova.

## Não feito (pendência registrada)

**Card do Telegram em paralelo à revisão de conteúdo.** O plano previa enviar o card do pedido antes
de o LLM decidir.

**Por que não foi feito:**
- O pedido remoto só existe quando a decisão final é `ask`. Mandar o card antes faria cada Bash e
  Edit que o LLM aprovaria sozinho chegar ao Telegram e sumir em seguida.
- A corrida entre a resposta do dono e o veredito do LLM mexe no núcleo da decisão (CAS do pedido
  remoto, cache e auditoria).

**O que mais reduz o tempo até a mensagem é a cadeia:** a mediana de 18s vem do OpenRouter `:free`.
A cadeia recomendada fica em GATE-20261014-12. Fica para o dono decidir se quer o card antecipado
só no tier `high`.

## Testes

- `tests/test_whitelist_r11.py` (6): todas as formas e negativas da tabela, mais o comportamento
  antigo (`git status` liberado; `rm -rf` e `git push --force` fora).
- `gatekeeper/test_gatekeeper.py`: **869 OK**, incluindo o check novo da flag `--setting-sources`.
- pytest: 2167 passed. O único caso vermelho era o wrapper do hardening rodando
  `test_gatekeeper.py` antes da atualização dos checks de piso, e depois ficou verde (26 passed).
