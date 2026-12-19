/* Lifecycle calendar (stream C): payments, fixings, value dates, coupons, maturities and futures last trading days from
   the live day, with today's rate publications shown as published, expected or missing against the clock. */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {f: {days: '3', type: '', q: '', today: ''}, sel: null, data: null};

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>Window</label><select data-f="days">' + C.opt([['1', '1 day'], ['3', '3 days'], ['7', '7 days'], ['30', '30 days'], ['60', '60 days'], ['90', '90 days'], ['120', '120 days']], '3') + '</select>' +
        '<label>Type</label><select data-f="type"></select>' +
        '<input data-f="q" type="search" placeholder="Search trade, counterparty, index" size="26">' +
        '<label><input type="checkbox" data-f="today"> Today only</label>' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div>' +
        '<div class="panel"><div class="ph">Rate publications today (times in ET)<span class="sp"></span><span class="mut ctime"></span></div><div class="pb brd"></div></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Upcoming events</div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Detail</div><div class="pb det"><div class="mut">Select an event.</div></div></div></div></div>';
    el.querySelector('.hgbar').addEventListener('change', function(e){
      var f = e.target.dataset.f; if (!f) return;
      S.f[f] = e.target.type === 'checkbox' ? (e.target.checked ? '1' : '') : e.target.value; ctl.run();
    });
    el.querySelector('[data-f=q]').addEventListener('input', C.debounce(function(e){ S.f.q = e.target.value; ctl.run(); }, 350));
    el.querySelector('.brd').addEventListener('click', function(e){
      var b = e.target.closest('button[data-hold]'); if (!b) return;
      var hold = b.dataset.hold === '1';
      if (hold && !confirm('Hold back this publication to simulate a late fixing? It shows as missing 15 minutes after its time.')) return;
      HG.post('/api/calendar/fixing_hold', {index: b.dataset.idx, rate_date: b.dataset.rd, hold: hold})
        .then(function(){ HG.toast(hold ? 'Publication held back' : 'Publication released', 'ok'); ctl.run(); }).catch(function(x){ HG.toast(x.message, 'bad'); });
    });
  }

  function stTone(s){ return s === 'published' ? 'ok' : s === 'missing' ? 'bad' : s === 'awaiting' || s === 'expected' || s === 'due today' ? 'warn' : s === 'settled' ? 'ok' : 'mut'; }

  function load(el){
    var p = {days: S.f.days}; if (S.f.type) p.type = S.f.type; if (S.f.q) p.q = S.f.q;
    return HG.api('/api/calendar/events', p).then(function(d){ S.data = d; render(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  function render(el, d){
    var k = d.kpis;
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Events in window', value: k.events, sub: C.ds(d.from_) + ' to ' + C.ds(d.to)},
      {label: 'Today', value: k.today, tone: 'info'},
      {label: 'Next 7 days', value: k.next7},
      {label: 'Fixings published', value: k.fixings_published + ' of ' + k.fixings_due, tone: k.fixings_published === k.fixings_due ? 'ok' : 'warn'},
      {label: 'Fixings missing', value: k.fixings_missing, tone: k.fixings_missing ? 'bad' : 'ok'},
      {label: 'Cash in, USD', value: HG.num(k.usd_in, 0), tone: 'ok'},
      {label: 'Cash out, USD', value: HG.num(k.usd_out, 0), tone: 'bad'}]);
    HG.count('calendar', k.fixings_missing || '', k.fixings_missing ? 'bad' : 'ok');
    el.querySelector('[data-f=type]').innerHTML = C.opt(d.types, S.f.type, 'All');
    el.querySelector('.ctime').textContent = 'clock ' + HG.hm(d.now);
    var bf = C.fresh(S.bsig = S.bsig || {}, d.board, 'index', function(b){ return b.status; });
    HG.table(el.querySelector('.brd'), {rows: d.board, key: 'index', fresh: bf, empty: 'No fixing needed today.', cols: [
      {k: 'index', label: 'Index', fmt: function(b){ return '<b>' + esc(b.index) + '</b>'; }},
      {k: 'kind', label: 'Kind'},
      {k: 'rate_date', label: 'Rate for', fmt: function(b){ return esc(C.ds(b.rate_date)); }},
      {k: 'publish_at', label: 'Published at', fmt: function(b){ return esc(HG.hm(b.publish_at)); }},
      {k: 'status', label: 'Status', fmt: function(b){ return C.tag(b.status, stTone(b.status)) + (b.held ? ' ' + C.tag('held back', 'bad') : ''); }},
      {k: 'fixing_pct', label: 'Rate %', fmt: function(b){ return b.fixing_pct == null ? '' : HG.num(b.fixing_pct, 4); }},
      {k: 'trades', label: 'Trades', fmt: function(b){ return b.trades.length + ': ' + C.trades(b.trades.slice(0, 3)) + (b.trades.length > 3 ? ' ...' : ''); }},
      {k: 'admin', label: 'Administrator', fmt: function(b){ return '<span title="' + esc(b.rule) + '">' + esc(b.admin) + '</span>'; }},
      {k: 'held', label: '', fmt: function(b){ return '<button type="button" class="btn" data-hold="' + (b.held ? '0' : '1') + '" data-idx="' + esc(b.index) +
        '" data-rd="' + esc(b.rate_date) + '" title="Demo control: simulate a late publication">' + (b.held ? 'Release' : 'Hold') + '</button>'; }}]});
    var rows = S.f.today ? d.events.filter(function(e){ return String(e.date).slice(0, 10) === String(d.now).slice(0, 10); }) : d.events;
    el.querySelector('.cnt').textContent = rows.length + ' events';
    var fresh = C.fresh(S, rows, 'key', function(e){ return e.status; });
    var last = null;
    rows.forEach(function(e){ e._first = e.date !== last; last = e.date; });
    HG.table(el.querySelector('.lst'), {rows: rows, key: 'key', selected: S.sel, fresh: fresh, empty: 'No event in the window.',
      onRow: function(r){ S.sel = r.key; render(el, S.data); detail(el, r); }, cols: [
      {k: 'date', label: 'Date', fmt: function(e){ return e._first ? '<b>' + esc(C.wd(e.date) + ' ' + C.ds(e.date)) + '</b>' : ''; }},
      {k: 'time', label: 'ET', fmt: function(e){ return esc(e.time || ''); }},
      {k: 'type', label: 'Type'},
      {k: 'trade_id', label: 'Trade', fmt: function(e){ return e.trade_id ? HG.link('trade', e.trade_id) + (e.trades && e.trades.length > 1 ? ' <span class="mut">+' + (e.trades.length - 1) + '</span>' : '') : ''; }},
      {k: 'cpty', label: 'Counterparty or source'},
      {k: 'amount', label: 'Amount', fmt: function(e){ return e.amount == null || e.type === 'Futures last trading day' ? '' : C.amt(e.ccy, e.amount); }},
      {k: 'amount_usd', label: 'USD', num: 0},
      {k: 'status', label: 'Status', fmt: function(e){ return C.tag(e.status, stTone(e.status)) + (e.fixing_pct != null ? ' ' + HG.num(e.fixing_pct, 4) + '%' : '') +
        (e.msg_id ? ' ' + HG.link('msg', e.msg_id, 'msg') : ''); }},
      {k: 'desc', label: 'Description', cls: 'wrap'}]});
    if (S.sel) { var r = rows.filter(function(x){ return x.key === S.sel; })[0]; if (r) detail(el, r); }
  }

  function detail(el, e){
    var h = '<div class="ctitle big">' + esc(e.type) + ' ' + esc(C.wd(e.date) + ' ' + C.d(e.date)) + (e.time ? ' ' + esc(e.time) + ' ET' : '') + '</div>' +
      HG.kv([['Status', C.tag(e.status, stTone(e.status))], ['Reference', esc(e.ref)], ['Product', esc(e.product || '')], ['Book', esc(e.book || '')],
             ['Counterparty or source', esc(e.cpty || '')], ['Amount', e.amount == null ? '' : C.amt(e.ccy, e.amount)],
             ['Direction', esc(e.direction || '')], ['USD equivalent', e.amount_usd == null ? '' : HG.num(e.amount_usd, 2)],
             ['Rate', e.fixing_pct == null ? '' : HG.num(e.fixing_pct, 4) + '%'], ['Description', esc(e.desc || '')],
             ['Payment message', e.msg_id ? HG.link('msg', e.msg_id) : '']]) +
      '<div class="csub">Trades</div><div>' + C.trades(e.trades || (e.trade_id ? [e.trade_id] : [])) + '</div>';
    if (e.type === 'Rate fixing') h += '<div class="cnote mut">Overnight indices compound daily: a rate is needed for each business day of an open period and is ' +
      'published the next business day. A fixing still absent 15 minutes after its time is raised in the exceptions queue.</div>';
    el.querySelector('.det').innerHTML = h;
  }

  var ctl = C.live({build: build, load: load, every: 6000,
    relevant: function(ev){ return ['fixing', 'trade', 'message', 'amend', 'payment'].indexOf(ev.kind) >= 0; }});
  HG.register({id: 'calendar', title: 'Lifecycle calendar', group: 'Middle office', order: 45,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ HG.api('/api/calendar/fixings').then(function(b){
    var miss = b.filter(function(x){ return x.status === 'missing'; }).length;
    HG.count('calendar', miss || '', miss ? 'bad' : 'ok'); }).catch(function(){}); });
})();
