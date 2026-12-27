/* Tela de plano com anotação por toque (Rodada 10).
 *
 * Interação, rótulos rápidos e formato do feedback adaptados do plannotator
 * (https://github.com/backnotprop/plannotator), Copyright 2025-2026 backnotprop, licença MIT.
 * Reescrito em JS ES5 sem dependências; todo texto via textContent, nunca HTML por string. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;

  var T = {
    pt: { meta: 'Rodada {r} · {n} caracteres', tapHint: 'Toque num trecho para anotar.',
          comment: 'Comentar', remove: 'Remover do plano', good: 'Está bom', labels: 'Rótulos rápidos',
          note: 'Comentário', save: 'Salvar', cancel: 'Cancelar', del: 'Apagar',
          annotations: 'Anotações', none: 'Nenhuma anotação ainda.', general: 'Comentário geral',
          generalHint: 'Opcional: o que vale para o plano inteiro',
          execute: 'Executar', modify: 'Pedir mudanças', modifyNote: 'Pedir mudanças com nota…',
          autoReview: 'Auto revisar', discardQ: 'Executar descarta {n} anotação(ões). Continuar?',
          needFeedback: 'Anote um trecho ou escreva o que deve mudar.',
          confirm: 'Confirmar: ', decided: 'Este pedido já foi decidido.', askedChanges: 'Mudanças pedidas.', askedReview: 'Revisão automática pedida.',
          changed: 'O plano mudou desde que o pedido foi feito. Decida pelo chat.',
          edit: 'Editar', editHint: 'Texto em Markdown. Apague tudo para tirar o trecho.', edited: 'Editado',
          noteSel: 'Anotar seleção', fbReplace: 'Trocar isto', fbBy: 'por', tooBig: 'Edições grandes demais. Peça as mudanças por texto.',
          tooLong: 'Anotações longas demais para um envio só. Encurte ou remova algumas.',
          execEdits: 'Executar com {n} edição(ões) e o seu comentário geral?', discardExtra: ' As outras {n} anotação(ões) não vão junto.',
          diff: 'O que mudou desde a versão anterior', diffNone: 'Não há versão anterior para comparar.', diffSame: 'Nada mudou.',
          loading: 'Carregando…',
          removeNote: 'Não quero isto no plano.', fbTitle: 'Feedback sobre o plano',
          fbRemove: 'Remover isto', fbOn: 'Feedback sobre', fbGeneral: 'Comentário geral' },
    en: { meta: 'Round {r} · {n} characters', tapHint: 'Tap a passage to annotate it.',
          comment: 'Comment', remove: 'Remove from the plan', good: 'Looks good', labels: 'Quick labels',
          note: 'Comment', save: 'Save', cancel: 'Cancel', del: 'Delete',
          annotations: 'Annotations', none: 'No annotations yet.', general: 'General comment',
          generalHint: 'Optional: anything that applies to the whole plan',
          execute: 'Execute', modify: 'Request changes', modifyNote: 'Request changes with a note…',
          autoReview: 'Auto review', discardQ: 'Executing discards {n} annotation(s). Continue?',
          needFeedback: 'Annotate a passage or write what should change.',
          confirm: 'Confirm: ', decided: 'This request was already decided.', askedChanges: 'Changes requested.', askedReview: 'Auto review requested.',
          changed: 'The plan changed since the request. Decide in chat.',
          edit: 'Edit', editHint: 'Markdown text. Clear it to drop the passage.', edited: 'Edited',
          noteSel: 'Annotate selection', fbReplace: 'Replace this', fbBy: 'with', tooBig: 'Edits are too large. Ask for the changes in words.',
          tooLong: 'The notes are too long to send at once. Shorten or remove some.',
          execEdits: 'Execute with {n} edit(s) and your general comment?', discardExtra: ' The other {n} annotation(s) will not be sent.',
          diff: 'What changed since the previous version', diffNone: 'There is no previous version to compare.', diffSame: 'Nothing changed.',
          loading: 'Loading…',
          removeNote: "I don't want this in the plan.", fbTitle: 'Plan feedback',
          fbRemove: 'Remove this', fbOn: 'Feedback on', fbGeneral: 'General feedback' }
  };
  var code = window.GK_LANG || 'en';
  var PT = String(code).toLowerCase().indexOf('pt') === 0;
  var L = PT ? T.pt : T.en;

  // Os 10 rótulos rápidos do plannotator. `tip` vai junto no feedback para orientar o agente.
  var QUICK_LABELS = PT ? [
    { emoji: '❓', label: 'Esclarecer isto', tip: 'Explique melhor este trecho.' },
    { emoji: '🗺', label: 'Falta visão geral', tip: 'Dê o contexto antes do detalhe.' },
    { emoji: '🔍', label: 'Verificar isto', tip: 'Confirme no código antes de seguir.' },
    { emoji: '💡', label: 'Dê um exemplo', tip: 'Mostre um exemplo concreto.' },
    { emoji: '🧩', label: 'Siga o padrão existente', tip: 'Use os padrões que o projeto já tem.' },
    { emoji: '🔀', label: 'Considere alternativas', tip: 'Compare com outra abordagem.' },
    { emoji: '🛡', label: 'Sem regressão', tip: 'Garanta que nada existente quebre.' },
    { emoji: '✂', label: 'Fora do escopo', tip: 'Isto não foi pedido; tire.' },
    { emoji: '🧪', label: 'Precisa de testes', tip: 'Cubra com testes.' },
    { emoji: '👏', label: 'Boa abordagem', tip: '' }
  ] : [
    { emoji: '❓', label: 'Clarify this', tip: 'Explain this passage better.' },
    { emoji: '🗺', label: 'Missing overview', tip: 'Give context before details.' },
    { emoji: '🔍', label: 'Verify this', tip: 'Check the code before moving on.' },
    { emoji: '💡', label: 'Give me an example', tip: 'Show a concrete example.' },
    { emoji: '🧩', label: 'Match existing patterns', tip: 'Use the patterns the project already has.' },
    { emoji: '🔀', label: 'Consider alternatives', tip: 'Compare with another approach.' },
    { emoji: '🛡', label: 'Ensure no regression', tip: 'Make sure nothing existing breaks.' },
    { emoji: '✂', label: 'Out of scope', tip: 'This was not asked for; drop it.' },
    { emoji: '🧪', label: 'Needs tests', tip: 'Cover it with tests.' },
    { emoji: '👏', label: 'Nice approach', tip: '' }
  ];

  function fmt(texto, valores) {
    return String(texto).replace(/\{(\w+)\}/g, function (_m, k) { return valores[k] != null ? valores[k] : ''; });
  }

  // Uma linha de markdown vira um bloco (ou null). Código cercado é tratado em parseBlocks.
  function lineBlock(linha) {
    var m = /^(#{1,6})\s+(.*)$/.exec(linha);
    if (m) return { type: 'heading', level: m[1].length, text: m[2] };
    m = /^(\s*)(?:[-*]|\d+\.)\s+(.*)$/.exec(linha);
    if (m) return { type: 'item', depth: Math.floor(m[1].length / 2), text: m[2] };
    m = /^>\s?(.*)$/.exec(linha);
    if (m) return { type: 'quote', text: m[1] };
    if (/^\s*\|/.test(linha)) return { type: 'table', text: linha.trim() };
    return { type: 'para', text: linha.trim() };
  }

  // Markdown em blocos com id; cada bloco é uma âncora de anotação. O texto vai cru, sem HTML.
  // `from`/`to` são as linhas do bloco no plano: é por elas que uma edição volta para o arquivo.
  function parseBlocks(texto) {
    var blocos = [];
    var codigo = null;
    var linhas = String(texto || '').split(/\r\n|\r|\n/);
    linhas.forEach(function (linha, n) {
      if (/^\s*```/.test(linha)) {
        if (codigo) { codigo.to = n + 1; blocos.push(codigo); codigo = null; } else codigo = { type: 'code', text: '', from: n };
        return;
      }
      if (codigo) { codigo.text += (codigo.text ? '\n' : '') + linha; return; }
      if (!linha.trim()) return;
      var bloco = lineBlock(linha), antes = blocos[blocos.length - 1];
      if (bloco.type === 'table' && antes && antes.type === 'table' && antes.to === n) {
        antes.text += '\n' + bloco.text; antes.to = n + 1; return;
      }
      bloco.from = n; bloco.to = n + 1;
      blocos.push(bloco);
    });
    if (codigo) { codigo.to = linhas.length; blocos.push(codigo); }
    return blocos.map(function (b, i) { b.id = 'b' + i; b.source = linhas.slice(b.from, b.to).join('\n'); return b; });
  }

  // Rascunho por hash do plano: sobrevive a fechar a Mini App, some ao enviar a decisão.
  function draftKey(hash) { return 'gk-plan-draft:' + String(hash || '').slice(0, 32); }
  function loadDraft(hash) {
    try {
      var d = JSON.parse(window.localStorage.getItem(draftKey(hash)) || 'null');
      if (d && Array.isArray(d.anns)) return { anns: d.anns, general: String(d.general || '') };
    } catch (e) { /* sem storage */ }
    return { anns: [], general: '' };
  }
  function draftExists(hash) {
    var d = loadDraft(hash);
    return d.anns.length > 0 || Boolean(d.general.trim());
  }
  window.GK_UI = Object.assign(window.GK_UI || {}, { planDraftExists: draftExists });
  function saveDraft(hash, estado) {
    try { window.localStorage.setItem(draftKey(hash), JSON.stringify(estado)); } catch (e) { /* opcional */ }
  }
  function clearDraft(hash) {
    try { window.localStorage.removeItem(draftKey(hash)); } catch (e) { /* opcional */ }
  }

  function snippet(texto, max) {
    var t = String(texto || '').replace(/\s+/g, ' ').trim();
    return t.length > max ? t.slice(0, max - 1) + '…' : t;
  }

  // O feedback é texto para o agente, nunca HTML. O que pode quebrar a formatação: uma cerca de
  // código dentro do trecho (cerca mais longa que a maior sequência de crases) e aspas/linhas
  // dentro de uma citação curta (achatadas por `snippet`, aspas trocadas).
  function fence(texto) {
    var maior = 2;
    (String(texto).match(/`+/g) || []).forEach(function (s) { if (s.length > maior) maior = s.length; });
    var cerca = new Array(maior + 2).join('`');
    return [cerca, String(texto), cerca];
  }
  function quoted(texto) {
    return '"' + snippet(texto, 160).replace(/"/g, "'") + '"';
  }
  function blockquote(texto) {
    return '> ' + String(texto || '').replace(/\r?\n/g, '\n> ');
  }

  // Uma anotação no formato do plannotator (exportAnnotations).
  function exportOne(a, numero) {
    var n = numero + '. ';
    if (a.kind === 'delete') {
      return [n + L.fbRemove].concat(fence(a.text), [blockquote(L.removeNote)]);
    }
    if (a.kind === 'edit') {
      return [n + L.fbReplace].concat(fence(a.text), a.note ? [L.fbBy].concat(fence(a.note)) : [blockquote(L.removeNote)]);
    }
    if (a.kind === 'label' || a.kind === 'good') {
      var saida = [n + '[' + a.label + '] ' + L.fbOn + ': ' + quoted(a.text)];
      return a.tip ? saida.concat([blockquote(a.tip)]) : saida;
    }
    return [n + L.fbOn + ': ' + quoted(a.text), blockquote(a.note)];
  }

  function exportFeedback(estado) {
    var linhas = ['# ' + L.fbTitle, ''];
    estado.anns.forEach(function (a, i) { linhas = linhas.concat(exportOne(a, i + 1), ['']); });
    if (estado.general.trim()) linhas.push('## ' + L.fbGeneral, '', estado.general.trim(), '');
    return linhas.join('\n').trim();
  }

  var BLOCK_TAG = { item: 'div', quote: 'blockquote', code: 'pre', table: 'div', para: 'p' };

  // Negrito e código de linha viram nós; o resto continua texto puro.
  function inline(h, pai, texto) {
    String(texto).split(/(\*\*[^*]+\*\*|`[^`]+`)/).forEach(function (parte) {
      if (/^\*\*[^*]+\*\*$/.test(parte)) pai.appendChild(h.el('strong', null, parte.slice(2, -2)));
      else if (/^`[^`]+`$/.test(parte)) pai.appendChild(h.el('code', null, parte.slice(1, -1)));
      else if (parte) pai.appendChild(document.createTextNode(parte));
    });
    return pai;
  }

  function tableNode(h, texto) {
    var tabela = h.el('table');
    texto.split('\n').forEach(function (linha, i) {
      if (/^\|[\s:|-]+\|?$/.test(linha)) return;
      var tr = h.el('tr');
      linha.replace(/^\||\|$/g, '').split('|').forEach(function (celula) {
        tr.appendChild(inline(h, h.el(i ? 'td' : 'th'), celula.trim()));
      });
      tabela.appendChild(tr);
    });
    return tabela;
  }

  function blockNode(h, bloco, tag) {
    var no = h.el(tag || BLOCK_TAG[bloco.type] || 'p', 'plan-block plan-' + bloco.type);
    if (bloco.type === 'table') no.appendChild(tableNode(h, bloco.text));
    else if (bloco.type === 'code') no.textContent = bloco.text;
    else if (bloco.type === 'heading') no.appendChild(inline(h, h.el('span'), bloco.text));
    else inline(h, no, bloco.text);
    if (bloco.type === 'heading') no.classList.add('plan-h' + Math.min(4, bloco.level));
    if (bloco.type === 'item') no.style.paddingLeft = (12 + 16 * (bloco.depth || 0)) + 'px';
    no.setAttribute('data-block', bloco.id);
    return no;
  }

  function clearMark(no) {
    no.classList.remove('annotated', 'deleted');
    var antigo = no.querySelector('.ann-badge');
    if (antigo) no.removeChild(antigo);
  }

  // Marca os blocos anotados: número(s) da anotação; risco quando for remoção.
  function paintMarks(h, nos, estado) {
    Object.keys(nos).forEach(function (id) { clearMark(nos[id]); });
    estado.anns.forEach(function (a, i) {
      var no = nos[a.block];
      if (!no) return;
      no.classList.add(a.kind === 'delete' ? 'deleted' : 'annotated');
      var badge = no.querySelector('.ann-badge') || no.appendChild(h.el('span', 'ann-badge', ''));
      badge.textContent = badge.textContent ? badge.textContent + ',' + (i + 1) : String(i + 1);
    });
  }

  function sheetButton(h, texto, classe, aoTocar) {
    var b = h.el('button', classe, texto);
    b.type = 'button';
    b.onclick = aoTocar;
    return b;
  }

  // Compositor do comentário dentro do próprio sheet (mesmo gesto do plannotator).
  // Sair sem querer guarda o rascunho; Cancelar joga fora.
  function commentComposer(h, corpo, bloco, adicionar, fechar, chave) {
    var ui = window.GK_UI, rascunho = 'comentario-' + chave;
    h.clear(corpo);
    corpo.appendChild(h.el('blockquote', 'sheet-quote', snippet(bloco.text, 240)));
    var nota = document.createElement('textarea');
    nota.rows = 3;
    nota.maxLength = 2000;
    nota.placeholder = L.note;
    nota.setAttribute('aria-label', L.note);
    ui.keepDraft(nota, rascunho);
    corpo.appendChild(nota);
    var barra = h.el('div', 'sheet-actions');
    barra.appendChild(sheetButton(h, L.cancel, 'btn-secondary', function () { ui.dropDraft(rascunho); fechar(); }));
    barra.appendChild(sheetButton(h, L.save, 'btn-primary', function () {
      if (!nota.value.trim()) { nota.focus(); return; }
      ui.dropDraft(rascunho);
      adicionar({ kind: 'comment', note: nota.value.trim() });
    }));
    corpo.appendChild(barra);
    nota.focus();
  }

  // Edita o Markdown das linhas do bloco. Texto igual ao original desfaz a edição.
  function editComposer(h, corpo, bloco, atual, adicionar, fechar, chave) {
    var ui = window.GK_UI, rascunho = 'edicao-' + chave;
    h.clear(corpo);
    var campo = document.createElement('textarea');
    campo.rows = Math.min(12, bloco.source.split('\n').length + 2);
    campo.maxLength = 8000;
    campo.className = 'plan-edit';
    campo.value = atual ? atual.note : bloco.source;
    campo.setAttribute('aria-label', L.edit);
    ui.keepDraft(campo, rascunho);
    corpo.appendChild(campo);
    corpo.appendChild(h.el('p', 'muted small', L.editHint));
    var barra = h.el('div', 'sheet-actions');
    barra.appendChild(sheetButton(h, L.cancel, 'btn-secondary', function () { ui.dropDraft(rascunho); fechar(); }));
    barra.appendChild(sheetButton(h, L.save, 'btn-primary', function () {
      ui.dropDraft(rascunho);
      adicionar({ kind: 'edit', note: campo.value.trim() ? campo.value : '', from: bloco.from, to: bloco.to });
    }));
    corpo.appendChild(barra);
    campo.focus();
  }

  function labelChips(h, adicionar) {
    var grupo = h.el('div', 'chip-group label-chips');
    QUICK_LABELS.forEach(function (q) {
      grupo.appendChild(sheetButton(h, q.emoji + ' ' + q.label, 'tier-chip', function () {
        adicionar({ kind: 'label', label: q.label, tip: q.tip });
      }));
    });
    return grupo;
  }

  function blockActions(h, corpo, bloco, add, fechar, edicao, chave) {
    var acoes = h.el('div', 'block-actions');
    if (edicao) {
      acoes.appendChild(sheetButton(h, '✏ ' + L.edit, 'btn-secondary',
        function () { editComposer(h, corpo, bloco, edicao.atual, add, fechar, chave); }));
    }
    acoes.appendChild(sheetButton(h, '💬 ' + L.comment, 'btn-secondary',
      function () { commentComposer(h, corpo, bloco, add, fechar, chave); }));
    acoes.appendChild(sheetButton(h, '✂ ' + L.remove, 'btn-secondary tone-text-danger',
      function () { add({ kind: 'delete' }); }));
    acoes.appendChild(sheetButton(h, '👍 ' + L.good, 'btn-secondary',
      function () { add({ kind: 'good', label: L.good, tip: '' }); }));
    return acoes;
  }

  // `edicao` = {atual}: presente só quando este PC sabe gravar a edição e o toque foi no bloco todo.
  function openBlockSheet(h, bloco, adicionar, edicao, hash) {
    window.GK_SHEET(h, snippet(bloco.text, 60), function (corpo, fechar) {
      var add = function (a) {
        a.block = bloco.id;
        a.text = a.kind === 'edit' ? bloco.source : bloco.text;
        adicionar(a); fechar();
      };
      corpo.appendChild(h.el('blockquote', 'sheet-quote', snippet(bloco.text, 240)));
      corpo.appendChild(blockActions(h, corpo, bloco, add, fechar, edicao,
        hash + '-' + bloco.id + '-' + bloco.text));  // o texto separa dois trechos do mesmo bloco
      corpo.appendChild(h.el('p', 'field-label', L.labels));
      corpo.appendChild(labelChips(h, add));
    });
  }

  var KIND_ICON = { comment: '💬', delete: '✂', label: '🏷', good: '👍', edit: '✏' };

  // A rolagem pedida pelo script não obedece à regra do CSS para quem reduz movimento.
  function menosMovimento() {
    return !!window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function annotationItem(h, a, i, nos, remover) {
    var item = h.el('li', 'ann-item ann-' + a.kind);
    var topo = h.el('div', 'ann-head');
    topo.appendChild(h.el('span', 'ann-num', String(i + 1)));
    var rotulo = a.kind === 'delete' ? L.remove : a.kind === 'edit' ? L.edited : (a.label || L.note);
    topo.appendChild(h.el('span', 'ann-kind', (KIND_ICON[a.kind] || '') + ' ' + rotulo));
    topo.appendChild(sheetButton(h, L.del, 'btn-text', function (ev) { ev.stopPropagation(); remover(i); }));
    item.appendChild(topo);
    item.appendChild(h.el('p', 'ann-snippet', snippet(a.text, 120)));
    if (a.note) item.appendChild(h.el('p', 'ann-note', a.note));
    item.onclick = function () {
      var no = nos[a.block];
      if (no) no.scrollIntoView({ behavior: menosMovimento() ? 'auto' : 'smooth', block: 'center' });
    };
    return item;
  }

  function renderPanel(h, painel, estado, nos, remover) {
    h.clear(painel);
    painel.appendChild(h.el('h2', 'group-title', L.annotations + ' (' + estado.anns.length + ')'));
    if (!estado.anns.length) { painel.appendChild(h.el('p', 'muted small', L.none)); return; }
    var lista = h.el('ol', 'ann-list');
    estado.anns.forEach(function (a, i) { lista.appendChild(annotationItem(h, a, i, nos, remover)); });
    painel.appendChild(lista);
  }

  function postDecision(ctx, cardId, hash, valor, feedback, edicoes, ocupar) {
    var ui = window.GK_UI;
    ocupar(true);
    var corpo = { value: valor, feedback: feedback };
    if (edicoes && edicoes.length) corpo.edits = edicoes;
    return ui.api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(cardId), corpo)
      .then(function () {
        clearDraft(hash);
        ui.dropDraft('nota-' + cardId + '-modify');
        try { tg.HapticFeedback.notificationOccurred('success'); } catch (e) { /* opcional */ }
        return ui.afterDecision(ctx, { execute: ui.L.planSent, modify: L.askedChanges }[valor] || L.askedReview);
      })
      .catch(function (erro) {
        ocupar(false);
        ui.showToast(ui.answerError(erro), 'danger');
      });
  }

  function confirmThen(texto, acao) {
    tg.showConfirm(texto, function (ok) { if (ok) acao(); });
  }

  var EDITS_MAX = 12000;  // o mesmo teto do PC (plan_review/edits.py)
  var FEEDBACK_MAX = 12000;  // idem (suite_core/miniapp/routes.py)

  // Executar leva as edições e o comentário geral quando o PC sabe aplicá-los; as anotações, não.
  function executePlan(ctx, cardId, hash, estado, editavel, ocupar) {
    var edicoes = editavel ? estado.anns.filter(function (a) { return a.kind === 'edit'; })
      .map(function (a) { return { from: a.from, to: a.to, text: a.note }; }) : [];
    var nota = editavel ? estado.general.trim() : '';
    var fora = estado.anns.length - edicoes.length;
    if (edicoes.reduce(function (n, e) { return n + e.text.length; }, 0) > EDITS_MAX) {
      window.GK_UI.showToast(L.tooBig, 'warning'); return;
    }
    var aviso = edicoes.length || nota
      ? fmt(L.execEdits, { n: edicoes.length }) + (fora ? fmt(L.discardExtra, { n: fora }) : '')
      : fora ? fmt(L.discardQ, { n: fora }) : L.confirm + L.execute + '?';
    confirmThen(aviso, function () { postDecision(ctx, cardId, hash, 'execute', nota, edicoes, ocupar); });
  }

  // Executar com anotações pendentes avisa que elas não vão junto (ConfirmDialog do plannotator).
  // Pedir mudanças leva o feedback exportado; sem anotação nem comentário geral, pede a nota.
  function planDecision(ctx, h, cardId, hash, opcoes, estado, editavel, pedirTexto) {
    var enviar = function (valor, nota, ocupar) {
      if (valor === 'execute') {
        executePlan(ctx, cardId, hash, estado, editavel, ocupar);
        return;
      }
      if (valor === 'modify') {
        var geral = [estado.general, nota].filter(function (t) { return t && t.trim(); }).join('\n\n');
        var fb = exportFeedback({ anns: estado.anns, general: geral });
        if (!estado.anns.length && !geral.trim()) { window.GK_UI.showToast(L.needFeedback, 'warning'); pedirTexto(); return; }
        if (fb.length > FEEDBACK_MAX) { window.GK_UI.showToast(L.tooLong, 'warning'); return; }
        postDecision(ctx, cardId, hash, 'modify', fb, null, ocupar);
        return;
      }
      confirmThen(L.confirm + L.autoReview + '?', function () { postDecision(ctx, cardId, hash, valor, '', null, ocupar); });
    };
    var itens = [];
    var mudancas = opcoes.indexOf('modify') >= 0;
    if (mudancas) itens.push({ code: 'modify', label: L.modifyNote, note: true, tone: 'neutral' });
    if (opcoes.indexOf('auto_review') >= 0) itens.push({ code: 'auto_review', label: L.autoReview, tone: 'neutral' });
    var barra = window.GK_UI.decisionControl(h, { code: 'execute', label: L.execute, tone: 'success' }, itens, enviar,
      mudancas ? { code: 'modify', label: L.modify, tone: 'neutral', icon: 'edit' } : null, 'nota-' + cardId);
    barra.classList.add('decision-fixed');
    return barra;
  }

  // Card primeiro: ele diz de qual sessão é o plano (Rodada 10: não mais o mais recente global).
  function loadPlan(ctx, h) {
    if (!ctx.card) return h.api(ctx, 'GET', 'plan/current').then(function (p) { return { plan: p, card: null }; });
    return h.api(ctx, 'GET', 'cards/' + encodeURIComponent(ctx.card)).then(function (card) {
      var rota = card.sessionId ? 'plan/session/' + encodeURIComponent(card.sessionId) : 'plan/current';
      return h.api(ctx, 'GET', rota).then(function (p) { return { plan: p, card: card }; }, function (erro) {
        // Pedido decidido: o plano pode não estar mais à espera, e isso não é erro de acesso.
        if (card.state !== 'open' && erro && erro.message === 'http_404' && erro.kind !== 'expired') return { plan: null, card: card };
        throw erro;
      });
    });
  }

  function generalBox(h, estado, salvar) {
    var caixa = h.el('div', 'general-box');
    var rotulo = h.el('label', 'field-label', L.general);
    rotulo.htmlFor = 'plan-general';
    caixa.appendChild(rotulo);
    var campo = document.createElement('textarea');
    campo.id = 'plan-general';
    campo.rows = 2;
    campo.maxLength = 4000;
    campo.placeholder = L.generalHint;
    campo.value = estado.general;
    campo.oninput = function () { estado.general = campo.value; salvar(); };
    caixa.appendChild(campo);
    return caixa;
  }

  // Documento com blocos tocáveis. Devolve o mapa id -> nó, para marcar e rolar.
  // Níveis de título em ordem, abaixo do nome da tela, mesmo que o plano comece em `##` ou salte um.
  function headingTags(blocos) {
    var pilha = [], tags = {};
    blocos.forEach(function (b) {
      if (b.type !== 'heading') return;
      while (pilha.length && pilha[pilha.length - 1] >= b.level) pilha.pop();
      pilha.push(b.level);
      tags[b.id] = 'h' + Math.min(6, pilha.length + 1);
    });
    return tags;
  }

  // Com papel de botão no próprio elemento, o leitor de tela deixaria de anunciar o título.
  function tapBlock(h, no, bloco, acao) {
    if (bloco.type !== 'heading') { h.asButton(no, acao); return; }
    h.asButton(no.firstChild, acao).onclick = null;  // o toque sobe até o título
    no.onclick = acao;
  }

  function renderDocument(h, root, blocos, aoTocar) {
    var artigo = h.el('article', 'plan-doc');
    var nos = {}, tags = headingTags(blocos);
    blocos.forEach(function (b) {
      var no = blockNode(h, b, tags[b.id]);
      if (aoTocar) tapBlock(h, no, b, function () { aoTocar(b); });
      nos[b.id] = no;
      artigo.appendChild(no);
    });
    root.appendChild(artigo);
    return nos;
  }

  // O que mudou desde a versão anterior; só busca quando o dono abre.
  function diffBox(ctx, h, sessionId) {
    var caixa = h.el('details', 'plan-diff');
    caixa.appendChild(h.el('summary', null, L.diff));
    var corpo = h.el('div', 'plan-diff-body');
    var pedido = false;
    caixa.appendChild(corpo);
    caixa.ontoggle = function () {
      if (pedido) return;
      pedido = true;
      corpo.textContent = L.loading;
      h.api(ctx, 'GET', 'plan/changes/' + encodeURIComponent(sessionId)).then(function (r) {
        h.clear(corpo);
        (r.lines || []).forEach(function (l) {
          corpo.appendChild(h.el('div', { '+': 'diff-add', '-': 'diff-del', '@': 'diff-gap' }[l.op] || 'diff-same',
            l.op === '@' ? '⋯' : l.op + ' ' + l.text));
        });
        if (!(r.lines || []).length) corpo.textContent = L.diffSame;
      }, function (erro) {
        var semVersao = !!erro && erro.message === 'http_404' && erro.kind !== 'expired';
        if (!semVersao) pedido = false;
        corpo.textContent = semVersao ? L.diffNone : window.GK_UI.failText(erro);
      });
    };
    return caixa;
  }

  // Trecho selecionado com o dedo ou o mouse: um botão flutuante anota só ele, e não o bloco todo.
  function selectionNote(h, nos, blocos, anotar) {
    if (typeof window.getSelection !== 'function') return;
    var botao = sheetButton(h, '💬 ' + L.noteSel, 'btn-primary selection-note', null);
    botao.hidden = true;
    var alvo = null;
    function aoSelecionar() {
      var sel = window.getSelection();
      var texto = sel && !sel.isCollapsed ? String(sel).trim() : '';
      var bloco = texto && blocos.filter(function (b) { return nos[b.id].contains(sel.anchorNode); })[0];
      alvo = bloco ? { id: bloco.id, text: texto } : null;
      botao.hidden = !alvo;
    }
    botao.onclick = function () {
      var escolhido = alvo;
      window.getSelection().removeAllRanges();
      botao.hidden = true;
      if (escolhido) anotar(escolhido);
    };
    document.body.appendChild(botao);
    document.addEventListener('selectionchange', aoSelecionar);
    h.onLeave(function () { document.removeEventListener('selectionchange', aoSelecionar); botao.remove(); });
  }

  function planMeta(h, plano) {
    return h.el('p', 'meta', fmt(L.meta, { r: plano.round, n: String(plano.plan || '').length }));
  }

  // Card aberto do tipo plano: anotação por toque, comentário geral, painel e decisão.
  function interactivePlan(ctx, h, root, plano, card) {
    var estado = loadDraft(plano.hash);
    var salvar = function () { saveDraft(plano.hash, estado); };
    var painel = h.el('section', 'ann-panel');
    var nos = {};
    var redesenhar = function () { salvar(); paintMarks(h, nos, estado); renderPanel(h, painel, estado, nos, remover); };
    function remover(i) { estado.anns.splice(i, 1); redesenhar(); }
    root.appendChild(h.el('p', 'muted small tap-hint', L.tapHint));
    var editavel = !!card.payload && card.payload.edits === true;  // quem espera a resposta sabe aplicar
    var blocos = parseBlocks(plano.plan);
    var editou = function (id) { return estado.anns.filter(function (a) { return a.kind === 'edit' && a.block === id; })[0]; };
    var anotar = function (bloco) {
      return function (a) {
        if (a.kind === 'edit') {
          estado.anns = estado.anns.filter(function (b) { return b !== editou(bloco.id); });
          if (a.note === bloco.source) { redesenhar(); return; }
        }
        estado.anns.push(a);
        redesenhar();
      };
    };
    nos = renderDocument(h, root, blocos, function (bloco) {
      var sel = typeof window.getSelection === 'function' && window.getSelection();
      if (sel && !sel.isCollapsed) return;  // o toque terminou uma seleção
      openBlockSheet(h, bloco, anotar(bloco), editavel ? { atual: editou(bloco.id) } : null, plano.hash);
    });
    selectionNote(h, nos, blocos, function (trecho) { openBlockSheet(h, trecho, anotar(trecho), null, plano.hash); });
    var geral = generalBox(h, estado, salvar);
    root.appendChild(geral);
    root.appendChild(painel);
    root.appendChild(planDecision(ctx, h, card.id, plano.hash, card.options || [], estado, editavel,
      function () { geral.querySelector('textarea').focus(); }));
    redesenhar();
    if (ctx.writeNote) geral.querySelector('textarea').focus();
    window.GK_SYNC.watchCard(ctx, h, card, function () {
      return estado.anns.length > 0 || window.GK_SYNC.hasDraft(root);
    });
  }

  S.plan = function (ctx, root, h) {
    root.appendChild(h.backLink());
    var limpar = h.skeleton(root);
    loadPlan(ctx, h).then(function (r) {
      if (!h.active()) return;
      limpar();
      var origem = r.card && window.GK_UI.originLine(h, r.card);
      if (origem) root.appendChild(origem);
      if (r.card && r.card.state !== 'open') root.appendChild(h.el('p', 'muted', L.decided));
      if (!r.plan) return;
      root.appendChild(planMeta(h, r.plan));
      if (r.plan.editable && r.card && r.card.sessionId && r.plan.round > 1) root.appendChild(diffBox(ctx, h, r.card.sessionId));
      var aberto = r.card && r.card.state === 'open' && r.card.kind === 'plan';
      if (aberto && r.card.payload && r.card.payload.hash && r.card.payload.hash !== r.plan.hash) {
        root.appendChild(h.el('p', 'warn', L.changed));
        aberto = false;
      }
      if (aberto) { interactivePlan(ctx, h, root, r.plan, r.card); return; }
      renderDocument(h, root, parseBlocks(r.plan.plan), null);
    }).catch(function (erro) { limpar(); h.fallback(erro, function () { h.go('plan', { card: ctx.card }); }); });
  };
})();
