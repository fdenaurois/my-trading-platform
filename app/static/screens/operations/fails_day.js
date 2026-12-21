/* Failed trade management, the work of the day on a fail: the case, the three records the cause is found in, the files
   received, the cause and priority, and the actions with their decision. Drawn inside the delivery detail of the
   Securities Fails tab of custody_rebal.js.
   API: /api/failcase/case, /api/failcase/file, POST /api/failcase/file/link|assess|propose|decide */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  function me(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function setMe(v){ try { localStorage.setItem('hg_user', v); } catch (x) {} }
  var TONE = {pending: 'warn', approved: 'ok', rejected: 'bad', open: 'bad', closed: 'ok', 'partly settled': 'warn'};
  var keep = {};
  function n0(v){ return HG.num(v, 0); }
  function n2(v){ return HG.num(v, 2); }
  function dd(v){ return v ? String(v).slice(0, 10) : ''; }
  function tbl(head, rows){
    return '<div class="hgtw"><table class="hgt"><thead><tr>' + head.map(function(h){ return '<th class="' + (h[1] || 'l') + '">' + esc(h[0]) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.map(function(r){ return '<tr>' + r.map(function(c, i){ return '<td class="' + (head[i][1] || 'l') + '">' + c + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table></div>';
  }

  function fileDialog(id){
    HG.api('/api/failcase/file', {id: id}).then(function(f){
      var d = document.getElementById('fddlg');
      if (!d) {
        d = document.createElement('dialog'); d.id = 'fddlg';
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

  function planText(p){
    var d = p.detail || {};
    if (p.action === 'chase') return '<div class="fd-mail"><div><span class="mut">To</span> ' + esc(d.to) + '</div><div><span class="mut">Subject</span> ' + esc(d.subject) + '</div><pre></pre></div>';
    if (p.action === 'escalate') return '<div class="fd-q">' + esc(d.question) + '</div>';
    return (d.basis ? '<div class="mut">From the ' + esc(d.basis) + '</div>' : '') + tbl([['Face', 'r'], ['New instruction'], ['Settles']], (d.new || []).map(function(n){
      return [n0(n.face), esc(n.label || '') + (n.account || n.cpty_account ? ' <span class="mut">' + esc(n.account || n.cpty_account) + '</span>' : ''), n.settles ? 'yes' : 'stays open']; }));
  }

  function render(box, x, reload){
    if (!box) return;
    if (!x.case_id) { box.innerHTML = ''; return; }
    HG.api('/api/failcase/case', {id: x.case_id}).then(function(k){
      var K = k.case_id;
      box.querySelectorAll('[data-p]').forEach(function(i){ keep[K + i.dataset.p] = i.value; });
      function kv(p, dflt){ return keep[K + p] != null ? keep[K + p] : (dflt == null ? '' : dflt); }
      var open = k.status !== 'closed', im = k.impact, rec = k.records, ins = k.instructed;
      var h = '<div class="bsec">Fail case</div><div class="bhead"><b>' + esc(K) + '</b> <span class="hgb ' + (TONE[k.status] || 'mut') + '">' + esc(k.status) + '</span>' +
        (k.priority ? ' <span class="hgb info">priority ' + k.priority + '</span>' : '') + (k.front_office ? ' <span class="hgb ok">front office: ' + esc(k.front_office) + '</span>' : '') + '</div>';
      h += HG.kv([['Advice', k.advice.length ? HG.link('msg', k.advice[0].msg_id, k.advice[0].status) + ' ' + esc(k.advice[0].reason || '') + ' <span class="mut">' + esc(HG.dt(k.advice[0].sent_at)) + '</span>' : '<span class="mut">none</span>'],
        ['Cause', k.cause_code ? '<b>' + esc((k.causes.filter(function(c){ return c.code === k.cause_code; })[0] || {}).label || k.cause_code) + '</b><br>' + esc(k.cause) + ' <span class="mut">' + esc(k.assessed_by) + ', ' + esc(HG.hm(k.assessed_at)) + '</span>' : '<span class="mut">not recorded</span>'],
        ['Value', 'USD ' + n2(im.value_usd)], ['Days failing', String(im.days_failing)],
        ['Funding of the cash not received', im.funding_per_day ? esc(k.ccy) + ' ' + n2(im.funding_per_day) + ' per day <span class="mut">at ' + im.funding_rate_pct.toFixed(2) + ' percent</span>' : '<span class="mut">none: ' + (k.movement === 'deliver' ? 'no rate' : 'the cash stays with the bank') + '</span>'],
        ['Penalty', im.penalty_per_day ? 'EUR ' + n2(im.penalty_per_day) + ' per day, ' + esc(im.penalty_side) : '<span class="mut">none</span>'],
        ['Cost per day', '<b>USD ' + n2(im.cost_per_day_usd) + '</b>' + (im.penalty_receivable_per_day_usd ? ' <span class="mut">penalty receivable USD ' + n2(im.penalty_receivable_per_day_usd) + ' per day</span>' : '')]]);
      if (k.instructions.length > 1) h += '<div class="bsec">Instructions of the case</div>' + tbl([['Reference'], ['Face', 'r'], ['Amount', 'r'], ['Status'], ['Days', 'r']], k.instructions.map(function(i){
        return [HG.link('msg', i.msg_id, i.reference), n0(i.face), n2(i.amount), '<span class="hgb ' + ({settled: 'ok', failed: 'bad', cancelled: 'mut'}[i.status] || 'warn') + '">' + esc(i.status) + (i.late ? ', late' : '') + '</span>', i.days_failing || '']; }));

      h += '<div class="bsec">Allocation record</div>' + (rec.allocations.length ? tbl([['Id'], ['Fund'], ['Account'], ['Face', 'r'], ['Received']], rec.allocations.map(function(a){
        return [esc(a.alloc_id), esc(a.fund), esc(a.account), n0(a.face), esc(HG.dt(a.received_at))]; })) + '<div class="mut">' + esc(rec.allocations[0].source) + '. The instruction was sent ' + esc(HG.dt(ins.sent_at)) + '.</div>'
        : '<div class="mut">Not a block: one account, no allocation.</div>');
      h += '<div class="bsec">Holdings of ' + esc(k.isin) + '</div>' + (rec.holdings.length ? tbl([['Depot'], ['Kind'], ['Face', 'r'], ['Note']], rec.holdings.map(function(o){
        return [esc(o.depot_name) + ' <span class="mut">' + esc(o.depot) + '</span>', esc(o.kind), n0(o.face), esc(o.note || '')]; })) +
        (k.movement === 'deliver' ? '<div class="' + (rec.available_at_place < k.face_open ? 'bwarn' : 'mut') + '">Held at the place of settlement ' + n0(rec.available_at_place) + ' against ' + n0(k.face_open) + ' to deliver.</div>' : '')
        : '<div class="mut">No holding recorded.</div>');
      h += '<div class="bsec">Delivery record of ' + esc(k.counterparty) + ', ' + esc(k.ccy) + '</div>' + (rec.delivery.length ? tbl([['Agent'], ['Account'], ['Valid'], ['Source']], rec.delivery.map(function(d){
        return [esc(d.agent_name) + ' <span class="mut">' + esc(d.agent_bic) + ' at ' + esc(d.place_name) + '</span>', esc(d.safekeeping), esc(dd(d.valid_from)) + (d.valid_to ? ' to ' + esc(dd(d.valid_to)) : ' onward'),
          esc(d.source) + ' <span class="mut">updated ' + esc(HG.dt(d.updated_at)) + '</span>']; })) +
        '<div class="mut">Instructed ' + esc(HG.dt(ins.sent_at)) + ' to agent ' + esc(ins.cpty_agent || '') + ' at ' + esc(ins.place_name || '') + '.</div>' : '<div class="mut">No record.</div>');

      h += '<div class="bsec">Files received on this case</div>' + (k.files.length ? k.files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + ', ' + esc(f.file_name) + ', linked ' + esc(f.linked_by || '') + '</span></div>'; }).join('') : '<div class="mut">None.</div>');
      if (k.unlinked_files.length) h += '<div class="rc-line mut">Received and not linked to a case:</div>' + k.unlinked_files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + '</span> ' +
          (open ? '<button type="button" class="btn" data-link="' + esc(f.file_id) + '">Link to this case</button>' : '') + '</div>'; }).join('');

      h += '<div class="bsec">Actions</div>' + (k.proposals.length ? k.proposals.map(function(p){
        var s = '<div class="rc-prop" data-prop="' + esc(p.prop_id) + '"><div><b>' + esc(p.prop_id) + '</b> <span class="hgb ' + (TONE[p.status] || 'mut') + '">' + esc(p.status) + '</span> ' + esc(p.label) + ' <span class="mut">for ' + esc(p.team) + '</span></div>' +
          planText(p) + HG.kv([['Reason', esc(p.reason)], ['Proposed', esc(p.proposed_by) + ', ' + esc(HG.hm(p.proposed_at))],
          ['Decision', p.decided_by ? esc(p.status) + ' by ' + esc(p.decided_by) + ', ' + esc(HG.hm(p.decided_at)) + (p.choice ? ': <b>' + esc((k.choices.filter(function(c){ return c.code === p.choice; })[0] || {}).label) + '</b>' : '') + (p.note ? ' ' + esc(p.note) : '') : '<span class="mut">awaiting ' + esc(p.team) + '</span>']]);
        if (p.status === 'pending') s += '<div class="hgform rc-form"><label>Decided by</label><input data-p="dby" value="' + esc(kv('dby')) + '" placeholder="a person in ' + esc(p.team) + ', not the proposer">' +
          (p.action === 'escalate' ? '<label>Decision</label><select data-p="choice">' + k.choices.map(function(c){ return '<option value="' + c.code + '"' + (kv('choice') === c.code ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' : '') +
          '<label>Note</label><input data-p="dnote" value="' + esc(kv('dnote')) + '"><span></span><span><button type="button" class="btn pri" data-dec="approve" data-id="' + esc(p.prop_id) + '">' + (p.action === 'chase' ? 'Approve and send' : 'Approve') + '</button> ' +
          '<button type="button" class="btn" data-dec="reject" data-id="' + esc(p.prop_id) + '">Reject</button></span></div>';
        return s + '</div>'; }).join('') : '<div class="mut">Nothing proposed yet.</div>');

      if (open) {
        var act = kv('act', 'chase');
        h += '<div class="bsec">Work on the case</div><div class="hgform rc-form"><label>Acting as</label><input data-p="actor" value="' + esc(kv('actor', me())) + '">' +
          '<label>Cause</label><select data-p="ccode">' + k.causes.map(function(c){ return '<option value="' + c.code + '"' + (kv('ccode', k.cause_code) === c.code ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' +
          '<label>In a sentence</label><input data-p="cause" value="' + esc(kv('cause', k.cause)) + '" placeholder="what happened, and the record it was found in">' +
          '<label>Priority</label><input data-p="prio" value="' + esc(kv('prio', k.priority)) + '" placeholder="1 for the fail to work first" size="4">' +
          '<span></span><span><button type="button" class="btn" data-go="assess">Record the cause and priority</button></span></div>';
        if (!k.proposals.some(function(p){ return p.status === 'pending'; })) {
          h += '<div class="hgform rc-form fd-act"><label>Action</label><select data-p="act">' + k.actions.map(function(a){
            return '<option value="' + a.code + '"' + (act === a.code ? ' selected' : '') + '>' + esc(a.label) + ' (' + esc(a.team) + ' decides)</option>'; }).join('') + '</select>' +
            '<label data-for="chase">To</label><input data-for="chase" data-p="to" value="' + esc(kv('to')) + '" placeholder="the counterparty\'s settlements contact">' +
            '<label data-for="chase">Subject</label><input data-for="chase" data-p="subject" value="' + esc(kv('subject')) + '">' +
            '<label data-for="chase">Message</label><textarea data-for="chase" data-p="body" rows="6" placeholder="the fail, the evidence and what is asked">' + esc(kv('body')) + '</textarea>' +
            '<label data-for="partial">Face to deliver now</label><input data-for="partial" data-p="face" value="' + esc(kv('face', rec.available_at_place < k.face_open ? rec.available_at_place : '')) + '">' +
            '<label data-for="escalate">Question</label><textarea data-for="escalate" data-p="question" rows="3" placeholder="what the front office decides, with the impact">' + esc(kv('question')) + '</textarea>' +
            '<label>Reason</label><input data-p="reason" value="' + esc(kv('reason')) + '" placeholder="why this action, with the evidence">' +
            '<span></span><span><button type="button" class="btn pri" data-go="propose">Propose the action</button> <span class="mut" data-for="reinstruct">sent again with the delivery record or the allocation record</span></span></div>';
        }
      }
      box.innerHTML = h;
      k.proposals.forEach(function(p){ if (p.action === 'chase') { var pre = box.querySelector('[data-prop="' + p.prop_id + '"] pre'); if (pre) pre.textContent = p.detail.body; } });
      function val(p){ var i = box.querySelector('[data-p="' + p + '"]'); return i ? i.value.trim() : ''; }
      function show(){ var a = val('act'); box.querySelectorAll('[data-for]').forEach(function(e){ e.style.display = e.dataset.for === a ? '' : 'none'; }); }
      var sel = box.querySelector('[data-p="act"]'); if (sel) { sel.addEventListener('change', show); show(); }
      function done(m){ return function(){ Object.keys(keep).forEach(function(q){ if (q.indexOf(K) === 0 && q !== K + 'actor') delete keep[q]; }); HG.toast(m, 'ok'); reload(); }; }
      function fail(e){ HG.toast(e.message, 'bad'); }
      box.querySelectorAll('[data-rf]').forEach(function(a){ a.addEventListener('click', function(ev){ ev.preventDefault(); fileDialog(a.dataset.rf); }); });
      box.querySelectorAll('[data-link]').forEach(function(b){ b.addEventListener('click', function(){
        HG.post('/api/failcase/file/link', {file_id: b.dataset.link, case_id: K, actor: val('actor') || me() || 'Settlements'}).then(done('File linked'), fail); }); });
      var ga = box.querySelector('[data-go="assess"]');
      if (ga) ga.addEventListener('click', function(){ setMe(val('actor'));
        HG.post('/api/failcase/assess', {case_id: K, cause_code: val('ccode'), cause: val('cause'), priority: val('prio'), actor: val('actor')}).then(done('Cause recorded'), fail); });
      var gp = box.querySelector('[data-go="propose"]');
      if (gp) gp.addEventListener('click', function(){ setMe(val('actor'));
        HG.post('/api/failcase/propose', {case_id: K, action: val('act'), to: val('to'), subject: val('subject'), body: val('body'), face: val('face'), question: val('question'), reason: val('reason'), actor: val('actor')}).then(done('Action proposed'), fail); });
      box.querySelectorAll('[data-dec]').forEach(function(b){ b.addEventListener('click', function(){
        HG.post('/api/failcase/decide', {prop_id: b.dataset.id, decision: b.dataset.dec, choice: val('choice'), note: val('dnote'), actor: val('dby')}).then(done('Decision recorded'), fail); }); });
    }).catch(function(e){ box.innerHTML = '<div class="mut">' + esc(e.message) + '</div>'; });
  }
  window.HGFails = {render: render};
})();
