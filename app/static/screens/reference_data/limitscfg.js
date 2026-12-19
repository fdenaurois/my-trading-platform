/* Credit and market limits: credit lines per counterparty and DV01 limits per book, change and temporary excess requests with
   maker-checker approval, and the history of each limit. */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {view: 'credit', sel: null, fresh: {}, data: null}, R = null, EL = null;

  function key(){ return st.view === 'credit' ? 'cpty_id' : st.view === 'market' ? 'book' : 'req_id'; }

  function load(){
    if (!R) return;
    HG.api('/api/limitscfg/summary').then(function(s){
      HG.kpis(R.kpi, [
        {label: 'Awaiting approval', value: s.pending, tone: s.pending ? 'warn' : 'ok'},
        {label: 'Past the approval SLA', value: s.overdue, tone: s.overdue ? 'bad' : 'ok', sub: '60 minutes'},
        {label: 'Temporary excesses in force', value: s.temp_in_force, tone: s.temp_in_force ? 'info' : ''},
        {label: 'Expiring within 2 hours', value: s.expiring, tone: s.expiring ? 'warn' : 'ok'},
        {label: 'DV01 at warning or above', value: s.market_warn, tone: s.market_breach ? 'bad' : s.market_warn ? 'warn' : 'ok', sub: s.market_breach + ' above the limit'},
        {label: 'Credit lines', value: s.credit_lines, sub: s.market_limits + ' market limits'}]);
    }).catch(function(){});
    var path = st.view === 'credit' ? '/api/limitscfg/credit' : st.view === 'market' ? '/api/limitscfg/market' : '/api/limitscfg/requests';
    HG.api(path).then(function(d){
      var rows = d.rows || d;
      st.data = rows;
      var title = st.view === 'credit' ? 'Credit lines' + (d.asof_close ? ' (exposure at the ' + d.asof_close + ' close)' : '') : st.view === 'market' ? 'Market limits, DV01 USD' : 'Limit requests';
      R.list.innerHTML = D.panel(title + ' (' + rows.length + ')', '<div class="tb"></div>');
      var cols;
      if (st.view === 'credit') cols = [{k: 'cpty_id', label: 'Id'}, {k: 'name', label: 'Counterparty'}, {k: 'type', label: 'Type'},
        {k: 'limit_usd', label: 'Limit USD', num: 0}, {k: 'base_limit_usd', label: 'Permanent', num: 0}, {k: 'exposure_usd', label: 'Exposure', num: 0, title: 'Net positive MTM of FX and rates trades'},
        {k: 'util_pct', label: 'Used %', num: 1}, {k: 'tenor_max_years', label: 'Max yrs', num: 0},
        {k: 'longest_tenor_years', label: 'Longest', fmt: function(r){ return r.longest_tenor_years == null ? '' : '<span class="' + (r.tenor_ok ? '' : 'bad') + '">' + r.longest_tenor_years.toFixed(1) + '</span>'; }},
        {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status) + (r.temp_expiry ? ' <span class="mut">to ' + esc(HG.hm(r.temp_expiry)) + '</span>' : ''); }},
        {k: 'approved_by', label: 'Approved by'}, {k: 'pending_req', label: 'Pending', fmt: function(r){ return r.pending_req ? HG.badge('pending ' + r.pending_req) : ''; }}];
      else if (st.view === 'market') cols = [{k: 'book', label: 'Book'}, {k: 'desk', label: 'Desk'}, {k: 'dv01_usd', label: 'DV01 now', num: 0},
        {k: 'limit_value', label: 'Limit', num: 0}, {k: 'base_limit_value', label: 'Permanent', num: 0}, {k: 'util_pct', label: 'Used %', num: 1}, {k: 'warn_pct', label: 'Warn %', num: 0},
        {k: 'state', label: 'Usage', fmt: function(r){ return '<span class="hgb ' + (r.state === 'breach' ? 'bad' : r.state === 'warning' ? 'warn' : 'ok') + '">' + esc(r.state) + '</span>'; }},
        {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status) + (r.temp_expiry ? ' <span class="mut">to ' + esc(HG.hm(r.temp_expiry)) + '</span>' : ''); }},
        {k: 'approved_by', label: 'Approved by'}, {k: 'pending_req', label: 'Pending', fmt: function(r){ return r.pending_req ? HG.badge('pending ' + r.pending_req) : ''; }}];
      else cols = [{k: 'req_id', label: 'Request'}, {k: 'kind', label: 'Kind'}, {k: 'name', label: 'Limit'}, {k: 'change', label: 'Change'},
        {k: 'new_limit', label: 'New limit', num: 0}, {k: 'new_tenor', label: 'Tenor'}, {k: 'expiry_at', label: 'Expiry', fmt: function(r){ return esc(HG.dt(r.expiry_at)); }},
        {k: 'requested_by', label: 'Requested by', fmt: function(r){ return D.who(r.requested_by, r.requested_at); }},
        {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status) + (r.overdue ? ' ' + HG.badge('overdue') : ''); }},
        {k: 'decided_by', label: 'Decided by', fmt: function(r){ return r.decided_by ? D.who(r.decided_by, r.decided_at) : ''; }}];
      HG.table(R.list.querySelector('.tb'), {rows: rows, key: key(), cols: cols, selected: st.sel, fresh: st.fresh, onRow: function(r){ st.sel = r[key()]; st.force = true; load(); }});
      st.fresh = {};
      if (!st.sel && rows.length) st.sel = rows[0][key()];
      detail();
    }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function decisionBlock(req){
    if (!req || req.status !== 'pending approval') return '';
    return '<div class="hgd-sub">Request ' + esc(req.req_id) + ' awaiting approval</div>' + HG.kv([
      ['Change', esc(req.change)], ['New limit', D.money(req.new_limit)], ['New tenor', req.new_tenor ? req.new_tenor + ' years' : ''], ['New warning level', req.new_warn_pct ? req.new_warn_pct + '%' : ''],
      ['Expiry', esc(HG.dt(req.expiry_at))], ['Reason', esc(req.reason)], ['Requested by (maker)', D.who(req.requested_by, req.requested_at)]]) +
      '<div class="hgd-acts"><input data-f="dnote" placeholder="Note" size="30"><button class="btn pri" data-a="approve" data-r="' + esc(req.req_id) + '">Approve</button>' +
      '<button class="btn danger" data-a="reject" data-r="' + esc(req.req_id) + '">Reject</button><button class="btn" data-a="withdraw" data-r="' + esc(req.req_id) + '">Withdraw</button></div>' +
      '<div class="mut">Four eyes: the approver is not ' + esc(req.requested_by) + '. Only the requester can withdraw.</div>';
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    var row = (st.data || []).find(function(r){ return r[key()] === st.sel; });
    if (!row) { R.detail.innerHTML = D.panel('Detail', '<span class="mut">Select a row.</span>'); return; }
    if (st.view === 'requests') {
      HG.api('/api/limitscfg/history', {kind: row.kind, key: row.key}).then(function(h){
        if (!D.canRender(R.detail, force)) return;
        R.detail._dirty = false;
        R.detail.innerHTML = D.panel('Request ' + row.req_id + ': ' + row.name, HG.kv([['Status', HG.badge(row.status)], ['Kind', esc(row.kind)], ['Change', esc(row.change)],
          ['New limit', D.money(row.new_limit)], ['New tenor', row.new_tenor ? row.new_tenor + ' years' : ''], ['New warning level', row.new_warn_pct ? row.new_warn_pct + '%' : ''],
          ['Expiry', esc(HG.dt(row.expiry_at))], ['Reason', esc(row.reason)], ['Requested by', D.who(row.requested_by, row.requested_at)],
          ['Decided by', row.decided_by ? D.who(row.decided_by, row.decided_at) : '<span class="mut">pending</span>'], ['Decision note', esc(row.decision_note || '')]]) + decisionBlock(row)) +
          D.panel('History of ' + row.name, histTable(h));
        wire();
      });
      return;
    }
    var kind = st.view, k = row[key()];
    Promise.all([HG.api('/api/limitscfg/history', {kind: kind, key: k}), HG.api('/api/limitscfg/requests', {kind: kind})]).then(function(res){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var h = res[0], req = res[1].find(function(r){ return r.key === k && r.status === 'pending approval'; });
      var info = kind === 'credit' ? HG.kv([['Counterparty', esc(row.name + ' (' + row.cpty_id + '), ' + row.type)], ['Limit in force', D.money(row.limit_usd) + ' USD'],
        ['Permanent limit', D.money(row.base_limit_usd) + ' USD'], ['Maximum tenor', row.tenor_max_years + ' years'], ['Exposure', D.money(row.exposure_usd) + ' USD (' + (row.util_pct || 0) + '%)'],
        ['Longest live trade', row.longest_tenor_years == null ? 'none' : row.longest_tenor_years + ' years' + (row.tenor_ok ? '' : ' <span class="bad">beyond the maximum tenor</span>')],
        ['Status', HG.badge(row.status) + (row.temp_expiry ? ' until ' + esc(HG.dt(row.temp_expiry)) : '')], ['Approved by', D.who(row.approved_by, row.approved_at)]])
        : HG.kv([['Book', esc(row.book + ', ' + row.desk)], ['DV01 now (visible trades)', D.money(row.dv01_usd) + ' USD'], ['Limit in force', D.money(row.limit_value)],
          ['Permanent limit', D.money(row.base_limit_value)], ['Usage', (row.util_pct || 0) + '% (warning at ' + row.warn_pct + '%)'],
          ['Status', HG.badge(row.status) + (row.temp_expiry ? ' until ' + esc(HG.dt(row.temp_expiry)) : '')], ['Approved by', D.who(row.approved_by, row.approved_at)]]);
      var form = req ? '' : '<div class="hgd-sub">Request a change</div><div class="hgform">' +
        '<label>Type</label><select data-f="change">' + D.opts([['change', 'Permanent change'], ['temporary excess', 'Temporary excess with expiry']]) + '</select>' +
        '<label>New limit' + (kind === 'credit' ? ' (USD)' : ' (DV01 USD)') + '</label><input data-f="new_limit" type="number" placeholder="' + esc(kind === 'credit' ? row.base_limit_usd : row.base_limit_value) + '">' +
        (kind === 'credit' ? '<label>Maximum tenor (years)</label><input data-f="new_tenor" type="number" placeholder="' + row.tenor_max_years + '">'
                           : '<label>Warning level (%)</label><input data-f="new_warn_pct" type="number" placeholder="' + row.warn_pct + '">') +
        '<label>Expiry (temporary excess)</label><input data-f="expiry_at" placeholder="HH:MM today or 2026-12-16T12:00">' +
        '<label>Reason</label><textarea data-f="reason"></textarea><span></span><span><button class="btn pri" data-a="request">Submit for approval</button></span></div>';
      R.detail.innerHTML = D.panel(kind === 'credit' ? row.name : row.book, info + decisionBlock(req) + form) + D.panel('History', histTable(h));
      wire(kind, k);
    });
  }

  function histTable(h){
    return '<table class="hgt"><thead><tr><th class="l">Time</th><th class="l">Event</th><th class="l">By</th><th class="l">Request</th><th class="l">Detail</th></tr></thead><tbody>' +
      h.slice().reverse().map(function(x){ return '<tr><td class="l">' + esc(HG.dt(x.ts)) + '</td><td class="l">' + esc(x.event) + '</td><td class="l">' + esc(x.actor) +
        '</td><td class="l">' + esc(x.req_id || '') + '</td><td class="l wrap">' + esc(x.detail) + '</td></tr>'; }).join('') + '</tbody></table>';
  }

  function wire(kind, k){
    R.detail.querySelectorAll('button[data-a]').forEach(function(b){
      b.addEventListener('click', function(){
        var a = b.dataset.a, p;
        if (a === 'request') p = D.act('/api/limitscfg/request', {kind: kind, key: k, change: D.val(R.detail, '[data-f=change]'), new_limit: D.val(R.detail, '[data-f=new_limit]'),
          new_tenor: D.val(R.detail, '[data-f=new_tenor]'), new_warn_pct: D.val(R.detail, '[data-f=new_warn_pct]'), expiry_at: D.val(R.detail, '[data-f=expiry_at]'),
          reason: D.val(R.detail, '[data-f=reason]')}, 'Request submitted');
        else p = D.act('/api/limitscfg/decide', {req_id: b.dataset.r, action: a, note: D.val(R.detail, '[data-f=dnote]')}, 'Request ' + a + (a === 'approve' ? 'd' : a === 'reject' ? 'ed' : 'n'));
        p.then(function(){ st.force = true; load(); }).catch(function(){});
      });
    });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'limitscfg', title: 'Limit changes', group: 'Reference data', order: 30,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<span class="hgd-tabs">' + [['credit', 'Credit lines'], ['market', 'Market limits'], ['requests', 'Requests']].map(function(t){
        return '<button type="button" data-v="' + t[0] + '" aria-pressed="' + (st.view === t[0]) + '">' + t[1] + '</button>'; }).join('') + '</span>');
      R.bar.querySelectorAll('[data-v]').forEach(function(b){ b.addEventListener('click', function(){
        st.view = b.dataset.v; st.sel = null; st.force = true;
        R.bar.querySelectorAll('[data-v]').forEach(function(x){ x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
        load(); }); });
      D.guard(R.detail);
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){
      if (ev.source === 'limitscfg' || ev.kind === 'trade') {
        if (ev.source === 'limitscfg' && ev.ref_id) st.fresh[ev.ref_id] = true;
        if (EL && !EL.hidden) soon();
      }
    }
  });
})();
