/* Daily FX Rebalancing (Front office and risk): sweep non-USD cash & P&L residuals back to USD.
   API: GET /api/fxrebal/list, POST /api/fxrebal/act. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'fxrebal';
  var S = {data: null, sel: null, thresh: '250000', actor: 'FX Desk'};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>Threshold (USD) <select data-f="thresh">' +
          '<option value="0">All non-USD</option>' +
          '<option value="100000">100,000</option>' +
          '<option value="250000" selected>250,000</option>' +
          '<option value="1000000">1,000,000</option>' +
        '</select></label>' +
        '<label>Trader <input data-f="actor" value="FX Desk" size="16"></label>' +
        '<span class="sp"></span>' +
        '<button type="button" class="btn pri" data-a="execall">Execute all proposed</button>' +
      '</div>' +
      '<div class="hgbody">' +
        '<div data-r="kpi"></div>' +
        '<div class="hgsplit">' +
          '<div class="panel"><div class="ph">Daily FX rebalancing orders<span class="sp"></span><span class="bsub" data-r="sub"></span></div><div class="pb" data-r="list"></div></div>' +
          '<div class="panel"><div class="ph"><span data-r="dtitle">Book breakdown</span></div><div class="pb" data-r="det"><div class="mut">Select a currency row to view book-level FX residuals and actions.</div></div></div>' +
        '</div>' +
      '</div>';
    el.querySelector('[data-f="thresh"]').addEventListener('change', function(){ S.thresh = this.value; load(el); });
    el.querySelector('[data-f="actor"]').addEventListener('input', function(){ S.actor = this.value; });
    el.querySelector('[data-a="execall"]').addEventListener('click', function(){
      HG.post('/api/fxrebal/act', {action: 'execute_all', actor: S.actor || 'FX Desk'}).then(function(){
        HG.toast('Proposed FX rebalancing orders executed', 'ok');
        load(el);
      }).catch(function(e){ HG.toast(e.message, 'bad'); });
    });
  }

  function load(el){
    return HG.api('/api/fxrebal/list', {threshold: S.thresh}).then(function(d){
      S.data = d;
      render(el);
      if (S.sel) renderDetail(el, S.sel);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    HG.kpis(r(el, 'kpi'), [
      {label: 'Non-USD currencies', value: k.currencies},
      {label: 'Proposed sweeps', value: k.proposed, tone: k.proposed ? 'warn' : 'ok'},
      {label: 'Approved', value: k.approved, tone: k.approved ? 'info' : ''},
      {label: 'Executed', value: k.executed, tone: k.executed ? 'ok' : ''},
      {label: 'Open to hedge (USD)', value: B.money(k.gross_to_hedge_usd), tone: k.gross_to_hedge_usd > 0 ? 'warn' : 'ok'}
    ]);
    r(el, 'sub').textContent = B.d(d.date) + ' · threshold USD ' + B.money(d.threshold_usd);
    HG.table(r(el, 'list'), {
      rows: d.orders, key: 'ccy', selected: S.sel, empty: 'No non-USD exposures found.',
      onRow: function(o){ S.sel = o.ccy; render(el); renderDetail(el, o.ccy); },
      cols: [
        {k: 'ccy', label: 'Ccy'},
        {k: 'pair', label: 'Pair'},
        {label: 'Net residual (ccy)', fmt: function(o){ return '<span class="' + (o.net_ccy >= 0 ? 'pos' : 'neg') + '">' + B.money(o.net_ccy) + '</span>'; }},
        {label: 'Net residual (USD)', fmt: function(o){ return '<span class="' + (o.net_usd >= 0 ? 'pos' : 'neg') + '">' + B.money(o.net_usd) + '</span>'; }},
        {label: 'Proposed sweep', fmt: function(o){ return esc(o.side + ' ' + o.ccy + ' ' + B.money(o.amount_ccy)); }},
        {k: 'spot_rate', label: 'Spot', num: 5},
        {label: 'Status', fmt: function(o){ return B.badge(o.status); }}
      ]
    });
  }

  function renderDetail(el, ccy){
    var d = S.data; if (!d) return;
    var o = d.orders.find(function(x){ return x.ccy === ccy; });
    if (!o) return;
    r(el, 'dtitle').textContent = ccy + ' residual breakdown (' + o.order_id + ')';
    var box = r(el, 'det');
    var h = '<div class="bhead">' + B.badge(o.status) + ' <b>' + esc(o.side + ' ' + o.ccy + ' ' + B.money(o.amount_ccy)) + '</b> @ ' + o.spot_rate + ' (' + esc(o.pair) + ')</div>';
    h += HG.kv([
      ['MTM residual (' + ccy + ')', B.money(o.mtm_ccy)],
      ['Cash residual (' + ccy + ')', B.money(o.cash_ccy)],
      ['Net residual (USD)', B.money(o.net_usd)],
      ['Books / Trades', o.books + ' / ' + o.trades],
      ['Updated by', o.actor || '—']
    ]);
    h += '<div class="bact" style="margin:10px 0">' +
      (o.status === 'proposed' ? '<button class="btn" data-oa="approve">Approve</button> ' : '') +
      (o.status === 'proposed' || o.status === 'approved' ? '<button class="btn pri" data-oa="execute">Execute FX sweep</button> <button class="btn" data-oa="waive">Waive</button>' : '<button class="btn" data-oa="reset">Reopen</button>') +
      '</div><div class="bsec">Residuals by book</div><div data-x="bks"></div>';
    box.innerHTML = h;
    HG.table(box.querySelector('[data-x="bks"]'), {
      rows: (d.by_book && d.by_book[ccy]) || [], empty: 'No book positions.',
      cols: [
        {k: 'book', label: 'Book'}, {k: 'trades', label: 'Trades', num: 0},
        {k: 'mtm_ccy', label: 'MTM (' + ccy + ')', num: 2},
        {k: 'cash_ccy', label: 'Cash (' + ccy + ')', num: 2},
        {k: 'net_ccy', label: 'Net (' + ccy + ')', num: 2},
        {k: 'net_usd', label: 'Net (USD)', num: 2}
      ]
    });
    box.querySelectorAll('[data-oa]').forEach(function(b){
      b.addEventListener('click', function(){
        HG.post('/api/fxrebal/act', {order_id: o.order_id, action: b.dataset.oa, actor: S.actor || 'FX Desk'}).then(function(){
          HG.toast(o.order_id + ' updated', 'ok');
          load(el);
        }).catch(function(e){ HG.toast(e.message, 'bad'); });
      });
    });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['trade', 'amend', 'gl'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'Daily FX rebalancing', group: 'P&L and Finance', order: 18, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
})();
