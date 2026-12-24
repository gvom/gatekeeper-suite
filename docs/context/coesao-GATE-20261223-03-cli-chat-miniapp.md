# GATE-20261223-03 — Coesão entre CLI, chat e Mini App

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 12. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Verificar se as funcionalidades continuam coesas entre CLI, chat e Mini App; implementar ou corrigir o que faltar.

## Causa

- **Provado:** pausar/retomar sessão só existe na Mini App (`routes.py:430-431`). Com o túnel fora, não há outra via para retomar.
- **Provado:** `/status` do chat mostra uma sessão por manifesto; a Mini App usa processos vivos (ticket 15).
- **Provado:** `gk live on|off` apaga as escolhas por sessão (`gatekeeper.py:10351-10355`); era intencional.
- **Provado:** modo só muda pelo bot quando há pedido aberto; não há `sessions` nem `link` no CLI.

## Mudança

- Pausar/retomar no CLI e no bot; `/mode`; `gk live on --aqui`; `sessions` e `link` no CLI.
- Mutações pelo CLI só pelo dono (ticket 06, proteção de estado).
- `suite_core/surface_matrix.py`: função x superfície, com motivo para cada ausência.
- Ficam fora do celular, de propósito: doctor, secrets, rollback, broker, desligar a suíte e chaves críticas.

## Testes

- `tests/test_surface_parity.py` falha se surgir rota ou comando fora da matriz.

## Risco

Médio: mais comandos de mutação expostos.

## Aceite

- [x] Matriz sem lacuna que não tenha motivo escrito.

## Execução

- CLI: `sessions list|pause|resume|mode|live` e `link list|add|remove|invite|accept|roles`. Bot: `/sessions` e `/mode`. Terminal: `gk live on|off --aqui`.
- As três superfícies usam os mesmos handlers (`suite_core/session_commands.py`). Mutação só pelo dono: chamada por ferramenta cai em `guard_state`.
- `tests/surface_matrix.py` lista cada função e onde ela existe, com motivo escrito nas lacunas; `tests/test_surface_parity_r12.py` falha se surgir comando ou rota fora da lista.
- Baseline vermelha: não registrada.
- Suíte completa após a última mudança: 3131 passaram, 1 falhou (`test_the_real_transcript_yields_human_messages`, falha anterior à rodada); autoteste 857 OK; Node 101 OK.
- Gate ao vivo: pendente (botões do bot no Telegram).
