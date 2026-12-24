# GATE-20261010-01 — Ollama como último fallback, com orçamento próprio (Rodada 9)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Fases 1–5, aprovado via
`ExitPlanMode`). Pai: [GATE-20260930-01](llm-cadeia-GATE-20260930-01-llm-indisponivel-autonomo.md).

**Pedido do dono:** o Ollama é local e lento, então deve ser o último fallback e ter um prazo
próprio, fora do orçamento dos demais backends. Assim ele não alonga o fallback geral quando os
remotos falham, e o prazo curto da cadeia não o impede de terminar.

## Antes

- O Ollama dividia o prazo da cadeia com os remotos: `GATEKEEPER_TIMEOUT`=240, menos 105s de reserva
  para o headless, deixava 135s. Os remotos gastavam primeiro e sobravam ~90–117s para ele.
  Resultado: `ReadTimeout` em todos os casos do log de 30/09 a 10/10, embora
  `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA`=240.
- `GATEKEEPER_TIMEOUT` tinha sido elevado a 240 só por causa do Ollama. Com isso, toda falha dos
  remotos esperava mais.
- Na ordem da cadeia (`ollama,openrouter`, por exemplo), o Ollama podia vir antes dos remotos e
  segurar todo mundo.

## Agora

- **Ordem:** remotos → headless (só risco alto, como antes) → **Ollama** → fail-open/ask por risco. Mudou em 24/12 para o risco baixo: ver a revisão no fim.
- **Funções novas:**
  - `_split_local_tail(chain)` separa a cauda local (`_LOCAL_TAIL_BACKENDS = ("ollama",)`). O
    `custom` (self-hosted) continua entre os remotos.
  - `_local_tail_timeout(backend)` dá ao Ollama o teto dele (`GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA`),
    contado a partir da vez dele e limitado só pelo que resta do hook (`_hook_remaining`).
- **Onde se aplica:**
  - `query_llm`: o corpo da tentativa virou `_tentar(backend, per_to, prazo)`, usado pelos remotos e
    pela cauda.
  - `_resolver_llm_call`: a cauda local entra depois do headless do piso open. A resposta autônoma
    ao `AskUserQuestion` passa `local_tail=False`, porque o teto de 25s dela não comporta o prazo
    do Ollama e ela já tem fallback determinístico.
  - `_smart_review._call_sr`: remotos dentro do prazo da revisão, e o Ollama por último com prazo
    próprio.
- **Orçamento do hook** (`suite_core/hook_budget.py`): já somava o teto do Ollama à parte
  (10 + 3×20 + 240 + 180 + 200 = 690, timeout 794), então não mudou.
- **Config local:** o override `GATEKEEPER_TIMEOUT=240` saiu do `settings.json` e o valor volta ao
  default de 180. A cadeia remota fica com 180 − 105 = 75s, o que cobre 3×20s.

## Verificação

- `tests/test_llm_cadeia.py`: 8 testes novos, com baseline RED confirmado (antes: Ollama primeiro,
  timeout de 19s). Cobrem:
  - o remoto vem antes do Ollama;
  - o prazo próprio vale mesmo com a cadeia curta;
  - risco alto segue a ordem headless → Ollama;
  - Ollama inalcançável não faz esperar;
  - cadeia só com Ollama;
  - resolvedor e smart review com o Ollama por último;
  - o prazo da cauda respeita o que resta do hook.
- Testes antigos que travavam a ordem antiga, atualizados:
  - `test_gatekeeper.py` "cadeia alterada entre execuções" passou a esperar `[gemini, ollama]`;
  - a âncora de `test_gatekeeper_hardening.py` agora é `_tentar`.
- `gatekeeper/test_gatekeeper.py`: 831 OK / 0 FAIL.
- `python -m pytest tests/`: 2059 passed. A única falha é a ambiental já conhecida
  (`test_plan_review_transcript`, que lê o maior transcript real da máquina).

## Gate ao vivo — pendente

Com o modo autônomo ligado, o hard-stop `guard_state` bloqueia, pelo agente:
- a reinstalação, que grava em `~/.claude/hooks`;
- o gate que sobrepõe `GATEKEEPER_*`.

Os dois ficam com o dono:
1. `python install.py --non-interactive --skip-deps`
2. (a) Uso normal: a auditoria mostra `backend:openrouter` em ~10–25s.
3. (b) Com o remoto falhando: o log mostra `[CHAIN] cauda local: ollama com prazo proprio de 240s`
   e a decisão `[ollama]`.

## Fora do escopo (registrado)

- A revisão de conteúdo (`_content_backend`) usa o **primeiro** backend saudável, sem cadeia, com
  `CONTENT_ANALYSIS_TIMEOUT`.
- O default de produto do teto do Ollama continua sendo o global (20s), quando
  `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA` não está definido.

## Revisão em 24/12: headless também no risco baixo

- **Medido entre 21/12 e 24/12:** 127 comandos de risco baixo foram liberados sem análise, porque os remotos e o Ollama falharam e o `claude -p` só era tentado em risco suspeito ou alto.
- **Agora:** no risco baixo, a ordem é remotos, Ollama, `claude -p`. Se nenhum decidir, o comando continua liberado, como antes.
- O `claude -p` tem prazo próprio nesse caso, limitado pelo que resta do hook: o Ollama gasta a reserva da cadeia.
- Custo: até 60 s a mais nesses comandos e uma chamada ao modelo de `GATEKEEPER_CLAUDE_HEADLESS_MODEL`.
- Para desligar o `claude -p` em todos os riscos: `GATEKEEPER_CLAUDE_HEADLESS=false`.
- Testes: `tests/test_llm_cadeia.py`, `test_risco_baixo_*`.
- **Pausa:** depois de `GATEKEEPER_CB_THRESHOLD` falhas seguidas (3), o `claude -p` fica fora do risco baixo por `GATEKEEPER_CB_PERMANENT_COOLDOWN` (30 min), para não atrasar cada comando. O risco alto ignora essa pausa.
- O motivo da liberação diz o que aconteceu com o `claude -p`.
- Sem nenhum provedor configurado, o risco baixo continua liberado sem chamar o `claude -p`.
- Gate ao vivo: pendente de reinstalação.
