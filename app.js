/* Gatekeeper Suite — Telegram Mini App (shell).
 * Regras: todo texto via textContent; nunca monta HTML por string; o objeto nao verificado do
 * Telegram so decide o idioma da UI; initData bruto vai SOMENTE no header X-Telegram-Init-Data
 * para o host lido do fragmento. */
(function () {
  'use strict';

  var tg = window.Telegram && window.Telegram.WebApp;
  // Idioma configurado no computador (guardado do último `whoami`); antes disso, o do Telegram.
  try { window.GK_LANG = window.localStorage.getItem('gk-lang') || ''; } catch (e) { window.GK_LANG = ''; }
  window.GK_LANG = window.GK_LANG || (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code) || 'en';
  var PROTOCOL_VERSION = 1;
  var HOST_ALLOW = [/\.trycloudflare\.com$/i, /\.ngrok-free\.app$/i, /\.ngrok\.app$/i, /\.ts\.net$/i];

  var T = {
    pt: { connecting: 'Conectando…',
          errOffline: 'Seu celular está sem internet. A tela volta sozinha quando a conexão voltar.',
          errUnreachable: 'Seu computador não respondeu: pode estar desligado, hibernando ou sem internet. Continuo tentando sozinho. Enquanto isso, só dá para responder no terminal.',
          errOldLink: 'Este botão pode ser de um endereço antigo, ou o computador está desligado, hibernando ou sem internet. Continuo tentando. Se não abrir, use o menu do bot ou um botão mais novo.',
          errLimit: 'Muitas consultas em pouco tempo. Aguarde alguns segundos: tento de novo sozinho.',
          errServer: 'O computador respondeu, mas houve um erro interno no Gatekeeper. Continuo tentando.',
          errAuth: 'O Gatekeeper não reconheceu este acesso ou o item não existe mais. Feche e abra pelo menu do bot.',
          errInternal: 'Erro interno nesta tela. A conexão está normal; tente de novo ou responda pelo chat.',
          planExecute: 'Executar', planModify: 'Pedir mudanças', planOpen: 'Abrir plano', planSent: 'Plano aprovado para execução.',
          planHasDraft: 'Você tem edições ou notas não enviadas neste plano. Revise e execute por aqui.',
          close: 'Fechar', badApi: 'Endereço do Gatekeeper inválido ou antigo. Abra pelo menu do bot.', notTelegram: 'Abra pelo Telegram.',
          home: 'Início', preparing: 'Esta versão da página não tem essa tela. Responda pelo chat.',
          proto: 'Esta página e o Gatekeeper do computador são de versões diferentes. Feche e abra de novo; se continuar, reinstale a suíte no computador.',
          status: 'Status', config: 'Configuração', plan: 'Plano', question: 'Pergunta', permission: 'Permissão',
          back: 'Voltar',
          planConfirm: 'Confirmar:',
          permUnavailable: 'Pedido indisponível — decida pelo chat.', permAnswered: 'Este pedido já foi decidido.',
          permAllow: 'Permitir',
          permAutoOn: 'Ativar automático', permAutoOff: 'Desligar automático',
          permFloorNow: 'Modo atual: piso ', sessionExpired: 'Seu acesso a esta tela venceu depois de 1 hora. Feche e abra a Mini App de novo.',
          permApplying: 'Aplicando…',
          permStateFail: 'Não foi possível aplicar agora — tente de novo.', retry: 'Tentar de novo',
          actions: 'Ações', emptyActions: 'Nada pendente por aqui agora.',
          emptyActionsHint: 'Os pedidos enviados ao celular aparecem aqui.',
          newSession: 'Nova sessão',
          kindPermission: 'Permissão', kindQuestion: 'Pergunta', kindPlan: 'Plano',
          kindPermissionSub: 'Uma ferramenta espera sua autorização',
          kindQuestionSub: 'O Claude precisa de uma escolha sua',
          kindPlanSub: 'Um plano aguarda sua aprovação',
          kindPolicy: 'Aval para o projeto', kindPolicySub: 'O projeto pede para afrouxar o modo das sessões',
          policyAsk: { auto: 'Este projeto pede para ligar o Autônomo nas sessões abertas nele.',
                       auto_any: 'Este projeto pede para ligar o Autônomo nas sessões abertas nele, ou o Autônomo total onde esse for o piso.',
                       total: 'Este projeto pede para ligar o Autônomo total nas sessões abertas nele.',
                       floor: 'Este projeto pede para passar as sessões em Autônomo para o Autônomo total.' },
          policyNote: 'O pedido vem de um arquivo do repositório. Sem o seu aval, vale o modo de cada sessão. O aval cai se o arquivo mudar.',
          policyAllow: 'Permitir', policyDeny: 'Recusar', policyAllowed: 'Aval dado.', policyDenied: 'Certo, vale o modo de cada sessão.',
          policyChanged: 'O arquivo mudou depois deste pedido. Um novo pedido chega na próxima mensagem da sessão.',
          kindStopped: 'Sessão parada', kindStoppedSub: 'Parou e espera você decidir como seguir',
          kindSuggestion: 'Sugestão', sugRun: 'Executar', sugDefer: 'Adiar', sugReject: 'Recusar', sugDeferred: 'adiada',
          sugRisk: 'Risco: ', sugEffort: 'Esforço: ', sugImpact: 'Impacto: ', sugConfirm: 'Mandar a sessão fazer isto agora?',
          sugSent: 'Enviada. A sessão começa em instantes.', sugSaved: 'Decisão guardada.',
          sugClosed: 'Essa sessão foi fechada no computador. A sugestão continua aqui.', sugDone: 'Esta sugestão já foi decidida.',
          stoppedPending: 'Ainda falta', stoppedText: 'Diga como seguir (opcional)', stoppedGo: 'Continuar', stoppedEnd: 'Parar aqui',
          stoppedSent: 'Enviado. A sessão continua em instantes.', stoppedEnded: 'Certo, a sessão fica parada.',
          stoppedDone: 'Este pedido já foi resolvido ou venceu.',
          waitingN: ' esperando você',
          stoppedClosed: 'Essa sessão foi fechada no computador. Para reabrir, use o Histórico de sessões, no Início.',
          stoppedWorking: 'Essa sessão já voltou a trabalhar.',
          openDecision: 'Abrir', decide: 'Decidir', sessionUnknown: 'Sessão',
          permRequest: 'Pedido de permissão', permRisk: 'Risco ',
          permWithNote: 'Permitir com nota…', permDenyNow: 'Negar',
          permDenyNote: 'Negar com motivo…', permTerminal: 'Decidir no terminal',
          permNoteFor: 'Nota para ', send: 'Enviar', backToMenu: 'Voltar',
          cardExpired: 'O prazo deste pedido passou. Se ele ainda estiver aberto, responda no terminal.',
          cardDone: 'Este pedido já foi resolvido (no chat, no terminal ou em outro aparelho).',
          ageNow: 'agora', ageMin: 'há {n} min', ageHour: 'há {n} h', leftMin: 'responda em {n} min', leftNow: 'menos de 1 min para responder',
          tier_low: 'risco baixo', tier_medium: 'risco médio', tier_high: 'risco alto', tier_critical: 'risco crítico', tier_veto: 'risco máximo',
          delivered: 'A sessão recebeu a mensagem.',
          undelivered: 'A sessão não confirmou o recebimento. Confira no computador antes de reenviar: o texto ficou guardado aqui.',
          moreOptions: 'Mais opções', sentNext: 'Ainda há pedidos esperando você.',
          sending: 'Enviando…', decidedAllow: 'Permitido.', decidedDeny: 'Negado.', decidedLocal: 'A decisão ficou no terminal.',
          closing: 'O app fecha sozinho.', origin: 'Sessão ', noteLabel: 'Nota',
          confirmAllow: 'Permitir {tool}{em}?', confirmRisky: '{risco}{em}.\n\n{cmd}\n\nPermitir mesmo assim?', confirmIn: ' em ',
          afterDeadline: 'Se o prazo passar, a decisão fica no terminal do computador.',
          connLost: 'Sem conexão com o computador. Dados de {h}.', connStale: 'Sem atualização agora. Dados de {h}.',
          doOffline: 'Seu celular está sem internet. Tente de novo quando a conexão voltar.',
          doUnreachable: 'Seu computador não respondeu. Nada foi confirmado: confira antes de repetir.',
          doLimit: 'Muitos toques em pouco tempo. Espere alguns segundos e tente de novo.',
          doConflict: 'A situação mudou no computador. Atualize a tela e tente de novo.',
          doServer: 'O computador teve um erro interno. Tente de novo em instantes.',
          doRefused: 'O computador recusou a ação (código {n}). Tente de novo.' },
    en: { connecting: 'Connecting…',
          errOffline: 'Your phone is offline. This screen comes back on its own when the connection returns.',
          errUnreachable: 'Your computer did not respond: it may be off, asleep or offline. I keep trying. Meanwhile, you can only answer in the terminal.',
          errOldLink: 'This button may point to an old address, or the computer is off, asleep or offline. I keep trying. If it does not open, use the bot menu or a newer button.',
          errLimit: 'Too many requests in a short time. Wait a few seconds: I will retry on my own.',
          errServer: 'The computer responded, but Gatekeeper hit an internal error. I keep trying.',
          errAuth: 'Gatekeeper did not recognize this access, or the item no longer exists. Close and open from the bot menu.',
          errInternal: 'Internal error on this screen. The connection is fine; try again or answer in chat.',
          planExecute: 'Execute', planModify: 'Request changes', planOpen: 'Open plan', planSent: 'Plan approved for execution.',
          planHasDraft: 'You have unsent edits or notes on this plan. Review and execute from here.',
          close: 'Close', badApi: 'Invalid or outdated Gatekeeper address. Open from the bot menu.', notTelegram: 'Open from Telegram.',
          home: 'Home', preparing: 'This version of the page does not have that screen. Answer in chat.',
          proto: 'This page and the Gatekeeper on the computer are different versions. Close and open it again; if it persists, reinstall the suite on the computer.',
          status: 'Status', config: 'Settings', plan: 'Plan', question: 'Question', permission: 'Permission',
          back: 'Back',
          planConfirm: 'Confirm:',
          permUnavailable: 'Request unavailable — decide in chat.', permAnswered: 'This request was already decided.',
          permAllow: 'Allow',
          permAutoOn: 'Turn autonomous on', permAutoOff: 'Turn autonomous off',
          permFloorNow: 'Current mode: floor ', sessionExpired: 'Your access to this screen expired after 1 hour. Close the Mini App and open it again.',
          permApplying: 'Applying…',
          permStateFail: 'Could not apply now — try again.', retry: 'Try again',
          actions: 'Actions', emptyActions: 'Nothing pending here right now.',
          emptyActionsHint: 'Requests sent to the phone show up here.',
          newSession: 'New session',
          kindPermission: 'Permission', kindQuestion: 'Question', kindPlan: 'Plan',
          kindPermissionSub: 'A tool is waiting for your authorization',
          kindQuestionSub: 'Claude needs a choice from you',
          kindPlanSub: 'A plan is waiting for your approval',
          kindPolicy: 'Consent for the project', kindPolicySub: 'The project asks to loosen the session mode',
          policyAsk: { auto: 'This project asks to turn on Autonomous in sessions opened in it.',
                       auto_any: 'This project asks to turn on Autonomous in sessions opened in it, or Full autonomous where that is the floor.',
                       total: 'This project asks to turn on Full autonomous in sessions opened in it.',
                       floor: 'This project asks to move sessions in Autonomous to Full autonomous.' },
          policyNote: 'The request comes from a file in the repository. Without your consent, each session keeps its own mode. The consent ends if the file changes.',
          policyAllow: 'Allow', policyDeny: 'Refuse', policyAllowed: 'Consent given.', policyDenied: 'Done, each session keeps its own mode.',
          policyChanged: 'The file changed after this request. A new request arrives with the session’s next message.',
          kindStopped: 'Session stopped', kindStoppedSub: 'It stopped and waits for you to decide how to go on',
          kindSuggestion: 'Suggestion', sugRun: 'Run', sugDefer: 'Later', sugReject: 'Decline', sugDeferred: 'put off',
          sugRisk: 'Risk: ', sugEffort: 'Effort: ', sugImpact: 'Impact: ', sugConfirm: 'Have the session do this now?',
          sugSent: 'Sent. The session starts in a moment.', sugSaved: 'Decision saved.',
          sugClosed: 'That session was closed on the computer. The suggestion stays here.', sugDone: 'This suggestion was already decided.',
          stoppedPending: 'Still to do', stoppedText: 'Say how to go on (optional)', stoppedGo: 'Continue', stoppedEnd: 'Stop here',
          stoppedSent: 'Sent. The session continues in a moment.', stoppedEnded: 'Done, the session stays stopped.',
          stoppedDone: 'This request was already resolved or has expired.',
          waitingN: ' waiting for you',
          stoppedClosed: 'That session was closed on the computer. To reopen it, use Session history, on Home.',
          stoppedWorking: 'That session is already working again.',
          openDecision: 'Open', decide: 'Decide', sessionUnknown: 'Session',
          permRequest: 'Permission request', permRisk: 'Risk ',
          permWithNote: 'Allow with a note…', permDenyNow: 'Deny',
          permDenyNote: 'Deny with a reason…', permTerminal: 'Decide in the terminal',
          permNoteFor: 'Note for ', send: 'Send', backToMenu: 'Back',
          cardExpired: 'The time to answer this request is over. If it is still open, answer in the terminal.',
          cardDone: 'This request was already resolved (in chat, in the terminal or on another device).',
          ageNow: 'just now', ageMin: '{n} min ago', ageHour: '{n} h ago', leftMin: 'answer within {n} min', leftNow: 'less than 1 min to answer',
          tier_low: 'low risk', tier_medium: 'medium risk', tier_high: 'high risk', tier_critical: 'critical risk', tier_veto: 'highest risk',
          delivered: 'The session received the message.',
          undelivered: 'The session did not confirm the message. Check the computer before sending again: the text was kept here.',
          moreOptions: 'More options', sentNext: 'Other requests are still waiting for you.',
          sending: 'Sending…', decidedAllow: 'Allowed.', decidedDeny: 'Denied.', decidedLocal: 'The decision was left to the terminal.',
          closing: 'The app closes on its own.', origin: 'Session ', noteLabel: 'Note',
          confirmAllow: 'Allow {tool}{em}?', confirmRisky: '{risco}{em}.\n\n{cmd}\n\nAllow anyway?', confirmIn: ' in ',
          afterDeadline: 'If time runs out, the decision stays in the computer terminal.',
          connLost: 'No connection to the computer. Data from {h}.', connStale: 'Not updating right now. Data from {h}.',
          doOffline: 'Your phone is offline. Try again when the connection returns.',
          doUnreachable: 'Your computer did not respond. Nothing was confirmed: check before repeating.',
          doLimit: 'Too many taps in a short time. Wait a few seconds and try again.',
          doConflict: 'Things changed on the computer. Refresh the screen and try again.',
          doServer: 'The computer hit an internal error. Try again in a moment.',
          doRefused: 'The computer refused the action (code {n}). Try again.' }
  };

  function lang() {
    var code = window.GK_LANG;
    return String(code).toLowerCase().indexOf('pt') === 0 ? 'pt' : 'en';
  }
  var L = T[lang()];
  document.documentElement.lang = lang() === 'pt' ? 'pt-BR' : 'en'; // o leitor de tela escolhe a voz por aqui

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function screenNode() { return document.getElementById('screen'); }

  // Fase 3 do redesign: icones como SVG inline via DOM (`createElementNS`), nunca montagem de
  // HTML em string — a CSP nao tem `unsafe-inline` e o teste estatico guarda isso. Formas
  // geometricas simples (linha/circulo/poligono), sem path bezier a mao, pra reduzir risco de
  // markup malformado. `currentColor` deixa o icone herdar a cor semantica do botao/texto.
  var SVG_NS = 'http://www.w3.org/2000/svg';
  function svgEl(tag, attrs) {
    var n = document.createElementNS(SVG_NS, tag);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) n.setAttribute(k, attrs[k]);
    return n;
  }
  var ICON_SHAPES = {
    back: [{ t: 'polyline', a: { points: '15,18 9,12 15,6' } }],
    play: [{ t: 'polygon', a: { points: '6,4 20,12 6,20', fill: 'currentColor', stroke: 'none' } }],
    // Silhueta de lapis (corpo afunilando até a ponta) preenchida, mesmo padrao do `play` --
    // um contorno fino nao lia como lapis em 16px. Deslocamento perpendicular a linha
    // eixo->ponta, nao paralelo a ela (a primeira versao tinha area liquida ZERO -- polygono
    // auto-intersectante, por isso nao aparecia nada).
    edit: [{ t: 'polygon', a: { points: '16.73,2.73 5.73,13.73 4,18 8.27,16.27 19.27,5.27',
                              fill: 'currentColor', stroke: 'none' } }],
    shield: [{ t: 'polygon', a: { points: '12,2 20,6 20,12 12,22 4,12 4,6' } }],
    check: [{ t: 'polyline', a: { points: '4,12 9,17 20,6' } }],
    x: [{ t: 'line', a: { x1: 5, y1: 5, x2: 19, y2: 19 } },
        { t: 'line', a: { x1: 19, y1: 5, x2: 5, y2: 19 } }],
    'help-circle': [{ t: 'circle', a: { cx: 12, cy: 10, r: 7 } },
                    { t: 'line', a: { x1: 12, y1: 18, x2: 12, y2: 18.01 } }],
    'arrow-down': [{ t: 'polyline', a: { points: '6,9 12,15 18,9' } },
                   { t: 'line', a: { x1: 12, y1: 4, x2: 12, y2: 15 } }],
    lock: [{ t: 'rect', a: { x: 5, y: 11, width: 14, height: 10, rx: 2 } },
           { t: 'path', a: { d: 'M8 11V7a4 4 0 0 1 8 0v4' } }],
    'alert-triangle': [{ t: 'polygon', a: { points: '12,3 22,20 2,20' } },
                       { t: 'line', a: { x1: 12, y1: 9, x2: 12, y2: 13 } },
                       { t: 'line', a: { x1: 12, y1: 16, x2: 12, y2: 16.01 } }],
    star: [{ t: 'polygon', a: { points: '12,2 15,9 22,9 16.5,13.5 18.5,21 12,17 5.5,21 7.5,13.5 2,9 9,9' } }],
    undo: [{ t: 'path', a: { d: 'M3 10h10a5 5 0 0 1 0 10h-2' } },
           { t: 'polyline', a: { points: '7,6 3,10 7,14' } }],
    // Fase 8 do redesign (Rodada 2): aba Home da barra de navegacao inferior.
    home: [{ t: 'polyline', a: { points: '4,11 12,4 20,11' } },
           { t: 'rect', a: { x: 7, y: 11, width: 10, height: 9 } }],
    // Engrenagem: circulo externo + furo interno + 8 dentes radiais (45 graus entre si).
    gear: [{ t: 'circle', a: { cx: 12, cy: 12, r: 6.5 } },
           { t: 'circle', a: { cx: 12, cy: 12, r: 2.5 } },
           { t: 'line', a: { x1: 18.5, y1: 12, x2: 20.8, y2: 12 } },
           { t: 'line', a: { x1: 16.6, y1: 16.6, x2: 18.2, y2: 18.2 } },
           { t: 'line', a: { x1: 12, y1: 18.5, x2: 12, y2: 20.8 } },
           { t: 'line', a: { x1: 7.4, y1: 16.6, x2: 5.8, y2: 18.2 } },
           { t: 'line', a: { x1: 5.5, y1: 12, x2: 3.2, y2: 12 } },
           { t: 'line', a: { x1: 7.4, y1: 7.4, x2: 5.8, y2: 5.8 } },
           { t: 'line', a: { x1: 12, y1: 5.5, x2: 12, y2: 3.2 } },
           { t: 'line', a: { x1: 16.6, y1: 7.4, x2: 18.2, y2: 5.8 } }],
    // Rodada 5 (dashboard): duas barras verticais preenchidas -- botao Pausar por sessao.
    pause: [{ t: 'rect', a: { x: 6, y: 4, width: 4, height: 16, fill: 'currentColor', stroke: 'none' } },
            { t: 'rect', a: { x: 14, y: 4, width: 4, height: 16, fill: 'currentColor', stroke: 'none' } }],
    // Rodada 10: sessão nova (+), live (olho), link entre sessões (dois elos), menu (caret).
    plus: [{ t: 'line', a: { x1: 12, y1: 5, x2: 12, y2: 19 } },
           { t: 'line', a: { x1: 5, y1: 12, x2: 19, y2: 12 } }],
    eye: [{ t: 'path', a: { d: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z' } },
          { t: 'circle', a: { cx: 12, cy: 12, r: 3 } }],
    link: [{ t: 'rect', a: { x: 3, y: 9, width: 9, height: 6, rx: 3 } },
           { t: 'rect', a: { x: 12, y: 9, width: 9, height: 6, rx: 3 } }],
    'chevron-down': [{ t: 'polyline', a: { points: '6,9 12,15 18,9' } }]
  };
  function icon(name) {
    var svg = svgEl('svg', { viewBox: '0 0 24 24', width: '16', height: '16', fill: 'none',
      stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      class: 'icon', 'aria-hidden': 'true' });
    (ICON_SHAPES[name] || []).forEach(function (shape) { svg.appendChild(svgEl(shape.t, shape.a)); });
    return svg;
  }
  // Botao/rotulo com icone + texto (nunca so o icone — acessibilidade).
  function iconLabel(tag, name, texto) {
    var n = document.createElement(tag);
    n.appendChild(icon(name));
    n.appendChild(document.createTextNode(' ' + texto));
    return n;
  }

  // Fase 3 do redesign: esqueleto de carregamento — substitui a tela em branco entre abrir e o
  // `h.api(...)` resolver. Devolve uma funcao pra remover, chamada no primeiro `.then`/`.catch`.
  function skeleton(root) {
    var wrap = document.createElement('div');
    wrap.className = 'skeleton';
    for (var i = 0; i < 3; i++) {
      var linha = document.createElement('div');
      linha.className = 'skeleton-line';
      wrap.appendChild(linha);
    }
    root.appendChild(wrap);
    return function limpar() { if (wrap.parentNode) wrap.parentNode.removeChild(wrap); };
  }

  // Fase 10 do redesign (Rodada 2): toast proprio no lugar de tg.showAlert -- mensagem
  // informativa (sucesso/falha/validacao) que aparece e some sozinha, sem ser a caixa de dialogo
  // do proprio Telegram (tg.showConfirm CONTINUA nativo -- confirmacao bloqueante nao vira toast).
  var TOAST_ICONS = { success: 'check', danger: 'x', warning: 'alert-triangle' };
  var _toastTimer = null;
  function showToast(msg, kind) {
    var no = document.getElementById('toast');
    if (!no) { no = document.createElement('div'); no.id = 'toast'; no.setAttribute('role', 'status'); document.body.appendChild(no); }
    clear(no);
    // Mesma linguagem do resto do app (Regra da Cor Rara): a cor semantica mora no icone, nunca
    // em faixa/fundo colorido do card inteiro.
    if (TOAST_ICONS[kind]) {
      var ic = icon(TOAST_ICONS[kind]);
      ic.classList.add('toast-icon-' + kind);
      no.appendChild(ic);
    }
    no.appendChild(document.createTextNode(msg));
    no.hidden = false;
    if (_toastTimer) clearTimeout(_toastTimer);
    // Fase 13 do redesign (Rodada 3): 5s (era 2.5s) -- tempo maior pra ler a mensagem.
    _toastTimer = setTimeout(function () { no.hidden = true; }, 5000);
  }

  function parseHash() {
    var out = { screen: '', card: '', api: '', session: '' };
    var raw = (location.hash || '').replace(/^#/, '');
    raw.split('&').forEach(function (kv) {
      var i = kv.indexOf('=');
      if (i < 0) return;
      var k = decodeURIComponent(kv.slice(0, i));
      var v = decodeURIComponent(kv.slice(i + 1));
      if (k in out) out[k] = v;
    });
    // Main App / Direct link (startapp=<card>): fica para quando o card vier de fonte
    // verificada pelo servidor (whoami) — por ora so o fragmento roteia.
    return out;
  }

  // Endereço fixo publicado junto da página (`api.json`, gravado por scripts/publish_miniapp.py).
  // Com ele, só esse host vale, e um botão antigo do chat também abre.
  var fixedApi = '';

  // `https://host[:porta]` e nada mais: sem credencial, caminho, consulta ou fragmento.
  function originOnly(api) {
    if (typeof api !== 'string' || !/^https:\/\//i.test(api)) return '';
    var u;
    try { u = new URL(api); } catch (e) { return ''; }
    if (u.username || u.password || u.search || u.hash || (u.pathname && u.pathname !== '/')) return '';
    return u.origin;
  }

  // O initData vai no cabeçalho: sem endereço fixo, só para host de túnel conhecido.
  function apiOk(api) {
    var origem = originOnly(api);
    if (!origem) return false;
    if (fixedApi) return origem === fixedApi;
    var host = new URL(origem).hostname;
    return HOST_ALLOW.some(function (re) { return re.test(host); });
  }

  function loadFixedApi() {
    var ctl = new AbortController();
    var prazo = setTimeout(function () { ctl.abort(); }, 5000);
    // Sem resposta não é o mesmo que "não existe": usar o endereço do botão aqui poria o
    // initData num host que o endereço fixo recusaria.
    return fetch('api.json', { cache: 'no-store', signal: ctl.signal })
      .catch(function () { throw apiError(navigator.onLine === false ? 'offline' : 'server', 'api.json', 'api.json'); })
      .then(function (r) { return r.ok ? r.json().catch(function () { return null; }) : null; })
      .then(function (j) { fixedApi = originOnly(j && j.api); })
      .then(function () { clearTimeout(prazo); }, function (e) { clearTimeout(prazo); throw e; });
  }

  var GET_TIMEOUT_MS = 8000;
  var POST_TIMEOUT_MS = 20000;

  // `kind` diz a causa para a tela; `message` segue `http_NNN`, que as telas já leem.
  function apiError(kind, message, path) {
    var e = new Error(message);
    e.kind = kind;
    e.path = path;
    return e;
  }

  function httpKind(status) {
    if (status === 429) return 'limit';
    if (status === 401 || status === 403 || status === 404) return expired() ? 'expired' : 'auth';
    return 'server';
  }

  function networkKind(ctx) {
    if (navigator.onLine === false) return 'offline';
    return !fixedApi && /\.trycloudflare\.com$/i.test(new URL(ctx.api).hostname) ? 'oldLink' : 'unreachable';
  }

  // Na abertura, o primeiro GET da tela sai junto com o `whoami`, para o mesmo endereço, e a tela
  // recebe essa resposta em vez de pedir de novo: uma ida e volta a menos pelo túnel.
  var early = null;
  function firstPath(ctx) {
    var card = ctx.card && 'cards/' + encodeURIComponent(ctx.card);
    return { home: 'dashboard', actions: 'pending', status: 'overview', config: 'config',
             permission: card, question: card, plan: card, session_stopped: card, policy: card,
             live: ctx.session && 'live/' + encodeURIComponent(ctx.session) }[ctx.screen || 'home'] || '';
  }
  function startEarly(ctx) {
    early = null;
    var path = firstPath(ctx);
    if (typeof path !== 'string' || !path) return; // `screen` vem do endereço: pode ser qualquer nome
    var pedido = api(ctx, 'GET', path);
    pedido.catch(function () { /* quem usar a resposta trata a falha */ });
    early = { path: path, promise: pedido };
  }

  function api(ctx, method, path, body) {
    if (early && method === 'GET' && early.path === path) {
      var pronto = early.promise;
      early = null;
      return pronto;
    }
    var headers = { 'X-Telegram-Init-Data': (tg && tg.initData) || '' };
    var ctl = new AbortController();
    var opts = { method: method, headers: headers, cache: 'no-store', signal: ctl.signal };
    if (body !== undefined) { headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    var prazo = setTimeout(function () { ctl.abort(); }, method === 'GET' ? GET_TIMEOUT_MS : POST_TIMEOUT_MS);
    return fetch(ctx.api.replace(/\/$/, '') + '/v1/miniapp/' + path, opts).then(function (r) {
      if (!r.ok) {
        // O motivo da recusa (`code`) vem no corpo; o 404 de acesso chega sem corpo nenhum.
        return r.json().catch(function () { return {}; }).then(function (corpo) {
          var erro = apiError(httpKind(r.status), 'http_' + r.status, path);
          erro.code = (corpo && corpo.code) || '';
          throw erro;
        });
      }
      return r.json();
    }).then(function (json) {
      clearTimeout(prazo);
      if (retry.path === path) { retry.path = ''; retry.count = 0; }
      lastOkAt = new Date();
      hideStale();
      return json;
    }, function (erro) {
      clearTimeout(prazo);
      throw erro && erro.kind ? erro : apiError(networkKind(ctx), 'network', path);
    });
  }

  // Tela aberta que parou de atualizar parece atual: a faixa diz de quando são os dados.
  var lastOkAt = null;
  var LOST_KINDS = { offline: 1, unreachable: 1, oldLink: 1 };
  function hideStale() {
    var no = document.getElementById('stale');
    if (no) no.hidden = true;
  }
  function showStale(erro) {
    if (!lastOkAt) return;
    var no = document.getElementById('stale');
    if (!no) {
      no = el('p', 'stale');
      no.id = 'stale';
      no.setAttribute('role', 'status');
      document.body.insertBefore(no, screenNode());
    }
    var kind = (erro && erro.kind) || '';
    var hora = lastOkAt.toLocaleTimeString(lang() === 'pt' ? 'pt-BR' : 'en-US', { hour: '2-digit', minute: '2-digit' });
    var texto = kind === 'expired' ? L.sessionExpired : (LOST_KINDS[kind] ? L.connLost : L.connStale).replace('{h}', hora);
    if (no.textContent !== texto) no.textContent = texto;
    no.hidden = false;
  }

  // Falha passageira tenta de novo sozinha, com espera crescente; a volta da rede ou da tela
  // antecipa. A contagem só zera quando a rota que falhou responde.
  var RETRY_MS = [2000, 4000, 8000, 15000];
  var RETRY_KINDS = { offline: 1, unreachable: 1, oldLink: 1, limit: 1, server: 1 };
  var retry = { timer: null, run: null, count: 0, path: '' };

  function cancelRetry() {
    if (retry.timer) clearTimeout(retry.timer);
    retry.timer = null;
    retry.run = null;
  }

  function scheduleRetry(erro, tentar) {
    if (retry.path !== erro.path) { retry.path = erro.path || ''; retry.count = 0; }
    var espera = RETRY_MS[Math.min(retry.count, RETRY_MS.length - 1)];
    retry.count += 1;
    retry.run = tentar;
    retry.timer = setTimeout(tentar, espera);
  }

  function retryNow() { if (retry.run && !document.hidden) retry.run(); }

  var ERROR_TEXT = { offline: 'errOffline', unreachable: 'errUnreachable', oldLink: 'errOldLink', limit: 'errLimit',
                     server: 'errServer', auth: 'errAuth', expired: 'sessionExpired' };

  // `erro`: texto pronto, ou o erro que a tela recebeu. Erro sem `kind` não veio da rede: é
  // defeito da própria tela, e dizer "sem conexão" mandaria o dono procurar no lugar errado.
  function showFallback(erro, tentarDeNovo) {
    cancelRetry();
    hideStale();  // a tela inteira já é o aviso
    var s = screenNode(); clear(s);
    // Sem as abas, uma tela contextual que falhou só saía fechando o app.
    if (currentCtx && NAV_SCREENS.indexOf(currentCtx.screen) === -1) s.appendChild(backLink(currentCtx));
    var kind = (erro && erro.kind) || '';
    var aviso = el('p', 'err', typeof erro === 'string' ? erro : L[ERROR_TEXT[kind] || 'errInternal']);
    aviso.setAttribute('role', 'alert');
    s.appendChild(aviso);
    if (typeof tentarDeNovo === 'function' && kind !== 'expired') {
      var tentar = function () {
        cancelRetry();
        clear(screenNode());
        document.getElementById('foot').hidden = true;
        tentarDeNovo();
      };
      var botao = iconLabel('button', 'undo', L.retry);
      botao.onclick = tentar;
      s.appendChild(botao);
      if (RETRY_KINDS[kind]) scheduleRetry(erro, tentar);
    }
    var foot = document.getElementById('foot'); foot.hidden = false;
    var btn = document.getElementById('btn-close'); btn.textContent = L.close;
    btn.className = botao ? 'btn-secondary' : 'btn-primary';
    btn.onclick = function () { if (tg) tg.close(); };
  }

  // Uma ação do dono que falhou. As frases de `ERROR_TEXT` prometem nova tentativa sozinha, e uma
  // ação nunca é repetida sem ele.
  var ACTION_TEXT = { offline: 'doOffline', unreachable: 'doUnreachable', oldLink: 'doUnreachable', limit: 'doLimit',
                      auth: 'errAuth', expired: 'sessionExpired' };
  function failText(erro) {
    var kind = (erro && erro.kind) || '';
    if (ACTION_TEXT[kind]) return L[ACTION_TEXT[kind]];
    var status = Number(String((erro && erro.message) || '').replace('http_', ''));
    if (!status) return L.errInternal;
    if (status === 409) return L.doConflict;
    return status >= 500 ? L.doServer : L.doRefused.replace('{n}', status);
  }

  // Por que o envio não valeu: um só mapa para todas as telas de decisão.
  function answerError(erro, proprios) {
    var codigo = (erro && erro.code) || '';
    var motivos = { expired: L.cardExpired, not_open: L.cardDone, no_card: L.cardDone };
    if (proprios && proprios[codigo]) return proprios[codigo];
    if (motivos[codigo]) return motivos[codigo];
    if (erro && erro.message === 'http_409') return L.cardDone;
    return failText(erro);
  }

  // Recibo do que foi mandado à sessão: vale mesmo depois de trocar de tela. O texto de um envio
  // sem confirmação volta preenchido na próxima vez, para reenviar sem digitar de novo.
  var unsentText = {};
  function followDelivery(ctx, sessionId, resposta, texto) {
    var recibo = resposta && resposta.receipt;
    delete unsentText[sessionId];
    if (!recibo || !sessionId) return;
    var rota = 'sessions-prompt/' + encodeURIComponent(sessionId) + '?nonce=' + recibo.nonce + '&ts=' + recibo.ts;
    var falhas = 0;
    function consultar() {
      api(ctx, 'GET', rota).then(function (r) {
        falhas = 0;
        if (r.state === 'delivered') { showToast(L.delivered, 'success'); return; }
        if (r.state !== 'queued') { unsentText[sessionId] = texto || ''; showToast(L.undelivered, 'danger'); return; }
        setTimeout(consultar, 4000);
      }).catch(function () { falhas += 1; if (falhas < 5) setTimeout(consultar, 8000); });
    }
    setTimeout(consultar, 4000);
  }

  // Rascunho de um campo: trocar de tela ou fechar o painel não perde o que foi digitado.
  var drafts = {};
  function dropDraft(chave) {
    delete drafts[chave];
    try { window.sessionStorage.removeItem('gk-txt-' + chave); } catch (e) { /* opcional */ }
  }
  function keepDraft(campo, chave) {
    var guardado = drafts[chave];
    try { if (guardado === undefined) guardado = window.sessionStorage.getItem('gk-txt-' + chave); } catch (e) { /* opcional */ }
    if (guardado) campo.value = guardado;
    campo.addEventListener('input', function () {
      if (!campo.value) { dropDraft(chave); return; }
      drafts[chave] = campo.value;
      try { window.sessionStorage.setItem('gk-txt-' + chave, campo.value); } catch (e) { /* opcional */ }
    });
  }

  // Elemento que não é <button> mas age como um: toque, Enter e Espaço.
  function asButton(no, acao) {
    no.setAttribute('role', 'button');
    no.tabIndex = 0;
    no.onclick = acao;
    no.onkeydown = function (ev) {
      if (ev.target !== no || (ev.key !== 'Enter' && ev.key !== ' ')) return;
      ev.preventDefault();
      acao(ev);
    };
    return no;
  }

  // De onde vem o pedido. PC antigo não manda o projeto: fica o começo do id da sessão.
  function originLine(h, card) {
    var sid = String(card.sessionId || '').slice(0, 8);
    var texto = card.project ? card.project + (sid ? ' · ' + sid : '') : sid ? L.origin + sid : '';
    return texto ? h.el('p', 'card-origin', texto) : null;
  }

  // Só para pedido que volta ao terminal; o plano segue outro caminho.
  function deadlineNote(h, card) {
    return card.deadline ? h.el('p', 'muted small', L.afterDeadline) : null;
  }

  function ageText(ts) {
    var min = Math.floor((Date.now() / 1000 - ts) / 60);
    if (min < 1) return L.ageNow;
    return min < 60 ? L.ageMin.replace('{n}', min) : L.ageHour.replace('{n}', Math.floor(min / 60));
  }

  // Idade e, na última hora, quanto falta para o pedido voltar ao terminal.
  function cardTiming(h, card) {
    var linha = h.el('span', 'action-time');
    function escrever() {
      var falta = card.deadline ? card.deadline - Date.now() / 1000 : Infinity;
      var partes = card.ts ? [ageText(card.ts)] : [];
      if (falta <= 3600) partes.push(falta < 60 ? L.leftNow : L.leftMin.replace('{n}', Math.floor(falta / 60)));
      linha.textContent = partes.join(' · ');
      linha.classList.toggle('action-time-short', falta < 120);
    }
    escrever();
    var relogio = setInterval(escrever, 15000);
    h.onLeave(function () { clearInterval(relogio); });
    return linha;
  }

  function setBadge(text) {
    var b = document.getElementById('badge'); b.textContent = text || ''; b.hidden = !text;
  }

  // Registro de telas: plano 01 Task 10 preenche status/config; plano 02 preenche plan/question/permission.
  //
  // Fase 4 do redesign: regra fixada pra qualquer tela nova nao misturar por acidente —
  //   toda decisao usa botoes dentro da pagina. `tg.MainButton` fica de fora: na pergunta ele
  //   repetia "Enviar resposta" logo abaixo do botao da propria tela.
  var SCREENS = {};
  window.GK_SCREENS = SCREENS;

  // Fase 1 do redesign (plano pos-Arco-C): link de volta para a tela anterior nas contextuais
  // (plan/question/permission). Nao substitui `tg.close()` — esse continua so em decisao enviada.
  function backLink(ctx) {
    var a = iconLabel('button', 'back', L.back);
    a.className = 'back-link';
    a.type = 'button';
    // `trail` guarda o contexto inteiro (tela, card e sessão); vazio, o destino é o Início.
    a.onclick = function () { goBack(ctx); };
    return a;
  }

  // Rodada 11: a tela de pergunta mora em screens_question.js (padrao do prompt do Claude Code).

  // Fase 6d (Task 15): decisao de permissao (allow/deny/local) via card `kind=permission`.
  // `payload.text`/`.tool`/`.tier`/`.reason` sao dados do dono (o comando que ele mesmo digitou,
  // redigido pelo servidor); vao para o DOM so via `h.el`/`textContent` (linha 56), nunca por
  // montagem de HTML em string — mesma regra ja usada em screens_plan.js e na tela question.
  // Rodada 10 (plannotator, PermissionCard): rótulo, ferramenta e risco como chips, motivo em
  // texto corrido e o comando em monoespaçado quebrável.
  var EDIT_TOOLS = ['Edit', 'Write', 'MultiEdit', 'NotebookEdit'];
  function riskText(tier) {
    var texto = L['tier_' + tier] || (tier ? L.permRisk + tier : '');
    return texto.charAt(0).toUpperCase() + texto.slice(1);
  }

  function permissionHeader(h, payload) {
    var card = h.el('section', 'perm-card');
    card.appendChild(iconLabel('h2', 'alert-triangle', L.permRequest)).className = 'perm-label';
    var chips = h.el('div', 'perm-chips');
    chips.appendChild(h.el('span', 'perm-chip', payload.tool || '?'));
    var risco = String(payload.tier || '');
    if (risco) chips.appendChild(h.el('span', 'perm-chip perm-risk-' + risco, riskText(risco)));
    card.appendChild(chips);
    if (payload.reason) card.appendChild(h.el('p', 'perm-reason', payload.reason));
    var texto = h.el('pre', 'perm-command', EDIT_TOOLS.indexOf(payload.tool) < 0 ? payload.text || '' : '');
    if (!texto.textContent) String(payload.text || '').split('\n').forEach(function (linha) {
      texto.appendChild(h.el('div', { '+': 'diff-add', '-': 'diff-del', '@': 'diff-gap' }[linha.charAt(0)] || null, linha));
    });
    card.appendChild(texto);
    return card;
  }

  // Rodada 10 (plannotator, DecisionControl): ação primária à esquerda + seta que abre um menu;
  // escolher "com nota" transforma o MESMO elemento no compositor da nota. `itens` =
  // [{code, label, note, tone}]; `enviar(code, nota, ocupar)` devolve Promise e chama `ocupar(true)`
  // quando o envio começa de fato (depois da confirmação). `chave` guarda o rascunho da nota.
  function decisionControl(h, primario, itens, mandar, secundario, chave) {
    var caixa = h.el('div', 'decision');
    var enviar = function (code, nota) { return mandar(code, nota, ocupar); };
    function ocupar(sim) {
      Array.prototype.forEach.call(caixa.querySelectorAll('button'), function (b) { b.disabled = sim; });
      clear(principal);
      if (sim) { principal.appendChild(document.createTextNode(L.sending)); return; }
      principal.appendChild(icon('check'));
      principal.appendChild(document.createTextNode(' ' + primario.label));
    }
    var linha = h.el('div', 'decision-split');
    var principal = iconLabel('button', 'check', primario.label);
    principal.type = 'button';
    principal.className = 'decision-primary tone-' + (primario.tone || 'success');
    var seta = document.createElement('button');
    seta.type = 'button';
    seta.className = 'decision-caret tone-' + (primario.tone || 'success');
    seta.setAttribute('aria-label', L.moreOptions);
    seta.setAttribute('aria-expanded', 'false');
    seta.appendChild(icon('chevron-down'));
    // Negar é tão alcançável quanto permitir, e sem confirmação: negar por engano não executa nada.
    if (secundario) {
      var negar = iconLabel('button', secundario.icon || 'x', secundario.label);
      negar.type = 'button';
      negar.className = 'decision-deny tone-' + secundario.tone;
      negar.onclick = function () { return enviar(secundario.code, ''); };
      linha.appendChild(negar);
    }
    linha.appendChild(principal);
    if (itens.length) linha.appendChild(seta); else principal.classList.add('decision-alone');
    caixa.appendChild(linha);
    var painel = h.el('div', 'decision-panel');
    painel.hidden = true;
    caixa.appendChild(painel);
    principal.onclick = function () { return enviar(primario.code, ''); };
    seta.onclick = function () {
      painel.hidden = !painel.hidden;
      seta.setAttribute('aria-expanded', String(!painel.hidden));
      if (!painel.hidden) decisionMenu(h, painel, itens, enviar, chave);
    };
    return caixa;
  }

  function decisionMenu(h, painel, itens, enviar, chave) {
    clear(painel);
    itens.forEach(function (item) {
      var b = h.el('button', 'decision-item tone-text-' + (item.tone || 'neutral'));
      b.type = 'button';
      b.appendChild(h.el('span', 'decision-item-label', item.label));
      if (item.sub) b.appendChild(h.el('span', 'decision-item-sub', item.sub));
      b.onclick = function () {
        if (item.note) decisionComposer(h, painel, itens, item, enviar, chave);
        else return enviar(item.code, '');
        return undefined;
      };
      painel.appendChild(b);
    });
  }

  // O compositor ocupa o lugar do menu. Nota vazia não envia: devolve o foco ao campo.
  function decisionComposer(h, painel, itens, item, enviar, chave) {
    clear(painel);
    var titulo = L.permNoteFor + item.label.replace('…', '');
    painel.appendChild(h.el('p', 'decision-composer-title', titulo));
    var nota = document.createElement('textarea');
    nota.setAttribute('aria-label', titulo);
    if (chave) keepDraft(nota, chave + '-' + item.code);
    nota.maxLength = 4000;
    nota.rows = 3;
    painel.appendChild(nota);
    var barra = h.el('div', 'decision-composer-actions');
    var voltar = h.el('button', 'btn-secondary', L.backToMenu);
    voltar.type = 'button';
    voltar.onclick = function () { decisionMenu(h, painel, itens, enviar, chave); painel.firstChild.focus(); };
    var ir = h.el('button', 'btn-primary', L.send);
    ir.type = 'button';
    ir.onclick = function () {
      if (!nota.value.trim()) { nota.focus(); return undefined; }
      return enviar(item.code, nota.value);
    };
    barra.appendChild(voltar);
    barra.appendChild(ir);
    painel.appendChild(barra);
    nota.focus();
  }

  // Permitir sem nota pede confirmação (toque acidental custa caro); com nota, o compositor já é
  // o gesto deliberado. A resposta segue pelo mesmo CAS do chat (`cards-answer`).
  // Decisão enviada: mostra o que valeu. Havendo outro pedido esperando, vai para a lista; senão,
  // fecha depois de dar tempo de ler. Sessão parada e sugestão não seguram a tela: ficam na lista
  // por horas.
  var RESULT_MS = 1500;
  function showResult(texto) {
    stopTimers();  // a consulta do pedido não pode trocar o resultado por "já foi decidido"
    var s = screenNode();
    clear(s);
    var caixa = el('div', 'decision-result');
    var titulo = iconLabel('h2', 'check', texto);
    titulo.tabIndex = -1;
    caixa.appendChild(titulo);
    caixa.appendChild(el('p', 'muted', L.closing));
    s.appendChild(caixa);
    titulo.focus();
  }
  function afterDecision(ctx, texto) {
    if (currentCtx !== ctx) { showToast(texto, 'success'); return Promise.resolve(); }  // já saiu daqui
    showResult(texto);
    var lido = new Promise(function (ok) { setTimeout(ok, RESULT_MS); });
    return api(ctx, 'GET', 'pending').then(function (r) {
      return ((r && r.cards) || []).some(function (c) {
        return c.id !== ctx.card && ['permission', 'question', 'plan'].indexOf(c.kind) >= 0;
      });
    }).catch(function () { return false; }).then(function (falta) {
      if (currentCtx !== ctx) return;
      if (!falta) { lido.then(function () { if (currentCtx === ctx) tg.close(); }); return; }
      renderScreen({ api: ctx.api, who: ctx.who, screen: 'actions', card: '', session: '' });
      showToast(texto + ' ' + L.sentNext, 'success');
    });
  }

  // O diálogo do Telegram recusa texto acima de 256 caracteres.
  var CONFIRM_MAX = 256;
  function permissionQuestion(card) {
    var dados = card.payload || {};
    var em = card.project ? L.confirmIn + String(card.project).slice(0, 40) : '';
    var tool = String(dados.tool || '?').slice(0, 60);
    if (['high', 'critical', 'veto'].indexOf(dados.tier) < 0) return L.confirmAllow.replace('{tool}', function () { return tool; }).replace('{em}', function () { return em; });
    var moldura = L.confirmRisky.replace('{risco}', riskText(dados.tier)).replace('{em}', function () { return em; });
    var cmd = tool + ': ' + String(dados.detail || dados.text || '').replace(/\s+/g, ' ').trim();
    var cabe = CONFIRM_MAX - (moldura.length - '{cmd}'.length);
    // `detail` chega cortado em 120 pelo computador: o "…" diz que há mais.
    if (cmd.length > cabe) cmd = cmd.slice(0, cabe - 1) + '…';
    else if (String(dados.detail || '').length >= 120 && cmd.length < cabe) cmd += '…';
    return moldura.replace('{cmd}', function () { return cmd; });
  }

  var DECIDED = { a: 'decidedAllow', d: 'decidedDeny', l: 'decidedLocal' };
  function permissionSend(ctx, card, rotulos) {
    var enviando = false;
    return function enviar(code, nota, ocupar) {
      if (enviando) return undefined;
      enviando = true;
      var pronto = nota || code === 'd' ? Promise.resolve(true) : new Promise(function (res) {
        tg.showConfirm(code === 'a' ? permissionQuestion(card) : L.planConfirm + ' ' + rotulos[code] + '?', res);
      });
      return pronto.then(function (ok) {
        if (!ok) return undefined;
        ocupar(true);
        return api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(card.id), { decision: code, feedback: nota })
          .then(function () {
            dropDraft('nota-' + card.id + '-' + code);
            tg.HapticFeedback.notificationOccurred('success');
            return afterDecision(ctx, L[DECIDED[code]]);
          })
          .catch(function (erro) {
            ocupar(false);
            showToast(answerError(erro), 'danger');
          });
      }).then(function () { enviando = false; });
    };
  }

  // Componentes compartilhados com screens_plan.js (mesmo controle de decisão nas duas telas).
  window.GK_UI = { L: L, nativeBack: function () { nativeBack(); }, answerError: answerError, failText: failText, keepDraft: keepDraft, dropDraft: dropDraft,
                   originLine: originLine, deadlineNote: deadlineNote, followDelivery: followDelivery, cardTiming: cardTiming,
                   unsentText: function (sid) { return unsentText[sid] || ''; }, decisionControl: decisionControl, afterDecision: afterDecision, backLink: backLink, api: api,
                   emptyState: emptyState, showToast: showToast, renderScreen: function (c) { renderScreen(c); } };

  function permissionDecision(ctx, h, card) {
    var opcoes = card.options || [];
    var rotulos = { a: L.permAllow, d: L.permDenyNow, l: L.permTerminal };
    var enviar = permissionSend(ctx, card, rotulos);
    var tem = function (c) { return opcoes.indexOf(c) >= 0; };
    var itens = [];
    if (tem('a')) itens.push({ code: 'a', label: L.permWithNote, note: true, tone: 'success' });
    if (tem('d')) itens.push({ code: 'd', label: L.permDenyNote, note: true, tone: 'danger' });
    if (tem('l')) itens.push({ code: 'l', label: L.permTerminal, tone: 'neutral' });
    var barra = decisionControl(h, { code: 'a', label: L.permAllow, tone: 'success' }, itens, enviar,
      tem('d') ? { code: 'd', label: L.permDenyNow, tone: 'danger' } : null, 'nota-' + card.id);
    barra.classList.add('decision-fixed');  // comando longo não empurra os botões para fora da tela
    return barra;
  }

  SCREENS.permission = function (ctx, root, h) {
    root.appendChild(backLink(ctx));
    var cardId = ctx.card || '';
    var limpar = h.skeleton(root);
    // Select de modo compartilhado com a home (`window.GK_UI`, screens_sessions.js): Manual,
    // Autonomo e Autonomo total, sempre visivel (GATE-20261104-03). Grava direto por
    // `sessions-auto/<sid>` e nao decide a permissao. Sem sessao conhecida ou sem o modulo, nao ha
    // select: fica o botao liga/desliga pelo laco do hook.
    function modePicker(ctx2, sid, estado, aoAplicar) {
      var ui = window.GK_UI;
      if (!sid || !ui || typeof ui.modeSelect !== 'function') return null;
      var caixa = document.createElement('div');
      caixa.className = 'perm-floor';
      // O payload do card nao traz se o projeto fixa piso/autonomo; o estado completo vem de
      // `sessions-auto/<sid>` (o mesmo da home). Sem ele, o select mandaria um piso que a rota
      // recusa (409) num projeto com piso fixado.
      function absorver(auto) {
        if (!auto) return;
        for (var k in auto) { if (Object.prototype.hasOwnProperty.call(auto, k)) estado[k] = auto[k]; }
      }
      function montar() {
        clear(caixa);
        caixa.appendChild(ui.modeSelect(helpers(ctx2), estado, aoMudar));
      }
      function aoMudar(modo, sel) {
        var anterior = ui.modeOf(estado);
        var aplicar = function () {
          sel.disabled = true;
          api(ctx2, 'POST', 'sessions-auto/' + encodeURIComponent(sid), ui.modeBody(modo, estado))
            .then(function (r) { absorver(r && r.auto); aoAplicar((r && r.auto) || null); montar(); })
            .catch(function () { ui.setMode(sel, anterior); sel.disabled = false; showToast(L.permStateFail, 'danger'); });
        };
        var pergunta = ui.modeQuestion(anterior, modo);
        if (!pergunta) { aplicar(); return; }
        ui.confirm(pergunta).then(function (ok) { if (ok) aplicar(); else ui.setMode(sel, anterior); });
      }
      montar();
      api(ctx2, 'GET', 'sessions-auto/' + encodeURIComponent(sid))
        .then(function (r) { if (r && r.auto) { absorver(r.auto); montar(); } })
        .catch(function () { /* fica o estado do card; a rota ainda recusa piso fixado */ });
      return caixa;
    }
    h.api(ctx, 'GET', 'cards/' + encodeURIComponent(cardId)).then(function (json) {
      if (!h.active()) return;  // o dono já trocou de tela
      limpar();
      if (json.kind !== 'permission') { root.appendChild(h.el('p', 'err', L.permUnavailable)); return; }
      if (json.state !== 'open') { root.appendChild(h.el('p', 'muted', json.state === 'expired' ? L.cardExpired : L.permAnswered)); return; }
      var payload = json.payload || {};
      [originLine(h, json), permissionHeader(h, payload), cardTiming(h, json), deadlineNote(h, json),
       permissionDecision(ctx, h, Object.assign({}, json, { id: cardId }))]
        .forEach(function (no) { if (no) root.appendChild(no); });
      window.GK_SYNC.watchCard(ctx, h, json, function () { return window.GK_SYNC.hasDraft(root); });

      // Fase 2 do redesign de UX: paridade do modo autonomo (A/U/B/C do chat). Nao decide nada
      // (POST cards-action/<id>, canal separado do CAS acima) — so ativa/desliga o modo ou move
      // o piso, e a tela reconsulta o card pra mostrar o estado resultante.
      // `enabled` e o nome que o select de modo le; o card chama de `auto`. Sem piso no payload,
      // so `open` conta como Autonomo total (`GK_UI.modeOf`).
      var estado = { enabled: !!payload.auto, floor: String(payload.floor || '') };
      var stateBar = document.createElement('div');
      stateBar.className = 'actions state-actions';
      var floorLabel = h.el('p', 'meta', '');
      var autoBtn = document.createElement('button');
      // GATE-20261104-03: select de modo (o mesmo da home), sempre visivel. Ele ja inclui Manual,
      // entao o botao liga/desliga so aparece quando nao ha select.
      var modeBox = modePicker(ctx, json.sessionId, estado, function (auto) {
        if (auto) { estado.enabled = !!auto.enabled; estado.floor = String(auto.floor || estado.floor); }
      });

      function refreshEstado(auto, floor) {
        estado.enabled = !!auto;
        if (floor) estado.floor = String(floor);
        clear(autoBtn);
        autoBtn.appendChild(icon(estado.enabled ? 'x' : 'play'));
        autoBtn.appendChild(document.createTextNode(' ' + (estado.enabled ? L.permAutoOff : L.permAutoOn)));
        floorLabel.textContent = estado.enabled && !modeBox ? L.permFloorNow + estado.floor : '';
        if (modeBox) window.GK_UI.setMode(modeBox.querySelector('select'), window.GK_UI.modeOf(estado));
      }
      function setBusy(v) {
        autoBtn.disabled = v;
        if (v) floorLabel.textContent = L.permApplying;
      }
      // O laco que aplica a acao (gatekeeper.py) leva uns 5-10s de verdade (varias voltas do
      // proprio polling do Telegram). Poucas tentativas bem espacadas: espera o suficiente pra
      // maioria dos casos, sem multiplicar requisicoes contra o limite de taxa
      // (`AUTH_READ_LIMIT_PER_MIN`, `api_server.py`) como uma reconsulta em intervalo curto faria.
      function pollAteAplicar(tentativas, atraso) {
        return new Promise(function (res) { setTimeout(res, atraso); })
          .then(function () { return h.api(ctx, 'GET', 'cards/' + encodeURIComponent(cardId)); })
          .then(function (json2) {
            if (json2.pending_state_action && tentativas > 0) {
              return pollAteAplicar(tentativas - 1, 3000);
            }
            return json2;
          });
      }
      function sendState(code) {
        setBusy(true);
        h.api(ctx, 'POST', 'cards-action/' + encodeURIComponent(cardId), { action: code })
          .then(function () { return pollAteAplicar(2, 6000); })
          .then(function (json2) {
            var p2 = json2.payload || {};
            refreshEstado(p2.auto, p2.floor);
          })
          .catch(function () { showToast(L.permStateFail, 'danger'); refreshEstado(estado.enabled, estado.floor); })
          .then(function () { setBusy(false); });
      }
      autoBtn.onclick = function () { sendState(estado.enabled ? 'C' : 'A'); };
      refreshEstado(payload.auto, payload.floor);
      if (modeBox) {
        root.appendChild(modeBox);
      } else {
        root.appendChild(floorLabel);
        stateBar.appendChild(autoBtn);
        root.appendChild(stateBar);
      }
    }).catch(function (erro) { limpar(); h.fallback(erro, function () { renderScreen(ctx); }); });
  };


  // Fase 1 do redesign (plano pos-Arco-C): decisoes pendentes no Decision Inbox (GET pending —
  // leitura, nunca decide nada). Rodada 5: era a Home; migrou pra aba propria "Acoes", agora
  // agrupada por sessao (`sessionId` de cada card, ja existia e era ignorado) e com estado vazio
  // ilustrado em vez de tela em branco quando nao ha nada pendente.
  var KIND_META = {
    permission: { icon: 'shield', title: 'kindPermission', sub: 'kindPermissionSub' },
    question: { icon: 'help-circle', title: 'kindQuestion', sub: 'kindQuestionSub' },
    plan: { icon: 'edit', title: 'kindPlan', sub: 'kindPlanSub' },
    session_stopped: { icon: 'help-circle', title: 'kindStopped', sub: 'kindStoppedSub' },
    policy: { icon: 'shield', title: 'kindPolicy', sub: 'kindPolicySub' },
    suggestion: { icon: 'edit', title: 'kindSuggestion', sub: '' }
  };

  // GATE-20261223-08: a sessão terminou o turno precisando do dono. O texto vai cru para o
  // servidor, que limpa e limita; em falha ele fica no campo para tentar de novo.
  SCREENS.session_stopped = function (ctx, root, h) {
    var limpar = h.skeleton(root);
    h.api(ctx, 'GET', 'cards/' + encodeURIComponent(ctx.card || '')).then(function (card) {
      if (!h.active()) return;
      limpar();
      root.appendChild(backLink(ctx));
      root.appendChild(h.el('h1', 'live-title', L.kindStopped));
      var dados = card.payload || {};
      if (card.kind !== 'session_stopped' || card.state !== 'open') { root.appendChild(h.el('p', 'muted', L.stoppedDone)); return; }
      if (dados.project) root.appendChild(h.el('p', 'meta', dados.project));
      root.appendChild(h.el('p', '', dados.reason || L.kindStoppedSub));
      if ((dados.pending || []).length) {
        root.appendChild(h.el('h2', 'group-title', L.stoppedPending));
        var lista = h.el('ul');
        dados.pending.forEach(function (item) { lista.appendChild(h.el('li', '', item)); });
        root.appendChild(lista);
      }
      var campo = document.createElement('textarea');
      campo.rows = 4;
      campo.maxLength = 4000;
      campo.placeholder = L.stoppedText;
      campo.setAttribute('aria-label', L.stoppedText);
      keepDraft(campo, 'parada-' + card.id);
      root.appendChild(campo);
      var barra = h.el('div', 'action-buttons');
      var continuar = h.el('button', 'btn-primary', L.stoppedGo);
      var parar = h.el('button', 'btn-secondary', L.stoppedEnd);
      function enviar(valor) {
        continuar.disabled = parar.disabled = true;
        h.api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(card.id), { value: valor, text: valor === 'continue' ? campo.value : '' })
          .then(function (r) {
            dropDraft('parada-' + card.id);
            followDelivery(ctx, card.sessionId, r, campo.value);
            showToast(valor === 'continue' ? L.stoppedSent : L.stoppedEnded, 'success');
            if (currentCtx === ctx) goBack(ctx);
          })
          .catch(function (erro) {
            continuar.disabled = parar.disabled = false;
            showToast(answerError(erro, { no_session: L.stoppedClosed, working: L.stoppedWorking, not_open: L.stoppedDone }), 'danger');
          });
      }
      continuar.onclick = function () { enviar('continue'); };
      parar.onclick = function () { enviar('stop'); };
      [continuar, parar].forEach(function (b) { b.type = 'button'; barra.appendChild(b); });
      root.appendChild(barra);
      window.GK_SYNC.watchCard(ctx, h, card, function () { return window.GK_SYNC.hasDraft(root); });
    }).catch(function (erro) {
      if (!h.active()) return;
      limpar();
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired') { root.appendChild(backLink(ctx)); root.appendChild(h.el('p', 'muted', L.stoppedDone)); return; }
      h.fallback(erro, function () { renderScreen(ctx); });
    });
  };

  // GATE-20261227-02: a política do projeto só afrouxa o modo com o aval do dono.
  SCREENS.policy = function (ctx, root, h) {
    var limpar = h.skeleton(root);
    h.api(ctx, 'GET', 'cards/' + encodeURIComponent(ctx.card || '')).then(function (card) {
      if (!h.active()) return;
      limpar();
      root.appendChild(backLink(ctx));
      root.appendChild(h.el('h1', 'live-title', L.kindPolicy));
      var dados = card.payload || {};
      if (card.kind !== 'policy' || card.state !== 'open') { root.appendChild(h.el('p', 'muted', L.stoppedDone)); return; }
      root.appendChild(h.el('p', 'meta', dados.project || ''));
      root.appendChild(h.el('p', '', L.policyAsk[dados.asks] || L.kindPolicySub));
      root.appendChild(h.el('p', 'muted', L.policyNote));
      root.appendChild(h.el('code', 'action-detail', dados.path || ''));
      var barra = h.el('div', 'action-buttons');
      var botoes = [['btn-secondary', L.policyAllow, 'allow', L.policyAllowed], ['btn-secondary', L.policyDeny, 'deny', L.policyDenied]].map(function (p) {
        var b = h.el('button', p[0], p[1]);
        b.type = 'button';
        b.onclick = function () {
          botoes.forEach(function (x) { x.disabled = true; });
          h.api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(card.id), { value: p[2] }).then(function () {
            showToast(p[3], 'success');
            if (currentCtx === ctx) goBack(ctx);
          }).catch(function (erro) {
            botoes.forEach(function (x) { x.disabled = false; });
            showToast(answerError(erro, { changed: L.policyChanged, not_open: L.stoppedDone }), 'danger');
          });
        };
        barra.appendChild(b);
        return b;
      });
      root.appendChild(barra);
      window.GK_SYNC.watchCard(ctx, h, card, function () { return false; });
    }).catch(function (erro) {
      if (!h.active()) return;
      limpar();
      if (erro && erro.message === 'http_404' && erro.kind !== 'expired') { root.appendChild(backLink(ctx)); root.appendChild(h.el('p', 'muted', L.stoppedDone)); return; }
      h.fallback(erro, function () { renderScreen(ctx); });
    });
  };

  // Aprova sem fechar o app: outros pedidos podem estar esperando na mesma aba.
  function executePlan(ctx, card, botao, abrir) {
    function avisaFalha(erro) {
      showToast(answerError(erro), 'danger');
    }
    botao.disabled = true;
    return api(ctx, 'GET', 'cards/' + encodeURIComponent(card.id)).then(function (dados) {
      botao.disabled = false;
      // Edição ou nota guardada neste aparelho: executar daqui rodaria o plano sem ela.
      if (window.GK_UI.planDraftExists(dados.payload && dados.payload.hash)) { showToast(L.planHasDraft, 'warning'); abrir(); return; }
      tg.showConfirm(L.planConfirm + ' ' + L.planExecute + (card.label ? ' ' + card.label : '') + '?', function (ok) {
        if (!ok) return;
        botao.disabled = true;
        api(ctx, 'POST', 'cards-answer/' + encodeURIComponent(card.id), { value: 'execute', feedback: '' })
          .then(function () { showToast(L.planSent, 'success'); })
          .catch(avisaFalha)
          .then(function () { if (currentCtx === ctx) renderScreen(ctx); });
      });
    }).catch(function (erro) { botao.disabled = false; avisaFalha(erro); });
  }

  function planActions(ctx, h, card) {
    var abrir = function (escrever) {
      renderScreen({ api: ctx.api, who: ctx.who, screen: 'plan', card: card.id, writeNote: escrever === true });
    };
    var barra = h.el('div', 'action-buttons action-buttons-plan');
    var executar = h.el('button', 'btn-secondary', L.planExecute);
    executar.onclick = function () { return executePlan(ctx, card, executar, abrir); };
    var modificar = h.el('button', 'btn-secondary', L.planModify);
    modificar.onclick = function () { abrir(true); };  // já no campo do que mudar
    // Ler vem antes de executar: o plano inteiro só aparece na tela dele.
    var ver = h.el('button', 'btn-primary', L.planOpen);
    ver.onclick = abrir;
    [ver, executar, modificar].forEach(function (b) { b.type = 'button'; barra.appendChild(b); });
    return barra;
  }

  // Sugestão do agente fora do pedido. O texto aparece inteiro: executar manda exatamente isto à sessão.
  function suggestionBody(ctx, h, card, textos) {
    if (card.why) textos.appendChild(h.el('span', 'action-sub', card.why));
    var dados = [['sugImpact', card.impact], ['sugRisk', card.risk], ['sugEffort', card.effort]]
      .filter(function (d) { return d[1]; }).map(function (d) { return L[d[0]] + d[1]; });
    if (dados.length) textos.appendChild(h.el('span', 'action-sub', dados.join(' · ')));
    var barra = h.el('div', 'action-buttons'), botoes = [];
    function decidir(valor) {
      botoes.forEach(function (b) { b.disabled = true; });
      api(ctx, 'POST', 'suggestions/' + encodeURIComponent(card.sessionId), { id: card.id, value: valor })
        .then(function (r) { followDelivery(ctx, card.sessionId, r, ''); showToast(valor === 'run' ? L.sugSent : L.sugSaved, 'success'); })
        .catch(function (erro) {
          showToast(answerError(erro, { no_session: L.sugClosed, not_open: L.sugDone }), 'danger');
        })
        .then(function () { if (currentCtx === ctx) renderScreen(ctx); });
    }
    function botao(classe, rotulo, acao) {
      var b = h.el('button', classe, rotulo);
      b.type = 'button';
      b.onclick = acao;
      botoes.push(b);
      barra.appendChild(b);
    }
    botao('btn-secondary', L.sugRun, function () {
      tg.showConfirm(L.sugConfirm, function (ok) { if (ok) decidir('run'); });
    });
    if (!card.deferred) botao('btn-secondary', L.sugDefer, function () { decidir('defer'); });
    botao('btn-secondary', L.sugReject, function () { decidir('reject'); });
    return barra;
  }

  function actionCard(ctx, h, card) {
    var meta = KIND_META[card.kind] || { icon: 'alert-triangle', title: card.kind, sub: '' };
    var plano = card.kind === 'plan';
    var sugestao = card.kind === 'suggestion';
    var box = h.el(plano || sugestao ? 'section' : 'button', 'action-card action-card-' + card.kind);
    if (!plano && !sugestao) box.type = 'button';
    var marca = h.el('span', 'action-icon');
    marca.appendChild(h.icon(meta.icon));
    box.appendChild(marca);
    var textos = h.el('span', 'action-texts');
    textos.appendChild(h.el('span', 'action-title', (L[meta.title] || meta.title) + (card.deferred ? ' · ' + L.sugDeferred : '')));
    var sub = card.label || (meta.sub ? L[meta.sub] : '');
    if (card.tool) sub = [card.tool, L['tier_' + card.tier]].filter(Boolean).join(' · ');
    if (sub) textos.appendChild(h.el('span', 'action-sub', sub));
    if (card.detail) textos.appendChild(h.el('code', 'action-detail', card.detail));
    if (card.ts) textos.appendChild(cardTiming(h, card));
    box.appendChild(textos);
    if (sugestao) { box.appendChild(suggestionBody(ctx, h, card, textos)); return box; }
    if (plano) { box.appendChild(planActions(ctx, h, card)); return box; }
    // O cartão inteiro é o botão; quem espera a decisão tem o mesmo peso do "Abrir plano".
    box.appendChild(card.kind === 'session_stopped' || card.kind === 'policy' ? h.el('span', 'action-open', L.openDecision)
      : h.el('span', 'action-open-primary', L.decide));
    box.onclick = function () { renderScreen({ api: ctx.api, who: ctx.who, screen: card.kind, card: card.id }); };
    return box;
  }

  // Tela vazia: o que falta, o que vai aparecer ali e, se houver, uma saída que funciona agora.
  function emptyState(h, titulo, dica, rotulo, acao) {
    var vazio = h.el('div', 'empty-state');
    vazio.appendChild(h.el('h2', 'empty-title', titulo));
    if (dica) vazio.appendChild(h.el('p', 'muted', dica));
    if (rotulo) {
      var b = h.el('button', 'btn-secondary', rotulo);
      b.type = 'button';
      b.onclick = acao;
      vazio.appendChild(b);
    }
    return vazio;
  }

  function emptyActions(h) {
    var vazio = emptyState(h, L.emptyActions, L.emptyActionsHint);
    var img = document.createElement('img');
    img.src = 'empty.svg';
    img.width = 180; img.height = 199; // reserva o espaço: o texto não pula quando a imagem chega
    img.alt = '';
    img.setAttribute('aria-hidden', 'true');
    vazio.insertBefore(img, vazio.firstChild);
    return vazio;
  }

  // O que vence antes vem antes; sessão parada e sugestão não têm quem espere na outra ponta.
  function byUrgency(cards) {
    function peso(c) {
      if (c.deferred) return 3;
      if (c.kind === 'suggestion') return 2;
      return c.kind === 'session_stopped' || c.kind === 'policy' ? 1 : 0;
    }
    return cards.map(function (c, i) { return { c: c, i: i }; }).sort(function (a, b) {
      var prazo = (a.c.deadline || Infinity) === (b.c.deadline || Infinity) ? 0 : (a.c.deadline || Infinity) - (b.c.deadline || Infinity);
      return peso(a.c) - peso(b.c) || prazo || a.i - b.i;
    }).map(function (x) { return x.c; });
  }

  SCREENS.actions = function (ctx, root, h) {
    var limpar = h.skeleton(root);
    var area = h.el('div');
    function carregar() {
      return h.api(ctx, 'GET', 'pending').then(function (resp) {
        return desenhar((resp && resp.cards) || []).then(function () { return (resp && resp.version) || ''; });
      });
    }
    function desenhar(cards) {
      setWaiting(cards);
      if (!cards.length) {
        window.GK_SYNC.reconcile(area, [{ key: 'vazio', build: function () { return emptyActions(h); } }]);
        return Promise.resolve();
      }
      var porSessao = Object.create(null), ordem = [];
      byUrgency(cards).forEach(function (card) {
        var chave = card.sessionId || '';
        if (!(chave in porSessao)) { porSessao[chave] = []; ordem.push(chave); }
        porSessao[chave].push(card);
      });
      // Rodada 10: nome da sessão (pasta) no lugar do id cru; cada card diz o que espera.
      return h.api(ctx, 'GET', 'sessions').catch(function () { return {}; }).then(function (r) {
        var nomes = {}, itens = [];
        ((r && r.sessions) || []).forEach(function (s) {
          nomes[s.sessionId] = String(s.cwd || '').split(/[\\/]/).filter(Boolean).pop() || s.name;
        });
        ordem.forEach(function (sessionId) {
          var titulo = (nomes[sessionId] || L.sessionUnknown) + (sessionId ? ' · ' + sessionId.slice(0, 8) : '');
          itens.push({ key: 'g-' + sessionId, data: titulo, build: function () { return h.el('h2', 'group-title', titulo); } });
          porSessao[sessionId].forEach(function (card) {
            itens.push({ key: 'c-' + sessionId + card.id, data: card, build: function () { return actionCard(ctx, h, card); } });
          });
        });
        window.GK_SYNC.reconcile(area, itens);
      });
    }
    carregar().then(function (versao) {
      if (!h.active()) return;
      limpar();
      root.appendChild(area);
      window.GK_SYNC.watch(ctx, h, { secao: 'actions', versao: versao, recarregar: carregar });
    }).catch(function (erro) { limpar(); h.fallback(erro, function () { renderScreen(ctx); }); });
  };

  // Fase 1 do redesign (plano pos-Arco-C): shell de navegacao. `home`/`status`/`config` sao as
  // telas "de navegacao" (mostram a barra de abas); `plan`/`question`/`permission` sao
  // contextuais (abertas so por um card especifico) e escondem a barra.
  // Rodada 5: "home" virou o dashboard de uso/sessoes; "actions" (as decisoes pendentes que
  // costumavam morar na Home) ganha aba propria.
  var NAV_SCREENS = ['home', 'actions', 'status', 'config'];
  // Fase 8 do redesign (Rodada 2): icone por aba — status/config reaproveitam icones ja usados
  // em outro contexto (shield no titulo de permission, edit em "Modificar" plano); sempre
  // acompanhados do rotulo (iconLabel), entao a reutilizacao nao gera ambiguidade. Rodada 5:
  // "actions" reaproveita 'check' (mesma logica).
  var TAB_ICONS = { home: 'home', actions: 'check', status: 'shield', config: 'gear' };
  var currentCtx = null;

  function fabButton() {
    var fab = document.createElement('button');
    fab.type = 'button';
    fab.className = 'tab-fab';
    fab.setAttribute('aria-label', L.newSession);
    fab.appendChild(icon('plus'));
    fab.onclick = function () {
      if (currentCtx && typeof window.GK_NEW_SESSION === 'function') {
        window.GK_NEW_SESSION(currentCtx, helpers(currentCtx));
      }
    };
    return fab;
  }

  // Quantos pedidos esperam o dono, na aba Ações. O que ele já adiou não conta.
  var actionsTab = null, waiting = 0;
  function showWaiting() {
    var antigo = actionsTab.querySelector('.tab-count');
    if (antigo) actionsTab.removeChild(antigo);
    actionsTab.setAttribute('aria-label', L.actions + (waiting ? ', ' + waiting + L.waitingN : ''));
    if (waiting) actionsTab.appendChild(el('span', 'tab-count', waiting > 99 ? '99+' : String(waiting)));
  }
  function setWaiting(cards) {
    waiting = cards.filter(function (c) { return !c.deferred; }).length;
    if (actionsTab) showWaiting();
  }

  function renderTabs(activeScreen) {
    var nav = document.getElementById('tabs');
    if (!nav) return;
    if (NAV_SCREENS.indexOf(activeScreen) === -1) { nav.hidden = true; return; }
    clear(nav);
    nav.hidden = false;
    NAV_SCREENS.forEach(function (name, i) {
      // Rodada 10: botão central "+" (sessão nova), elevado acima da barra, entre Ações e Status.
      if (i === 2) nav.appendChild(fabButton());
      var btn = iconLabel('button', TAB_ICONS[name] || name, L[name] || name);
      btn.type = 'button';
      btn.className = 'tab' + (name === activeScreen ? ' tab-active' : '');
      if (name === activeScreen) btn.setAttribute('aria-current', 'page');
      if (name === 'actions') { actionsTab = btn; showWaiting(); }
      btn.onclick = function () {
        if (name === activeScreen || !currentCtx) return;
        renderScreen({ api: currentCtx.api, who: currentCtx.who, screen: name, card: '' });
      };
      nav.appendChild(btn);
    });
  }

  function helpers(ctx) {
    var meu = screenToken;
    // Erro que chega depois de o dono trocar de tela não toma a tela nova.
    var ativa = function () { return meu === screenToken; };
    var fallback = function (erro, tentar) { if (ativa()) showFallback(erro, tentar); };
    return { el: el, clear: clear, api: api, L: L, fallback: fallback, icon: icon,
             iconLabel: iconLabel, skeleton: skeleton, showToast: showToast, go: go,
             // Resposta lenta que chega depois da troca de tela não liga timer na tela nova.
             active: ativa, svgEl: svgEl, asButton: asButton,
             poll: function (ms, fn, opcoes) { if (ativa()) poll(ms, fn, opcoes); },
             onLeave: function (fn) { if (ativa()) screenCleanups.push(fn); },
             backLink: function () { return backLink(ctx); } };
  }

  // Rodada 11: limpezas ao sair da tela (ex.: MainButton global da pergunta, que ficava na
  // home com o handler velho).
  var screenCleanups = [];

  // Rodada 10: timers de polling (home 5s, live 3s) vivem só enquanto a tela está aberta.
  var screenTimers = [];
  // Rodada 11: cada tela ganha um token. Um polling que nasce depois de `stopTimers` (resposta
  // lenta da 1a chamada) nao vaza para a tela seguinte: confere o token e morre sozinho.
  var screenToken = 0;
  function stopTimers() {
    screenToken += 1;
    screenTimers.forEach(clearTimeout);
    screenTimers = [];
    var limpezas = screenCleanups;
    screenCleanups = [];
    limpezas.forEach(function (fn) { try { fn(); } catch (e) { /* limpeza nunca derruba a troca */ } });
  }

  // initData vale 1h no servidor (initdata.py); depois toda chamada volta 404 vazio, de
  // proposito. Sem este aviso, live e home paravam de atualizar em silencio.
  var INITDATA_MAX_AGE_S = 3600;
  var avisoVencido = false;
  function expired() {
    var auth = 0;
    try { auth = Number(new URLSearchParams((tg && tg.initData) || '').get('auth_date') || 0); }
    catch (e) { auth = 0; }
    return !!auth && (Date.now() / 1000 - auth) >= INITDATA_MAX_AGE_S - 30;
  }
  function avisarSeVencido() {
    if (avisoVencido || !expired()) return;
    avisoVencido = true;
    showToast(L.sessionExpired, 'danger');
  }
  // `fn` devolve uma Promise. Uma chamada por vez; pausa com o app em segundo plano; recua
  // (dobra ate 30s) depois de erro e volta ao ritmo normal no primeiro acerto. `false` encerra.
  function poll(ms, fn, opcoes) {
    var meu = screenToken;
    var falhas = 0;
    var parou = false;
    function agendar(atraso) {
      if (meu === screenToken && !parou) screenTimers.push(setTimeout(rodar, atraso));
    }
    function rodar() {
      if (meu !== screenToken) return;
      var erro = null;
      if (document.hidden) { agendar(ms); return; }
      var p;
      try { p = Promise.resolve(fn()); } catch (e) { p = Promise.reject(e); }
      p.then(function (r) { falhas = 0; parou = r === false; }, function (e) { falhas += 1; erro = e; avisarSeVencido(); })
        .then(function () {
          if (falhas > 1 && meu === screenToken) showStale(erro); agendar(falhas ? Math.min(ms * Math.pow(2, falhas), 30000) : ms); });
    }
    if (opcoes && opcoes.immediate) rodar(); else agendar(ms);
  }
  function go(screen, extra) {
    var novo = { api: currentCtx.api, who: currentCtx.who, screen: screen, card: '', session: '' };
    for (var k in (extra || {})) if (Object.prototype.hasOwnProperty.call(extra, k)) novo[k] = extra[k];
    renderScreen(novo);
  }

  // Telas por onde o dono passou desde a última aba; `renderScreen` registra, `goBack` desfaz.
  var trail = [];
  function sameScreen(a, b) {
    return a.screen === b.screen && (a.card || '') === (b.card || '') && (a.session || '') === (b.session || '');
  }
  function goBack(ctx) {
    var antes = trail.pop() || { api: ctx.api, who: ctx.who, screen: 'home', card: '' };
    currentCtx = null; // voltar não é um passo novo
    renderScreen(antes);
  }

  // No topo do Telegram, o Voltar nativo faz o mesmo que o da página; com painel aberto, fecha o painel.
  // Aparece fora das abas e, em qualquer tela, enquanto houver painel aberto.
  function nativeBack() {
    var b = tg && tg.BackButton;
    if (!b) return;
    var mostrar = window.__gkSheetOpen || (currentCtx && NAV_SCREENS.indexOf(currentCtx.screen) === -1);
    try { if (mostrar) b.show(); else b.hide(); } catch (e) { /* cliente antigo: fica o link da página */ }
  }
  function onNativeBack() {
    if (window.__gkSheetOpen && window.GK_CLOSE_SHEET) { window.GK_CLOSE_SHEET(); return; }
    if (currentCtx && NAV_SCREENS.indexOf(currentCtx.screen) === -1) goBack(currentCtx);
  }

  var rendered = false;
  function renderScreen(ctx) {
    stopTimers();
    if (window.GK_CLOSE_SHEET) window.GK_CLOSE_SHEET();
    cancelRetry();
    document.getElementById('foot').hidden = true; // o rodapé é só das telas de falha
    // Uma aba é o começo do caminho; abrir de novo a mesma tela (nova tentativa) não conta.
    if (NAV_SCREENS.indexOf(ctx.screen) !== -1) trail = [];
    else if (currentCtx && !sameScreen(currentCtx, ctx)) trail.push(currentCtx);
    currentCtx = ctx;
    var s = screenNode();
    // Fase 3 do redesign: fade sutil ao trocar de tela — opacidade a 0, troca o conteudo, remove
    // a classe no proximo frame pra a transicao CSS (`--transition-fast`) animar de volta a 1.
    s.classList.add('fading');
    clear(s);
    renderTabs(ctx.screen);
    nativeBack();
    // O botão tocado sumiu com a tela: sem isto, teclado e leitor de tela voltavam ao topo da página.
    s.setAttribute('aria-label', L[ctx.screen] || '');
    if (rendered) s.focus({ preventScroll: true });
    rendered = true;
    setBadge(L[ctx.screen] || '');
    // A aba Ações já lê a lista e atualiza o número; nas outras telas ele vem daqui.
    if (NAV_SCREENS.indexOf(ctx.screen) !== -1 && ctx.screen !== 'actions') {
      poll(15000, function () {
        return api(ctx, 'GET', 'pending').then(function (r) { setWaiting((r && r.cards) || []); });
      }, { immediate: true });
    }
    var fn = SCREENS[ctx.screen];
    if (typeof fn === 'function') { fn(ctx, s, helpers(ctx)); }
    else {
      s.appendChild(el('p', 'muted', L.preparing));
      document.getElementById('foot').hidden = false;
      var btn = document.getElementById('btn-close'); btn.textContent = L.close;
      btn.onclick = function () { if (tg) tg.close(); };
    }
    requestAnimationFrame(function () { s.classList.remove('fading'); });
  }

  var bootDone = false;  // `boot` roda de novo a cada nova tentativa
  function boot() {
    if (!tg || !tg.initData) { showFallback(L.notTelegram); return; }
    tg.ready();
    try { tg.expand(); } catch (e) { /* opcional */ }
    if (!bootDone && tg.BackButton) { try { tg.BackButton.onClick(onNativeBack); } catch (e) { /* cliente antigo */ } }
    bootDone = true;
    var aviso = document.getElementById('loading');
    if (!aviso) { aviso = el('p'); aviso.id = 'loading'; screenNode().appendChild(aviso); }
    aviso.textContent = L.connecting;
    loadFixedApi().then(connect, function (erro) { showFallback(erro, boot); });
  }

  function connect() {
    var ctx = parseHash();
    if (fixedApi) ctx.api = fixedApi;
    if (!apiOk(ctx.api)) { showFallback(L.badApi); return; }
    var quem = api(ctx, 'GET', 'whoami');
    startEarly(ctx);
    quem.then(function (who) {
      if (!who || who.ok !== true) throw apiError('server', 'whoami', 'whoami');
      try { if (who.language) window.localStorage.setItem('gk-lang', who.language); } catch (e) { /* opcional */ }
      if (who.protocol_version !== PROTOCOL_VERSION) { showFallback(L.proto); return; }
      // Cruzamento: o servidor diz qual host publico acredita ser. Divergencia = aborta.
      if (who.api_url && who.api_url.replace(/\/$/, '') !== ctx.api.replace(/\/$/, '')) {
        showFallback(L.badApi); return;
      }
      ctx.who = who;
      // Fase 1 do redesign: Menu Button abre sem #screen — a Home passa a ser o destino default
      // em vez do antigo texto morto "Mini App conectada.".
      if (!ctx.screen) ctx.screen = 'home';
      renderScreen(ctx);
      early = null; // só vale para o primeiro desenho
    }).catch(function (erro) { early = null; showFallback(erro, boot); });
  }

  window.addEventListener('online', retryNow);
  document.addEventListener('visibilitychange', retryNow);
  document.addEventListener('DOMContentLoaded', boot);
})();
