/* Settlements (stream B): cash payments due by value date with cut-offs, status from the data and the clock, the cash
   ladder of the day, release and hold. API: /api/settle/list, /api/settle/item, POST /api/settle/release, /api/settle/hold. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'settlements';
  var S = {data: null, sel: null, sigs: null, fresh: {}, f: {day: '', ccy: '', status: '', dir: '', q: ''}, user: 'Payments operator'};

  function build(el){
    el.innerHTML = '<div class="hgbar">' +
      '<label>Value date <select data-f="day"></select></label>' +
      '<label>Currency <select data-f="ccy"></select></label>' +
      '<label>Status <select data-f="status"></select></label>' +
      '<label>Direction <select data-f="dir"><option value="">All</option><option>Pay</option><option>Receive</option></select></label>' +
      '<input type="search" data-f="q" placeholder="Trade, counterparty, reference" size="26">' +
      '<span class="sp"></span><span class="bcut" data-r="cut"></span></div>' +
      '<div class="hgbody"><div data-r="kpi"></div>' +
      '<div class="panel"><div class="ph">Cash ladder, today by account<span class="sp"></span><span class="bsub" data-r="lsub"></span></div><div class="pb" data-r="ladder"></div></div>' +
      '<div class="hgsplit"><div class="panel"><div class="ph">Payments due<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="det"><div class="mut">Select a payment.</div></div></div></div></div>';
    el.querySelectorAll('[data-f]').forEach(function(x){
      x.addEventListener(x.tagName === 'INPUT' ? 'input' : 'change', function(){ S.f[x.dataset.f] = x.value; render(el); });
    });
  }
  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }

  function load(el){
    return HG.api('/api/settle/list').then(function(d){
      var fr = B.fresh(S.sigs, d.rows, 'pay_id', function(x){ return x.status + '|' + (x.checks || []).length; });
      S.fresh = fr.fresh; S.sigs = fr.sigs; S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function dayLabel(d, today){
    if (d === today) return B.d(d) + ' (today)';
    return B.d(d) + (d < today ? ' (yesterday)' : '');
  }

  function render(el){
    var d = S.data; if (!d) return;
    var f = S.f;
    el.querySelector('[data-f="day"]').innerHTML = B.opt([['', 'All in the window']].concat(d.days.map(function(x){ return [x, dayLabel(x, d.today)]; })), f.day);
    el.querySelector('[data-f="ccy"]').innerHTML = B.opt([['', 'All']].concat(B.uniq(d.rows, 'ccy')), f.ccy);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All'], ['open', 'Open (not settled)'], 'scheduled', 'released', 'held', 'settled', 'failed', ['checks', 'With data checks']], f.status);
    r(el, 'cut').innerHTML = 'Cut-offs, NY time: ' + d.cutoffs.map(function(c){ return '<span class="' + (c.passed ? 'mut' : '') + '" title="' + esc(c.rail + ', ' + c.local) + '">' +
      esc(c.ccy + ' ' + c.ny) + (c.passed ? ' (passed)' : '') + '</span>'; }).join(' &middot; ');
    var k = d.kpis;
    HG.kpis(r(el, 'kpi'), [
      {label: 'Due today', value: k.due_today, tone: 'info', sub: 'USD in ' + HG.num(k.usd_in_today, 0) + ', out ' + HG.num(-k.usd_out_today, 0)},
      {label: 'Released', value: k.released, tone: k.released ? 'warn' : '', sub: 'sent, not yet settled'},
      {label: 'Settled today', value: k.settled, tone: 'ok'},
      {label: 'Held', value: k.held, tone: k.held ? 'warn' : ''},
      {label: 'At risk', value: k.at_risk, tone: k.at_risk ? 'warn' : '', sub: 'not released, cut-off within 30 min'},
      {label: 'Failed', value: k.failed, tone: k.failed ? 'bad' : 'ok', sub: 'past the cut-off, not settled'},
      {label: 'Data checks', value: k.checks, tone: k.checks ? 'bad' : 'ok', sub: 'payment, message, notice, SSI'}]);
    HG.table(r(el, 'ladder'), {key: 'account_id', rows: d.ladder, cols: [
      {k: 'ccy', label: 'Ccy'}, {k: 'account_id', label: 'Account'}, {label: 'Cut-off', fmt: function(x){ return esc(x.cutoff + ' NY (' + x.cutoff_local + ')'); }},
      {k: 'opening', label: 'Opening', num: 2}, {k: 'expected_in', label: 'Expected in', num: 2}, {k: 'expected_out', label: 'Expected out', num: 2},
      {k: 'futures_vm', label: 'Futures margin', num: 2, title: 'Futures variation margin from the sub-ledger, settled at the end of the day'},
      {k: 'projected_close', label: 'Projected close', num: 2}, {k: 'current', label: 'Booked so far', num: 2, title: 'Opening plus the payments with a booking notice'},
      {label: 'Statement close', fmt: function(x){ return x.statement_close == null ? '<span class="mut">18:30</span>' : HG.link('msg', x.statement_msg, B.money(x.statement_close)); }},
      {label: 'Difference', fmt: function(x){ return x.close_diff == null ? '' : (Math.abs(x.close_diff) < 0.01 ? B.badge('matched') : '<span class="neg">' + B.money(x.close_diff) + '</span>'); }},
      {label: 'Open', fmt: function(x){ return x.open ? '<b>' + x.open + '</b> of ' + x.n : (x.n ? '0 of ' + x.n : ''); }}]});
    r(el, 'lsub').textContent = 'projected close = opening + expected in and out + futures margin';
    var q = (f.q || '').toLowerCase();
    var rows = d.rows.filter(function(x){
      if (f.day && x.value_date !== f.day) return false;
      if (f.ccy && x.ccy !== f.ccy) return false;
      if (f.dir && x.direction !== f.dir) return false;
      if (f.status === 'open' && x.status === 'settled') return false;
      if (f.status === 'checks' && !(x.checks && x.checks.length)) return false;
      if (f.status && ['open', 'checks'].indexOf(f.status) < 0 && x.status !== f.status) return false;
      if (q && [x.trade_id, x.cpty_name, x.end_to_end_id, x.uetr, x.pay_id].join(' ').toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
    r(el, 'n').textContent = rows.length + ' of ' + d.rows.length + ', window ' + B.d(d.window[0]) + ' to ' + B.d(d.window[1]);
    HG.table(r(el, 'list'), {key: 'pay_id', rows: rows, selected: S.sel, fresh: S.fresh, empty: 'No payment in this selection.',
      onRow: function(x){ S.sel = x.pay_id; render(el); detail(el, x.pay_id); },
      cols: [
        {label: 'Value date', fmt: function(x){ return esc(B.d(x.value_date)); }}, {k: 'ccy', label: 'Ccy'},
        {label: 'Trade', fmt: function(x){ return HG.link('trade', x.trade_id); }}, {k: 'cpty_name', label: 'Counterparty'},
        {label: 'Kind', fmt: function(x){ return esc(x.kind + (x.mode !== 'Payment' ? ', ' + x.mode : '')); }},
        {k: 'amount', label: 'Amount', num: 2},
        {label: 'Cut-off', fmt: function(x){ return esc(HG.hm(x.cutoff)); }},
        {label: 'Status', fmt: function(x){ return B.badge(x.status) + (x.late ? ' ' + B.badge('late') : '') + (x.checks && x.checks.length ? ' <span class="neg" title="' + esc(x.checks.join('; ')) + '">&#9888; ' + x.checks.length + '</span>' : ''); }},
        {label: 'Message', fmt: function(x){ return x.pacs_id ? HG.link('msg', x.pacs_id, 'pacs') : (x.sese023_id ? HG.link('msg', x.sese023_id, 'sese.023') : ''); }}]});
  }

  function detail(el, id, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/settle/item', {id: id}).then(function(x){
      if (S.sel !== id) return;
      var h = '<div class="bhead">' + B.badge(x.status) + ' <b>' + esc(x.direction + ' ' + x.ccy + ' ' + HG.num(Math.abs(x.amount), 2)) + '</b> ' + esc(x.cpty_name) + '</div>';
      h += HG.kv([['Trade', HG.link('trade', x.trade_id) + ' ' + esc(x.product + ', ' + x.book)], ['Value date', esc(B.d(x.value_date))],
        ['Kind', esc(x.kind + ', ' + x.mode)], ['Rail and cut-off', esc(x.cutoff_label)],
        ['Released', esc(x.released_at ? B.dhm(x.released_at) + ' (' + x.released_by + ')' : '')], ['Settled', esc(x.settled_at ? B.dhm(x.settled_at) : '')],
        ['Held', esc(x.hold_reason || '')], ['EndToEndId', esc(x.end_to_end_id || '')], ['UETR', esc(x.uetr || '')],
        ['Statement entry', esc(x.entry_id || '')], ['Amount, USD', B.money(x.amount_usd)],
        ['SSI', x.ssi ? esc(x.ssi.agent_bic + (x.ssi.account ? ', ' + x.ssi.account : '') + ', ' + x.ssi.rail) : '<span class="neg">none</span>']]);
      if (x.checks && x.checks.length) h += '<div class="bwarn">' + x.checks.map(esc).join('<br>') + '</div>';
      h += '<div class="bsec">Messages</div>' + B.msgs(x.messages);
      if (x.status === 'held' || x.status === 'failed') h += x.hold_reason ? '<div class="bnote">While a payment is held, messages and notices after the hold are not counted as its release or settlement.</div>' : '';
      if (x.history && x.history.length) h += '<div class="bsec">Actions</div>' + x.history.map(function(a){ return '<div>' + esc(B.dhm(a.sim_ts) + ' ' + a.action + ' by ' + a.user_name + (a.reason ? ': ' + a.reason : '')) + '</div>'; }).join('');
      if (x.can_release || x.can_hold) {
        h += '<div class="bsec">Action</div><div class="hgform"><label>Your name</label><input data-a="user" value="' + esc(S.user) + '">' +
             '<label>Hold reason</label><input data-a="reason" placeholder="Required to hold"></div><div class="bact">' +
             (x.can_release ? '<button class="btn pri" data-a="release">Release</button>' : '') +
             (x.can_hold ? '<button class="btn danger" data-a="hold">Hold</button>' : '') + '</div>';
      } else if (x.direction === 'Pay' && x.mode === 'Payment' && x.status !== 'settled' && x.status !== 'failed') {
        h += '<div class="bnote">The payment message is sent: release and hold are closed.</div>';
      }
      box.innerHTML = h;
      box.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var u = box.querySelector('[data-a="user"]'), rs = box.querySelector('[data-a="reason"]');
          S.user = u && u.value || S.user;
          b.disabled = true;
          HG.post('/api/settle/' + b.dataset.a, {id: id, user: S.user, reason: rs ? rs.value : ''}).then(function(){
            HG.toast('Payment ' + (b.dataset.a === 'release' ? 'released' : 'held'), 'ok'); load(el);
          }).catch(function(e){ b.disabled = false; HG.toast(e.message, 'bad'); });
        });
      });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ev.kind === 'message' || ev.kind === 'payment' || ev.kind === 'amend' || ev.kind === 'trade'; }});
  HG.register({id: ID, title: 'Settlements', group: 'Operations', order: 20, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/settle/summary');
})();
