/* Client & 3rd Party Management: directory and visual inspection of counterparties, clients, dealers,
   CCPs, custodians, and investment managers with SSIs, trade portfolio, exposure, and relationships.
   API: /api/parties/list, /api/parties/detail. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'parties';
  var S = {data: null, sel: null, role: '', type: '', csa: '', q: ''};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar">' +
      '<label>Role <select data-f="role"><option value="">All</option><option value="Counterparty / Client">Counterparty / Client</option><option value="3rd Party">3rd Party (Custodian / Manager)</option></select></label>' +
      '<label>Type <select data-f="type"></select></label>' +
      '<label>CSA <select data-f="csa"><option value="">All</option><option value="Yes">Yes</option><option value="No">No</option><option value="CCP">CCP</option></select></label>' +
      '<input data-f="q" type="search" placeholder="Search name, ID, LEI, BIC, custodian" size="28">' +
      '</div>' +
      '<div class="hgbody">' +
      '<div data-r="kpi"></div>' +
      '<div class="hgsplit">' +
      '<div class="panel"><div class="ph">Clients, counterparties &amp; 3rd parties<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Party profile &amp; relationships</div><div class="pb" data-r="det"><div class="mut">Select a party to visualize its profile, SSIs, exposure, and trades.</div></div></div>' +
      '</div></div>';

    ['role', 'type', 'csa'].forEach(function(k){
      el.querySelector('[data-f="' + k + '"]').addEventListener('change', function(){ S[k] = this.value; load(el); });
    });
    el.querySelector('[data-f="q"]').addEventListener('input', function(){ S.q = this.value; load(el); });
  }

  function load(el){
    var p = {};
    if (S.role) p.role = S.role;
    if (S.type) p.type = S.type;
    if (S.csa) p.csa = S.csa;
    if (S.q) p.q = S.q;
    return HG.api('/api/parties/list', p).then(function(d){
      S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    el.querySelector('[data-f="type"]').innerHTML = B.opt([['', 'All']].concat(d.types.map(function(x){ return [x, x]; })), S.type);
    HG.kpis(r(el, 'kpi'), [
      {label: 'Total parties', value: k.total},
      {label: 'Clients', value: k.clients, tone: 'info'},
      {label: 'Dealers', value: k.dealers},
      {label: 'CCPs', value: k.ccps},
      {label: '3rd parties', value: k.third_parties, tone: 'info'},
      {label: 'With CSA', value: k.with_csa, tone: 'ok'}
    ]);
    r(el, 'n').textContent = d.rows.length + ' parties';
    HG.table(r(el, 'list'), {
      key: 'party_id', rows: d.rows, selected: S.sel,
      onRow: function(x){ S.sel = x.party_id; render(el); detail(el, x.party_id); },
      cols: [
        {k: 'party_id', label: 'ID'},
        {k: 'name', label: 'Name'},
        {k: 'role', label: 'Role'},
        {k: 'type', label: 'Type'},
        {k: 'country', label: 'Country'},
        {label: 'CSA', fmt: function(x){ return B.badge(x.csa === 'Yes' ? 'active' : x.csa === 'CCP' ? 'cleared' : x.csa); }},
        {k: 'trade_count', label: 'Trades', num: 0},
        {k: 'mtm_usd', label: 'MTM, USD', num: 2},
        {k: 'ssi_count', label: 'SSIs', num: 0}
      ]
    });
  }

  function detail(el, pid, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/parties/detail', {party_id: pid}).then(function(res){
      if (S.sel !== pid) return;
      var p = res.party, ssis = res.ssis || [], trades = res.trades || [], rel = res.related || [], brk = res.breakdown || [];
      var h = '<div class="bhead">' + B.badge(p.is_third_party ? 'info' : 'active') + ' <b>' + esc(p.name) + '</b> (' + esc(p.party_id) + ')</div>' +
        HG.kv([
          ['Role / Type', esc(p.role + ' — ' + p.type)],
          ['Country', esc(p.country)],
          ['LEI', esc(p.lei || '—')],
          ['BIC', esc(p.bic || '—')],
          ['CSA / CLS', esc(p.csa + ' / ' + p.cls)],
          ['Investment manager', esc(p.manager || '—')],
          ['Custodian', esc(p.custodian || '—')],
          ['Live / Total trades', p.live_count + ' / ' + p.trade_count],
          ['Net MTM (USD)', B.money(p.mtm_usd)]
        ]);
      if (brk.length) h += '<div class="bsec">Portfolio breakdown by product</div><div data-x="brk"></div>';
      if (ssis.length) h += '<div class="bsec">Settlement instructions (SSIs)</div><div data-x="ssi"></div>';
      if (rel.length) h += '<div class="bsec">Serviced clients / related counterparties (' + rel.length + ')</div><div data-x="rel"></div>';
      h += '<div class="bsec">Trades (' + trades.length + ')</div><div data-x="tr"></div>';
      box.innerHTML = h;

      if (brk.length) HG.table(box.querySelector('[data-x="brk"]'), {
        rows: brk,
        cols: [{k: 'product', label: 'Product'}, {k: 'count', label: 'Trades', num: 0}, {k: 'mtm_usd', label: 'MTM, USD', num: 2}]
      });
      if (ssis.length) HG.table(box.querySelector('[data-x="ssi"]'), {
        rows: ssis,
        cols: [{k: 'ccy', label: 'Ccy'}, {k: 'agent_name', label: 'Agent / Bank'}, {k: 'agent_bic', label: 'BIC'}, {k: 'account', label: 'Account'}, {k: 'rail', label: 'Rail'}]
      });
      if (rel.length) HG.table(box.querySelector('[data-x="rel"]'), {
        rows: rel,
        onRow: function(c){ S.sel = c.cpty_id; render(el); detail(el, c.cpty_id); },
        cols: [{k: 'cpty_id', label: 'ID'}, {k: 'name', label: 'Client'}, {k: 'type', label: 'Type'}, {k: 'country', label: 'Country'}, {k: 'csa', label: 'CSA'}]
      });
      HG.table(box.querySelector('[data-x="tr"]'), {
        rows: trades, empty: 'No trades on file.',
        cols: [
          {label: 'Trade', fmt: function(t){ return HG.link('trade', t.trade_id); }},
          {k: 'product', label: 'Product'},
          {k: 'book', label: 'Book'},
          {k: 'instrument', label: 'Instrument'},
          {k: 'ccy', label: 'Ccy'},
          {k: 'notional', label: 'Notional', num: 0},
          {k: 'mtm_usd', label: 'MTM, USD', num: 2},
          {label: 'Status', fmt: function(t){ return B.badge(t.status); }}
        ]
      });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ev.kind === 'trade' || ev.kind === 'amend'; }});
  HG.register({id: ID, title: 'Clients and 3rd parties', group: 'Reference data', order: 5, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
})();
