# GATE-20261014-13 — Gate ao vivo da Rodada 11 (Fase 11)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Rodada 11).
**Estado:** pendente. Instalação, publicação e checklist dependem do dono.

## Commits da rodada (`feat/remote-modes`, sem push)

| Fase | Commit | Doc |
|---|---|---|
| 1 Autônomo liga/desliga | `12708f7` | [GATE-02](autonomo-GATE-20261014-02-liga-desliga.md) |
| 2 Plano com botões | `770a7da` | [GATE-03](plan-review-GATE-20261014-03-botoes-com-revisao-desligada.md) |
| 3 Reset único | `5841dfa` | [GATE-04](governor-GATE-20261014-04-aviso-de-reset-unico.md) |
| 4 Backend OmniRoute | `1524bf6` | [GATE-05](llm-cadeia-GATE-20261014-05-backend-omniroute.md) |
| 5 Ollama/OmniRoute sob demanda | `7e7f849` | [GATE-06](llm-cadeia-GATE-20261014-06-servicos-locais-sob-demanda.md) |
| 6 Live/home vivos, piso como select | `900df42` | [GATE-07](telegram-miniapp-GATE-20261014-07-live-e-home-vivos.md) |
| 7 Pergunta no padrão do Claude Code | `fe89900`, `c094235` | [GATE-08](telegram-miniapp-GATE-20261014-08-pergunta-padrao-claude-code.md) |
| 8 Hooks mais leves | `b53762f` | [GATE-09](desempenho-GATE-20261014-09-hooks-mais-leves.md) |
| 9 Menos LLM | `e2601ab` | [GATE-10](desempenho-GATE-20261014-10-menos-chamadas-ao-llm.md) |
| 10 Mini App rápida | `fc8ef79` | [GATE-11](telegram-miniapp-GATE-20261014-11-mini-app-rapida.md) |
| 11 Cadeia recomendada | este commit | [GATE-12](llm-cadeia-GATE-20261014-12-cadeia-recomendada.md) |

## Suítes (antes do gate)

| Suíte | Resultado |
|---|---|
| `python -m pytest tests/` | 2174 passed, 6 skipped (sem `test_broker_server`/`test_miniapp_api_server`, que precisam de loopback; a falha ambiental do transcript real fica de fora) |
| `gatekeeper/test_gatekeeper.py` | 869 OK (sob carga, 1–2 testes de polling remoto variam, e a base sem a rodada também) |
| `governor/tests` | 359 passed; as mesmas 4 falhas antigas (`test_config_ui` ×2, `TestWatchdogDeInatividade` ×2) |
| `npm test` | 28 passed |
| Smoke visual (pergunta + decisão) | sem erro de JS; POST no formato novo |

## 1. Instalação (dono, terminal de administrador)

```
python install.py --non-interactive --skip-deps --security-mode hardened
```

Depois, rode `/reload-plugins` nas sessões abertas, ou reinicie as sessões.

**O que muda ao reinstalar:**
- O comando dos hooks do gatekeeper passa a ser `run_gatekeeper.py`, com `.pyc` pré-compilado.
- O `governor_inflight_end` passa a rodar com `async`.
- Entra o governor novo, com o aviso de reset único e os serviços locais sob demanda.
- A cópia endurecida passa a importar `httpx` e `bashlex` só no uso.
- Também entram as correções pendentes da Rodada 10 (`6eb5ea9`, `cd1aa39`, `8699c87`).

## 2. Cadeia (dono)

Aplique os comandos de [GATE-12](llm-cadeia-GATE-20261014-12-cadeia-recomendada.md).

## 3. Publicação da Mini App (`?v=33`)

```
git subtree split --prefix=miniapp/web -b gh-pages-tmp
git push origin gh-pages-tmp:gh-pages --force
git branch -D gh-pages-tmp
```

## 4. Checklist ao vivo (baseline → esperado)

| # | Item | Baseline | Esperado |
|---|---|---|---|
| a | Plano pronto | só aviso | card com Executar/Pedir mudanças no Telegram; Executar libera o terminal; sem resposta, o terminal decide |
| b | Autônomo | some depois de 5h | fica até desligar; o cabeçalho mostra "autonomo: ativo, piso X" |
| c | Reset de limite | 12 mensagens iguais | 1 mensagem, cada sessão uma vez |
| d | OmniRoute | fora da cadeia | `providers check` ok; decisões `[omniroute]` no log |
| e | Serviços locais | nunca sobem/descem | Ollama sobe com sessão viva, para ~5 min depois da última; o OmniRoute da tarefa agendada nunca é parado; o log mostra `[LOCAL]` |
| f | Live | precisa recarregar | atualiza sozinho, com resultados de ferramenta e subagentes; depois de 1h, aviso "reabra" |
| g | Home | "Ver live" só ao recarregar | aparece/some na hora |
| h | Piso na decisão | botões subir/descer | select, só com o autônomo ativo |
| i | Pergunta | formulário cru | passo a passo, chip, prévia, "Outro", nota, revisão; MainButton não fica na home |
| j | Lentidão | ~1s por hook; LLM com mediana de 18s | prompt comum ~0,4–0,8s; Bash na whitelist ~0,6–1,3s; decisões de LLM em segundos com a cadeia nova |

## Execução (2026-11-03)

**Feito pelo dono:** reinstalação hardened e `/reload-plugins`.

**Conferido pelo agente na instalação:**
- O fragmento managed aponta todos os hooks do gatekeeper para `run_gatekeeper.py`.
- O `.pyc` foi gerado.
- O `governor_inflight_end` está com `async`.
- O monitor reiniciou com o código novo (pid 64224).
- `plan_review.json` está com `remoteButtons: true`.

**Mini App:** publicada no gh-pages; o site serve `screens_question.js?v=33`.

**Cadeia aplicada** (decisão do dono: "aplique você"):
- A chave do OmniRoute foi copiada de `~/.omniroute/.env` para o cofre da suíte, dentro do mesmo
  processo e sem passar por argv nem por stdout.
- Valores aplicados:
  - `GATEKEEPER_BACKEND_CHAIN=omniroute,gemini,ollama`;
  - `GATEKEEPER_BACKEND_DISABLED=cerebras,openrouter`;
  - `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA`: 240 → 30.
- `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA` e `…_OMNIROUTE` não estavam no registro, e por isso o
  `configure` não conseguia mudá-los. Agora estão registradas, com ajuda pt/en e grupo.

**Achado: `model=auto` no OmniRoute é lento demais para o hook.**
- O log do próprio OmniRoute mostra:
  - o combo virtual montado sobre **235 modelos** (~17s só para montar);
  - provedores com timeout de 30s.
- Resultado: `ReadTimeout` em ~25s nas primeiras decisões.
- O OmniRoute registra o último provedor que funcionou: `groq/openai/gpt-oss-20b`. Fixado em
  `GATEKEEPER_OMNIROUTE_MODEL`.
- A primeira decisão real depois disso: `allow | [omniroute] …` em **14,5s**, antes timeout.
- O `/api/health` do OmniRoute oscila de 0,02s a 8,6s; a variação é do próprio serviço.

## Decisões do dono sobre as pendências (2026-11-03)

| Pendência | Decisão | Feito |
|---|---|---|
| Card do Telegram antes do veredito do LLM | **não fazer** | — |
| `plan_mutation_gate` + `onFailure: block` | **isentar com a revisão de plano desligada** | `build_fragment(..., plan_review_enabled=)`; o instalador passa o estado da revisão. Com a revisão ligada continua fail-closed. Testes `MutationGateTests` (2). **Exige reinstalar** para o fragmento mudar. |
| Autônomo sem prazo | **mostrar há quanto tempo** | `_auto_since`: o cabeçalho do pedido no Telegram e o `gk status` mostram "ligado ha 3h12" (en: "on for …"). Teste em `test_session_auto.py`. |

**Suítes:**
- pytest: **2182 passed**.
- `gatekeeper/test_gatekeeper.py`: **869 OK**.

## Gate pelos logs reais (segunda reinstalação, 2026-11-03/04)

**Instalação conferida:** o `plan_mutation_gate` está sem `onFailure: block`; `_auto_since`,
`_SUBST_ESCONDIDA` e `GIT_EXEC_FLAGS` estão na cópia instalada; `marker_alive` está em
`local_services`.

| # | Item | Resultado pelos logs |
|---|---|---|
| c | Reset | **OK.** Nenhuma linha `[recovery]` depois da reinstalação (as 14 do log são anteriores à linha do `monitor started` de 22:49). Houve 2 pares PAUSE/RESUME por `condition_cleared`, sem aviso de recuperação. |
| d | OmniRoute | **OK, com ressalva.** 17 decisões `[omniroute]`. Falhas por `HTTP 429` do próprio OmniRoute e cota do Gemini; o headless cobriu 15. As 21 decisões `[openrouter]` vieram de sessões abertas antes da troca da cadeia (ambiente herdado). |
| e | Serviços locais | **FALHOU → corrigido.** O OmniRoute da tarefa agendada às vezes passa de 1,5s no `/api/health` (picos de 8,6s medidos). A sonda o dava por morto e a suíte subia outro a cada ~2,5 min: porta ocupada, `spawn_failed`, repetia (≈35 tentativas entre 23:03 e 01:01). O Ollama subiu de verdade, pela suíte, às 00:07 e às 00:54. |
| j | Lentidão | **OK.** 319 Bash desde 19:45: **mediana 1s, p90 13s, máximo 80s**. Antes (3 dias): mediana 3s, p90 31s, máximo 597s. 182 decididos pelo pré-filtro, sem LLM. |

**Correção do item e:**
- "De pé" agora é **a porta aceitar conexão** (`port_open`, 1s). Antes era o HTTP responder em
  1,5s.
- A suíte só sobe o serviço com a porta fechada.
- `confirm_started` exige a porta aberta e o nosso pid vivo 3s depois, porque quem perde a disputa
  pela porta sai logo.
- Testes:
  - porta que aceita e nunca responde HTTP conta como de pé;
  - porta fechada conta como fora;
  - endereços de padrão e de override.
- **Exige reinstalar.**

## Relato do dono (2026-11-04): OmniRoute iniciado toda hora, com janela de terminal

**"Iniciado toda hora":**
- Não era por requisição. O gatekeeper nunca inicia serviço, só o monitor do governor.
- A causa foi o vaivém do item **e** acima: a sonda HTTP de 1,5s via o OmniRoute da tarefa agendada
  como "morto", e o monitor tentava subir outro a cada ~2,5 min.
- Corrigido em `e2c16bd`:
  - de pé = porta aceita conexão;
  - só sobe com a porta fechada.
- **Ciclo de vida pretendido, agora sim:**
  - sobe uma vez quando aparece a primeira sessão rodando (e só se ninguém já o tiver de pé);
  - fica até não haver mais sessão rodando, ou até todas estarem pausadas ou esperando limite;
  - para 5 min depois disso (`GATEKEEPER_LOCAL_SERVICE_IDLE_S`).

**Janela de terminal:**
- `DETACHED_PROCESS` anula o `CREATE_NO_WINDOW`. Com isso, o `omniroute.cmd` (cmd.exe → node)
  e os filhos de console ganhavam terminal visível.
- **Correção:**
  - `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` com `STARTUPINFO` `SW_HIDE`;
  - o OmniRoute roda `node …/omniroute/bin/omniroute.mjs serve …` direto, sem o `cmd.exe`
    intermediário.
- **Validação real** (porta 20199, para não tocar no da tarefa agendada):
  - subiu com 4 processos na árvore;
  - **0 janelas visíveis** (EnumWindows na árvore);
  - `stop_service` derrubou tudo e a porta fechou.
- Testes:
  - flags sem `DETACHED_PROCESS`, com `CREATE_NO_WINDOW` e `SW_HIDE`;
  - comando `node` + `.mjs`.
- 18 passed.

## Pendências e achados

- **Card antecipado no Telegram** (Fase 9): não feito. Mandaria card para cada decisão que o LLM
  liberaria sozinho. Fica para o dono decidir se quer no tier `high`.
- **`plan_mutation_gate` + `onFailure: block`** (Fase 8): bloqueou um Edit num pico de carga. O dono
  decide se ele entra em `ON_FAILURE_SKIP_SCRIPTS` quando a revisão está desligada.
- **Hook `docker_guard`** (fora da suíte): as aspas escapadas em `~/.claude/settings.json` derrubavam
  todo comando Bash. O dono corrigiu.
- **Arquivos temporários meus** `C:\Users\gvome\gk5.txt` e `gk6.txt`: o gatekeeper vetou apagá-los,
  porque estão fora do projeto. Podem ser removidos à mão.
