/* Market data overrides: the close data and the manual overrides on it (reason, approval, expiry). Overrides are recorded and
   used in valuation: an active override replaces the close of its date (see hgapp/ops_recalc.py). */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {status: 'open', sel: null, fresh: {}, dataset: 'md_bond_prices', date: '', pick: null}, R = null, EL = null;

  function load(){
    if (!R) return;
    HG.api('/api/mdo/summary').then(function(s){
      HG.kpis(R.kpi, [{label: 'Awaiting approval', value: s.pending, tone: s.pending ? 'warn' : 'ok'}, {label: 'Active overrides', value: s.active, tone: s.active ? 'info' : ''},
        {label: 'Expired, still flagged', value: s.expired, tone: s.expired ? 'bad' : 'ok'}, {label: 'Closed', value: s.closed}, {label: 'Rejected or withdrawn', value: s.rejected},
        {label: 'Open exceptions', value: s.late, tone: s.late ? 'warn' : 'ok'}]);
    }).catch(function(){});
    R.top.innerHTML = '<div class="hgd-note">An active override replaces the close of its date in valuation: P&amp;L, risk and the GL are recalculated when it is approved, closed or expires. The close data tables keep the vendor values. FX forward points and repo rates are flagged only.</div>';
    HG.api('/api/mdo/overrides', {status: st.status}).then(function(rows){
      R.list.innerHTML = D.panel('Overrides (' + rows.length + ')', '<div class="tb"></div>');
      HG.table(R.list.querySelector('.tb'), {rows: rows, key: 'ovr_id', selected: st.sel, fresh: st.fresh, empty: 'No override matches the filter.',
        onRow: function(r){ st.sel = r.ovr_id; st.pick = null; st.force = true; load(); },
        cols: [{k: 'ovr_id', label: 'Override'}, {k: 'dataset', label: 'Dataset'}, {k: 'key_label', label: 'Close and key'}, {k: 'field', label: 'Field'},
               {k: 'close_value', label: 'Close', num: 4}, {k: 'override_value', label: 'Override', num: 4}, {k: 'diff_pct', label: 'Diff %', num: 2},
               {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status); }}, {k: 'expiry_at', label: 'Expiry', fmt: function(r){ return esc(HG.dt(r.expiry_at)); }},
               {k: 'requested_by', label: 'Requested by', fmt: function(r){ return D.who(r.requested_by, r.requested_at); }},
               {k: 'decided_by', label: 'Approved by', fmt: function(r){ return r.decided_by ? D.who(r.decided_by, r.decided_at) : ''; }}]});
      st.fresh = {};
      if (!st.sel && !st.pick && rows.length) st.sel = rows[0].ovr_id;
      detail();
    }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
    data();
  }

  function data(){
    HG.api('/api/mdo/data', {dataset: st.dataset, date: st.date}).then(function(d){
      st.date = d.date || '';
      var cols = d.keys.concat(d.extra).map(function(k){ return {k: k, label: k}; }).concat(d.fields.map(function(f){
        return {k: f, label: f, num: 5, fmt: function(r){ var o = r._overrides[f]; var v = HG.num(r[f], 5);
          return o ? v + ' <span class="hgd-ov" title="' + esc(o.ovr_id + ', ' + o.status) + '">' + HG.num(o.value, 5) + ' ' + esc(o.status) + '</span>' : v; }}; }));
      R.bottom.innerHTML = D.panel('Close data', '<div class="hgd-acts"><label>Dataset</label><select data-f="ds">' + D.opts(Object.keys(d.datasets).map(function(k){ return [k, d.datasets[k]]; }), st.dataset) +
        '</select><label>Close of</label><select data-f="dt">' + D.opts(d.dates.map(String), st.date) + '</select><span class="mut">Click a row to prepare an override. ' + esc(d.note) + '</span></div><div class="tb"></div>');
      HG.table(R.bottom.querySelector('.tb'), {rows: d.rows, key: '_key', cols: cols, onRow: function(r){
        st.pick = {dataset: d.dataset, date: d.date, keys: d.keys, row: r, fields: d.fields}; st.sel = null; st.force = true; detail(); R.detail.scrollTop = 0; }});
      R.bottom.querySelector('[data-f=ds]').addEventListener('change', function(){ st.dataset = this.value; st.date = ''; data(); });
      R.bottom.querySelector('[data-f=dt]').addEventListener('change', function(){ st.date = this.value; data(); });
    }).catch(function(e){ R.bottom.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    if (st.pick) {
      var p = st.pick, key = {date: p.date};
      p.keys.forEach(function(k){ key[k] = p.row[k]; });
      R.detail._dirty = false;
      R.detail.innerHTML = D.panel('Request an override', HG.kv([['Dataset', esc(p.dataset)], ['Close and key', esc(p.date + ' ' + p.keys.map(function(k){ return p.row[k]; }).join(' '))]]) +
        '<div class="hgform"><label>Field</label><select data-f="field">' + D.opts(p.fields.map(function(f){ return [f, f + ' (close ' + p.row[f] + ')']; })) + '</select>' +
        '<label>Override value</label><input data-f="value" type="number" step="any"><label>Reason</label><textarea data-f="reason" placeholder="Why the close value is not usable"></textarea>' +
        '<label>Expiry</label><input data-f="expiry" value="18:00" placeholder="HH:MM today or 2026-12-16T18:00"><span></span><span><button class="btn pri" data-a="request">Submit for approval</button></span></div>');
      R.detail.querySelector('[data-a=request]').addEventListener('click', function(){
        D.act('/api/mdo/request', {dataset: p.dataset, key: key, field: D.val(R.detail, '[data-f=field]'), value: D.val(R.detail, '[data-f=value]'),
          reason: D.val(R.detail, '[data-f=reason]'), expiry_at: D.val(R.detail, '[data-f=expiry]')}, 'Override requested').then(function(r){
          st.pick = null; st.sel = r.ovr_id; st.force = true; load(); }).catch(function(){});
      });
      return;
    }
    if (!st.sel) { R.detail.innerHTML = D.panel('Override', '<span class="mut">Select an override, or a row of the close data to request one.</span>'); return; }
    HG.api('/api/mdo/override', {id: st.sel}).then(function(o){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var acts = '';
      if (o.status === 'pending approval') acts = '<div class="hgd-acts"><input data-f="note" placeholder="Note (required to reject)" size="28"><button class="btn pri" data-a="approve">Approve</button>' +
        '<button class="btn danger" data-a="reject">Reject</button><button class="btn" data-a="withdraw">Withdraw</button></div><div class="mut">Four eyes: the approver is not ' + esc(o.requested_by) + '.</div>';
      else if (o.status === 'active' || o.status === 'expired') acts = '<div class="hgd-acts"><input data-f="note" placeholder="Note (required to extend)" size="28">' +
        '<button class="btn" data-a="close">Close the override</button><input data-f="newexp" placeholder="new expiry HH:MM" size="14"><button class="btn" data-a="extend">Extend</button></div>' +
        '<div class="mut">An extension is approved by someone other than the requester.</div>';
      var steps = '<table class="hgt"><thead><tr><th class="l">Time</th><th class="l">Action</th><th class="l">By</th><th class="l">Note</th></tr></thead><tbody>' +
        '<tr><td class="l">' + esc(HG.dt(o.requested_at)) + '</td><td class="l">requested</td><td class="l">' + esc(o.requested_by) + '</td><td class="l wrap">' + esc(o.reason) + '</td></tr>' +
        o.steps.map(function(s){ return '<tr><td class="l">' + esc(HG.dt(s.ts)) + '</td><td class="l">' + esc(s.action + (s.new_expiry ? ' to ' + HG.dt(s.new_expiry) : '')) + '</td><td class="l">' + esc(s.actor) +
          '</td><td class="l wrap">' + esc(s.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      var hist = '<table class="hgt"><thead><tr><th class="l">Close</th><th class="r">' + esc(o.field) + '</th></tr></thead><tbody>' +
        o.history.map(function(h){ return '<tr><td class="l">' + esc(h.date) + '</td><td class="r">' + HG.num(h.v, 5) + '</td></tr>'; }).join('') + '</tbody></table>';
      R.detail.innerHTML = D.panel(o.ovr_id + ' ' + o.dataset, HG.kv([['Status', HG.badge(o.status)], ['Close and key', esc(o.key_label)], ['Field', esc(o.field)],
          ['Close value when requested', HG.num(o.close_value, 5)], ['Close value now', HG.num(o.current_close, 5) + (o.current_close !== o.close_value ? ' <span class="diff">changed</span>' : '')],
          ['Override value', '<span class="hgd-ov">' + HG.num(o.override_value, 5) + '</span>'], ['Difference', HG.num(o.diff, 5) + ' (' + HG.num(o.diff_pct, 2) + '%)'],
          ['Reason', esc(o.reason)], ['Requested by (maker)', D.who(o.requested_by, o.requested_at)], ['Approved by', o.decided_by ? D.who(o.decided_by, o.decided_at) : '<span class="mut">pending</span>'],
          ['Expiry', esc(HG.dt(o.expiry_at))], ['Closed by', esc(o.closed_by || '')]]) + acts) +
        D.panel('Workflow', steps) + D.panel('Recent closes of this value', hist);
      R.detail.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var a = b.dataset.a;
          D.act('/api/mdo/decide', {ovr_id: o.ovr_id, action: a, note: D.val(R.detail, '[data-f=note]'), new_expiry: D.val(R.detail, '[data-f=newexp]')}, 'Override ' + a + (a === 'approve' || a === 'close' ? 'd' : a === 'reject' ? 'ed' : a === 'extend' ? 'ed' : 'n'))
            .then(function(){ st.force = true; load(); }).catch(function(){});
        });
      });
    }).catch(function(e){ R.detail.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'mdo', title: 'Market data overrides', group: 'Reference data', order: 60,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<label>Show</label><select data-f="status">' + D.opts([['open', 'Open (pending, active, expired)'], ['', 'All overrides'], ['pending approval', 'Awaiting approval'],
        ['active', 'Active'], ['expired', 'Expired'], ['closed', 'Closed']], st.status) + '</select>');
      R.bar.querySelector('[data-f=status]').addEventListener('change', function(){ st.status = this.value; st.sel = null; st.force = true; load(); });
      D.guard(R.detail);
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.source === 'mdo') { if (ev.ref_id) st.fresh[ev.ref_id] = true; if (EL && !EL.hidden) soon(); } }
  });
})();
