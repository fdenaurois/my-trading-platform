/* Messages: the viewer (one message rendered, its fields, statement entries, related messages) and the list of all
   messages. Opened from the Messages button, from the lifecycle and settlement tabs of a trade screen (cmfMsgOpen),
   and by deep link #msg=M000001. */
(function(){
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function num(v){ return v == null ? '' : Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
  function get(u){ return fetch(u).then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); }); }
  function dt(s){ return s ? String(s).replace('T', ' ').slice(0, 16) : ''; }
  var cur = null, tab = 'text';

  function table(cols, rows, cls){
    return '<div class="mtw"><table class="' + (cls || '') + '"><thead><tr>' + cols.map(function(c){ return '<th class="' + (c[2] || 'l') + '">' + esc(c[1]) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + rows.map(function(r){ return '<tr' + (r._id ? ' data-m="' + esc(r._id) + '" class="lk"' : '') + '>' + cols.map(function(c){
        var v = typeof c[0] === 'function' ? c[0](r) : r[c[0]]; return '<td class="' + (c[2] || 'l') + '">' + v + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table></div>';
  }
  function pane(){
    var d = cur, h = '';
    if (tab === 'text') h = '<pre class="mtx">' + esc(d.text) + '</pre>';
    else if (tab === 'fields') h = table([[function(r){ return esc(r[0]); }, 'Field'], [function(r){ return '<b>' + esc(r[1]) + '</b>'; }, 'Value'], [function(r){ return esc(r[2]); }, 'Meaning']], d.fields);
    else if (tab === 'entries') h = (d.balances ? '<div class="mbal">Opening <b>' + esc(d.msg.ccy) + ' ' + num(d.balances.opening) + '</b> &nbsp; Closing <b>' + esc(d.msg.ccy) + ' ' + num(d.balances.closing) + '</b></div>' : '') +
      table([[function(r){ return esc(r.entry_no); }, '#'], [function(r){ return esc(r.value_date); }, 'Value date'],
             [function(r){ return '<span class="' + (r.cdt_dbt === 'CRDT' ? 'pos' : 'neg') + '">' + (r.cdt_dbt === 'CRDT' ? '' : '&minus;') + num(r.amount) + '</span>'; }, 'Amount', 'r'],
             [function(r){ return esc(r.cdt_dbt); }, 'C/D'], [function(r){ return esc(r.end_to_end_id); }, 'EndToEndId'], [function(r){ return esc(r.acct_svcr_ref); }, 'Servicer ref'],
             [function(r){ return esc(r.counterparty_agent); }, 'Agent'], [function(r){ return esc(r.bank_tx_code); }, 'Code'], [function(r){ return esc(r.info); }, 'Details'],
             [function(r){ return esc(r.entry_id); }, 'Entry ID']], d.entries || []);
    else if (tab === 'related') h = d.related.length ? table([[function(r){ return esc(dt(r.sent_at)); }, 'When'], [function(r){ return '<b>' + esc(r.msg_type) + '</b>'; }, 'Type'],
             [function(r){ return esc(r.direction); }, 'Dir'], [function(r){ return esc(r.step); }, 'Step'], [function(r){ return esc(r.reference); }, 'Reference'],
             [function(r){ return esc(r.msg_id); }, 'Message ID']], d.related.map(function(r){ r._id = r.msg_id; return r; })) : '<div class="mnote">No related message.</div>';
    $('mpane').innerHTML = h;
    document.querySelectorAll('#msgdlg .mtabs button').forEach(function(b){ b.setAttribute('aria-selected', b.dataset.t === tab ? 'true' : 'false'); });
  }
  function show(d){
    cur = d; var m = d.msg;
    $('mtk').textContent = m.msg_type;
    $('mtt').textContent = (m.step || m.event) + ', ' + m.sender + ' → ' + m.receiver;
    var head = [['', '<span class="st">' + esc(m.status) + '</span>'], ['Direction', m.direction === 'in' ? 'Received' : 'Sent'], ['When', dt(m.sent_at)],
                ['Reference', m.reference], ['Related', m.related_ref], ['Trade', m.trade_id ? '<a href="#" class="mtr" data-t="' + esc(m.trade_id) + '">' + esc(m.trade_id) + '</a>' : ''],
                ['Value date', m.value_date], ['Amount', m.amount != null ? esc(m.ccy) + ' ' + num(m.amount) : ''], ['Message ID', m.msg_id]];
    $('mhs').innerHTML = head.filter(function(h){ return h[1]; }).map(function(h){ return '<span>' + (h[0] ? '<span class="lb">' + h[0] + ' </span>' : '') + (h[0] === 'Trade' || h[0] === '' ? h[1] : esc(h[1])) + '</span>'; }).join('');
    $('mchg').innerHTML = d.changes.length ? '<b>Amended in the working copy:</b> ' + d.changes.map(function(c){ return esc(c.table_name + '.' + c.field + ' ' + c.old_value + ' → ' + c.new_value + ' (' + c.system + ')'); }).join('; ') : '';
    $('mchg').hidden = !d.changes.length;
    var tabs = [['text', 'Message'], ['fields', 'Fields']].concat(d.entries ? [['entries', 'Entries (' + d.entries.length + ')']] : []).concat([['related', 'Related (' + d.related.length + ')']]);
    if (!tabs.some(function(t){ return t[0] === tab; })) tab = 'text';
    $('mtabs').innerHTML = tabs.map(function(t, i){ return '<button type="button" data-t="' + t[0] + '">' + (i + 1) + ' ' + t[1] + '</button>'; }).join('');
    pane();
    if (!$('msgdlg').open) $('msgdlg').showModal();
  }
  function open(id){ get('/api/message?id=' + encodeURIComponent(id)).then(show).catch(function(e){ alert('Message ' + id + ': ' + e.message); }); }
  window.hgMsgOpen = open;
  window.cmfMsgOpen = function(pid, key){
    var k = String(key).split('|');
    if (k[0] === 'TF') { window.open('/api/tradefile?id=' + encodeURIComponent(k[1]), '_blank'); return; }   // the trade file, version 2
    open(k[0]);
  };

  $('msgdlg').addEventListener('click', function(e){
    if (e.target === $('msgdlg')) { $('msgdlg').close(); return; }
    var b = e.target.closest('button');
    if (b && b.classList.contains('mx')) { $('msgdlg').close(); return; }
    if (b && b.dataset.t) { tab = b.dataset.t; pane(); return; }
    var tr = e.target.closest('tr.lk'); if (tr) { open(tr.dataset.m); return; }
    var a = e.target.closest('a.mtr'); if (a) { e.preventDefault(); $('msgdlg').close(); if ($('mlist').open) $('mlist').close(); if (window.hgOpenTrade) window.hgOpenTrade(a.dataset.t); }
  });
  $('msgdlg').addEventListener('keydown', function(e){ var n = parseInt(e.key, 10); var bs = document.querySelectorAll('#mtabs button'); if (n >= 1 && n <= bs.length) bs[n - 1].click(); });
  $('mcopy').addEventListener('click', function(){ if (cur && navigator.clipboard) navigator.clipboard.writeText(cur.text); });

  // ---- list of messages
  function load(){
    var p = new URLSearchParams();
    ['event', 'direction', 'ccy'].forEach(function(k){ var v = $('ml_' + k).value; if (v) p.set(k, v); });
    var q = $('ml_q').value.trim(); if (q) p.set('q', q);
    var d = $('ml_date').value; if (d) p.set('date', d);
    get('/api/messages?' + p.toString()).then(function(rows){
      $('ml_cnt').textContent = rows.length + (rows.length === 1 ? ' message' : ' messages');
      $('ml_body').innerHTML = table([[function(r){ return esc(dt(r.sent_at)); }, 'When'], [function(r){ return '<b>' + esc(r.msg_type) + '</b>'; }, 'Type'],
        [function(r){ return esc(r.direction); }, 'Dir'], [function(r){ return esc(r.event); }, 'Event'], [function(r){ return esc(r.step); }, 'Step'],
        [function(r){ return esc(r.sender); }, 'From'], [function(r){ return esc(r.receiver); }, 'To'], [function(r){ return '<span class="id">' + esc(r.trade_id || '') + '</span>'; }, 'Trade'],
        [function(r){ return esc(r.reference); }, 'Reference'], [function(r){ return esc(r.value_date || ''); }, 'Value date'], [function(r){ return esc(r.ccy || ''); }, 'Ccy'],
        [function(r){ return num(r.amount); }, 'Amount', 'r'], [function(r){ return esc(r.status); }, 'Status']], rows.map(function(r){ r._id = r.msg_id; return r; }));
    }).catch(function(e){ $('ml_body').innerHTML = '<div class="mnote">Service error: ' + esc(e.message) + '</div>'; });
  }
  $('msgs').addEventListener('click', function(){ load(); $('mlist').showModal(); });
  ['ml_event', 'ml_direction', 'ml_ccy', 'ml_date'].forEach(function(id){ $(id).addEventListener('change', load); });
  var tmr; $('ml_q').addEventListener('input', function(){ clearTimeout(tmr); tmr = setTimeout(load, 200); });
  $('mlist').addEventListener('click', function(e){
    if (e.target === $('mlist') || e.target.closest('button.mx')) { $('mlist').close(); return; }
    var tr = e.target.closest('tr.lk'); if (tr) open(tr.dataset.m);
  });
  window.addEventListener('load', function(){ var h = decodeURIComponent(location.hash.slice(1)); if (h.indexOf('msg=') === 0) open(h.slice(4)); });
})();
