/* Sessões (Rodada 10): home com as sessões abertas agora, tela live por sessão, botão "+" de
 * sessão nova e links entre sessões. Registra-se em window.GK_SCREENS (definido por app.js).
 * Mesmas regras do resto da Mini App: todo texto via textContent, nunca HTML por string. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;

  var T = {
    pt: { resumedContinuing: 'Sessão retomada e continuando de onde parou.', usage5h: 'Janela de 5 horas', usageWeek: 'Janela semanal', resetsAt: 'reinicia ',
          governorOff: 'Governor desligado: as sessões não pausam antes de o limite de uso estourar.',
          noUsage: 'Sem dados de uso agora.', noSessions: 'Nenhuma sessão aberta agora.',
          noSessionsHint: 'Abra o Claude Code num terminal do computador. A sessão aparece aqui sozinha, para você acompanhar e responder.',
          howToSpawn: 'Como abrir pelo celular',
          busy: 'Executando', idle: 'Parada', waiting: 'Aguardando você', unknown: 'Sem sinal',
          paused: 'Pausada', waitingReset: 'Esperando o limite renovar',
          mode: 'Modo', live: 'Live',
          policyGive: 'Dar aval ao projeto', policyTake: 'Retirar aval do projeto',
          policyQ: 'Permitir até o arquivo mudar?',
          pinned: 'fixado pelo projeto', tokens: 'tokens', estimated: 'estimado',
          completed: 'Concluída', incomplete: 'Parada, falta trabalho', needsUser: 'Precisa de você',
          unverified: 'Parada (não verificada)', missing: 'Falta: ', newRequest: 'Novo pedido',
          sendNow: 'Enviar pedido', playHintBusy: 'A sessão está trabalhando: o texto entra no trabalho em andamento.',
          decide: 'Decidir',
          history: 'Histórico de sessões', play: 'Continuar', pause: 'Pausar', resume: 'Retomar', openLive: 'Ver live',
          link: 'Vincular', linked: 'Vinculada a ', unlink: 'Desvincular',
          modeManual: 'Manual', modeAuto: 'Autônomo', modeTotal: 'Autônomo total',
          modeHint: { manual: 'Você decide cada pedido.', auto: 'Decide sozinho e nega se a análise falhar.',
                      total: 'Decide sozinho e libera se a análise falhar.' },
          modeAutoQ: 'Ligar o Autônomo nesta sessão?',
          modeTotalQ: 'Ligar o Autônomo total nesta sessão? Ele libera até o que a análise não conseguir avaliar.',
          playTitle: 'Enviar pedido', playHint: 'Vai como se você tivesse digitado no terminal desta sessão.',
          send: 'Enviar', cancel: 'Cancelar', sent: 'Enviado. A sessão começa em instantes.',
          notIdle: 'A sessão voltou a trabalhar; espere ela parar.',
          more: 'Mais', links1: '1 vínculo', linksN: '{n} vínculos', close: 'Fechar',
          liveTitle: 'Live', liveOff: 'O live desta sessão está desligado. Ligue em Mais, no Início.', liveEmpty: 'Nada no terminal ainda.', liveLoading: 'Carregando…',
          liveUpdated: 'atualizado ',
          newTitle: 'Nova sessão', newFolder: 'Pasta do projeto', newPrompt: 'O que a sessão deve fazer?',
          newOpen: 'Abrir terminal', newOpened: 'Terminal aberto. A sessão aparece aqui em instantes.',
          newDisabled: 'Abrir sessão pelo celular está desligado. Ligue no computador com:',
          newEnableCmd: 'gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true',
          newNoDirs: 'Nenhuma pasta conhecida ainda. Abra uma sessão no computador uma vez, ou fixe pastas em GATEKEEPER_MINIAPP_SPAWN_DIRS.',
          newManual: 'A sessão nova começa em modo manual.',
          linkTitle: 'Vincular sessão', linkLocal: 'Outra sessão deste computador',
          linkCreate: 'Vincular', linkCreated: 'Sessões vinculadas.',
          linkInvite: 'Convite para outro computador', linkInviteMake: 'Gerar convite',
          linkInviteHint: 'Abra a Mini App do outro computador e cole em "Aceitar convite". Vale 10 minutos e uma vez.',
          linkCopy: 'Copiar', linkCopied: 'Copiado.',
          linkAccept: 'Aceitar convite', linkAcceptPlaceholder: 'Cole o código do convite',
          linkAccepted: 'Vínculo com o outro computador criado.',
          linkNone: 'Nenhuma outra sessão aberta neste computador.',
          linkHow: 'Vinculadas, as duas sessões podem trocar mensagens e pedidos.',
          end: 'Encerrar sessão', endQ: 'Encerrar {p}?', endBusy: 'Ela está trabalhando e vai parar no meio.',
          endKept: 'A conversa fica guardada no Histórico.', ended: 'Sessão encerrada.', endGone: 'Essa sessão já estava fechada.',
          endFailed: 'A sessão não encerrou. Feche no computador.',
          unlinkQ: 'Desvincular esta sessão?', unlinked: 'Vínculo encerrado.',
          roles: 'Papéis', rolesTitle: 'Quem faz o quê', rolesHint: 'O papel orienta as duas sessões. Ele não dá permissão nenhuma.',
          rolePair: 'Esta: {a} · Outra: {b}', goal: 'Objetivo em comum (opcional)', save: 'Salvar', peerGoal: 'Informado pelo outro computador: ', rolesSaved: 'Papéis definidos.', rolesHere: 'Papéis salvos só aqui: o outro computador não respondeu.', copyFail: 'Não deu para copiar. Selecione o código e copie.',
          productionQ: 'Com produção, toda escrita pedida pela outra sessão passa a depender de você, mesmo no Autônomo total. Continuar?',
          proposed: 'Uma das sessões sugeriu: ', acceptProposal: 'Aceitar sugestão', openRequests: '{n} pedido(s) em aberto',
          role: { free: 'livre', planner: 'planejador', executor: 'executor', frontend: 'frontend', backend: 'backend',
                  project: 'projeto', gatekeeper: 'gatekeeper', local: 'local', production: 'produção' } },
    en: { resumedContinuing: 'Session resumed and continuing where it stopped.', usage5h: '5-hour window', usageWeek: 'Weekly window', resetsAt: 'resets ',
          governorOff: 'Governor is off: sessions do not pause before the usage limit is hit.',
          noUsage: 'No usage data right now.', noSessions: 'No session open right now.',
          noSessionsHint: 'Open Claude Code in a terminal on the computer. The session shows up here by itself, for you to follow and answer.',
          howToSpawn: 'How to open one from the phone',
          busy: 'Running', idle: 'Stopped', waiting: 'Waiting for you', unknown: 'No signal',
          paused: 'Paused', waitingReset: 'Waiting for the limit to renew',
          mode: 'Mode', live: 'Live',
          policyGive: 'Give consent to the project', policyTake: 'Withdraw consent from the project',
          policyQ: 'Allow until the file changes?',
          pinned: 'pinned by the project', tokens: 'tokens', estimated: 'estimated',
          completed: 'Completed', incomplete: 'Stopped, work left', needsUser: 'Needs you',
          unverified: 'Stopped (not verified)', missing: 'Left: ', newRequest: 'New request',
          sendNow: 'Send request', playHintBusy: 'The session is working: the text joins the work in progress.',
          decide: 'Decide',
          history: 'Session history', play: 'Continue', pause: 'Pause', resume: 'Resume', openLive: 'View live',
          link: 'Link', linked: 'Linked to ', unlink: 'Unlink',
          modeManual: 'Manual', modeAuto: 'Autonomous', modeTotal: 'Full autonomous',
          modeHint: { manual: 'You decide each request.', auto: 'Decides on its own and denies if the analysis fails.',
                      total: 'Decides on its own and allows if the analysis fails.' },
          modeAutoQ: 'Turn Autonomous on for this session?',
          modeTotalQ: 'Turn Full autonomous on for this session? It allows even what the analysis could not assess.',
          playTitle: 'Send request', playHint: 'Sent as if you had typed it in this session terminal.',
          send: 'Send', cancel: 'Cancel', sent: 'Sent. The session starts in a moment.',
          notIdle: 'The session is working again; wait for it to stop.',
          more: 'More', links1: '1 link', linksN: '{n} links', close: 'Close',
          liveTitle: 'Live', liveOff: 'Live is off for this session. Turn it on in More, on Home.', liveEmpty: 'Nothing in the terminal yet.', liveLoading: 'Loading…',
          liveUpdated: 'updated ',
          newTitle: 'New session', newFolder: 'Project folder', newPrompt: 'What should the session do?',
          newOpen: 'Open terminal', newOpened: 'Terminal opened. The session shows up here in a moment.',
          newDisabled: 'Opening a session from the phone is off. Turn it on at the computer with:',
          newEnableCmd: 'gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true',
          newNoDirs: 'No known folder yet. Open a session on the computer once, or pin folders in GATEKEEPER_MINIAPP_SPAWN_DIRS.',
          newManual: 'The new session starts in manual mode.',
          linkTitle: 'Link session', linkLocal: 'Another session on this computer',
          linkCreate: 'Link', linkCreated: 'Sessions linked.',
          linkInvite: 'Invite for another computer', linkInviteMake: 'Create invite',
          linkInviteHint: 'Open the Mini App of the other computer and paste it under "Accept invite". Valid for 10 minutes, once.',
          linkCopy: 'Copy', linkCopied: 'Copied.',
          linkAccept: 'Accept invite', linkAcceptPlaceholder: 'Paste the invite code',
          linkAccepted: 'Link with the other computer created.',
          linkNone: 'No other session open on this computer.',
          linkHow: 'Once linked, the two sessions can exchange messages and requests.',
          end: 'End session', endQ: 'End {p}?', endBusy: 'It is working and will stop midway.',
          endKept: 'The conversation stays in History.', ended: 'Session ended.', endGone: 'That session was already closed.',
          endFailed: 'The session did not end. Close it on the computer.',
          unlinkQ: 'Unlink this session?', unlinked: 'Link closed.',
          roles: 'Roles', rolesTitle: 'Who does what', rolesHint: 'A role guides both sessions. It grants no permission.',
          rolePair: 'This one: {a} · Other: {b}', goal: 'Shared goal (optional)', save: 'Save', peerGoal: 'Given by the other computer: ', rolesSaved: 'Roles set.', rolesHere: 'Roles saved only here: the other computer did not answer.', copyFail: 'Could not copy. Select the code and copy it.',
          productionQ: 'With production, every write asked by the other session depends on you, even in Full autonomous. Continue?',
          proposed: 'One of the sessions suggested: ', acceptProposal: 'Accept suggestion', openRequests: '{n} open request(s)',
          role: { free: 'free', planner: 'planner', executor: 'executor', frontend: 'frontend', backend: 'backend',
                  project: 'project', gatekeeper: 'gatekeeper', local: 'local', production: 'production' } }
  };
  var code = window.GK_LANG || 'en';
  var L = T[String(code).toLowerCase().indexOf('pt') === 0 ? 'pt' : 'en'];
  var LOCALE = L === T.pt ? 'pt-BR' : 'en-US';

  function shortCwd(cwd) {
    var partes = String(cwd || '').split(/[\\/]/).filter(Boolean);
    return partes.slice(-2).join('/') || '';
  }
  function sessionTitle(s) {
    var pasta = String(s.cwd || '').split(/[\\/]/).filter(Boolean).pop();
    return pasta || s.name || String(s.sessionId || '').slice(0, 8);
  }
  function formatElapsed(s) {
    if (s == null) return '';
    s = Math.max(0, Math.floor(s));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h > 0 ? (h + 'h ' + m + 'min') : (m + 'min');
  }
  function formatTokens(n) {
    n = Number(n) || 0;
    return n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n);
  }
  function formatWhen(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleString(LOCALE, { dateStyle: 'short', timeStyle: 'short' });
  }
  function haptic(kind) {
    try { tg.HapticFeedback.notificationOccurred(kind); } catch (e) { /* opcional */ }
  }
  function confirmar(texto) {
    return new Promise(function (res) {
      if (tg && tg.showConfirm) tg.showConfirm(texto, res); else res(window.confirm(texto));
    });
  }

  // Com o painel aberto, o Tab dá a volta nele em vez de chegar aos botões cobertos.
  function prenderFoco(painel, ev) {
    var nos = Array.prototype.filter.call(painel.querySelectorAll('button,select,input,textarea,summary'), function (n) {
      return !n.disabled && n.offsetParent !== null;
    });
    if (!nos.length) { ev.preventDefault(); return; }
    var primeiro = nos[0], ultimo = nos[nos.length - 1], atual = document.activeElement;
    var fora = !painel.contains(atual);
    if (ev.shiftKey ? (fora || atual === primeiro || atual === painel) : (fora || atual === ultimo)) {
      ev.preventDefault();
      (ev.shiftKey ? ultimo : primeiro).focus();
    }
  }

  // Bottom sheet: painel que sobe do rodapé. `montar(corpo, fechar)` preenche o conteúdo.
  function openSheet(h, titulo, montar) {
    var fundo = h.el('div', 'sheet-backdrop');
    var painel = h.el('div', 'sheet');
    painel.setAttribute('role', 'dialog');
    painel.setAttribute('aria-modal', 'true');
    painel.appendChild(h.el('div', 'sheet-grip'));
    var topo = h.el('div', 'sheet-head');
    topo.appendChild(h.el('h2', 'sheet-title', titulo));
    var sair = h.iconLabel('button', 'x', L.close);
    sair.type = 'button';
    sair.className = 'btn-text sheet-close';
    sair.onclick = function () { fechar(); };
    topo.appendChild(sair);
    painel.appendChild(topo);
    painel.setAttribute('aria-label', titulo);
    painel.tabIndex = -1;
    var corpo = h.el('div', 'sheet-body');
    painel.appendChild(corpo);
    var antes = document.activeElement;
    function tecla(ev) {
      if (ev.key === 'Escape') { fechar(); return; }
      if (ev.key === 'Tab') prenderFoco(painel, ev);
    }
    function fechar() {
      document.removeEventListener('keydown', tecla);
      if (antes && antes.focus) antes.focus();
      if (fundo.parentNode) fundo.parentNode.removeChild(fundo);
      window.__gkSheetOpen = false;
      window.GK_CLOSE_SHEET = null;
      window.GK_UI.nativeBack();
    }
    fundo.onclick = function (ev) { if (ev.target === fundo) fechar(); };
    fundo.appendChild(painel);
    document.body.appendChild(fundo);
    window.__gkSheetOpen = true;
    window.GK_CLOSE_SHEET = fechar;  // Voltar do Telegram e troca de tela
    window.GK_UI.nativeBack();
    montar(corpo, fechar);
    document.addEventListener('keydown', tecla);
    if (painel.focus) painel.focus();
    return fechar;
  }
  window.GK_SHEET = openSheet;

  // Rótulo ligado ao campo: o toque no texto foca, e o leitor de tela diz o nome.
  var fieldSeq = 0;
  function appendField(h, corpo, texto, campo) {
    fieldSeq += 1;
    campo.id = 'field-' + fieldSeq;
    var rotulo = h.el('label', 'field-label', texto);
    rotulo.htmlFor = campo.id;
    corpo.appendChild(rotulo);
    corpo.appendChild(campo);
  }

  function usageCard(h, titulo, janela) {
    var card = h.el('div', 'card usage-card');
    var topo = h.el('div', 'usage-head');
    topo.appendChild(h.el('span', 'usage-title', titulo));
    var pct = janela && janela.utilization != null
      ? Math.max(0, Math.min(100, Number(janela.utilization) || 0)) : null;
    topo.appendChild(h.el('span', 'usage-pct', pct == null ? '—' : pct.toFixed(0) + '%'));
    card.appendChild(topo);
    if (pct == null) { card.appendChild(h.el('p', 'muted small', L.noUsage)); return card; }
    var trilha = h.el('div', 'usage-bar');
    var cheio = h.el('div', 'usage-bar-fill');
    cheio.style.width = pct + '%';
    cheio.style.background = pct >= 90 ? 'var(--danger)' : (pct >= 70 ? 'var(--warning)' : 'var(--success)');
    trilha.appendChild(cheio);
    card.appendChild(trilha);
    if (janela.resetsAt) card.appendChild(h.el('p', 'muted small', L.resetsAt + formatWhen(janela.resetsAt)));
    return card;
  }

  var ACTIVITY = { busy: 'busy', idle: 'idle', waiting: 'waiting' };

  // Como terminou o turno de uma sessão parada: [cor do chip, texto].
  var OUTCOME = { completed: ['done', 'completed'], incomplete: ['waiting', 'incomplete'],
                  needs_user: ['waiting', 'needsUser'], unverified: ['idle', 'unverified'] };

  function activityChip(h, s) {
    var renovando = s.status === 'waiting_reset';  // parada até o limite de uso voltar: nada a decidir
    var tipo = renovando ? 'idle' : (ACTIVITY[s.activity] || 'unknown');
    var texto = renovando ? L.waitingReset : (L[tipo] || L.unknown);
    var fim = !renovando && tipo === 'idle' && OUTCOME[s.outcome];
    if (fim) { tipo = fim[0]; texto = L[fim[1]]; }
    var chip = h.el('span', 'chip-activity chip-activity-' + tipo);
    chip.appendChild(h.el('span', 'dot'));
    chip.appendChild(document.createTextNode(texto));
    return chip;
  }

  function switchRow(h, rotulo, detalhe, marcado, travado, aoMudar) {
    var linha = h.el('label', 'control-row');
    var textos = h.el('span', 'control-text');
    textos.appendChild(h.el('span', 'control-label', rotulo));
    if (detalhe) textos.appendChild(h.el('span', 'control-detail', detalhe));
    linha.appendChild(textos);
    var sw = document.createElement('input');
    sw.type = 'checkbox';
    sw.className = 'switch';
    sw.checked = !!marcado;
    sw.disabled = !!travado;
    sw.onchange = function () { aoMudar(sw.checked, sw); };
    linha.appendChild(sw);
    return linha;
  }

  // Três modos (GATE-20261104-03): um controle só no lugar do liga/desliga + select de piso.
  // Internamente continuam `enabled` + `floor` (balanced = Autônomo, open = Autônomo total).
  var ORDEM_MODO = { manual: 0, auto: 1, total: 2 };

  function modeOf(auto) {
    if (!auto || !auto.enabled) return 'manual';
    return auto.floor === 'open' ? 'total' : 'auto';
  }

  // Corpo do POST `sessions-auto/<sid>`. Com o piso fixado pelo projeto não manda piso: a rota
  // recusaria (409) qualquer piso diferente do fixado.
  function modeBody(modo, auto) {
    if (modo === 'manual') return { enabled: false };
    var corpo = { enabled: true };
    if (!(auto && auto.floorPinned)) corpo.floor = modo === 'total' ? 'open' : 'balanced';
    return corpo;
  }

  // Subir libera mais coisa sem perguntar: confirmação explícita. Voltar nunca pergunta.
  function modeQuestion(de, para) {
    if (ORDEM_MODO[para] <= ORDEM_MODO[de]) return '';
    return para === 'total' ? L.modeTotalQ : L.modeAutoQ;
  }

  // Troca o modo mostrado e a explicação embaixo dele.
  function setMode(sel, modo) {
    sel.value = modo;
    if (sel.gkHint) sel.gkHint.textContent = L.modeHint[modo] || '';
  }

  function modeSelect(h, auto, aoMudar) {
    auto = auto || {};
    var caixa = h.el('div', 'mode-row');
    var linha = h.el('label', 'control-row');
    var textos = h.el('span', 'control-text');
    textos.appendChild(h.el('span', 'control-label', L.mode));
    var travado = !!auto.enabledPinned;
    if (travado || auto.floorPinned) textos.appendChild(h.el('span', 'control-detail', L.pinned));
    linha.appendChild(textos);
    var sel = document.createElement('select');
    sel.className = 'row-control compact-select';
    var opcoes = [['manual', L.modeManual]];
    // Piso fixado: só existe a posição ligada daquele piso.
    if (!auto.floorPinned || auto.floor !== 'open') opcoes.push(['auto', L.modeAuto]);
    if (!auto.floorPinned || auto.floor === 'open') opcoes.push(['total', L.modeTotal]);
    opcoes.forEach(function (par) {
      var op = document.createElement('option');
      op.value = par[0];
      op.textContent = par[1];
      sel.appendChild(op);
    });
    sel.gkHint = h.el('p', 'control-detail', '');
    setMode(sel, modeOf(auto));
    sel.disabled = travado;
    sel.onchange = function () { setMode(sel, sel.value); aoMudar(sel.value, sel); };
    linha.appendChild(sel);
    caixa.appendChild(linha);
    caixa.appendChild(sel.gkHint);
    return caixa;
  }

  // Rodada 11: a tela de decisão (app.js) usa o mesmo controle e a mesma confirmação.
  // Soma ao registro de app.js: trocar o objeto apagava `decisionControl` e quebrava a tela de plano.
  window.GK_UI = Object.assign(window.GK_UI || {}, {
    modeSelect: modeSelect,
    setMode: setMode,
    modeOf: modeOf,
    modeBody: modeBody,
    modeQuestion: modeQuestion,
    confirm: confirmar
  });

  function postAuto(ctx, h, s, corpo, rollback) {
    return h.api(ctx, 'POST', 'sessions-auto/' + encodeURIComponent(s.sessionId), corpo)
      .then(function (r) { s.auto = r.auto; haptic('success'); })
      .catch(function (erro) { rollback(); h.showToast(window.GK_UI.failText(erro), 'danger'); });
  }

  // Dar aval afrouxa, então confirma; retirar não pergunta.
  function policyButton(ctx, h, s, auto, trocar) {
    var dado = auto.policy.state === 'allow' || auto.policy.state === 'session';
    var b = h.el('button', 'btn-secondary', dado ? L.policyTake : L.policyGive);
    b.type = 'button';
    b.onclick = function () {
      var textos = window.GK_UI.L;
      var pergunta = (textos.policyAsk[auto.policy.asks] || textos.kindPolicySub) + ' ' + L.policyQ;
      return (dado ? Promise.resolve(true) : confirmar(pergunta)).then(function (ok) {
        if (!ok) return;
        b.disabled = true;
        return h.api(ctx, 'POST', 'sessions-policy/' + encodeURIComponent(s.sessionId),
          { value: dado ? 'deny' : 'allow', digest: auto.policy.digest })
          .then(function (r) { s.auto = r.auto; haptic('success'); trocar(r.auto); })
          .catch(function (erro) { b.disabled = false; h.showToast(window.GK_UI.answerError(erro, { changed: textos.policyChanged }), 'danger'); });
      });
    };
    return b;
  }

  function modeControl(ctx, h, s, auto) {
    if (!auto || !auto.policy) return modeRow(ctx, h, s, auto);
    var caixa = h.el('div');
    (function desenhar(atual) {
      caixa.textContent = '';
      caixa.appendChild(modeRow(ctx, h, s, atual));
      if (atual.policy) caixa.appendChild(policyButton(ctx, h, s, atual, desenhar));
    })(auto);
    return caixa;
  }

  function modeRow(ctx, h, s, auto) {
    return modeSelect(h, auto, function (modo, sel) {
      var anterior = modeOf(s.auto || auto);
      var aplicar = function () {
        postAuto(ctx, h, s, modeBody(modo, s.auto || auto), function () { setMode(sel, anterior); });
      };
      var pergunta = modeQuestion(anterior, modo);
      if (!pergunta) { aplicar(); return; }
      confirmar(pergunta).then(function (ok) { if (ok) aplicar(); else setMode(sel, anterior); });
    });
  }

  function liveSwitch(ctx, h, s, redraw) {
    return switchRow(h, L.live, null, s.live, false, function (ligado, sw) {
      h.api(ctx, 'POST', 'live-toggle/' + encodeURIComponent(s.sessionId), { enabled: ligado })
        .then(function () {
          // Rodada 11: o botão "Ver live" só aparecia depois de recarregar a tela.
          s.live = ligado; haptic('success'); sw.blur(); if (redraw) redraw();
        })
        .catch(function (erro) {
          sw.checked = !ligado;
          h.showToast(window.GK_UI.failText(erro), 'danger');
        });
    });
  }

  // O que se usa de vez em quando fica recolhido; aberto continua aberto quando o card se redesenha.
  var moreOpen = {};
  function moreBox(ctx, h, s, refresh) {
    var caixa = h.el('details', 'session-more');
    var n = (s.links || []).length;
    caixa.appendChild(h.el('summary', null,
      L.more + (n ? ' · ' + (n === 1 ? L.links1 : L.linksN.replace('{n}', n)) : '')));
    caixa.open = !!moreOpen[s.sessionId];
    caixa.ontoggle = function () { moreOpen[s.sessionId] = caixa.open; };
    var acoes = extraActions(ctx, h, s, refresh);
    caixa.appendChild(liveSwitch(ctx, h, s, function () {
      // Só a barra: "Ver live" aparece na hora, sem esperar a próxima consulta nem roubar o foco.
      var nova = extraActions(ctx, h, s, refresh);
      caixa.replaceChild(nova, acoes);
      acoes = nova;
    }));
    (s.links || []).forEach(function (l) { caixa.appendChild(linkRow(ctx, h, s, l, refresh)); });
    caixa.appendChild(acoes);
    return caixa;
  }

  function sessionHead(h, s) {
    var topo = h.el('div', 'session-card-head');
    var titulos = h.el('div', 'session-titles');
    titulos.appendChild(h.el('h2', 'session-title', sessionTitle(s)));
    titulos.appendChild(h.el('span', 'session-sub',
      // Sessão de outro agente de terminal diz qual; a do Claude Code segue como sempre.
      (s.agent ? s.agent + ' · ' : '') + shortCwd(s.cwd) + ' · ' + String(s.sessionId).slice(0, 8)));
    topo.appendChild(titulos);
    topo.appendChild(activityChip(h, s));
    return topo;
  }

  function sessionMeta(h, s) {
    var meta = h.el('div', 'session-meta');
    if (s.elapsedS != null) meta.appendChild(h.el('span', null, formatElapsed(s.elapsedS)));
    meta.appendChild(h.el('span', null, formatTokens(s.tokens) + ' ' + L.tokens));
    if (s.estimatedPercent != null) {
      meta.appendChild(h.el('span', null, s.estimatedPercent.toFixed(1) + '% · ' + L.estimated));
    }
    if (s.status === 'paused') meta.appendChild(h.el('span', 'meta-warn', L.paused));
    return meta;
  }

  function actionButton(h, iconName, texto, classe, aoTocar) {
    var b = h.iconLabel('button', iconName, texto);
    b.type = 'button';
    b.className = 'btn-chip ' + (classe || '');
    b.onclick = aoTocar;
    return b;
  }

  function pauseToggle(ctx, h, s, refresh) {
    var pausada = s.status === 'paused';
    var b = actionButton(h, pausada ? 'play' : 'pause', pausada ? L.resume : L.pause, '', function () {
      b.disabled = true;
      var rota = (pausada ? 'sessions-resume/' : 'sessions-pause/') + encodeURIComponent(s.sessionId);
      h.api(ctx, 'POST', rota, {}).then(function (r) {
        // GATE-20261104-01: o turno tinha sido encerrado no teto da pausa; o "continue" foi enviado.
        if (r && r.continued) h.showToast(L.resumedContinuing, 'success');
        return refresh();
      }).catch(function (erro) {
        b.disabled = false;
        h.showToast(window.GK_UI.failText(erro), 'danger');
      });
    });
    return b;
  }

  function sessionActions(ctx, h, s, refresh) {
    var barra = h.el('div', 'session-actions');
    var parada = s.activity === 'idle' && s.status !== 'paused';
    if (parada && s.status !== 'waiting_reset') {
      var feita = s.outcome === 'completed';
      barra.appendChild(actionButton(h, 'play', feita ? L.newRequest : L.play, feita ? '' : 'btn-chip-primary',
        function () { openPlaySheet(ctx, h, s); }));
    }
    if (s.activity === 'busy' && s.status !== 'paused' && s.status !== 'waiting_reset') {
      barra.appendChild(actionButton(h, 'play', L.sendNow, '', function () { openPlaySheet(ctx, h, s); }));
    }
    if (!parada && s.status !== 'waiting_reset') barra.appendChild(pauseToggle(ctx, h, s, refresh));
    return barra;
  }

  function endSession(ctx, h, s, refresh, botao) {
    var pergunta = [L.endQ.replace('{p}', function () { return sessionTitle(s); })];
    if (s.activity === 'busy' || s.activity === 'waiting') pergunta.push(L.endBusy);
    confirmar(pergunta.concat(L.endKept).join('\n\n')).then(function (ok) {
      if (!ok) return;
      botao.disabled = true;
      h.api(ctx, 'POST', 'sessions-close/' + encodeURIComponent(s.sessionId), {}).then(function () {
        h.showToast(L.ended, 'success');
        return refresh();
      }).catch(function (erro) {
        botao.disabled = false;
        if (erro && erro.code === 'no_session') { h.showToast(L.endGone, 'warning'); return refresh(); }
        h.showToast(erro && erro.code === 'close_failed' ? L.endFailed : window.GK_UI.failText(erro), 'danger');
      });
    });
  }

  function extraActions(ctx, h, s, refresh) {
    var barra = h.el('div', 'session-actions');
    if (s.live) {
      barra.appendChild(actionButton(h, 'eye', L.openLive, '', function () {
        h.go('live', { session: s.sessionId });
      }));
    }
    barra.appendChild(actionButton(h, 'link', L.link, '',
      function () { openLinkSheet(ctx, h, s, refresh); }));
    var encerrar = actionButton(h, 'x', L.end, 'btn-chip-danger', function () { endSession(ctx, h, s, refresh, encerrar); });
    barra.appendChild(encerrar);
    return barra;
  }

  // Pares aceitos pelo PC (suite_core/link_roles.py), nos dois sentidos.
  var ROLE_PAIRS = [['free', 'free'], ['planner', 'executor'], ['executor', 'planner'], ['frontend', 'backend'], ['backend', 'frontend'],
                    ['project', 'gatekeeper'], ['gatekeeper', 'project'], ['local', 'production'], ['production', 'local']];

  function pairText(par) {
    return L.rolePair.replace('{a}', L.role[par[0]] || par[0]).replace('{b}', L.role[par[1]] || par[1]);
  }

  function otherMember(s, link) {
    if (link.kind === 'local') return String(link.a === s.sessionId ? link.b : link.a);
    return String(link.local_sid === s.sessionId ? link.peer_sid : link.local_sid);
  }

  function openRolesSheet(ctx, h, s, link, refresh) {
    var outro = otherMember(s, link);
    var par = function (roles) { return [roles[s.sessionId] || 'free', roles[outro] || 'free']; };
    var rascunho = 'papeis-' + link.id;
    openSheet(h, L.rolesTitle, function (corpo, fechar) {
      function gravar(botao, dados) {
        botao.disabled = true;
        h.api(ctx, 'POST', 'links-roles/' + encodeURIComponent(link.id), dados)
          .then(function (r) {
            window.GK_UI.dropDraft(rascunho);
            haptic('success'); fechar(); refresh();
            if (r && r.peerNotified === false) h.showToast(L.rolesHere, 'warning'); else h.showToast(L.rolesSaved, 'success');
          })
          .catch(function (erro) { botao.disabled = false; failToast(h, erro); });
      }
      corpo.appendChild(h.el('p', 'muted small', L.rolesHint));
      if (link.proposal) {
        corpo.appendChild(h.el('p', null, L.proposed + pairText(par(link.proposal.roles))));
        var aceitar = h.el('button', 'btn-secondary', L.acceptProposal);
        aceitar.type = 'button';
        aceitar.onclick = function () { gravar(aceitar, { accept: link.proposal.at }); };
        corpo.appendChild(aceitar);
      }
      var escolha = document.createElement('select');
      escolha.className = 'row-control field';
      var atual = par(link.roles || {}).join('/');
      ROLE_PAIRS.forEach(function (p) {
        var op = document.createElement('option');
        op.value = p.join('/');
        op.textContent = pairText(p);
        escolha.appendChild(op);
      });
      escolha.value = atual;
      escolha.setAttribute('aria-label', L.rolesTitle);
      corpo.appendChild(escolha);
      var objetivo = document.createElement('textarea');
      objetivo.rows = 2;
      objetivo.maxLength = 300;
      // O objetivo que veio do outro computador só é mostrado: salvar os papéis não o torna do dono.
      objetivo.value = link.goalFromPeer ? '' : link.goal || '';
      window.GK_UI.keepDraft(objetivo, rascunho);
      appendField(h, corpo, L.goal, objetivo);
      if (link.goalFromPeer && link.goal) corpo.appendChild(h.el('p', 'muted small', L.peerGoal + link.goal));
      corpo.appendChild(sheetButtons(h, L.save, function (botao) {
        var p = escolha.value.split('/'), roles = {};
        roles[s.sessionId] = p[0];
        roles[outro] = p[1];
        var enviar = function () { gravar(botao, { roles: roles, goal: objetivo.value }); };
        if (p.indexOf('production') < 0 || escolha.value === atual) { enviar(); return; }
        confirmar(L.productionQ).then(function (ok) { if (ok) enviar(); });
      }, descartar(rascunho, fechar)));
    });
  }

  function linkRow(ctx, h, s, link, refresh) {
    var outro = link.kind === 'local'
      ? String(link.a === s.sessionId ? link.b : link.a).slice(0, 8)
      : (link.peer_name || String(link.peer_sid || '').slice(0, 8));
    var linha = h.el('div', 'link-row');
    var papel = link.roles && link.roles[otherMember(s, link)];
    var detalhe = (papel && papel !== 'free' ? ' (' + (L.role[papel] || papel) + ')' : '')
      + (link.open ? ' · ' + L.openRequests.replace('{n}', link.open) : '');
    linha.appendChild(h.iconLabel('span', 'link', L.linked + outro + detalhe));
    if (link.roles) {
      var papeis = h.el('button', 'btn-text', L.roles);
      papeis.type = 'button';
      papeis.onclick = function () { openRolesSheet(ctx, h, s, link, refresh); };
      linha.appendChild(papeis);
    }
    var sair = h.el('button', 'btn-text', L.unlink);
    sair.type = 'button';
    sair.onclick = function () {
      confirmar(L.unlinkQ).then(function (ok) {
        if (!ok) return;
        h.api(ctx, 'POST', 'links-close/' + encodeURIComponent(link.id), {})
          .then(function () { h.showToast(L.unlinked, 'success'); refresh(); })
          .catch(function (erro) { h.showToast(window.GK_UI.failText(erro), 'danger'); });
      });
    };
    linha.appendChild(sair);
    return linha;
  }

  var DECIDE_SCREENS = ['permission', 'question', 'plan'];

  // Um pedido só: abre direto nele. Vários, ou sem resposta: a lista de Ações, que já vem por prazo.
  function decideButton(ctx, h, s) {
    var b = h.el('button', 'btn-primary session-decide', L.decide + (s.pending > 1 ? ' (' + s.pending + ')' : ''));
    b.type = 'button';
    b.setAttribute('aria-label', b.textContent + ' · ' + sessionTitle(s));
    b.onclick = function () {
      b.disabled = true;
      return h.api(ctx, 'GET', 'pending').catch(function () { return {}; }).then(function (r) {
        if (!h.active()) return;
        if (window.__gkSheetOpen) { b.disabled = false; return; }  // abriu um painel enquanto esperava
        var meus = ((r && r.cards) || []).filter(function (c) {
          return c.sessionId === s.sessionId && c.kind !== 'suggestion' && c.kind !== 'session_stopped' && c.kind !== 'policy';
        });
        if (meus.length === 1 && DECIDE_SCREENS.indexOf(meus[0].kind) >= 0) h.go(meus[0].kind, { card: meus[0].id });
        else h.go('actions');
      });
    };
    return b;
  }

  // Quem espera o dono, depois quem parou sem terminar; o resto fica na ordem em que veio.
  function byAttention(sessoes) {
    function peso(s) {
      if (s.activity === 'waiting') return 0;
      return s.activity === 'idle' && (s.outcome === 'needs_user' || s.outcome === 'incomplete') ? 1 : 2;
    }
    return sessoes.map(function (s, i) { return { s: s, i: i }; })
      .sort(function (a, b) { return peso(a.s) - peso(b.s) || a.i - b.i; })
      .map(function (x) { return x.s; });
  }

  function sessionCard(ctx, h, s, refresh) {
    var card = h.el('div', 'card session-card');
    card.appendChild(sessionHead(h, s));
    if (s.goal) card.appendChild(h.el('p', 'session-goal', s.goal));
    if (s.currentPhase) card.appendChild(h.el('p', 'session-phase', s.currentPhase));
    if (s.outcomeReason) card.appendChild(h.el('p', 'session-phase', s.outcomeReason));
    if ((s.outcomePending || []).length) {
      var resto = s.outcomePending.length - 3;
      card.appendChild(h.el('p', 'session-phase', L.missing + s.outcomePending.slice(0, 3).join('; ') + (resto > 0 ? ' (+' + resto + ')' : '')));
    }
    card.appendChild(sessionMeta(h, s));
    if (s.activity === 'waiting') card.appendChild(decideButton(ctx, h, s));
    var controles = h.el('div', 'session-controls');
    controles.appendChild(modeControl(ctx, h, s, s.auto || { enabled: false, floor: 'balanced' }));
    card.appendChild(controles);
    var acoes = sessionActions(ctx, h, s, refresh);
    if (acoes.firstChild) card.appendChild(acoes);
    card.appendChild(moreBox(ctx, h, s, refresh));
    return card;
  }

  // Abrir pelo celular vem desligado: o botão só entra depois de saber o que este computador permite.
  function emptySessions(ctx, h) {
    var vazio = window.GK_UI.emptyState(h, L.noSessions, L.noSessionsHint);
    h.api(ctx, 'GET', 'sessions-new-dirs').then(function (r) {
      var pode = r.enabled && (r.dirs || []).length;
      if (r.enabled && !pode) return;  // sem pasta conhecida, o caminho é o terminal, que o texto já diz
      var b = h.el('button', pode ? 'btn-primary' : 'btn-secondary', pode ? L.newTitle : L.howToSpawn);
      b.type = 'button';
      b.onclick = function () { window.GK_NEW_SESSION(ctx, h); };
      vazio.appendChild(b);
    }).catch(function () { /* o texto acima vale sem a resposta */ });
    return vazio;
  }

  // O que o card mostra: o relógio e os tokens vêm com fração e mudariam o card a cada busca.
  function sessionData(s) {
    return Object.assign({}, s, { elapsedS: formatElapsed(s.elapsedS), tokens: formatTokens(s.tokens) });
  }

  // Home (Rodada 10): só as sessões abertas AGORA, atualizando quando algo muda (a cada 5s num PC
  // sem a rota `changes`). Não redesenha com um sheet aberto ou um campo em foco, para não roubar o
  // que o dono está fazendo.
  S.home = function (ctx, root, h) {
    var limpar = h.skeleton(root);
    var lista = h.el('div', 'home-list');
    function desenhar(resp) {
      var usage = resp.usage || {};
      var itens = [resp.governorEnabled === false
        ? { key: 'governor-off', build: function () { return h.el('p', 'card warn', L.governorOff); } }
        : { key: 'uso', data: usage, build: function () {
            var janelas = h.el('div', 'usage-grid');
            janelas.appendChild(usageCard(h, L.usage5h, usage.fiveHour));
            janelas.appendChild(usageCard(h, L.usageWeek, usage.sevenDay));
            return janelas;
          } }];
      var sessoes = byAttention(resp.sessions || []);
      if (!sessoes.length) itens.push({ key: 'vazio', build: function () { return emptySessions(ctx, h); } });
      sessoes.forEach(function (s) {
        itens.push({ key: 's-' + s.sessionId, data: sessionData(s), build: function () { return sessionCard(ctx, h, s, carregar); } });
      });
      itens.push({ key: 'historico', build: function () {
        var b = h.el('button', 'btn-text', L.history);
        b.type = 'button';
        b.onclick = function () { h.go('history'); };
        return b;
      } });
      window.GK_SYNC.reconcile(lista, itens);
    }
    function ocupado() {
      var foco = document.activeElement;
      // Checkbox/switch e select fechado não estão "em edição": antes, o foco que ficava no
      // switch tocado bloqueava todo redesenho da home até tocar em outro lugar.
      if (!foco || foco.type === 'checkbox' || foco.tagName === 'SELECT') return !!window.__gkSheetOpen;
      return window.__gkSheetOpen || /^(TEXTAREA|INPUT)$/.test(foco.tagName);
    }
    function carregar() {
      return h.api(ctx, 'GET', 'dashboard').then(function (resp) {
        if (!resp || resp.ok !== true || ocupado()) return null;
        desenhar(resp);
        return resp.version || '';
      });
    }
    h.api(ctx, 'GET', 'dashboard').then(function (resp) {
      if (!h.active()) return;
      limpar();
      if (!resp || resp.ok !== true) { h.fallback({ kind: 'server', path: 'sessions' }, function () { h.go('home'); }); return; }
      root.appendChild(lista);
      desenhar(resp);
      window.GK_SYNC.watch(ctx, h, { secao: 'home', versao: resp.version, recarregar: carregar, ocupado: ocupado,
                                     antigo: function () { h.poll(5000, carregar); } });
    }).catch(function (erro) { limpar(); h.fallback(erro, function () { h.go('home'); }); });
  };

  function liveRefresh(ctx, h, sid, partes) {
    return h.api(ctx, 'GET', 'live/' + encodeURIComponent(sid)).then(function (r) {
      partes.titulo.textContent = L.liveTitle + ' · ' + sessionTitle(r);
      partes.sub.textContent = shortCwd(r.cwd) + ' · ' + (L[r.status] || L.unknown);
      var tela = partes.tela;
      var colado = tela.scrollHeight - tela.scrollTop - tela.clientHeight < 40;
      tela.textContent = r.text || L.liveEmpty;
      if (colado) tela.scrollTop = tela.scrollHeight;
      liveClock(partes);
      return r.version || '';
    });
  }

  function liveClock(partes) { partes.rodape.textContent = L.liveUpdated + new Date().toLocaleTimeString(LOCALE); }

  // Live de UMA sessão (Rodada 10): aberto só pelo card de uma sessão com live ligado.
  S.live = function (ctx, root, h) {
    var sid = ctx.session || '';
    root.appendChild(h.backLink());
    var partes = { titulo: h.el('h1', 'live-title', L.liveTitle), sub: h.el('p', 'session-sub', ''),
                   tela: h.el('pre', 'live-terminal', ''), rodape: h.el('p', 'muted small', '') };
    root.appendChild(partes.titulo);
    root.appendChild(partes.sub);
    root.appendChild(partes.tela);
    root.appendChild(partes.rodape);
    // Rodada 11: o polling nasce sempre (antes só se a 1ª chamada desse certo), não sobrepõe
    // chamadas, pausa com o app em segundo plano e recua depois de erro.
    partes.tela.textContent = L.liveLoading;
    var leu = false;
    function atualizar() {
      return liveRefresh(ctx, h, sid, partes).then(function (versao) { leu = true; return versao; }, function (erro) {
        if (erro && erro.message === 'http_409') partes.tela.textContent = L.liveOff;
        // Sem nada lido ainda, o motivo ocupa o lugar do texto; depois, o que já foi lido fica.
        else (leu ? partes.rodape : partes.tela).textContent = window.GK_UI.failText(erro);
        throw erro;
      });
    }
    var vigia = {};
    var primeira = atualizar().then(function (versao) { vigia.versao = versao; }, function () { /* o aviso já está na tela */ });
    primeira.then(function () {
      window.GK_SYNC.watch(ctx, h, { secao: 'live', alvo: 'session=' + encodeURIComponent(sid), versao: vigia.versao,
                                     recarregar: atualizar, igual: function () { liveClock(partes); },
                                     antigo: function () { h.poll(3000, atualizar); } });
    });
  };

  function sheetButtons(h, rotuloOk, aoOk, fechar) {
    var barra = h.el('div', 'sheet-actions');
    var cancelar = h.el('button', 'btn-secondary', L.cancel);
    cancelar.type = 'button';
    cancelar.onclick = fechar;
    var ok = h.el('button', 'btn-primary', rotuloOk);
    ok.type = 'button';
    ok.onclick = function () { aoOk(ok); };
    barra.appendChild(cancelar);
    barra.appendChild(ok);
    return barra;
  }

  // Cancelar joga o rascunho fora; sair por engano, não.
  function descartar(chave, fechar) {
    return function () { window.GK_UI.dropDraft(chave); fechar(); };
  }

  function failToast(h, erro, mensagem409) {
    var recusa = !!erro && erro.message === 'http_409' && mensagem409;
    h.showToast(recusa || window.GK_UI.failText(erro), 'danger');
  }

  // Play: o texto vai cru para o servidor, que limpa controles e limita o tamanho; quem entrega
  // e o mod dentro do Claude Code, e nada aqui vira HTML.
  function openPlaySheet(ctx, h, s) {
    openSheet(h, L.playTitle + ' · ' + sessionTitle(s), function (corpo, fechar) {
      corpo.appendChild(h.el('p', 'muted small', s.activity === 'busy' ? L.playHintBusy : L.playHint));
      var texto = document.createElement('textarea');
      texto.value = window.GK_UI.unsentText(s.sessionId) || (s.outcome === 'completed' || s.activity === 'busy' ? '' : 'continue');
      texto.maxLength = 4000;
      texto.rows = 3;
      texto.setAttribute('aria-label', L.playTitle);
      var rascunho = 'prompt-' + s.sessionId;
      window.GK_UI.keepDraft(texto, rascunho);
      corpo.appendChild(texto);
      corpo.appendChild(sheetButtons(h, L.send, function (botao) {
        botao.disabled = true;
        var rota = 'sessions-prompt/' + encodeURIComponent(s.sessionId);
        h.api(ctx, 'POST', rota, { text: texto.value })
          .then(function (r) {
            window.GK_UI.dropDraft(rascunho);
            haptic('success'); fechar(); h.showToast(L.sent, 'success');
            window.GK_UI.followDelivery(ctx, s.sessionId, r, texto.value);
          })
          .catch(function (erro) { botao.disabled = false; failToast(h, erro, L.notIdle); });
      }, descartar(rascunho, fechar)));
    });
  }

  function newSessionDisabled(h, corpo) {
    corpo.appendChild(h.el('p', null, L.newDisabled));
    corpo.appendChild(h.el('pre', 'cmd', L.newEnableCmd));
  }

  function folderSelect(h, dirs) {
    var pasta = document.createElement('select');
    pasta.className = 'row-control field';
    dirs.forEach(function (d) {
      var op = document.createElement('option');
      op.value = d;
      op.textContent = d;
      pasta.appendChild(op);
    });
    return pasta;
  }

  function newSessionForm(ctx, h, corpo, fechar, dirs) {
    var pasta = folderSelect(h, dirs);
    var rascunho = 'sessao-nova';
    appendField(h, corpo, L.newFolder, pasta);
    var pedido = document.createElement('textarea');
    pedido.maxLength = 4000;
    pedido.rows = 4;
    window.GK_UI.keepDraft(pedido, rascunho);
    appendField(h, corpo, L.newPrompt, pedido);
    corpo.appendChild(h.el('p', 'muted small', L.newManual));
    corpo.appendChild(sheetButtons(h, L.newOpen, function (botao) {
      botao.disabled = true;
      h.api(ctx, 'POST', 'sessions-new', { cwd: pasta.value, prompt: pedido.value })
        .then(function () {
          window.GK_UI.dropDraft(rascunho);
          haptic('success'); fechar(); h.showToast(L.newOpened, 'success');
        })
        .catch(function (erro) { botao.disabled = false; failToast(h, erro); });
    }, descartar(rascunho, fechar)));
  }

  // Botão "+" central da barra (app.js chama isto). A lista de pastas vem do servidor: só as
  // permitidas, e a própria função pode estar desligada.
  window.GK_NEW_SESSION = function (ctx, h) {
    openSheet(h, L.newTitle, function (corpo, fechar) {
      var carregando = h.el('p', 'muted', '…');
      corpo.appendChild(carregando);
      h.api(ctx, 'GET', 'sessions-new-dirs').then(function (r) {
        h.clear(corpo);
        if (!r.enabled) { newSessionDisabled(h, corpo); return; }
        if (!(r.dirs || []).length) { corpo.appendChild(h.el('p', 'muted', L.newNoDirs)); return; }
        newSessionForm(ctx, h, corpo, fechar, r.dirs);
      }).catch(function (erro) { h.clear(corpo); corpo.appendChild(h.el('p', 'err', window.GK_UI.failText(erro))); });
    });
  };

  function linkLocalSection(ctx, h, s, corpo, outras, concluir) {
    corpo.appendChild(h.el('h3', 'sheet-section', L.linkLocal));
    if (!outras.length) { corpo.appendChild(h.el('p', 'muted small', L.linkNone)); return; }
    var escolha = document.createElement('select');
    escolha.className = 'row-control field';
    escolha.setAttribute('aria-label', L.linkLocal);
    outras.forEach(function (o) {
      var op = document.createElement('option');
      op.value = o.sessionId;
      op.textContent = sessionTitle(o) + ' · ' + String(o.sessionId).slice(0, 8);
      escolha.appendChild(op);
    });
    corpo.appendChild(escolha);
    var criar = h.el('button', 'btn-primary', L.linkCreate);
    criar.type = 'button';
    criar.onclick = function () {
      criar.disabled = true;
      h.api(ctx, 'POST', 'links', { a: s.sessionId, b: escolha.value })
        .then(function () { concluir(L.linkCreated); })
        .catch(function (erro) { criar.disabled = false; failToast(h, erro); });
    };
    corpo.appendChild(criar);
  }

  function linkInviteSection(ctx, h, s, corpo) {
    corpo.appendChild(h.el('h3', 'sheet-section', L.linkInvite));
    var gerar = h.el('button', 'btn-secondary', L.linkInviteMake);
    gerar.type = 'button';
    var saida = h.el('div', 'invite-out');
    gerar.onclick = function () {
      gerar.disabled = true;
      h.api(ctx, 'POST', 'links-invite', { sid: s.sessionId }).then(function (r) {
        h.clear(saida);
        saida.appendChild(h.el('pre', 'cmd', r.code));
        saida.appendChild(h.el('p', 'muted small', L.linkInviteHint));
        var copiar = h.el('button', 'btn-secondary', L.linkCopy);
        copiar.type = 'button';
        copiar.onclick = function () {
          navigator.clipboard.writeText(r.code).then(function () { h.showToast(L.linkCopied, 'success'); })
            .catch(function () { h.showToast(L.copyFail, 'warning'); });
        };
        saida.appendChild(copiar);
      }).catch(function (erro) { gerar.disabled = false; failToast(h, erro); });
    };
    corpo.appendChild(gerar);
    corpo.appendChild(saida);
  }

  function linkAcceptSection(ctx, h, s, corpo, concluir) {
    corpo.appendChild(h.el('h3', 'sheet-section', L.linkAccept));
    var codigo = document.createElement('textarea');
    codigo.rows = 2;
    codigo.maxLength = 2000;
    codigo.placeholder = L.linkAcceptPlaceholder;
    codigo.setAttribute('aria-label', L.linkAcceptPlaceholder);
    corpo.appendChild(codigo);
    var aceitar = h.el('button', 'btn-secondary', L.linkAccept);
    aceitar.type = 'button';
    aceitar.onclick = function () {
      aceitar.disabled = true;
      h.api(ctx, 'POST', 'links-accept', { sid: s.sessionId, code: codigo.value.trim() })
        .then(function () { concluir(L.linkAccepted); })
        .catch(function (erro) { aceitar.disabled = false; failToast(h, erro); });
    };
    corpo.appendChild(aceitar);
  }

  function openLinkSheet(ctx, h, s, refresh) {
    openSheet(h, L.linkTitle + ' · ' + sessionTitle(s), function (corpo, fechar) {
      corpo.appendChild(h.el('p', 'muted small', L.linkHow));
      var concluir = function (msg) { haptic('success'); fechar(); h.showToast(msg, 'success'); refresh(); };
      h.api(ctx, 'GET', 'dashboard').then(function (r) {
        var outras = (r.sessions || []).filter(function (o) { return o.sessionId !== s.sessionId; });
        linkLocalSection(ctx, h, s, corpo, outras, concluir);
        linkInviteSection(ctx, h, s, corpo);
        linkAcceptSection(ctx, h, s, corpo, concluir);
      }).catch(function (erro) { failToast(h, erro); });
    });
  }
})();
