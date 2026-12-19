/* Clearing and margin (stream B): registrations at each clearing house (FIXML TrdCaptRpt, FpML clearingConfirmed), pending
   registrations, and the daily variation margin calls by clearing house and currency. API: /api/clearing/list, /api/clearing/trade. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'clearing';
  var S = {data: null, sel: null, sigs: null, vsigs: null, fresh: {}, vfresh: {}, f: {ccp: '', status: '', q: '', vday: ''}};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar"><label>Clearing house <select data-f="ccp"></select></label><label>Status <select data-f="status"></select></label>' +
      '<input type="search" data-f="q" placeholder="Trade, instrument, book" size="22"><span class="sp"></span><span class="bsub" data-r="times"></span></div>' +
      '<div class="hgbody"><div data-r="kpi"></div>' +
      '<div class="panel"><div class="ph">Variation margin by clearing house and currency<span class="sp"></span><label class="bsub">Close <select data-f="vday"></select></label></div><div class="pb bmaxh" data-r="vm"></div></div>' +
      '<div class="hgsplit"><div class="panel"><div class="ph">Trade registrations<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="det"><div class="mut">Select a trade.</div></div></div></div></div>';
    el.querySelectorAll('[data-f]').forEach(function(x){
      x.addEventListener(x.tagName === 'INPUT' ? 'input' : 'change', function(){ S.f[x.dataset.f] = x.value; render(el); });
    });
  }

  function load(el){
    return HG.api('/api/clearing/list').then(function(d){
      var fr = B.fresh(S.sigs, d.registrations, 'trade_id', function(x){ return x.status; });
      var fv = B.fresh(S.vsigs, d.vm, 'key', function(x){ return x.status; });
      S.fresh = fr.fresh; S.sigs = fr.sigs; S.vfresh = fv.fresh; S.vsigs = fv.sigs; S.data = d;
      render(el);
      if (S.sel) detail(el, S.sel, true);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var f = S.f, k = d.kpis;
    el.querySelector('[data-f="ccp"]').innerHTML = B.opt([['', 'All']].concat(B.uniq(d.registrations, 'ccp')), f.ccp);
    el.querySelector('[data-f="status"]').innerHTML = B.opt([['', 'All'], 'registered', 'pending', 'mismatch', 'rejected'], f.status);
    var closes = B.uniq(d.vm, 'close').reverse();
    el.querySelector('[data-f="vday"]').innerHTML = B.opt([['', 'Last five']].concat(closes.map(function(x){ return [x, B.d(x)]; })), f.vday);
    r(el, 'times').textContent = 'Margin call ' + d.times.call + ' NY for the previous close, payment by ' + d.times.pay_by + ' (illustrative)';
    HG.kpis(r(el, 'kpi'), [
      {label: 'Registered', value: k.registered, tone: 'ok', sub: k.today_new + ' booked today'},
      {label: 'Pending registration', value: k.pending, tone: k.pending ? 'warn' : 'ok'},
      {label: 'Rejected or mismatched', value: k.breaks, tone: k.breaks ? 'bad' : 'ok'},
      {label: 'Calls today', value: k.calls_received + ' of ' + k.calls_today, tone: 'info', sub: 'received at ' + d.times.call},
      {label: 'Variation margin today, USD', value: HG.num(k.vm_net_usd, 2), tone: k.vm_net_usd < 0 ? 'warn' : 'ok', sub: 'positive: received by Hargrove'},
      {label: 'Late margin', value: k.late, tone: k.late ? 'bad' : 'ok'}]);
    var vm = d.vm.filter(function(v){ return !f.vday || v.close === f.vday; });
    if (!f.vday) vm = vm.filter(function(v){ return closes.slice(0, 5).indexOf(v.close) >= 0; });
    if (f.ccp) vm = vm.filter(function(v){ return v.ccp === f.ccp; });
    HG.table(r(el, 'vm'), {key: 'key', rows: vm, fresh: S.vfresh, cols: [
      {label: 'Close', fmt: function(x){ return esc(B.d(x.close)); }}, {k: 'ccp', label: 'Clearing house'}, {k: 'ccy', label: 'Ccy'},
      {k: 'amount', label: 'Variation margin', num: 2, title: 'Positive: Hargrove receives'}, {k: 'futures', label: 'Futures', num: 2}, {k: 'swaps', label: 'Cleared swaps', num: 2},
      {label: 'Call', fmt: function(x){ return esc(B.dhm(x.call_at)); }}, {label: 'Pay by', fmt: function(x){ return esc(HG.hm(x.pay_by)); }},
      {label: 'Status', fmt: function(x){ return B.badge(x.status); }},
      {label: 'Statement', fmt: function(x){ return x.report_id ? HG.link('report', x.report_id, 'CCP report') : ''; }},
      {label: 'Nostro (futures)', fmt: function(x){ return x.nostro_entry ? HG.link('msg', x.nostro_stmt, x.nostro_entry) + ' ' + B.money(x.nostro_amount) : ''; }}]});
    var q = (f.q || '').toLowerCase();
    var rows = d.registrations.filter(function(x){
      if (f.ccp && x.ccp !== f.ccp) return false;
      if (f.status && x.status !== f.status) return false;
      if (q && [x.trade_id, x.instrument, x.book, x.product].join(' ').toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
    rows.sort(function(a, b){ return (b.status !== 'registered') - (a.status !== 'registered'); });
    r(el, 'n').textContent = rows.length + ' of ' + d.registrations.length;
    HG.table(r(el, 'list'), {key: 'trade_id', rows: rows, selected: S.sel, fresh: S.fresh, empty: 'No cleared trade in this selection.',
      onRow: function(x){ S.sel = x.trade_id; render(el); detail(el, x.trade_id); }, cols: [
      {label: 'Booked', fmt: function(x){ return esc(B.dhm(x.booked_at)); }}, {label: 'Trade', fmt: function(x){ return HG.link('trade', x.trade_id); }},
      {k: 'product', label: 'Product'}, {k: 'instrument', label: 'Instrument'}, {k: 'ccp', label: 'Clearing house'}, {k: 'notional', label: 'Notional or contracts', num: 0},
      {label: 'Registration', fmt: function(x){ return x.reg_id ? HG.link('msg', x.reg_id, x.reg_type) : '<span class="mut">' + esc(x.reg_type) + '</span>'; }},
      {label: 'Time', fmt: function(x){ return x.minutes_to_register != null ? x.minutes_to_register + ' min' : (x.age_minutes != null ? '<span class="neg">waiting ' + x.age_minutes + ' min</span>' : ''); }},
      {label: 'Status', fmt: function(x){ return B.badge(x.status); }}]});
  }

  function detail(el, id, quiet){
    var box = r(el, 'det');
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/clearing/trade', {id: id}).then(function(x){
      if (S.sel !== id) return;
      var h = '<div class="bhead">' + B.badge(x.status) + ' <b>' + esc(x.trade_id) + '</b> ' + esc(x.ccp) + '</div>';
      h += HG.kv([['Trade', HG.link('trade', x.trade_id) + ' ' + esc(x.product + ', ' + x.book)], ['Instrument', esc(x.instrument)],
        ['Notional or contracts', esc(x.ccy) + ' ' + B.money(x.notional, 0)], ['Executing broker', esc(x.executing || '')], ['Booked', esc(B.dhm(x.booked_at))],
        ['Submitted', x.submitted_id ? HG.link('msg', x.submitted_id, 'requestClearing') + ' ' + esc(B.dhm(x.submitted_at)) : ''],
        ['Registered', x.reg_id ? HG.link('msg', x.reg_id, x.reg_type) + ' ' + esc(B.dhm(x.reg_at)) : '<span class="neg">not yet</span>'],
        ['Clearing reference', esc(x.reg_ref || '')]]);
      if (x.checks && x.checks.length) h += '<div class="bwarn">' + x.checks.map(esc).join('<br>') + '</div>';
      h += '<div class="bsec">Messages of the trade</div>' + B.msgs(x.messages);
      box.innerHTML = h;
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['message', 'trade', 'amend', 'margin', 'clearing'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'Clearing and margin', group: 'Operations', order: 40, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/clearing/summary');
})();
