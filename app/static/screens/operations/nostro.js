/* Cash account (nostro) reconciliation (stream B): statement entries against expected cash and the ledger's nostro lines,
   by account and day. API: /api/nostro/list, /api/nostro/row. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'nostro';
  var S = {data: null, sel: null, sigs: null, fresh: {}, f: {acct: '', day: '', status: '', q: ''}};
  var LAB = {payment: 'Payment', margin: 'Futures margin', ledger: 'Ledger only', unknown: 'Not expected'};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar">' +
      '<label>Account <select data-f="acct"></select></label><label>Day <select data-f="day"></select></label>' +
      '<label>Status <select data-f="status"></select></label>' +
      '<input type="search" data-f="q" placeholder="Reference, trade, details" size="24"><span class="sp"></span><span class="bsub" data-r="run"></span></div>' +
      '<div class="hgbody"><div data-r="kpi"></div>' +
      '<div class="bgrid"><div class="panel"><div class="ph">Totals by account</div><div class="pb" data-r="tot"></div></div>' +
      '<div class="panel"><div class="ph">Aging of open breaks</div><div class="pb" data-r="age"></div></div></div>' +
      '<div class="panel"><div class="ph">By account and day<span class="sp"></span><span class="bsub">statement net against the ledger nostro net</span></div><div class="pb bmaxh" data-r="days"></div></div>' +
      '<div class="hgsplit"><div class="panel"><div class="ph">Reconciliation lines<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="det"><div class="mut">Select a line.</div></div></div></div></div>';
    el.querySelector('.hgsplit').dataset.cols = 'minmax(0,1.75fr) 8px minmax(470px,1fr)';
    el.querySelectorAll('[data-f]').forEach(function(x){
      x.addEventListener(x.tagName === 'INPUT' ? 'input' : 'change', function(){ S.f[x.dataset.f] = x.value; render(el); });
    });
  }

  function load(el){
    return HG.api('/api/nostro/list').then(function(d){
      var fr = B.fresh(S.sigs, d.rows, 'row_id', function(x){ return x.status + '|' + x.stmt_amount + '|' + x.exp_amount; });
      S.fresh = fr.fresh; S.sigs = fr.sigs; S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var f = S.f, k = d.kpis;
    el.querySelector('[data-f="acct"]').innerHTML = B.opt([['', 'All']].concat(d.accounts.map(function(a){ return [a.account_id, a.ccy + ' ' + a.account_id]; })), f.acct);
    el.querySelector('[data-f="day"]').innerHTML = B.opt([['', 'All days']].concat(d.days.slice().reverse().map(function(x){ return [x, B.d(x) + (x === d.today ? ' (today)' : '')]; })), f.day);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All'], ['breaks', 'Open breaks'], 'matched', 'amount difference', 'date difference', 'ledger difference',
      'unmatched on the statement', 'expected but missing', 'awaiting statement', 'resolved'], f.status);
    r(el, 'run').innerHTML = d.run.ran ? 'Statements of ' + esc(B.d(d.today)) + ' received 18:30, today reconciled' : 'Today: statements arrive at 18:30, the day runs then';
    HG.kpis(r(el, 'kpi'), [
      {label: 'Lines reconciled', value: k.lines, tone: 'info'}, {label: 'Matched', value: k.matched, tone: 'ok'},
      {label: 'Open breaks', value: k.breaks, tone: k.breaks ? 'bad' : 'ok'}, {label: 'Breaks, USD', value: HG.num(k.break_usd, 2), tone: k.break_usd ? 'bad' : ''},
      {label: 'Oldest break', value: k.breaks ? k.oldest + ' bd' : '', tone: k.oldest ? 'warn' : ''},
      {label: 'Awaiting statement', value: k.awaiting, tone: k.awaiting ? 'warn' : '', sub: d.run.ran ? '' : 'today, until 18:30'}]);
    HG.table(r(el, 'tot'), {key: 'account_id', rows: d.totals, onRow: function(x){ S.f.acct = x.account_id; render(el); }, selected: f.acct, cols: [
      {k: 'ccy', label: 'Ccy'}, {k: 'account_id', label: 'Account'}, {k: 'lines', label: 'Lines', num: 0}, {k: 'matched', label: 'Matched', num: 0},
      {label: 'Breaks', fmt: function(x){ return x.breaks ? '<span class="neg">' + x.breaks + '</span>' : '0'; }}, {k: 'break_amount', label: 'Break amount', num: 2},
      {k: 'break_usd', label: 'Break, USD', num: 2}, {label: 'Oldest', fmt: function(x){ return x.oldest == null ? '' : x.oldest + ' bd'; }}]});
    HG.table(r(el, 'age'), {rows: d.aging, cols: [{k: 'bucket', label: 'Age (business days)'}, {label: 'Open breaks', fmt: function(x){ return x.n ? '<b class="neg">' + x.n + '</b>' : '0'; }}]});
    var days = d.by_day.filter(function(x){ return (!f.acct || x.account_id === f.acct) && (!f.day || x.day === f.day); }).slice().reverse();
    HG.table(r(el, 'days'), {rows: days, onRow: function(x){ S.f.day = x.day; S.f.acct = x.account_id; S.f.status = ''; render(el); }, cols: [
      {label: 'Day', fmt: function(x){ return esc(B.d(x.day)); }}, {k: 'ccy', label: 'Ccy'}, {k: 'account_id', label: 'Account'},
      {label: 'Statement', fmt: function(x){ return x.statement_msg && x.statement_visible ? HG.link('msg', x.statement_msg) : '<span class="mut">' + esc(x.statement_at ? 'due ' + HG.hm(x.statement_at) : 'none') + '</span>'; }},
      {k: 'entries', label: 'Entries', num: 0}, {k: 'statement', label: 'Statement net', num: 2}, {k: 'expected', label: 'Expected net', num: 2},
      {k: 'ledger', label: 'Ledger net', num: 2}, {label: 'Statement less ledger', fmt: function(x){ return x.stmt_vs_ledger == null ? '' : (Math.abs(x.stmt_vs_ledger) < 0.011 ? '0.00' : '<span class="neg">' + B.money(x.stmt_vs_ledger) + '</span>'); }},
      {label: 'Status', fmt: function(x){ return B.badge(x.status) + (x.breaks ? ' <b class="neg">' + x.breaks + '</b>' : ''); }}]});
    var q = (f.q || '').toLowerCase();
    var OPEN = ['amount difference', 'date difference', 'ledger difference', 'unmatched on the statement', 'expected but missing'];
    var rows = d.rows.filter(function(x){
      if (f.acct && x.account_id !== f.acct) return false;
      if (f.day && x.day !== f.day) return false;
      if (f.status === 'breaks' && OPEN.indexOf(x.status) < 0) return false;
      if (f.status && f.status !== 'breaks' && x.status !== f.status) return false;
      if (q && [x.ref, x.trade_id, x.info, x.entry_id, x.uetr].join(' ').toLowerCase().indexOf(q) < 0) return false;
      return true;
    }).slice().reverse();
    rows.sort(function(a, b){ return (OPEN.indexOf(b.status) >= 0) - (OPEN.indexOf(a.status) >= 0); });
    r(el, 'n').textContent = rows.length + ' of ' + d.rows.length + ' lines';
    HG.table(r(el, 'list'), {key: 'row_id', rows: rows, selected: S.sel, fresh: S.fresh,
      empty: f.status === 'breaks' ? 'No open break in this selection.' : 'No line in this selection.',
      onRow: function(x){ S.sel = x.row_id; render(el); detail(el, x.row_id); }, cols: [
      {label: 'Day', fmt: function(x){ return esc(B.d(x.day)); }}, {k: 'ccy', label: 'Ccy'}, {label: 'Type', fmt: function(x){ return esc(LAB[x.kind] || x.kind); }},
      {k: 'ref', label: 'Reference'}, {label: 'Trade', fmt: function(x){ return x.trade_id ? HG.link('trade', x.trade_id) : esc(x.cpty || ''); }},
      {k: 'stmt_amount', label: 'Statement', num: 2}, {k: 'exp_amount', label: 'Expected', num: 2}, {k: 'ledger_amount', label: 'Ledger', num: 2},
      {label: 'Difference', fmt: function(x){ return x.diff && Math.abs(x.diff) > 0.011 ? '<span class="neg">' + B.money(x.diff) + '</span>' : ''; }},
      {label: 'Status', fmt: function(x){ return B.badge(x.status) + (x.pending ? ' <span class="hgb warn">proposal pending</span>' : ''); }}, {label: 'Age', fmt: function(x){ return x.age == null ? '' : x.age + ' bd'; }}]});
  }

  function detail(el, id, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/nostro/row', {id: id}).then(function(x){
      if (S.sel !== id) return;
      var e = x.entry;
      var h = '<div class="bhead">' + B.badge(x.status) + ' <b>' + esc(x.ccy + ' ' + x.account_id) + '</b> ' + esc(B.d(x.day)) + '</div>';
      h += HG.kv([['Reference', esc(x.ref || '')], ['Details', esc(x.info || '')], ['Trade', x.trade_id ? HG.link('trade', x.trade_id) : esc((x.trades || []).join(', '))],
        ['Statement amount', B.money(x.stmt_amount)], ['Expected amount', B.money(x.exp_amount)], ['Ledger nostro', B.money(x.ledger_amount) + (x.shared ? ' (shown on the first line of the trade)' : '')],
        ['Difference', x.diff ? '<span class="neg">' + B.money(x.diff) + '</span>' : ''], ['Ledger less expected', x.ledger_diff ? B.money(x.ledger_diff) : ''],
        ['Value date, statement', esc(B.d(x.stmt_value_date))], ['Value date, expected', esc(B.d(x.exp_value_date))],
        ['Statement', x.statement_msg ? HG.link('msg', x.statement_msg) : '<span class="mut">not received</span>'], ['Age', x.age == null ? '' : x.age + ' business day(s)']]);
      if (e) h += '<div class="bsec">Statement entry ' + esc(e.entry_id) + '</div>' + HG.kv([['Booked', esc(B.d(e.booking_date))], ['Credit or debit', esc(e.cdt_dbt)],
        ['Servicer reference', esc(e.acct_svcr_ref)], ['EndToEndId', esc(e.end_to_end_id)], ['UETR', esc(e.uetr || '')], ['Agent', esc(e.counterparty_agent || '')], ['Code', esc(e.bank_tx_code || '')]]);
      h += '<div class="bsec">Ledger nostro lines</div>' + (x.ledger.length ? '<div class="hgtw"><table class="hgt"><tbody>' + x.ledger.map(function(l){
        return '<tr><td class="l">' + esc(l.line_id) + '</td><td class="l">' + esc(l.book) + '</td><td class="l">' + esc(l.account) + '</td><td class="r">' + B.money(l.amount_txn) + '</td><td class="l">' + esc(l.description) + '</td></tr>'; }).join('') + '</tbody></table></div>' : '<div class="mut">None.</div>');
      if (x.kind === 'payment') h += '<div class="bsec">Payment messages</div>' + B.msgs(x.messages);
      var old = box.querySelector('[data-r="rday"]');
      h += '<div data-r="rday"></div>';
      var nd = document.createElement('div'); nd.innerHTML = h;
      if (old && quiet) nd.querySelector('[data-r="rday"]').replaceWith(old);
      box.innerHTML = ''; while (nd.firstChild) box.appendChild(nd.firstChild);
      if (window.HGRecon) HGRecon.render(box.querySelector('[data-r="rday"]'), x, function(){ load(el); });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ev.kind === 'message' || ev.kind === 'amend' || ev.kind === 'recon'; }});
  HG.register({id: ID, title: 'Nostro reconciliation', group: 'Operations', order: 30, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/nostro/summary');
})();
