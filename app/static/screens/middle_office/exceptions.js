/* Exceptions queue (stream C): every open break from every module, with owner, status, comments and SLA. */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {f: {view: 'open', source: '', severity: '', team: '', assignee: '', status: '', q: '', breached: '', group: '1'}, sel: null, data: null};

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>View</label><select data-f="view">' + C.opt([['open', 'Open'], ['done', 'Resolved and closed'], ['all', 'All']], 'open') + '</select>' +
        '<label>Source</label><select data-f="source"></select>' +
        '<label>Severity</label><select data-f="severity">' + C.opt([['high', 'High'], ['medium', 'Medium'], ['low', 'Low']], '', 'All') + '</select>' +
        '<label>Team</label><select data-f="team"></select>' +
        '<label>Owner</label><select data-f="assignee"></select>' +
        '<label>Status</label><select data-f="status">' + C.opt([['new', 'New'], ['in progress', 'In progress'], ['resolved', 'Resolved'], ['closed', 'Closed']], '', 'All') + '</select>' +
        '<input data-f="q" type="search" placeholder="Search title, trade, reference" size="26">' +
        '<label><input type="checkbox" data-f="breached"> SLA breached</label>' +
        '<label><input type="checkbox" data-f="group" checked> Group by source</label>' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div><div class="cstrip"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Breaks<span class="sp"></span><span class="mut ctime"></span></div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Detail</div><div class="pb det"><div class="mut">Select a break.</div></div></div></div></div>';
    el.querySelector('.hgbar').addEventListener('change', function(e){
      var f = e.target.dataset.f; if (!f) return;
      S.f[f] = e.target.type === 'checkbox' ? (e.target.checked ? '1' : '') : e.target.value; ctl.run();
    });
    el.querySelector('[data-f=q]').addEventListener('input', C.debounce(function(e){ S.f.q = e.target.value; ctl.run(); }, 350));
    el.querySelector('.cstrip').addEventListener('click', function(e){
      var b = e.target.closest('[data-src]'); if (!b) return;
      S.f.source = S.f.source === b.dataset.src ? '' : b.dataset.src; ctl.run();
    });
  }

  function cols(){
    return [
      {k: 'severity', label: 'Sev', fmt: function(r){ return C.sev(r.severity); }},
      {k: 'status', label: 'Status', fmt: function(r){ return HG.badge(r.status) + (r.reopened ? ' ' + C.tag('reopened', 'warn') : ''); }},
      {k: 'source', label: 'Source', fmt: function(r){ return esc(r.source); }},
      {k: 'title', label: 'Break', cls: 'wrap', fmt: function(r){ return '<span class="ctitle">' + esc(r.title) + '</span>'; }},
      {k: 'trade_id', label: 'Trade', fmt: function(r){ return r.trade_id ? HG.link('trade', r.trade_id) : ''; }},
      {k: 'team', label: 'Team'},
      {k: 'assignee', label: 'Owner', fmt: function(r){ return r.assignee ? esc(r.assignee) : '<span class="mut">unassigned</span>'; }},
      {k: 'first_seen', label: 'First seen', fmt: function(r){ return esc(C.dhm(r.first_seen)); }},
      {k: 'due_at', label: 'SLA', fmt: function(r){
        if (r.status === 'resolved' || r.status === 'closed') return '<span class="mut">' + esc(C.dhm(r.resolved_at || r.closed_at)) + '</span>';
        return '<span class="' + (r.breached ? 'neg' : 'mut') + '">' + esc(C.mins(r.due_at)) + '</span>'; }},
      {k: 'amount_usd', label: 'USD', num: 0}
    ];
  }

  function load(el){
    var p = {}; for (var k in S.f) if (S.f[k] && k !== 'group') p[k] = S.f[k];
    return HG.api('/api/exceptions/queue', p).then(function(d){ S.data = d; render(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  function render(el, d){
    var k = d.kpis;
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Open', value: k.open, tone: k.open ? 'warn' : 'ok'},
      {label: 'High severity', value: k.high, tone: k.high ? 'bad' : 'ok'},
      {label: 'SLA breached', value: k.breached, tone: k.breached ? 'bad' : 'ok'},
      {label: 'New', value: k['new'], tone: k['new'] ? 'warn' : ''},
      {label: 'Unassigned', value: k.unassigned, tone: k.unassigned ? 'warn' : ''},
      {label: 'Resolved today', value: k.resolved_today, tone: 'ok', sub: k.auto_resolved + ' cleared at source'},
      {label: 'Amount at stake', value: 'USD ' + HG.num(k.usd_open, 0), tone: 'info'}]);
    HG.count('exceptions', k.open, k.high ? 'bad' : k.open ? 'warn' : 'ok');
    var bar = el.querySelector('.hgbar');
    bar.querySelector('[data-f=source]').innerHTML = C.opt(d.sources, S.f.source, 'All');
    bar.querySelector('[data-f=team]').innerHTML = C.opt(d.teams, S.f.team, 'All');
    bar.querySelector('[data-f=assignee]').innerHTML = C.opt(['(unassigned)'].concat(d.people), S.f.assignee, 'All');
    bar.querySelector('.cnt').textContent = d.rows.length + ' shown';
    el.querySelector('.ctime').textContent = 'as of ' + HG.hm(d.now);
    el.querySelector('.cstrip').innerHTML = d.by_source.length ? d.by_source.map(function(s){
      return '<button type="button" class="cchip' + (S.f.source === s.source ? ' on' : '') + '" data-src="' + esc(s.source) + '">' + esc(s.source) +
        ' <b>' + s.open + '</b>' + (s.high ? ' <span class="neg">' + s.high + ' high</span>' : '') + (s.breached ? ' <span class="neg">' + s.breached + ' late</span>' : '') + '</button>';
    }).join('') : '<span class="mut">No open break in any module.</span>';
    var fresh = C.fresh(S, d.rows, 'key', function(r){ return r.status + '|' + r.severity + '|' + r.title; });
    var lst = el.querySelector('.lst');
    var onRow = function(r){ S.sel = r.key; render(el, S.data); };
    if (S.f.group) {
      var groups = {}, order = [];
      d.rows.forEach(function(r){ if (!groups[r.source]) { groups[r.source] = []; order.push(r.source); } groups[r.source].push(r); });
      if (!order.length) { lst.innerHTML = '<div class="mut">Nothing to show.</div>'; }
      else {
        lst.innerHTML = order.map(function(s, i){
          var scr = C.screenFor(s), n = groups[s].length, hi = groups[s].filter(function(r){ return r.severity === 'high'; }).length;
          return '<div class="cgh"><b>' + esc(s) + '</b> <span class="mut">' + n + ' item' + (n > 1 ? 's' : '') + (hi ? ', ' + hi + ' high' : '') + '</span>' +
            (scr ? ' ' + HG.link('screen', scr, 'open screen') : '') + '</div><div class="cg" data-i="' + i + '"></div>';
        }).join('');
        order.forEach(function(s, i){
          HG.table(lst.querySelector('.cg[data-i="' + i + '"]'), {cols: cols().filter(function(c){ return c.k !== 'source'; }), rows: groups[s], key: 'key',
            selected: S.sel, fresh: fresh, onRow: onRow});
        });
      }
    } else {
      HG.table(lst, {cols: cols(), rows: d.rows, key: 'key', selected: S.sel, fresh: fresh, onRow: onRow, empty: 'No break matches the filters.'});
    }
    if (S.sel) detail(el, S.sel, true);
  }

  function detail(el, key, quiet){
    var det = el.querySelector('.det');
    if (det.querySelector('textarea:focus, select:focus')) return;       // do not disturb a user typing
    HG.api('/api/exceptions/item', {key: key}).then(function(r){
      var scr = C.screenFor(r.source);
      var links = [];
      if (r.trade_id) links.push(HG.link('trade', r.trade_id, 'Trade ' + r.trade_id));
      if (r.ref_type === 'message' && r.ref_id) links.push(HG.link('msg', r.ref_id, 'Message ' + r.ref_id));
      if (scr) links.push(HG.link('screen', scr, 'Open the ' + r.source + ' screen'));
      var h = '<div class="ctitle big">' + esc(r.title) + '</div>' +
        '<div class="cdet">' + esc(r.detail || '') + '</div>' +
        '<div class="clinks">' + links.join(' &middot; ') + '</div>' +
        HG.kv([['Key', esc(r.ex_key)], ['Source', esc(r.source) + ' / ' + esc(r.kind)], ['Reference', esc(r.ref_type || '') + ' ' + esc(r.ref_id || '')],
               ['Severity', C.sev(r.severity)], ['Status', HG.badge(r.status) + (r.auto_resolved ? ' ' + C.tag('cleared at source', 'ok') : '') +
                 ((r.status === 'resolved' || r.status === 'closed') && r.at_source ? ' ' + C.tag('still reported by source', 'bad') : '')],
               ['Team', esc(r.team || '')], ['Owner', esc(r.assignee || 'unassigned')],
               ['Opened at source', esc(C.dhm(r.opened_at))], ['First seen', esc(C.dhm(r.first_seen))],
               ['SLA due', esc(C.dhm(r.due_at)) + (r.status === 'new' || r.status === 'in progress' ? ' <span class="' + (r.breached ? 'neg' : 'mut') + '">(' + esc(C.mins(r.due_at)) + ')</span>' : '')],
               ['Resolved', esc(C.dhm(r.resolved_at) || '')], ['Amount', r.amount_usd != null ? 'USD ' + HG.num(r.amount_usd, 2) : '']]) +
        '<div class="cform hgform">' +
          '<label>Status</label><select data-a="status">' + C.opt(S.data ? S.data.statuses : ['new', 'in progress', 'resolved', 'closed'], r.status) + '</select>' +
          '<label>Owner</label><select data-a="assignee">' + C.opt((S.data ? S.data.people : []), r.assignee || '', 'Unassigned') + '</select>' +
          '<label>Team</label><input data-a="team" value="' + esc(r.team || '') + '">' +
          '<label>Comment</label><textarea data-a="comment" rows="3" placeholder="What was found, what is done next"></textarea>' +
          '<span></span><span><button type="button" class="btn pri" data-a="save">Save</button> <button type="button" class="btn" data-a="take">Take it</button></span></div>' +
        '<div class="csub">History</div>' +
        '<div class="clog">' + (r.log || []).slice().reverse().map(function(l){
          return '<div><span class="mut">' + esc(C.dhm(l.ts)) + '</span> <b>' + esc(l.author) + '</b> ' + esc(l.action) + (l.text ? ': ' + esc(l.text) : '') + '</div>'; }).join('') + '</div>' +
        (r.messages ? '<div class="csub">Messages of the trade</div>' + C.msgs(r.messages) : '') +
        (r.changes && r.changes.length ? '<div class="csub">Amendments on the trade</div>' + r.changes.map(function(c){
          return '<div class="mut">' + esc(c.system) + ': ' + esc(c.table_name + '.' + c.field) + ' ' + esc(c.old_value) + ' to <b class="neg">' + esc(c.new_value) + '</b></div>'; }).join('') : '');
      det.innerHTML = h;
      det.querySelector('[data-a=save]').onclick = function(){ save(el, r, false); };
      det.querySelector('[data-a=take]').onclick = function(){ save(el, r, true); };
    }).catch(function(e){ if (!quiet) C.err(det, e); });
  }

  function save(el, r, take){
    var det = el.querySelector('.det');
    var b = {key: r.ex_key, author: 'Operations user'};
    var st = det.querySelector('[data-a=status]').value, as = det.querySelector('[data-a=assignee]').value,
        tm = det.querySelector('[data-a=team]').value, cm = det.querySelector('[data-a=comment]').value;
    if (take) { b.assignee = as || (S.data && S.data.people[0]) || 'Operations user'; if (r.status === 'new') b.status = 'in progress'; }
    else { if (st !== r.status) b.status = st; if ((as || null) !== (r.assignee || null)) b.assignee = as; if (tm && tm !== r.team) b.team = tm; }
    if (cm.trim()) b.comment = cm.trim();
    det.querySelector('[data-a=comment]').value = '';
    HG.post('/api/exceptions/update', b).then(function(){ HG.toast('Saved', 'ok'); ctl.run(); }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  var ctl = C.live({build: build, load: load, every: 4000,
    onRelevant: function(ev){
      if (ev.kind === 'exception' && ev.ref_id) {
        S.forceFresh = S.forceFresh || {}; S.forceFresh[ev.ref_id] = true;
        var d = {}; try { d = JSON.parse(ev.detail_json || '{}'); } catch (x) {}
        if (d.action === 'opened' && d.severity === 'high') HG.toast(ev.title, 'bad');
      }
    }});

  HG.register({id: 'exceptions', title: 'Exceptions queue', group: 'Middle office', order: 40,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ HG.api('/api/exceptions/summary').then(function(s){ HG.count('exceptions', s.open, s.high ? 'bad' : s.open ? 'warn' : 'ok'); }).catch(function(){}); });
})();
