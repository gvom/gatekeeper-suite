# GATE-20261223-14 — Implementação dada como completa sem estar

**Estado:** aberto. **Fase:** 5. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Implementações são dadas como completas sem todo o plano feito e sem verificação. Marcar a sessão como concluída na home só quando for verdade; Continuar só se parada e não concluída; parada não mostra Pausar.

## Causa

Provado no código:
- sem manifesto, `stop_verifier.run` sai em silêncio; manifesto só nasce no `ExitPlanMode`;
- `bootstrap()` grava sempre `planned_tests=()` e `acceptance=()`;
- evidência: basta o caminho existir (`completion_check.collect`); `done` sem evidência não é recusado;
- só bloqueia uma vez (`stop_hook_active`); 5 ciclos ou erro repetido viram `BLOCKED` e o turno termina;
- `notified` passa para o plano seguinte;
- `dashboard` usa `open_runs()`, que exclui o fechado: a conclusão some antes da tela.

Dados: de 22 manifestos, 18 não têm teste.

## Mudança

- `suite_core/session_outcome.py`, gravado no Stop: `completed`, `incomplete`, `needs_user`, `unverified`; invalidado no próximo pedido.
- Manifesto leve no `UserPromptSubmit` com 2+ itens de lista, nunca com plano aprovado ativo (`run_manifest.py:505-534` substituiria as fases). Listas numeradas e checklists do plano também viram itens.
- `done` exige arquivo alterado após a abertura, commit ou comando registrado pelos hooks, e verificação após a última edição. Uma evidência única não serve a várias fases.
- Stop repete enquanto houver progresso, dentro do teto do Claude Code; sem progresso, 2 devoluções e `incomplete`. Item que não é tarefa pode ser justificado.
- Home: Executando → Pausar; Parada → Continuar; Concluída → selo e "Novo pedido"; Pausada → Retomar; sem manifesto → "Parada (não verificada)".

## Testes

- Lista com item faltando devolve; justificado passa; plano ativo não é substituído; evidência repetida recusada; edição depois do teste invalida; segundo plano da sessão avisa a conclusão.

## Risco

Insistir à toa quando a lista é só contexto. Limite de 2 devoluções.

## Aceite

- [ ] Item faltando devolve a sessão; só o concluído ganha selo.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
