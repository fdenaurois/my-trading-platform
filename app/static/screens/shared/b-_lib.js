/* Stream B shared helpers (settlements, nostro, clearing, collateral, GL, fails). Loaded before the b-*.js screens
   (the shell loads screen scripts in name order). Exposes window.HGB. */
(function(){
  if (!window.HG) return;
  var B = window.HGB = {};
  var esc = HG.esc;

  /* status badge with the tone of each stream B status; other statuses fall back to HG.badge */
  var TONE = {'amount difference': 'bad', 'date difference': 'bad', 'ledger difference': 'bad', 'expected but missing': 'bad', 'difference': 'bad',
    'break after sign-off': 'bad', 'mismatch': 'bad', 'out of balance': 'bad', 'reconciled': 'ok', 'registered': 'ok', 'received': 'ok', 'held': 'warn',
    'ready to sign': 'info', 'projected': 'info', 'called': 'warn', 'awaiting call': 'mut', 'released': 'info', 'scheduled': 'mut', 'below MTA': 'mut'};
  B.badge = function(s){ var t = TONE[s]; return t ? '<span class="hgb ' + t + '">' + esc(s) + '</span>' : HG.badge(s); };
  B.money = function(v, dp){ return v == null || v === '' ? '' : HG.num(+v, dp == null ? 2 : dp); };
  B.amt = function(ccy, v){ return v == null ? '' : esc(ccy || '') + ' ' + HG.num(+v, 2); };
  B.d = function(s){ if (!s) return ''; s = String(s).slice(0, 10); return s.slice(5, 7) + '/' + s.slice(8, 10) + '/' + s.slice(2, 4); };
  B.dhm = function(s){ return s ? B.d(s) + ' ' + HG.hm(s) : ''; };
  B.opt = function(list, cur){ return list.map(function(o){ var v = typeof o === 'object' ? o[0] : o, l = typeof o === 'object' ? o[1] : o;
    return '<option value="' + esc(v) + '"' + (String(v) === String(cur) ? ' selected' : '') + '>' + esc(l) + '</option>'; }).join(''); };
  B.uniq = function(rows, k){ var s = {}, o = []; rows.forEach(function(r){ var v = r[k]; if (v != null && !s[v]) { s[v] = 1; o.push(v); } }); return o.sort(); };
  B.debounce = function(fn, ms){ var t = null; return function(){ clearTimeout(t); t = setTimeout(fn, ms || 300); }; };
  B.visible = function(el){ return el && !el.closest('.scr').hidden; };
  B.err = function(el, e){ el.innerHTML = '<div class="hgerr">Could not load: ' + esc(e && e.message || e) + '</div>'; };
  B.links = function(list){ return (list || []).filter(function(x){ return x; }).join(' '); };
  B.msgs = function(ms){
    if (!ms || !ms.length) return '<div class="mut">No message yet.</div>';
    return '<div class="hgtw"><table class="hgt"><thead><tr><th class="l">When</th><th class="l">Message</th><th class="l">Step</th><th class="l">Status</th></tr></thead><tbody>' +
      ms.map(function(m){ return '<tr><td class="l">' + esc(B.dhm(m.sent_at)) + '</td><td class="l">' + HG.link('msg', m.msg_id, m.msg_type) + '</td><td class="l">' +
        esc((m.direction === 'in' ? 'in: ' : 'out: ') + (m.step || '')) + '</td><td class="l">' + esc(m.status || '') + '</td></tr>'; }).join('') + '</tbody></table></div>';
  };
  /* keys whose row is new or changed since the previous load: {key: true} */
  B.fresh = function(prev, rows, key, sig){
    var out = {}, seen = prev || null, now = {};
    rows.forEach(function(r){ var k = r[key], s = sig(r); now[k] = s; if (seen && seen[k] !== s) out[k] = true; });
    return {fresh: out, sigs: now};
  };
  /* nav badge from a summary route, refreshed at load, on released events and every 20 s */
  B.watch = function(id, path){
    function upd(){ HG.api(path).then(function(s){ HG.count(id, s.count || 0, s.tone || (s.count ? 'warn' : 'ok')); }).catch(function(){}); }
    var deb = B.debounce(upd, 800);
    setTimeout(upd, 300);
    HG.on(null, function(){ deb(); });
    setInterval(upd, 20000);
    return upd;
  };
  /* screen controller: load(fn) on mount and show, on relevant events (debounced) and as the clock moves (at most every 4 s) */
  B.live = function(opts){
    var st = {el: null, last: 0, lastMin: null, busy: false};
    function run(){
      if (!st.el || st.busy) return;
      st.busy = true; st.last = Date.now();
      Promise.resolve(opts.load(st.el)).catch(function(e){ console.error(e); }).then(function(){ st.busy = false; });
    }
    var deb = B.debounce(run, 300);
    st.run = run;
    st.mount = function(el){ st.el = el; opts.build(el); run(); };
    st.show = function(){ run(); };
    st.onEvent = function(ev){ if (!opts.kinds || opts.kinds(ev)) deb(); };
    st.onClock = function(c){
      var m = HG.hm(c.now);
      if (m !== st.lastMin && B.visible(st.el) && Date.now() - st.last > 4000) { st.lastMin = m; run(); }
    };
    return st;
  };
})();
