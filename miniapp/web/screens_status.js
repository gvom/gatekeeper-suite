/* Tela Status: está tudo saudável, e por quê? Lê a rota `overview`. As sessões abertas já estão na
 * Início; aqui só entram as fases da sessão escolhida. Gráficos em SVG por createElementNS; todo
 * texto via textContent. */
(function () {
  'use strict';
  var S = window.GK_SCREENS;
  if (!S) return;
  var tg = window.Telegram && window.Telegram.WebApp;

  var T = {
    pt: {
      level_ok: 'Tudo saudável', level_attention: 'Precisa de atenção', level_problem: 'Algo essencial está parado',
      okWhy: 'Nenhum problema nas conexões, no consumo nem nos modelos.',
      r_suite_off: 'O Gatekeeper está desligado: nenhum pedido passa por ele.',
      r_hook_missing: 'O Gatekeeper não está instalado no Claude Code: os pedidos passam sem análise.',
      r_telegram_down: 'O Telegram não está recebendo nem entregando pedidos.',
      r_llm_all_open: 'Todos os modelos estão em pausa depois de falhas: a análise automática não roda.',
      r_remote_off: 'O canal do Telegram está desligado: os pedidos só aparecem no terminal.',
      r_heartbeat_old: 'A API da Mini App parou de dar sinal: os próximos botões do chat podem não abrir aqui.',
      r_no_public_url: 'O túnel não anunciou um endereço público: os próximos botões do chat podem não abrir aqui.',
      r_governor_off: 'Governor desligado: as sessões não pausam antes de o limite de uso estourar.',
      r_monitor_down: 'O Governor está ligado, mas o monitor parou: o uso não está sendo medido.',
      r_paused: 'O Governor pausou as sessões por causa do limite de uso.',
      r_usage_over: 'Uma janela de uso passou do limiar de pausa.',
      r_usage_soon: 'No ritmo atual, uma janela chega ao limiar em menos de 30 minutos.',
      r_llm_none: 'Nenhum modelo configurado: a análise automática não roda.',
      r_llm_open: 'Um dos modelos está em pausa depois de falhas; os outros seguem atendendo.',
      r_unreadable: 'Uma parte do estado não pôde ser lida agora.',
      r_other: 'Há um aviso que esta versão da tela não conhece.',
      connections: 'Conexões', c_gatekeeper: 'Gatekeeper', c_telegram: 'Telegram', c_tunnel: 'Túnel da Mini App', c_governor: 'Governor',
      s_ok: 'Funcionando', s_off: 'Desligado', s_down: 'Parado', s_unchecked: 'Sem teste', s_unknown: 'Não consegui ler',
      d_broker: 'conectado', d_direct: 'configurado; esta tela não testa a conexão direta',
      d_no_credentials: 'falta o token ou o chat', d_broker_down: 'o serviço do Telegram neste computador não responde', d_broker_held: 'o serviço do Telegram neste computador está em pausa',
      d_reachable: 'endereço público no ar', d_no_heartbeat: 'sem registro de sinal, mas esta tela abriu por ele',
      d_heartbeat_old: 'sem sinal há mais de 90 s', d_no_public_url: 'sem endereço público anunciado', d_monitor_alive: 'medindo o uso', d_monitor_down: 'o monitor não dá sinal',
      d_hook_ok: 'instalado no Claude Code', d_hook_missing: 'não está instalado no Claude Code',
      usage: 'Consumo', fiveHour: 'Janela de 5 horas', sevenDay: 'Janela semanal', threshold: 'Limiar de pausa: ',
      resets: 'Reinicia ', noMeasure: 'Sem medição desta janela.',
      f_over: 'Já passou do limiar.', f_hits: 'No ritmo atual, chega ao limiar em {t}.',
      f_resets_first: 'No ritmo atual, reinicia antes de chegar ao limiar.', f_steady: 'Uso parado: sem previsão de chegar ao limiar.',
      f_unknown: 'Ainda sem medições para prever.', f_expired: 'A janela já reiniciou; espero a próxima medição.',
      stale: 'O monitor parou: estes são os últimos números medidos, não os de agora.',
      govOff: 'Governor desligado. Ninguém mede o uso, então não há número para mostrar.',
      ofUse: '{p}% usado', meter: '{n}: {p}% usado, limiar de pausa em {l}%',
      decisions: 'Decisões nas últimas 24 h', allow: 'permitidas', deny: 'negadas', ask: 'perguntadas',
      allow1: 'permitida', deny1: 'negada', ask1: 'perguntada',
      perHour: 'Decisões por hora. ', tapHour: 'Toque numa hora para ver os números.', table: 'Ver em tabela', hour: 'Hora',
      seeDecisions: 'Ver decisões e permissões lembradas',
      noDecisions: 'Nenhuma decisão nas últimas 24 h.', partial: 'Contagem parcial: o registro é grande e só a parte recente foi lida.',
      corrupt: 'Linhas ilegíveis fora da conta: ',
      llm: 'Modelos de análise', noBackends: 'Nenhum modelo configurado.', pickBackends: 'Escolher modelos', avg: '{ms} ms em média ({n} em 24 h), pior {max} ms',
      noSamples: 'Sem uso medido em 24 h', noLatency: 'Tempos de resposta não puderam ser lidos',
      fails: 'Falhas seguidas: ', openUntil: 'Em pausa até ', afterFails: ' depois de falhas',
      phases: 'Fases da sessão', pick: 'Sessão', noLive: 'Nenhuma sessão aberta agora.', noPlan: 'Esta sessão está sem plano registrado.',
      a_busy: 'executando', a_idle: 'parada', a_waiting: 'aguardando você',
      p_done: 'concluída', p_running: 'em andamento', p_planned: 'por fazer', p_waiting_user: 'aguardando você',
      p_blocked: 'bloqueada', p_skipped: 'pulada',
      diag: 'Diagnóstico completo', diagLoading: 'Verificando…', diagFail: 'Não consegui rodar o diagnóstico agora. Feche e abra este bloco para tentar de novo.',
      g_ok: 'certo', g_warning: 'aviso', g_error: 'erro',
      unreadable: 'Não consegui ler esta parte agora.', no_data: 'Ainda não há registro para mostrar aqui.'
    },
    en: {
      level_ok: 'All healthy', level_attention: 'Needs attention', level_problem: 'Something essential is down',
      okWhy: 'No problem with connections, usage or models.',
      r_suite_off: 'Gatekeeper is turned off: no request goes through it.',
      r_hook_missing: 'Gatekeeper is not installed in Claude Code: requests go through without analysis.',
      r_telegram_down: 'Telegram is neither receiving nor delivering requests.',
      r_llm_all_open: 'Every model is on hold after failures: automatic analysis does not run.',
      r_remote_off: 'The Telegram channel is off: requests only show up in the terminal.',
      r_heartbeat_old: 'The Mini App API stopped giving signs of life: the next chat buttons may not open here.',
      r_no_public_url: 'The tunnel has not announced a public address: the next chat buttons may not open here.',
      r_governor_off: 'Governor is off: sessions do not pause before the usage limit is hit.',
      r_monitor_down: 'Governor is on but its monitor stopped: usage is not being measured.',
      r_paused: 'Governor paused the sessions because of the usage limit.',
      r_usage_over: 'A usage window went past the pause threshold.',
      r_usage_soon: 'At the current pace, a window reaches the threshold in less than 30 minutes.',
      r_llm_none: 'No model configured: automatic analysis does not run.',
      r_llm_open: 'One of the models is on hold after failures; the others keep answering.',
      r_unreadable: 'Part of the state could not be read right now.',
      r_other: 'There is a warning this version of the screen does not know.',
      connections: 'Connections', c_gatekeeper: 'Gatekeeper', c_telegram: 'Telegram', c_tunnel: 'Mini App tunnel', c_governor: 'Governor',
      s_ok: 'Working', s_off: 'Off', s_down: 'Down', s_unchecked: 'Not tested', s_unknown: 'Could not read',
      d_broker: 'connected', d_direct: 'configured; this screen does not test the direct connection',
      d_no_credentials: 'token or chat is missing', d_broker_down: 'the Telegram service on this computer does not answer', d_broker_held: 'the Telegram service on this computer is on hold',
      d_reachable: 'public address is up', d_no_heartbeat: 'no heartbeat, but this screen opened through it',
      d_heartbeat_old: 'no heartbeat for over 90 s', d_no_public_url: 'no public address announced', d_monitor_alive: 'measuring usage', d_monitor_down: 'the monitor gives no sign of life',
      d_hook_ok: 'installed in Claude Code', d_hook_missing: 'not installed in Claude Code',
      usage: 'Usage', fiveHour: '5-hour window', sevenDay: 'Weekly window', threshold: 'Pause threshold: ',
      resets: 'Resets ', noMeasure: 'No measurement for this window.',
      f_over: 'Already past the threshold.', f_hits: 'At the current pace, reaches the threshold in {t}.',
      f_resets_first: 'At the current pace, it resets before reaching the threshold.', f_steady: 'Usage is flat: not heading to the threshold.',
      f_unknown: 'Not enough measurements to predict yet.', f_expired: 'The window already reset; waiting for the next measurement.',
      stale: 'The monitor stopped: these are the last measured numbers, not the current ones.',
      govOff: 'Governor is off. Nobody measures usage, so there is no number to show.',
      ofUse: '{p}% used', meter: '{n}: {p}% used, pause threshold at {l}%',
      decisions: 'Decisions in the last 24 h', allow: 'allowed', deny: 'denied', ask: 'asked',
      allow1: 'allowed', deny1: 'denied', ask1: 'asked',
      perHour: 'Decisions per hour. ', tapHour: 'Tap an hour to see its numbers.', table: 'View as a table', hour: 'Hour',
      seeDecisions: 'See decisions and remembered permissions',
      noDecisions: 'No decisions in the last 24 h.', partial: 'Partial count: the log is large and only its recent part was read.',
      corrupt: 'Unreadable lines left out: ',
      llm: 'Analysis models', noBackends: 'No model configured.', pickBackends: 'Choose models', avg: '{ms} ms on average ({n} in 24 h), worst {max} ms',
      noSamples: 'No measured use in 24 h', noLatency: 'Response times could not be read',
      fails: 'Failures in a row: ', openUntil: 'On hold until ', afterFails: ' after failures',
      phases: 'Session phases', pick: 'Session', noLive: 'No open session right now.', noPlan: 'This session has no recorded plan.',
      a_busy: 'working', a_idle: 'idle', a_waiting: 'waiting for you',
      p_done: 'done', p_running: 'in progress', p_planned: 'to do', p_waiting_user: 'waiting for you',
      p_blocked: 'blocked', p_skipped: 'skipped',
      diag: 'Full diagnostics', diagLoading: 'Checking…', diagFail: 'Could not run diagnostics right now. Close and open this block to try again.',
      g_ok: 'fine', g_warning: 'warning', g_error: 'error',
      unreadable: 'I could not read this part right now.', no_data: 'There is no record to show here yet.'
    }
  };
  var codigo = window.GK_LANG || 'en';
  var PT = String(codigo).toLowerCase().indexOf('pt') === 0;
  var L = T[PT ? 'pt' : 'en'];
  var LOCALE = PT ? 'pt-BR' : 'en';

  function fmt(texto, v) { return texto.replace(/\{(\w+)\}/g, function (_, k) { return v[k]; }); }
  function duracao(min) {
    var m = Math.max(1, Math.round(min)), dias = Math.floor(m / 1440), horas = Math.floor(m / 60);
    if (dias) return dias + 'd ' + Math.floor((m % 1440) / 60) + 'h';
    return horas ? horas + 'h ' + (m % 60) + 'min' : m + 'min';
  }
  function hora(epoch, segundos) {
    return new Date(epoch * 1000).toLocaleTimeString(LOCALE, segundos ? { timeStyle: 'medium' } : { hour: '2-digit', minute: '2-digit' });
  }
  function quando(iso) { return new Date(iso).toLocaleString(LOCALE, { dateStyle: 'short', timeStyle: 'short' }); }
  function contagem(n, tipo) { return n + ' ' + L[n === 1 ? tipo + '1' : tipo]; }
  function resumo(d) { return [contagem(d.allow, 'allow'), contagem(d.deny, 'deny'), contagem(d.ask, 'ask')].join(', '); }

  function bloco(h, titulo, classe) {
    var s = h.el('section', 'card status-block ' + (classe || ''));
    s.appendChild(h.el('h2', null, titulo));
    return s;
  }
  function ausente(h, titulo, dado) {
    var s = bloco(h, titulo, 'block-missing');
    s.appendChild(h.el('p', 'muted', dado && dado.code === 'no_data' ? L.no_data : L.unreadable));
    return s;
  }

  // ── veredito e conexões ────────────────────────────────────────────────────
  var NIVEL_ICONE = { ok: 'check', attention: 'alert-triangle', problem: 'x' };

  function veredito(h, v) {
    var nivel = NIVEL_ICONE[v.level] ? v.level : 'attention';
    var s = h.el('section', 'card verdict verdict-' + nivel);
    s.appendChild(h.iconLabel('h2', NIVEL_ICONE[nivel], L['level_' + nivel]));
    if (!(v.reasons || []).length) { s.appendChild(h.el('p', 'muted', L.okWhy)); return s; }
    var ul = h.el('ul');
    v.reasons.forEach(function (r) { ul.appendChild(h.el('li', null, L['r_' + r] || L.r_other)); });
    s.appendChild(ul);
    return s;
  }

  function conexoes(h, dado) {
    if (!dado || !dado.ok) return ausente(h, L.connections, dado);
    var s = bloco(h, L.connections);
    ['gatekeeper', 'telegram', 'tunnel', 'governor'].forEach(function (nome) {
      var item = dado.items[nome] || { status: 'unknown' };
      var linha = h.el('div', 'conn');
      var textos = h.el('span', 'conn-text');
      textos.appendChild(h.el('span', null, L['c_' + nome]));
      var detalhe = L['d_' + item.code];
      if (detalhe) textos.appendChild(h.el('span', 'muted small', detalhe));
      linha.appendChild(textos);
      var estado = h.el('span', 'conn-state conn-' + item.status);
      estado.appendChild(h.el('span', 'dot'));
      estado.appendChild(document.createTextNode(L['s_' + item.status] || L.s_unknown));
      linha.appendChild(estado);
      s.appendChild(linha);
    });
    return s;
  }

  // ── consumo ────────────────────────────────────────────────────────────────
  function medidor(h, nome, j) {
    var p = Math.max(0, Math.min(100, j.utilization));
    var limiar = j.threshold == null ? null : Math.max(0, Math.min(100, j.threshold));
    var svg = h.svgEl('svg', { viewBox: '0 0 300 16', class: 'chart-meter', role: 'img', preserveAspectRatio: 'none',
      'aria-label': limiar == null ? nome + ': ' + fmt(L.ofUse, { p: Math.round(p) }) : fmt(L.meter, { n: nome, p: Math.round(p), l: limiar }) });
    svg.appendChild(h.svgEl('rect', { x: 0, y: 4, width: 300, height: 8, rx: 4, class: 'meter-track' }));
    if (p > 0) svg.appendChild(h.svgEl('rect', { x: 0, y: 4, width: Math.max(4, p * 3), height: 8, rx: 4,
      class: 'meter-fill' + (j.forecast === 'over' ? ' meter-over' : '') }));
    if (limiar != null) svg.appendChild(h.svgEl('rect', { x: Math.min(298, limiar * 3 - 1), y: 0, width: 2, height: 16, class: 'meter-limit' }));
    return svg;
  }

  function janela(h, nome, j) {
    var d = h.el('div', 'usage-window');
    var topo = h.el('div', 'usage-head');
    topo.appendChild(h.el('span', 'usage-title', nome));
    var medido = j && j.utilization != null;
    topo.appendChild(h.el('span', 'usage-pct', medido ? Math.round(j.utilization) + '%' : '—'));
    d.appendChild(topo);
    if (!j) { d.appendChild(h.el('p', 'muted small', L.noMeasure)); return d; }
    if (medido) d.appendChild(medidor(h, nome, j));
    d.appendChild(h.el('p', 'small' + (j.forecast === 'over' ? ' warn' : ''),
      fmt(L['f_' + j.forecast] || L.f_unknown, { t: duracao(j.minutesToThreshold || 0) })));
    var pe = [];
    if (j.threshold != null) pe.push(L.threshold + j.threshold + '%');
    if (j.resetsAt && j.forecast !== 'expired') pe.push(L.resets + quando(j.resetsAt));
    if (pe.length) d.appendChild(h.el('p', 'muted small', pe.join(' · ')));
    return d;
  }

  function consumo(h, dado) {
    if (!dado || !dado.ok) return ausente(h, L.usage, dado);
    var s = bloco(h, L.usage);
    if (!dado.enabled) { s.appendChild(h.el('p', 'warn', L.govOff)); return s; }
    if (dado.stale) s.appendChild(h.el('p', 'warn small', L.stale));
    s.appendChild(janela(h, L.fiveHour, dado.windows.fiveHour));
    s.appendChild(janela(h, L.sevenDay, dado.windows.sevenDay));
    return s;
  }

  // ── decisões por hora ──────────────────────────────────────────────────────
  var SERIES = ['allow', 'ask', 'deny'];
  var ALTURA = 96, PASSO = 12.5;

  function coluna(h, svg, hr, i, maior) {
    var y = ALTURA;
    SERIES.forEach(function (tipo) {
      if (!hr[tipo]) return;
      var alt = Math.max(3, hr[tipo] / maior * (ALTURA - 12));
      y -= alt;
      svg.appendChild(h.svgEl('rect', { x: i * PASSO + 1.5, y: Math.max(0, y), width: PASSO - 3, height: Math.max(1.5, alt - 1.5), rx: 1.5, class: 'bar-' + tipo }));
    });
  }

  function graficoHoras(h, dado, leitura) {
    var maior = Math.max.apply(null, dado.hours.map(function (x) { return x.allow + x.deny + x.ask; }));
    var svg = h.svgEl('svg', { viewBox: '0 0 300 112', class: 'chart-hours', role: 'img', 'aria-label': L.perHour + resumo(dado.totals) });
    svg.appendChild(h.svgEl('line', { x1: 0, y1: ALTURA + 0.5, x2: 300, y2: ALTURA + 0.5, class: 'chart-axis' }));
    dado.hours.forEach(function (hr, i) {
      coluna(h, svg, hr, i, maior);
      if (i % 8 === 0 || i === 23) {
        var rotulo = h.svgEl('text', { x: i === 23 ? 300 : i * PASSO, y: 110, class: 'chart-label', 'text-anchor': i === 23 ? 'end' : 'start' });
        rotulo.textContent = hora(hr.start);
        svg.appendChild(rotulo);
      }
      // Alvo de toque: a coluna inteira, mesmo onde a barra é baixa.
      var alvo = h.svgEl('rect', { x: i * PASSO, y: 0, width: PASSO, height: ALTURA, class: 'chart-hit' });
      var mostrar = function () { leitura.textContent = hora(hr.start) + ' · ' + resumo(hr); };
      alvo.onclick = mostrar;
      alvo.onpointerenter = mostrar;
      svg.appendChild(alvo);
    });
    return svg;
  }

  function legenda(h, totais) {
    var l = h.el('div', 'chart-legend');
    SERIES.forEach(function (tipo) {
      var item = h.el('span', 'legend-item');
      item.appendChild(h.el('span', 'legend-key key-' + tipo));
      item.appendChild(document.createTextNode(contagem(totais[tipo], tipo)));
      l.appendChild(item);
    });
    return l;
  }

  function tabelaHoras(h, horas) {
    var det = h.el('details', 'chart-table');
    det.appendChild(h.el('summary', null, L.table));
    var tab = h.el('table'), topo = h.el('tr');
    [L.hour, L.allow, L.ask, L.deny].forEach(function (t) { topo.appendChild(h.el('th', null, t)); });
    tab.appendChild(topo);
    horas.forEach(function (hr) {
      if (!hr.allow && !hr.deny && !hr.ask) return;
      var tr = h.el('tr');
      [hora(hr.start), hr.allow, hr.ask, hr.deny].forEach(function (v) { tr.appendChild(h.el('td', null, v)); });
      tab.appendChild(tr);
    });
    det.appendChild(tab);
    return det;
  }

  function decisoes(h, dado) {
    if (!dado || !dado.ok) return ausente(h, L.decisions, dado);
    var s = bloco(h, L.decisions), t = dado.totals;
    if (t.allow + t.deny + t.ask === 0) s.appendChild(h.el('p', 'muted', dado.complete ? L.noDecisions : L.unreadable));
    else {
      var leitura = h.el('p', 'muted small chart-readout', L.tapHour);
      leitura.setAttribute('aria-live', 'polite');
      s.appendChild(legenda(h, t));
      s.appendChild(graficoHoras(h, dado, leitura));
      s.appendChild(leitura);
      s.appendChild(tabelaHoras(h, dado.hours));
    }
    if (!dado.complete) s.appendChild(h.el('p', 'warn small', L.partial));
    if (dado.corrupt) s.appendChild(h.el('p', 'muted small', L.corrupt + dado.corrupt));
    var ver = h.el('button', 'btn-secondary', L.seeDecisions);
    ver.type = 'button';
    ver.onclick = function () { h.go('decisions'); };
    s.appendChild(ver);
    return s;
  }

  // ── modelos ────────────────────────────────────────────────────────────────
  function modelo(h, b, latenciaLida, maior) {
    var d = h.el('div', 'llm-row');
    d.appendChild(h.el('span', 'llm-name', b.name));
    if (b.openUntil) d.appendChild(h.iconLabel('p', 'alert-triangle', L.openUntil + hora(b.openUntil, true) + L.afterFails)).className = 'warn small';
    if (b.avgMs == null) d.appendChild(h.el('p', 'muted small', latenciaLida ? L.noSamples : L.noLatency));
    else {
      var svg = h.svgEl('svg', { viewBox: '0 0 300 6', class: 'chart-latency', 'aria-hidden': 'true', preserveAspectRatio: 'none' });
      svg.appendChild(h.svgEl('rect', { x: 0, y: 0, width: Math.max(3, b.avgMs / maior * 300), height: 6, rx: 3, class: 'meter-fill' }));
      d.appendChild(svg);
      d.appendChild(h.el('p', 'muted small', fmt(L.avg, { ms: Math.round(b.avgMs), n: b.samples, max: Math.round(b.maxMs) })));
    }
    if (b.failures) d.appendChild(h.el('p', 'warn small', L.fails + b.failures));
    return d;
  }

  function modelos(h, dado) {
    if (!dado || !dado.ok) return ausente(h, L.llm, dado);
    var s = bloco(h, L.llm);
    if (!dado.backends.length) {
      s.appendChild(h.el('p', 'warn', L.noBackends));
      var escolher = h.el('button', 'btn-secondary', L.pickBackends);
      escolher.type = 'button';
      escolher.onclick = function () { h.go('config'); };
      s.appendChild(escolher);
      return s;
    }
    var maior = Math.max.apply(null, dado.backends.map(function (b) { return b.avgMs || 0; }).concat(1));
    dado.backends.forEach(function (b) { s.appendChild(modelo(h, b, dado.latencyRead, maior)); });
    return s;
  }

  // ── fases da sessão escolhida ──────────────────────────────────────────────
  var escolhida = '';

  function fases(h, sessao) {
    var d = h.el('div', 'phase-box');
    if (L['a_' + sessao.activity]) d.appendChild(h.el('p', 'muted small', L['a_' + sessao.activity]));
    if (!(sessao.phases || []).length) { d.appendChild(h.el('p', 'muted', L.noPlan)); return d; }
    var ol = h.el('ol', 'phase-list');
    sessao.phases.forEach(function (f) {
      var li = h.el('li', 'phase phase-' + f.status);
      li.appendChild(h.el('span', null, f.title || f.id));
      li.appendChild(h.el('span', 'muted small', L['p_' + f.status] || f.status));
      ol.appendChild(li);
    });
    d.appendChild(ol);
    return d;
  }

  function seletor(h, itens, aoMudar) {
    var sel = document.createElement('select');
    sel.className = 'row-control phase-select';
    sel.setAttribute('aria-label', L.pick);
    itens.forEach(function (s) {
      var op = document.createElement('option');
      op.value = s.sessionId;
      op.textContent = (s.title || L.pick) + ' · ' + String(s.sessionId).slice(0, 8);
      sel.appendChild(op);
    });
    sel.value = escolhida;
    sel.onchange = function () { escolhida = sel.value; aoMudar(); };
    return sel;
  }

  function sessoes(h, dado, redesenhar) {
    if (!dado || !dado.ok) return [{ key: 'sessoes', data: dado, build: function () { return ausente(h, L.phases, dado); } }];
    var titulo = { key: 'sessoes-titulo', build: function () { return h.el('h2', null, L.phases); } };
    var itens = dado.items || [];
    if (!itens.length) return [titulo, { key: 'sessoes-vazio', build: function () { return h.el('p', 'muted', L.noLive); } }];
    var atual = itens.filter(function (s) { return s.sessionId === escolhida; })[0] || itens[0];
    escolhida = atual.sessionId;
    var nomes = itens.map(function (s) { return [s.sessionId, s.title]; });
    return [titulo,
      { key: 'sessoes-sel', data: nomes, build: function () { return seletor(h, itens, redesenhar); } },
      { key: 'sessoes-fases', data: atual, build: function () { return fases(h, atual); } }];
  }

  // ── diagnóstico: só roda quando o dono abre ────────────────────────────────
  function preencherDiagnostico(h, corpo, r) {
    h.clear(corpo);
    (r.items || []).forEach(function (i) {
      var d = h.el('div', 'diag-item diag-' + i.status);
      d.appendChild(h.el('span', 'diag-key', i.key + ' · ' + (L['g_' + i.status] || i.status)));
      if (i.summary) d.appendChild(h.el('p', 'small', i.summary));
      if (i.remediation) d.appendChild(h.el('p', 'muted small', i.remediation));
      corpo.appendChild(d);
    });
  }

  function diagnostico(ctx, h) {
    var det = h.el('details', 'cat-details diag');
    var sum = h.el('summary');
    sum.appendChild(h.el('span', null, L.diag));
    var seta = h.icon('arrow-down');
    seta.classList.add('details-chevron');
    sum.appendChild(seta);
    det.appendChild(sum);
    var corpo = h.el('div', 'cat-content');
    det.appendChild(corpo);
    var pedido = false;
    det.ontoggle = function () {
      if (!det.open || pedido) return;
      pedido = true;
      corpo.textContent = L.diagLoading;
      h.api(ctx, 'GET', 'diagnostics').then(function (r) { preencherDiagnostico(h, corpo, r); },
        function () { pedido = false; corpo.textContent = L.diagFail; });
    };
    return det;
  }

  function comFimDaPausa(resp) {
    var llm = resp.llm;
    if (!llm || !llm.ok) return llm;
    return Object.assign({}, llm, { backends: llm.backends.map(function (b) {
      // Hora do fim em vez de contagem: "faltam 40 s" envelheceria parado na tela.
      return Object.assign({}, b, { openForS: 0, openUntil: b.openForS > 0 ? Math.round(resp.generatedAt + b.openForS) : 0 });
    }) });
  }

  var ultima = null;
  function desenhar(ctx, h, area, resp) {
    var llm = comFimDaPausa(resp);
    ultima = resp;
    // O seletor de sessão pode ser de uma resposta anterior: redesenha com a mais nova.
    var redesenhar = function () { desenhar(ctx, h, area, ultima); };
    window.GK_SYNC.reconcile(area, [
      { key: 'veredito', data: resp.verdict, build: function () { return veredito(h, resp.verdict || {}); } },
      { key: 'conexoes', data: resp.connections, build: function () { return conexoes(h, resp.connections); } },
      { key: 'consumo', data: resp.usage, build: function () { return consumo(h, resp.usage); } },
      { key: 'decisoes', data: resp.decisions, build: function () { return decisoes(h, resp.decisions); } },
      { key: 'modelos', data: llm, build: function () { return modelos(h, llm); } }
    ].concat(sessoes(h, resp.sessions, redesenhar), [
      { key: 'diagnostico', build: function () { return diagnostico(ctx, h); } }
    ]));
  }

  S.status = function (ctx, root, h) {
    var limpar = h.skeleton(root);
    var area = h.el('div', 'status-screen');
    function carregar() {
      return h.api(ctx, 'GET', 'overview').then(function (resp) {
        desenhar(ctx, h, area, resp);
        return resp.version || '';
      });
    }
    carregar().then(function (versao) {
      if (!h.active()) return;
      limpar();
      root.appendChild(area);
      window.GK_SYNC.watch(ctx, h, { secao: 'status', versao: versao, recarregar: carregar,
                                     antigo: function () { h.poll(10000, carregar); } });
    }).catch(function (erro) {
      limpar();
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired' && h.active()) { S.status_summary(ctx, root, h); return; }
      h.fallback(erro, function () { h.go('status'); });
    });
  };
})();
