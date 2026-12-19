/* Security and product setup: requests for new bonds and futures contracts, static data with a completeness check, four-eyes
   approval. Approved instruments go to secsetup_instruments; the pricing reference data is not changed. */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {status: 'open', sel: null, fresh: {}, meta: null, newKind: null}, R = null, EL = null;

  function choices(f){
    var m = st.meta || {};
    return {day_count: m.day_counts, calendar: m.calendars, place_of_settlement: m.places, exchange: m.exchanges, ccy: m.ccys, kind: ['BOND', 'STIR'], frequency: ['1', '2', '4', '12']}[f];
  }
  function input(f, v, attr){
    var ch = choices(f);
    v = v == null ? '' : v;
    if (ch) return '<select ' + attr + '>' + D.opts(ch, v, '') + '</select>';
    return '<input ' + attr + ' value="' + esc(v) + '"' + (/date|maturity|last_trade|first_notice|first_coupon/.test(f) ? ' placeholder="YYYY-MM-DD"' : '') + '>';
  }

  function load(){
    if (!R) return;
    var go = function(){
      HG.api('/api/secsetup/summary').then(function(s){
        HG.kpis(R.kpi, [{label: 'Awaiting approval', value: s.pending, tone: s.pending ? 'warn' : 'ok'}, {label: 'Incomplete', value: s.incomplete, tone: s.incomplete ? 'warn' : 'ok'},
          {label: 'Past the 2-hour SLA', value: s.late, tone: s.late ? 'bad' : 'ok'}, {label: 'Approved instruments', value: s.approved, tone: 'ok', sub: s.approved_today + ' today'},
          {label: 'Rejected', value: s.rejected}]);
      }).catch(function(){});
      HG.api('/api/secsetup/requests', {status: st.status}).then(function(rows){
        R.list.innerHTML = D.panel('Setup requests (' + rows.length + ')', '<div class="tb"></div>', '<button class="btn" data-n="bond">New bond</button> <button class="btn" data-n="future">New futures contract</button>');
        HG.table(R.list.querySelector('.tb'), {rows: rows, key: 'req_id', selected: st.sel, fresh: st.fresh, empty: 'No request matches the filter.',
          onRow: function(r){ st.sel = r.req_id; st.newKind = null; st.force = true; load(); },
          cols: [{k: 'req_id', label: 'Request'}, {k: 'kind', label: 'Kind'}, {k: 'instrument_id', label: 'ISIN or code'}, {k: 'name', label: 'Name'}, {k: 'ccy', label: 'Ccy'},
                 {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status); }},
                 {k: 'missing', label: 'Checks failing', num: 0, fmt: function(r){ return r.missing ? '<span class="bad">' + r.missing + '</span>' : '0'; }},
                 {k: 'requested_by', label: 'Requested by', fmt: function(r){ return D.who(r.requested_by, r.requested_at); }},
                 {k: 'decided_by', label: 'Decided by', fmt: function(r){ return r.decided_by ? D.who(r.decided_by, r.decided_at) : ''; }}]});
        st.fresh = {};
        R.list.querySelectorAll('[data-n]').forEach(function(b){ b.addEventListener('click', function(){ st.newKind = b.dataset.n; st.sel = null; st.force = true; detail(); }); });
        if (!st.sel && !st.newKind && rows.length) st.sel = rows[0].req_id;
        detail();
      }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
      HG.api('/api/secsetup/instruments').then(function(d){
        R.bottom.innerHTML = '<div class="hgd-grid2">' + D.panel('Approved in this workflow (' + d.approved.length + ')', '<div class="tb-a"></div>') +
          D.panel('Pricing reference data (read only, not changed by this screen)', '<div class="tb-r"></div>') + '</div>';
        HG.table(R.bottom.querySelector('.tb-a'), {rows: d.approved, empty: 'Nothing approved yet.', cols: [{k: 'instrument_id', label: 'Id'}, {k: 'kind', label: 'Kind'}, {k: 'name', label: 'Name'},
          {k: 'ccy', label: 'Ccy'}, {k: 'approved_by', label: 'Approved by', fmt: function(r){ return D.who(r.approved_by, r.approved_at); }}, {k: 'requested_by', label: 'Requested by'}]});
        HG.table(R.bottom.querySelector('.tb-r'), {rows: d.pricing_reference, cols: [{k: 'instrument_id', label: 'Id'}, {k: 'kind', label: 'Kind'}, {k: 'name', label: 'Name'}, {k: 'ccy', label: 'Ccy'}]});
      }).catch(function(){});
    };
    if (st.meta) go(); else HG.api('/api/secsetup/meta').then(function(m){ st.meta = m; go(); });
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    if (st.newKind) {
      var fs = st.meta.fields[st.newKind];
      R.detail._dirty = false;
      R.detail.innerHTML = D.panel('New ' + (st.newKind === 'bond' ? 'bond' : 'futures contract') + ' setup request', '<div class="hgform">' +
        fs.map(function(f){ return '<label>' + esc(f.label) + (f.optional ? ' <span class="mut">(optional)</span>' : '') + '</label>' + input(f.field, '', 'data-k="' + f.field + '"'); }).join('') +
        '<label>Reason</label><input data-f="reason"><span></span><span><button class="btn pri" data-a="new">Submit request</button></span></div>' +
        '<div class="mut">Missing fields can be completed later; approval needs the completeness check to pass.</div>');
      R.detail.querySelector('[data-a=new]').addEventListener('click', function(){
        var f = {}; R.detail.querySelectorAll('[data-k]').forEach(function(i){ f[i.dataset.k] = i.value; });
        D.act('/api/secsetup/new', {kind: st.newKind, fields: f, reason: D.val(R.detail, '[data-f=reason]')}, 'Request submitted').then(function(r){
          st.newKind = null; st.sel = r.req_id; st.force = true; load(); }).catch(function(){});
      });
      return;
    }
    if (!st.sel) { R.detail.innerHTML = D.panel('Request', '<span class="mut">Select a request or start a new one.</span>'); return; }
    HG.api('/api/secsetup/request', {id: st.sel}).then(function(r){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var open = r.status === 'pending approval' || r.status === 'incomplete';
      var chk = '<table class="hgt"><thead><tr><th class="l">Field</th><th class="l">Value</th><th class="l">Check</th></tr></thead><tbody>' +
        r.check.map(function(c){
          return '<tr><td class="l">' + esc(c.label) + '</td><td class="l">' + (open ? input(c.field, c.value, 'data-k="' + c.field + '" data-o="' + esc(c.value == null ? '' : c.value) + '"') : esc(c.value == null ? '' : c.value)) +
            '</td><td class="l ' + (c.ok ? 'ok' : 'bad') + '">' + (c.ok ? 'ok' : '') + (c.msg ? (c.ok ? ', ' : '') + esc(c.msg) : '') + '</td></tr>'; }).join('') + '</tbody></table>';
      var acts = open ? '<div class="hgd-acts"><button class="btn" data-a="save">Save changes</button><input data-f="dnote" placeholder="Note (required to reject)" size="28">' +
        '<button class="btn pri" data-a="approve"' + (r.missing ? ' disabled title="The completeness check fails"' : '') + '>Approve</button>' +
        '<button class="btn danger" data-a="reject">Reject</button><button class="btn" data-a="withdraw">Withdraw</button></div>' +
        '<div class="mut">Four eyes: the approver did not submit (' + esc(r.requested_by) + ') or edit' + (r.editors.length ? ' (' + esc(r.editors.join(', ')) + ')' : '') + ' the request.</div>' : '';
      var hist = '<table class="hgt"><thead><tr><th class="l">Time</th><th class="l">Action</th><th class="l">By</th><th class="l">Field</th><th class="l">Old</th><th class="l">New</th><th class="l">Note</th></tr></thead><tbody>' +
        '<tr><td class="l">' + esc(HG.dt(r.requested_at)) + '</td><td class="l">submitted</td><td class="l">' + esc(r.requested_by) + '</td><td></td><td></td><td></td><td class="l wrap">' + esc(r.reason || '') + '</td></tr>' +
        r.steps.map(function(s){ return '<tr><td class="l">' + esc(HG.dt(s.ts)) + '</td><td class="l">' + esc(s.action) + '</td><td class="l">' + esc(s.actor) + '</td><td class="l">' + esc(s.field || '') +
          '</td><td class="l">' + esc(s.old_value || '') + '</td><td class="l">' + esc(s.new_value || '') + '</td><td class="l wrap">' + esc(s.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      R.detail.innerHTML = D.panel(r.req_id + ': ' + (r.name || ''), HG.kv([['Status', HG.badge(r.status)], ['Kind', esc(r.kind)], ['Requested by (maker)', D.who(r.requested_by, r.requested_at)],
          ['Decided by', r.decided_by ? D.who(r.decided_by, r.decided_at) : '<span class="mut">pending</span>'], ['Reason', esc(r.reason || '')]])) +
        D.panel('Static data and completeness check (' + (r.missing ? r.missing + ' failing' : 'complete') + ')', chk + acts) + D.panel('History', hist);
      R.detail.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var a = b.dataset.a, p;
          if (a === 'save') {
            var f = {}; R.detail.querySelectorAll('[data-k]').forEach(function(i){ if (i.value !== i.dataset.o) f[i.dataset.k] = i.value; });
            p = D.act('/api/secsetup/edit', {req_id: r.req_id, fields: f}, 'Fields saved');
          } else p = D.act('/api/secsetup/decide', {req_id: r.req_id, action: a, note: D.val(R.detail, '[data-f=dnote]')}, 'Request ' + a + (a === 'approve' ? 'd' : a === 'reject' ? 'ed' : 'n'));
          p.then(function(){ st.force = true; load(); }).catch(function(){});
        });
      });
    }).catch(function(e){ R.detail.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'secsetup', title: 'Instrument setup', group: 'Reference data', order: 5,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<label>Show</label><select data-f="status">' + D.opts([['open', 'Open requests'], ['', 'All requests'], ['pending approval', 'Awaiting approval'],
        ['incomplete', 'Incomplete'], ['approved', 'Approved'], ['rejected', 'Rejected']], st.status) + '</select>');
      R.bar.querySelector('[data-f=status]').addEventListener('change', function(){ st.status = this.value; st.sel = null; st.force = true; load(); });
      D.guard(R.detail);
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.source === 'secsetup') { if (ev.ref_id) st.fresh[ev.ref_id] = true; if (EL && !EL.hidden) soon(); } }
  });
})();
