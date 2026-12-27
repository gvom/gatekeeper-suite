# GATE-20261227-01 — Modo da sessão: um lugar que responde

**Estado:** implementado; gate ao vivo pendente (2026-12-27).

## Pedido

Guarda, hook de parada, Mini App e revisão de plano devem dar a mesma resposta para "qual é o modo desta sessão?".

## Causa

A precedência (política do projeto, sessão, formato antigo, padrão) está escrita em mais de um lugar:

| Quem pergunta | Consulta a política do projeto |
|---|---|
| `gatekeeper.py` (`_is_autonomous`, `_auto_floor`, `_is_total`) | sim |
| `suite_core/miniapp/routes_sessions.py` (`auto_state`) | sim, reescrita |
| `plan_review/autonomy.py` | sim, importando o guarda inteiro |
| `stop_verifier.py` (`_owner_choice`, `_total`, `_ask_owner`) | **não** |

- Projeto que fixa Autônomo ainda pode receber pergunta do hook de parada; projeto que fixa Manual pode deixar de receber. Lido no código, reproduzido em teste nos dois sentidos antes da mudança.
- `env_snapshot.reconcile()` só roda no guarda: piso padrão trocado no meio da sessão não chega ao hook de parada.
- Política ilegível é ignorada sem aviso (`load_project_policy` devolve `None`, igual a "não existe").

## Mudança

- Um module novo em `suite_core` recebe a sessão e a pasta e devolve o modo (Manual, Autônomo ou Autônomo total), se está fixado e a origem.
- Os quatro chamadores passam a usá-lo. No `gatekeeper.py` muda só o miolo das funções que respondem o modo; o arquivo não é dividido.
- Política que existe e não pode ser lida vale Manual, com aviso ao dono. Ausência de política continua valendo o modo da sessão.
- O piso padrão é o que está em vigor agora, não o do início da sessão.
- Sem o pacote `suite_core`, o guarda responde Manual.
- Na revisão de plano, leitura que falha continua deixando o painel consultivo.
- `scripts/harden_gatekeeper.py` exige trechos literais do código atual: a garantia passa a ser conferida no lugar novo, sem deixar de existir.

## Testes

- Reproduzir primeiro o caso do hook de parada, nos dois sentidos; deve falhar antes da mudança.
- Uma tabela de precedência no module: política ausente, fixando Manual, fixando Autônomo, só com piso, `strict` antigo e ilegível; sessão ligada, desligada, com assinatura inválida e no formato antigo.
- Um teste de ligação por chamador. Casos de precedência repetidos por chamador saem depois que a tabela os cobrir.

## Risco

Médio a alto: decide quem é consultado. Toda falha de leitura tem de cair no lado restrito.

## Aceite

- [x] Os quatro chamadores dão a mesma resposta em toda a tabela.
- [x] Política ilegível: Manual, com aviso no início da sessão e nos pedidos ao dono.
- [x] Suíte completa e autoteste sem falhas.
- [ ] (gate) Em projeto com modo fixado, o fim do turno respeita o modo.

## Execução

- `suite_core/session_mode.py` (`resolve`) responde aos quatro chamadores. Uma tabela em `tests/test_modo_da_sessao.py` confere que todos dão a mesma resposta.
- Valor desconhecido na política (`"floor": "balancd"`, `"autonomous": "false"`) conta como ilegível.
- Registro de modos corrompido vale Manual. Antes, o formato antigo podia religar uma sessão desligada.
- Os dois arquivos do formato antigo são lidos do mesmo jeito por todos; o hook de parada e a Mini App liam só um e ignoravam o piso.
- O retrato do ambiente renova o carimbo a cada sessão: configuração parada há mais de uma semana o invalidava.
- O autoteste do guarda roda sem `suite_core`; passou a conferir que isso vale Manual e a ler o modo com o pacote, como na instalação.
