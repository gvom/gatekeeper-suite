# GATE-20261010-09 — Play e mod `gatekeeper-session` (Rodada 10, Fase 6)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 6. Depende das sondagens
([GATE-03](claude-code-GATE-20261010-03-sondagens-rodada-10.md)) e do registro de sessões
([GATE-06](telegram-miniapp-GATE-20261010-06-sessoes-vivas.md)).

## Pedido do dono

A tela principal deve indicar se a sessão está parada ou executando, de forma separada do
pausar/continuar. Deve haver um botão de play para continuar ou iniciar. A decisão do dono foi que o
play abre um sheet com o texto "continue" já preenchido e editável.

## Desenho

**Indicador.**
- Vem do registro de sessões vivas (Fase 3): `activity` = `busy`, `idle` ou `waiting`.
- "Iniciar" uma sessão nova é o botão "+" (Fase 7). Sessão fechada sai da home.

**Entrega do prompt.**
- A API da Mini App não consegue escrever no terminal de outra sessão. Quem entrega é o **mod
  `gatekeeper-session`** (Claude Mods, 2.1.287), que roda dentro de cada sessão.
- O mod lê a pasta `inbox/<sid>/` a cada 2s e chama `$.prompt.submit`.
- O `$.prompt.submit` está documentado. O socket `CLAUDE_CODE_MESSAGING_*` não está, e o token dele
  ficaria legível pelo agente.

**Assinatura das entradas.**
- `mac = HMAC-SHA256(chave, "inbox-v1|sid|ts|nonce|kind|text")`.
- A chave é `gatekeeper_secret.key`, que o agente não consegue ler (regra de deny no Read).
- A separação de domínio impede que o `HMAC(sid)` do estado autônomo valha como entrada de inbox.
- O mod rejeita:
  - entrada de outra sessão;
  - entrada com mais de 120s;
  - nonce já consumido, guardado em `$.store` por 10 min;
  - texto acima de 8 KB;
  - `kind` diferente de `play` e `link`;
  - chave ausente.
- O mod não tem `fs.delete`. Quem apaga as entradas vencidas é a API, a cada nova escrita.

**Como cada tipo é entregue.**
- `play` sai com `asUser: true`: é o dono digitando de longe.
- `link` (Fase 8) sai com `asUser: false` e um envelope que diz que a mensagem não é pedido do dono.

**Quando o mod fica parado.** Em `claude -p` (`isInteractive: false`) não há polling. Isso cobre
também o fallback headless do próprio gatekeeper.

## O que mudou

| Arquivo | Mudança |
|---|---|
| `mods/` (novo) | Marketplace `gatekeeper-suite-mods` com o plugin `gatekeeper-session`. `hooks/register.mjs` traz `verifyEntry`, `linkEnvelope`, `configDir`/`inboxDir` e o `register`. `claude plugin validate` passa. |
| `suite_core/session_inbox.py` (novo) | `post(sid, kind, text)` limpa caracteres de controle, assina, grava de forma atômica, faz o GC (>120s) e devolve hash e tamanho para a auditoria. Sem chave, devolve `InboxError("no_key")`. |
| `suite_core/miniapp/routes_sessions.py` | `POST sessions-prompt/<sid>`. Só vale para sessão `idle`: devolve 409 com a sessão trabalhando e 404 com ela fechada. O texto tem até 4 KB. A telemetria `miniapp_session_prompt` leva origem `miniapp-dono`, hash e tamanho, nunca o texto. |
| `suite_core/session_mod.py` (novo) | Copia o mod para `<config>/gatekeeper-suite/mods/` (guard_state), registra o marketplace e instala o plugin no escopo de usuário pela CLI oficial. O desinstalador só chama a CLI se o mod estiver instalado. |
| `install.py` / `uninstall.py` | Passo pós-transação que não desfaz a instalação se falhar. Flag `--skip-session-mod`. |
| `package.json` | `mods/` entra no pacote. `npm test` roda também `tests-node/*.test.mjs`. |

**Desvio do plano.** O `prependPlugins` não foi usado. O managed exige que o plugin "conte como da
organização", e a ordem só importa para mods que decidem permissões, o que este não faz. O mod é
instalado no escopo de usuário nos dois modos. A proteção contra adulteração vem do `guard_state`
na pasta copiada.

## Verificação

**`tests-node/mod_session.test.mjs` (10 testes)**
- entrada válida;
- assinatura errada, texto adulterado, outra sessão, expirada, consumida e sem chave;
- `HMAC(sid)` não vale;
- `kind` e tamanho;
- envelope;
- play entregue uma vez com `asUser:true`;
- link com `asUser:false`;
- `claude -p` sem polling;
- sem chave, sem entrega.

**`tests/test_session_play.py` (8 testes)**
- rota 200, 409 e 404;
- texto inválido devolve 400;
- caracteres de controle removidos;
- sem chave devolve 503;
- auditoria sem o texto;
- **contrato**: o Python assina e o mod aceita, e os dois resolvem o mesmo diretório.

**`tests/test_session_mod_install.py` (6 testes)**
- cópia e CLI;
- sem CLI;
- marketplace já registrado;
- desinstalar sem instalação;
- desinstalar remove a pasta;
- pasta do mod é guard_state.

Regressão: `test_installer` e `test_uninstall` verdes. `npm test` e `verify-npm-package` passam.

**Para o gate ao vivo (Fase 11):** `$.prompt.submit` numa sessão interativa ociosa. A sondagem só
pôde exercitá-lo em `claude -p`.
