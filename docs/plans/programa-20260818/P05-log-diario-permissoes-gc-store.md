# P05 — Log diário de permissões para auditoria + GC do store (tópicos 10, 5.2)

## 1. Contexto

**Tópico 10 (dono):** log de permissões pedidas, separado POR DIA, com detalhes para auditar
depois se o pedido foi correto ou se algum mecanismo precisa de ajuste. Exemplos do que quer
enxergar: pediu por comando composto que era seguro; não reconheceu path do projeto; falha de
LLM; LLM fora do padrão; falha de leitura de script/arquivo. Retenção: **7 dias**. Exibição
condicionada a **modo debug habilitado**.

**Tópico 5.2 (dono, relato):** `gatekeeper_remote_asks.json` acumula centenas de entradas
antigas "pending" de sessões passadas — ignoradas por idade (corte 900s), mas sem limpeza.

Fatos ancorados: existe tumba de ~25h no store (gatekeeper/gatekeeper.py:6026 — "as tumbas de
25h expiram"); varredura `_remote_ask_sweep` com ASK_SWEEP_MAX_ATTEMPTS=5 (:6251). Confirmar na
execução se a poda REMOVE entradas ou só as marca (o relato do dono diz que acumulam —
possível poda que nunca deleta `pending` órfão de sessão morta). Telemetria por decisão:
telemetry.jsonl grava eventos, mas não é log de auditoria por permissão. `GATEKEEPER_DEBUG`
como env não foi encontrado — definir o mecanismo de debug na execução (env novo ou reuso).

## 2. Etapa 0 — Revalidação

1. `python -c` lendo `~/.claude/gatekeeper_remote_asks.json`: contar entradas por estado e
   idade — o acúmulo ainda existe?
2. Conferir se já existe QUALQUER log estruturado por decisão (rg "decision_log|audit" em
   gatekeeper.py/suite_core) — não duplicar.

## 3. Investigação

- Ponto único por onde TODA decisão de permissão passa (retorno do hook) — onde pendurar o
  registro sem duplicar por evento (PreToolUse + PermissionRequest do mesmo tool call: 1
  registro com os 2 eventos, correlacionados por cache_key/nonce).
- Campos necessários p/ os exemplos do dono: ts, session(8), cwd, tool, comando REDIGIDO
  (redact()), tier, decisão, fonte da decisão (whitelist/deterministico/backend X/conteudo/
  fail-open/nativa/remoto), motivo completo, latência por backend, erros de backend
  (classe), composto? partes?, paths detectados dentro/fora do projeto, falha de leitura de
  arquivo (classe), resposta LLM fora de padrão (flag + classe do parse).
- GC do store: por que `pending` antigo sobrevive à tumba de 25h (escopo? só `asks` com
  message_id? entradas `unsent`?).

## 4. Desenho proposto (mínimo)

- **Log de auditoria**: `~/.claude/gatekeeper-suite/decisions/DECISIONS-YYYY-MM-DD.jsonl`
  (1 linha JSON por decisão, campos acima; escrita append best-effort, NUNCA bloqueia a
  decisão; 0o600; comando redigido com redact()).
- **Retenção**: na primeira escrita do dia, apagar arquivos > 7 dias (mesmo padrão do
  rotate_log).
- **Debug gate**: gravação sempre? NÃO — o dono pediu atrás de debug. Env
  `GATEKEEPER_DEBUG=true` (registrar em config_registry/.env.example/docs) liga a GRAVAÇÃO;
  leitura via `suite_cli.py decisions [--date YYYY-MM-DD] [--tail N]` que também exige o
  debug ligado (ou avisa como ligar).
- **GC do store**: poda ativa na varredura — entrada terminal (`cleaned/expired/answered`)
  além da tumba de 25h é REMOVIDA; `pending` órfão (> tumba, sem sessão viva) idem; teto de
  tamanho do arquivo com log quando podar em massa.

## 5. Guardas

- decisão allow/ask/deny/fail-open → 1 linha JSONL com fonte correta (teste por fonte).
- PreToolUse+PermissionRequest do mesmo call → correlacionados (não 2 registros soltos).
- retenção: arquivo de 8 dias some na próxima escrita.
- debug off → nada gravado, CLI avisa; debug on → grava e lê.
- GC: store com 200 entradas velhas → poda remove; entradas novas intactas.
- redact(): nenhum token/segredo no JSONL (teste com comando contendo segredo).

## 6. Rito

ExitPlanMode; painel 3 (segurança: conteúdo do log); suíte+harness; `install.py`; commit.

## 7. Registro de Execução

(vazio)

## 8. Conflitos

- P03 toca a store (estados) — coordenar nomes de estado na poda.
- P07/P08 documentam o env novo `GATEKEEPER_DEBUG` e o comando `decisions`.
