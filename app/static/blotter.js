/* Hargrove blotter: reads the local service (/api/...), pages rows from the server, groups on the server,
   and opens Atlas trade screens built on request. Deep links: #TRADEID opens a screen, #group=book groups. */
(function(){
  var COLS = [
    ['trade_id','Trade ID','l'],['changes','Amd','c'],['family','Family','l'],['product','Product','l'],['book','Book','l'],['cpty','Counterparty','w'],
    ['trade_date','Traded','l'],['direction','Direction','w'],['instrument','Instrument','w'],['ccy','Ccy','l'],['notional','Notional','n0'],
    ['price','Rate / price','t'],['maturity','Maturity','l'],['status','Status','l'],
    ['mtm','MTM USD','n'],['dtd','P&L day','n'],['mtd','P&L MTD','n'],['qtd','P&L QTD','n'],['ytd','P&L YTD','n']];
  var SHORT = {'Interest Rate Swap': 'IR Swap', 'Cross-Currency Swap': 'XCCY Swap'};   // short product names, full name on hover
  var SUM = ['mtm','dtd','mtd','qtd','ytd'], PAGE = 200, NLAB = COLS.length - SUM.length;
  var M = null, st = {fam:'All', sort:'trade_date', dir:'desc', grp:'', grps:[], open:{}, asof:null}, rows = [], total = 0, busy = false, seq = 0;
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function fmt(v, k){ if (v == null || v === '') return ''; if (k === 'n0') return Number(v).toLocaleString('en-US',{maximumFractionDigits:0});
    var s = Math.abs(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}); return v < 0 ? '(' + s + ')' : s; }
  function api(path, params, body){
    var u = path + (params ? '?' + new URLSearchParams(params).toString() : '');
    return fetch(u, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : undefined)
      .then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); });
  }
  function params(extra){
    var p = {asof:st.asof, sort:st.sort, dir:st.dir};
    if (st.fam !== 'All') p.family = st.fam;
    [['q','q'],['fbook','book'],['fcp','cpty'],['fccy','ccy'],['fst','status']].forEach(function(x){ var v = $(x[0]).value.trim(); if (v) p[x[1]] = v; });
    if ($('fchg').checked) p.changed = '1';
    return Object.assign(p, extra || {});
  }
  function cell(t, c){
    var v = t[c[0]], k = c[2];
    if (c[0] === 'trade_id') return '<td class="l id">' + esc(v) + '</td>';
    if (c[0] === 'changes') return '<td class="cm" title="' + (v ? v + ' amendment(s) in the working copy' : '') + '">' + (v ? '&#9679;' + v : '') + '</td>';
    if (c[0] === 'product') return '<td class="l" title="' + esc(v) + '">' + esc(SHORT[v] || v) + '</td>';
    if (c[0] === 'family') return '<td class="l ' + String(v).toLowerCase() + '">' + esc(v) + '</td>';
    if (k === 'n' || k === 'n0') return '<td class="' + (k === 'n' && v < 0 ? 'neg' : (k === 'n' && v > 0 ? 'pos' : '')) + '">' + fmt(v, k) + '</td>';
    if (k === 'w') return '<td class="l w" title="' + esc(v) + '">' + esc(v) + '</td>';
    if ((c[0] === 'trade_date' || c[0] === 'maturity') && /^\d{4}-\d{2}-\d{2}/.test(v || '')) return '<td class="l" title="' + esc(v) + '">' + v.slice(5, 7) + '/' + v.slice(8, 10) + '/' + v.slice(2, 4) + '</td>';
    return '<td class="' + (k === 'l' ? 'l' : '') + '">' + esc(v) + '</td>';
  }
  var SHOW = COLS;
  function visible(list){
    SHOW = COLS.filter(function(c){ return SUM.indexOf(c[0]) >= 0 || c[0] === 'trade_id' || list.some(function(t){ var v = t[c[0]]; return v != null && v !== '' && v !== 0; }); });
    NLAB = SHOW.length - SUM.length;
  }
  function rowHtml(t){ return '<tr class="row" tabindex="0" data-t="' + esc(t.trade_id) + '">' + SHOW.map(function(c){ return cell(t, c); }).join('') + '</tr>'; }
  function sumCells(o, label){ return '<td class="l" colspan="' + NLAB + '">' + label + '</td>' + SUM.map(function(k){ return '<td class="' + (o[k] < 0 ? 'neg' : 'pos') + '">' + fmt(o[k], 'n') + '</td>'; }).join(''); }
  function head(){
    $('hd').innerHTML = SHOW.map(function(c){ return '<th class="' + (c[2] === 'l' || c[2] === 'w' ? 'l' : '') + '" data-k="' + c[0] + '"' +
      (st.sort === c[0] ? ' aria-sort="' + (st.dir === 'asc' ? 'ascending' : 'descending') + '"' : '') + '>' + c[1] + '</th>'; }).join('');
  }
  function foot(tot){
    $('ft').innerHTML = sumCells(tot, 'Total, ' + tot.n + (tot.n === 1 ? ' trade' : ' trades'));
    $('cnt').textContent = tot.n + ' of ' + M.total + ' trades' + (M.later_today ? ' (' + M.later_today + ' more booked later today)' : '') + ', values at the ' + st.asof + ' close, USD';
  }
  function fail(e){ $('bd').innerHTML = '<tr><td class="l err" colspan="' + SHOW.length + '">Service error: ' + esc(e.message) + '</td></tr>'; }

  // ---- flat mode: pages of PAGE rows, more on scroll
  function load(reset){
    var my = ++seq; head();
    if (st.grp) return loadGroups(my);
    if (reset) { rows = []; $('tw').scrollTop = 0; }
    busy = true;
    return api('/api/blotter', params({offset:rows.length, limit:PAGE})).then(function(r){
      if (my !== seq) return;
      rows = rows.concat(r.rows); total = r.totals.n; busy = false;
      visible(rows); head();
      $('bd').innerHTML = rows.length ? rows.map(rowHtml).join('') : '<tr><td class="l mut" colspan="' + SHOW.length + '">No trade matches the filters.</td></tr>';
      foot(r.totals);
    }).catch(function(e){ busy = false; fail(e); });
  }
  $('tw').addEventListener('scroll', function(){
    var w = $('tw');
    if (!st.grp && !busy && rows.length < total && w.scrollTop + w.clientHeight > w.scrollHeight - 400) load(false);
  });

  // ---- grouped mode, up to three levels: each open group fetches its subgroups (or its trades at the last level)
  var NODES = {}, SEP = '\u0001';
  function pkey(path){ return path.join(SEP); }
  function fetchNode(path, more){
    var k = pkey(path), have = more && NODES[k] && NODES[k].rows ? NODES[k].rows : [];
    var last = path.length === st.grps.length;
    return api('/api/blotter', params(Object.assign({group: st.grps.join(','), gpath: JSON.stringify(path)}, last ? {offset: have.length, limit: PAGE} : {}))).then(function(r){
      if (last) NODES[k] = {rows: have.concat(r.rows)}; else NODES[k] = {groups: r.groups, totals: r.totals};
      return NODES[k];
    });
  }
  function loadGroups(my){
    NODES = {};
    return fetchNode([]).then(function(root){
      if (my !== seq) return;
      foot(root.totals);
      function openKids(path){
        var node = NODES[pkey(path)]; if (!node || !node.groups) return Promise.resolve();
        return Promise.all(node.groups.filter(function(g){ return st.open[pkey(path.concat([g.key]))]; }).map(function(g){
          var p2 = path.concat([g.key]); return fetchNode(p2).then(function(){ return openKids(p2); }); }));
      }
      return openKids([]).then(function(){ if (my === seq) drawGroups(); });
    }).catch(fail);
  }
  function drawGroups(){
    var all = [];
    Object.keys(NODES).forEach(function(k){ if (NODES[k].rows) all = all.concat(NODES[k].rows); });
    visible(all.length ? all : [{}]); head();
    var h = '';
    function walk(path){
      var node = NODES[pkey(path)]; if (!node) return;
      if (node.rows) {
        h += node.rows.map(rowHtml).join('');
        var parent = NODES[pkey(path.slice(0, -1))], g = parent && parent.groups.filter(function(x){ return x.key === path[path.length - 1]; })[0];
        if (g && node.rows.length < g.n) h += '<tr class="more" data-p="' + esc(JSON.stringify(path)) + '"><td colspan="' + SHOW.length + '">Show ' + Math.min(PAGE, g.n - node.rows.length) + ' more of ' + (g.n - node.rows.length) + '</td></tr>';
        return;
      }
      node.groups.forEach(function(g){
        var p2 = path.concat([g.key]), open = st.open[pkey(p2)];
        h += '<tr class="grp lv' + path.length + '" data-p="' + esc(JSON.stringify(p2)) + '">' + sumCells(g, '<span class="ind" style="padding-left:' + (path.length * 18) + 'px"></span><span class="tg">' +
          (open ? '&#9662;' : '&#9656;') + '</span><span class="gl">' + esc(LABEL[st.grps[path.length]] || '') + '</span> ' + esc(g.key === '' ? '(none)' : g.key) + ' <span class="mut">(' + g.n + ')</span>') + '</tr>';
        if (open) walk(p2);
      });
    }
    walk([]);
    $('bd').innerHTML = h || '<tr><td class="l mut" colspan="' + SHOW.length + '">No trade matches the filters.</td></tr>';
  }
  var LABEL = {book: 'Book', desk: 'Desk', family: 'Family', product: 'Product', cpty: 'Counterparty', ccy: 'Ccy', status: 'Status', trade_date: 'Trade date'};
  function toggle(path){
    var k = pkey(path); st.open[k] = !st.open[k];
    if (st.open[k] && !NODES[k]) fetchNode(path).then(drawGroups); else drawGroups();
  }
  function expandAll(){
    var my = ++seq;
    function down(path){
      var node = NODES[pkey(path)]; if (!node || !node.groups) return Promise.resolve();
      return Promise.all(node.groups.map(function(g){ var p2 = path.concat([g.key]); st.open[pkey(p2)] = 1;
        return (NODES[pkey(p2)] ? Promise.resolve() : fetchNode(p2)).then(function(){ return down(p2); }); }));
    }
    return down([]).then(function(){ if (my === seq) drawGroups(); });
  }
  function setGroups(){
    st.grps = ['grp', 'grp2', 'grp3'].map(function(id){ return $(id).value; }).filter(function(v, i, a){ return v && a.indexOf(v) === i; });
    $('grp2').disabled = !$('grp').value; $('grp3').disabled = !$('grp2').value || !$('grp').value;
    st.grp = st.grps.join(','); st.open = {};
  }

  // ---- trade screens
  var curTrade = null;
  function screen(id, startTab, startMode){
    api('/api/screen', {id:id, asof:st.asof}).then(function(s){
      curTrade = id;
      window.cmfTsAdd(id, s); window.cmfTradeScreen(id, startTab, startMode);
      if (history.replaceState) history.replaceState(null, '', '#' + encodeURIComponent(id));
    }).catch(function(e){ alert('Trade screen for ' + id + ': ' + e.message); });
  }
  window.hgOpenTrade = screen;
  window.hgBlotterReload = function(){ if (M) { api('/api/meta').then(function(m){ M = m; fams(); load(true); }); } };
  document.getElementById('tsdlg').addEventListener('close', function(){ if (location.hash && location.hash.indexOf('#group=') !== 0 && history.replaceState) history.replaceState(null, '', location.pathname); });

  // ---- changes and reset
  function changes(){
    return api('/api/changes').then(function(c){
      $('chgn').textContent = c.length;
      $('chbd').innerHTML = c.length ? c.map(function(r){
        var deal = r.table_name === 'trades' && r.status === 'active' && (r.field === 'notional' || r.field === 'rate');
        return '<tr><td>' + r.change_id + '</td><td>' + esc(String(r.ts).replace('T', ' ').slice(0, 16)) + '</td><td>' + esc(r.system) +
        '</td><td class="id">' + esc(r.trade_id) + '</td><td>' + esc(r.table_name + '.' + r.field) + '</td><td>' + esc(r.old_value) + '</td><td>' + esc(r.new_value) +
        '</td><td>' + esc(r.reason) + '</td><td>' + esc(r.author) + '</td><td>' + esc(r.status) + '</td><td>' +
        (deal ? '<button type="button" data-am="change" data-c="' + r.change_id + '" title="Amend this field again">Change</button><button type="button" data-am="revert" data-c="' + r.change_id + '" title="Put the value before this amendment back">Revert</button>' : '') +
        '</td></tr>'; }).join('') : '<tr><td colspan="11" class="mut">No amendment. The working copy equals the base.</td></tr>';
      CH = c;
    });
  }
  // amend a deal: the form of the Changes window (also opened by the Amend button of a trade screen)
  var CH = [];
  function amNote(t, bad){ var n = $('am_cur'); n.textContent = t; n.className = 'chn' + (bad ? ' bad' : ''); }
  function amCur(){
    var id = $('am_trade').value.trim(), f = $('am_field').value;
    if (!id) return amNote('Enter a trade id. A change of notional or rate revalues the day; made after the flash sign-off, it shows as a flash to GL difference until the flash is restated.');
    api('/api/record', {table: 'trades', key: id}).then(function(r){
      var t = r[0]; if (!t) return amNote('Trade ' + id + ' not found.', true);
      amNote(id + ': ' + t.product + ', ' + t.cpty_name + ', book ' + t.book + '. Current ' + (f === 'notional' ? 'notional ' + Number(t.notional).toLocaleString('en-US') + ' ' + (t.ccy || '') : 'rate or price ' + t.rate) + '.');
    }).catch(function(e){ amNote(e.message, true); });
  }
  function amOpen(id, field, value, reason){
    $('am_system').innerHTML = (M ? M.systems : ['Front office booking']).map(function(x){ return '<option>' + esc(x) + '</option>'; }).join('');
    if (id != null) { $('am_trade').value = id; $('am_field').value = field || 'notional'; $('am_value').value = value == null ? '' : value; $('am_reason').value = reason || ''; }
    amCur();
    return changes().then(function(){ if (!$('chdlg').open) $('chdlg').showModal(); if (id != null) $(value == null ? 'am_value' : 'am_reason').focus(); });
  }
  $('am_trade').addEventListener('change', amCur);
  $('am_field').addEventListener('change', amCur);
  $('am_go').addEventListener('click', function(){
    var id = $('am_trade').value.trim(), b = {table: 'trades', key: id, field: $('am_field').value, value: $('am_value').value.replace(/,/g, '').trim(), system: $('am_system').value,
                                             author: $('am_author').value.trim(), reason: $('am_reason').value.trim()};
    if (!id || !b.value || isNaN(+b.value)) return amNote('Give a trade id and a numeric new value.', true);
    if (!b.author || !b.reason) return amNote('An amendment needs the name of the person making it and a reason.', true);
    api('/api/amend', null, b).then(function(r){
      $('am_value').value = ''; $('am_reason').value = '';
      amNote('Amended ' + id + ' ' + b.field + ': ' + r.old + ' to ' + r['new'] + '. The day is being revalued.');
      changes(); load(true);
      if ($('tsdlg').open && curTrade === id) setTimeout(function(){ screen(id); }, 2500);
    }).catch(function(e){ amNote(e.message, true); });
  });
  $('chg').addEventListener('click', function(){ amOpen(); });
  document.querySelector('#chdlg .chx').addEventListener('click', function(){ $('chdlg').close(); });
  document.querySelector('#tsdlg .ta').addEventListener('click', function(){ if (curTrade) amOpen(curTrade, 'notional', null, ''); });
  $('chbd').addEventListener('click', function(e){
    var bt = e.target.closest('button[data-am]');
    if (bt) {
      var c = CH.filter(function(x){ return String(x.change_id) === bt.dataset.c; })[0]; if (!c) return;
      if (bt.dataset.am === 'revert') amOpen(c.key_value, c.field, c.old_value, 'Revert of amendment ' + c.change_id + ': ');
      else amOpen(c.key_value, c.field, null, '');
      return;
    }
    var td = e.target.closest('td.id'); if (td && td.textContent) { $('chdlg').close(); screen(td.textContent); }
  });
  $('rst').addEventListener('click', function(){
    if (!confirm('Reload the base into the working copy? Amendments are archived and removed.')) return;
    api('/api/reset', null, {}).then(function(){ changes(); load(true); });
  });

  // ---- controls
  function opts(id, list){ $(id).innerHTML = '<option value="">All</option>' + list.map(function(v){ return '<option>' + esc(v) + '</option>'; }).join(''); }
  function fams(){
    var n = {All: M.total}; M.families.forEach(function(f){ n[f.family] = f.n; });
    document.querySelector('.fam').innerHTML = ['All'].concat(M.families.map(function(f){ return f.family; })).map(function(f){
      return '<button role="tab" data-f="' + f + '" aria-pressed="' + (st.fam === f) + '">' + f + '<span class="n">' + (n[f] || 0) + '</span></button>'; }).join('');
  }
  var tmr = null;
  function later(){ clearTimeout(tmr); tmr = setTimeout(function(){ load(true); }, 200); }
  document.querySelector('.fam').addEventListener('click', function(e){ var b = e.target.closest('button'); if (!b) return; st.fam = b.dataset.f; fams(); load(true); });
  $('q').addEventListener('input', later);
  ['fbook','fcp','fccy','fst','fchg'].forEach(function(id){ $(id).addEventListener('change', function(){ load(true); }); });
  $('asof').addEventListener('change', function(){ st.asof = this.value; load(true); });
  ['grp', 'grp2', 'grp3'].forEach(function(id){ $(id).addEventListener('change', function(){ setGroups(); load(true); }); });
  $('exp').addEventListener('click', function(){ if (st.grp) expandAll(); });
  $('col').addEventListener('click', function(){ st.open = {}; load(true); });
  $('clr').addEventListener('click', function(){ ['q','fbook','fcp','fccy','fst'].forEach(function(id){ $(id).value = ''; }); $('fchg').checked = false; st.fam = 'All'; fams(); load(true); });
  $('hd').addEventListener('click', function(e){ var th = e.target.closest('th'); if (!th) return; var k = th.dataset.k;
    if (st.sort === k) st.dir = st.dir === 'asc' ? 'desc' : 'asc'; else { st.sort = k; st.dir = 'asc'; } load(true); });
  $('bd').addEventListener('click', function(e){
    var g = e.target.closest('tr.grp'); if (g) { toggle(JSON.parse(g.dataset.p)); return; }
    var m = e.target.closest('tr.more'); if (m) { fetchNode(JSON.parse(m.dataset.p), true).then(drawGroups); return; }
    var r = e.target.closest('tr.row'); if (r) screen(r.dataset.t);
  });
  $('bd').addEventListener('keydown', function(e){ var r = e.target.closest('tr.row'); if (r && e.key === 'Enter') screen(r.dataset.t); });
  function theme(t){ document.documentElement.setAttribute('data-ts-theme', t); try { localStorage.setItem('cmfTsTheme', t); } catch (x) {} }
  try { if (localStorage.getItem('cmfTsTheme') === 'light') theme('light'); } catch (x) {}
  $('theme').addEventListener('click', function(){ theme(document.documentElement.getAttribute('data-ts-theme') === 'light' ? 'dark' : 'light'); });

  window.addEventListener('hashchange', function(){
    var h = decodeURIComponent(location.hash.slice(1));
    if (h && h.indexOf('=') < 0 && M && !document.getElementById('tsdlg').open) screen(h);
  });

  // ---- start
  api('/api/meta').then(function(m){
    M = m; st.asof = m.dates[m.dates.length - 1];
    $('asof').innerHTML = m.dates.slice().reverse().map(function(d){ return '<option' + (d === st.asof ? ' selected' : '') + '>' + d + '</option>'; }).join('');
    opts('fbook', m.lists.book); opts('fcp', m.lists.cpty); opts('fccy', m.lists.ccy); opts('fst', m.statuses);
    fams();
    var h = decodeURIComponent(location.hash.slice(1));
    if (h.indexOf('group=') === 0) { var gs = h.slice(6).split(','); ['grp', 'grp2', 'grp3'].forEach(function(id, i){ $(id).value = gs[i] || ''; }); setGroups(); }
    changes();
    return load(true).then(function(){
      if (st.grp) return expandAll();
      if (h && h.indexOf('=') < 0) screen(h);
    });
  }).catch(fail);
})();
