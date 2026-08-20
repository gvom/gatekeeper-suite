# P10 — Análise de conteúdo grande: chunking semântico + map-reduce (tópico 14)

## 1. Contexto

**Dono:** arquivos muito grandes falham na análise de conteúdo e retornam `[CONTEUDO] analise
inconcluiva: ...`. Ele propôs arquitetura completa (chunking semântico com overlap, findings
estruturados por chunk, reduce hierárquico, orçamento por tokens, detecção automática de
tamanho, budget manager) e pediu: analisar a proposta, melhorar ou achar solução melhor —
SEM trocar de LLM e SEM aumentar a janela de contexto. A íntegra da proposta dele está no
histórico do pedido (2026-08-18) — os princípios estão resumidos abaixo e DEVEM ser honrados:

1. nunca mandar o arquivo inteiro; 2. chunk semântico (não por caracteres) com overlap;
3. findings ESTRUTURADOS por chunk (não resumo de resumo); 4. reduce hierárquico quando os
findings estouram; 5. detecção automática (pequeno = fluxo atual); 6. orçamento por TOKENS
com margem de saída (10-20%); 7. estado/contexto global separado do local.

Avaliação prévia (a validar na execução): a proposta é sólida; adaptações para ESTE sistema —
(a) o objetivo aqui é DECISÃO DE RISCO, não relatório: o finding por chunk é
`{categorias_risco, evidencia_curta, veredito_parcial}` e o reduce é "pior parte manda"
(max de severidade) — reduce hierárquico raramente será necessário; (b) sem RAG/embeddings
(complexidade injustificada para um gate de permissão com timeout); (c) tokenizer: aproximação
por bytes/4 com margem, pois instalar tokenizer por backend viola a leveza do hook — medir a
densidade real nos fixtures; (d) paralelismo limitado (ollama local serializa; chunks em
série com teto de tempo total = timeout do hook menos margem).

Fatos ancorados: `analise inconcluiva` e o limite atual — localizar por rg (a mensagem :2837
vizinha é do piso; a inconcluiva tem call site próprio); `_call_ollama_adapter` com
`num_ctx=4096` e prompt compacto ~970 tokens → sobra ~2.5-3k tokens úteis por chamada no
ollama; gemini/cerebras têm janelas maiores (o chunking dimensiona pelo backend ATIVO).

## 2. Etapa 0 — Revalidação

1. Reproduzir: análise de conteúdo com arquivo grande (>3k tokens) → ainda devolve
   `analise inconcluiva`? Capturar o call site e o tamanho-limite real.
2. Verificar se P01/P04 mudaram a composição (rodaram?) — re-ancorar.

## 3. Investigação

- Onde a análise de conteúdo monta a entrada (arquivo inteiro? truncado?) e onde declara
  inconcluiva; qual o formato de saída esperado hoje (JSON de categorias?).
- Tipos de conteúdo que chegam (script no heredoc, arquivo referenciado, diff?) → régua de
  chunking por tipo: código (blocos por função/classe via regex leve — AST completo é
  overkill no hook), markdown/texto (por seções), genérico (por linhas com overlap).
- Orçamento: janela por backend (ollama 4096 conhecido; gemini/cerebras: constantes
  documentadas) − prompt de sistema − margem 15% de saída = chunk budget.

## 4. Desenho proposto (mínimo)

- `suite_core/content_chunking.py` (novo, testável isolado): `estimate_tokens(texto)`,
  `chunk(texto, tipo, budget, overlap)` (semântico por tipo, fallback por linhas),
  `reduce(findings) -> veredito` (pior parte manda; conflito = inconcluivo).
- No fluxo de conteúdo: se `estimate_tokens(entrada) <= budget` → caminho atual intacto;
  senão → map (análise por chunk com prompt de finding estruturado + contexto global curto)
  → reduce → veredito com motivo `[CONTEUDO] analisado em N partes: <resumo das categorias>`.
- Teto de tempo: total ≤ timeout do hook − margem; estourou → inconcluiva como hoje, mas com
  motivo `analise parcial: X/N partes` (melhor que nada).
- Config: `GATEKEEPER_CONTENT_CHUNKING=true|false` (default true), budget/overlap com
  defaults sensatos no registry.

## 5. Guardas

- arquivo pequeno → caminho atual (zero chamadas extras).
- arquivo grande sintético com risco APENAS no meio → detectado (o overlap e o reduce
  funcionam).
- chunk com risco alto + demais benignos → veredito = alto (pior manda).
- estouro de tempo → inconcluiva parcial com contagem.
- chunking nunca quebra no meio de heredoc/string tripla (teste com marcador atravessando
  fronteira + overlap cobrindo).

## 6. Rito

ExitPlanMode; painel 3 (segurança: chunk não pode diluir risco — revisar o prompt de
finding); suíte+harness; `install.py`; commit. Medição final com 3 arquivos reais grandes.

## 7. Registro de Execução

- 2026-08-19: Etapa 0 reproduzida em código: unidade de 48KB → `ca.analyse` devolvia
  `unclear` "grande demais para analise completa" com **zero** chamadas (teto
  MAX_CHUNKS=6 × 6000 chars). P04 re-ancorado (`_compose_content_reason` compõe o
  motivo novo); P01 sem interseção (call site único do `_content_review` em main).
- 2026-08-19: **Implementado.** Novo `suite_core/content_chunking.py`:
  `estimate_tokens` (bytes/4; densidade medida 3.4-4.6 nos fixtures — margem de saída
  15% absorve), `chunk_marked`/`chunk` (fronteiras semânticas por tipo via regex leve
  — code/markdown/text —, overlap de linhas, linha gigante cortada por caracteres sai
  MARCADA), `FINDING_PROMPT` (finding estruturado {verdict, categories, evidence,
  reason}, sem resumo-de-resumo, com few-shot e regra "trecho benigno NÃO prova o
  todo"), `parse_finding` (enum fechado), `reduce_findings` (pior parte manda; parcial
  nunca vira safe), `analyse_large` (serial, teto de TEMPO no lugar do teto de fatias,
  early-exit no dangerous, `caller(system, user, restante)`). Integração em
  `_content_review`: detecção automática — `estimate_tokens ≤ _content_chunk_budget
  (backend ativo: local=2500 default, remoto=4x)` mantém o caminho atual intacto;
  acima disso, map-reduce com deadline `_phase_deadline(CONTENT_TIMEOUT)` e motivo
  "[CONTEUDO] analisado em X/N partes: <categorias>". Dangerous continua exigindo
  corroboração mecânica; safe parcial não existe (reduce força unclear). Envs:
  `GATEKEEPER_CONTENT_CHUNKING` (true), `GATEKEEPER_CONTENT_CHUNK_BUDGET` (2500 —
  "BUDGET" e não "TOKENS" no nome: o schema do registry marca "TOKEN" como segredo),
  `GATEKEEPER_CONTENT_OVERLAP_LINES` (10); registradas com help.
- 2026-08-19: Painel 3 (segurança: diluição de risco): APROVADO-COM-RESSALVAS.
  Incorporadas as 4 acionáveis: (HIGH) fatia char-cut sem janela inteira sai marcada
  e NUNCA conta como safe no reduce; (MEDIUM) enum desconhecido no reduce → unclear
  (regra no reduce, não só no parser); (MEDIUM) `Unit.truncated` → aviso "LIDO
  PARCIALMENTE" no rótulo + safe→unclear no reduce (regressão vs legado fechada);
  (LOW) few-shot + "sem bloco de codigo" no FINDING_PROMPT. Registrada sem ação
  (paridade com o legado): a cerca de marcadores não é explicada ao modelo; header
  global sem redact. Docstring do chunk corrigida (overclaim do overlap: bloco maior
  que a janela nunca aparece inteiro — coberto por prompt + cap de unclear).
- 2026-08-19: Verificação — suíte 1541 passed (+20 em tests/test_content_chunking.py,
  guardas §5 completos), harness 793 OK, `install.py` aplicado. Medição (rito): 3
  arquivos reais — gatekeeper.py 433KB → 69 fatias em 12.8ms; suite_cli.py 46KB → 8
  fatias em 1.9ms; content_analysis.py 17KB → 3 fatias em 0.5ms; todas as fatias
  dentro do limite de 8500 chars (2500 tokens − 15%).

## 8. Conflitos

- P04 (texto do motivo [CONTEUDO]) e P01 (open usa este degrau como passo 3 da exaustão) —
  re-ancorar se já rodaram.
