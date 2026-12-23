# GATE-20261223-13 — Configuração para ligar e desligar o governor

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 4. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Adicionar uma configuração que ative/desative o governor.

## Causa

- Só existe `GATEKEEPER_SUITE_DISABLED`, que desliga tudo.
- **Provado:** o monitor também sobe broker, API e túnel; a barreira também aplica a pausa manual por sessão. Matar o daemon quebraria essas partes.

## Mudança

- `GOVERNOR_ENABLED` (default `true`, a quente, editável no celular, com confirmação), lida por `config_registry.effective`.
- Barreira ignora pausa por uso, inclusive dentro do laço; monitor não consulta uso e limpa pausa ativa sem mensagem de reset.
- Leitores de estado tratam desligado como não pausado.
- `gatekeeper-suite governor on|off`, `/config`, Mini App e aviso "Governor desligado" na home.

## Testes

- Desligar com chamada presa solta; pausa do dono fica; broker e API vivos; religar volta a proteger.

## Risco

Sem proteção de cota enquanto desligado.

## Aceite

- [ ] Desligar solta pausa por uso em até 15 s; pausa manual fica.

## Execução

- Baseline vermelha: 3 testes de `LigaDesligaTests` em `governor/tests/test_liga_desliga_r12.py`.
- O valor do `settings.json` vence o do ambiente: barreira e monitor guardam uma cópia do início da sessão, e desligar precisa valer na hora.
- `GovernorState.enforced` é preenchido na leitura e nunca gravado; todo leitor que usa `is_paused()` já vê "não pausado".
- Desligado, a home troca as barras de uso pelo aviso, porque o último número gravado seria velho.
- Pela CLI: `gatekeeper-suite governor on|off`. Uma ferramenta do agente não pode desligar (`guard_state`, Fase 1).
- Testes: `test_liga_desliga_r12.py`, `test_cli_governor_r12.py`, `test_miniapp_routes.py`, `miniapp_shell.test.mjs`.
- Gate ao vivo: pendente.
- Revisão de segurança: a chave só vale no `settings.json` do dono (o ambiente podia ser injetado por um projeto); código embutido (`python -c`) que chama os módulos de estado conta como mudança de estado; o backend headless ignora `state.json` antigo com o governor desligado.
