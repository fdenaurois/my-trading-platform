"""Security and product setup (stream D, screen `secsetup`).

Tables
  secsetup_requests     requests to set up a new instrument (bond or futures contract): the static data fields as submitted
  secsetup_steps        edits (one field each), approve, reject, withdraw
  secsetup_instruments  instruments approved at the clock (rebuilt from the requests); the pricing reference data
                        (ref_securities, ref_futures) is not changed

A request can be approved only when the completeness check passes (required fields present and valid: ISIN check digit,
dates in order, day count, calendar, settlement lag, place of settlement) and by someone who neither submitted nor edited it."""
import re, json
from datetime import datetime, date, timedelta
from .. import live

D = live.LIVE_DAY
SLA_MIN = 120
DAY_COUNTS = ['ACT/ACT', '30/360', 'ACT/360', 'ACT/365F']
CALENDARS = ['USD (Federal Reserve)', 'EUR (TARGET)', 'GBP (England)', 'CAD (Payments Canada)']
PLACES = ['Fedwire Securities', 'Clearstream Banking Frankfurt', 'Euroclear Bank', 'Euroclear UK and International (CREST)',
          'CME Clearing', 'Eurex Clearing', 'ICE Clear Europe']
EXCHANGES = ['CBOT', 'CME', 'Eurex', 'ICE Futures Europe']
CCYS = ['USD', 'EUR', 'GBP', 'CAD']
FIELDS = {
    'bond': [('isin', 'ISIN'), ('name', 'Name'), ('issuer', 'Issuer'), ('ccy', 'Currency'), ('coupon_pct', 'Coupon (%)'),
             ('frequency', 'Coupons per year'), ('day_count', 'Day count'), ('issue_date', 'Issue date'), ('first_coupon', 'First coupon date'),
             ('maturity', 'Maturity'), ('calendar', 'Calendar'), ('settlement_lag_days', 'Settlement lag (business days)'),
             ('place_of_settlement', 'Place of settlement'), ('min_denomination', 'Minimum denomination')],
    'future': [('contract', 'Contract code'), ('name', 'Name'), ('exchange', 'Exchange'), ('ccy', 'Currency'), ('kind', 'Type (BOND or STIR)'),
               ('underlying', 'Underlying'), ('point_value', 'Point value'), ('tick_size', 'Tick size'), ('first_notice', 'First notice or reference date'),
               ('last_trade', 'Last trading day'), ('calendar', 'Calendar'), ('settlement_lag_days', 'Settlement lag (business days)'),
               ('place_of_settlement', 'Clearing house')],
}
OPTIONAL = {'first_notice', 'min_denomination'}
_SIG = {}


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'secsetup_steps') or not _has(store, 'secsetup_instruments'):
        init(store, False)


def isin_ok(s):
    s = (s or '').strip().upper()
    if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]', s):
        return False
    digits = ''.join(str(int(c, 36)) for c in s[:11])
    tot = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        tot += d
    return (10 - tot % 10) % 10 == int(s[11])


def _date(v):
    if v in (None, ''):
        return None
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        for t in ('secsetup_requests', 'secsetup_steps', 'secsetup_instruments'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists secsetup_requests (req_id varchar, kind varchar, title varchar, fields_json varchar, requested_by varchar,
               requested_at timestamp, reason varchar, origin varchar)""")
    store.x("""create table if not exists secsetup_steps (step_id integer, req_id varchar, action varchar, actor varchar, ts timestamp, field varchar,
               old_value varchar, new_value varchar, note varchar, origin varchar)""")
    store.x("""create table if not exists secsetup_instruments (instrument_id varchar, kind varchar, name varchar, ccy varchar, fields_json varchar,
               req_id varchar, requested_by varchar, approved_by varchar, approved_at timestamp)""")
    if not store.q('select count(*) n from secsetup_requests')[0]['n']:
        seed(store)
    rebuild(store, force=True)


def seed(store):
    reqs = [
        ('SR-0001', 'future', dict(contract='FGBLM7', name='Euro-Bund Future Jun 2027', exchange='Eurex', ccy='EUR', kind='BOND',
                                   underlying='Notional German government bond, 6% coupon, 8.5 to 10.5 years', point_value=1000, tick_size=0.01,
                                   first_notice='2027-06-10', last_trade='2027-06-08', calendar='EUR (TARGET)', settlement_lag_days=2,
                                   place_of_settlement='Eurex Clearing'),
         'Priya Raman', datetime(2026, 12, 14, 10, 0), 'Desk rolls the Bund hedge into June'),
        ('SR-0002', 'bond', dict(isin='US9999T08R38', name='US Treasury 4.375% 15-Nov-2033', issuer='United States Treasury', ccy='USD', coupon_pct=4.375,
                                 frequency=2, day_count='ACT/ACT', issue_date='2026-11-16', first_coupon='2027-05-15', maturity='2033-11-15',
                                 calendar='USD (Federal Reserve)', settlement_lag_days=1, place_of_settlement='Fedwire Securities', min_denomination=100),
         'Priya Raman', T(8, 50), 'New 7-year note requested by the government bond desk'),
        ('SR-0003', 'bond', dict(isin='ZZUKT0035101', name='United Kingdom Gilt 4.00% 22-Oct-2035', issuer='HM Treasury', ccy='GBP', coupon_pct=4.0,
                                 frequency=2, day_count='', issue_date='2025-06-12', first_coupon='2025-10-22', maturity='2035-10-22',
                                 calendar='GBP (England)', settlement_lag_days=1, place_of_settlement='', min_denomination=0.01),
         'Priya Raman', T(10, 5), 'Client asks to trade Gilts through the London branch'),
        ('SR-0004', 'future', dict(contract='TYM7', name='10-Year T-Note Future Jun 2027', exchange='CBOT', ccy='USD', kind='BOND',
                                   underlying='US Treasury notes, 6.5 to 10 years remaining', point_value=1000, tick_size=0.015625,
                                   first_notice='2027-06-01', last_trade='2027-06-21', calendar='USD (Federal Reserve)', settlement_lag_days=1,
                                   place_of_settlement='CME Clearing'),
         'Priya Raman', T(13, 15), 'Roll of the Treasury futures hedge from March to June'),
    ]
    for rid, kind, f, by, at, reason in reqs:
        store.x('insert into secsetup_requests values (?, ?, ?, ?, ?, ?, ?, ?)', [rid, kind, f['name'], json.dumps(f), by, at, reason, 'scheduled'])
    store.x('insert into secsetup_steps values (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            ['SR-0001', 'approve', 'Tom Ashby', datetime(2026, 12, 14, 11, 30), None, None, None, 'Checked against the exchange contract specifications', 'scheduled'])
    for rid, kind, f, by, at, reason in reqs:
        if at > live.DAY_START:
            _emit(store, rid, f"Security setup {rid} submitted by {by}: {f['name']}", at)


def _emit(store, rid, title, ts):
    live.emit(store, 'security_setup', title, sim_ts=ts, source='secsetup', ref_type='security_request', ref_id=rid)


# ---------------------------------------------------------------- derived
def check(store, kind, f, req_id=None):
    """Completeness and validity of each field: list of {field, label, value, ok, msg}."""
    out = []
    taken = {r['security_id'] for r in store.q('select security_id from ref_securities')} | {r['contract'] for r in store.q('select contract from ref_futures')}
    taken |= {r['instrument_id'] for r in store.q('select instrument_id, req_id from secsetup_instruments') if r['req_id'] != req_id}
    for k, label in FIELDS[kind]:
        v = f.get(k)
        ok, msg = True, ''
        empty = v is None or (isinstance(v, str) and not v.strip())
        if empty:
            ok, msg = (k in OPTIONAL), ('optional' if k in OPTIONAL else 'missing')
        else:
            try:
                if k == 'isin':
                    if not isin_ok(v):
                        ok, msg = False, 'not a valid ISIN (2 letters, 9 characters, check digit)'
                    elif v in taken:
                        ok, msg = False, 'already set up'
                elif k == 'contract':
                    if not re.fullmatch(r'[A-Z0-9]{1,6}[FGHJKMNQUVXZ][0-9]', str(v)):
                        ok, msg = False, 'expected root, month code and year digit, for example TYM7'
                    elif v in taken:
                        ok, msg = False, 'already set up'
                elif k == 'ccy' and v not in CCYS:
                    ok, msg = False, 'one of ' + ', '.join(CCYS)
                elif k == 'coupon_pct' and not (0 <= float(v) <= 20):
                    ok, msg = False, 'between 0 and 20'
                elif k == 'frequency' and int(v) not in (1, 2, 4, 12):
                    ok, msg = False, '1, 2, 4 or 12'
                elif k == 'day_count' and v not in DAY_COUNTS:
                    ok, msg = False, 'one of ' + ', '.join(DAY_COUNTS)
                elif k == 'calendar' and v not in CALENDARS:
                    ok, msg = False, 'one of the calendars in use'
                elif k == 'settlement_lag_days' and not (0 <= int(v) <= 5):
                    ok, msg = False, '0 to 5 business days'
                elif k == 'place_of_settlement' and v not in PLACES:
                    ok, msg = False, 'one of the places in use'
                elif k == 'exchange' and v not in EXCHANGES:
                    ok, msg = False, 'one of ' + ', '.join(EXCHANGES)
                elif k == 'kind' and v not in ('BOND', 'STIR'):
                    ok, msg = False, 'BOND or STIR'
                elif k in ('point_value', 'tick_size', 'min_denomination') and float(v) <= 0:
                    ok, msg = False, 'must be positive'
                elif k in ('issue_date', 'first_coupon', 'maturity', 'last_trade', 'first_notice'):
                    _date(v)
            except (TypeError, ValueError):
                ok, msg = False, 'not a valid value'
        out.append(dict(field=k, label=label, value=v, ok=ok, msg=msg))
    by = {c['field']: c for c in out}
    try:
        if kind == 'bond' and by['issue_date']['ok'] and by['maturity']['ok'] and by['first_coupon']['ok'] and f.get('issue_date') and f.get('maturity'):
            i, fc, m = _date(f['issue_date']), _date(f.get('first_coupon')), _date(f['maturity'])
            if m <= D:
                by['maturity'].update(ok=False, msg='already matured')
            if fc and not (i < fc <= m):
                by['first_coupon'].update(ok=False, msg='must fall after the issue date and on or before maturity')
            if i >= m:
                by['issue_date'].update(ok=False, msg='must be before maturity')
        if kind == 'future' and by['last_trade']['ok'] and f.get('last_trade') and _date(f['last_trade']) <= D:
            by['last_trade'].update(ok=False, msg='already expired')
        if f.get('ccy') and f.get('calendar') and by['calendar']['ok'] and not f['calendar'].startswith(f['ccy']):
            by['calendar'].update(ok=True, msg=f"note: calendar differs from the currency {f['ccy']}")
    except (TypeError, ValueError):
        pass
    return out


def requests(store, now, ids=None):
    reqs = store.q(f"select * from secsetup_requests where {live.vis_ts('requested_at')} order by requested_at", [now])
    if ids:
        reqs = [r for r in reqs if r['req_id'] in ids]
    by = {}
    for s in store.q(f"select * from secsetup_steps where {live.vis_ts('ts')} order by ts, step_id", [now]):
        by.setdefault(s['req_id'], []).append(s)
    for r in reqs:
        f = json.loads(r['fields_json'])
        ss = by.get(r['req_id'], [])
        dec = None
        editors = set()
        for s in ss:
            if s['action'] == 'edit' and not dec:
                f[s['field']] = json.loads(s['new_value']) if s['new_value'] else None
                editors.add(s['actor'])
            elif s['action'] in ('approve', 'reject', 'withdraw') and not dec:
                dec = s
        r['fields'] = f
        r['steps'] = ss
        r['editors'] = sorted(editors)
        chk = check(store, r['kind'], f, r['req_id'])
        r['check'] = chk
        r['missing'] = [c['label'] for c in chk if not c['ok']]
        r['complete'] = not r['missing']
        r['decision'] = dec
        if dec:
            r['status'] = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn'}[dec['action']]
        else:
            r['status'] = 'pending approval' if r['complete'] else 'incomplete'
        r['instrument_id'] = f.get('isin') if r['kind'] == 'bond' else f.get('contract')
        r['last_change'] = max([r['requested_at']] + [s['ts'] for s in ss if s['action'] == 'edit'])
    return reqs


def rebuild(store, force=False, now=None):
    with live._lock:
        now = now or live.now(store)
        sig = store.q(f"""select (select count(*) from secsetup_steps where {live.vis_ts('ts')}) a,
                                 (select count(*) from secsetup_requests where {live.vis_ts('requested_at')}) b""", [now, now])[0]
        sig = (sig['a'], sig['b'])
        if not force and _SIG.get('s') == sig:
            return
        _SIG['s'] = sig
        rows = []
        for r in requests(store, now):
            if r['status'] == 'approved':
                rows.append([r['instrument_id'], r['kind'], r['fields'].get('name'), r['fields'].get('ccy'), json.dumps(r['fields'], default=str), r['req_id'],
                             r['requested_by'], r['decision']['actor'], r['decision']['ts']])
        store.x('delete from secsetup_instruments')
        if rows:
            store.xmany('insert into secsetup_instruments values (?, ?, ?, ?, ?, ?, ?, ?, ?)', rows)


# ---------------------------------------------------------------- live
def on_tick(store, now):
    _ready(store)
    rebuild(store, now=now)


def badge(store, now):
    _ready(store)
    rq = requests(store, now)
    n = sum(1 for r in rq if r['status'] in ('pending approval', 'incomplete'))
    late = any(r['status'] in ('pending approval', 'incomplete') and now > r['requested_at'] + timedelta(minutes=SLA_MIN) for r in rq)
    return n, 'bad' if late else ('warn' if n else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    for r in requests(store, now):
        if r['status'] not in ('pending approval', 'incomplete'):
            continue
        due = r['requested_at'] + timedelta(minutes=SLA_MIN)
        if now > due:
            out.append(dict(source='secsetup', kind='approval past SLA' if r['complete'] else 'incomplete setup', ref_type='security_request',
                            ref_id=r['req_id'], trade_id=None, severity='medium', opened_at=r['requested_at'], due_at=due, owner='Static data',
                            title=f"Security setup {r['req_id']} {r['fields'].get('name')}: {r['status']} for more than {SLA_MIN // 60} hours",
                            detail=('Fields to fix: ' + ', '.join(r['missing'])) if r['missing'] else 'Complete; waiting for a second person to approve',
                            amount_usd=None, ccy=r['fields'].get('ccy')))
    return out


# ---------------------------------------------------------------- routes
def _brief(r):
    return dict(req_id=r['req_id'], kind=r['kind'], instrument_id=r['instrument_id'], name=r['fields'].get('name'), ccy=r['fields'].get('ccy'),
                requested_by=r['requested_by'], requested_at=r['requested_at'], status=r['status'], missing=len(r['missing']),
                decided_by=r['decision']['actor'] if r['decision'] else None, decided_at=r['decision']['ts'] if r['decision'] else None,
                last_change=r['last_change'], editors=r['editors'])


def r_requests(app, a):
    s = app.store
    _ready(s)
    rows = [_brief(r) for r in requests(s, live.now(s))]
    if a.get('status') == 'open':
        rows = [r for r in rows if r['status'] in ('pending approval', 'incomplete')]
    elif a.get('status'):
        rows = [r for r in rows if r['status'] == a['status']]
    rows.sort(key=lambda r: r['requested_at'], reverse=True)
    return rows


def r_request(app, a):
    s = app.store
    _ready(s)
    rq = requests(s, live.now(s), [a['id']])
    if not rq:
        raise KeyError(a['id'])
    r = rq[0]
    out = _brief(r)
    out.update(reason=r['reason'], fields=r['fields'], check=r['check'], steps=r['steps'], missing_fields=r['missing'])
    return out


def r_instruments(app, a):
    s = app.store
    _ready(s)
    rebuild(s)
    new = s.q('select * from secsetup_instruments order by approved_at desc')
    for n in new:
        n['fields'] = json.loads(n.pop('fields_json'))
    ref = s.q("select security_id as instrument_id, 'bond' kind, name, ccy, coupon_pct, day_count, maturity, settlement_lag_days from ref_securities order by security_id")
    fut = s.q("select contract as instrument_id, 'future' kind, name, ccy, exchange, point_value, last_trade from ref_futures order by contract")
    return {'approved': new, 'pricing_reference': ref + fut}


def r_meta(app, a):
    return dict(fields={k: [{'field': f, 'label': l, 'optional': f in OPTIONAL} for f, l in v] for k, v in FIELDS.items()},
                day_counts=DAY_COUNTS, calendars=CALENDARS, places=PLACES, exchanges=EXCHANGES, ccys=CCYS)


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rq = requests(s, now)
    return dict(pending=sum(1 for r in rq if r['status'] == 'pending approval'), incomplete=sum(1 for r in rq if r['status'] == 'incomplete'),
                approved=sum(1 for r in rq if r['status'] == 'approved'), approved_today=sum(1 for r in rq if r['status'] == 'approved' and r['decision']['ts'].date() == D),
                rejected=sum(1 for r in rq if r['status'] == 'rejected'), late=len(exceptions(s, now)))


def _coerce(kind, k, v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if k in ('coupon_pct', 'point_value', 'tick_size', 'min_denomination'):
        try:
            return float(v)
        except ValueError:
            return v
    if k in ('frequency', 'settlement_lag_days'):
        try:
            return int(v)
        except ValueError:
            return v
    return str(v).strip().upper() if k in ('isin', 'contract', 'ccy', 'kind') else str(v).strip()


def r_edit(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rq = requests(s, now, [b.get('req_id')])
        if not rq:
            raise ValueError('request not found')
        r = rq[0]
        actor = (b.get('actor') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        if r['status'] not in ('pending approval', 'incomplete'):
            raise ValueError(f"the request is {r['status']}")
        valid = {k for k, _ in FIELDS[r['kind']]}
        n = 0
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from secsetup_steps')[0]['n']
        for k, v in (b.get('fields') or {}).items():
            if k not in valid:
                raise ValueError(f'unknown field {k}')
            v = _coerce(r['kind'], k, v)
            if v == r['fields'].get(k) or (v is None and r['fields'].get(k) in (None, '')):
                continue
            s.x('insert into secsetup_steps values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [sid + n, r['req_id'], 'edit', actor, now, k, json.dumps(r['fields'].get(k)), json.dumps(v), b.get('note') or '', 'user'])
            n += 1
        if n:
            _emit(s, r['req_id'], f"Security setup {r['req_id']}: {n} field(s) changed by {actor}", now)
        rebuild(s, force=True)
    return {'ok': True, 'changed': n}


def r_decide(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rq = requests(s, now, [b.get('req_id')])
        if not rq:
            raise ValueError('request not found')
        r = rq[0]
        actor, action = (b.get('actor') or '').strip(), b.get('action')
        if not actor:
            raise ValueError('choose who is acting')
        if action not in ('approve', 'reject', 'withdraw'):
            raise ValueError('action is approve, reject or withdraw')
        if r['status'] not in ('pending approval', 'incomplete'):
            raise ValueError(f"the request is {r['status']}")
        if action == 'approve':
            if not r['complete']:
                raise ValueError('the completeness check fails: ' + ', '.join(r['missing']))
            if actor == r['requested_by'] or actor in r['editors']:
                raise ValueError(f"four-eyes rule: {actor} submitted or edited the request and cannot approve it")
        if action == 'reject' and actor == r['requested_by']:
            raise ValueError('the requester withdraws, a checker rejects')
        if action == 'withdraw' and actor != r['requested_by']:
            raise ValueError('only the requester can withdraw')
        if action == 'reject' and not (b.get('note') or '').strip():
            raise ValueError('give the reason for the rejection')
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from secsetup_steps')[0]['n']
        s.x('insert into secsetup_steps values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [sid, r['req_id'], action, actor, now, None, None, None, b.get('note') or '', 'user'])
        verb = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn'}[action]
        _emit(s, r['req_id'], f"Security setup {r['req_id']} {verb} by {actor}: {r['fields'].get('name')}", now)
        rebuild(s, force=True)
    return {'ok': True}


def r_new(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        kind, actor = b.get('kind'), (b.get('actor') or '').strip()
        if kind not in FIELDS:
            raise ValueError('kind is bond or future')
        if not actor:
            raise ValueError('choose who is acting')
        f = {k: _coerce(kind, k, (b.get('fields') or {}).get(k)) for k, _ in FIELDS[kind]}
        if not f.get('name'):
            raise ValueError('give at least the name')
        n = s.q("select coalesce(max(cast(substr(req_id, 4) as integer)), 0) + 1 n from secsetup_requests")[0]['n']
        rid = f'SR-{n:04d}'
        s.x('insert into secsetup_requests values (?, ?, ?, ?, ?, ?, ?, ?)', [rid, kind, f['name'], json.dumps(f), actor, now, b.get('reason') or '', 'user'])
        _emit(s, rid, f"Security setup {rid} submitted by {actor}: {f['name']}", now)
    return {'ok': True, 'req_id': rid}


ROUTES = {
    'GET /api/secsetup/requests': r_requests,
    'GET /api/secsetup/request': r_request,
    'GET /api/secsetup/instruments': r_instruments,
    'GET /api/secsetup/meta': r_meta,
    'GET /api/secsetup/summary': r_summary,
    'POST /api/secsetup/edit': r_edit,
    'POST /api/secsetup/decide': r_decide,
    'POST /api/secsetup/new': r_new,
}
