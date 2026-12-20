/* Collateral, the dispute work of the day: files received from the counterparty, the trade by trade reconciliation, drivers,
   referrals to Operations and Risk, and the message to the counterparty. Drawn inside the call detail of collateral.js.
   API: /api/margin/case, /api/margin/file, POST /api/margin/file/link|driver|refer|refer/decide|reply */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  function me(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function setMe(v){ try { localStorage.setItem('hg_user', v); } catch (x) {} }
  function n2(v){ return v == null ? '<span class="mut">none</span>' : (v < 0 ? '<span class="neg">' + HG.num(v, 2) + '</span>' : HG.num(v, 2)); }
  var ST = {'within tolerance': 'ok', 'valuation difference': 'warn', 'missing in their file': 'bad', 'not in our portfolio': 'bad', 'terms differ': 'bad', 'no file yet': 'mut'};

  function fileDialog(id){
    HG.api('/api/margin/file', {id: id}).then(function(f){
      var d = document.getElementById('mgdlg');
      if (!d) {
        d = document.createElement('dialog'); d.id = 'mgdlg';
        d.innerHTML = '<div class="mgd-h"><b class="mgd-t"></b><span class="mgd-m"></span><span class="sp"></span><button type="button" class="mgd-x" aria-label="Close">&times;</button></div><div class="mgd-b"></div>' +
          '<div class="mgd-f">NOT A REAL DOCUMENT: fictional parties, people, identifiers and figures</div>';
        document.body.appendChild(d);
        d.querySelector('.mgd-x').addEventListener('click', function(){ d.close(); });
      }
      d.querySelector('.mgd-t').textContent = f.title; d.querySelector('.mgd-m').textContent = f.file_id + ', ' + f.file_name;
      var h = HG.kv([['Received', esc(HG.dt(f.received_at))], ['From', esc(f.sender || '')], ['Counterparty', esc(f.cpty_name || 'not recognized')],
        ['Linked to', f.call_ref ? esc(f.call_ref) + ' <span class="mut">' + esc(f.linked_by || '') + '</span>' : '<span class="mut">no call</span>'],
        ['Read as', f.rows ? 'portfolio, ' + f.rows.length + ' trades' + (f.as_of ? ', as of ' + esc(f.as_of) : '') : 'notice']]);
      if (f.rows) h += '<table class="hgt"><thead><tr><th class="l">Their reference</th><th class="l">Trade identifier</th><th class="l">Product</th><th class="l">Trade date</th><th class="l">Maturity</th>' +
        '<th class="r">Notional</th><th class="l">Ccy</th><th class="r">MTM USD, their side</th></tr></thead><tbody>' + f.rows.map(function(r){
          return '<tr><td class="l">' + esc(r.ref) + '</td><td class="l">' + esc(r.uti) + '</td><td class="l">' + esc(r.product) + '</td><td class="l">' + esc(r.trade_date) + '</td><td class="l">' + esc(r.maturity) +
            '</td><td class="r">' + (r.notional == null ? '' : HG.num(r.notional, 0)) + '</td><td class="l">' + esc(r.ccy) + '</td><td class="r">' + n2(r.mtm) + '</td></tr>'; }).join('') + '</tbody></table>';
      h += '<div class="mgd-sub">File as received</div><pre class="mgd-p"></pre>';
      d.querySelector('.mgd-b').innerHTML = h;
      d.querySelector('.mgd-p').textContent = f.body || '(no text)';
      if (!d.open) d.showModal();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function render(box, c, reload){
    if (!box) return;
    HG.api('/api/margin/case', {call: c.call_ref}).then(function(k){
      var r = k.recon, h = '';
      if (!k.files.length && !k.unlinked_files.length && c.status !== 'disputed' && !(c.status === 'awaiting response' && !c.issued) && !k.drivers.length) { box.innerHTML = ''; return; }
      h += '<div class="bsec">Files from the counterparty</div>' + (k.files.length ? k.files.map(function(f){
        return '<div class="mg-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-mf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + ', ' + esc(f.file_name) + ', ' +
          (f.portfolio ? 'portfolio' : 'notice') + ', linked ' + esc(f.linked_by || '') + '</span></div>'; }).join('') : '<div class="mut">None linked to this call.</div>');
      if (k.unlinked_files.length) h += '<div class="mg-line mut">Received and not linked to a call:</div>' + k.unlinked_files.map(function(f){
        return '<div class="mg-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-mf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + '</span> <button type="button" class="btn" data-link="' + esc(f.file_id) + '">Link to this call</button></div>'; }).join('');
      h += '<div class="bsec">Portfolio reconciliation, USD from our side' + (r.their_as_of ? ' <span class="mut">their file as of ' + esc(r.their_as_of) + '</span>' : '') + '</div>' +
        '<table class="hgt mg-rec"><thead><tr><th class="l">Trade</th><th class="l">Product</th><th class="r">Ours</th><th class="r">Theirs</th><th class="r">Difference</th><th class="l">Status</th></tr></thead><tbody>' +
        r.lines.map(function(l){
          return '<tr class="' + (ST[l.status] === 'bad' || ST[l.status] === 'warn' ? 'dif' : '') + '"><td class="l">' + (l.trade_id ? HG.link('trade', l.trade_id) : esc(l.their_ref || '') + '<div class="mut">' + esc(l.uti || '') + '</div>') +
            '</td><td class="l">' + esc(l.product || '') + '</td><td class="r">' + n2(l.ours) + '</td><td class="r">' + n2(l.theirs) + '</td><td class="r">' + (l.diff == null ? '' : n2(l.diff)) +
            '</td><td class="l"><span class="hgb ' + (ST[l.status] || 'mut') + '">' + esc(l.status) + '</span></td></tr>'; }).join('') +
        '<tr class="mg-tot"><td class="l" colspan="2">Exposure</td><td class="r">' + n2(r.ours_total) + '</td><td class="r">' + (r.theirs_total == null ? '' : n2(r.theirs_total)) + '</td><td class="r">' + (r.difference == null ? '' : n2(r.difference)) + '</td><td></td></tr>' +
        '<tr><td class="l" colspan="2">Collateral held</td><td class="r">' + n2(r.collateral_held) + '</td><td class="r">' + n2(r.collateral_held) + '</td><td></td><td></td></tr>' +
        '<tr class="mg-tot"><td class="l" colspan="2">Amount due (positive: to Hargrove)</td><td class="r">' + n2(r.due_ours) + '</td><td class="r">' + (r.due_theirs == null ? '' : n2(r.due_theirs)) + '</td><td></td><td class="l">' +
        (Math.abs(r.due_ours) < r.mta ? '<span class="hgb warn">ours under the minimum transfer</span>' : '') + (r.due_theirs != null && Math.abs(r.due_theirs) < r.mta ? ' <span class="hgb warn">theirs under the minimum transfer</span>' : '') + '</td></tr></tbody></table>' +
        '<div class="mut">A difference under USD ' + HG.num(r.line_tolerance, 0) + ' on a trade is within tolerance. Minimum transfer amount USD ' + HG.num(r.mta, 0) + '.</div>';
      h += '<div class="bsec">Drivers of the dispute</div>' + (k.drivers.length ? k.drivers.map(function(d){
        return '<div class="mg-line"><b>' + esc(d.driver_id) + '</b> ' + esc(d.kind) + ', ' + esc(d.trade_ref) + ', USD ' + HG.num(d.amount_usd, 2) + ' <span class="mut">' + esc(d.recorded_by) + ' ' + esc(HG.hm(d.recorded_at)) +
          (d.note ? ': ' + esc(d.note) : '') + '</span></div>'; }).join('') : '<div class="mut">None recorded.</div>');
      h += '<div class="bsec">Referrals: booking differences to Operations, valuation differences to Risk</div>' + (k.referrals.length ? k.referrals.map(function(x){
        return '<div class="mg-line"><b>' + esc(x.ref_id) + '</b> ' + esc(x.team) + ', ' + esc(x.trade_ref) + ' <span class="hgb ' + (x.status === 'pending' ? 'warn' : 'ok') + '">' +
          esc(x.status === 'pending' ? 'pending' : (x.finding === 'ours' ? 'our record stands' : 'counterparty is right')) + '</span> <span class="mut">asked by ' + esc(x.requested_by) + ' ' + esc(HG.hm(x.requested_at)) +
          (x.decided_by ? '; decided by ' + esc(x.decided_by) + ' ' + esc(HG.hm(x.decided_at)) + (x.note ? ': ' + esc(x.note) : '') : '') + '</span>' +
          (x.status === 'pending' ? ' <button type="button" class="btn" data-dec="' + esc(x.ref_id) + '">Decide</button>' : '') + '<div class="mut">' + esc(x.question) + '</div></div>'; }).join('') : '<div class="mut">None.</div>');
      h += '<div class="bsec">Record</div><div class="hgform mg-form"><label>Acting as</label><input data-m="me" value="' + esc(me()) + '" placeholder="Your name">' +
        '<label>Trade</label><input data-m="trade" placeholder="Trade or their reference"><label>Kind</label><select data-m="kind"><option value="booking">Booking difference</option><option value="valuation">Valuation difference</option></select>' +
        '<label>Amount, USD</label><input data-m="amount" type="number" step="0.01"><label>Note or question</label><input data-m="note">' +
        '<span></span><span><button type="button" class="btn" data-go="driver">Record driver</button> <button type="button" class="btn" data-go="refer">Refer to Operations or Risk</button></span></div>';
      h += '<div class="bsec">Message to the counterparty</div>' + k.replies.map(function(x){
        return '<div class="mg-line"><b>' + esc(HG.hm(x.sent_at)) + '</b> sent by ' + esc(x.sent_by) + '<div class="mg-msg">' + esc(x.body) + '</div></div>'; }).join('') +
        '<textarea data-m="text" rows="4" placeholder="The dispute message, with the drivers"></textarea><div class="bact"><button type="button" class="btn pri" data-go="reply">Send the message</button></div>';
      box.innerHTML = h;
      var q = function(n){ var i = box.querySelector('[data-m="' + n + '"]'); return i ? i.value.trim() : ''; };
      function send(path, body, ok){
        body.actor = body.actor || q('me'); if (body.actor) setMe(body.actor);
        return HG.post(path, body).then(function(x){ HG.toast(ok, 'ok'); reload(); return x; }).catch(function(e){ HG.toast(e.message, 'bad'); });
      }
      box.querySelectorAll('[data-mf]').forEach(function(a){ a.addEventListener('click', function(e){ e.preventDefault(); fileDialog(a.dataset.mf); }); });
      box.querySelectorAll('[data-link]').forEach(function(b){ b.addEventListener('click', function(){ send('/api/margin/file/link', {file_id: b.dataset.link, call_ref: c.call_ref}, 'File linked'); }); });
      box.querySelectorAll('[data-dec]').forEach(function(b){ b.addEventListener('click', function(){
        var host = b.parentNode; if (host.querySelector('.mg-dec')) return;
        var f = document.createElement('div'); f.className = 'hgform mg-form mg-dec';
        f.innerHTML = '<label>Decided by</label><input data-d="who" placeholder="A person of that team, not the requester"><label>Finding</label><select data-d="finding"><option value="ours">Our record stands</option><option value="theirs">The counterparty is right</option></select>' +
          '<label>Note</label><input data-d="note"><span></span><span><button type="button" class="btn pri">Record the decision</button></span>';
        host.appendChild(f);
        f.querySelector('button').addEventListener('click', function(){
          send('/api/margin/refer/decide', {ref_id: b.dataset.dec, finding: f.querySelector('[data-d=finding]').value, note: f.querySelector('[data-d=note]').value, actor: f.querySelector('[data-d=who]').value}, 'Decision recorded'); });
      }); });
      box.querySelectorAll('[data-go]').forEach(function(b){ b.addEventListener('click', function(){
        var g = b.dataset.go;
        if (g === 'driver') send('/api/margin/driver', {call_ref: c.call_ref, trade_ref: q('trade'), kind: q('kind'), amount_usd: q('amount'), note: q('note')}, 'Driver recorded');
        else if (g === 'refer') send('/api/margin/refer', {call_ref: c.call_ref, trade_ref: q('trade'), team: q('kind') === 'booking' ? 'operations' : 'risk', question: q('note')}, 'Referred');
        else if (g === 'reply') send('/api/margin/reply', {call_ref: c.call_ref, text: q('text')}, 'Message sent');
      }); });
    }).catch(function(){ box.innerHTML = ''; });
  }
  window.HGMargin = {render: render};
})();
