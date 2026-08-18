# SUB-GAPs da Etapa B — triagem pós-gate (GATE-20260814-02)

Filhos de [ETAPA-B-20260814-01](permissoes-remotas-ETAPA-B-20260814-01-broker-multiplexador.md).
Autorização do dono em 2026-08-17 ("pode iniciar os SUB-GAPs da triagem"). Nenhum é regressão:
o gate fechou APROVADO com estes itens registrados como não-bloqueantes.

## Gap analysis

| Sub-task | Item | Estado atual | Estado desejado | Tamanho |
|---|---|---|---|---|
| SUB-ETAPA-B-20260814-01-01 | Tempestade de `ciclo de pesca falhou: URLError` no broker.log (~1/min em 2026-08-17 11:24–12:12) | `_poll_loop` loga só `type(erro).__name__` por ciclo, sem causa e sem supressão — ruído que esconde sinal | Log classificado (classe da exceção + classe da causa, ex. `URLError/TimeoutError`), com supressão de repetição (1ª ocorrência + contador agregado); sem corpo bruto (política da Fase 3) | P |
| SUB-ETAPA-B-20260814-01-02 | `[BROKER] erro nao tratado no handler HTTP` (broker_server.py, `_ServidorSilencioso.handle_error`) | Linha fixa sem classe da exceção — indistinguível entre desconexão benigna do cliente e bug real | Classificar via `sys.exc_info()` (nome da classe na linha), continuar sem corpo bruto | P |
| SUB-ETAPA-B-20260814-01-03 | Aviso de conclusão não notificável (célula B "Conclusão" ❌) | Verificador só notifica veredito `COMPLETED*`; sessão curta morreu `WAITING_USER`/`PENDING_WORK` com fases `planned` → nenhum aviso | **Precisa decisão do dono**: notificar também vereditos terminais não-concluídos? Ou aceitar que só conclusão real notifica? | decisão + P/M |
| SUB-ETAPA-B-20260814-01-04 | `/config` fora do menu do bot | `register_commands()` roda uma vez no start do daemon; no híbrido o broker ainda não subiu → `RemoteTransportUnavailable` silencioso, sem retry (monitor.py:694-699) | Re-tentar a publicação no ciclo do daemon até suceder (idempotente — `setMyCommands` reenviado é inofensivo) | P |
| SUB-ETAPA-B-20260814-01-05 | `spawn_detached()` não injeta bloco `env` do settings.json | Restart de PowerShell puro sobe daemon em `legacy` mesmo com `GATEKEEPER_REMOTE_MODE=hybrid` no arquivo; a remediação do doctor reproduz o problema que aponta | Filho herda `{**os.environ, **settings.json:env}` (mesma composição que `health.py`/`observability.py` já usam para ler o modo) | P |
| SUB-ETAPA-B-20260814-01-06 | Texto estático `remote_mode_flow`: "O hibrido ainda esta incompleto; `legacy` e o fluxo estavel" (observability.py:192-195) | DEGRAD permanente no modo híbrido, texto anterior à Etapa B revisada — mente após o gate APROVADO | `remote_mode_flow` OK nos dois modos; a saúde do híbrido já tem check próprio (`hybrid_broker`) | P |
| SUB-ETAPA-B-20260814-01-07 | 2S em série no celular (2ª mensagem só após resposta da 1ª) | Entrega nas duas sessões OK (critério do gate), mas serializada — hipótese: broker ou lease serializa o `sendMessage` | Investigar o caminho do envio; se a causa for no repo, corrigir para envio independente por consumidor | M (investigação) |
| SUB-ETAPA-B-20260814-01-08 | `stop_broker` sem modo "parar de verdade" | Shutdown aceito mas broker seguiu renovando `telegram-poll` (medido: lease `createdAt` 1787001087 renovado 1787001455, pid 18824); dreno reinicia a cada consumo <30s; desligar exige `taskkill /F` | Investigar por que o aceite não parou (possível bug: aceite sem `_parar.set()`?) e/ou modo duro: recusar novos consumos durante o dreno ou prazo duro | M (investigação) |

## Ordem de execução

1. **Lote 1 (determinístico, baixo risco):** 01, 02, 05, 06, 04 — código pequeno + teste cada.
2. **Lote 2 (investigação):** 07 (serialização 2S), 08 (aceite de shutdown que não para).
3. **Lote 3 (decisão do dono):** 03 — apresentar opções antes de codar.

Rito por lote: âncoras por rg → diff → painel de revisores → guardas por mutação → pytest verde → commit.

## Registro de execução

### Lote 1 — CONCLUÍDO 2026-08-17 (painel 3-0 APROVADO: concorrência, segurança, compatibilidade)

- **SUB-01** ✅ `broker_server.py`: `_classifica_excecao` (classe+causa, ex. `URLError/TimeoutError`,
  nunca corpo bruto) + `_registra_pesca_falha`/`_registra_pesca_ok` (1ª ocorrência, marcos
  x10/x100/x1000, fechamento de série com total e "normalizou apos N"). Guardas em
  `tests/test_broker_server.py::LogClassificadoTests` (5 testes).
- **SUB-02** ✅ `_ServidorSilencioso.handle_error` loga a classe da exceção ativa via
  `sys.exc_info()`. Guarda: `test_handler_http_classifica_a_excecao_ativa`.
- **SUB-04** ✅ `monitor.py`: `_publicar_menu_do_bot` re-tentado por ciclo até suceder (falha loga
  só na 1ª; sucesso loga sempre). Vale para os dois modos. Guardas em
  `governor/tests/test_monitor.py::TestPublicacaoDoMenu`.
- **SUB-05** ✅ `monitor.py`: `spawn_detached` passa `env=_ambiente_do_filho()` =
  `{**os.environ, **settings.json:env}` (valores → str; superset, nada perdido). Guardas em
  `TestAmbienteDoFilho` (3 testes).
- **SUB-06** ✅ `observability.py`: `remote_mode_flow` OK nos dois modos; texto "hibrido ainda esta
  incompleto" removido; import `polls_directly` órfão removido (segue exportado/usado no resto do
  repo). Guarda: `test_o_hibrido_nao_e_mais_incompleto`.

Suíte completa: 1800 passed, 7 skipped. Notas do painel (INFO, sem ação): `_log` multi-thread com
O_APPEND é pré-existente; classe de erro no broker.log é superfície local (mesmo trust do SO).

### Lote 2 — em investigação (SUB-07, SUB-08)

#### SUB-07 — DIAGNÓSTICO FECHADO (2026-08-17): hipótese do gate era FALSA

**Nem o broker nem o lease `telegram-poll` serializam o `sendMessage`.** Evidência viva em
`~/.claude/gatekeeper.log.1` (janela 23:52–23:55 de 2026-08-14): a 2ª sessão só ENTROU no
caminho remoto às 23:54:35 — 45s DEPOIS de a 1ª já ter sido respondida (23:53:50) — porque
estava presa no classificador local (ollama `qwen2.5:1.5b`, inferências de 58.7s e 66.6s; a
2ª mensagem nasceu do `PermissionRequest` da regra nativa às 23:54:35). Nada esperou nada:
não havia envio #2 pendente durante a espera do #1.

Verificação estática dos suspeitos, todos limpos: `_question_lease` no híbrido devolve
`_LeaseInerte` (não bloqueia); descarte `{"timeout": 0}` não vira long-poll (clamp sem mínimo,
`broker_protocol.py:195`); `open_read` é contador por consumidor, não mutex
(`broker_state.py:415-417`); RLock só dentro de `read()`/`commit()`, espera fora; `sendMessage`
sem lock (thread por request).

Correções de leitura do gate: em `gate…-02.md:65`, "23:54:35" é o PermissionRequest da 2ª
sessão, não a resposta da 1ª (que foi 23:53:50/23:53:52); nonce correto é `3a340f6d` (doc
grafou `3a34ef6d`).

**Plano aprovável (mínimo):** (1) observabilidade — `log()` após `_remote_ask_sent`
(`gatekeeper.py:7334`) com nonce/message_id/session_id/elapsed do envio + `sent_ts` na store;
(2) documental — reescrever achado de UX 3 e ressalvas do gate (causa: latência do
classificador, não serialização) e corrigir o nonce; (3) teste que falsifica a hipótese
(`test_envio_nao_espera_long_poll_de_outro_consumidor` em ServidorVivoTestCase); (4) latência
do ollama: só registrar (fora do escopo). Achado secundário real, só medir por ora:
`BrokerState._persist` escreve o arquivo inteiro (80KB) sob o RLock a cada commit.

#### SUB-08 — DIAGNÓSTICO FECHADO (2026-08-17)

**A nota de campo do gate estava mal lida: `stop_broker` FUNCIONA; quem "não deixa parar" é o
daemon ressuscitador.** Provas nos artefatos vivos:

- `broker.log`: 8 linhas `no ar em` em ~100min — o broker morreu e renasceu repetidas vezes na
  janela dos experimentos (a linha só sai após `start()` OK, `broker_server.py:185`).
- Epoch `1787001087` = 18:11:27 local = exatamente a partida do pid 18824 (`broker-port.json`
  mtime 18:11) — era o lease do processo NOVO, não um sobrevivente. E `FileLease.renew`
  **reestampa `createdAt`** (`locks.py:191` → `_payload` `locks.py:126`): "createdAt velho + pid
  vivo" não existe neste desenho; `1787001455` é o MESMO processo novo renovando.
- Hipótese "aceite não para" descartada no código: `_shutdown` → `stop()` → threads todas
  `daemon=True` → `run()` retorna → `SystemExit`. Nada non-daemon segura o processo.
- Duas afirmações da nota corrigidas: (1) "o dreno reinicia a cada consumo" é **falso** — T0
  ancora na cadência dos PEDIDOS de shutdown (gap 6s) e o prazo de 60s vence leitura aberta; uma
  chamada de `stop_broker` (retry 75s) sempre atravessa → aceite. (2) "desligar exige taskkill"
  é **falso** — taskkill 12:00:36 → daemon renasceu o broker 12:00:47 (11s), e deixa resíduo de
  lease + porta + **segredo** no disco.
- **Bug latente real encontrado**: `BrokerUnavailable → return True` em `stop_broker`
  (`broker_process.py:190-194`) inclui falha de transporte do POST local com broker vivo — um
  soluço de 5s no loopback reporta sucesso. E 409 `draining` não está em `_ERRORS_BY_CODE`
  (`broker_protocol.py:100-104`).
- Lacuna de observabilidade que causou a leitura errada: `stop()` não loga nada — morte por
  shutdown, kill ou crash são indistinguíveis no log.

**Proposta recomendada (a): pausa persistente com prazo.** `stop_broker(hold_for_s=N)` grava
`broker-hold.json {until, pid, reason}` antes do shutdown; `ensure_broker` checa primeiro e
devolve `{"ok": False, "code": "held"}` sem subir processo; `resume_broker()` desfaz; prazo
obrigatório (default ~10min) para a flag nunca ser eterna. Correções menores no mesmo pacote:
`stop_broker` distinguir "não há broker" (True) de "não consegui falar com broker anunciado
vivo" (False); uma linha de log em `stop()`. Testes: 5 casos desenhados (hold ativo impede
ressurreição, hold expirado não bloqueia, `held` fora do cooldown do monitor, stop+hold de
ponta a ponta, sucesso falso com broker vivo inalcançável).

### Lote 3 — SUB-03: DIAGNÓSTICO FECHADO (2026-08-17)

**A hipótese do gate atribuiu o `WAITING_USER` à sessão errada** (era da sessão `2d73e7ea`,
fase-7; confusão UTC vs local). O caso medido (`4dd28f56`): `PENDING_WORK` 03:26Z → re-prompt →
`WAITING_TOOL` 03:30Z (tarefa de fundo) → terminal fechou → **nenhum `Stop` novo → nenhum
veredito de conclusão, jamais**. Não existe gancho `SessionEnd` na política; o único vigia é
`_sweep_abandoned_runs` (daemon, 1x/h, fecha após 3 dias, não avisa nada).

Mapa dos estados (200 vereditos medidos em telemetry.jsonl, 8 sessões): `NOTIFIABLE` hoje =
COMPLETED*, BLOCKED, FAILED, PAUSED_BY_GOVERNOR (`stop_verifier.py:56-59`). WAITING_TOOL = 46%
dos vereditos (fim de turno, não de execução) — notificá-lo treinaria o dono a ignorar avisos.
2 das 8 sessões morreram em WAITING_TOOL sem aviso.

**Achado grave independente (vira SUB-09):** entrega silenciosa — dos 24 `COMPLETED`, só **6**
chegaram. `notify()` engole a falha (`governor/remote.py:105-106`) sem telemetria; e chaves
presas no livro `notified` do manifesto (release que falha é engolido,
`run_manifest.py:590-595`) calaram 9 vereditos `BLOCKED` seguintes na sessão atual.

**Recomendação: rota (b) — watchdog no daemon** (`_notice_idle_runs` junto de
`_sweep_abandoned_runs`): para cada `open_runs()` ACTIVE com manifesto parado >20-30min,
governor não pausado e veredito não terminal → UMA mensagem-rótulo (sessão curta + fases k/M +
último estado), dedup via `claim_notification(session_id, "IDLE_WATCHDOG")`. ~60 linhas +
testes. Pré-requisito bloqueante: SUB-09 (telemetria de falha de envio + release garantido).
Rota (a) ampliar NOTIFIABLE: rejeitada (spam de WAITING_TOOL e não cobre sessão morta). Rota
(c) manter: só defensável combinada com (b).

### SUB-09 (novo, achado da investigação do SUB-03) — entrega silenciosa de notificações

Estado atual: falha de envio invisível (sem telemetria, `notified: false` apenas) e chave presa
no livro `notified` cala vereditos seguintes. Desejado: telemetria da falha em
`notify()`/`stop_verifier.py:394-399` + release garantido da chave. ~25 linhas + testes.

### Lote 2/3 — CONCLUÍDO 2026-08-17 (painel 3-0 após 1 ciclo de correção)

- **SUB-07** ✅ hipótese refutada; observabilidade: `[REMOTE] pedido enviado`
  (nonce/message_id/sessão/elapsed) + `sent_ts` na store; gate corrigido (nonce `3a340f6d`,
  causa = latência do ollama); guarda `test_envio_nao_espera_long_poll_de_outro_consumidor`.
- **SUB-08** ✅ `broker-hold.json` com prazo (default 10min, teto 1h);
  `hold_broker`/`resume_broker`/`broker_hold_active`; `ensure_broker` → `code: held` (checado
  na entrada E re-checado dentro do lease de partida); defesa em profundidade no
  `BrokerServer.start()`; `stop_broker(hold_for_s=)`; `held_until` no `broker_status`;
  `BrokerUnavailable→True` só sem broker anunciado vivo; `[BROKER] shutdown aceito; encerrando`
  no log. 8 testes novos.
- **SUB-09** ✅ `notify()` com telemetria classificada (`remote_notify_failed`);
  `release_notification → bool`; `completion_notify_failed` com `key_stuck` no verificador.
- **SUB-03 (rota b)** ✅ watchdog `_notice_idle_runs` no daemon: sessão ACTIVE parada >25min
  com estado fora do NOTIFIABLE → UM aviso-rótulo, dedup pelo livro do manifesto, release em
  falha (retry após novo prazo — anti-spam natural). 4 testes.
- **Correções do painel de concorrência (1 ciclo):** lost update em
  `run_manifest._mutate`/`claim_notification` (load+escrita sob o MESMO lease — o watchdog
  tornou a corrida inter-processo real; o freio anti-loop `verify_cycles` estava exposto);
  unlink cego do hold removido do leitor; TOCTOU do spawn fechado em duas camadas.
- **Bonus:** `governor/tests/base.py` neutraliza `GATEKEEPER_REMOTE_MODE` + `reset_active_mode`
  (4 testes reprovavam na máquina do dono com `hybrid` exportado).

Suíte: 1816 passed + harness 724 OK. Notas do painel sem ação (registradas): nonce completo no
log (sem vetor — callback exige chat autenticado); `event="completion"` compartilhado entre
verificador e watchdog (decisão consciente, documentada no docstring); janela residual de µs
entre hold-check do `start()` e o acquire do lease (defesa em profundidade, não fechamento
total); CLI para `stop_broker --hold`/`resume` fica para fase futura.

**Achado pré-existente para triagem futura (não deste lote):** `BrokerServer.start()` cria
`FileLease(POLL_LEASE)` sem `directory=self._base` — o lease dos TESTES cai no
`~/.claude/gatekeeper-suite` real e compete com o daemon vivo da máquina (flakes intermitentes
do `ServidorVivoTestCase`, falha em massa "o broker de teste nao subiu").

### Restante em aberto

- Latência do classificador local (ollama 58–90s/inferência) — registrado no SUB-07, fora de
  escopo desta triagem.
- `BrokerState._persist` sob RLock com arquivo de 80KB por commit — só medir (SUB-07, achado
  secundário).
- Isolamento do POLL_LEASE nos testes (achado acima).

## Plano pós-triagem (aprovado 2026-08-18) — os 4 itens

### Fase 1 — Isolamento do POLL_LEASE — CONCLUÍDA 2026-08-18

`FileLease(POLL_LEASE, directory=self._base)` em `BrokerServer.start()` (NO-OP em produção; os
6 leitores de produção conferidos resolvem em `suite_dir()`). `test_renovacao_acontece_em_todo_
ciclo` corrigido (lia do `suite_dir()` real — só passava POR CAUSA do bug). Guarda dupla nova
`test_lease_nasce_no_base_dir_e_nunca_no_suite_dir` (existe em `self.base` E não existe em
`suite_dir()`, com `CLAUDE_CONFIG_DIR` isolado). 3 rodadas: 47 passed cada, zero flake.

### Fase 2 — Latência do ollama — DIAGNÓSTICO FECHADO 2026-08-18: causa INTRÍNSECA

Medição ao vivo (`_call_ollama_adapter` + `GET /api/ps`, máquina do dono):

| Medida | Valor |
|---|---|
| GPU | AMD Radeon RX Vega 10 integrada (2GB) — **sem suporte ollama**; `size_vram: 0` confirmado durante inferência (CPU-only) |
| Servidor | app de startup do usuário (`Ollama.lnk`), **não serviço** — medido MORTO na manhã de 18/08 (ConnectionRefused) após responder às 02:xx; `keep_alive: "2h"` (já presente, gatekeeper.py:4458) é irrelevante quando o processo morre |
| Inferência FRIA (servidor recém-subido, cache de prefixo vazio) | **115.3s** |
| Inferência QUENTE (p50 de 3) | **22.7s** (19.6–24.4s) |

Explicação dos 58–90s do gate: mistura de chamadas frias/mornas num servidor que reinicia e
perde o cache de prefixo. Config existente já está otimizada (prompt compacto ~970 tokens,
`num_predict=150`, `num_ctx=4096` explícito, `keep_alive` 2h): **KPI p50<15s inatingível por
config nesta máquina** — mesmo quente, geração ~7 tok/s em CPU dá ~20s.

Recomendações para decisão do dono (fora do escopo, não executadas): (a) manter o servidor
ollama sempre vivo (serviço Windows/Task Scheduler com restart) — elimina as frias de 115s, o
maior ganho prático; (b) modelo menor (`qwen2.5:0.5b` — o código já mediu 12s); (c) backend
remoto gratuito como primário (`gatekeeper-suite configure`; doctor avisa "no configured
backend"). Nada de config do repo foi alterado nesta fase (dentro do previsto: "causa
documentada como intrínseca").

### Fase 3 — CLI do broker — CONCLUÍDA 2026-08-18

`suite_cli.py broker status | stop [--hold MIN] [-y] | resume` (`command_broker`), mapeando as
funções prontas do SUB-08. `stop` pede confirmação `[y/N]` (ou `--yes`) e imprime o prazo
("indisponível até HH:MM") ANTES de agir; sem `--hold`, avisa que o daemon ressuscita em ~11s.
`tests/test_cli_broker.py`: 9 testes (parsing + dispatch com mocks, sem broker vivo). Smoke
manual contra o broker real OK.

### Fase 4 — Medição do `_persist` — CONCLUÍDA 2026-08-18

`BrokerState._persist` cronometrado em `try/finally` (o caminho de ERRO é medido); agregador em
memória com flush por contagem OU tempo (`persist_report_every_n=500`/`every_s=900`,
parametrizáveis); 1 linha `[BROKER] persist: n=.. p50=..ms p95=..ms max=..ms` no broker.log
(log injetado pelo server). 5 testes em `TestMedicaoDoPersist`. Acompanhamento registrado pelo
painel (BAIXO, sem ação): o `self._log` do agregado roda sob o RLock — se o p95 subir em
produção, emitir a linha fora do lock.

### Adendo (2026-08-18): a cadeia de backends tinha SUMIDO — restaurada

Pergunta do dono ("cerebras/gemini estavam cadastrados antes; o fallback não funciona?")
levou ao achado: a cadeia `gemini,cerebras,ollama` + `GATEKEEPER_BACKEND=gemini` existia no
settings.json até **2026-08-04** (visto em `settings.json.bak-20260804-094726`) e as 3 API
keys existiam no cofre (backup de transação `20260724T180705Z-28508b77`). Em algum momento
entre 04/08 e 17/08 (provável: reinstalação 2.0.0; `env-snapshot.json` mtime 17/08 17:55) a
cadeia foi removida do settings E as keys do cofre — o fallback continuou funcionando, mas
backend sem credencial é pulado, então a cadeia efetiva colapsou para só `ollama`. Foi ISSO
que pôs o classificador local de 22-115s no caminho crítico de toda decisão (contexto da
Fase 2 acima) e gerou o WARN "no configured backend".

**Restauração executada (ambiente, não repo):** keys de gemini/cerebras/openrouter de volta
ao cofre (merge, token do Telegram preservado); `GATEKEEPER_BACKEND=gemini` +
`GATEKEEPER_BACKEND_CHAIN=gemini,cerebras,ollama` de volta ao bloco env do settings.json
(via `settings_writer._write_settings_env`, escrita cirúrgica). Validação: gemini key VÁLIDA
(HTTP 200, 50 modelos), cerebras key VÁLIDA (HTTP 200 com User-Agent; o 403 `error 1010`
sem UA é Cloudflare, não a key); doctor: `gatekeeper_backends: OK — gemini, cerebras, ollama`.

Pendências deste adendo — **AMBAS INVESTIGADAS E CORRIGIDAS em 2026-08-18**:

**(a) Quem apagou a configuração — causa raiz achada e corrigida.** A janela exata: transação
`20260804T155433Z-3bf13ea0` (04/08 15:54Z) — última cujo backup ainda tinha chain+keys; a
seguinte (16:47Z) já não tinha. Mecânica: fluxos do instalador com `replace_managed_env=True`
(preset/draft/profile/seções não revisitadas) montam o plano a partir do bloco `env` do
settings.json — que NÃO contém as keys (moram no cofre desde o hardening) — e:
`SecretStore.merge(replace_managed=True)` ZERAVA o cofre e regravava só o que o plano
mencionava; `merge_settings` removia do settings toda MANAGED_ENV_KEY ausente do plano.
"Não mencionado" virava "remover". Correção (princípio: não mencionado FICA; valor VAZIO
remove): `SecretStore.merge` parte sempre do cofre atual; `merge_settings` com replace só
remove segredos do settings (hardening mantido); a desmarcação de componente
(`_sem_chaves_do_gatekeeper` e o filtro GOVERNOR_) passou a pedir remoção explícita com valor
vazio — que `split_secret_env` preserva e os dois merges honram. Guardas:
`TestPlanoParcialNaoApagaConfiguracao` (4 testes) + contrato novo do `_sem_chaves`.

**(b) User-Agent — confirmado como bug real e corrigido.** `_call_openai_compat` (o caminho
REAL de cerebras/gemini/custom) mandava só Content-Type+Authorization; o urllib assinava
`Python-urllib/x.y` e o Cloudflare da Cerebras bloqueava com 403 `error 1010` MESMO com key
válida (medido: 403 sem UA, 200 com UA, mesma key) — o backend era fantasma na cadeia e só o
circuit breaker aberto denunciava. Fix: `User-Agent: gatekeeper-suite/2` no header (mesmo UA
dos doctors). Guardas: 2 chk no harness (726 OK). Validação fim-a-fim pós-fix: cerebras
atravessou o Cloudflare e respondeu **HTTP 402 payment_required** — a CONTA do dono está sem
billing (ação do dono se quiser o 2º elo; a cadeia trata 402 como quota e pula); gemini
respondeu 429 de quota momentânea do free-tier (testes do dia). A cadeia degrada como
desenhada: gemini → cerebras → ollama.

Painel 3-0 (concorrência, segurança, compatibilidade — 1 BAIXO de doc corrigido na hora:
CLI `broker` adicionado à lista de removabilidade do híbrido). Suíte 1831 passed + harness
724 OK. `install.py` rodado. Itens que PERMANECEM abertos por decisão de escopo: as 3
recomendações do ollama acima (decisão do dono).
