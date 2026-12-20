"""Nostro reconciliation, the work of the day: two scripted breaks, files from the bank and from counterparties, and the
resolution of a break (cause, proposal, decision by the team that owns it).

Who decides a resolution:
  write_off        the difference is written off to bank charges        Finance
  return_funds     money received in error goes back to the sender      Payments operations
  claim            the shortfall is claimed from the counterparty        Operations
  correct_booking  our booking is wrong and is corrected                 Operations
  wait             the cash is expected later; chase and keep open       Operations
The decision is taken by another person than the one who proposed. An approved proposal resolves the break (a proposal to
wait keeps it open).

What an approval posts (on the live day, in the book of the trade, to the trading sub-ledger and to the GL batch of the day,
so the two stay equal; the adjustment journal is not used because it writes to the GL alone):
  write_off     the difference between the nostro and 6100 Bank charges and fees
  return_funds  the receipt between the nostro and 2300 Unidentified receipts; then the return between 2300 and the nostro,
                a payment to the sender's agent (pacs.008, with the UETR of the receipt in its reference) and its debit on the
                statement of the day (18:30)
The reconciliation shows the first two on the line of the break, on the day of the break; the return is a line of its own
on the live day, awaiting the statement until 18:30 and matched then. A claim, a booking correction or a wait posts nothing.

Scripted breaks (off with HG_DAY_ISSUES=0), both on the USD statement of 14 Dec, open from the start of the day.
GET /api/recon/issues?answer_key=1 gives the cause, the expected outcome and the open or closed state of each.
  RB-1  E000065  receipt from Ashcombe Capital LP USD 35.00 short: a charge deducted on the way (under the write-off limit)
  RB-2  E900001  USD 11,096,600.00 received a second time from Garrick Life Assurance plc: a duplicate payment, to return

Files: a file placed in <project>/inbox/recon/ is received as a reconciliation file (RF-01, RF-02 ...) at the time of the
clock and moves to inbox/_received/recon/. It is linked to the open break whose UETR, reference or statement entry it names;
a file that names none is linked by hand.

Routes
  GET  /api/recon/issues[?answer_key=1]
  GET  /api/recon/case?id=<row id>        the break with its files and proposals
  GET  /api/recon/files[?unlinked=1]      GET /api/recon/file?id=
  POST /api/recon/file/link               {file_id, row_id, actor}
  POST /api/recon/propose                 {row_id, cause, resolution, amount, reason, actor}
  POST /api/recon/decide                  {prop_id, decision: approve|reject, note, actor}   (not the proposer)

Tables: recon_script, recon_files, recon_props, recon_cash (nostro effect of an approval), recon_posted (rows written elsewhere)."""
import os, re, json, uuid, time as _time, mimetypes
from datetime import date, datetime
from .. import live

D = live.LIVE_DAY
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
FOLDER = 'recon'
MAX_UPLOAD = 10 * 1024 * 1024
WRITE_OFF_LIMIT = 50.0              # in the currency of the account; illustrative policy
RES = {'write_off': ('Written off to bank charges', 'Finance'), 'return_funds': ('Funds returned to the sender', 'Payments operations'),
       'claim': ('Claimed from the counterparty', 'Operations'), 'correct_booking': ('Booking corrected', 'Operations'), 'wait': ('Awaiting the cash', 'Operations')}
ROW1, ROW2 = '026099998|2026-12-14|E000065', '026099998|2026-12-14|E900001'
DUP_UETR = '6c1d7e52-9b3a-4f0e-8a44-2e7d91c0b5f3'


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def init(store, reset=False):
    if reset:
        for t in ('recon_script', 'recon_files', 'recon_props', 'recon_cash', 'recon_posted'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists recon_script (step varchar, done_at timestamp)')
    store.x("""create table if not exists recon_files (file_id varchar, row_id varchar, title varchar, sender varchar, received_at timestamp, body varchar,
               file_name varchar, mime varchar, path varchar, size_bytes bigint, linked_by varchar, linked_at timestamp)""")
    store.x("""create table if not exists recon_props (prop_id varchar, row_id varchar, cause varchar, resolution varchar, team varchar, amount double, ccy varchar,
               reason varchar, proposed_by varchar, proposed_at timestamp, status varchar, decided_by varchar, decided_at timestamp, note varchar)""")
    store.x("""create table if not exists recon_cash (prop_id varchar, row_id varchar, role varchar, ccy varchar, amount double, line_id varchar, key_trade varchar,
               key_ref varchar, alloc_day date, uetr varchar, e2e varchar, msg_id varchar, entry_id varchar, cpty varchar, descr varchar, posted_at timestamp)""")
    store.x('create table if not exists recon_posted (prop_id varchar, tbl varchar, id varchar, posted_at timestamp)')
    seed(store)


def seed(store):
    """Plant the two breaks on the statement of 14 Dec. Safe to call again: it runs once per working copy."""
    if not issues_on() or store.q("select 1 from recon_script where step = 'seeded'"):
        return
    e1 = store.q("select * from statement_entries where entry_id = 'E000065'")
    e2 = store.q("select * from statement_entries where entry_id = 'E000066'")
    if not e1 or not e2:
        return
    # RB-1: USD 35.00 deducted from the receipt
    store.x("update statement_entries set amount = amount - 35.00 where entry_id = 'E000065'")
    # RB-2: the same payment received a second time
    d = dict(e2[0])
    n = store.q('select coalesce(max(entry_no), 0) + 1 n from statement_entries where statement_id = ?', [d['statement_id']])[0]['n']
    d.update(entry_id='E900001', entry_no=n, acct_svcr_ref='FW-1214-20511', uetr=DUP_UETR)
    cols = list(d.keys())
    store.x(f"insert into statement_entries ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [d[c] for c in cols])
    store.x("insert into recon_script values ('seeded', ?)", [datetime.now()])


# ---------------------------------------------------------------- the break rows
def _rows(store, now):
    from . import nostro as N
    return N.recon(store, now)[3]


def _row(store, row_id, now):
    r = next((x for x in _rows(store, now) if x['row_id'] == row_id), None)
    if r is None:
        raise KeyError(row_id)
    return r


def overlay(store, rows, now):
    """Called by the reconciliation: an approved resolution closes the break; a pending proposal shows on the line."""
    if not _has(store, 'recon_props'):
        return
    props = {}
    for p in store.q('select * from recon_props where proposed_at <= ? order by prop_id', [now]):
        props.setdefault(p['row_id'], []).append(p)
    rec = {c['row_id']: c for c in cash(store, now) if c['role'] == 'recognize'}
    for r in rows:
        c = rec.get(r['row_id'])
        if c:
            r['ledger_amount'], r['ledger_lines'] = round(c['amount'], 2), [c['line_id']]
        ps = props.get(r['row_id'])
        if not ps:
            continue
        r['proposals'] = len(ps)
        ok = [p for p in ps if p['status'] == 'approved' and p['resolution'] != 'wait' and p['decided_at'] <= now]
        if ok and r['status'] != 'matched':
            r['was'] = r['status']
            r['status'] = 'resolved'
            r['resolution'] = f"{RES[ok[-1]['resolution']][0]}, approved by {ok[-1]['decided_by']}"
            r['age'] = None
        elif any(p['status'] == 'pending' for p in ps):
            r['pending'] = True


# ---------------------------------------------------------------- what an approval posts
ACCT = {'6100': 'Bank charges and fees', '2300': 'Unidentified receipts'}
TAG = 'Cash operations'


def _usd(store, ccy, amt):
    if ccy == 'USD':
        return round(amt, 2)
    from . import settle as S
    return round(amt * float(S.usd_rates(store).get(ccy, 1.0)), 2)


def _book(store, r, rows):
    tid = r.get('trade_id')
    if not tid and r.get('ref'):                      # an unexpected entry: the trade of another line with the same reference
        tid = next((x.get('trade_id') for x in rows if x.get('trade_id') and x.get('ref') == r['ref']), None)
    b = store.q('select book from trades where trade_id = ?', [tid]) if tid else []
    return (b[0]['book'] if b else store.q('select book_id from ref_books order by 1 limit 1')[0]['book_id']), tid


def _double(store, pid, book, ccy, nostro_amt, contra, descr, tag, now):
    """One balanced posting on the live day: the nostro and its contra, in the sub-ledger and in the GL batch of the day.
    Returns the line id of the nostro line."""
    bk = store.q('select entity_id, cost_center from ref_books where book_id = ?', [book])[0]
    nostro = store.q('select ledger_account from ref_accounts where ccy = ?', [ccy])[0]['ledger_account']
    names = dict(ACCT)
    names[nostro] = f'Nostro {ccy}'
    usd = _usd(store, ccy, nostro_amt)
    n0 = store.q("select coalesce(max(try_cast(substr(line_id, 2) as integer)), 0) s from ledger_postings")[0]['s']
    g0 = store.q("select coalesce(max(try_cast(substr(gl_line_id, 2) as integer)), 0) s from gl_journal")[0]['s']
    post_id = f"CO{D:%y%m%d}-{pid.replace('-', '')}-{tag}"
    first = None
    for i, (acct, txn, u) in enumerate(((nostro, nostro_amt, usd), (contra, -nostro_amt, -usd)), 1):
        lid, gid = f'L{n0 + i:07d}', f'G{g0 + i:07d}'
        first = first or lid
        store.x('insert into ledger_postings (line_id, posting_id, date, book, trade_id, account, account_name, dr_cr, ccy, amount_txn, amount_usd, description) '
                'values (?, ?, ?, ?, null, ?, ?, ?, ?, ?, ?, ?)', [lid, post_id, D, book, acct, names[acct], 'Dr' if txn > 0 else 'Cr', ccy, round(txn, 2), u, descr])
        store.x('insert into gl_journal (gl_line_id, batch_id, posting_date, entity_id, book, cost_center, account, account_name, ccy, amount_txn, amount_usd, source) '
                'values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [gid, f'GLB{D:%y%m%d}', D, bk['entity_id'], book, bk['cost_center'], acct, names[acct], ccy, round(txn, 2), u, 'Trading sub-ledger'])
        store.x('insert into recon_posted values (?, ?, ?, ?)', [pid, 'ledger_postings', lid, now])
        store.x('insert into recon_posted values (?, ?, ?, ?)', [pid, 'gl_journal', gid, now])
    return first


def post_resolution(store, p, r, rows, now):
    """Write what an approved proposal means for the cash account. r is the reconciliation line before the approval."""
    pid, ccy, en = p['prop_id'], r['ccy'], r['entry']
    book, tid = _book(store, r, rows)
    out = []
    if p['resolution'] == 'write_off' and r.get('exp') and en:
        diff = round(r['stmt_amount'] - r['exp_amount'], 2)
        d = f"{TAG}, prior day item: difference on {en['entry_id']} written off to bank charges ({pid})"
        lid = _double(store, pid, book, ccy, diff, '6100', d, 'W', now)
        store.x('insert into recon_cash values (?, ?, ?, ?, ?, ?, ?, ?, ?, null, null, null, ?, null, ?, ?)',
                [pid, r['row_id'], 'adjust', ccy, diff, lid, r['exp']['ledger_key'][1], None, r['day'], en['entry_id'], d, now])
        out.append(f"{ccy} {abs(diff):,.2f} posted between the nostro and 6100 Bank charges and fees, book {book}")
    elif p['resolution'] == 'return_funds' and en and r.get('exp') is None and r['stmt_amount'] > 0:
        amt = round(r['stmt_amount'], 2)
        cpty = re.sub(r'^(From|To)\s+', '', en.get('info') or '').strip() or 'the sender'
        d1 = f"{TAG}, prior day item: receipt {en['entry_id']} with no expected cash, held to return ({pid})"
        l1 = _double(store, pid, book, ccy, amt, '2300', d1, 'R', now)
        store.x('insert into recon_cash values (?, ?, ?, ?, ?, ?, null, ?, ?, null, null, null, ?, ?, ?, ?)',
                [pid, r['row_id'], 'recognize', ccy, amt, l1, en['entry_id'], r['day'], en['entry_id'], cpty, d1, now])
        key = f"RTN-{pid}"
        uetr = str(uuid.uuid5(uuid.NAMESPACE_URL, f"hargrove/{key}/{en['entry_id']}"))
        d2 = f"{TAG}: return of funds to {cpty} ({pid})"
        l2 = _double(store, pid, book, ccy, -amt, '2300', d2, 'P', now)
        acct = store.q('select * from ref_accounts where account_id = ?', [r['account_id']])[0]
        mid = f"M9{store.q('select count(*) n from recon_cash')[0]['n'] + 1:05d}"
        tpl = store.q("select * from messages where msg_type like 'pacs.008%' and direction = 'out' and ccy = ? order by sent_at desc limit 1", [ccy])
        if not tpl:
            tpl = store.q("select * from messages where msg_type like 'pacs.008%' and direction = 'out' order by sent_at desc limit 1")
        m = dict(tpl[0])
        f = json.loads(m.get('fields_json') or '{}')
        f.update(kind='return of funds', purpose='RETN', rail=acct['rail'], dbtr='Hargrove Bank, N.A.', cdtr=cpty, cdtr_lei=None, cdtr_bic='',
                 original_uetr=en['uetr'], original_end_to_end_id=en['end_to_end_id'], reason='Duplicate or unexpected receipt, returned on request')
        m.update(trade_id=None, event='payment', step=f"Return {ccy} {amt:,.2f}", direction='out', receiver=en['counterparty_agent'], sent_at=now, status='Sent',
                 reference=f"HRGV{D:%Y%m%d}{key.replace('-', '')}", value_date=D, ccy=ccy, amount=amt, msg_id=mid, flow_id=key, related_ref=en['uetr'],
                 account_agent=en['counterparty_agent'], account=None, cpty_agent=acct['servicer_bic'], end_to_end_id=key, uetr=uetr,
                 payment_ref=f"Return of {en['end_to_end_id']}, UETR {en['uetr']}", fields_json=json.dumps(f))
        cols = list(m.keys())
        store.x(f"insert into messages ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [m[c] for c in cols])
        store.x('insert into recon_posted values (?, ?, ?, ?)', [pid, 'messages', mid, now])
        st = store.q("select msg_id, reference from messages where msg_type like 'camt.053%' and account = ? and value_date = ?", [r['account_id'], D])
        eid = None
        if st:
            eid = f"E9{store.q('select count(*) n from recon_cash')[0]['n'] + 1:05d}"
            no = store.q('select coalesce(max(entry_no), 0) + 1 n from statement_entries where msg_id = ?', [st[0]['msg_id']])[0]['n']
            e2 = dict(en)
            e2.update(entry_id=eid, msg_id=st[0]['msg_id'], statement_id=st[0]['reference'], entry_no=no, booking_date=D, value_date=D, amount=amt, cdt_dbt='DBIT',
                      acct_svcr_ref=f"RTN-{D:%m%d}-{no:05d}", end_to_end_id=key, uetr=uetr, bank_tx_code='PMNT / ICDT / ESCT', info=f"To {cpty}, return of funds")
            cols = list(e2.keys())
            store.x(f"insert into statement_entries ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [e2[c] for c in cols])
            store.x('insert into recon_posted values (?, ?, ?, ?)', [pid, 'statement_entries', eid, now])
        store.x('insert into recon_cash values (?, ?, ?, ?, ?, ?, null, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [pid, r['row_id'], 'return', ccy, -amt, l2, key, D, uetr, key, mid, eid, cpty, d2, now])
        out.append(f"{ccy} {amt:,.2f} held on 2300 Unidentified receipts and returned to {cpty}: payment {mid}, book {book}")
    for t in out:
        live.emit(store, 'recon', f"Nostro break {r['row_id'].split('|')[-1]}: {t}", sim_ts=now, source='nostro', ref_type='nostro_line', ref_id=r['row_id'],
                  detail={'prop': pid})
    return out


def cash(store, now, row_id=None):
    if not _has(store, 'recon_cash'):
        return []
    w, p = ('', [now]) if not row_id else (' and row_id = ?', [now, row_id])
    return store.q(f'select * from recon_cash where posted_at <= ?{w} order by posted_at, role', p)


def expected(store, now):
    """Called by the reconciliation: the return payments, as expected cash of the live day."""
    return [dict(kind='payment', key=c['key_ref'], trade_id=None, ccy=c['ccy'], value_date=c['alloc_day'], amount=round(c['amount'], 2),
                 refs=[c['uetr'], c['e2e']], label=f"Return of funds to {c['cpty']}", cpty=c['cpty'], flow_id=c['key_ref'], uetr=c['uetr'], e2e=c['e2e'],
                 pay_kind='return', msg_id=c['msg_id'], ledger_key=('R', c['key_ref'], c['alloc_day'], c['ccy'])) for c in cash(store, now) if c['role'] == 'return']


def ledger(store, now, led):
    """Called by the reconciliation: the nostro lines an approval posted, on the line and the day they resolve."""
    for c in cash(store, now):
        k = ('T', c['key_trade'], c['alloc_day'], c['ccy']) if c['role'] == 'adjust' else ('R', c['key_ref'], c['alloc_day'], c['ccy'])
        g = led.setdefault(k, {'amount': 0.0, 'lines': []})
        g['amount'] = round(g['amount'] + c['amount'], 2)
        g['lines'].append(c['line_id'])


# ---------------------------------------------------------------- files
def scan_inbox(store, now):
    d = os.path.join(INBOX, FOLDER)
    if not os.path.isdir(d):
        return []
    made, rows = [], None
    for fn in sorted(os.listdir(d)):
        src = os.path.join(d, fn)
        if fn.startswith('.') or fn.lower() in ('readme.md', 'readme.txt') or not os.path.isfile(src):
            continue
        st = os.stat(src)
        if _time.time() - st.st_mtime < 2 or st.st_size == 0 or st.st_size > MAX_UPLOAD:
            continue
        fid = f"RF-{store.q('select count(*) n from recon_files')[0]['n'] + 1:02d}"
        mime = mimetypes.guess_type(fn)[0] or 'application/octet-stream'
        body, sender = '', ''
        title = re.sub(r'^\d+[ _-]+', '', os.path.splitext(fn)[0]).replace('_', ' ').replace('-', ' ').strip() or fn
        title = title[0].upper() + title[1:]
        if os.path.splitext(fn)[1].lower() in ('.txt', '.eml', '.md', '.csv', '.json', '.xml'):
            with open(src, 'r', encoding='utf-8', errors='replace') as f:
                body = f.read()
            m = re.search(r'^From:\s*(.+)$', body, re.M)
            if m:
                sender = m.group(1).strip()
                sj = re.search(r'^Subject:\s*(.+)$', body, re.M)
                title = sj.group(1).strip() if sj else title
        row_id = None
        if body:
            rows = rows if rows is not None else _rows(store, now)
            low = body.lower()
            hits = [r for r in rows if r['status'] not in ('matched', 'awaiting statement') and
                    any(k and str(k).lower() in low for k in (r.get('uetr'), r['entry']['entry_id'] if r['entry'] else None, r['entry']['acct_svcr_ref'] if r['entry'] else None))]
            if len(hits) == 1:
                row_id = hits[0]['row_id']
        dst_dir = os.path.join(INBOX, '_received', FOLDER)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f'{fid}_{int(_time.time())}_{fn}')
        os.replace(src, dst)
        store.x('insert into recon_files values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [fid, row_id, title, sender, now, body, fn, mime, dst, st.st_size, 'automatic' if row_id else None, now if row_id else None])
        live.emit(store, 'recon', f"Reconciliation file received: {title}" + (f", linked to the break on {row_id.split('|')[-1]}" if row_id else ', not linked to a break'),
                  sim_ts=now, source='nostro', ref_type='recon_file', ref_id=fid, detail={'file': fn, 'row': row_id})
        made.append(fid)
    return made


def files(store, now, row_id=None, unlinked=False):
    w, p = '', [now]
    if row_id:
        w, p = ' and row_id = ?', [now, row_id]
    elif unlinked:
        w = ' and row_id is null'
    return store.q(f"""select file_id, row_id, title, sender, received_at, file_name, mime, size_bytes, linked_by, linked_at from recon_files
                       where received_at <= ?{w} order by received_at, file_id""", p)


def r_files(app, a):
    s = app.store
    return files(s, live.now(s), a.get('row'), a.get('unlinked') == '1')


def r_file(app, a):
    s = app.store
    r = s.q('select * from recon_files where file_id = ? and received_at <= ?', [a['id'], live.now(s)])
    if not r:
        raise KeyError(a['id'])
    r[0].pop('path', None)
    return r[0]


def _actor(b):
    a = (b.get('actor') or '').strip()
    if not a:
        raise ValueError('say who is acting')
    return a


def r_link(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    f = s.q('select file_id from recon_files where file_id = ? and received_at <= ?', [b.get('file_id') or '', now])
    if not f:
        raise KeyError(b.get('file_id'))
    r = _row(s, b.get('row_id') or '', now)
    s.x('update recon_files set row_id = ?, linked_by = ?, linked_at = ? where file_id = ?', [r['row_id'], actor, now, f[0]['file_id']])
    live.emit(s, 'recon', f"Reconciliation file {f[0]['file_id']} linked to the break on {r['row_id'].split('|')[-1]} by {actor}", sim_ts=now, source='nostro',
              ref_type='recon_file', ref_id=f[0]['file_id'], detail={'row': r['row_id']})
    return dict(ok=True, file_id=f[0]['file_id'], row_id=r['row_id'])


# ---------------------------------------------------------------- proposals
def r_propose(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    r = _row(s, b.get('row_id') or '', now)
    if r['status'] in ('matched', 'awaiting statement', 'resolved'):
        raise ValueError(f"the line is {r['status']}: there is no break to resolve")
    res = b.get('resolution')
    if res not in RES:
        raise ValueError('resolution is one of ' + ', '.join(RES))
    cause, reason = (b.get('cause') or '').strip(), (b.get('reason') or '').strip()
    if not cause or not reason:
        raise ValueError('state the cause of the break and the reason for the resolution')
    try:
        amt = round(abs(float(b.get('amount') if b.get('amount') not in (None, '') else (r.get('diff') or 0))), 2)
    except (TypeError, ValueError):
        raise ValueError('the amount is a number')
    if res == 'write_off' and amt > WRITE_OFF_LIMIT:
        raise ValueError(f"a write-off is limited to {r['ccy']} {WRITE_OFF_LIMIT:,.2f}; {amt:,.2f} has to be claimed or corrected")
    if s.q("select 1 from recon_props where row_id = ? and status = 'pending'", [r['row_id']]):
        raise ValueError('a proposal is already pending on this break')
    pid = f"RP-{s.q('select count(*) n from recon_props')[0]['n'] + 1:03d}"
    s.x('insert into recon_props values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null, null)', [pid, r['row_id'], cause, res, RES[res][1], amt, r['ccy'], reason, actor, now, 'pending'])
    live.emit(s, 'recon', f"Nostro break {r['row_id'].split('|')[-1]}: {RES[res][0].lower()} proposed by {actor}, {r['ccy']} {amt:,.2f}, for {RES[res][1]} to decide ({pid})",
              sim_ts=now, source='nostro', ref_type='nostro_line', ref_id=r['row_id'], trade_id=r.get('trade_id'), detail={'prop': pid, 'cause': cause, 'resolution': res})
    return dict(ok=True, prop_id=pid, team=RES[res][1])


def r_decide(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    p = s.q('select * from recon_props where prop_id = ? and proposed_at <= ?', [b.get('prop_id') or '', now])
    if not p:
        raise KeyError(b.get('prop_id'))
    p = p[0]
    if p['status'] != 'pending':
        raise ValueError(f"{p['prop_id']} is already {p['status']}")
    if actor == p['proposed_by']:
        raise ValueError(f"four eyes: the proposal is decided by another person, in {p['team']}")
    dec = b.get('decision')
    if dec not in ('approve', 'reject'):
        raise ValueError('decision is approve or reject')
    posted = []
    if dec == 'approve':
        rows = _rows(s, now)
        r = next((x for x in rows if x['row_id'] == p['row_id']), None)
        if r is not None and r['status'] not in ('matched', 'resolved'):
            posted = post_resolution(s, p, r, rows, now)
    s.x('update recon_props set status = ?, decided_by = ?, decided_at = ?, note = ? where prop_id = ?',
        ['approved' if dec == 'approve' else 'rejected', actor, now, (b.get('note') or '').strip(), p['prop_id']])
    live.emit(s, 'recon', f"Nostro break {p['row_id'].split('|')[-1]}: {RES[p['resolution']][0].lower()} {'approved' if dec == 'approve' else 'rejected'} by {actor} ({p['team']})",
              sim_ts=now, source='nostro', ref_type='nostro_line', ref_id=p['row_id'], detail={'prop': p['prop_id'], 'decision': dec})
    return dict(ok=True, prop_id=p['prop_id'], status='approved' if dec == 'approve' else 'rejected', posted=posted)


def case(store, row_id, now):
    return dict(row_id=row_id, files=files(store, now, row_id), unlinked_files=files(store, now, unlinked=True),
                proposals=store.q('select * from recon_props where row_id = ? and proposed_at <= ? order by prop_id', [row_id, now]),
                resolutions=[dict(code=k, label=v[0], team=v[1]) for k, v in RES.items()], write_off_limit=WRITE_OFF_LIMIT,
                posted=[dict(prop_id=c['prop_id'], role=c['role'], ccy=c['ccy'], amount=c['amount'], line_id=c['line_id'], msg_id=c['msg_id'], entry_id=c['entry_id'],
                             descr=c['descr'], posted_at=c['posted_at']) for c in cash(store, now, row_id)])


def r_case(app, a):
    s = app.store
    now = live.now(s)
    _row(s, a.get('id') or '', now)
    return case(s, a['id'], now)


# ---------------------------------------------------------------- clock
def on_tick(store, now):
    if not _has(store, 'recon_script') or not _has(store, 'recon_cash'):
        init(store, False)
    seed(store)
    try:
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()


def on_rewind(store, at_):
    if not _has(store, 'recon_props'):
        return
    store.x('delete from recon_files where received_at > ?', [at_])
    if _has(store, 'recon_posted'):
        key = {'ledger_postings': 'line_id', 'gl_journal': 'gl_line_id', 'messages': 'msg_id', 'statement_entries': 'entry_id'}
        for x in store.q('select tbl, id from recon_posted where posted_at > ?', [at_]):
            store.x(f"delete from {x['tbl']} where {key[x['tbl']]} = ?", [x['id']])
        store.x('delete from recon_posted where posted_at > ?', [at_])
        store.x('delete from recon_cash where posted_at > ?', [at_])
    store.x('update recon_props set status = \'pending\', decided_by = null, decided_at = null, note = null where decided_at > ? and proposed_at <= ?', [at_, at_])
    store.x('delete from recon_props where proposed_at > ?', [at_])


# ---------------------------------------------------------------- the answer key
def day_issues(store, now):
    if not issues_on():
        return []
    rows = {r['row_id']: r for r in _rows(store, now)}
    props = store.q("select row_id, resolution from recon_props where status = 'approved' and decided_at <= ?", [now])

    def done(row_id, res):
        return any(p['row_id'] == row_id and p['resolution'] == res for p in props)
    out = [
        dict(issue='RB-1', row_id=ROW1, at=datetime(2026, 12, 14, 18, 30), raised=ROW1 in rows, kind='amount difference',
             cause='The receipt of USD 5,479,250.00 from Ashcombe Capital LP arrived USD 35.00 short: the paying bank deducted its charge, although the payment was sent '
                   'with shared charges',
             outcome='Under the write-off limit of USD 50.00: written off to bank charges, approved by Finance',
             open=not done(ROW1, 'write_off')),
        dict(issue='RB-2', row_id=ROW2, at=datetime(2026, 12, 14, 18, 30), raised=ROW2 in rows, kind='unmatched on the statement',
             cause='Garrick Life Assurance plc paid USD 11,096,600.00 twice for FXFW2611091001: same reference, a second UETR; the first receipt is matched',
             outcome='Funds returned to the sender, approved by Payments operations, on the recall request of Garrick',
             open=not done(ROW2, 'return_funds')),
    ]
    return out


def r_issues(app, a):
    s = app.store
    iss = day_issues(s, live.now(s))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss)


ROUTES = {
    'GET /api/recon/issues': r_issues,
    'GET /api/recon/case': r_case,
    'GET /api/recon/files': r_files,
    'GET /api/recon/file': r_file,
    'POST /api/recon/file/link': r_link,
    'POST /api/recon/propose': r_propose,
    'POST /api/recon/decide': r_decide,
}
