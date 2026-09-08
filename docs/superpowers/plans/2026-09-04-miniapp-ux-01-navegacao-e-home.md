# Mini App UX/UI — Plano 01: Shell de navegação + Home

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fase 1 do redesign de UX/UI da Mini App: sair de "conjunto de formulários descartáveis
abertos por deep link" para um app com cabeçalho persistente, abas (Status/Config) e uma tela Home
real quando aberta sem `#screen` (hoje: texto morto "Mini App conectada.").

**Architecture:** Roteamento em memória dentro de `app.js` — `renderScreen(ctx)` já é o
despachante central; a Fase 1 acrescenta um cabeçalho fixo com abas que chamam `renderScreen` com
um novo `ctx.screen` sem reload de página, e uma tela `home` nova. Para a Home oferecer "continuar
decisão pendente" sem duplicar identidade (manifesto de sessão usa um `interaction_id` que NÃO é o
`card_id` do Decision Inbox — são espaços de identificador diferentes, confirmado lendo
`suite_core/run_manifest.py` e `suite_core/session_status.py`), a fonte da verdade é o próprio
Decision Inbox: uma rota nova de LEITURA lista o card `open` mais recente (se houver) e a Home
monta o link a partir dele. Nenhuma mudança em `gatekeeper.py` nesta fase.

**Tech Stack:** JS vanilla (sem framework, CSP `script-src 'self'`), Python stdlib, `unittest`.

**Spec:** Plano aprovado em `/plan` (dono, 2026-09-04) — arquivo
`C:\Users\gvome\.claude\plans\pure-hatching-cloud.md`. Este documento implementa a Fase 1 desse
plano.

**Pré-requisito:** Arco C (`ARCO-C-20260825-02`) 100% concluído — confirmado (`GATE-20260903-03`
aprovado, `python -m pytest tests/ -q` verde, 1859 testes).

## Gap Analysis (obrigatório, GAP-20260904-01)

| Gap | Causa raiz | Categoria | Prioridade | Solução | Esforço |
|---|---|---|---|---|---|
| GAP-01 | Não existe cabeçalho/nav persistente; cada tela é um beco sem saída (`tg.close()`) | Feature nova | Alto (UX) | Shell com header fixo + abas Status/Config, roteamento em memória | 2h |
| GAP-02 | Menu Button abre a Mini App sem `#screen` e cai em texto morto | Feature nova | Alto (UX) | Tela `home` real como destino default de `renderScreen` sem `ctx.screen` | 1h |
| GAP-03 | Não há como saber, a partir da Home, se existe uma decisão pendente (o `interaction_id` do manifesto não é o `card_id` do Decision Inbox — identificadores diferentes) | Lacuna de leitura | Médio | Rota `GET pending` que lista o card `open` mais recente do Decision Inbox | 1.5h |
| GAP-04 | Telas contextuais (`plan`/`question`/`permission`) só saem por `tg.close()`, sem voltar à Home se o dono não decidir agora | UX | Baixo-médio | Botão "Voltar" nas telas contextuais que chama `renderScreen({screen:'home'})` | 0.5h |

**Interfaces consumidas (já existentes):**
- `renderScreen(ctx)`, `screenNode()`, `clear()`, `el()`, `h.api`/`api()` (`miniapp/web/app.js`).
- `S.status`, `S.config` (`miniapp/web/screens_read.js`) — continuam funcionando como hoje,
  chamadas pela nova aba em vez de por deep link direto.
- `suite_core/miniapp/decision_inbox.py`: `cards_dir(base_dir=None)`, `read(card_id, *, base_dir=None)`.
- `suite_core/miniapp/routes.py`: `register_all(server, *, authorized_chat_id)`,
  `suite_core/miniapp/api_server.py::ROUTE_PREFIX`.

**Global Constraints (valem em toda a Fase 1, como no resto do arco):**
- Nunca alterar o comportamento do chat. Com `GATEKEEPER_MINIAPP_*` no default, nada muda.
- CSP intocada: zero `innerHTML`, zero `eval`, zero `<style>`/`style=""` inline, zero CDN externo
  (`tests/test_miniapp_web_static.py` continua sendo a guarda).
- Toda escrita de texto no DOM via `textContent`/`el()` — nunca montagem de HTML por string.
- Rota nova é **só leitura** (`GET`) — não decide nada, não consome nenhum card.
- Suite completa (`python -m pytest tests/ -q`) verde antes e depois de cada task.
- Commits sem menção a IA/assistente — mensagens em primeira pessoa como Gabriel Meneses.

---

### Task 1: `decision_inbox.list_open()` — lista cards abertos

**Files:**
- Modify: `suite_core/miniapp/decision_inbox.py` (nova função, após `read`)
- Test: `tests/test_miniapp_inbox.py` (nova classe)

**Interfaces:**
- Produces: `list_open(base_dir=None) -> List[dict]` — cada item `{"id","kind","ts"}`, só cards com
  `state == OPEN`, ordenados por `ts` decrescente (mais recente primeiro). Nunca levanta; pasta
  ausente ou arquivo ilegível vira lista vazia (ou item ignorado, respectivamente).

- [x] **Step 1: Teste que falha** — anexar em `tests/test_miniapp_inbox.py`:
```python
class ListOpenTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-listopen-"))
        self.rel = Relogio()

    def _post(self, ts_offset=0.0, **kw):
        self.rel.t += ts_offset
        return inbox.post_card("permission", {}, ["a", "d", "l"], 300.0,
                               base_dir=self.base, clock=self.rel, **kw)

    def test_sem_cards_e_lista_vazia(self):
        self.assertEqual(inbox.list_open(self.base), [])

    def test_so_lista_os_open_mais_recente_primeiro(self):
        a = self._post()
        b = self._post(ts_offset=1.0)
        inbox.close(a.id, base_dir=self.base, clock=self.rel)
        abertos = inbox.list_open(self.base)
        self.assertEqual([c["id"] for c in abertos], [b.id])

    def test_pasta_ausente_e_lista_vazia(self):
        self.assertEqual(inbox.list_open(self.base / "nao" / "existe"), [])

    def test_arquivo_corrompido_e_ignorado(self):
        card = self._post()
        (inbox.cards_dir(self.base) / f"{card.id}.json").write_text("{nao e json", encoding="utf-8")
        self.assertEqual(inbox.list_open(self.base), [])
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_inbox.py -q -k ListOpen` → FAIL
(`AttributeError: module ... has no attribute 'list_open'`).

- [x] **Step 3: Implementar** — em `suite_core/miniapp/decision_inbox.py`, logo após a função
`read`:
```python
def list_open(base_dir=None) -> list:
    """Cards `open`, mais recente primeiro. So leitura — nunca decide, nunca consome nada."""
    pasta = cards_dir(base_dir)
    if not pasta.is_dir():
        return []
    achados = []
    for caminho in pasta.glob("*.json"):
        dados = _ler(caminho)
        if dados is not None and dados.get("state") == OPEN:
            achados.append({"id": dados["id"], "kind": dados.get("kind"),
                            "ts": float(dados.get("ts") or 0.0)})
    achados.sort(key=lambda c: c["ts"], reverse=True)
    return achados
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_inbox.py -q` → todos passam
(anteriores + 4 novos).

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/decision_inbox.py tests/test_miniapp_inbox.py
git commit -m "feat: lista cards abertos do Decision Inbox"
```

---

### Task 2: Rota `GET pending` — card aberto mais recente

**Files:**
- Modify: `suite_core/miniapp/routes.py`
- Test: `tests/test_miniapp_routes.py`

**Interfaces:**
- Produces: `ROUTE_PENDING = ROUTE_PREFIX + "pending"`; `pending(verified, body) -> Tuple[int, dict]`
  — `200 {"ok": True, "card": {"id","kind"} | None}`. Registrado em `register_all`.

- [x] **Step 1: Teste que falha** — anexar em `tests/test_miniapp_routes.py`:
```python
class PendingRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-pending-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_card_e_null(self):
        status, corpo = routes.pending(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "card": None}))

    def test_com_card_aberto_devolve_id_e_kind(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = inbox.post_card("permission", {}, ["a", "d", "l"], 300.0)
        status, corpo = routes.pending(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["card"], {"id": card.id, "kind": "permission"})

    def test_register_all_registra_pending(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/pending"), s.rotas)
```

- [x] **Step 2: Rodar** — `python -m pytest tests/test_miniapp_routes.py -q -k Pending` → FAIL
(`AttributeError: module 'suite_core.miniapp.routes' has no attribute 'pending'`).

- [x] **Step 3: Implementar** — em `suite_core/miniapp/routes.py`, após `card_answer` e antes de
`register_all`:
```python
ROUTE_PENDING = ROUTE_PREFIX + "pending"


def pending(verified, body: dict) -> Tuple[int, dict]:
    from . import decision_inbox as inbox
    abertos = inbox.list_open()
    if not abertos:
        return 200, {"ok": True, "card": None}
    primeiro = abertos[0]
    return 200, {"ok": True, "card": {"id": primeiro["id"], "kind": primeiro["kind"]}}
```
E em `register_all`, após a linha de `card_answer`:
```python
    server.add_route("GET", ROUTE_PENDING, pending)
```

- [x] **Step 4: Rodar** — `python -m pytest tests/test_miniapp_routes.py -q` → todos passam.

- [x] **Step 5: Suíte + commit**
```bash
python -m pytest tests/ -q
git add suite_core/miniapp/routes.py tests/test_miniapp_routes.py
git commit -m "feat: rota de leitura do card pendente mais recente"
```

---

### Task 3: Shell de navegação (header + abas) em `app.js`/`app.css`

**Files:**
- Modify: `miniapp/web/app.js` (novo shell, `renderScreen` ganha as abas)
- Modify: `miniapp/web/app.css` (layout do shell)
- Modify: `miniapp/web/index.html` (marcação do container das abas, se necessário)

Sem teste automatizado de DOM nesta task (a suíte Python não cobre renderização de UI); a garantia
fica nas guardas estáticas já existentes (`tests/test_miniapp_web_static.py`, que continuam rodando
a cada task) e no gate manual ao vivo no fim da fase (Task 5).

- [x] **Step 1: `app.css`** — acrescentar estilos do shell (header fixo, barra de abas, estado
ativo da aba), sem `<style>`/`style=""` inline (tudo em `app.css`, já é o único stylesheet
permitido pela CSP).

- [x] **Step 2: `app.js`** — introduzir `TABS = ['status', 'config']` e uma função
`renderTabs(activeScreen)` que desenha a barra de abas no `#topbar` (ou um novo container fixo),
cada botão chamando `renderScreen({...ctx, screen: tabName})` sem refazer `whoami`. `renderScreen`
passa a chamar `renderTabs(ctx.screen)` sempre que o destino for `status`/`config`/`home` (telas
"de navegação"); telas contextuais (`plan`/`question`/`permission`) escondem a barra de abas — são
acessadas só pelo card específico, não fazem parte da navegação livre.

- [x] **Step 3: Rodar guardas estáticas** — `python -m pytest tests/test_miniapp_web_static.py -q`
→ verde (sem `innerHTML`/`eval`, sem host hardcoded, `initDataUnsafe` só para tema).

- [x] **Step 4: Suíte + commit**
```bash
python -m pytest tests/ -q
git add miniapp/web/app.js miniapp/web/app.css miniapp/web/index.html
git commit -m "feat: shell de navegacao com abas na Mini App"
```

---

### Task 4: Tela `home` + botão "Voltar" nas telas contextuais

**Files:**
- Modify: `miniapp/web/app.js` (`SCREENS.home`, `renderScreen` default, botão Voltar em
  `plan`/`question`/`permission`)

- [x] **Step 1: `app.js`** — `SCREENS.home = function (ctx, root, h) { ... }`: busca `GET status` e
`GET pending` em paralelo (`Promise.all`); mostra um resumo curto do status (reaproveitando o
mesmo formato de `S.status`, sem duplicar toda a lógica — extrair um helper compartilhado se o
resumo precisar ser idêntico) e, se `pending.card` não for `null`, um botão "Continuar decisão
pendente" que chama `renderScreen({...ctx, screen: pending.card.kind, card: pending.card.id})` —
navegação em memória, sem reabrir a página nem trocar a URL.

- [x] **Step 2:** trocar o destino default de `renderScreen` (hoje: texto "Mini App conectada."
quando `ctx.screen` está vazio) para `home`.

- [x] **Step 3:** em `SCREENS.plan`, `SCREENS.question`, `SCREENS.permission`, acrescentar um botão
"Voltar" (ou link) que chama `renderScreen({...ctx, screen: 'home'})` sem fechar o app — mantém o
`tg.close()` só para quando uma decisão é de fato enviada (comportamento atual intocado).

- [x] **Step 4: Rodar guardas estáticas + suíte**
```bash
python -m pytest tests/test_miniapp_web_static.py -q
python -m pytest tests/ -q
```

- [x] **Step 5: Commit**
```bash
git add miniapp/web/app.js
git commit -m "feat: tela home e navegacao de volta nas telas contextuais"
```

---

### Task 4.5 (achada durante o gate, fora do plano original): Menu Button reregistra sozinho quando a URL do túnel muda

**Contexto:** ao testar o item 1 do gate (abrir pela Menu Button), veio "Backend indisponível".
Causa raiz: `governor/monitor.py::run()` registra o Menu Button **uma vez**, antes do primeiro
`run_once()` — ou seja, antes de `_ensure_miniapp_if_enabled()` sequer subir a API/túnel pela
primeira vez. A URL gravada no botão nasce morta (a do túnel *anterior*, se houver) e nunca é
atualizada de novo, mesmo com o túnel novo saudável depois — bug pré-existente do Arco C original
(Fase 3), não introduzido pela Fase 1, mas bloqueava a verificação do próprio gate desta fase.
Dono autorizou corrigir agora.

**Files:** `governor/monitor.py` (`_ensure_miniapp_if_enabled`), `tests/test_governor_hardening.py`.

- [x] Teste que falha: `test_url_do_tunel_muda_reregistra_menu_button` /
`test_url_do_tunel_igual_nao_reregistra` em `MiniAppEnsureTests` — confirmar que
`governor.config_trigger.register_menu_button` é chamado de novo quando `tunnel.public_url()`
muda, e não é chamado de novo quando a URL fica igual.
- [x] Implementado: ao fim de `_ensure_miniapp_if_enabled`, comparar `public_url()` atual com
`self._miniapp_menu_url` (guardado só em sucesso); reregistrar quando diferente.
- [x] Suíte completa verde (1868 passed).
- [x] Commit:
```bash
git add governor/monitor.py tests/test_governor_hardening.py
git commit -m "fix: reregistra o Menu Button da Mini App quando a URL do tunel muda"
```

**Segunda causa raiz achada no mesmo gate:** com a URL corrigida, a Mini App abriu — mas direto na
tela `config`, não na Home nova. `register_menu_button()` sempre chamou
`build_url("config")` (desenho original da Fase 4, antes de existir Home) — hardcoded, não "sem
tela" como o plano desta Fase 1 assumiu. Corrigido para `build_url("home")`, com o teste
`test_ligada_publica_web_app` (`tests/test_miniapp_menu_button.py`) atualizado para conferir o
argumento. Suíte completa verde de novo (1868 passed). Commit:
```bash
git add governor/config_trigger.py tests/test_miniapp_menu_button.py
git commit -m "fix: menu button da Mini App abre na Home, nao mais direto no config"
```

---

### Task 4.6 (achada durante o gate, fora do plano original): card zumbi (`open` vencido) aparecia como pendente

**Contexto:** ao testar o item 5 do gate (sem decisão pendente → Home sem atalho), mesmo após
resolver o card de teste, a Home continuou mostrando "Continuar decisão pendente". Causa raiz:
`list_open()` (Task 1) lista qualquer card com `state == OPEN`, sem checar prazo — e
`decision_inbox.gc()` (limpeza por TTL, já implementado e testado desde o Arco C original) nunca
foi ligado a nenhum laço de produção (confirmado por grep). Um card `open` de uma sessão anterior,
já vencido havia muito, ficou órfão no disco e reaparecia como "pendente real".

**Decisão de escopo:** filtrar por vencimento diretamente em `list_open()` (mesmo arquivo já
autorizado na Task 1), em vez de ligar `gc()` ao laço do daemon — essa segunda mudança é maior,
mexe no ciclo de produção, e fica fora do escopo desta fase.

**Files:** `suite_core/miniapp/decision_inbox.py` (`list_open`), `tests/test_miniapp_inbox.py`.

- [x] Teste que falha: `test_expirado_alem_do_ttl_nao_aparece` em `ListOpenTests` — card `open`
com `ts+ttl` no passado não deve aparecer, mesmo com `state == OPEN`. Confirmado falhando com
`TypeError: list_open() got an unexpected keyword argument 'clock'`.
- [x] Implementado: `list_open()` ganha parâmetro `clock: Callable[[], float] = time.time`
(mesma convenção de `post_card`/`answer`/`take`); dentro do laço, ignora card cujo
`agora - ts > ttl`.
- [x] Teste pré-existente `test_so_lista_os_open_mais_recente_primeiro` ajustado para passar
`clock=self.rel` (antes usava relógio real por omissão, e comparar contra um `ts` de relógio
falso agora quebra o filtro de TTL — ajuste necessário do teste, não do comportamento novo).
- [x] Suíte completa verde.
- [x] Commit:
```bash
git add suite_core/miniapp/decision_inbox.py tests/test_miniapp_inbox.py docs/superpowers/plans/2026-09-04-miniapp-ux-01-navegacao-e-home.md
git commit -m "fix: list_open ignora cards abertos vencidos (zumbis) na Mini App"
```

---

### Task 5: Gate manual da Fase 1 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-04-navegacao-e-home.md`
- Modify: `docs/context/INDEX.md`

Pré-condição: `python -m pytest tests/ -q` verde; daemon rodando; página estática publicada.

- [x] **Step 1: Publicar** a pasta `miniapp/web/` atualizada (mesmo processo do Arco C — dono
arrasta no Netlify).

- [x] **Step 2: Gate manual** (todos os itens confirmados por você no Telegram real, como em todo
o Arco C):
1. Abrir a Mini App pelo botão de Menu do Telegram (sem card nenhum) → cai na tela Home, não mais
   no texto morto. — [x] confirmado ("Sim, abriu a Home")
2. Na Home, tocar na aba Config → abre a tela de config sem reabrir a página. — [x] confirmado
   ("Sim, trocou de tela")
3. Voltar pra aba Status → funciona, sem re-navegação externa. — [x] confirmado ("Sim, funcionou")
4. Com uma decisão pendente real (plano, pergunta ou permissão em aberto), abrir a Mini App pelo
   Menu Button → a Home mostra "Continuar decisão pendente" e o botão leva à tela certa. — [x]
   confirmado ("Sim, apareceu o atalho")
5. Sem decisão pendente → Home não mostra esse botão. — [x] confirmado após Task 4.6 ("Não, sumiu
   (esperado)")
6. Numa tela contextual (ex. `permission`), tocar "Voltar" → volta pra Home sem fechar o app. —
   [x] confirmado ("Voltou pra Home")

- [x] **Step 3: Rodar o detector da skill `impeccable`** sobre os arquivos alterados — já rodado
mais cedo nesta fase (modo degradado: htmlparser2/css-select/css-tree/domutils indisponíveis,
fallback regex-only), nenhum achado. Nenhuma mudança em arquivo web desde então (Tasks 4.5/4.6
tocaram só `governor/` e `suite_core/`), então não precisa rodar de novo.

- [x] **Step 4: Registrar** — documento do gate criado em
`docs/context/telegram-miniapp-GATE-20260906-04-navegacao-e-home.md`; `docs/context/INDEX.md`
atualizado com a nova linha do gate.

- [x] **Step 5: Commit** — `520926b`
```bash
python -m pytest tests/ -q
git add docs/context/telegram-miniapp-GATE-*-04-navegacao-e-home.md docs/context/INDEX.md
git commit -m "docs: gate da fase 1 do redesign da Mini App (navegacao e home)"
```

---

## Próximo passo

Com a Fase 1 marcada e gate aprovado: escrever
`docs/superpowers/plans/2026-09-04-miniapp-ux-02-permissao-autonomo.md` (Fase 2 do plano aprovado
— paridade do modo autônomo na tela `permission`), repetindo a verificação prévia obrigatória de
linhas/assinaturas reais em `gatekeeper.py` antes de qualquer edição, dado o histórico de
escalonamento desse trecho no Arco C (Task 10, Task 14).
