/* Custody (Operations): Tab 1 = Inventory & Rebalancing (CSD / sub-custodian positions and FoP transfers);
   Tab 2 = Securities Fails (sese.023 / sese.025 deliveries, days failing, indicative EUR penalties).
   API: /api/custodyrebal/list, /api/custodyrebal/act, /api/fails/list, /api/fails/item, /api/fails/summary.
   The fail case of a delivery is drawn by fails_day.js (window.HGFails). */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'custodyrebal';
  var S = {tab: 'inv', data: null, sel: null, actor: 'Custody Ops',
           fdata: null, fsel: null, fsigs: null, ffresh: {}, ff: {status: '', ccy: '', q: ''}};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<span class="glv" role="group" aria-label="Custody view">' +
          '<button type="button" class="btn pri" data-ctab="inv">Inventory &amp; Rebalancing</button>' +
          '<button type="button" class="btn" data-ctab="fails">Securities Fails</button>' +
        '</span>' +
        '<span data-r="invbar" style="display:inline-flex;gap:8px;align-items:center">' +
          '<label>Operator <input data-f="actor" value="Custody Ops" size="16"></label>' +
          '<button type="button" class="btn pri" data-a="instcall">Instruct all proposed</button>' +
        '</span>' +
        '<span data-r="failbar" hidden style="display:inline-flex;gap:8px;align-items:center">' +
          '<label>Status <select data-ff="status"></select></label>' +
          '<label>Currency <select data-ff="ccy"></select></label>' +
          '<input type="search" data-ff="q" placeholder="Trade, ISIN, counterparty" size="24">' +
        '</span>' +
        '<span class="sp"></span>' +
      '</div>' +
      '<div class="hgbody">' +
        '<div data-r="invwrap">' +
          '<div data-r="kpi"></div>' +
          '<div class="panel" style="margin-bottom:12px">' +
            '<div class="ph">Proposed &amp; active custody transfers (FoP depot rebalancing)<span class="sp"></span><span class="bsub" data-r="tsub"></span></div>' +
            '<div class="pb" data-r="transfers"></div>' +
          '</div>' +
          '<div class="hgsplit">' +
            '<div class="panel"><div class="ph">Securities inventory by depot<span class="sp"></span><span class="bsub" data-r="isub"></span></div><div class="pb" data-r="inv"></div></div>' +
            '<div class="panel"><div class="ph"><span data-r="dtitle">Security &amp; transfer detail</span></div><div class="pb" data-r="det"><div class="mut">Select a transfer or security row to inspect depot positions and underlying trades.</div></div></div>' +
          '</div>' +
        '</div>' +
        '<div data-r="failwrap" hidden>' +
          '<div data-r="fkpi"></div>' +
          '<div class="hgsplit"><div class="panel"><div class="ph">Deliveries by settlement date<span class="sp"></span><span class="bsub" data-r="fn"></span></div><div class="pb" data-r="flist"></div></div>' +
          '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="fdet"><div class="mut">Select a delivery.</div></div></div></div>' +
          '<div class="bgrid" style="margin-top:12px"><div class="panel"><div class="ph">Indicative penalty rates (illustrative)</div><div class="pb" data-r="frates"></div></div>' +
          '<div class="panel"><div class="ph">Settlement cut-offs, NY time (illustrative)</div><div class="pb" data-r="fcut"></div></div></div>' +
        '</div>' +
      '</div>';

    r(el, 'failwrap').querySelector('.hgsplit').dataset.cols = 'minmax(0,1.15fr) 8px minmax(600px,1fr)';
    el.querySelectorAll('button[data-ctab]').forEach(function(b){
      b.addEventListener('click', function(){
        S.tab = b.dataset.ctab;
        el.querySelectorAll('button[data-ctab]').forEach(function(x){ x.classList.toggle('pri', x.dataset.ctab === S.tab); });
        r(el, 'invwrap').hidden = S.tab !== 'inv';
        r(el, 'invbar').style.display = S.tab === 'inv' ? 'inline-flex' : 'none';
        r(el, 'failwrap').hidden = S.tab !== 'fails';
        r(el, 'failbar').style.display = S.tab === 'fails' ? 'inline-flex' : 'none';
        if (S.tab === 'fails' && !S.fdata) loadFails(el);
      });
    });
    r(el, 'failbar').style.display = 'none';
    el.querySelector('[data-f="actor"]').addEventListener('input', function(){ S.actor = this.value; });
    el.querySelector('[data-a="instcall"]').addEventListener('click', function(){
      HG.post('/api/custodyrebal/act', {action: 'instruct_all', actor: S.actor || 'Custody Ops'}).then(function(){
        HG.toast('All proposed custody transfers instructed', 'ok');
        load(el);
      }).catch(function(e){ HG.toast(e.message, 'bad'); });
    });
    el.querySelectorAll('[data-ff]').forEach(function(x){
      x.addEventListener(x.tagName === 'INPUT' ? 'input' : 'change', function(){ S.ff[x.dataset.ff] = x.value; renderFails(el); });
    });
  }

  function load(el){
    var p1 = HG.api('/api/custodyrebal/list').then(function(d){
      S.data = d;
      render(el);
      if (S.sel) renderDetail(el, S.sel);
    }).catch(function(e){ B.err(r(el, 'inv'), e); });
    if (S.tab === 'fails' || S.fdata) return Promise.all([p1, loadFails(el)]);
    return p1;
  }

  function loadFails(el){
    return HG.api('/api/fails/list').then(function(d){
      var fr = B.fresh(S.fsigs, d.items, 'msg_id', function(x){ return x.status + '|' + x.days_failing; });
      S.ffresh = fr.fresh; S.fsigs = fr.sigs; S.fdata = d;
      renderFails(el);
      if (S.fsel) failDetail(el, S.fsel, true);
    }).catch(function(e){ B.err(r(el, 'flist'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    HG.kpis(r(el, 'kpi'), [
      {label: 'Securities held', value: k.securities},
      {label: 'Rebalancing transfers', value: k.transfers},
      {label: 'Proposed', value: k.proposed, tone: k.proposed ? 'warn' : 'ok'},
      {label: 'Instructed', value: k.instructed, tone: k.instructed ? 'info' : ''},
      {label: 'Settled', value: k.settled, tone: k.settled ? 'ok' : ''},
      {label: 'Open transfers (USD)', value: B.money(k.open_usd), tone: k.open_usd > 0 ? 'warn' : 'ok'}
    ]);
    r(el, 'tsub').textContent = B.d(d.date) + ' · click a transfer to act';
    HG.table(r(el, 'transfers'), {
      rows: d.transfers, key: 'security_id', selected: S.sel, empty: 'All custody depots are balanced.',
      onRow: function(t){ S.sel = t.security_id; render(el); renderDetail(el, t.security_id); },
      cols: [
        {k: 'transfer_id', label: 'Transfer ID'}, {k: 'security_id', label: 'ISIN'}, {k: 'security_name', label: 'Security'},
        {k: 'from_depot', label: 'From depot'}, {k: 'to_depot', label: 'To depot'}, {k: 'ccy', label: 'Ccy'},
        {k: 'face_amount', label: 'Face amount', num: 0}, {k: 'usd_value', label: 'USD value', num: 0},
        {k: 'reason', label: 'Reason'}, {label: 'Status', fmt: function(t){ return B.badge(t.status); }}
      ]
    });
    r(el, 'isub').textContent = d.inventory.length + ' securities';
    HG.table(r(el, 'inv'), {
      rows: d.inventory, key: 'security_id', selected: S.sel, empty: 'No securities inventory.',
      onRow: function(e){ S.sel = e.security_id; render(el); renderDetail(el, e.security_id); },
      cols: [
        {k: 'security_id', label: 'ISIN'}, {k: 'security_name', label: 'Security'}, {k: 'ccy', label: 'Ccy'},
        {k: 'primary_face', label: 'Primary CSD', num: 0}, {k: 'sub_face', label: 'Sub-custodian', num: 0},
        {k: 'repo_pledged', label: 'Repo pledged', num: 0}, {k: 'available_primary', label: 'Avail. primary', num: 0},
        {label: 'Action', fmt: function(e){ return e.imbalance_face > 0 ? B.badge('rebalance') : B.badge('balanced'); }}
      ]
    });
  }

  function renderDetail(el, sid){
    var d = S.data; if (!d) return;
    var e = d.inventory.find(function(x){ return x.security_id === sid; });
    if (!e) return;
    var tr = d.transfers.find(function(x){ return x.security_id === sid; });
    r(el, 'dtitle').textContent = e.security_id + ' · ' + e.security_name;
    var box = r(el, 'det');
    var h = '<div class="bhead">' + (tr ? B.badge(tr.status) : B.badge('balanced')) + ' <b>' + esc(e.security_name) + '</b></div>';
    h += HG.kv([
      ['Primary CSD', e.primary_csd + ' (' + B.money(e.primary_face) + ')'],
      ['Sub-custodian', e.sub_cust + ' (' + B.money(e.sub_face) + ')'],
      ['Repo pledged', B.money(e.repo_pledged)],
      ['Available at primary', B.money(e.available_primary)],
      ['Transfer', tr ? tr.from_depot + ' → ' + tr.to_depot + ' (' + tr.ccy + ' ' + B.money(tr.face_amount) + ')' : 'None required']
    ]);
    if (tr) {
      h += '<div class="bact" style="margin:10px 0">' +
        (tr.status === 'proposed' ? '<button class="btn pri" data-ca="instruct">Instruct FoP transfer</button> <button class="btn" data-ca="cancel">Cancel</button>' : '') +
        (tr.status === 'instructed' ? '<button class="btn pri" data-ca="settle">Mark settled</button> <button class="btn" data-ca="cancel">Cancel</button>' : '') +
        (tr.status === 'settled' || tr.status === 'cancelled' ? '<button class="btn" data-ca="reopen">Reopen</button>' : '') +
        '</div>';
    }
    h += '<div class="bsec">Underlying security trades</div><div data-x="trs"></div>';
    box.innerHTML = h;
    HG.table(box.querySelector('[data-x="trs"]'), {
      rows: (d.trades_by_sec && d.trades_by_sec[sid]) || [], empty: 'No active trades.',
      cols: [
        {label: 'Trade', fmt: function(x){ return HG.link('trade', x.trade_id); }},
        {k: 'book', label: 'Book'}, {k: 'cpty_name', label: 'Counterparty'},
        {k: 'depot', label: 'Depot'}, {k: 'side', label: 'Side'}, {k: 'face', label: 'Face', num: 0}
      ]
    });
    if (tr) {
      box.querySelectorAll('[data-ca]').forEach(function(b){
        b.addEventListener('click', function(){
          HG.post('/api/custodyrebal/act', {transfer_id: tr.transfer_id, action: b.dataset.ca, actor: S.actor || 'Custody Ops'}).then(function(){
            HG.toast(tr.transfer_id + ' updated', 'ok');
            load(el);
          }).catch(function(err){ HG.toast(err.message, 'bad'); });
        });
      });
    }
  }

  function renderFails(el){
    var d = S.fdata; if (!d) return;
    var f = S.ff, k = d.kpis;
    el.querySelector('[data-ff="status"]').innerHTML = B.opt([['', 'All'], 'pending', 'failed', 'settled', ['late', 'Settled late'], 'cancelled'], f.status);
    el.querySelector('[data-ff="ccy"]').innerHTML = B.opt([['', 'All']].concat(B.uniq(d.items, 'ccy')), f.ccy);
    HG.kpis(r(el, 'fkpi'), [
      {label: 'Due today', value: k.due_today, tone: 'info'}, {label: 'Pending', value: k.pending, tone: k.pending ? 'warn' : ''},
      {label: 'Failing', value: k.failed, tone: k.failed ? 'bad' : 'ok', sub: k.failed ? 'USD ' + HG.num(k.failing_usd, 0) : ''},
      {label: 'Settled late', value: k.settled_late, tone: k.settled_late ? 'warn' : ''},
      {label: 'Penalty payable, EUR', value: HG.num(k.penalty_payable_eur, 2), tone: k.penalty_payable_eur ? 'bad' : '', sub: 'indicative'},
      {label: 'Penalty receivable, EUR', value: HG.num(k.penalty_receivable_eur, 2), tone: k.penalty_receivable_eur ? 'ok' : '', sub: 'indicative'}]);
    r(el, 'frates').innerHTML = '';
    HG.table(r(el, 'frates'), {rows: d.rates, cols: [{k: 'asset', label: 'Securities'}, {label: 'Rate per business day failing', fmt: function(x){ return esc(x.bp.toFixed(2) + ' bp of the settlement value'); }}]});
    r(el, 'frates').insertAdjacentHTML('beforeend', '<div class="bnote">' + esc(d.note) + ' EUR securities only. The delivering party is taken as the failing party.</div>');
    HG.table(r(el, 'fcut'), {rows: d.cutoffs, cols: [{k: 'place', label: 'Place'}, {k: 'ny', label: 'Cut-off, NY'}, {k: 'label', label: 'System'}]});
    var q = (f.q || '').toLowerCase();
    var rows = d.items.filter(function(x){
      if (f.status === 'late' && !x.late) return false;
      if (f.status && f.status !== 'late' && x.status !== f.status) return false;
      if (f.ccy && x.ccy !== f.ccy) return false;
      if (q && [x.trade_id, x.isin, x.counterparty, x.security].join(' ').toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
    rows.sort(function(a, b){ return ((b.status === 'failed') - (a.status === 'failed')) || ((a.priority || 99) - (b.priority || 99)); });
    r(el, 'fn').textContent = rows.length + ' of ' + d.items.length;
    HG.table(r(el, 'flist'), {key: 'msg_id', rows: rows, selected: S.fsel, fresh: S.ffresh, empty: 'No delivery in this selection.',
      onRow: function(x){ S.fsel = x.msg_id; renderFails(el); failDetail(el, x.msg_id); }, cols: [
      {label: 'Settlement date', fmt: function(x){ return esc(B.d(x.isd)); }},
      {label: 'Trade', fmt: function(x){ return HG.link('trade', x.trade_id); }},
      {label: 'Status', fmt: function(x){ return B.badge(x.status) + (x.late ? ' ' + B.badge('late') : ''); }},
      {label: 'Days failing', fmt: function(x){ return x.days_failing ? '<b class="neg">' + x.days_failing + '</b>' : ''; }},
      {label: 'Case', fmt: function(x){ return x.case_id ? esc(x.case_id) + (x.priority ? ' <span class="hgb info">' + x.priority + '</span>' : '') + (x.case_pending ? ' <span class="hgb warn">to decide</span>' : '') : ''; }},
      {label: 'Cause', fmt: function(x){ return x.case_id ? (x.cause_code ? esc(x.cause_code.replace(/_/g, ' ')) : '<span class="mut">not recorded</span>') : ''; }},
      {label: 'Cost per day, USD', fmt: function(x){ return x.case_id && x.status === 'failed' ? B.money(x.cost_per_day_usd) : ''; }},
      {k: 'movement', label: 'We'},
      {k: 'counterparty', label: 'Counterparty'},
      {k: 'ccy', label: 'Ccy'},
      {k: 'amount', label: 'Settlement amount', num: 2},
      {label: 'Leg', fmt: function(x){ return esc(x.product + (x.leg ? ', ' + x.leg : '')); }},
      {k: 'isin', label: 'ISIN'},
      {label: 'Penalty, EUR', fmt: function(x){ return x.penalty ? B.money(x.penalty) + ' ' + esc(x.penalty_side) : ''; }}]});
  }

  function failDetail(el, id, quiet){
    var box = r(el, 'fdet');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/fails/item', {id: id}).then(function(x){
      if (S.fsel !== id) return;
      var h = '<div class="bhead">' + B.badge(x.status) + ' <b>' + esc(x.trade_id) + '</b> ' + esc(x.step) + '</div>';
      h += HG.kv([['Trade', HG.link('trade', x.trade_id) + ' ' + esc(x.product + ', ' + x.book)], ['Security', esc((x.security || '') + ' ' + (x.isin || ''))],
        ['We', esc(x.movement + ' against payment')], ['Face', B.money(x.face, 0)], ['Settlement amount', esc(x.ccy) + ' ' + B.money(x.amount)],
        ['Intended settlement date', esc(B.d(x.isd))], ['Place', esc(x.place_name)], ['Cut-off', esc(x.cutoff_label)],
        ['Instruction', HG.link('msg', x.msg_id, 'sese.023 ' + x.reference)], ['Confirmation', x.settled_id ? HG.link('msg', x.settled_id, 'sese.025') + ' ' + esc(B.dhm(x.settled_at)) : '<span class="mut">none</span>'],
        ['Other status advice', x.other_id ? HG.link('msg', x.other_id, x.other_status) : ''], ['Days failing', x.days_failing ? '<b class="neg">' + x.days_failing + '</b>' : '0'],
        ['Rate', x.rate_bp == null ? 'not applicable (not EUR)' : esc(x.rate_bp.toFixed(2) + ' bp per day, ' + (x.sovereign ? 'sovereign' : 'other')) ],
        ['Penalty per day', x.penalty_per_day == null ? '' : 'EUR ' + B.money(x.penalty_per_day)], ['Indicative penalty', x.penalty ? 'EUR ' + B.money(x.penalty) + ' ' + esc(x.penalty_side) : '']]);
      if (x.checks && x.checks.length) h += '<div class="bwarn">' + x.checks.map(esc).join('<br>') + '</div>';
      h += '<div class="bsec">Settlement messages</div>' + B.msgs(x.messages);
      var old = box.querySelector('[data-r="fday"]');
      h += '<div data-r="fday"></div>';
      var nd = document.createElement('div'); nd.innerHTML = h;
      if (old && quiet) nd.querySelector('[data-r="fday"]').replaceWith(old);
      box.innerHTML = ''; while (nd.firstChild) box.appendChild(nd.firstChild);
      if (window.HGFails) HGFails.render(box.querySelector('[data-r="fday"]'), x, function(){ loadFails(el); });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['message', 'trade', 'amend', 'settle', 'fail'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'Custody', group: 'Operations', order: 45, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/fails/summary');
})();
