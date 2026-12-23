# GATE-20261223-08 — Sessão parada pede decisão pelo Gatekeeper

**Estado:** aberto. **Fase:** 5. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Se a sessão parar por precisar de decisão, enviar opções de continuar/parar e campo livre (só na Mini App).

## Causa

- **Provado:** nada publica card quando o turno termina com pergunta em prosa; `verify` a ignora de propósito. O watchdog só avisa após 25 min, com manifesto aberto e sem botões.
- O Stop tem timeout de 30 s: não pode esperar a resposta.

## Mudança

- O Stop classifica (`waiting_user`, `BLOCKED`, pergunta no fim), publica o card `session_stopped`, grava `needs_user` e termina.
- Chat: Continuar, Parar, Abrir. Texto livre só na Mini App.
- Resposta tratada em `routes.py:_validate_answer` e `config_trigger._handle`, com `session_inbox.post` no clique e consumo único. Responder no terminal fecha o card.
- No autônomo, decisão reversível vira "decida e siga".

## Testes

- Pergunta em prosa gera um card; clique duplo entrega uma vez; Parar não reabre; "posso considerar concluída?" não gera card se o manifesto fechou.

## Risco

Falso positivo na detecção de pergunta. Depende do ticket 19: a resposta chega pelo mod.

## Aceite

- [ ] Card com Continuar/Parar; texto livre na Mini App retoma a sessão.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
