/* Positions (stream F, front office and risk): positions of the trades visible at the clock by book, desk or currency and by
   instrument: bonds (face, clean price, market value), futures (contracts, settlement price, DV01), swaps and cross-currency
   swaps (notional, MTM), FX (net open position by currency), repo (cash lent or borrowed). MTM and day P&L in USD from
   blotter_values. Detail: the trades that make the position.
   API: GET /api/positions/list?group=&cls=&q=, GET /api/positions/detail?key=&group= */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  var S = {el: null, sel: null, data: null, seen: null, fresh: {}, timer: null, busy: false, again: false};
  var GLAB = {book: 'Book', desk: 'Desk', ccy: 'Currency'};

  function n0(v){ return v == null ? '' : HG.num(v, 0); }
  function sgn(v){ return '<span class="' + (v < 0 ? 'f-neg' : '') + '">' + n0(v) + '</span>'; }
  function px(r){
    if (r.price == null) return '';
    if (r.cls === 'Bonds') return HG.num(r.price, 4);
    if (r.cls === 'Futures') return HG.num(r.price, r.price > 1000 ? 2 : 5);
    return HG.num(r.price, 4) + '<span class="f-small">%</span>';
  }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar">' +
        '<label for="fp_grp">Group by</label><select id="fp_grp"><option value="book">Book</option><option value="desk">Desk</option><option value="ccy">Currency</option></select>' +
        '<label for="fp_cls">Product</label><select id="fp_cls"><option value="">All</option><option>Bonds</option><option>Futures</option><option>Swaps</option><option>FX</option><option>Repo</option></select>' +
        '<input id="fp_q" type="search" placeholder="Instrument, book, trade, counterparty" aria-label="Search">' +
        '<span class="sp"></span><span class="mut" id="fp_cnt"></span><button type="button" class="btn" id="fp_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="fp_kpi"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph"><span>Positions</span><span class="sp"></span><span class="mut" id="fp_asof"></span></div><div class="pb" id="fp_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Trades in the position</div><div class="pb" id="fp_det"><div class="mut">Select a position to see the trades that make it.</div></div></div></div>' +
      '</div>';
    el.querySelector('#fp_grp').addEventListener('change', function(){ S.sel = null; S.seen = null; detailEmpty(); load(); });
    el.querySelector('#fp_cls').addEventListener('change', load);
    var qt = null;
    el.querySelector('#fp_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#fp_ref').addEventListener('click', load);
  }
  function detailEmpty(){ S.el.querySelector('#fp_det').innerHTML = '<div class="mut">Select a position to see the trades that make it.</div>'; }

  function params(){
    var p = {group: S.el.querySelector('#fp_grp').value};
    var c = S.el.querySelector('#fp_cls').value; if (c) p.cls = c;
    var q = S.el.querySelector('#fp_q').value.trim(); if (q) p.q = q;
    return p;
  }

  function load(){
    if (!S.el) return;
    if (S.busy) { S.again = true; return; }
    S.busy = true;
    HG.api('/api/positions/list', params()).then(function(d){
      S.busy = false;
      var seen = {};
      d.groups.forEach(function(g){ g.rows.forEach(function(r){
        var sig = [r.qty, r.mtm_usd, r.dtd_usd, r.n].join('|'); seen[r.key] = sig;
        if (S.seen && S.seen[r.key] !== sig) S.fresh[r.key] = true;
      }); });
      S.seen = seen; S.data = d;
      kpis(d);
      S.el.querySelector('#fp_cnt').textContent = d.total.n + ' positions, ' + d.kpis.trades + ' trades';
      S.el.querySelector('#fp_asof').textContent = (d.asof ? 'valued at the ' + String(d.asof).slice(5, 7) + '/' + String(d.asof).slice(8, 10) + ' close, ' : '') + 'trades as of ' + HG.hm(d.now);
      table(d);
      if (S.sel) detail(S.sel, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
      if (S.again) { S.again = false; load(); }
    }).catch(function(e){ S.busy = false; S.el.querySelector('#fp_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(d){
    var k = d.kpis, fx = k.fx_net || {};
    var fxs = Object.keys(fx).sort().map(function(c){ return c + ' ' + HG.num(fx[c] / 1e6, 1) + 'm'; }).join(', ');
    HG.kpis(S.el.querySelector('#fp_kpi'), [
      {label: 'Trades visible', value: String(k.trades), tone: 'info', sub: k.today + ' booked today'},
      {label: 'Positions', value: String(k.positions)},
      {label: 'MTM, USD', value: HG.num(k.mtm_usd, 0), tone: k.mtm_usd < 0 ? 'bad' : 'ok'},
      {label: 'Day P&L, USD', value: HG.num(k.dtd_usd, 0), tone: k.dtd_usd < 0 ? 'bad' : 'ok'},
      {label: 'DV01, USD per bp', value: HG.num(k.dv01, 0), sub: 'rates, bonds, futures, repo'},
      {label: 'Bonds market value, USD', value: HG.num(k.bonds_mv_usd, 0)},
      {label: 'FX net open', value: fxs ? Object.keys(fx).length + ' currencies' : 'none', sub: fxs},
      {label: 'Repo net cash lent, USD', value: HG.num(k.repo_net, 0)}
    ]);
  }

  function table(d){
    var grp = d.group, showBooks = grp !== 'book';
    var cols = ['Product', 'Instrument', 'Ccy'].concat(showBooks ? ['Books'] : []).concat(['Position', 'Unit', 'Price', 'Market value', 'DV01, USD', 'MTM, USD', 'Day P&L, USD', 'Trades']);
    var right = {Position: 1, Price: 1, 'Market value': 1, 'DV01, USD': 1, 'MTM, USD': 1, 'Day P&L, USD': 1, Trades: 1};
    var h = '<div class="hgtw"><table class="hgt"><thead><tr>' + cols.map(function(c){ return '<th class="' + (right[c] ? 'r' : 'l') + '">' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>';
    if (!d.groups.length) h += '<tr><td class="l mut" colspan="' + cols.length + '">No position for this selection.</td></tr>';
    var idx = [];
    d.groups.forEach(function(g){
      h += '<tr class="f-grp"><td class="l" colspan="' + (showBooks ? 8 : 7) + '">' + esc(GLAB[grp]) + ': ' + esc(g.key) + ' <span class="mut">' + g.rows.length + ' positions, ' + g.n + ' trade lines</span></td>' +
        '<td class="r">' + sgn(g.dv01) + '</td><td class="r">' + sgn(g.mtm_usd) + '</td><td class="r">' + sgn(g.dtd_usd) + '</td><td></td></tr>';
      g.rows.forEach(function(r){
        idx.push(r);
        var cl = ['lk'];
        if (r.key === S.sel) cl.push('sel');
        if (S.fresh[r.key]) cl.push('fresh');
        h += '<tr class="' + cl.join(' ') + '" data-i="' + (idx.length - 1) + '">' +
          '<td class="l"><span class="f-cls">' + esc(r.cls) + '</span></td>' +
          '<td class="l" title="' + esc(r.instrument) + '">' + esc(r.instrument) + '</td><td class="l">' + esc(r.ccy) + '</td>' +
          (showBooks ? '<td class="l" title="' + esc(r.books.join(', ')) + '">' + esc(r.books.length > 1 ? r.books.length + ' books' : r.books[0]) + '</td>' : '') +
          '<td class="r">' + sgn(r.qty) + '</td><td class="l mut">' + esc(r.unit) + '</td>' +
          '<td class="r" title="' + esc(r.price_label || '') + '">' + px(r) + '</td>' +
          '<td class="r">' + (r.mv_ccy != null && r.cls === 'Bonds' ? sgn(r.mv_ccy) : '') + '</td>' +
          '<td class="r' + (r.estimated ? ' f-est' : '') + '"' + (r.estimated ? ' title="includes an estimate for a trade with no risk row yet"' : '') + '>' + (r.cls === 'FX' ? '' : sgn(r.dv01)) + '</td>' +
          '<td class="r">' + sgn(r.mtm_usd) + '</td><td class="r">' + sgn(r.dtd_usd) + '</td><td class="r">' + r.n + '</td></tr>';
      });
    });
    h += '</tbody>';
    if (d.groups.length) h += '<tfoot><tr><td class="l" colspan="' + (showBooks ? 8 : 7) + '">Total</td><td class="r">' + sgn(d.total.dv01) + '</td><td class="r">' + sgn(d.total.mtm_usd) +
      '</td><td class="r">' + sgn(d.total.dtd_usd) + '</td><td></td></tr></tfoot>';
    h += '</table></div><div class="f-note">Signs: bonds and futures bought +, swaps receive fixed (cross-currency: receive the USD leg) +, repo cash lent +. ' +
      'FX: net open position by currency (mark-to-market plus settled cash not yet swept, in the currency); MTM is the currency\'s share of the FX MTM and the day P&L sits on the non-USD currency. ' +
      'Futures are margined daily, so their MTM is zero and the P&L is in the variation margin. Market value in the position currency.</div>';
    var box = S.el.querySelector('#fp_tbl');
    box.innerHTML = h;
    box.querySelector('tbody').addEventListener('click', function(e){
      var tr = e.target.closest('tr[data-i]'); if (!tr || e.target.closest('a,button')) return;
      var r = idx[+tr.dataset.i]; S.sel = r.key;
      box.querySelectorAll('tr.sel').forEach(function(x){ x.classList.remove('sel'); }); tr.classList.add('sel');
      detail(r.key);
    });
  }

  function detail(key, quiet){
    var box = S.el.querySelector('#fp_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/positions/detail', {key: key, group: S.el.querySelector('#fp_grp').value}).then(function(p){
      var h = '<div class="f-head">' + esc(p.instrument) + ' <span class="hgb info">' + esc(p.cls) + '</span></div>';
      h += HG.kv([
        [GLAB[S.el.querySelector('#fp_grp').value] || 'Group', esc(p.group)],
        ['Books', esc(p.books.join(', '))],
        ['Position', esc(p.ccy) + ' ' + HG.num(p.qty, 0) + ' <span class="mut">' + esc(p.unit) + '</span>'],
        p.price != null ? [p.price_label || 'Price', px(p)] : null,
        p.cls === 'Bonds' && p.mv_ccy != null ? ['Market value', esc(p.ccy) + ' ' + HG.num(p.mv_ccy, 0) + ' <span class="mut">USD ' + HG.num(p.mv_usd, 0) + '</span>'] : null,
        p.cls === 'FX' && p.mv_usd != null ? ['USD value of the position', HG.num(p.mv_usd, 0)] : null,
        p.cls !== 'FX' ? ['DV01, USD per bp', HG.num(p.dv01, 2) + (p.estimated ? ' <span class="mut">includes an estimate</span>' : '')] : null,
        ['MTM, USD', HG.num(p.mtm_usd, 2)], ['Day P&L, USD', HG.num(p.dtd_usd, 2)]
      ].filter(Boolean));
      h += '<div class="f-sub">' + p.trades.length + ' trade lines</div><div id="fp_dt" class="f-dt"></div>';
      box.innerHTML = h;
      HG.table(box.querySelector('#fp_dt'), {rows: p.trades, empty: 'No trade.', cols: [
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id) + (r.booked_today ? ' <span class="hgb info">today ' + esc(r.trade_time) + '</span>' : '') +
          '<br>' + esc(r.direction) + (r.price ? ' at ' + esc(r.price) : '') + '<br><span class="mut">' + esc(r.cpty) + ', ' + esc(r.book) + '</span>'; }},
        {k: 'qty', label: p.cls === 'FX' ? 'Amount' : 'Position', num: 0, fmt: function(r){ return (r.leg_ccy ? esc(r.leg_ccy) + ' ' : '') + sgn(r.qty); }},
        {k: 'mtm_usd', label: 'MTM, USD', num: 0, fmt: function(r){ return sgn(r.mtm_usd); }},
        {k: 'dtd_usd', label: 'Day P&L', num: 0, fmt: function(r){ return sgn(r.dtd_usd); }}
      ]});
    }).catch(function(e){
      if (quiet) { S.sel = null; detailEmpty(); return; }
      box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>';
    });
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function visible(){ return S.el && !S.el.closest('.scr').hidden; }

  HG.register({id: 'positions', title: 'Positions', group: 'Front office and risk', order: 30,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){
      if (!S.el) return;
      if (ev.kind === 'trade' || ev.kind === 'recalc' || ev.kind === 'amend' || ev.kind === 'md_override') { if (visible()) soon(); else S.stale = true; }
    },
    onClock: function(){ if (S.stale && visible()) { S.stale = false; soon(); } }
  });
})();
