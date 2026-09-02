# Escalações — Arco C Telegram Mini App

Formato e gatilhos: ver `2026-08-25-telegram-miniapp-00-mestre.md` §"Protocolo de escalonamento".

## ESC-20260825-01 — Plano 02 Task 14 (Fase 6d) — RESOLVIDA (pré-execução)
**Gatilho:** E3 (duas interpretações do spec para o mecanismo da permissão pela Mini App).
**Opções:** A) API grava card `permission`; laço de permissão consome e executa o CAS (uma autoridade, sem import cruzado). B) API chama `_remote_ask_cas` direto + patch `gatekeeper.py:8406-8411` (frente 2 §3.2 literal; exige extrair store para `suite_core/ask_store.py`).
**Decisão (Fable 5, 2026-08-25):** **A.** Spec §2 C1, G15 e roadmap 6d reescritos. Plano 02 Task 14 segue como escrito.

## ESC-20260826-01 — Plano 00 Task 6 (Fase 2) Step 5
**Gatilho:** E1 (teste pré-existente falha após a mudança; correção não é óbvia em 1 tentativa).
**O que vi:**
```
tests/test_config_groups.py::TestTamanhoDaTela::test_nenhum_grupo_e_grande_como_a_categoria_era
AssertionError: 14 not less than or equal to 12 : remoto: maior grupo com 14
```
O teste (pré-existente, não criado por este arco) garante que nenhum subgrupo de uma categoria subdividida (`SUBDIVIDED`) ultrapasse 12 chaves — é o teto de legibilidade da tela paginada do `/config` no Telegram (`PAGE_SIZE = 8` em `governor/config_ui.py`; ver docstring do teste: "o maior grupo é muito menor que a categoria"). Com as 5 chaves da Task 6 (`API_PORT`, `API_URL`, `TUNNEL`, `INITDATA_MAX_AGE`, `POLL_CAP_S`) somadas às 9 da Fase 1, o subgrupo `remoto/miniapp` tem 14 chaves — acima do teto.

**O que o plano pedia:** Task 1/Task 2 do plano 00 definem UM subgrupo flat `"miniapp"` para toda chave `GATEKEEPER_MINIAPP_*` (regra única em `config_groups._RULES`, testada por `test_toda_chave_miniapp_cai_no_subgrupo_miniapp`). O plano não antecipa dividir esse subgrupo nem menciona o teste `test_nenhum_grupo_e_grande_como_a_categoria_era`. §3 do spec lista as 14 chaves (9 Fase 1 + 5 Fase 2) sem indicar agrupamento interno.

**Opções que enxergo:**
A) Dividir `remoto/miniapp` em sub-subgrupos (a arquitetura de `config_groups`/`config_ui` já suporta caminhos aninhados tipo `provedor/ollama` — ver `_build_group_catalog`). Ex.: `miniapp/geral` (ENABLED, STATIC_URL, SURFACE) + `miniapp/fluxos` (6 chaves FLOW_*) + `miniapp/hospedagem` (API_PORT, API_URL, TUNNEL, INITDATA_MAX_AGE, POLL_CAP_S) — maior grupo fica com 6, dentro do teto. Custo: muda a regra de `_RULES` (regex por sufixo em vez de prefixo único) e o texto "Mini App" vira 3 telas em vez de 1; toca `LABELS`; testes da Fase 1 (`test_toda_chave_miniapp_cai_no_subgrupo_miniapp`, que hoje espera `"miniapp"` plano) precisam mudar de asserção — não é E4 (não toca `gatekeeper.py`), mas reabre o commit da Task 2.
B) Ajustar o teto do teste pré-existente (12 → 14, ou tratar `miniapp` como exceção documentada) — mais simples, mas é o padrão "corrigir dívida/enfraquecer teste existente" que a Global Constraint 10 e a regra do dono ("não enfraquecer os testes de snapshot") desaconselham por default; aqui o teste não é de snapshot de payload, é de UX da tela, mas ainda é um teste pré-existente não relacionado ao arco.
C) Mover as 5 chaves de hospedagem/segurança para fora do subgrupo `miniapp` (ex.: ficam soltas em `remoto` sem subcategoria, ou criam categoria própria) — contradiz `_RULES` como escrito na Task 2 (regex `^GATEKEEPER_MINIAPP_` pega todas) e exigiria regra mais específica; divide a "vitrine" Mini App em telas inconsistentes.

**Estado do worktree:**
```
 M CHANGELOG.md
 M docs/context/INDEX.md
 M docs/superpowers/plans/2026-08-25-telegram-miniapp-00-mestre.md
 M suite_core/config_help.py
 M suite_core/config_help_en.py
 M suite_core/config_registry.py
 M suite_core/config_registry_en.py
 M tests/test_miniapp_registry.py
```
(Task 6 código completo e com teste da própria task verde — 14 passed; só a suíte inteira acusa o teto de UX. Nada commitado desta task ainda.)

**Decisão (Fable 5, 2026-08-26): A** — dividir `remoto/miniapp` em três sub-subgrupos aninhados, dentro da própria Task 6.

Por quê:
- **B rejeitada:** enfraquecer teste pré-existente sem motivo forte viola a Global Constraint 10 e o princípio do dono. O teto de 12 existe exatamente para impedir o que 14 chaves causam: 2 páginas (`PAGE_SIZE = 8`) onde "dá para paginar, não dá para encontrar" (docstring de `config_groups.py`).
- **C rejeitada:** espalha as chaves da Mini App por telas inconsistentes e contradiz o spec §3 ("subgrupo `miniapp`") e a regra única da Task 2.
- **A escolhida:** a arquitetura já suporta e já USA aninhamento — `provedor/ollama` em `backends` é precedente real (`config_groups.subcategory_for`, `config_ui._build_group_catalog`: "profundidade não custa byte nenhum, o que é o que permite sub-subcategoria"). O topo de `remoto` continua com um único botão `Mini App` (o filho de nível 1 segue sendo `miniapp`), então o spec §3 permanece verdadeiro no nível visível; só a navegação ganha um nível, igual a `Por provedor › Ollama`. Nenhum teste pré-existente é enfraquecido; `test_o_topo_de_cada_categoria_cabe_numa_tela` continua verde (topo de `remoto`: miniapp, hibrido, credenciais, canal, live = 5 ≤ 8).

Agrupamento decidido (maior grupo = 6, dentro do teto de 12 e de uma página de 8):

| Caminho | Chaves (9+5 = 14) | Rótulo pt / en |
|---|---|---|
| `miniapp/geral` | `ENABLED`, `STATIC_URL`, `SURFACE` (+ qualquer `GATEKEEPER_MINIAPP_*` futura sem regra própria — catch-all) | `Geral` / `General` |
| `miniapp/fluxos` | `FLOW_NOTIFY`, `FLOW_STATUS`, `FLOW_CONFIG`, `FLOW_PLAN`, `FLOW_QUESTION`, `FLOW_PERMISSION` | `Fluxos` / `Flows` |
| `miniapp/hospedagem` | `API_PORT`, `API_URL`, `TUNNEL`, `INITDATA_MAX_AGE`, `POLL_CAP_S` | `Hospedagem e seguranca` / `Hosting and security` |

Regras em `_RULES` (primeira que casa vence; catch-all por último para chave futura não cair em `outros`):
```python
("remoto", r"^GATEKEEPER_MINIAPP_FLOW_", "miniapp/fluxos"),
("remoto", r"^GATEKEEPER_MINIAPP_(API_PORT|API_URL|TUNNEL|INITDATA_MAX_AGE|POLL_CAP_S)$",
 "miniapp/hospedagem"),
("remoto", r"^GATEKEEPER_MINIAPP_", "miniapp/geral"),
```

Consequências autorizadas (correção de task anterior dentro da Task 6, documentada aqui):
- `tests/test_miniapp_registry.py::MiniAppGroupTests.test_toda_chave_miniapp_cai_no_subgrupo_miniapp` passa a afirmar `subcategory_for(...).startswith("miniapp/")` — não é enfraquecimento: a garantia (toda chave Mini App mora sob o guarda-chuva `miniapp`, nunca em `outros`) fica igual ou mais forte com o agrupamento exato testado.
- Spec §3 (linha "Categoria `remoto`, subgrupo `miniapp`") ganha a nota dos sub-subgrupos.
- Task 6 do plano 00 ganhou o Step 4b com o passo a passo (ver plano mestre).

## ESC-20260902-01 — Plano 02, verificação pré-Task-1 (interfaces do plano 01)
**Gatilho:** E2 (interface assumida do plano 01 ausente — o próprio plano 02 manda escalar: "Interfaces consumidas dos planos 00 e 01 (assumidas existentes — verificar com `grep` antes da Task 1; ausência → E2)").

**O que vi:**
```bash
$ grep -n "apiFetch\|function renderScreen\|id=\"app\"\|id='app'" miniapp/web/app.js miniapp/web/index.html
miniapp/web/app.js:90:  function renderScreen(ctx) {
```
Nem `apiFetch` nem `id="app"` existem em lugar nenhum. `renderScreen` existe, mas com assinatura `renderScreen(ctx)` — não `renderScreen(screen, params)`.

O que existe de fato (plano 01, Tasks 1 e 10, já commitado e gateado — GATE-20260901-01/02):
- `miniapp/web/index.html`: `<main id="screen" aria-live="polite">`, não `<main id="app">`.
- `miniapp/web/app.js`: função interna `api(ctx, method, path, body)` (não `apiFetch(path, {method, body})` — ordem de argumentos e assinatura diferentes); roteador `renderScreen(ctx)` que despacha por `window.GK_SCREENS[ctx.screen]`, não por um `case` dentro da própria função nem por `renderScreen(screen, params)`.
- `miniapp/web/screens_read.js`: telas se registram como `window.GK_SCREENS.status = function (ctx, root, h) {...}` e `window.GK_SCREENS.config = function (ctx, root, h) {...}`, com `h = {el, clear, api, L, fallback}` — nunca usam `document.createElement`/`textContent` direto sem o helper `h.el`, nem `innerHTML`.
- Handoff do plano 01 (linha final do arquivo `2026-08-25-telegram-miniapp-01-fases-3-4.md`) documenta EXPLICITAMENTE esta interface como o que o plano 02 deveria consumir: `"window.GK_SCREENS[<screen>] = function (ctx, root, h) com h = {el, clear, api, L, fallback} e ctx = {screen, card, api, who}"`.

**O que o plano 02 pedia:** §"Interfaces consumidas dos planos 00 e 01" (linha 36) e as Tasks 4, 7, 11, 13, 15 (todas as tasks que tocam `miniapp/web/app.js`) assumem `apiFetch(path, {method, body})`, `renderScreen(screen, params)` com `case` interno, e `document.getElementById("app")`. Nenhuma dessas três coisas existe. A divergência não é uma linha isolada — é a MESMA suposição errada repetida em 5 tasks (grep completo: linhas 36, 621, 624, 654, 671, 1030-1040, 1079, 1086, 1913-1959, 2229-2276, 2517-2543). Task 7 (linha 1033) já antecipa e autoriza divergência de NOMES DE CAMPO em `renderConfig` ("não é E2 — é JS do próprio arco"), mas não cobre esta divergência estrutural (roteador inteiro, helper de fetch, elemento raiz).

**Opções que enxergo:**
A) Adaptar todas as Tasks 4/7/11/13/15 para o padrão real já entregue e gateado: registrar cada tela nova em `window.GK_SCREENS.<nome> = function (ctx, root, h) {...}`, usar `h.api(ctx, method, path, body)` no lugar de `apiFetch`, usar `h.el`/`h.clear` no lugar de `document.createElement`/`textContent` solto, e nunca referenciar `#app` (a raiz é sempre o `root` que `renderScreen` já passa, que é `#screen` limpo). Nenhum código do plano 01 muda; cresce só `screens_read.js` (ou um novo arquivo de telas de escrita) com mais entradas em `GK_SCREENS`. Consistente com o próprio Handoff do plano 01 (citado acima) e com o padrão `routes_read.register` → `routes.register_all` já usado no lado Python deste mesmo plano 02.
B) Reescrever a base de `app.js` (roteador, fetch, elemento raiz) para bater com a suposição do plano 02 (`apiFetch`, `renderScreen(screen, params)`, `#app`) — reabriria o commit `ff8e792` (Task 4 do plano 01) e potencialmente invalidaria o gate GATE-20260901-01/02 (testado ao vivo com a página publicada), sem nenhum ganho funcional visível — troca nomes por nomes.

**Estado do worktree:**
```
 M CHANGELOG.md
 M docs/superpowers/plans/escalations.md
```
(`CHANGELOG.md` já vinha modificado de sessões/commits anteriores, não relacionado a este plano; `escalations.md` é este próprio bloco. Nenhuma mudança de código deste plano 02 foi feita — a checagem rodou antes da Task 1, como o próprio plano instrui.)

**Decisão (dono, 2026-09-02 — Fable 5 indisponível: erro 429, sem crédito de uso; Sonnet 5 aplicou a análise já registrada acima com autorização explícita do dono para decidir sem o Fable 5 desta vez):** **A** — adaptar as Tasks 4/7/11/13/15 do plano 02 ao padrão real (`GK_SCREENS`/`h.api`/`root` por parâmetro), sem tocar em nada do plano 01 (commits e gates GATE-20260901-01/02 já aprovados ao vivo, reabrir custaria retrabalho e risco de regressão sem ganho nenhum — B rejeitada).

Confirmado lendo `miniapp/web/app.js` linha a linha (não só o relato do achado): o padrão `GK_SCREENS` é genérico o bastante pro que o plano 02 precisa (nenhuma tela futura — plano/config-escrita/pergunta/permissão — exige algo que `ctx`/`root`/`h` não expressem).

Tabela de tradução (usar em toda task que citar a sintaxe antiga):

| Suposição do plano 02 (não existe) | Real (`miniapp/web/app.js`, já commitado) | Nota |
|---|---|---|
| `renderScreen(screen, params)` com `case` interno por tela | `window.GK_SCREENS.<tela> = function (ctx, root, h) { ... }` | Nenhum `case`: cada tela é uma entrada nova no objeto `GK_SCREENS` (mesmo padrão que `screens_read.js` já usa para `status`/`config`). `renderScreen(ctx)` já existe e já despacha por `ctx.screen` — não precisa mudar. |
| `document.getElementById("app")` | o parâmetro `root` que a própria função recebe | `root` já chega **limpo** (`clear()` já rodou); nunca buscar `#app` nem `#screen` direto de dentro da tela. |
| `params` (2º argumento de `renderScreen`, ex. `params.card`) | `ctx.card` | `ctx` é montado por `parseHash()` (`{screen, card, api}`) mais `ctx.who` (resposta do `whoami`) depois do boot. Toda tela já recebe `ctx` inteiro como 1º argumento — não precisa de um `params` separado. |
| `apiFetch(path, {method, body})` retornando `Promise<{status, json}>` | `h.api(ctx, method, path, body)` retornando `Promise<json>` (resolve com o corpo já parseado; **rejeita** — não resolve com status — em qualquer resposta não-2xx, com `Error.message === 'http_' + status`) | Duas mudanças, não uma: (1) `path` é o sufixo **sem** `/v1/miniapp/` e **sem** barra inicial (ex.: `'plan/current'`, não `'/v1/miniapp/plan/current'` — o prefixo é acrescentado dentro de `api()`); (2) tratamento de erro precisa de `try/catch` (ou `.then/.catch`) em vez de checar `status !== 200` — para distinguir 404 de outros erros (ex.: `plan_current`'s `no_cycle`), extrair o número de `/http_(\d+)/.exec(erro.message)`. Onde o corpo de erro JSON importar (ex.: `{ok:false, code:"no_cycle"}` de uma rota que devolve 404 com corpo), `h.api` **não** entrega esse corpo no reject (só a mensagem `'http_404'`) — se uma task precisar do `code` exato do erro, isso é trabalho novo do Sonnet nesta task (não é um "adaptar nomes", é implementar o parse; sinalizar se aparecer, não é um E2 novo, é escopo normal de implementação). |
| `<main id="app"></main>` em `index.html` | `<main id="screen" aria-live="polite">` (já existe, plano 01 Task 4) | Não precisa mexer em `index.html` por causa disso. |

Consequências autorizadas (aplicam-se a toda task futura deste plano que citar a sintaxe antiga, sem precisar de nova escalação por task):
- Onde o plano 02 disser "em `renderScreen(screen, params)`, adicionar `case "X": ..."`, ler como "adicionar `window.GK_SCREENS.X = function (ctx, root, h) {...}`".
- Onde disser `apiFetch(FULL_PATH, {method, body})`, ler como `h.api(ctx, method, SUFFIX_PATH, body)` com `SUFFIX_PATH` = `FULL_PATH` sem o prefixo `/v1/miniapp/` e sem barra inicial, e reescrever o tratamento de status/erro em `try/catch`.
- Onde disser `document.getElementById("app")`, ler como o `root` recebido por parâmetro.
- Task 7 (linha 1033) já havia autorizado adaptar nomes de campo de `renderConfig`/`GET /v1/miniapp/config` sem escalar — essa autorização soma-se a esta, não a substitui.
