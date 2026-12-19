/* Liquidity (stream F, front office and risk): cash ladder by currency (opening balance today, then net flows of the visible
   trades by time bucket and the cumulative position), against an illustrative minimum buffer per currency; today's payments
   against each currency's cut-off. Detail: the flows of a selected cell.
   API: GET /api/liquidity/ladder, GET /api/liquidity/cell?ccy=&bucket= */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  var S = {el: null, sel: null, timer: null, busy: false, again: false, lastMin: null, seen: null, fresh: {}};

  function m1(v){ return v == null ? '' : HG.num(v / 1e6, 1); }
  function sgn(v, dp){ return v == null ? '' : '<span class="' + (v < 0 ? 'f-neg' : '') + '">' + HG.num(v, dp == null ? 0 : dp) + '</span>'; }
  function d5(v){ return v ? String(v).slice(5, 7) + '/' + String(v).slice(8, 10) : ''; }
  function d8(v){ return v ? d5(v) + '/' + String(v).slice(2, 4) : ''; }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar"><span class="mut" id="fl_now"></span><span class="sp"></span>' + HG.link('screen', 'settlements', 'Settlements') +
        '<button type="button" class="btn" id="fl_ref">Refresh</button></div>' +
      '<div class="hgbody"><div id="fl_kpi"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph"><span>Cash ladder by currency, millions of the currency</span><span class="sp"></span><span class="mut" id="fl_n"></span></div><div class="pb" id="fl_lad"></div></div>' +
          '<div class="panel"><div class="ph">Flows in the cell</div><div class="pb" id="fl_det"><div class="mut">Select a cell of the ladder to see its flows.</div></div></div></div>' +
        '<div class="panel" style="flex:none"><div class="ph"><span>Today\'s payments against the cut-off</span><span class="sp"></span>' + HG.link('screen', 'settlements', 'Open Settlements') + '</div><div class="pb" id="fl_pay"></div></div>' +
      '</div>';
    el.querySelector('#fl_ref').addEventListener('click', load);
  }

  function load(){
    if (!S.el) return;
    if (S.busy) { S.again = true; return; }
    S.busy = true;
    HG.api('/api/liquidity/ladder').then(function(d){
      S.busy = false;
      var seen = {};
      d.ladder.forEach(function(r){ r.cells.forEach(function(c){ var k = r.ccy + '|' + c.bucket; seen[k] = c.net + '|' + c.n; if (S.seen && S.seen[k] !== seen[k]) S.fresh[k] = true; }); });
      S.seen = seen;
      S.el.querySelector('#fl_now').textContent = 'As of ' + HG.hm(d.now) + ' on ' + d5(d.today) + '. Flows of the trades visible now, known and projected amounts.';
      kpis(d); ladder(d); pays(d);
      if (S.sel) cell(S.sel.ccy, S.sel.bucket, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
      if (S.again) { S.again = false; load(); }
    }).catch(function(e){ S.busy = false; S.el.querySelector('#fl_lad').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(d){
    var list = d.ladder.map(function(r){
      return {label: r.ccy + ' lowest to 1 month', value: m1(r.min_cum) + 'm', tone: r.shortfall.length ? 'bad' : 'ok',
              sub: r.shortfall.length ? 'below the buffer from ' + r.first_short : 'buffer ' + m1(r.buffer) + 'm, headroom ' + m1(r.min_cum - r.buffer) + 'm'};
    });
    list.unshift({label: 'Currencies short of buffer', value: String(d.shortfalls), tone: d.shortfalls ? 'bad' : 'ok', sub: 'any bucket up to 1 month'});
    HG.kpis(S.el.querySelector('#fl_kpi'), list);
    HG.count('liquidity', d.shortfalls, d.shortfalls ? 'bad' : 'ok');
  }

  function ladder(d){
    var B = d.buckets;
    var h = '<div class="hgtw"><table class="hgt f-lad"><thead><tr><th class="l">Currency</th><th class="l"></th><th>Opening</th>' +
      B.map(function(b, i){ return '<th class="' + (i <= 5 ? 'f-w' : '') + '">' + esc(b.label) + '</th>'; }).join('') + '<th class="l">Buffer</th></tr></thead><tbody>';
    d.ladder.forEach(function(r){
      var ends = '<tr><td class="l mut">Up to</td><td></td>' + r.cells.map(function(c, i){ return '<td class="mut">' + (r.ends[i] ? d8(r.ends[i]) : 'later') + '</td>'; }).join('') + '<td></td></tr>';
      h += '<tr class="f-ccy"><td class="l" rowspan="4"><b>' + esc(r.ccy) + '</b><br><span class="mut" title="' + esc(r.servicer || '') + '">' + esc(r.account_id || '') + '</span></td>' +
        '<td class="l">Net flows</td><td></td>' + r.cells.map(function(c){
          var k = r.ccy + '|' + c.bucket, sel = S.sel && S.sel.ccy === r.ccy && S.sel.bucket === c.bucket;
          return '<td class="f-cell' + (sel ? ' f-sel' : '') + (S.fresh[k] ? ' f-fr' : '') + '" data-c="' + r.ccy + '" data-b="' + c.bucket + '" title="' + c.n + ' flows: in ' + m1(c.inflow) + 'm, out ' + m1(c.outflow) + 'm">' +
            (c.n ? sgn(c.net / 1e6, 1) : '<span class="mut">0.0</span>') + '</td>'; }).join('') +
        '<td class="l mut" rowspan="3">' + m1(r.buffer) + '</td></tr>';
      h += '<tr class="f-cum"><td class="l">Cumulative</td><td>' + sgn(r.opening / 1e6, 1) + '</td>' + r.cells.map(function(c){
          return '<td class="' + (c.short && c.watched ? 'f-short' : (c.watched ? '' : 'f-unw')) + '" title="headroom over the buffer ' + m1(c.headroom) + 'm">' + sgn(c.cum / 1e6, 1) + '</td>'; }).join('') + '</tr>';
      h += '<tr><td class="l mut">Over buffer</td><td class="mut">' + sgn((r.opening - r.buffer) / 1e6, 1) + '</td>' + r.cells.map(function(c){
          return '<td class="mut">' + sgn(c.headroom / 1e6, 1) + '</td>'; }).join('') + '</tr>';
      h += ends;
    });
    h += '</tbody></table></div><div class="f-note">Opening: the cash account balance at today\'s open (opening balance of the month plus the statement entries valued before today). ' +
      'Buckets: today, then business days D+1, D+2, D+3 to D+5 on the currency\'s payment calendar, then calendar periods. Cumulative = opening plus the net flows to the end of the bucket. ' +
      '<b>Minimum buffers are illustrative fixed amounts set for this demo</b> (' + Object.keys(d.buffers).map(function(c){ return c + ' ' + m1(d.buffers[c]) + 'm'; }).join(', ') +
      '); a cumulative position below the buffer in a bucket up to 1 month (underlined headers) is an exception. ' + esc(d.note.split('. ').slice(1).join('. ')) + '</div>';
    var box = S.el.querySelector('#fl_lad');
    box.innerHTML = h;
    S.el.querySelector('#fl_n').textContent = d.shortfalls ? d.shortfalls + (d.shortfalls === 1 ? ' currency' : ' currencies') + ' short of the buffer' : 'all currencies above their buffer';
    box.querySelector('tbody').addEventListener('click', function(e){
      var c = e.target.closest('td[data-c]'); if (!c) return;
      S.sel = {ccy: c.dataset.c, bucket: c.dataset.b};
      box.querySelectorAll('td.f-sel').forEach(function(x){ x.classList.remove('f-sel'); }); c.classList.add('f-sel');
      cell(S.sel.ccy, S.sel.bucket);
    });
  }

  function cell(ccy, bucket, quiet){
    var box = S.el.querySelector('#fl_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/liquidity/cell', {ccy: ccy, bucket: bucket}).then(function(d){
      var h = '<div class="f-head">' + esc(ccy) + ' <span class="hgb info">' + esc(d.label) + '</span> <span class="mut">' + d5(d.start) + (d.end ? ' to ' + d5(d.end) : ' on') + '</span></div>' +
        HG.kv([['Flows', String(d.n)], ['Net', esc(ccy) + ' ' + sgn(d.net, 2)]]) + '<div class="f-sub">Flows</div><div id="fl_dt" class="f-dt"></div>';
      box.innerHTML = h;
      HG.table(box.querySelector('#fl_dt'), {rows: d.rows, empty: 'No flow in this cell.', cols: [
        {k: 'pay_date', label: 'Pay date', fmt: function(r){ return esc(d5(r.pay_date)); }},
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id) + '<br><span class="mut">' + esc(r.product) + ', ' + esc(r.book) + '</span>'; }},
        {k: 'kind', label: 'Flow', fmt: function(r){ return esc(r.kind) + (r.leg ? ' <span class="mut">' + esc(r.leg) + '</span>' : '') + ' <span class="mut">(' + esc(r.state_at_obs || '') + ')</span><br><span class="mut">' + esc(r.cpty_name) + '</span>'; }},
        {k: 'amount', label: esc(ccy), num: 2, fmt: function(r){ return sgn(r.amount, 2); }}
      ]});
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function pays(d){
    var box = S.el.querySelector('#fl_pay');
    if (!d.payments.length) { box.innerHTML = '<div class="mut">The settlement module did not answer.</div>'; return; }
    HG.table(box, {rows: d.payments, cols: [
      {k: 'ccy', label: 'Currency'}, {k: 'rail', label: 'Rail'},
      {k: 'cutoff_label', label: 'Cut-off'},
      {k: 'minutes_left', label: 'Time left', fmt: function(r){ return r.passed ? '<span class="hgb mut">passed</span>' : (r.minutes_left < 60 ? '<span class="hgb warn">' + r.minutes_left + ' min</span>' : HG.num(r.minutes_left / 60, 1) + ' h'); }},
      {k: 'n', label: 'Payments', num: 0},
      {k: 'pay_out', label: 'To pay', num: 0, fmt: function(r){ return sgn(r.pay_out); }},
      {k: 'receive_in', label: 'To receive', num: 0, fmt: function(r){ return sgn(r.receive_in); }},
      {k: 'settled', label: 'Settled', num: 0},
      {k: 'open', label: 'Open (scheduled, released, held)', fmt: function(r){ var n = r.scheduled + r.released + r.held; return n ? '<span class="hgb ' + (r.passed ? 'bad' : 'warn') + '">' + n + '</span>' : '0'; }},
      {k: 'open_out', label: 'Open to pay', num: 0, fmt: function(r){ return sgn(r.open_out); }},
      {k: 'failed', label: 'Failed', fmt: function(r){ return r.failed ? '<span class="hgb bad">' + r.failed + '</span>' : '0'; }}
    ]});
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function visible(){ return S.el && !S.el.closest('.scr').hidden; }
  var bt = null;
  function badgeOnly(){ HG.api('/api/liquidity/ladder').then(function(d){ HG.count('liquidity', d.shortfalls, d.shortfalls ? 'bad' : 'ok'); }).catch(function(){}); }
  HG.on(null, function(ev){
    if (visible()) return;
    if (ev.kind === 'trade' || ev.kind === 'amend' || ev.kind === 'recalc') { clearTimeout(bt); bt = setTimeout(badgeOnly, 1500); }
  });
  setTimeout(badgeOnly, 2000);

  HG.register({id: 'liquidity', title: 'Liquidity', group: 'Front office and risk', order: 35,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){
      if (!visible()) return;
      if (ev.kind === 'trade' || ev.kind === 'recalc' || ev.kind === 'amend' || ev.kind === 'md_override' || ev.kind === 'payment' || ev.kind === 'message') soon();
    },
    onClock: function(c){
      var m = String(c.now).slice(11, 16);
      if (m !== S.lastMin && visible() && c.running) { S.lastMin = m; if (+m.slice(3) % 5 === 0) soon(); }
    }
  });
})();
