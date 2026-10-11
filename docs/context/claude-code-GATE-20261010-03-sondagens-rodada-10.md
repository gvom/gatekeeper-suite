# GATE-20261010-03 — Sondagens da Rodada 10 (Claude Code 2.1.296, Windows)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Fase 0).
**Pai:** [GATE-20261010-02](claude-code-GATE-20261010-02-compat-2-1-296.md).

## 0.1 — Mod da suíte

Mod mínimo em `--plugin-dir`, rodado com `claude -p` no 2.1.296.

- `claude plugin validate`: lista os hooks e as chamadas do mod.
- `session.start`: chega com `e = {cwd, surface, isInteractive}`. `$.session.id()`, `$.session.cwd()` e
  `$.session.version()` funcionam.
- `$.tool.register`: a ferramenta aparece como `mcp__<plugin>__<nome>`, o modelo a chama e o
  `tool.call` devolve `{result}`.
- `turn.start` traz `{text, turnId}`. `turn.complete` traz `{answer, durationMs, isAborted, turnId,
  reason, usage}`.
- `session.end` traz `reason: "other"` no `-p`.
- `crypto.subtle` está disponível, o que permite verificar o HMAC dentro do mod.

**Sem `process.pid`:** o módulo não tem APIs de Node. Também não há `pid` na API de sessão.

**Isso muda o desenho:** a vida e o status da sessão vêm de `claude agents --json` (0.2), não do mod.

**O mod roda também no `claude -p`:** é preciso ignorar `isInteractive: false`, para não registrar o
fallback headless do gatekeeper como sessão.

**Fica para o gate ao vivo** (precisa de sessão interativa):
- `$.prompt.submit` em sessão ociosa. A doc diz que ele espera a sessão ficar ociosa e então inicia
  o turno.
- `$.session.send` entre duas sessões locais.

## 0.2 — `claude agents --json --all`

A saída é uma lista de `{pid, cwd, kind, startedAt, sessionId, name, status|state}`.

- `kind: "interactive"` traz `status: busy|idle` e o `pid` real do processo.
- `kind: "background"` traz `state` (ex.: `blocked`).
- Cobre as sessões interativas abertas em terminal.

Conclusão: esta é a **fonte oficial** de "sessão aberta" e de "executando/ocioso". Não precisa de
heartbeat nem de busca na árvore de processos, então a sondagem 0.5 fica dispensada.

Aparecem também as sessões de observador do claude-mem (cwd em `~/.claude-mem/observer-sessions`).
O filtro é configurável.

## 0.3 — Windows Terminal

`wt.exe` está em `%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe`.

## 0.4 — Texto da mensagem de limite (transcripts reais)

- `You've hit your session limit · resets 4pm (America/Sao_Paulo)`: casa `_LIMIT_TEXT` e
  `_RESET_TEXT`.
- `You've hit your weekly limit · resets Oct 13, 1pm (America/Sao_Paulo)`: casa `_LIMIT_TEXT`, mas
  `_RESET_TEXT` exige um dígito logo depois de `resets`. Com o mês antes do dia, `reset_at()` devolve
  `None` no limite semanal. Corrigido na Fase 1.

## 0.6 — Headless sem ferramentas

| Flags | Ferramentas vistas pelo modelo |
|---|---|
| `--tools ""` | nenhuma nativa, mas **todas as MCP** (Claude Docs, codegraph, context7…) |
| `--tools "" --strict-mcp-config --mcp-config <{"mcpServers":{}}>` | `NOTOOLS` |

Conclusão: o fallback headless passa a usar a segunda combinação, com `--permission-mode dontAsk`.

`onFailure: "block"` é validado na instalação hardened (Fase 9/11).
