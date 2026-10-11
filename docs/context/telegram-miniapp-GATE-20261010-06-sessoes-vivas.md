# GATE-20261010-06 — A home lista só as sessões abertas agora (Rodada 10, Fase 3)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 3.
**Sondagem:** [GATE-20261010-03](claude-code-GATE-20261010-03-sondagens-rodada-10.md).

## Pedido do dono

A tela principal mostrava uma sessão que já não estava aberta: sem terminal e sem nada executando.
Ela deve mostrar só o que está aberto agora e se atualizar quando uma sessão fecha, reabre ou é
criada.

## Causas

1. A home listava **manifestos com fase aberta**, não sessões (`ManifestStore.open_runs()`). O
   manifesto sobrevive ao terminal fechado.
2. `open_runs()` ignorava `lifecycle`. Um manifesto `COMPLETED` ou `ABANDONED` com uma fase
   pendente continuava na lista.
3. O daemon chama `expire_interactions()` em todo manifesto aberto, de hora em hora. `_mutate`
   regravava mesmo sem mudança e carimbava `updatedAt`. Com isso, o filtro de 24h do dashboard e o
   `sweep_abandoned` (que espera 3 dias de mtime) nunca disparavam.
4. Sessão sem plano aprovado não tinha manifesto, então nunca aparecia.

## Desvio do plano (justificado pela sondagem)

O plano previa que o mod da suíte gravasse o registro. A sondagem 0.1 mostrou que o mod não expõe o
PID, e sem PID não dá para saber se o processo ainda vive.

A sondagem mostrou também que o Claude Code já mantém esse registro em
`<config>/sessions/<pid>.json`. Cada arquivo traz `sessionId`, `cwd`, `name`, `status`
(busy/idle), `kind`, `entrypoint` e `procStart`.

A fonte passou a ser esse registro, com `claude agents --json` (a interface documentada) como
fallback. O mod continua necessário para o play e para o link (Fases 6 e 8), e o instalador dele vai
junto com a Fase 6.

## O que mudou

**`suite_core/session_registry.py` (novo)**
- `live_sessions()` lê o registro do Claude Code.
- Um registro só vale se o PID estiver vivo **e** o processo tiver sido criado no `procStart`
  gravado. No Windows a conferência usa `GetProcessTimes`, com 1s de tolerância. Assim um PID
  reaproveitado por outro programa não ressuscita a sessão.
- Ficam de fora:
  - sessões `sdk-*`, como os observadores do claude-mem;
  - sessões em `background`;
  - pastas em `GATEKEEPER_MINIAPP_HIDE_CWD` (default `.claude-mem`).
- A leitura leva cerca de 37ms. O fallback `claude agents --json` leva 2–3s e tem cache de 4s.

**`suite_core/miniapp/routes.py`**
- `dashboard`, `sessions` e `sessions-pause/resume` partem do registro. O manifesto só acrescenta
  objetivo e fase.
- Campos novos: `name`, `cwd`, `activity` e `pending`. O `activity` vale `busy`, `idle` ou
  `waiting`, este quando há card aberto no inbox.
- Saíram o `_FRESCOR_ATIVO_S` e o `_idade_s` órfão. O `elapsedS` vem do `startedAt` do processo.

**`suite_core/run_manifest.py`**
- `open_runs()` ignora lifecycle fechado.
- `_mutate` não regrava quando a mutação devolve o mesmo objeto.

**`gatekeeper/gatekeeper.py`**
- `guard_state` cobre `gatekeeper-suite/{links,inbox,mods}/`, `gatekeeper-suite/live_flags.json` e
  `plugins/{cache,marketplaces}/gatekeeper-suite*`. É hard-stop nos três pisos.
- `runs/` continua fora, porque o Stop hook grava o manifesto por ali.

## Verificação

| Caso | Antes → depois |
|---|---|
| manifesto aberto sem processo | aparece → some |
| sessão viva sem manifesto | não aparece → aparece (`activity` busy) |
| manifesto `COMPLETED` com fase pendente | listado → não listado |
| `expire_interactions` sem mudança | `updatedAt` regravado → preservado |
| PID morto / PID reaproveitado (`procStart` errado) | — → fora |
| pausar sessão viva sem manifesto | 404 → 200 |
| Write ou `rm` em `links/`/`inbox/` nos 3 pisos | permitido → hard-stop |

- `tests/test_session_registry.py`: 14 testes. Com o código antigo, os 8 de rota e manifesto falham.
- `tests/test_miniapp_routes.py`: os helpers registram a sessão como viva. O teste do "zumbi" agora
  usa a regra nova: sem processo, a sessão fica fora.
- `gatekeeper/test_gatekeeper.py`: 852 OK / 0 FAIL.

**Pendente:** o frontend da home (polling de 5s, nome/pasta, chip de atividade) entra na passada de
UI das Fases 4–8.
