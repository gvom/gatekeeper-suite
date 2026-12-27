---
name: Gatekeeper Suite — Telegram Mini App
description: Console de decisões de segurança com identidade visual própria, fixa e independente do tema do cliente Telegram
colors:
  aprovacao: "#3fb950"
  aprovacao-fg: "#ffffff"
  bloqueio: "#f0483e"
  bloqueio-fg: "#ffffff"
  aviso: "#d29922"
  aviso-fg: "#ffffff"
  erro-rede: "#c0392b"
  borda: "#2a2e37"
  fundo: "#0f1115"
  texto: "#e8eaed"
  dica: "#9aa0ac"
  link: "#6d5ef8"
  acao: "#6d5ef8"
  acao-fg: "#ffffff"
  superficie: "#1a1d24"
typography:
  body:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "16px"
    lineHeight: 1.4
  title:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "17px"
    fontWeight: 600
  label:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "13px"
rounded:
  sm: "8px"
  md: "10px"
  lg: "12px"
spacing:
  1: "4px"
  2: "8px"
  3: "12px"
  4: "16px"
components:
  button-primary:
    backgroundColor: "{colors.acao}"
    textColor: "{colors.acao-fg}"
    rounded: "{rounded.md}"
    padding: "12px"
    width: "100%"
  button-success:
    backgroundColor: "{colors.aprovacao}"
    textColor: "{colors.aprovacao-fg}"
    rounded: "{rounded.md}"
    padding: "12px"
  button-danger:
    backgroundColor: "{colors.bloqueio}"
    textColor: "{colors.bloqueio-fg}"
    rounded: "{rounded.md}"
    padding: "12px"
  button-neutral:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.texto}"
    rounded: "{rounded.md}"
    padding: "12px"
  card:
    backgroundColor: "{colors.superficie}"
    rounded: "{rounded.lg}"
    padding: "12px"
---

# Design System: Gatekeeper Suite — Telegram Mini App

## Overview

**Creative North Star: "O Console Soberano"**

A Mini App parou de se fundir ao tema do Telegram (dono confirmou em plan mode, Rodada 2 do
redesign, Fase 7) — agora tem paleta própria, fixa, independente de `--tg-theme-*` e do
claro/escuro do cliente. Ela roda dentro do WebView do Telegram, mas não parece "o Telegram
falando com você": parece um app com identidade e propósito distintos, que só usa a infraestrutura
do host (`tg.ready()`, `tg.close()`, `tg.showConfirm()`, `HapticFeedback`) porque é onde ela vive,
não porque copia sua aparência. A base é escura, única, sem variante clara — decisão consciente:
um console de decisões de segurança não precisa alternar tema, precisa ser reconhecível sempre do
mesmo jeito.

A identidade autoral continua concentrada nos três papéis de cor semânticos (aprovação/bloqueio/
aviso), reservados exclusivamente ao que decide algo — nunca à decoração — mas agora soma um
acento de marca próprio (`--btn`/`--link`, azul-violeta `#6d5ef8`) que marca ação primária e
navegação, coisa que antes vinha emprestada do botão do Telegram. É um painel para decisões de
segurança (aprovar/negar execução de comandos, ativar modo autônomo, revisar planos), então cada
uso de cor própria ainda carrega peso: aparece pouco, e quando aparece, significa algo definitivo.

Superfícies são sempre planas (nenhuma sombra em todo o sistema); profundidade vem só de
espaçamento e de uma cor de superfície secundária (`--card`). Ícones são SVG traçados à mão em
formas geométricas simples (linha, círculo, polígono), nunca emoji, nunca biblioteca externa —
uma exigência estrutural da CSP do host (Telegram WebView), não só de estilo.

**Key Characteristics:**
- Paleta 100% fixa e própria — nenhum token deriva de `--tg-theme-*`, nenhuma alternância
  clara/escura
- Acento de marca próprio (`#6d5ef8`) em ação primária e navegação, onde antes vinha do tema do
  Telegram
- Cor própria só em decisões terminais (Allow/Deny) e nos papéis de estado (sucesso/perigo/aviso)
- Zero sombra — profundidade só por superfície (`--card`) e espaçamento
- Ícones SVG traçados, nunca emoji nem fonte de ícone

## Colors

A paleta é inteiramente própria e fixa — zero herança do tema do usuário no Telegram. Uma base
escura única, três papéis semânticos que carregam decisão, um acento de marca.

### Primary
- **Verde Aprovação** (`#3fb950`): a única cor que significa "isto foi aceito". Usada no botão
  Allow da tela de permissão e no botão que liga o modo autônomo. Nunca aparece em mais de um
  elemento por tela.

### Secondary
- **Vermelho Bloqueio** (`#f0483e`): a única cor que significa "isto foi recusado". Usada só no
  botão Deny. Deliberadamente distinta do Erro de Rede (`#c0392b`, já usado por `.err`) — nunca
  reaproveitada para avisos ou falha de conexão, pra nunca confundir "a API caiu" com "o dono
  negou". Em texto sobre fundo tingido de vermelho (etiqueta de estado), usar o tom claro
  `--danger-text` (`#f47a72`): o vermelho puro fica abaixo de 4,5 de contraste.
- **Âmbar Aviso** (`#d29922`): reservado a estado de atenção que não é nem aprovação nem bloqueio
  — hoje sem uso ativo na UI, mantido como papel disponível para telas futuras (ex. confirmação de
  ação sensível).

### Neutral
- **Fundo** (`#0f1115`): a tela inteira.
- **Texto** (`#e8eaed`): todo texto de corpo.
- **Dica** (`#9aa0ac`): texto secundário, rótulos de chave, metadados.
- **Link/Acento de marca** (`#6d5ef8`): o botão "Voltar", ação primária (`button` default) e a aba
  ativa da navegação — a única cor não-semântica que carrega identidade própria do app.
- **Superfície** (`#1a1d24`): cartões (`.card`), botões neutros (`.btn-neutral`), esqueletos de
  carregamento.
- **Borda** (`#2a2e37`): um único tom neutro para todo contorno do sistema (divisor de linha de
  config, aba inativa, botão de estado reversível) — simplificação consciente da paleta anterior,
  que tinha três passos de cinza translúcido (`.15/.25/.35`); a base fixa não precisa mais dessa
  nuance porque não compete mais com um fundo variável do tema do cliente.
- **Erro de Rede** (`#c0392b`): só para falha de conexão/API (`.err`).

### Named Rules
**A Regra da Cor Rara.** Verde e vermelho aparecem no máximo uma vez cada por tela de decisão —
no botão Allow e no botão Deny. Nenhum outro elemento (título, ícone, texto) reaproveita essas
cores fora desse contexto, mesmo quando o significado pareceria relacionado.

**A Regra do Botão de Estado Incolor.** Ações reversíveis (ativar/desligar automático, subir/
descer piso) nunca levam `--success`/`--danger`/`--warning` — só borda neutra (`var(--border)`) e
fundo transparente. Pintar uma ação reversível como se fosse terminal convida ao toque errado no
lugar mais caro possível.

## Typography

**Body Font:** -apple-system, system-ui, "Segoe UI", Roboto, sans-serif (a pilha padrão do
sistema operacional do dispositivo — nunca uma fonte web carregada, a CSP não permite CDN de
fonte).

**Character:** Utilitária e neutra por design — a tipografia nunca compete pela atenção do dono;
ela serve a decisão que está sendo pedida.

### Hierarchy
- **Title** (600, 17px): título de tela (`h1`) e cabeçalho de categoria/`<summary>` no config.
- **Body** (400, 16px): texto corrido, padrão do `html`/`body`.
- **Label** (400, 13px): rótulos de ajuda (`.help-desc`).

Três tamanhos únicos, fora da escala de três passos e deliberadamente não promovidos a token
(cada um usado uma vez só): o badge do cabeçalho (12px), o link "Voltar" (14px) e o glifo `−`/`+`
do stepper numérico (18px, Rodada 3 — precisa ser um pouco maior que o corpo pra ficar legível
num botão de 36px).

## Layout

Coluna única, largura de conteúdo real do dispositivo até um teto de 480px (`body { max-width:
480px; margin: 0 auto; }`, em `--page`) — no celular em pé a viewport já é mais estreita que isso;
a regra existe para não deixar o conteúdo esticar até a largura de uma janela do Telegram Desktop.
A barra de navegação e o painel alinham pelo mesmo `--page`. Com o celular deitado (560px ou mais
de largura e até 480px de altura), `--page` vai a 720px e as barras ficam mais baixas. Até 360px,
o estado da sessão desce para baixo do nome. Espaçamento em escala de 4px (`--space-1` a `--space-4`: 4/8/12/16px),
aplicada de forma crescente conforme o peso do elemento (linha de config usa `--space-2`, seção
usa `--space-4`). Sem grid — layout é sempre de fluxo vertical simples, refletindo que cada tela
é uma decisão ou uma lista, nunca um dashboard denso.

## Elevation & Depth

**Plano por design.** Não existe nenhum `box-shadow` no sistema. Profundidade é comunicada só por
diferença de cor de fundo (`--card`, superfície fixa própria) e por espaçamento — nunca por
elevação simulada. Um cartão não "flutua" sobre o fundo; ele só tem um tom ligeiramente diferente.

Uma única exceção, chegada na Rodada 3: a camada de bloqueio sobre um card de config travado
(`.card-lock-overlay`, `rgba(15,17,21,.25)` + `backdrop-filter: blur(1.5px)`) — desfoque leve o
bastante pra ainda dar pra ler o conteúdo atrás, cobrindo só o corpo do card (`.card-body`), nunca
o cabeçalho com o botão Editar/Salvar/Cancelar. Não é elevação geral nem decoração: é sinal visual
de um estado (travado), a trava real é o `disabled` dos controles — a camada é só reforço.

### Named Rules
**A Regra da Superfície Única.** Nenhum elemento nunca recebe sombra, nem no hover, nem no toque.
O único feedback de interação é `transform: scale(.97)` no `:active` dos botões — um recuo físico
sutil, não uma elevação.

**A Regra do Desfoque de Estado.** `backdrop-filter` só existe pra sinalizar um estado (travado),
nunca pra decoração ou hierarquia visual — e nunca sobre um elemento interativo (o cabeçalho de
Editar/Salvar/Cancelar fica sempre fora do alcance da camada).

## Shapes

Raio de canto em três passos (`--radius-sm` 8px, `--radius-md` 10px, `--radius-lg` 12px):
elementos pequenos (linhas de esqueleto) usam `sm`; botões e a maioria dos controles usam `md`;
cartões e blocos de texto pré-formatado (`pre`) usam `lg`. Sem bordas decorativas — a única
borda visível no sistema é o contorno neutro fixo (`var(--border)`, `#2a2e37`) das abas inativas e
dos botões de estado, sempre sutil, nunca um contorno de ênfase.

## Components

**Decisivo e comedido.** Cor forte só na decisão terminal (Allow verde, Deny vermelho); tudo que
é reversível ou informativo fica deliberadamente neutro — cinza de superfície ou apenas contorno.

### Buttons
- **Shape:** raio médio (10px), largura 100% do container (largura auto só no link de "Voltar").
- **Primary (`.btn-primary`, igual ao default do elemento `button`):** fundo `--btn`, texto de
  contraste.
- **Success / Danger (`.tone-success` / `.tone-danger`):** fundo sólido `--success`/`--danger`,
  texto branco — reservados à decisão final de uma tela (Allow, Deny).
- **Estado (`.state-actions button`):** fundo transparente, borda neutra 1px, sem cor
  semântica — ações reversíveis (autônomo on/off, piso).
- **Hover / Focus / Active:** sem hover (contexto touch-first); `:active` aplica
  `transform: scale(.97)` com transição de 120ms.

### Cards / Containers
- **Corner Style:** raio grande (12px).
- **Background:** `--card` (superfície fixa própria).
- **Shadow Strategy:** nenhuma — ver Elevation & Depth.
- **Internal Padding:** 12px (`--space-3`).

### Edit Lock (cabeçalho Editar/Salvar/Cancelar, Rodada 3)
- **Motivo:** evita gravação acidental ao tocar um campo de config sem querer — o card nasce
  travado, o dono precisa optar explicitamente por editar.
- **Estado travado:** um único botão "Editar" no topo-direita do card (`.card-head`); controles
  ficam `disabled` e perdem o acento de marca (ver Regra do Controle Cinza abaixo); camada de
  desfoque sobre o corpo (ver Elevation & Depth).
- **Estado destravado:** DOIS botões — "Salvar" (cor de ação padrão, grava tudo que mudou desde
  que destravou, em lote) e "Cancelar" (`.edit-toggle.cancel`, incolor, mesma família do Botão de
  Estado — descarta as edições sem gravar nada). Editar um campo já NÃO grava mais sozinho —
  decisão do dono na Rodada 3, substitui o comportamento original.

### Stepper (campo numérico, Rodada 3)
- **Estilo:** par de botões `−`/`+` (`.stepper-btn`, 36px, glifo de texto simples — não ícone SVG,
  mais compacto pra um controle tão pequeno) ao lado do `<input type=range>`/`<input type=number>`
  nativo, agrupados num wrapper (`.stepper-wrap`) pra nunca quebrar em linhas diferentes num
  container estreito.
- **Comportamento:** incremento/decremento aplica o mesmo passo já usado no chat (`steps_for()` do
  backend); no campo com intervalo, o botão correspondente desabilita no `minimum`/`maximum`.

### Chips (multi-seleção, Rodada 3)
- **Estilo:** botões lado a lado (`.chip-group`, `flex-wrap`), cada opção um `.tier-chip` — fundo
  transparente e borda neutra quando desmarcado.
- **Estado:** marcado usa o mesmo acento de marca que switch/select já usam (fundo `--btn`, texto
  branco) — mesma disciplina da Regra da Cor Rara, cor só no que está ativo.

### Editor de lista ordenada (cadeia de backends, Rodada 3)
- **Motivo:** única chave crítica editável remotamente além do piso automático — em troca, o
  controle NUNCA aceita texto livre (elimina o risco de typo silencioso que motivava mantê-la
  travada).
- **Estilo:** lista de linhas (`.chain-item`, fundo `--superficie`, borda `--border`) com botões
  `▲`/`▼`/`✕` por linha (mesmo glifo de texto do stepper); abaixo, um `<select>` de opções ainda
  não usadas + botão "Adicionar".
- **Comportamento:** número de linhas varia (adicionar/remover) — único controle do sistema sem
  contagem fixa de elementos.

### Disclosure (categorias de config, ajuda de chave)
- **Categorias:** `<details>`/`<summary>` nativo — sem JS de toggle próprio. Desde a Rodada 3
  (achado do gate: marcador nativo era pouco visível e ficava do lado errado), o marcador do
  navegador é removido e substituído por um ícone de seta próprio (`.details-chevron`) alinhado à
  direita da barra, que gira 180° via CSS quando expandido — sem JS extra, só
  `.cat-details[open] .details-chevron`. `summary` tem o mesmo peso visual de um título de seção
  (17px, 600), com borda + raio próprios (`.cat-details`) e o conteúdo expandido ganha uma caixa
  visual distinta (`.cat-content`, fundo `--fundo` dentro do card `--superficie`).
- **Ajuda de chave:** a própria chave (`.k-help`) é o gatilho — sublinhado pontilhado indicando
  que é tocável, sem ícone extra. Ao tocar, revela um parágrafo de ajuda (`.help-desc`, 13px)
  logo abaixo da linha.

### Ícones
- **Estilo:** traçado (`stroke: currentColor`, 2px, `stroke-linecap: round`), 16×16, sem
  preenchimento exceto no ícone "play" (triângulo sólido). Sempre acompanhado de texto — nunca
  sozinho (regra de acessibilidade, não só de estilo).
- **Construção:** formas SVG primitivas (linha, polígono, círculo, mais dois `path` com um único
  comando de arco cada, para "lock" e "undo") montadas via `document.createElementNS`, nunca
  string/HTML — exigência estrutural da CSP do host.

### Skeleton (carregamento)
- **Estilo:** três barras (`--card`, raio pequeno), larguras decrescentes (100%/80%/60%),
  animação de pulso de opacidade (0.6↔1, 1.2s, ease-in-out infinito).
- **Movimento reduzido** (`prefers-reduced-motion`): o pulso para, o painel só esmaece e o botão
  confirma o toque por opacidade. Nunca encurtar uma animação infinita: ela vira pisca-pisca.

### Navegação (barra inferior)
- **Estilo:** rodapé fixo (`position: fixed; bottom: 0`), fundo `--card`, borda superior 1px
  `--border`. Três abas (Home/Status/Config), ícone em cima + rótulo embaixo (coluna), nunca só
  texto nem só ícone.
- **Estado:** aba ativa se destaca por cor (`--btn`, o acento de marca) — nunca por caixa/fundo
  sólido, diferente da tela de decisão terminal (aqui a cor marca "onde você está", não "o que
  você decidiu").
- **Convívio:** telas contextuais (`plan`/`question`/`permission`) escondem a barra inteira — ela
  é só pra navegação entre seções, não compete com a decisão que está sendo pedida.

### Switch (config booleana)
- **Estilo:** trilho arredondado (`border-radius: 999px` — única exceção deliberada à escala de
  raio de três passos; um switch precisa de pílula, não de canto suave) + círculo deslizante via
  `::before`. Trilho `--border` desmarcado, `--btn` marcado; círculo sempre branco sólido.
- **Regra:** o switch substitui o texto do valor ao lado (`.v`) — o próprio estado marcado/
  desmarcado já demonstra o valor, mostrar os dois seria redundante.

### Select / Range / Number (config enum e numérica)
- **Select:** `<select>` nativo, mesmo fundo/borda dos botões neutros (`--card`/`--border`) —
  substitui o texto do valor ao lado pela mesma razão do switch.
- **Range:** `accent-color: var(--btn)` no `<input type=range>` nativo (sem reconstruir trilho/
  polegar customizados) + rótulo de valor ao vivo ao lado, atualizado a cada arraste — este rótulo
  NÃO é redundante, é o único jeito de ver o número exato durante o gesto.
- **Number:** `<input type=number>` nativo com o mesmo fundo/borda; aqui o texto do valor ao lado
  continua aparecendo (sem um rótulo ao vivo equivalente ao do range, esconder o valor deixaria a
  chave ambígua).

### Dialog (edição de texto/caminho)
- **Gatilho:** chip (`<button>` com o valor atual como texto, truncado com reticências) — o
  próprio chip demonstra o valor, sem duplicar em `.v`.
- **Estilo:** `<dialog>` nativo, fundo `--card`, borda `--border`, raio grande (12px),
  `::backdrop` escurecido (`rgba(0,0,0,.5)` — única cor do sistema fora da paleta nomeada,
  esmaecimento padrão, não uma superfície).
- **Ações:** Cancelar (incolor, borda neutra — mesma família do Botão de Estado) / Salvar (cor de
  ação padrão), lado a lado.
- **Campo de modelo de IA (Rodada 3):** abre sempre com o `<input>` de texto de sempre — nunca
  espera rede pra abrir. Busca a lista real de modelos do provedor em paralelo; sucesso troca o
  input por um `<select>` (mesmo estilo do Select nativo); enquanto espera, mostra um aviso
  (`muted`) "Buscando modelos reais do provedor..."; falha troca esse mesmo aviso pro texto de
  erro — nunca fica sem nenhum sinal visível (ver Regra do Sinal Sempre Visível).

### Toast (feedback informativo)
- **Estilo:** card flutuante fixo acima da barra de navegação, fundo `--card`, borda `--border`,
  ícone (`check`/`x`/`alert-triangle`) tingido pela cor semântica (`--success`/`--danger`/
  `--warning`) + texto — a cor mora no ícone, nunca em faixa/fundo do card inteiro (mesma
  disciplina da Regra da Cor Rara).
- **Comportamento:** aparece e some sozinho (~5s, reposicionado pro topo e retimado na Rodada 3 —
  era ~2.5s perto da barra de navegação), nunca bloqueia interação. Reservado a
  mensagens informativas (sucesso/falha/validação) — confirmação bloqueante antes de uma decisão
  importante continua sendo o diálogo nativo do Telegram (`tg.showConfirm`), nunca um toast.

## Do's and Don'ts

### Do:
- **Do** reservar `--success`/`--danger` exclusivamente para a decisão terminal de uma tela
  (Allow/Deny) — nunca para indicar sucesso de uma operação secundária (isso usa o toast próprio
  com ícone tingido, não fundo/faixa colorida).
- **Do** manter todo ícone acompanhado de texto (`iconLabel`), nunca um botão só com glifo.
- **Do** manter a paleta fixa em todo token novo — nenhum papel novo deriva de `--tg-theme-*`,
  mesmo quando o Telegram expuser um equivalente nativo.
- **Do** construir todo ícone via `createElementNS` com formas primitivas — nunca string HTML,
  nunca `<img>`/CDN.
- **Do** usar o controle nativo certo por tipo de dado (switch/select/range/number/dialog) em vez
  de botão genérico — e remover o texto duplicado do valor (`.v`) quando o próprio controle já o
  demonstra (exceto number puro e range, que têm razão documentada pra manter/ganhar rótulo).
- **Do** manter cor semântica em feedback informativo (toast) restrita ao ícone, nunca ao fundo/
  faixa do card inteiro — faixa lateral colorida é o "tell" mais reconhecível de UI gerada por IA.
- **Do** mostrar um sinal visível durante qualquer espera assíncrona (busca de rede, validação) —
  nunca deixar a tela muda enquanto algo carrega (**A Regra do Sinal Sempre Visível**, achado real
  do gate da Fase 16: sem isso, um provedor lento parecia travado).
- **Do** deixar todo controle travado sem o acento de marca (`--btn`) — switch, select e range
  desmarcados/travados usam só `--border`/`--dica`, nunca a cor de ação (**A Regra do Controle
  Cinza**, Fase 13). Cor de ação sobrevive só no cabeçalho Editar/Salvar/Cancelar, que nunca fica
  desabilitado.

### Don't:
- **Don't** aplicar `--success`/`--danger`/`--warning` a um botão de ação reversível (autônomo,
  piso) — essas ações ficam sempre incolores, com borda neutra.
- **Don't** adicionar `box-shadow` em nenhum elemento — o sistema é plano por decisão, não por
  descuido.
- **Don't** reintroduzir `var(--tg-theme-*, ...)` em qualquer token — a paleta é fixa e própria,
  não deve variar por tema do cliente nem por claro/escuro (decisão do dono, Rodada 2 Fase 7).
- **Don't** carregar fonte, ícone ou estilo de CDN externo — a CSP do host (`style-src 'self'`,
  `script-src 'self' https://telegram.org`) proíbe, e é o motivo de todo ícone ser SVG traçado à
  mão em vez de uma biblioteca.
- **Don't** usar confirmação bloqueante (`tg.showConfirm`) pra mensagem informativa nem toast pra
  confirmação de decisão importante — os dois papéis são deliberadamente distintos (ver Toast).
- **Don't** reintroduzir borda lateral grossa colorida como substituto de ícone semântico — já foi
  tentado e revertido nesta rodada (Fase 10) por ser o padrão mais óbvio de UI gerada por IA.
