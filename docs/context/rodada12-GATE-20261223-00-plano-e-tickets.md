# GATE-20261223-00 — Rodada 12: plano, decisões e tickets

**Estado:** em execução. **Origem:** 26 tópicos relatados pelo dono em 23/12/2026.

Página-mãe dos tickets 01 a 26. Cada ticket traz causa, mudança, testes, aceite e gate.

## Decisões do dono

- Produção pedida por sessão vinculada: sempre aprovada pelo dono, mesmo no Autônomo total.
- Texto dos planos: guardado por 30 dias, local, com segredos mascarados.
- Mods desta rodada: painel lateral, motivo acima da permissão, faixa de pendências/uso, colisão entre sessões.
- Tarefas OmniRoute no Agendador: ocultar, com cópia da definição para desfazer.
- `GATEKEEPER_MINIAPP_SPAWN`: ligar quando o Histórico estiver pronto.
- Pedido com vários itens sem plano: o verificador bloqueia conclusão incompleta, até 2 devoluções sem progresso.
- Padrões aceitos na aprovação: tickets em `docs/context/`; manual em português; Remote Control fora; retomada em janela visível; anexo entre computadores só de texto, até 256 KB.

## Fases

| Fase | Conteúdo | Tickets | Entrega |
|---|---|---|---|
| 0 | Tickets, baseline, sondas | 05 (leitura) | |
| 1 | Classificador com contexto e proteção | 06, 20, 25 | |
| 2 | Mini App e planos voltam a funcionar | 01, 04, 07, 09, 19 | Reinstalação 1 |
| 3 | Avisos verdadeiros e i18n | 11 | |
| 4 | Governor e alcance do bot | 13, 18, 26 | |
| 5 | Conclusão e estado de sessão | 08, 14, 15 | Reinstalação 2 |
| 6 | Terminal e Gatekeeper ao mesmo tempo | 23 | |
| 7 | Tempo real e nova tela Status | 10, 12 | |
| 8 | Revisão de plano no nível do Plannotator | 07 | Reinstalação 3 |
| 9 | Histórico e retomada | 21 | |
| 10 | Sessões que cooperam | 24 | |
| 11 | Painel, mods e compatibilidade | 05, 16, 17 | |
| 12 | Coesão, manual e janelas | 02, 03, 22 | Reinstalação 4 |
| 13 | Verificação final | todos | |

## Regras

- Teste vermelho antes da correção. Um commit por ticket. Sem push de `feat/remote-modes`.
- `~/.claude/hooks/**` não é editado: a mudança entra no repositório e vale depois de reinstalar.
- `gh-pages` só é publicado nos pontos de reinstalação.
- O que não for testado ao vivo fica "pendente de gate", nunca "concluído".

## Baseline de 23/12/2026 (HEAD `90b0820`)

| Suíte | Comando | Resultado |
|---|---|---|
| Autoteste do gatekeeper | `python gatekeeper/test_gatekeeper.py` | 857 OK, 0 falhas |
| npm | `npm test` | 28 OK, 0 falhas |
| Governor | `python -m unittest discover -t . -s governor/tests -p "test_*.py"` | 370 testes, 4 falhas |
| pytest | `python -m pytest tests governor/tests -q` | 2686 OK, 6 falhas, 7 pulados |

`python -m pytest` sem pastas não serve de baseline: ele coleta `gatekeeper/test_gatekeeper.py`, que tem
runner próprio, e a captura do pytest quebra.

### Falhas já existentes

As mesmas 6 contadas em 22/12. As quatro do governor também falham no `unittest`.

- `tests/test_miniapp_api_server.py::RelayPipelineTests::test_corpo_grande_e_413`
- `tests/test_plan_review_transcript.py::RealTranscriptTests::test_the_real_transcript_yields_human_messages`
- `governor/tests/test_config_ui.py::NavigationTests::test_essentials_view_lists_only_curated_editable_keys`
- `governor/tests/test_config_ui.py::EditTests::test_a_read_only_key_offers_no_value_buttons`
- `governor/tests/test_monitor.py::TestWatchdogDeInatividade::test_envio_falhado_devolve_o_direito_de_tentar`
- `governor/tests/test_monitor.py::TestWatchdogDeInatividade::test_sessao_parada_recebe_um_aviso_rotulo`

## Sonda ao vivo

Precisa do dono, em sessão isolada, sem tocar na instalação. Resultado registrado nos tickets 07, 14 e 23.

1. Allow em `ExitPlanMode`, por `PreToolUse` e por `PermissionRequest`, inicia a execução? Em que modo?
2. O diálogo fica aberto enquanto o `PermissionRequest` espera? E se o terminal responder primeiro?
3. Timeout de 96 h é aceito?
4. `PostToolUse` traz exit code?
