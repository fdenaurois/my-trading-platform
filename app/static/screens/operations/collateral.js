/* Collateral (stream B): exposures under each CSA, margin calls issued and received, agreed or disputed, collateral held.
   API: /api/collateral/list, /api/collateral/call, POST /api/collateral/agree, /api/collateral/dispute. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'collateral';
  var S = {data: null, sel: null, sigs: null, fresh: {}, f: {cp: '', status: '', side: ''}, user: 'Collateral analyst'};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar"><label>Counterparty <select data-f="cp"></select></label><label>Status <select data-f="status"></select></label>' +
      '<label>Side <select data-f="side"><option value="">All</option><option value="issued">Issued by Hargrove</option><option value="received">Received</option></select></label>' +
      '<span class="sp"></span><span class="bsub">USD cash, threshold 0, minimum transfer USD 250,000</span></div>' +
      '<div class="hgbody"><div data-r="kpi"></div>' +
      '<div class="panel"><div class="ph">Collateral agreements<span class="sp"></span><span class="bsub" data-r="asub"></span></div><div class="pb" data-r="ag"></div></div>' +
      '<div class="hgsplit"><div class="panel"><div class="ph">Margin calls<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="det"><div class="mut">Select a call.</div></div></div></div></div>';
    el.querySelector('.hgsplit').dataset.cols = 'minmax(0,1fr) 8px minmax(560px,1.15fr)';   /* the detail holds the reconciliation */
    el.querySelectorAll('[data-f]').forEach(function(x){ x.addEventListener('change', function(){ S.f[x.dataset.f] = x.value; render(el); }); });
  }

  function load(el){
    return HG.api('/api/collateral/list').then(function(d){
      var fr = B.fresh(S.sigs, d.calls, 'call_ref', function(x){ return x.status; });
      S.fresh = fr.fresh; S.sigs = fr.sigs; S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var f = S.f, k = d.kpis;
    el.querySelector('[data-f="cp"]').innerHTML = B.opt([['', 'All']].concat(d.agreements.map(function(a){ return a.counterparty; })), f.cp);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All'], 'awaiting response', 'agreed', 'disputed'], f.status);
    HG.kpis(r(el, 'kpi'), [
      {label: 'Agreements', value: k.agreements, tone: 'info'},
      {label: 'Exposure, USD', value: HG.num(k.exposure, 2), sub: 'positive: owed to Hargrove'},
      {label: 'Collateral held, USD', value: HG.num(k.held, 2), sub: 'negative: posted by Hargrove'},
      {label: 'Calls today', value: k.calls_today, tone: 'info', sub: k.issued_today + ' issued, ' + k.received_today + ' received'},
      {label: 'Awaiting response', value: k.awaiting, tone: k.awaiting ? 'warn' : 'ok'},
      {label: 'Disputed', value: k.disputed, tone: k.disputed ? 'bad' : 'ok', sub: k.disputed ? 'USD ' + HG.num(k.disputed_amount, 2) : ''}]);
    var ag = d.agreements.filter(function(a){ return !f.cp || a.counterparty === f.cp; });
    r(el, 'asub').textContent = ag.length ? 'exposure at the ' + B.d(ag[0].exposure_date) + ' close' : '';
    HG.table(r(el, 'ag'), {key: 'counterparty', rows: ag, selected: f.cp, onRow: function(a){ S.f.cp = S.f.cp === a.counterparty ? '' : a.counterparty; render(el); }, cols: [
      {k: 'counterparty', label: 'Counterparty'}, {k: 'type', label: 'Type'}, {k: 'trades', label: 'Trades', num: 0},
      {k: 'exposure', label: 'Exposure', num: 2}, {k: 'held', label: 'Collateral held', num: 2}, {k: 'required', label: 'Exposure less held', num: 2},
      {label: 'Call due', fmt: function(a){ return a.above_mta ? B.badge('due') : '<span class="mut">below MTA</span>'; }},
      {label: 'Last call', fmt: function(a){ return a.last_call ? esc(a.last_call) + ' ' + B.badge(a.last_status) : ''; }},
      {label: 'Open', fmt: function(a){ return a.open_calls ? '<b class="neg">' + a.open_calls + '</b>' : ''; }}]});
    var rows = d.calls.filter(function(c){ return (!f.cp || c.counterparty === f.cp) && (!f.status || c.status === f.status) && (!f.side || c.side === f.side); });
    r(el, 'n').textContent = rows.length + ' of ' + d.calls.length;
    HG.table(r(el, 'list'), {key: 'call_ref', rows: rows, selected: S.sel, fresh: S.fresh, empty: 'No call in this selection.',
      onRow: function(c){ S.sel = c.call_ref; render(el); detail(el, c.call_ref); }, cols: [
      {label: 'Sent', fmt: function(c){ return esc(B.dhm(c.sent_at)); }}, {k: 'counterparty', label: 'Counterparty'},
      {label: 'Side', fmt: function(c){ return c.issued ? 'Call' : 'Counterparty calls'; }},
      {label: 'Call', fmt: function(c){ return HG.link('msg', c.msg_id, c.call_ref); }}, {k: 'amount', label: 'Amount, USD', num: 2},
      {k: 'agreed_amount', label: 'Agreed', num: 2}, {k: 'disputed_amount', label: 'Disputed', num: 2},
      {label: 'Status', fmt: function(c){ return B.badge(c.status) + (c.overdue ? ' ' + B.badge('overdue') : '') + (c.checks.length ? ' <span class="neg" title="' + esc(c.checks.join('; ')) + '">&#9888;</span>' : ''); }}]});
  }

  function detail(el, id, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/collateral/call', {id: id}).then(function(c){
      if (S.sel !== id) return;
      var h = '<div class="bhead">' + B.badge(c.status) + ' <b>' + esc(c.call_ref) + '</b> ' + esc(c.counterparty) + '</div>';
      h += HG.kv([['Agreement', esc(c.agreement)], ['Side', c.issued ? 'Call (we receive collateral)' : 'Counterparty calls (we deliver collateral)'],
        ['Calculation date', esc(B.d(c.date))], ['Exposure', B.money(c.exposure)], ['Collateral before', B.money(c.collateral_before)],
        ['Call amount', esc(c.ccy) + ' ' + B.money(c.amount)], ['Agreed', B.money(c.agreed_amount)], ['Disputed', c.disputed_amount ? '<span class="neg">' + B.money(c.disputed_amount) + '</span>' : ''],
        ['Collateral after', B.money(c.collateral_after)], ['Eligible', esc(c.eligible || '')], ['Call message', HG.link('msg', c.msg_id)],
        ['Response', c.response_id ? HG.link('msg', c.response_id) : '<span class="mut">none yet, due ' + esc(HG.hm(c.due_at)) + '</span>'], ['Decided', esc(c.decided_by || '')]]);
      if (c.checks.length) h += '<div class="bwarn">' + c.checks.map(esc).join('<br>') + '</div>';
      if (c.history && c.history.length) h += '<div class="bsec">Decisions</div>' + c.history.map(function(a){
        return '<div>' + esc(B.dhm(a.sim_ts) + ' ' + a.action + ' by ' + a.user_name + (a.action === 'dispute' ? ', disputed USD ' + HG.num(a.disputed_amount, 2) : '') + (a.reason ? ': ' + a.reason : '')) + '</div>'; }).join('');
      if (c.can_agree || c.can_dispute) {
        h += '<div class="bsec">Response</div><div class="hgform"><label>Your name</label><input data-a="user" value="' + esc(S.user) + '">' +
          (c.can_dispute ? '<label>Disputed amount</label><input data-a="amount" type="number" step="0.01" min="0" placeholder="USD"><label>Reason</label><input data-a="reason" placeholder="For example a trade missing in our portfolio">' : '') +
          '</div><div class="bact">' + (c.can_agree ? '<button class="btn pri" data-a="agree">Agree ' + esc('USD ' + HG.num(c.amount, 2)) + '</button>' : '') +
          (c.can_dispute ? '<button class="btn danger" data-a="dispute">Dispute</button>' : '') + '</div>';
      } else if (c.issued && c.status === 'awaiting response') {
        h += '<div class="bnote">Issued by Hargrove: the counterparty answers with a margin call response.</div>';
      }
      box.innerHTML = h + '<div data-r="mday"></div>';
      if (window.HGMargin) HGMargin.render(box.querySelector('[data-r="mday"]'), c, function(){ load(el); });   /* dispute work of the day (collateral_day.js) */
      box.querySelectorAll('button[data-a]').forEach(function(b){
        b.addEventListener('click', function(){
          var g = function(n){ var i = box.querySelector('[data-a="' + n + '"]'); return i ? i.value : ''; };
          S.user = g('user') || S.user;
          b.disabled = true;
          HG.post('/api/collateral/' + b.dataset.a, {id: id, user: S.user, amount: g('amount'), reason: g('reason')}).then(function(){
            HG.toast('Call ' + (b.dataset.a === 'agree' ? 'agreed' : 'disputed'), 'ok'); load(el);
          }).catch(function(e){ b.disabled = false; HG.toast(e.message, 'bad'); });
        });
      });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['message', 'trade', 'amend', 'collateral'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'Collateral', group: 'Operations', order: 50, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/collateral/summary');
})();
