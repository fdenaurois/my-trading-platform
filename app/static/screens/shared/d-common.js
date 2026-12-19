/* Stream D shared helpers for the Configuration screens: the "acting as" user (maker and checker), posting with a toast,
   panels, step dots, timelines and the nav badges of the six screens (GET /api/cfgd/badges). */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  var USERS = [
    ['Dana Whitfield', 'Client onboarding'], ['Marcus Ilori', 'Client onboarding'], ['Priya Raman', 'Static data'], ['Tom Ashby', 'Static data supervisor'],
    ['Sam Kettering', 'Payments operations'], ['Elena Brandt', 'Credit risk'], ['Owen Mercer', 'Market risk'], ['Rafael Ortiz', 'Risk approver'],
    ['Grace Holloway', 'Finance control'], ['Victor Lam', 'Financial controller'], ['Leah Novak', 'Market data'], ['Nadia Petrov', 'Product control']];
  var KEY = 'hgd.actor', DEF = 'Tom Ashby';
  var KINDS = {onboarding: 1, ssi_change: 1, limit_change: 1, security_setup: 1, gl_mapping: 1, md_override: 1, trade: 1, amend: 1};

  function actor(){ try { return localStorage.getItem(KEY) || DEF; } catch (e) { return DEF; } }
  function setActor(v){
    try { localStorage.setItem(KEY, v); } catch (e) {}
    document.querySelectorAll('select.hgd-actor').forEach(function(s){ s.value = v; });
  }
  function actorSelect(){
    var a = actor();
    return '<label title="Maker and checker: the user who requests and the user who approves must differ">Acting as</label><select class="hgd-actor">' +
      USERS.map(function(u){ return '<option value="' + esc(u[0]) + '"' + (u[0] === a ? ' selected' : '') + '>' + esc(u[0] + ', ' + u[1]) + '</option>'; }).join('') + '</select>';
  }
  document.addEventListener('change', function(e){ if (e.target && e.target.matches && e.target.matches('select.hgd-actor')) setActor(e.target.value); });

  function act(path, body, okMsg){
    body = body || {}; body.actor = body.actor || actor();
    return HG.post(path, body).then(function(r){ HG.toast(okMsg || 'Saved', 'ok'); badgesSoon(); return r; })
      .catch(function(e){ HG.toast(e.message, 'bad'); throw e; });
  }
  function opts(list, sel, blank){
    return (blank != null ? '<option value="">' + esc(blank) + '</option>' : '') + list.map(function(o){
      var v = Array.isArray(o) ? o[0] : o, l = Array.isArray(o) ? o[1] : o;
      return '<option value="' + esc(v) + '"' + (String(v) === String(sel == null ? '' : sel) ? ' selected' : '') + '>' + esc(l) + '</option>'; }).join('');
  }
  function panel(title, body, extra, cls){
    return '<div class="panel ' + (cls || '') + '"><div class="ph">' + esc(title) + '<span class="sp"></span>' + (extra || '') + '</div><div class="pb">' + body + '</div></div>';
  }
  function dots(states){
    return '<span class="hgd-dots">' + (states || []).map(function(s){
      var c = s === 'complete' ? 'c' : s === 'blocked' ? 'b' : s === 'in progress' ? 'p' : 'n';
      return '<i class="' + c + '" title="' + esc(s) + '"></i>'; }).join('') + '</span>';
  }
  function who(name, ts){ return name ? esc(name) + (ts ? ' <span class="mut">' + esc(HG.dt(ts)) + '</span>' : '') : '<span class="mut">none</span>'; }
  function money(v, dp){ return v == null ? '' : HG.num(v, dp == null ? 0 : dp); }
  function debounce(fn, ms){ var t = null; return function(){ clearTimeout(t); t = setTimeout(fn, ms || 300); }; }
  function val(root, sel){ var e = root.querySelector(sel); return e ? e.value : ''; }
  /* screen frame: toolbar (filters + acting as), KPI strip, list and detail */
  function frame(el, barHtml){
    el.classList.add('hgd');
    el.innerHTML = '<div class="hgbar">' + barHtml + '<span class="sp"></span>' + actorSelect() + '</div>' +
      '<div class="hgbody"><div class="hgd-kpi"></div><div class="hgd-top"></div><div class="hgsplit"><div class="hgd-list"></div><div class="hgd-detail"></div></div><div class="hgd-bottom"></div></div>';
    return {bar: el.querySelector('.hgbar'), kpi: el.querySelector('.hgd-kpi'), top: el.querySelector('.hgd-top'), list: el.querySelector('.hgd-list'),
            detail: el.querySelector('.hgd-detail'), bottom: el.querySelector('.hgd-bottom')};
  }
  /* a container with a form the user is filling is not re-rendered by live refreshes (only by an explicit action) */
  function guard(c){
    if (c._hgdGuard) return; c._hgdGuard = true;
    c.addEventListener('input', function(e){ if (e.target.matches('input,textarea,select') && !e.target.matches('.hgd-actor')) c._dirty = true; });
    c.addEventListener('change', function(e){ if (e.target.matches('input,textarea,select') && !e.target.matches('.hgd-actor')) c._dirty = true; });
  }
  function canRender(c, force){
    if (force) { c._dirty = false; return true; }
    var a = document.activeElement;
    if (a && c.contains(a) && a.matches('input,textarea,select')) return false;
    return !c._dirty;
  }
  /* refresh a screen when the simulated clock crosses a 15-minute mark (SLA and expiry states change with time) */
  function clockWatch(el, fn){
    var last = null;
    return function(c){
      if (!c || !c.now || el.hidden) return;
      var t = String(c.now).slice(11, 16).split(':');
      var k = Math.floor((+t[0] * 60 + +t[1]) / 15);
      if (k !== last) { if (last != null) fn(); last = k; }
    };
  }

  // nav badges of the six screens
  function badges(){
    HG.api('/api/cfgd/badges').then(function(b){ for (var k in b) HG.count(k, b[k].n, b[k].tone); }).catch(function(){});
  }
  var badgesSoon = debounce(badges, 500);
  HG.on(null, function(ev){ if (KINDS[ev.kind]) badgesSoon(); });
  setTimeout(badges, 1500); setTimeout(badges, 5000); setInterval(badges, 20000);

  window.HGD = {USERS: USERS, actor: actor, actorSelect: actorSelect, act: act, opts: opts, panel: panel, dots: dots, who: who, money: money,
                debounce: debounce, val: val, guard: guard, canRender: canRender, frame: frame, clockWatch: clockWatch, badges: badges, badgesSoon: badgesSoon};
})();
