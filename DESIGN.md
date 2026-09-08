---
name: Gatekeeper Suite — Telegram Mini App
description: Painel operacional que se funde ao tema do Telegram e marca decisões críticas com cor própria e deliberada
colors:
  aprovacao: "#2ea043"
  aprovacao-fg: "#ffffff"
  bloqueio: "#d32f2f"
  bloqueio-fg: "#ffffff"
  aviso: "#b26a00"
  aviso-fg: "#ffffff"
  erro-rede: "#c0392b"
  borda-fraca: "rgba(127,127,127,.15)"
  borda-media: "rgba(127,127,127,.25)"
  borda-forte: "rgba(127,127,127,.35)"
  fundo: "var(--tg-theme-bg-color, #ffffff)"
  texto: "var(--tg-theme-text-color, #111111)"
  dica: "var(--tg-theme-hint-color, #777777)"
  link: "var(--tg-theme-link-color, #2a7de1)"
  acao: "var(--tg-theme-button-color, #2a7de1)"
  acao-fg: "var(--tg-theme-button-text-color, #ffffff)"
  superficie: "var(--tg-theme-secondary-bg-color, #f3f4f6)"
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

**Creative North Star: "O Painel de Confiança"**

A Mini App não tem identidade visual própria no sentido convencional — ela se funde
deliberadamente ao tema do Telegram do dono (claro ou escuro, cores do cliente do usuário via
`--tg-theme-*`), porque é uma extensão do chat, não um produto à parte. A única identidade
autoral do sistema são os três papéis de cor semânticos (aprovação/bloqueio/aviso), reservados
exclusivamente ao que decide algo — nunca à decoração. É um painel para decisões de segurança
(aprovar/negar execução de comandos, ativar modo autônomo, revisar planos), então cada uso de cor
própria carrega peso: aparece pouco, e quando aparece, significa algo definitivo.

Superfícies são sempre planas (nenhuma sombra em todo o sistema); profundidade vem só de
espaçamento e de uma cor de superfície secundária (`--card`). Ícones são SVG traçados à mão em
formas geométricas simples (linha, círculo, polígono), nunca emoji, nunca biblioteca externa —
uma exigência estrutural da CSP do host (Telegram WebView), não só de estilo.

**Key Characteristics:**
- Tema 100% herdado do Telegram — nunca substitui `--tg-theme-*`, só soma papéis novos
- Cor própria só em decisões terminais (Allow/Deny) e nos papéis de estado (sucesso/perigo/aviso)
- Zero sombra — profundidade só por superfície (`--card`) e espaçamento
- Ícones SVG traçados, nunca emoji nem fonte de ícone

## Colors

A paleta não é uma escolha visual — é quase inteiramente herdada do usuário via tema nativo do
Telegram. A parte autoral é estreita e funcional: três papéis semânticos que carregam decisão.

### Primary
- **Verde Aprovação** (`#2ea043` claro / `#3fb950` escuro): a única cor que significa "isto foi
  aceito". Usada no botão Allow da tela de permissão e no botão que liga o modo autônomo. Nunca
  aparece em mais de um elemento por tela.

### Secondary
- **Vermelho Bloqueio** (`#d32f2f`, ou `var(--tg-theme-destructive-text-color)` quando o cliente
  Telegram expõe esse tema nativo): a única cor que significa "isto foi recusado". Usada só no
  botão Deny. Nunca reaproveitada para avisos ou erros de rede (esses usam `.err`, cor fixa
  `#c0392b`, deliberadamente distinta).
- **Âmbar Aviso** (`#b26a00` claro / `#d29922` escuro): reservado a estado de atenção que não é
  nem aprovação nem bloqueio — hoje sem uso ativo na UI, mantido como papel disponível para
  telas futuras (ex. confirmação de ação sensível).

### Neutral
- **Fundo** (`var(--tg-theme-bg-color)`): a tela inteira.
- **Texto** (`var(--tg-theme-text-color)`): todo texto de corpo.
- **Dica** (`var(--tg-theme-hint-color)`): texto secundário, rótulos de chave, metadados.
- **Link** (`var(--tg-theme-link-color)`): o botão "Voltar" e nada mais — não há links de
  navegação de texto em nenhum outro lugar do sistema.
- **Superfície** (`var(--tg-theme-secondary-bg-color)`): cartões (`.card`), botões neutros
  (`.btn-neutral`), esqueletos de carregamento.
- **Erro de Rede** (`#c0392b`): só para falha de conexão/API (`.err`) — deliberadamente distinta
  do Vermelho Bloqueio, pra nunca confundir "a API caiu" com "o dono negou".
- **Borda Fraca/Média/Forte** (`rgba(127,127,127,.15/.25/.35)`): três passos da mesma cinza
  neutra, crescendo com o peso do contorno — divisor de linha de config (fraca), aba inativa
  (média), botão de estado reversível (forte). Nunca usadas para ênfase, só para separar.

### Named Rules
**A Regra da Cor Rara.** Verde e vermelho aparecem no máximo uma vez cada por tela de decisão —
no botão Allow e no botão Deny. Nenhum outro elemento (título, ícone, texto) reaproveita essas
cores fora desse contexto, mesmo quando o significado pareceria relacionado.

**A Regra do Botão de Estado Incolor.** Ações reversíveis (ativar/desligar automático, subir/
descer piso) nunca levam `--success`/`--danger`/`--warning` — só borda neutra
(`rgba(127,127,127,.35)`) e fundo transparente. Pintar uma ação reversível como se fosse terminal
convida ao toque errado no lugar mais caro possível.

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

Dois tamanhos únicos, fora da escala de três passos e deliberadamente não promovidos a token
(cada um usado uma vez só): o badge do cabeçalho (12px) e o link "Voltar" (14px).

## Layout

Coluna única, largura de conteúdo real do dispositivo até um teto de 480px (`body { max-width:
480px; margin: 0 auto; }`) — no celular a viewport já é mais estreita que isso e a regra não tem
efeito nenhum; ela só existe para não deixar o conteúdo esticar até a largura de uma janela do
Telegram Desktop. Espaçamento em escala de 4px (`--space-1` a `--space-4`: 4/8/12/16px),
aplicada de forma crescente conforme o peso do elemento (linha de config usa `--space-2`, seção
usa `--space-4`). Sem grid — layout é sempre de fluxo vertical simples, refletindo que cada tela
é uma decisão ou uma lista, nunca um dashboard denso.

## Elevation & Depth

**Plano por design.** Não existe nenhum `box-shadow` no sistema. Profundidade é comunicada só por
diferença de cor de fundo (`--card`, uma superfície secundária derivada do tema) e por
espaçamento — nunca por elevação simulada. Um cartão não "flutua" sobre o fundo; ele só tem um
tom ligeiramente diferente.

### Named Rules
**A Regra da Superfície Única.** Nenhum elemento nunca recebe sombra, nem no hover, nem no toque.
O único feedback de interação é `transform: scale(.97)` no `:active` dos botões — um recuo físico
sutil, não uma elevação.

## Shapes

Raio de canto em três passos (`--radius-sm` 8px, `--radius-md` 10px, `--radius-lg` 12px):
elementos pequenos (linhas de esqueleto) usam `sm`; botões e a maioria dos controles usam `md`;
cartões e blocos de texto pré-formatado (`pre`) usam `lg`. Sem bordas decorativas — a única
borda visível no sistema é o contorno neutro (`rgba(127,127,127,.25-.35)`) das abas inativas e
dos botões de estado, sempre sutil, nunca um contorno de ênfase.

## Components

**Decisivo e comedido.** Cor forte só na decisão terminal (Allow verde, Deny vermelho); tudo que
é reversível ou informativo fica deliberadamente neutro — cinza de superfície ou apenas contorno.

### Buttons
- **Shape:** raio médio (10px), largura 100% do container (largura auto só no link de "Voltar").
- **Primary (`.btn-neutral`, default do elemento `button`):** fundo `--btn`/`--card` conforme o
  contexto, texto de contraste.
- **Success / Danger (`.btn-success` / `.btn-danger`):** fundo sólido `--success`/`--danger`,
  texto branco — reservados à decisão final de uma tela (Allow, Deny).
- **Estado (`.state-actions button`):** fundo transparente, borda neutra 1px, sem cor
  semântica — ações reversíveis (autônomo on/off, piso).
- **Hover / Focus / Active:** sem hover (contexto touch-first); `:active` aplica
  `transform: scale(.97)` com transição de 120ms.

### Cards / Containers
- **Corner Style:** raio grande (12px).
- **Background:** `--card` (superfície secundária do tema).
- **Shadow Strategy:** nenhuma — ver Elevation & Depth.
- **Internal Padding:** 12px (`--space-3`).

### Disclosure (categorias de config, ajuda de chave)
- **Categorias:** `<details>`/`<summary>` nativo — sem JS de toggle próprio, sem marcador
  customizado (o triângulo nativo do navegador é suficiente). `summary` tem o mesmo peso visual
  de um título de seção (17px, 600).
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

## Do's and Don'ts

### Do:
- **Do** reservar `--success`/`--danger` exclusivamente para a decisão terminal de uma tela
  (Allow/Deny) — nunca para indicar sucesso de uma operação secundária (isso usa
  `tg.showAlert`/texto, não cor).
- **Do** manter todo ícone acompanhado de texto (`iconLabel`), nunca um botão só com glifo.
- **Do** derivar qualquer cor nova de `--tg-theme-*` quando o Telegram expuser um papel
  equivalente (como `--danger` faz com `destructive-text-color`) antes de introduzir um valor
  estático novo.
- **Do** construir todo ícone via `createElementNS` com formas primitivas — nunca string HTML,
  nunca `<img>`/CDN.

### Don't:
- **Don't** aplicar `--success`/`--danger`/`--warning` a um botão de ação reversível (autônomo,
  piso) — essas ações ficam sempre incolores, com borda neutra.
- **Don't** adicionar `box-shadow` em nenhum elemento — o sistema é plano por decisão, não por
  descuido.
- **Don't** substituir ou sobrescrever `--bg`/`--fg`/`--btn`/`--card` — esses tokens pertencem ao
  tema do usuário no Telegram; papéis novos só somam, nunca competem com eles.
- **Don't** carregar fonte, ícone ou estilo de CDN externo — a CSP do host (`style-src 'self'`,
  `script-src 'self' https://telegram.org`) proíbe, e é o motivo de todo ícone ser SVG traçado à
  mão em vez de uma biblioteca.
