/* Pre-trade checks (stream E, front office): the check record of every order of the live day, before execution. Six checks per
   order (credit line, desk DV01, restricted list, client product permission, fat-finger price, notional size); outcome passed,
   passed with override (desk head) or blocked. Blocked orders can be overridden or rejected until they expire; overrides
   wait for a post-trade review.
   API: GET /api/pretrade/list, GET /api/pretrade/order?id=, GET /api/pretrade/restricted,
        POST /api/pretrade/override|reject|review {order_id, author, comment} */
(function(){
  if (!window.HG) return;
  var S = {el: null, sel: null, rows: [], fresh: {}, seen: null, timer: null, lastMin: null, busy: false, view: 'checks'};
  var esc = HG.esc;
  var RES = {pass: ['ok', 'pass'], soft: ['warn', 'soft breach'], hard: ['bad', 'hard breach']};
  var ST = {'Booked': 'ok', 'Awaiting booking': 'info', 'Awaiting override': 'warn', 'Blocked, open': 'bad', 'Expired': 'mut', 'Rejected': 'mut',
            'Overridden': 'warn', 'Passed': 'ok', 'Passed with override': 'warn', 'Blocked': 'bad', 'Reviewed': 'ok', 'Awaiting review': 'warn'};

  function b(text, cls){ return '<span class="hgb ' + (cls || ST[text] || 'mut') + '">' + esc(text) + '</span>'; }
  function ts(v){ return v ? String(v).replace('T', ' ').slice(11, 19) : ''; }
  function money(v, ccy){ return v == null ? '' : (ccy ? esc(ccy) + ' ' : '') + HG.num(v, 0); }
  function dots(r){
    var cr = r.check_results || {};
    return '<span class="e-dots" title="credit, DV01, restricted list, permission, price, size">' + ['credit', 'dv01', 'restricted', 'permission', 'price', 'size'].map(function(k){
      var v = cr[k] || 'pass'; return '<span class="e-dot ' + (v === 'pass' ? '' : v) + '"></span>'; }).join('') + '</span>';
  }
  function statusCell(r){ return b(r.status) + (r.review ? ' ' + b(r.review) : '') + (r.open_blocked && r.minutes_left != null ? ' <span class="mut">' + HG.num(r.minutes_left, 0) + ' min left</span>' : ''); }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar">' +
        '<label for="ep_view">View</label><select id="ep_view"><option value="checks">Pre-trade checks</option><option value="restricted">Restricted list</option></select>' +
        '<label for="ep_out">Outcome</label><select id="ep_out"><option>All</option><option>Passed</option><option>Passed with override</option><option>Blocked</option>' +
          '<option>Open blocked</option><option>Awaiting review</option></select>' +
        '<label for="ep_desk">Desk</label><select id="ep_desk"><option value="">All</option><option>FX</option><option>Rates</option><option>Government Bonds</option><option>Repo</option></select>' +
        '<input id="ep_q" type="search" placeholder="Order, trade, counterparty" aria-label="Search">' +
        '<span class="sp"></span><span class="mut" id="ep_cnt"></span><button type="button" class="btn" id="ep_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="ep_kpi"></div><div id="ep_miss"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph"><span id="ep_lt">Pre-trade checks</span><span class="sp"></span><span class="mut" id="ep_now"></span></div><div class="pb" id="ep_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Order checks</div><div class="pb" id="ep_det"><div class="mut">Select an order to see its checks.</div></div></div></div>' +
      '</div>';
    ['ep_out', 'ep_desk'].forEach(function(id){ el.querySelector('#' + id).addEventListener('change', load); });
    el.querySelector('#ep_view').addEventListener('change', function(){ S.view = this.value; load(); });
    var qt = null;
    el.querySelector('#ep_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#ep_ref').addEventListener('click', load);
  }

  function params(){
    var p = {outcome: S.el.querySelector('#ep_out').value};
    var d = S.el.querySelector('#ep_desk').value; if (d) p.desk = d;
    var q = S.el.querySelector('#ep_q').value.trim(); if (q) p.q = q;
    return p;
  }

  function badgeFrom(k){
    var n = (k.awaiting_review || 0) + (k.open_blocked || 0) + (k.missing || 0);
    HG.count('pretrade', n, k.missing ? 'bad' : (n ? 'warn' : 'ok'));
  }

  function load(){
    if (!S.el || S.busy) return;
    S.busy = true;
    HG.api('/api/pretrade/list', params()).then(function(d){
      S.busy = false;
      if (S.seen) d.rows.forEach(function(r){ if (!S.seen[r.order_id + r.status + (r.review || '')]) S.fresh[r.order_id] = true; });
      S.seen = {}; d.rows.forEach(function(r){ S.seen[r.order_id + r.status + (r.review || '')] = 1; });
      S.rows = d.rows;
      kpis(d.kpis, d.building);
      missing(d.missing || []);
      S.el.querySelector('#ep_cnt').textContent = d.rows.length + ' orders';
      S.el.querySelector('#ep_now').textContent = 'as of ' + HG.hm(d.now);
      if (S.view === 'restricted') restricted(); else table();
      if (S.sel) detail(S.sel, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
    }).catch(function(e){ S.busy = false; S.el.querySelector('#ep_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(k, building){
    HG.kpis(S.el.querySelector('#ep_kpi'), [
      {label: 'Orders checked', value: String(k.checks), tone: 'info', sub: building ? 'records being built' : k.booked + ' booked'},
      {label: 'Passed', value: String(k.passed), tone: 'ok'},
      {label: 'Passed with override', value: String(k.overrides), tone: k.awaiting_review ? 'warn' : 'ok', sub: k.awaiting_review + ' awaiting post-trade review'},
      {label: 'Blocked', value: String(k.blocked), tone: k.open_blocked ? 'bad' : 'ok', sub: k.open_blocked + ' open, awaiting a decision'},
      {label: 'Booked without a check', value: String(k.missing), tone: k.missing ? 'bad' : 'ok'}
    ]);
    badgeFrom(k);
  }

  function missing(list){
    var box = S.el.querySelector('#ep_miss');
    if (!list.length) { box.innerHTML = ''; return; }
    box.innerHTML = '<div class="panel e-miss"><div class="ph">Trades booked without a pre-trade record</div><div class="pb" id="ep_mt"></div></div>';
    HG.table(box.querySelector('#ep_mt'), {rows: list, cols: [
      {k: 'trade_time', label: 'Booked'}, {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id); }},
      {k: 'product', label: 'Product'}, {k: 'cpty_name', label: 'Counterparty'}, {k: 'book', label: 'Book'},
      {k: 'notional', label: 'Notional', num: 0, fmt: function(r){ return money(r.notional, r.ccy); }}]});
  }

  function table(){
    S.el.querySelector('#ep_lt').textContent = 'Pre-trade checks';
    HG.table(S.el.querySelector('#ep_tbl'), {
      key: 'order_id', selected: S.sel, fresh: S.fresh, empty: 'No order checked yet. Each order is checked a few minutes before it is booked.',
      cols: [
        {k: 'checked_at', label: 'Checked', fmt: function(r){ return esc(ts(r.checked_at)); }},
        {k: 'order_id', label: 'Order'},
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return r.trade_id ? (r.booked ? HG.link('trade', r.trade_id) : '<span class="mut">' + esc(r.trade_id) + '</span>') : '<span class="mut">not booked</span>'; }},
        {k: 'desk', label: 'Desk'},
        {k: 'product', label: 'Product'},
        {k: 'cpty_name', label: 'Counterparty'},
        {k: 'notional', label: 'Notional', num: 0, fmt: function(r){ return money(r.notional, r.ccy); }},
        {k: 'price_display', label: 'Price'},
        {k: 'checks', label: 'Checks', fmt: dots},
        {k: 'outcome_label', label: 'Outcome', fmt: function(r){ return b(r.outcome_label); }},
        {k: 'status', label: 'Status', fmt: statusCell}
      ],
      rows: S.rows,
      onRow: function(r){ S.sel = r.order_id; table(); detail(r.order_id); }
    });
  }

  function restricted(){
    S.el.querySelector('#ep_lt').textContent = 'Restricted list';
    HG.api('/api/pretrade/restricted').then(function(d){
      HG.table(S.el.querySelector('#ep_tbl'), {rows: d.rows, empty: 'The restricted list is empty.', cols: [
        {k: 'entry_id', label: 'Entry'}, {k: 'kind', label: 'Type'}, {k: 'name', label: 'Name'}, {k: 'ref_id', label: 'Reference'},
        {k: 'reason', label: 'Reason', cls: 'wrap'}, {k: 'added_by', label: 'Added by'}, {k: 'added_at', label: 'Added', fmt: function(r){ return esc(HG.dt(r.added_at)); }},
        {k: 'status', label: 'Status', fmt: function(r){ return b(r.status, r.status === 'active' ? 'bad' : 'mut'); }}]});
    }).catch(function(e){ S.el.querySelector('#ep_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function localName(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }

  function detail(id, quiet){
    var box = S.el.querySelector('#ep_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading ' + esc(id) + '...</div>';
    HG.api('/api/pretrade/order', {id: id}).then(function(d){
      var h = '<div class="e-head">' + esc(d.order_id) + ' ' + b(d.outcome_label) + ' ' + statusCell(d) + '</div>';
      h += '<table class="hgt e-chk"><thead><tr><th class="l">Check</th><th class="l">Value</th><th class="l">Limit</th><th class="l">Result</th></tr></thead><tbody>' +
        (d.checks || []).map(function(c){
          var r = RES[c.result] || RES.pass;
          return '<tr><td class="l res-' + esc(c.result) + '">' + esc(c.label) + '</td><td class="l wrap">' + esc(c.value) + '</td><td class="l wrap">' + esc(c.limit) +
            '</td><td class="l">' + b(r[1], r[0]) + '</td></tr><tr><td></td><td class="l wrap mut" colspan="3">' + esc(c.note) + '</td></tr>'; }).join('') + '</tbody></table>';
      if (d.override_at_eff) {
        h += '<div class="e-note">Override by <b>' + esc(d.override_by_eff) + '</b> at ' + esc(ts(d.override_at_eff)) + ': ' + esc(d.override_reason || 'no reason given') +
          (d.reviewed_by ? '<br>Reviewed by <b>' + esc(d.reviewed_by) + '</b> at ' + esc(ts(d.reviewed_at)) : '<br><span class="e-bad">Awaiting post-trade review</span>') + '</div>';
      }
      if (d.outcome === 'blocked' && !d.override_at_eff) {
        h += '<div class="e-note bad">Blocked: the order did not go to execution.' + (d.status === 'Blocked, open' ? ' Expires at ' + esc(ts(d.expires_at)) + '.' :
          d.status === 'Expired' ? ' Expired at ' + esc(ts(d.expires_at)) + ' without a decision.' : '') + '</div>';
      }
      if (d.can_decide) {
        h += '<div class="e-act"><input type="text" id="ep_who" placeholder="Desk head" value="' + esc(localName()) + '" aria-label="Desk head">' +
          '<input type="text" id="ep_cmt" placeholder="Reason" aria-label="Reason">' +
          '<button type="button" class="btn pri" data-a="override">Override</button><button type="button" class="btn danger" data-a="reject">Reject</button></div>';
      }
      if (d.can_review) {
        h += '<div class="e-act"><input type="text" id="ep_who" placeholder="Reviewer" value="' + esc(localName()) + '" aria-label="Reviewer">' +
          '<input type="text" id="ep_cmt" placeholder="Comment (optional)" aria-label="Comment">' +
          '<button type="button" class="btn pri" data-a="review">Mark reviewed</button></div>';
      }
      h += '<div class="e-sub">Order</div>' + HG.kv([
        ['Trade', d.trade_id ? (d.booked ? HG.link('trade', d.trade_id) : esc(d.trade_id) + ' <span class="mut">not booked yet</span>') : '<span class="mut">none, the order was not executed</span>'],
        ['Execution', d.trade_id && d.booked ? HG.link('screen', 'execution', 'Orders and Execution') : '<span class="mut">none</span>'],
        ['Product', esc(d.product) + ' <span class="mut">' + esc(d.instrument || '') + '</span>'],
        ['Direction', esc(d.direction || '')],
        ['Counterparty', esc(d.cpty_name) + ' <span class="mut">' + esc(d.cpty_id) + ', ' + esc(d.cpty_type || '') + '</span>'],
        d.issuer ? ['Issuer', esc(d.issuer)] : null,
        ['Desk and book', esc(d.desk) + ' <span class="mut">' + esc(d.book) + '</span>'], ['Trader', esc(d.trader)],
        ['Notional', money(d.notional, d.ccy) + (d.ccy !== 'USD' && d.product !== 'Future' ? ' <span class="mut">USD ' + HG.num(d.notional_usd, 0) + '</span>' : '')],
        ['Order price', esc(d.price_display)],
        ['Received', esc(ts(d.received_at))], ['Checked', esc(ts(d.checked_at))]
      ].filter(Boolean));
      if (d.actions && d.actions.length) {
        h += '<div class="e-sub">Decisions</div>' + d.actions.map(function(a){
          return '<div class="e-log"><b>' + esc(ts(a.sim_ts)) + '</b> ' + esc(a.action) + ' by ' + esc(a.author) + (a.comment ? ': ' + esc(a.comment) : '') + '</div>'; }).join('');
      }
      box.innerHTML = h;
      box.querySelectorAll('button[data-a]').forEach(function(bt){ bt.addEventListener('click', function(){ act(d.order_id, bt.dataset.a); }); });
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function act(id, a){
    var who = (S.el.querySelector('#ep_who') || {}).value || '', cmt = (S.el.querySelector('#ep_cmt') || {}).value || '';
    try { if (who) localStorage.setItem('hg_user', who); } catch (x) {}
    if (a === 'reject' && !confirm('Reject order ' + id + '?')) return;
    HG.post('/api/pretrade/' + a, {order_id: id, author: who, comment: cmt}).then(function(){
      HG.toast('Order ' + id + ': ' + {override: 'overridden', reject: 'rejected', review: 'reviewed'}[a], a === 'reject' ? 'bad' : 'ok');
      load();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function badgeOnly(){ HG.api('/api/pretrade/list', {outcome: 'Open blocked'}).then(function(d){ badgeFrom(d.kpis); }).catch(function(){}); }
  var bt = null;
  HG.on(null, function(ev){
    if (S.el) return;
    if (ev.kind === 'pretrade' || ev.kind === 'trade' || ev.kind === 'amend') { clearTimeout(bt); bt = setTimeout(badgeOnly, 900); }
  });
  setTimeout(badgeOnly, 1600);

  HG.register({id: 'pretrade', title: 'Pre-trade checks', group: 'Front office and risk', order: 10,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.kind === 'pretrade' || ev.kind === 'trade' || ev.kind === 'amend' || ev.kind === 'limit_change') soon(); },
    onClock: function(c){
      var m = String(c.now).slice(11, 16);
      if (m !== S.lastMin && S.el && !S.el.closest('.scr').hidden && c.running) { S.lastMin = m; if (+m.slice(3) % 2 === 0) soon(); }
    }
  });
})();
