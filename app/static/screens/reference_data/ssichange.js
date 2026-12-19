/* Settlement instruction change: requests received during the day, call-back to a contact on file, four-eyes approval,
   effective date (ref_ssi is then updated through the reference data amendment log). */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {status: 'open', sel: null, fresh: {}, newOpen: false, parties: null}, R = null, EL = null;

  function load(){
    if (!R) return;
    HG.api('/api/ssichange/summary').then(function(s){
      HG.kpis(R.kpi, [
        {label: 'Open requests', value: s.open, tone: s.open ? 'warn' : 'ok'},
        {label: 'Awaiting call-back', value: s.awaiting_callback, tone: s.awaiting_callback ? 'warn' : 'ok'},
        {label: 'Awaiting approval', value: s.awaiting_approval, tone: s.awaiting_approval ? 'warn' : 'ok'},
        {label: 'Open with a payment pending', value: s.near_payment, tone: s.near_payment ? 'bad' : 'ok', sub: 'pay to the instruction on file'},
        {label: 'Effective today', value: s.effective_today, tone: 'ok'}, {label: 'Rejected', value: s.rejected},
        {label: 'Changed outside the workflow', value: s.drift, tone: s.drift ? 'bad' : 'ok', sub: 'ref_ssi against the base'}]);
    }).catch(function(){});
    HG.api('/api/ssichange/drift').then(function(d){
      R.top.innerHTML = d.length ? D.panel('Settlement instructions changed without an approved request', '<div class="tb"></div>', '', 'hgd-drift') : '';
      if (d.length) HG.table(R.top.querySelector('.tb'), {rows: d, cols: [{k: 'party_id', label: 'Party'}, {k: 'party_name', label: 'Name'}, {k: 'ccy', label: 'Ccy'},
        {k: 'field', label: 'Field'}, {k: 'base_value', label: 'Base value'}, {k: 'current_value', label: 'Now', cls: 'diff'}]});
    }).catch(function(){});
    HG.api('/api/ssichange/requests', {status: st.status}).then(function(rows){
      R.list.innerHTML = D.panel('Change requests (' + rows.length + ')', '<div class="tb"></div>', '<button class="btn" data-a="new">Log a request</button>');
      HG.table(R.list.querySelector('.tb'), {rows: rows, key: 'req_id', selected: st.sel, fresh: st.fresh, empty: 'No request matches the filter.',
        onRow: function(r){ st.sel = r.req_id; st.force = true; load(); },
        cols: [{k: 'req_id', label: 'Request'}, {k: 'received_at', label: 'Received', fmt: function(r){ return esc(HG.hm(r.received_at)); }},
               {k: 'cpty_name', label: 'Counterparty'}, {k: 'ccy', label: 'Ccy'}, {k: 'channel', label: 'Channel'},
               {k: 'new_agent_bic', label: 'New bank'}, {k: 'new_country', label: 'Ctry'},
               {k: 'flags', label: 'Flags', num: 0, fmt: function(r){ return r.flags ? '<span class="' + (r.flags > 2 ? 'bad' : '') + '">' + r.flags + '</span>' : '0'; }},
               {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status) + (r.overdue ? ' ' + HG.badge('overdue') : ''); }},
               {k: 'next_payment_at', label: 'Next payment', fmt: function(r){ return r.next_payment_at ? esc(HG.hm(r.next_payment_at)) + ' ' + D.money(Math.abs(r.next_payment_amount)) : ''; }}]});
      st.fresh = {};
      R.list.querySelector('[data-a=new]').addEventListener('click', function(){ st.newOpen = !st.newOpen; newForm(); });
      if (!st.sel && rows.length) st.sel = rows[0].req_id;
      detail();
    }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function newForm(){
    var host = R.bottom;
    if (!st.newOpen) { host.innerHTML = ''; return; }
    var go = function(parties){
      host.innerHTML = D.panel('Log a change request received now', '<div class="hgform">' +
        '<label>Party</label><select data-n="cpty_id">' + D.opts(parties.map(function(p){ return [p.party_id, p.party_id + ' ' + p.party_name]; })) + '</select>' +
        '<label>Currency</label><select data-n="ccy">' + D.opts(['USD', 'EUR', 'GBP', 'CAD']) + '</select>' +
        '<label>Channel</label><select data-n="channel">' + D.opts(['Email', 'Signed letter on the client portal', 'Authenticated Swift message', 'Telephone']) + '</select>' +
        '<label>Sender name</label><input data-n="sender_name"><label>Sender email</label><input data-n="sender_email"><label>Sender phone</label><input data-n="sender_phone">' +
        '<label>New bank BIC</label><input data-n="new_agent_bic" maxlength="11"><label>New bank name</label><input data-n="new_agent_name">' +
        '<label>New account</label><input data-n="new_account"><label>ABA (USD)</label><input data-n="new_aba"><label>Payment system</label><input data-n="new_rail" value="Fedwire Funds">' +
        '<label>Effective (HH:MM today)</label><input data-n="effective_at" placeholder="16:00"><label>Reason</label><input data-n="reason">' +
        '<label>Message text</label><textarea data-n="message_text"></textarea><span></span><span><button class="btn pri" data-a="log">Log request</button></span></div>');
      host.querySelector('[data-a=log]').addEventListener('click', function(){
        var b = {}; host.querySelectorAll('[data-n]').forEach(function(i){ b[i.dataset.n] = i.value; });
        D.act('/api/ssichange/new', b, 'Request logged').then(function(r){ st.newOpen = false; newForm(); st.sel = r.req_id; st.force = true; load(); }).catch(function(){});
      });
      host.scrollIntoView({block: 'nearest'});
    };
    if (st.parties) go(st.parties); else HG.api('/api/ssichange/parties').then(function(p){ st.parties = p; go(p); });
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    if (!st.sel) { R.detail.innerHTML = D.panel('Request', '<span class="mut">Select a request.</span>'); return; }
    HG.api('/api/ssichange/request', {id: st.sel}).then(function(r){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var head = HG.kv([['Request', esc(r.req_id) + ' ' + HG.badge(r.status)], ['Counterparty', esc(r.cpty_name + ' (' + r.cpty_id + '), ' + r.ccy)],
        ['Received', esc(HG.dt(r.received_at)) + ' by ' + esc(r.channel)], ['Sender', esc(r.sender_name) + ' <span class="mut">' + esc(r.sender_email || '') + ' ' + esc(r.sender_phone || '') + '</span>'],
        ['Logged by (maker)', esc(r.logged_by)], ['Call-back', r.callback_by ? D.who(r.callback_by, r.callback_at) : '<span class="mut">not done</span>'],
        ['Decision', r.decided_by ? D.who(r.decided_by, r.decided_at) : '<span class="mut">none</span>'],
        ['Effective', esc(HG.dt(r.effective_from || r.effective_at))], ['Reason given', esc(r.reason)]]);
      var side = '<table class="hgt hgdiff"><thead><tr><th class="l">Field</th><th class="l">On file at receipt</th><th class="l">On file now</th><th class="l">Requested</th></tr></thead><tbody>' +
        r.side_by_side.map(function(f){ return '<tr><td class="l">' + esc(f.label) + '</td><td class="l">' + esc(f.at_receipt || '') + '</td><td class="l">' + esc(f.on_file || '') +
          '</td><td class="l' + (f.changed ? ' diff' : '') + '">' + esc(f.requested || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      var flags = r.red_flags.length ? '<ul class="hgd-flags">' + r.red_flags.map(function(f){ return '<li>' + esc(f) + '</li>'; }).join('') + '</ul>' : '<span class="ok">No red flag.</span>';
      var open = ['awaiting call-back', 'awaiting approval', 'call-back failed'].indexOf(r.status) >= 0;
      var phones = r.contacts.map(function(c){ return [c.phone, c.phone + ' ' + c.contact + ', ' + c.role + ' (on file)']; });
      if (r.sender_phone) phones.push([r.sender_phone, r.sender_phone + ' (number given in the request)']);
      var cb = (r.status === 'awaiting call-back' || r.status === 'awaiting approval') ? '<div class="hgd-sub">Call-back</div><div class="hgform">' +
        '<label>Number called</label><select data-f="phone">' + D.opts(phones) + '</select>' +
        '<label>Outcome</label><select data-f="outcome">' + D.opts([['confirmed', 'Confirmed the change'], ['not confirmed', 'Did not confirm: no change requested'], ['no answer', 'No answer']]) + '</select>' +
        '<label>Note</label><input data-f="cbnote" placeholder="What the contact said"><span></span><span><button class="btn pri" data-a="callback">Record call-back</button></span></div>' +
        '<div class="mut">The number must come from the contacts on file, never from the request.</div>' : '';
      var dec = open ? '<div class="hgd-sub">Decision</div><div class="hgd-acts"><input data-f="dnote" placeholder="Note (required to reject)" size="36">' +
        '<button class="btn pri" data-a="approve"' + (r.status !== 'awaiting approval' ? ' disabled title="Needs a confirmed call-back"' : '') + '>Approve</button>' +
        '<button class="btn danger" data-a="reject">Reject</button></div><div class="mut">Four eyes: not ' + esc(r.logged_by) +
        (r.callback_by ? ' nor ' + esc(r.callback_by) + ' (call-back)' : '') + '.</div>' : '';
      var pend = r.payments.filter(function(p){ return p.direction === 'Pay' && p.state === 'pending'; });
      var steps = '<table class="hgt"><thead><tr><th class="l">Time</th><th class="l">Step</th><th class="l">By</th><th class="l">Number used</th><th class="l">Contact</th><th class="l">Outcome</th><th class="l">Note</th></tr></thead><tbody>' +
        '<tr><td class="l">' + esc(HG.dt(r.received_at)) + '</td><td class="l">received</td><td class="l">' + esc(r.logged_by) + '</td><td></td><td></td><td></td><td class="l">' + esc(r.channel) + '</td></tr>' +
        r.steps.map(function(s){ return '<tr><td class="l">' + esc(HG.dt(s.ts)) + '</td><td class="l">' + esc(s.action) + '</td><td class="l">' + esc(s.actor) + '</td><td class="l">' + esc(s.phone_used || '') +
          '</td><td class="l">' + esc(s.contact || '') + '</td><td class="l">' + (s.outcome ? HG.badge(s.outcome) : '') + '</td><td class="l wrap">' + esc(s.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      R.detail.innerHTML =
        D.panel(r.cpty_name + ' ' + r.ccy, head + (pend.length && open ? '<div class="hgd-note bad">Payment pending to this instruction: ' + esc(r.ccy) + ' ' + D.money(Math.abs(pend[0].amount), 2) +
          (pend[0].sent_at ? ' at ' + esc(HG.hm(pend[0].sent_at)) : '') + '. Pay to the instruction on file until the change is approved.</div>' : '')) +
        D.panel('Current and requested instruction', side) + D.panel('Red flags (' + r.red_flags.length + ')', flags) +
        D.panel('Request as received', '<pre class="hgd-msg">' + esc(r.message_text || '') + '</pre>') +
        D.panel('Contacts on file', '<div class="tb-c"></div>' + cb + dec) +
        D.panel('Payments affected (' + r.payments.length + ')', '<div class="tb-p"></div>') +
        D.panel('Future flows affected (' + r.flows_count + ')', HG.kv([['Pay', esc(r.ccy) + ' ' + D.money(Math.abs(r.flows_pay), 2)], ['Receive', esc(r.ccy) + ' ' + D.money(r.flows_receive, 2)]]) + '<div class="tb-f"></div>') +
        D.panel('Workflow', steps) +
        (r.changes.length ? D.panel('Reference data amendments (ref_ssi)', '<div class="tb-x"></div>') : '');
      HG.table(R.detail.querySelector('.tb-c'), {rows: r.contacts, cols: [{k: 'contact', label: 'Contact'}, {k: 'role', label: 'Role'}, {k: 'phone', label: 'Phone'}, {k: 'email', label: 'Email'}, {k: 'verified_on', label: 'Verified'}]});
      HG.table(R.detail.querySelector('.tb-p'), {rows: r.payments, empty: 'No payment from the live day on.', cols: [{k: 'value_date', label: 'Value date'}, {k: 'trade_id', label: 'Trade', fmt: function(p){ return HG.link('trade', p.trade_id); }},
        {k: 'direction', label: 'Dir'}, {k: 'amount', label: 'Amount', num: 2}, {k: 'sent_at', label: 'Payment time', fmt: function(p){ return esc(HG.hm(p.sent_at)); }},
        {k: 'state', label: 'State', fmt: function(p){ return HG.badge(p.state); }}, {k: 'msg_id', label: 'Message', fmt: function(p){ return p.msg_id && p.state !== 'pending' ? HG.link('msg', p.msg_id) : esc(p.msg_id || ''); }}]});
      HG.table(R.detail.querySelector('.tb-f'), {rows: r.flows, empty: 'No future flow.', cols: [{k: 'pay_date', label: 'Pay date'}, {k: 'trade_id', label: 'Trade', fmt: function(p){ return HG.link('trade', p.trade_id); }},
        {k: 'kind', label: 'Kind'}, {k: 'amount', label: 'Amount', num: 2}, {k: 'state_at_obs', label: 'State'}]});
      var tx = R.detail.querySelector('.tb-x');
      if (tx) HG.table(tx, {rows: r.changes, cols: [{k: 'change_id', label: '#'}, {k: 'author', label: 'By'}, {k: 'field', label: 'Field'}, {k: 'old_value', label: 'Old'}, {k: 'new_value', label: 'New'}, {k: 'reason', label: 'Reason', cls: 'wrap'}]});
      R.detail.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var a = b.dataset.a, p;
          if (a === 'callback') p = D.act('/api/ssichange/callback', {req_id: r.req_id, phone_used: D.val(R.detail, '[data-f=phone]'), outcome: D.val(R.detail, '[data-f=outcome]'), note: D.val(R.detail, '[data-f=cbnote]')}, 'Call-back recorded');
          else if (a === 'approve' || a === 'reject') p = D.act('/api/ssichange/decide', {req_id: r.req_id, action: a, note: D.val(R.detail, '[data-f=dnote]')}, a === 'approve' ? 'Approved' : 'Rejected');
          if (p) p.then(function(){ st.force = true; load(); }).catch(function(){});
        });
      });
    }).catch(function(e){ R.detail.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'ssichange', title: 'SI changes', group: 'Reference data', order: 20,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<label>Show</label><select data-f="status">' + D.opts([['open', 'Open requests'], ['', 'All requests'], ['awaiting call-back', 'Awaiting call-back'],
        ['awaiting approval', 'Awaiting approval'], ['effective', 'Effective'], ['rejected', 'Rejected']], st.status) + '</select>');
      R.bar.querySelector('[data-f=status]').addEventListener('change', function(){ st.status = this.value; st.sel = null; st.force = true; load(); });
      D.guard(R.detail);
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){
      if (ev.source === 'ssichange' || ev.kind === 'amend' || (ev.kind === 'message' && EL && !EL.hidden)) {
        if (ev.source === 'ssichange' && ev.ref_id) st.fresh[ev.ref_id] = true;
        if (EL && !EL.hidden) soon();
      }
    }
  });
})();
