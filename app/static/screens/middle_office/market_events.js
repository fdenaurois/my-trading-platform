/* Market Events affecting multiple trades simultaneously: corporate actions, credit events, benchmark shifts.
   The Corporate Actions tab is drawn by ca_day.js (window.HGCA).
   API: /api/mktevents/list, /api/mktevents/detail, /api/mktevents/summary, POST /api/mktevents/act, POST /api/mktevents/create. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'mktevents';
  var S = {data: null, sel: null, type: '', status: '', q: '', addOpen: false, tab: 'me'};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar"><button type="button" class="btn pri" data-ctab="me">Market Events</button>' +
      '<button type="button" class="btn" data-ctab="ca">Corporate Actions</button></div>' +
      '<div class="hgbar" data-tab="me">' +
      '<label>Category <select data-f="type"></select></label>' +
      '<label>Status <select data-f="status"></select></label>' +
      '<input data-f="q" type="search" placeholder="Search issuer, security, index, summary" size="30">' +
      '<span class="sp"></span>' +
      '<button type="button" class="btn pri" data-a="toggle-add">+ Record market event</button>' +
      '</div>' +
      '<div class="hgbody" data-tab="ca" data-r="cawrap" hidden></div>' +
      '<div class="hgbody" data-tab="me">' +
      '<div data-r="kpi"></div>' +
      '<div class="panel" data-r="addbox" hidden><div class="ph">Record market event<span class="sp"></span><button type="button" class="btn" data-a="close-add">Close</button></div>' +
      '<div class="pb"><div class="hgform">' +
      '<label>Category</label><select data-n="event_type"><option>Corporate Action</option><option>Credit Event</option><option>Benchmark Event</option></select>' +
      '<label>Subtype</label><input data-n="subtype" placeholder="e.g. Tender Offer, Restructuring, Rate Decision">' +
      '<label>Issuer / Index</label><input data-n="issuer_or_index" placeholder="e.g. Northfield Utilities Co or SOFR">' +
      '<label>Security / Index key</label><input data-n="ref_key" placeholder="e.g. ZZNFU0031061, ZZHLX0033031, SOFR">' +
      '<label>Currency</label><select data-n="ccy"><option>USD</option><option>EUR</option><option>GBP</option><option>CAD</option></select>' +
      '<label>Summary</label><input data-n="summary" placeholder="Short description of market event">' +
      '<label>Detail</label><textarea data-n="detail" rows="2" placeholder="Terms and portfolio impact notes"></textarea>' +
      '</div><div style="margin-top:8px"><button type="button" class="btn pri" data-a="save-add">Create &amp; match trades</button></div></div></div>' +
      '<div class="hgsplit">' +
      '<div class="panel"><div class="ph">Market events<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Affected trades &amp; actions</div><div class="pb" data-r="det"><div class="mut">Select a market event to see all affected trades.</div></div></div>' +
      '</div></div>';

    el.querySelectorAll('button[data-ctab]').forEach(function(b){
      b.addEventListener('click', function(){
        S.tab = b.dataset.ctab;
        el.querySelectorAll('button[data-ctab]').forEach(function(x){ x.classList.toggle('pri', x.dataset.ctab === S.tab); });
        el.querySelectorAll('[data-tab]').forEach(function(x){ x.hidden = x.dataset.tab !== S.tab; x.style.display = x.hidden ? 'none' : ''; });
        load(el);
      });
    });
    el.querySelector('[data-f="type"]').addEventListener('change', function(){ S.type = this.value; load(el); });
    el.querySelector('[data-f="status"]').addEventListener('change', function(){ S.status = this.value; load(el); });
    el.querySelector('[data-f="q"]').addEventListener('input', function(){ S.q = this.value; load(el); });
    el.querySelector('[data-a="toggle-add"]').addEventListener('click', function(){ S.addOpen = !S.addOpen; r(el, 'addbox').hidden = !S.addOpen; });
    el.querySelector('[data-a="close-add"]').addEventListener('click', function(){ S.addOpen = false; r(el, 'addbox').hidden = true; });
    el.querySelector('[data-a="save-add"]').addEventListener('click', function(){
      var body = {};
      ['event_type', 'subtype', 'issuer_or_index', 'ref_key', 'ccy', 'summary', 'detail'].forEach(function(k){
        body[k] = el.querySelector('[data-n="' + k + '"]').value;
      });
      HG.post('/api/mktevents/create', body).then(function(res){
        HG.toast('Market event ' + res.event_id + ' created (' + res.trade_count + ' trades matched)', 'ok');
        S.addOpen = false; r(el, 'addbox').hidden = true; S.sel = res.event_id; load(el);
      }).catch(function(e){ HG.toast(e.message, 'bad'); });
    });
  }

  function load(el){
    if (S.tab === 'ca' && window.HGCA) return HGCA.load(r(el, 'cawrap'));
    var p = {};
    if (S.type) p.type = S.type;
    if (S.status) p.status = S.status;
    if (S.q) p.q = S.q;
    return HG.api('/api/mktevents/list', p).then(function(d){
      S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    el.querySelector('[data-f="type"]').innerHTML = B.opt([['', 'All']].concat(d.types.map(function(x){ return [x, x]; })), S.type);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All']].concat(d.statuses.map(function(x){ return [x, x]; })), S.status);
    HG.kpis(r(el, 'kpi'), [
      {label: 'Market events', value: k.total},
      {label: 'Action required', value: k.action_required, tone: k.action_required ? 'bad' : 'ok'},
      {label: 'Corporate actions', value: k.corporate_actions, tone: 'info'},
      {label: 'Credit events', value: k.credit_events, tone: k.credit_events ? 'warn' : ''},
      {label: 'Affected trades', value: k.affected_trades},
      {label: 'Processed', value: k.processed, tone: 'ok'}
    ]);
    r(el, 'n').textContent = d.rows.length + ' events';
    HG.table(r(el, 'list'), {
      key: 'event_id', rows: d.rows, selected: S.sel,
      onRow: function(x){ S.sel = x.event_id; render(el); detail(el, x.event_id); },
      cols: [
        {k: 'event_id', label: 'ID'},
        {k: 'event_date', label: 'Date', fmt: function(x){ return esc(B.d(x.event_date)); }},
        {k: 'event_type', label: 'Category'},
        {k: 'subtype', label: 'Subtype'},
        {k: 'issuer_or_index', label: 'Issuer / Index'},
        {k: 'trade_count', label: 'Trades', num: 0},
        {k: 'net_impact_usd', label: 'Est. impact, USD', num: 2},
        {label: 'Status', fmt: function(x){ return B.badge(x.status === 'action required' ? 'exception' : x.status === 'processed' ? 'completed' : 'pending'); }}
      ]
    });
  }

  function detail(el, eid, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/mktevents/detail', {event_id: eid}).then(function(res){
      if (S.sel !== eid) return;
      var x = res.event, imps = res.impacts || [];
      var h = '<div class="bhead">' + B.badge(x.status === 'action required' ? 'exception' : x.status === 'processed' ? 'completed' : 'pending') +
        ' <b>' + esc(x.event_id) + '</b> &mdash; ' + esc(x.event_type + ': ' + x.subtype) + '</div>' +
        HG.kv([
          ['Issuer / Index', esc(x.issuer_or_index)],
          ['Security / Key', esc(x.ref_key)],
          ['Event date', B.d(x.event_date)],
          ['Owner', esc(x.owner || '')],
          ['Affected trades', String(imps.length)],
          ['Processed', x.processed_by ? esc(x.processed_by + ' at ' + HG.dt(x.processed_at)) : 'Not yet processed']
        ]) +
        '<div class="bsec">Summary</div><div>' + esc(x.summary) + '</div>' +
        (x.detail ? '<div class="bsec">Terms &amp; impact</div><div class="mut">' + esc(x.detail) + '</div>' : '') +
        '<div class="bsec">Actions</div><div class="bact" style="display:flex;gap:6px;flex-wrap:wrap">' +
        (x.status !== 'processed' ? '<button type="button" class="btn pri" data-act="apply">Apply to all affected trades</button>' : '') +
        (x.status === 'action required' ? '<button type="button" class="btn" data-act="ack">Acknowledge / Monitor</button>' : '') +
        (x.status !== 'action required' ? '<button type="button" class="btn" data-act="reopen">Reopen</button>' : '') +
        '</div>' +
        '<div class="bsec">Affected trades (' + imps.length + ')</div><div data-x="imp"></div>';
      box.innerHTML = h;
      HG.table(box.querySelector('[data-x="imp"]'), {
        rows: imps, empty: 'No trades matched.',
        cols: [
          {label: 'Trade', fmt: function(i){ return HG.link('trade', i.trade_id); }},
          {k: 'book', label: 'Book'},
          {k: 'counterparty', label: 'Counterparty'},
          {k: 'product', label: 'Product'},
          {k: 'ccy', label: 'Ccy'},
          {k: 'notional', label: 'Notional', num: 0},
          {k: 'est_impact_usd', label: 'Est. impact, USD', num: 2},
          {label: 'Status', fmt: function(i){ return B.badge(i.status === 'applied' ? 'completed' : 'pending'); }},
          {k: 'note', label: 'Note'}
        ]
      });
      box.querySelectorAll('button[data-act]').forEach(function(b){
        b.addEventListener('click', function(){
          HG.post('/api/mktevents/act', {event_id: x.event_id, action: b.dataset.act, user: 'Ops Desk'}).then(function(r2){
            HG.toast(x.event_id + ' -> ' + r2.status, 'ok'); load(el);
          }).catch(function(e){ HG.toast(e.message, 'bad'); });
        });
      });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ev.kind === 'market_event' || ev.kind === 'corporate_action' || ev.kind === 'trade'; }});
  HG.register({id: ID, title: 'Market events', group: 'Middle office', order: 60, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/mktevents/summary');
})();
