/* Risk matrix (stream F, front office and risk): (a) key-rate DV01 heat map by book and tenor bucket with the desk DV01 limit
   and usage; (b) FX delta by currency and book in USD; (c) stress grid: full revaluation of the visible portfolio at the
   15 Dec close for parallel rate shifts and USD moves, P&L in USD by book (cached on the server).
   API: GET /api/riskmx/heat?ccy=, /api/riskmx/detail?book=&bucket=&ccy=, /api/riskmx/fx, /api/riskmx/stress[?compute=1] */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  var S = {el: null, ccy: '', sel: null, timer: null, busy: false, again: false, stressBusy: false, prevTot: null};

  function n0(v){ return v == null ? '' : HG.num(v, 0); }
  function sgn(v, dp){ return v == null ? '' : '<span class="' + (v < 0 ? 'f-neg' : '') + '">' + HG.num(v, dp == null ? 0 : dp) + '</span>'; }
  function pct(u){ return u == null ? '' : Math.round(u * 100) + '%'; }
  function shade(v, mx){
    if (!v || !mx) return '';
    var a = Math.round(8 + 62 * Math.min(1, Math.abs(v) / mx));
    return 'background:color-mix(in srgb,' + (v > 0 ? 'var(--link)' : 'var(--acc)') + ' ' + a + '%,transparent)';
  }
  function bar(r){
    if (r.usage == null) return '';
    var w = Math.min(1.25, r.usage) / 1.25 * 100, wl = (r.warn_pct || 0.8) / 1.25 * 100;
    return '<span class="f-bar ' + esc(r.status || '') + '" title="warning at ' + pct(r.warn_pct) + ', limit at 100%"><i style="width:' + w.toFixed(1) + '%"></i><b style="left:' +
      wl.toFixed(1) + '%"></b><b style="left:80%"></b></span>' + pct(r.usage);
  }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar"><label>Curve currency</label><span class="f-chips" id="fr_ccy"></span>' +
        '<span class="sp"></span><span class="mut" id="fr_now"></span><button type="button" class="btn" id="fr_ref">Refresh</button></div>' +
      '<div class="hgbody"><div id="fr_kpi"></div>' +
        '<div class="hgsplit" style="flex:none;height:450px"><div class="panel"><div class="ph"><span>DV01 by book and tenor, USD per bp</span><span class="sp"></span><span class="mut" id="fr_hn"></span></div><div class="pb" id="fr_heat"></div></div>' +
          '<div class="panel"><div class="ph">Book detail</div><div class="pb" id="fr_det"><div class="mut">Select a book or a cell to see its trades.</div></div></div></div>' +
        '<div class="f-g2"><div class="panel"><div class="ph">FX delta, net exposure in USD</div><div class="pb" id="fr_fx"></div></div>' +
          '<div class="panel"><div class="ph"><span>Stress grid, P&L in USD</span><span class="sp"></span><button type="button" class="btn" id="fr_run">Recompute</button></div><div class="pb" id="fr_st"></div></div></div>' +
      '</div>';
    el.querySelector('#fr_ref').addEventListener('click', load);
    el.querySelector('#fr_run').addEventListener('click', function(){ stress(true); });
    el.querySelector('#fr_ccy').addEventListener('click', function(e){
      var b = e.target.closest('button[data-c]'); if (!b) return;
      S.ccy = b.dataset.c; load(); if (S.sel) detail(S.sel.book, S.sel.bucket);
    });
  }

  function load(){
    if (!S.el) return;
    if (S.busy) { S.again = true; return; }
    S.busy = true;
    Promise.all([HG.api('/api/riskmx/heat', S.ccy ? {ccy: S.ccy} : null), HG.api('/api/riskmx/fx')]).then(function(r){
      S.busy = false;
      heat(r[0]); fx(r[1]);
      if (S.sel) detail(S.sel.book, S.sel.bucket, true);
      stress(false);
      if (S.again) { S.again = false; load(); }
    }).catch(function(e){ S.busy = false; S.el.querySelector('#fr_heat').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function heat(d){
    var cc = ['', ].concat(d.ccys);
    S.el.querySelector('#fr_ccy').innerHTML = cc.map(function(c){ return '<button type="button" class="f-chip' + (c === S.ccy ? ' on' : '') + '" data-c="' + esc(c) + '">' + (c || 'All') + '</button>'; }).join('');
    S.el.querySelector('#fr_now').textContent = 'risk at the 12/15 close, trades as of ' + HG.hm(d.now);
    S.el.querySelector('#fr_hn').textContent = (S.ccy ? S.ccy + ' curves' : 'all curves');
    var big = d.rows.reduce(function(a, r){ return (r.usage || 0) > (a.usage || 0) ? r : a; }, {usage: 0});
    HG.kpis(S.el.querySelector('#fr_kpi'), [
      {label: 'DV01, USD per bp' + (S.ccy ? ', ' + S.ccy : ''), value: HG.num(d.total, 0), tone: 'info', sub: 'sum of the key-rate buckets'},
      {label: 'Largest bucket', value: (function(){ var k = d.buckets.reduce(function(a, b){ return Math.abs(d.cols[b]) > Math.abs(d.cols[a]) ? b : a; }, d.buckets[0]); return k + ' ' + HG.num(d.cols[k], 0); })()},
      {label: 'Highest limit usage', value: pct(big.usage), sub: big.book || '', tone: big.status === 'breach' ? 'bad' : big.status === 'warning' ? 'warn' : 'ok'},
      {label: 'Books over limit', value: String(d.breaches), tone: d.breaches ? 'bad' : 'ok', sub: d.warnings + ' at warning level'}
    ]);
    HG.count('riskmx', d.breaches || d.warnings, d.breaches ? 'bad' : (d.warnings ? 'warn' : 'ok'));
    var h = '<div class="hgtw"><table class="hgt f-heat"><thead><tr><th class="l">Book</th>' + d.buckets.map(function(b){ return '<th class="r">' + esc(b) + '</th>'; }).join('') +
      '<th class="r f-sep">Total</th><th class="r f-sep">All ccys</th><th class="r">Limit</th><th class="l">Usage</th></tr></thead><tbody>';
    d.rows.forEach(function(r){
      h += '<tr><td class="l f-book" data-b="' + esc(r.book) + '" title="' + r.trades + ' trades with DV01">' + esc(r.book) + '</td>' + d.buckets.map(function(b){
        var v = r.buckets[b], sel = S.sel && S.sel.book === r.book && S.sel.bucket === b;
        return '<td class="f-hc' + (sel ? ' f-sel' : '') + '" data-b="' + esc(r.book) + '" data-k="' + b + '" style="' + shade(v, d.max_abs) + '">' + (Math.abs(v) < 0.5 ? '<span class="mut">0</span>' : sgn(v)) + '</td>'; }).join('') +
        '<td class="r f-sep"><b>' + sgn(r.total) + '</b></td><td class="r f-sep' + (r.estimated ? ' f-est' : '') + '" title="all currencies, as the limit check counts it">' + sgn(r.dv01_all) + '</td>' +
        '<td class="r">' + n0(r.limit) + '</td><td class="l">' + bar(r) + '</td></tr>';
    });
    h += '</tbody><tfoot><tr><td class="l">Total</td>' + d.buckets.map(function(b){ return '<td class="r">' + sgn(d.cols[b]) + '</td>'; }).join('') +
      '<td class="r f-sep">' + sgn(d.total) + '</td><td class="f-sep"></td><td></td><td></td></tr></tfoot></table></div>';
    var steps = [12, 28, 45, 70];
    h += '<div class="f-legend"><span>Long duration, gains if rates fall<span class="sw">' + steps.map(function(a){ return '<i style="background:color-mix(in srgb,var(--link) ' + a + '%,transparent)"></i>'; }).join('') + '</span></span>' +
      '<span>Short duration, gains if rates rise<span class="sw">' + steps.map(function(a){ return '<i style="background:color-mix(in srgb,var(--acc) ' + a + '%,transparent)"></i>'; }).join('') + '</span></span>' +
      '<span>Shade by size against the largest cell (' + n0(d.max_abs) + '). DV01: value change for a 1 bp fall in rates. Limit and usage: desk DV01 limit, all currencies.</span></div>';
    var box = S.el.querySelector('#fr_heat');
    box.innerHTML = h;
    box.querySelector('tbody').addEventListener('click', function(e){
      var c = e.target.closest('td[data-b]'); if (!c || e.target.closest('a')) return;
      S.sel = {book: c.dataset.b, bucket: c.dataset.k || null};
      box.querySelectorAll('td.f-sel').forEach(function(x){ x.classList.remove('f-sel'); });
      if (c.dataset.k) c.classList.add('f-sel');
      detail(S.sel.book, S.sel.bucket);
    });
  }

  function detail(book, bucket, quiet){
    var box = S.el.querySelector('#fr_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    var p = {book: book}; if (bucket) p.bucket = bucket; if (S.ccy) p.ccy = S.ccy;
    HG.api('/api/riskmx/detail', p).then(function(d){
      var L = d.limit || {};
      var h = '<div class="f-head">' + esc(book) + (bucket ? ' <span class="hgb info">' + esc(bucket) + '</span>' : '') + (S.ccy ? ' <span class="hgb mut">' + esc(S.ccy) + ' curves</span>' : '') + '</div>';
      h += HG.kv([['DV01, all currencies', HG.num(L.dv01, 0)], ['Limit', HG.num(L.limit, 0) + ' <span class="mut">' + esc(L.source || '') + '</span>'], ['Usage', bar(L)],
                  ['Since 07:00', sgn(L.change, 0)], L.estimated ? ['Estimated', L.estimated + ' trade(s) without a risk row'] : null].filter(Boolean));
      h += '<div class="f-sub">' + d.trades.length + ' trades' + (bucket ? ' with DV01 in ' + esc(bucket) : '') + '</div><div id="fr_dt" class="f-dt"></div>';
      box.innerHTML = h;
      HG.table(box.querySelector('#fr_dt'), {rows: d.trades, empty: 'No trade with DV01 here.', cols: [
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id) + (r.booked_today ? ' <span class="hgb info">today ' + esc(r.trade_time) + '</span>' : '') +
          '<br>' + esc(r.instrument || r.product) + ', ' + esc(r.direction) + '<br><span class="mut">' + esc(r.cpty) + '</span>'; }},
        {k: 'cell', label: bucket ? bucket + ' DV01' : 'DV01', num: 0, fmt: function(r){ return sgn(r.cell); }},
        {k: 'total', label: 'Trade DV01', num: 0, fmt: function(r){ return sgn(r.total) + '<br><span class="mut">' + esc(r.ccys.join(', ')) + '</span>'; }}
      ]});
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function fx(d){
    var box = S.el.querySelector('#fr_fx');
    var h = '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">Book</th>' + d.ccys.map(function(c){ return '<th class="r">' + esc(c) + '</th>'; }).join('') +
      '<th class="r">Net, USD</th></tr></thead><tbody>';
    if (!d.rows.length) h += '<tr><td class="l mut" colspan="' + (d.ccys.length + 2) + '">No FX exposure.</td></tr>';
    d.rows.forEach(function(r){ h += '<tr><td class="l">' + esc(r.book) + '</td>' + d.ccys.map(function(c){ return '<td class="r" title="' + esc(c) + ' ' + n0(r.amt[c]) + '">' + sgn(r.usd[c]) + '</td>'; }).join('') +
      '<td class="r"><b>' + sgn(r.total) + '</b></td></tr>'; });
    h += '</tbody><tfoot><tr><td class="l">Total, USD</td>' + d.ccys.map(function(c){ return '<td class="r">' + sgn(d.cols[c]) + '</td>'; }).join('') + '<td class="r">' + sgn(d.total) + '</td></tr>' +
      '<tr><td class="l">In the currency</td>' + d.ccys.map(function(c){ return '<td class="r">' + sgn(d.amounts[c]) + '</td>'; }).join('') + '<td></td></tr></tfoot></table></div>' +
      '<div class="f-note">Mark-to-market plus settled cash by currency, at the latest close of each visible trade (all products). A positive amount is long the currency against USD.</div>';
    box.innerHTML = h;
  }

  function stress(compute){
    if (!S.el || S.stressBusy) return;
    S.stressBusy = true;
    var box = S.el.querySelector('#fr_st'), btn = S.el.querySelector('#fr_run');
    btn.disabled = true;
    if (compute) box.insertAdjacentHTML('afterbegin', '<div class="mut" id="fr_busy">Revaluing the portfolio...</div>');
    /* the screen asks for the stress when it shows: the server computes only when the visible trades or the revaluation changed */
    HG.api('/api/riskmx/stress', {compute: 1}).then(function(d){
      S.stressBusy = false;
      btn.disabled = d.state === 'current';
      renderStress(d);
    }).catch(function(e){ S.stressBusy = false; btn.disabled = false; box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function renderStress(d){
    var box = S.el.querySelector('#fr_st');
    var sc = d.scenarios || [];
    var head = '<div class="f-run">' + (d.state === 'current' ? '<span class="hgb ok">current</span>' : d.state === 'stale' ? '<span class="hgb warn">stale</span>' : '<span class="hgb mut">not computed</span>') +
      (d.computed_at ? '<span class="mut">computed at ' + esc(HG.hm(d.computed_at)) + ' (simulated), ' + d.trades_valued + ' trades revalued in ' + HG.num(d.seconds, 2) + ' s; key: ' +
        d.key[0] + ' visible trades, revaluation run ' + d.key[1] + '</span>' : '') + '</div>';
    if (!d.rows) { box.innerHTML = head + '<div class="mut">Press Recompute to revalue the portfolio.</div>'; return; }
    var h = head + '<div class="hgtw' + (d.state === 'stale' ? ' f-stale' : '') + '"><table class="hgt"><thead><tr><th class="l">Book</th>' +
      sc.map(function(s){ return '<th class="r' + (s.kind === 'fx' && s.id === sc.filter(function(x){ return x.kind === 'fx'; })[0].id ? ' f-sep' : '') + '">' + esc(s.label) + '</th>'; }).join('') + '</tr></thead><tbody>';
    d.rows.forEach(function(r){ h += '<tr><td class="l" title="' + r.trades + ' trades">' + esc(r.book) + '</td>' + sc.map(function(s){ return '<td class="r">' + sgn(r.pnl[s.id]) + '</td>'; }).join('') + '</tr>'; });
    h += '</tbody><tfoot><tr><td class="l">Total</td>' + sc.map(function(s){ return '<td class="r">' + sgn(d.total[s.id]) + '</td>'; }).join('') + '</tr></tfoot></table></div>';
    h += '<div class="f-note">Full revaluation of the visible portfolio at the <b>15 Dec close</b> with the pricing engine, trade amendments and market data overrides in force included. ' +
      'Rates: parallel shift of every OIS curve (government bond curves are spreads over OIS and move with them). FX: USD 5% stronger (+) or weaker (-) against EUR, GBP and CAD at the same close. ' +
      'P&L = scenario value less base value, translated at the scenario spot.' + (d.not_in_engine && d.not_in_engine.length ? ' Not in the engine, left out: ' + esc(d.not_in_engine.join(', ')) + '.' : '') +
      (d.overrides && d.overrides.length ? ' Overrides applied: ' + esc(d.overrides.join(', ')) + '.' : '') + (d.state === 'stale' ? ' The trades or the revaluation changed since: press Recompute.' : '') + '</div>';
    box.innerHTML = h;
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function visible(){ return S.el && !S.el.closest('.scr').hidden; }
  var bt = null;
  function badgeOnly(){ HG.api('/api/riskmx/heat').then(function(d){ HG.count('riskmx', d.breaches || d.warnings, d.breaches ? 'bad' : (d.warnings ? 'warn' : 'ok')); }).catch(function(){}); }
  HG.on(null, function(ev){
    if (visible()) return;
    if (ev.kind === 'trade' || ev.kind === 'amend' || ev.kind === 'recalc' || ev.kind === 'limit_change') { clearTimeout(bt); bt = setTimeout(badgeOnly, 1200); }
  });
  setTimeout(badgeOnly, 1800);

  HG.register({id: 'riskmx', title: 'Risk Matrix', group: 'Front office and risk', order: 40,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){
      if (!S.el || !visible()) return;
      if (ev.kind === 'trade' || ev.kind === 'recalc' || ev.kind === 'amend' || ev.kind === 'md_override' || ev.kind === 'limit_change') soon();
    }
  });
})();
