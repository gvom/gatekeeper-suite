# Fase 4 do redesign de UX da Mini App — componentes de interação e fluxo

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 4)
**Fases anteriores:** Fase 1 (`GATE-20260906-04`), Fase 2 (`GATE-20260907-05`), Fase 3
(`GATE-20260907-06`), todas aprovadas.

## Goal

Melhorar os componentes de interação nas telas que já existem, sem mudar o que decidem:
`config` ganha categorias expansíveis/colapsáveis e ajuda tocável no lugar do `title`/tooltip
(invisível em touch); `question` ganha feedback de validação inline e indicador de progresso
quando há mais de uma pergunta; `plan` ganha um atalho para os botões de decisão quando o plano é
longo. Documentar a regra `MainButton` (ação única) vs. botões inline (múltiplas opções) para não
misturar por acidente no futuro.

## Architecture

**Estado atual (verificado em `miniapp/web/screens_read.js` e `app.js`):**
- `S.config` (`screens_read.js`) renderiza cada categoria como `<h2>` seguido da lista inteira,
  sempre expandida — uma tela com muitas categorias vira uma lista longa sem nenhuma forma de
  recolher o que não interessa agora.
- Ajuda de cada chave é só `k.title = s.help || s.description || ''` (`lista()`,
  `screens_read.js`) — um tooltip HTML nativo, que não abre com toque em touchscreen (só com
  hover, que não existe em mobile).
- `SCREENS.question` (`app.js`) só valida no clique do `tg.MainButton`: se alguma pergunta não
  foi respondida, `tg.showAlert(L.qAnswerAll)` — o usuário só descobre qual pergunta falta ao
  tentar enviar, sem nenhum indicador visual antes disso. Sem indicador de progresso quando há
  várias perguntas.
- `SCREENS.plan` (`app.js`) renderiza o markdown inteiro e, se houver `ctx.card` aberto, os
  botões de decisão (Execute/Modify/AutoReview) no FIM, depois do corpo do plano — um plano longo
  empurra a decisão para baixo do scroll, sem atalho para chegar lá.
- `MainButton` (área fixa nativa do Telegram) é usado hoje só em `question` (ação única: enviar
  resposta). Botões inline (`bar.appendChild(b)`) são usados em `permission`/`plan` (múltiplas
  opções terminais). A regra já existe implicitamente no código, mas não está documentada em
  lugar nenhum — fácil de misturar sem querer numa fase futura.

**Desenho:**
1. **Categorias expansíveis:** trocar `<h2>` + lista sempre visível por `<details><summary>` —
   elemento HTML nativo, sem JS de toggle (abre/fecha sozinho, acessível, funciona com toque).
   Essenciais continua sempre visível (não é `<details>` — é o resumo curado, sempre à mão).
2. **Ajuda tocável:** a chave (`k`) vira um "toggle" tocável (`role="button"`, `onclick` alterna
   `hidden` de um parágrafo de ajuda logo abaixo da linha) no lugar do `title`. Sem `title`
   nenhum — a ajuda só existe visível, nunca escondida atrás de hover.
3. **Validação inline + progresso:** um `change` delegado no `<form>` atualiza, a cada escolha, um
   marcador (ícone `check`) ao lado de cada `<legend>` já respondida, e um contador "X / N" no
   topo quando há mais de uma pergunta — sem esperar o clique de enviar para o usuário saber o
   que falta.
4. **Atalho de decisão:** quando o texto do plano passa de um tamanho (definido na Task, medido
   em caracteres), um botão "Ir para a decisão" aparece logo após os metadados (antes do corpo
   longo), rolando suavemente (`scrollIntoView`) até a barra de decisão.
5. **Documentar a regra `MainButton` vs. inline:** um comentário fixado perto de `SCREENS = {}`
   (registro central das telas) explicando a regra, para qualquer tela nova (Fase 5+ ou além)
   seguir o mesmo padrão sem redescobrir por tentativa e erro.

## Global Constraints

- CSP inalterada — sem CDN, sem `<style>`/`style=""` inline, sem `innerHTML`/`eval`
  (`tests/test_miniapp_web_static.py` continua verde a cada task).
- `<details>`/`<summary>` são elementos HTML padrão — nenhuma lib externa, nenhum JS de toggle
  próprio necessário para abrir/fechar.
- Nenhuma mudança de contrato de API (rotas, payloads) — só apresentação e interação client-side.
  Testes Python não deveriam precisar mudar nesta fase.
- `python -m pytest tests/ -q` verde antes e depois de cada task; `node -c` nos arquivos JS
  alterados; detector `impeccable` (`detect.mjs --json`) a cada task de UI.
- Gate manual ao vivo com o dono ao final.

## Task 1: Config — categorias expansíveis

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `S.config`: cada categoria (`resp.categories`) virou `<details><summary>{categoria}</summary>
  ...grupos/lista...</details>` no lugar de `h.el('h2', null, cat)` solto. Essenciais continua
  como está (sempre expandida, fora do `<details>`).
- [x] CSS: `summary` com o mesmo peso visual do `h2` atual (`font-size`, `margin`), cursor
  `pointer`, sem marcador customizado nenhum (o triângulo nativo do `<details>` basta).
- [x] Guardas de CSP verdes; `node -c screens_read.js`; detector `impeccable` sem achados; suíte
  completa verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/screens_read.js miniapp/web/app.css docs/superpowers/plans/2026-09-07-miniapp-ux-04-componentes-e-fluxo.md
git commit -m "feat: categorias expansiveis no config da Mini App"
```

## Task 2: Config — ajuda tocável

**Files:** `miniapp/web/screens_read.js` (`lista`), `miniapp/web/app.css`

- [x] `lista()`: removido `k.title = ...`; quando `s.help || s.description` existe, a chave (`k`)
  ganha `role="button"`, `tabindex="0"`, classe `k-help`, e `onclick` que alterna `hidden` de um
  novo `<p class="muted help-desc">` inserido logo após a `.row`, com o texto da ajuda. Chaves
  sem ajuda continuam sem nenhuma interação extra (não viram falso botão).
- [x] CSS: `.k-help` (sublinhado pontilhado, indicando que é tocável); `.help-desc` (recuo/espaço
  menor que os textos normais).
- [x] Guardas de CSP verdes; `node -c screens_read.js`; detector `impeccable` sem achados; suíte
  completa verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/screens_read.js miniapp/web/app.css docs/superpowers/plans/2026-09-07-miniapp-ux-04-componentes-e-fluxo.md
git commit -m "feat: ajuda tocavel no config da Mini App, no lugar do tooltip"
```

## Task 3: Question — validação inline + progresso

**Files:** `miniapp/web/app.js`

- [x] Cada `<fieldset>` ganha um marcador (span vazio no início do `<legend>`) que recebe
  `icon('check')` quando a pergunta correspondente tem ao menos uma opção marcada, e fica vazio
  caso contrário — atualizado por um `change` delegado no `<form>` (`atualizaValidacao`, não um
  listener por input), chamado uma vez também na montagem inicial.
- [x] Quando `perguntas.length > 1`: um parágrafo de progresso ("X / N") no topo da tela,
  atualizado pelo mesmo `change` delegado.
- [x] Comportamento de envio (`mb.onClick`) inalterado — a validação inline é aditiva, não
  substitui o `tg.showAlert(L.qAnswerAll)` que já existe como rede de segurança final.
- [x] i18n: nenhuma string nova necessária (o marcador é só o ícone; o contador usa `' / '` fixo,
  sem tradução — número é universal).
- [x] Guardas de CSP verdes; `node -c app.js`; detector `impeccable` sem achados; suíte completa
  verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/app.js docs/superpowers/plans/2026-09-07-miniapp-ux-04-componentes-e-fluxo.md
git commit -m "feat: validacao inline e progresso na tela question da Mini App"
```

## Task 4: Plan — atalho de decisão + documentar regra MainButton/inline

**Files:** `miniapp/web/app.js`

- [x] Quando `json.plan.length` passa de 1500 caracteres E existe um card de decisão aberto
  (`ctx.card`, dentro do branch que já confirma `c.state === 'open'`): um botão "Ir para a
  decisão" inserido via `root.insertBefore(jump, body)` — logo após os metadados, antes do corpo
  do plano — `onclick` faz `bar.scrollIntoView({ behavior: 'smooth', block: 'center' })` na
  barra de decisão (`bar.id = 'plan-decision-bar'`, só uso interno).
- [x] i18n `planJumpToDecision` pt/en.
- [x] Comentário fixado perto de `var SCREENS = {}` documentando a regra: `MainButton` (área fixa
  nativa) só para ação ÚNICA de uma tela (hoje: `question`); botões inline (`bar.appendChild`)
  para decisões com MÚLTIPLAS opções terminais (hoje: `plan`, `permission`) — nunca os dois na
  mesma tela para o mesmo fluxo de decisão.
- [x] Guardas de CSP verdes; `node -c app.js`; detector `impeccable` sem achados; suíte completa
  verde (1895 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/app.js docs/superpowers/plans/2026-09-07-miniapp-ux-04-componentes-e-fluxo.md
git commit -m "feat: atalho de decisao em planos longos e regra MainButton/inline documentada"
```

## Task 5: Gate manual da Fase 4 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-07-componentes-e-fluxo.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify).
- [x] Gate manual com o dono no Telegram real:
  1. Tela de config: categorias abrem/fecham ao tocar (Essenciais continua sempre visível). —
     [x] confirmado
  2. Tocar numa chave com ajuda mostra a descrição embaixo. — [x] confirmado
  3. Pergunta com 3 sub-perguntas: marcador de "respondida" aparece ao escolher, e o contador de
     progresso muda em tempo real. — [x] confirmado ("Sim, tudo funciona (esperado)")
  4. Plano longo: botão "Ir para a decisão" aparece e rola até os botões. — [x] aceito via
     revisão de código (difícil simular sinteticamente)
  5. Nenhuma regressão nos fluxos já aprovados (Fases 1/2/3 continuam funcionando). — [x]
     confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260908-07-componentes-e-fluxo.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 4 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-05-gate-final.md`
(Fase 5 do plano estratégico — gate final consolidado, `document` da skill `impeccable` gerando
`DESIGN.md` a partir do que foi efetivamente construído, atualização de
`docs/context/telegram-superficie-atual.md` e do índice do projeto).
