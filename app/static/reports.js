/* Reports: the list of daily outputs and the report viewer (table, totals, notes, CSV download). */
(function(){
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function get(u){ return fetch(u).then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); }); }
  function fmt(v, k){
    if (v == null || v === '') return '';
    if (typeof v !== 'number') return esc(v);
    var d = k === 'n6' ? 6 : 2, s = Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: k === 'n6' ? 0 : 2, maximumFractionDigits: d});
    return v < 0 ? '<span class="neg">(' + s + ')</span>' : s;
  }
  var cur = null;
  function show(d){
    cur = d; var r = d.report;
    $('rtt').textContent = r.title;
    $('rhs').innerHTML = [['Date', r.date], ['System', r.system], ['Format', r.format], ['Report ID', r.report_id], ['Lines', d.rows.length]]
      .map(function(h){ return '<span><span class="lb">' + h[0] + ' </span>' + esc(h[1]) + '</span>'; }).join('');
    var cols = d.columns;
    function row(x, cls){ return '<tr class="' + (cls || '') + '">' + cols.map(function(c){
      var v = x[c.key], st = c.key === 'status' ? (/Break|Exception/.test(v) ? ' brk' : (v ? ' ok' : '')) : '';
      return '<td class="' + (c.num ? 'r' : 'l') + st + '">' + fmt(v, c.num) + '</td>'; }).join('') + '</tr>'; }
    $('rpane').innerHTML = '<div class="mtw"><table><thead><tr>' + cols.map(function(c){ return '<th class="' + (c.num ? 'r' : 'l') + '">' + esc(c.label) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + d.rows.map(function(x){ return row(x); }).join('') + (d.total ? row(d.total, 'tot') : '') + '</tbody></table></div>' +
      d.notes.map(function(n){ return '<div class="rnote">' + esc(n) + '</div>'; }).join('');
    if (!$('rptdlg').open) $('rptdlg').showModal();
  }
  function open(id){ get('/api/report?id=' + encodeURIComponent(id)).then(show).catch(function(e){ alert('Report ' + id + ': ' + e.message); }); }
  window.hgReportOpen = open;
  $('rcsv').addEventListener('click', function(){
    if (!cur) return;
    var a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([cur.csv], {type: 'text/csv'}));
    a.download = cur.report.report_type + '_' + cur.report.date + (cur.report.params ? '_' + cur.report.report_id : '') + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
  });
  $('rptdlg').addEventListener('click', function(e){ if (e.target === $('rptdlg') || e.target.closest('button.mx')) $('rptdlg').close(); });

  var all = [];
  function draw(){
    var t = $('rl_type').value, d = $('rl_date').value;
    var rows = all.filter(function(r){ return (!t || r.report_type === t) && (!d || r.date === d); });
    $('rl_cnt').textContent = rows.length + (rows.length === 1 ? ' report' : ' reports');
    $('rl_body').innerHTML = '<div class="mtw"><table><thead><tr><th>Date</th><th>Report</th><th>System</th><th>Format</th><th>ID</th></tr></thead><tbody>' +
      rows.map(function(r){ return '<tr class="lk" data-r="' + esc(r.report_id) + '"><td>' + esc(r.date) + '</td><td><b>' + esc(r.title) + '</b></td><td>' + esc(r.system) +
        '</td><td>' + esc(r.format) + '</td><td>' + esc(r.report_id) + '</td></tr>'; }).join('') + '</tbody></table></div>';
  }
  $('rpts').addEventListener('click', function(){
    get('/api/reports').then(function(rows){
      all = rows;
      var dates = rows.map(function(r){ return r.date; }).filter(function(v, i, a){ return a.indexOf(v) === i; }).sort().reverse();
      var keep = $('rl_date').value;
      $('rl_date').innerHTML = '<option value="">All</option>' + dates.map(function(x){ return '<option>' + x + '</option>'; }).join('');
      $('rl_date').value = keep || dates[0] || '';
      draw(); $('rlist').showModal();
    }).catch(function(e){ alert('Reports: ' + e.message); });
  });
  ['rl_type', 'rl_date'].forEach(function(id){ $(id).addEventListener('change', draw); });
  $('rlist').addEventListener('click', function(e){
    if (e.target === $('rlist') || e.target.closest('button.mx')) { $('rlist').close(); return; }
    var tr = e.target.closest('tr.lk'); if (tr) open(tr.dataset.r);
  });
  window.addEventListener('load', function(){ var h = decodeURIComponent(location.hash.slice(1)); if (h.indexOf('report=') === 0) open(h.slice(7)); });
})();
