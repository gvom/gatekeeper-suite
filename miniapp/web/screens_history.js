/* Histórico de sessões (GATE-20261223-21): 30 dias, com retomada das que não terminaram.
 * Quem decide se pode retomar, e em qual pasta, é o PC. Todo texto via textContent. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;
  var T = {
    pt: { title: 'Histórico de sessões', all: 'Todas', unfinished: 'Não concluídas', completed: 'Concluídas',
          open: 'Aberta agora', st_completed: 'Concluída', st_incomplete: 'Falta trabalho', st_needs_user: 'Parou esperando você',
          st_unverified: 'Encerrada (não verificada)', st_interrupted: 'Interrompida no meio', untitled: 'Sem título',
          missing: 'Falta: ', reopen: 'Reabrir', more: 'Mostrar mais', none: 'Nenhuma sessão aqui nos últimos 30 dias.',
          noneHint: 'As sessões que você abrir no computador ficam listadas aqui, com o estado de cada uma e o que faltou.', seeAll: 'Ver todas',
          reopenQ: 'Abrir um terminal no computador e continuar esta sessão?', reopened: 'Terminal aberto. A sessão continua de onde parou.',
          off: 'Reabrir pelo celular está desligado. Ligue no computador com:',
          old: 'Este computador ainda não tem o histórico. Reinstale a suíte nele.',
          session_open: 'Esta sessão já está aberta.', already_completed: 'Esta sessão já foi concluída.',
          no_transcript: 'O registro desta sessão não existe mais no computador.', no_folder: 'A pasta desta sessão não existe mais.',
          rate_limited: 'Muitas aberturas seguidas. Espere um minuto.' },
    en: { title: 'Session history', all: 'All', unfinished: 'Not finished', completed: 'Finished',
          open: 'Open now', st_completed: 'Finished', st_incomplete: 'Work left', st_needs_user: 'Stopped waiting for you',
          st_unverified: 'Closed (not verified)', st_interrupted: 'Interrupted midway', untitled: 'Untitled',
          missing: 'Left: ', reopen: 'Reopen', more: 'Show more', none: 'No session here in the last 30 days.',
          noneHint: 'Sessions you open on the computer are listed here, with the status of each one and what was left.', seeAll: 'See all',
          reopenQ: 'Open a terminal on the computer and continue this session?', reopened: 'Terminal opened. The session continues where it stopped.',
          off: 'Reopening from the phone is off. Turn it on at the computer with:',
          old: 'This computer does not have the history yet. Reinstall the suite there.',
          session_open: 'This session is already open.', already_completed: 'This session is already finished.',
          no_transcript: 'The record of this session no longer exists on the computer.', no_folder: 'The folder of this session no longer exists.',
          rate_limited: 'Too many in a row. Wait a minute.' }
  };
  var code = window.GK_LANG || 'en';
  var PT = String(code).toLowerCase().indexOf('pt') === 0;
  var L = PT ? T.pt : T.en;
  var FILTERS = ['all', 'unfinished', 'completed'];
  var CHIP = { open: 'busy', completed: 'busy', incomplete: 'waiting', needs_user: 'waiting', interrupted: 'waiting', unverified: 'idle' };
  var ENABLE_CMD = 'gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true';

  function when(ts) {
    return new Date(ts * 1000).toLocaleString(PT ? 'pt-BR' : 'en-US', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function reopen(ctx, h, item, botao, depois) {
    tg.showConfirm(L.reopenQ, function (ok) {
      if (!ok) return;
      botao.disabled = true;
      h.api(ctx, 'POST', 'sessions-reopen/' + encodeURIComponent(item.sessionId), {}).then(function () {
        h.showToast(L.reopened, 'success');
        depois();
      }).catch(function (erro) {
        botao.disabled = false;
        var limite = !!erro && erro.message === 'http_429' && L.rate_limited;
        h.showToast(L[erro && erro.code] || limite || window.GK_UI.failText(erro), 'danger');
        depois();
      });
    });
  }

  function historyCard(ctx, h, item, ligado, depois) {
    var card = h.el('div', 'card history-card');
    card.appendChild(h.el('p', 'history-title', item.title || L.untitled));
    var chip = h.el('span', 'chip-activity chip-activity-' + (CHIP[item.state] || 'idle'));
    chip.appendChild(h.el('span', 'dot'));
    chip.appendChild(document.createTextNode(item.state === 'open' ? L.open : L['st_' + item.state] || L.st_unverified));
    card.appendChild(chip);
    card.appendChild(h.el('p', 'muted small', item.project + ' · ' + when(item.startedAt) + ' – ' + when(item.lastAt)));
    if ((item.pending || []).length) card.appendChild(h.el('p', 'small', L.missing + item.pending.join('; ')));
    if (item.canReopen && ligado) {
      var b = h.el('button', 'btn-secondary', L.reopen);
      b.type = 'button';
      b.onclick = function () { reopen(ctx, h, item, b, depois); };
      card.appendChild(b);
    }
    return card;
  }

  S.history = function (ctx, root, h) {
    root.appendChild(h.backLink());
    root.appendChild(h.el('h1', 'live-title', L.title));
    var filtro = 'all', paginas = 1, pedido = 0;
    var chips = h.el('div', 'chip-group');
    var area = h.el('div', 'home-list');
    FILTERS.forEach(function (f) {
      var c = h.el('button', 'tier-chip', L[f]);
      c.type = 'button';
      c.setAttribute('aria-pressed', String(f === filtro));
      c.onclick = function () { return filtrar(f); };
      chips.appendChild(c);
    });
    function filtrar(f) {
      filtro = f; paginas = 1;
      chips.childNodes.forEach(function (n, i) { n.setAttribute('aria-pressed', String(FILTERS[i] === f)); });
      return recarregar().catch(function (erro) { h.showToast(window.GK_UI.failText(erro), 'danger'); });
    }
    function vazio() {
      if (filtro === 'all') return window.GK_UI.emptyState(h, L.none, L.noneHint);
      // O botão some com a troca: o foco vai para o filtro que passou a valer.
      return window.GK_UI.emptyState(h, L.none, '', L.seeAll, function () { chips.firstChild.focus(); return filtrar('all'); });
    }
    root.appendChild(chips);
    root.appendChild(area);

    function desenhar(r) {
      var itens = r.items.map(function (i) {
        return { key: i.sessionId, data: [i, r.enabled], build: function () { return historyCard(ctx, h, i, r.enabled, recarregar); } };
      });
      if (!itens.length) itens.push({ key: 'vazio', data: filtro, build: vazio });
      if (!r.enabled && r.items.some(function (i) { return i.canReopen; })) {
        itens.unshift({ key: 'desligado', build: function () {
          var aviso = h.el('div', 'card warn');
          aviso.appendChild(h.el('p', null, L.off));
          aviso.appendChild(h.el('pre', 'cmd', ENABLE_CMD));
          return aviso;
        } });
      }
      if (r.next != null) itens.push({ key: 'mais', data: r.next, build: function () {
        var b = h.el('button', 'btn-text', L.more);
        b.type = 'button';
        b.onclick = function () { paginas += 1; recarregar(); };
        return b;
      } });
      window.GK_SYNC.reconcile(area, itens);
    }
    // Todas as páginas já abertas, em sequência: atualizar não encolhe a lista de quem rolou.
    function buscar(quantas, desde, acumulado) {
      return h.api(ctx, 'GET', 'sessions-history/' + filtro + '-' + desde).then(function (r) {
        var tudo = Object.assign({}, r, { items: acumulado.concat(r.items || []) });
        return quantas > 1 && r.next != null ? buscar(quantas - 1, r.next, tudo.items) : tudo;
      });
    }
    function recarregar() {
      var meu = (pedido += 1);
      return buscar(paginas, 0, []).then(function (r) {
        if (meu !== pedido || !h.active()) return null;  // trocou o filtro no meio
        desenhar(r);
        return r.version || '';
      });
    }
    recarregar().then(function (versao) {
      window.GK_SYNC.watch(ctx, h, { secao: 'history', versao: versao || '', recarregar: recarregar });
    }).catch(function (erro) {
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired') { area.appendChild(h.el('p', 'muted', L.old)); return; }
      h.fallback(erro, function () { h.go('history'); });
    });
  };
})();
