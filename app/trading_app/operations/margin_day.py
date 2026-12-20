"""Margin calls, the work of the day: two scripted disputes, the counterparty's portfolio file, the trade by trade
reconciliation, the drivers of a dispute, referrals to Operations and to Risk, and the reply to the counterparty.

Rule of the desk: a booking difference (a trade missing on one side, different terms) goes to Operations; a valuation
difference goes to Risk. Each referral is decided by another person than its requester.

Scripted issues of the day (off with HG_DAY_ISSUES=0). GET /api/margin/issues?answer_key=1 gives the cause, the expected
outcome and the open or closed state of each.
  MG-1 MC-C008-20261215  11:30  Northvale Insurance SE answers our call of USD 274,284.80 with nothing due: by its numbers the
                                amount is under the minimum transfer amount. Its portfolio lacks an FX forward dealt on 11 Dec
                                (booking difference, Operations) and values the EUR swap USD 61,434.68 lower (valuation, Risk).
  MG-2 MC-C020-20261215  10:15  Alderney Credit Partners LP calls USD 395,235.17. Its portfolio holds a swap that is not ours:
                                the trade identifier is another dealer's. Without it the amount is under the minimum transfer.

Files: a file placed in <project>/inbox/margin/ is received as a margin file (MF-01, MF-02 ...) at the time of the clock and
moves to inbox/_received/margin/. A CSV with a trade identifier and a mark-to-market column is read as a portfolio; the
counterparty is taken from the file (a portfolio_of column, the sender of an email, or the file name) and the file is linked
to that counterparty's call of the day. Anything else is kept as a notice. A file that cannot be linked is linked by hand.

Routes
  GET  /api/margin/issues[?answer_key=1]
  GET  /api/margin/case?call=             files, reconciliation, drivers, referrals and replies of one call
  GET  /api/margin/files                  GET /api/margin/file?id=
  POST /api/margin/file/link              {file_id, call_ref, actor}
  POST /api/margin/driver                 {call_ref, trade_ref, kind: booking|valuation, amount_usd, note, actor}
  POST /api/margin/refer                  {call_ref, team: operations|risk, trade_ref, question, actor}
  POST /api/margin/refer/decide           {ref_id, finding: ours|theirs, note, actor}   (not the requester)
  POST /api/margin/reply                  {call_ref, text, actor}   the message to the counterparty

Tables: margin_script, margin_snap, margin_files, margin_drivers, margin_refs, margin_replies, margin_msgs."""
import os, re, io, csv, json, time as _time, mimetypes
from datetime import datetime, timedelta
from .. import live

D = live.LIVE_DAY
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
FOLDER = 'margin'
MAX_UPLOAD = 10 * 1024 * 1024
MTA = 250000.0
LINE_TOL = 1000.0                   # a mark-to-market difference on one trade under this is not a driver
DER = ('FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap')
C1, C2 = 'MC-C008-20261215', 'MC-C020-20261215'
TEAMS = {'operations': 'Operations', 'risk': 'Risk'}
KIND_TEAM = {'booking': 'operations', 'valuation': 'risk'}


def T(h, m=0):
    return datetime(D.year, D.month, D.day, h, m)


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


TABLES = ('margin_script', 'margin_snap', 'margin_files', 'margin_drivers', 'margin_refs', 'margin_replies', 'margin_msgs')


def init(store, reset=False):
    if reset:
        for t in TABLES:
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists margin_script (step varchar, done_at timestamp)')
    store.x("""create table if not exists margin_snap (call_ref varchar, trade_id varchar, uti varchar, product varchar, notional double, ccy varchar,
               trade_date date, maturity date, mtm_usd double)""")
    store.x("""create table if not exists margin_files (file_id varchar, cpty_id varchar, cpty_name varchar, call_ref varchar, title varchar, sender varchar,
               received_at timestamp, body varchar, file_name varchar, mime varchar, path varchar, size_bytes bigint, rows_json varchar, as_of varchar,
               linked_by varchar, linked_at timestamp)""")
    store.x("""create table if not exists margin_drivers (driver_id varchar, call_ref varchar, trade_ref varchar, kind varchar, amount_usd double, note varchar,
               recorded_by varchar, recorded_at timestamp)""")
    store.x("""create table if not exists margin_refs (ref_id varchar, call_ref varchar, team varchar, trade_ref varchar, question varchar, requested_by varchar,
               requested_at timestamp, status varchar, finding varchar, decided_by varchar, decided_at timestamp, note varchar)""")
    store.x('create table if not exists margin_replies (reply_id varchar, call_ref varchar, body varchar, sent_by varchar, sent_at timestamp)')
    store.x('create table if not exists margin_msgs (msg_id varchar, created_at timestamp)')
    seed(store)


def _snap(store, call_ref, cpty_id):
    ph = ', '.join('?' for _ in DER)
    rows = store.q(f"""select t.trade_id, t.uti, t.product, t.notional, t.ccy, t.trade_date, t.maturity, round(v.mtm_usd, 2) mtm from trades t
                       join valuations v on v.trade_id = t.trade_id and v.date = ? where t.cpty_id = ? and t.product in ({ph}) and t.cleared_at is null
                       and t.trade_date < ? and (t.maturity > ? or abs(v.mtm_usd) > 0.005) order by t.trade_id""", [D, cpty_id] + list(DER) + [D, D])
    for r in rows:
        store.x('insert into margin_snap values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [call_ref, r['trade_id'], r['uti'], r['product'], r['notional'], r['ccy'], r['trade_date'], r['maturity'], r['mtm']])


def _new_id(store):
    n = store.q("select coalesce(max(try_cast(substr(msg_id, 2) as integer)), 0) + 1 n from messages")[0]['n']
    return f'M{n:06d}'


def _insert_msg(store, row, created_at, title):
    cols = list(row.keys())
    store.x(f"insert into messages ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [row[c] for c in cols])
    store.x('insert into margin_msgs values (?, ?)', [row['msg_id'], created_at])
    live.emit(store, 'message', title, sim_ts=row['sent_at'], source='collateral', ref_type='message', ref_id=row['msg_id'], detail={'event': 'margin call'})


def seed(store):
    """Plant the two disputes once. Safe to call again: it runs once per working copy."""
    if not issues_on() or store.q("select 1 from margin_script where step = 'seeded'"):
        return
    call = store.q("select * from messages where msg_type = 'Margin call' and reference = ?", [C1])
    resp = store.q("select msg_id, fields_json from messages where msg_type = 'Margin call response' and related_ref = ?", [C1])
    if not call or not resp:
        return
    # MG-1: Northvale answers that nothing is due
    f = json.loads(resp[0]['fields_json'] or '{}')
    f['response'] = ('Disputed in full: by our valuation the exposure is USD 208,750.00 and the amount due USD 127,452.70, under the minimum '
                     'transfer amount. Portfolio file to follow')
    store.x("update messages set status = 'Disputed', amount = 0, step = 'Margin call disputed', fields_json = ? where msg_id = ?", [json.dumps(f), resp[0]['msg_id']])
    _snap(store, C1, 'C008')
    # MG-2: Alderney calls on a portfolio that holds a trade of another dealer
    m = dict(call[0])
    held = (store.q("select exposure from margin where counterparty = 'Alderney Credit Partners LP' and date = (select max(date) from margin where counterparty = 'Alderney Credit Partners LP')")
            or [{'exposure': -2459264.83}])[0]['exposure']
    exposure = -2854500.00
    amount = round(abs(exposure - held), 2)
    m.update(msg_id=_new_id(store), direction='in', sender='Alderney Credit Partners LP', receiver='Hargrove Bank, N.A.', sent_at=T(10, 15), status='Received',
             reference=C2, related_ref=None, amount=amount, step='Margin call received',
             fields_json=json.dumps({'agreement': 'CSA Alderney Credit Partners LP, VM, threshold 0, MTA USD 250,000', 'counterparty': 'Alderney Credit Partners LP',
                                     'exposure': exposure, 'collateral_before': held, 'threshold': 0, 'mta': 250000, 'eligible': 'USD cash',
                                     'calculation_date': D.isoformat(), 'caller': 'Alderney Credit Partners LP'}))
    _insert_msg(store, m, datetime(D.year, D.month, D.day, 0, 0), f"Margin call: received from Alderney Credit Partners LP, USD {amount:,.2f}")
    _snap(store, C2, 'C020')
    store.x("insert into margin_script values ('seeded', ?)", [datetime.now()])


# ---------------------------------------------------------------- files
def _cptys(store):
    return store.q("select cpty_id, name from ref_counterparties where csa = 'Yes'")


def _guess_cpty(store, *texts):
    blob = ' '.join(t or '' for t in texts).lower()
    best = None
    for c in _cptys(store):
        name = c['name'].lower()
        first = re.split(r'[^a-z0-9]+', name)[0]
        if name in blob or (len(first) >= 5 and first in blob):
            if best is None or len(c['name']) > len(best['name']):
                best = c
    return best


def _num(v):
    try:
        return float(str(v).replace(',', '').replace(' ', ''))
    except (TypeError, ValueError):
        return None


def parse_portfolio(text):
    """Rows of a portfolio CSV: [{uti, ref, product, trade_date, maturity, notional, ccy, mtm}], the party and the as-of date."""
    try:
        rd = list(csv.DictReader(io.StringIO(text)))
    except Exception:
        return None
    if not rd:
        return None
    cols = {c: (c or '').strip().lower() for c in rd[0].keys()}

    def col(*names, avoid=()):
        for c, l in cols.items():
            if any(n in l for n in names) and not any(a in l for a in avoid):
                return c
        return None
    c_uti, c_mtm = col('uti'), col('mtm', 'mark', 'npv', 'value_usd')
    c_ref = col('ref', 'trade_id', 'tradeid')
    if not c_mtm or not (c_uti or c_ref):
        return None
    c_prod, c_td, c_mat = col('product', 'instrument'), col('trade_date'), col('maturity', 'termination', 'end')
    c_not, c_ccy = col('notional', avoid=('ccy', 'currency')), col('ccy', 'currency')
    c_party, c_asof = col('portfolio_of', 'party', 'owner'), col('as_of', 'asof', 'valuation_date')
    rows = []
    for r in rd:
        m = _num(r.get(c_mtm))
        if m is None:
            continue
        rows.append(dict(uti=(r.get(c_uti) or '').strip() if c_uti else '', ref=(r.get(c_ref) or '').strip() if c_ref else '',
                         product=(r.get(c_prod) or '').strip() if c_prod else '', trade_date=(r.get(c_td) or '').strip() if c_td else '',
                         maturity=(r.get(c_mat) or '').strip() if c_mat else '', notional=_num(r.get(c_not)) if c_not else None,
                         ccy=(r.get(c_ccy) or '').strip() if c_ccy else '', mtm=m))
    if not rows:
        return None
    return dict(rows=rows, party=(rd[0].get(c_party) or '').strip() if c_party else '', as_of=(rd[0].get(c_asof) or '').strip() if c_asof else '')


def _call_of(store, cpty_name, now):
    r = store.q(f"""select reference from messages where msg_type = 'Margin call' and (sender = ? or receiver = ?) and cast(sent_at as date) = ?
                    and {live.vis_ts('sent_at')} order by sent_at desc""", [cpty_name, cpty_name, D, now])
    return r[0]['reference'] if r else None


def scan_inbox(store, now):
    d = os.path.join(INBOX, FOLDER)
    if not os.path.isdir(d):
        return []
    made = []
    for fn in sorted(os.listdir(d)):
        src = os.path.join(d, fn)
        if fn.startswith('.') or fn.lower() in ('readme.md', 'readme.txt') or not os.path.isfile(src):
            continue
        st = os.stat(src)
        if _time.time() - st.st_mtime < 2 or st.st_size == 0 or st.st_size > MAX_UPLOAD:
            continue
        fid = f"MF-{store.q('select count(*) n from margin_files')[0]['n'] + 1:02d}"
        ext = os.path.splitext(fn)[1].lower()
        mime = mimetypes.guess_type(fn)[0] or 'application/octet-stream'
        body, sender, port = '', 'Counterparty', None
        title = re.sub(r'^\d+[ _-]+', '', os.path.splitext(fn)[0]).replace('_', ' ').replace('-', ' ').strip() or fn
        title = title[0].upper() + title[1:]
        if ext in ('.csv', '.txt', '.eml', '.md', '.json'):
            with open(src, 'r', encoding='utf-8', errors='replace') as f:
                body = f.read()
            if ext == '.csv':
                port = parse_portfolio(body)
            m = re.search(r'^From:\s*(.+)$', body, re.M)
            if m:
                sender = m.group(1).strip()
                sj = re.search(r'^Subject:\s*(.+)$', body, re.M)
                title = sj.group(1).strip() if sj else title
        cp = _guess_cpty(store, port['party'] if port else '', sender, fn)
        call = _call_of(store, cp['name'], now) if cp else None
        dst_dir = os.path.join(INBOX, '_received', FOLDER)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f'{fid}_{int(_time.time())}_{fn}')
        os.replace(src, dst)
        store.x('insert into margin_files values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [fid, cp['cpty_id'] if cp else None, cp['name'] if cp else None, call, title, sender if sender != 'Counterparty' or not cp else cp['name'], now, body, fn, mime, dst,
                 st.st_size, json.dumps(port['rows']) if port else None, port['as_of'] if port else None, 'automatic' if call else None, now if call else None])
        what = ('portfolio file' if port else 'notice') + (f" from {cp['name']}" if cp else ', counterparty not recognized') + (f", linked to {call}" if call else ', not linked to a call')
        live.emit(store, 'collateral', f"Margin file received: {title} ({what})", sim_ts=now, source='collateral', ref_type='margin_file', ref_id=fid,
                  detail={'file': fn, 'call': call, 'portfolio': bool(port)})
        made.append(fid)
    return made


def files(store, now, call_ref=None, unlinked=False):
    w, p = '', [now]
    if call_ref:
        w, p = ' and call_ref = ?', [now, call_ref]
    elif unlinked:
        w = ' and call_ref is null'
    rows = store.q(f"""select file_id, cpty_id, cpty_name, call_ref, title, sender, received_at, file_name, mime, size_bytes, as_of, linked_by, linked_at,
                              rows_json is not null portfolio from margin_files where received_at <= ?{w} order by received_at, file_id""", p)
    return rows


def r_files(app, a):
    s = app.store
    return files(s, live.now(s), a.get('call'), a.get('unlinked') == '1')


def r_file(app, a):
    s = app.store
    r = s.q('select * from margin_files where file_id = ? and received_at <= ?', [a['id'], live.now(s)])
    if not r:
        raise KeyError(a['id'])
    r = r[0]
    r['rows'] = json.loads(r.pop('rows_json') or 'null')
    r.pop('path', None)
    return r


def _actor(b):
    a = (b.get('actor') or '').strip()
    if not a:
        raise ValueError('say who is acting')
    return a


def _call(store, ref, now):
    from . import collateral as CO
    return CO._find(store, now, ref)


def r_link(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    f = s.q('select file_id, title from margin_files where file_id = ? and received_at <= ?', [b.get('file_id') or '', now])
    if not f:
        raise KeyError(b.get('file_id'))
    c = _call(s, b.get('call_ref') or '', now)
    cp = s.q('select cpty_id from ref_counterparties where name = ?', [c['counterparty']])
    s.x('update margin_files set call_ref = ?, cpty_name = ?, cpty_id = ?, linked_by = ?, linked_at = ? where file_id = ?',
        [c['call_ref'], c['counterparty'], cp[0]['cpty_id'] if cp else None, actor, now, f[0]['file_id']])
    live.emit(s, 'collateral', f"Margin file {f[0]['file_id']} linked to {c['call_ref']} ({c['counterparty']}) by {actor}", sim_ts=now, source='collateral',
              ref_type='margin_file', ref_id=f[0]['file_id'], detail={'call': c['call_ref']})
    return dict(ok=True, file_id=f[0]['file_id'], call_ref=c['call_ref'])


# ---------------------------------------------------------------- reconciliation
def _ours(store, c):
    snap = store.q('select trade_id, uti, product, notional, ccy, trade_date, maturity, mtm_usd from margin_snap where call_ref = ? order by trade_id', [c['call_ref']])
    if snap:
        return snap
    cp = store.q('select cpty_id from ref_counterparties where name = ?', [c['counterparty']])
    if not cp:
        return []
    ph = ', '.join('?' for _ in DER)
    return store.q(f"""select t.trade_id, t.uti, t.product, t.notional, t.ccy, t.trade_date, t.maturity, round(v.mtm_usd, 2) mtm_usd from trades t
                       join valuations v on v.trade_id = t.trade_id and v.date = ? where t.cpty_id = ? and t.product in ({ph}) and t.cleared_at is null
                       and t.trade_date < ? and (t.maturity > ? or abs(v.mtm_usd) > 0.005) order by t.trade_id""", [c['date'], cp[0]['cpty_id']] + list(DER) + [c['date'], c['date']])


def recon(store, c, now):
    """Our portfolio against the counterparty's latest portfolio file, trade by trade, from our side (positive: owed to Hargrove)."""
    ours = _ours(store, c)
    pf = store.q("""select file_id, rows_json, as_of from margin_files where call_ref = ? and rows_json is not null and received_at <= ?
                    order by received_at desc, file_id desc limit 1""", [c['call_ref'], now])
    theirs = json.loads(pf[0]['rows_json']) if pf else None
    lines, used = [], set()
    for o in ours:
        t = None
        if theirs is not None:
            for i, x in enumerate(theirs):
                if i not in used and ((x['uti'] and x['uti'] == o['uti']) or (x['ref'] and x['ref'] == o['trade_id'])):
                    t = x
                    used.add(i)
                    break
        tm = None if t is None else round(-t['mtm'], 2)
        diff = None if theirs is None else round(o['mtm_usd'] - (tm or 0.0), 2)
        if theirs is None:
            st = 'no file yet'
        elif t is None:
            st = 'missing in their file'
        elif t.get('notional') is not None and o['notional'] is not None and abs(abs(t['notional']) - abs(o['notional'])) > 0.5:
            st = 'terms differ'
        elif abs(diff) > LINE_TOL:
            st = 'valuation difference'
        else:
            st = 'within tolerance'
        lines.append(dict(trade_id=o['trade_id'], uti=o['uti'], product=o['product'], notional=o['notional'], ccy=o['ccy'], trade_date=o['trade_date'],
                          maturity=o['maturity'], ours=o['mtm_usd'], theirs=tm, their_notional=t.get('notional') if t else None, diff=diff, status=st))
    for i, x in enumerate(theirs or []):
        if i in used:
            continue
        tm = round(-x['mtm'], 2)
        lines.append(dict(trade_id=None, their_ref=x['ref'], uti=x['uti'], product=x['product'], notional=None, their_notional=x.get('notional'), ccy=x['ccy'],
                          trade_date=x['trade_date'], maturity=x['maturity'], ours=None, theirs=tm, diff=round(-tm, 2), status='not in our portfolio'))
    held = c['collateral_before'] or 0.0
    ot = round(sum(l['ours'] or 0.0 for l in lines), 2)
    tt = round(sum(l['theirs'] or 0.0 for l in lines), 2) if theirs is not None else None
    return dict(file_id=pf[0]['file_id'] if pf else None, their_as_of=pf[0]['as_of'] if pf else None, lines=lines, ours_total=ot, theirs_total=tt,
                difference=None if tt is None else round(ot - tt, 2), collateral_held=held, due_ours=round(ot - held, 2),
                due_theirs=None if tt is None else round(tt - held, 2), mta=MTA, line_tolerance=LINE_TOL)


# ---------------------------------------------------------------- drivers, referrals, reply
def _next(store, table, col, prefix, width):
    return f"{prefix}{store.q(f'select count(*) n from {table}')[0]['n'] + 1:0{width}d}"


def r_driver(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = _call(s, b.get('call_ref') or '', now)
    kind = b.get('kind')
    if kind not in KIND_TEAM:
        raise ValueError('kind is booking (a trade missing on one side, different terms) or valuation')
    amt = _num(b.get('amount_usd'))
    if amt is None:
        raise ValueError('give the amount of the driver in USD')
    ref = (b.get('trade_ref') or '').strip()
    if not ref:
        raise ValueError('name the trade')
    did = _next(s, 'margin_drivers', 'driver_id', 'DR-', 2)
    s.x('insert into margin_drivers values (?, ?, ?, ?, ?, ?, ?, ?)', [did, c['call_ref'], ref, kind, round(amt, 2), (b.get('note') or '').strip(), actor, now])
    live.emit(s, 'collateral', f"Dispute driver recorded on {c['call_ref']}: {kind}, {ref}, USD {amt:,.2f}, by {actor}", sim_ts=now, source='collateral',
              ref_type='message', ref_id=c['msg_id'], detail={'driver': did, 'kind': kind, 'trade': ref, 'amount': amt})
    return dict(ok=True, driver_id=did)


def r_refer(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = _call(s, b.get('call_ref') or '', now)
    team = (b.get('team') or '').lower()
    if team not in TEAMS:
        raise ValueError('team is operations (booking differences) or risk (valuation differences)')
    ref, q = (b.get('trade_ref') or '').strip(), (b.get('question') or '').strip()
    if not ref or not q:
        raise ValueError('name the trade and put the question')
    kinds = {d['kind'] for d in s.q('select kind from margin_drivers where call_ref = ? and trade_ref = ? and recorded_at <= ?', [c['call_ref'], ref, now])}
    if kinds and KIND_TEAM[next(iter(kinds))] != team and len(kinds) == 1:
        k = next(iter(kinds))
        raise ValueError(f"the driver on {ref} is a {k} difference: it goes to {TEAMS[KIND_TEAM[k]]}")
    rid = _next(s, 'margin_refs', 'ref_id', 'MR-', 3)
    s.x('insert into margin_refs values (?, ?, ?, ?, ?, ?, ?, ?, null, null, null, null)', [rid, c['call_ref'], TEAMS[team], ref, q, actor, now, 'pending'])
    live.emit(s, 'collateral', f"Margin dispute {c['call_ref']}: {ref} referred to {TEAMS[team]} by {actor} ({rid})", sim_ts=now, source='collateral', ref_type='message',
              ref_id=c['msg_id'], detail={'ref': rid, 'team': TEAMS[team], 'question': q})
    return dict(ok=True, ref_id=rid)


def r_refer_decide(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    r = s.q('select * from margin_refs where ref_id = ? and requested_at <= ?', [b.get('ref_id') or '', now])
    if not r:
        raise KeyError(b.get('ref_id'))
    r = r[0]
    if r['status'] != 'pending':
        raise ValueError(f"{r['ref_id']} is already decided")
    if actor == r['requested_by']:
        raise ValueError(f"four eyes: the referral is decided by another person, in {r['team']}")
    finding = b.get('finding')
    if finding not in ('ours', 'theirs'):
        raise ValueError('finding is ours (our record stands) or theirs (the counterparty is right)')
    s.x("update margin_refs set status = 'decided', finding = ?, decided_by = ?, decided_at = ?, note = ? where ref_id = ?",
        [finding, actor, now, (b.get('note') or '').strip(), r['ref_id']])
    c = _call(s, r['call_ref'], now)
    live.emit(s, 'collateral', f"Margin dispute {r['call_ref']}: {r['team']} decided {r['ref_id']} on {r['trade_ref']}, {'our record stands' if finding == 'ours' else 'the counterparty is right'} ({actor})",
              sim_ts=now, source='collateral', ref_type='message', ref_id=c['msg_id'], detail={'ref': r['ref_id'], 'finding': finding})
    return dict(ok=True, ref_id=r['ref_id'], finding=finding)


def _decided(store, call_ref, now, team, finding='ours'):
    return bool(store.q("select 1 from margin_refs where call_ref = ? and team = ? and status = 'decided' and finding = ? and decided_at <= ?", [call_ref, team, finding, now]))


def r_reply(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = _call(s, b.get('call_ref') or '', now)
    text = (b.get('text') or '').strip()
    if len(text) < 20:
        raise ValueError('write the message to the counterparty')
    rid = _next(s, 'margin_replies', 'reply_id', 'RP-', 2)
    s.x('insert into margin_replies values (?, ?, ?, ?, ?)', [rid, c['call_ref'], text, actor, now])
    live.emit(s, 'collateral', f"Dispute message sent to {c['counterparty']} on {c['call_ref']} by {actor}", sim_ts=now, source='collateral', ref_type='message',
              ref_id=c['msg_id'], detail={'reply': rid})
    # MG-1: with both drivers settled in our favor, Northvale loads the missing trade, takes our valuation and agrees the call
    if issues_on() and c['call_ref'] == C1 and c['status'] == 'disputed' and _decided(s, C1, now, 'Operations') and _decided(s, C1, now, 'Risk'):
        prev = s.q("select * from messages where msg_type = 'Margin call response' and related_ref = ? order by sent_at desc limit 1", [C1])
        if prev and prev[0]['status'] != 'Agreed':
            m = dict(prev[0])
            f = json.loads(m['fields_json'] or '{}')
            f['response'] = 'Full agreement after reconciliation: FX forward of December 11 loaded, EUR swap revalued on the agreed curve'
            m.update(msg_id=_new_id(s), status='Agreed', amount=c['amount'], sent_at=now + timedelta(minutes=30), reference=C1 + '-R2', step='Margin call agreed',
                     fields_json=json.dumps(f))
            _insert_msg(s, m, now, f"Margin call response: Northvale Insurance SE agrees USD {c['amount']:,.2f}")
    return dict(ok=True, reply_id=rid)


def case(store, c, now):
    return dict(call=c, files=files(store, now, c['call_ref']), unlinked_files=files(store, now, unlinked=True), recon=recon(store, c, now),
                drivers=store.q('select * from margin_drivers where call_ref = ? and recorded_at <= ? order by driver_id', [c['call_ref'], now]),
                referrals=store.q('select * from margin_refs where call_ref = ? and requested_at <= ? order by ref_id', [c['call_ref'], now]),
                replies=store.q('select * from margin_replies where call_ref = ? and sent_at <= ? order by reply_id', [c['call_ref'], now]))


def r_case(app, a):
    s = app.store
    now = live.now(s)
    return case(s, _call(s, a.get('call') or '', now), now)


# ---------------------------------------------------------------- clock
def on_tick(store, now):
    if not _has(store, 'margin_script'):
        init(store, False)
    seed(store)
    try:
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()


def on_rewind(store, at_):
    if not _has(store, 'margin_msgs'):
        return
    for m in store.q('select msg_id from margin_msgs where created_at > ?', [at_]):
        store.x("delete from events where ref_type = 'message' and ref_id = ?", [m['msg_id']])
        store.x('delete from messages where msg_id = ?', [m['msg_id']])
    store.x('delete from margin_msgs where created_at > ?', [at_])
    store.x('delete from margin_files where received_at > ?', [at_])
    store.x('delete from margin_drivers where recorded_at > ?', [at_])
    store.x('delete from margin_refs where requested_at > ?', [at_])
    store.x('delete from margin_replies where sent_at > ?', [at_])
    if _has(store, 'collateral_actions'):
        store.x('delete from collateral_actions where sim_ts > ?', [at_])


# ---------------------------------------------------------------- the answer key
def day_issues(store, now):
    if not issues_on():
        return []
    from . import collateral as CO
    cl = {c['call_ref']: c for c in CO.calls(store, now)}
    c1, c2 = cl.get(C1), cl.get(C2)
    replied = {r['call_ref'] for r in store.q('select call_ref from margin_replies where sent_at <= ?', [now])}
    out = [
        dict(issue='MG-1', call=C1, counterparty='Northvale Insurance SE', at=T(11, 30), raised=bool(c1 and c1['response_id'] and now >= T(11, 30)),
             cause='Northvale disputes our call of USD 274,284.80 in full: its exposure is USD 208,750.00 against our 355,582.10, so its amount due, 127,452.70, is under the '
                   'minimum transfer amount of 250,000',
             drivers=[dict(trade='FXFW2612111001', kind='booking', amount_usd=85858.59, team='Operations',
                           finding='The FX forward dealt on December 11 is not in the file of Northvale; its confirmation was affirmed on December 11: our record stands'),
                      dict(trade='IRS2611180001', kind='valuation', amount_usd=61434.68, team='Risk',
                           finding='Northvale values the EUR swap on an earlier EUR curve snapshot; our valuation stands'),
                      dict(trade='three other trades', kind='within tolerance', amount_usd=-461.17, team=None, finding='Under USD 1,000 a trade: not a driver')],
             outcome='File linked, portfolios reconciled, two drivers recorded and referred, both decided in our favor, dispute message sent; Northvale agrees the call in full',
             open=not (c1 and c1['status'] == 'agreed' and _decided(store, C1, now, 'Operations') and _decided(store, C1, now, 'Risk') and C1 in replied)),
        dict(issue='MG-2', call=C2, counterparty='Alderney Credit Partners LP', at=T(10, 15), raised=bool(c2),
             cause='Alderney calls USD 395,235.17 on an exposure of 2,854,500.00; our exposure to it is 2,539,734.86 and the amount due 80,470.03, under the minimum transfer amount',
             drivers=[dict(trade='ACP-IRS-88213', kind='booking', amount_usd=-315000.00, team='Operations',
                           finding='An interest rate swap of USD 50,000,000 in the file of Alderney is not a trade with Hargrove: its trade identifier carries the LEI of Fenwick Bank plc; '
                                   'there is no booking and no confirmation'),
                      dict(trade='XCCY2605281001', kind='within tolerance', amount_usd=-234.86, team=None, finding='Under USD 1,000: not a driver')],
             outcome='File linked, portfolios reconciled, the driver recorded and referred to Operations, decided in our favor; the call is disputed in full and the message sent',
             open=not (c2 and c2['status'] == 'disputed' and abs((c2['disputed_amount'] or 0) - c2['amount']) < 0.01 and _decided(store, C2, now, 'Operations') and C2 in replied)),
    ]
    for i in out:
        if not i['raised']:
            i['open'] = None
    return out


def r_issues(app, a):
    s = app.store
    iss = day_issues(s, live.now(s))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes, drivers and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss)


ROUTES = {
    'GET /api/margin/issues': r_issues,
    'GET /api/margin/case': r_case,
    'GET /api/margin/files': r_files,
    'GET /api/margin/file': r_file,
    'POST /api/margin/file/link': r_link,
    'POST /api/margin/driver': r_driver,
    'POST /api/margin/refer': r_refer,
    'POST /api/margin/refer/decide': r_refer_decide,
    'POST /api/margin/reply': r_reply,
}
