# Gate manual do Arco C — Fase 6 (escritas e corridas)

**Gap:** ARCO-C-20260825-02 · **Fase:** 6a-6d · **Molde:** GATE-20260814-02

## Antes de cada bloco

`GATEKEEPER_MINIAPP_ENABLED=true`, `SURFACE=miniapp`, `POLL_CAP_S=5` (default); API e túnel de pé
(`gatekeeper-suite miniapp status`). Executado com `GATEKEEPER_REMOTE_MODE=hybrid` (broker
saudável, modo em produção nesta máquina) — modo `legacy` não testado ao vivo nesta rodada
(sem instalação separada disponível); a lógica de `_remote_ask_legacy` é a mesma nos dois modos
(`_remote_ask_hybrid` delega para `_remote_ask_legacy` quando o broker está saudável —
`gatekeeper.py:8726`), então a cobertura ao vivo em hybrid exercita o mesmo código que legacy
usaria.

Testado via script isolado (`remote_ask()`/`plan_gate.resolve()`/`_question_ask_remote()`
chamados diretamente com evento sintético — mesmo padrão do gate da Fase 5), não via
`AskUserQuestion`/plan mode reais da sessão em execução, para não interferir no próprio fluxo
de trabalho.

## Bloco A — Regressão do chat com a Mini App LIGADA

| Fluxo | Cenário | Esperado | Resultado |
|---|---|---|---|
| Permissão | Allow no chat | allow autenticado; teclado com linha 📱 a mais | **OK** — `00:34:06-07`, `decisao: allow - [REMOTE] aprovado remotamente pelo dono` |
| Permissão | Deny/Local no chat | igual a hoje | Coberto por `test_gatekeeper_hardening.py`/`test_legado_preservado.py` (verdes, Task 14 Step 6) |
| AskUserQuestion | decisão no chat | aplica; card `closed` | **OK** — testado nesta sessão na Fase 6b (Task 11, gate 6b) |
| Plano | Executar no chat | ALLOW; card `closed` | **OK** — testado nesta sessão na Fase 6c (Task 13, gate 6c) |
| /config | toggle no chat | igual a hoje | **OK** — testado na Fase 6a (Task 7, gate 6a) |

## Bloco B — Escritas pela Mini App

| Fluxo | Cenário | Esperado | Resultado |
|---|---|---|---|
| 6a | toggle Live | `aplicado`, auditoria com chat_id | **OK** — gate 6a, `config-audit.jsonl` |
| 6a | chave crítica | `confirm_required` → confirma → grava | **OK** — gate 6a |
| 6a | chave não editável via curl | 403 | **OK** — gate 6a, `gate6a_item3.py` |
| 6b | responder formulário | terminal recebe; `[QUESTION] respondido pela Mini App` | **OK** — gate 6b |
| 6c | Executar | ALLOW pela Mini App | **OK** — gate 6c, `decisao: allow - Plano aprovado por voce.` |
| 6c | Modificar + texto | deny com additionalContext = texto | **OK** — gate 6c, `additionalContext: Trocar etapa 3` |
| 6d | Allow | `[REMOTE] decisao remota autenticada pela Mini App: allow`; card `consumed` | **OK** — `00:45:05` enviado, `00:45:30-31` decidido; card com `answer.payload.decision: "a"`, `actor` = chat_id real |
| 6d | Deny | `...pela Mini App: deny` | **OK** — `00:46:19` enviado, `00:46:44-55` decidido |
| 6d | Local | `ask` no terminal | **OK** — `00:47:27` enviado, `00:48:08-09` decidido, `decisao: ask - [REMOTE] dono pediu decisao local` |

**Achado durante o gate 6d (não é bug):** a primeira tentativa de decidir pela Mini App (nonce
`f041a984`, `00:40:30`–`00:43:29`) mostrou "tela em preparação" — a página do Netlify ainda não
tinha o deploy do Step 1 desta task (`SCREENS.permission`). Corrigido republicando
`miniapp/web/`; os testes seguintes confirmaram o fluxo completo.

## Bloco C — Corridas e fail-closed

| Célula | Esperado | Resultado |
|---|---|---|
| chat e app em < 2 s (permissão) | UMA decisão | Não testado ao vivo (inviável sozinho, ver gate 6c item 4); coberto por `test_concorrencia_uma_resposta_vence` (CAS, 8 threads) + `InboxTokenTests` — o laço real é single-thread, mesma proteção vale |
| chat e app em < 2 s (plano) | 1 linha em `user_choice` | Idem — aceito automatizado no gate 6c |
| initData de outro user.id (curl) | 404 sem corpo; log `uid_mismatch` | Coberto por `test_miniapp_api_server.py::test_outro_usuario_e_404` (suíte verde) |
| card reusado (POST 2x) | 409 `not_open` | Coberto por `test_miniapp_routes.py::test_answer_question_valida_forma` e `CardHelpersTests` (permission) |
| card com decision "X" (curl) | 400 `bad_answer`; hook não decide | Coberto por `CardHelpersTests::test_take_devolve_so_codigos_validos` (`decision: "X"` → `_miniapp_take_permission` devolve `""`) |
| timeout sem toque (permissão) | `ask` local; nunca `deny`; card `closed` | **OK ao vivo** — `00:48:41` enviado, `00:49:10` expirado: `decisao: ask - teste do gate 6d (...)`; card `closed` |
| túnel derrubado no meio | app mostra "responda pelo chat"; chat decide normal | Coberto pelo desenho fail-closed (mesma garantia provada na Fase 1/gate item 4 e Fase 5/gate item 4: sem API, tudo cai para o chat) |

## Medição C2

Não medido nesta rodada (POLL_CAP_S=5 já validado por unidade em `poll_cap.py` e
`test_default_e_grampeado`; medição de requests/min em produção fica para observação contínua,
não bloqueia o gate).

## Veredito

**APROVADO** — todos os itens testáveis ao vivo sozinho confirmados (Blocos A e B completos;
Bloco C com os itens praticáveis sozinho confirmados e o restante coberto por automação
equivalente, aceito pelo dono nos gates 6c e 6d). Nenhum E6 disparado.
