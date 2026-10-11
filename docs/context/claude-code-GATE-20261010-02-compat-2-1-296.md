# GATE-20261010-02 — Claude Code 2.1.280 → 2.1.296: o que mudou, o que quebrou, o que foi corrigido

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 9.
**Filhos:** [GATE-03](claude-code-GATE-20261010-03-sondagens-rodada-10.md), com as sondagens, e as
fases 1–8 da Rodada 10, que usam as novidades.

**Base anterior do gatekeeper:** 2.1.280 (GATE-20260923-01). **Instalada e mais recente:** 2.1.296.
O intervalo cobre 15 releases, de 2.1.281 a 2.1.296.

## Novidades relevantes

- **Claude Mods (2.1.287).** São plugins com um módulo JS/TS que roda **dentro** do processo, com
  `on(evento, ($, e, next) => …)`. Os eventos e a API usados aqui:
  - `session.*`, `turn.*`, `tool.call`, `tool.check`, `prompt.submit`;
  - `$.prompt.submit`, `$.session.send`, `$.tool.register`, `$.store`, `$.http.fetch`.
  - O modo de agente (2.1.289) traz os status `idle` e `waiting`.
  - Docs: `code.claude.com/docs/en/plugins/mods/*`.
- **`onFailure: "block"` (2.1.295)** em hooks `command` e `http`: fail-closed nativo.
- **Elicitation no novo schema e em modo URL (2.1.281/2.1.287).** O evento passa a ter campos planos
  e ganha a Notification `elicitation_url_dialog`.
- **Auto mode como modo inicial padrão (2.1.283–2.1.285)** quando não existe
  `permissions.defaultMode`. Com isso o `PermissionRequest` dispara bem menos.
- **Fragmento managed ilegível para todas as sessões (2.1.285).**
- **`claude agents --json`** e o registro `<config>/sessions/<pid>.json`: informam sessões
  interativas, `status busy|idle` e `pid`.
- **Outras:** `claude --bg`, `claude respawn` e `claude attach`. A 2.1.296 também passou a registrar
  no `--debug` a duração de cada hook.

## Quebras e o que foi feito

| Quebra | Efeito no gatekeeper | Correção |
|---|---|---|
| Elicitation com campos planos | Formulário com campos virava Aceitar vazio; modo URL ia ao Telegram sem a URL | `_elicitation_fields` lê o formato plano e também o antigo. Formulário com `requested_schema` fica no terminal. Modo URL mostra o link e o botão "Já concluí no navegador"; sem link `https://`, fica no terminal. O id da interação usa `mcp_server_name` e `elicitation_id`. |
| Notification `elicitation_url_dialog` | O aviso de terminal esperando não disparava | Entrou no matcher em `install.py`. |
| `claude -p --allowedTools ""` | Só pré-aprova; o fallback headless podia usar ferramentas, inclusive MCP (medido) | `--tools "" --strict-mcp-config --mcp-config {vazio} --permission-mode dontAsk`. A sondagem 0.6 mediu `NOTOOLS`. |
| Fragmento managed corrompido derruba todas as sessões | Uma gravação ruim pararia o Claude Code | `validate_fragment` confere a forma antes do `replace`. A escrita já era atômica. |
| Falha do hook deixava a ferramenta passar | Guardião travado ou fora do prazo significava fail-open | `onFailure: "block"` nos hooks de PreToolUse e PermissionRequest do fragmento **hardened**, aplicado só com Claude Code ≥ 2.1.295, conferido por `claude --version`. |
| Texto do limite semanal com data | `reset_at()` devolvia `None` | Fase 1 ([GATE-04](governor-GATE-20261010-04-retomada-so-com-limite-mudado.md)). |

**Recuperação com `onFailure: block`.** Se o hook quebrar (Python ausente, script corrompido), toda
ferramenta que passa por PreToolUse ou PermissionRequest é bloqueada. A saída é rodar
`python install.py --security-mode standard` como administrador, ou remover o fragmento em
`managed-settings.d`.

## Novidades já usadas nesta rodada

- **Registro de sessões do Claude Code:** home só com as sessões abertas e o status
  busy/idle (Fase 3).
- **Mod da suíte (`gatekeeper-session`):** `$.prompt.submit` no play (Fase 6), mais `$.tool.register`,
  `$.session.send` e `$.http.fetch` no link (Fase 8).

## Propostas (não implementadas)

1. **`tool.check` no mod da suíte.** Um mod do usuário pode aprovar por cima do `ask` do
   gatekeeper; managed só garante o **bloqueio**. Um mod da suíte em `prependPlugins` com
   `tool.check` teria a última palavra. Exige que o plugin "conte como da organização" no managed.
2. **`$.session.usage().rateLimits` / `session.measure`** como fonte oficial do governor, no lugar do
   endpoint OAuth não documentado (`/api/oauth/usage`).
3. **`sessionTitle` no SessionStart**, para nomear sessões nos cards do Telegram e da Mini App.
4. **`claude respawn <id>`** na recuperação do governor. Hoje ele só sugere `claude --resume`.
5. **Auto mode padrão.** Avisar no `doctor` que, sem `permissions.defaultMode`, o PermissionRequest
   fica raro e o PreToolUse vira a barreira de fato.
6. **Origem `asUser` de mods no resolvedor.** Um `$.prompt.submit({asUser:true})` de mod de terceiro
   pareceria pedido do dono. O resolvedor filtra por `origin.kind`; vale medir o `kind` real desse
   caso.
7. **Revisão de arquivo grande pelo guardião.** Achado na Fase 7: no piso `open`, Writes grandes de
   código sensível recebem `steer` porque o conteúdo enviado ao LLM é truncado. A revisão poderia
   ser feita por blocos.

## Verificação

**`gatekeeper/test_gatekeeper.py`: 865 OK / 0 FAIL.**

| Caso | Antes → depois |
|---|---|
| headless: `--tools ""` | ausente → presente |
| headless: `--strict-mcp-config` | ausente → presente |
| headless: `dontAsk` | ausente → presente |
| headless: `--allowedTools` | presente → ausente |
| elicitation plana: texto e servidor | não lidos → lidos |
| `requested_schema` com campos | sem campos → com campos |
| schema vazio | — → não conta como campos |
| modo URL | sem URL → URL no texto, botão "navegador", `accept` |
| URL sem https | — → fica no terminal |
| formulário plano | aceito vazio → fica no terminal |

**`tests/test_managed_fragment_r10.py` (5 testes)**
- block só em PreToolUse e PermissionRequest;
- sem flag, o fragmento é igual ao de antes;
- a versão 2.1.294 não recebe block e a 2.1.296 recebe;
- fragmento inválido não substitui o arquivo;
- parse da versão.

`tests/test_installer.py`: o matcher de Notification inclui `elicitation_url_dialog`.

## Revisão final da rodada (correção + segurança, `8574962..f1712f5`)

| Achado | Severidade | Correção |
|---|---|---|
| `;` no pedido do botão "+" vira subcomando do `wt` (abriria outra aba executando outra coisa) | HIGH | O `;` é escapado como `\;` (escape documentado do wt). Pasta com `;` é recusada. Teste. |
| Trocar só o piso criava registro por sessão sem `enabled` e desligava o autônomo legado em silêncio | MEDIUM | `is_enabled` devolve `None` quando o registro não tem `enabled`. Teste. |
| A Mini App mostrava "desligado" para sessão autônoma pelo formato antigo | MEDIUM | `legacy_enabled`/`effective_enabled`, com a mesma assinatura e TTL do hook. |
| O reenvio no PermissionRequest ignorava "decidir no terminal" | MEDIUM | Só reenvia o que **expirou**. Teste RED → verde. |
| `onFailure: block` em pergunta e plano, que esperam o dono por minutos | MEDIUM | Esses hooks (AskUserQuestion, ExitPlanMode, `plan_gate`) ficam sem `block`. Teste. |
| O relay dividia o rate limit anônimo com a Mini App do dono (DoS) | MEDIUM | O relay ganhou bucket próprio. |
| `spawn_seen_dirs.json` gravável pelo agente | LOW | Entrou no `guard_state`. |
| Convite consumido sem lock | LOW | `FileLease` ao consumir. |
| Polls sobrepostos podiam entregar a mesma entrada duas vezes | LOW | O mod grava o nonce consumido antes de entregar. |
| Limite de 8192 contado em code points no Python e em UTF-16 no JS | LOW | O Python passou a contar em UTF-16. |

**Residual (configuração do dono):** o segredo do link remoto, em `links/<id>.json`, fica legível
pelo agente via `Read`. O hook do gatekeeper não intercepta `Read`, e o bloqueio pede uma regra de
deny no `settings.json` do dono: `"Read(~/.claude/gatekeeper-suite/links/**)"`. O impacto fica
restrito ao par daquele link, porque o `link_send` já dá poder equivalente.

**Suítes:**
- `python -m pytest tests/`: 2188 passed.
- `gatekeeper/test_gatekeeper.py`: 867 OK.
- `npm test`: 27 passed.
