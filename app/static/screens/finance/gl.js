/* GL postings and close (stream B): journal batches, sub-ledger to GL reconciliation and P&L to GL attestation by book,
   sign-off per book, the close checklist of 15 Dec, the adjustment journal and the flash sign-off, adjustments and restatements.
   API: /api/gl/list, /api/gl/book, POST /api/gl/signoff, /api/gl/adjustments, /api/flash/status. */
(function(){
  if (!window.HG || !window.HGB) return;
  var B = HGB, esc = HG.esc, ID = 'gl';
  var S = {data: null, sel: null, sigs: null, fresh: {}, date: '', user: '', view: 'flat', scope: 'day', tbook: '', tdata: null, drill: null, dmode: 'trade'};

  function r(el, k){ return el.querySelector('[data-r="' + k + '"]'); }
  function build(el){
    el.innerHTML = '<div class="hgbar"><label>Posting date <select data-f="date"></select></label>' +
      '<label>Signing as <input data-f="user" placeholder="Your name" size="18"></label>' +
      '<span class="sp"></span>' +
      '<span class="glv" role="group" aria-label="Postings view">' +
      '<button type="button" class="btn" data-v="flat" aria-pressed="true">Flat list</button>' +
      '<button type="button" class="btn" data-v="tacc" aria-pressed="false">T-Accounts</button>' +
      '</span><span class="bsub" data-r="bat"></span></div>' +
      '<div class="hgbody"><div data-r="kpi"></div>' +
      '<div data-r="flatwrap">' +
      '<div class="bgrid"><div class="panel"><div class="ph">Close checklist, today<span class="sp"></span><span class="bsub" data-r="ckn"></span></div><div class="pb bmaxh" data-r="ck"></div></div>' +
      '<div class="panel"><div class="ph">Journal batches</div><div class="pb bmaxh" data-r="bt"></div></div></div>' +
      '<div class="hgsplit"><div class="panel"><div class="ph">Books: sub-ledger to GL and P&amp;L to GL<span class="sp"></span><span class="bsub" data-r="n"></span></div><div class="pb" data-r="list"></div></div>' +
      '<div class="panel"><div class="ph">Detail</div><div class="pb" data-r="det"><div class="mut">Select a book.</div></div></div></div>' +
      '<div class="bgrid" style="margin-top:10px"><div class="panel"><div class="ph">Adjustment journal, today<span class="sp"></span><span class="bsub" data-r="adjn"></span>' +
      '<button type="button" class="btn" data-a="jnew">New journal</button></div><div class="pb"><div class="glform" data-r="adjform" hidden></div><div class="bmaxh" style="overflow:auto" data-r="adj"></div></div></div>' +
      '<div class="panel"><div class="ph">Flash: sign-off, desk adjustments and restatements<span class="sp"></span><span class="bsub" data-r="fln"></span>' +
      '<button type="button" class="btn" data-a="fnew">New desk adjustment</button></div><div class="pb"><div class="glform" data-r="flform" hidden></div><div class="bmaxh" style="overflow:auto" data-r="fl"></div></div></div></div></div>' +
      '<div data-r="taccwrap" hidden><div class="panel"><div class="ph">GL Postings &mdash; T-Accounts <span class="bsub" style="margin-left:8px">(click any account or line to drill down to trades)</span><span class="sp"></span>' +
      '<label style="text-transform:none;font-weight:400;color:var(--lab)">Book <select data-f="tbook"></select></label> ' +
      '<label style="text-transform:none;font-weight:400;color:var(--lab)">Period <select data-f="scope"><option value="day">Posting date</option><option value="mtd">Month to date (with opening)</option></select></label> ' +
      '<span class="bsub" data-r="tsum"></span></div><div class="pb" data-r="tgrid"><div class="mut">Loading T-accounts...</div></div></div></div>' +
      '<div data-r="drillwrap" hidden style="margin-top:12px"><div class="panel"><div class="ph"><span data-r="dtitle">Trade-level drill-down</span><span class="sp"></span>' +
      '<span class="glv" role="group" aria-label="Drill-down mode">' +
      '<button type="button" class="btn pri" data-dm="trade">By trade</button>' +
      '<button type="button" class="btn" data-dm="lines">All posting lines</button>' +
      '</span> <button type="button" class="btn" data-da="close">&times; Close</button></div>' +
      '<div class="pb" data-r="dbody"></div></div></div></div>';
    el.querySelector('[data-f="date"]').addEventListener('change', function(){ S.date = this.value; S.sel = null; S.drill = null; r(el, 'drillwrap').hidden = true; r(el, 'det').innerHTML = '<div class="mut">Select a book.</div>'; load(el); });
    el.querySelector('[data-f="user"]').addEventListener('input', function(){ S.user = this.value; });
    el.querySelectorAll('button[data-v]').forEach(function(b){
      b.addEventListener('click', function(){
        S.view = b.dataset.v;
        el.querySelectorAll('button[data-v]').forEach(function(x){ x.setAttribute('aria-pressed', x.dataset.v === S.view ? 'true' : 'false'); x.classList.toggle('pri', x.dataset.v === S.view); });
        r(el, 'flatwrap').hidden = S.view !== 'flat';
        r(el, 'taccwrap').hidden = S.view !== 'tacc';
        if (S.view === 'tacc') loadTAccounts(el);
      });
    });
    el.querySelector('button[data-v="flat"]').classList.add('pri');
    el.querySelector('[data-f="tbook"]').addEventListener('change', function(){ S.tbook = this.value; loadTAccounts(el); });
    el.querySelector('[data-f="scope"]').addEventListener('change', function(){ S.scope = this.value; loadTAccounts(el); });
    el.querySelectorAll('button[data-dm]').forEach(function(b){
      b.addEventListener('click', function(){
        S.dmode = b.dataset.dm;
        el.querySelectorAll('button[data-dm]').forEach(function(x){ x.classList.toggle('pri', x.dataset.dm === S.dmode); });
        renderDrill(el);
      });
    });
    el.querySelector('[data-da="close"]').addEventListener('click', function(){ S.drill = null; r(el, 'drillwrap').hidden = true; });
    el.addEventListener('click', function(e){ var b = e.target.closest('button[data-a],button[data-ja]'); if (b) formClick(el, b); });
    el.addEventListener('input', function(e){ if (e.target.closest('[data-r="jlines"]')) jbalance(r(el, 'adjform')); });
  }

  /* ---- entry forms: adjustment journal (post, reverse), desk adjustment (add, withdraw), flash restatement */
  var ACCTS = null, CCYS = ['USD', 'EUR', 'GBP', 'CAD'];
  function fval(box, k){ var x = box.querySelector('[data-j="' + k + '"]'); return x ? x.value.trim() : ''; }
  function fnum(v){ var x = parseFloat(String(v == null ? '' : v).replace(/,/g, '')); return isNaN(x) ? null : x; }
  function closeForm(box){ if (box) { box.hidden = true; box.innerHTML = ''; box._ok = null; } }
  function who(two){ return '<label>Entered by <input data-j="actor" size="18" value="' + esc(S.user || '') + '"></label>' +
    (two ? '<label>Approved by <input data-j="approved_by" size="18" placeholder="Another person"></label>' : ''); }
  function bookOpts(cur){ return B.opt(((S.data && S.data.books) || []).map(function(b){ return b.book; }), cur || S.sel || ''); }
  function jline(){
    return '<div class="glf-line"><select data-l="account" aria-label="Account">' + ACCTS.map(function(a){ return '<option value="' + esc(a.account) + '">' + esc(a.account + '  ' + a.account_name) + '</option>'; }).join('') + '</select>' +
      '<select data-l="ccy" aria-label="Currency">' + B.opt(CCYS, 'USD') + '</select>' +
      '<select data-l="side" aria-label="Debit or credit"><option value="1">Debit</option><option value="-1">Credit</option></select>' +
      '<input data-l="usd" inputmode="decimal" size="14" placeholder="Amount, USD" aria-label="Amount in USD">' +
      '<input data-l="txn" inputmode="decimal" size="20" placeholder="In currency (optional)" aria-label="Amount in the line currency">' +
      '<button type="button" class="btn" data-a="jdel" title="Remove this line">&times;</button></div>';
  }
  function jlines(box){
    return [].map.call(box.querySelectorAll('.glf-line'), function(l){
      var g = function(k){ return l.querySelector('[data-l="' + k + '"]').value; }, side = +g('side'), usd = fnum(g('usd')), txn = fnum(g('txn'));
      var o = {account: g('account'), ccy: g('ccy'), amount_usd: usd == null ? null : side * Math.abs(usd)};
      if (txn != null) o.amount_txn = side * Math.abs(txn);
      return o;
    });
  }
  function jbalance(box){
    var x = box.querySelector('[data-r="jbal"]'); if (!x) return;
    var dr = 0, cr = 0; jlines(box).forEach(function(l){ if (l.amount_usd > 0) dr += l.amount_usd; else if (l.amount_usd < 0) cr -= l.amount_usd; });
    var d = Math.round((dr - cr) * 100) / 100;
    x.innerHTML = 'Debits ' + HG.num(dr, 2) + ', credits ' + HG.num(cr, 2) + (Math.abs(d) < 0.005 ? ', balanced' : ', <span class="neg">out of balance by ' + HG.num(Math.abs(d), 2) + '</span>');
  }
  function journalForm(el){
    var box = r(el, 'adjform');
    (ACCTS ? Promise.resolve() : HG.api('/api/gl/accounts').then(function(a){ ACCTS = a; })).then(function(){
      box.innerHTML = '<div class="glf-t">New adjustment journal</div>' +
        '<div class="glf-row"><label>Book <select data-j="book">' + bookOpts() + '</select></label><label class="grow">Description <input data-j="description"></label>' +
        '<label class="grow">Reason <input data-j="reason"></label></div><div data-r="jlines">' + jline() + jline() + '</div>' +
        '<div class="glf-row"><button type="button" class="btn" data-a="jadd">Add a line</button><span class="bsub" data-r="jbal"></span><span class="sp"></span>' + who(true) +
        '<button type="button" class="btn pri" data-a="jpost">Post journal</button><button type="button" class="btn" data-a="cancel">Cancel</button></div>';
      box.querySelectorAll('.glf-line')[1].querySelector('[data-l="side"]').value = '-1';
      box.hidden = false; box._ok = null; jbalance(box);
    }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }
  function actForm(box, title, fn, label){
    box.innerHTML = '<div class="glf-t">' + esc(title) + '</div><div class="glf-row">' + who(true) + '<label class="grow">Reason <input data-j="reason"></label>' +
      '<button type="button" class="btn pri" data-a="ok">' + esc(label) + '</button><button type="button" class="btn" data-a="cancel">Cancel</button></div>';
    box.hidden = false; box._ok = fn;
  }
  function send(el, box, path, body, ok){
    HG.post(path, body).then(function(){ HG.toast(ok, 'ok'); closeForm(box); load(el); }).catch(function(e){ HG.toast(e.message, 'bad'); });
  }
  function formClick(el, b){
    var a = b.dataset.a || b.dataset.ja, jf = r(el, 'adjform'), ff = r(el, 'flform'), box = b.closest('.glform'), id = b.dataset.id;
    if (a === 'jnew') journalForm(el);
    else if (a === 'jadd') { r(el, 'jlines').insertAdjacentHTML('beforeend', jline()); }
    else if (a === 'jdel') { if (r(el, 'jlines').children.length > 2) { b.parentNode.remove(); jbalance(jf); } else HG.toast('A journal has at least two lines', 'bad'); }
    else if (a === 'cancel') closeForm(box);
    else if (a === 'ok') { if (box && box._ok) box._ok(box); }
    else if (a === 'jpost') send(el, jf, '/api/gl/adjust', {book: fval(jf, 'book'), description: fval(jf, 'description'), reason: fval(jf, 'reason'), actor: fval(jf, 'actor'),
      approved_by: fval(jf, 'approved_by'), lines: jlines(jf)}, 'Adjustment journal posted');
    else if (a === 'jrev') actForm(jf, 'Reverse journal ' + id, function(bx){ send(el, bx, '/api/gl/adjust/reverse', {journal_id: id, actor: fval(bx, 'actor'),
      approved_by: fval(bx, 'approved_by'), reason: fval(bx, 'reason')}, 'Journal ' + id + ' reversed'); }, 'Reverse');
    else if (a === 'fnew') {
      ff.innerHTML = '<div class="glf-t">New desk adjustment to the flash</div><div class="glf-row"><label>Book <select data-j="book">' + bookOpts() + '</select></label>' +
        '<label>Amount, USD <input data-j="amount" inputmode="decimal" size="14" placeholder="Negative to reduce"></label><label class="grow">Comment <input data-j="comment"></label>' + who(false) +
        '<button type="button" class="btn pri" data-a="ok">Add adjustment</button><button type="button" class="btn" data-a="cancel">Cancel</button></div>';
      ff.hidden = false;
      ff._ok = function(bx){ send(el, bx, '/api/flash/adjust', {book: fval(bx, 'book'), amount_usd: fnum(fval(bx, 'amount')) || 0, comment: fval(bx, 'comment'), actor: fval(bx, 'actor')}, 'Desk adjustment added'); };
    }
    else if (a === 'fwd') actForm(ff, 'Withdraw desk adjustment ' + id, function(bx){ send(el, bx, '/api/flash/adjust/withdraw', {adj_id: id, actor: fval(bx, 'actor'),
      approved_by: fval(bx, 'approved_by'), reason: fval(bx, 'reason')}, 'Adjustment ' + id + ' withdrawn'); }, 'Withdraw');
    else if (a === 'frs') actForm(ff, 'Restate the flash of ' + id + ' to its trades', function(bx){ send(el, bx, '/api/flash/restate', {book: id, actor: fval(bx, 'actor'),
      approved_by: fval(bx, 'approved_by'), reason: fval(bx, 'reason')}, 'Flash of ' + id + ' restated'); }, 'Restate');
  }

  function openDrill(el, opts){
    var d = S.data, params = {date: opts.date || S.date || (d && d.date) || '', scope: opts.scope || 'day'};
    if (opts.account) params.account = opts.account;
    if (opts.book) params.book = opts.book;
    if (opts.ccy) params.ccy = opts.ccy;
    r(el, 'drillwrap').hidden = false;
    r(el, 'dtitle').textContent = 'Loading trade-level postings...';
    r(el, 'dbody').innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/gl/drilldown', params).then(function(x){
      S.drill = x;
      renderDrill(el);
      r(el, 'drillwrap').scrollIntoView({behavior: 'smooth', block: 'nearest'});
    }).catch(function(e){ B.err(r(el, 'dbody'), e); });
  }

  function renderDrill(el){
    var x = S.drill, box = r(el, 'dbody');
    if (!x) return;
    var parts = ['Trade-level drill-down'];
    if (x.account) parts.push('Account ' + x.account + (x.account_name ? ' ' + x.account_name : ''));
    if (x.book) parts.push('Book ' + x.book);
    if (x.ccy) parts.push(x.ccy);
    parts.push(x.scope === 'mtd' ? 'MTD through ' + B.d(x.date) : B.d(x.date));
    r(el, 'dtitle').textContent = parts.join(' · ') + ' (' + x.trade_count + ' trades, ' + x.count + ' lines · Dr USD ' + B.money(x.total_dr) + ' / Cr USD ' + B.money(x.total_cr) + ')';
    function openTr(tid, mode){ if (window.hgOpenTrade) window.hgOpenTrade(tid, 'acct', mode || 'tacc'); }
    if (S.dmode === 'trade') {
      HG.table(box, {rows: x.by_trade, empty: 'No trade-level postings for this selection.', cols: [
        {label: 'Trade', fmt: function(t){ return t.trade_id ? '<button type="button" class="link" data-ot="' + esc(t.trade_id) + '">' + esc(t.trade_id) + '</button>' : '&mdash;'; }},
        {k: 'book', label: 'Book'}, {k: 'product', label: 'Product'}, {k: 'instrument', label: 'Instrument'}, {k: 'cpty_name', label: 'Counterparty'},
        {k: 'lines', label: 'Lines', num: 0}, {k: 'dr_usd', label: 'Dr, USD', num: 2}, {k: 'cr_usd', label: 'Cr, USD', num: 2},
        {label: 'Net, USD', fmt: function(t){ return '<span class="' + (t.net_usd > 0 ? 'pos' : t.net_usd < 0 ? 'neg' : '') + '">' + B.money(t.net_usd) + '</span>'; }},
        {label: 'Trade T-Accounts', fmt: function(t){ return t.trade_id ? '<button type="button" class="btn" data-ot="' + esc(t.trade_id) + '" data-om="tacc">Open T-View</button>' : ''; }}]});
    } else {
      HG.table(box, {rows: x.lines, empty: 'No posting lines for this selection.', cols: [
        {label: 'Date', fmt: function(l){ return esc(B.d(l.date)); }},
        {k: 'posting_id', label: 'Posting ID'},
        {label: 'Trade', fmt: function(l){ return l.trade_id ? '<button type="button" class="link" data-ot="' + esc(l.trade_id) + '">' + esc(l.trade_id) + '</button>' : '&mdash;'; }},
        {k: 'book', label: 'Book'},
        {label: 'Account', fmt: function(l){ return esc(l.account + ' ' + l.account_name); }},
        {k: 'ccy', label: 'Ccy'},
        {label: 'Dr/Cr', fmt: function(l){ return '<span class="' + (l.dr_cr === 'Dr' ? 'pos' : 'neg') + '">' + esc(l.dr_cr) + '</span>'; }},
        {k: 'amount_txn', label: 'Amount ccy', num: 2}, {k: 'amount_usd', label: 'Amount USD', num: 2},
        {k: 'description', label: 'Description'}]});
    }
    box.querySelectorAll('[data-ot]').forEach(function(b){
      b.addEventListener('click', function(ev){ ev.stopPropagation(); openTr(b.dataset.ot, b.dataset.om || 'flat'); });
    });
  }

  function loadTAccounts(el){
    var d = S.data, dt = S.date || (d && d.date) || '';
    var params = {scope: S.scope};
    if (dt) params.date = dt;
    if (S.tbook) params.book = S.tbook;
    r(el, 'tgrid').innerHTML = '<div class="mut">Loading T-accounts...</div>';
    HG.api('/api/gl/taccounts', params).then(function(x){
      S.tdata = x;
      renderTAccounts(el);
    }).catch(function(e){ B.err(r(el, 'tgrid'), e); });
  }

  function renderTAccounts(el){
    var x = S.tdata, box = r(el, 'tgrid');
    if (!x) return;
    r(el, 'tsum').textContent = x.accounts.length + ' accounts | Total Dr USD ' + B.money(x.total_dr) + ' | Total Cr USD ' + B.money(x.total_cr);
    if (!x.accounts.length) {
      box.innerHTML = '<div class="mut">' + esc(!x.batch_in && x.scope === 'day' ? 'The GL batch for ' + B.d(x.date) + ' posts at 18:30. Switch Period to Month to date or choose an earlier posting date.' : 'No GL postings for this selection.') + '</div>';
      return;
    }
    box.innerHTML = '<div class="tgrid">' + x.accounts.map(function(a){
      var drRows = a.debits.map(function(l){
        return '<div class="tline tclick" data-da="' + esc(a.account) + '" data-db="' + esc(l.book) + '" data-dc="' + esc(l.ccy) + '" data-dd="' + esc(l.posting_date) + '"><span class="tmeta" title="' + esc(l.gl_line_id + ' ' + l.posting_date) + ' — click to drill to trades">' + esc(l.book + ' ' + l.ccy) + '</span><span class="tamt">' + B.money(l.amount_usd) + '</span></div>';
      }).join('') || '<div class="tline mut">&mdash;</div>';
      var crRows = a.credits.map(function(l){
        return '<div class="tline tclick" data-da="' + esc(a.account) + '" data-db="' + esc(l.book) + '" data-dc="' + esc(l.ccy) + '" data-dd="' + esc(l.posting_date) + '"><span class="tmeta" title="' + esc(l.gl_line_id + ' ' + l.posting_date) + ' — click to drill to trades">' + esc(l.book + ' ' + l.ccy) + '</span><span class="tamt">' + B.money(l.amount_usd) + '</span></div>';
      }).join('') || '<div class="tline mut">&mdash;</div>';
      var ob = x.scope === 'mtd' && a.opening_usd ? '<div class="tob">Opening 30 Nov: <b>USD ' + B.money(Math.abs(a.opening_usd)) + ' ' + (a.opening_usd >= 0 ? 'Dr' : 'Cr') + '</b></div>' : '';
      var netStr = a.bal_side === 'Flat' ? '0.00' : 'USD ' + B.money(Math.abs(a.net_usd)) + ' ' + a.bal_side;
      return '<div class="tcard">' +
        '<div class="thead tclick" data-da="' + esc(a.account) + '" title="Click to drill down to trade-level postings for account ' + esc(a.account) + '"><span class="tacc">' + esc(a.account) + '</span> <span class="tname">' + esc(a.account_name) + '</span></div>' + ob +
        '<div class="tcols"><div class="tside tdr"><div class="tsh">Dr (Debit)</div>' + drRows + '</div>' +
        '<div class="tside tcr"><div class="tsh">Cr (Credit)</div>' + crRows + '</div></div>' +
        '<div class="tfoot"><span>Dr ' + B.money(a.total_dr) + '</span><span class="tbal ' + (a.bal_side === 'Dr' ? 'pos' : a.bal_side === 'Cr' ? 'neg' : '') + '">Bal: ' + netStr + '</span><span>Cr ' + B.money(a.total_cr) + '</span></div>' +
        '</div>';
    }).join('') + '</div>';
    box.querySelectorAll('.tclick').forEach(function(n){
      n.addEventListener('click', function(){
        openDrill(el, {account: n.dataset.da, book: n.dataset.db || S.tbook, ccy: n.dataset.dc || '', date: n.dataset.dd || x.date, scope: n.dataset.dd ? 'day' : S.scope});
      });
    });
  }

  function load(el){
    return HG.api('/api/gl/list', S.date ? {date: S.date} : null).then(function(d){
      var fr = B.fresh(S.sigs && S.sigs._d === d.date ? S.sigs : null, d.books, 'book', function(x){ return x.status; });
      S.fresh = fr.fresh; S.sigs = fr.sigs; S.sigs._d = d.date; S.data = d;
      render(el);
      extra(el);
      if (S.sel) detail(el, S.sel, true);
      if (S.view === 'tacc') loadTAccounts(el);
    }).catch(function(e){ B.err(r(el, 'list'), e); });
  }

  /* the adjustment journals of the day and what happened to the flash (sign-off, desk adjustments, restatements) */
  function extra(el){
    HG.api('/api/gl/adjustments').then(function(x){
      var js = x.journals || [];
      r(el, 'adjn').textContent = js.length + (js.length === 1 ? ' journal' : ' journals');
      HG.table(r(el, 'adj'), {rows: js, empty: 'No adjustment journal posted today.', cols: [
        {k: 'journal_id', label: 'Journal'},
        {k: '_a', label: '', fmt: function(j){ return j.status === 'posted' && !j.reverses ? '<button type="button" class="btn" data-ja="jrev" data-id="' + esc(j.journal_id) + '">Reverse</button>' : ''; }},
        {k: 'book', label: 'Book'},
        {k: 'description', label: 'Description', fmt: function(j){ return '<span title="' + esc(j.reason || '') + '">' + esc(j.description) + '</span>'; }},
        {k: 'gl_lines', label: 'Lines, USD', fmt: function(j){ return (j.gl_lines || []).map(function(l){ return esc(l.account + ' ' + l.ccy) + ' ' + (l.amount_usd >= 0 ? 'Dr ' : 'Cr ') + HG.num(Math.abs(l.amount_usd), 2); }).join('<br>'); }},
        {k: 'author', label: 'Entered by'}, {k: 'approved_by', label: 'Approved by'},
        {k: 'sim_ts', label: 'At', fmt: function(j){ return esc(HG.hm(j.sim_ts)); }},
        {k: 'status', label: 'Status', fmt: function(j){ return B.badge(j.status); }}]});
    }).catch(function(e){ B.err(r(el, 'adj'), e); });
    HG.api('/api/flash/status').then(function(x){
      var rows = [];
      if (x.signed) { var s0 = (x.books || []).filter(function(b){ return b.signed; })[0];
        rows.push({what: 'Sign-off', book: 'All books', amount: null, by: 'Desk heads', appr: '', at: s0 && s0.signed_at, note: 'From ' + x.cut + ' the flash is the signed figure', status: 'signed'}); }
      (x.adjustments || []).forEach(function(a){ rows.push({what: 'Desk adjustment ' + a.adj_id, book: a.book, amount: a.amount_usd, by: a.entered_by, appr: a.approved_by || '', at: a.sim_ts,
        note: a.comment + (a.reason ? '. Withdrawn by ' + a.withdrawn_by + ': ' + a.reason : ''), status: a.status,
        act: a.status === 'active' ? '<button type="button" class="btn" data-ja="fwd" data-id="' + esc(a.adj_id) + '">Withdraw</button>' : ''}); });
      (x.restatements || []).forEach(function(a){ rows.push({what: 'Restatement ' + a.restate_id, book: a.book, amount: a.new_total - a.old_total, by: a.actor, appr: a.approved_by, at: a.sim_ts, note: a.reason, status: 'restated'}); });
      var open = (x.books || []).filter(function(b){ return Math.abs(b.flash_minus_trades) >= 0.005; });
      r(el, 'fln').textContent = x.signed ? (open.length ? open.length + (open.length === 1 ? ' book' : ' books') + ' where the flash differs from the trades' : 'flash agrees with the trades') : 'signed at ' + x.cut;
      open.forEach(function(b){ rows.push({what: 'Flash differs from the trades', book: b.book, amount: b.flash_minus_trades, by: '', appr: '', at: null, note: 'Trades changed after the sign-off', status: 'open',
        act: '<button type="button" class="btn" data-ja="frs" data-id="' + esc(b.book) + '">Restate</button>'}); });
      HG.table(r(el, 'fl'), {rows: rows, empty: 'The flash follows the trades until the desks sign it at ' + x.cut + '.', cols: [
        {k: 'what', label: 'Event'}, {k: 'act', label: '', fmt: function(a){ return a.act || ''; }}, {k: 'book', label: 'Book'}, {k: 'amount', label: 'USD', num: 2}, {k: 'by', label: 'By'}, {k: 'appr', label: 'Approved by'},
        {k: 'at', label: 'At', fmt: function(a){ return esc(HG.hm(a.at)); }}, {k: 'note', label: 'Comment'},
        {k: 'status', label: 'Status', fmt: function(a){ return B.badge(a.status); }}]});
    }).catch(function(e){ B.err(r(el, 'fl'), e); });
  }

  function render(el){
    var d = S.data; if (!d) return;
    var k = d.kpis;
    el.querySelector('[data-f="date"]').innerHTML = B.opt(d.dates.slice().reverse().map(function(x){ return [x, B.d(x) + (x === d.today ? ' (today)' : '')]; }), d.date);
    var tbSel = el.querySelector('[data-f="tbook"]');
    if (tbSel) tbSel.innerHTML = B.opt([['', 'All books']].concat(d.books.map(function(x){ return [x.book, x.book]; })), S.tbook);
    var u = el.querySelector('[data-f="user"]'); if (document.activeElement !== u) u.value = S.user;
    r(el, 'bat').textContent = 'The batch of the day posts at ' + d.batch_at + '; before that the day shows awaiting batch';
    HG.kpis(r(el, 'kpi'), [
      {label: 'Batch of today', value: k.batch, tone: k.batch === 'received' ? 'ok' : 'warn', sub: 'GLB' + d.today.slice(2, 4) + d.today.slice(5, 7) + d.today.slice(8, 10) + ' at ' + d.batch_at},
      {label: 'Books clean', value: k.clean + ' of ' + k.books, tone: k.clean === k.books ? 'ok' : (k.batch === 'received' ? 'bad' : '')},
      {label: 'Differences', value: k.differences, tone: k.differences ? 'bad' : 'ok'},
      {label: 'Signed', value: k.signed + ' of ' + k.books, tone: k.signed === k.books ? 'ok' : 'warn'},
      {label: 'Ready to sign', value: k.to_sign, tone: k.to_sign ? 'info' : ''},
      {label: 'Checklist', value: k.checklist_done + ' of ' + k.checklist, tone: k.checklist_done === k.checklist ? 'ok' : 'warn'}]);
    r(el, 'ckn').textContent = B.d(d.today);
    HG.table(r(el, 'ck'), {rows: d.checklist, onRow: function(c){ if (c.book) { S.sel = c.book; S.date = d.today; load(el); } }, cols: [
      {label: 'Step', fmt: function(c){ return esc(c.item); }}, {label: 'Status', fmt: function(c){ return B.badge(c.status === 'done' ? 'done' : c.status === 'break' ? 'break' : 'pending'); }},
      {label: 'Detail', fmt: function(c){ return esc(c.detail || ''); }}]});
    HG.table(r(el, 'bt'), {rows: d.batches, cols: [
      {label: 'Batch', fmt: function(b){ return b.report_id && b.status !== 'awaiting batch' ? HG.link('report', b.report_id, b.batch_id) : esc(b.batch_id); }},
      {label: 'Date', fmt: function(b){ return esc(B.d(b.posting_date)); }}, {k: 'lines', label: 'Lines', num: 0}, {k: 'dr', label: 'Debits, USD', num: 2},
      {k: 'cr', label: 'Credits, USD', num: 2}, {label: 'Status', fmt: function(b){ return B.badge(b.status); }},
      {label: 'Reports', fmt: function(b){ return b.status === 'awaiting batch' ? '' : B.links([b.recon_report && HG.link('report', b.recon_report, 'recon'), b.pnl_report && HG.link('report', b.pnl_report, 'P&L to GL'), b.balances_report && HG.link('report', b.balances_report, 'GL balances')]); }}]});
    r(el, 'n').textContent = B.d(d.date) + (d.batch_in ? '' : ', awaiting batch');
    var rows = d.books.slice().sort(function(a, b){ return (b.status === 'difference' || b.status === 'break after sign-off') - (a.status === 'difference' || a.status === 'break after sign-off'); });
    HG.table(r(el, 'list'), {key: 'book', rows: rows, selected: S.sel, fresh: S.fresh, onRow: function(x){ S.sel = x.book; render(el); detail(el, x.book); }, cols: [
      {k: 'book', label: 'Book'}, {k: 'desk', label: 'Desk'},
      {label: 'Recon', fmt: function(x){ return B.badge(x.recon_status) + (x.recon_breaks ? ' <span class="neg">' + B.money(x.recon_diff_usd) + '</span>' : ''); }},
      {k: 'flash_day', label: 'Flash, day', num: 2}, {k: 'gl_day', label: 'GL P&L, day', num: 2},
      {label: 'Diff, day', fmt: function(x){ return x.diff_day && Math.abs(x.diff_day) >= 0.005 ? '<span class="neg">' + B.money(x.diff_day) + '</span>' : (x.diff_day == null ? '' : '0.00'); }},
      {label: 'Diff, MTD', fmt: function(x){ return x.diff_mtd && Math.abs(x.diff_mtd) >= 0.005 ? '<span class="neg">' + B.money(x.diff_mtd) + '</span>' : (x.diff_mtd == null ? '' : '0.00'); }},
      {label: 'P&L to GL', fmt: function(x){ return B.badge(x.pnl_status); }},
      {label: 'Sign-off', fmt: function(x){ return B.badge(x.status) + (x.signed_by ? ' ' + esc(x.signed_by) : ''); }}]});
  }

  function detail(el, book, quiet){
    var box = r(el, 'det'), d = S.data;
    if (!quiet) box.innerHTML = '<div class="mut">Loading...</div>';
    HG.api('/api/gl/book', {book: book, date: d.date}).then(function(x){
      if (S.sel !== book) return;
      var v = x.view || {};
      var h = '<div class="bhead">' + B.badge(v.status || '') + ' <b>' + esc(book) + '</b> ' + esc(B.d(x.date)) + '</div>';
      if (x.pnl) h += HG.kv([['Flash, day', B.money(x.pnl.flash_day)], ['GL P&L, day', B.money(x.pnl.gl_day)], ['Difference, day', B.money(x.pnl.diff_day)],
        ['Flash, MTD', B.money(x.pnl.flash_mtd)], ['GL P&L, MTD', B.money(x.pnl.gl_mtd)], ['Difference, MTD', B.money(x.pnl.diff_mtd)], ['P&L to GL', B.badge(x.pnl.status)]]);
      h += '<div class="bsec">Sub-ledger to GL, by account and currency <span class="bsub">(click a row to drill down to trades)</span></div>';
      box.innerHTML = h + '<div data-x="rec"></div>';
      HG.table(box.querySelector('[data-x="rec"]'), {rows: x.recon, empty: 'No posting.',
        onRow: function(l){ openDrill(el, {account: l.account, book: book, ccy: l.ccy, date: x.date, scope: 'day'}); },
        cols: [
        {k: 'account', label: 'Account'}, {k: 'ccy', label: 'Ccy'}, {k: 'sl_txn', label: 'Sub-ledger, ccy', num: 2}, {k: 'gl_txn', label: 'GL, ccy', num: 2},
        {k: 'sl_usd', label: 'Sub-ledger, USD', num: 2}, {k: 'gl_usd', label: 'GL, USD', num: 2},
        {label: 'Diff, USD', fmt: function(l){ return l.diff_usd && Math.abs(l.diff_usd) >= 0.005 ? '<span class="neg">' + B.money(l.diff_usd) + '</span>' : (l.diff_usd == null ? '' : '0.00'); }},
        {label: 'Status', fmt: function(l){ return B.badge(l.status); }}]});
      var s = '';
      if (x.signoffs && x.signoffs.length) s += '<div class="bsec">Sign-offs</div>' + x.signoffs.map(function(a){ return '<div>' + esc(B.d(a.date) + ' ' + HG.hm(a.sim_ts) + ' signed by ' + a.user_name + (a.comment ? ': ' + a.comment : '')) + '</div>'; }).join('');
      if (x.date === d.today) {
        s += '<div class="bsec">Attestation</div>';
        if (v.can_sign) s += '<div class="hgform"><label>Comment</label><input data-a="comment" placeholder="Optional"></div><div class="bact"><button class="btn pri" data-a="sign">Sign off ' + esc(book) + '</button></div>' +
          '<div class="bnote">Signing as the name in the toolbar.</div>';
        else s += '<div class="bnote">' + esc(v.status === 'awaiting batch' ? 'Sign-off opens when the batch posts at ' + d.batch_at + '.' : v.status === 'signed' ? 'Signed by ' + v.signed_by + '.' :
          v.status === 'break after sign-off' ? 'Signed by ' + v.signed_by + ', but the book now has a difference.' : 'Sign-off is blocked while the book has a difference.') + '</div>';
      }
      if (x.gl_lines && x.gl_lines.length) s += '<div class="bsec">GL lines of the batch</div><div class="hgtw"><table class="hgt"><tbody>' + x.gl_lines.map(function(g){
        return '<tr><td class="l">' + esc(g.gl_line_id) + '</td><td class="l">' + esc(g.account + ' ' + g.account_name) + '</td><td class="l">' + esc(g.ccy) + '</td><td class="r">' + B.money(g.amount_txn) + '</td><td class="r">' + B.money(g.amount_usd) + '</td></tr>'; }).join('') + '</tbody></table></div>';
      box.insertAdjacentHTML('beforeend', s);
      var b = box.querySelector('button[data-a="sign"]');
      if (b) b.addEventListener('click', function(){
        if (!S.user.trim()) { HG.toast('Enter your name in the toolbar first', 'bad'); return; }
        b.disabled = true;
        var c = box.querySelector('[data-a="comment"]');
        HG.post('/api/gl/signoff', {book: book, user: S.user, comment: c ? c.value : ''}).then(function(){ HG.toast(book + ' signed off', 'ok'); load(el); })
          .catch(function(e){ b.disabled = false; HG.toast(e.message, 'bad'); });
      });
    }).catch(function(e){ B.err(box, e); });
  }

  var L = B.live({build: build, load: load, kinds: function(ev){ return ['gl', 'trade', 'amend', 'flash', 'recalc'].indexOf(ev.kind) >= 0; }});
  HG.register({id: ID, title: 'GL postings and close', group: 'Finance', order: 20, mount: L.mount, show: L.show, onEvent: L.onEvent, onClock: L.onClock});
  B.watch(ID, '/api/gl/summary');
})();
