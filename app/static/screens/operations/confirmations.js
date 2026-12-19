/* Confirmation matching (stream A): each outgoing confirmation paired with the counterparty's reply, compared field by field,
   with aging against the deadline and the chaser, dispute and accept actions.
   API: GET /api/confirm/list, GET /api/confirm/pair?id=, POST /api/confirm/chase|dispute|accept */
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
          '<option>Disputed</option><option>Accepted</option><option>Matched</option><option>Overdue</option></select>' +
        '<label for="ac_prod">Product</label><select id="ac_prod"><option value="">All</option></select>' +
        '<label for="ac_cp">Counterparty</label><select id="ac_cp"><option value="">All</option></select>' +
        '<input id="ac_q" type="search" placeholder="Trade, reference, counterparty" aria-label="Search">' +
        '<span class="sp"></span><span class="mut" id="ac_cnt"></span><button type="button" class="btn" id="ac_ref">Refresh</button>' +
      '</div>' +
      '<div class="hgbody"><div id="ac_kpi"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Confirmations<span class="sp"></span><span class="mut" id="ac_now"></span></div><div class="pb" id="ac_tbl"></div></div>' +
        '<div class="panel"><div class="ph">Field comparison</div><div class="pb" id="ac_det"><div class="mut">Select a confirmation to compare both sides.</div></div></div></div>' +
      '</div>';
    ['ac_scope', 'ac_status', 'ac_prod', 'ac_cp'].forEach(function(id){ el.querySelector('#' + id).addEventListener('change', load); });
    var qt = null;
    el.querySelector('#ac_q').addEventListener('input', function(){ clearTimeout(qt); qt = setTimeout(load, 250); });
    el.querySelector('#ac_ref').addEventListener('click', load);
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
      var canChase = d.status === 'Awaiting reply' || d.status === 'Mismatched' || d.status === 'Disputed';
      var canDecide = d.status === 'Mismatched' || d.status === 'Disputed';
      if (canChase || canDecide) {
        h += '<div class="a-act"><input type="text" id="ac_who" placeholder="Your name" value="' + esc(localName()) + '" aria-label="Your name">' +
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
