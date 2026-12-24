# GATE-20261223-17 — Funcionalidades novas com mods

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 11. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Descobrir funcionalidades com mods que agreguem valor, incluindo algo disruptivo.

## Causa

Análise feita em 23/12. Escolhidas pelo dono: motivo + faixa e colisão entre sessões.

## Mudança

- **Motivo acima da permissão** (`Ask`): mostra por que o Gatekeeper perguntou.
- **Faixa** (`AbovePrompt`): pendências, uso e modo.
- **Colisão:** duas sessões editam o mesmo arquivo; aviso no terminal e no Telegram.

## Testes

- Sem motivo, nada aparece; faixa atualiza ao decidir; mesma edição na própria sessão não avisa; worktrees diferentes não colidem.

## Risco

Ruído. Um aviso por arquivo e par de sessões.

## Aceite

- [ ] As três escolhidas funcionam; análise das demais no ticket.

## Ideias analisadas e não escolhidas

| Ideia | Problema que resolve | Esforço |
|---|---|---|
| Contrato da tarefa: pedido vira escopo visível e editável, usado pelo guardião | Bloqueio de ações implícitas | Alto |
| Presença: teclas recentes seguram o aviso remoto | Aviso no celular com o dono no terminal | Médio; sinal a validar |
| Raio de impacto antes de apagar | Aprovar `rm -r` sem ver o alcance | Médio |
| Play com sessão ocupada | Corrigir o rumo sem esperar o turno | Baixo; entra no ticket 05 |
| Fila de decisões de todas as sessões no painel | Alternar entre janelas | Médio a alto |

## Execução

- Baseline vermelha: `tests/test_file_collision_r12.py` não coletava (módulo ausente).
- **Colisão** ficou no gancho `PostToolUse` que já roda em segundo plano, e não no mod: tem o canal do Telegram e não depende da API. No terminal, quem mostra é a faixa: a saída de gancho assíncrono vai para o modelo, não para o dono (achado da revisão). Só avisa depois da edição; não bloqueia.
- **Motivo**: vem do card de permissão aberto com a mesma ferramenta e a mesma entrada. Sem card (pedido só no terminal), o próprio Claude Code já mostra o motivo do gancho; repetir seria ruído.
- **Faixa**: some sem a API, durante uma pesquisa do Claude Code e com `/gatekeeper faixa`.
- Commit: `a0ea47d`.
- Gate ao vivo: pendente. Falta ver a faixa, o motivo e o aviso de colisão num terminal de verdade.
