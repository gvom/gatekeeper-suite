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

## 2. Etapa 0 — Revalidação

1. Confirmar que não existe nada parecido já (rg "live" nos hooks/monitor).
2. Confirmar estrutura do transcript JSONL (ler um real: última entry assistant → blocos de
   texto + tool_use com nome/arquivo) e que o path chega nos eventos PostToolUse/Stop.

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
- Custo: cada edit é uma chamada Bot API via broker — validar contra o rate do broker; hook
  não pode bloquear (envio best-effort com timeout curto, falha silenciosa com log).

## 4. Desenho proposto (mínimo)

- `suite_core/live_mirror.py`: `render(transcript_path, budget)` (texto do exemplo do dono),
  `should_update(sid, texto)` (hash+throttle), `push(sid, texto)` (sendMessage na 1ª vez,
  editMessageText depois; 400 "not modified" = ok; mensagem perdida/apagada → re-send e
  atualiza message_id).
- Gancho: no hook PostToolUse (e Stop) do gatekeeper, se live ativo → best-effort push. NUNCA
  atrasa a ferramenta: orçamento total ≤ 2s, sem retry.
- Prefixo: `🖥 <cwd-curto|sid8> · <hh:mm>` na primeira linha, sempre.
- Multi-sessão: estado por sid; teste com 2 sids concorrentes (cada um edita só a própria
  mensagem).

## 5. Guardas

- 1ª atualização → sendMessage e grava message_id; 2ª → editMessageText no MESMO id.
- Sessão B não toca mensagem de A (2 estados, transporte fake).
- Texto passa por redact(); truncado ao orçamento; tool colapsado (`● Update(...)`).
- "message is not modified" e "message to edit not found" tratados (not found → re-send).
- live off → zero chamadas; falha de transporte → ferramenta NÃO atrasa (relógio no teste).
- Throttle: 3 pushes em 1s → 1 edit.

## 6. Rito

ExitPlanMode; painel 3 (segurança: transcript no chat — redact e orçamento; concorrência:
estado por sid); suíte+harness; `install.py`; commit. Célula manual: 2 sessões reais com live
ligado.

## 7. Registro de Execução

(vazio)

## 8. Conflitos

- Depende de P03 (transporte confiável). Rate do Telegram compartilhado com permissões —
  o throttle protege; se P03 encontrou problemas de rate, re-ancorar aqui.
