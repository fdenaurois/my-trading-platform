/* Regulatory reporting (stream C): submissions and acknowledgements per reportable trade, deadlines, late reports and a
   field check of each report against the trade. */
(function(){
  if (!window.HG || !window.HGC) return;
  var C = HGC, esc = HG.esc;
  var S = {f: {regime: '', status: '', flag: '', q: ''}, sel: null, data: null};

  function build(el){
    el.innerHTML =
      '<div class="hgbar">' +
        '<label>Regime</label><select data-f="regime"></select>' +
        '<label>Status</label><select data-f="status">' + C.opt([['accepted', 'Accepted'], ['awaiting acknowledgement', 'Awaiting acknowledgement'],
          ['rejected', 'Rejected'], ['due', 'Due'], ['not reported', 'Not reported']], '', 'All') + '</select>' +
        '<label>Show</label><select data-f="flag">' + C.opt([['today', 'Booked today'], ['late', 'Late'], ['break', 'Field breaks']], '', 'All reports') + '</select>' +
        '<input data-f="q" type="search" placeholder="Search trade, UTI, reference" size="26">' +
        '<span class="sp"></span><span class="mut cnt"></span></div>' +
      '<div class="hgbody"><div class="kp"></div>' +
        '<div class="hgsplit"><div class="panel"><div class="ph">Reports<span class="sp"></span><span class="mut ctime"></span></div><div class="pb lst"></div></div>' +
        '<div class="panel"><div class="ph">Report and field check</div><div class="pb det"><div class="mut">Select a report.</div></div></div></div></div>';
    el.querySelector('.hgbar').addEventListener('change', function(e){ var f = e.target.dataset.f; if (f) { S.f[f] = e.target.value; ctl.run(); } });
    el.querySelector('[data-f=q]').addEventListener('input', C.debounce(function(e){ S.f.q = e.target.value; ctl.run(); }, 350));
  }

  function tone(s){ return s === 'accepted' ? 'ok' : s === 'rejected' || s === 'not reported' ? 'bad' : 'warn'; }

  function load(el){
    var p = {}; for (var k in S.f) if (S.f[k]) p[k] = S.f[k];
    return HG.api('/api/regrep/reports', p).then(function(d){ S.data = d; render(el, d); }).catch(function(e){ C.err(el.querySelector('.lst'), e); });
  }

  function render(el, d){
    var k = d.kpis, bad = k.rejected + k.not_reported + k.breaks;
    HG.kpis(el.querySelector('.kp'), [
      {label: 'Reports', value: k.reports, sub: k.today + ' for trades booked today'},
      {label: 'Accepted', value: k.accepted, tone: 'ok'},
      {label: 'Awaiting acknowledgement', value: k.awaiting, tone: k.awaiting ? 'warn' : ''},
      {label: 'Due, not sent yet', value: k.due, tone: k.due ? 'info' : ''},
      {label: 'Rejected', value: k.rejected, tone: k.rejected ? 'bad' : 'ok'},
      {label: 'Not reported in time', value: k.not_reported, tone: k.not_reported ? 'bad' : 'ok'},
      {label: 'Late', value: k.late, tone: k.late ? 'bad' : 'ok'},
      {label: 'Field breaks', value: k.breaks, tone: k.breaks ? 'bad' : 'ok'}]);
    HG.count('regrep', bad || k.awaiting || '', bad ? 'bad' : k.awaiting ? 'warn' : 'ok');
    el.querySelector('[data-f=regime]').innerHTML = C.opt(d.regimes, S.f.regime, 'All');
    el.querySelector('.cnt').textContent = d.rows.length + ' reports';
    el.querySelector('.ctime').textContent = 'as of ' + HG.hm(d.now);
    var fresh = C.fresh(S, d.rows, 'key', function(r){ return r.status + '|' + r.field_status + '|' + r.late; });
    HG.table(el.querySelector('.lst'), {rows: d.rows, key: 'key', selected: S.sel, fresh: fresh, empty: 'No report matches.',
      onRow: function(r){ S.sel = r.key; render(el, S.data); }, cols: [
      {k: 'trade_id', label: 'Trade', fmt: function(r){ return HG.link('trade', r.trade_id) + (r.live_day ? ' ' + C.tag('today', 'info') : ''); }},
      {k: 'regime', label: 'Regime'},
      {k: 'product', label: 'Product'},
      {k: 'cpty', label: 'Counterparty'},
      {k: 'executed_at', label: 'Executed', fmt: function(r){ return esc(C.dhm(r.executed_at)); }},
      {k: 'deadline', label: 'Deadline', fmt: function(r){ return esc(C.dhm(r.deadline)) + (r.status === 'due' ? ' <span class="mut">(' + esc(C.mins(r.deadline)) + ')</span>' : ''); }},
      {k: 'submitted_at', label: 'Sent', fmt: function(r){ return r.sub_msg ? HG.link('msg', r.sub_msg, C.dhm(r.submitted_at)) : '<span class="mut">not sent</span>'; }},
      {k: 'ack_at', label: 'Acknowledged', fmt: function(r){ return r.ack_msg ? HG.link('msg', r.ack_msg, C.dhm(r.ack_at)) : ''; }},
      {k: 'status', label: 'Status', fmt: function(r){ return C.tag(r.status, tone(r.status)) + (r.late ? ' ' + C.tag('late', 'bad') : ''); }},
      {k: 'field_status', label: 'Fields', fmt: function(r){ return r.field_status === 'break' ? C.tag('break: ' + r.breaks.join(', '), 'bad') : r.field_status ? C.tag('matched', 'ok') : ''; }}]});
    if (S.sel) detail(el, S.sel);
  }

  function detail(el, key){
    HG.api('/api/regrep/report', {key: key}).then(function(r){
      var h = '<div class="ctitle big">' + esc(r.regime) + ' report, ' + HG.link('trade', r.trade_id) + '</div>' +
        HG.kv([['Status', C.tag(r.status, tone(r.status)) + (r.late ? ' ' + C.tag('late', 'bad') : '')], ['Repository', esc(r.repository)],
               ['UTI', esc(r.uti || '')], ['Executed', esc(C.d(r.executed_at) + ' ' + HG.hm(r.executed_at))],
               ['Deadline', esc(C.d(r.deadline) + ' ' + HG.hm(r.deadline)) + ' <span class="mut">(' + esc(r.rules.deadline) + ')</span>'],
               ['Submission', r.sub_msg ? HG.link('msg', r.sub_msg, r.sub_type + ' ' + (r.sub_ref || '')) + ' at ' + esc(C.dhm(r.submitted_at)) : '<span class="mut">not sent</span>'],
               ['Acknowledgement', r.ack_msg ? HG.link('msg', r.ack_msg, r.ack_ref) + ' at ' + esc(C.dhm(r.ack_at)) : '<span class="mut">none yet</span>'],
               ['Time left', r.status === 'due' ? esc(C.mins(r.deadline)) : ''],
               ['Repository record', esc(r.tr_status || '')]]) +
        '<div class="csub">Field check: report against the trade</div>';
      if (!r.checks.length) h += '<div class="mut">No report to check yet.</div>';
      else h += '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">Field</th><th class="l">Report</th><th class="l">Trade</th><th class="l"></th></tr></thead><tbody>' +
        r.checks.map(function(c){ return '<tr><td class="l">' + esc(c.field) + '</td><td class="l' + (c.ok ? '' : ' neg') + '">' + esc(fmtv(c.report)) +
          '</td><td class="l">' + esc(fmtv(c.trade)) + '</td><td class="l">' + (c.ok ? C.tag('ok', 'ok') : C.tag('break', 'bad')) + '</td></tr>'; }).join('') + '</tbody></table></div>';
      el.querySelector('.det').innerHTML = h;
    }).catch(function(e){ C.err(el.querySelector('.det'), e); });
  }
  function fmtv(v){ if (v == null) return ''; if (typeof v === 'number') return Math.abs(v) >= 1000 ? HG.num(v, 2) : String(v); return String(v).replace('T', ' '); }

  var ctl = C.live({build: build, load: load, every: 5000,
    relevant: function(ev){ return ['trade', 'message', 'amend'].indexOf(ev.kind) >= 0; }});
  HG.register({id: 'regrep', title: 'Regulatory reporting', group: 'Middle office', order: 30,
               mount: ctl.mount, show: ctl.show, onEvent: ctl.onEvent, onClock: ctl.onClock});
  C.badge(function(){ HG.api('/api/regrep/reports').then(function(d){ var k = d.kpis, bad = k.rejected + k.not_reported + k.breaks;
    HG.count('regrep', bad || k.awaiting || '', bad ? 'bad' : k.awaiting ? 'warn' : 'ok'); }).catch(function(){}); });
})();
