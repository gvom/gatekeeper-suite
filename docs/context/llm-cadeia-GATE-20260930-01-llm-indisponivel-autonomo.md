# GATE-20260930-01 — "LLM indisponível" toda hora no modo autônomo, com LLM disponível (Rodada 8)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Fases 1–6, aprovado via
`ExitPlanMode`).

**Pedido do dono:** no modo autônomo aparecem o tempo todo decisões, permissões e confirmações com
o motivo "LLM indisponível", mesmo havendo LLMs disponíveis.

## Diagnóstico (evidência)

Fontes:
- `~/.claude/gatekeeper.log`;
- auditoria de 29–30/09;
- transcript da sessão Langgo `e9380c74`;
- probes reais contra o OpenRouter com o prompt de produção.

**O que aparecia.** Depois da Rodada 7, o autônomo não emitia mais nenhum `ask`. O dono via o
`permissionDecisionReason` dos `allow`, que o Claude Code mostra ao usuário. Exemplos:
- `[FAIL-OPEN] LLM indisponivel; ... auto-aprovado`;
- `[OPEN] analise exaustiva inconclusiva ... LLM indisponivel e risco high; confirmacao necessaria`.

O texto de um `ask` aparecia embutido num `allow`, e o hook ainda ficava minutos rodando.

| ID | Causa | Evidência |
|---|---|---|
| R1 | `GATEKEEPER_OPENROUTER_MODEL=openrouter/free` sorteia um modelo grátis por chamada. Com `max_tokens: 512`, os modelos de raciocínio gastavam tudo pensando. | Probe com o prompt real: 1/8 JSON válido. Exemplos: `cohere/north-mini-code` com `finish=length` e `content` vazio (o "content vazio" do log); `nemotron-content-safety` respondendo `safe`. Com 2048 tokens + `reasoning:{effort:low, exclude:true}`: 5/10. Com modelo fixo (`nemotron-3-ultra-550b` / `nemotron-3-super-120b`): **8/8**. |
| R2 | O stream do Ollama usava `read=None` quando o orçamento era ≥150s, ou seja, sem teto. O `qwen2.5:1.5b` roda só na CPU (`size_vram 0`) e atende uma chamada por vez. | Revisão de conteúdo com orçamento de 180s levou 472s, 583s e 239s. As chamadas da cadeia ao Ollama ficavam na fila até `ReadTimeout`. O resolvedor chegava ao headless com "restam 0s". |
| R3 | Falhas reais, externas ao código. | Gemini `429`/`503`; Cerebras `402 payment_required`; headless `status=paused` (Governor pausado pelo limite da conta). |

## O que mudou

| Fase | Mudança |
|---|---|
| 1 | `_call_openai_compat`, só para o OpenRouter: `max_tokens` = `GATEKEEPER_OPENROUTER_MAX_TOKENS` (2048) e `reasoning:{effort:low, exclude:true}`. Lista de modelos separada por vírgula vira `models`, o fallback nativo do OpenRouter. O erro de `content` vazio passa a trazer `finish_reason` e `model`. |
| 2 | Sem `read=None`: o stream sempre tem teto de leitura. `_stream_with_deadline` corta o stream no prazo de parede da chamada. |
| 3 | `reason_failopen` e `reason_exhausted` dizem "sem veredito de LLM", nos dois catálogos. As marcas de infra aceitam o texto novo e o antigo. O `allow` do piso open não embute mais "confirmacao necessaria". |
| 3b | "Resposta fora do schema" registra um trecho redigido da resposta. Foram 41 casos em 10/10 sem nenhuma pista. |
| 4 | `GATEKEEPER_OPENROUTER_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3-super-120b-a12b:free` no `env` do `settings.json`, e reinstalação. O hardened foi preservado, sem admin. |

## Verificação

- `tests/test_llm_cadeia.py` (novo): 11 testes, com baseline RED confirmado para o payload e para o
  `read=None`.
- `gatekeeper/test_gatekeeper.py`: 831 OK / 0 FAIL.
- `python -m pytest tests/`: 2051 passed. A única falha,
  `test_plan_review_transcript::test_no_tool_result_leaks_into_the_real_extraction`, é ambiental: o
  teste lê o maior transcript real da máquina (esta sessão, cujo resumo de compactação contém
  `tool_use_id`) e não toca código alterado aqui.

## Gate ao vivo

| Item | Resultado |
|---|---|
| (a) 5 Bash que caem na cadeia, pelo hook instalado | **OK.** 5/5 `[openrouter]`, em 9–25s. |
| (a') Uso real de 06 a 10/10 (auditoria) | fail-open caiu de ~43% para ~7%: antes 26 fail-open × 34 openrouter, depois 69 × 925. |
| (b) Ollama dentro do orçamento | **OK.** Stream máximo de 150,7s (n=7), contra 583s antes. |
| (c) Exaustão no piso open | **OK.** Razão: `... Base: sem veredito de LLM e risco high (candidatos: ...)`, sem "confirmacao necessaria". O log desde a instalação tem zero "LLM indisponivel". |

**Gate: APROVADO.**

## Residual (ação do dono, fora do código)

- OpenRouter `429 free-models-per-day-high-balance`: é o teto diário de modelos `:free`. Depois
  dele, o OpenRouter fica em cooldown e a cadeia cai no fail-open. A saída é um modelo pago ou
  créditos.
- Gemini com cota esgotada e Cerebras pedindo billing (`402`).
- Ollama só na CPU: lento demais para a cadeia. Tratado na Rodada 9
  ([GATE-20261010-01](llm-cadeia-GATE-20261010-01-ollama-ultimo-fallback.md)): ele passa a ser o
  último fallback, com prazo próprio.
- "Fora do schema" sem reprodução: o próximo caso fica registrado no log com o trecho.
