# GATE-20261010-08 — Live por sessão (Rodada 10, Fase 5)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 5.

## Pedido do dono

O modo live da Mini App deve ter tela própria, uma por sessão, e não mostrar as sessões
misturadas. A tela abre ao tocar numa sessão que esteja com o live ligado. No chat do Telegram, o
funcionamento continua igual.

## Antes

- O live só existia no chat. Cada sessão tinha a própria mensagem editada, mas todas caíam no mesmo
  chat.
- O liga/desliga era um flag **global** em `live/enabled.json`, alterado só pelo `gk live` no
  terminal.
- Esse arquivo ficava dentro de `live/`, e o `_prune_states` apagava tudo que passasse de 24h sem
  regravação, ele incluso.
- A Mini App não tinha tela nem rota de live.

## Agora

### `suite_core/live_mirror.py`

O estado fica em `live_flags.json` = `{default, overrides: {sid: bool}}`, na raiz da suíte. Ali ele
está fora do prune e coberto pelo `guard_state` (GATE-06).

O valor efetivo de cada sessão segue esta ordem:
1. a escolha da sessão (override, gravado pela Mini App);
2. o env `GATEKEEPER_LIVE`;
3. o default do arquivo;
4. o `enabled.json` antigo.

Funções novas: `session_enabled(sid)`, `set_default`, `set_session`.

Decisão registrada: a escolha por sessão vence o env. O dono tem `GATEKEEPER_LIVE=false` no
`settings.json`. Com o env vencendo, o switch da Mini App nunca teria efeito. Agora esse env passa a
valer como o padrão das sessões sem escolha.

### `gatekeeper/gatekeeper.py` e `stop_verifier.py`

- O `_live_push` e o `_live_push_final` consultam a sessão do evento.
- O `gk live on|off` grava o `enabled.json` antigo e chama `set_default`, que limpa as escolhas por
  sessão. Assim ele continua ligando ou desligando **todas** as sessões, inclusive as que abrirem
  depois. É o mesmo comportamento de antes.

### `suite_core/miniapp/routes_sessions.py`

- `GET live/<sid>` devolve `{text, name, cwd, status, ts}` de **uma** sessão. O texto vem do
  `render()` com orçamento de 12k e passa pelo `redact_text`. Sem o redator, a rota devolve 503 e o
  transcript não sai da máquina, a mesma regra do Stop hook.
- Respostas de erro:
  - live desligado: 409;
  - sessão fechada: 404.
- `POST live-toggle/<sid>` com corpo `{enabled: bool}`.

## Verificação

`tests/test_live_por_sessao.py` tem 10 testes. Todos falham com o código antigo.

| Caso | Esperado |
|---|---|
| override de uma sessão | não afeta a outra |
| `gk live on` (default) e sessão aberta depois | espelha (preservado) |
| default | limpa as overrides |
| override e env `false` | override vence |
| flag com mtime de 3 dias e prune rodando | sobrevive |
| `enabled.json` antigo | vira o default |
| rota | devolve só a sessão pedida, com `● Bash(ls)` |
| texto | sai redigido |
| live off | 409 |
| toggle | 200 / 400 / 404 |

Regressão:
- `test_live_mirror`: verde.
- Suítes que usam o Stop hook: 114 passed.
- `gatekeeper/test_gatekeeper.py`: 852 OK.

**Pendente:** o switch "Live" no card e a tela `live` (polling de 3s) entram na passada de UI das
Fases 4–8.
