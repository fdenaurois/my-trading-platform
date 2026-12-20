"""GL postings and close (stream B): journal batches, sub-ledger to GL reconciliation and P&L to GL attestation by book, live
on the clock, with the sign-off of each book and the close checklist of the day.

The GL batch of a day (gl_journal, one batch_id per posting date) posts at 18:30 that day: before 18:30 on 15 Dec the
day's books show 'awaiting batch'. Earlier days are history. The logic follows rptfmt.subledger_gl_recon and rptfmt.pnl_to_gl:
  recon       sub-ledger postings (ledger_postings) against GL lines, by book, account and currency, in currency and USD
  P&L to GL   the flash (day and month to date) against the GL P&L accounts (4xxx, sign reversed), by book
A book can be signed off for the day by a person only when the batch is in and the book has no difference. A signature
taken before an amendment that breaks the book shows as 'break after sign-off'.

Tables: gl_signoff (sign-offs: book, date, person, time, comment)."""
from datetime import date, datetime, time, timedelta
from .. import live
from ..operations import settle as S

TODAY = live.LIVE_DAY
BATCH_AT = time(18, 30)
MTD_BASE = date(2026, 11, 30)
EPS = 0.005


def init(store, reset):
    if reset:
        store.x('drop table if exists gl_signoff')
    store.x('create table if not exists gl_signoff (signoff_id integer, book varchar, date date, user_name varchar, comment varchar, sim_ts timestamp, real_ts timestamp)')
    have = store.q("select count(*) n from events where source = 'gl' and kind = 'gl' and ref_id = ?", [f'GLB{TODAY:%y%m%d}'])[0]['n']
    if not have:
        n = store.q('select count(*) n from gl_journal where posting_date = ?', [TODAY])[0]['n']
        live.emit(store, 'gl', f"GL journal batch GLB{TODAY:%y%m%d} posted ({n} lines)", sim_ts=datetime.combine(TODAY, BATCH_AT), source='gl',
                  ref_type='batch', ref_id=f'GLB{TODAY:%y%m%d}')


def on_rewind(store, at):
    store.x('delete from gl_signoff where sim_ts > ?', [at])


def batch_in(d, now):
    return d < TODAY or now >= datetime.combine(TODAY, BATCH_AT)


def dates(store):
    return [S.todate(r['d']) for r in store.q('select distinct posting_date d from gl_journal union select distinct date from ledger_postings where date >= ? order by 1', [date(2026, 12, 1)])]


def batches(store, now):
    rows = store.q("""select batch_id, posting_date, count(*) lines, count(distinct book) books, round(sum(case when amount_usd > 0 then amount_usd else 0 end), 2) dr,
                             round(-sum(case when amount_usd < 0 then amount_usd else 0 end), 2) cr from gl_journal where batch_id like 'GLB%' group by 1, 2 order by 2 desc""")
    rep = {(S.todate(r['date']), r['report_type']): r['report_id'] for r in store.q("select report_id, date, report_type from reports where report_type in ('gl_journal', 'subledger_gl_recon', 'pnl_to_gl', 'trial_balance', 'gl_balances')")}
    out = []
    for r in rows:
        d = S.todate(r['posting_date'])
        vis = batch_in(d, now)
        r['received_at'] = datetime.combine(d, BATCH_AT)
        r['status'] = ('received' if abs(r['dr'] - r['cr']) < EPS else 'out of balance') if vis else 'awaiting batch'
        r['diff'] = round(r['dr'] - r['cr'], 2)
        if not vis:
            r['lines'] = r['books'] = None
            r['dr'] = r['cr'] = r['diff'] = None
        r['report_id'] = rep.get((d, 'gl_journal'))
        r['recon_report'] = rep.get((d, 'subledger_gl_recon'))
        r['pnl_report'] = rep.get((d, 'pnl_to_gl'))
        r['balances_report'] = rep.get((d, 'gl_balances'))
        out.append(r)
    return out


def recon_lines(store, d, now):
    """rptfmt.subledger_gl_recon, with the GL side empty while the batch is not in and live trades counted once booked."""
    hm = now.strftime('%H:%M')
    gl_in = batch_in(d, now)
    rows = store.q(f"""with s as (select l.book, l.account, l.ccy, round(sum(l.amount_txn), 2) sl_txn, round(sum(l.amount_usd), 2) sl_usd
                                  from ledger_postings l left join trades t on t.trade_id = l.trade_id
                                  where l.date = ? and (t.trade_id is null or {live.vis_trade('t')}) group by all),
                           g as (select book, account, ccy, round(sum(amount_txn), 2) gl_txn, round(sum(amount_usd), 2) gl_usd from gl_journal
                                  where posting_date = ? and ? group by all)
                       select coalesce(s.book, g.book) book, coalesce(s.account, g.account) account, coalesce(s.ccy, g.ccy) ccy,
                              coalesce(sl_txn, 0) sl_txn, coalesce(gl_txn, 0) gl_txn, coalesce(sl_usd, 0) sl_usd, coalesce(gl_usd, 0) gl_usd
                       from s full outer join g on s.book = g.book and s.account = g.account and s.ccy = g.ccy order by 1, 2, 3""", [d, hm, d, gl_in])
    for r in rows:
        r['diff_usd'] = round(r['sl_usd'] - r['gl_usd'], 2)
        r['diff_txn'] = round(r['sl_txn'] - r['gl_txn'], 2)
        r['status'] = 'awaiting batch' if not gl_in else ('matched' if abs(r['diff_usd']) < EPS and abs(r['diff_txn']) < EPS else 'break')
        if not gl_in:
            r['gl_txn'] = r['gl_usd'] = r['diff_txn'] = r['diff_usd'] = None
    return rows


def pnl_lines(store, d, now):
    """rptfmt.pnl_to_gl: the flash against the GL P&L accounts; the GL day is empty while the batch is not in."""
    gl_in = batch_in(d, now)
    rows = store.q("""with f as (select book, total, mtd from flash where date = ?),
                          g as (select book, -round(sum(case when posting_date = ? then amount_usd else 0 end), 2) gl_day,
                                       -round(sum(amount_usd), 2) gl_mtd from gl_journal
                                 where account like '4%' and posting_date <= ? and posting_date > ? and (posting_date < ? or ?) group by book)
                      select coalesce(f.book, g.book) book, coalesce(f.total, 0) flash_day, coalesce(g.gl_day, 0) gl_day,
                             coalesce(f.mtd, 0) flash_mtd, coalesce(g.gl_mtd, 0) gl_mtd
                      from f full outer join g on f.book = g.book order by 1""", [d, d, d, MTD_BASE, d, gl_in])
    for r in rows:
        r['diff_day'] = round(r['flash_day'] - r['gl_day'], 2)
        r['diff_mtd'] = round(r['flash_mtd'] - r['gl_mtd'], 2)
        r['status'] = 'awaiting batch' if not gl_in else ('attested' if abs(r['diff_day']) < EPS and abs(r['diff_mtd']) < EPS else 'exception')
        if not gl_in:
            r['gl_day'] = r['diff_day'] = r['gl_mtd'] = r['diff_mtd'] = None
    return rows


def signoffs(store, d):
    out = {}
    for s in store.q('select * from gl_signoff where date = ? order by sim_ts, signoff_id', [d]):
        out[s['book']] = s
    return out


def books_view(store, d, now):
    rec = recon_lines(store, d, now)
    pnl = pnl_lines(store, d, now)
    sig = signoffs(store, d)
    gl_in = batch_in(d, now)
    names = sorted({r['book'] for r in rec} | {r['book'] for r in pnl})
    desk = {r['book_id']: r['desk'] for r in store.q('select book_id, desk from ref_books')}
    out = []
    for b in names:
        rr = [r for r in rec if r['book'] == b]
        pp = next((r for r in pnl if r['book'] == b), None)
        rbreaks = [r for r in rr if r['status'] == 'break']
        recon_diff = round(sum(abs(r['diff_usd']) for r in rbreaks), 2)
        pnl_diff = round(abs(pp['diff_day']) + abs(pp['diff_mtd']), 2) if pp and pp['status'] == 'exception' else 0.0
        clean = gl_in and not rbreaks and not (pp and pp['status'] == 'exception')
        s = sig.get(b)
        if not gl_in:
            st = 'awaiting batch'
        elif s and clean:
            st = 'signed'
        elif s:
            st = 'break after sign-off'
        elif clean:
            st = 'ready to sign'
        else:
            st = 'difference'
        out.append(dict(book=b, desk=desk.get(b), lines=len(rr), recon_breaks=len(rbreaks), recon_diff_usd=recon_diff,
                        recon_status='awaiting batch' if not gl_in else ('break' if rbreaks else 'matched'),
                        flash_day=pp['flash_day'] if pp else 0.0, gl_day=pp['gl_day'] if pp else 0.0, diff_day=pp['diff_day'] if pp else 0.0,
                        flash_mtd=pp['flash_mtd'] if pp else 0.0, gl_mtd=pp['gl_mtd'] if pp else 0.0, diff_mtd=pp['diff_mtd'] if pp else 0.0,
                        pnl_status=pp['status'] if pp else ('awaiting batch' if not gl_in else 'attested'), pnl_diff=pnl_diff,
                        clean=clean, status=st, signed_by=s['user_name'] if s else None, signed_at=s['sim_ts'] if s else None,
                        comment=s['comment'] if s else None, can_sign=(d == TODAY and clean and not s)))
    return out


def checklist(store, now, bv=None, bt=None):
    d = TODAY
    bv = bv if bv is not None else books_view(store, d, now)
    bt = bt if bt is not None else batches(store, now)
    b = next((x for x in bt if S.todate(x['posting_date']) == d), None)
    gl_in = batch_in(d, now)
    items = [dict(item=f'GL batch GLB{d:%y%m%d} received (18:30)', status=('done' if gl_in and b else 'pending'), detail=(f"{b['lines']} lines" if gl_in and b else 'posts at 18:30')),
             dict(item='Batch balances (debits equal credits, USD)', status=('pending' if not gl_in else ('done' if b and abs(b['diff'] or 0) < EPS else 'break')),
                  detail=(f"difference USD {b['diff']:,.2f}" if gl_in and b else '')),
             dict(item='Sub-ledger to GL reconciliation clean, all books', status=('pending' if not gl_in else ('done' if all(x['recon_status'] == 'matched' for x in bv) else 'break')),
                  detail=f"{sum(1 for x in bv if x['recon_status'] == 'break')} book(s) with a difference" if gl_in else ''),
             dict(item='P&L to GL clean, all books', status=('pending' if not gl_in else ('done' if all(x['pnl_status'] == 'attested' for x in bv) else 'break')),
                  detail=f"{sum(1 for x in bv if x['pnl_status'] == 'exception')} book(s) with a difference" if gl_in else '')]
    for x in bv:
        items.append(dict(item=f"Attestation signed: {x['book']}", book=x['book'],
                          status=('done' if x['status'] == 'signed' else 'break' if x['status'] in ('difference', 'break after sign-off') else 'pending'),
                          detail=(f"{x['signed_by']} at {S.tots(x['signed_at']):%H:%M}" if x['signed_by'] else x['status'])))
    return items


def r_list(app, a):
    st = app.store
    now = live.now(st)
    d = S.todate(a.get('date')) if a.get('date') else TODAY
    bv = books_view(st, d, now)
    bt = batches(st, now)
    tb = books_view(st, TODAY, now) if d != TODAY else bv
    ck = checklist(st, now, tb, bt)
    k = dict(batch=('received' if batch_in(TODAY, now) else 'awaiting batch'), books=len(tb), clean=sum(1 for x in tb if x['clean']),
             differences=sum(1 for x in tb if x['status'] in ('difference', 'break after sign-off')), signed=sum(1 for x in tb if x['status'] == 'signed'),
             to_sign=sum(1 for x in tb if x['status'] == 'ready to sign'), checklist_done=sum(1 for c in ck if c['status'] == 'done'), checklist=len(ck))
    return dict(now=now, today=TODAY, date=d, dates=dates(st), batch_at=BATCH_AT.strftime('%H:%M'), batches=bt, books=bv, checklist=ck, kpis=k,
                batch_in=batch_in(d, now))


def r_book(app, a):
    st = app.store
    now = live.now(st)
    d = S.todate(a.get('date')) if a.get('date') else TODAY
    b = a['book']
    rec = [r for r in recon_lines(st, d, now) if r['book'] == b]
    pnl = next((r for r in pnl_lines(st, d, now) if r['book'] == b), None)
    hist = st.q('select * from gl_signoff where book = ? order by sim_ts', [b])
    gl = st.q('select gl_line_id, batch_id, account, account_name, ccy, amount_txn, amount_usd from gl_journal where book = ? and posting_date = ? order by gl_line_id',
              [b, d]) if batch_in(d, now) else []
    return dict(book=b, date=d, recon=rec, pnl=pnl, signoffs=hist, gl_lines=gl, view=next((x for x in books_view(st, d, now) if x['book'] == b), None))


def r_signoff(app, body):
    st = app.store
    now = live.now(st)
    b = body.get('book')
    user = (body.get('user') or '').strip()
    if not user:
        raise ValueError('the sign-off needs the name of the person signing')
    v = next((x for x in books_view(st, TODAY, now) if x['book'] == b), None)
    if v is None:
        raise KeyError(b)
    if not batch_in(TODAY, now):
        raise ValueError(f'the GL batch of {TODAY} posts at {BATCH_AT:%H:%M}: nothing to sign yet')
    if not v['clean']:
        raise ValueError(f"book {b} has a difference (recon {v['recon_status']}, P&L to GL {v['pnl_status']}): sign-off refused")
    if v['signed_by']:
        raise ValueError(f"book {b} is already signed by {v['signed_by']}")
    sid = st.q('select coalesce(max(signoff_id), 0) + 1 n from gl_signoff')[0]['n']
    st.x('insert into gl_signoff values (?, ?, ?, ?, ?, ?, ?)', [sid, b, TODAY, user, body.get('comment') or '', now, datetime.now()])
    live.emit(st, 'gl', f"P&L to GL attestation signed: {b} by {user}", sim_ts=now, source='gl', ref_type='book', ref_id=b,
              detail={'user': user, 'date': str(TODAY)})
    return dict(ok=True, book=b, user=user, at=now)


def open_breaks(store, now):
    out = []
    fin = 'Finance, product control'
    for d in dates(store):
        if not batch_in(d, now):
            continue
        for x in books_view(store, d, now):
            opened = datetime.combine(d, BATCH_AT)
            if x['recon_status'] == 'break':
                out.append(dict(source='gl', kind='GL difference', ref_type='book', ref_id=f"{x['book']}|{d}", trade_id=None, severity='high', opened_at=opened,
                                due_at=opened + timedelta(minutes=30), owner=fin, amount_usd=x['recon_diff_usd'], ccy='USD',
                                title=f"Sub-ledger to GL difference, {x['book']} {d}: USD {x['recon_diff_usd']:,.2f}",
                                detail=f"{x['recon_breaks']} line(s) by account and currency do not agree."))
            if x['pnl_status'] == 'exception':
                out.append(dict(source='gl', kind='P&L to GL difference', ref_type='book', ref_id=f"{x['book']}|{d}|pnl", trade_id=None, severity='high', opened_at=opened,
                                due_at=opened + timedelta(minutes=30), owner=fin, amount_usd=abs(x['diff_day']) or abs(x['diff_mtd']), ccy='USD',
                                title=f"P&L to GL difference, {x['book']} {d}: day {x['diff_day']:,.2f}, MTD {x['diff_mtd']:,.2f}",
                                detail=f"Flash day {x['flash_day']:,.2f} against GL {x['gl_day']:,.2f}; MTD {x['flash_mtd']:,.2f} against {x['gl_mtd']:,.2f}."))
            if d == TODAY and x['status'] in ('ready to sign', 'difference', 'break after sign-off'):
                out.append(dict(source='gl', kind='book not signed' if x['status'] != 'break after sign-off' else 'signed book now broken', ref_type='book',
                                ref_id=f"{x['book']}|{d}|sign", trade_id=None, severity='medium' if x['status'] == 'ready to sign' else 'high', opened_at=opened,
                                due_at=datetime.combine(d, time(19, 0)), owner=fin, amount_usd=None, ccy='USD',
                                title=f"P&L to GL attestation not signed: {x['book']}" if x['status'] != 'break after sign-off' else f"Signed book now has a difference: {x['book']}",
                                detail=f"Status {x['status']}."))
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    ex = open_breaks(app.store, live.now(app.store))
    hi = any(e['severity'] == 'high' for e in ex)
    return dict(count=len(ex), tone='bad' if hi else ('warn' if ex else 'ok'))


def r_taccounts(app, a):
    st = app.store
    now = live.now(st)
    d = S.todate(a.get('date')) if a.get('date') else TODAY
    book = (a.get('book') or '').strip()
    scope = (a.get('scope') or 'day').strip()
    gl_in = batch_in(d, now)
    if scope == 'day' and not gl_in:
        return dict(date=d, book=book, scope=scope, batch_in=False, accounts=[], total_dr=0.0, total_cr=0.0)
    w, p = [], []
    if scope == 'mtd':
        max_d = d if gl_in else (d - timedelta(days=1))
        w.append('posting_date > ? and posting_date <= ?')
        p += [MTD_BASE, max_d]
    else:
        w.append('posting_date = ?')
        p.append(d)
    if book:
        w.append('book = ?')
        p.append(book)
    lines = st.q('select gl_line_id, batch_id, posting_date, book, account, account_name, ccy, amount_txn, amount_usd '
                 'from gl_journal where ' + ' and '.join(w) + ' order by account, posting_date, gl_line_id', p)
    has_ob = bool(st.q("select 1 from information_schema.tables where table_name = 'gl_opening'"))
    ob_map = {}
    if has_ob:
        ow = ['book = ?'] if book else []
        op = [book] if book else []
        for r in st.q('select account, any_value(account_name) account_name, round(sum(balance_usd), 2) bal from gl_opening' +
                      (' where ' + ' and '.join(ow) if ow else '') + ' group by account', op):
            ob_map[r['account']] = (r['account_name'], r['bal'])
    accts = {}
    for l in lines:
        acc = l['account']
        entry = accts.setdefault(acc, dict(account=acc, account_name=l['account_name'], opening_usd=ob_map.get(acc, ('', 0.0))[1] if scope == 'mtd' else 0.0,
                                           debits=[], credits=[], total_dr=0.0, total_cr=0.0))
        amt = float(l['amount_usd'])
        item = dict(gl_line_id=l['gl_line_id'], posting_date=l['posting_date'], book=l['book'], ccy=l['ccy'],
                    amount_txn=abs(float(l['amount_txn'])), amount_usd=abs(amt))
        if amt >= 0:
            entry['debits'].append(item)
            entry['total_dr'] = round(entry['total_dr'] + amt, 2)
        else:
            entry['credits'].append(item)
            entry['total_cr'] = round(entry['total_cr'] - amt, 2)
    out = []
    for acc in sorted(accts):
        e = accts[acc]
        e['net_usd'] = round(e['opening_usd'] + e['total_dr'] - e['total_cr'], 2)
        e['bal_side'] = 'Dr' if e['net_usd'] > 0 else ('Cr' if e['net_usd'] < 0 else 'Flat')
        out.append(e)
    return dict(date=d, book=book, scope=scope, batch_in=gl_in, accounts=out,
                total_dr=round(sum(x['total_dr'] for x in out), 2), total_cr=round(sum(x['total_cr'] for x in out), 2))


def r_drilldown(app, a):
    st = app.store
    now = live.now(st)
    d = S.todate(a.get('date')) if a.get('date') else TODAY
    scope = (a.get('scope') or 'day').strip()
    book = (a.get('book') or '').strip()
    account = (a.get('account') or '').strip()
    ccy = (a.get('ccy') or '').strip()
    gl_in = batch_in(d, now)
    w, p = [], []
    if scope == 'mtd':
        max_d = d if gl_in else (d - timedelta(days=1))
        w.append('p.date > ? and p.date <= ?')
        p += [MTD_BASE, max_d]
    else:
        w.append('p.date = ?')
        p.append(d)
    if book:
        w.append('p.book = ?')
        p.append(book)
    if account:
        w.append('p.account = ?')
        p.append(account)
    if ccy:
        w.append('p.ccy = ?')
        p.append(ccy)
    rows = st.q("""select p.line_id, p.posting_id, p.date, p.book, p.trade_id, p.account, p.account_name,
                          p.dr_cr, p.ccy, p.amount_txn, p.amount_usd, p.description,
                          t.product, t.instrument, t.cpty_name
                   from ledger_postings p
                   left join trades t on t.trade_id = p.trade_id
                   where """ + ' and '.join(w) + ' order by p.date desc, p.trade_id, p.line_id', p)
    by_t = {}
    tot_dr = tot_cr = 0.0
    for r in rows:
        tid = r['trade_id'] or '(unallocated)'
        e = by_t.setdefault(tid, dict(trade_id=r['trade_id'], book=r['book'], product=r['product'] or '',
                                      instrument=r['instrument'] or '', cpty_name=r['cpty_name'] or '',
                                      lines=0, dr_usd=0.0, cr_usd=0.0, net_usd=0.0))
        amt = float(r['amount_usd'])
        e['lines'] += 1
        if amt >= 0:
            e['dr_usd'] = round(e['dr_usd'] + amt, 2)
            tot_dr = round(tot_dr + amt, 2)
        else:
            e['cr_usd'] = round(e['cr_usd'] - amt, 2)
            tot_cr = round(tot_cr - amt, 2)
        e['net_usd'] = round(e['net_usd'] + amt, 2)
    trades = sorted(by_t.values(), key=lambda x: abs(x['net_usd']), reverse=True)
    return dict(date=d, scope=scope, book=book, account=account, ccy=ccy,
                account_name=rows[0]['account_name'] if rows else '',
                by_trade=trades, lines=rows, count=len(rows), trade_count=len(trades),
                total_dr=tot_dr, total_cr=tot_cr, net_usd=round(tot_dr - tot_cr, 2))


ROUTES = {'GET /api/gl/list': r_list, 'GET /api/gl/book': r_book, 'GET /api/gl/taccounts': r_taccounts,
          'GET /api/gl/drilldown': r_drilldown, 'GET /api/gl/summary': r_summary, 'POST /api/gl/signoff': r_signoff}
