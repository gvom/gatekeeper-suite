# GATE-20261014-08 — Tela de pergunta no padrão do Claude Code (Rodada 11, Fase 7)

**Pais:**
- [GATE-20261010-12](telegram-miniapp-GATE-20261010-12-ui-plannotator.md) (UI da Rodada 10);
- sondagem 0.4 de [GATE-20261014-01](rodada11-GATE-20261014-01-sondagens.md).

## Pedido

A tela de pergunta continuava feia e com usabilidade ruim. Pesquisar como o Claude Code pede e
exibe perguntas, e montar a tela com os melhores componentes. O dono escolheu:
- "Outro" com texto;
- uma pergunta por vez, com revisão;
- cards com chip e prévia;
- nota por pergunta.

## Referência: o prompt do Claude Code (AskUserQuestion)

- Recebe de 1 a 4 perguntas. Cada uma tem `header` (chip curto), `question`, de 2 a 4 `options`
  com `label`, `description` e `preview` opcional, e `multiSelect`.
- "Outro" com texto livre sempre existe, e o texto digitado vira a resposta.
- A resposta volta em `updatedInput`: `answers` (pergunta → rótulo, ou lista em multiSelect) e
  `annotations` (pergunta → `{notes}`).

## Antes

- Um `<fieldset>` por pergunta, com a legenda em texto puro (`header — question`).
- Radios e checkboxes sem hierarquia, com a descrição colada no rótulo.
- Sem "Outro", e o servidor só aceitava índices.
- Prévia descartada no payload do card.
- Sem indicação de multiSelect.
- Só o `tg.MainButton` enviava, sem fallback.
- O MainButton nunca era limpo: ao voltar para a home, continuava visível com o handler velho.

## Depois

**`miniapp/web/screens_question.js`** (novo; a tela saiu do `app.js`):
- Abas no topo, uma por pergunta (✓ quando respondida) e uma de "Revisar", com o progresso
  "1 de N".
- Card da pergunta:
  - chip do `header` e selo "Escolha uma / uma ou mais";
  - título forte;
  - opções em linhas de toque (48px ou mais), com marca redonda ou quadrada, rótulo em negrito e
    descrição em cinza, e `role=radio/checkbox` com `aria-checked`.
- "Outro…" abre um campo de texto. Em pergunta simples, ele exclui as outras opções.
- A prévia da opção marcada aparece em bloco monoespaçado com rolagem.
- "Adicionar nota" abre a nota opcional da pergunta.
- Pergunta simples respondida avança sozinha (220ms), como no terminal.
- A revisão mostra cada resposta e nota, com "Alterar". Se falta alguma, o envio leva à primeira
  pergunta pendente.
- O botão "Enviar resposta" é próprio, e o MainButton aparece só na revisão.
- Ao sair da tela, o MainButton é limpo com `h.onLeave`, novo no `app.js` e executado por
  `stopTimers`.

**Backend:**
- `routes._validate_question` aceita a lista antiga ou `{options, other, notes}`:
  - "Outro" sozinho vale como resposta;
  - cada texto tem até 2000 caracteres, sem caracteres de controle (exceto `\n` e `\t`).
- `gatekeeper._miniapp_take_answers` revalida e guarda `other` e `notes` em `_QUESTION_EXTRAS`.
- `_question_answers(..., other)` monta a resposta:
  - "Outro" vira a resposta em pergunta simples;
  - em multiSelect, entra no fim da lista.
- `_question_annotations` monta as notas, e `updatedInput.annotations` só é gravado quando há nota.
- O payload do card passa `preview`, redigido e limitado a 2000 caracteres.
- O chat do Telegram não muda.

## Testes

| Arquivo | Casos |
|---|---|
| `tests/test_miniapp_routes.py` (+3) | "Outro" e nota aceitos; inválidos recusados (vazio, texto acima do teto, nota que não é texto, índice fora); controles removidos |
| `tests/test_question_miniapp_r11.py` (4) | "Outro" vira resposta e nota vira annotation; formato antigo continua; pergunta simples com duas opções recusada pelo hook; payload com prévia |
| `tests/test_miniapp_web_static.py` (+1) | chip, "Outro", nota, prévia, abas, revisão, limpeza do MainButton, `onLeave`, botão próprio; sem `innerHTML`; ordem dos scripts |

**Resultados:**
- Rotas, hook e estáticos: 73 passed.
- `npm test`: 28 passed.
- `gatekeeper/test_gatekeeper.py`: 868 OK.

**Smoke visual** (Chrome headless, 390×844, Telegram e API simulados; harness no scratchpad):
- 5 capturas:
  - pergunta 1 com prévia;
  - pergunta 2 multiSelect com "Outro" e nota;
  - revisão;
  - decisão com o select de piso.
- Nenhum erro de JS.
- O POST enviado tem o formato esperado: `{options, other, notes}` por pergunta.
- Ajustes feitos depois das capturas:
  - o progresso da revisão mostra quantas foram respondidas;
  - "Piso atual" só aparece quando não há select.
