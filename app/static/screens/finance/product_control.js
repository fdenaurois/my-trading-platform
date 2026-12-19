/* Product control (stream C): P&L explain by book and day, day-one P&L review with sign-off, independent price check. */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {tab: 'explain', date: '', ipvDate: '', book: '', sel: {}, data: {}};

  function build(el){
    el.innerHTML =
      '<div class="hgbar"><span class="ctabs">' +
        '<button type="button" class="btn" data-tab="explain">P&amp;L explain</button>' +
        '<button type="button" class="btn" data-tab="dayone">Day-one P&amp;L</button>' +
        '<button type="button" class="btn" data-tab="ipv">Price verification</button></span>' +
        '<span class="cf-explain"><label>Day</label><select data-f="date"></select><label>Book</label><select data-f="book"></select></span>' +
        '<span class="cf-ipv"><label>Close</label><select data-f="ipvDate"></select></span>' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div><div class="ctop"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph ttl">Books</div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Detail</div><div class="pb det"><div class="mut">Select a row.</div></div></div></div></div>';
    el.querySelector('.ctabs').addEventListener('click', function(e){
      var b = e.target.closest('[data-tab]'); if (!b) return; S.tab = b.dataset.tab; el.querySelector('.det').innerHTML = '<div class="mut">Select a row.</div>'; ctl.run(); });
    el.querySelector('.hgbar').addEventListener('change', function(e){ var f = e.target.dataset.f; if (f) { S[f] = e.target.value; ctl.run(); } });
  }

  function tabs(el){
    el.querySelectorAll('[data-tab]').forEach(function(b){ b.classList.toggle('pri', b.dataset.tab === S.tab); });
    el.querySelector('.cf-explain').style.display = S.tab === 'explain' ? '' : 'none';
    el.querySelector('.cf-ipv').style.display = S.tab === 'ipv' ? '' : 'none';
  }

  function load(el){
    tabs(el);
    if (S.tab === 'explain') {
      var p = {}; if (S.date) p.date = S.date; if (S.book) p.book = S.book;
      return HG.api('/api/pc/explain', p).then(function(d){ S.data.explain = d; explain(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
    }
    if (S.tab === 'dayone') return HG.api('/api/pc/dayone').then(function(d){ S.data.dayone = d; dayone(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
    return HG.api('/api/pc/ipv', S.ipvDate ? {date: S.ipvDate} : null).then(function(d){ S.data.ipv = d; ipv(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  // ---------------------------------------------------------------- P&L explain
  function explain(el, d){
    if (!S.date) S.date = d.dates[d.dates.length - 1] || '';
    if (!d.rows.length || String(d.rows[0].date).slice(0, 10) !== S.date) { return HG.api('/api/pc/explain', {date: S.date, book: S.book}).then(function(x){ S.data.explain = x; draw(x); }); }
    draw(d);
    function draw(d){
      var br = d.rows.filter(function(r){ return r.status === 'unexplained'; }), tot = 0, un = 0;
      d.rows.forEach(function(r){ tot += r.actual; un += r.worst; });
      HG.kpis(el.querySelector('.kp'), [
        {label: 'Day', value: C.ds(S.date), sub: S.date === String(d.now).slice(0, 10) ? 'live day, new business from booking time' : 'closed day'},
        {label: 'Flash P&L, USD', value: HG.num(tot, 0), tone: tot < 0 ? 'bad' : 'ok'},
        {label: 'Unexplained, USD', value: HG.num(un, 0), tone: Math.abs(un) > d.threshold ? 'bad' : 'ok'},
        {label: 'Books over threshold', value: br.length, tone: br.length ? 'bad' : 'ok', sub: 'threshold USD ' + HG.num(d.threshold, 0) + ' per book and day'},
        {label: 'Breaks, all days', value: d.by_date.reduce(function(a, x){ return a + x.breaks; }, 0)}]);
      el.querySelector('[data-f=date]').innerHTML = C.opt(d.dates.slice().reverse(), S.date);
      el.querySelector('[data-f=book]').innerHTML = C.opt(d.books, S.book, 'All');
      el.querySelector('.ttl').textContent = 'P&L explain by book, ' + C.d(S.date);
      el.querySelector('.ctop').innerHTML = '<div class="panel"><div class="ph">By day: flash against trade-level attribution</div><div class="pb">' +
        '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">Day</th>' + d.by_date.map(function(x){ return '<th class="r">' + esc(C.ds(x.date)) + '</th>'; }).join('') +
        '</tr></thead><tbody>' +
        '<tr><td class="l mut">Flash</td>' + d.by_date.map(function(x){ return '<td class="r lk" data-date="' + esc(String(x.date).slice(0, 10)) + '">' + HG.num(x.actual, 0) + '</td>'; }).join('') + '</tr>' +
        '<tr><td class="l mut">Unexplained</td>' + d.by_date.map(function(x){ return '<td class="r ' + (x.breaks ? 'neg' : 'mut') + '">' + HG.num(x.unexplained, 0) + '</td>'; }).join('') + '</tr>' +
        '<tr><td class="l mut">Books over</td>' + d.by_date.map(function(x){ return '<td class="r ' + (x.breaks ? 'neg' : 'mut') + (String(x.date).slice(0, 10) === S.date ? ' csel' : '') + '">' + x.breaks + '</td>'; }).join('') + '</tr>' +
        '</tbody></table></div></div></div>';
      el.querySelectorAll('.ctop td[data-date]').forEach(function(td){ td.title = 'Show this day'; td.onclick = function(){ S.date = td.dataset.date; ctl.run(); }; });
      el.querySelector('.cnt').textContent = d.rows.length + ' books';
      var fresh = C.fresh(S.fx = S.fx || {}, d.rows, 'key', function(r){ return r.actual + '|' + r.status; });
      HG.table(el.querySelector('.lst'), {rows: d.rows, key: 'key', selected: S.sel.explain, fresh: fresh,
        onRow: function(r){ S.sel.explain = r.key; draw(S.data.explain); }, cols: [
        {k: 'book', label: 'Book'},
        {k: 'actual', label: 'Flash', num: 2},
        {k: 'new_business', label: 'New business', num: 2},
        {k: 'carry', label: 'Carry', num: 2},
        {k: 'rates_prices', label: 'Rates and prices', num: 2},
        {k: 'fx_translation', label: 'FX translation', num: 2},
        {k: 'explained', label: 'Explained by trades', num: 2},
        {k: 'worst', label: 'Unexplained', num: 2},
        {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status, r.status === 'unexplained' ? 'bad' : 'ok'); }}]});
      var r = d.rows.filter(function(x){ return x.key === S.sel.explain; })[0];
      if (r) explainDetail(el, r);
    }
  }

  function explainDetail(el, r){
    var det = el.querySelector('.det');
    if (det.querySelector('textarea:focus')) return;
    HG.api('/api/pc/explain_trades', {book: r.book, date: String(r.date).slice(0, 10)}).then(function(tr){
      var h = '<div class="ctitle big">' + esc(r.book) + ', ' + esc(C.d(r.date)) + '</div>' +
        HG.kv([['Flash total', HG.num(r.actual, 2)], ['Flash components', HG.num(r.actual - r.flash_residual, 2)],
               ['Explained by trades', HG.num(r.explained, 2)], ['Unexplained (flash less trades)', '<span class="' + (Math.abs(r.unexplained) > 0.5 ? 'neg' : '') + '">' + HG.num(r.unexplained, 2) + '</span>'],
               ['Flash residual (total less components)', '<span class="' + (Math.abs(r.flash_residual) > 0.5 ? 'neg' : '') + '">' + HG.num(r.flash_residual, 2) + '</span>'],
               ['Status', C.tag(r.status, r.status === 'unexplained' ? 'bad' : 'ok') + (r.signed_by ? ' by ' + esc(r.signed_by) : '')], ['Month to date', HG.num(r.mtd, 2)]]) +
        '<div class="csub">Trades (' + tr.length + ')</div>';
      h += '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">Trade</th><th class="l">Product</th><th class="r">New</th><th class="r">Carry</th><th class="r">Rates</th><th class="r">FX</th><th class="r">Total</th></tr></thead><tbody>' +
        tr.map(function(t){ return '<tr><td class="l">' + HG.link('trade', t.trade_id) + '</td><td class="l">' + esc(t.product) + '</td><td class="r">' + HG.num(t.new_business, 0) +
          '</td><td class="r">' + HG.num(t.carry, 0) + '</td><td class="r">' + HG.num(t.rates_prices, 0) + '</td><td class="r">' + HG.num(t.fx_translation, 0) + '</td><td class="r">' + HG.num(t.total, 0) + '</td></tr>'; }).join('') +
        '</tbody></table></div>';
      if (r.status !== 'explained') h += signForm('explain', r.key, r.status === 'signed off');
      det.innerHTML = h; wireSign(el, det);
    }).catch(function(e){ C.err(det, e); });
  }

  function signForm(kind, ref, signed){
    return '<div class="csub">Sign-off</div><div class="cform hgform"><label>By</label><input data-s="by" value="Product control">' +
      '<label>Comment</label><textarea data-s="comment" rows="2" placeholder="Reason, for example a late booking or a known pricing difference"></textarea>' +
      '<span></span><span><button type="button" class="btn pri" data-s="go" data-kind="' + kind + '" data-ref="' + esc(ref) + '">Sign off</button>' +
      (signed ? ' <button type="button" class="btn danger" data-s="revoke" data-kind="' + kind + '" data-ref="' + esc(ref) + '">Revoke</button>' : '') + '</span></div>';
  }
  function wireSign(el, det){
    det.querySelectorAll('[data-s=go],[data-s=revoke]').forEach(function(b){
      b.onclick = function(){
        var body = {kind: b.dataset.kind, ref: b.dataset.ref, by: det.querySelector('[data-s=by]').value, comment: det.querySelector('[data-s=comment]').value};
        if (b.dataset.s === 'revoke') body.revoke = true;
        HG.post('/api/pc/signoff', body).then(function(){ HG.toast(body.revoke ? 'Sign-off revoked' : 'Signed off', 'ok'); ctl.run(); }).catch(function(e){ HG.toast(e.message, 'bad'); });
      };
    });
  }

  // ---------------------------------------------------------------- day one
  function dayone(el, d){
    var need = d.rows.filter(function(r){ return r.status === 'review required' || r.status === 'changed after sign-off'; }), tot = 0;
    d.rows.forEach(function(r){ tot += r.day_one_pnl_usd || 0; });
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Trades booked today', value: d.rows.length, tone: 'info'},
      {label: 'Day-one P&L, USD', value: HG.num(tot, 0), tone: tot < 0 ? 'bad' : 'ok'},
      {label: 'Review required', value: need.length, tone: need.length ? 'bad' : 'ok'},
      {label: 'Signed off', value: d.rows.filter(function(r){ return r.status === 'signed off'; }).length, tone: 'ok'},
      {label: 'Within threshold', value: d.rows.filter(function(r){ return r.status === 'within threshold'; }).length}]);
    el.querySelector('.ctop').innerHTML = '<div class="cnote mut">Thresholds by product, USD: ' + Object.keys(d.thresholds).map(function(k){ return esc(k) + ' ' + HG.num(d.thresholds[k], 0); }).join(', ') +
      '; other products ' + HG.num(d['default'], 0) + '. Above the threshold, product control signs off; a change of the day-one P&L voids the sign-off.</div>';
    el.querySelector('.ttl').textContent = 'Day-one P&L, trades booked today';
    el.querySelector('.cnt').textContent = d.rows.length + ' trades';
    var fresh = C.fresh(S.fd = S.fd || {}, d.rows, 'trade_id', function(r){ return r.status + '|' + r.day_one_pnl_usd; });
    HG.table(el.querySelector('.lst'), {rows: d.rows, key: 'trade_id', selected: S.sel.dayone, fresh: fresh, empty: 'No trade booked yet today.',
      onRow: function(r){ S.sel.dayone = r.trade_id; dayone(el, S.data.dayone); }, cols: [
      {k: 'trade_time', label: 'Booked'},
      {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id); }},
      {k: 'product', label: 'Product'},
      {k: 'cpty_name', label: 'Counterparty'},
      {k: 'book', label: 'Book'},
      {k: 'day_one_pnl_usd', label: 'Day-one P&L', num: 2},
      {k: 'threshold', label: 'Threshold', num: 0},
      {k: 'ratio', label: 'x threshold', num: 2},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status, r.status === 'signed off' ? 'ok' : r.status === 'within threshold' ? 'mut' : 'bad') + (r.signed_by ? ' ' + esc(r.signed_by) : ''); }}]});
    var r = d.rows.filter(function(x){ return x.trade_id === S.sel.dayone; })[0];
    if (r) {
      var det = el.querySelector('.det'); if (det.querySelector('textarea:focus')) return;
      det.innerHTML = '<div class="ctitle big">' + HG.link('trade', r.trade_id) + ' ' + esc(r.product) + '</div>' +
        HG.kv([['Counterparty', esc(r.cpty_name)], ['Direction', esc(r.direction)], ['Instrument', esc(r.instrument)], ['Notional', C.amt(r.ccy, r.notional)],
               ['Booked', esc(r.trade_time)], ['Day-one P&L, USD', HG.num(r.day_one_pnl_usd, 2)], ['Threshold, USD', HG.num(r.threshold, 0)],
               ['Status', C.tag(r.status, r.status === 'signed off' ? 'ok' : r.status === 'within threshold' ? 'mut' : 'bad')],
               ['Signed off', r.signed_by ? esc(r.signed_by) + ' at ' + esc(C.dhm(r.signed_at)) + (r.value_at_signoff != null ? ' on USD ' + HG.num(r.value_at_signoff, 2) : '') : ''],
               ['Comment', esc(r.comment || '')]]) + signForm('dayone', r.trade_id, !!r.signed_by);
      wireSign(el, det);
    }
  }

  // ---------------------------------------------------------------- IPV
  function ipv(el, d){
    S.ipvDate = String(d.date).slice(0, 10);
    var br = d.rows.filter(function(r){ return r.status === 'breach'; }), imp = 0;
    br.forEach(function(r){ imp += Math.abs(r.impact_usd || 0); });
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Instruments checked', value: d.rows.length, sub: 'close ' + C.ds(d.date)},
      {label: 'Within tolerance', value: d.rows.filter(function(r){ return r.status === 'within tolerance'; }).length, tone: 'ok'},
      {label: 'Breaches open', value: br.length, tone: br.length ? 'bad' : 'ok'},
      {label: 'Accepted', value: d.rows.filter(function(r){ return r.status === 'accepted'; }).length},
      {label: 'Valuation impact of breaches, USD', value: HG.num(imp, 0), tone: imp ? 'warn' : ''}]);
    el.querySelector('[data-f=ipvDate]').innerHTML = C.opt(d.dates.slice().reverse(), S.ipvDate);
    el.querySelector('.ctop').innerHTML = '<div class="cnote mut">Official prices from the market data snapshot against an independent consensus close. Tolerance: ' +
      Object.keys(d.tolerances).map(function(k){ return esc(k) + ' ' + d.tolerances[k]; }).join(', ') + ' (price points, rate points or spot units).</div>';
    el.querySelector('.ttl').textContent = 'Independent price verification, close ' + C.d(d.date);
    el.querySelector('.cnt').textContent = d.rows.length + ' instruments';
    var fresh = C.fresh(S.fi = S.fi || {}, d.rows, 'key', function(r){ return r.status; });
    HG.table(el.querySelector('.lst'), {rows: d.rows, key: 'key', selected: S.sel.ipv, fresh: fresh,
      onRow: function(r){ S.sel.ipv = r.key; ipv(el, S.data.ipv); }, cols: [
      {k: 'name', label: 'Instrument', fmt: function(r){ return esc(r.name) + ' <span class="mut">' + esc(r.instrument) + '</span>'; }},
      {k: 'cls', label: 'Class'},
      {k: 'base_price', label: 'Official', fmt: function(r){ return HG.num(r.base_price, r.cls === 'FX spot' ? 5 : 4); }},
      {k: 'source_price', label: 'Independent', fmt: function(r){ return HG.num(r.source_price, r.cls === 'FX spot' ? 5 : 4); }},
      {k: 'diff', label: 'Difference', fmt: function(r){ return '<span class="' + (r.status === 'breach' ? 'neg' : '') + '">' + (r.diff > 0 ? '+' : '') + r.diff.toFixed(r.cls === 'FX spot' ? 5 : 4) + '</span>'; }},
      {k: 'tolerance', label: 'Tolerance', fmt: function(r){ return String(r.tolerance); }},
      {k: 'ratio', label: 'x tol', num: 2},
      {k: 'position', label: 'Position', num: 0},
      {k: 'impact_usd', label: 'Impact USD', num: 0},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status, r.status === 'breach' ? 'bad' : r.status === 'accepted' ? 'warn' : 'ok'); }}]});
    var r = d.rows.filter(function(x){ return x.key === S.sel.ipv; })[0];
    if (r) {
      var det = el.querySelector('.det'); if (det.querySelector('textarea:focus')) return;
      det.innerHTML = '<div class="ctitle big">' + esc(r.name) + '</div>' +
        HG.kv([['Instrument', esc(r.instrument)], ['Class', esc(r.cls)], ['Currency', esc(r.ccy || '')], ['Official close', String(r.base_price)],
               ['Independent source', esc(r.source) + ': ' + r.source_price], ['Difference', String(r.diff)], ['Tolerance', String(r.tolerance)],
               ['Position', r.position == null ? 'none' : HG.num(r.position, 0)], ['Valuation impact, USD', r.impact_usd == null ? '' : HG.num(r.impact_usd, 2)],
               ['Status', C.tag(r.status, r.status === 'breach' ? 'bad' : r.status === 'accepted' ? 'warn' : 'ok')],
               ['Accepted by', esc(r.accepted_by || '')], ['Comment', esc(r.comment || '')]]) +
        (r.status !== 'within tolerance' ? signForm('ipv', r.key, r.status === 'accepted') : '');
      wireSign(el, det);
    }
  }

  var ctl = C.live({build: build, load: load, every: 8000,
    relevant: function(ev){ return ['trade', 'amend', 'signoff'].indexOf(ev.kind) >= 0; }});
  HG.register({id: 'pc', title: 'P&L and product control', group: 'Finance', order: 10,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ HG.api('/api/exceptions').then(function(l){
    var n = (l || []).filter(function(e){ return e.source === 'pc' && e.severity !== 'low'; }).length;
    HG.count('pc', n || '', n ? 'bad' : 'ok'); }).catch(function(){}); });
})();
