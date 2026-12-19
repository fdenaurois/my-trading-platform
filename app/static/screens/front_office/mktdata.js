/* Market data and curves (stream F, front office and risk), read only: zero curves by currency and curve with the previous
   close and 30 Nov, FX spot and forward points, fixings, bond prices and yields, futures settlement prices and repo rates,
   for one close date. Where an active market data override is in force on a point, the vendor close and the value used in
   valuation are shown, with a link to the Market Data Overrides screen.
   API: GET /api/mktdata/view?date=&ccy=&curve= */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  var S = {el: null, date: '', ccy: 'USD', curve: 'OIS', timer: null, busy: false, again: false};

  function d5(v){ return v ? String(v).slice(5, 7) + '/' + String(v).slice(8, 10) + '/' + String(v).slice(2, 4) : ''; }
  function sgn(v, dp){ return v == null ? '' : '<span class="' + (v < 0 ? 'f-neg' : '') + '">' + HG.num(v, dp == null ? 2 : dp) + '</span>'; }
  function chg(v, dp){ return v == null ? '<span class="mut">n/a</span>' : (v > 0 ? '+' : '') + sgn(v, dp); }
  var MDO = function(t){ return HG.link('screen', 'mdo', t || 'Market Data Overrides'); };
  function ovCell(list, field, dp){
    var o = (list || []).filter(function(x){ return !field || x.field === field; });
    if (!o.length) return '';
    return o.map(function(x){
      if (x.status === 'active') return '<span class="f-ovr" title="' + esc(x.reason || '') + '">' + esc(x.ovr_id) + ' active</span>: vendor ' + HG.num(x.vendor, dp) + ', used ' + HG.num(x.value, dp) + ' ' + MDO('open');
      return HG.badge(x.status) + ' <span class="mut">' + esc(x.ovr_id) + ' ' + HG.num(x.value, dp) + '</span> ' + MDO('open');
    }).join('<br>');
  }

  function build(el){
    S.el = el;
    el.innerHTML =
      '<div class="hgbar"><label for="fm_d">Close</label><select id="fm_d"></select>' +
        '<label>Curve</label><span class="f-chips" id="fm_c"></span><span class="sp"></span><span class="mut" id="fm_now"></span>' +
        '<button type="button" class="btn" id="fm_ref">Refresh</button></div>' +
      '<div class="hgbody"><div id="fm_note"></div>' +
        '<div class="f-md"><div class="f-col">' +
          '<div class="panel"><div class="ph"><span id="fm_ct">Zero curve</span><span class="sp"></span><span class="mut" id="fm_cd"></span></div><div class="pb" id="fm_chart"></div></div>' +
          '<div class="panel"><div class="ph">Curve points, zero rates %</div><div class="pb" id="fm_pts"></div></div></div>' +
        '<div class="f-col">' +
          '<div class="panel"><div class="ph">FX spot and forward points</div><div class="pb" id="fm_fx"></div></div>' +
          '<div class="panel"><div class="ph">Fixings</div><div class="pb" id="fm_fix"></div></div>' +
          '<div class="panel"><div class="ph">Bond prices and yields</div><div class="pb" id="fm_bd"></div></div>' +
          '<div class="panel"><div class="ph">Futures settlement prices and repo rates</div><div class="pb" id="fm_fu"></div></div></div></div>' +
      '</div>';
    el.querySelector('#fm_d').addEventListener('change', function(){ S.date = this.value; load(); });
    el.querySelector('#fm_ref').addEventListener('click', load);
    el.querySelector('#fm_c').addEventListener('click', function(e){
      var b = e.target.closest('button[data-c]'); if (!b) return;
      var p = b.dataset.c.split(' '); S.ccy = p[0]; S.curve = p[1]; load();
    });
  }

  function load(){
    if (!S.el) return;
    if (S.busy) { S.again = true; return; }
    S.busy = true;
    var p = {ccy: S.ccy, curve: S.curve}; if (S.date) p.date = S.date;
    HG.api('/api/mktdata/view', p).then(function(d){
      S.busy = false;
      render(d);
      if (S.again) { S.again = false; load(); }
    }).catch(function(e){
      S.busy = false;
      if (S.date) { S.date = ''; load(); return; }       // the chosen close is not available any more (a rewind): back to the latest
      S.el.querySelector('#fm_pts').innerHTML = '<div class="hgerr">' + esc(e.message) + '</div>';
    });
  }

  function render(d){
    var sel = S.el.querySelector('#fm_d');
    sel.innerHTML = d.dates.map(function(x){ return '<option value="' + esc(x) + '"' + (x === d.date ? ' selected' : '') + '>' + esc(d5(x)) + (x === d.dates[0] ? ' (latest)' : '') + '</option>'; }).join('');
    S.ccy = d.ccy; S.curve = d.curve;
    S.el.querySelector('#fm_c').innerHTML = d.curves.map(function(c){
      return '<button type="button" class="f-chip' + (c.id === d.ccy + ' ' + d.curve ? ' on' : '') + '" data-c="' + esc(c.id) + '">' + esc(c.id) + (c.overrides ? '<span class="n" title="active overrides">' + c.overrides + '</span>' : '') + '</button>'; }).join('');
    S.el.querySelector('#fm_now').textContent = 'vendor close data, as of ' + HG.hm(d.now);
    var notes = [];
    if (d.close_note) notes.push(esc(d.close_note) + ' The latest close shown is ' + esc(d5(d.dates[0])) + '.');
    var act = d.overrides.filter(function(o){ return o.status === 'active'; });
    if (act.length) notes.push('<span class="f-ovr">' + act.length + ' market data override(s) in force</span>: ' + act.map(function(o){ return esc(o.ovr_id + ' ' + o.key_label + ' ' + o.field); }).join(', ') + '. ' + MDO());
    var pend = d.overrides.filter(function(o){ return o.status === 'pending approval'; });
    if (pend.length) notes.push(pend.length + ' override request(s) pending approval: ' + pend.map(function(o){ return esc(o.ovr_id + ' ' + o.key_label); }).join(', ') + '. ' + MDO());
    S.el.querySelector('#fm_note').innerHTML = notes.length ? '<div class="f-note">' + notes.join('<br>') + '</div>' : '';
    S.el.querySelector('#fm_ct').textContent = d.ccy + ' ' + d.curve + ' zero curve';
    S.el.querySelector('#fm_cd').textContent = d5(d.date) + (d.prev ? ' against ' + d5(d.prev) : '') + (d.compare ? ' and ' + d5(d.compare) : '');
    chart(d); points(d); fxT(d); fixT(d); bondT(d); futT(d);
  }

  function chart(d){
    var P = d.points, box = S.el.querySelector('#fm_chart');
    if (!P.length) { box.innerHTML = '<div class="mut">No point.</div>'; return; }
    var W = 640, H = 270, L = 46, R = 14, T = 12, B = 30;
    var xs = function(y){ return L + Math.sqrt(y) / Math.sqrt(P[P.length - 1].years) * (W - L - R); };
    var vals = []; P.forEach(function(p){ [p.z, p.z_prev, p.z_cmp, p.used].forEach(function(v){ if (v != null) vals.push(v); }); });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = Math.max(0.05, (hi - lo) * 0.08);
    lo -= pad; hi += pad;
    var ys = function(v){ return T + (hi - v) / (hi - lo) * (H - T - B); };
    var step = (hi - lo) > 1.2 ? 0.5 : (hi - lo) > 0.5 ? 0.2 : (hi - lo) > 0.2 ? 0.1 : 0.05;
    var g = '';
    for (var v = Math.ceil(lo / step) * step; v <= hi; v += step) g += '<line class="gr" x1="' + L + '" x2="' + (W - R) + '" y1="' + ys(v).toFixed(1) + '" y2="' + ys(v).toFixed(1) + '"/><text x="' + (L - 5) + '" y="' + (ys(v) + 4).toFixed(1) + '" text-anchor="end">' + v.toFixed(2) + '</text>';
    var ticks = ['3M', '1Y', '2Y', '5Y', '10Y', '20Y', '30Y'];
    P.forEach(function(p){ if (ticks.indexOf(p.tenor) >= 0) g += '<line class="gr" x1="' + xs(p.years).toFixed(1) + '" x2="' + xs(p.years).toFixed(1) + '" y1="' + T + '" y2="' + (H - B) + '"/><text x="' + xs(p.years).toFixed(1) + '" y="' + (H - B + 15) + '" text-anchor="middle">' + esc(p.tenor) + '</text>'; });
    function line(k, cls){
      var pts = P.filter(function(p){ return p[k] != null; }).map(function(p){ return xs(p.years).toFixed(1) + ',' + ys(p[k]).toFixed(1); });
      return pts.length ? '<polyline class="' + cls + '" points="' + pts.join(' ') + '"/>' : '';
    }
    var s = '<svg class="f-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(d.ccy + ' ' + d.curve) + ' zero curve">' + g +
      '<line class="ax" x1="' + L + '" x2="' + (W - R) + '" y1="' + (H - B) + '" y2="' + (H - B) + '"/><line class="ax" x1="' + L + '" x2="' + L + '" y1="' + T + '" y2="' + (H - B) + '"/>' +
      line('z_cmp', 's2') + line('z_prev', 's1') + line('z', 's0') +
      P.map(function(p){ return '<circle class="p0" cx="' + xs(p.years).toFixed(1) + '" cy="' + ys(p.z).toFixed(1) + '" r="2.6"><title>' + esc(p.tenor) + ' ' + p.z.toFixed(4) + '%</title></circle>'; }).join('') +
      P.filter(function(p){ return p.used !== p.z; }).map(function(p){ return '<circle class="ov" cx="' + xs(p.years).toFixed(1) + '" cy="' + ys(p.used).toFixed(1) + '" r="5"><title>override used in valuation ' + p.used.toFixed(4) + '%</title></circle>'; }).join('') +
      '<text x="' + (W - R) + '" y="' + (T + 10) + '" text-anchor="end">zero rate %, tenor on a square-root scale</text></svg>';
    s += '<div class="f-key"><span><i></i>' + esc(d5(d.date)) + '</span>' + (d.prev ? '<span><i class="k1"></i>' + esc(d5(d.prev)) + ', previous close</span>' : '') +
      (d.compare ? '<span><i class="k2"></i>' + esc(d5(d.compare)) + '</span>' : '') + (P.some(function(p){ return p.used !== p.z; }) ? '<span class="f-ovr">circle: override used in valuation</span>' : '') + '</div>';
    box.innerHTML = s;
  }

  function points(d){
    HG.table(S.el.querySelector('#fm_pts'), {rows: d.points, empty: 'No point.', cols: [
      {k: 'tenor', label: 'Tenor'}, {k: 'years', label: 'Years', num: 2},
      {k: 'z', label: d5(d.date), num: 4},
      {k: 'z_prev', label: d5(d.prev), num: 4},
      {k: 'chg_bp', label: 'Day, bp', num: 2, fmt: function(r){ return chg(r.chg_bp, 2); }},
      {k: 'z_cmp', label: d5(d.compare) || 'Compare', num: 4},
      {k: 'chg_cmp_bp', label: 'Since ' + (d5(d.compare) || '') + ', bp', num: 2, fmt: function(r){ return chg(r.chg_cmp_bp, 2); }},
      {k: 'overrides', label: 'Override', cls: 'wrap', fmt: function(r){ return ovCell(r.overrides, 'zero_rate_pct', 5); }}
    ]});
  }

  function fxT(d){
    function pts(k){ return function(r){ return HG.num(r[k], 2) + '<span class="f-small">' + (r[k + '_chg'] == null ? '' : (r[k + '_chg'] > 0 ? '+' : '') + HG.num(r[k + '_chg'], 2)) + '</span>'; }; }
    HG.table(S.el.querySelector('#fm_fx'), {rows: d.fx, empty: 'No FX close.', cols: [
      {k: 'pair', label: 'Pair'}, {k: 'spot', label: 'Spot', num: 5},
      {k: 'spot_chg_pips', label: 'Day, pips', num: 1, fmt: function(r){ return chg(r.spot_chg_pips, 1); }},
      {k: 'points_1M', label: '1M points', num: 2, fmt: pts('points_1M')}, {k: 'points_3M', label: '3M', num: 2, fmt: pts('points_3M')},
      {k: 'points_6M', label: '6M', num: 2, fmt: pts('points_6M')}, {k: 'points_1Y', label: '1Y', num: 2, fmt: pts('points_1Y')},
      {k: 'overrides', label: 'Override', cls: 'wrap', fmt: function(r){ return ovCell(r.overrides, null, 2); }}
    ]});
    S.el.querySelector('#fm_fx').insertAdjacentHTML('beforeend', '<div class="f-note">Forward points with the day change in small type. Spot change in pips (0.0001).</div>');
  }

  function fixT(d){
    HG.table(S.el.querySelector('#fm_fix'), {rows: d.fixings, empty: 'No fixing.', cols: [
      {k: 'index', label: 'Index'}, {k: 'date', label: 'For date', fmt: function(r){ return esc(d5(r.date)); }},
      {k: 'value', label: 'Value %', num: 5}, {k: 'prev', label: 'Previous', num: 5, fmt: function(r){ return r.prev == null ? '' : HG.num(r.prev, 5) + '<span class="f-small">' + esc(d5(r.prev_date)) + '</span>'; }},
      {k: 'chg_bp', label: 'Change, bp', num: 2, fmt: function(r){ return chg(r.chg_bp, 2); }},
      {k: 'status', label: 'Publication', fmt: function(r){ return r.status === 'published' ? '<span class="hgb ok">published</span>' : '<span class="hgb warn">last value carried</span>'; }},
      {k: 'overrides', label: 'Override', cls: 'wrap', fmt: function(r){ return ovCell(r.overrides, null, 5); }}
    ]});
  }

  function bondT(d){
    HG.table(S.el.querySelector('#fm_bd'), {rows: d.bonds, empty: 'No bond price.', cols: [
      {k: 'name', label: 'Bond', fmt: function(r){ return '<span title="' + esc(r.security_id) + '">' + esc(r.name) + '</span>'; }},
      {k: 'clean', label: 'Clean', num: 4}, {k: 'clean_chg', label: 'Day', num: 4, fmt: function(r){ return chg(r.clean_chg, 4); }},
      {k: 'yld', label: 'Yield %', num: 4}, {k: 'yld_chg_bp', label: 'Day, bp', num: 2, fmt: function(r){ return chg(r.yld_chg_bp, 2); }},
      {k: 'accrued', label: 'Accrued', num: 4}, {k: 'settle', label: 'Settle', fmt: function(r){ return esc(d5(r.settle)); }},
      {k: 'overrides', label: 'Override', cls: 'wrap', fmt: function(r){ return ovCell(r.overrides, null, 4); }}
    ]});
  }

  function futT(d){
    HG.table(S.el.querySelector('#fm_fu'), {rows: d.futures, empty: 'No settlement price.', cols: [
      {k: 'contract', label: 'Contract', fmt: function(r){ return '<span title="' + esc(r.name) + '">' + esc(r.contract) + '</span>'; }},
      {k: 'kind', label: 'Type', fmt: function(r){ return esc(r.kind) + (r.exchange ? ' <span class="mut">' + esc(r.exchange) + '</span>' : ''); }},
      {k: 'price', label: 'Settlement', num: 4, fmt: function(r){ return HG.num(r.price, r.kind === 'Future' ? 5 : 4); }},
      {k: 'prev', label: 'Previous', num: 4, fmt: function(r){ return HG.num(r.prev, r.kind === 'Future' ? 5 : 4); }},
      {k: 'chg', label: 'Day', num: 4, fmt: function(r){ return chg(r.chg, r.kind === 'Future' ? 5 : 4); }},
      {k: 'overrides', label: 'Override', cls: 'wrap', fmt: function(r){ return ovCell(r.overrides, null, 5); }}
    ]});
  }

  function soon(){ clearTimeout(S.timer); S.timer = setTimeout(load, 300); }
  function visible(){ return S.el && !S.el.closest('.scr').hidden; }

  HG.register({id: 'mktdata', title: 'Market Data and Curves', group: 'Front office and risk', order: 60,
    mount: function(el){ build(el); load(); },
    show: function(){ load(); },
    onEvent: function(ev){ if (visible() && (ev.kind === 'md_override' || ev.kind === 'recalc' || ev.kind === 'amend')) soon(); },
    onClock: function(c){
      /* the live day's close is published at 17:30: show it when the clock passes */
      var m = String(c.now).slice(11, 16);
      if (visible() && m >= '17:30' && S.lastMin && S.lastMin < '17:30') soon();
      S.lastMin = m;
    }
  });
})();
