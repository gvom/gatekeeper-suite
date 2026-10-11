# GATE-20261010-12 — UI da Rodada 10: sessões, live, "+", link e plannotator (Fase 10)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 10. Reúne o frontend das
Fases 3–8 e o visual baseado no plannotator.

**Decisões do dono:** na tela de plano, **anotação por toque**; nas ações, **botão dividido + nota**.

## O que mudou

### Arquivos

| Arquivo | Conteúdo |
|---|---|
| `screens_sessions.js` (novo, 594 linhas) | Home, tela `live`, sheet do play, sheet de nova sessão (`window.GK_NEW_SESSION`), sheet de link e `window.GK_SHEET` |
| `screens_plan.js` (novo, 395 linhas) | Plano com anotação por toque, com atribuição MIT ao plannotator |
| `app.js` (846 → 733 linhas) | Shell: `h.go`, `h.every` com timers limpos ao trocar de tela, `h.backLink`; o botão "+" central elevado; ícones `plus`, `eye`, `link`, `chevron-down`; cards da tela de Ações; `decisionControl`/`decisionMenu`/`decisionComposer`; `permissionHeader`/`permissionDecision` |

Saíram do `app.js` a home, a tela de plano e o `renderMarkdownInto`, que agora vivem nos arquivos
novos. Saíram também as strings que ficaram órfãs.

### Backend de apoio

- `plan_reader.current_plan(session_id=)`, junto com a rota `plan/session/<sid>`. Com duas sessões
  planejando ao mesmo tempo, o card agora mostra o plano da **própria** sessão.
- O `GET cards/<id>` devolve o `sessionId`.
- O `dashboard` acrescenta `auto`, `live` e `links` em cada sessão. É uma chamada só, em vez de uma
  requisição por card a cada polling.

### Home

- Lista só as sessões abertas, com polling de 5s. O polling não redesenha com um sheet aberto ou um
  campo em foco.
- O card da sessão tem:
  - nome (a pasta), caminho curto e sid;
  - chip de atividade: Executando (verde, pulsando), Parada, Aguardando você ou Esperando reset;
  - objetivo e fase, quando há manifesto;
  - switch de modo autônomo, que pede confirmação ao ligar;
  - select de piso com legenda, que pede confirmação ao baixar e aparece travado quando o projeto
    fixa o piso;
  - switch de Live;
  - linhas de link com "Desvincular";
  - botões Continuar (play, só com a sessão parada), Pausar/Retomar, Ver live (só com live
    ligado) e Vincular.

### Live

Tela própria por sessão, com polling de 3s. O scroll segue o fim do texto, a menos que o dono tenha
rolado para cima.

### Botão "+"

Abre um sheet com o select das pastas permitidas e o pedido. Se a função estiver desligada, mostra o
comando para ligar.

### Vincular

- Outra sessão deste computador;
- gerar convite, com botão de copiar;
- aceitar convite.

### Ações

Um card por pedido, com título, subtítulo do que ele espera, borda pela natureza do pedido e
"Abrir". O agrupamento é pelo **nome da sessão**, não pelo id cru.

### Permissão (PermissionCard + DecisionControl do plannotator)

- Card âmbar "PEDIDO DE PERMISSÃO" com chips de ferramenta e risco, o motivo em texto corrido e o
  comando em monoespaçado.
- Botão dividido: "Permitir" mais a seta, que abre o menu:
  - Permitir com nota…
  - Negar
  - Negar com motivo…
  - Decidir no terminal
- Escolher uma opção "com nota" transforma o mesmo painel no compositor. Nota vazia não envia.

### Plano (anotação por toque do plannotator)

- **Interação:**
  - o markdown é quebrado em blocos com id;
  - tocar num bloco abre um sheet com Comentar (compositor), Remover do plano, Está bom e os
    **10 rótulos rápidos**.
- **Marcação:**
  - bloco anotado fica âmbar;
  - bloco removido fica riscado em vermelho;
  - cada bloco mostra o badge com o número da anotação.
- **Painel:** "Comentário geral" e um painel de anotações numeradas. Dá para apagar uma anotação, e
  tocar nela rola até o bloco.
- **Rascunho:** fica no `localStorage` por hash e é limpo ao enviar.
- **Decisão:**
  - "Executar" com anotações pendentes avisa que elas serão descartadas (o ConfirmDialog do
    plannotator);
  - "Pedir mudanças" envia o feedback no formato `exportAnnotations` do plannotator: lista
    numerada com `Remover isto` + cerca de código, `[Rótulo] Feedback sobre: "…"` e citação, mais o
    comentário geral;
  - a cerca de código cresce se o trecho já tiver crases. A pedido do guardião, o texto não quebra
    o markdown.

### CSS

- Os tokens do Console Soberano foram mantidos. A cor semântica só aparece onde carrega o dado.
- **Correção de bug antigo:** `#tabs { display: flex }` vencia o atributo `hidden`, e as telas
  contextuais ficavam com uma faixa fixa vazia cobrindo o fim do conteúdo.

## Verificação

**`tests/test_miniapp_web_static.py` (13 testes)**
- os arquivos novos entram nas guardas: sem `innerHTML`/`eval`, e na ordem certa dos scripts;
- um teste de sessões, live e "+";
- um teste do botão dividido e da anotação: atribuição MIT, `QUICK_LABELS`, `exportFeedback`,
  `plan/session/`, rascunho.

**`tests/test_miniapp_routes.py`:** cada sessão vê o próprio plano, e uma sessão sem plano recebe
404.

**Smoke visual com Chrome headless** (`scratchpad/miniapp_smoke.py`, viewport de 390×844, API e
Telegram simulados)
- 12 capturas:
  - home;
  - sheet do play;
  - nova sessão;
  - live;
  - ações;
  - permissão, com o menu e com o compositor;
  - plano, com o sheet do bloco, anotado e enviado.
- Nenhum erro de JS. O único aviso é o `frame-ancestors` no `<meta>`, que já existia.
- O POST de "Pedir mudanças" saiu com o feedback no formato esperado.

**Suítes**
- `python -m pytest tests/`: 2184 passed.
- `npm test`: 27 passed.
- `test_log_nunca_contem_initdata_nem_token` era intermitente também sem esta mudança: o servidor
  registra o log depois de responder. O teste agora espera a linha aparecer, e passou 5 vezes
  seguidas.
