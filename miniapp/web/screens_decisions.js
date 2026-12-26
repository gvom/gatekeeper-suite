/* Decisões recentes: o que interrompeu, "isto foi um erro" e permissões lembradas por projeto.
 * O que pode ser lembrado é decidido no computador. Todo texto via textContent. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;
  var T = {
    pt: { title: 'Decisões e permissões', recent: 'Decisões recentes', blocked: 'Interromperam', all: 'Todas', none: 'Nada interrompeu hoje nem ontem.', noneAll: 'Nenhuma decisão hoje nem ontem.',
          noneAllHint: 'As decisões do Gatekeeper sobre os comandos do Claude aparecem aqui, com o motivo.', seeAll: 'Ver todas',
          d_allow: 'Permitida', d_deny: 'Negada', d_ask: 'Perguntada', why: 'Motivo',
          wrongBlock: 'Bloqueio errado', wrongAllow: 'Não devia ter liberado', unmark: 'Desfazer marcação', marked: 'Marcada como erro',
          markedToast: 'Anotado. Este caso entra na comparação de modelos.',
          remember: 'Permitir neste projeto por {d} dias', remembered: 'Pronto: o mesmo comando, nesta pasta, não pergunta mais até vencer.',
          rememberQ: 'Permitir sempre este comando, exatamente igual, nesta pasta, por {d} dias? Se o comando ou um arquivo citado mudar, volto a perguntar.',
          rules: 'Permissões lembradas', until: 'até ', revoke: 'Voltar a perguntar', revoked: 'Volto a perguntar por este comando.',
          no_decision: 'Esta decisão já saiu do registro.', no_rule: 'Esta permissão já tinha acabado.',
          not_rememberable: 'Este comando sempre pergunta.', old: 'Este computador ainda não tem esta tela. Reinstale a suíte nele.' },
    en: { title: 'Decisions and permissions', recent: 'Recent decisions', blocked: 'Interrupted you', all: 'All', none: 'Nothing interrupted you today or yesterday.', noneAll: 'No decision today or yesterday.',
          noneAllHint: 'Gatekeeper decisions about Claude commands show up here, with the reason.', seeAll: 'See all',
          d_allow: 'Allowed', d_deny: 'Denied', d_ask: 'Asked', why: 'Reason',
          wrongBlock: 'Wrong block', wrongAllow: 'Should not have been allowed', unmark: 'Undo mark', marked: 'Marked as wrong',
          markedToast: 'Noted. This case joins the model comparison.',
          remember: 'Allow in this project for {d} days', remembered: 'Done: the same command, in this folder, stops asking until it expires.',
          rememberQ: 'Always allow this command, exactly as it is, in this folder, for {d} days? If the command or a file it names changes, I ask again.',
          rules: 'Remembered permissions', until: 'until ', revoke: 'Ask again', revoked: 'I will ask about this command again.',
          no_decision: 'This decision is no longer in the log.', no_rule: 'This permission had already ended.',
          not_rememberable: 'This command always asks.', old: 'This computer does not have this screen yet. Reinstall the suite there.' }
  };
  var PT = String(window.GK_LANG || 'en').toLowerCase().indexOf('pt') === 0;
  var L = PT ? T.pt : T.en;
  var CHIP = { allow: 'busy', deny: 'waiting', ask: 'idle' };

  function quando(ts) {
    return new Date(ts * 1000).toLocaleString(PT ? 'pt-BR' : 'en-US', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function enviar(ctx, h, botao, rota, corpo, aviso, depois) {
    botao.disabled = true;
    return h.api(ctx, 'POST', rota, corpo).then(function () {
      h.showToast(aviso, 'success');
      return depois();
    }).catch(function (erro) {
      botao.disabled = false;
      h.showToast(L[erro && erro.code] || window.GK_UI.failText(erro), 'danger');
    });
  }

  function botao(h, classe, texto, acao) {
    var b = h.el('button', classe, texto);
    b.type = 'button';
    b.onclick = function () { return acao(b); };
    return b;
  }

  function cartao(ctx, h, item, dias, depois) {
    var d = h.el('div', 'card decision-card');
    var chip = h.el('span', 'chip-activity chip-activity-' + (CHIP[item.decision] || 'idle'));
    chip.appendChild(h.el('span', 'dot'));
    chip.appendChild(document.createTextNode(L['d_' + item.decision] || item.decision));
    d.appendChild(chip);
    d.appendChild(h.el('pre', 'cmd', item.command || item.tool));
    d.appendChild(h.el('p', 'muted small', [item.project, quando(item.ts)].filter(Boolean).join(' · ')));
    if (item.reason) d.appendChild(h.el('p', 'small', L.why + ': ' + item.reason));
    if (item.marked) d.appendChild(h.el('p', 'warn small', L.marked));
    if (item.canRemember) {
      d.appendChild(botao(h, 'btn-secondary', L.remember.replace('{d}', dias), function (b) {
        tg.showConfirm(L.rememberQ.replace('{d}', dias), function (ok) {
          if (ok) enviar(ctx, h, b, 'decisions-allow/' + encodeURIComponent(item.id), {}, L.remembered, depois);
        });
      }));
    }
    d.appendChild(botao(h, 'btn-text', item.marked ? L.unmark : item.decision === 'allow' ? L.wrongAllow : L.wrongBlock, function (b) {
      return enviar(ctx, h, b, 'decisions-mark/' + encodeURIComponent(item.id), { wrong: !item.marked },
        item.marked ? L.unmark : L.markedToast, depois);
    }));
    return d;
  }

  function regra(ctx, h, r, depois) {
    var d = h.el('div', 'card rule-card');
    d.appendChild(h.el('pre', 'cmd', r.command));
    d.appendChild(h.el('p', 'muted small', r.project + ' · ' + L.until + quando(r.expires)));
    d.appendChild(botao(h, 'btn-secondary', L.revoke, function (b) {
      return enviar(ctx, h, b, 'rules-revoke/' + encodeURIComponent(r.id), {}, L.revoked, depois);
    }));
    return d;
  }

  S.decisions = function (ctx, root, h) {
    root.appendChild(h.backLink());
    root.appendChild(h.el('h1', 'live-title', L.title));
    var todas = false, pedido = 0;
    var chips = h.el('div', 'chip-group'), area = h.el('div', 'home-list');
    [false, true].forEach(function (valor) {
      var c = botao(h, 'tier-chip', valor ? L.all : L.blocked, function () { return filtrar(valor); });
      c.setAttribute('aria-pressed', String(valor === todas));
      chips.appendChild(c);
    });
    function filtrar(valor) {
      todas = valor;
      chips.childNodes.forEach(function (n, i) { n.setAttribute('aria-pressed', String(Boolean(i) === valor)); });
      return recarregar().catch(function (erro) { h.showToast(window.GK_UI.failText(erro), 'danger'); });
    }
    function vazio() {
      if (todas) return window.GK_UI.emptyState(h, L.noneAll, L.noneAllHint);
      // O botão some com a troca: o foco vai para o filtro que passou a valer.
      return window.GK_UI.emptyState(h, L.none, '', L.seeAll, function () { chips.childNodes[1].focus(); return filtrar(true); });
    }
    root.appendChild(chips);
    root.appendChild(area);

    function desenhar(r) {
      var itens = [];
      if (r.rules.length) itens.push({ key: 'regras', build: function () { return h.el('h2', null, L.rules); } });
      r.rules.forEach(function (x) { itens.push({ key: 'r' + x.id, data: x, build: function () { return regra(ctx, h, x, recarregar); } }); });
      if (r.rules.length) itens.push({ key: 'decisoes', build: function () { return h.el('h2', null, L.recent); } });
      if (!r.items.length) itens.push({ key: 'vazio', data: todas, build: vazio });
      r.items.forEach(function (i) { itens.push({ key: i.id, data: i, build: function () { return cartao(ctx, h, i, r.days, recarregar); } }); });
      window.GK_SYNC.reconcile(area, itens);
    }
    function recarregar() {
      var meu = (pedido += 1);
      return h.api(ctx, 'GET', 'decisions' + (todas ? '?all=1' : '')).then(function (r) {
        if (meu === pedido && h.active()) desenhar(r);
        return r.version || '';
      });
    }
    recarregar().then(function (versao) {
      window.GK_SYNC.watch(ctx, h, { secao: 'decisions', versao: versao, recarregar: recarregar });
    }).catch(function (erro) {
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired') { area.appendChild(h.el('p', 'muted', L.old)); return; }
      h.fallback(erro, function () { h.go('decisions'); });
    });
  };
})();
