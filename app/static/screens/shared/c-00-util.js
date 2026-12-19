/* Stream C shared helpers (exceptions, calendar, regulatory reporting, product control, limits, inquiries).
   Loaded before the other c-*.js screens (the shell loads screen scripts in name order). Exposes window.HGC. */
(function(){
  if (!window.HG) return;
  var C = window.HGC = {};
  var esc = HG.esc;

  C.debounce = function(fn, ms){ var t = null; return function(){ var a = arguments; clearTimeout(t); t = setTimeout(function(){ fn.apply(null, a); }, ms || 300); }; };
  C.visible = function(el){ var s = el && el.closest('.scr'); return !!(s && !s.hidden); };
  C.err = function(el, e){ if (el) el.innerHTML = '<div class="hgerr">Could not load: ' + esc(e && e.message || e) + '</div>'; };
  C.opt = function(list, cur, all){
    var h = all ? '<option value="">' + esc(all) + '</option>' : '';
    return h + (list || []).map(function(o){ var v = (o && typeof o === 'object') ? o[0] : o, l = (o && typeof o === 'object') ? o[1] : o;
      return '<option value="' + esc(v) + '"' + (String(v) === String(cur == null ? '' : cur) ? ' selected' : '') + '>' + esc(l) + '</option>'; }).join('');
  };
  C.money = function(v, dp){ return v == null || v === '' || isNaN(v) ? '' : HG.num(+v, dp == null ? 2 : dp); };
  C.amt = function(ccy, v, dp){ return v == null ? '' : esc(ccy || '') + ' ' + HG.num(+v, dp == null ? 2 : dp); };
  C.d = function(s){ if (!s) return ''; s = String(s).slice(0, 10); var m = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    return s.slice(8, 10) + ' ' + (m[+s.slice(5, 7) - 1] || '') + ' ' + s.slice(0, 4); };
  C.ds = function(s){ return s ? C.d(s).slice(0, 6) : ''; };
  C.dhm = function(s){ if (!s) return ''; var d = String(s).slice(0, 10), n = String(HG.now() || '').slice(0, 10);
    return (d === n ? '' : C.ds(s) + ' ') + HG.hm(s); };
  C.wd = function(s){ if (!s) return ''; var d = new Date(String(s).slice(0, 10) + 'T12:00:00'); return ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'][d.getDay()] || ''; };
  C.pct = function(v, dp){ return v == null || isNaN(v) ? '' : (100 * v).toFixed(dp == null ? 0 : dp) + '%'; };
  /* minutes between the clock and a timestamp, as "in 1h 05m" or "1h 05m late" */
  C.mins = function(ts){
    if (!ts || !HG.now()) return '';
    var m = Math.round((new Date(String(ts).replace(' ', 'T')) - new Date(String(HG.now()).replace(' ', 'T'))) / 60000);
    var a = Math.abs(m), s = a >= 1440 ? Math.floor(a / 1440) + 'd ' + Math.floor((a % 1440) / 60) + 'h' : a >= 60 ? Math.floor(a / 60) + 'h ' + ('0' + (a % 60)).slice(-2) + 'm' : a + 'm';
    return m >= 0 ? 'in ' + s : s + ' late';
  };
  C.sev = function(s){ var k = s === 'high' ? 'bad' : s === 'medium' ? 'warn' : s === 'low' ? 'info' : 'mut'; return '<span class="hgb ' + k + '">' + esc(s || '') + '</span>'; };
  C.tag = function(text, tone){ return '<span class="hgb ' + (tone || 'mut') + '">' + esc(text) + '</span>'; };
  C.bar = function(u, warn){
    var w = Math.max(0, Math.min(1.2, +u || 0)), tone = u > 1 ? 'bad' : u >= (warn || 0.8) ? 'warn' : 'ok';
    return '<span class="cbar ' + tone + '" title="' + C.pct(u, 1) + '"><i style="width:' + (100 * Math.min(1, w)).toFixed(1) + '%"></i>' +
      (warn ? '<b style="left:' + (100 * warn).toFixed(0) + '%"></b>' : '') + '</span> ' + C.pct(u, 1);
  };
  C.trades = function(ids){ return (ids || []).map(function(t){ return HG.link('trade', t); }).join(' '); };
  C.msgs = function(ms){
    if (!ms || !ms.length) return '<div class="mut">No message.</div>';
    return '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">When</th><th class="l">Message</th><th class="l">Step</th><th class="l">Status</th></tr></thead><tbody>' +
      ms.map(function(m){ var vis = m.visible == null || m.visible;
        return '<tr><td class="l">' + esc(C.dhm(m.sent_at)) + '</td><td class="l">' + (vis ? HG.link('msg', m.msg_id, m.msg_type) : esc(m.msg_type) + ' <span class="mut">(not yet)</span>') +
          '</td><td class="l">' + esc(m.step || '') + '</td><td class="l">' + esc(vis ? (m.status || '') : 'scheduled') + '</td></tr>'; }).join('') + '</tbody></table></div>';
  };
  /* screen id for an exceptions source (module name), if the screen exists in the navigation */
  var SCR = {confirm: 'confirmations', confirmations: 'confirmations', settle: 'settlements', settlements: 'settlements', nostro: 'nostro',
             clearing: 'clearing', collateral: 'collateral', gl: 'gl', fails: 'fails', validation: 'validation', calendar: 'calendar',
             regrep: 'regrep', pc: 'pc', limits: 'limits', inquiries: 'inquiries'};
  C.screenFor = function(src){
    var nav = document.getElementById('nav'); if (!nav) return null;
    var cand = [SCR[src], src].filter(Boolean);
    for (var i = 0; i < cand.length; i++) if (nav.querySelector('button[data-s="' + cand[i] + '"]')) return cand[i];
    var b = Array.prototype.slice.call(nav.querySelectorAll('button[data-s]')).filter(function(x){ return x.dataset.s.indexOf(src) === 0 || src.indexOf(x.dataset.s) === 0; })[0];
    return b ? b.dataset.s : null;
  };
  /* keys new or changed since the previous load: {key: true} */
  C.fresh = function(st, rows, key, sig){
    var out = {}, now = {}, prev = st.sigs;
    rows.forEach(function(r){ var k = r[key], s = sig ? sig(r) : '1'; now[k] = s; if (prev && prev[k] !== s) out[k] = true; });
    st.sigs = now;
    if (st.forceFresh) { for (var k in st.forceFresh) if (now[k] != null) out[k] = true; st.forceFresh = null; }
    return out;
  };
  /* nav badge, refreshed at start, on events and every 20 s */
  C.badge = function(fn){
    var deb = C.debounce(fn, 900);
    setTimeout(fn, 1500); setTimeout(fn, 5000);
    HG.on(null, function(){ deb(); });
    setInterval(fn, 20000);
    return fn;
  };
  /* controller: build once, load on mount, show, relevant events (debounced) and clock moves (at most every 5 s while visible) */
  C.live = function(o){
    var st = {el: null, last: 0, busy: false, again: false};
    function run(){
      if (!st.el) return;
      if (st.busy) { st.again = true; return; }
      st.busy = true; st.last = Date.now();
      Promise.resolve().then(function(){ return o.load(st.el); }).catch(function(e){ console.error(e); })
        .then(function(){ st.busy = false; if (st.again) { st.again = false; run(); } });
    }
    var deb = C.debounce(run, 300);
    st.run = run; st.deb = deb;
    st.mount = function(el){ st.el = el; o.build(el); run(); };
    st.show = function(){ run(); };
    st.onEvent = function(ev){ if (!o.relevant || o.relevant(ev)) { if (o.onRelevant) o.onRelevant(ev); if (C.visible(st.el)) deb(); else st.stale = true; } };
    st.onClock = function(c){ if (C.visible(st.el) && (st.stale || (c.running && Date.now() - st.last > (o.every || 5000)))) { st.stale = false; run(); } };
    return st;
  };
})();
