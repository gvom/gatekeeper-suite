# GATE-20261223-24 — Sessões vinculadas que cooperam

**Estado:** provado ao vivo em 24/12 na mesma máquina; dois computadores pendentes de gate. **Fase:** 10. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Sessões vinculadas devem saber umas das outras, o que cada uma faz, pedir e aguardar resposta, trocar arquivos e definir papéis, inclusive entre computadores e com produção.

## Causa

- **Provado:** criar o vínculo só grava um arquivo; a sessão não é avisada. Não há pedido com id, estado ou prazo. Só texto, 8192 caracteres.
- **Provado:** link remoto para sessão fechada responde "Entregue" e a entrada expira em 120 s (`session_links.py:255-259`).
- Nem o vínculo local nem o remoto foram provados ao vivo.
- O mod só atua em sessão interativa: `claude -p` fica fora.

## Mudança

- Relay devolve `no_session`.
- `suite_core/link_context.py`: pares, papel, objetivo, estado e pedidos abertos no SessionStart e quando mudar. Texto de par delimitado como não confiável.
- `link_status`, `link_request`, `link_reply`: id, prazo, estados. Resposta abre turno novo; o verificador conhece "aguardando par".
- Papéis: livre (padrão), planejador/executor, frontend/backend, projeto/gatekeeper, local/produção. Dono define; sessões propõem, nunca `produção`. HMAC.
- Arquivos: caminho + sha256 na mesma máquina; branch/commit ou anexo de texto até 256 KB entre máquinas, em rota própria, sem segredo, em quarentena fora do projeto.
- Limites: 6 saltos por pedido, 10 turnos sem o dono. Bloqueio pode ser relatado, nunca delegado.
- **Produção (só em vínculo com o papel `produção`, desde o GATE-20261223-27):** toda mensagem de par marca a sessão. A marca só termina com novo pedido digitado pelo dono, que não seja "continue", e sem pedido do par aberto. Em turno marcado, detector determinístico antes do pré-filtro, do cache e do autônomo gera card; sem resposta, `deny`. `PreToolUse` também para `mcp__.*` e `PowerShell`.
- Guia de instalação e pareamento no segundo computador.

## Testes

- Os cinco cenários do pedido, simulados. Expiração, saltos, id repetido.
- Produção: `link_reply` seguido de deploy, vencimento seguido de deploy, `link_send` seguido de deploy, permissão nativa já concedida para MCP e PowerShell.

## Risco

Alto: texto de par é entrada não confiável.

## Aceite

- [ ] Mesma máquina: pedido, resposta, arquivo e papéis provados. Entre computadores e produção: pendente até haver segundo host.

## Segundo computador

1. Instale a suíte no segundo computador e abra uma sessão interativa: o mod não atua em `claude -p`.
2. Nos dois, deixe a API da Mini App acessível por uma URL pública em `https://`.
3. Na Mini App do primeiro, abra a sessão, escolha vincular e gere o convite. Ele vale 10 minutos e uma vez.
4. Na Mini App do segundo, abra a sessão que vai cooperar e cole o código.
5. Defina os papéis. Em vínculo com produção, o dono aprova cada ação pedida pelo par.
6. Teste com `link_status` e um `link_request` curto. `no_session` significa que a outra sessão está fechada.

Os relógios precisam bater: mensagem com mais de 60 s de diferença é recusada.

## Execução

- Baseline vermelha, Python: 3 erros de coleta (`test_link_cooperation_r12`, `test_production_detector_r12`, `test_production_mark_r12`), módulos inexistentes.
- Mod: o corpo de `links.mjs` foi escrito antes dos testes dele; não há baseline vermelha para essa parte.
- Revisão, com teste vermelho antes: mensagem lida da fila depois do pedido do dono, entrega que falha com pedido aberto e id de sessão inválido (3 falhas em Python, 1 no Node).
- `claude plugin validate`: passou. Recusou duas versões anteriores que os testes no Node não acusavam.
- Depois da última mudança: 694 testes e 381 subtestes em Python (vínculo, inbox, i18n, guard, sessão, Mini App, produção); 84 no Node.
- Ligado: `PreToolUse` (`PowerShell`, `Agent`, `RemoteTrigger`, agendamentos e `mcp__.*`), `SessionStart`, `UserPromptSubmit`, verificador de encerramento, limite de corpo de `/v1/relay/file` e tela de papéis. O gancho de Bash já cobre o Monitor.
- Segurança: três rodadas de revisão. As duas primeiras bloquearam; a terceira passou, com dois achados médios corrigidos depois. Baseline vermelha da segunda rodada: 39 falhas em `tests/test_production_detector_r12.py`.
- Na dúvida, conta: script gravado na mesma linha, tarefa sem arquivo legível, script de outro pacote e pedido agendado também pedem a aprovação do dono.
- Limites: código ofuscado em `python -c` ou `node -e` pode passar; reiniciar a API abre até 60 s para repetir uma mensagem do relay; pedido pela Mini App pode não apagar a marca do turno, e aí pede aprovação a mais.
- Não provado: entrega ao vivo, formato real da origem de mensagem de par no transcript, dois computadores.
- Commit: `d21ffde`.
- Gate ao vivo: pendente.
- Gate ao vivo, 24/12: com o Autônomo total ligado no par, a ação em master esperou a aprovação do dono; sem resposta em 200 s, foi negada. `link_file` recusava qualquer pasta chamada `gatekeeper-suite`, inclusive o repositório; agora recusa só a pasta de instalação.
- **Pedido indevido no Autônomo total, 24/12:** o relatório do próprio subagente chega com origem `peer` e marcava a sessão vinculada como influenciada; scripts locais (`all.sh`, `python`) passaram a pedir a aprovação do dono. O Claude Code põe `handback: true`, `senderTaskId` e `handbackToolUseId` nesse relatório: com os três, ele não marca mais. Mensagem de par continua marcando.
- Limite: subagente aberto num turno marcado que termina depois de um pedido novo do dono não reacende a marca.
- O Claude Code guarda o mod por versão: a correção do `link_file` só chegou às sessões depois de subir `plugin.json` para 1.2.1. Mudou o mod, suba a versão.
