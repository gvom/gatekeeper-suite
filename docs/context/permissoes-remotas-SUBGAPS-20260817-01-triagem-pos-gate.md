# SUB-GAPs da Etapa B — triagem pós-gate (GATE-20260814-02)

Filhos de [ETAPA-B-20260814-01](permissoes-remotas-ETAPA-B-20260814-01-broker-multiplexador.md).
Autorização do dono em 2026-08-17 ("pode iniciar os SUB-GAPs da triagem"). Nenhum é regressão:
o gate fechou APROVADO com estes itens registrados como não-bloqueantes.

## Gap analysis

| Sub-task | Item | Estado atual | Estado desejado | Tamanho |
|---|---|---|---|---|
| SUB-ETAPA-B-20260814-01-01 | Tempestade de `ciclo de pesca falhou: URLError` no broker.log (~1/min em 2026-08-17 11:24–12:12) | `_poll_loop` loga só `type(erro).__name__` por ciclo, sem causa e sem supressão — ruído que esconde sinal | Log classificado (classe da exceção + classe da causa, ex. `URLError/TimeoutError`), com supressão de repetição (1ª ocorrência + contador agregado); sem corpo bruto (política da Fase 3) | P |
| SUB-ETAPA-B-20260814-01-02 | `[BROKER] erro nao tratado no handler HTTP` (broker_server.py, `_ServidorSilencioso.handle_error`) | Linha fixa sem classe da exceção — indistinguível entre desconexão benigna do cliente e bug real | Classificar via `sys.exc_info()` (nome da classe na linha), continuar sem corpo bruto | P |
| SUB-ETAPA-B-20260814-01-03 | Aviso de conclusão não notificável (célula B "Conclusão" ❌) | Verificador só notifica veredito `COMPLETED*`; sessão curta morreu `WAITING_USER`/`PENDING_WORK` com fases `planned` → nenhum aviso | **Precisa decisão do dono**: notificar também vereditos terminais não-concluídos? Ou aceitar que só conclusão real notifica? | decisão + P/M |
| SUB-ETAPA-B-20260814-01-04 | `/config` fora do menu do bot | `register_commands()` roda uma vez no start do daemon; no híbrido o broker ainda não subiu → `RemoteTransportUnavailable` silencioso, sem retry (monitor.py:694-699) | Re-tentar a publicação no ciclo do daemon até suceder (idempotente — `setMyCommands` reenviado é inofensivo) | P |
| SUB-ETAPA-B-20260814-01-05 | `spawn_detached()` não injeta bloco `env` do settings.json | Restart de PowerShell puro sobe daemon em `legacy` mesmo com `GATEKEEPER_REMOTE_MODE=hybrid` no arquivo; a remediação do doctor reproduz o problema que aponta | Filho herda `{**os.environ, **settings.json:env}` (mesma composição que `health.py`/`observability.py` já usam para ler o modo) | P |
| SUB-ETAPA-B-20260814-01-06 | Texto estático `remote_mode_flow`: "O hibrido ainda esta incompleto; `legacy` e o fluxo estavel" (observability.py:192-195) | DEGRAD permanente no modo híbrido, texto anterior à Etapa B revisada — mente após o gate APROVADO | `remote_mode_flow` OK nos dois modos; a saúde do híbrido já tem check próprio (`hybrid_broker`) | P |
| SUB-ETAPA-B-20260814-01-07 | 2S em série no celular (2ª mensagem só após resposta da 1ª) | Entrega nas duas sessões OK (critério do gate), mas serializada — hipótese: broker ou lease serializa o `sendMessage` | Investigar o caminho do envio; se a causa for no repo, corrigir para envio independente por consumidor | M (investigação) |
| SUB-ETAPA-B-20260814-01-08 | `stop_broker` sem modo "parar de verdade" | Shutdown aceito mas broker seguiu renovando `telegram-poll` (medido: lease `createdAt` 1787001087 renovado 1787001455, pid 18824); dreno reinicia a cada consumo <30s; desligar exige `taskkill /F` | Investigar por que o aceite não parou (possível bug: aceite sem `_parar.set()`?) e/ou modo duro: recusar novos consumos durante o dreno ou prazo duro | M (investigação) |

## Ordem de execução

1. **Lote 1 (determinístico, baixo risco):** 01, 02, 05, 06, 04 — código pequeno + teste cada.
2. **Lote 2 (investigação):** 07 (serialização 2S), 08 (aceite de shutdown que não para).
3. **Lote 3 (decisão do dono):** 03 — apresentar opções antes de codar.

Rito por lote: âncoras por rg → diff → painel de revisores → guardas por mutação → pytest verde → commit.

## Registro de execução

### Lote 1 — CONCLUÍDO 2026-08-17 (painel 3-0 APROVADO: concorrência, segurança, compatibilidade)

- **SUB-01** ✅ `broker_server.py`: `_classifica_excecao` (classe+causa, ex. `URLError/TimeoutError`,
  nunca corpo bruto) + `_registra_pesca_falha`/`_registra_pesca_ok` (1ª ocorrência, marcos
  x10/x100/x1000, fechamento de série com total e "normalizou apos N"). Guardas em
  `tests/test_broker_server.py::LogClassificadoTests` (5 testes).
- **SUB-02** ✅ `_ServidorSilencioso.handle_error` loga a classe da exceção ativa via
  `sys.exc_info()`. Guarda: `test_handler_http_classifica_a_excecao_ativa`.
- **SUB-04** ✅ `monitor.py`: `_publicar_menu_do_bot` re-tentado por ciclo até suceder (falha loga
  só na 1ª; sucesso loga sempre). Vale para os dois modos. Guardas em
  `governor/tests/test_monitor.py::TestPublicacaoDoMenu`.
- **SUB-05** ✅ `monitor.py`: `spawn_detached` passa `env=_ambiente_do_filho()` =
  `{**os.environ, **settings.json:env}` (valores → str; superset, nada perdido). Guardas em
  `TestAmbienteDoFilho` (3 testes).
- **SUB-06** ✅ `observability.py`: `remote_mode_flow` OK nos dois modos; texto "hibrido ainda esta
  incompleto" removido; import `polls_directly` órfão removido (segue exportado/usado no resto do
  repo). Guarda: `test_o_hibrido_nao_e_mais_incompleto`.

Suíte completa: 1800 passed, 7 skipped. Notas do painel (INFO, sem ação): `_log` multi-thread com
O_APPEND é pré-existente; classe de erro no broker.log é superfície local (mesmo trust do SO).

### Lote 2 — em investigação (SUB-07, SUB-08)

### Lote 3 — aguardando decisão do dono (SUB-03)
