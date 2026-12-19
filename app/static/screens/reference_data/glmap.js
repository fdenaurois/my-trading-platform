/* GL account mapping: rules from product and posting type to GL accounts, change requests with approval and an impact preview
   (the postings of a day that a proposed rule would remap), and the check of the postings against the mapping. */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {product: '', category: '', sel: null, req: null, fresh: {}, meta: null, rows: []}, R = null, EL = null;

  function impactHtml(m){
    if (!m) return '';
    return '<div class="hgd-sub">Impact on the postings of ' + esc(m.date) + '</div>' + HG.kv([['Lines of this rule', m.matched], ['Lines remapped', m.remapped],
      ['Trades', m.trades], ['Net amount remapped (USD)', D.money(m.net_usd, 2)]]) +
      '<table class="hgt"><thead><tr><th class="l">From</th><th class="l">To</th><th class="r">Lines</th><th class="r">Debits USD</th><th class="r">Credits USD</th></tr></thead><tbody>' +
      (m.by_account.length ? m.by_account.map(function(b){ return '<tr><td class="l">' + esc(b.from_account) + '</td><td class="l diff">' + esc(b.to_account) + '</td><td class="r">' + b.lines +
        '</td><td class="r">' + D.money(b.dr_usd, 2) + '</td><td class="r">' + D.money(b.cr_usd, 2) + '</td></tr>'; }).join('') : '<tr><td class="l mut" colspan="5">No posting of that day would move.</td></tr>') +
      '</tbody></table>' + (m.lines.length ? '<div class="hgd-sub">Lines</div><table class="hgt"><thead><tr><th class="l">Line</th><th class="l">Trade</th><th class="l">Book</th><th class="l">Account</th><th class="l">New</th><th class="l">Dr/Cr</th><th class="l">Ccy</th><th class="r">Amount USD</th></tr></thead><tbody>' +
      m.lines.map(function(l){ return '<tr><td class="l">' + esc(l.line_id) + '</td><td class="l">' + HG.link('trade', l.trade_id) + '</td><td class="l">' + esc(l.book) + '</td><td class="l">' + esc(l.account) +
        '</td><td class="l diff">' + esc(l.new_account) + '</td><td class="l">' + esc(l.dr_cr) + '</td><td class="l">' + esc(l.ccy) + '</td><td class="r">' + HG.num(l.amount_usd) + '</td></tr>'; }).join('') + '</tbody></table>' : '');
  }

  function load(){
    if (!R) return;
    var go = function(){
      HG.api('/api/glmap/summary').then(function(s){
        HG.kpis(R.kpi, [{label: 'Mapping rules', value: s.rules, sub: s.accounts + ' accounts'}, {label: 'Requests awaiting approval', value: s.pending, tone: s.pending ? 'warn' : 'ok'},
          {label: 'Approved changes', value: s.approved_today, tone: 'info', sub: 'apply from the next business day'},
          {label: 'Postings off the mapping', value: s.breaks, tone: s.breaks ? 'bad' : 'ok', sub: 'visible postings'}]);
      }).catch(function(){});
      HG.api('/api/glmap/check').then(function(b){
        R.top.innerHTML = b.length ? D.panel('Postings that do not follow the mapping (' + b.length + ')', '<div class="tb"></div>') : '';
        if (b.length) HG.table(R.top.querySelector('.tb'), {rows: b.slice(0, 100), cols: [{k: 'posting_id', label: 'Posting'}, {k: 'date', label: 'Date'},
          {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id); }}, {k: 'product_id', label: 'Product'}, {k: 'posting_type', label: 'Posting type'},
          {k: 'actual', label: 'Accounts used', cls: 'diff'}, {k: 'expected', label: 'Mapping'}, {k: 'amount_usd', label: 'Amount USD', num: 2}, {k: 'issue', label: 'Issue'}]});
      }).catch(function(){});
      HG.api('/api/glmap/rules', {product: st.product, category: st.category}).then(function(rows){
        st.rows = rows;
        R.list.innerHTML = D.panel('Mapping rules (' + rows.length + ')', '<div class="tb"></div>');
        HG.table(R.list.querySelector('.tb'), {rows: rows, key: 'rule_id', selected: st.sel, onRow: function(r){ st.sel = r.rule_id; st.req = null; st.force = true; st.imp = null; load(); },
          cols: [{k: 'rule_id', label: 'Rule'}, {k: 'product', label: 'Product'}, {k: 'posting_type', label: 'Posting type'}, {k: 'category', label: 'Category'}, {k: 'role', label: 'Side'},
                 {k: 'account', label: 'Account'}, {k: 'account_name', label: 'Account name'}, {k: 'version', label: 'Ver', num: 0},
                 {k: 'next_account', label: 'Next', fmt: function(r){ return r.next_account ? '<span class="hgd-ov">' + esc(r.next_account + ' from ' + r.next_effective) + '</span>' : ''; }},
                 {k: 'pending_req', label: 'Pending', fmt: function(r){ return r.pending_req ? HG.badge('pending ' + r.pending_req) : ''; }}]});
        if (!st.sel && !st.req && rows.length) st.sel = rows[0].rule_id;
        detail();
      }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
      HG.api('/api/glmap/requests').then(function(rows){
        R.bottom.innerHTML = D.panel('Change requests (' + rows.length + ')', '<div class="tb"></div>');
        HG.table(R.bottom.querySelector('.tb'), {rows: rows, key: 'req_id', selected: st.req, fresh: st.fresh, empty: 'No request yet.',
          onRow: function(r){ st.req = r.req_id; st.sel = r.rule_id; st.force = true; st.imp = null;
            if (st.product || st.category) { st.product = ''; st.category = ''; R.bar.querySelector('[data-f=product]').value = ''; R.bar.querySelector('[data-f=category]').value = ''; }
            load(); R.detail.scrollTop = 0; },
          cols: [{k: 'req_id', label: 'Request'}, {k: 'product_id', label: 'Product'}, {k: 'posting_type', label: 'Posting type'}, {k: 'role', label: 'Side'},
                 {k: 'old_account', label: 'From'}, {k: 'new_account', label: 'To', cls: 'diff'}, {k: 'new_account_name', label: 'New account name'},
                 {k: 'requested_by', label: 'Requested by', fmt: function(r){ return D.who(r.requested_by, r.requested_at); }},
                 {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status); }},
                 {k: 'decided_by', label: 'Decided by', fmt: function(r){ return r.decided_by ? D.who(r.decided_by, r.decided_at) : ''; }},
                 {k: 'effective_from', label: 'Effective'}, {k: 'reason', label: 'Reason', cls: 'wrap'}]});
        st.fresh = {};
      }).catch(function(){});
    };
    if (st.meta) go(); else HG.api('/api/glmap/accounts').then(function(m){
      st.meta = m;
      R.bar.querySelector('[data-f=product]').innerHTML = D.opts(m.products.map(function(p){ return [p.product_id, p.label]; }), st.product, 'All products');
      go();
    });
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    var rule = st.rows.find(function(r){ return r.rule_id === st.sel; });
    if (!rule) { R.detail.innerHTML = D.panel('Rule', '<span class="mut">Select a rule or a request.</span>'); return; }
    var p = st.req ? HG.api('/api/glmap/requests') : Promise.resolve(null);
    p.then(function(reqs){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var req = reqs ? reqs.find(function(r){ return r.req_id === st.req; }) : null;
      var dates = (st.meta.dates || []).slice(0, 10);
      var info = HG.kv([['Rule', esc(rule.rule_id)], ['Product', esc(rule.product + ' (' + rule.product_id + ')')], ['Posting type', esc(rule.posting_type) + ' <span class="mut">' + esc(rule.category) + '</span>'],
        ['Side', esc(rule.role)], ['Account', esc(rule.account + ' ' + rule.account_name)], ['Version', rule.version + ', effective ' + esc(rule.effective_from)],
        ['Approved by', D.who(rule.approved_by, rule.approved_at)], ['Next change', rule.next_account ? esc(rule.next_account + ' from ' + rule.next_effective) : '<span class="mut">none</span>']]);
      var body;
      if (req) {
        body = D.panel('Request ' + req.req_id, HG.kv([['Status', HG.badge(req.status)], ['Change', esc(req.old_account + ' to ' + req.new_account + ' ' + req.new_account_name)],
          ['Reason', esc(req.reason)], ['Requested by (maker)', D.who(req.requested_by, req.requested_at)], ['Decided by', req.decided_by ? D.who(req.decided_by, req.decided_at) : '<span class="mut">pending</span>'],
          ['Effective', esc(req.effective_from || 'next business day after approval')]]) +
          '<div class="hgd-acts"><label>Preview on</label><select data-f="date">' + D.opts(dates) + '</select><button class="btn" data-a="preview">Preview impact</button></div>' +
          (req.status === 'pending approval' ? '<div class="hgd-acts"><input data-f="dnote" placeholder="Note" size="28"><button class="btn pri" data-a="approve">Approve</button>' +
            '<button class="btn danger" data-a="reject">Reject</button><button class="btn" data-a="withdraw">Withdraw</button></div><div class="mut">Four eyes: the approver is not ' + esc(req.requested_by) + '.</div>' : '') +
          '<div class="hgd-imp">' + impactHtml(st.imp) + '</div>');
      } else {
        var accs = st.meta.accounts.map(function(a){ return '<option value="' + esc(a.account) + '">' + esc(a.account_name) + '</option>'; }).join('');
        body = rule.pending_req ? D.panel('Change', '<span class="mut">Request ' + esc(rule.pending_req) + ' is awaiting approval; select it in the requests below.</span>') :
          D.panel('Propose a change', '<div class="hgform"><label>New account</label><input data-f="acc" list="hgd-accs" placeholder="' + esc(rule.account) + '"><datalist id="hgd-accs">' + accs + '</datalist>' +
          '<label>Account name (new account)</label><input data-f="accname"><label>Reason</label><textarea data-f="reason"></textarea>' +
          '<label>Preview on</label><select data-f="date">' + D.opts(dates) + '</select>' +
          '<span></span><span><button class="btn" data-a="preview">Preview impact</button> <button class="btn pri" data-a="request">Submit for approval</button></span></div><div class="hgd-imp">' + impactHtml(st.imp) + '</div>');
      }
      R.detail.innerHTML = D.panel('Rule ' + rule.rule_id, info) + body;
      R.detail.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var a = b.dataset.a;
          if (a === 'preview') {
            var q = req ? {req_id: req.req_id, date: D.val(R.detail, '[data-f=date]')} : {product_id: rule.product_id, posting_type: rule.posting_type, role: rule.role,
              account: D.val(R.detail, '[data-f=acc]') || rule.account, date: D.val(R.detail, '[data-f=date]')};
            HG.api('/api/glmap/impact', q).then(function(m){ st.imp = m; R.detail.querySelector('.hgd-imp').innerHTML = impactHtml(m); }).catch(function(e){ HG.toast(e.message, 'bad'); });
            return;
          }
          var p2 = a === 'request' ? D.act('/api/glmap/request', {rule_id: rule.rule_id, new_account: D.val(R.detail, '[data-f=acc]'), new_account_name: D.val(R.detail, '[data-f=accname]'),
              reason: D.val(R.detail, '[data-f=reason]')}, 'Request submitted')
            : D.act('/api/glmap/decide', {req_id: req.req_id, action: a, note: D.val(R.detail, '[data-f=dnote]')}, 'Request ' + a + (a === 'approve' ? 'd' : a === 'reject' ? 'ed' : 'n'));
          p2.then(function(r){ if (r && r.req_id) st.req = r.req_id; st.force = true; st.imp = null; load(); }).catch(function(){});
        });
      });
    });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'glmap', title: 'GL mapping changes', group: 'Reference data', order: 50,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<label>Product</label><select data-f="product"><option value="">All products</option></select><label>Category</label><select data-f="category">' +
        D.opts(['Settlement', 'Revaluation', 'FX translation', 'Margin'], '', 'All') + '</select>');
      R.bar.querySelector('[data-f=product]').addEventListener('change', function(){ st.product = this.value; st.sel = null; st.force = true; load(); });
      R.bar.querySelector('[data-f=category]').addEventListener('change', function(){ st.category = this.value; st.sel = null; st.force = true; load(); });
      D.guard(R.detail);
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.source === 'glmap' || ev.kind === 'amend') { if (ev.source === 'glmap' && ev.ref_id) st.fresh[ev.ref_id] = true; if (EL && !EL.hidden) soon(); } }
  });
})();
