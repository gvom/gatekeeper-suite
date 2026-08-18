# P01 — Cadeia LLM: "indisponível" só após exaustão total; piso `open` decide tudo (tópicos 1, 2)

## 1. Contexto

**Tópico 1 (dono):** "quando retorna llm indisponivel foi porque todos os backends estão
indisponiveis incluindo o ultimo fallback no claude headless? corrija caso não esteja."

**Tópico 2 (dono):** "no modo autonomo 'open' não deveria pedir permissão ao usuario, tudo
deveria ser decidido pelos backends (não aceitar cegamente: tentar outros backends ativos,
análise recursiva ou subdividida, e SÓ após exaustão de todos os métodos cair em allow)."

**Decisão do dono (2026-08-18): `open` SEM exceção** — até ações vetadas deterministicamente
passam pela análise exaustiva e caem em allow se inconclusivo. ⚠ RISCO ALTO assumido
conscientemente: o último freio determinístico sai no piso open. Obrigatório: linha de log de
auditoria toda vez que um veto for ultrapassado pelo open (`[OPEN-OVERRIDE] veto <categoria>
submetido a analise exaustiva`), e o comportamento fica atrás do próprio piso (nunca default).

Fatos ancorados (2026-08-18):
- Cadeia é estritamente `GATEKEEPER_BACKEND_CHAIN` (`_build_backend_chain_verbose`,
  gatekeeper/gatekeeper.py:346-395); claude headless NÃO entra automático — só se estiver na
  chain COM credencial (`_backend_has_credentials`). Chain do dono: `gemini,cerebras,ollama` →
  hoje "LLM indisponível" acontece SEM tentar claude headless. Tópico 1 procede.
- `GATEKEEPER_CLAUDE_HEADLESS` existe como flag (recommended_plan põe "true") mas conferir o
  que ela realmente liga (rg `CLAUDE_HEADLESS` em gatekeeper.py).
- Mensagens-alvo: `[FAIL-OPEN] LLM indisponivel; comando de risco {tier} auto-aprovado`
  (:4892, :5215) e `LLM indisponivel e risco {tier}; confirmacao necessaria` (:4894, :5241).
- Circuit breaker por backend: `_backend_circuit_is_open` (:390+) — backend com breaker aberto
  é pulado; isso NÃO é "indisponível de verdade" se nunca foi tentado nesta chamada.

## 2. Etapa 0 — Revalidação (obrigatória)

1. `rg -n "LLM indisponivel" gatekeeper/gatekeeper.py` — os call sites ainda existem?
2. Simular: chain com todos os backends falhando (mock/monkeypatch de `_dispatch_backend`
   levantando `BackendFailure`) e verificar se `claude` é tentado quando (a) está na chain,
   (b) NÃO está na chain mas há ANTHROPIC_API_KEY/claude CLI disponível.
3. Verificar comportamento atual do piso `open`: rg `_FLOOR_LEGEND`, `open` — o que o open já
   libera hoje e onde ainda pede (vetos, NATIVA, CONTEUDO).
4. Se ambos já se comportam como o dono pediu (improvável), registrar NÃO REPRODUZ e encerrar.

## 3. Investigação

- Quem produz "LLM indisponivel": mapear TODOS os caminhos (rg pelos 4 call sites); em cada
  um, o que foi de fato tentado antes (cadeia inteira? breaker pulou alguém?).
- Claude headless: o que existe hoje (adapter? `_call_claude`? headless via CLI `claude -p`?);
  custo/latência; por que não é fallback implícito.
- Piso open hoje: quais categorias ainda escapam para ask/deny com open ativo (veto
  determinístico, regra NATIVA da plataforma — atenção: a regra 'ask' NATIVA do Claude Code
  não é contornável pelo hook; documentar o limite), análise de conteúdo inconclusiva.
- Formas de "análise exaustiva" disponíveis sem mudar LLM/contexto: (a) re-tentar com o
  próximo backend da chain para DESEMPATE (não só falha); (b) subdividir o comando composto e
  analisar as partes (reusar splitter existente se houver — rg "compost"/"split"); (c) para
  conteúdo, reusar o pipeline do P10 quando existir.

## 4. Desenho proposto (mínimo)

**T1 — exaustão verdadeira:**
- Novo degrau implícito: se a chain inteira falhou E claude headless é viável
  (credencial/CLI presente), tentar claude como último recurso ANTES de declarar
  indisponível — controlado por `GATEKEEPER_CLAUDE_LAST_RESORT` (default true se credencial
  existe; documentar). Backend pulado por breaker conta como "tentado e falho" no texto do
  motivo: `LLM indisponivel apos N backend(s): gemini(429), cerebras(breaker), ollama(timeout),
  claude(sem credencial)` — o motivo passa a ENUMERAR a exaustão (classificação, sem corpo).
**T2 — open exaustivo:**
- No piso open, quando a decisão local seria ask por inconclusão/incerteza: antes de perguntar,
  rodar o protocolo de exaustão: (1) segundo backend da chain para desempate; (2) se comando
  composto, subdividir e decidir por partes (pior parte manda); (3) se conteúdo grande,
  degrau do P10; (4) veto determinístico vira INSUMO da análise (prompt informa "regra X
  marcou veto") e não decisão — com `[OPEN-OVERRIDE]` no log; (5) só se TUDO falhar → allow
  com motivo `[OPEN] analise exaustiva inconclusiva; allow por politica do piso open`.
- Limite da plataforma: a regra 'ask' NATIVA continua exibindo prompt (não é nossa) — registrar
  no motivo e na doc; o hook devolve allow e a plataforma decide exibir ou não.

## 5. Guardas (mutação)

- chain toda falha + claude viável → claude é tentado; motivo enumera todos.
- chain falha + claude sem credencial → indisponível SÓ depois de tentar todos; motivo enumera.
- open + inconclusivo + 2º backend decide → sem ask; open + tudo falha → allow `[OPEN]`.
- open + veto → `[OPEN-OVERRIDE]` no log e análise roda; piso != open + veto → comportamento
  atual intacto (deny/ask).
- pisos strict/balanced: NENHUMA mudança de comportamento (testes de regressão).

## 6. Rito

ExitPlanMode na sessão executora com fases próprias; painel 3 revisores (segurança OBRIGATÓRIO
dado o open-sem-veto); suíte+harness verdes; `python install.py` (toca hook); commit.

## 7. Registro de Execução

**2026-08-18 — EXECUTADO (mesma sessão que gerou o programa).**

**Etapa 0:** terreno melhor que o assumido. T1: headless `claude -p` JÁ era tentado no
pós-cadeia para risco alto (budget 100s) e o motivo já enumerava a trail; furos reais eram os
caminhos PRÉ-cadeia (`build_prompt` erro e `no_candidates` → `_infra_fallback`) sem headless e
sem estado no motivo. T2: `_autonomous_resolve` já era o protocolo multi-backend;
`_FLOOR_BLOCKS["open"]={"guard_state"}` já submetia ex-vetos ao resolver; furos: exaustão
mantinha `ask` no open, resolver sem degrau headless, sem auditoria.

**Implementado:** `_headless_last_resort` (gates+status) usado no pós-cadeia e em
`_infra_fallback`; motivos enumeram candidatos + estado do headless; `raw_text` em
`_claude_headless_raw` para o resolver; degrau headless no resolver SÓ no open; open+exausto →
allow `[OPEN] analise exaustiva inconclusiva`; `[OPEN-OVERRIDE]` audita categorias
ultrapassadas ANTES do fast-path; SECURITY.md com a política do open.

**Desvios do desenho (registrados pelo painel):** (a) flag `GATEKEEPER_CLAUDE_LAST_RESORT`
não criada — reusa `GATEKEEPER_CLAUDE_HEADLESS` existente (evita flag duplicada); (b)
subdivisão de comando composto (item b do §4) NÃO implementada — a exaustão
cadeia+correção-JSON+headless cobre o desempate; fica como extensão futura se medição pedir.

**Painel:** rodada 1 — concorrência+compat APROVADO; segurança REPROVADO (crítico: chain
vazia pulava o headless no open e o motivo mentia exaustão; alto: fast-path escapava do
[OPEN-OVERRIDE]; +3 médios). Todos corrigidos; os TESTES da correção revelaram bug extra
(gate de budget do degrau contra o deadline de 30s do resolver tornava o degrau inalcançável
— corrigido para orçamento do hook). Rodada 2 — segurança APROVADO com 1 ressalva média
(auditoria cobria só as categorias do balanced; SECURITY.md prometia 4) — fechada na hora:
conjunto auditado ampliado para `_FLOOR_BLOCKS["strict"] - {"unparseable"}` + chk de
privilege_system. **Status final: CONCLUÍDO** — harness 750 OK, suíte 1837 passed,
install.py rodado.

**Validação:** harness 749 OK (23 chks novos); suíte pytest 1837 passed; limite documentado:
regra `ask` NATIVA da plataforma segue exibindo prompt mesmo com allow do hook.

## 8. Conflitos

- P04 mexe na composição de vereditos (CONTEUDO×piso) — se P04 rodar antes, re-ancorar aqui.
- P10 fornece o degrau de conteúdo grande; sem P10, o passo (3) do open vira no-op documentado.
