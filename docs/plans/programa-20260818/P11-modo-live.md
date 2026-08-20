# P11 — Modo live: espelho do terminal no Telegram, 1 mensagem por sessão (tópico 15)

## 1. Contexto

**Dono:** modo "live" que, ativado, mantém NO TELEGRAM o texto mais recente do terminal —
substituindo o anterior (edita/remove o antigo DA MESMA SESSÃO e mostra o novo). Prefixo
obrigatório com a sessão de origem (multi-sessão simultânea = múltiplas mensagens live, uma
por sessão; cada sessão só mexe na SUA mensagem). O exemplo do dono mostra o texto do
terminal com tool-calls COLAPSADOS (ex.: "● Update(suite_core\i18n.py)" sem o diff) — ou
seja: o espelho é do TEXTO do assistant + cabeçalhos de ações, não do conteúdo bruto das
ferramentas.

Fatos ancorados: `transcript_path` chega nos payloads de hook
(suite_core/manifest_bootstrap.py:16) — fonte do texto. Eventos disponíveis por hook:
PostToolUse dispara a cada ferramenta (cadência natural de atualização); Stop no fim do turno.
`editMessageText` está na allowlist do broker (broker_server.py). Limite Telegram: 4096
chars/mensagem; rate limit de edits (~1/s por chat sustentado) — throttle obrigatório.

Requisito adicional: as mensagens criadas pelo modo live devem ser entregues ao Telegram
sem som ou vibração, utilizando disable_notification=true na requisição da API de envio,
da mesma forma que já é suportado pelo sendMessage. Esse parâmetro deve ser aplicado
exclusivamente ao sendMessage inicial do modo live, sem modificar o comportamento das
demais mensagens existentes no projeto. Edições posteriores (editMessageText) não devem
receber nem exigir esse parâmetro.

## 2. Etapa 0 — Revalidação

1. Confirmar que não existe nada parecido já (rg "live" nos hooks/monitor).
2. Confirmar estrutura do transcript JSONL (ler um real: última entry assistant → blocos de
   texto + tool_use com nome/arquivo) e que o path chega nos eventos PostToolUse/Stop.
3. Confirmar a implementação atual do sendMessage no broker/transporte, verificando:
   suporte ao parâmetro disable_notification;
   como os parâmetros opcionais da requisição são propagados;
   se existe algum wrapper/adapter que possa remover ou ignorar parâmetros desconhecidos.
4. Confirmar que editMessageText permanece inalterado e que disable_notification não é
   aplicado globalmente ao transporte ou ao sendMessage usado por outras funcionalidades.

## 3. Investigação

- Renderização: reproduzir o exemplo do dono — texto do assistant integral; tool_use vira
  linha `● Tool(alvo)`; resultado de tool NÃO entra. Truncar aos ÚLTIMOS ~3500 chars
  (cabeçalho + corpo), com redact().
- Estado por sessão: `~/.claude/gatekeeper-suite/live/<sid>.json` {message_id, hash do último
  texto, ts} — hash evita edit sem mudança ("message is not modified").
- Cadência/throttle: editar no máximo 1×/N s por sessão (default 3s, config); edits em
  PostToolUse + Stop; silêncio > TTL → mensagem final "sessão inativa" e estado limpo.
- Liga/desliga: comando `gk live on|off` no chat (config_trigger) + env
  `GATEKEEPER_LIVE=true` + botão? Mínimo: comando de chat + env; escopo global (todas as
  sessões emitem) com prefixo isolando — o isolamento por MENSAGEM (1 por sessão) é o
  requisito duro do dono.
- Entrega silenciosa: Na primeira atualização de cada sessão, quando o modo live precisar 
  criar a mensagem, usar: `sendMessage(..., disable_notification=true)`
  Regras obrigatórias:
  * disable_notification=true deve existir apenas na requisição sendMessage responsável pela
    criação da mensagem live;
  * o valor deve ser booleano true, conforme o contrato da API do Telegram;
  * mensagens criadas por outras funcionalidades devem continuar com o comportamento atual;
  * chamadas de editMessageText permanecem exatamente como antes;
  * quando uma mensagem live for perdida/apagada e precisar ser recriada, o novo
  sendMessage também deve usar disable_notification=true;
  * não introduzir configuração global que transforme todos os sendMessage em silenciosos;
  * não alterar defaults existentes do transporte/broker.
- Custo: cada edit é uma chamada Bot API via broker — validar contra o rate do broker; hook
  não pode bloquear (envio best-effort com timeout curto, falha silenciosa com log).

## 4. Desenho proposto (mínimo)

- `suite_core/live_mirror.py`: `render(transcript_path, budget)` (texto do exemplo do dono),
  `should_update(sid, texto)` (hash+throttle), `push(sid, texto)` (sendMessage com 
  disable_notification=true na 1ª vez, editMessageText depois; 400 "not modified" = ok; 
  mensagem perdida/apagada → re-send também com disable_notification=true e atualiza message_id).
- Gancho: no hook PostToolUse (e Stop) do gatekeeper, se live ativo → best-effort push. NUNCA
  atrasa a ferramenta: orçamento total ≤ 2s, sem retry.
- Não modificar a assinatura/comportamento padrão de sendMessage de forma que outras chamadas
  passem a ser silenciosas automaticamente.
- Prefixo: `🖥 <cwd-curto|sid8> · <hh:mm>` na primeira linha, sempre.
- Multi-sessão: estado por sid; teste com 2 sids concorrentes (cada um edita só a própria
  mensagem).

## 5. Guardas

- 1ª atualização → sendMessage com disable_notification=true e grava message_id; 2ª → editMessageText no MESMO id.
- Sessão B não toca mensagem de A (2 estados, transporte fake).
- Texto passa por redact(); truncado ao orçamento; tool colapsado (`● Update(...)`).
- "message is not modified" e "message to edit not found" tratados (not found → re-send com disable_notification=true).
- live off → zero chamadas; falha de transporte → ferramenta NÃO atrasa (relógio no teste).
- Throttle: 3 pushes em 1s → 1 edit.

## 6. Testes

Adicionar/atualizar testes cobrindo, no mínimo:
- Criação silenciosa
  * primeira mensagem live chama sendMessage;
  * payload contém disable_notification=true.
- Edição não silenciosa
  * segunda atualização usa editMessageText;
  * disable_notification não é enviado na edição.
- Recriação silenciosa
  * mensagem original inexistente;
  * nova chamada usa sendMessage;
  * nova chamada contém disable_notification=true.
- Não regressão
  * sendMessage existente fora do live mantém payload/comportamento anterior.
- Multi-sessão
  * dois sids;
  * dois message_ids;
  * cada sessão atualiza somente a própria mensagem.
- Hash
  * texto idêntico não gera edit desnecessário.
- Throttle
  * múltiplos pushes rápidos resultam em somente a quantidade de chamadas permitida.
- Live desligado
  * zero chamadas ao broker.
- Falha do broker
  * timeout/erro não interrompe PostToolUse/Stop;
  * execução da ferramenta permanece dentro do comportamento normal.
- Renderização
  * texto do assistant preservado;
  * tool_use convertido em cabeçalho;
  * resultado das ferramentas não aparece;
  * redact() aplicado;
  * limite de tamanho respeitado.

## 7. Rito

ExitPlanMode; painel 3 (segurança: transcript no chat — redact e orçamento; concorrência:
estado por sid; **entrega: disable_notification=true somente no envio inicial
ou reenvio da mensagem live**); suíte+harness; `install.py`; commit. Célula manual: 2 sessões reais com live
ligado, verificando simultaneamente que:
  * cada sessão mantém sua própria mensagem;
  * as atualizações são silenciosas;
  * não ocorre som/vibração no dispositivo;
  * mensagens normais das demais funcionalidades continuam com o comportamento atual.

## 8. Registro de Execução

- 2026-08-20: Etapa 0 — nada de "live" preexistente; transcript JSONL já ancorado pelo
  P09; broker propaga `params` verbatim (`broker_server._bot_api`) e
  sendMessage/editMessageText estão em `BOT_API_METHODS` — `disable_notification`
  flui sem tocar transporte; `suite_core` é COPIADO para hooks/ na instalação, então
  o módulo novo viaja junto; `disable_notification` não era usado em lugar nenhum
  (o achado em remote_health é pré-existente e intocado).
- 2026-08-20: **Implementado.** `suite_core/live_mirror.py`: `render` (texto do
  assistant + `● Tool(alvo)`, tool_result NUNCA entra, redact ANTES do corte, cauda
  256KB, orçamento 3500 + cinto 4000), `prefix` (`🖥 <cwd|sid8> · hh:mm` sempre),
  `push` (estado por sid em live/<sid>.json com hash+throttle; sendMessage com
  `disable_notification=True` SÓ na criação/recriação; editMessageText sem o
  parâmetro; "not modified" = sucesso; "not found" → re-send silencioso; nunca
  levanta). Ganchos: gatekeeper PostToolUse (`_live_push`, best-effort) e
  stop_verifier no Stop (`_live_push_final`, throttle 0 — o texto de conclusão do
  turno só existe ali; transporte `direct_telegram_api`, que não disputa o 409 do
  broker — exclusivo do getUpdates). Liga/desliga: `gk live on|off|status` (toggle
  global em live/enabled.json — escopo global deliberado; o isolamento do requisito
  é por MENSAGEM) + env `GATEKEEPER_LIVE` (vence, precedência documentada). Envs no
  registry/help (+ subgrupo `remoto/live` no config_groups); TTL de 24h limpa
  estados mortos.
- 2026-08-20: Painel 3 (segurança/concorrência/entrega): APROVADO-COM-RESSALVAS —
  TODAS incorporadas: (H1) assimetria de redact — criado
  `suite_core/secret_patterns.py`, espelho GERADO dos 27
  SECRET_REDACTION_PATTERNS do gatekeeper com teste pattern-a-pattern (mesmo
  contrato do _FALLBACK_PT); stop_verifier usa `redact_text`; (H2) import do
  redator falha → return (fail-closed: transcript não sai da máquina); (H4)
  `wall_clock=2.0` nos dois ganchos — timeout de socket não cobre DNS (medido 59s
  com timeout=2 neste repo); (M3) `_save_state` atômico (tmp+os.replace; corrida
  residual documentada: duplicata rara e autocurável); (M5) `float(env)` do
  throttle com try/except — env malformada não derruba o import do guardião.
  Notas registradas: `disable_notification` em remote_health é pré-existente;
  escopo GLOBAL do live documentado no config_help ("todo projeto emite").
- 2026-08-20: Verificação — suíte 1574 passed (+15 em tests/test_live_mirror.py:
  criação silenciosa, edição sem o parâmetro, recriação, multi-sessão com
  message_ids distintos, hash, throttle 3-em-1s, live off = zero chamadas, falha de
  transporte sem atraso, render/redact/orçamento, espelho de padrões, env
  malformada), harness 793 OK, `install.py` aplicado. Pendente do dono (célula
  manual): 2 sessões reais com live ligado — cada uma na própria mensagem,
  atualizações silenciosas (sem som/vibração), demais mensagens com som normal.

## 9. Conflitos

- Depende de P03 (transporte confiável). Rate do Telegram compartilhado com permissões —
  o throttle protege; se P03 encontrou problemas de rate, re-ancorar aqui. Não modificar 
  o contrato comportamental das mensagens existentes: o novo
  disable_notification=true deve permanecer restrito ao fluxo do modo live.
  Caso o broker já aceite parâmetros opcionais de sendMessage, preferir reutilizar essa
  capacidade em vez de criar um novo caminho de transporte.
  Caso o broker não propague atualmente disable_notification, estender o transporte de forma
  compatível com versões anteriores, mantendo o parâmetro opcional e sem alterar os
  defaults das chamadas existentes.
