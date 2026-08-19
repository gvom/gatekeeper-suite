# P05 — Log diário de permissões para auditoria + GC do store (tópicos 10, 5.2)

## 1. Contexto

**Tópico 10 (dono):** log de permissões pedidas, separado POR DIA, com detalhes para auditar
depois se o pedido foi correto ou se algum mecanismo precisa de ajuste. Exemplos do que quer
enxergar: pediu por comando composto que era seguro; não reconheceu path do projeto; falha de
LLM; LLM fora do padrão; falha de leitura de script/arquivo. Retenção: **7 dias**. Exibição
condicionada a **modo debug habilitado**.

**Tópico 5.2 (dono, relato):** `gatekeeper_remote_asks.json` acumula centenas de entradas
antigas "pending" de sessões passadas — ignoradas por idade (corte 900s), mas sem limpeza.

Fatos verificados (revisão factual do painel, confirmados no código):

- **NÃO existe ponto único de decisão.** Antes de `record_decision` em `main()` há saídas que
  nunca passam por ele: CLI dispatch (gatekeeper.py:8327-8329), guarda anti-recursão `inside`
  (8333-8334), erro de leitura de stdin (8342-8344), `UserPromptSubmit` chat-cmd (8356-8358),
  `PostToolUse` (8363-8368), `ExitPlanMode` (8381-8387). Escopo do log: **somente decisões de
  permissão de tool call** (allow/ask/deny/fail-open); as demais saídas ficam explicitamente
  fora e isso é documentado no cabeçalho do módulo de auditoria.
- **`tier` não é grátis.** `_command_risk_tier`+`_extract_features` fazem parse AST (bashlex);
  os fast-paths de allow (`quick_decision_command`, :1784) retornam sem computar tier, e em
  `main()` `tier` só existe no bloco `if decision in ("ask","deny")` (:8429/:8433). Nuance:
  allow decidido pelo LLM computa tier DENTRO de `query_llm` (:5220), mas o valor não é
  propagado a `main()`. Regra: **logar tier apenas quando já disponível no ponto de
  gravação**; nunca recomputar. `tier: null` em allow = decisão de não-repropagação,
  não "tier inexistente".
- **Cadeia LLM nem sempre roda.** `_ChainTrail` vive em `query_llm` (:5208); cache hit,
  pré-filtro e resolução autônoma nunca passam por lá. Campo de cadeia é **opcional** e sua
  ausência é informação (fonte já diz o caminho). Expor via global no mesmo padrão de
  `globals()["_GATEKEEPER_LAST_BACKEND"]` (:5301-5302). Atenção: `_ChainTrail` também roda no
  smart review (`sr_trail`, :3656) — o global reflete a ÚLTIMA cadeia executada; aceitável,
  registrar no cabeçalho do campo.
- **GC do store: a janela certa NÃO é a tumba.** `_remote_ask_prune` (:6035) só remove estado
  `_ASK_SETTLED` com idade ≥ `ASK_TOMB_TTL`; `pending` nunca é removido nem transicionado — é
  isso que acumula. A transição pending→expired é do `_remote_ask_expire`/CAS (:6378-6413),
  disparada pela janela de espera (`REMOTE_TIMEOUT`), e `ASK_EXPIRED` é deliberadamente
  excluído de `_ASK_SETTLED` (:5957) para sobreviver à poda até o sweep confirmar a remoção do
  teclado (comentários :5951-5954, :6036-6039). **Proibido** "expired velho some
  incondicional": reintroduz o bug do `message_id` órfão que as três janelas matam.

## 2. Etapa 0 — Revalidação

1. `python -c` lendo `~/.claude/gatekeeper_remote_asks.json`: contar entradas por estado e
   idade — o acúmulo ainda existe? Quantos `pending` órfãos?
2. Conferir se já existe QUALQUER log estruturado por decisão (rg "decision_log|audit" em
   gatekeeper.py/suite_core) — não duplicar. Já sabido: `suite_core/settings_writer.py:29`
   tem `config-audit.jsonl` (`_audit`, :62) — domínio diferente (mudanças de config) e padrão
   inadequado (read-modify-write do arquivo inteiro, cap 500); NÃO usar de base.
3. Confirmar assinatura e call sites de `record_decision` — enumerar TODOS os pontos que
   produzem allow/ask/deny/fail-open de tool call para receber `source` explícito.

## 3. Investigação

- Enumerar call sites das decisões de permissão (whitelist, determinístico, backend X,
  conteúdo, fail-open, nativa, remoto) — cada um passa `source` **explícito** como parâmetro
  para `_audit_decision()`. NÃO derivar fonte via regex/substring do texto do motivo
  (heurística `_INFRA_REASON_MARKS` fica restrita ao uso atual de fail-open).
- Correlação PreToolUse+PermissionRequest: **reusar a chave normalizada existente** que as
  duas passagens já compartilham (:1408-1409 e `_resolve_tool_info`, :3198-3214) — não
  inventar ID novo.
- Campos p/ os exemplos do dono: ts, session(8), cwd, tool, comando REDIGIDO (redact()) e
  truncado em 500, tier (se já computado), decisão, source explícito, motivo (redact()
  **antes** de truncar em 800), composto? partes?, paths dentro/fora do projeto, falha de
  leitura de arquivo (classe), resposta LLM fora de padrão (flag + classe do parse), e —
  quando a cadeia rodou — `chain: {entries, dropped}` BRUTOS da `_ChainTrail` (sem o corte de
  190 do `summary()`; teto de exibição é problema do CLI, não do arquivo de auditoria).
  Latência/erro por backend saem DELES; sem campos soltos duplicados.
- GC do store: expiração de `pending` órfão pela via existente. Critério é **idade pura**:
  `pending` com idade > 2×`REMOTE_TIMEOUT` (400s) sofre CAS pending→expired (mesma chamada
  `_remote_ask_expire` que o `finally` do fluxo remoto já usa em :7730-7732) e entra na fila
  do sweep. A entry do store (:6244-6252) NÃO tem campo de sessão/PID — "sessão viva" não é
  verificável; a janela teórica 400-420s (dono vivo até o timeout de hook) é benigna: o CAS
  do dono vira no-op e callback tardio já é recusado hoje. `unsent`/settled seguem a tumba
  de 25h como hoje.

## 4. Desenho proposto (mínimo)

- **Log de auditoria**: `~/.claude/gatekeeper-suite/decisions/DECISIONS-YYYY-MM-DD.jsonl`
  (1 linha JSON por decisão de permissão, campos acima; escrita append best-effort, NUNCA
  bloqueia a decisão; 0o600 — limitação no Windows declarada, sem mitigação extra; redact()
  sempre antes de qualquer truncamento, inclusive **defensivamente** nos labels/whys de
  `chain` na serialização — hoje são literais fixos, o redact protege call site futuro).
- **Retenção**: na primeira escrita do dia, apagar arquivos > 7 dias (mecanismo próprio e
  mais simples que `rotate_log`, que rotaciona por tamanho — não reusar literal).
- **Debug gate (DECIDIDO PELO DONO 2026-08-18)**: **gravação sempre-on** (append
  best-effort por decisão — auditoria retroativa garantida); `GATEKEEPER_TRACE` (:8492-8495)
  gateia só a **exibição** via `suite_cli.py decisions [--date YYYY-MM-DD] [--tail N]`
  (TRACE off → CLI avisa como ligar). NÃO criar `GATEKEEPER_DEBUG` novo. `--date` validado
  com `re.fullmatch(r"\d{4}-\d{2}-\d{2}")` antes de montar path (anti-traversal; fullmatch,
  não `$` — `$` aceita `\n` final).
- **GC do store**: `pending` com idade > 2×`REMOTE_TIMEOUT` → CAS pending→expired → sweep
  existente limpa teclado e leva ao settled → tumba de 25h remove. Nenhuma remoção
  incondicional; nenhuma janela nova; teto `ASK_STORE_CAP` continua só para settled. Log
  quando expirar em massa.

## 5. Guardas

- decisão allow/ask/deny/fail-open → 1 linha JSONL com `source` correto vindo do call site
  (teste por fonte).
- PreToolUse+PermissionRequest do mesmo call → correlacionados (não 2 registros soltos).
- retenção: arquivo de 8 dias some na próxima escrita.
- gravação sempre-on: decisão com TRACE off → linha gravada; `decisions` com TRACE off →
  aviso de como ligar; TRACE on → lê.
- redact() antes do truncamento: comando com segredo na cauda (posição >500) não vaza metade.
- `decisions --date '../../X'` → rejeitado.
- GC: store com `pending` órfãos velhos → viram `expired` e entram na fila do sweep;
  `pending` recente e `expired` aguardando sweep ficam intactos; nada some sem passar pelo
  ciclo CAS→sweep→settled→tumba.
- allow por fast-path → linha com `tier: null` (sem recomputar AST).
- decisão por cache/pré-filtro → linha sem `chain`, com `source` que explica o caminho.

## 6. Rito

ExitPlanMode; painel 3 (segurança: conteúdo do log); suíte+harness; `install.py`; commit.

## 7. Registro de Execução

- 2026-08-18: Painel v1: simplicidade APROVADO-COM-RESSALVAS, segurança
  APROVADO-COM-RESSALVAS, factual REPROVADO. Plano corrigido: escopo restrito a decisões de
  permissão (sem "ponto único"), tier só quando já computado, chain opcional com
  entries/dropped brutos, source explícito por call site, reuso de GATEKEEPER_TRACE, redact
  antes de truncar (comando 500/motivo 800), validação de `--date`, GC via CAS
  pending→expired + sweep (janela anti-reenvio, não tumba).
- 2026-08-18: Painel v2 sobre o plano corrigido: **consenso** — factual, simplicidade e
  segurança APROVADO-COM-RESSALVAS. Ressalvas incorporadas: critério de GC por idade pura
  (entry não tem sessão/PID; janela 400-420s benigna), reformulação do tier (não-repropagação,
  :5220), nota smart review no global da chain (:3656), reuso da chave de correlação
  (:1408-1409/:3198-3214), `re.fullmatch` no `--date`, redact defensivo na chain, corte do
  read-only Windows, citação do `config-audit.jsonl` como padrão inadequado, analogia do
  rotate_log corrigida, linhas do redact atualizadas (:990/:1159). Aberto para o dono:
  gate na gravação vs só na exibição.
- 2026-08-19: **Implementado e em produção.** Etapa 0 revalidada: 65 entradas na store viva
  (33 `pending` órfãos, idade 119–572h); nenhum log de decisão preexistente;
  `record_decision` com call site único (:8515) confirmado como insuficiente — auditoria é
  módulo próprio. Entregue: seção "Auditoria diária de decisões de permissão" em
  gatekeeper.py (`_audit_decision`, retenção de 7 dias na primeira escrita do dia, 0o600 +
  dir 0o700 com limitação Windows declarada), `source` explícito por call site via
  `_set_audit_source` (prefiltro, edicao-segura, edicao-projeto, smart-review, backend:X,
  fail-open, headless, exaustao, cache, erro-geral, nativa, conteudo, autonomo, remoto),
  `tier` só quando já computado no funil, `chain` bruta via
  `globals()["_GATEKEEPER_LAST_CHAIN"]` (query_llm e sr_trail) com redact defensivo,
  correlação pela `make_cache_key` existente; CLI `suite_cli.py decisions [--date] [--tail]`
  com gravação sempre-on e exibição gateada por `GATEKEEPER_TRACE`, `--date` via
  `re.fullmatch`; GC de `pending` órfão (idade > 2×REMOTE_TIMEOUT) dentro de
  `_remote_ask_prune` sob o lease (FileLease não é reentrante — chamar
  `_remote_ask_expire` dali auto-bloquearia; single-writer sob lease = o CAS), sem
  `message_id` → `unrecoverable` (mesmo desfecho do `_remote_ask_expire`). Painel 3
  (segurança do conteúdo do log): APROVADO-COM-RESSALVAS; as 3 ressalvas incorporadas
  (redact no `cwd`, `fullmatch` no nome de retenção, `makedirs mode=0o700`). Verificação:
  suíte 1506 passed (+16 novos em tests/test_decision_audit.py), harness 783 OK,
  sonda ponta-a-ponta gravou linha real, `install.py` atualizou a cópia viva e o GC
  esvaziou os 33 `pending` órfãos da store de produção (→ `expired`, fila do sweep).

## 8. Conflitos

- P03 toca a store (estados) — coordenar nomes de estado na poda.
- P07/P08 documentam o **reuso de `GATEKEEPER_TRACE`** (não env novo) e o comando `decisions`.
