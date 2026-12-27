/* Pergunta (Rodada 11): AskUserQuestion no padrão do prompt do Claude Code — uma pergunta por
 * vez, chip do cabeçalho, opções como linhas de toque (rótulo + descrição), prévia da opção,
 * "Outro" com texto livre, nota por pergunta e revisão antes de enviar.
 * Regras da Mini App: todo texto via textContent, nunca HTML por string. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;

  var T = {
    pt: { title: 'Pergunta', context: 'Contexto da sessão', of: ' de ', pickOne: 'Escolha uma',
          pickMany: 'Escolha uma ou mais', other: 'Outro…', otherPh: 'Escreva sua resposta',
          addNote: 'Adicionar nota', notePh: 'Nota para o Claude (opcional)', back: 'Anterior',
          next: 'Próxima', review: 'Revisar', reviewTitle: 'Revise antes de enviar',
          edit: 'Alterar', send: 'Enviar resposta', missing: 'Sem resposta',
          answerAll: 'Responda todas as perguntas.', answered: 'Esta pergunta já foi respondida.',
          unavailable: 'Pergunta indisponível — responda pelo chat.',
          note: 'Nota: ', preview: 'Prévia', sent: 'Resposta enviada.' },
    en: { title: 'Question', context: 'Session context', of: ' of ', pickOne: 'Pick one',
          pickMany: 'Pick one or more', other: 'Other…', otherPh: 'Type your answer',
          addNote: 'Add note', notePh: 'Note for Claude (optional)', back: 'Back',
          next: 'Next', review: 'Review', reviewTitle: 'Review before sending',
          edit: 'Change', send: 'Send answer', missing: 'No answer',
          answerAll: 'Answer every question.', answered: 'This question was already answered.',
          unavailable: 'Question unavailable — answer in chat.',
          note: 'Note: ', preview: 'Preview', sent: 'Answer sent.' }
  };
  var code = window.GK_LANG || 'en';
  var L = T[String(code).toLowerCase().indexOf('pt') === 0 ? 'pt' : 'en'];

  // Estado de cada pergunta: opções marcadas, "Outro" (ativo + texto) e nota.
  function novoEstado(perguntas) {
    return perguntas.map(function () {
      return { picks: [], otherOn: false, other: '', note: '', noteOpen: false };
    });
  }

  function respondida(est) {
    return est.picks.length > 0 || (est.otherOn && est.other.trim().length > 0);
  }

  function resumo(q, est) {
    var rotulos = est.picks.map(function (i) { return (q.options[i] || {}).label; });
    if (est.otherOn && est.other.trim()) rotulos.push(est.other.trim());
    return rotulos.join(', ');
  }

  function corpoDaResposta(perguntas, estados) {
    var answers = {};
    perguntas.forEach(function (q, qi) {
      var est = estados[qi];
      answers[String(qi)] = { options: est.picks.slice(),
                              other: est.otherOn ? est.other.trim() : '',
                              notes: est.note.trim() };
    });
    return { answers: answers };
  }

  // Tocar numa opção. Pergunta simples: uma só, e "Outro" desliga as outras (e vice-versa).
  function alternar(q, est, indice) {
    var pos = est.picks.indexOf(indice);
    if (q.multiSelect) {
      if (pos >= 0) est.picks.splice(pos, 1); else est.picks.push(indice);
      est.picks.sort(function (a, b) { return a - b; });
      return;
    }
    est.picks = pos >= 0 ? [] : [indice];
    est.otherOn = false;
  }

  function linhaOpcao(h, q, marcada, rotulo, descricao, aoTocar) {
    var b = h.el('button', 'q-option' + (marcada ? ' q-option-on' : ''));
    b.type = 'button';
    b.setAttribute('role', q.multiSelect ? 'checkbox' : 'radio');
    b.setAttribute('aria-checked', marcada ? 'true' : 'false');
    var marca = h.el('span', 'q-mark' + (q.multiSelect ? ' q-mark-box' : ''));
    if (marcada) marca.appendChild(h.icon('check'));
    b.appendChild(marca);
    var textos = h.el('span', 'q-option-text');
    textos.appendChild(h.el('span', 'q-option-label', rotulo));
    if (descricao) textos.appendChild(h.el('span', 'q-option-desc', descricao));
    b.appendChild(textos);
    b.onclick = aoTocar;
    return b;
  }

  function campoTexto(h, classe, valor, dica, aoMudar) {
    var t = document.createElement('textarea');
    t.className = 'q-textarea ' + classe;
    t.rows = 3;
    t.maxLength = 2000;
    t.placeholder = dica;
    t.setAttribute('aria-label', dica);
    t.value = valor;
    t.oninput = function () { aoMudar(t.value); };
    return t;
  }

  function previa(h, q, est) {
    var alvo = est.picks.length ? q.options[est.picks[est.picks.length - 1]] : null;
    if (!alvo || !alvo.preview) return null;
    var caixa = h.el('div', 'q-preview');
    caixa.appendChild(h.el('span', 'q-preview-label', L.preview + ' · ' + alvo.label));
    caixa.appendChild(h.el('pre', 'q-preview-body', alvo.preview));
    return caixa;
  }

  // Escolha única: um Tab chega ao grupo e as setas andam nele. Andar não escolhe, porque escolher
  // já avança para a próxima pergunta.
  function navegarPorSetas(lista) {
    var opcoes = Array.prototype.slice.call(lista.querySelectorAll('.q-option'));
    var marcada = opcoes.filter(function (o) { return o.getAttribute('aria-checked') === 'true'; })[0] || opcoes[0];
    opcoes.forEach(function (o) { o.tabIndex = o === marcada ? 0 : -1; });
    lista.onkeydown = function (ev) {
      var passo = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[ev.key];
      var i = opcoes.indexOf(document.activeElement);
      if (!passo || i < 0) return;
      ev.preventDefault();
      opcoes[(i + passo + opcoes.length) % opcoes.length].focus();
    };
  }

  // O redesenho troca os botões: devolve o foco à mesma opção, ou ao título quando a pergunta mudou.
  function devolverFoco(area, antes, mudou) {
    if (!antes) return;
    var alvo;
    if (mudou) {
      alvo = area.querySelector('.q-title');
      if (alvo) alvo.tabIndex = -1;
    } else alvo = antes.nota ? area.querySelector('.q-note') : area.querySelectorAll('.q-option')[antes.opcao];
    if (alvo) alvo.focus({ preventScroll: true });
  }

  function passo(h, q, est, redesenhar, aoEscolherSimples) {
    var card = h.el('section', 'card q-card');
    var topo = h.el('div', 'q-head');
    if (q.header) topo.appendChild(h.el('span', 'q-chip', q.header));
    topo.appendChild(h.el('span', 'q-badge', q.multiSelect ? L.pickMany : L.pickOne));
    card.appendChild(topo);
    card.appendChild(h.el('h2', 'q-title', q.question));
    var lista = h.el('div', 'q-options');
    lista.setAttribute('role', q.multiSelect ? 'group' : 'radiogroup');
    lista.setAttribute('aria-label', q.question);
    (q.options || []).forEach(function (o, oi) {
      lista.appendChild(linhaOpcao(h, q, est.picks.indexOf(oi) >= 0, o.label, o.description,
        function () {
          alternar(q, est, oi);
          redesenhar();
          if (!q.multiSelect && est.picks.length) aoEscolherSimples();
        }));
    });
    lista.appendChild(linhaOpcao(h, q, est.otherOn, L.other, '', function () {
      est.otherOn = !est.otherOn;
      if (est.otherOn && !q.multiSelect) est.picks = [];
      redesenhar();
    }));
    if (!q.multiSelect) navegarPorSetas(lista);
    card.appendChild(lista);
    if (est.otherOn) {
      card.appendChild(campoTexto(h, 'q-other', est.other, L.otherPh, function (v) { est.other = v; }));
    }
    var p = previa(h, q, est);
    if (p) card.appendChild(p);
    card.appendChild(notaDaPergunta(h, est, redesenhar));
    return card;
  }

  function notaDaPergunta(h, est, redesenhar) {
    if (est.noteOpen || est.note) {
      return campoTexto(h, 'q-note', est.note, L.notePh, function (v) { est.note = v; });
    }
    var b = h.iconLabel('button', 'edit', L.addNote);
    b.type = 'button';
    b.className = 'btn-text q-note-toggle';
    b.onclick = function () { est.noteOpen = true; redesenhar(); };
    return b;
  }

  // Abas no topo, como no prompt do Claude Code: uma por pergunta (com ✓ quando respondida) e a
  // última para a revisão. Também servem de progresso.
  function abas(h, perguntas, estados, vista, irPara) {
    var barra = h.el('nav', 'q-tabs');
    var posicao = vista.revisando ? perguntas.length : vista.atual;
    var feitas = estados.filter(respondida).length;
    barra.appendChild(h.el('span', 'q-progress',
      (vista.revisando ? feitas : vista.atual + 1) + L.of + perguntas.length));
    perguntas.forEach(function (q, qi) {
      var b = h.el('button', 'q-tab' + (qi === posicao ? ' q-tab-on' : '')
        + (respondida(estados[qi]) ? ' q-tab-done' : ''));
      b.type = 'button';
      if (respondida(estados[qi])) b.appendChild(h.icon('check'));
      b.appendChild(document.createTextNode(q.header || String(qi + 1)));
      b.onclick = function () { irPara(qi); };
      barra.appendChild(b);
    });
    var r = h.el('button', 'q-tab' + (vista.revisando ? ' q-tab-on' : ''), L.review);
    r.type = 'button';
    r.onclick = function () { irPara(perguntas.length); };
    barra.appendChild(r);
    return barra;
  }

  function revisao(h, perguntas, estados, irPara) {
    var card = h.el('section', 'card q-card');
    card.appendChild(h.el('h2', 'q-title', L.reviewTitle));
    perguntas.forEach(function (q, qi) {
      var est = estados[qi];
      var item = h.el('div', 'q-review-item');
      var topo = h.el('div', 'q-head');
      if (q.header) topo.appendChild(h.el('span', 'q-chip', q.header));
      var alterar = h.el('button', 'btn-text', L.edit);
      alterar.type = 'button';
      alterar.onclick = function () { irPara(qi); };
      topo.appendChild(alterar);
      item.appendChild(topo);
      item.appendChild(h.el('p', 'q-review-q', q.question));
      item.appendChild(h.el('p', respondida(est) ? 'q-review-a' : 'q-review-a meta-warn',
        respondida(est) ? resumo(q, est) : L.missing));
      if (est.note.trim()) item.appendChild(h.el('p', 'muted small', L.note + est.note.trim()));
      card.appendChild(item);
    });
    return card;
  }

  // Rascunho por pedido: fechar o app sem querer não perde o que já foi respondido.
  function draftKey(cardId) { return 'gk-q-' + cardId; }
  function loadDraft(cardId, perguntas) {
    try {
      var d = JSON.parse(window.sessionStorage.getItem(draftKey(cardId)) || 'null');
      return Array.isArray(d) && d.length === perguntas.length ? d : null;
    } catch (e) { return null; }
  }
  function saveDraft(cardId, estados) {
    try { window.sessionStorage.setItem(draftKey(cardId), JSON.stringify(estados)); } catch (e) { /* opcional */ }
  }
  function clearDraft(cardId) {
    try { window.sessionStorage.removeItem(draftKey(cardId)); } catch (e) { /* opcional */ }
  }

  function enviar(ctx, h, cardId, perguntas, estados, irPara, botao) {
    var falta = -1;
    estados.forEach(function (est, qi) { if (falta < 0 && !respondida(est)) falta = qi; });
    if (falta >= 0) { h.showToast(L.answerAll, 'warning'); irPara(falta); return; }
    botao.disabled = true;
    botao.textContent = h.L.sending;
    h.api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(cardId), corpoDaResposta(perguntas, estados))
      .then(function () {
        clearDraft(cardId);
        try { tg.HapticFeedback.notificationOccurred('success'); } catch (e) { /* opcional */ }
        return window.GK_UI.afterDecision(ctx, L.sent);
      })
      .catch(function (erro) {
        botao.disabled = false;
        botao.textContent = L.send;
        h.showToast(window.GK_UI.answerError(erro), 'danger');
      });
  }

  function contexto(h, texto) {
    var d = document.createElement('details');
    d.className = 'q-context';
    d.appendChild(h.el('summary', null, L.context));
    d.appendChild(h.el('pre', 'ctx', texto));
    return d;
  }

  function navegacao(h, vista, total, irPara, botaoEnviar) {
    var barra = h.el('div', 'q-nav decision-fixed');
    if (vista.atual > 0 || vista.revisando) {
      var ant = h.iconLabel('button', 'back', L.back);
      ant.type = 'button';
      ant.className = 'btn-secondary';
      ant.onclick = function () { irPara(vista.revisando ? total - 1 : vista.atual - 1); };
      barra.appendChild(ant);
    }
    if (vista.revisando || total === 1) {
      barra.appendChild(botaoEnviar);
    } else {
      var prox = h.el('button', 'btn-primary', vista.atual === total - 1 ? L.review : L.next);
      prox.type = 'button';
      prox.onclick = function () { irPara(vista.atual + 1); };
      barra.appendChild(prox);
    }
    return barra;
  }

  // Monta a tela de um card já carregado e aberto. Texto só via h.el/textContent.
  function montar(ctx, h, root, cardId, perguntas) {
    var estados = loadDraft(cardId, perguntas) || novoEstado(perguntas);
    if (h.onLeave) h.onLeave(function () { if (editado()) saveDraft(cardId, estados); });
    var vista = { atual: 0, revisando: false };
    var area = h.el('div', 'q-area');
    root.appendChild(area);
    var botaoEnviar = h.el('button', 'btn-primary q-send', L.send);
    botaoEnviar.type = 'button';
    botaoEnviar.onclick = function () { enviar(ctx, h, cardId, perguntas, estados, irPara, botaoEnviar); };
    function irPara(indice) {
      vista.revisando = indice >= perguntas.length;
      vista.atual = Math.max(0, Math.min(indice, perguntas.length - 1));
      desenhar();
    }
    var avanco = null, desenhada = -1;
    if (h.onLeave) h.onLeave(function () { clearTimeout(avanco); });
    function avancar() {
      // Pergunta simples respondida: avança sozinho, como no terminal. Qualquer outro toque redesenha
      // a tela e cancela o avanço; sem isso, "Próxima" somava com ele e pulava uma pergunta.
      if (perguntas.length > 1) avanco = setTimeout(function () { irPara(vista.atual + 1); }, 220);
    }
    function editado() {
      return estados.some(function (est) { return respondida(est) || est.otherOn || !!est.note.trim(); });
    }
    function desenhar() {
      clearTimeout(avanco);
      if (editado()) saveDraft(cardId, estados);
      var foco = document.activeElement;
      var antes = foco && area.contains(foco) ? {
        opcao: Array.prototype.indexOf.call(area.querySelectorAll('.q-option'), foco),
        nota: foco.classList.contains('q-note-toggle')
      } : null;
      var posicao = vista.revisando ? perguntas.length : vista.atual;
      h.clear(area);
      if (perguntas.length > 1) area.appendChild(abas(h, perguntas, estados, vista, irPara));
      area.appendChild(vista.revisando ? revisao(h, perguntas, estados, irPara)
        : passo(h, perguntas[vista.atual], estados[vista.atual], desenhar, avancar));
      area.appendChild(navegacao(h, vista, perguntas.length, irPara, botaoEnviar));
      devolverFoco(area, antes, posicao !== desenhada);
      desenhada = posicao;
    }
    desenhar();
    area.addEventListener('input', function () { saveDraft(cardId, estados); });
    return editado;
  }

  S.question = function (ctx, root, h) {
    root.appendChild(h.backLink());
    var cardId = ctx.card || '';
    var limpar = h.skeleton(root);
    h.api(ctx, 'GET', 'cards/' + encodeURIComponent(cardId)).then(function (json) {
      if (!h.active()) return;
      limpar();
      if (json.state !== 'open') { root.appendChild(h.el('p', 'muted', json.state === 'expired' ? h.L.cardExpired : L.answered)); return; }
      var perguntas = (json.payload && json.payload.questions) || [];
      if (!perguntas.length) { root.appendChild(h.el('p', 'err', L.unavailable)); return; }
      var ui = window.GK_UI;
      [ui.originLine(h, json), json.payload.context ? contexto(h, json.payload.context) : null,
       ui.cardTiming(h, json), ui.deadlineNote(h, json)]
        .forEach(function (no) { if (no) root.appendChild(no); });
      var editando = montar(ctx, h, root, cardId, perguntas);
      window.GK_SYNC.watchCard(ctx, h, json, editando);
    }).catch(function (erro) {
      if (!h.active()) return;
      limpar();
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired') { root.appendChild(h.el('p', 'err', L.unavailable)); return; }
      h.fallback(erro, function () { h.go('question', { card: cardId }); });
    });
  };
})();
