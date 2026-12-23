# GATE-20261223-13 — Configuração para ligar e desligar o governor

**Estado:** aberto. **Fase:** 4. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
