# GATE-20261223-14 — Implementação dada como completa sem estar

**Estado:** implementado; correção de 24/12 pendente de gate. **Fase:** 5. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- Baseline vermelha: 11 testes de `tests/test_conclusao_r12.py`.
- Pedido com 2 a 40 itens de lista abre um controle no `UserPromptSubmit`, e o agente recebe os ids. Plano aprovado em andamento nunca é substituído.
- `done` só vale com prova conferida no transcript: arquivo editado, commit, comando ou chamada externa depois da abertura. Pedido de análise também aceita arquivo lido. A CLI recusa `done` sem `--evidence` e `skipped` sem `--reason`.
- **Desvio do desenho:** a prova vem do transcript, não de um registro novo dos hooks. Ele já guarda tudo, inclusive o dos subagentes, e uma segunda cópia poderia divergir. Transcript ilegível: a checagem é pulada e o veredito avisa.
- Código alterado depois da última verificação devolve a sessão.
- Progresso = fase registrada, edição, commit, chamada externa ou verificação. Com progresso, volta sem limite próprio; sem progresso, 2 devoluções.
- Fase de plano dispensada não gera "Concluída": o plano fica incompleto, com a lista do que faltou.
- Conclusão de um pedido não vale para o seguinte.
- Plano sem cabeçalho de fase: o checklist aberto ou a única lista numerada viram itens.
- Subagente vivo é reconhecido pela escrita do transcript dele; antes, depois de 30 min o Stop cobrava com ele rodando.
- Gate ao vivo: pendente.
- Revisão independente: 11 achados, todos corrigidos. Os mais graves: o próprio comando de registro provava a fase; `cat pytest.ini` contava como teste; o Stop lia acento errado no Windows; lista já entregue ao dono voltava a cobrar em pedidos sobre outro assunto.
- `suite_core/work_checks.py` decide pelo programa de cada trecho e pela saída, não pelo texto do comando. Teste em segundo plano só conta quando o Claude Code avisa que terminou bem.
- Dispensar todos os itens de uma lista não gera "Concluída".
- Limite conhecido: código gravado por um script (sem redirecionamento, `sed -i`, `tee`, `cp`) não é visto como edição. Leitura de um transcript de 18 MB leva cerca de 2 s.
- Conferência final (`31ba099`): um hash só prova a fase se o commit foi criado nesta execução; antes, qualquer sequência hexadecimal servia.
- Achado depois da reinstalação: a análise do guardião roda um `claude -p`, e no modo hardened os ganchos valem também ali. O prompt dela tem listas, então o controle de itens as abria e o Stop a devolvia; a resposta passava a falar de fases e virava negativa sem sentido. O aviso de `AskUserQuestion` do SessionStart também entrava. Os três ganchos agora ignoram a análise interna e `claude -p`.
- O processo da revisão de planos também se marca (`GATEKEEPER_REVIEW_CHILD`); as travas continuam valendo nele.
- Gate ao vivo, 24/12: pedido com três itens numa linha só (`1. … 2. … 3. …`), como sai do teclado do celular, não abria o controle, e a sessão parou sem o terceiro. `request_items` agora reconhece a numeração corrida que começa em 1.
