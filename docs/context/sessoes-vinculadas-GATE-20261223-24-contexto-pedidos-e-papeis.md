# GATE-20261223-24 — Sessões vinculadas que cooperam

**Estado:** aberto. **Fase:** 10. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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
- **Produção:** toda mensagem de par marca a sessão. A marca só termina com novo pedido digitado pelo dono, que não seja "continue", e sem pedido do par aberto. Em turno marcado, detector determinístico antes do pré-filtro, do cache e do autônomo gera card; sem resposta, `deny`. `PreToolUse` também para `mcp__.*` e `PowerShell`.
- Guia de instalação e pareamento no segundo computador.

## Testes

- Os cinco cenários do pedido, simulados. Expiração, saltos, id repetido.
- Produção: `link_reply` seguido de deploy, vencimento seguido de deploy, `link_send` seguido de deploy, permissão nativa já concedida para MCP e PowerShell.

## Risco

Alto: texto de par é entrada não confiável.

## Aceite

- [ ] Mesma máquina: pedido, resposta, arquivo e papéis provados. Entre computadores e produção: pendente até haver segundo host.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
