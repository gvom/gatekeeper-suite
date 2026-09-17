# GATE-20260917-01 — Fechamento da Rodada 4 (dívidas registradas do Arco C)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (7 fases, aprovado via
`ExitPlanMode`).

**Contexto:** ao auditar se sobrou algo do planejamento anterior ao redesign de UX da Mini App
(Rodadas 1-3), veio à luz a seção "5. Dívidas registradas (fora deste arco)" do plano unificado do
Arco C (`docs/context/telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md:184-196`)
— 7 itens propositalmente fora de escopo em agosto/2026, nunca endereçados depois. Esta rodada
tratou os 7, na ordem de prioridade sugerida pelo próprio documento.

## Fases e resultado

| Fase | Item | Commit | Verificação |
|---|---|---|---|
| 1 | Sondagem do payload de elicitação MCP com campos (pesquisa, sem código) | `c5b797d` | Doc de achados (`docs/context/mcp-elicitation-schema-sondagem.md`) — MCP restringe `requestedSchema` a tipos primitivos, cada um já mapeado em componente existente da Mini App |
| 2 | i18n de `plan_review/telegram.py` | `e7c091e` | Catálogo `PLAN_REVIEW` em `suite_core/i18n.py`, testes confirmando pt idêntico + en presente |
| 3 | Nonce de permissão `token_hex(4)` → `token_hex(8)` | `534d658` | Suíte + harness embutido (`gatekeeper/test_gatekeeper.py`, 793 checks) verdes |
| 4 | `_PROMPT_CMD_RE` reconhece `gk live` | `2df83d7` | Teste do comando de chat completo (`test_live_mirror.py`) |
| 5 | Remove `PlanDecisionChannel.notify()` (código morto confirmado, zero chamadores) | `085b32f` | Suíte verde, teste `DeadCodeRemovedTests` |
| 6 | Liga `stalemate_policy`/`review_with_autofix` no `run_panel()` real | `1dbd043` | **Gate manual ao vivo** — ver abaixo |
| 7 | Corrige divergência `GATEKEEPER_REMOTE_TIMEOUT` (60s → 200s canônico) em `governor/remote.py` | `cf432c9` | Teste de default + suíte verde |

## Gate ao vivo da Fase 6 (a única com esse requisito)

Custo real medido: **~US$ 10,50** em 4 tentativas, usando um plano de teste com uma falha de
segurança deliberada (chave de API hardcoded) mais lacunas reais de completude/operações/
viabilidade, revisado por 4 lentes reais via backend headless.

**O que foi comprovado, sempre e sem excecão nas 4 tentativas:**
- achados bloqueantes acionam correção real via `Panel.run_reviser()` (construído nesta fase —
  não existia implementação de produção, só mocks de teste) antes de qualquer pergunta chegar ao
  Telegram;
- o reviser corrige de fato o plano (rodada a rodada, o texto revisado passou a ler a chave de
  variável de ambiente em vez de hardcoded);
- **nenhuma tentativa aprovou por engano.** Toda exaustão (teto de chamadas, cota de sessão do
  Claude, teto de rodadas) caiu em `CHANGES_REQUIRED`/`BLOCKED_INFRA`, nunca em falso-positivo.

**O que NÃO foi observado ao vivo:** um ciclo completo terminando em `APPROVED` limpo — as 4
tentativas esgotaram por motivos externos/de configuração do teste, não por defeito da fiação:

1. Tentativa 1: `CLAUDE_CONFIG_DIR` isolado do teste também isolava (e deslogava) o `claude` CLI
   usado pelo headless — corrigido isolando só o arquivo do store via `path=` explícito.
2. Tentativa 2: `Limits.max_calls=24` (default) esgotava no meio da rodada 2 — orçamento de teste
   ajustado.
3. Tentativa 3: bateu na cota de sessão do Claude ("session limit"), e separadamente achou um bug
   real e latente em `plan_review/revision.py`: o modelo por vezes ecoa o próprio envelope JSON
   dentro do campo `"plan"` (duplo-encode), corrompendo a rodada seguinte. **Corrigido** — `revise()`
   agora desembrulha esse caso, só quando o JSON interno bate com o mesmo schema (teste de
   regressão em `test_plan_review_revision.py`).
4. Tentativa 4 (já com os dois fixes acima): 3 rodadas reais de correção genuína, cada uma achando
   e corrigindo problemas reais e distintos — esgotou no teto de `max_rounds=3` do script de
   teste, não da fiação de produção.

**Decisão do dono** (dado o custo real acumulado e que a propriedade de segurança mais importante
— nunca aprovar sem revisar — já estava comprovada em todas as tentativas): aceitar como
suficiente. Não houve mais tentativas.

## Verificação final

- `python -m pytest tests/ -q` verde após cada fase (1939-1940 passed conforme a fase, 6 skipped).
- Nenhuma fase alterou classificação de superfície nem comportamento em modos não afetados
  (`strict`/autônomo desligado continuam sempre perguntando — não testado ao vivo nesta rodada,
  mas garantido pelo `poder.may_auto_approve` inalterado em `manual.py`).

**RODADA 4 ENCERRADA.**
