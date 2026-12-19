/* Atlas trade-screen renderer (atlas.naurois.net), with a cmfTsAdd hook so screens load on demand. */

(function(){
  var el = document.getElementById('tsdata'), dlg = document.getElementById('tsdlg');
  if (!dlg || !dlg.showModal) return;
  var D = el ? JSON.parse(el.textContent) : {}, cur = null, ti = 0, vi = 0, tab = 'flows', flowMode = 'all', flowLeg = 0, flowPast = false, addFlowOpen = false, acctMode = 'flat';
  var TABS = [['flows','Cash flows'],['life','Lifecycle'],['parties','Parties'],['settle','Settlement'],['risk','Risk and margin'],['report','Reporting'],['docs','Documents'],['acct','Accounting']];
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function pick(v){ return Array.isArray(v) ? v[vi] : v; }
  function tagged(v, t, why){ return '<span' + (why ? ' data-why title="' + esc(why) + '"' : '') + '>' + esc(pick(v)) + '</span>' + (t ? '<span class="tg">' + t + '</span>' : ''); }
  function row(r){ var v = String(pick(r[1])); return '<div class="r' + (v.length <= 36 ? ' nw' : '') + '"><span>' + esc(pick(r[0])) + '</span><span>' + tagged(r[1], r[2], r[3]) + '</span></div>'; }
  function sgn(d){ if (!d || d === '*') return 0; var s = d === '+' ? 1 : -1; return vi ? -s : s; }
  function amt(v, d){ var s = sgn(d); if (!s || !/[0-9]/.test(v)) return esc(v); return '<span class="' + (s > 0 ? 'pos' : 'neg') + '">' + (s < 0 ? '&minus;' : '') + esc(v) + '</span>'; }
  function table(cols, rows, opt){
    opt = opt || {};
    var h = (opt.count ? '<div class="cnt">' + rows.length + (rows.length === 1 ? ' line' : ' lines') + (rows.length > 15 ? ', 15 shown, scroll for the rest' : '') + '</div>' : '') + '<div class="tw' + (opt.fl ? ' fl' : '') + '"><table><thead><tr>' + cols.map(function(c, i){ return '<th' + ((opt.left || [0]).indexOf(i) >= 0 ? ' class="l"' : '') + '>' + esc(pick(c)) + '</th>'; }).join('') + '</tr></thead><tbody>';
    rows.forEach(function(r, j){
      var rc = opt.rowCls ? opt.rowCls(j) : '';
      h += '<tr' + (rc ? ' class="' + rc + '"' : '') + '>' + r.map(function(c, i){
        var cls = (opt.left || [0]).indexOf(i) >= 0 ? ' class="l"' : '';
        if (opt.cell) { var x = opt.cell(c, i, j); if (x != null) return '<td' + cls + '>' + x + '</td>'; }
        return '<td' + cls + '>' + esc(pick(c)) + '</td>';
      }).join('') + '</tr>';
    });
    return h + '</tbody></table></div>';
  }
  function empty(){ return '<div class="note">Not applicable to this trade.</div>'; }
  function pane(){
    var t = cur.trades[ti], p = dlg.querySelector('.pane'), h = '';
    if (tab === 'flows') {
      var f = t.flows;
      if (!f) h = empty();
      else {
        var flip = f.flip, mode = flowMode;
        if (!flip || !flip.modes.some(function(m){ return m[0] === mode; })) mode = 'all';
        h += '<div class="flp" role="group" aria-label="Cash flow arrangement">';
        if (window.HG && cur.pid) {
          h += '<button type="button" class="fp" data-af="toggle" aria-pressed="' + (addFlowOpen ? 'true' : 'false') + '">+ Add cash flow</button><span class="fsp"></span>';
        }
        if (flip) {
          h += '<span class="vl">Show</span>' +
            flip.modes.map(function(m){ return '<button type="button" class="fm" data-fm="' + m[0] + '" aria-pressed="' + (m[0] === mode) + '">' + esc(m[1]) + '</button>'; }).join('') +
            '<span class="fsep"></span>' +
            '<button type="button" class="fp" data-fp="1" aria-pressed="' + (flowPast ? 'true' : 'false') + '"' + (flip.has_past ? '' : ' title="No past cash flows before this close"') + '>Consolidate past</button>';
        }
        h += '</div>';
        if (addFlowOpen && window.HG && cur.pid) {
          h += '<div class="afform">' +
            '<label>Type <select id="af_kind"><option value="premium">Swap premium</option><option value="upfront">Upfront fee</option><option value="fee">Fee</option></select></label>' +
            '<label>Pay date <input id="af_date" type="date" value="2026-12-15"></label>' +
            '<label>Ccy <select id="af_ccy"><option>USD</option><option>EUR</option><option>GBP</option><option>CAD</option></select></label>' +
            '<label>Amount (+ recv / - pay) <input id="af_amt" type="number" step="0.01" placeholder="e.g. -250000"></label>' +
            '<button type="button" class="fp" data-af="save">Add</button>' +
            '<button type="button" class="fp" data-af="cancel">Cancel</button>' +
            '</div>';
        }
        function flowTable(tbl){
          var lf = tbl.left || (tbl.dirs ? tbl.dirs.map(function(d, i){ return (!d && i > 0 && !tbl.legs) ? i : -1; }).filter(function(i){ return i >= 0; }) : []);
          return table(tbl.cols, tbl.rows, {fl: 1, count: 1, left: lf, cell: function(c, i, j){
            var d = tbl.signs ? (tbl.signs[j] || [])[i] : (tbl.dirs[i] === '*' ? (tbl.rdirs || [])[j] : tbl.dirs[i]);
            return d ? amt(c, d) : null;
          }});
        }
        if (flip) {
          var views = flowPast ? flip.past : flip.full;
          if (mode === 'leg') {
            var legs = views.leg || [];
            if (flowLeg >= legs.length) flowLeg = 0;
            h += '<div class="fltabs" role="tablist" aria-label="Swap legs">' +
              legs.map(function(g, i){ return '<button type="button" class="fltab" role="tab" data-fl="' + i + '" aria-selected="' + (i === flowLeg ? 'true' : 'false') + '">' + esc(g.h) + '</button>'; }).join('') +
              '</div>';
            if (legs[flowLeg]) h += flowTable(legs[flowLeg]);
          } else {
            h += flowTable(views[mode] || f);
          }
        } else {
          h += flowTable(f);
        }
        var extra = (flip && flip.notes && flip.notes[mode]) ? ' ' + flip.notes[mode] : '';
        if (flip && flowPast) extra += flip.has_past ? ' Past cash flows are consolidated into a single Past line per currency.' : ' No past cash flows before this close.';
        h += '<div class="note">Green: received, red: paid, from the ' + esc(t.persp[vi]) + ' side.' + esc(extra) + (t.flownote ? ' ' + esc(t.flownote) : '') + '</div>';
      }
    } else if (tab === 'life') {
      h = cur.life.length ? table(['When','Step','Event','From → to','Messages'], cur.life.map(function(e){ return [e[0], e[1], e[2], e[3], e[4]]; }), {left: [0,2,3,4], rowCls: function(j){ return cur.life[j] && cur.life[j][5] ? 'sup' : ''; }, cell: function(c, i){
        if (i !== 4) return null;
        return c.map(function(k){ return '<button class="ml" data-k="' + esc(k) + '">' + esc(k.split('|')[1]) + '</button>'; }).join('');
      }}) : empty();
    } else if (tab === 'parties') {
      h = table(['Role','Name','LEI','BIC'], cur.parties, {left: [0,1]});
    } else if (tab === 'settle') {
      var P = cur.pay || [], X = t.settle || [];
      h = '';
      if (P.length) h += table(['Payment','From → to','Rail and message','Amount','Value date','UETR, IMAD',''], P.map(function(r){ return [r[0], r[5], r[1], [r[2], r[6]], r[3], r[4], r[7]]; }), {left: [0,1,2,5], cell: function(c, i){
        if (i === 3) { var d = (c[1] || [])[vi]; return d ? '<span class="' + (d === '+' ? 'pos' : 'neg') + '">' + (d === '-' ? '&minus;' : '') + esc(c[0]) + '</span>' : esc(c[0]); }
        if (i === 5) return '<span style="font-size:11px;white-space:normal;overflow-wrap:anywhere">' + esc(c) + '</span>';
        if (i === 6) return c ? '<button class="ml" data-k="' + esc(c) + '">Open</button>' : '';
        return null; }});
      if (X.length) h += (P.length ? '<div class="sec" style="margin-top:10px">Next settlements and other legs</div>' : '') + table(['Leg','Rail','Amount','Date','Reference'], X, {left: [0,1,4]});
      if (!h) h = empty();
    } else if (tab === 'risk') {
      h = (t.risk && t.risk.length) ? '<div style="max-width:640px">' + t.risk.map(row).join('') + '</div>' : empty();
    } else if (tab === 'report') {
      h = (t.report && t.report.length) ? table(['Where','What','When','Identifier'], t.report, {left: [0,1,3]}) : empty();
    } else if (tab === 'docs') {
      h = (t.docs && t.docs.length) ? table(['Document','Detail','Sample'], t.docs.map(function(d){ return [d[0], d[1], d[2] || '']; }), {left: [0,1,2], cell: function(c, i){
        if (i !== 2) return null; return c ? '<button class="ml" data-k="' + esc(c) + '">Open</button>' : '';
      }}) : empty();
    } else if (tab === 'acct') {
      var po = t.postings;
      if (!po || !po.count) h = '<div class="note">No ledger postings recorded for this trade as of this close.</div>';
      else {
        function money(v){ return Number(v || 0).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
        h += '<div class="flp" role="group" aria-label="Accounting view">' +
          '<span class="vl" style="margin-right:auto">' + po.count + ' postings &middot; Total Dr USD ' + money(po.total_dr) + ' &middot; Total Cr USD ' + money(po.total_cr) + '</span>' +
          '<span class="vl">Show</span>' +
          '<button type="button" class="fm" data-am="flat" aria-pressed="' + (acctMode === 'flat') + '">Flat list</button>' +
          '<button type="button" class="fm" data-am="tacc" aria-pressed="' + (acctMode === 'tacc') + '">T-Accounts</button>' +
          '</div>';
        if (acctMode === 'tacc') {
          h += '<div class="ts-tgrid">' + po.taccounts.map(function(a){
            var drRows = a.debits.map(function(l){
              return '<div class="ts-tline"><span class="ts-tmeta" title="' + esc(l.posting_id + ' — ' + l.description) + '">' + esc(l.date + ' ' + l.ccy) + '</span><span class="ts-tamt">' + money(l.amount_usd) + '</span></div>';
            }).join('') || '<div class="ts-tline ts-tmut">&mdash;</div>';
            var crRows = a.credits.map(function(l){
              return '<div class="ts-tline"><span class="ts-tmeta" title="' + esc(l.posting_id + ' — ' + l.description) + '">' + esc(l.date + ' ' + l.ccy) + '</span><span class="ts-tamt">' + money(l.amount_usd) + '</span></div>';
            }).join('') || '<div class="ts-tline ts-tmut">&mdash;</div>';
            var netStr = a.bal_side === 'Flat' ? '0.00' : 'USD ' + money(Math.abs(a.net_usd)) + ' ' + a.bal_side;
            return '<div class="ts-tcard">' +
              '<div class="ts-thead"><span class="ts-tacc">' + esc(a.account) + '</span> <span class="ts-tname">' + esc(a.account_name) + '</span></div>' +
              '<div class="ts-tcols"><div class="ts-tside ts-tdr"><div class="ts-tsh">Dr (Debit)</div>' + drRows + '</div>' +
              '<div class="ts-tside ts-tcr"><div class="ts-tsh">Cr (Credit)</div>' + crRows + '</div></div>' +
              '<div class="ts-tfoot"><span>Dr ' + money(a.total_dr) + '</span><span class="' + (a.bal_side === 'Dr' ? 'pos' : a.bal_side === 'Cr' ? 'neg' : '') + '">Bal: ' + netStr + '</span><span>Cr ' + money(a.total_cr) + '</span></div>' +
              '</div>';
          }).join('') + '</div>';
        } else {
          h += table(['Date','Posting ID','Account','Ccy','Dr/Cr','Amount ccy','Amount USD','Description'], po.flat, {fl: 1, count: 1, left: [0,1,2,3,4,7], cell: function(c, i){
            if (i === 4) return '<span class="' + (c === 'Dr' ? 'pos' : 'neg') + '">' + esc(c) + '</span>';
            return null;
          }});
        }
        h += '<div class="note">Sub-ledger postings for this trade up to the observation close. Hover any T-account line for posting ID and description.</div>';
      }
    }
    p.innerHTML = h;
    dlg.querySelectorAll('.fk button').forEach(function(b){ b.setAttribute('aria-selected', b.dataset.t === tab ? 'true' : 'false'); });
  }
  function render(){
    var t = cur.trades[ti];
    dlg.querySelector('.tk').textContent = t.tpl;
    dlg.querySelector('.tt').textContent = t.name;
    var trs = dlg.querySelector('.trs');
    trs.hidden = cur.trades.length < 2;
    trs.innerHTML = cur.trades.map(function(x, i){ return '<button class="tr" data-i="' + i + '" aria-pressed="' + (i === ti) + '">' + esc(x.sub || x.name) + '</button>'; }).join('');
    var side = pick(t.side), neg = /^(pay|sell|lend|deliver|short|write|sold|paid|issue)/i.test(side);
    dlg.querySelector('.hs').innerHTML = (t.status ? '<span class="st">' + esc(t.status) + '</span>' : '') +
      '<span><span class="lb">' + esc(t.persp[vi]) + ' </span><span class="' + (neg ? 'neg' : 'pos') + '">' + esc(side) + '</span></span>' +
      (t.head || []).map(function(h){ return '<span><span class="lb">' + esc(pick(h[0])) + ' </span>' + esc(pick(h[1])) + '</span>'; }).join('') +
      '<span class="vw" role="group" aria-label="View as"><span class="vl">View as</span><button class="v" data-v="0" aria-pressed="' + (vi === 0) + '">' + esc(t.persp[0]) + '</button><button class="v" data-v="1" aria-pressed="' + (vi === 1) + '">' + esc(t.persp[1]) + '</button></span>';
    var g = t.blocks.map(function(b){ return '<div class="col"><div class="sec">' + esc(pick(b.h)) + '</div>' + b.rows.map(row).join('') + '</div>'; }).join('');
    if ((t.ids || []).length) g += '<div class="col"><div class="sec">Identifiers</div>' + (t.ids || []).map(function(r){ var v = String(pick(r[1])); return (v.length + String(r[0]).length > 30) ? '<div class="r rs"><span>' + esc(r[0]) + '</span><span>' + esc(v) + '</span></div>' : '<div class="r nw"><span>' + esc(r[0]) + '</span><span>' + esc(v) + '</span></div>'; }).join('') + '</div>';
    dlg.querySelector('.gr').innerHTML = g;
    dlg.querySelector('.fk').innerHTML = TABS.map(function(x, i){ return '<button role="tab" data-t="' + x[0] + '">' + (i + 1) + ' ' + x[1] + '</button>'; }).join('');
    pane();
  }
  var TH = 'dark';
  try { if (localStorage.getItem('cmfTsTheme') === 'light') TH = 'light'; } catch (x) {}
  function theme(t, save){
    TH = t; dlg.setAttribute('data-theme', t); document.documentElement.setAttribute('data-ts-theme', t);
    var b = dlg.querySelector('.th'); b.textContent = t === 'dark' ? '\u2600' : '\u263E';
    b.setAttribute('aria-label', t === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
    if (save) { try { localStorage.setItem('cmfTsTheme', t); } catch (x) {} }
  }
  function legend(on){ var l = dlg.querySelector('.lg'); l.hidden = !on; dlg.querySelector('.ti').setAttribute('aria-expanded', on ? 'true' : 'false'); }
  function open(pid, startTab, startMode){
    cur = D[pid]; cur.pid = pid; ti = 0; tab = startTab || 'flows'; flowMode = 'all'; flowLeg = 0; flowPast = false; addFlowOpen = false; acctMode = startMode || 'flat';
    var dt = document.documentElement.getAttribute('data-ts-theme'); if (dt === 'light' || dt === 'dark') TH = dt;
    vi = cur.trades[0].view === 'client' ? 1 : 0;
    theme(TH); legend(false); render(); dlg.showModal(); dlg.querySelector('.tsb').scrollTop = 0;
  }
  dlg.addEventListener('click', function(e){
    var b = e.target.closest('button');
    if (e.target === dlg) { dlg.close(); return; }
    if (!b) { legend(false); return; }
    if (b.classList.contains('ti')) { legend(dlg.querySelector('.lg').hidden); return; }
    legend(false);
    if (b.classList.contains('th')) { theme(TH === 'dark' ? 'light' : 'dark', true); return; }
    if (b.classList.contains('tx')) dlg.close();
    else if (b.classList.contains('v')) { vi = +b.dataset.v; render(); }
    else if (b.classList.contains('tr')) { ti = +b.dataset.i; vi = cur.trades[ti].view === 'client' ? 1 : 0; render(); }
    else if (b.dataset.fm) { flowMode = b.dataset.fm; pane(); }
    else if (b.dataset.am) { acctMode = b.dataset.am; pane(); }
    else if (b.dataset.fp) { flowPast = !flowPast; pane(); }
    else if (b.dataset.fl != null) { flowLeg = +b.dataset.fl; pane(); }
    else if (b.dataset.af === 'toggle') { addFlowOpen = !addFlowOpen; pane(); }
    else if (b.dataset.af === 'cancel') { addFlowOpen = false; pane(); }
    else if (b.dataset.af === 'save') {
      var kind = (dlg.querySelector('#af_kind') || {}).value || 'premium';
      var pay_date = (dlg.querySelector('#af_date') || {}).value || '2026-12-15';
      var ccy = (dlg.querySelector('#af_ccy') || {}).value || 'USD';
      var amount = (dlg.querySelector('#af_amt') || {}).value;
      if (!amount || isNaN(+amount) || +amount === 0) { if (window.HG) HG.toast('Enter a non-zero amount', 'bad'); return; }
      b.disabled = true;
      HG.post('/api/flows/add', {trade_id: cur.pid, kind: kind, pay_date: pay_date, ccy: ccy, amount: +amount}).then(function(){
        addFlowOpen = false;
        var asof = (cur._meta && cur._meta.asof) || '2026-12-15';
        return HG.api('/api/screen', {id: cur.pid, asof: asof}).then(function(s){
          D[cur.pid] = s; cur = s; cur.pid = s._meta.trade_id; render();
          if (window.HG) HG.toast('Additional cash flow added', 'ok');
        });
      }).catch(function(err){ b.disabled = false; if (window.HG) HG.toast(err.message, 'bad'); });
    }
    else if (b.dataset.t) { tab = b.dataset.t; pane(); }
    else if (b.classList.contains('ml') && window.cmfMsgOpen) window.cmfMsgOpen(cur.pid, b.dataset.k);
  });
  dlg.addEventListener('keydown', function(e){
    if (e.target.tagName === 'INPUT') return;
    var n = parseInt(e.key, 10);
    if (n >= 1 && n <= TABS.length) { tab = TABS[n - 1][0]; pane(); }
  });
  Object.keys(D).forEach(function(pid){
    var sec = document.getElementById(pid); if (!sec) return;
    var h = sec.querySelector('.ptitle'); if (!h) return;
    var b = document.createElement('button');
    b.className = 'tsbtn'; b.type = 'button'; b.textContent = 'Trade screen';
    b.addEventListener('click', function(){ open(pid); });
    h.insertAdjacentElement('afterend', b);
  });
  window.cmfTradeScreen = open;
  window.cmfTsAdd = function(pid, obj){ D[pid] = obj; };
  window.cmfTsClose = function(){ if (dlg.open) dlg.close(); };
})();
