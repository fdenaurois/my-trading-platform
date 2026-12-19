/* Shell: navigation between screens, the simulated clock, the live event stream and shared helpers.

   A screen is a script in static/screens/ that calls HG.register({...}); the shell loads every script listed by
   /api/ui/screens. Registration:
     HG.register({id: 'validation', title: 'Trade validation', group: 'Operations', order: 10,
                  mount: function(el){ ... build the screen inside el ... },     // called once, on first show
                  show: function(el){ ... refresh when shown again ... },       // optional
                  onEvent: function(ev){ ... a released event (kind, ref_type, ref_id, trade_id, title, sim_ts) ... },
                  onClock: function(c){ ... every second: c.now, c.running ... }})
   Navigation: #s=<id>. Other hash links keep working (#TRADEID, #msg=..., #report=..., #group=...).
   Groups (layers), in order: Front office, Middle office, Operations, Finance, Reference data. The main screen hides the
   menu and opens the screens from buttons grouped by layer, each with a line icon (ICONS). */
(function(){
  var GROUPS = ['Main', 'Front office and risk', 'Middle office', 'Operations', 'P&L and Finance', 'Reference data'];
  var OLDGROUP = {'Front office': 'Front office and risk', 'Risk and control': 'Middle office', 'Client': 'Operations', 'Configuration': 'Reference data', 'Events': 'Middle office', 'Finance': 'P&L and Finance'};
  /* one line per layer, naming its screens in menu order */
  var LAYER_NOTE = {'Front office and risk': 'Blotter, pre-trade checks, execution, positions, liquidity, risk, market data',
                    'Middle office': 'Validation, limits, regulatory reporting, exceptions, lifecycle calendar, trade events, market events',
                    'Operations': 'Confirmations, settlements, nostros, clearing, custody, collateral, client inquiries',
                    'P&L and Finance': 'P&L and product control, cash balances analysis, daily FX rebalancing, GL postings and close',
                    'Reference data': 'Clients & 3rd parties, instruments, onboarding, settlement instructions, limits, GL mapping, market data overrides'};
  /* 24 x 24 line icons, stroke currentColor (drawn for this demo) */
  var ICONS = {
    home: '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/><path d="M10 20v-6h4v6"/>',
    positions: '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
    riskmx: '<rect x="4" y="4" width="16" height="16" rx="1"/><path d="M4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16"/>',
    liquidity: '<path d="M12 3c3 4 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 3-7 6-11z"/><path d="M9 14a3 3 0 0 0 3 3"/>',
    mktdata: '<path d="M4 20V4M4 20h16"/><path d="M6 16c3-1 5-5 8-6s4-3 6-4"/><path d="M6 18c4 0 7-3 14-5"/>',
    blotter: '<path d="M4 6h16M4 12h16M4 18h16"/><path d="M8 4v16"/>',
    pretrade: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    execution: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    validation: '<circle cx="12" cy="12" r="8"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    limits: '<path d="M4 16a8 8 0 0 1 16 0"/><path d="M12 16l4-5"/><path d="M4 19h16"/>',
    regrep: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
    exceptions: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/>',
    confirmations: '<path d="M5 4h9l3 3v13H5z"/><path d="M8 13l2 2 4-4"/><path d="M19 8v13H8"/>',
    settlements: '<rect x="3" y="6" width="18" height="12" rx="1"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9v.5M18 14.5v.5"/>',
    nostro: '<path d="M12 4v16M6 20h12"/><path d="M5 8h14"/><path d="M5 8l-2 6h4zM19 8l-2 6h4z"/>',
    clearing: '<path d="M3 9l9-5 9 5M4 9h16M6 9v8M10 9v8M14 9v8M18 9v8M3 20h18"/>',
    collateral: '<rect x="5" y="10" width="14" height="10" rx="1"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    fails: '<circle cx="12" cy="12" r="8"/><path d="M9 9l6 6M15 9l-6 6"/>',
    calendar: '<rect x="4" y="5" width="16" height="15" rx="1"/><path d="M4 10h16M8 3v4M16 3v4"/>',
    inquiries: '<rect x="3" y="6" width="18" height="12" rx="1"/><path d="M3 7l9 6 9-6"/>',
    gl: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>',
    pc: '<path d="M4 20V4M4 20h16"/><path d="M7 15l4-4 3 3 5-6"/>',
    cashbal: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 8v8M9.5 10.5c0-1 1-1.5 2.5-1.5s2.5.5 2.5 1.5-1 1.5-2.5 1.5-2.5.5-2.5 1.5 1 1.5 2.5 1.5 2.5-.5 2.5-1.5"/>',
    onboarding: '<circle cx="10" cy="8" r="4"/><path d="M3 20a7 7 0 0 1 14 0M19 8v6M16 11h6"/>',
    ssichange: '<path d="M3 10l9-5 9 5H3zM5 10v7M9 10v7M13 10v4M3 19h11"/><path d="M15 20l1-3 4-4 2 2-4 4z"/>',
    limitscfg: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    secsetup: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M19 17v4M17 19h4"/>',
    glmap: '<circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="12" r="2"/><path d="M8 6h3a3 3 0 0 1 3 3v1M8 18h3a3 3 0 0 0 3-3v-1M14 12h2"/>',
    mdo: '<path d="M4 20V4M4 20h16"/><path d="M7 14l4-4 3 2"/><path d="M14 18l1-3 5-5 2 2-5 5z"/>',
    tradeevents: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    mktevents: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a13 13 0 0 1 0 18M12 3a13 13 0 0 0 0 18"/>',
    parties: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17" cy="9" r="2.5"/><path d="M15.5 20a5 5 0 0 1 6 0"/>',
    fxrebal: '<path d="M4 9h14l-3-3M20 15H6l3 3"/><circle cx="12" cy="12" r="2"/>',
    custodyrebal: '<rect x="3" y="5" width="7" height="14" rx="1"/><rect x="14" y="5" width="7" height="14" rx="1"/><path d="M10 10h4M12 8l2 2-2 2M14 14h-4M12 16l-2-2 2-2"/>'
  };
  function icon(id){ return '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[id] || '<circle cx="12" cy="12" r="7"/>') + '</svg>'; }
  function groupOf(s){ var g = s.group || 'Operations'; return OLDGROUP[g] || g; }
  var SMALL = {a: 1, an: 1, and: 1, as: 1, at: 1, by: 1, for: 1, 'in': 1, of: 1, on: 1, or: 1, the: 1, to: 1, vs: 1};
  /* Title Case for the menu and the screen titles: Trade Blotter, Risk and Control, GL Account Mapping */
  function title(t){ return String(t).split(' ').map(function(w, i){ return (i && SMALL[w.toLowerCase()]) ? w.toLowerCase() : (w === w.toUpperCase() ? w : w.split('-').map(function(x){ return x.charAt(0).toUpperCase() + x.slice(1); }).join('-')); }).join(' '); }
  var screens = {}, order = [], cur = null, listeners = [], clockNow = null, lastClock = null;
  var $ = function(id){ return document.getElementById(id); };

  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function num(v, dp){ if (v == null || v === '' || isNaN(v)) return ''; dp = dp == null ? 2 : dp;
    var s = Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp}); return v < 0 ? '(' + s + ')' : s; }
  function api(path, params){
    var u = path + (params ? '?' + new URLSearchParams(params).toString() : '');
    return fetch(u).then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); });
  }
  function post(path, body){
    return fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})})
      .then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); });
  }
  var BADGE = {ok: /^(matched|settled|validated|approved|attested|accepted|cleared|affirmed|agreed|booked|active|complete|completed|done|sent|released|reconciled|signed)/i,
               bad: /^(break|mismatch|failed|fail|rejected|breach|overdue|exception|disputed|late|missing|error|unmatched)/i,
               warn: /^(pending|awaiting|open|queued|scheduled|due|chase|in progress|in review|partial|warning|unconfirmed|new)/i};
  var SEV = {high: 'bad', medium: 'warn', low: 'info'};
  function badge(status){
    var s = String(status == null ? '' : status), k = SEV[s.toLowerCase()] || 'mut';
    if (SEV[s.toLowerCase()]) return '<span class="hgb ' + k + '">' + esc(s) + '</span>';
    for (var c in BADGE) if (BADGE[c].test(s)) { k = c; break; }
    return '<span class="hgb ' + k + '">' + esc(s) + '</span>';
  }
  function hm(ts){ return ts ? String(ts).replace('T', ' ').slice(11, 16) : ''; }
  function dt(ts){ return ts ? String(ts).replace('T', ' ').slice(0, 16) : ''; }

  /* table(el, {cols: [{k, label, num (dp), fmt(row), cls, title}], rows, key, onRow(row, tr), selected, empty, fresh: {key: true}}) */
  function table(el, o){
    var cols = o.cols, rows = o.rows || [];
    var h = '<div class="hgtw"><table class="hgt"><thead><tr>' + cols.map(function(c){
      return '<th class="' + (c.num != null ? 'r' : 'l') + '"' + (c.title ? ' title="' + esc(c.title) + '"' : '') + '>' + esc(c.label) + '</th>'; }).join('') + '</tr></thead><tbody>';
    if (!rows.length) h += '<tr><td class="l mut" colspan="' + cols.length + '">' + esc(o.empty || 'Nothing to show.') + '</td></tr>';
    rows.forEach(function(r, i){
      var key = o.key ? r[o.key] : i;
      var cls = [];
      if (o.onRow) cls.push('lk');
      if (o.selected != null && key === o.selected) cls.push('sel');
      if (o.fresh && o.fresh[key]) cls.push('fresh');
      h += '<tr data-i="' + i + '" class="' + cls.join(' ') + '">' + cols.map(function(c){
        var v = c.fmt ? c.fmt(r) : (c.num != null ? num(r[c.k], c.num) : esc(r[c.k]));
        var neg = c.num != null && typeof r[c.k] === 'number' && r[c.k] < 0;
        return '<td class="' + (c.num != null ? 'r' : 'l') + (neg ? ' neg' : '') + (c.cls ? ' ' + c.cls : '') + '">' + (v == null ? '' : v) + '</td>'; }).join('') + '</tr>';
    });
    el.innerHTML = h + '</tbody></table></div>';
    if (o.onRow) el.querySelector('tbody').addEventListener('click', function(e){
      var tr = e.target.closest('tr[data-i]'); if (!tr || e.target.closest('a,button,input,select')) return;
      o.onRow(rows[+tr.dataset.i], tr);
    });
  }
  /* kpis(el, [{label, value, tone: ok|warn|bad|info, sub}]) */
  function kpis(el, list){
    el.innerHTML = '<div class="hgk">' + list.map(function(k){ return '<div class="kpi ' + (k.tone || '') + '"><div class="kl">' + esc(k.label) +
      '</div><div class="kv">' + esc(k.value) + '</div>' + (k.sub ? '<div class="ks">' + esc(k.sub) + '</div>' : '') + '</div>'; }).join('') + '</div>';
  }
  /* kv(el, [[label, value-html]]) */
  function kv(list){ return '<div class="hgkv">' + list.map(function(r){ return '<div class="r"><span>' + esc(r[0]) + '</span><span>' + (r[1] == null ? '' : r[1]) + '</span></div>'; }).join('') + '</div>'; }
  function toast(msg, tone){
    var t = document.createElement('div'); t.className = 'hgtoast ' + (tone || ''); t.textContent = msg; document.body.appendChild(t);
    setTimeout(function(){ t.classList.add('out'); }, 2600); setTimeout(function(){ t.remove(); }, 3200);
  }
  function link(kind, id, text){
    return '<a href="#" class="hgl" data-k="' + kind + '" data-id="' + esc(id) + '">' + esc(text == null ? id : text) + '</a>';
  }
  document.addEventListener('click', function(e){
    var a = e.target.closest('a.hgl'); if (!a) return; e.preventDefault();
    if (a.dataset.k === 'trade' && window.hgOpenTrade) window.hgOpenTrade(a.dataset.id);
    else if (a.dataset.k === 'msg' && window.hgMsgOpen) window.hgMsgOpen(a.dataset.id);
    else if (a.dataset.k === 'report' && window.hgReportOpen) window.hgReportOpen(a.dataset.id);
    else if (a.dataset.k === 'screen') go(a.dataset.id);
  });

  // ---- registry and navigation
  function register(s){
    screens[s.id] = s; order.push(s.id); nav();
    var want = (location.hash.match(/s=([\w-]+)/) || [])[1];
    if (want === s.id) go(s.id);
  }
  function nav(){
    var h = '';
    GROUPS.forEach(function(g){
      var items = order.map(function(id){ return screens[id]; }).filter(function(s){ return groupOf(s) === g; })
        .sort(function(a, b){ return (a.order || 50) - (b.order || 50); });
      if (!items.length) return;
      h += (g === 'Main' ? '' : '<div class="ng">' + esc(title(g)) + '</div>') + items.map(function(s){
        return '<a href="#s=' + s.id + '" data-s="' + s.id + '" aria-current="' + (cur === s.id) + '">' + icon(s.id) + '<span class="nt">' + esc(title(s.title)) + '</span><span class="nb" id="nb-' + s.id + '"></span></a>'; }).join('');
    });
    $('nav').innerHTML = h;
    tiles();
    for (var k in counts) count(k, counts[k][0], counts[k][1]);      // keep the badges when the nav and the tiles are rebuilt
  }
  /* the buttons of the main screen, by layer */
  function tiles(){
    var el = $('spTiles'); if (!el) return;
    el.innerHTML = GROUPS.filter(function(g){ return g !== 'Main'; }).map(function(g){
      var items = order.map(function(id){ return screens[id]; }).filter(function(s){ return groupOf(s) === g; })
        .sort(function(a, b){ return (a.order || 50) - (b.order || 50); });
      return '<section class="ly"><div class="lyh">' + esc(title(g)) + '</div><div class="lyn">' + esc(LAYER_NOTE[g] || '') + '</div>' +
        items.map(function(s){ return '<a class="tile" href="#s=' + s.id + '" data-s="' + s.id + '">' + icon(s.id) + '<span class="tt">' + esc(title(s.title)) +
          '</span><span class="nb" id="tb-' + s.id + '"></span></a>'; }).join('') + '</section>';
    }).join('');
  }
  function go(id){
    var s = screens[id]; if (!s) return;
    document.querySelectorAll('#main > .scr').forEach(function(e){ e.hidden = e.dataset.screen !== id; });
    var el = document.querySelector('#main > .scr[data-screen="' + id + '"]');
    if (!el) { el = document.createElement('section'); el.className = 'scr'; el.dataset.screen = id; $('main').appendChild(el); }
    el.hidden = false;
    if (!s._mounted) { s._mounted = true; try { s.mount && s.mount(el); } catch (x) { el.innerHTML = '<div class="hgerr">Screen error: ' + esc(x.message) + '</div>'; console.error(x); } }
    else if (s.show) s.show(el);
    cur = id; $('scrTitle').textContent = title(s.title);
    document.body.classList.toggle('home', id === 'home');
    navShow(false);
    document.querySelectorAll('#nav a[data-s]').forEach(function(b){ b.setAttribute('aria-current', b.dataset.s === id ? 'true' : 'false'); });
    if (history.replaceState && !/^#(msg|report)=/.test(location.hash)) history.replaceState(null, '', '#s=' + id);
  }
  // the menu: a drawer, hidden by default to give the screens the full width
  function navShow(on){ document.body.classList.toggle('navoff', !on); var b = $('navT'); if (b) b.setAttribute('aria-expanded', on ? 'true' : 'false'); }
  navShow(false);
  if ($('navT')) $('navT').addEventListener('click', function(e){ e.stopPropagation(); navShow(document.body.classList.contains('navoff')); });
  document.addEventListener('mousedown', function(e){
    if (!document.body.classList.contains('navoff') && !e.target.closest('#nav') && !e.target.closest('#navT')) navShow(false);
  });
  document.addEventListener('keydown', function(e){ if (e.key === 'Escape') navShow(false); });
  // links, so a right click or a middle click opens the screen in a new tab or window; a plain click switches in place
  $('nav').addEventListener('click', function(e){
    var b = e.target.closest('a[data-s]'); if (!b || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault(); go(b.dataset.s);
  });
  /* badge on a nav item: HG.count('validation', 3) */
  var counts = {};
  function count(id, n, tone){ counts[id] = [n, tone];
    ['nb-', 'tb-'].forEach(function(p){ var b = $(p + id); if (b) { b.textContent = n ? n : ''; b.className = 'nb ' + (tone || ''); } }); }
  document.addEventListener('click', function(e){                 // a plain click on a tile switches in place; right click opens a tab
    var b = e.target.closest('a.tile[data-s]'); if (!b || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault(); go(b.dataset.s);
  });

  // ---- clock and stream
  function showClock(c){
    lastClock = c; clockNow = c.now;
    $('clkT').textContent = String(c.now).slice(11, 19);
    $('clkPlay').innerHTML = c.running ? '&#10074;&#10074;' : '&#9654;';
    $('clkPlay').title = c.running ? 'Pause the day' : 'Play the day';
    if (document.activeElement !== $('clkSpeed')) $('clkSpeed').value = String(Math.round(c.speed));
    order.forEach(function(id){ var s = screens[id]; if (s._mounted && s.onClock) try { s.onClock(c); } catch (x) { console.error(x); } });
  }
  $('clkPlay').addEventListener('click', function(){ post('/api/clock', {action: lastClock && lastClock.running ? 'pause' : 'play'}).then(showClock); });
  $('clkSpeed').addEventListener('change', function(){ post('/api/clock', {action: 'speed', speed: +this.value}).then(showClock); });
  $('clkSod').addEventListener('click', function(){
    if (!confirm('Back to 07:00? Everything after the open is hidden and replays as the clock runs.')) return;
    post('/api/clock', {action: 'start_of_day'}).then(function(c){ showClock(c); location.reload(); });
  });
  var evq = [];
  function strip(ev){
    evq.unshift(ev); evq = evq.slice(0, 30);
    $('evsText').innerHTML = '<b>' + esc(hm(ev.sim_ts)) + '</b> ' + esc(ev.title) + (ev.trade_id ? ' ' + link('trade', ev.trade_id) : '') +
      (ev.ref_type === 'message' ? ' ' + link('msg', ev.ref_id, 'open') : '');
  }
  function dispatch(ev){
    strip(ev);
    listeners.forEach(function(l){ if (!l.kind || l.kind === ev.kind) try { l.fn(ev); } catch (x) { console.error(x); } });
    order.forEach(function(id){ var s = screens[id]; if (s._mounted && s.onEvent) try { s.onEvent(ev); } catch (x) { console.error(x); } });
  }
  function on(kind, fn){ listeners.push({kind: kind, fn: fn}); }
  var es = null, down = null;
  /* the service stopped (it says so on its way out) or cannot be reached: cover the window with a notice, offer to close it,
     and keep checking; when the service is back the page reloads */
  function offline(stopped){
    if (es) { es.close(); es = null; }
    if (!down) {
      down = document.createElement('div'); down.className = 'hgdown';
      down.innerHTML = '<div class="box"><div class="t"></div><div class="d">This window reconnects by itself when the service starts again (./run.sh).</div>' +
        '<div class="a"><button type="button" class="btn pri" id="downClose">Close this window</button></div><div class="n mut" id="downNote"></div></div>';
      document.body.appendChild(down);
      $('downClose').addEventListener('click', function(){ window.close(); setTimeout(function(){ $('downNote').textContent = 'The browser did not let the page close itself: close the window with Cmd+W.'; }, 300); });
    }
    down.querySelector('.t').textContent = stopped ? 'The service has stopped.' : 'The service cannot be reached.';
    clearTimeout(offline.t);
    offline.t = setTimeout(function probe(){
      fetch('/api/clock', {cache: 'no-store'}).then(function(r){ if (r.ok) location.reload(); else throw 0; })
        .catch(function(){ offline.t = setTimeout(probe, 3000); });
    }, 3000);
  }
  function connect(){
    es = new EventSource('/api/stream');
    es.addEventListener('clock', function(m){ showClock(JSON.parse(m.data)); });
    es.addEventListener('event', function(m){ dispatch(JSON.parse(m.data)); });
    es.addEventListener('shutdown', function(){ offline(true); });
    es.onerror = function(){ offline(false); };
  }
  api('/api/clock').then(showClock).catch(function(){});
  connect();

  // the blotter refreshes when a trade is booked or amended
  var bt = null;
  on(null, function(ev){ if (ev.kind === 'trade' || ev.kind === 'amend' || ev.kind === 'trade_event' || ev.kind === 'market_event') { clearTimeout(bt); bt = setTimeout(function(){ window.hgBlotterReload && window.hgBlotterReload(); }, 400); } });

  // ---- drop-down lists drawn in the page: Chrome can draw a native select pop-up on the wrong display of a two-screen setup
  var pick = null;
  function pickClose(){ if (pick) { pick.el.remove(); pick = null; } }
  function pickOpen(sel){
    pickClose();
    var host = sel.closest('dialog') || document.body, r = sel.getBoundingClientRect(), el = document.createElement('div');
    el.className = 'hgpick'; el.setAttribute('role', 'listbox');
    var items = [];
    Array.prototype.forEach.call(sel.children, function(ch){
      var opts = ch.tagName === 'OPTGROUP' ? ch.children : [ch];
      if (ch.tagName === 'OPTGROUP') { var g = document.createElement('div'); g.className = 'og'; g.textContent = ch.label; el.appendChild(g); }
      Array.prototype.forEach.call(opts, function(o){
        if (o.tagName !== 'OPTION' || o.hidden) return;
        var d = document.createElement('div'); d.textContent = o.textContent; d.setAttribute('role', 'option');
        if (o.disabled) d.className = 'dis'; else if (o.selected) d.className = 'on';
        d._o = o; items.push(d); el.appendChild(d);
      });
    });
    host.appendChild(el);
    el.style.minWidth = Math.max(r.width, 80) + 'px';
    var h = Math.min(el.scrollHeight, 340), below = window.innerHeight - r.bottom;
    el.style.left = Math.min(r.left, window.innerWidth - el.offsetWidth - 4) + 'px';
    el.style.top = (below >= h + 4 || below >= r.top ? r.bottom + 2 : Math.max(4, r.top - h - 2)) + 'px';
    var cur = items.filter(function(d){ return d.className === 'on'; })[0];
    if (cur) cur.scrollIntoView({block: 'nearest'});
    pick = {el: el, sel: sel, items: items, hi: items.indexOf(cur)};
    el.addEventListener('mousedown', function(e){ e.preventDefault(); });
    el.addEventListener('click', function(e){ var d = e.target.closest('div[role=option]'); if (d && d.className !== 'dis') pickSet(d._o); });
  }
  function pickSet(o){
    var sel = pick.sel; pickClose();
    if (sel.value !== o.value) { sel.value = o.value; sel.dispatchEvent(new Event('input', {bubbles: true})); sel.dispatchEvent(new Event('change', {bubbles: true})); }
    sel.focus();
  }
  document.addEventListener('mousedown', function(e){
    if (pick && !e.target.closest('.hgpick')) { var same = e.target.closest('select') === pick.sel; pickClose(); if (same) { e.preventDefault(); return; } }
    var s = e.target.closest('select');
    if (!s || s.multiple || s.disabled || e.button !== 0) return;
    e.preventDefault(); s.focus(); pickOpen(s);
  }, true);
  document.addEventListener('keydown', function(e){
    if (!pick) return;
    var en = pick.items.filter(function(d){ return d.className !== 'dis'; });
    if (e.key === 'Escape') { pickClose(); e.preventDefault(); e.stopPropagation(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      var i = en.indexOf(pick.items[pick.hi]); i = e.key === 'ArrowDown' ? Math.min(en.length - 1, i + 1) : Math.max(0, i - 1);
      pick.items.forEach(function(d){ d.classList.remove('hi'); }); pick.hi = pick.items.indexOf(en[i]); en[i].classList.add('hi'); en[i].scrollIntoView({block: 'nearest'});
    } else if (e.key === 'Enter') { e.preventDefault(); if (pick.items[pick.hi]) pickSet(pick.items[pick.hi]._o); }
    else if (e.key === 'Tab') pickClose();
  }, true);
  window.addEventListener('resize', pickClose);
  document.addEventListener('scroll', function(e){ if (pick && !(e.target.closest && e.target.closest('.hgpick'))) pickClose(); }, true);

  window.HG = {register: register, go: go, on: on, api: api, post: post, esc: esc, num: num, badge: badge, table: table, kpis: kpis, kv: kv,
               toast: toast, link: link, count: count, hm: hm, dt: dt, now: function(){ return clockNow; }, clock: function(){ return lastClock; }};

  register({id: 'blotter', title: 'Trade blotter', group: 'Front office and risk', order: 1, mount: function(){}, show: function(){}});
  // the main screen: the name, the clock, and a button per screen grouped by layer (the menu is hidden here)
  register({id: 'home', title: 'Home', group: 'Main', order: 0, mount: function(el){
    el.innerHTML = '<div class="splash"><div class="sp-in"><div class="sp-top">' +
      '<div class="sp-k">HARGROVE BANK, N.A.</div></div><div class="sp-t">Trading<br>Application</div>' +
      '<div class="sp-d">Live day: Tuesday, December 15, 2026, New York</div><div class="sp-c" id="spClock"></div>' +
      '<div class="sp-tiles" id="spTiles"></div>' +
      '<div class="sp-f">Synthetic demo environment: fictional bank, clients, identifiers and prices.</div></div></div>';
    tiles(); for (var k in counts) count(k, counts[k][0], counts[k][1]);
  }, onClock: function(c){ var e = $('spClock'); if (e) e.textContent = String(c.now).slice(11, 19) + (c.running ? ', running at ' + Math.round(c.speed) + 'x' : ', paused'); }});

  // load the screens
  api('/api/ui/screens').then(function(l){
    l.css.forEach(function(h){ var k = document.createElement('link'); k.rel = 'stylesheet'; k.href = h; document.head.appendChild(k); });
    l.js.forEach(function(h){ var s = document.createElement('script'); s.src = h; s.async = false; document.body.appendChild(s); });
  });
  // start on the main screen; a trade link (#TRADEID) or a grouped blotter link (#group=...) starts on the blotter
  var h0 = location.hash;
  if (!/s=/.test(h0)) go((!h0 || h0 === '#' || /^#(msg|report)=/.test(h0)) ? 'home' : 'blotter');
})();
