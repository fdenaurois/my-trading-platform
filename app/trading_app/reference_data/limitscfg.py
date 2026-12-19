"""Credit and market limits configuration (stream D, screen `limitscfg`).

Tables
  cfg_credit_limits   one row per non-CCP counterparty (plus prospects once their credit line is approved): the limit in force
  cfg_market_limits   one row per book, metric 'DV01 USD', sized against the DV01 in `risk`
  limitscfg_seed      the limits as approved before the live day (the starting point of both cfg tables)
  limitscfg_requests  change requests (maker): change of limit, tenor or warning level, temporary excess with expiry, new line
  limitscfg_steps     decisions (checker): approve, reject, withdraw

cfg_credit_limits and cfg_market_limits are rebuilt from the seed and the approved requests visible at the clock, so a step
back to 07:00 shows the limits as they were then. limit_usd and limit_value are the limits in force, a temporary excess
included; base_limit_usd and base_limit_value are the permanent limits."""
import json, math
from datetime import datetime, date, timedelta
from .. import live

D = live.LIVE_DAY
SLA_MIN = 60
OWNER = {'credit': 'Credit risk', 'market': 'Market risk'}
CREDIT_DEFAULT = {'dealer': (250e6, 30), 'hedge fund': (50e6, 5), 'asset manager': (75e6, 10), 'pension': (150e6, 30),
                  'insurer': (150e6, 30), 'fund': (60e6, 5), 'corporate': (25e6, 10)}
_SIG = {}


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _ts(v):
    if v in (None, ''):
        return None
    if isinstance(v, datetime):
        return v
    s = str(v).strip().replace(' ', 'T')
    if len(s) <= 5 and ':' in s:
        hh, mm = s.split(':')
        return datetime(D.year, D.month, D.day, int(hh), int(mm))
    return datetime.fromisoformat(s[:19])


def nice(x):
    """Smallest round limit at or above x."""
    steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 10]
    if x <= 0:
        return 0
    e = 10 ** math.floor(math.log10(x))
    for s in steps:
        if s * e >= x - 1e-9:
            return s * e
    return 10 * e


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'limitscfg_steps') or not _has(store, 'cfg_market_limits'):
        init(store, False)


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        for t in ('cfg_credit_limits', 'cfg_market_limits', 'limitscfg_seed', 'limitscfg_requests', 'limitscfg_steps'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists limitscfg_seed (kind varchar, key varchar, name varchar, type varchar, desk varchar,
               metric varchar, limit_value double, tenor_max_years integer, warn_pct double, approved_by varchar, approved_at timestamp)""")
    store.x("""create table if not exists limitscfg_requests (req_id varchar, kind varchar, key varchar, name varchar, change varchar,
               new_limit double, new_tenor integer, new_warn_pct double, expiry_at timestamp, reason varchar, requested_by varchar,
               requested_at timestamp, origin varchar, case_id varchar)""")
    store.x("""create table if not exists limitscfg_steps (step_id integer, req_id varchar, action varchar, actor varchar, ts timestamp,
               note varchar, origin varchar)""")
    store.x("""create table if not exists cfg_credit_limits (cpty_id varchar, name varchar, type varchar, limit_usd double, base_limit_usd double,
               tenor_max_years integer, status varchar, approved_by varchar, approved_at timestamp, updated_at timestamp, temp_expiry timestamp)""")
    store.x("""create table if not exists cfg_market_limits (book varchar, desk varchar, metric varchar, limit_value double, base_limit_value double,
               warn_pct double, status varchar, approved_by varchar, approved_at timestamp, updated_at timestamp, temp_expiry timestamp)""")
    if store.q('select count(*) n from limitscfg_seed')[0]['n']:
        rebuild(store, force=True)
        return
    seed(store)
    rebuild(store, force=True)


def seed(store):
    rows = []
    for c in store.q("select cpty_id, name, type from ref_counterparties where type <> 'CCP' order by cpty_id"):
        lim, ten = CREDIT_DEFAULT.get(c['type'], (50e6, 5))
        mx = store.q("""select max(date_diff('day', DATE '2026-12-15', maturity)) / 365.25 y from trades
                        where cpty_id = ? and family in ('FX', 'Rates', 'Repo') and maturity >= DATE '2026-12-15'""", [c['cpty_id']])[0]['y']
        ten = max(ten, int(math.ceil(mx or 0)))
        rows.append(['credit', c['cpty_id'], c['name'], c['type'], None, 'Exposure USD', lim, ten, 90.0, 'Rafael Ortiz', datetime(2026, 6, 30, 16, 0)])
    # DV01 limits: sized on the largest DV01 each book carries over the day (the open plus the trades booked on the live day,
    # in booking order), with about 15% headroom, so the busiest books reach their warning level but not the limit
    dv = {}
    for b in store.q('select distinct book from trades'):
        path = store.q("""select t.trade_date, t.trade_time, r.dv01_usd from risk r join trades t using(trade_id) where t.book = ?
                          order by t.trade_date, t.trade_time""", [b['book']])
        pos = sum(r['dv01_usd'] or 0 for r in path if r['trade_date'] < D)
        peak = abs(pos)
        for r in path:
            if r['trade_date'] >= D:
                pos += r['dv01_usd'] or 0
                peak = max(peak, abs(pos))
        dv[b['book']] = peak
    for b in store.q('select book_id, desk from ref_books order by book_id'):
        floor = {'FX': 10000, 'Repo': 25000, 'Treasury': 50000}.get(b['desk'], 25000)
        rows.append(['market', b['book_id'], b['book_id'], None, b['desk'], 'DV01 USD', nice(max(floor, dv.get(b['book_id'], 0) * 1.15)), None, 80.0,
                     'Rafael Ortiz', datetime(2026, 9, 30, 17, 0)])
    store.xmany('insert into limitscfg_seed values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', rows)
    base = {(r[0], r[1]): r for r in rows}

    def req(rid, kind, key, change, by, at, new_limit=None, new_tenor=None, new_warn=None, expiry=None, reason='', origin='scheduled', case_id=None):
        name = base[(kind, key)][2] if (kind, key) in base else key
        store.x('insert into limitscfg_requests values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [rid, kind, key, name, change, new_limit, new_tenor, new_warn, expiry, reason, by, at, origin, case_id])

    sid = [0]

    def step(rid, action, actor, ts, note=''):
        sid[0] += 1
        store.x('insert into limitscfg_steps values (?, ?, ?, ?, ?, ?, ?)', [sid[0], rid, action, actor, ts, note, 'scheduled'])

    # history: two temporary excesses approved yesterday that expire today
    gb = base[('market', 'GOVT-EUR-LDN')][6]
    req('LR-0001', 'market', 'GOVT-EUR-LDN', 'temporary excess', 'Owen Mercer', T(15, 10, 14), new_limit=nice(gb * 1.3), expiry=T(12, 0),
        reason='Bund auction hedge carried overnight; desk expects to reduce the position by noon')
    step('LR-0001', 'approve', 'Rafael Ortiz', T(15, 42, 14), 'Approved until 12:00 on 15 Dec')
    ab = base[('credit', 'C005')][6]
    req('LR-0002', 'credit', 'C005', 'temporary excess', 'Elena Brandt', T(16, 5, 14), new_limit=nice(ab * 1.2), expiry=T(17, 0),
        reason='Settlement exposure on the 15 Dec FX swap near legs ahead of the margin call')
    step('LR-0002', 'approve', 'Rafael Ortiz', T(16, 30, 14), 'Approved until 17:00 on 15 Dec')
    # live day: requests arrive during the day
    mb = base[('credit', 'C011')][6]
    req('LR-0003', 'credit', 'C011', 'change', 'Elena Brandt', T(7, 30), new_limit=nice(mb * 1.2),
        reason='Annual review: larger EUR forward programme agreed with Marlowe Bank AG')
    step('LR-0003', 'approve', 'Rafael Ortiz', T(9, 10), 'Annual review pack checked')
    rb = base[('market', 'RATES-USD-NY')][6]
    req('LR-0004', 'market', 'RATES-USD-NY', 'temporary excess', 'Owen Mercer', T(8, 20), new_limit=nice(rb * 1.3), expiry=T(18, 0),
        reason='Client swap expected at midday before the hedge with SOFR futures is complete')
    req('LR-0005', 'credit', 'C007', 'change', 'Elena Brandt', T(13, 40), new_tenor=12,
        reason='Client asks for a 12-year CAD swap to match a new term loan')
    req('LR-0006', 'credit', 'P001', 'new', 'Dana Whitfield', T(12, 0), new_limit=40e6, new_tenor=5,
        reason='Onboarding case OB-P001: credit line for FX, swaps and repo', case_id='OB-P001')
    store.x("update limitscfg_requests set name = 'Halden Ridge Capital LP' where req_id = 'LR-0006'")
    for r in store.q("select * from limitscfg_requests where requested_at > ?", [live.DAY_START]):
        _emit_request(store, r, r['requested_at'])
    for s in store.q("select s.*, r.key, r.name, r.kind from limitscfg_steps s join limitscfg_requests r using(req_id) where s.ts > ?", [live.DAY_START]):
        live.emit(store, 'limit_change', f"Limit request {s['req_id']} {s['action']}d by {s['actor']}: {s['name']}", sim_ts=s['ts'],
                  source='limitscfg', ref_type='limit_request', ref_id=s['req_id'], detail={'action': s['action'], 'key': s['key']})


def _emit_request(store, r, ts):
    what = {'change': 'change', 'temporary excess': 'temporary excess', 'new': 'new credit line'}.get(r['change'], r['change'])
    live.emit(store, 'limit_change', f"Limit request {r['req_id']}: {what} for {r['name']} by {r['requested_by']}", sim_ts=ts,
              source='limitscfg', ref_type='limit_request', ref_id=r['req_id'], detail={'kind': r['kind'], 'key': r['key']})


# ---------------------------------------------------------------- derived state
def requests(store, now=None):
    """Every visible request with its derived status and decision."""
    now = now or live.now(store)
    reqs = store.q(f"select * from limitscfg_requests where {live.vis_ts('requested_at')} order by requested_at, req_id", [now])
    steps = store.q(f"select * from limitscfg_steps where {live.vis_ts('ts')} order by ts, step_id", [now])
    by = {}
    for s in steps:
        by.setdefault(s['req_id'], []).append(s)
    for r in reqs:
        ss = by.get(r['req_id'], [])
        dec = next((s for s in ss if s['action'] in ('approve', 'reject', 'withdraw')), None)
        r['steps'] = ss
        r['decided_by'] = dec['actor'] if dec else None
        r['decided_at'] = dec['ts'] if dec else None
        r['decision_note'] = dec['note'] if dec else None
        if not dec:
            r['status'] = 'pending approval'
        elif dec['action'] == 'reject':
            r['status'] = 'rejected'
        elif dec['action'] == 'withdraw':
            r['status'] = 'withdrawn'
        elif r['change'] == 'temporary excess' and r['expiry_at'] and now >= r['expiry_at']:
            r['status'] = 'expired'
        elif r['change'] == 'temporary excess':
            r['status'] = 'approved, in force'
        else:
            r['status'] = 'approved'
        r['sla_due'] = r['requested_at'] + timedelta(minutes=SLA_MIN)
        r['overdue'] = r['status'] == 'pending approval' and now > r['sla_due']
    return reqs


def rebuild(store, force=False, now=None):
    with live._lock:
        return _rebuild(store, force, now)


def _rebuild(store, force=False, now=None):
    now = now or live.now(store)
    sig = store.q(f"""select (select count(*) from limitscfg_steps where {live.vis_ts('ts')}) a,
                             (select count(*) from limitscfg_requests where {live.vis_ts('requested_at')}) b,
                             (select count(*) from limitscfg_requests where expiry_at <= ?) c""", [now, now, now])[0]
    sig = (sig['a'], sig['b'], sig['c'])
    if not force and _SIG.get('s') == sig:
        return
    _SIG['s'] = sig
    seed = store.q('select * from limitscfg_seed')
    cur = {}
    for s in seed:
        cur[(s['kind'], s['key'])] = dict(kind=s['kind'], key=s['key'], name=s['name'], type=s['type'], desk=s['desk'], limit=s['limit_value'],
                                          base=s['limit_value'], tenor=s['tenor_max_years'], warn=s['warn_pct'], status='active',
                                          approved_by=s['approved_by'], approved_at=s['approved_at'], updated_at=s['approved_at'], expiry=None)
    ok = [r for r in requests(store, now) if r['status'] in ('approved', 'approved, in force', 'expired')]
    ok.sort(key=lambda r: r['decided_at'])
    for r in ok:
        k = (r['kind'], r['key'])
        if k not in cur:
            if r['change'] != 'new':
                continue
            cur[k] = dict(kind=r['kind'], key=r['key'], name=r['name'], type='prospect', desk=None, limit=0, base=0, tenor=0, warn=90.0,
                          status='pending onboarding', approved_by=None, approved_at=None, updated_at=None, expiry=None)
        c = cur[k]
        if r['change'] == 'temporary excess':
            if r['status'] == 'approved, in force':
                c.update(limit=r['new_limit'], status='temporary excess', expiry=r['expiry_at'], approved_by=r['decided_by'],
                         approved_at=r['decided_at'], updated_at=r['decided_at'])
            else:
                c.update(limit=c['base'], status='active' if c['status'] == 'temporary excess' else c['status'], expiry=None,
                         updated_at=r['expiry_at'])
            continue
        if r['new_limit'] is not None:
            c['base'] = r['new_limit']
            if c['status'] != 'temporary excess':
                c['limit'] = r['new_limit']
        if r['new_tenor'] is not None:
            c['tenor'] = r['new_tenor']
        if r['new_warn_pct'] is not None:
            c['warn'] = r['new_warn_pct']
        c.update(approved_by=r['decided_by'], approved_at=r['decided_at'], updated_at=r['decided_at'])
    # prospects become active when their onboarding case is complete
    if _has(store, 'onboarding_cases'):
        done = {r['cpty_id'] for r in store.q("select cpty_id from onboarding_cases where status = 'complete'")}
        for c in cur.values():
            if c['status'] == 'pending onboarding' and c['key'] in done:
                c['status'] = 'active'
    cr = [[c['key'], c['name'], c['type'], c['limit'], c['base'], c['tenor'], c['status'], c['approved_by'], c['approved_at'],
           c['updated_at'], c['expiry']] for c in cur.values() if c['kind'] == 'credit']
    mk = [[c['key'], c['desk'], 'DV01 USD', c['limit'], c['base'], c['warn'], c['status'], c['approved_by'], c['approved_at'],
           c['updated_at'], c['expiry']] for c in cur.values() if c['kind'] == 'market']
    store.x('delete from cfg_credit_limits')
    store.x('delete from cfg_market_limits')
    if cr:
        store.xmany('insert into cfg_credit_limits values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', cr)
    if mk:
        store.xmany('insert into cfg_market_limits values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', mk)


def _exposure(store, now):
    """Derivative exposure per counterparty: net positive MTM of FX and rates trades at the last close before the live day,
    and the longest remaining tenor of live FX, rates and repo trades visible at the clock."""
    last = store.q('select max(date) d from valuations where date < ?', [D])[0]['d']
    ex = {r['cpty_id']: r for r in store.q(f"""select t.cpty_id, greatest(0, sum(v.mtm_usd)) exposure, sum(v.mtm_usd) net_mtm, count(*) n
                    from trades t join valuations v on v.trade_id = t.trade_id and v.date = ?
                    where t.family in ('FX', 'Rates') and t.maturity >= ? group by 1""", [last, D])}
    ten = {r['cpty_id']: r for r in store.q(f"""select t.cpty_id, max(date_diff('day', DATE '2026-12-15', t.maturity)) / 365.25 tenor, count(*) live_trades
                    from trades t where t.family in ('FX', 'Rates', 'Repo') and t.maturity >= DATE '2026-12-15' and {live.vis_trade('t')}
                    group by 1""", [live.hhmm(store)])}
    return last, ex, ten


def _dv01(store):
    return {r['book']: r for r in store.q(f"""select t.book, sum(r.dv01_usd) dv01, count(*) n from risk r join trades t using(trade_id)
                                               where {live.vis_trade('t')} group by 1""", [live.hhmm(store)])}


# ---------------------------------------------------------------- live
def on_tick(store, now):
    _ready(store)
    rebuild(store, now=now)


def badge(store, now):
    _ready(store)
    rq = requests(store, now)
    n = sum(1 for r in rq if r['status'] == 'pending approval')
    over = any(r['overdue'] for r in rq)
    return n, 'bad' if over else ('warn' if n else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    for r in requests(store, now):
        if r['overdue']:
            out.append(dict(source='limitscfg', kind='approval past SLA', ref_type='limit_request', ref_id=r['req_id'], trade_id=None,
                            severity='medium', opened_at=r['requested_at'], due_at=r['sla_due'], owner=OWNER[r['kind']],
                            title=f"Limit request {r['req_id']} for {r['name']} awaiting approval for more than {SLA_MIN} minutes",
                            detail=f"{r['change']} requested by {r['requested_by']}: {r['reason']}", amount_usd=r['new_limit'], ccy='USD'))
        if r['status'] == 'approved, in force' and r['expiry_at'] and now >= r['expiry_at'] - timedelta(minutes=60):
            out.append(dict(source='limitscfg', kind='temporary excess expiring', ref_type='limit_request', ref_id=r['req_id'], trade_id=None,
                            severity='medium', opened_at=r['expiry_at'] - timedelta(minutes=60), due_at=r['expiry_at'], owner=OWNER[r['kind']],
                            title=f"Temporary excess for {r['name']} expires at {r['expiry_at'].strftime('%H:%M')}",
                            detail=f"Limit goes back to the permanent level; extend with a new request or reduce the position. Approved by {r['decided_by']}.",
                            amount_usd=r['new_limit'], ccy='USD'))
    # usage against the limits is monitored by stream C (ops_limits), which reads cfg_credit_limits and cfg_market_limits
    return out


# ---------------------------------------------------------------- routes
def r_credit(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rebuild(s, now=now)
    last, ex, ten = _exposure(s, now)
    pend = {(r['kind'], r['key']): r['req_id'] for r in requests(s, now) if r['status'] == 'pending approval'}
    out = []
    for c in s.q('select * from cfg_credit_limits order by cpty_id'):
        e = ex.get(c['cpty_id']) or {}
        t = ten.get(c['cpty_id']) or {}
        c['exposure_usd'] = e.get('exposure') or 0.0
        c['net_mtm_usd'] = e.get('net_mtm')
        c['util_pct'] = round(100 * c['exposure_usd'] / c['limit_usd'], 1) if c['limit_usd'] else None
        c['longest_tenor_years'] = round(t['tenor'], 1) if t.get('tenor') is not None else None
        c['live_trades'] = t.get('live_trades') or 0
        c['tenor_ok'] = c['longest_tenor_years'] is None or c['tenor_max_years'] is None or c['longest_tenor_years'] <= c['tenor_max_years']
        c['pending_req'] = pend.get(('credit', c['cpty_id']))
        out.append(c)
    return {'asof_close': last, 'rows': out}


def r_market(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rebuild(s, now=now)
    dv = _dv01(s)
    pend = {(r['kind'], r['key']): r['req_id'] for r in requests(s, now) if r['status'] == 'pending approval'}
    out = []
    for c in s.q('select * from cfg_market_limits order by book'):
        d = dv.get(c['book']) or {}
        c['dv01_usd'] = d.get('dv01') or 0.0
        c['trades'] = d.get('n') or 0
        c['util_pct'] = round(100 * abs(c['dv01_usd']) / c['limit_value'], 1) if c['limit_value'] else None
        c['state'] = 'breach' if c['util_pct'] and c['util_pct'] > 100 else ('warning' if c['util_pct'] and c['util_pct'] >= c['warn_pct'] else 'within')
        c['pending_req'] = pend.get(('market', c['book']))
        out.append(c)
    return {'rows': out}


def _clean_req(r):
    r = dict(r)
    r.pop('steps', None)
    return r


def r_requests(app, a):
    s = app.store
    _ready(s)
    rq = requests(s)
    st = a.get('status')
    if st == 'open':
        rq = [r for r in rq if r['status'] == 'pending approval']
    elif st:
        rq = [r for r in rq if r['status'] == st]
    if a.get('kind'):
        rq = [r for r in rq if r['kind'] == a['kind']]
    rq.sort(key=lambda r: r['requested_at'], reverse=True)
    return [_clean_req(r) for r in rq]


def r_history(app, a):
    """History of one limit: the approved starting point, then every request and decision."""
    s = app.store
    _ready(s)
    kind, key = a.get('kind'), a.get('key')
    out = []
    for sd in s.q('select * from limitscfg_seed where kind = ? and key = ?', [kind, key]):
        out.append(dict(ts=sd['approved_at'], event='limit approved (annual review)', actor=sd['approved_by'], req_id=None,
                        detail=f"limit {sd['limit_value']:,.0f}" + (f", tenor {sd['tenor_max_years']} years" if sd['tenor_max_years'] else '')
                        + (f", warning at {sd['warn_pct']:.0f}%" if kind == 'market' else '')))
    for r in requests(s):
        if r['kind'] != kind or r['key'] != key:
            continue
        parts = []
        if r['new_limit'] is not None:
            parts.append(f"limit {r['new_limit']:,.0f}")
        if r['new_tenor'] is not None:
            parts.append(f"tenor {r['new_tenor']} years")
        if r['new_warn_pct'] is not None:
            parts.append(f"warning at {r['new_warn_pct']:.0f}%")
        if r['expiry_at']:
            parts.append(f"until {r['expiry_at'].strftime('%d %b %H:%M')}")
        out.append(dict(ts=r['requested_at'], event=f"{r['change']} requested", actor=r['requested_by'], req_id=r['req_id'],
                        detail=', '.join(parts) + (f". {r['reason']}" if r['reason'] else '')))
        for st in r['steps']:
            out.append(dict(ts=st['ts'], event=st['action'] + {'approve': 'd', 'reject': 'ed', 'withdraw': 'n'}.get(st['action'], ''),
                            actor=st['actor'], req_id=r['req_id'], detail=st['note'] or ''))
        if r['status'] == 'expired':
            out.append(dict(ts=r['expiry_at'], event='temporary excess expired', actor='system', req_id=r['req_id'], detail='back to the permanent limit'))
    out.sort(key=lambda x: x['ts'])
    return out


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rq = requests(s, now)
    cr = r_credit(app, {})['rows']
    mk = r_market(app, {})['rows']
    soon = [r for r in rq if r['status'] == 'approved, in force' and r['expiry_at'] and r['expiry_at'] - now <= timedelta(hours=2)]
    return dict(pending=sum(1 for r in rq if r['status'] == 'pending approval'), overdue=sum(1 for r in rq if r['overdue']),
                temp_in_force=sum(1 for r in rq if r['status'] == 'approved, in force'), expiring=len(soon),
                credit_lines=len(cr), market_limits=len(mk), market_warn=sum(1 for m in mk if m['state'] != 'within'),
                market_breach=sum(1 for m in mk if m['state'] == 'breach'), approved_today=sum(1 for r in rq if r['decided_at'] and r['decided_at'].date() == D and r['status'] != 'rejected' and r['status'] != 'withdrawn'))


def create_request(store, kind, key, change, actor, reason='', new_limit=None, new_tenor=None, new_warn_pct=None, expiry_at=None, name=None, case_id=None):
    _ready(store)
    if kind not in ('credit', 'market'):
        raise ValueError('kind is credit or market')
    if change not in ('change', 'temporary excess', 'new'):
        raise ValueError('change is change, temporary excess or new')
    if not actor:
        raise ValueError('choose who is acting (the requester)')
    now = live.now(store)
    seed = store.q('select * from limitscfg_seed where kind = ? and key = ?', [kind, key])
    if change != 'new' and not seed:
        raise ValueError(f'no {kind} limit for {key}')
    if change == 'new' and seed:
        raise ValueError(f'{key} already has a {kind} limit; request a change instead')
    if change == 'temporary excess':
        if new_limit is None or not expiry_at:
            raise ValueError('a temporary excess needs a limit and an expiry')
        if _ts(expiry_at) <= now:
            raise ValueError('the expiry must be after the current time')
    if new_limit is None and new_tenor is None and new_warn_pct is None:
        raise ValueError('nothing to change: give a limit, a tenor or a warning level')
    if new_limit is not None and float(new_limit) <= 0:
        raise ValueError('the limit must be positive')
    if any(r['status'] == 'pending approval' and r['kind'] == kind and r['key'] == key for r in requests(store, now)):
        raise ValueError(f'{key} already has a request awaiting approval')
    n = store.q("select coalesce(max(cast(substr(req_id, 4) as integer)), 0) + 1 n from limitscfg_requests")[0]['n']
    rid = f'LR-{n:04d}'
    nm = name or (seed[0]['name'] if seed else key)
    store.x('insert into limitscfg_requests values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [rid, kind, key, nm, change, float(new_limit) if new_limit not in (None, '') else None,
             int(new_tenor) if new_tenor not in (None, '') else None, float(new_warn_pct) if new_warn_pct not in (None, '') else None,
             _ts(expiry_at), reason, actor, now, 'user', case_id])
    r = store.q('select * from limitscfg_requests where req_id = ?', [rid])[0]
    _emit_request(store, r, now)
    rebuild(store, force=True)
    return r


def r_request(app, b):
    with live._lock:
        r = create_request(app.store, b.get('kind'), b.get('key'), b.get('change') or 'change', b.get('actor'), b.get('reason') or '',
                           b.get('new_limit') if b.get('new_limit') not in ('', None) else None,
                           b.get('new_tenor') if b.get('new_tenor') not in ('', None) else None,
                           b.get('new_warn_pct') if b.get('new_warn_pct') not in ('', None) else None, b.get('expiry_at') or None)
    return {'ok': True, 'request': r}


def r_decide(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rid, action, actor = b.get('req_id'), b.get('action'), b.get('actor')
        if action not in ('approve', 'reject', 'withdraw'):
            raise ValueError('action is approve, reject or withdraw')
        if not actor:
            raise ValueError('choose who is acting')
        r = next((x for x in requests(s, now) if x['req_id'] == rid), None)
        if not r:
            raise ValueError(f'request {rid} not found')
        if r['status'] != 'pending approval':
            raise ValueError(f"request {rid} is {r['status']}")
        if action == 'withdraw' and actor != r['requested_by']:
            raise ValueError('only the requester can withdraw a request')
        if action in ('approve', 'reject') and actor == r['requested_by']:
            raise ValueError(f"four-eyes rule: {actor} made the request and cannot approve or reject it")
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from limitscfg_steps')[0]['n']
        s.x('insert into limitscfg_steps values (?, ?, ?, ?, ?, ?, ?)', [sid, rid, action, actor, now, b.get('note') or '', 'user'])
        live.emit(s, 'limit_change', f"Limit request {rid} {action}{'d' if action == 'approve' else ('ed' if action == 'reject' else 'n')} by {actor}: {r['name']}",
                  sim_ts=now, source='limitscfg', ref_type='limit_request', ref_id=rid, detail={'action': action, 'key': r['key']})
        rebuild(s, force=True)
    return {'ok': True}


ROUTES = {
    'GET /api/limitscfg/credit': r_credit,
    'GET /api/limitscfg/market': r_market,
    'GET /api/limitscfg/requests': r_requests,
    'GET /api/limitscfg/history': r_history,
    'GET /api/limitscfg/summary': r_summary,
    'POST /api/limitscfg/request': r_request,
    'POST /api/limitscfg/decide': r_decide,
}
