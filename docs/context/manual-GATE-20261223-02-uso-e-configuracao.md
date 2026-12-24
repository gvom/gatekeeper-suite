# GATE-20261223-02 — Manual de utilização e configuração

**Estado:** concluído. **Fase:** 12. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Criar, se não existir, um manual com presets, valores padrão, efeito de cada configuração, uso por objetivo, capacidades e finalidades.

## Causa

- **Provado:** não há manual por objetivo. 67 das 159 chaves não aparecem em README, CONFIGURATION, OPERATIONS, INSTALL ou SECURITY, incluindo quatro essenciais: `GATEKEEPER_UI_LANGUAGE`, `GATEKEEPER_NOTIFY_PLAN_READY`, `GATEKEEPER_LIVE`, `GATEKEEPER_CONTENT_ANALYSIS`.
- **Provado:** `INSTALL.md:115-117` e `OPERATIONS.md:64,88` ainda citam o piso `strict`, removido.
- A ajuda já existe para todas as chaves em `config_help.HELP` e `config_help_en.HELP_EN`.

## Mudança

- `docs/MANUAL.md`, em português: finalidades e limites, primeiros passos, escolha por objetivo, modos, presets e o que cada um grava, chaves essenciais e efeitos, superfícies, planos/perguntas/permissões, sessões vinculadas, "por que bloqueou?", problemas comuns, glossário.
- `docs/CONFIG_REFERENCE.md`, gerado do registry por `scripts/gen_config_reference.py`, com `--check`.
- `CONFIGURATION.md` fica com o conceitual e aponta para a referência.

## Testes

- `tests/test_config_reference.py`: arquivo igual ao gerado; toda chave presente; essenciais citadas no manual; toda variável lida no código está no registry ou em lista de exceções; nenhum preset cita piso removido.

## Risco

Baixo. Escrever só depois das mudanças de comportamento.

## Aceite

- [x] Toda chave tem padrão, valores e efeito; há guia por objetivo e por preset.

## Execução

- `docs/MANUAL.md`: finalidades, guia por objetivo, modos, presets, chaves essenciais e efeitos, "por que bloqueou?" e problemas comuns.
- `docs/CONFIG_REFERENCE.md`: todas as chaves, gerado por `scripts/gen_config_reference.py`; `tests/test_config_reference_r12.py` falha se ficar desatualizado.
- Corrigidos os trechos que citavam padrões antigos em INSTALL, OPERATIONS e CONFIGURATION.
- Baseline vermelha: não registrada.
- Suíte completa após a última mudança: 3131 passaram, 1 falhou (`test_the_real_transcript_yields_human_messages`, falha anterior à rodada); autoteste 857 OK; Node 101 OK.
