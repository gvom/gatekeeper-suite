# GATE-20261014-02 — Autônomo liga/desliga, sem prazo (Rodada 11, Fase 1)

**Pai:** [GATE-20261010-07](autonomo-GATE-20261010-07-estado-por-sessao.md) (estado por sessão).

## Sintoma

O dono ligava o autônomo, mas a decisão seguinte chegava como se ele estivesse desligado. O log
mostra `[REMOTE] Modo autonomo ATIVADO (... expira em ~300 min)` várias vezes por dia para as mesmas
duas sessões.

## Causa

- `AUTONOMOUS_TTL` era de 5h e vencia **em silêncio** em `session_auto.is_enabled`. No caminho por
  sessão não havia nenhuma linha de log.
- Os registros de `gatekeeper_session_auto.json`, gravados às 14:33 e às 18:56 de 13/10, estavam
  vencidos na manhã seguinte.
- Também saía errado o cabeçalho do pedido no Telegram (`_ask_session_line`). Ele lia o `ts` do
  arquivo legado, não o estado por sessão, e mostrava `expira ~0min` com o modo ativo.
- **Bug antigo do arquivo legado:** `_save_session_full` trocava o `session_id` e mantinha o
  bloco `autonomous` da sessão anterior, já que `_load_session` adota arquivos com menos de 4h.
  O arquivo ficava com o id de uma sessão e a assinatura de outra (`[AUTO] assinatura ...
  invalida` em loop no `gatekeeper.log.1`).

## Correção (decisão do dono: liga/desliga)

- `session_auto.is_enabled` / `legacy_enabled` / `effective_enabled` deixam de ter `ttl_s`. O modo
  fica ligado até alguém desligar, pelo botão, por `gk auto off` ou pela Mini App.
- `AUTONOMOUS_TTL` e `GATEKEEPER_AUTONOMOUS_TTL` saem do hook, do registro de config, da ajuda
  (pt/en), do `config_groups` e do `docs/CONFIGURATION.md`.
- Textos: ficam só as variantes sem prazo (`ask_auto_on_noexp`, `ack_auto_on_noexp`). As chaves com
  `{min}` foram removidas.
- O cabeçalho do pedido lê o piso por sessão (`_auto_floor(sid)`).
- `_save_session_full` descarta `autonomous` e `auto_floor` quando o arquivo vinha de outra sessão.
- A Mini App não mostrava prazo; só `routes_sessions._ttl` foi removido.

## Testes (antes → depois)

| Caso | Antes | Depois |
|---|---|---|
| Ligado há muito tempo (`test_sem_prazo_...`) | desligado | ligado |
| Legado com `ts` antigo (`test_legado_sem_prazo`) | desligado | ligado |
| Arquivo de outra sessão regravado | levava o `autonomous` alheio | descartado |
| Cabeçalho do pedido | `expira ~Nmin` | `autonomo: ativo, piso X` |
| Ack do botão A | `expira em ~300 min` | `so nesta sessao <sid>` |

**Suítes:**
- `gatekeeper/test_gatekeeper.py`: 868 OK.
- pytest: 2114 passados. As falhas restantes também aparecem sem a mudança e dependem do ambiente:
  - `test_miniapp_api_server`, `test_broker_server` e um caso de `test_llm_cadeia` precisam de
    servidor em loopback, e o loopback recusa conexões neste ambiente;
  - foram conferidas com `git stash`.

**Risco aceito:** sem prazo, um autônomo esquecido continua ligado. O estado aparece no cabeçalho de
cada pedido no Telegram e no card da Mini App.
