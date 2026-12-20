/* Confirmation matching (stream A): each outgoing confirmation paired with the counterparty's reply, compared field by field,
   with aging against the deadline and the chaser, dispute and accept actions.
   API: GET /api/confirm/list, GET /api/confirm/pair?id=, POST /api/confirm/chase|dispute|accept
   Work of the day (confirm_day.py): documents to match, incoming confirmations with no trade, front office validation,
   settlement agent amendment and reissue. API: /api/confirm/docs|doc|file|doc/match, /api/confirm/alleged[/close],
   /api/confirm/fo/list|request|decide, /api/confirm/agent, /api/confirm/reissue */
(function(){
  if (!window.HG) return;
  var S = {el: null, sel: null, rows: [], fresh: {}, seen: null, timer: null, lastMin: null, busy: false, opts: false};
  var esc = HG.esc;

  function fmtVal(f, v){
    if (v == null || v === '') return '<span class="mut">none</span>';
    if (f === 'amount' || f === 'amount2') return HG.num(v, 2);
    if (f === 'rate') return esc(String(v));
    return esc(String(v).slice(0, f.indexOf('date') >= 0 || f === 'maturity' ? 10 : 80));
  }
  function statusCell(r){
    return HG.badge(r.status) + (r.overdue ? ' <span class="hgb bad">past deadline</span>' : (r.late && r.status !== 'Awaiting reply' ? ' <span class="hgb warn">late</span>' : ''));
  }
  function ageTxt(r){
    var m = r.age_minutes; if (m == null) return '';
    var s = m >= 120 ? HG.num(m / 60, 1) + ' h' : HG.num(m, 0) + ' min';
    return r.status === 'Awaiting reply' ? s + ' waiting' : s + ' to reply';
  }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar">' +
        '<label for="ac_scope">Trades</label><select id="ac_scope"><option value="today">Today, and open items</option><option value="all">All, with history</option></select>' +
        '<label for="ac_status">Status</label><select id="ac_status"><option>All</option><option>Open</option><option>Awaiting reply</option><option>Mismatched</option>' +
          '<option>Disputed</option><option>Accepted</option><option>To reissue</option><option>Matched</option><option>Overdue</option></select>' +
        '<label for="ac_prod">Product</label><select id="ac_prod"><option value="">All</option></select>' +
        '<label for="ac_cp">Counterparty</label><select id="ac_cp"><option value="">All</option></select>' +
        '<input id="ac_q" type="search" placeholder="Trade, reference, counterparty" aria-label="Search">' +
        '<span class="sp"></span><label for="ac_me">Acting as</label><input id="ac_me" type="text" placeholder="Your name" value="' + esc(localName()) + '">' +
        '<span class="mut" id="ac_cnt"></span><button type="button" class="btn" id="ac_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="ac_kpi"></div><div id="ac_extra"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Confirmations<span class="sp"></span><span class="mut" id="ac_now"></span></div><div class="pb" id="ac_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Field comparison</div><div class="pb" id="ac_det"><div class="mut">Select a confirmation to compare both sides.</div></div></div></div>' +
      '</div>';
    el.querySelector('.hgsplit').dataset.cols = 'minmax(0,1.35fr) 8px minmax(520px,1fr)';   /* the comparison and its actions need room */
    ['ac_scope', 'ac_status', 'ac_prod', 'ac_cp'].forEach(function(id){ el.querySelector('#' + id).addEventListener('change', load); });
    var qt = null;
    el.querySelector('#ac_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#ac_ref').addEventListener('click', load);
    el.querySelector('#ac_me').addEventListener('change', function(){ try { localStorage.setItem('hg_user', this.value); } catch (x) {} });
  }
  function me(){ return ((S.el && S.el.querySelector('#ac_me')) || {}).value || ''; }
  function send(path, body, ok){
    body.actor = body.actor || me();
    return HG.post(path, body).then(function(r){ HG.toast(ok || 'Done', 'ok'); load(); return r; }).catch(function(e){ HG.toast(e.message, 'bad'); throw e; });
  }
  var FO_ST = {pending: 'warn', approved: 'ok', rejected: 'bad'};
  var PROP = {amend: 'amend the booking', keep: 'keep the booking', not_ours: 'not our trade', book: 'book the trade'};
  function foRows(list, withDecide){
    return '<table class="hgt"><thead><tr><th class="l">Request</th><th class="l">On</th><th class="l">Field</th><th class="r">Ours</th><th class="r">Theirs</th><th class="l">Proposal</th>' +
      '<th class="l">Reason</th><th class="l">By</th><th class="l">Status</th></tr></thead><tbody>' + list.map(function(f){
        return '<tr><td class="l">' + esc(f.req_id) + '</td><td class="l">' + (f.trade_id ? HG.link('trade', f.trade_id) : esc(f.alleged_id || '')) + '</td><td class="l">' + esc(f.field || '') +
          '</td><td class="r">' + esc(f.ours == null ? '' : f.ours) + '</td><td class="r">' + esc(f.theirs == null ? '' : f.theirs) + '</td><td class="l">' + esc(PROP[f.proposal] || f.proposal) +
          (f.value != null ? ' to ' + esc(f.value) : '') + '</td><td class="l wrap">' + esc(f.reason || '') + '</td><td class="l">' + esc(f.requested_by) + ' ' + esc(HG.hm(f.requested_at)) +
          '</td><td class="l"><span class="hgb ' + FO_ST[f.status] + '">' + esc(f.status) + '</span>' + (f.decided_by ? ' <span class="mut">' + esc(f.decided_by) + ' ' + esc(HG.hm(f.decided_at)) +
          (f.decision_note ? ': ' + esc(f.decision_note) : '') + '</span>' : (withDecide ? ' <button type="button" class="btn" data-fo="' + esc(f.req_id) + '">Decide</button>' : '')) + '</td></tr>'; }).join('') +
      '</tbody></table>';
  }
  function panel(title, body){ return '<div class="panel ac-x"><div class="ph">' + esc(title) + '</div><div class="pb">' + body + '</div></div>'; }

  /* documents to match, incoming confirmations with no trade, front office requests */
  function extras(){
    var box = S.el.querySelector('#ac_extra');
    Promise.all([HG.api('/api/confirm/docs'), HG.api('/api/confirm/alleged'), HG.api('/api/confirm/fo/list')]).then(function(x){
      var docs = x[0], al = x[1], fo = x[2], h = '';
      S.fo = fo; S.alleged = al;
      if (docs.length) h += panel('Confirmations received as documents (' + docs.filter(function(d){ return d.status === 'to match'; }).length + ' to match)',
        '<table class="hgt"><thead><tr><th class="l">Received</th><th class="l">Document</th><th class="l">From</th><th class="l">Status</th></tr></thead><tbody>' + docs.map(function(d){
          return '<tr><td class="l">' + esc(HG.hm(d.received_at)) + '</td><td class="l"><a href="#" data-doc="' + esc(d.doc_id) + '">' + esc(d.title) + '</a> <span class="mut">' + esc(d.doc_id) + ', ' + esc(d.file_name) +
            '</span></td><td class="l">' + esc(d.sender) + '</td><td class="l">' + (d.links.length ? '<span class="hgb ok">recorded</span> <span class="mut">' + d.links.map(function(l){ return esc(l.pair_id); }).join(', ') + '</span>'
            : '<span class="hgb warn">to match</span>') + '</td></tr>'; }).join('') + '</tbody></table>');
      if (al.length) h += panel('Incoming confirmations with no trade (' + al.filter(function(a){ return a.status === 'open'; }).length + ' open)',
        '<table class="hgt"><thead><tr><th class="l">Received</th><th class="l">Message</th><th class="l">From</th><th class="l">Status</th></tr></thead><tbody>' + al.map(function(a){
          return '<tr><td class="l">' + esc(HG.hm(a.received_at)) + '</td><td class="l"><a href="#" data-al="' + esc(a.alleged_id) + '">' + esc(a.msg_type + ' ' + a.reference) + '</a> <span class="mut">' + esc(a.alleged_id) +
            '</span></td><td class="l">' + esc(a.cpty_name) + '</td><td class="l"><span class="hgb ' + (a.status === 'open' ? 'bad' : 'ok') + '">' + esc(a.status) + '</span>' +
            (a.closed_by ? ' <span class="mut">' + esc(a.closed_by) + ' ' + esc(HG.hm(a.closed_at)) + '</span>' : '') + '</td></tr>'; }).join('') + '</tbody></table>');
      if (fo.length) h += panel('Front office validation (' + fo.filter(function(f){ return f.status === 'pending'; }).length + ' pending)', foRows(fo.slice().reverse(), true));
      box.innerHTML = h;
      box.querySelectorAll('[data-doc]').forEach(function(a){ a.addEventListener('click', function(e){ e.preventDefault(); docDialog(a.dataset.doc); }); });
      box.querySelectorAll('[data-al]').forEach(function(a){ a.addEventListener('click', function(e){ e.preventDefault(); allegedDialog(a.dataset.al); }); });
      box.querySelectorAll('[data-fo]').forEach(function(b){ b.addEventListener('click', function(){ foDialog(b.dataset.fo); }); });
    }).catch(function(){});
  }

  function dialog(title, sub, html){
    var d = document.getElementById('acdlg');
    if (!d) {
      d = document.createElement('dialog'); d.id = 'acdlg';
      d.innerHTML = '<div class="acd-h"><b class="acd-t"></b><span class="acd-m"></span><span class="sp"></span><button type="button" class="acd-x" aria-label="Close">&times;</button></div><div class="acd-b"></div>' +
        '<div class="acd-f">NOT A REAL DOCUMENT: fictional parties, people, identifiers and events</div>';
      document.body.appendChild(d);
      d.querySelector('.acd-x').addEventListener('click', function(){ d.close(); });
    }
    d.querySelector('.acd-t').textContent = title; d.querySelector('.acd-m').textContent = sub || '';
    d.querySelector('.acd-b').innerHTML = html;
    if (!d.open) d.showModal();
    return d;
  }
  var VF = [['amount', 'Amount'], ['ccy', 'Currency'], ['amount2', 'Amount 2'], ['ccy2', 'Currency 2'], ['rate', 'Rate'], ['trade_date', 'Trade date'], ['value_date', 'Value date'],
            ['maturity', 'Maturity'], ['account_agent', 'Our agent'], ['cpty_agent', 'Counterparty agent']];
  var TF = [['fixed_day_count', 'Fixed leg day count'], ['fixed_frequency_months', 'Fixed leg frequency, months'], ['float_day_count', 'Floating leg day count'],
            ['float_frequency_months', 'Floating leg frequency, months'], ['float_index', 'Floating rate index']];
  function docDialog(id){
    Promise.all([HG.api('/api/confirm/doc', {id: id}), HG.api('/api/confirm/list', {scope: 'today', status: 'All'})]).then(function(x){
      var d = x[0], rows = x[1].rows;
      var opts = rows.map(function(r){ return '<option value="' + esc(r.pair_id) + '">' + esc(r.trade_id + (r.leg && r.leg !== 'single' ? ' ' + r.leg + ' leg' : '') + ', ' + r.cpty_name + ', ' + r.our_type + ' ' + r.our_ref + ', ' + r.status) + '</option>'; }).join('');
      var h = HG.kv([['Received', esc(HG.dt(d.received_at))], ['From', esc(d.sender)], ['Channel', esc(d.channel)], ['File', esc(d.file_name) + ' <span class="mut">' + esc(d.mime) + ', ' + Math.ceil(d.size_bytes / 1024) + ' KB</span>'],
        ['Recorded against', d.links.length ? d.links.map(function(l){ return esc(l.pair_id) + ' by ' + esc(l.linked_by) + ' ' + esc(HG.hm(l.linked_at)); }).join('; ') : '<span class="mut">nothing yet</span>']]) +
        '<div class="acd-2"><div class="acd-doc">' + (d.body ? '<pre class="acd-p"></pre>' : '<div class="acd-file mut">Loading the file...</div>') + '</div>' +
        '<div class="acd-form"><div class="a-sub">Record as the reply to</div><select data-f="pair"><option value="">choose our confirmation</option>' + opts + '</select>' +
        '<div class="a-sub">Values read from the document</div><div class="hgform">' + VF.map(function(f){ return '<label>' + f[1] + '</label><input data-v="' + f[0] + '"' + (/date|maturity/.test(f[0]) ? ' placeholder="YYYY-MM-DD"' : '') + '>'; }).join('') + '</div>' +
        '<div class="a-sub">Other terms stated in the document</div><div class="hgform">' + TF.map(function(f){ return '<label>' + f[1] + '</label><input data-t="' + f[0] + '">'; }).join('') +
        '<label>Note</label><input data-f="note"><span></span><span><button type="button" class="btn pri" data-a="rec">Record the reply</button></span></div>' +
        '<div class="mut">Our side is for the bank: a counterparty document is written from its own side.</div></div></div>';
      var dg = dialog(d.title, d.doc_id, h);
      if (d.body) dg.querySelector('.acd-p').textContent = d.body;
      else HG.api('/api/confirm/file', {id: id}).then(function(f){
        var url = 'data:' + f.mime + ';base64,' + f.base64, fb = dg.querySelector('.acd-file');
        fb.classList.remove('mut');
        fb.innerHTML = /^image\//.test(f.mime) ? '<img alt="' + esc(f.file_name) + '" src="' + url + '">' : f.mime === 'application/pdf' ? '<embed type="application/pdf" src="' + url + '#toolbar=0&navpanes=0">'
          : '<a download="' + esc(f.file_name) + '" href="' + url + '">Download ' + esc(f.file_name) + '</a>';
      }).catch(function(e){ dg.querySelector('.acd-file').textContent = e.message; });
      dg.querySelector('[data-a=rec]').addEventListener('click', function(){
        var vals = {}, terms = {};
        dg.querySelectorAll('[data-v]').forEach(function(i){ if (i.value.trim()) vals[i.dataset.v] = i.value.trim(); });
        dg.querySelectorAll('[data-t]').forEach(function(i){ if (i.value.trim()) terms[i.dataset.t] = i.value.trim(); });
        send('/api/confirm/doc/match', {doc_id: id, pair_id: dg.querySelector('[data-f=pair]').value, values: vals, terms: terms, note: dg.querySelector('[data-f=note]').value}, 'Reply recorded')
          .then(function(r){ HG.toast('Recorded: ' + r.status + (r.diff.length ? ', differs on ' + r.diff.join(', ') : ''), r.diff.length ? 'bad' : 'ok'); S.sel = r.pair_id; docDialog(id); }).catch(function(){});
      });
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }
  function allegedDialog(id){
    var a = (S.alleged || []).filter(function(x){ return x.alleged_id === id; })[0];
    if (!a) return;
    var open = a.status === 'open';
    var h = HG.kv([['Received', esc(HG.dt(a.received_at))], ['From', esc(a.cpty_name)], ['Message', esc(a.msg_type + ' ' + a.reference)],
      ['Status', '<span class="hgb ' + (open ? 'bad' : 'ok') + '">' + esc(a.status) + '</span>' + (a.closed_by ? ' by ' + esc(a.closed_by) + ' ' + esc(HG.hm(a.closed_at)) + (a.note ? ': ' + esc(a.note) : '') : '')]]) +
      '<div class="acd-doc"><pre class="acd-p"></pre></div>' + (a.fo_requests.length ? '<div class="a-sub">Front office validation</div>' + foRows(a.fo_requests, false) : '') +
      (open ? '<div class="a-sub">Send to the front office</div><div class="hgform"><label>Proposal</label><select data-f="prop"><option value="not_ours">Not our trade: return it to the counterparty</option><option value="book">A trade was not booked: book it</option></select>' +
        '<label>Reason</label><input data-f="reason"><span></span><span><button type="button" class="btn" data-a="ask">Request validation</button></span></div>' +
        '<div class="a-sub">Close</div><div class="hgform"><label>Outcome</label><select data-f="out"><option value="returned">Returned to the counterparty</option><option value="booked">Passed for booking</option></select>' +
        '<label>Note</label><input data-f="note"><span></span><span><button type="button" class="btn pri" data-a="close">Close</button> <span class="mut">Needs the front office decision first.</span></span></div>' : '');
    var dg = dialog(a.msg_type + ' ' + a.reference, a.alleged_id + ', no trade found', h);
    dg.querySelector('.acd-p').textContent = a.body;
    function again(){ HG.api('/api/confirm/alleged').then(function(l){ S.alleged = l; allegedDialog(id); }); }
    if (open) {
      dg.querySelector('[data-a=ask]').addEventListener('click', function(){
        send('/api/confirm/fo/request', {alleged_id: id, proposal: dg.querySelector('[data-f=prop]').value, reason: dg.querySelector('[data-f=reason]').value}, 'Sent to the front office').then(again).catch(function(){}); });
      dg.querySelector('[data-a=close]').addEventListener('click', function(){
        send('/api/confirm/alleged/close', {alleged_id: id, outcome: dg.querySelector('[data-f=out]').value, note: dg.querySelector('[data-f=note]').value}, 'Closed').then(again).catch(function(){}); });
    }
  }
  function foDialog(id){
    var f = (S.fo || []).filter(function(x){ return x.req_id === id; })[0];
    if (!f) return;
    var h = foRows([f], false) + '<div class="a-sub">Front office decision</div><div class="hgform"><label>Decided by</label><input data-f="who" placeholder="A person in the front office, not the requester">' +
      '<label>Decision</label><select data-f="dec"><option value="approve">Approve the proposal</option><option value="reject">Reject the proposal</option></select>' +
      '<label>Note</label><input data-f="note"><span></span><span><button type="button" class="btn pri" data-a="dec">Record the decision</button></span></div>' +
      (f.kind === 'amend' ? '<div class="mut">Approving amends the booking (' + esc(f.field) + ' to ' + esc(f.value) + '): the day is revalued and the confirmation shows as to reissue.</div>' : '');
    var dg = dialog('Front office validation ' + f.req_id, f.trade_id || f.alleged_id || '', h);
    dg.querySelector('[data-a=dec]').addEventListener('click', function(){
      send('/api/confirm/fo/decide', {req_id: id, decision: dg.querySelector('[data-f=dec]').value, note: dg.querySelector('[data-f=note]').value, actor: dg.querySelector('[data-f=who]').value}, 'Decision recorded')
        .then(function(){ dg.close(); }).catch(function(){});
    });
  }

  function params(){
    var p = {scope: S.el.querySelector('#ac_scope').value, status: S.el.querySelector('#ac_status').value};
    var v = S.el.querySelector('#ac_prod').value; if (v) p.product = v;
    v = S.el.querySelector('#ac_cp').value; if (v) p.cpty = v;
    v = S.el.querySelector('#ac_q').value.trim(); if (v) p.q = v;
    return p;
  }

  function load(){
    if (!S.el || S.busy) return;
    S.busy = true;
    HG.api('/api/confirm/list', params()).then(function(d){
      S.busy = false;
      if (S.seen) d.rows.forEach(function(r){ if (!S.seen[r.pair_id + r.status]) S.fresh[r.pair_id] = true; });
      S.seen = {}; d.rows.forEach(function(r){ S.seen[r.pair_id + r.status] = 1; });
      S.rows = d.rows;
      kpis(d.kpis);
      if (!S.opts) {
        S.opts = true;
        var ps = S.el.querySelector('#ac_prod'), cs = S.el.querySelector('#ac_cp');
        d.products.forEach(function(p){ var o = document.createElement('option'); o.textContent = p; ps.appendChild(o); });
        d.cptys.forEach(function(c){ var o = document.createElement('option'); o.value = c[0]; o.textContent = c[1]; cs.appendChild(o); });
      }
      S.el.querySelector('#ac_cnt').textContent = d.rows.length + ' confirmations';
      S.el.querySelector('#ac_now').textContent = 'as of ' + HG.hm(d.now);
      table();
      extras();
      if (S.sel) detail(S.sel, true);
      setTimeout(function(){ S.fresh = {}; }, 4000);
    }).catch(function(e){ S.busy = false; S.el.querySelector('#ac_tbl').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function kpis(k){
    HG.kpis(S.el.querySelector('#ac_kpi'), [
      {label: 'Sent today', value: String(k.total), tone: 'info'},
      {label: 'Matched', value: String(k.matched), tone: 'ok', sub: k.match_rate == null ? '' : HG.num(k.match_rate, 1) + '% of today'},
      {label: 'Awaiting reply', value: String(k.awaiting), tone: k.awaiting ? 'warn' : 'ok'},
      {label: 'Mismatched', value: String(k.mismatched), tone: k.mismatched ? 'bad' : 'ok', sub: k.accepted ? k.accepted + ' accepted' : ''},
      {label: 'Past deadline', value: String(k.overdue), tone: k.overdue ? 'bad' : 'ok'},
      {label: 'Average time to match', value: k.avg_minutes == null ? 'n/a' : HG.num(k.avg_minutes, 0) + ' min'}
    ]);
    var n = k.mismatched + k.overdue;
    HG.count('confirmations', n || k.awaiting, n ? 'bad' : (k.awaiting ? 'warn' : 'ok'));
  }

  function table(){
    HG.table(S.el.querySelector('#ac_tbl'), {
      key: 'pair_id', selected: S.sel, fresh: S.fresh, empty: 'No confirmation in this view.',
      cols: [
        {k: 'sent_at', label: 'Sent', fmt: function(r){ return esc(r.history ? HG.dt(r.sent_at).slice(5) : HG.hm(r.sent_at)); }},
        {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id) + (r.leg && r.leg !== 'single' ? ' <span class="mut">' + esc(r.leg) + '</span>' : ''); }},
        {k: 'product', label: 'Product'},
        {k: 'cpty_name', label: 'Counterparty'},
        {k: 'our_type', label: 'Ours', fmt: function(r){ return HG.link('msg', r.our_msg, r.our_type); }},
        {k: 'reply_type', label: 'Reply', fmt: function(r){ return r.reply_msg ? HG.link('msg', r.reply_msg, r.reply_type) : '<span class="mut">none yet</span>'; }},
        {k: 'status', label: 'Status', fmt: statusCell},
        {k: 'diff', label: 'Differences', fmt: function(r){ return r.n_diff ? '<span class="neg">' + esc(r.diff.join(', ')) + '</span>' : ''; }},
        {k: 'deadline', label: 'Deadline', fmt: function(r){ return esc(HG.dt(r.deadline).slice(5)); }},
        {k: 'age', label: 'Age', fmt: function(r){ return esc(ageTxt(r)) + (r.chasers ? ' <span class="hgb warn">' + r.chasers + ' chaser' + (r.chasers > 1 ? 's' : '') + '</span>' : ''); }}
      ],
      rows: S.rows,
      onRow: function(r){ S.sel = r.pair_id; table(); detail(r.pair_id); }
    });
  }

  function detail(id, quiet){
    var box = S.el.querySelector('#ac_det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/confirm/pair', {id: id}).then(function(d){
      var h = '<div class="a-head">' + HG.link('trade', d.trade_id) + (d.leg && d.leg !== 'single' ? ' <span class="mut">' + esc(d.leg) + ' leg</span>' : '') + ' ' + statusCell(d) +
        ' <span class="mut">' + esc(d.cpty_name || '') + '</span></div>';
      h += HG.kv([
        ['Our confirmation', HG.link('msg', d.ours.msg_id, d.ours.msg_type + ' ' + d.ours.reference) + ' <span class="mut">sent ' + esc(HG.dt(d.ours.sent_at)) + '</span>'],
        ['Counterparty reply', d.theirs ? HG.link('msg', d.theirs.msg_id, d.theirs.msg_type + ' ' + d.theirs.reference) + ' <span class="mut">received ' + esc(HG.dt(d.theirs.sent_at)) + '</span>'
                                        : '<span class="mut">' + (d.reply_expected ? 'not received yet' : 'none received') + '</span>'],
        ['Deadline', esc(HG.dt(d.deadline)) + (d.overdue ? ' <span class="hgb bad">past deadline</span>' : '')],
        d.decision ? ['Decision', esc(d.decision.action === 'accept' ? 'counterparty version accepted' : 'disputed') + ' by ' + esc(d.decision.author) + ' at ' + esc(HG.hm(d.decision.at))] : null
      ].filter(Boolean));
      if (d.fields && d.fields.length) {
        h += '<table class="hgt hgdiff a-cmp"><thead><tr><th class="l">Field</th><th class="r">Ours</th><th class="r">Counterparty' + (d.mirrored ? ', mapped to our side' : '') +
          '</th><th class="l"></th></tr></thead><tbody>' + d.fields.map(function(f){
            var cls = f.same ? '' : ' diff';
            return '<tr class="' + (f.same ? '' : 'dif') + '"><td class="l">' + esc(f.label) + '</td><td class="r' + cls + '">' + fmtVal(f.field, f.ours) + '</td><td class="r' + cls + '">' +
              fmtVal(f.field, f.theirs) + (d.mirrored && f.their_field !== f.field ? ' <span class="mut" title="Their message field">(' + esc(f.their_field) + ')</span>' : '') +
              '</td><td class="l">' + (f.same ? '<span class="hgb ok">same</span>' : '<span class="hgb bad">differs</span>') + '</td></tr>'; }).join('') + '</tbody></table>';
      } else {
        h += '<div class="mut a-sub">The comparison appears when the counterparty replies.</div>';
      }
      if (d.status === 'To reissue') {
        h += '<div class="a-sub">Deal amended since this confirmation was sent</div>' + d.stale.map(function(c){
          return '<div class="a-log"><b>' + esc(HG.hm(c.ts)) + '</b> ' + esc(c.field) + ' ' + esc(c.old_value) + ' to ' + esc(c.new_value) + ' by ' + esc(c.author) + '</div>'; }).join('') +
          '<div class="a-act"><input type="text" data-f="rreason" placeholder="Reason"><button type="button" class="btn pri" data-x="reissue">Reissue the confirmation</button></div>';
      }
      var dif = (d.fields || []).filter(function(f){ return !f.same; });
      var agentDif = dif.filter(function(f){ return f.field === 'account_agent' || f.field === 'cpty_agent'; });
      var finDif = dif.filter(function(f){ return f.field !== 'account_agent' && f.field !== 'cpty_agent'; });
      if (agentDif.length && d.status !== 'To reissue') {
        h += '<div class="a-sub">Settlement instructions on file</div><table class="hgt"><thead><tr><th class="l">Party</th><th class="l">Ccy</th><th class="l">Agent</th><th class="l">Account</th></tr></thead><tbody>' +
          (d.ssi_on_file || []).map(function(r){ return '<tr><td class="l">' + esc(r.party_name) + '</td><td class="l">' + esc(r.ccy) + '</td><td class="l">' + esc(r.agent_bic) + ' <span class="mut">' + esc(r.agent_name) +
            '</span></td><td class="l">' + esc(r.account) + '</td></tr>'; }).join('') + '</tbody></table>' +
          agentDif.map(function(f){
            var party = f.field === 'account_agent' ? 'HARGROVE' : d.cpty_id;
            var bics = (d.ssi_on_file || []).filter(function(r){ return r.party_id === party && r.agent_bic !== String(f.ours || ''); }).map(function(r){ return r.agent_bic; });
            return '<div class="a-act"><span>' + esc(f.label) + ': ours ' + esc(f.ours || 'none') + '</span><select data-agent="' + f.field + '">' + bics.map(function(b){ return '<option' + (b === f.theirs ? ' selected' : '') + '>' + esc(b) + '</option>'; }).join('') +
              '</select><input type="text" data-areason="' + f.field + '" placeholder="Reason"><button type="button" class="btn" data-x="agent" data-field="' + f.field + '">Amend ours and reissue</button></div>'; }).join('') +
          '<div class="mut">A settlement agent is not a financial term: operations can amend it to the instruction on file.</div>';
      }
      if (finDif.length && d.status !== 'To reissue') {
        h += '<div class="a-sub">Financial terms: send to the front office</div><div class="hgform ac-fo"><label>Field</label><select data-f="fofield">' + finDif.map(function(f){
            var k = f.field.indexOf('term:') === 0 ? f.their_field : f.field; return '<option value="' + esc(k) + '" data-theirs="' + esc(f.theirs == null ? '' : f.theirs) + '">' + esc(f.label) + '</option>'; }).join('') + '</select>' +
          '<label>Proposal</label><select data-f="foprop"><option value="keep">Keep the booking: the counterparty is wrong</option><option value="amend">Amend the booking to the value below (rate or notional)</option></select>' +
          '<label>Value</label><input data-f="fovalue"><label>Reason</label><input data-f="foreason">' +
          '<span></span><span><button type="button" class="btn" data-x="fo">Request validation</button></span></div>';
      }
      if (d.fo_requests && d.fo_requests.length) h += '<div class="a-sub">Front office validation</div>' + d.fo_requests.map(function(f){
        return '<div class="a-log"><b>' + esc(f.req_id) + '</b> ' + esc(f.field || '') + ': ' + esc(PROP[f.proposal] || f.proposal) + (f.value != null ? ' to ' + esc(f.value) : '') + ', asked by ' + esc(f.requested_by) + ' at ' +
          esc(HG.hm(f.requested_at)) + ' <span class="hgb ' + FO_ST[f.status] + '">' + esc(f.status) + '</span>' + (f.decided_by ? ' by ' + esc(f.decided_by) + ' at ' + esc(HG.hm(f.decided_at)) + (f.decision_note ? ': ' + esc(f.decision_note) : '')
          : ' <button type="button" class="btn" data-fo="' + esc(f.req_id) + '">Decide</button>') + '<div class="mut">' + esc(f.reason || '') + '</div></div>'; }).join('');
      if (d.documents && d.documents.length) h += '<div class="a-sub">Documents</div>' + d.documents.map(function(l){
        return '<div class="a-log"><a href="#" data-doc="' + esc(l.doc_id) + '">' + esc(l.doc_id) + '</a> recorded by ' + esc(l.linked_by) + ' at ' + esc(HG.hm(l.linked_at)) + '</div>'; }).join('');
      if (d.supersedes) h += '<div class="mut">Replaces ' + HG.link('msg', d.supersedes, d.supersedes) + ', superseded.</div>';
      var canChase = d.status === 'Awaiting reply' || d.status === 'Mismatched' || d.status === 'Disputed';
      var canDecide = d.status === 'Mismatched' || d.status === 'Disputed';
      if (canChase || canDecide) {
        h += '<div class="a-sub">Chase, dispute or accept</div><div class="a-act"><input type="text" id="ac_who" placeholder="Your name" value="' + esc(me() || localName()) + '" aria-label="Your name">' +
          '<input type="text" id="ac_cmt" placeholder="Comment (optional)" aria-label="Comment">' +
          (canChase ? '<button type="button" class="btn" data-a="chase">Send chaser</button>' : '') +
          (canDecide && d.status !== 'Disputed' ? '<button type="button" class="btn danger" data-a="dispute">Dispute</button>' : '') +
          (canDecide ? '<button type="button" class="btn pri" data-a="accept">Accept their version</button>' : '') + '</div>';
        if (canDecide) h += '<div class="mut">Accepting records the decision only; the booking is not changed.</div>';
      }
      if (d.actions && d.actions.length) {
        h += '<div class="a-sub">Actions</div>' + d.actions.map(function(a){
          return '<div class="a-log"><b>' + esc(HG.hm(a.sim_ts)) + '</b> ' + esc({chaser: 'chaser sent', dispute: 'disputed', accept: 'accepted their version'}[a.action] || a.action) +
            ' by ' + esc(a.author) + (a.comment ? ': ' + esc(a.comment) : '') + '</div>'; }).join('');
      }
      box.innerHTML = h;
      box.querySelectorAll('button[data-a]').forEach(function(b){ b.addEventListener('click', function(){ act(d.pair_id, b.dataset.a); }); });
      box.querySelectorAll('[data-doc]').forEach(function(a){ a.addEventListener('click', function(e){ e.preventDefault(); docDialog(a.dataset.doc); }); });
      box.querySelectorAll('[data-fo]').forEach(function(b){ b.addEventListener('click', function(){ foDialog(b.dataset.fo); }); });
      var ff = box.querySelector('[data-f=fofield]');
      if (ff) {
        var fill = function(){ box.querySelector('[data-f=fovalue]').value = ff.selectedOptions[0].dataset.theirs || ''; };
        ff.addEventListener('change', fill); fill();
      }
      box.querySelectorAll('button[data-x]').forEach(function(b){ b.addEventListener('click', function(){
        var x = b.dataset.x, p;
        if (x === 'reissue') p = send('/api/confirm/reissue', {pair_id: d.pair_id, reason: box.querySelector('[data-f=rreason]').value}, 'Confirmation reissued');
        else if (x === 'agent') p = send('/api/confirm/agent', {pair_id: d.pair_id, field: b.dataset.field, value: box.querySelector('[data-agent=' + b.dataset.field + ']').value,
          reason: box.querySelector('[data-areason=' + b.dataset.field + ']').value}, 'Amended to the instruction on file and reissued');
        else if (x === 'fo') { var prop = box.querySelector('[data-f=foprop]').value;
          p = send('/api/confirm/fo/request', {pair_id: d.pair_id, field: ff.value, proposal: prop, value: prop === 'amend' ? box.querySelector('[data-f=fovalue]').value : null,
            reason: box.querySelector('[data-f=foreason]').value}, 'Sent to the front office'); }
        if (p) p.then(function(r){ if (r && r.pair_id) S.sel = r.pair_id; }).catch(function(){});
      }); });
    }).catch(function(e){ box.innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>'; });
  }

  function localName(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function act(id, a){
    var who = (S.el.querySelector('#ac_who') || {}).value || '', cmt = (S.el.querySelector('#ac_cmt') || {}).value || '';
    try { if (who) localStorage.setItem('hg_user', who); } catch (x) {}
    HG.post('/api/confirm/' + a, {pair_id: id, author: who || undefined, comment: cmt}).then(function(){
      HG.toast({chase: 'Chaser sent', dispute: 'Mismatch disputed', accept: 'Counterparty version accepted'}[a], a === 'dispute' ? 'bad' : 'ok');
      load();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function badgeOnly(){
    HG.api('/api/confirm/list', {scope: 'today', status: 'Open'}).then(function(d){
      var k = d.kpis, n = k.mismatched + k.overdue; HG.count('confirmations', n || k.awaiting, n ? 'bad' : (k.awaiting ? 'warn' : 'ok'));
    }).catch(function(){});
  }
  var bt = null;
  HG.on(null, function(ev){
    if (S.el) return;
    if (ev.kind === 'message' || ev.kind === 'amend' || ev.kind === 'chaser') { clearTimeout(bt); bt = setTimeout(badgeOnly, 800); }
  });
  setTimeout(badgeOnly, 1800);

  HG.register({id: 'confirmations', title: 'Confirmation matching', group: 'Operations', order: 10,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){ if (ev.kind === 'message' || ev.kind === 'amend' || ev.kind === 'chaser' || ev.kind === 'confirmation') soon(); },
    onClock: function(c){
      var m = String(c.now).slice(11, 16);
      if (m !== S.lastMin && S.el && !S.el.hidden && c.running) { S.lastMin = m; if (+m.slice(3) % 5 === 0) soon(); }
    }
  });
})();
