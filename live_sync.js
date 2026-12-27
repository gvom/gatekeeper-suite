/* Tempo real da Mini App: pergunta ao PC o que mudou (barato) e busca só a seção que mudou.
 * Tela em edição nunca é redesenhada: aparece um aviso. PC sem a rota `changes` volta ao
 * intervalo antigo. Todo texto via textContent. */
(function () {
  'use strict';
  var tg = window.Telegram && window.Telegram.WebApp;
  var CHECK_MS = 3000;
  var NOTICE_ID = 'sync-notice';
  var T = {
    pt: { news: 'Há novidade nesta tela. Ela atualiza quando você terminar de editar.',
          decided: 'Este pedido já foi decidido em outro lugar. Seu rascunho continua aqui.', see: 'Atualizar' },
    en: { news: 'There is something new on this screen. It updates when you finish editing.',
          decided: 'This request was already decided elsewhere. Your draft is still here.', see: 'Update' }
  };
  var idioma = window.GK_LANG || 'en';
  var L = T[String(idioma).toLowerCase().indexOf('pt') === 0 ? 'pt' : 'en'];

  // Endereço cujo servidor não tem a rota: não pergunta de novo até a página ser recarregada.
  var semRota = '';

  function hideNotice() {
    var no = document.getElementById(NOTICE_ID);
    if (no) no.remove();
  }

  // Fica sobre a tela, sem empurrar o conteúdo. Com `aoTocar`, leva um botão.
  function showNotice(h, texto, aoTocar) {
    if (document.getElementById(NOTICE_ID)) return;
    var no = h.el('div', 'sync-notice');
    no.id = NOTICE_ID;
    no.setAttribute('role', 'status');
    no.appendChild(h.el('span', null, texto));
    if (aoTocar) {
      var b = h.el('button', 'btn-text', L.see);
      b.type = 'button';
      b.onclick = function () { hideNotice(); aoTocar(); };
      no.appendChild(b);
    }
    document.body.appendChild(no);
  }

  /* `o`: secao; alvo (ex.: 'card=…'); versao já desenhada; recarregar() -> Promise da versão
   * desenhada, null se não desenhou, false para parar; ocupado(); igual() quando nada mudou;
   * antigo() para servidor sem a rota. */
  function watch(ctx, h, o) {
    var estado = { versao: o.versao || '' };
    function semSuporte() {
      semRota = ctx.api;
      if (o.antigo) o.antigo();
      return false;
    }
    if (semRota === ctx.api) { semSuporte(); return estado; }
    h.onLeave(hideNotice);
    function consultar() {
      var rota = 'changes?since=' + o.secao + ':' + estado.versao + (o.alvo ? '&' + o.alvo : '');
      return h.api(ctx, 'GET', rota).then(function (r) {
        if (!h.active()) return false;
        if (!r || !r.versions) return semSuporte();
        if (r.versions[o.secao] === estado.versao) { hideNotice(); if (o.igual) o.igual(); return undefined; }
        if (o.ocupado && o.ocupado()) { showNotice(h, L.news); return undefined; }
        return o.recarregar().then(function (versao) {
          if (versao === false) return false;
          if (versao !== null) { estado.versao = versao || r.versions[o.secao] || ''; hideNotice(); }
          return undefined;
        });
      }, function (erro) {
        if (erro && erro.message === 'http_404' && erro.kind !== 'expired') return semSuporte();
        throw erro;
      });
    }
    h.poll(CHECK_MS, consultar);
    return estado;
  }

  function hasDraft(root) {
    if (window.__gkSheetOpen) return true;
    return Array.prototype.some.call(root.querySelectorAll('textarea'), function (c) { return !!c.value.trim(); });
  }

  // Tela de um pedido: só importa ele deixar de estar aberto. `editando` diz se há rascunho.
  function watchCard(ctx, h, card, editando) {
    function decidido() {
      if (!h.active()) return false;
      var refazer = function () { window.GK_UI.renderScreen(ctx); };
      if (editando()) showNotice(h, L.decided, refazer); else refazer();
      return false;
    }
    watch(ctx, h, {
      secao: 'card', alvo: 'card=' + encodeURIComponent(card.id || ctx.card), versao: card.version,
      recarregar: function () {
        return h.api(ctx, 'GET', 'cards/' + encodeURIComponent(card.id || ctx.card)).then(function (novo) {
          return novo.state === 'open' ? (novo.version || '') : decidido();
        }, function (erro) {
          if (erro && erro.message === 'http_404' && erro.kind !== 'expired') return decidido();
          throw erro;
        });
      }
    });
  }

  var FOCAVEIS = 'button,select,input,textarea,summary';

  function trocar(pai, velho, novo) {
    var foco = document.activeElement;
    var indice = foco && velho.contains(foco)
      ? Array.prototype.indexOf.call(velho.querySelectorAll(FOCAVEIS), foco) : -1;
    pai.replaceChild(novo, velho);
    if (indice < 0) return;
    // O mesmo controle pode ter mudado de posição; a posição só vale se ele não existe mais.
    var novos = Array.prototype.slice.call(novo.querySelectorAll(FOCAVEIS));
    var alvo = novos.filter(function (n) {
      return n.tagName === foco.tagName && n.className === foco.className && n.textContent === foco.textContent;
    })[0] || novos[indice];
    if (alvo) alvo.focus({ preventScroll: true });
  }

  /* `itens` = [{key, data, build}]. Nó com os mesmos dados fica como está; o que mudou é trocado no
   * lugar; o que sumiu sai. Nada é limpo, então a rolagem não anda. */
  function reconcile(pai, itens) {
    var querem = {}, atuais = {};
    itens.forEach(function (i) { querem[i.key] = true; });
    Array.prototype.slice.call(pai.childNodes).forEach(function (no) {
      if (no.gkKey && querem[no.gkKey]) atuais[no.gkKey] = no; else pai.removeChild(no);
    });
    itens.forEach(function (item, posicao) {
      var marca = JSON.stringify(item.data === undefined ? null : item.data);
      var velho = atuais[item.key];
      var no = velho;
      if (!velho || velho.gkMark !== marca) {
        no = item.build();
        no.gkKey = item.key;
        no.gkMark = marca;
        if (velho) trocar(pai, velho, no);
      }
      if (pai.childNodes[posicao] !== no) {
        var foco = document.activeElement;
        pai.insertBefore(no, pai.childNodes[posicao] || null);
        // Mover um nó tira o foco de dentro dele.
        if (foco && document.activeElement !== foco && no.contains(foco)) foco.focus({ preventScroll: true });
      }
    });
  }

  window.GK_SYNC = { watch: watch, watchCard: watchCard, reconcile: reconcile, hasDraft: hasDraft };
})();
