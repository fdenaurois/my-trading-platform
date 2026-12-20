/* Nostro reconciliation, the work of the day on a break: files received, the cause and the proposed resolution, and the
   decision of the team that owns it. Drawn inside the line detail of nostro.js.
   API: /api/recon/case, /api/recon/file, POST /api/recon/file/link|propose|decide */
(function(){
  if (!window.HG) return;
  var esc = HG.esc;
  function me(){ try { return localStorage.getItem('hg_user') || ''; } catch (x) { return ''; } }
  function setMe(v){ try { localStorage.setItem('hg_user', v); } catch (x) {} }
  var TONE = {pending: 'warn', approved: 'ok', rejected: 'bad'};
  var keep = {};

  function fileDialog(id){
    HG.api('/api/recon/file', {id: id}).then(function(f){
      var d = document.getElementById('rcdlg');
      if (!d) {
        d = document.createElement('dialog'); d.id = 'rcdlg';
        d.innerHTML = '<div class="rcd-h"><b class="rcd-t"></b><span class="rcd-m"></span><span class="sp"></span><button type="button" class="rcd-x" aria-label="Close">&times;</button></div><div class="rcd-b"></div>' +
          '<div class="rcd-f">NOT A REAL DOCUMENT: fictional parties, people, identifiers and figures</div>';
        document.body.appendChild(d);
        d.querySelector('.rcd-x').addEventListener('click', function(){ d.close(); });
      }
      d.querySelector('.rcd-t').textContent = f.title; d.querySelector('.rcd-m').textContent = f.file_id + ', ' + f.file_name;
      d.querySelector('.rcd-b').innerHTML = HG.kv([['Received', esc(HG.dt(f.received_at))], ['From', esc(f.sender || '')],
        ['Linked to', f.row_id ? esc(f.row_id.split('|').join(', ')) + ' <span class="mut">' + esc(f.linked_by || '') + '</span>' : '<span class="mut">no break</span>']]) +
        '<div class="rcd-sub">File as received</div><pre class="rcd-p"></pre>';
      d.querySelector('.rcd-p').textContent = f.body || '(no text: ' + f.mime + ', ' + f.size_bytes + ' bytes)';
      if (!d.open) d.showModal();
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }

  function render(box, x, reload){
    if (!box) return;
    var open = ['matched', 'awaiting statement', 'resolved'].indexOf(x.status) < 0;
    HG.api('/api/recon/case', {id: x.row_id}).then(function(k){
      if (!open && !k.proposals.length && !k.files.length && !(k.posted || []).length) { box.innerHTML = ''; return; }
      box.querySelectorAll('[data-p]').forEach(function(i){ keep[x.row_id + i.dataset.p] = i.value; });
      var h = '';
      if (x.resolution) h += '<div class="rc-res"><span class="hgb ok">resolved</span> ' + esc(x.resolution) + ' <span class="mut">was: ' + esc(x.was || '') + '</span></div>';
      h += '<div class="bsec">Files received on this break</div>' + (k.files.length ? k.files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + ', ' + esc(f.file_name) +
          ', linked ' + esc(f.linked_by || '') + '</span></div>'; }).join('') : '<div class="mut">None.</div>');
      if (k.unlinked_files.length) h += '<div class="rc-line mut">Received and not linked to a break:</div>' + k.unlinked_files.map(function(f){
        return '<div class="rc-line"><b>' + esc(HG.hm(f.received_at)) + '</b> <a href="#" data-rf="' + esc(f.file_id) + '">' + esc(f.title) + '</a> <span class="mut">' + esc(f.file_id) + '</span> ' +
          (open ? '<button type="button" class="btn" data-link="' + esc(f.file_id) + '">Link to this break</button>' : '') + '</div>'; }).join('');
      h += '<div class="bsec">Cause and resolution</div>' + (k.proposals.length ? k.proposals.map(function(p){
        var lab = (k.resolutions.filter(function(r){ return r.code === p.resolution; })[0] || {}).label || p.resolution;
        var s = '<div class="rc-prop"><div><b>' + esc(p.prop_id) + '</b> <span class="hgb ' + (TONE[p.status] || 'mut') + '">' + esc(p.status) + '</span> ' + esc(lab) + ', ' + esc(p.ccy) + ' ' + HG.num(p.amount, 2) +
          ' <span class="mut">for ' + esc(p.team) + '</span></div>' + HG.kv([['Cause', esc(p.cause)], ['Reason', esc(p.reason)], ['Proposed', esc(p.proposed_by) + ', ' + esc(HG.hm(p.proposed_at))],
          ['Decision', p.decided_by ? esc(p.status) + ' by ' + esc(p.decided_by) + ', ' + esc(HG.hm(p.decided_at)) + (p.note ? ': ' + esc(p.note) : '') : '<span class="mut">awaiting ' + esc(p.team) + '</span>']]);
        if (p.status === 'pending') s += '<div class="hgform rc-form"><label>Decided by</label><input data-p="dby" value="' + esc(keep[x.row_id + 'dby'] || '') + '" placeholder="a person in ' + esc(p.team) + ', not the proposer">' +
          '<label>Note</label><input data-p="dnote" value="' + esc(keep[x.row_id + 'dnote'] || '') + '"><span></span><span><button type="button" class="btn pri" data-dec="approve" data-id="' + esc(p.prop_id) + '">Approve</button> ' +
          '<button type="button" class="btn" data-dec="reject" data-id="' + esc(p.prop_id) + '">Reject</button></span></div>';
        return s + '</div>'; }).join('') : '<div class="mut">Nothing proposed yet.</div>');
      if (k.posted && k.posted.length) h += '<div class="bsec">Posted on approval</div>' + k.posted.map(function(c){
        return '<div class="rc-line"><b>' + esc(HG.hm(c.posted_at)) + '</b> ' + esc(c.ccy) + ' ' + (c.amount < 0 ? '<span class="neg">' + HG.num(c.amount, 2) + '</span>' : HG.num(c.amount, 2)) +
          ' on the nostro <span class="mut">' + esc(c.line_id) + '</span> ' + esc(c.descr) + (c.msg_id ? ' ' + HG.link('msg', c.msg_id) : '') + '</div>'; }).join('');
      if (open && !k.proposals.some(function(p){ return p.status === 'pending'; })) {
        h += '<div class="hgform rc-form"><label>Acting as</label><input data-p="actor" value="' + esc(keep[x.row_id + 'actor'] || me()) + '">' +
          '<label>Cause</label><input data-p="cause" value="' + esc(keep[x.row_id + 'cause'] || '') + '" placeholder="what happened">' +
          '<label>Resolution</label><select data-p="res">' + k.resolutions.map(function(r){
            return '<option value="' + r.code + '"' + (keep[x.row_id + 'res'] === r.code ? ' selected' : '') + '>' + esc(r.label) + ' (' + esc(r.team) + ' decides)</option>'; }).join('') + '</select>' +
          '<label>Amount, ' + esc(x.ccy) + '</label><input data-p="amt" value="' + esc(keep[x.row_id + 'amt'] || (x.diff ? Math.abs(x.diff).toFixed(2) : '')) + '">' +
          '<label>Reason</label><input data-p="reason" value="' + esc(keep[x.row_id + 'reason'] || '') + '" placeholder="why this resolution, with the evidence">' +
          '<span></span><span><button type="button" class="btn pri" data-go="propose">Propose the resolution</button> <span class="mut">write-off limit ' + esc(x.ccy) + ' ' + HG.num(k.write_off_limit, 2) + '</span></span></div>';
      }
      box.innerHTML = h;
      function val(p){ var i = box.querySelector('[data-p="' + p + '"]'); return i ? i.value.trim() : ''; }
      function done(m){ return function(){ Object.keys(keep).forEach(function(q){ if (q.indexOf(x.row_id) === 0 && q !== x.row_id + 'actor') delete keep[q]; }); HG.toast(m, 'ok'); reload(); }; }
      function fail(e){ HG.toast(e.message, 'bad'); }
      box.querySelectorAll('[data-rf]').forEach(function(a){ a.addEventListener('click', function(ev){ ev.preventDefault(); fileDialog(a.dataset.rf); }); });
      box.querySelectorAll('[data-link]').forEach(function(b){ b.addEventListener('click', function(){
        HG.post('/api/recon/file/link', {file_id: b.dataset.link, row_id: x.row_id, actor: val('actor') || me() || 'Operations'}).then(done('File linked'), fail); }); });
      var go = box.querySelector('[data-go="propose"]');
      if (go) go.addEventListener('click', function(){
        setMe(val('actor'));
        HG.post('/api/recon/propose', {row_id: x.row_id, cause: val('cause'), resolution: val('res'), amount: val('amt'), reason: val('reason'), actor: val('actor')}).then(done('Resolution proposed'), fail); });
      box.querySelectorAll('[data-dec]').forEach(function(b){ b.addEventListener('click', function(){
        HG.post('/api/recon/decide', {prop_id: b.dataset.id, decision: b.dataset.dec, note: val('dnote'), actor: val('dby')}).then(done('Decision recorded'), fail); }); });
    }).catch(function(e){ box.innerHTML = '<div class="mut">' + esc(e.message) + '</div>'; });
  }
  window.HGRecon = {render: render};
})();
