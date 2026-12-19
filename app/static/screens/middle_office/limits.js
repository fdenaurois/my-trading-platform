/* Limits (stream C): DV01 by book against market risk limits, credit exposure by counterparty against credit limits.
   Usage moves as trades are booked during the day; the change since 07:00 is shown. */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {tab: 'market', st: '', sel: {}, data: {}};

  function build(el){
    el.innerHTML =
      '<div class="hgbar"><span class="ctabs"><button type="button" class="btn" data-tab="market">Market risk, DV01</button>' +
        '<button type="button" class="btn" data-tab="credit">Credit exposure</button></span>' +
        '<label>Status</label><select data-f="st">' + C.opt([['breach', 'Breach'], ['warning', 'Warning'], ['ok', 'Within limit']], '', 'All') + '</select>' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div><div class="ctop"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph ttl"></div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Detail</div><div class="pb det"><div class="mut">Select a row.</div></div></div></div></div>';
    el.querySelector('.ctabs').addEventListener('click', function(e){ var b = e.target.closest('[data-tab]'); if (!b) return; S.tab = b.dataset.tab;
      el.querySelector('.det').innerHTML = '<div class="mut">Select a row.</div>'; ctl.run(); });
    el.querySelector('[data-f=st]').addEventListener('change', function(e){ S.st = e.target.value; ctl.run(); });
  }

  function tone(s){ return s === 'breach' ? 'bad' : s === 'warning' ? 'warn' : 'ok'; }

  function load(el){
    el.querySelectorAll('[data-tab]').forEach(function(b){ b.classList.toggle('pri', b.dataset.tab === S.tab); });
    return Promise.all([HG.api('/api/limits/market'), HG.api('/api/limits/credit')]).then(function(r){
      S.data.market = r[0]; S.data.credit = r[1]; render(el); badge(r[0], r[1]);
    }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  function badge(m, c){
    var b = m.rows.concat(c.rows).filter(function(x){ return x.status === 'breach'; }).length,
        w = m.rows.concat(c.rows).filter(function(x){ return x.status === 'warning'; }).length;
    HG.count('limits', b || w || '', b ? 'bad' : w ? 'warn' : 'ok');
  }

  function chg(v, dp){ if (!v || Math.abs(v) < 0.005) return '<span class="mut">0</span>'; return '<span class="' + (v > 0 ? 'cup' : 'cdn') + '">' + (v > 0 ? '+' : '') + HG.num(v, dp == null ? 0 : dp).replace(/[()]/g, '') + '</span>'; }

  function render(el){
    var m = S.data.market, c = S.data.credit;
    var mb = m.rows.filter(function(x){ return x.status === 'breach'; }).length, mw = m.rows.filter(function(x){ return x.status === 'warning'; }).length;
    var cb = c.rows.filter(function(x){ return x.status === 'breach'; }).length, cw = c.rows.filter(function(x){ return x.status === 'warning'; }).length;
    var mx = m.rows.reduce(function(a, x){ return x.usage > a.usage ? x : a; }, {usage: 0, book: ''});
    var te = c.rows.reduce(function(a, x){ return a + x.exposure; }, 0), tb = c.rows.filter(function(x){ return x.tenor_breach.length; }).length;
    var ch = m.rows.reduce(function(a, x){ return a + Math.abs(x.change); }, 0);
    HG.kpis(el.querySelector('.kp'), [
      {label: 'DV01 breaches', value: mb, tone: mb ? 'bad' : 'ok'},
      {label: 'DV01 warnings', value: mw, tone: mw ? 'warn' : 'ok'},
      {label: 'Highest DV01 usage', value: C.pct(mx.usage), sub: mx.book, tone: tone(mx.status)},
      {label: 'DV01 moved since 07:00', value: HG.num(ch, 0), sub: 'USD per bp, all books', tone: 'info'},
      {label: 'Credit breaches', value: cb, tone: cb ? 'bad' : 'ok'},
      {label: 'Credit warnings', value: cw, tone: cw ? 'warn' : 'ok'},
      {label: 'Tenor over limit', value: tb, tone: tb ? 'bad' : 'ok'},
      {label: 'Credit exposure, USD', value: HG.num(te, 0), tone: 'info'}]);
    if (S.tab === 'market') market(el, m); else credit(el, c);
  }

  function market(el, m){
    var rows = S.st ? m.rows.filter(function(x){ return x.status === S.st; }) : m.rows;
    el.querySelector('.ttl').textContent = 'DV01 by book against limits (USD per bp)';
    el.querySelector('.ctop').innerHTML = '<div class="cnote mut">Limits from ' + (m.cfg ? 'the limits configuration (cfg_market_limits)' : 'stream C defaults (no cfg_market_limits table yet)') +
      '. Usage is the absolute DV01 over the limit; warning at the configured level (80% by default), breach above 100%. Trades booked today without a risk figure carry an estimate.</div>';
    el.querySelector('.cnt').textContent = rows.length + ' books';
    var fresh = C.fresh(S.fm = S.fm || {}, rows, 'key', function(r){ return Math.round(r.dv01) + '|' + r.status; });
    HG.table(el.querySelector('.lst'), {rows: rows, key: 'key', selected: S.sel.market, fresh: fresh, onRow: function(r){ S.sel.market = r.key; market(el, S.data.market); }, cols: [
      {k: 'book', label: 'Book'},
      {k: 'dv01', label: 'DV01', num: 0},
      {k: 'change', label: 'Since 07:00', fmt: function(r){ return chg(r.change); }},
      {k: 'limit', label: 'Limit', num: 0},
      {k: 'usage', label: 'Usage', fmt: function(r){ return C.bar(r.usage, r.warn_pct); }},
      {k: 'headroom', label: 'Headroom', num: 0},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status === 'ok' ? 'within limit' : r.status, tone(r.status)); }},
      {k: 'trades', label: 'Trades', fmt: function(r){ return r.trades + (r.estimated ? ' <span class="mut">(' + r.estimated + ' est.)</span>' : ''); }},
      {k: 'source', label: 'Limit source', fmt: function(r){ return '<span class="mut">' + esc(r.source) + '</span>'; }}]});
    if (S.sel.market) detail(el, 'market', S.sel.market);
  }

  function credit(el, c){
    var rows = S.st ? c.rows.filter(function(x){ return x.status === S.st || (S.st === 'breach' && x.tenor_breach.length); }) : c.rows;
    el.querySelector('.ttl').textContent = 'Credit exposure by counterparty (USD)';
    el.querySelector('.ctop').innerHTML = '<div class="cnote mut">Exposure = positive mark-to-market per trade (no netting, no collateral) plus an add-on on USD notional: ' +
      'rates swaps 0% up to 1 year, 0.5% to 5 years, 1.5% beyond; FX and cross-currency 1%, 5%, 7.5%; repo 2% of cash (secured, no MTM); bonds 1% of face until settlement; listed futures none. ' +
      'Limits from ' + (c.cfg ? 'the limits configuration (cfg_credit_limits)' : 'stream C defaults by counterparty type') + '; warning at 80%.</div>';
    el.querySelector('.cnt').textContent = rows.length + ' counterparties';
    var fresh = C.fresh(S.fc = S.fc || {}, rows, 'key', function(r){ return Math.round(r.exposure) + '|' + r.status; });
    HG.table(el.querySelector('.lst'), {rows: rows, key: 'key', selected: S.sel.credit, fresh: fresh, onRow: function(r){ S.sel.credit = r.key; credit(el, S.data.credit); }, cols: [
      {k: 'name', label: 'Counterparty', fmt: function(r){ return esc(r.name) + ' <span class="mut">' + esc(r.type || '') + '</span>'; }},
      {k: 'pos_mtm', label: 'Positive MTM', num: 0},
      {k: 'addon', label: 'Add-on', num: 0},
      {k: 'exposure', label: 'Exposure', num: 0},
      {k: 'change', label: 'Since 07:00', fmt: function(r){ return chg(r.change); }},
      {k: 'limit', label: 'Limit', num: 0},
      {k: 'usage', label: 'Usage', fmt: function(r){ return C.bar(r.usage, 0.8); }},
      {k: 'max_tenor', label: 'Longest, years', fmt: function(r){ return (r.tenor_breach.length ? '<span class="neg">' : '<span>') + (r.max_tenor || 0).toFixed(1) + '</span>' +
        (r.tenor_max != null ? ' <span class="mut">/ ' + r.tenor_max + '</span>' : ''); }},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status === 'ok' ? 'within limit' : r.status, tone(r.status)) + (r.tenor_breach.length ? ' ' + C.tag('tenor', 'bad') : ''); }}]});
    if (S.sel.credit) detail(el, 'credit', S.sel.credit);
  }

  function detail(el, kind, id){
    HG.api('/api/limits/detail', {kind: kind, id: id}).then(function(r){
      var h;
      if (kind === 'market') {
        h = '<div class="ctitle big">' + esc(r.book) + '</div>' +
          HG.kv([['DV01, USD per bp', HG.num(r.dv01, 2)], ['At 07:00', HG.num(r.dv01_sod, 2)], ['Limit', HG.num(r.limit, 0)], ['Warning level', C.pct(r.warn_pct)],
                 ['Usage', C.bar(r.usage, r.warn_pct)], ['Status', C.tag(r.status === 'ok' ? 'within limit' : r.status, tone(r.status))], ['Limit source', esc(r.source)]]) +
          '<div class="csub">Key-rate DV01</div>' + (r.buckets.length ? '<div class="cbk">' + r.buckets.map(function(b){
            return '<div><span class="mut">' + esc(b.bucket) + '</span><b class="' + (b.dv01 < 0 ? 'neg' : '') + '">' + HG.num(b.dv01, 0) + '</b></div>'; }).join('') + '</div>' : '<div class="mut">No key-rate split.</div>') +
          '<div class="csub">Trades</div><div class="hgtw"><table class="hgt"><thead><tr><th class="l">Trade</th><th class="l">Product</th><th class="l">Counterparty</th><th class="l">Maturity</th><th class="r">DV01</th></tr></thead><tbody>' +
          r.trade_rows.map(function(t){ return '<tr><td class="l">' + HG.link('trade', t.trade_id) + (t.booked_today ? ' ' + C.tag('today', 'info') : '') + '</td><td class="l">' + esc(t.product) +
            '</td><td class="l">' + esc(t.cpty) + '</td><td class="l">' + esc(C.ds(t.maturity)) + '</td><td class="r">' + HG.num(t.dv01, 0) + (t.estimated ? ' <span class="mut">est.</span>' : '') + '</td></tr>'; }).join('') +
          '</tbody></table></div>';
      } else {
        h = '<div class="ctitle big">' + esc(r.name) + '</div>' +
          HG.kv([['Type', esc(r.type || '')], ['CSA', esc(r.csa || '')], ['Positive MTM', HG.num(r.pos_mtm, 2)], ['Add-on', HG.num(r.addon, 2)], ['Exposure', HG.num(r.exposure, 2)],
                 ['At 07:00', HG.num(r.exposure_sod, 2)], ['Limit', HG.num(r.limit, 0)], ['Usage', C.bar(r.usage, 0.8)],
                 ['Maximum tenor', r.tenor_max == null ? '' : r.tenor_max + ' years'], ['Tenor over limit', C.trades(r.tenor_breach)], ['Limit source', esc(r.source)]]) +
          '<div class="csub">Trades</div><div class="hgtw"><table class="hgt"><thead><tr><th class="l">Trade</th><th class="l">Product</th><th class="r">MTM</th><th class="r">Add-on</th><th class="r">Exposure</th><th class="l">Basis</th></tr></thead><tbody>' +
          r.trade_rows.map(function(t){ return '<tr><td class="l">' + HG.link('trade', t.trade_id) + '</td><td class="l">' + esc(t.product) + '</td><td class="r">' + HG.num(t.mtm_usd, 0) +
            '</td><td class="r">' + HG.num(t.addon, 0) + '</td><td class="r">' + HG.num(t.exposure, 0) + '</td><td class="l mut">' + esc(t.note) + (t.factor ? ', ' + C.pct(t.factor, 1) : '') + '</td></tr>'; }).join('') +
          '</tbody></table></div>';
      }
      el.querySelector('.det').innerHTML = h;
    }).catch(function(e){ C.err(el.querySelector('.det'), e); });
  }

  var ctl = C.live({build: build, load: load, every: 6000,
    relevant: function(ev){ return ['trade', 'amend', 'limit_change'].indexOf(ev.kind) >= 0; }});
  HG.register({id: 'limits', title: 'Limits', group: 'Middle office', order: 20,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ Promise.all([HG.api('/api/limits/market'), HG.api('/api/limits/credit')]).then(function(r){ badge(r[0], r[1]); }).catch(function(){}); });
})();
