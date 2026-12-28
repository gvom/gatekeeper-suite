# GATE-20261223-23 — Responder no terminal ou no Gatekeeper, ao mesmo tempo

**Estado:** implementado, desligado por padrão; provado ao vivo em 24/12 nos dois sentidos; limite de 96 h pendente de gate. **Fase:** 6. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Exibir interações no terminal e no Gatekeeper ao mesmo tempo; responder em qualquer lugar resolve em todos, sem expiração.

## Causa

- A espera acontece no `PreToolUse`, antes de o diálogo existir; por isso há prazo.
- **Medido na 2.1.280** ([GATE-20260923-01](permissoes-remotas-GATE-20260923-01-askuserquestion-280-e-cobertura.md)): o diálogo aparece enquanto o hook `PermissionRequest` roda, e a decisão dele o fecha. Permissão e pergunta.
- **Documentado, não testado:** plano.
- **Não verificado:** o que acontece com o hook se o terminal responder primeiro; teto de timeout.

## Mudança

- `PreToolUse` não espera; `PermissionRequest` espera até 96 h (`install.py:643-647`), só a espera humana. Vencer nunca vira allow; hash e sessão revalidados no clique.
- O mod encerra o card quando o terminal responde primeiro. Card órfão fecha com a sessão.
- Flag `GATEKEEPER_DUAL_SURFACE`, só no modo híbrido: no legado, a espera seguraria o lease do Telegram.
- Ordem: perguntas, permissões, planos. Autônomo não muda.

## Testes

- Remoto primeiro, terminal primeiro, clique duplo, hook morto, card órfão, hash diferente, plano de subagente.

## Risco

Alto: caminho de aprovação. Flag desligada até o gate.

## Aceite

- [ ] Pergunta, permissão e plano: responder em um lugar resolve no outro, nos dois sentidos. Tipo que falhar na sonda fica "parcial".

## Execução

- Baseline vermelha: sem o módulo, o `PreToolUse` segura a chamada até o prazo e só depois abre o diálogo. `tests/test_terminal_e_gatekeeper_r12.py` cobre os dois sentidos para permissão, pergunta e plano.
- `suite_core/dual_surface.py`: liga por `GATEKEEPER_DUAL_SURFACE` + híbrido. `PreToolUse` devolve a pergunta; `PermissionRequest` espera até 96 h.
- **Terminal primeiro:** o Claude Code mata o hook que esperava (já medido, ver `_remote_ask_legacy`). O monitor vê o processo morto e encerra card, botões e interação em até ~1 s. Se o hook não for morto, ele acha o resultado da chamada no transcript e sai.
- **Diferença do plano:** quem encerra o card é o monitor, não o mod. Funciona também sem o mod carregado.
- O limite longo vale só para `PermissionRequest`, e só com a chave ligada. A espera do LLM não muda.
- `claude -p` não tem diálogo: continua no fluxo anterior. Plano de subagente também.
- A ajuda de `GATEKEEPER_REMOTE_MODE` dizia que o híbrido já abria os dois lugares; não abria. Corrigida.
- Testes: a coleta do pytest importava `gatekeeper.py` com a pasta real. `tests/conftest.py` agora isola desde a importação.
- Gate ao vivo: pendente. Ligar a chave, abrir sessão nova e conferir: permissão, pergunta e plano, respondendo primeiro no celular e depois primeiro no terminal; se o plano aprovado no celular começa a executar; se o limite de 96 h é aceito.
- Revisão de segurança: bloqueou a primeira versão. Uma resposta dada no celular era reaproveitada pela próxima pergunta ou comando igual, sem perguntar. Agora cada espera é um pedido próprio, e nada é herdado. Corrigidos também: interação presa no manifesto, limpeza dependente só do monitor, clique em plano já trocado, plano sem o hook novo instalado.
- Limite conhecido: ao tocar em Auto revisar, um plano que o painel corrigiu é executado na versão corrigida, enquanto o diálogo mostrava a anterior. Só acontece com autoridade dada pelo modo autônomo.
- **Gate ao vivo, 24/12:** pergunta, permissão e plano respondidos no celular fecham no terminal; o plano aprovado na Mini App começou a executar sozinho. Pergunta respondida no terminal fechou no celular.
- **Defeito achado no gate:** uma pergunta sem resposta por 7 min foi bloqueada (`timed out; blocking because onFailure is "block"`). Ligar a chave só atualiza o limite no `settings.json`; a política gerenciada ficou com os 437 s da instalação, e o hook esperava além disso. Agora `dual_surface.wait_s()` lê o limite instalado e sai 60 s antes, com o diálogo ainda aberto, e a gravação da chave avisa que é preciso reinstalar. Testes: `LimiteInstaladoTests`.

## Correção de 2026-12-27: o aviso chegava tarde demais

- **Sintoma:** no Manual, a permissão aparecia só no terminal.
- **Causa:** com o diálogo já aberto, o `PermissionRequest` refazia a análise inteira antes de avisar o celular. Medido: diálogo às 12:12:38, segunda análise de conteúdo até 12:16:19, resposta no terminal antes disso.
- **Correção:** o `PreToolUse` guarda o motivo apurado num registro assinado, válido uma vez e por 60 s, e o `PermissionRequest` o usa. Sem registro, a leitura de conteúdo com o diálogo aberto tem limite de 20 s.
- **Testes:** `AnaliseUmaVezTests` em `tests/test_terminal_e_gatekeeper_r12.py`. Gate ao vivo pendente.
