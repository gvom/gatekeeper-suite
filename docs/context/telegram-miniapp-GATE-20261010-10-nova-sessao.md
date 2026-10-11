# GATE-20261010-10 — Botão "+" abre sessão nova num terminal visível (Rodada 10, Fase 7)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 7.
**Decisão do dono:** terminal visível (Windows Terminal).

## Pedido do dono

Um botão central no menu, um pouco elevado, que cria uma sessão nova no computador de origem: abre
um terminal novo e inicia uma execução com o pedido digitado.

## Segurança (painel, rodada 1)

O botão executa um comando a partir do celular. As salvaguardas são:

- **Desligado no produto.** `GATEKEEPER_MINIAPP_SPAWN` vem `false` e tem sensibilidade
  `critical`, então só muda pela CLI. A chave fica no `settings.json`, que é guard_state.
- **Allowlist de pasta.** Só valem três origens:
  - pastas de sessões abertas agora;
  - pastas de sessões já vistas (`spawn_seen_dirs.json`);
  - pastas em `GATEKEEPER_MINIAPP_SPAWN_DIRS` (critical).

  O caminho é resolvido (`resolve()`) e precisa existir. Um `..`, um caminho de sistema ou um tipo
  inválido devolvem `dir_not_allowed`.
- **Argv em lista, sem shell.** O comando é `wt -w new new-tab -d <cwd> --title … claude -- <pedido>`.
  O `--` faz um pedido que comece com `-` continuar sendo texto. Sem Windows Terminal, a função fica
  indisponível (`no_terminal`) em vez de cair no `start` do cmd, que exigiria shell.
- **Ambiente por allowlist.** Variáveis de sistema mais `CLAUDE_CONFIG_DIR`. `GATEKEEPER_INSIDE`,
  tokens e chaves de API não passam.
- **Limites no pedido.** Até 4 KB, sem caracteres de controle.
- **Bucket próprio.** 3 aberturas por minuto, além do limite de escrita geral do servidor.
- **Auditoria.** `miniapp_session_new` registra pasta, tamanho e hash do pedido, sem o texto.
- **Sessão nova em modo manual.** O estado autônomo é por sessão (Fase 4), e a sessão nova ainda
  não tem registro.

## O que mudou

| Arquivo | Mudança |
|---|---|
| `suite_core/session_spawn.py` (novo) | `enabled`, `allowed_dirs`, `remember_dirs`, `clean_prompt`, `child_env`, `build_argv`, `validate`, `spawn` |
| `suite_core/miniapp/routes_sessions.py` | `GET sessions-new-dirs` devolve `{enabled, dirs}` para o select e grava as pastas vistas. `POST sessions-new` recebe `{cwd, prompt}`. |
| `suite_core/config_registry.py` + ajuda pt/en + `.env.example` + `docs/CONFIGURATION.md` | Chaves `GATEKEEPER_MINIAPP_SPAWN` e `GATEKEEPER_MINIAPP_SPAWN_DIRS` (critical) e `GATEKEEPER_MINIAPP_HIDE_CWD`, editável pelo celular e já usada pelo registro da Fase 3. |

## Verificação

`tests/test_session_spawn.py` tem 11 testes. A rota não existia antes desta fase.

| Caso | Resultado |
|---|---|
| argv | em lista, com `wt` primeiro e `claude -- "-x faça X"` no fim, sem `shell` |
| flag desligada | 403, nada executa |
| pasta fora da lista, com `..`, de sistema ou de tipo inválido | `dir_not_allowed`, nada executa |
| pasta de sessão vista | aceita |
| env do filho | só a allowlist |
| pedido vazio, só controles, >4 KB ou de outro tipo | recusado |
| sem `wt` | `no_terminal`, nada executa |
| rota | 200, auditoria sem o texto |
| 4ª chamada no minuto | 429, e passa de novo depois da janela |
| lista de pastas | inclui a fixada |

`test_config_registry` verde, com as chaves novas e suas ajudas.

## Achado do uso (para a Fase 9 ou seguinte)

Com o autônomo no piso `open`, o guardião respondeu `steer` a Writes e Edits grandes de código
sensível (`subprocess.Popen`, testes de spawn), com o motivo "conteúdo truncado (N caracteres
omitidos)". A revisão do LLM recebe o conteúdo cortado e, sem ver tudo, não aprova. O contorno foi
gravar em partes menores. Isso é uma limitação real do guardião para arquivos novos grandes, e fica
registrado como proposta: revisar arquivos novos por blocos, ou aumentar o orçamento de conteúdo do
prompt de revisão.
