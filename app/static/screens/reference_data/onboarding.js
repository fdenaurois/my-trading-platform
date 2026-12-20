/* Client onboarding: cases for the existing counterparties (complete) and the prospects in progress, with their seven steps. */
(function(){
  if (!window.HG || !window.HGD) return;
  var esc = HG.esc, D = HGD;
  var st = {status: 'open', q: '', sel: null, fresh: {}, rows: []}, R = null, EL = null;
  var DOC_STATES = ['not received', 'sent to client', 'in negotiation', 'agreed, awaiting signature', 'signed'];

  function load(){
    if (!R) return;
    HG.api('/api/onboarding/summary').then(function(s){
      HG.kpis(R.kpi, [
        {label: 'Prospects in progress', value: s.prospects - s.prospects_complete, tone: 'info', sub: s.prospects + ' prospects in total'},
        {label: 'Blocked cases', value: s.blocked, tone: s.blocked ? 'bad' : 'ok'},
        {label: 'Awaiting final approval', value: s.awaiting_approval, tone: s.awaiting_approval ? 'warn' : 'ok'},
        {label: 'Active counterparties', value: s.active, tone: 'ok', sub: 'onboarding complete'},
        {label: 'Steps recorded today', value: s.steps_today}]);
    }).catch(function(){});
    HG.api('/api/onboarding/docs', {case_id: 'UNASSIGNED'}).then(function(docs){          /* documents dropped without a case */
      if (!docs.length) { R.top.innerHTML = ''; return; }
      R.top.innerHTML = D.panel('Incoming documents to attach to a case (' + docs.length + ')',
        '<table class="hgt"><thead><tr><th class="l">Received</th><th class="l">Document</th><th class="l">From</th><th class="l">Channel</th></tr></thead><tbody>' +
        docs.map(function(f){ return '<tr><td class="l">' + esc(HG.dt(f.received_at)) + '</td><td class="l"><a href="#" class="obdoc-l" data-doc-id="' + esc(f.doc_id) + '">' + esc(f.title) +
          '</a> <span class="mut">' + esc(f.doc_id) + (f.file_name ? ', ' + esc(f.file_name) : '') + '</span></td><td class="l">' + esc(f.sender) + '</td><td class="l">' + esc(f.channel) + '</td></tr>'; }).join('') +
        '</tbody></table>');
      R.top.querySelectorAll('[data-doc-id]').forEach(function(b){ b.addEventListener('click', function(e){ e.preventDefault(); openDoc(b.dataset.docId); }); });
    }).catch(function(){});
    HG.api('/api/onboarding/cases', {status: st.status, q: st.q}).then(function(rows){
      st.rows = rows;
      var host = R.list; host.innerHTML = D.panel('Cases (' + rows.length + ')', '<div class="tb"></div>');
      HG.table(host.querySelector('.tb'), {rows: rows, key: 'case_id', selected: st.sel, fresh: st.fresh, empty: 'No case matches the filter.',
        onRow: function(r){ st.sel = r.case_id; st.force = true; load(); },
        cols: [{k: 'case_id', label: 'Case'}, {k: 'name', label: 'Counterparty'}, {k: 'type', label: 'Type'}, {k: 'country', label: 'Ctry'},
               {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status); }},
               {k: 'steps_done', label: 'Steps', fmt: function(r){ return D.dots(r.step_states) + ' ' + r.steps_done + '/7'; }},
               {k: 'current_step', label: 'Current step'}, {k: 'owner', label: 'Owner'},
               {k: 'updated_at', label: 'Updated', fmt: function(r){ return esc(HG.dt(r.updated_at)); }}]});
      st.fresh = {};
      if (!st.sel && rows.length) st.sel = rows[0].case_id;
      detail();
    }).catch(function(e){ R.list.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function detail(){
    var force = st.force; st.force = false;
    if (!D.canRender(R.detail, force)) return;
    if (!st.sel) { R.detail.innerHTML = D.panel('Case', '<span class="mut">Select a case.</span>'); return; }
    HG.api('/api/onboarding/case', {id: st.sel}).then(function(c){
      if (!D.canRender(R.detail, force)) return;
      R.detail._dirty = false;
      var lc = c.lei_check || {};
      var head = HG.kv([
        ['Case', esc(c.case_id) + ' ' + HG.badge(c.d_status)], ['Counterparty', esc(c.name) + ' <span class="mut">' + esc(c.cpty_id) + '</span>'],
        ['Type, country', esc(c.type + ', ' + c.country)], ['Products', esc(c.products)], ['Owner (maker)', esc(c.owner)],
        ['Opened', esc(HG.dt(c.opened_at))], ['Target date', esc(c.target_date)],
        ['Final approval', c.d_approved_by ? D.who(c.d_approved_by, c.d_completed_at) : '<span class="mut">not yet</span>']]);
      var steps = '<table class="hgt"><thead><tr><th class="l">#</th><th class="l">Step</th><th class="l">Team</th><th class="l">State</th><th class="l">Since</th><th class="l">By</th><th class="l">Note</th></tr></thead><tbody>' +
        c.steps.map(function(s){
          return '<tr><td class="l">' + s.step_no + '</td><td class="l">' + esc(s.step) + '</td><td class="l">' + esc(s.team) + '</td><td class="l">' + HG.badge(s.state) +
            '</td><td class="l">' + esc(HG.dt(s.since)) + '</td><td class="l">' + esc(s.actor || '') + '</td><td class="l wrap">' + esc(s.blocked_reason || s.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      var open = c.d_status !== 'complete';
      var stepOpts = c.steps.filter(function(s){ return s.step_no < 7; }).map(function(s){ return [s.step_no, s.step_no + ' ' + s.step + ' (' + s.state + ')']; });
      var nextStep = (c.steps.find(function(s){ return s.state !== 'complete'; }) || {}).step_no || 1;
      var actForm = open ? '<div class="hgd-sub">Record a step action</div><div class="hgform">' +
        '<label>Step</label><select data-f="step">' + D.opts(stepOpts, nextStep > 6 ? 6 : nextStep) + '</select>' +
        '<label>Action</label><select data-f="action">' + D.opts([['start', 'Start'], ['complete', 'Complete'], ['block', 'Block with a reason'], ['unblock', 'Unblock (resolution)'], ['note', 'Add a note']]) + '</select>' +
        '<label>Note or reason</label><textarea data-f="note" placeholder="Reason for a block, resolution, or comment"></textarea>' +
        '<span></span><span><button class="btn pri" data-a="act">Record</button></span></div>' : '';
      var docs = '<table class="hgt"><thead><tr><th class="l">Document</th><th class="l">Status</th>' + (open ? '<th class="l">Update</th>' : '') + '</tr></thead><tbody>' +
        (c.docs || []).map(function(d, i){
          return '<tr><td class="l">' + esc(d.doc) + '</td><td class="l">' + HG.badge(d.status) + '</td>' + (open ? '<td class="l"><select data-doc="' + i + '">' +
            D.opts(DOC_STATES, d.status) + '</select> <button class="btn" data-a="doc" data-i="' + i + '">Save</button></td>' : '') + '</tr>'; }).join('') + '</tbody></table>';
      var lei = HG.kv([['LEI', esc(lc.lei)], ['Format (18 characters and 2 check digits)', lc.format_ok ? '<span class="ok">valid</span>' : '<span class="bad">fails</span>'],
        ['Check digits (ISO 7064 mod 97)', lc.check_digits_ok == null ? '' : lc.check_digits_ok ? '<span class="ok">valid</span>' : '<span class="mut">not valid (fictional identifier)</span>'],
        ['Registry status', c.lei_registry_status ? '<span class="hgb ' + (c.lei_registry_status === 'Issued' ? 'ok' : 'bad') + '">' + esc(c.lei_registry_status) + '</span>' : '<span class="mut">not checked</span>']]
        .concat(c.reference_data && c.reference_data.lei !== c.lei ? [['LEI in reference data', '<span class="diff">' + esc(c.reference_data.lei) + '</span>']] : []));
      var cs = c.steps[4], cr = cs.request;
      var cform = '<div class="hgform"><label>Limit (USD)</label><input data-f="limit" type="number" step="1000000" value="25000000">' +
                  '<label>Maximum tenor (years)</label><input data-f="tenor" type="number" value="5"><label>Reason</label><input data-f="creason" value="Onboarding case ' + esc(c.case_id) + '">' +
                  '<span></span><span><button class="btn pri" data-a="credit">Request credit line</button></span></div>';
      var cdead = cr && (cr.status === 'withdrawn' || cr.status === 'rejected');     /* a closed request: a new one can be sent */
      var credit = cr ? HG.kv([['Request', esc(cr.req_id) + ' ' + HG.badge(cr.status)], ['Limit (USD)', D.money(cr.new_limit)], ['Maximum tenor', (cr.new_tenor || '') + ' years'],
                              ['Requested by', D.who(cr.requested_by, cr.requested_at)], ['Decided by', D.who(cr.decided_by, cr.decided_at)]]) +
                        (cdead ? (open ? '<div class="hgd-sub">New request</div>' + cform : '')
                               : '<div class="mut">Credit risk approves it on the ' + HG.link('screen', 'limitscfg', 'Limit Changes') + ' screen.</div>')
        : c.credit_line ? HG.kv([['Credit line', D.money(c.credit_line.limit_usd) + ' USD, ' + c.credit_line.tenor_max_years + ' years'], ['Status', HG.badge(c.credit_line.status)]])
        : (open ? cform : '<span class="mut">none</span>');
      var approve = open ? '<div class="hgd-acts"><button class="btn pri" data-a="approve">Approve case</button><span class="mut">Four eyes: not the case owner (' + esc(c.owner) +
        ') nor the person who set the product permissions. Needs steps 1 to 6 complete.</span></div>' : '';
      var hist = '<table class="hgt"><thead><tr><th class="l">Time</th><th class="l">Step</th><th class="l">Action</th><th class="l">By</th><th class="l">Note</th></tr></thead><tbody>' +
        (c.history || []).slice().reverse().map(function(a){
          return '<tr><td class="l">' + esc(HG.dt(a.ts)) + '</td><td class="l">' + a.step_no + '</td><td class="l">' + esc(a.action + (a.detail ? ': ' + a.detail : '')) +
            '</td><td class="l">' + esc(a.actor) + '</td><td class="l wrap">' + esc(a.note || '') + '</td></tr>'; }).join('') + '</tbody></table>';
      var file = '<table class="hgt"><thead><tr><th class="l">Received</th><th class="l">Document</th><th class="l">Step</th><th class="l">From</th><th class="l">Channel</th></tr></thead><tbody>' +
        ((c.file || []).length ? c.file.map(function(f){
          return '<tr><td class="l">' + esc(HG.dt(f.received_at)) + '</td><td class="l"><a href="#" class="obdoc-l" data-doc-id="' + esc(f.doc_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.doc_id) + (f.file_name ? ', ' + esc(f.file_name) : '') + '</span></td><td class="l">' + (f.step_no || '') +
            '</td><td class="l wrap">' + esc(f.sender) + '</td><td class="l wrap">' + esc(f.channel) + '</td></tr>'; }).join('')
          : '<tr><td class="l mut" colspan="5">No document on file.</td></tr>') + '</tbody></table>';
      R.detail.innerHTML = D.panel(c.name, head + approve) + D.panel('Case file: documents received', file) + D.panel('Steps', steps + actForm) + D.panel('Legal documents', docs) +
        D.panel('LEI check', lei) + D.panel('Credit line request', credit) +
        D.panel('Settlement instructions on file', c.ssi && c.ssi.length ? '<div class="tb"></div>' : '<span class="mut">none loaded yet</span>') + D.panel('History', hist);
      var tb = R.detail.querySelector('.tb');
      if (tb) HG.table(tb, {rows: c.ssi, cols: [{k: 'ccy', label: 'Ccy'}, {k: 'agent_bic', label: 'Agent BIC'}, {k: 'agent_name', label: 'Agent'}, {k: 'account', label: 'Account'}, {k: 'rail', label: 'Rail'}]});
      wire(c);
    }).catch(function(e){ R.detail.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  /* a document of the case file, shown as a sheet of paper */
  function openDoc(id){
    var dlg = document.getElementById('obdoc');
    if (!dlg) {
      dlg = document.createElement('dialog'); dlg.id = 'obdoc'; dlg.setAttribute('aria-label', 'Document');
      dlg.innerHTML = '<div class="obd-h"><b class="obd-t"></b><span class="obd-m"></span><span class="sp"></span><button type="button" class="obd-x" aria-label="Close">&times;</button></div>' +
        '<div class="obd-meta"></div><div class="obd-assign"></div><div class="obd-b"><pre class="obd-p"></pre><div class="obd-file"></div></div><div class="obd-f">NOT A REAL DOCUMENT: fictional parties, people, identifiers and events</div>';
      document.body.appendChild(dlg);
      dlg.querySelector('.obd-x').addEventListener('click', function(){ dlg.close(); });
    }
    HG.api('/api/onboarding/doc', {id: id}).then(function(d){
      dlg.querySelector('.obd-t').textContent = d.title;
      dlg.querySelector('.obd-m').textContent = d.doc_id + ', ' + (d.case_name || 'no case yet');
      dlg.querySelector('.obd-meta').innerHTML = HG.kv([['Received', esc(HG.dt(d.received_at))], ['From', esc(d.sender)], ['Channel', esc(d.channel)], ['Kind', esc(d.kind)], ['Step', (d.step_no ? d.step_no + ' ' : '') + esc(d.step)]]
        .concat(d.file_name ? [['File', esc(d.file_name) + ' <span class="mut">' + esc(d.mime) + ', ' + Math.ceil(d.size_bytes / 1024) + ' KB</span>']] : []));
      var abox = dlg.querySelector('.obd-assign'); abox.innerHTML = '';
      if (/^OD-U/.test(d.doc_id)) {                     /* a dropped document: attach it to a case and a step */
        HG.api('/api/onboarding/cases', {}).then(function(cs){
          abox.innerHTML = '<div class="hgform obd-af"><label>Attach to case</label><select data-f="acase">' +
            D.opts(cs.map(function(c){ return [c.case_id, c.case_id + ' ' + c.name]; }), d.case_id === 'UNASSIGNED' ? '' : d.case_id, 'choose a case') + '</select>' +
            '<label>Step</label><select data-f="astep">' + D.opts([[0, 'not assigned'], [1, '1 KYC and sanctions screening'], [2, '2 LEI check'], [3, '3 Legal documents'],
              [4, '4 Settlement instructions'], [5, '5 Credit line request'], [6, '6 Product permissions'], [7, '7 Final approval']], d.step_no) + '</select>' +
            '<label>Note</label><input data-f="anote" placeholder="Why this case and step" value="' + esc(d.assign_note || '') + '">' +
            '<span></span><span><button type="button" class="btn pri" data-a="assign">Attach</button> <span class="mut">' +
            (d.assigned_by ? 'Attached by ' + esc(d.assigned_by) + ' ' + esc(HG.dt(d.assigned_at)) : d.case_id === 'UNASSIGNED' ? 'Received without a case' : 'Dropped in the folder of the case') + '</span></span></div>';
          abox.querySelector('[data-a=assign]').addEventListener('click', function(){
            D.act('/api/onboarding/doc/assign', {doc_id: d.doc_id, case_id: abox.querySelector('[data-f=acase]').value, step_no: +abox.querySelector('[data-f=astep]').value,
              note: abox.querySelector('[data-f=anote]').value}, 'Document attached').then(function(r){ st.sel = r.case_id; st.force = true; load(); openDoc(d.doc_id); }).catch(function(){});
          });
        }).catch(function(){});
      }
      var pre = dlg.querySelector('.obd-p'), fbox = dlg.querySelector('.obd-file');
      pre.textContent = d.body || ''; pre.hidden = !d.body; fbox.innerHTML = '';
      if (d.file_name && !d.body) {                     /* a dropped file that is not text: shown from the service */
        HG.api('/api/onboarding/file', {id: d.doc_id}).then(function(f){
          var url = 'data:' + f.mime + ';base64,' + f.base64;
          if (/^image\//.test(f.mime)) fbox.innerHTML = '<img alt="' + esc(f.file_name) + '" src="' + url + '">';
          else if (f.mime === 'application/pdf') fbox.innerHTML = '<embed type="application/pdf" src="' + url + '">';
          else fbox.innerHTML = '<a class="obdoc-l" download="' + esc(f.file_name) + '" href="' + url + '">Download ' + esc(f.file_name) + '</a>';
        }).catch(function(e){ fbox.textContent = e.message; });
      }
      if (!dlg.open) dlg.showModal();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }
  function wire(c){
    R.detail.querySelectorAll('[data-doc-id]').forEach(function(b){
      b.addEventListener('click', function(e){ e.preventDefault(); openDoc(b.dataset.docId); });
    });
    R.detail.querySelectorAll('button[data-a]').forEach(function(b){
      b.addEventListener('click', function(){
        var a = b.dataset.a, p;
        if (a === 'act') p = D.act('/api/onboarding/act', {case_id: c.case_id, step_no: +D.val(R.detail, '[data-f=step]'), action: D.val(R.detail, '[data-f=action]'), note: D.val(R.detail, '[data-f=note]')}, 'Step updated');
        else if (a === 'doc') p = D.act('/api/onboarding/act', {case_id: c.case_id, step_no: 3, action: 'doc', doc: c.docs[+b.dataset.i].doc, doc_status: R.detail.querySelector('[data-doc="' + b.dataset.i + '"]').value}, 'Document updated');
        else if (a === 'credit') p = D.act('/api/onboarding/credit', {case_id: c.case_id, limit: +D.val(R.detail, '[data-f=limit]'), tenor: +D.val(R.detail, '[data-f=tenor]'), reason: D.val(R.detail, '[data-f=creason]')}, 'Credit line request sent to credit risk');
        else if (a === 'approve') p = D.act('/api/onboarding/act', {case_id: c.case_id, action: 'approve', note: ''}, 'Case approved');
        if (p) p.then(function(){ st.force = true; load(); }).catch(function(){});
      });
    });
  }

  var soon = HGD.debounce(load, 300);
  HG.register({id: 'onboarding', title: 'Client onboarding', group: 'Reference data', order: 10,
    mount: function(el){
      EL = el;
      R = D.frame(el, '<label>Show</label><select data-f="status">' + D.opts([['open', 'Open cases'], ['', 'All cases'], ['blocked', 'Blocked'], ['in progress', 'In progress'], ['complete', 'Complete']], st.status) + '</select>' +
        '<input type="search" data-f="q" placeholder="Search name, LEI, case">');
      R.detail.parentNode.dataset.cols = 'minmax(0,1fr) 8px minmax(520px,1fr)';   /* the case detail holds the case file: half of the width */
      R.bar.querySelector('[data-f=status]').addEventListener('change', function(){ st.status = this.value; st.sel = null; st.force = true; load(); });
      D.guard(R.detail);
      R.bar.querySelector('[data-f=q]').addEventListener('input', HGD.debounce(function(){ st.q = R.bar.querySelector('[data-f=q]').value; load(); }, 300));
      this.onClock = HGD.clockWatch(el, load);
      load();
    },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.source === 'onboarding' || ev.source === 'limitscfg') { if (ev.ref_id) st.fresh[ev.ref_id] = true; if (EL && !EL.hidden) soon(); } }
  });
})();
