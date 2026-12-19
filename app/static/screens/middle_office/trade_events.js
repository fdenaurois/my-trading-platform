/* Trade Events (option exercises/expiries, trade nettings/compressions, expiries, early terminations, novations).
   API: /api/tradeevents/list, /api/tradeevents/summary, POST /api/tradeevents/act, POST /api/tradeevents/create. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'tradeevents';
  var S = {data: null, sel: null, type: '', status: '', q: '', user: 'Ops Desk', addOpen: false};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar">' +
      '<label>Type <select data-f="type"></select></label>' +
      '<label>Status <select data-f="status"></select></label>' +
      '<input data-f="q" type="search" placeholder="Search event, trade, counterparty" size="26">' +
      '<span class="sp"></span>' +
      '<button type="button" class="btn pri" data-a="toggle-add">+ Record trade event</button>' +
      '</div>' +
      '<div class="hgbody">' +
      '<div data-r="kpi"></div>' +
      '<div class="panel" data-r="addbox" hidden><div class="ph">Record trade event<span class="sp"></span><button type="button" class="btn" data-a="close-add">Close</button></div>' +
      '<div class="pb"><div class="hgform">' +
      '<label>Event type</label><select data-n="event_type"><option>Option Exercise</option><option>Option Expiry</option><option>Trade Netting</option><option>Trade Expiry</option><option>Early Termination</option><option>Novation</option><option>Upfront Premium Settlement</option></select>' +
      '<label>Trade ID(s)</label><input data-n="trade_ids" placeholder="e.g. IRS2612010001, IRS2612010002">' +
      '<label>Event date</label><input data-n="event_date" type="date" value="2026-12-15">' +
      '<label>Cash impact</label><input data-n="cash_impact" type="number" step="0.01" value="0">' +
      '<label>Summary</label><input data-n="summary" placeholder="Short description">' +
      '<label>Detail</label><textarea data-n="detail" rows="2" placeholder="Operational notes"></textarea>' +
      '</div><div style="margin-top:8px"><button type="button" class="btn pri" data-a="save-add">Create event</button></div></div></div>' +
      '<div class="hgsplit">' +
      '<div class="panel"><div class="ph">Trade events<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Event detail</div><div class="pb" data-r="det"><div class="mut">Select a trade event to inspect or action.</div></div></div>' +
      '</div></div>';

    el.querySelector('[data-f="type"]').addEventListener('change', function(){ S.type = this.value; load(el); });
    el.querySelector('[data-f="status"]').addEventListener('change', function(){ S.status = this.value; load(el); });
    el.querySelector('[data-f="q"]').addEventListener('input', function(){ S.q = this.value; load(el); });
    el.querySelector('[data-a="toggle-add"]').addEventListener('click', function(){ S.addOpen = !S.addOpen; r(el, 'addbox').hidden = !S.addOpen; });
    el.querySelector('[data-a="close-add"]').addEventListener('click', function(){ S.addOpen = false; r(el, 'addbox').hidden = true; });
    el.querySelector('[data-a="save-add"]').addEventListener('click', function(){
      var body = {};
      ['event_type', 'trade_ids', 'event_date', 'cash_impact', 'summary', 'detail'].forEach(function(k){
        body[k] = el.querySelector('[data-n="' + k + '"]').value;
      });
      HG.post('/api/tradeevents/create', body).then(function(res){
        HG.toast('Trade event ' + res.event_id + ' recorded', 'ok');
        S.addOpen = false; r(el, 'addbox').hidden = true; S.sel = res.event_id; load(el);
      }).catch(function(e){ HG.toast(e.message, 'bad'); });
    });
  }

  function load(el){
    var p = {};
    if (S.type) p.type = S.type;
    if (S.status) p.status = S.status;
    if (S.q) p.q = S.q;
    return HG.api('/api/tradeevents/list', p).then(function(d){
      S.data = d;
      render(el);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    el.querySelector('[data-f="type"]').innerHTML = B.opt([['', 'All']].concat(d.types.map(function(x){ return [x, x]; })), S.type);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All']].concat(d.statuses.map(function(x){ return [x, x]; })), S.status);
    HG.kpis(r(el, 'kpi'), [
      {label: 'Total events', value: k.total},
      {label: 'Pending / scheduled', value: k.pending, tone: k.pending ? 'warn' : 'ok'},
      {label: 'Executed', value: k.executed, tone: 'ok'},
      {label: 'Option events', value: k.options, tone: 'info'},
      {label: 'Trade nettings', value: k.netting, tone: 'info'},
      {label: 'Today (15 Dec)', value: k.today}
    ]);
    r(el, 'n').textContent = d.rows.length + ' events';
    HG.table(r(el, 'list'), {
      key: 'event_id', rows: d.rows, selected: S.sel,
      onRow: function(x){ S.sel = x.event_id; render(el); detail(el, x); },
      cols: [
        {k: 'event_id', label: 'ID'},
        {k: 'event_date', label: 'Date', fmt: function(x){ return esc(B.d(x.event_date)); }},
        {k: 'event_type', label: 'Event type'},
        {label: 'Trade(s)', fmt: function(x){ return x.trades.map(function(t){ return HG.link('trade', t); }).join(', '); }},
        {k: 'counterparty', label: 'Counterparty'},
        {k: 'ccy', label: 'Ccy'},
        {k: 'notional', label: 'Notional', num: 0},
        {k: 'cash_impact', label: 'Cash impact', num: 2},
        {label: 'Status', fmt: function(x){ return B.badge(x.status); }}
      ]
    });
    if (S.sel) {
      var cur = d.rows.find(function(x){ return x.event_id === S.sel; });
      if (cur) detail(el, cur);
    }
  }

  function detail(el, x){
    var box = r(el, 'det');
    var h = '<div class="bhead">' + B.badge(x.status) + ' <b>' + esc(x.event_id) + '</b> &mdash; ' + esc(x.event_type) + '</div>' +
      HG.kv([
        ['Event date', B.d(x.event_date)],
        ['Trades', x.trades.map(function(t){ return HG.link('trade', t); }).join(', ')],
        ['Counterparty', esc(x.counterparty)],
        ['Currency / Notional', esc(x.ccy) + ' ' + B.money(x.notional, 0)],
        ['Cash / fee impact', esc(x.ccy) + ' ' + B.money(x.cash_impact)],
        ['Owner', esc(x.owner || '')],
        ['Actioned', x.actioned_by ? esc(x.actioned_by + ' at ' + HG.dt(x.actioned_at)) : 'Not yet actioned']
      ]) +
      '<div class="bsec">Summary</div><div>' + esc(x.summary) + '</div>' +
      (x.detail ? '<div class="bsec">Operational detail</div><div class="mut">' + esc(x.detail) + '</div>' : '') +
      '<div class="bsec">Actions</div><div class="bact" style="display:flex;gap:6px;flex-wrap:wrap">' +
      (x.status !== 'executed' ? '<button type="button" class="btn pri" data-act="execute">Execute / Complete</button>' : '') +
      (x.status !== 'expired' && /Option|Expiry|Termination/i.test(x.event_type) ? '<button type="button" class="btn" data-act="expire">Mark Expired</button>' : '') +
      (x.status !== 'cancelled' ? '<button type="button" class="btn danger" data-act="cancel">Cancel</button>' : '') +
      (x.status === 'executed' || x.status === 'cancelled' || x.status === 'expired' ? '<button type="button" class="btn" data-act="reopen">Reopen</button>' : '') +
      '</div>';
    box.innerHTML = h;
    box.querySelectorAll('button[data-act]').forEach(function(b){
      b.addEventListener('click', function(){
        HG.post('/api/tradeevents/act', {event_id: x.event_id, action: b.dataset.act, user: S.user}).then(function(res){
          HG.toast(x.event_id + ' -> ' + res.status + (res.trade_status ? ' (trade ' + res.trade_status + ')' : ''), 'ok');
          if (window.hgBlotterReload) window.hgBlotterReload();
          load(el);
        }).catch(function(e){ HG.toast(e.message, 'bad'); });
      });
    });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ev.kind === 'trade_event' || ev.kind === 'trade'; }});
  HG.register({id: ID, title: 'Trade events', group: 'Middle office', order: 50, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/tradeevents/summary');
})();
