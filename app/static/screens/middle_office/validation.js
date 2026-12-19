/* Trade validation (stream A): the middle-office queue of the trades booked on the live day, with the checks of each trade,
   automatic validation when every check passes, and approve, reject or return to the desk for the others.
   API: GET /api/validation/list, GET /api/validation/trade?id=, POST /api/validation/approve|reject|return */
(function(){
  if (!window.HG) return;
  var S = {el: null, sel: null, rows: [], fresh: {}, seen: null, timer: null, lastMin: null, busy: false};
  var esc = HG.esc;

  function money(v, ccy){ return v == null ? '' : (ccy ? esc(ccy) + ' ' : '') + HG.num(v, 0); }
  function age(r){
    if (r.status === 'Validated' && r.minutes_to_validate != null) return HG.num(r.minutes_to_validate, 0) + ' min to validate';
    if (r.age_minutes != null) return HG.num(r.age_minutes, 0) + ' min waiting';
    return r.history ? 'history' : '';
  }
  function checksCell(r){
    if (!r.checks_run && r.history) return '<span class="mut">not run</span>';
    return r.n_failed ? '<span class="hgb bad">' + r.n_failed + ' failed</span>' : '<span class="hgb ok">all pass</span>';
  }
  function statusCell(r){ return HG.badge(r.status) + (r.overdue ? ' <span class="hgb bad">over 30 min</span>' : ''); }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar">' +
        '<label for="av_scope">Trades</label><select id="av_scope"><option value="today">Booked today</option><option value="history">Before today (history)</option><option value="all">All</option></select>' +
        '<label for="av_status">Status</label><select id="av_status"><option>All</option><option>Pending</option><option>Failed checks</option><option>Overdue</option>' +
          '<option>Validated</option><option>Returned to desk</option><option>Rejected</option></select>' +
        '<label for="av_prod">Product</label><select id="av_prod"><option value="">All</option></select>' +
        '<input id="av_q" type="search" placeholder="Trade, counterparty, book" aria-label="Search">' +
        '<span class="sp"></span><span class="mut" id="av_cnt"></span><button type="button" class="btn" id="av_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="av_kpi"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Validation queue<span class="sp"></span><span class="mut" id="av_now"></span></div><div class="pb" id="av_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Trade checks</div><div class="pb" id="av_det"><div class="mut">Select a trade to see its checks.</div></div></div></div>' +
      '</div>';
    ['av_scope', 'av_status', 'av_prod'].forEach(function(id){ el.querySelector('#' + id).addEventListener('change', load); });
    var qt = null;
    el.querySelector('#av_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#av_ref').addEventListener('click', load);
  }

  function params(){
    var p = {scope: S.el.querySelector('#av_scope').value, status: S.el.querySelector('#av_status').value};
    var pr = S.el.querySelector('#av_prod').value; if (pr) p.product = pr;
    var q = S.el.querySelector('#av_q').value.trim(); if (q) p.q = q;
    return p;
  }

  function load(){
    if (!S.el || S.busy) return;
    S.busy = true;
    HG.api('/api/validation/list', params()).then(function(d){
      S.busy = false;
      var ids = {};
      d.rows.forEach(function(r){ r.checks_run = !r.history || params().scope !== 'history'; ids[r.trade_id] = 1; });
      if (S.seen) d.rows.forEach(function(r){ if (!S.seen[r.trade_id + r.status]) S.fresh[r.trade_id] = true; });
      S.seen = {}; d.rows.forEach(function(r){ S.seen[r.trade_id + r.status] = 1; });
      S.rows = d.rows;
      kpis(d.kpis);
      var ps = S.el.querySelector('#av_prod');
      if (ps.options.length <= 1) {
        var seen = {};
        d.rows.forEach(function(r){ if (!seen[r.product]) { seen[r.product] = 1; var o = document.createElement('option'); o.textContent = r.product; ps.appendChild(o); } });
      }
      S.el.querySelector('#av_cnt').textContent = d.rows.length + ' trades';
      S.el.querySelector('#av_now').textContent = 'as of ' + HG.hm(d.now);
      table();
      if (S.sel) detail(S.sel, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
    }).catch(function(e){ S.busy = false; S.el.querySelector('#av_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(k){
    HG.kpis(S.el.querySelector('#av_kpi'), [
      {label: 'Booked today', value: String(k.booked), tone: 'info'},
      {label: 'Pending', value: String(k.pending), tone: k.pending ? 'warn' : 'ok', sub: k.overdue ? k.overdue + ' over 30 minutes' : 'none over 30 minutes'},
      {label: 'Failed checks', value: String(k.failed), tone: k.failed ? 'bad' : 'ok'},
      {label: 'Validated today', value: String(k.validated), tone: 'ok', sub: k.rejected ? k.rejected + ' rejected' : ''},
      {label: 'Average time to validate', value: k.avg_minutes == null ? 'n/a' : HG.num(k.avg_minutes, 1) + ' min'}
    ]);
    HG.count('validation', k.pending, k.failed || k.overdue ? 'bad' : (k.pending ? 'warn' : 'ok'));
  }

  function table(){
    HG.table(S.el.querySelector('#av_tbl'), {
      key: 'trade_id', selected: S.sel, fresh: S.fresh, empty: 'No trade in this view yet. Trades enter the queue as they are booked.',
      cols: [
        {k: 'trade_time', label: 'Booked', fmt: function(r){ return esc((r.history ? String(r.trade_date).slice(5) + ' ' : '') + r.trade_time); }},
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id); }},
        {k: 'product', label: 'Product'},
        {k: 'cpty_name', label: 'Counterparty'},
        {k: 'book', label: 'Book'},
        {k: 'notional', label: 'Notional', num: 0, fmt: function(r){ return money(r.notional, r.ccy); }},
        {k: 'price', label: 'Price'},
        {k: 'n_failed', label: 'Checks', fmt: checksCell},
        {k: 'status', label: 'Status', fmt: statusCell},
        {k: 'age', label: 'Time', fmt: function(r){ return esc(age(r)); }}
      ],
      rows: S.rows,
      onRow: function(r){ S.sel = r.trade_id; table(); detail(r.trade_id); }
    });
  }

  function detail(id, quiet){
    var box = S.el.querySelector('#av_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading ' + esc(id) + '...</div>';
    HG.api('/api/validation/trade', {id: id}).then(function(d){
      var t = d.terms, open = d.status === 'Pending' || d.status === 'Returned to desk';
      var h = '<div class="a-head">' + HG.link('trade', d.trade_id) + ' ' + statusCell(d) +
        (d.decided_by ? ' <span class="mut">by ' + esc(d.decided_by) + (d.decided_at ? ' at ' + esc(HG.hm(d.decided_at)) : '') + '</span>' : '') + '</div>';
      h += '<table class="hgt a-checks"><thead><tr><th class="l">Check</th><th class="l">Result</th><th class="l">Reason</th></tr></thead><tbody>' +
        (d.checks || []).map(function(c){
          return '<tr class="' + (c.ok ? '' : 'fail') + '"><td class="l">' + esc(c.label) + '</td><td class="l">' + (c.ok ? '<span class="hgb ok">pass</span>' : '<span class="hgb bad">fail</span>') +
            '</td><td class="l wrap">' + esc(c.reason) + '</td></tr>'; }).join('') + '</tbody></table>';
      if (open) {
        h += '<div class="a-act"><input type="text" id="av_who" placeholder="Your name" value="' + esc(localName()) + '" aria-label="Your name">' +
          '<input type="text" id="av_cmt" placeholder="Comment (optional)" aria-label="Comment">' +
          '<button type="button" class="btn pri" data-a="approve">Approve</button><button type="button" class="btn" data-a="return">Return to desk</button>' +
          '<button type="button" class="btn danger" data-a="reject">Reject</button></div>';
        if (!d.n_failed) h += '<div class="mut">All checks pass: validated automatically ' + esc(d.auto_delay_minutes) + ' minutes after booking unless a person decides first.</div>';
      }
      h += '<div class="a-sub">Key terms</div>' + HG.kv([
        ['Product', esc(t.product) + ' <span class="mut">' + esc(t.instrument || '') + '</span>'],
        ['Direction', esc(t.direction || '')], ['Counterparty', esc(t.counterparty) + ' <span class="mut">' + esc(t.cpty_id) + '</span>'],
        t.executing ? ['Executing broker', esc(t.executing)] : null, t.cleared_at ? ['Cleared at', esc(t.cleared_at)] : null,
        ['Book', esc(t.book) + ' <span class="mut">' + esc(t.desk) + '</span>'], ['Booked', esc(t.trade_date + ' ' + t.trade_time) + ' <span class="mut">' + esc(t.channel || '') + '</span>'],
        ['Notional', money(t.notional, t.ccy) + (t.notional2 ? ' / ' + money(t.notional2, t.ccy2) : '')], ['Price', esc(t.price)],
        ['Value date', esc(t.value_date)], ['Maturity', esc(t.maturity)], ['Day-one P&L (USD)', HG.num(t.day_one_pnl_usd)],
        ['Sales margin', esc(t.margin || '')], t.uti ? ['UTI', esc(t.uti)] : null
      ].filter(Boolean));
      if (d.actions && d.actions.length) {
        h += '<div class="a-sub">Decisions</div>' + d.actions.map(function(a){
          return '<div class="a-log"><b>' + esc(HG.hm(a.sim_ts)) + '</b> ' + esc(a.action) + ' by ' + esc(a.author) + (a.comment ? ': ' + esc(a.comment) : '') + '</div>'; }).join('');
      }
      box.innerHTML = h;
      box.querySelectorAll('button[data-a]').forEach(function(b){ b.addEventListener('click', function(){ act(d.trade_id, b.dataset.a); }); });
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function localName(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function act(id, a){
    var who = (S.el.querySelector('#av_who') || {}).value || '', cmt = (S.el.querySelector('#av_cmt') || {}).value || '';
    try { if (who) localStorage.setItem('hg_user', who); } catch (x) {}
    if (a === 'reject' && !confirm('Reject trade ' + id + '?')) return;
    HG.post('/api/validation/' + a, {trade_id: id, author: who || undefined, comment: cmt}).then(function(r){
      HG.toast('Trade ' + id + ': ' + {approve: 'approved', reject: 'rejected', 'return': 'returned to the desk'}[a], a === 'approve' ? 'ok' : 'bad');
      load();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function badgeOnly(){
    HG.api('/api/validation/list', {scope: 'today', status: 'Pending'}).then(function(d){
      var k = d.kpis; HG.count('validation', k.pending, k.failed || k.overdue ? 'bad' : (k.pending ? 'warn' : 'ok'));
    }).catch(function(){});
  }
  var bt = null;
  HG.on(null, function(ev){
    if (S.el) return;                                       // the mounted screen refreshes itself
    if (ev.kind === 'trade' || ev.kind === 'validation' || ev.kind === 'amend') { clearTimeout(bt); bt = setTimeout(badgeOnly, 800); }
  });
  setTimeout(badgeOnly, 1500);

  HG.register({id: 'validation', title: 'Trade validation', group: 'Middle office', order: 10,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){
      if (ev.kind === 'trade' || ev.kind === 'validation' || ev.kind === 'amend' || ev.kind === 'limit_change' || ev.kind === 'onboarding') soon();
    },
    onClock: function(c){
      var m = String(c.now).slice(11, 16);
      if (m !== S.lastMin && S.el && !S.el.closest('.scr').hidden && c.running) { S.lastMin = m; if (+m.slice(3) % 2 === 0) soon(); }
    }
  });
})();
