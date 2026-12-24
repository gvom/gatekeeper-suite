# GATE-20261223-08 — Sessão parada pede decisão pelo Gatekeeper

**Estado:** provado ao vivo em 24/12; sessão em segundo plano pendente de gate. **Fase:** 5. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- Baseline vermelha: 8 dos 11 testes iniciais de `tests/test_sessao_parada_r12.py`; 3 em `tests-node/miniapp_shell.test.mjs`.
- `suite_core/stopped_card.py` publica o card, trata o clique do chat (`z:c:`/`z:s:`) e a resposta da Mini App pelo mesmo caminho, uma vez só. O texto chega à sessão pelo inbox assinado.
- Gera card: pergunta que encerra a mensagem do agente, fase esperando o dono, execução bloqueada, e lista ou plano sem progresso após 2 devoluções. Um card aberto por sessão.
- Encerramento de cortesia ("há próximos passos?", "posso considerar concluída?") não gera card.
- No autônomo, a primeira pergunta volta ao agente com "decida e siga"; se ele insistir, o card vai ao dono.
- Responder no terminal fecha o card. Aviso automático do Claude Code não conta como resposta.
- Continuar com a sessão fechada explica a causa e mantém o card.
- Gate ao vivo: pendente.
- Revisão: o card some quando a sessão segue sem a resposta; outro motivo troca o card; falha na entrega mantém o pedido aberto.
- Conferência final (`31ba099`): pergunta de escolha no meio de um plano vira cartão (pedir só licença para seguir continua devolvendo); vale também com opções ou frase curta depois da pergunta; Parar deixa de mostrar "Precisa de você". No autônomo, o agente decide e segue.
- Depois da reinstalação, Continuar falhava. **Causa (provado):** sessão mandada para segundo plano fica no registro com `kind: bg`, e só `interactive` contava como aberta; o pedido era recusado como "sessão fechada". Agora ela conta. Ações deixa de mostrar parada de sessão que já fechou (a retomada fica no Histórico), e cada recusa tem a sua mensagem.
- Voltar leva à tela anterior, também a partir de uma tela que falhou ao abrir; sem caminho, vai ao Início.
- Não provado: a entrega de Continuar numa sessão em segundo plano, ao vivo.
