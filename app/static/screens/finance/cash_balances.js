/* Cash balances analysis (Finance): past cash flows grouped by book, product, trade, currency, counterparty,
   flow kind or date range, with drill-down to individual cash flows and trade screens.
   API: /api/cashbal/summary, /api/cashbal/drill. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'cashbal';
  var DIMS = [
    ['book', 'Book'], ['ccy', 'Currency'], ['product', 'Product'], ['family', 'Product family'],
    ['trade_id', 'Trade'], ['cpty_name', 'Counterparty'], ['desk', 'Desk'],
    ['kind', 'Flow kind'], ['month', 'Month'], ['pay_date', 'Pay date']
  ];
  var S = {data: null, drill: null, g1: 'book', g2: '', range: 'all', from: '', to: '',
           book: '', product: '', ccy: '', kind: '', sel: null};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function dimLabel(k){ var f = DIMS.find(function(x){ return x[0] === k; }); return f ? f[1] : k; }

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>Group by <select data-f="g1"></select></label>' +
        '<label>Then by <select data-f="g2"></select></label>' +
        '<label>Range <select data-f="range">' +
          '<option value="all">All past flows</option>' +
          '<option value="mtd">Month to date (Dec)</option>' +
          '<option value="30d">Last 30 days</option>' +
          '<option value="90d">Last 90 days</option>' +
          '<option value="custom">Custom dates</option>' +
        '</select></label>' +
        '<label>From <input type="date" data-f="from"></label>' +
        '<label>To <input type="date" data-f="to"></label>' +
      '</div>' +
      '<div class="hgbar" style="border-top:0;padding-top:0">' +
        '<label>Book <select data-f="book"></select></label>' +
        '<label>Product <select data-f="product"></select></label>' +
        '<label>Currency <select data-f="ccy"></select></label>' +
        '<label>Kind <select data-f="kind"></select></label>' +
        '<span class="sp"></span>' +
        '<button type="button" class="btn" data-a="reset">Reset filters</button>' +
      '</div>' +
      '<div class="hgbody">' +
        '<div data-r="kpi"></div>' +
        '<div class="panel" style="margin-bottom:12px">' +
          '<div class="ph">Cash balances by currency (settled / past cash flows)<span class="sp"></span><span class="bsub" data-r="csub"></span></div>' +
          '<div class="pb" data-r="ccy"></div>' +
        '</div>' +
        '<div class="hgsplit">' +
          '<div class="panel">' +
            '<div class="ph"><span data-r="gtitle">Past cash flows</span><span class="sp"></span><span class="bsub" data-r="gsub"></span></div>' +
            '<div class="pb" data-r="grp"></div>' +
          '</div>' +
          '<div class="panel">' +
            '<div class="ph"><span data-r="dtitle">Cash flow drill-down</span><span class="sp"></span><span class="bsub" data-r="dsub"></span></div>' +
            '<div class="pb" data-r="drill"><div class="mut">Select a group or currency row to drill down into underlying past cash flows.</div></div>' +
          '</div>' +
        '</div>' +
      '</div>';

    el.querySelector('[data-f="g1"]').innerHTML = B.opt(DIMS, S.g1);
    el.querySelector('[data-f="g2"]').innerHTML = B.opt([['', 'None']].concat(DIMS), S.g2);

    el.querySelector('[data-f="g1"]').addEventListener('change', function(){ S.g1 = this.value; S.sel = null; load(el); });
    el.querySelector('[data-f="g2"]').addEventListener('change', function(){ S.g2 = this.value; S.sel = null; load(el); });
    el.querySelector('[data-f="range"]').addEventListener('change', function(){
      S.range = this.value;
      var asof = (S.data && S.data.asof) || '2026-12-15';
      if (S.range === 'all') { S.from = ''; S.to = asof; }
      else if (S.range === 'mtd') { S.from = asof.slice(0, 8) + '01'; S.to = asof; }
      else if (S.range === '30d') { S.from = shiftDate(asof, -30); S.to = asof; }
      else if (S.range === '90d') { S.from = shiftDate(asof, -90); S.to = asof; }
      el.querySelector('[data-f="from"]').value = S.from;
      el.querySelector('[data-f="to"]').value = S.to;
      S.sel = null;
      load(el);
    });
    el.querySelector('[data-f="from"]').addEventListener('change', function(){ S.from = this.value; S.range = 'custom'; el.querySelector('[data-f="range"]').value = 'custom'; S.sel = null; load(el); });
    el.querySelector('[data-f="to"]').addEventListener('change', function(){ S.to = this.value; S.range = 'custom'; el.querySelector('[data-f="range"]').value = 'custom'; S.sel = null; load(el); });
    ['book', 'product', 'ccy', 'kind'].forEach(function(k){
      el.querySelector('[data-f="' + k + '"]').addEventListener('change', function(){ S[k] = this.value; S.sel = null; load(el); });
    });
    el.querySelector('[data-a="reset"]').addEventListener('click', function(){
      S.g1 = 'book'; S.g2 = ''; S.range = 'all'; S.from = ''; S.to = '';
      S.book = ''; S.product = ''; S.ccy = ''; S.kind = ''; S.sel = null;
      el.querySelector('[data-f="g1"]').value = S.g1;
      el.querySelector('[data-f="g2"]').value = S.g2;
      el.querySelector('[data-f="range"]').value = S.range;
      el.querySelector('[data-f="from"]').value = '';
      el.querySelector('[data-f="to"]').value = '';
      load(el);
    });
  }

  function shiftDate(iso, days){
    var d = new Date(iso + 'T12:00:00Z');
    d.setUTCDate(d.getUTCDate() + days);
    return d.toISOString().slice(0, 10);
  }

  function baseParams(){
    var p = {group_by: S.g1};
    if (S.g2) p.group_by2 = S.g2;
    if (S.from) p.from_date = S.from;
    if (S.to) p.to_date = S.to;
    if (S.book) p.book = S.book;
    if (S.product) p.product = S.product;
    if (S.ccy) p.ccy = S.ccy;
    if (S.kind) p.kind = S.kind;
    return p;
  }

  function load(el){
    return HG.api('/api/cashbal/summary', baseParams()).then(function(d){
      S.data = d;
      if (!S.to && d.to_date) { S.to = d.to_date; el.querySelector('[data-f="to"]').value = d.to_date; }
      render(el);
      if (S.sel) loadDrill(el, S.sel);
      else loadDrill(el, {});
    }).catch(function(e){ B.err(r(el, 'grp'), e); });
  }

  function signed(v){
    if (v == null) return '&mdash;';
    return '<span class="' + (v > 0 ? 'pos' : v < 0 ? 'neg' : '') + '">' + (v > 0 ? '+' : '') + B.money(v) + '</span>';
  }

  function render(el){
    var d = S.data; if (!d) return;
    var f = d.facets || {};
    el.querySelector('[data-f="book"]').innerHTML = B.opt([['', 'All books']].concat((f.books || []).map(function(x){ return [x, x]; })), S.book);
    el.querySelector('[data-f="product"]').innerHTML = B.opt([['', 'All products']].concat((f.products || []).map(function(x){ return [x, x]; })), S.product);
    el.querySelector('[data-f="ccy"]').innerHTML = B.opt([['', 'All currencies']].concat((f.ccys || []).map(function(x){ return [x, x]; })), S.ccy);
    el.querySelector('[data-f="kind"]').innerHTML = B.opt([['', 'All kinds']].concat((f.kinds || []).map(function(x){ return [x, x]; })), S.kind);

    var k = d.kpis;
    HG.kpis(r(el, 'kpi'), [
      {label: 'Net cash balance (USD)', value: (k.net_usd >= 0 ? '+' : '') + B.money(k.net_usd), tone: k.net_usd >= 0 ? 'ok' : 'warn'},
      {label: 'Total inflows (USD)', value: '+' + B.money(k.inflows_usd), tone: 'ok'},
      {label: 'Total outflows (USD)', value: B.money(k.outflows_usd), tone: 'warn'},
      {label: 'Past cash flows', value: k.flows},
      {label: 'Trades', value: k.trades},
      {label: 'Currencies', value: k.ccys}
    ]);

    r(el, 'csub').textContent = (d.from_date ? B.d(d.from_date) : B.d(f.min_date)) + ' → ' + B.d(d.to_date) + ' · click a currency to drill down';
    HG.table(r(el, 'ccy'), {rows: d.by_ccy, empty: 'No past cash flows for this selection.',
      onRow: function(c){ S.sel = {ccy_only: c.ccy}; render(el); loadDrill(el, S.sel); },
      cols: [
        {k: 'ccy', label: 'Currency'},
        {label: 'Inflows (ccy)', fmt: function(c){ return '<span class="pos">+' + B.money(c.inflows) + '</span>'; }},
        {label: 'Outflows (ccy)', fmt: function(c){ return '<span class="neg">' + B.money(c.outflows) + '</span>'; }},
        {label: 'Net balance (ccy)', fmt: function(c){ return signed(c.net); }},
        {k: 'fx_rate', label: 'FX → USD', num: 4},
        {label: 'Net balance (USD)', fmt: function(c){ return signed(c.net_usd); }},
        {k: 'flows', label: 'Flows', num: 0},
        {k: 'trades', label: 'Trades', num: 0}
      ]});

    r(el, 'gtitle').textContent = 'Grouped by ' + dimLabel(d.group_by) + (d.group_by2 ? ' → ' + dimLabel(d.group_by2) : '');
    r(el, 'gsub').textContent = d.groups.length + ' groups · click to drill down';
    var cols = [{label: dimLabel(d.group_by), fmt: function(g){
      return d.group_by === 'trade_id' ? HG.link('trade', g.key1) : esc(g.key1 || '(none)');
    }}];
    if (d.group_by2) cols.push({label: dimLabel(d.group_by2), fmt: function(g){
      return d.group_by2 === 'trade_id' ? HG.link('trade', g.key2) : esc(g.key2 || '(none)');
    }});
    cols.push(
      {k: 'flows', label: 'Flows', num: 0},
      {k: 'trades', label: 'Trades', num: 0},
      {label: 'Inflows, USD', fmt: function(g){ return '<span class="pos">+' + B.money(g.inflows_usd) + '</span>'; }},
      {label: 'Outflows, USD', fmt: function(g){ return '<span class="neg">' + B.money(g.outflows_usd) + '</span>'; }},
      {label: 'Net, USD', fmt: function(g){ return signed(g.net_usd); }}
    );
    var selKey = S.sel && !S.sel.ccy_only ? (S.sel.key1 + '|' + (S.sel.key2 || '')) : null;
    HG.table(r(el, 'grp'), {
      rows: d.groups.map(function(g){ return Object.assign({_k: g.key1 + '|' + (g.key2 || '')}, g); }),
      key: '_k', selected: selKey, empty: 'No past cash flows match these filters.',
      onRow: function(g){ S.sel = {key1: g.key1, key2: g.key2}; render(el); loadDrill(el, S.sel); },
      cols: cols
    });
  }

  function loadDrill(el, sel){
    var p = baseParams();
    var title = 'All matching past cash flows';
    if (sel && sel.ccy_only) {
      p.ccy = sel.ccy_only;
      delete p.group_by; delete p.group_by2;
      title = 'Cash flows · ' + sel.ccy_only;
    } else if (sel && sel.key1 != null) {
      p.key1 = sel.key1;
      if (S.g2) p.key2 = sel.key2;
      title = dimLabel(S.g1) + ': ' + sel.key1 + (S.g2 ? ' · ' + dimLabel(S.g2) + ': ' + sel.key2 : '');
    }
    r(el, 'dtitle').textContent = title;
    r(el, 'drill').innerHTML = '<div class="mut">Loading cash flows...</div>';
    HG.api('/api/cashbal/drill', p).then(function(x){
      S.drill = x;
      r(el, 'dsub').textContent = x.count + ' flows · Net USD ' + (x.net_usd >= 0 ? '+' : '') + B.money(x.net_usd);
      HG.table(r(el, 'drill'), {rows: x.rows, empty: 'No past cash flows in this slice.', cols: [
        {label: 'Pay date', fmt: function(f){ return esc(B.d(f.pay_date)); }},
        {label: 'Trade', fmt: function(f){ return HG.link('trade', f.trade_id); }},
        {k: 'book', label: 'Book'},
        {k: 'product', label: 'Product'},
        {k: 'cpty_name', label: 'Counterparty'},
        {k: 'kind', label: 'Kind'},
        {k: 'ccy', label: 'Ccy'},
        {label: 'Amount', fmt: function(f){ return signed(f.amount); }},
        {label: 'Amount, USD', fmt: function(f){ return signed(f.amount_usd); }},
        {label: 'State', fmt: function(f){ return B.badge(f.state_at_obs || 'settled'); }}
      ]});
    }).catch(function(e){ B.err(r(el, 'drill'), e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['trade', 'amend', 'settle', 'gl'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'Cash balances analysis', group: 'Finance', order: 15, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
})();
