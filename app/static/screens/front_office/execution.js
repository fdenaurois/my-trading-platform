/* Orders and execution (stream E, front office): the order or request for quote behind every trade of the live day, with its
   venue, times, competing quotes, slippage against the model mid, best execution record and the comparison with the booking.
   API: GET /api/execution/list, GET /api/execution/order?id=, POST /api/execution/explain {order_id, author, comment} */
(function(){
  if (!window.HG) return;
  var S = {el: null, sel: null, rows: [], fresh: {}, seen: null, timer: null, lastMin: null, busy: false, late: 15};
  var esc = HG.esc;
  var ST = {'Booked': 'ok', 'Executed, awaiting booking': 'info', 'Quoting': 'warn', 'Working': 'warn', 'Open': 'warn', 'Expired': 'mut', 'Traded away': 'mut'};

  function b(text, cls){ return '<span class="hgb ' + (cls || ST[text] || 'mut') + '">' + esc(text) + '</span>'; }
  function ts(v){ return v ? String(v).replace('T', ' ').slice(11, 19) : ''; }
  function money(v, ccy){ return v == null ? '' : (ccy ? esc(ccy) + ' ' : '') + HG.num(v, 0); }
  function px(v, dp){ return v == null ? '' : (+v).toFixed(dp == null ? 5 : dp).replace(/0+$/, '').replace(/\.$/, ''); }
  function sl(v, dp){ if (v == null) return ''; var c = v > 0 ? 'e-bad' : (v < 0 ? 'e-good' : ''); return '<span class="' + c + '">' + (v > 0 ? '+' : '') + (+v).toFixed(dp == null ? 2 : dp) + '</span>'; }
  function usd(v){ if (v == null) return ''; var c = v > 0 ? 'e-bad' : (v < 0 ? 'e-good' : ''); return '<span class="' + c + '">' + (v > 0 ? '+' : v < 0 ? '-' : '') + HG.num(Math.abs(v), 0) + '</span>'; }
  function flags(r){
    var f = [];
    if (r.late) f.push(b('late booking', 'bad'));
    if (r.diffs && r.diffs.length) f.push(b('booking differs', 'bad'));
    if (r.best_missing) f.push(b('best quote not taken', 'bad'));
    else if (r.best_taken === false && r.visible_exec) f.push(b('best not taken, explained', 'warn'));
    return f.join(' ');
  }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar">' +
        '<label for="ex_kind">Channel</label><select id="ex_kind"><option>All</option><option>Voice</option><option>RFQ</option><option>Single-dealer</option><option>CLOB</option></select>' +
        '<label for="ex_st">Status</label><select id="ex_st"><option>All</option><option>Booked</option><option>Executed, awaiting booking</option><option>Quoting</option>' +
          '<option>Not traded</option><option>Late booking</option><option>Best quote not taken</option><option>Exceptions</option></select>' +
        '<input id="ex_q" type="search" placeholder="Order, trade, counterparty, venue" aria-label="Search">' +
        '<span class="sp"></span><span class="mut" id="ex_cnt"></span><button type="button" class="btn" id="ex_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="ex_kpi"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Orders and RFQs<span class="sp"></span><span class="mut" id="ex_now"></span></div><div class="pb" id="ex_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Execution record</div><div class="pb" id="ex_det"><div class="mut">Select an order to see its quotes and execution.</div></div></div></div>' +
      '</div>';
    ['ex_kind', 'ex_st'].forEach(function(id){ el.querySelector('#' + id).addEventListener('change', load); });
    var qt = null;
    el.querySelector('#ex_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#ex_ref').addEventListener('click', load);
  }

  function params(){
    var p = {kind: S.el.querySelector('#ex_kind').value, status: S.el.querySelector('#ex_st').value};
    var q = S.el.querySelector('#ex_q').value.trim(); if (q) p.q = q;
    return p;
  }

  function badgeFrom(k){
    var n = (k.late || 0) + (k.best_missing || 0) + (k.differs || 0);
    HG.count('execution', n, (k.best_missing || k.differs) ? 'bad' : (n ? 'warn' : 'ok'));
  }

  function load(){
    if (!S.el || S.busy) return;
    S.busy = true;
    HG.api('/api/execution/list', params()).then(function(d){
      S.busy = false;
      S.late = d.late_minutes || 15;
      if (S.seen) d.rows.forEach(function(r){ if (!S.seen[r.order_id + r.status]) S.fresh[r.order_id] = true; });
      S.seen = {}; d.rows.forEach(function(r){ S.seen[r.order_id + r.status] = 1; });
      S.rows = d.rows;
      kpis(d.kpis, d.building);
      S.el.querySelector('#ex_cnt').textContent = d.rows.length + ' orders';
      S.el.querySelector('#ex_now').textContent = 'as of ' + HG.hm(d.now);
      table();
      if (S.sel) detail(S.sel, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
    }).catch(function(e){ S.busy = false; S.el.querySelector('#ex_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(k, building){
    HG.kpis(S.el.querySelector('#ex_kpi'), [
      {label: 'Orders', value: String(k.orders), tone: 'info', sub: building ? 'records being built' : k.rfq + ' RFQs, ' + k.open + ' open'},
      {label: 'Fill ratio', value: k.fill_ratio == null ? 'n/a' : Math.round(k.fill_ratio * 100) + '%', tone: 'ok', sub: k.executed + ' executed, ' + k.not_traded + ' not traded'},
      {label: 'Average slippage', value: k.avg_slippage_bp == null ? 'n/a' : (k.avg_slippage_bp > 0 ? '+' : '') + HG.num(k.avg_slippage_bp, 2) + ' bp',
        tone: k.avg_slippage_bp > 0 ? 'warn' : 'ok', sub: 'Hargrove asks ' + (k.avg_taker_bp == null ? 'n/a' : HG.num(k.avg_taker_bp, 2)) + ', clients ' + (k.avg_client_bp == null ? 'n/a' : HG.num(k.avg_client_bp, 2)) + ' bp'},
      {label: 'Late bookings', value: String(k.late), tone: k.late ? 'warn' : 'ok', sub: 'execution to booking over ' + S.late + ' min'},
      {label: 'Best execution', value: String(k.best_missing + k.differs), tone: (k.best_missing + k.differs) ? 'bad' : 'ok',
        sub: k.best_not_taken + ' best quote not taken, ' + k.differs + ' booking differs'}
    ]);
    badgeFrom(k);
  }

  function table(){
    HG.table(S.el.querySelector('#ex_tbl'), {
      key: 'order_id', selected: S.sel, fresh: S.fresh, empty: 'No order yet. Orders appear as they reach the desk.',
      cols: [
        {k: 'received_at', label: 'Received', fmt: function(r){ return esc(ts(r.received_at)); }},
        {k: 'order_id', label: 'Order'},
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return r.trade_id ? (r.booked_at ? HG.link('trade', r.trade_id) : '<span class="mut">' + esc(r.trade_id) + '</span>') : '<span class="mut">none</span>'; }},
        {k: 'kind', label: 'Channel'},
        {k: 'venue', label: 'Venue'},
        {k: 'product', label: 'Product'},
        {k: 'cpty_name', label: 'Counterparty', fmt: function(r){ return esc(r.winner_name || r.cpty_name); }},
        {k: 'notional', label: 'Notional', num: 0, fmt: function(r){ return money(r.notional, r.ccy); }},
        {k: 'exec_price', label: 'Executed', num: 5, fmt: function(r){ return esc(px(r.exec_price, 6)); }},
        {k: 'slippage_bp', label: 'Slippage bp', num: 2, title: 'Against the model mid, bp of the USD notional; positive is a cost', fmt: function(r){ return sl(r.slippage_bp); }},
        {k: 'slippage_usd', label: 'Slippage USD', num: 0, fmt: function(r){ return usd(r.slippage_usd); }},
        {k: 'exec_to_book_min', label: 'To book', num: 1, title: 'Minutes from execution to booking', fmt: function(r){ return r.exec_to_book_min == null ? '' : '<span class="' + (r.late ? 'e-bad' : '') + '">' + HG.num(r.exec_to_book_min, 1) + ' min</span>'; }},
        {k: 'status', label: 'Status', fmt: function(r){ return b(r.status) + (flags(r) ? ' ' + flags(r) : ''); }}
      ],
      rows: S.rows,
      onRow: function(r){ S.sel = r.order_id; table(); detail(r.order_id); }
    });
  }

  function localName(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }

  function detail(id, quiet){
    var box = S.el.querySelector('#ex_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading ' + esc(id) + '...</div>';
    HG.api('/api/execution/order', {id: id}).then(function(d){
      var h = '<div class="e-head">' + esc(d.order_id) + ' ' + b(d.status) + ' ' + flags(d) + '</div>';
      h += HG.kv([
        ['Trade', d.trade_id ? (d.booked_at ? HG.link('trade', d.trade_id) : esc(d.trade_id) + ' <span class="mut">not booked yet</span>') : '<span class="mut">none</span>'],
        ['Channel and venue', esc(d.kind) + ' <span class="mut">' + esc(d.venue) + '</span>'],
        ['Who asked', esc(d.side)],
        ['Product', esc(d.product) + ' <span class="mut">' + esc(d.instrument || '') + '</span>'],
        ['Direction', esc(d.direction || '')],
        ['Counterparty', esc(d.cpty_name) + (d.winner_name && d.winner_name !== d.cpty_name ? ' <span class="mut">executed with ' + esc(d.winner_name) + '</span>' : '')],
        ['Notional', money(d.notional, d.ccy)], ['Trader', esc(d.trader || '')]
      ]);
      h += '<div class="e-sub">Times</div>' + HG.kv([
        ['Order received', esc(ts(d.received_at))],
        ['Pre-trade check', esc(ts(d.checked_at)) + (d.pretrade ? ' ' + HG.link('screen', 'pretrade', d.pretrade.order_id) + ' <span class="mut">' + esc(d.pretrade.outcome) + '</span>' : '')],
        d.kind === 'RFQ' ? ['Quotes received', esc(ts(d.quotes_at))] : null,
        d.trade_id ? ['Executed', d.visible_exec ? esc(ts(d.executed_at)) : '<span class="mut">not yet</span>'] : ['Expires', esc(ts(d.expires_at))],
        d.trade_id ? ['Booked', d.booked_at ? esc(ts(d.booked_at)) : '<span class="mut">not yet</span>'] : null,
        d.exec_to_book_min != null ? ['Execution to booking', '<span class="' + (d.late ? 'e-bad' : '') + '">' + HG.num(d.exec_to_book_min, 1) + ' min</span>' + (d.late ? ' (over ' + S.late + ' min)' : '')] : null
      ].filter(Boolean));
      if (d.quotes && d.quotes.length) {
        h += '<div class="e-sub">Quotes</div><table class="hgt e-q"><thead><tr><th class="l">Rank</th><th class="l">Dealer</th><th class="r">Price</th><th class="l">Time</th><th class="l">Note</th></tr></thead><tbody>' +
          d.quotes.map(function(q){
            return '<tr class="' + (q.winner ? 'win' : '') + '"><td class="l">' + esc(q.rank) + '</td><td class="l">' + esc(q.dealer_name) + (q.winner ? ' ' + b('taken', 'ok') : '') +
              '</td><td class="r">' + esc(px(q.price, 6)) + '</td><td class="l">' + esc(ts(q.quoted_at)) + '</td><td class="l wrap">' + esc(q.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      }
      if (d.visible_exec) {
        h += '<div class="e-sub">Execution against the model mid</div>' + HG.kv([
          ['Executed price', esc(px(d.exec_price, 6)) + (d.exec_near != null ? ' <span class="mut">near ' + esc(px(d.exec_near, 6)) + '</span>' : '')],
          ['Model mid', esc(px(d.mid, 6))],
          ['Slippage', sl(d.slippage_bp) + ' bp of notional, USD ' + usd(d.slippage_usd) + (d.native_unit ? ' <span class="mut">(' + esc(HG.num(d.native_dev, 3)) + ' ' + esc(d.native_unit) + ')</span>' : '')]
        ]) + '<div class="mut">Positive slippage is a cost to Hargrove against the mid; negative is better than the mid.</div>';
        h += '<div class="e-note ' + (d.best_missing ? 'bad' : (d.best_taken === false ? '' : 'ok')) + '"><b>Best execution:</b> ' +
          (d.best_taken === false ? 'best quote not taken. ' : 'best available price taken. ') + esc(d.best_reason || (d.best_missing ? 'No reason recorded.' : '')) + '</div>';
      } else if (!d.trade_id) {
        h += '<div class="e-note">' + esc(d.note || '') + '</div>';
      }
      if (d.booked_at) {
        var rows = [['Price', d.exec_price, d.booked_price, 'price'], ['Near rate', d.exec_near, null, 'near rate'], ['Notional', d.notional, null, 'notional'], ['Counterparty', d.winner_id, null, 'counterparty']];
        var dif = {}; (d.diffs || []).forEach(function(x){ dif[x.field] = x; });
        h += '<div class="e-sub">Booking against execution</div><table class="hgt e-cmp"><thead><tr><th class="l">Field</th><th class="l">Executed</th><th class="l">Booked</th><th class="l">Result</th></tr></thead><tbody>' +
          rows.filter(function(r){ return r[1] != null; }).map(function(r){
            var x = dif[r[3]], bk = x ? x.booked : (r[2] != null ? r[2] : r[1]);
            return '<tr><td class="l">' + esc(r[0]) + '</td><td class="l">' + esc(typeof r[1] === 'number' && r[3] !== 'notional' ? px(r[1], 6) : (r[3] === 'notional' ? HG.num(r[1], 0) : r[1])) +
              '</td><td class="l' + (x ? ' dif' : '') + '">' + esc(typeof bk === 'number' && r[3] !== 'notional' ? px(bk, 6) : (r[3] === 'notional' ? HG.num(bk, 0) : bk)) + '</td><td class="l">' +
              (x ? b('differs', 'bad') : b('same', 'ok')) + '</td></tr>'; }).join('') + '</tbody></table>';
      }
      if (d.can_explain) {
        h += '<div class="e-act"><input type="text" id="ex_who" placeholder="Your name" value="' + esc(localName()) + '" aria-label="Your name">' +
          '<input type="text" id="ex_cmt" placeholder="Reason the best quote was not taken" aria-label="Reason">' +
          '<button type="button" class="btn pri" id="ex_go">Record reason</button></div>';
      }
      if (d.actions && d.actions.length) {
        h += '<div class="e-sub">Notes</div>' + d.actions.map(function(a){
          return '<div class="e-log"><b>' + esc(ts(a.sim_ts)) + '</b> ' + esc(a.action) + ' by ' + esc(a.author) + ': ' + esc(a.comment) + '</div>'; }).join('');
      }
      box.innerHTML = h;
      var go = box.querySelector('#ex_go');
      if (go) go.addEventListener('click', function(){ explain(d.order_id); });
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function explain(id){
    var who = (S.el.querySelector('#ex_who') || {}).value || '', cmt = (S.el.querySelector('#ex_cmt') || {}).value || '';
    try { if (who) localStorage.setItem('hg_user', who); } catch (x) {}
    HG.post('/api/execution/explain', {order_id: id, author: who, comment: cmt}).then(function(){
      HG.toast('Best execution reason recorded on ' + id, 'ok'); load();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function badgeOnly(){ HG.api('/api/execution/list', {status: 'Exceptions'}).then(function(d){ badgeFrom(d.kpis); }).catch(function(){}); }
  var bt = null;
  HG.on(null, function(ev){
    if (S.el) return;
    if (ev.kind === 'execution' || ev.kind === 'trade' || ev.kind === 'amend') { clearTimeout(bt); bt = setTimeout(badgeOnly, 1000); }
  });
  setTimeout(badgeOnly, 1700);

  HG.register({id: 'execution', title: 'Orders and execution', group: 'Front office and risk', order: 20,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.kind === 'execution' || ev.kind === 'trade' || ev.kind === 'amend') soon(); },
    onClock: function(c){
      var m = String(c.now).slice(11, 16);
      if (m !== S.lastMin && S.el && !S.el.closest('.scr').hidden && c.running) { S.lastMin = m; if (+m.slice(3) % 2 === 0) soon(); }
    }
  });
})();
