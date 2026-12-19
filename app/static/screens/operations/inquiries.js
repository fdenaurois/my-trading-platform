/* Client inquiries mailbox (stream C): emails from clients and counterparties arriving during the day, linked to trades and
   messages, with status, owner and a reply box (the reply is stored, no email is sent). */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {f: {status: '', category: '', q: ''}, sel: null, data: null, draft: {}};

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>Status</label><select data-f="status">' + C.opt([['new', 'New'], ['in progress', 'In progress'], ['answered', 'Answered']], '', 'All') + '</select>' +
        '<label>Category</label><select data-f="category"></select>' +
        '<input data-f="q" type="search" placeholder="Search subject, sender, trade" size="26">' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Inbox<span class="sp"></span><span class="mut ctime"></span></div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Email</div><div class="pb det"><div class="mut">Select an email.</div></div></div></div></div>';
    el.querySelector('.hgbar').addEventListener('change', function(e){ var f = e.target.dataset.f; if (f) { S.f[f] = e.target.value; ctl.run(); } });
    el.querySelector('[data-f=q]').addEventListener('input', C.debounce(function(e){ S.f.q = e.target.value; ctl.run(); }, 350));
  }

  function tone(s){ return s === 'answered' ? 'ok' : s === 'in progress' ? 'warn' : 'info'; }

  function load(el){
    var p = {}; for (var k in S.f) if (S.f[k]) p[k] = S.f[k];
    return HG.api('/api/inquiries/list', p).then(function(d){ S.data = d; render(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  function render(el, d){
    var k = d.kpis;
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Received today', value: k.received, sub: k.expected + ' expected over the day'},
      {label: 'New', value: k['new'], tone: k['new'] ? 'warn' : 'ok'},
      {label: 'In progress', value: k.in_progress, tone: k.in_progress ? 'info' : ''},
      {label: 'Answered', value: k.answered, tone: 'ok'},
      {label: 'Past due', value: k.overdue, tone: k.overdue ? 'bad' : 'ok'},
      {label: 'Next email', value: k.next_at ? HG.hm(k.next_at) : 'none', tone: 'info'}]);
    HG.count('inquiries', (k['new'] + k.in_progress) || '', k.overdue ? 'bad' : k['new'] ? 'warn' : 'ok');
    el.querySelector('[data-f=category]').innerHTML = C.opt(d.categories, S.f.category, 'All');
    el.querySelector('.cnt').textContent = d.rows.length + ' emails';
    el.querySelector('.ctime').textContent = 'as of ' + HG.hm(d.now);
    var fresh = C.fresh(S, d.rows, 'mail_id', function(r){ return r.status; });
    HG.table(el.querySelector('.lst'), {rows: d.rows, key: 'mail_id', selected: S.sel, fresh: fresh, empty: 'No email yet today.',
      onRow: function(r){ S.sel = r.mail_id; render(el, S.data); }, cols: [
      {k: 'received_at', label: 'Received', fmt: function(r){ return (r.status === 'new' ? '<b>' : '<span>') + esc(HG.hm(r.received_at)) + (r.status === 'new' ? '</b>' : '</span>'); }},
      {k: 'from_name', label: 'From', fmt: function(r){ return (r.status === 'new' ? '<b>' : '') + esc(r.cpty_name) + (r.status === 'new' ? '</b>' : ''); }},
      {k: 'subject', label: 'Subject', cls: 'wrap', fmt: function(r){ return (r.status === 'new' ? '<b>' : '') + esc(r.subject) + (r.status === 'new' ? '</b>' : ''); }},
      {k: 'category', label: 'Category'},
      {k: 'trade_ids', label: 'Trade', fmt: function(r){ return r.trade_ids.length ? HG.link('trade', r.trade_ids[0]) + (r.trade_ids.length > 1 ? ' <span class="mut">+' + (r.trade_ids.length - 1) + '</span>' : '') : ''; }},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status, tone(r.status)) + (r.overdue ? ' ' + C.tag('past due', 'bad') : ''); }},
      {k: 'due_at', label: 'Due', fmt: function(r){ return r.status === 'answered' ? '' : '<span class="' + (r.overdue ? 'neg' : 'mut') + '">' + esc(C.mins(r.due_at)) + '</span>'; }},
      {k: 'assignee', label: 'Owner', fmt: function(r){ return esc(r.assignee || ''); }}]});
    if (S.sel) detail(el, S.sel);
  }

  function detail(el, id){
    var det = el.querySelector('.det');
    var ta = det.querySelector('textarea');
    if (ta && det.dataset.id === id) { S.draft[id] = ta.value; if (ta === document.activeElement) return; }
    HG.api('/api/inquiries/item', {id: id}).then(function(r){
      var h = '<div class="ctitle big">' + esc(r.subject) + '</div>' +
        HG.kv([['From', esc(r.from_name) + ' &lt;' + esc(r.from_addr) + '&gt;'], ['To', 'client.service@hargrove-bank.example'],
               ['Received', esc(C.d(r.received_at) + ' ' + HG.hm(r.received_at))], ['Category', esc(r.category)],
               ['Status', C.tag(r.status, tone(r.status)) + (r.overdue ? ' ' + C.tag('past due', 'bad') : '')],
               ['Due', esc(HG.hm(r.due_at)) + (r.status !== 'answered' ? ' <span class="mut">(' + esc(C.mins(r.due_at)) + ')</span>' : '')]]) +
        '<pre class="cmail">' + esc(r.body) + '</pre>' +
        '<div class="csub">Linked trades</div>' + (r.trades && r.trades.length ? '<div class="hgtw"><table class="hgt"><tbody>' + r.trades.map(function(t){
          return '<tr><td class="l">' + HG.link('trade', t.trade_id) + '</td><td class="l">' + esc(t.product) + '</td><td class="l">' + esc(t.instrument || '') +
            '</td><td class="r">' + C.amt(t.ccy, t.notional, 0) + '</td><td class="l">' + esc(C.ds(t.maturity)) + '</td></tr>'; }).join('') + '</tbody></table></div>' : '<div class="mut">None.</div>') +
        (r.messages && r.messages.length ? '<div class="csub">Linked messages</div>' + C.msgs(r.messages) : '') +
        (r.replies.length ? '<div class="csub">Replies</div>' + r.replies.map(function(x){
          return '<div class="crep"><div class="mut">' + esc(C.dhm(x.ts)) + ' by ' + esc(x.author) + '</div><pre class="cmail">' + esc(x.body) + '</pre></div>'; }).join('') : '') +
        '<div class="csub">Reply</div><div class="cform hgform">' +
          '<label>Owner</label><select data-r="assignee">' + C.opt(S.data ? S.data.team : [], r.assignee || '', 'Unassigned') + '</select>' +
          '<label>Reply</label><textarea data-r="body" rows="8" placeholder="Write the reply. It is stored with the email; no email is sent.">' + esc(S.draft[id] || '') + '</textarea>' +
          '<span></span><span><button type="button" class="btn" data-r="suggest">Draft from the data</button> <button type="button" class="btn" data-r="progress">Mark in progress</button> ' +
          '<button type="button" class="btn pri" data-r="send">Send reply</button></span></div>';
      det.innerHTML = h; det.dataset.id = id;
      var ta = det.querySelector('[data-r=body]');
      ta.addEventListener('input', function(){ S.draft[id] = ta.value; });
      det.querySelector('[data-r=suggest]').onclick = function(){
        HG.api('/api/inquiries/suggest', {id: id}).then(function(x){ ta.value = x.body; S.draft[id] = x.body; }).catch(function(e){ HG.toast(e.message, 'bad'); }); };
      det.querySelector('[data-r=progress]').onclick = function(){
        HG.post('/api/inquiries/status', {id: id, status: 'in progress', assignee: det.querySelector('[data-r=assignee]').value || (S.data && S.data.team[0])})
          .then(function(){ ctl.run(); }).catch(function(e){ HG.toast(e.message, 'bad'); }); };
      det.querySelector('[data-r=assignee]').onchange = function(e){
        HG.post('/api/inquiries/status', {id: id, assignee: e.target.value}).then(function(){ ctl.run(); }).catch(function(x){ HG.toast(x.message, 'bad'); }); };
      det.querySelector('[data-r=send]').onclick = function(){
        var body = ta.value.trim(); if (!body) { HG.toast('The reply is empty', 'bad'); return; }
        HG.post('/api/inquiries/reply', {id: id, body: body, author: det.querySelector('[data-r=assignee]').value || 'Client service'})
          .then(function(){ S.draft[id] = ''; HG.toast('Reply stored', 'ok'); ctl.run(); }).catch(function(e){ HG.toast(e.message, 'bad'); }); };
    }).catch(function(e){ C.err(det, e); });
  }

  var ctl = C.live({build: build, load: load, every: 6000,
    relevant: function(ev){ return ev.kind === 'inquiry' || ev.kind === 'inquiry_reply' || ev.kind === 'message'; },
    onRelevant: function(ev){ if (ev.kind === 'inquiry') { S.forceFresh = S.forceFresh || {}; S.forceFresh[ev.ref_id] = true; HG.toast(ev.title); } }});
  HG.register({id: 'inquiries', title: 'Client inquiries', group: 'Operations', order: 80,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ HG.api('/api/inquiries/list').then(function(d){ var k = d.kpis;
    HG.count('inquiries', (k['new'] + k.in_progress) || '', k.overdue ? 'bad' : k['new'] ? 'warn' : 'ok'); }).catch(function(){}); });
})();
