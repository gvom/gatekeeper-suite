---
name: Gatekeeper Suite — Telegram Mini App
description: Console de decisões de segurança com identidade visual própria, fixa e independente do tema do cliente Telegram
colors:
  aprovacao: "#3fb950"
  aprovacao-fg: "#0f1115"
  bloqueio: "#f0483e"
  bloqueio-fg: "#0f1115"
  bloqueio-texto: "#f47a72"
  aviso: "#d29922"
  erro-rede: "#f28b82"
  acao: "#6a5bf5"
  acao-fg: "#ffffff"
  link: "#9488ff"
  etiqueta-texto: "#b3aaff"
  fundo: "#0f1115"
  superficie: "#1a1d24"
  terminal: "#0a0c10"
  borda: "#2a2e37"
  texto: "#e8eaed"
  dica: "#9aa0ac"
typography:
  display:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "20px"
    fontWeight: 700
  title:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "17px"
    fontWeight: 600
  body:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.4
  reading:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  secondary:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "14px"
    fontWeight: 400
  label:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "13px"
    fontWeight: 400
  caption:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "12px"
    fontWeight: 600
  counter:
    fontFamily: "-apple-system, system-ui, 'Segoe UI', Roboto, sans-serif"
    fontSize: "11px"
    fontWeight: 700
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  mono-dense:
    fontFamily: "ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.45
rounded:
  xs: "4px"
  sm: "8px"
  md: "10px"
  lg: "12px"
  sheet: "18px"
  pill: "999px"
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
    rounded: "{rounded.lg}"
    padding: "12px"
    height: "48px"
  button-danger:
    backgroundColor: "{colors.bloqueio}"
    textColor: "{colors.bloqueio-fg}"
    rounded: "{rounded.lg}"
    padding: "12px"
    height: "48px"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.texto}"
    rounded: "{rounded.md}"
    padding: "12px"
  button-disabled:
    backgroundColor: "{colors.borda}"
    textColor: "{colors.dica}"
    rounded: "{rounded.md}"
    padding: "12px"
  card:
    backgroundColor: "{colors.superficie}"
    rounded: "{rounded.lg}"
    padding: "12px"
  status-chip:
    textColor: "{colors.dica}"
    typography: "{typography.caption}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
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
acento de marca próprio, um azul-violeta em dois tons (`--btn` `#6a5bf5` para preencher, `--link`
`#9488ff` para escrever), que marca ação primária e navegação, coisa que antes vinha emprestada do botão do Telegram. É um painel para decisões de
segurança (aprovar/negar execução de comandos, ativar modo autônomo, revisar planos), então cada
uso de cor própria ainda carrega peso: aparece pouco, e quando aparece, significa algo definitivo.

Superfícies são planas (a única sombra é a do botão + da navegação); profundidade vem só de
espaçamento e de uma cor de superfície secundária (`--card`). Ícones são SVG traçados à mão em
formas geométricas simples (linha, círculo, polígono), nunca emoji, nunca biblioteca externa —
uma exigência estrutural da CSP do host (Telegram WebView), não só de estilo.

**Key Characteristics:**
- Paleta 100% fixa e própria — nenhum token deriva de `--tg-theme-*`, nenhuma alternância
  clara/escura
- Acento de marca próprio (`#6a5bf5`/`#9488ff`) em ação primária e navegação, onde antes vinha do tema do
  Telegram
- Cor semântica só em decisões terminais e no dado que ela descreve, sempre com texto junto
- Sem sombra, com uma exceção (o botão +) — profundidade só por superfície (`--card`) e espaçamento
- Ícones SVG traçados, nunca emoji nem fonte de ícone

## Colors

A paleta é inteiramente própria e fixa — zero herança do tema do usuário no Telegram. Uma base
escura única, três papéis semânticos que carregam decisão, um acento de marca.

### Primary
- **Acento de marca** (`--btn`, `#6a5bf5`): preenche a ação primária, o que está selecionado (chip,
  opção, aba da Pergunta), o switch ligado e o botão +. Texto branco por cima.
- **Acento de leitura** (`--link`, `#9488ff`): o mesmo acento, claro, para texto e contorno — "Voltar",
  aba ativa, botões de texto, anel de foco. O tom de preencher não alcança 4,5 de contraste como texto.

### Secondary
- **Verde Aprovação** (`#3fb950`): "isto foi aceito". Fundo de Permitir e de Executar plano, com texto
  escuro (`--success-fg`).
- **Vermelho Bloqueio** (`#f0483e`): "isto foi recusado". Fundo de Negar, com texto escuro
  (`--danger-fg`); também o contador da aba Ações. Em texto sobre fundo tingido de vermelho, usar o
  tom claro (`--danger-text`, `#f47a72`): o puro fica abaixo de 4,5 de contraste.
- **Âmbar Aviso** (`#d29922`): pede atenção sem ser aprovação nem recusa — sessão esperando, conexão
  caída, dados parados, prazo curto, moldura do pedido de permissão.

### Neutral
- **Fundo** (`#0f1115`): a tela inteira.
- **Texto** (`#e8eaed`): todo texto de corpo.
- **Dica** (`#9aa0ac`): texto secundário, rótulos de chave, metadados.
- **Superfície** (`#1a1d24`): cartões, barra de navegação, painéis, avisos e esqueletos de
  carregamento.
- **Terminal** (`#0a0c10`): só o fundo do texto da sessão no Live, mais fundo que a tela.
- **Borda** (`#2a2e37`): um único tom neutro para todo contorno do sistema (divisor de linha de
  config, aba inativa, botão de estado reversível) — simplificação consciente da paleta anterior,
  que tinha três passos de cinza translúcido (`.15/.25/.35`); a base fixa não precisa mais dessa
  nuance porque não compete mais com um fundo variável do tema do cliente.
- **Erro de Rede** (`#f28b82`): só para falha de conexão/API (`.err`). Distinto do Vermelho Bloqueio,
  para nunca confundir "a API caiu" com "o dono negou".
- **Texto de etiqueta** (`#b3aaff`): o rótulo curto da Pergunta, sobre o acento diluído.

**Tintas.** Estado e seleção usam a própria cor diluída como fundo: 12–18% em etiqueta, seleção e
trecho anotado, 6% na moldura de permissão. O texto por cima precisa de 4,5 contra o fundo já
misturado, não contra o cartão. As tintas do acento ainda partem do tom antigo
(`rgba(109, 94, 248, …)`); ao mexer nelas, partir de `--btn`.

### Named Rules
**A Regra da Cor Rara.** Como fundo de botão, verde e vermelho aparecem no máximo uma vez cada por
tela, na decisão terminal. Fora dali, só acompanham um dado que é aquilo mesmo (decisão permitida ou
negada, sessão executando, barra de uso), em peça pequena e sempre com texto. Nunca em título,
decoração ou cartão inteiro.

**A Regra do Botão de Estado Incolor.** Ações reversíveis (ativar/desligar automático, subir/
descer piso) nunca levam `--success`/`--danger`/`--warning` — só borda neutra (`var(--border)`) e
fundo transparente. Pintar uma ação reversível como se fosse terminal convida ao toque errado no
lugar mais caro possível.

## Typography

**Body Font:** -apple-system, system-ui, "Segoe UI", Roboto, sans-serif (a pilha padrão do
sistema operacional do dispositivo — nunca uma fonte web carregada, a CSP não permite CDN de
fonte).
**Mono Font:** ui-monospace, SFMono-Regular, Consolas, monospace — comando, código, diferença e Live.

**Character:** Utilitária e neutra por design — a tipografia nunca compete pela atenção do dono;
ela serve a decisão que está sendo pedida.

### Hierarchy
- **Display** (700, 20px): o número ou a frase que resume a tela — porcentagem de uso, veredito do
  Status, resultado de uma decisão. Um por bloco.
- **Title** (600, 17px): título de tela, de painel, de sessão e de categoria.
- **Body** (400, 16px): texto corrido, botões e campos (abaixo de 16px o iOS dá zoom ao focar).
- **Reading** (400, 15px): motivo do pedido, objetivo da sessão, rótulo de controle, campo da Pergunta.
- **Secondary** (400, 14px): "Voltar", tabela do plano, nota de anotação.
- **Label** (400–600, 13px): ajuda, metadados, chips, abas, botões de texto.
- **Caption** (400–700, 12px): etiqueta de estado, chave técnica, detalhe do controle, nome da tela.
- **Counter** (700, 11px): só o número dentro de um círculo ou pílula.
- **Mono** (13px) para comando a decidir; **Mono Dense** (12,5px; 12px no comando copiável) para
  volume: Live, código, diferença.

Tamanhos usados uma vez, que não são papéis: 19px (primeiro título do plano), 18px (glifo `−`/`+` do
stepper) e 10px (horas no eixo do gráfico, repetidas na tabela logo abaixo).

**A Regra dos Papéis.** Texto novo escolhe um papel desta lista. Tamanho intermediário não se cria: se
12 é pouco e 13 é muito, o problema é de peso ou de cor. Números que mudam usam algarismos tabulares.

## Layout

Coluna única, largura de conteúdo real do dispositivo até um teto de 480px (`body { max-width:
480px; margin: 0 auto; }`, em `--page`) — no celular em pé a viewport já é mais estreita que isso;
a regra existe para não deixar o conteúdo esticar até a largura de uma janela do Telegram Desktop.
A barra de navegação e o painel alinham pelo mesmo `--page`. Com o celular deitado (560px ou mais
de largura e até 480px de altura), `--page` vai a 720px e as barras ficam mais baixas. Até 360px,
o estado da sessão desce para baixo do nome. Todo alvo de toque tem pelo menos 44px de altura; decisão
e resposta, 48px. Espaçamento em escala de 4px (`--space-1` a `--space-4`: 4/8/12/16px),
aplicada de forma crescente conforme o peso do elemento (linha de config usa `--space-2`, seção
usa `--space-4`). Fluxo vertical simples: cada tela é uma decisão ou uma lista. A única grade é o par
de cartões de uso no Início (`.usage-grid`, duas colunas).

## Elevation & Depth

**Plano por design.** Profundidade é comunicada por diferença de cor de fundo (`--card`, superfície
fixa própria) e por espaçamento, nunca por elevação simulada. Um cartão não "flutua" sobre o fundo; ele
só tem um tom ligeiramente diferente. O que cobre a tela (painel, diálogo) escurece o que está atrás
(`rgba(0, 0, 0, .5)` a `.55`).

### Shadow Vocabulary
- **Botão +** (`box-shadow: 0 6px 18px rgba(109, 94, 248, .35)`): a única sombra do sistema. O botão
  sobe acima da barra, e a sombra o separa do conteúdo que rola por baixo. Com o celular deitado, ele
  volta para dentro da barra e a sombra some.

### Named Rules
**A Regra da Superfície Única.** Nenhum outro elemento recebe sombra, nem no hover, nem no toque. O
toque é confirmado por `transform: scale(.97)` no `:active` dos botões — um recuo físico sutil, não uma
elevação.

**A Regra do Travado Legível.** Um cartão travado continua legível: controles cinza e o botão Editar
bastam para dizer que está travado. Nada cobre nem desfoca os valores. *Pendência:* o app ainda aplica
a camada `.card-lock-overlay` com `backdrop-filter: blur(1.5px)`; ela sai.

## Shapes

Raio cresce com o tamanho da peça: `--radius-sm` (8px) em campos, citações e linhas; `--radius-md`
(10px) em botões, avisos e opções; `--radius-lg` (12px) em cartões, diálogos e botões de decisão.
Fora dessa escala, três casos com motivo:
- **Pílula** (999px): etiqueta de estado, contador, aba da Pergunta, switch, barra de uso.
- **Painel** (18px, só em cima): a folha que sobe do rodapé.
- **Encosto** (4px): o lado em que o botão de decisão encosta na seta; também o código dentro do texto.

Contorno é sempre 1px neutro (`--border`). Âmbar no contorno só no pedido de permissão e em aviso que
pede ação. A opção escolhida troca o contorno pelo acento.

## Components

**Decisivo e comedido.** Cor forte só na decisão terminal (Permitir verde, Negar vermelho); tudo que
é reversível ou informativo fica deliberadamente neutro — cinza de superfície ou apenas contorno.

### Buttons
- **Shape:** raio médio (10px), pelo menos 44px de altura, largura 100% do container.
- **Primary (`.btn-primary`, igual ao default do elemento `button`):** fundo `--btn`, texto branco. Um
  por cartão.
- **Secondary (`.btn-secondary`) e Estado (`.state-actions button`):** fundo transparente, borda neutra
  1px, sem cor semântica — alternativa ou ação reversível.
- **Texto (`.btn-text`):** só o rótulo, 13px em `--link`, alinhado à margem do conteúdo.
- **Pílula (`.btn-chip`):** ações curtas do cartão de sessão, lado a lado; `.btn-chip-primary` marca a
  principal.
- **Success / Danger (`.tone-success` / `.tone-danger`):** fundo sólido, texto escuro — só na Decisão.
- **Disabled:** fundo `--border`, texto `--dica`, qualquer que seja o tom. Nunca só opacidade.
- **Focus:** contorno de 2px em `--link`, afastado 2px.
- **Active / Hover:** `:active` aplica `transform: scale(.97)` em 120ms. Hover (escurece 10%) só com
  mouse; nada depende dele.

### Decisão (`decisionControl`)
A peça central do app: a mesma em permissão e plano.
- **Anatomia:** à esquerda, a resposta contrária (Negar em vermelho; Pedir mudanças neutro); à direita,
  a principal em verde, dividida com uma seta que abre as demais. Altura de 48px.
- **Mais opções:** a lista abre embaixo, cada item com nome e consequência. Escolher "com nota" troca a
  lista pelo campo da nota, no mesmo lugar. A seta informa `aria-expanded`.
- **Atrito:** permitir pede confirmação; negar não, porque negar por engano não executa nada.
- **Envio:** todos os botões travam e o principal diz "Enviando…"; depois a tela mostra o que valeu.

### Cartão de permissão (`.perm-card`)
- **Estilo:** moldura âmbar com fundo âmbar a 6%, rótulo em caixa alta (12px, 700) e raio grande.
- **Ordem:** o que é, risco, motivo e, por último, o comando em mono sobre `--bg`, com rolagem própria.

### Etiqueta de estado (`.chip-activity`)
- **Estilo:** pílula com ponto de 8px e texto de 12px, sobre a própria cor diluída.
- **Tons:** verde executando, concluída ou permitida; âmbar esperando você ou incompleta; vermelho
  negada ou limite de uso atingido; cinza parada ou sem informação.
- **Pulso:** o ponto pulsar significa trabalho em andamento. *Pendência:* o app pulsa toda etiqueta
  verde, inclusive "Concluída" e "Permitida"; só "Executando" deveria.

### Opção da Pergunta (`.q-option`)
- **Estilo:** linha de pelo menos 48px com marca à esquerda (círculo para uma escolha, quadrado para
  várias), nome em 600 e descrição em 13px.
- **Estado:** escolhida ganha contorno e marca no acento e fundo a 12%.
- **Teclado:** na escolha única, um Tab chega ao grupo e as setas andam sem escolher.

### Painel (`.sheet`)
- **Estilo:** sobe do rodapé, até 88% da altura, alça no topo, título de 17px e "Fechar" com texto.
- **Comportamento:** entra em 180ms; fecha pelo botão, pelo fundo, por Esc e pelo Voltar do Telegram; o
  Tab fica dentro dele e o foco volta ao botão que abriu.

### Estado vazio (`.empty-state`)
- **Estilo:** ilustração de 180px, título curto, uma frase do que vai aparecer ali e a ação que resolve.

### Cards / Containers
- **Corner Style:** raio grande (12px).
- **Background:** `--card` (superfície fixa própria).
- **Shadow Strategy:** nenhuma — ver Elevation & Depth.
- **Internal Padding:** 12px (`--space-3`); 16px (`--space-4`) no cartão de sessão e no da Pergunta.

### Edit Lock (cabeçalho Editar/Salvar/Cancelar, Rodada 3)
- **Motivo:** evita gravação acidental ao tocar um campo de config sem querer — o card nasce
  travado, o dono precisa optar explicitamente por editar.
- **Estado travado:** um único botão "Editar" no topo-direita do card (`.card-head`); controles
  ficam `disabled` e perdem o acento de marca (ver Regra do Controle Cinza abaixo), mas continuam
  legíveis (ver A Regra do Travado Legível).
- **Estado destravado:** DOIS botões — "Salvar" (cor de ação padrão, grava tudo que mudou desde
  que destravou, em lote) e "Cancelar" (`.edit-toggle.cancel`, incolor, mesma família do Botão de
  Estado — descarta as edições sem gravar nada). Editar um campo já NÃO grava mais sozinho —
  decisão do dono na Rodada 3, substitui o comportamento original.

### Stepper (campo numérico, Rodada 3)
- **Estilo:** par de botões `−`/`+` (`.stepper-btn`, 44px, glifo de texto simples — não ícone SVG,
  mais compacto pra um controle tão pequeno) ao lado do `<input type=range>`/`<input type=number>`
  nativo, agrupados num wrapper (`.stepper-wrap`) pra nunca quebrar em linhas diferentes num
  container estreito.
- **Comportamento:** incremento/decremento aplica o mesmo passo já usado no chat (`steps_for()` do
  backend); no campo com intervalo, o botão correspondente desabilita no `minimum`/`maximum`.

### Chips (multi-seleção, Rodada 3)
- **Estilo:** botões lado a lado (`.chip-group`, `flex-wrap`), cada opção um `.tier-chip` — fundo
  transparente e borda neutra quando desmarcado. Os filtros de Decisões e Histórico usam a mesma peça.
- **Estado:** marcado usa o mesmo acento de marca que switch/select já usam (fundo `--btn`, texto
  branco) — mesma disciplina da Regra da Cor Rara, cor só no que está ativo.

### Editor de lista ordenada (cadeia de backends, Rodada 3)
- **Motivo:** única chave crítica editável remotamente além do piso automático — em troca, o
  controle NUNCA aceita texto livre (elimina o risco de typo silencioso que motivava mantê-la
  travada).
- **Estilo:** lista de linhas (`.chain-item`, fundo `--card`, borda `--border`) com botões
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
  visual distinta (`.cat-content`, fundo `--bg` dentro da moldura).
- **Ajuda de chave:** a própria chave (`.k-help`) é o gatilho — sublinhado pontilhado indicando
  que é tocável, sem ícone extra. Ao tocar, revela um parágrafo de ajuda (`.help-desc`, 13px)
  logo abaixo da linha.

### Ícones
- **Estilo:** traçado (`stroke: currentColor`, 2px, `stroke-linecap: round`), 16×16, sem
  preenchimento exceto no ícone "play" (triângulo sólido). Sempre acompanhado de texto. Exceções,
  todas com `aria-label`: o botão +, a seta da Decisão e os glifos do stepper e da lista ordenada.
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
  `--border`. Quatro abas (Início, Ações, Status, Configuração), ícone em cima + rótulo embaixo, e no
  centro o botão + (56px, redondo, acento cheio), que abre "Nova sessão".
- **Contador:** a aba Ações leva o número de pedidos esperando (vermelho, 11px), até "99+".
- **Estado:** aba ativa se destaca por cor (`--link`, o acento de leitura) — nunca por caixa/fundo
  sólido, diferente da tela de decisão terminal (aqui a cor marca "onde você está", não "o que
  você decidiu").
- **Convívio:** telas contextuais (plano, pergunta, permissão, Live) escondem a barra inteira — ela
  é só pra navegação entre seções, não compete com a decisão que está sendo pedida.

### Switch (config booleana)
- **Estilo:** trilho arredondado (`border-radius: 999px`, 44×24px com alvo de toque de 44px) + círculo deslizante via
  `::before`. Trilho `--border` desmarcado, `--btn` marcado; círculo sempre branco sólido.
- **Regra:** o switch substitui o texto do valor ao lado (`.v`) — o próprio estado marcado/
  desmarcado já demonstra o valor, mostrar os dois seria redundante.

### Select / Range / Number (config enum e numérica)
- **Select:** `<select>` nativo, fundo `--card` e borda `--border` —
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
  `::backdrop` escurecido (`rgba(0,0,0,.5)`).
- **Ações:** Cancelar (incolor, borda neutra — mesma família do Botão de Estado) / Salvar (cor de
  ação padrão), lado a lado.
- **Campo de modelo de IA (Rodada 3):** abre sempre com o `<input>` de texto de sempre — nunca
  espera rede pra abrir. Busca a lista real de modelos do provedor em paralelo; sucesso troca o
  input por um `<select>` (mesmo estilo do Select nativo); enquanto espera, mostra um aviso
  (`muted`) "Buscando modelos reais do provedor..."; falha troca esse mesmo aviso pro texto de
  erro — nunca fica sem nenhum sinal visível (ver Regra do Sinal Sempre Visível).

### Toast (feedback informativo)
- **Estilo:** card fixo no topo, abaixo do cabeçalho, fundo `--card`, borda `--border`,
  ícone (`check`/`x`/`alert-triangle`) tingido pela cor semântica (`--success`/`--danger`/
  `--warning`) + texto — a cor mora no ícone, nunca em faixa/fundo do card inteiro (mesma
  disciplina da Regra da Cor Rara).
- **Comportamento:** aparece e some sozinho em 5s, nunca bloqueia interação. Reservado a
  mensagens informativas (sucesso/falha/validação) — confirmação bloqueante antes de uma decisão
  importante continua sendo o diálogo nativo do Telegram (`tg.showConfirm`), nunca um toast.

## Do's and Don'ts

### Do:
- **Do** reservar o fundo sólido `--success`/`--danger` para a decisão terminal de uma tela
  (Permitir/Negar) — nunca para indicar sucesso de uma operação secundária (isso usa o toast próprio
  com ícone tingido, não fundo/faixa colorida).
- **Do** manter todo ícone acompanhado de texto (`iconLabel`); botão só com glifo exige `aria-label`.
- **Do** manter a paleta fixa em todo token novo — nenhum papel novo deriva de `--tg-theme-*`,
  mesmo quando o Telegram expuser um equivalente nativo.
- **Do** construir todo ícone via `createElementNS` com formas primitivas — nunca string HTML,
  nunca `<img>`/CDN.
- **Do** usar o controle nativo certo por tipo de dado (switch/select/range/number/dialog) em vez
  de botão genérico — e remover o texto duplicado do valor (`.v`) quando o próprio controle já o
  demonstra (exceto number puro e range, que têm razão documentada pra manter/ganhar rótulo).
- **Do** manter cor semântica em feedback informativo (toast) restrita ao ícone, nunca ao fundo/
  faixa do card inteiro — faixa lateral colorida é o clichê mais reconhecível de painel genérico.
- **Do** mostrar um sinal visível durante qualquer espera assíncrona (busca de rede, validação) —
  nunca deixar a tela muda enquanto algo carrega (**A Regra do Sinal Sempre Visível**, achado real
  do gate da Fase 16: sem isso, um provedor lento parecia travado).
- **Do** conferir 4,5 de contraste contra o fundo já misturado quando o texto fica sobre uma tinta.
- **Do** deixar todo controle travado sem o acento de marca (`--btn`) — switch, select e range
  desmarcados/travados usam só `--border`/`--dica`, nunca a cor de ação (**A Regra do Controle
  Cinza**, Fase 13). Cor de ação sobrevive só no cabeçalho Editar/Salvar/Cancelar, que nunca fica
  desabilitado.

### Don't:
- **Don't** aplicar `--success`/`--danger`/`--warning` a um botão de ação reversível (autônomo,
  piso) — essas ações ficam sempre incolores, com borda neutra.
- **Don't** adicionar `box-shadow` a mais nada além do botão + — o sistema é plano por decisão, não
  por descuido.
- **Don't** cobrir nem desfocar valores travados — quem abre a Configuração quase sempre só quer ler.
- **Don't** usar `--btn` como cor de texto — para escrever, o acento é `--link`.
- **Don't** reintroduzir `var(--tg-theme-*, ...)` em qualquer token — a paleta é fixa e própria,
  não deve variar por tema do cliente nem por claro/escuro (decisão do dono, Rodada 2 Fase 7).
- **Don't** carregar fonte, ícone ou estilo de CDN externo — a CSP do host (`style-src 'self'`,
  `script-src 'self' https://telegram.org`) proíbe, e é o motivo de todo ícone ser SVG traçado à
  mão em vez de uma biblioteca.
- **Don't** usar confirmação bloqueante (`tg.showConfirm`) pra mensagem informativa nem toast pra
  confirmação de decisão importante — os dois papéis são deliberadamente distintos (ver Toast).
- **Don't** reintroduzir borda lateral grossa colorida como substituto de ícone semântico — já foi
  tentado e revertido (Fase 10).
