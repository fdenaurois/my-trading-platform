/* Corporate actions, the work of the day: the cases and notices received, and on a case the notices side by side, the terms,
   holdings and loans, entitlements, elections, files, and the proposals with their decision. Drawn in the Corporate Actions tab of
   market_events.js (window.HGCA).
   API: /api/ca/list, /api/ca/case, /api/ca/file, POST /api/ca/file/link|propose|decide */
(function(){
  if (!window.HG || !window.HGB) return;
  var esc = HG.esc, B = HGB, S = {sel: null}, keep = {};
  var TONE = {pending: 'warn', approved: 'ok', rejected: 'bad', closed: 'ok', instructed: 'info', 'elections open': 'warn', 'terms to validate': 'bad', 'event validated': 'warn', 'deadline passed': 'bad'};
  function me(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function setMe(v){ try { localStorage.setItem('hg_user', v); } catch (x) {} }
  function n0(v){ return HG.num(v, 0); }
  function n2(v){ return HG.num(v, 2); }
  function badge(s){ return '<span class="hgb ' + (TONE[s] || 'mut') + '">' + esc(s) + '</span>'; }
  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function tbl(head, rows){
    return '<div class="hgtw"><table class="hgt"><thead><tr>' + head.map(function(h){ return '<th class="' + (h[1] || 'l') + '">' + esc(h[0]) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.map(function(x){ return '<tr>' + x.map(function(c, i){ return '<td class="' + (head[i][1] || 'l') + '">' + c + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table></div>';
  }

  function fileDialog(id){
    HG.api('/api/ca/file', {id: id}).then(function(f){
      var d = document.getElementById('cadlg');
      if (!d) {
        d = document.createElement('dialog'); d.id = 'cadlg';
        d.innerHTML = '<div class="rcd-h"><b class="rcd-t"></b><span class="rcd-m"></span><span class="sp"></span><button type="button" class="rcd-x" aria-label="Close">&times;</button></div><div class="rcd-b"></div>' +
          '<div class="rcd-f">NOT A REAL DOCUMENT: fictional parties, people, identifiers and figures</div>';
        document.body.appendChild(d);
        d.querySelector('.rcd-x').addEventListener('click', function(){ d.close(); });
      }
      d.querySelector('.rcd-t').textContent = f.title; d.querySelector('.rcd-m').textContent = f.file_id + ', ' + f.file_name;
      d.querySelector('.rcd-b').innerHTML = HG.kv([['Received', esc(HG.dt(f.received_at))], ['From', esc(f.sender || '')],
        ['Linked to', f.cases.length ? esc(f.cases.join(', ')) : '<span class="mut">no case</span>']]) + '<div class="rcd-sub">File as received</div><pre class="rcd-p"></pre>';
      d.querySelector('.rcd-p').textContent = f.body || '(no text: ' + f.mime + ', ' + f.size_bytes + ' bytes)';
      if (!d.open) d.showModal();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function load(el){
    if (!el.dataset.built) {
      el.dataset.built = '1';
      el.innerHTML = '<div data-r="kpi"></div><div class="hgsplit" data-cols="minmax(0,1fr) 8px minmax(640px,1.25fr)"><div class="panel"><div class="ph">Corporate action cases</div><div class="pb"><div data-r="cases"></div>' +
        '<div class="bsec">Notices received</div><div data-r="notices"></div></div></div>' +
        '<div class="panel"><div class="ph">Case</div><div class="pb" data-r="case"><div class="mut">Select a case.</div></div></div></div>';
    }
    return HG.api('/api/ca/list').then(function(d){
      var k = d.kpis;
      HG.kpis(r(el, 'kpi'), [{label: 'Open cases', value: k.open, tone: k.open ? 'warn' : 'ok'}, {label: 'Closed', value: k.closed}, {label: 'To decide', value: k.to_decide, tone: k.to_decide ? 'warn' : ''},
        {label: 'Answers missing', value: k.missing, tone: k.missing ? 'bad' : 'ok'}, {label: 'Premium at stake, USD', value: n0(k.at_stake), sub: 'face of new notes'},
        {label: 'Next deadline', value: k.next_deadline ? HG.hm(k.next_deadline) : 'none'}]);
      HG.table(r(el, 'cases'), {key: 'case_id', rows: d.cases, selected: S.sel, empty: 'No case.', onRow: function(x){ S.sel = x.case_id; load(el); }, cols: [
        {k: 'case_id', label: 'Case'}, {k: 'security', label: 'Security'}, {k: 'event_type', label: 'Event'},
        {label: 'Status', fmt: function(x){ return badge(x.status); }}, {label: 'To decide', fmt: function(x){ return x.pending ? '<span class="hgb warn">' + x.pending + '</span>' : ''; }},
        {label: 'Deadline', fmt: function(x){ return x.deadline ? esc(HG.hm(x.deadline)) : ''; }}, {k: 'book_face', label: 'Held, face', num: 0},
        {label: 'No answer', fmt: function(x){ return x.missing || ''; }}]});
      HG.table(r(el, 'notices'), {rows: d.notices, empty: 'None.', cols: [{k: 'notice_id', label: 'Notice'}, {label: 'Received', fmt: function(x){ return esc(HG.dt(x.received_at)); }},
        {k: 'security', label: 'Security'}, {k: 'sender', label: 'From'}, {label: 'Case', fmt: function(x){ return x.case_id ? esc(x.case_id) : '<span class="mut">not held</span>'; }}]});
      if (S.sel) detail(el, S.sel);
    }).catch(function(e){ B.err(r(el, 'cases'), e); });
  }

  function planText(p, k){
    var d = p.detail || {}, h = '';
    if (p.action === 'event') h = HG.kv(k.term_fields.map(function(f){ return [f.label, esc(d.terms[f.key] || 'none')]; }));
    if (p.action === 'message') h = '<div class="fd-mail"><div><span class="mut">' + esc((k.kinds.filter(function(x){ return x.code === d.kind; })[0] || {}).label) + ', to</span> ' + esc(d.to.join(', ')) + '</div><div><span class="mut">Subject</span> ' + esc(d.subject) + '</div><pre></pre></div>';
    if (p.action === 'entitle') h = tbl([['Account'], ['From custodian', 'r'], ['By claim', 'r'], ['Called', 'r'], ['Cash, USD', 'r']], d.rows.map(function(x){
      return [esc(x.name), n0(x.from_custodian), x.claim_face ? n0(x.claim_face) : '', n0(x.called), n2(x.cash)]; }).concat([['<b>Total</b>', '', '', '<b>' + n0(d.total.called) + '</b>', '<b>' + n2(d.total.cash) + '</b>']])) +
      d.claims.map(function(c){ return '<div class="fd-q">Claim ' + esc(c.claim_id) + ' on ' + esc(c.on) + ' for ' + esc(c.name) + ': ' + n0(c.called) + ' called, USD ' + n2(c.cash) + '</div>'; }).join('');
    if (p.action === 'election') h = HG.kv([['Account', esc(d.name)], ['Election', d.option ? esc(d.option) + ' for ' + n0(d.face) : 'for ' + n0(d.face) + ', Treasury chooses'], [d.file_id ? 'Answer in' : 'Question', d.file_id ? '<a href="#" data-rf="' + esc(d.file_id) + '">' + esc(d.file_id) + '</a>' : esc(d.question || '')]]);
    if (p.action === 'instruct') h = tbl([['Account'], ['Option'], ['Face', 'r'], ['Basis']], d.lines.map(function(x){ return [esc(x.name), esc(x.option), n0(x.face), esc(x.basis)]; }));
    return h + (d.checks || []).map(function(c){ return '<div class="bwarn">' + esc(c) + '</div>'; }).join('');
  }

  function detail(el, id){
    var box = r(el, 'case');
    HG.api('/api/ca/case', {id: id}).then(function(k){
      if (S.sel !== id) return;
      var K = k.case_id, last = keep['_sel'];
      if (last === K) box.querySelectorAll('[data-p]').forEach(function(i){ keep[K + i.dataset.p] = i.type === 'checkbox' ? i.checked : i.value; });
      keep['_sel'] = K;
      function kv(p, dflt){ return keep[K + p] != null ? keep[K + p] : (dflt == null ? '' : dflt); }
      var h = '<div class="bhead"><b>' + esc(K) + '</b> ' + badge(k.status) + ' ' + esc(k.security) + ', ' + esc(k.event_type.toLowerCase()) + '</div>';
      h += '<div class="bsec">Terms</div>' + tbl([['']].concat(k.notices.map(function(n){ return [n.notice_id + ', ' + n.sender.split(',')[0]]; })).concat([['Event record']]), k.fields.concat(k.term_fields.filter(function(t){
        return !k.fields.some(function(f){ return f.key === t.key; }); })).map(function(f){
          var vals = k.notices.map(function(n){ return n.terms[f.key]; }).filter(Boolean), diff = vals.some(function(v){ return v !== vals[0]; });
          return [esc(f.label)].concat(k.notices.map(function(n){ var v = n.terms[f.key]; return v ? (diff ? '<b class="neg">' + esc(v) + '</b>' : esc(v)) : ''; })).concat([k.terms && k.terms[f.key] ? '<b>' + esc(k.terms[f.key]) + '</b>' : '']); })) +
        '<div class="mut">' + (k.terms_by ? 'Event record: ' + esc(k.terms_by) + '.' : 'No event record yet.') + '</div>';
      h += '<div class="bsec">Holdings by account</div>' + tbl([['Account'], ['Name'], ['Our books', 'r'], ['Custodian', 'r'], ['Difference', 'r']], k.holdings.map(function(x){
        return [esc(x.account), esc(x.name), n0(x.book_face), n0(x.custodian_face), x.difference ? '<b class="neg">' + n0(x.difference) + '</b>' : '']; }).concat([['', '<b>Total</b>', '<b>' + n0(k.book_face) + '</b>', '<b>' + n0(k.custodian_face) + '</b>', '']]));
      h += '<div class="bsec">Securities out on loan</div>' + (k.loans.length ? tbl([['Loan'], ['Account'], ['Borrower'], ['Face', 'r'], ['From'], ['Due'], ['Note']], k.loans.map(function(x){
        return ['<span class="nw">' + esc(x.loan_id) + '</span>', esc(x.account_name), esc(x.borrower), n0(x.face), '<span class="nw">' + esc(String(x.start_date).slice(0, 10)) + '</span>', '<span class="nw">' + esc(String(x.due_date).slice(0, 10)) + '</span>', esc(x.note)]; })) : '<div class="mut">None.</div>');
      if (k.voluntary) {
        h += '<div class="bsec">Elections</div>' + tbl([['Account'], ['Holding', 'r'], ['Election'], ['Face', 'r'], ['Recorded'], ['At stake', 'r']], k.elections.map(function(x){ var e = x.election;
          return [esc(x.name), n0(x.face), e ? esc(e.option) : '<b class="neg nw">no answer</b>', e ? n0(e.face) : '', e ? esc(HG.dt(e.at)) + ' <span class="mut">' + esc(e.source) + '</span>' : '', e || k.instruction ? '' : n0(x.at_stake)]; }));
        if (k.instruction) h += '<div class="' + (k.instruction.confirmed_at ? 'mut' : 'bwarn') + '">Sent to the custodian ' + esc(HG.hm(k.instruction.sent_at)) + ' by ' + esc(k.instruction.sent_by) + (k.instruction.confirmed_at ? ', confirmed ' + esc(HG.hm(k.instruction.confirmed_at)) : ', awaiting confirmation') + '.</div>';
      } else if (k.entitlements) h += '<div class="bsec">Entitlements agreed</div>' + HG.kv([['Expected ' + esc(k.terms.payment_date), '<b>USD ' + n2(k.entitlements.total.cash) + '</b>'], ['Face called', n0(k.entitlements.total.called)],
        ['Claims', k.entitlements.claims.map(function(c){ return esc(c.claim_id + ' on ' + c.on) + ', USD ' + n2(c.cash); }).join('<br>') || 'none'], ['Agreed by', esc(k.entitled_by)]]);
      h += '<div class="bsec">Messages sent</div>' + (k.messages.length ? k.messages.map(function(m){ return '<div class="rc-line"><b>' + esc(HG.dt(m.sent_at)) + '</b> ' + esc(m.subject) + ' <span class="mut">to ' + esc(m.accounts.join(', ')) + ', ' + esc(m.sent_by) + '</span></div>'; }).join('') : '<div class="mut">None.</div>');
      h += '<div class="bsec">Files received on this case</div>' + (k.files.length ? k.files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + ', linked ' + esc(f.linked_by || '') + '</span></div>'; }).join('') : '<div class="mut">None.</div>');
      if (k.unlinked_files.length) h += '<div class="rc-line mut">Received and not linked to a case:</div>' + k.unlinked_files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + '</span> <button type="button" class="btn" data-link="' + esc(f.file_id) + '">Link to this case</button></div>'; }).join('');

      h += '<div class="bsec">Proposals</div>' + (k.proposals.length ? k.proposals.slice().reverse().map(function(p){ var P = p.prop_id;
        var s = '<div class="rc-prop" data-prop="' + esc(P) + '"><div><b>' + esc(P) + '</b> ' + badge(p.status) + ' ' + esc(p.label) + ' <span class="mut">for ' + esc(p.team) + '</span></div>' + planText(p, k) +
          HG.kv([['Reason', esc(p.reason)], ['Proposed', esc(p.proposed_by) + ', ' + esc(HG.hm(p.proposed_at))],
            ['Decision', p.decided_by ? esc(p.status) + ' by ' + esc(p.decided_by) + ', ' + esc(HG.hm(p.decided_at)) + (p.choice ? ': <b>' + esc(p.choice) + '</b>' : '') + (p.note ? ' ' + esc(p.note) : '') : '<span class="mut">awaiting ' + esc(p.team) + '</span>']]);
        if (p.status === 'pending') s += '<div class="hgform rc-form"><label>Decided by</label><input data-p="dby' + P + '" value="' + esc(kv('dby' + P)) + '" placeholder="a person in ' + esc(p.team) + ', not the proposer">' +
          (p.team === 'Treasury' ? '<label>Decision</label><select data-p="ch' + P + '">' + k.options.map(function(c){ return '<option value="' + c.code + '"' + (kv('ch' + P) === c.code ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' : '') +
          '<label>Note</label><input data-p="nt' + P + '" value="' + esc(kv('nt' + P)) + '"><span></span><span><button type="button" class="btn pri" data-dec="approve" data-id="' + esc(P) + '">' + (p.action === 'message' ? 'Approve and send' : 'Approve') + '</button> ' +
          '<button type="button" class="btn" data-dec="reject" data-id="' + esc(P) + '">Reject</button></span></div>';
        return s + '</div>'; }).join('') : '<div class="mut">Nothing proposed yet.</div>');

      var act = kv('act', k.voluntary ? 'message' : 'event');
      h += '<div class="bsec">Work on the case</div><div class="hgform rc-form"><label>Acting as</label><input data-p="actor" value="' + esc(kv('actor', me())) + '">' +
        '<label>Action</label><select data-p="act">' + k.actions.map(function(a){ return '<option value="' + a.code + '"' + (act === a.code ? ' selected' : '') + '>' + esc(a.label) + '</option>'; }).join('') + '</select></div>';
      h += '<div data-for="event" class="hgform rc-form">' + k.term_fields.map(function(f){ return '<label>' + esc(f.label) + '</label><input data-p="t_' + f.key + '" value="' + esc(kv('t_' + f.key, k.terms ? k.terms[f.key] : '')) + '">'; }).join('') + '</div>';
      if (!k.voluntary) h += '<div data-for="entitle">' + tbl([['Account'], ['From custodian', 'r'], ['By claim', 'r'], ['Claim on']], k.holdings.map(function(x){ var a = x.account;
        return [esc(x.name), '<input size="11" data-p="ec' + a + '" value="' + esc(kv('ec' + a, x.custodian_face)) + '">', '<input size="11" data-p="ef' + a + '" value="' + esc(kv('ef' + a)) + '">', '<input size="20" data-p="eo' + a + '" value="' + esc(kv('eo' + a)) + '" placeholder="borrower">']; })) + '</div>';
      h += '<div data-for="message" class="hgform rc-form"><label>Kind</label><select data-p="kind">' + k.kinds.map(function(c){ return '<option value="' + c.code + '"' + (kv('kind') === c.code ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' +
        '<label>Accounts</label><span>' + k.holdings.filter(function(x){ return x.kind === 'client'; }).map(function(x){ return '<label class="ca-ck"><input type="checkbox" data-p="ac' + x.account + '"' + (kv('ac' + x.account) ? ' checked' : '') + '> ' + esc(x.name) + '</label>'; }).join(' ') + '</span>' +
        '<label>Subject</label><input data-p="subject" value="' + esc(kv('subject')) + '"><label>Message</label><textarea data-p="body" rows="6">' + esc(kv('body')) + '</textarea></div>';
      if (k.voluntary) h += '<div data-for="election" class="hgform rc-form"><label>Account</label><select data-p="eacc">' + k.holdings.map(function(x){ return '<option value="' + x.account + '"' + (kv('eacc') === x.account ? ' selected' : '') + '>' + esc(x.name) + '</option>'; }).join('') + '</select>' +
        '<label>Option</label><select data-p="eopt">' + k.options.map(function(c){ return '<option value="' + c.code + '"' + (kv('eopt') === c.code ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' +
        '<label>Face</label><input data-p="eface" value="' + esc(kv('eface')) + '"><label>Answer in file</label><input data-p="efile" value="' + esc(kv('efile')) + '" placeholder="CF-03, for a client">' +
        '<label>Question</label><input data-p="eq" value="' + esc(kv('eq')) + '" placeholder="for Treasury, on the bank\'s own bonds"></div>';
      h += '<div class="hgform rc-form"><label>Reason</label><input data-p="reason" value="' + esc(kv('reason')) + '" placeholder="why, with the evidence"><span></span><span><button type="button" class="btn pri" data-go="propose">Propose</button></span></div>';
      var sc = box.scrollTop; box.innerHTML = h; box.scrollTop = sc;
      k.proposals.forEach(function(p){ if (p.action === 'message') { var pre = box.querySelector('[data-prop="' + p.prop_id + '"] pre'); if (pre) pre.textContent = p.detail.body; } });
      function inp(p){ return box.querySelector('[data-p="' + p + '"]'); }
      function val(p){ var i = inp(p); return i ? i.value.trim() : ''; }
      function show(){ var a = val('act'); box.querySelectorAll('[data-for]').forEach(function(e){ e.style.display = e.dataset.for === a ? '' : 'none'; }); }
      inp('act').addEventListener('change', show); show();
      function done(m){ return function(){ Object.keys(keep).forEach(function(q){ if (q.indexOf(K) === 0 && q !== K + 'actor') delete keep[q]; }); keep['_sel'] = null; HG.toast(m, 'ok'); load(el); }; }
      function fail(e){ HG.toast(e.message, 'bad'); }
      box.querySelectorAll('[data-rf]').forEach(function(a){ a.addEventListener('click', function(ev){ ev.preventDefault(); fileDialog(a.dataset.rf); }); });
      box.querySelectorAll('[data-link]').forEach(function(b){ b.addEventListener('click', function(){
        HG.post('/api/ca/file/link', {file_id: b.dataset.link, case_id: K, actor: val('actor') || 'Corporate Actions'}).then(done('File linked'), fail); }); });
      box.querySelector('[data-go]').addEventListener('click', function(){ setMe(val('actor'));
        var a = val('act'), q = {case_id: K, action: a, reason: val('reason'), actor: val('actor')};
        if (a === 'event') { q.terms = {}; k.term_fields.forEach(function(f){ q.terms[f.key] = val('t_' + f.key); }); }
        if (a === 'entitle') q.rows = k.holdings.map(function(x){ return {account: x.account, from_custodian: val('ec' + x.account), claim_face: val('ef' + x.account), claim_on: val('eo' + x.account)}; });
        if (a === 'message') { q.kind = val('kind'); q.subject = val('subject'); q.body = val('body'); q.accounts = k.holdings.filter(function(x){ var i = inp('ac' + x.account); return i && i.checked; }).map(function(x){ return x.account; }); }
        if (a === 'election') { q.account = val('eacc'); q.option = val('eopt'); q.face = val('eface'); q.file_id = val('efile'); q.question = val('eq'); }
        HG.post('/api/ca/propose', q).then(done('Proposed'), fail); });
      box.querySelectorAll('[data-dec]').forEach(function(b){ b.addEventListener('click', function(){ var P = b.dataset.id;
        HG.post('/api/ca/decide', {prop_id: P, decision: b.dataset.dec, choice: val('ch' + P), note: val('nt' + P), actor: val('dby' + P)}).then(done('Decision recorded'), fail); }); });
    }).catch(function(e){ B.err(box, e); });
  }
  window.HGCA = {load: load};
})();
