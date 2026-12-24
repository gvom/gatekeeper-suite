# GATE-20261223-00 — Rodada 12: plano, decisões e tickets

**Estado:** implementado; gate ao vivo pendente. **Origem:** 26 tópicos relatados pelo dono em 23/12/2026.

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

## Gate ao vivo

Fazer depois de reinstalar e abrir sessões novas. Resultado de cada um logo abaixo da tabela.

| # | O que fazer | O que deve acontecer | Tickets |
|---|---|---|---|
| 1 | Abrir a Mini App pelo menu do bot e por um botão antigo do chat | Abre nos dois casos | 04 |
| 2 | Pedir um plano e responder só pelo celular: abrir, editar, Executar | Aparece em Ações, os botões respondem e a implementação começa sem tocar no terminal | 01, 07 |
| 3 | Mandar um pedido pela Mini App a uma sessão parada e a outra trabalhando | Chega nas duas, sem o erro `importKey` | 19, 05 |
| 4 | Hibernar o computador, acordar e olhar a Mini App e o chat | Reconecta sozinha; nenhum aviso de "pausa liberada" | 09, 18 |
| 5 | Pedir correção de um PR e um ticket citado | Commit, push da branch, PR e ticket passam sem confirmação; merge pergunta | 06, 25 |
| 6 | Registrar uma fase com `manifest phase` | Não é negado | 20 |
| 7 | Trabalhar no autônomo por um tempo | Nenhum "terminal esperando" para o que se resolveu sozinho; textos num idioma só | 11 |
| 8 | Desligar e ligar o governor com uma pausa por uso ativa | A pausa some em até 15 s; pausa manual fica | 13 |
| 9 | Desligar o Wi-Fi com um pedido aberto | Vai ao terminal em até 50 s | 26 |
| 10 | Pedido com três itens, deixando um de fora | A sessão é devolvida; o selo de concluída só vem no fim | 14 |
| 11 | Deixar uma sessão terminar com uma pergunta | Cartão com Continuar e Parar; texto livre na Mini App retoma, também numa sessão em segundo plano; Voltar leva a Ações | 08 |
| 12 | Abrir Status e Início com uma sessão viva, sem plano | A sessão aparece e muda na tela em até 5 s | 10, 12, 15 |
| 13 | Ligar `GATEKEEPER_DUAL_SURFACE` e responder permissão, pergunta e plano em cada lado | Responder em um lugar resolve no outro | 23 |
| 14 | Ligar `GATEKEEPER_MINIAPP_SPAWN`, fechar uma sessão no meio e reabrir pelo Histórico | Reabre em janela visível; a concluída não oferece | 21 |
| 15 | Vincular duas sessões e trocar pedido, resposta e arquivo; pedir algo de produção | Funciona; a ação de produção pede aprovação mesmo no Autônomo total | 24 |
| 16 | Digitar `/gatekeeper` num terminal largo e num estreito | Abre em Início, vai a Configurações, minimiza e deixa a faixa | 16, 17 |
| 17 | Editar o mesmo arquivo em duas sessões | Um aviso no terminal e no Telegram | 17 |
| 18 | Usar `/sessions` e `/mode` no bot | Os botões mudam a sessão certa | 03 |
| 19 | Esperar 24 h com as duas tarefas do OmniRoute ocultas (feito em 23/12) | Nenhuma janela de PowerShell | 22 |

### Resultado em 24/12

| # | Resultado | O que ficou de fora |
|---|---|---|
| 1 | Passou pelo menu e pelo botão antigo | |
| 2 | Passou: aberto em Ações, Executar, execução começou sozinha | Editar o plano pelo celular não foi confirmado |
| 3 | Passou na sessão parada | Sessão trabalhando |
| 4 | Passou | |
| 5 | Pendente | Precisa de PR e ticket reais |
| 6 | Passou | |
| 7 | Falhou, foi corrigido e passou na repetição | |
| 8 | Pendente | Precisa de uma pausa por uso ativa |
| 9 | Passou: a pergunta seguiu respondível no terminal | |
| 10 | Falhou, foi corrigido e passou: a sessão foi devolvida e o selo só veio com os três itens | |
| 11 | Passou; Voltar leva a Ações | Sessão em segundo plano |
| 12 | Passou: a sessão aparece ativa no Início | Tempo de atualização não medido |
| 13 | Passou no celular (pergunta, permissão, plano) e no terminal (pergunta) | Limite de 96 h |
| 14 | Passou | |
| 15 | Pedido, resposta e produção passaram; arquivo falhou, foi corrigido e chegou com o mesmo sha256 | Dois computadores |
| 16 | Passou | Terminal estreito não confirmado |
| 17 | Passou: Telegram na hora, faixa do terminal em alguns segundos | |
| 18 | Passou | |
| 19 | Pendente | Termina em 24/12 à noite |

Defeitos achados aqui e corrigidos no mesmo dia: espera além do limite instalado (23), aviso falso depois de responder no terminal (11), lista numa linha só (14), arquivo do repositório recusado no vínculo (24), exemplos do manual sem `--advanced` (02).
