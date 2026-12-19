"""Pre-trade checks (stream E, front office, screen `pretrade`).

Every trade booked on the live day (the base's and the feed's) has a pre-trade check record stamped one to four simulated
minutes before its booking time (seeded; for a trade booked late, the check sits just before the execution, see
plan()). A few seeded orders were blocked by the checks and never became trades. Checks, computed once when the records are
built (they are the record of what the system decided at the time):
  credit       counterparty credit line headroom after the order: ops_limits.credit() at the check time (cfg_credit_limits of
               stream D when present, else the defaults) plus the order's own exposure (ops_limits.trade_exposure), and the
               tenor against the line's maximum. Above the limit: soft breach up to 110%, hard above
  dv01         desk book DV01 after the order against the book's DV01 limit (ops_limits.market() at the check time plus the
               order's DV01). Soft breach above the limit up to 110%, hard above; an order that reduces the DV01 passes
  restricted   restricted list (pretrade_restricted): counterparty (or executing broker) and bond issuer. Hard
  permission   counterparty type against the product, and the onboarding case complete (stream D's onboarding_cases). Hard
  price        fat-finger check: order price against the model mid, with the tolerances of ops_validation (FX bp of notional,
               swaps bp running, repo bp a year, bonds points by issuer, futures % of the settlement price). Soft above the
               tolerance, hard above three times the tolerance
  size         notional against a threshold by product (USD equivalent; futures in lots). Soft above the threshold, hard
               above the hard threshold
Outcome: passed, passed with override (a soft breach overridden by the desk head with a reason) or blocked (a hard breach;
the order never became a trade). Statuses are derived at query time from the records, the actions and the clock: an override
awaits post-trade review until someone reviews it; a blocked order stays open 30 minutes, then expires, unless a desk head
overrides or rejects it first.

Tables: pretrade_meta (build stamp), pretrade_restricted (the restricted list), pretrade_orders (one record per order),
pretrade_actions (override, reject, review: scheduled ones and the ones people record)."""
import os, json, zlib, random
from datetime import date, datetime, timedelta
from .. import live

D = live.LIVE_DAY
SEED = 20261215
BLOCK_MINUTES = 30
LATE_N = 2                      # voice trades booked late (execution to booking over 15 minutes), seeded
CHECKS = [('credit', 'Credit line headroom'), ('dv01', 'Desk DV01 limit'), ('restricted', 'Restricted list'),
          ('permission', 'Client product permission'), ('price', 'Fat-finger price'), ('size', 'Notional size')]
DESK_HEAD = {'FX': 'Nadia Kerr', 'Rates': 'Owen Mercer', 'Government Bonds': 'Harriet Vance', 'Repo': 'Jonah Pryce', 'Treasury': 'Owen Mercer'}
TRADERS = {'FX': ['Leo Marsh', 'Ines Calloway'], 'Rates': ['Sam Okafor', 'Priscilla Dunn'], 'Government Bonds': ['Ruth Abernathy', 'Callum Shore'],
           'Repo': ['Colm Byrne'], 'Treasury': ['Sam Okafor']}
REVIEWER = 'Rafael Ortiz'
# notional thresholds, USD equivalent (futures: lots): (soft, hard)
SIZE = {'FX Spot': (25e6, 100e6), 'FX Forward': (25e6, 100e6), 'FX Swap': (25e6, 100e6), 'Interest Rate Swap': (150e6, 500e6),
        'Cross-Currency Swap': (100e6, 300e6), 'Bond': (45e6, 150e6), 'Repo': (100e6, 300e6), 'Future': (400, 1500)}
# price tolerances as in ops_validation (FX bp of notional, swaps bp running, repo bp a year, bonds points, futures %)
TOL = {'FX': 6.0, 'SWAP': 7.5, 'REPO': 15.0, 'FUT': 0.25, 'BOND': {'UST': 0.25, 'DBR': 0.15, 'FRTR': 0.15, 'CORP_USD_A': 0.50, 'CORP_EUR_A': 0.50}}
HARD_X = 3.0
# product permissions by counterparty type (dealers trade everything)
PERMIT = {'CCP': {'Interest Rate Swap', 'Future'},
          'hedge fund': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap', 'Bond', 'Repo', 'Future'},
          'fund': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap', 'Bond', 'Repo'},
          'asset manager': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap', 'Bond', 'Repo'},
          'pension': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap', 'Bond', 'Repo'},
          'insurer': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap', 'Bond', 'Repo'},
          'corporate': {'FX Spot', 'FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap'}}
OVERRIDE_REASON = {
    'size': 'Size above the desk threshold: client hedge sized to its underlying exposure; full size approved',
    'dv01': 'Book DV01 above the limit for less than an hour; offsetting futures hedge arranged with the desk',
    'credit': 'Exposure above the line until the collateral call of today settles; credit risk informed by phone',
    'price': 'Price away from the model mid in a fast market; checked against two dealer screens before quoting',
    'restricted': 'Released after a call with compliance', 'permission': 'Released after a call with client onboarding'}
_MEMO = {}


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _r(*parts):
    return random.Random(zlib.crc32(':'.join(str(p) for p in (SEED,) + parts).encode()))


def booked_dt(t):
    hh, mm = map(int, str(t['trade_time']).split(':')[:2])
    return datetime.combine(t['trade_date'], datetime.min.time()) + timedelta(hours=hh, minutes=mm)


def plan(trades):
    """Seeded times of each live-day trade: order received, pre-trade check, execution, booking. Shared with ops_execution.
    Normal trades: check 1 to 4 minutes before booking, execution between the check and the booking. Two voice trades
    (seeded) are booked 17 to 32 minutes after execution; their check sits just before the execution."""
    voice = sorted([t for t in trades if (t.get('channel') or '') == 'Voice' and str(t['trade_time']) >= '08:00'],
                   key=lambda t: zlib.crc32(f"{SEED}:late:{t['trade_id']}".encode()))
    late = {t['trade_id'] for t in voice[:LATE_N]}
    out = {}
    for t in trades:
        r = _r('tl', t['trade_id'])
        b = booked_dt(t)
        if t['trade_id'] in late:
            ex = b - timedelta(seconds=r.randint(17 * 60, 32 * 60))
            ck = ex - timedelta(seconds=r.randint(25, 70))
        else:
            k = r.randint(60, 240)
            ck = b - timedelta(seconds=k)
            ex = ck + timedelta(seconds=r.randint(10, max(11, k - 8)))
        rc = ck - timedelta(seconds=r.randint(8, 45))
        out[t['trade_id']] = dict(received=rc, checked=ck, executed=ex, booked=b, late=t['trade_id'] in late)
    return out


# ---------------------------------------------------------------- tables
def init(store, reset=False):
    if reset:
        for t in ('pretrade_meta', 'pretrade_restricted', 'pretrade_orders', 'pretrade_actions'):
            store.x(f'drop table if exists {t}')
        _MEMO.clear()
    store.x('create table if not exists pretrade_meta (built_at timestamp, n_trades integer, n_blocked integer, n_override integer)')
    store.x("""create table if not exists pretrade_restricted (entry_id varchar, kind varchar, ref_id varchar, name varchar, reason varchar,
               added_by varchar, added_at timestamp, status varchar)""")
    store.x("""create table if not exists pretrade_orders (order_id varchar, trade_id varchar, received_at timestamp, checked_at timestamp,
               expires_at timestamp, desk varchar, book varchar, trader varchar, product varchar, product_id varchar, family varchar,
               cpty_id varchar, cpty_name varchar, cpty_type varchar, executing_cpty_id varchar, security_id varchar, issuer varchar,
               direction varchar, ccy varchar, notional double, notional_usd double, price double, price_display varchar,
               instrument varchar, maturity date, outcome varchar, override_by varchar, override_reason varchar, override_at timestamp,
               checks_json varchar)""")
    store.x("""create table if not exists pretrade_actions (action_id integer, order_id varchar, action varchar, author varchar, comment varchar,
               sim_ts timestamp, origin varchar, created_real timestamp)""")


def built(store):
    return _has(store, 'pretrade_meta') and store.q('select count(*) n from pretrade_meta')[0]['n'] > 0


def ready(store):
    """The live feed has finished writing its trades (the modules initialise in name order, and a reset rebuilds the feed)."""
    if not _has(store, 'trades') or not _has(store, 'events'):
        return False
    if int(os.environ.get('HG_LIVE_TRADES', '400')) <= 0:
        return True
    if not _has(store, 'feed_trades'):
        return False
    nf = store.q('select count(*) n from feed_trades')[0]['n']
    nt = store.q("select count(*) n from trades where source = 'live feed'")[0]['n']
    return nf > 0 and nf == nt


def ensure(store):
    if built(store):
        return True
    with live._lock:
        if built(store):
            return True
        if not _has(store, 'pretrade_orders'):
            init(store, False)
        if not ready(store):
            return False
        build(store)
        return True


# ---------------------------------------------------------------- context
def _usd(store):
    r = {x['pair']: x['spot'] for x in store.q('select pair, spot from md_fx where date = (select max(date) from md_fx where date <= ?)', [D])}
    return {'USD': 1.0, 'EUR': r.get('EURUSD', 1.1), 'GBP': r.get('GBPUSD', 1.3), 'CAD': 1 / r.get('USDCAD', 1.37)}, r


def m(x, ccy='USD'):
    if x is None:
        return 'n/a'
    a = abs(x)
    s = f'{a / 1e9:,.2f}bn' if a >= 1e9 else f'{a / 1e6:,.1f}m' if a >= 1e6 else f'{a:,.0f}'
    return f"{ccy} {'-' if x < 0 else ''}{s}"


class Ctx:
    def __init__(self, store):
        from ..middle_office import limits as L
        self.L, self.store = L, store
        self.usd, self.fx = _usd(store)
        self.cps = {r['cpty_id']: r for r in store.q('select * from ref_counterparties')}
        self.secs = {r['security_id']: r for r in store.q('select * from ref_securities')}
        self.sectr = {r['trade_id']: r for r in store.q('select trade_id, mid_price_at_trade from security_trades')}
        self.futpx = {(r['date'], r['contract']): r['settlement_price'] for r in store.q('select date, contract, settlement_price from md_futures_repo')}
        self.dv = {r['trade_id']: r['dv01_usd'] for r in store.q('select trade_id, dv01_usd from risk where date = (select max(date) from risk)')}
        self.dv.update({r['trade_id']: r['v'] for r in store.q('select trade_id, sum(dv01_usd) v from risk_buckets where date = (select max(date) from risk_buckets) group by 1')})
        self.onb = {}
        if _has(store, 'onboarding_cases'):
            for r in store.q('select case_id, cpty_id, status, prospect from onboarding_cases'):
                self.onb[r['cpty_id']] = r
        self.restricted = store.q('select * from pretrade_restricted') if _has(store, 'pretrade_restricted') else []
        self._credit, self._market = {}, {}

    def credit(self, at):
        k = at.strftime('%H:%M')
        if k not in self._credit:
            self._credit[k] = {r['cpty_id']: r for r in self.L.credit(self.store, at)}
        return self._credit[k]

    def market(self, at):
        k = at.strftime('%H:%M')
        if k not in self._market:
            self._market[k] = {r['book']: r for r in self.L.market(self.store, at)}
        return self._market[k]


# ---------------------------------------------------------------- checks
def chk_credit(o, c, at):
    L = c.L
    cp = c.cps.get(o['cpty_id'])
    if o['family'] == 'Futures':
        return '0 (listed future, margined daily)', 'n/a', 'pass', 'no counterparty line used'
    rows = c.credit(at)
    row = rows.get(o['cpty_id'])
    if row is None:
        if not cp:
            return 'no line', 'no line', 'hard', 'no credit line on file for the counterparty'
        lim, ten = L.DEFAULT_CREDIT.get(cp['type'], L.DEFAULT_CREDIT_OTHER)
        row = dict(exposure=0.0, limit=lim, tenor_max=ten, source='default')
    t = dict(o, mtm_usd=None)
    pm, ad, f, note = L.trade_exposure(t, c.usd)
    inc = pm + ad
    post = row['exposure'] + inc
    lim = row['limit'] or 0
    use = post / lim if lim else 9.99
    ten = L.exposure_tenor(t)
    tmax = row.get('tenor_max')
    value = f"{m(post)} after the order ({m(row['exposure'])} + {m(inc)})"
    limit = f"{m(lim)}" + (f", tenor {tmax:g} years" if tmax is not None else '')
    if tmax is not None and ten > float(tmax) + 1e-9:
        return value, limit, 'hard', f"tenor {ten:.1f} years above the line's maximum of {tmax:g} years"
    res = 'pass' if use <= 1.0 else ('soft' if use <= 1.10 else 'hard')
    return value, limit, res, f"usage {use:.0%} ({row.get('source', 'default')}); headroom {m(lim - post)}"


def chk_dv01(o, c, at):
    if o['family'] not in ('Rates', 'Bonds', 'Futures', 'Repo'):
        return 'USD 0 per bp', 'n/a', 'pass', 'no interest rate risk of note'
    row = c.market(at).get(o['book'])
    if not row:
        return 'n/a', 'n/a', 'pass', f"no DV01 limit for {o['book']}"
    dv = o.get('dv01')
    if dv is None:
        dv = c.L._est_dv01(o, c.usd)
    pre, post = row['dv01'], row['dv01'] + (dv or 0.0)
    lim = row['limit'] or 0
    use = abs(post) / lim if lim else 0.0
    value = f"USD {post:,.0f} per bp after the order (book {pre:,.0f}, order {dv or 0:,.0f})"
    limit = f"USD {lim:,.0f} per bp, warning at {row['warn_pct']:.0%}"
    if abs(post) <= abs(pre) + 1e-6:
        return value, limit, 'pass', f"reduces the book's DV01; usage {use:.0%}"
    res = 'pass' if use <= 1.0 else ('soft' if use <= 1.10 else 'hard')
    return value, limit, res, f"usage {use:.0%}" + (' (at warning level)' if res == 'pass' and use >= row['warn_pct'] else '')


def chk_restricted(o, c, at):
    hits = []
    parties = {o['cpty_id']} | ({o['executing_cpty_id']} if o.get('executing_cpty_id') else set())
    for e in c.restricted:
        if e['status'] != 'active' or e['added_at'] > at:
            continue
        if e['kind'] == 'counterparty' and e['ref_id'] in parties:
            hits.append(f"counterparty {e['name']}: {e['reason']}")
        if e['kind'] == 'issuer' and o.get('issuer') and e['name'] == o['issuer']:
            hits.append(f"issuer {e['name']}: {e['reason']}")
    n = sum(1 for e in c.restricted if e['status'] == 'active' and e['added_at'] <= at)
    lim = f"{n} {'entry' if n == 1 else 'entries'} on the list"
    if hits:
        return 'on the list', lim, 'hard', '; '.join(hits)
    return 'not on the list', lim, 'pass', 'counterparty' + (' and issuer' if o.get('issuer') else '') + ' checked'


def chk_permission(o, c, at):
    typ = o.get('cpty_type') or 'unknown'
    ok_types = PERMIT.get(typ)
    allowed = True if typ == 'dealer' else (ok_types is not None and o['product'] in ok_types)
    case = c.onb.get(o['cpty_id'])
    case_txt, case_ok = 'no onboarding data', True
    if case:
        st = case['status']
        if case['prospect'] or st != 'complete':
            try:
                from ..reference_data import onboarding as OB
                d = OB.derive(c.store, at, [case['case_id']])
                st = d[0]['d_status'] if d else st
            except Exception:
                pass
        case_ok = st == 'complete'
        case_txt = f"case {case['case_id']} {st}"
    elif c.onb and o['cpty_id'] not in c.cps:
        case_ok, case_txt = False, 'no onboarding case'
    art = 'an' if typ[:1].lower() in 'aeiou' else 'a'
    value = f"{o['product']} for {art} {typ}"
    limit = 'all products' if typ == 'dealer' else (', '.join(sorted(ok_types)) if ok_types else 'none')
    if not case_ok:
        return value, limit, 'hard', f"onboarding not complete ({case_txt})"
    if not allowed:
        return value, limit, 'hard', f"{o['product']} not permitted for {art} {typ}; {case_txt}"
    return value, limit, 'pass', case_txt


def chk_price(o, c, at):
    dev, tol, unit, mid = o.get('price_dev'), o.get('price_tol'), o.get('price_unit'), o.get('mid')
    if dev is None:
        return 'n/a', 'n/a', 'pass', 'no model mid for the product'
    res = 'pass' if dev <= tol else ('soft' if dev <= tol * HARD_X else 'hard')
    value = f"{dev:,.2f} {unit} from mid" + (f" {mid:,.6g}" if mid is not None else '')
    return value, f"{tol:g} {unit} (block above {tol * HARD_X:g})", res, f"order price {o['price_display']}"


def chk_size(o, c, at):
    soft, hard = SIZE.get(o['product'], (50e6, 200e6))
    if o['product'] == 'Future':
        n = abs(o['notional'] or 0)
        value, limit = f"{n:,.0f} lots", f"{soft:,.0f} lots (block above {hard:,.0f})"
    else:
        n = abs(o['notional_usd'] or 0)
        value, limit = m(n) + (f" ({m(o['notional'], o['ccy'])})" if o['ccy'] != 'USD' else ''), f"{m(soft)} (block above {m(hard)})"
    res = 'pass' if n <= soft else ('soft' if n <= hard else 'hard')
    return value, limit, res, {'pass': 'within the desk threshold', 'soft': 'above the desk threshold: desk head approval needed',
                               'hard': 'above the hard threshold'}[res]


FN = {'credit': chk_credit, 'dv01': chk_dv01, 'restricted': chk_restricted, 'permission': chk_permission, 'price': chk_price, 'size': chk_size}


def run_checks(o, c, at):
    out = []
    for k, label in CHECKS:
        try:
            v, lim, res, note = FN[k](o, c, at)
        except Exception as e:
            v, lim, res, note = 'n/a', 'n/a', 'pass', f'check could not run: {e}'
        out.append(dict(check=k, label=label, value=v, limit=lim, result=res, note=note))
    return out


# ---------------------------------------------------------------- price against the model mid (as ops_validation measures it)
def price_measure(t, c):
    """(deviation, tolerance, unit, mid) for a booked trade, with the order price as captured."""
    pr = t['product']
    d1 = abs(t['day_one_pnl_usd'] or 0.0)
    n_usd = abs(t['notional'] or 0) * c.usd.get(t['ccy'], 1.0)
    yrs = max((t['maturity'] - t['value_date']).days / 365.25, 1 / 365.25) if t['maturity'] and t['value_date'] else 1.0
    if pr in ('FX Spot', 'FX Forward', 'FX Swap'):
        return (d1 / n_usd * 1e4 if n_usd else 0.0), TOL['FX'], 'bp of notional', None
    if pr in ('Interest Rate Swap', 'Cross-Currency Swap'):
        return (d1 / (n_usd * yrs) * 1e4 if n_usd else 0.0), TOL['SWAP'], 'bp running', None
    if pr == 'Repo':
        y = max((t['maturity'] - t['value_date']).days, 1) / 360
        return (d1 / (n_usd * y) * 1e4 if n_usd else 0.0), TOL['REPO'], 'bp a year', None
    if pr == 'Bond':
        s = c.sectr.get(t['trade_id'])
        if not s or s['mid_price_at_trade'] is None:
            return None, None, None, None
        key = (c.secs.get(t['security_id']) or {}).get('curve_spread_key') or 'CORP_USD_A'
        return abs(t['rate'] - s['mid_price_at_trade']), TOL['BOND'].get(key, 0.5), 'points', s['mid_price_at_trade']
    if pr == 'Future':
        sp = c.futpx.get((t['trade_date'], t['contract']))
        if sp is None:
            return None, None, None, None
        return abs(t['rate'] - sp) / sp * 100, TOL['FUT'], '%', sp
    return None, None, None, None


def _captured_rate(t):
    try:
        j = json.loads(t.get('terms_json') or '{}')
    except Exception:
        j = {}
    return j.get('rate', t['rate'])


# ---------------------------------------------------------------- build
TCOLS = ('trade_id, trade_date, trade_time, product, product_id, family, book, desk, cpty_id, cpty_name, executing_cpty_id, direction, ccy, '
         'notional, ccy2, rate, near_rate, price_display, instrument, value_date, maturity, security_id, contract, day_one_pnl_usd, terms_json, channel')


def live_trades(store):
    return store.q(f"select {TCOLS} from trades where trade_date = ? order by trade_time, trade_id", [D])


def _restricted_seed(store, trades):
    """One issuer and one counterparty under review, chosen so no booked trade of the day touches them."""
    rows = []
    traded_sec = {t['security_id'] for t in trades if t['security_id']}
    traded_issuers = {r['issuer'] for r in store.q('select security_id, issuer from ref_securities') if r['security_id'] in traded_sec}
    corp = [r for r in store.q("select * from ref_securities where curve_spread_key like 'CORP%' order by security_id") if r['issuer'] not in traded_issuers]
    if corp:
        s = corp[-1]
        rows.append(dict(entry_id='RL-001', kind='issuer', ref_id=s['security_id'], name=s['issuer'],
                         reason='Hargrove advises the issuer on a financing that is not public; no trading in its securities',
                         added_by='Mira Castellanos (Compliance)', added_at=datetime(2026, 12, 1, 9, 0), status='active'))
    last = {}
    for t in trades:
        for p in (t['cpty_id'], t['executing_cpty_id']):
            if p:
                last[p] = max(last.get(p, '00:00'), str(t['trade_time']))
    cps = store.q("select cpty_id, name, type from ref_counterparties where type not in ('CCP', 'dealer') order by cpty_id")
    if cps:
        c = min(cps, key=lambda r: (last.get(r['cpty_id'], '00:00'), r['cpty_id']))
        hh, mm = map(int, last.get(c['cpty_id'], '07:00').split(':'))
        at = max(datetime(2026, 12, 15, hh, mm) + timedelta(minutes=30), datetime(2026, 12, 15, 7, 20))
        rows.append(dict(entry_id='RL-002', kind='counterparty', ref_id=c['cpty_id'], name=c['name'],
                         reason='Under review after a financial crime alert on its payment pattern; no new business until the review closes',
                         added_by='Tobias Renn (Financial crime)', added_at=at, status='active', _type=c['type']))
    return rows


def build(store):
    trades = live_trades(store)
    P = plan(trades)
    rl = _restricted_seed(store, trades)
    store.x('delete from pretrade_restricted')
    store.x('delete from pretrade_orders')
    store.x("delete from pretrade_actions where origin = 'scheduled'")
    if rl:
        store.xmany('insert into pretrade_restricted values (?, ?, ?, ?, ?, ?, ?, ?)',
                    [[r['entry_id'], r['kind'], r['ref_id'], r['name'], r['reason'], r['added_by'], r['added_at'], r['status']] for r in rl])
    c = Ctx(store)
    issuer = {r['security_id']: r['issuer'] for r in store.q('select security_id, issuer from ref_securities')}
    orders, acts, evs = [], [], []
    for i, t in enumerate(trades, 1):
        p = P[t['trade_id']]
        r = _r('order', t['trade_id'])
        cp = c.cps.get(t['cpty_id']) or {}
        o = dict(t)
        o['rate'] = _captured_rate(t)
        o.update(cpty_type=cp.get('type'), issuer=issuer.get(t['security_id']), notional_usd=abs(t['notional'] or 0) * c.usd.get(t['ccy'], 1.0),
                 dv01=c.dv.get(t['trade_id']))
        o['price_dev'], o['price_tol'], o['price_unit'], o['mid'] = price_measure(o, c)
        ch = run_checks(o, c, p['checked'])
        bad = [x for x in ch if x['result'] != 'pass']
        outcome = 'override' if bad else 'passed'
        ob = oa = orr = None
        if bad:
            ob = DESK_HEAD.get(t['desk'], 'Owen Mercer')
            oa = p['checked'] + (p['executed'] - p['checked']) / 2
            oa = oa.replace(microsecond=0)
            orr = OVERRIDE_REASON.get(bad[0]['check'], 'Approved by the desk head')
        oid = f'PTC-{i:04d}'
        orders.append(dict(order_id=oid, trade_id=t['trade_id'], received_at=p['received'], checked_at=p['checked'], expires_at=None,
                           desk=t['desk'], book=t['book'], trader=r.choice(TRADERS.get(t['desk'], ['Sam Okafor'])), product=t['product'],
                           product_id=t['product_id'], family=t['family'], cpty_id=t['cpty_id'], cpty_name=t['cpty_name'], cpty_type=cp.get('type'),
                           executing_cpty_id=t['executing_cpty_id'], security_id=t['security_id'], issuer=o['issuer'], direction=t['direction'],
                           ccy=t['ccy'], notional=t['notional'], notional_usd=round(o['notional_usd'], 2), price=o['rate'],
                           price_display=t['price_display'], instrument=t['instrument'], maturity=t['maturity'], outcome=outcome,
                           override_by=ob, override_reason=orr, override_at=oa, checks_json=json.dumps(ch)))
        if outcome == 'override':
            what = ', '.join(x['label'].lower() for x in bad)
            evs.append(dict(kind='pretrade', sim_ts=oa, title=f"Pre-trade override {oid}: {t['product']} with {t['cpty_name']}, {what} approved by {ob}",
                            ref_id=oid, detail={'outcome': 'override', 'trade_id': t['trade_id']}))
            if oa.hour < 12:                     # morning overrides are reviewed by risk around midday; later ones stay open
                acts.append([oid, 'review', REVIEWER, 'Override reason checked against the order and the limit; accepted',
                             (oa + timedelta(minutes=110 + r.randint(0, 40))).replace(second=0)])
        else:
            evs.append(dict(kind='pretrade', sim_ts=p['checked'], title=f"Pre-trade checks passed {oid}: {t['product']} with {t['cpty_name']}",
                            ref_id=oid, detail={'outcome': 'passed', 'trade_id': t['trade_id']}))
    # blocked orders: seeded, never booked
    for b in blocked_orders(store, c, trades, rl):
        b['order_id'] = f'PTB-{len([x for x in orders if x["order_id"].startswith("PTB")]) + 1:04d}'
        ch = run_checks(b, c, b['checked_at'])
        hard = [x for x in ch if x['result'] == 'hard']
        if not hard:                              # the data moved under the seed and the order would pass: leave it out
            continue
        orders.append(dict(order_id=b['order_id'], trade_id=None, received_at=b['checked_at'] - timedelta(seconds=20), checked_at=b['checked_at'],
                           expires_at=b['checked_at'] + timedelta(minutes=BLOCK_MINUTES), desk=b['desk'], book=b['book'], trader=b['trader'],
                           product=b['product'], product_id=b['product_id'], family=b['family'], cpty_id=b['cpty_id'], cpty_name=b['cpty_name'],
                           cpty_type=b['cpty_type'], executing_cpty_id=None, security_id=b.get('security_id'), issuer=b.get('issuer'),
                           direction=b['direction'], ccy=b['ccy'], notional=b['notional'], notional_usd=round(b['notional_usd'], 2),
                           price=b['rate'], price_display=b['price_display'], instrument=b['instrument'], maturity=b['maturity'],
                           outcome='blocked', override_by=None, override_reason=None, override_at=None, checks_json=json.dumps(ch)))
        evs.append(dict(kind='pretrade', sim_ts=b['checked_at'], title=f"Order blocked pre-trade {b['order_id']}: {b['product']} with {b['cpty_name']}, "
                        + ', '.join(x['label'].lower() for x in hard), ref_id=b['order_id'], detail={'outcome': 'blocked'}))
        if b.get('reject_after'):
            acts.append([b['order_id'], 'reject', DESK_HEAD.get(b['desk'], 'Nadia Kerr'), b['reject_comment'],
                         b['checked_at'] + timedelta(minutes=b['reject_after'])])
    cols = ['order_id', 'trade_id', 'received_at', 'checked_at', 'expires_at', 'desk', 'book', 'trader', 'product', 'product_id', 'family', 'cpty_id',
            'cpty_name', 'cpty_type', 'executing_cpty_id', 'security_id', 'issuer', 'direction', 'ccy', 'notional', 'notional_usd', 'price',
            'price_display', 'instrument', 'maturity', 'outcome', 'override_by', 'override_reason', 'override_at', 'checks_json']
    orders.sort(key=lambda o: o['checked_at'])
    store.xmany(f"insert into pretrade_orders ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [[o[k] for k in cols] for o in orders])
    a0 = store.q('select coalesce(max(action_id), 0) n from pretrade_actions')[0]['n']
    store.xmany('insert into pretrade_actions values (?, ?, ?, ?, ?, ?, ?, ?)',
                [[a0 + i, a[0], a[1], a[2], a[3], a[4], 'scheduled', datetime.now()] for i, a in enumerate(acts, 1)])
    store.x("delete from events where source = 'pretrade' and seq is null")
    live.emit_many(store, [dict(e, source='pretrade', ref_type='pretrade', trade_id=None) for e in evs])
    store.x('delete from pretrade_meta')
    store.x('insert into pretrade_meta values (?, ?, ?, ?)', [datetime.now(), len(trades), sum(1 for o in orders if o['outcome'] == 'blocked'),
                                                               sum(1 for o in orders if o['outcome'] == 'override')])
    print(f"ops_pretrade: {len(orders)} pre-trade records built", flush=True)


def blocked_orders(store, c, trades, rl):
    """Three to five seeded orders stopped by a hard breach."""
    out = []
    eur = c.fx.get('EURUSD', 1.104)

    def base(at, desk, book, product, product_id, family, cpty_id, name, typ, direction, ccy, notional, rate, disp, instr, mat, vd, **kw):
        r = _r('blocked', at.isoformat())
        o = dict(checked_at=at, desk=desk, book=book, trader=r.choice(TRADERS.get(desk, ['Sam Okafor'])), product=product, product_id=product_id,
                 family=family, cpty_id=cpty_id, cpty_name=name, cpty_type=typ, executing_cpty_id=None, direction=direction, ccy=ccy,
                 notional=notional, notional_usd=abs(notional) * c.usd.get(ccy, 1.0), rate=rate, price_display=disp, instrument=instr,
                 maturity=mat, value_date=vd, day_one_pnl_usd=0.0, mtm_usd=None, dv01=None, price_dev=0.0, price_tol=None, price_unit=None, mid=None)
        o.update(kw)
        return o

    T = lambda h, mi: datetime(2026, 12, 15, h, mi)
    fwd = next((t['rate'] for t in trades if t['product'] == 'FX Forward' and t['ccy'] == 'EUR' and t['ccy2'] == 'USD'), round(eur + 0.003, 5))
    # 1 restricted issuer: a bond of the issuer on the list
    iss = next((r for r in rl if r['kind'] == 'issuer'), None)
    if iss:
        s = c.secs[iss['ref_id']]
        px = store.q('select clean_price from md_bond_prices where security_id = ? and date <= ? order by date desc limit 1', [s['security_id'], D])
        px = round(px[0]['clean_price'], 3) if px else 100.0
        book = 'GOVT-EUR-LDN' if s['ccy'] == 'EUR' else 'GOVT-USD-NY'
        dealer = next((k for k, v in c.cps.items() if v['type'] == 'dealer'), 'C011')
        out.append(base(T(9, 20), 'Government Bonds', book, 'Bond', 'fi-corp-eu' if s['ccy'] == 'EUR' else 'fi-corp-us', 'Bonds', dealer,
                        c.cps[dealer]['name'], 'dealer', 'Buy', s['ccy'], 10e6, px, f'{px:.3f}', s['name'], s['maturity'], D + timedelta(days=2),
                        security_id=s['security_id'], issuer=s['issuer'], price_tol=TOL['BOND'].get(s['curve_spread_key'], 0.5),
                        price_unit='points', mid=px))
    # 2 fat finger: a digit dropped on an EURUSD spot price
    corp = next((k for k, v in sorted(c.cps.items()) if v['type'] == 'corporate'), 'C012')
    bad = round(eur - 0.09, 5)
    out.append(base(T(11, 5), 'FX', 'FX-SPOT-NY', 'FX Spot', 'fx-spot', 'FX', corp, c.cps[corp]['name'], 'corporate', 'Sell EUR', 'EUR', 5e6,
                    bad, f'{bad:.5f}', 'EURUSD spot', D + timedelta(days=2), D + timedelta(days=2),
                    price_dev=abs(bad - eur) / eur * 1e4, price_tol=TOL['FX'], price_unit='bp of notional', mid=eur,
                    reject_after=4, reject_comment='Price entered in error (1.0140 for 1.1040); trader re-entered the order'))
    # 3 prospect whose onboarding is not complete
    pr = store.q("select cpty_id, name, type from onboarding_cases where prospect order by case_id limit 1") if _has(store, 'onboarding_cases') else []
    if pr:
        p = pr[0]
        irs = next((t['rate'] for t in trades if t['product'] == 'Interest Rate Swap' and t['ccy'] == 'USD'), 4.5)
        out.append(base(T(13, 15), 'Rates', 'RATES-USD-NY', 'Interest Rate Swap', 'rates-irs', 'Rates', p['cpty_id'], p['name'], p['type'],
                        'Receive fixed', 'USD', 50e6, irs, f'{irs:.5f}%', 'USD SOFR 5Y', date(2031, 12, 17), date(2026, 12, 17),
                        price_tol=TOL['SWAP'], price_unit='bp running', mid=irs))
    # 4 counterparty under review
    cr = next((r for r in rl if r['kind'] == 'counterparty'), None)
    if cr:
        at = cr['added_at'] + timedelta(minutes=75)
        if at > T(18, 0):
            at = cr['added_at'] + timedelta(minutes=10)
        out.append(base(at.replace(second=0), 'FX', 'FX-FWD-NY', 'FX Forward', 'fx-forward', 'FX', cr['ref_id'], cr['name'], cr.get('_type'),
                        'Buy EUR', 'EUR', 8e6, fwd, f'{fwd:.5f}', 'EURUSD 3M forward', date(2027, 3, 17), date(2027, 3, 17),
                        price_tol=TOL['FX'], price_unit='bp of notional', mid=fwd))
    # 5 size: an extra zero on a forward, late in the day (still open at 19:00)
    am = next((k for k, v in sorted(c.cps.items()) if v['type'] == 'asset manager' and not (cr and k == cr['ref_id'])), 'C006')
    out.append(base(T(18, 40), 'FX', 'FX-FWD-NY', 'FX Forward', 'fx-forward', 'FX', am, c.cps[am]['name'], 'asset manager', 'Buy EUR', 'EUR', 300e6,
                    fwd, f'{fwd:.5f}', 'EURUSD 3M forward', date(2027, 3, 17), date(2027, 3, 17),
                    price_tol=TOL['FX'], price_unit='bp of notional', mid=fwd))
    return out


# ---------------------------------------------------------------- derived state
def records(store, now=None):
    now = now or live.now(store)
    hm = now.strftime('%H:%M')
    rows = store.q(f"select * from pretrade_orders where {live.vis_ts('checked_at')} order by checked_at, order_id", [now])
    acts = {}
    for a in store.q(f"select * from pretrade_actions where {live.vis_ts('sim_ts')} order by sim_ts, action_id", [now]):
        acts.setdefault(a['order_id'], []).append(a)
    tv = {r['trade_id']: r for r in store.q(f"select t.trade_id, t.trade_time from trades t where t.trade_date = ? and {live.vis_trade('t')}", [D, hm])}
    out = []
    for o in rows:
        o = dict(o)
        o['checks'] = json.loads(o.pop('checks_json') or '[]')
        al = acts.get(o['order_id'], [])
        o['actions'] = al
        dec = [a for a in al if a['action'] in ('override', 'reject')]
        rev = [a for a in al if a['action'] == 'review']
        o['booked'] = bool(o['trade_id'] and o['trade_id'] in tv)
        ov_at, ov_by = o['override_at'], o['override_by']
        if o['outcome'] == 'override' and ov_at and ov_at > now:
            ov_at = None                                     # the override comes a few seconds after the check
        o['n_soft'] = sum(1 for x in o['checks'] if x['result'] == 'soft')
        o['n_hard'] = sum(1 for x in o['checks'] if x['result'] == 'hard')
        if o['outcome'] == 'blocked':
            o['outcome_label'] = 'Blocked'
            if dec and dec[-1]['action'] == 'reject':
                o['status'] = 'Rejected'
            elif dec:
                o['status'] = 'Overridden'
                ov_at, ov_by = dec[-1]['sim_ts'], dec[-1]['author']
                o['override_reason'] = dec[-1]['comment']
            elif now >= o['expires_at']:
                o['status'] = 'Expired'
            else:
                o['status'] = 'Blocked, open'
        elif o['outcome'] == 'override':
            o['outcome_label'] = 'Passed with override'
            o['status'] = 'Booked' if o['booked'] else ('Awaiting override' if not ov_at else 'Awaiting booking')
        else:
            o['outcome_label'] = 'Passed'
            o['status'] = 'Booked' if o['booked'] else 'Awaiting booking'
        o['override_at_eff'], o['override_by_eff'] = ov_at, ov_by
        o['overridden'] = bool(ov_at)
        o['reviewed_by'] = rev[-1]['author'] if rev else None
        o['reviewed_at'] = rev[-1]['sim_ts'] if rev else None
        o['review'] = None if not ov_at else ('Reviewed' if rev else 'Awaiting review')
        o['open_blocked'] = o['status'] == 'Blocked, open'
        o['minutes_left'] = round((o['expires_at'] - now).total_seconds() / 60, 1) if o['open_blocked'] else None
        out.append(o)
    return out


def missing(store, now):
    """Trades booked on the live day with no pre-trade record."""
    hm = now.strftime('%H:%M')
    return store.q(f"""select t.trade_id, t.trade_date, t.trade_time, t.product, t.cpty_name, t.desk, t.book, t.ccy, t.notional from trades t
                       where t.trade_date = ? and {live.vis_trade('t')}
                       and t.trade_id not in (select trade_id from pretrade_orders where trade_id is not null) order by t.trade_time""", [D, hm])


def kpis(rows, miss):
    return dict(checks=len(rows), passed=sum(1 for r in rows if r['outcome'] == 'passed'),
                overrides=sum(1 for r in rows if r['overridden']), awaiting_review=sum(1 for r in rows if r['review'] == 'Awaiting review'),
                blocked=sum(1 for r in rows if r['outcome'] == 'blocked'), open_blocked=sum(1 for r in rows if r['open_blocked']),
                missing=len(miss), booked=sum(1 for r in rows if r['booked']))


# ---------------------------------------------------------------- live
def on_tick(store, now):
    if not built(store):
        ensure(store)


def on_rewind(store, at):
    if _has(store, 'pretrade_actions'):
        store.x("delete from pretrade_actions where origin = 'user' and sim_ts > ?", [at])


def exceptions(store, now):
    if not built(store):
        return []
    out = []
    eod = now.replace(hour=18, minute=0, second=0, microsecond=0)
    for r in records(store, now):
        if r['review'] == 'Awaiting review':
            soft = [x for x in r['checks'] if x['result'] != 'pass']
            at = r['override_at_eff']
            out.append(dict(source='pretrade', kind='override awaiting review', ref_type='pretrade', ref_id=r['order_id'], trade_id=r['trade_id'],
                            severity='medium', opened_at=at, due_at=max(eod, at + timedelta(hours=1)), owner='Risk control', screen='pretrade',
                            title=f"Pre-trade override {r['order_id']} by {r['override_by_eff']}: {r['product']} with {r['cpty_name']} awaiting post-trade review",
                            detail='; '.join(f"{x['label']}: {x['value']} against {x['limit']}" for x in soft) + f". Reason: {r['override_reason'] or 'none given'}",
                            amount_usd=r['notional_usd'], ccy=r['ccy']))
        if r['open_blocked']:
            hard = [x for x in r['checks'] if x['result'] == 'hard']
            out.append(dict(source='pretrade', kind='blocked order', ref_type='pretrade', ref_id=r['order_id'], trade_id=None, severity='low',
                            opened_at=r['checked_at'], due_at=r['expires_at'], owner='Front office', screen='pretrade',
                            title=f"Order {r['order_id']} blocked: {r['product']} with {r['cpty_name']} ({', '.join(x['label'].lower() for x in hard)})",
                            detail='; '.join(f"{x['label']}: {x['note']}" for x in hard) + f". Expires at {r['expires_at']:%H:%M}",
                            amount_usd=r['notional_usd'], ccy=r['ccy']))
    for t in missing(store, now):
        b = booked_dt(t)
        out.append(dict(source='pretrade', kind='no pre-trade record', ref_type='trade', ref_id=t['trade_id'], trade_id=t['trade_id'], severity='high',
                        opened_at=b, due_at=b + timedelta(minutes=30), owner='Front office', screen='pretrade',
                        title=f"{t['trade_id']} {t['product']} with {t['cpty_name']} booked without a pre-trade check",
                        detail=f"Booked at {t['trade_time']} in {t['book']}; no pre-trade record found for the trade", amount_usd=None, ccy=t['ccy']))
    return out


# ---------------------------------------------------------------- routes
def _brief(r):
    x = {k: v for k, v in r.items() if k not in ('checks', 'actions')}
    x['check_results'] = {c['check']: c['result'] for c in r['checks']}
    return x


def r_list(app, a):
    s = app.store
    now = live.now(s)
    if not ensure(s):
        return dict(now=now, building=True, kpis=kpis([], []), rows=[], missing=[], checks=[{'check': k, 'label': l} for k, l in CHECKS])
    rows = records(s, now)
    miss = missing(s, now)
    k = kpis(rows, miss)
    f = a.get('outcome') or 'All'
    if f == 'Passed':
        rows = [r for r in rows if r['outcome'] == 'passed']
    elif f == 'Passed with override':
        rows = [r for r in rows if r['outcome'] == 'override']
    elif f == 'Blocked':
        rows = [r for r in rows if r['outcome'] == 'blocked']
    elif f == 'Awaiting review':
        rows = [r for r in rows if r['review'] == 'Awaiting review']
    elif f == 'Open blocked':
        rows = [r for r in rows if r['open_blocked']]
    if a.get('desk'):
        rows = [r for r in rows if r['desk'] == a['desk']]
    if a.get('q'):
        ql = a['q'].lower()
        rows = [r for r in rows if ql in f"{r['order_id']} {r['trade_id'] or ''} {r['cpty_name']} {r['instrument']} {r['book']} {r['product']}".lower()]
    rows.sort(key=lambda r: r['checked_at'], reverse=True)
    return dict(now=now, kpis=k, rows=[_brief(r) for r in rows], missing=miss, checks=[{'check': k_, 'label': l} for k_, l in CHECKS])


def r_order(app, a):
    s = app.store
    now = live.now(s)
    ensure(s)
    r = next((x for x in records(s, now) if x['order_id'] == a.get('id') or (a.get('id') and x['trade_id'] == a.get('id'))), None)
    if not r:
        raise KeyError(f"{a.get('id')} not found or not visible yet")
    r['can_decide'] = r['open_blocked']
    r['can_review'] = r['review'] == 'Awaiting review'
    return r


def r_restricted(app, a):
    s = app.store
    now = live.now(s)
    ensure(s)
    rows = s.q(f"select * from pretrade_restricted where {live.vis_ts('added_at')} order by added_at", [now])
    return dict(now=now, rows=rows)


def _act(app, b, action):
    s = app.store
    ensure(s)
    now = live.now(s)
    oid = b.get('order_id')
    if not oid:
        raise ValueError('order_id is required')
    r = next((x for x in records(s, now) if x['order_id'] == oid), None)
    if not r:
        raise ValueError(f'{oid} is not visible yet')
    author = (b.get('author') or '').strip()
    comment = (b.get('comment') or '').strip()
    if action in ('override', 'reject'):
        if r['outcome'] != 'blocked':
            raise ValueError(f'{oid} was not blocked')
        if not r['open_blocked']:
            raise ValueError(f"{oid} is {r['status'].lower()}: no decision possible")
        if not author:
            raise ValueError('the desk head name is required')
        if action == 'override' and not comment:
            raise ValueError('a reason is required for an override')
    else:
        if r['review'] != 'Awaiting review':
            raise ValueError(f'{oid} has no override awaiting review')
        author = author or 'Risk control analyst'
    aid = s.q('select coalesce(max(action_id), 0) + 1 n from pretrade_actions')[0]['n']
    s.x('insert into pretrade_actions values (?, ?, ?, ?, ?, ?, ?, ?)', [aid, oid, action, author, comment, now, 'user', datetime.now()])
    word = {'override': 'overridden', 'reject': 'rejected', 'review': 'reviewed'}[action]
    live.emit(s, 'pretrade', f"Pre-trade {oid} {word} by {author}" + (f": {comment}" if comment else ''), sim_ts=now, source='pretrade',
              ref_type='pretrade', ref_id=oid, trade_id=r['trade_id'] if r['booked'] else None,
              detail={'action': action, 'author': author, 'comment': comment}, action=True)
    live.release(s)
    return dict(ok=True, action_id=aid, order_id=oid, action=action, author=author, at=now)


ROUTES = {
    'GET /api/pretrade/list': r_list,
    'GET /api/pretrade/order': r_order,
    'GET /api/pretrade/restricted': r_restricted,
    'POST /api/pretrade/override': lambda app, b: _act(app, b, 'override'),
    'POST /api/pretrade/reject': lambda app, b: _act(app, b, 'reject'),
    'POST /api/pretrade/review': lambda app, b: _act(app, b, 'review'),
}
