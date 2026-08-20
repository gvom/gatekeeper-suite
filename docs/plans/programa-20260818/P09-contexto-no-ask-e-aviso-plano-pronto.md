# P09 — Contexto no AskUserQuestion remoto + aviso de plano pronto (tópicos 11, 12)

## 1. Contexto

**Tópico 11 (dono):** a decisão de múltipla escolha chega ao Telegram SÓ com a pergunta e as
opções — sem o texto que a precede no terminal (relatório/tabela/contexto), tornando a decisão
difícil. Exemplo do dono: relatório longo de "Fase 1 — painel aprovou 3-0" seguido de
"Aplico no repositório?" com 4 opções — no Telegram chegou só a pergunta.

**Tópico 12 (dono):** numa sessão com skill de brainstorming, o plano ficou pronto
("Updated plan") aguardando escolha e NENHUM aviso chegou — o dono só descobriu voltando ao
terminal. Conferir por que não avisou.

Fatos ancorados: `transcript_path` chega nos payloads de hook
(suite_core/manifest_bootstrap.py:16) — o texto precedente do turno é recuperável do
transcript JSONL da sessão. O watchdog de inatividade (2026-08-17, `_notice_idle_runs`,
governor/monitor.py) já avisa sessão ACTIVE parada >25min em estado não coberto — cobre t12
PARCIALMENTE (com atraso de até 25min; e só se houver manifesto aberto). Para "plano pronto"
o evento síncrono é o PreToolUse de `ExitPlanMode` (o gate de plan review já intercepta esse
evento quando instalado — plan_review/).

## 2. Etapa 0 — Revalidação

1. t11: disparar um AskUserQuestion numa sessão com texto longo antes — conferir o que chega
   hoje no Telegram (só pergunta+opções?). Mapear onde a mensagem é montada (rg
   "AskUserQuestion" no hook; `[QUESTION]` no log).
2. t12: verificar se o watchdog pegaria o caso (sessão do exemplo tinha manifesto? plano via
   skill sem ExitPlanMode → sem manifesto → watchdog NÃO cobre!). Reproduzir: sessão parada
   em prompt de plano SEM manifesto — houve aviso?

## 3. Investigação

- t11: estrutura do transcript JSONL (última mensagem assistant antes do tool_use do
  AskUserQuestion); quanto texto cabe (limite 4096 do Telegram; build_messages já suporta
  citação expansível + continuações — reusar); redact() no texto (pode conter comando).
- t12: enumerar os caminhos de "esperando o dono" sem manifesto: (a) AskUserQuestion nativo
  já notifica?; (b) ExitPlanMode pendente de aprovação; (c) prompt de plano de skill (é um
  AskUserQuestion? o exemplo mostra "Updated plan /plan to preview" — investigar qual evento
  a plataforma emite aí). Onde dá para pendurar aviso: hook PreToolUse|ExitPlanMode (existe,
  plan_review usa); Notification hook do Claude Code (existe? rg "Notification" nos hooks).

## 4. Desenho proposto (mínimo)

- **t11**: ao enviar AskUserQuestion remoto, anexar o CONTEXTO: últimas N linhas (orçamento
  ~1500 chars, configurável `GATEKEEPER_QUESTION_CONTEXT_CHARS`, 0=desliga) do último texto
  do assistant no transcript, redigido e em citação expansível ACIMA da pergunta; opções
  intactas. Falha na leitura do transcript = manda sem contexto (best-effort, nunca bloqueia).
- **t12**: aviso imediato "plano pronto aguardando sua escolha" quando ExitPlanMode é
  interceptado e o dono não responde em M segundos? Simples e robusto: notificar no PRÓPRIO
  evento (PreToolUse|ExitPlanMode) — uma mensagem-rótulo "Sessão X: plano pronto, aguardando
  aprovação no terminal" via transporte compartilhado, respeitando preferências. Para o caso
  SEM ExitPlanMode (skill que só escreve plan file): fora de alcance de evento — cobrir via
  watchdog: estender `_notice_idle_runs` para também olhar sessões SEM manifesto?
  Não — escopo explode; registrar limite e recomendar ao dono usar /plan (que chama
  ExitPlanMode). Documentar.

## 5. Guardas

- t11: pergunta com texto precedente → mensagem contém o trecho (fake transcript);
  transcript ilegível → pergunta vai mesmo assim; contexto passa por redact() (teste com
  segredo no texto); orçamento respeitado.
- t12: ExitPlanMode interceptado → 1 notificação-rótulo (dedup por sessão+plano);
  preferência desligada → nada.

## 6. Rito

ExitPlanMode; painel 3 (segurança: transcript pode conter QUALQUER coisa — redact
obrigatório); suíte+harness; `install.py`; commit.

## 7. Registro de Execução

- 2026-08-19: Etapa 0 revalidada no código — t11: `_question_message` montava só
  header/pergunta/opções (nenhum contexto; call site único no formulário de mensagem
  única); t12: `_notice_idle_runs` itera apenas `open_runs()` do ManifestStore — sessão
  sem manifesto NÃO coberta, e a preferência usada é a de "completion"; não existe hook
  `Notification` registrado.
- 2026-08-19: **Implementado.** t11: `_question_transcript_context` lê a cauda (256KB) do
  transcript JSONL, pega o último texto do assistant (pulando turno só-tool_use),
  `redact()` ANTES do corte de orçamento (`GATEKEEPER_QUESTION_CONTEXT_CHARS`, default
  1500, 0 desliga) e anexa em citação expansível ACIMA da pergunta
  (`_question_message(..., context)`); ajuste ao teto corta o contexto (pela frente,
  pós-escape), nunca pergunta/opções; best-effort em todos os degraus (transcript
  ilegível → pergunta vai sem contexto). t12: `_notify_plan_ready` no evento
  ExitPlanMode — mensagem-rótulo (sessão 8 + basename do cwd, ZERO conteúdo do plano),
  gate `GATEKEEPER_NOTIFY_PLAN_READY` (default true), dedup por sha256(sessão:plano)
  em `gatekeeper_plan_notify.json` (TTL 6h, prune 24h, cap 50, registrado só após envio
  confirmado). Limite documentado e aceito: skill que só escreve o plan file (sem
  ExitPlanMode) não emite evento — recomendar /plan. Envs registradas em
  config_registry + config_help.
- 2026-08-19: Painel 3 (segurança: transcript): APROVADO-COM-RESSALVAS. Incorporada:
  exigir sufixo `.jsonl` no `transcript_path` (defesa em profundidade contra payload
  forjado ecoando arquivo arbitrário). Registrada sem ação (padrão pré-existente dos
  ~15 int envs): leitura runtime sem clamp do registry — neutralizada pelo orçamento
  da mensagem. Verificação: suíte 1520 passed (+14 em
  tests/test_question_context_plan_ready.py), harness 793 OK (dublê de
  `_question_ask_remote` atualizado para a assinatura com `context`), `install.py`
  aplicado. Pendente do dono: célula viva (AskUserQuestion com relatório antes; plano
  via /plan sem responder → rótulo no Telegram).

## 8. Conflitos

- Depende de P03 saudável (transporte). P05 loga as decisões — sem interseção de arquivos,
  mas ambos leem eventos do hook.
