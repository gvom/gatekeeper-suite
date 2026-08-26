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
