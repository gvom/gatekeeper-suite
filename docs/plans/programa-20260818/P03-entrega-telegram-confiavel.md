# P03 — Entrega Telegram confiável + default legacy 200s (tópico 4)

## 1. Contexto

**Dono relata 4 sintomas distintos:** (a) mensagem chega e EXPIRA instantaneamente; (b) ao
clicar em qualquer botão responde "expirada" e a decisão cai no terminal; (c) permissões chegam
SEM botões; (d) permissões que nem chegam ao Telegram, indo direto ao terminal. E pede:
**default de expiração no modo legacy = 200 segundos**.

Fatos ancorados (2026-08-18):
- `REMOTE_TIMEOUT = int(os.getenv("GATEKEEPER_REMOTE_TIMEOUT", "60"))`
  (gatekeeper/gatekeeper.py:489) — **default 60s**; o env do dono tem 200, mas qualquer
  processo sem o env herdado usa 60s → suspeito nº 1 dos sintomas (a)/(b): mensagens nascendo
  com prazo de 60s enquanto o dono espera 200.
- Prazo é contado do ENVIO e REAPROVEITADO entre PreToolUse e PermissionRequest do mesmo tool
  call (`_remote_ask_deadline`, ramo de reaproveitamento :7217+) — um pedido reaproveitado
  perto do fim do prazo "expira instantaneamente" do ponto de vista do dono.
- Clique→"expirada": CAS encontra estado != pending (`expired` marcado pela varredura ou pelo
  timeout do laço) — sintoma (b) é o (a) visto do lado do botão.
- Sem botões: `send_with_html` tem fallback texto puro; continuações (`_continuacoes`) vão sem
  teclado; se a PRIMEIRA mensagem falha e a continuação vai, o dono vê mensagem sem botões.
  Também há o caminho `editMessageReplyMarkup` da varredura retirando teclado cedo demais?
- Não chega: janela anti-reenvio `_remote_ask_resend_block` (:5817, usada :7248 — pedido
  recente da MESMA cache_key já vencido suprime reenvio por 2*REMOTE_TIMEOUT), cache hit de
  decisão, lease/transporte indisponível (broker morto no híbrido), e o caso legítimo
  (decisão local não-remota). Com timeout de 60s, a janela anti-reenvio de 120s silencia
  pedidos repetidos — casa com o sintoma (d).
- Log novo já existe: `[REMOTE] pedido enviado: nonce=.. elapsed_ms=..` (SUB-07) — usar na
  investigação; store grava `sent_ts`.

## 2. Etapa 0 — Revalidação

1. Confirmar default atual: `rg -n "GATEKEEPER_REMOTE_TIMEOUT" gatekeeper/gatekeeper.py
   suite_core/ docs/` (60s?).
2. Reproduzir (a): enviar permissão com `GATEKEEPER_REMOTE_TIMEOUT=5` de env do processo do
   hook e observar a sequência enviado→expirado no log/telegram.
3. Reproduzir (d): dois pedidos da mesma cache_key dentro da janela anti-reenvio.
4. Coletar do `gatekeeper.log`/`gatekeeper.log.1` da máquina exemplos REAIS de cada sintoma
   (o log de envio novo + transições da store) antes de mexer.

## 3. Investigação

Para cada sintoma, fechar a causa com log/条 evidência (não corrigir no escuro):
- (a)/(b): prazo de 60s? reaproveitamento com deadline herdado curto? relógio?
- (c): enumerar TODOS os produtores de mensagem sem `reply_markup` no fluxo de permissão
  (fallback do send_with_html preserva teclado? continuações? edits da varredura).
- (d): distinguir os 4 sub-casos (anti-reenvio, cache, transporte morto, decisão local) e
  para cada um decidir: é bug ou é desenho que precisa de LOG/aviso melhor?

## 4. Desenho proposto (mínimo)

- **Default 200s**: `REMOTE_TIMEOUT` default "60"→"200" + docs/.env.example/config_registry +
  nota de que o env do dono já sobrepõe. Janela anti-reenvio derivada (2×) fica 400s — avaliar
  se mantém proporção ou vira teto próprio.
- (a)/(b): reaproveitamento não pode entregar prazo < N segundos restantes (ex.: se restam
  <10s, tratar como vencido JÁ no reaproveitamento e ir ao terminal sem enviar teclado morto).
- (c): fallback do envio SEMPRE leva o teclado; continuação nunca substitui a principal;
  guarda de teste para cada produtor.
- (d): cada supressão ganha log claro (`[REMOTE] suprimido: <motivo>`); anti-reenvio só
  suprime se o pedido anterior teve teclado ENTREGUE (sent_ts+message_id), nunca sobre
  `unsent` (já é assim — validar) nem sobre falha de transporte.

## 5. Guardas

- default 200s (teste lê o default sem env).
- reaproveitamento com resto < piso → ask local imediato, sem mensagem nova, teclado antigo
  retirado.
- fallback texto-puro carrega reply_markup.
- supressões logadas com motivo; transporte morto NUNCA conta como "enviado" para a janela.

## 6. Rito

ExitPlanMode; painel 3; suíte+harness; `install.py`; commit. Célula manual final: RD/RL no
modo legacy real com cronômetro (200s honrados).

## 7. Registro de Execução

**2026-08-18 — EXECUTADO.** Etapa 0 fechou as causas com evidência de log:

- **(a)/(b)**: default 60s < latência do classificador local (ollama 60-90s) → o
  PermissionRequest reaproveitava pedido JÁ VENCIDO (`_remote_ask_deadline = ts+TIMEOUT`) e a
  varredura marcava "Expirada" logo após a chegada. **Fix:** default 200s (código, registry —
  ladder ganhou "200" —, CONFIGURATION.md, teste do legado atualizado) + piso de reuso
  escalado `min(10s, TIMEOUT/20)`: resto menor → expira já, sem poll natimorto.
- **(c)**: teclado ficava só na PRIMEIRA mensagem; comandos longos punham continuações por
  último (a mensagem visível) sem botões. **Fix:** `send_with_html` invertido — continuações
  antes (best-effort), principal com teclado POR ÚLTIMO e incondicional; retorno/message_id
  continuam da principal (resolvedor/varredura intactos).
- **(d)**: 3 sub-causas confirmadas no log real — anti-reenvio com prazo curto (mitigado pelo
  200s; janela 400s agora documentada), transporte morto (época do broker derrubado, já
  tratado no SUB-08) e decisão local sem envio (desenho). Todas têm log próprio; sem código.

**Painel 3-0** (segurança/concorrência/compat; 2 notas de doc fechadas na hora: docstring do
módulo telegram_format + janela 400s no CONFIGURATION.md). Harness 760 OK, suíte completa
verde após ajustar 2 testes que fixavam o default antigo, install.py aplicado.
**Status: CONCLUÍDO.**

## 8. Conflitos

- P09/P11 constroem sobre este transporte — rodar P03 antes.
- P06 mexe no teclado; aqui só se garante que o teclado VIAJA — sem conflito direto.
