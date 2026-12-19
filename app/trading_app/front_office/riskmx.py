"""Risk matrix (stream F, front office and risk, screen `riskmx`).

(a) DV01 heat map: key-rate DV01 in USD per bp (value change for a 1 bp fall in rates) by book and tenor bucket (3M 1Y 2Y 5Y
    10Y 30Y), from risk_buckets for the trades visible at the clock (live.vis_trade), optionally for one curve currency.
    Totals by row and column. Beside each book: its DV01 limit and usage from ops_limits.market() (cfg_market_limits of stream D
    when present, else the ops_limits defaults; all currencies, estimated DV01 included for a trade with no risk row yet).
(b) FX delta: net exposure by currency and book in USD: valuations_by_ccy.value_usd (mark-to-market plus settled cash, by
    currency) at the latest close of each visible trade, non-USD currencies.
(c) Stress grid: full revaluation of the visible portfolio with the pricing engine (ops_recalc._base: the generator's engine
    trades and market history, with the market data overrides in force and the trade amendments applied, as ops_recalc does)
    at the 15 Dec close, for parallel shifts of every OIS curve (-100, -50, -25, +25, +50, +100 bp; government curves are
    spreads over OIS, so they move too) and for USD +5% and -5% against EUR, GBP and CAD (EURUSD and GBPUSD divided by 1.05 or
    0.95, USDCAD multiplied). P&L in USD by book = value in the scenario less the base value, each currency translated at the
    scenario's spot. Futures: the change of the model futures price times point value and contracts.
    Cached in memory, keyed by the number of visible trades and the latest recalc run id; computed on request only
    (GET /api/riskmx/stress?compute=1) and logged in riskmx_stress_log.

Routes: GET /api/riskmx/heat?ccy=, GET /api/riskmx/detail?book=&bucket=&ccy=, GET /api/riskmx/fx, GET /api/riskmx/stress[?compute=1]
Table: riskmx_stress_log (one row per computation).
Exceptions: DV01 usage over the book's limit (high, Market risk)."""
import copy, json, time, threading
from datetime import datetime, timedelta
from .. import live

LIVE = live.LIVE_DAY
BUCKETS = ['3M', '1Y', '2Y', '5Y', '10Y', '30Y']
RATE_SHIFTS = [-100, -50, -25, 25, 50, 100]
FX_SHOCKS = [5, -5]
_lock = threading.Lock()
_cache = {}


def init(store, reset=False):
    if reset:
        store.x('drop table if exists riskmx_stress_log')
        _cache.clear()
    store.x("""create table if not exists riskmx_stress_log (run_no integer, sim_ts timestamp, real_ts timestamp, visible_trades integer,
               recalc_run integer, trades_valued integer, seconds double, total_json varchar)""")


def _hh(now):
    return now.strftime('%H:%M')


# ---------------------------------------------------------------- (a) heat map
def heat(store, now, ccy=None):
    p = [_hh(now)]
    w = ''
    if ccy:
        w = ' and rb.ccy = ?'
        p.append(ccy)
    rows = store.q(f"""select t.book, rb.bucket, sum(rb.dv01_usd) v, count(distinct rb.trade_id) n from risk_buckets rb join trades t on t.trade_id = rb.trade_id
                       where rb.date = (select max(date) from risk_buckets) and {live.vis_trade('t')}{w} group by 1, 2""", p)
    ntr = {r['book']: r['n'] for r in store.q(f"""select t.book, count(distinct rb.trade_id) n from risk_buckets rb join trades t on t.trade_id = rb.trade_id
                       where rb.date = (select max(date) from risk_buckets) and {live.vis_trade('t')}{w} and rb.dv01_usd <> 0 group by 1""", p)}
    from ..middle_office.limits import market
    lim = {r['book']: r for r in market(store, now)}
    books = {}
    for r in rows:
        b = books.setdefault(r['book'], {k: 0.0 for k in BUCKETS})
        b[r['bucket']] = b.get(r['bucket'], 0.0) + (r['v'] or 0.0)
    out = []
    for book in sorted(set(books) | {k for k, v in lim.items() if v['trades']}):
        b = books.get(book, {k: 0.0 for k in BUCKETS})
        L = lim.get(book) or {}
        out.append(dict(book=book, buckets={k: round(b.get(k, 0.0), 2) for k in BUCKETS}, total=round(sum(b.values()), 2), trades=ntr.get(book, 0),
                        limit=L.get('limit'), dv01_all=L.get('dv01'), usage=L.get('usage'), status=L.get('status'), warn_pct=L.get('warn_pct'),
                        estimated=L.get('estimated', 0), source=L.get('source')))
    cols = {k: round(sum(r['buckets'][k] for r in out), 2) for k in BUCKETS}
    mx = max([abs(v) for r in out for v in r['buckets'].values()] + [1.0])
    return dict(rows=out, cols=cols, total=round(sum(cols.values()), 2), max_abs=mx, buckets=BUCKETS)


def detail(store, now, book, bucket=None, ccy=None):
    p = [book, _hh(now)]
    w = ''
    if ccy:
        w += ' and rb.ccy = ?'
        p.append(ccy)
    rows = store.q(f"""select rb.trade_id, rb.ccy, rb.bucket, rb.dv01_usd, t.product, t.instrument, t.direction, t.cpty_name, t.maturity, t.trade_date, t.trade_time
                       from risk_buckets rb join trades t on t.trade_id = rb.trade_id
                       where rb.date = (select max(date) from risk_buckets) and t.book = ? and {live.vis_trade('t')}{w}""", p)
    tr = {}
    for r in rows:
        x = tr.setdefault(r['trade_id'], dict(trade_id=r['trade_id'], product=r['product'], instrument=r['instrument'], direction=r['direction'],
                                              cpty=r['cpty_name'], maturity=r['maturity'], booked_today=r['trade_date'] == LIVE, trade_time=r['trade_time'],
                                              buckets={k: 0.0 for k in BUCKETS}, ccys=set()))
        x['buckets'][r['bucket']] = round(x['buckets'].get(r['bucket'], 0.0) + (r['dv01_usd'] or 0.0), 2)
        if r['dv01_usd']:
            x['ccys'].add(r['ccy'])
    out = []
    for x in tr.values():
        x['total'] = round(sum(x['buckets'].values()), 2)
        x['ccys'] = sorted(x['ccys'])
        x['cell'] = x['buckets'].get(bucket) if bucket else x['total']
        if abs(x['total']) < 0.005 and not any(x['buckets'].values()):
            continue
        if bucket and abs(x['cell'] or 0) < 0.005:
            continue
        out.append(x)
    out.sort(key=lambda x: -abs(x['cell'] or 0))
    from ..middle_office.limits import market
    L = next((r for r in market(store, now) if r['book'] == book), None)
    return dict(book=book, bucket=bucket, ccy=ccy, trades=out, limit=L)


# ---------------------------------------------------------------- (b) FX delta
def fx_delta(store, now):
    rows = store.q(f"""select t.book, v.ccy, sum(v.value_usd) usd, sum(v.value_ccy) amt from valuations_by_ccy v join trades t on t.trade_id = v.trade_id
                       where v.date = (select max(date) from valuations_by_ccy w where w.trade_id = v.trade_id and w.date <= ?)
                         and {live.vis_trade('t')} and v.ccy <> 'USD' group by 1, 2""", [LIVE, _hh(now)])
    ccys = sorted({r['ccy'] for r in rows})
    books = {}
    for r in rows:
        b = books.setdefault(r['book'], dict(book=r['book'], usd={c: 0.0 for c in ccys}, amt={c: 0.0 for c in ccys}))
        b['usd'][r['ccy']] = round(r['usd'] or 0.0, 2)
        b['amt'][r['ccy']] = round(r['amt'] or 0.0, 2)
    out = []
    for b in sorted(books.values(), key=lambda x: x['book']):
        b['total'] = round(sum(b['usd'].values()), 2)
        if any(abs(v) >= 0.5 for v in b['usd'].values()):
            out.append(b)
    cols = {c: round(sum(b['usd'][c] for b in out), 2) for c in ccys}
    amts = {c: round(sum(b['amt'][c] for b in out), 2) for c in ccys}
    return dict(ccys=ccys, rows=out, cols=cols, amounts=amts, total=round(sum(cols.values()), 2))


# ---------------------------------------------------------------- (c) stress
def scenarios():
    out = [dict(id=f'ir{s:+d}', label=f'{s:+d} bp', kind='rates', shift_bp=s) for s in RATE_SHIFTS]
    out += [dict(id=f'fx{s:+d}', label=f'USD {s:+d}%', kind='fx', pct=s) for s in FX_SHOCKS]
    return out


def _key(store, now):
    n = store.q(f"select count(*) n from trades t where {live.vis_trade('t')}", [_hh(now)])[0]['n']
    try:
        rid = store.q('select coalesce(max(run_id), 0) r from recalc_log')[0]['r']
    except Exception:
        rid = 0
    return (int(n), int(rid))


def compute(store, now):
    """Full revaluation of the visible trades at the 15 Dec close for each scenario; P&L by book in USD."""
    t0 = time.time()
    from ..front_office import recalc as R
    from hg.market import Market
    from hg.engine import Engine, OBS
    from hg.pricing import Pricer
    h, p, T, LT = R._base(store)
    inputs = R._md_inputs(store, now)
    tch = {}
    for c in R._changes(store):
        if c['table_name'] == 'trades':
            tch.setdefault(c['trade_id'], []).append(c)
    h2, notes = R._overlay(h, p, inputs)
    p2 = Pricer(h2)
    eng = {t['trade_id']: t for t in T + LT}
    vis = store.q(f"select trade_id, book from trades t where {live.vis_trade('t')}", [_hh(now)])
    cur, missing = [], []
    for r in vis:
        t = eng.get(r['trade_id'])
        if t is None:
            missing.append(r['trade_id'])
            continue
        t = R._amended(t, tch[t['trade_id']]) if t['trade_id'] in tch else t
        if t['trade_date'] <= OBS:
            cur.append((r['book'] or t['book'], t))
    E = Engine(p2, [t for _, t in cur])
    m0 = Market(h2, OBS)
    sc = scenarios()
    mkts = {}
    for s in sc:
        if s['kind'] == 'rates':
            m = Market(h2, OBS)
            for c in m.ois:
                m.ois[c].shift = s['shift_bp'] / 10000.0
        else:
            k = 1 + s['pct'] / 100.0
            h3 = copy.copy(h2)
            h3.fx = {kk: v.copy() for kk, v in h2.fx.items()}
            i = m0.i
            for pair in h3.fx:
                if pair.endswith('USD'):
                    h3.fx[pair][i] = h3.fx[pair][i] / k
                elif pair.startswith('USD'):
                    h3.fx[pair][i] = h3.fx[pair][i] * k
            m = Market(h3, OBS)
        mkts[s['id']] = m
    books, base_tot = {}, 0.0
    for book, t in cur:
        V = E.value(t, OBS)
        u0 = sum(v * m0.usd_per(c) for c, v in V.items())
        base_tot += u0
        b = books.setdefault(book, dict(book=book, base_usd=0.0, trades=0, pnl={s['id']: 0.0 for s in sc}))
        b['base_usd'] += u0
        b['trades'] += 1
        fut = t['product'] == 'Future'
        if fut:
            f = t['future']
            fp0 = p2.future_price(f, m0, exact=True) if OBS <= f.last_trade else None
        else:
            pv0 = p2.pv(t['flows'], m0)
        for s in sc:
            m = mkts[s['id']]
            Vs = dict(V)
            if fut:
                if fp0 is not None and s['kind'] == 'rates':
                    Vs[t['ccy']] = Vs.get(t['ccy'], 0.0) + (p2.future_price(f, m, exact=True) - fp0) * f.point_value * t['contracts']
            elif s['kind'] == 'rates':
                pvs = p2.pv(t['flows'], m)
                for c in set(pv0) | set(pvs):
                    Vs[c] = Vs.get(c, 0.0) - pv0.get(c, 0.0) + pvs.get(c, 0.0)
            us = sum(v * m.usd_per(c) for c, v in Vs.items())
            b['pnl'][s['id']] += us - u0
    rows = []
    for b in sorted(books.values(), key=lambda x: x['book']):
        b['base_usd'] = round(b['base_usd'], 2)
        b['pnl'] = {k: round(v, 2) for k, v in b['pnl'].items()}
        rows.append(b)
    tot = {s['id']: round(sum(b['pnl'][s['id']] for b in rows), 2) for s in sc}
    secs = round(time.time() - t0, 2)
    return dict(scenarios=sc, rows=rows, total=tot, base_usd=round(base_tot, 2), trades_valued=len(cur), not_in_engine=missing,
                overrides=sorted({x['src'] for x in inputs}), amended=sorted(tch), notes=notes, seconds=secs, close=str(OBS))


def stress(store, now, do_compute=False):
    key = _key(store, now)
    with _lock:
        c = _cache.get('res')
        fresh = c is not None and c['key'] == list(key)
        if do_compute and not fresh:
            res = compute(store, now)
            res.update(key=list(key), computed_at=now, computed_real=datetime.now())
            _cache['res'] = res
            n = store.q('select coalesce(max(run_no), 0) + 1 n from riskmx_stress_log')[0]['n']
            store.x('insert into riskmx_stress_log values (?, ?, ?, ?, ?, ?, ?, ?)',
                    [n, now, datetime.now(), key[0], key[1], res['trades_valued'], res['seconds'], json.dumps(res['total'])])
            c, fresh = res, True
    if c is None:
        return dict(state='not computed', key=list(key), scenarios=scenarios(), visible_trades=key[0], recalc_run=key[1])
    return dict(c, state='current' if fresh else 'stale', current_key=list(key), visible_trades=key[0], recalc_run=key[1])


# ---------------------------------------------------------------- exceptions and routes
def dv01_breaches(store, now):
    """DV01 over limit by book. Not sent to the exceptions queue: the Limits module (ops_limits) raises the same breach."""
    out = []
    for r in heat(store, now)['rows']:
        if r['usage'] is not None and r['usage'] > 1.0:
            out.append(dict(source='riskmx', kind='dv01 over limit', ref_type='book', ref_id=r['book'], trade_id=None, severity='high',
                            opened_at=now, due_at=now + timedelta(hours=1), owner='Market risk', screen='riskmx',
                            title=f"DV01 over limit, {r['book']}: {r['usage']:.0%} of USD {r['limit']:,.0f}",
                            detail=f"Book DV01 USD {r['dv01_all']:,.0f} per bp against a limit of {r['limit']:,.0f} ({r['source']}). "
                                   f"Key-rate total from the risk matrix USD {r['total']:,.0f}.",
                            amount_usd=r['dv01_all'], ccy='USD'))
    return out


def r_heat(app, a):
    s = app.store
    now = live.now(s)
    ccy = a.get('ccy') or None
    d = heat(s, now, ccy)
    d.update(now=now, ccy=ccy, ccys=[r['c'] for r in s.q('select distinct ccy c from risk_buckets order by 1')],
             breaches=sum(1 for r in d['rows'] if r['usage'] is not None and r['usage'] > 1.0),
             warnings=sum(1 for r in d['rows'] if r['status'] == 'warning'))
    return d


def r_detail(app, a):
    s = app.store
    if not a.get('book'):
        raise ValueError('book is required')
    return detail(s, live.now(s), a['book'], a.get('bucket') or None, a.get('ccy') or None)


def r_fx(app, a):
    s = app.store
    now = live.now(s)
    return dict(fx_delta(s, now), now=now)


def r_stress(app, a):
    s = app.store
    now = live.now(s)
    return dict(stress(s, now, a.get('compute') in ('1', 'true', 'yes')), now=now)


ROUTES = {'GET /api/riskmx/heat': r_heat, 'GET /api/riskmx/detail': r_detail, 'GET /api/riskmx/fx': r_fx, 'GET /api/riskmx/stress': r_stress}
