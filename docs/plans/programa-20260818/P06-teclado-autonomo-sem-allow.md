# P06 — Teclado: botões de estado sem allow + re-edição in-place + cores padrão (tópico 7)

## 1. Contexto

**Dono:** os botões do modo autônomo/piso hoje fazem `Allow + <ação>` — quer separar: decisão
terminal fica SÓ com **Allow / Deny / Local**; os botões de autônomo/piso apenas MUDAM O ESTADO
(ativar/desativar/subir/descer piso) **sem decidir a permissão**, e a MESMA mensagem re-edita o
teclado para refletir o novo estado (ex.: clicou "Autônomo" → o teclado vira o de
piso±/cancelar-autônomo, como apareceria hoje só na próxima permissão). Cores: botões de
estado (autônomo/pisos) SEM style (padrão); cores continuam só em Allow/Deny/Local.

Fatos ancorados: `_permission_keyboard` monta linhas com `A` (ativar), `U` (subir), `B`
(baixar), `C` (cancelar) — todos retornam `allow` hoje (callbacks retornam
"allow, [REMOTE] aprovado + ..."). O laço de pesca consome o nonce via CAS
pending→answered ao decidir. Rótulos em suite_core/i18n.py (`btn_auto_on`, `btn_floor_to`,
etc.) + fallback local no hook (teste compara chave a chave). `editMessageReplyMarkup` já é
usado pela varredura/fechamento.

Mudança estrutural: hoje TODO clique consome o nonce e encerra o laço. O novo desenho exige
cliques de ESTADO que NÃO consomem o nonce: aplicar o estado, `editMessageReplyMarkup` com o
teclado novo na mesma mensagem, `answerCallbackQuery` com o resultado, e o laço CONTINUA
esperando allow/deny/local até o prazo.

## 2. Etapa 0 — Revalidação

1. Confirmar comportamento atual: rg `"A": "outcome_auto"` e os retornos `return "allow",
   "[REMOTE] aprovado + modo autonomo..."` — ainda decidem allow?
2. Verificar se P02 já rodou (cabeçalho com sessão/estado) — re-ancorar o teclado se sim.

## 3. Investigação

- O laço de pesca (getUpdates loop): hoje qualquer callback com nonce válido entra no CAS.
  Mapear onde inserir o desvio "código de estado → aplica, edita teclado, continua o laço"
  SEM tocar o CAS dos códigos terminais (a/d/l) — o CAS continua sendo o portão da decisão.
- Prazo: clique de estado NÃO estende o deadline (ou estende? decidir: NÃO estende — o prazo é
  da decisão; registrar).
- Replays: clique de estado repetido é idempotente (aplicar de novo = no-op com ack).
- Rótulos: novos textos sem "Allow +" (`🤖 Autônomo`, `⬆ piso balanced`, `🚫 sair do
  autônomo`) em i18n.py + fallback espelhado (o teste chave-a-chave obriga).

## 4. Desenho proposto (mínimo)

- Códigos `A/U/B/C` viram AÇÕES DE ESTADO: no laço, ao receber um deles com nonce válido e
  estado `pending`: aplicar (`_apply_autonomous`/`_raise_floor`/`_lower_floor`),
  `answerCallbackQuery` com o resultado curto, `editMessageReplyMarkup` com
  `_permission_keyboard(nonce, session_id)` RECOMPUTADO, `continue` no laço (offset avança).
  Nonce NÃO é consumido; nenhum retorno de decisão.
- Teclado: linha 1 fixa Allow(success)/Deny(danger)/Local(primary); linhas de estado SEM
  style, textos sem "Allow +". Estado ativo → linhas de piso± e sair; inativo → linha única
  "Autônomo".
- Desfechos (`_REMOTE_OUTCOME`) dos códigos de estado saem do fechamento da mensagem (não há
  mais desfecho de decisão para eles); o fechamento final continua allow/deny/local/expirada.
- Compat: mensagens ANTIGAS no chat com botões "Allow + Autônomo" (callback A) passam a só
  mudar estado — comportamento muda para clique em mensagem velha. Aceito e documentado no
  desfecho do ack ("estado aplicado; decida com Allow/Deny/Local").

## 5. Guardas

- clique `A` → estado ativo + teclado re-editado + laço segue vivo + nonce ainda pending
  (teste com transporte fake registrando editMessageReplyMarkup).
- clique `U`/`B` idem com piso movido; repetido = idempotente.
- allow após `A` na mesma mensagem → decisão allow E autônomo ativo.
- deny após `A` → deny E autônomo ativo (estado não é revertido pela decisão).
- prazo NÃO estendido por clique de estado (relógio fake).
- styles: só a/d/l têm style; estado sem style (teste na estrutura do teclado).
- i18n: fallback espelhado (teste existente chave a chave cobre).

## 6. Rito

ExitPlanMode; painel 3 (concorrência: laço/CAS!); suíte+harness; `install.py`; commit.
Célula manual: sequência real A→U→allow numa permissão viva.

## 7. Registro de Execução

- 2026-08-19: Etapa 0 revalidada — A/U/B/C ainda retornavam allow e consumiam o nonce via
  CAS; P02 já rodara (desfecho com escopo no callback A). Confirmado que o modo híbrido
  delega ao MESMO laço (`_remote_ask_hybrid` → `_remote_ask_legacy` com o broker como
  transporte) e o broker não interpreta códigos — um único ponto de mudança.
- 2026-08-19: **Implementado.** Laço de pesca: A/U/B/C interceptados ANTES do CAS —
  aplicam estado (`_apply_autonomous`/`_raise_floor`/`_lower_floor` sobre valor RELIDO),
  `answerCallbackQuery` com resultado + escopo (P02) + "Decida: Allow/Deny/Local",
  `editMessageReplyMarkup` com `_permission_keyboard` recomputado (helper novo
  `_remote_edit_keyboard`, "message is not modified" benigno) e `continue` — nonce não
  consumido, prazo NÃO estendido (decidido e registrado: o deadline é da decisão).
  Replay: o CAS não protege mais códigos de estado e o reuso de poll relê updates com
  offset=0 — dedup persistente por callback_query id (`_remote_ask_mark_state_click`,
  `state_cbs` cap 20 na entry, transação única sob o lease da store). Pós-CAS só trata
  a/d/l + desconhecido; desfechos de estado removidos de `_REMOTE_OUTCOME_KEYS` e dos
  catálogos i18n (espelho `_FALLBACK_PT` + suite_core/i18n.py + snapshot LITERAIS_PT).
  Rótulos sem "Allow +" (`🤖  Autônomo`, `{icon}  piso {floor}`, `🚫  Sair do autônomo`);
  styles só em Allow/Deny/Local (A e C perderam `primary`). D12: tradução de outcome
  A/U/B/C mantida só como compat de entries gravadas antes do upgrade. Compat de mensagem
  antiga documentada no docstring do teclado.
- 2026-08-19: Verificação — harness 793 OK / 0 FAIL (seção callback reescrita para a
  nova semântica: estado não decide, U+allow, deny após A não reverte estado, replay do
  mesmo clique, prazo não estendido, teclado re-editado, ack com escopo; dublê corrigido
  para não deixar o getUpdates de descarte engolir o primeiro clique); suíte 1506 passed.
- 2026-08-19: Painel 3 (concorrência laço/CAS): APROVADO-COM-RESSALVAS. Incorporadas as
  duas acionáveis: (1) TOCTOU do re-edit — releitura do estado da entry antes de
  `editMessageReplyMarkup`, pulando se não-`pending` (não recolocar teclado morto em
  mensagem já resolvida); (2) ack honesto — `_remote_ask_mark_state_click` devolve causa
  ("aplicar"/"duplicado"/"resolvido"/"indisponivel") e lease ocupado responde "toque de
  novo" em vez de fingir dedup. Registradas como limitação conhecida/aceita: cap 20 do
  `state_cbs` (pior caso: um passo extra de piso, clampado e visível) e o lost-update
  pré-existente do SESSION_FILE sem lock (anterior ao P06, dois escritores simultâneos —
  na prática o lease de poll deixa um poller só). `install.py` aplicado à cópia viva.
  Pendente do dono: célula manual A→U→allow numa permissão viva.

## 8. Conflitos

- **P02 primeiro** (cabeçalho/estado na mensagem). P03 (entrega) independente mas ambos tocam
  o laço de pesca — se rodarem próximos, re-rodar a suíte inteira entre eles.
