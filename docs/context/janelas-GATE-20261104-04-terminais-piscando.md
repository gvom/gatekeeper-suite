# GATE-20261104-04 — Terminais piscando durante o uso (alguns de `claude.exe`)

**Estado:** resolvido. Instalado em 05/11, serviços reiniciados (boot de 22/12). Vigia de 50s em 22/12:
nenhuma janela de console nova. O dono confirmou em 22/12, depois de usar a Mini App: não pisca mais.

**Relato do dono (2026-11-04):** terminais abriam por instantes e fechavam várias vezes, alguns
deles de `claude.exe`.

## Causa

Quatro serviços de fundo subiam com `DETACHED_PROCESS`:

| Serviço | Arquivo |
|---|---|
| API da Mini App | `suite_core/miniapp/api_process.py` |
| Túnel (cloudflared) | `suite_core/miniapp/tunnel.py` |
| Broker remoto | `suite_core/remote/broker_process.py` |
| Monitor do governor | `governor/monitor.py` (tinha `CREATE_NO_WINDOW` junto, mas `DETACHED_PROCESS` o anula) |

`DETACHED_PROCESS` deixa o processo **sem console**. Todo programa de console que ele roda ganha
então um console novo, visível. Os filhos que piscavam:

- `claude agents --json`: a API da Mini App roda a cada poll da home (`session_registry.live_sessions`). É o `claude.exe` frequente.
- `claude update`: o monitor do governor roda ao renovar o token.
- `claude -p`: revisores do painel de plano e resolvedor headless.
- `taskkill` ao parar serviços.

É o mesmo defeito já corrigido em `local_services` (commit a10a15b), nos outros serviços.

## Correção

O módulo novo `suite_core/no_window.py` tem duas funções:

- `service_kwargs()`: o serviço sobe com `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` e `STARTUPINFO` com `SW_HIDE`. O console é oculto, e os filhos o herdam.
- `run_kwargs()`: `CREATE_NO_WINDOW` para chamadas curtas. Fica como proteção extra mesmo que o pai não tenha console.

Onde cada uma é usada:

- **`service_kwargs()`** nos quatro serviços da tabela.
- **`run_kwargs()`** em:
  - `session_registry._from_agents_cli`;
  - `governor/metrics._refresh_token`;
  - `plan_review/reviewers._run_subprocess`;
  - `managed_settings.installed_claude_version`;
  - os `taskkill` de monitor, api_process, tunnel e local_services.
- **Inline** no hook `gatekeeper.py` (headless) e em `governor_barrier._git`, porque o hook não pode depender de `suite_core`.

`session_spawn` (botão "+") **continua** abrindo um Windows Terminal: é intencional. O instalador e
o CLI também continuam como estão, porque são interativos.

## Prova

Uma sonda (`probe_child.py`) consultou `GetConsoleWindow`/`IsWindowVisible` num filho de console:

| Pai | Filho sem flag | Filho com `run_kwargs` |
|---|---|---|
| Antigo (`DETACHED_PROCESS`) | console visível | sem janela |
| Novo (`service_kwargs`) | sem janela | sem janela |

`tests/test_no_window.py` tem 5 testes: flags dos serviços sem `DETACHED`, `claude agents` e o revisor headless.

## Para valer

Reinstalar como admin. Os serviços já rodando continuam com as flags antigas até reiniciarem.
Há dois caminhos:

- reiniciar o PC;
- ou rodar `gatekeeper-suite governor restart`, depois `gatekeeper-suite miniapp stop -y` e `gatekeeper-suite broker stop -y`. O daemon do governor sobe os dois de novo, já com as flags novas.

**Conferir:** usar a Mini App (home aberta) por alguns minutos sem nenhuma janela piscando.
