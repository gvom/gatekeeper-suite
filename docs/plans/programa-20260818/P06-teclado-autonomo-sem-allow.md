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

(vazio)

## 8. Conflitos

- **P02 primeiro** (cabeçalho/estado na mensagem). P03 (entrega) independente mas ambos tocam
  o laço de pesca — se rodarem próximos, re-rodar a suíte inteira entre eles.
