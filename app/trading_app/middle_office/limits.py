"""Limits (stream C): market risk DV01 by book and credit exposure by counterparty, against limits.

Market risk: DV01 in USD per 1 bp by book over live trades visible at the clock: the sum of the key-rate buckets in
`risk_buckets` (they add up to the parallel DV01, and an amended bucket moves the total), else `risk.dv01_usd`. A trade booked on the live day without a risk row gets an estimate (swaps: notional x annuity,
bonds: face x price x modified duration, at a flat 4.5% rate), flagged as estimated. Usage = |DV01| / limit. Limits come
from `cfg_market_limits` (stream D: book, metric containing 'DV01', limit_value, warn_pct, status) when the table exists and
holds an active row, otherwise from DEFAULT_MARKET below. Warning at warn_pct (default 80%), breach above 100%.

Credit: per counterparty, the sum over live trades of positive mark-to-market (`blotter_values.mtm_usd`, latest date; the
day-one P&L for a live-day trade without a value yet) plus an add-on = USD notional x factor by product and residual tenor:
  interest rate swaps:            up to 1y 0.0%, 1y to 5y 0.5%, over 5y 1.5%
  FX forwards, swaps, unsettled spot and cross-currency swaps: up to 1y 1.0%, 1y to 5y 5.0%, over 5y 7.5%
  repo and reverse repo: no mark-to-market counted (secured), add-on 2.0% of the cash amount
  bonds before settlement: no mark-to-market counted, add-on 1.0% of face; after settlement none (issuer risk is not counterparty)
  listed futures: none (exchange traded, margined daily)
No netting and no collateral are applied (gross, conservative). Limits from `cfg_credit_limits` (stream D: cpty_id, limit_usd,
tenor_max_years, status) when present, otherwise DEFAULT_CREDIT by counterparty type. A trade longer than tenor_max_years is a
tenor breach."""
import re
import math
from datetime import date, datetime, timedelta, time
from .. import live
from ..operations.calendar import as_date

LIVE = live.LIVE_DAY
WARN = 0.80
DEFAULT_MARKET = {'RATES-USD-NY': 110000, 'RATES-EUR-LDN': 100000, 'RATES-GBP-LDN': 100000, 'RATES-CAD-TOR': 125000,
                  'GOVT-USD-NY': 100000, 'GOVT-EUR-LDN': 75000, 'XCCY-NY': 10000, 'REPO-USD-NY': 5000, 'REPO-EUR-LDN': 5000,
                  'FX-FWD-NY': 5000, 'FX-SWAPS-NY': 5000, 'FX-LDN': 5000, 'FX-SPOT-NY': 2000}
DEFAULT_MARKET_OTHER = 25000
DEFAULT_CREDIT = {'dealer': (25e6, 30), 'hedge fund': (15e6, 5), 'fund': (10e6, 10), 'asset manager': (10e6, 10),
                  'pension': (20e6, 30), 'insurer': (20e6, 30), 'corporate': (5e6, 10), 'CCP': (250e6, 50)}
DEFAULT_CREDIT_OTHER = (5e6, 5)
IR_ADDON = [(1, 0.0), (5, 0.005), (99, 0.015)]
FX_ADDON = [(1, 0.01), (5, 0.05), (99, 0.075)]
INACTIVE = ('inactive', 'retired', 'rejected', 'draft', 'pending', 'expired', 'suspended', 'deleted', 'closed', 'proposed')


def _has(store, name):
    return store.q("select count(*) n from information_schema.tables where table_name = ?", [name])[0]['n'] > 0


def _active(st):
    s = (st or 'active').lower()
    return not any(s.startswith(x) for x in INACTIVE)


def _pct(w):
    if w is None:
        return WARN
    w = float(w)
    return w / 100.0 if w > 1.5 else w


def _usd(store):
    r = {x['pair']: x['spot'] for x in store.q('select pair, spot from md_fx where date = (select max(date) from md_fx where date <= ?)', [LIVE])}
    return {'USD': 1.0, 'EUR': r.get('EURUSD', 1.1), 'GBP': r.get('GBPUSD', 1.3), 'CAD': 1 / r.get('USDCAD', 1.37)}


def _trades(store, hh):
    return store.q(f"""select t.*, b.mtm_usd, b.status as vstatus, c.type as cpty_type, c.name as cname
                       from trades t
                       left join (select trade_id, mtm_usd, status from blotter_values v
                                  where date = (select max(date) from blotter_values w where w.trade_id = v.trade_id)) b on b.trade_id = t.trade_id
                       left join ref_counterparties c on c.cpty_id = t.cpty_id
                       where {live.vis_trade('t')}""", [hh])


def _years(d):
    return max(0.0, (as_date(d) - LIVE).days / 365.25) if d else 0.0


def _est_dv01(t, usd):
    """Rough DV01 for a live-day trade with no risk row yet."""
    n = abs(t['notional'] or 0) * usd.get(t['ccy'], 1.0)
    T = _years(t['maturity'])
    if T <= 0:
        return 0.0
    y = 0.045
    ann = (1 - (1 + y) ** -T) / y
    d = (t['direction'] or '').lower()
    if t['product_id'] == 'rates-irs':
        return round(n * ann * 1e-4 * (1 if ('receives fixed' in d or 'receive fixed' in d) else -1), 2)
    if t['family'] == 'Bonds':
        return round(n * (t['rate'] or 100) / 100 * ann / (1 + y) * 1e-4 * (1 if re.search(r'\bbuys?\b', d) else -1), 2)
    return 0.0


# ---------------------------------------------------------------- market
def market_limits(store):
    lim = {}
    if _has(store, 'cfg_market_limits'):
        try:
            for r in store.q('select * from cfg_market_limits'):
                if 'dv01' in str(r.get('metric') or '').lower() and _active(r.get('status')) and r.get('limit_value') is not None:
                    lim[r['book']] = dict(limit=float(r['limit_value']), warn=_pct(r.get('warn_pct')), source='cfg_market_limits',
                                          metric=r.get('metric'), updated_at=r.get('updated_at'))
        except Exception:
            lim = {}
    return lim


def market(store, now):
    hh = now.strftime('%H:%M')
    usd = _usd(store)
    risk = {r['trade_id']: r['dv01_usd'] for r in store.q('select trade_id, dv01_usd from risk where date = (select max(date) from risk)')}
    buckets = {}
    for r in store.q('select trade_id, book, bucket, dv01_usd from risk_buckets where date = (select max(date) from risk_buckets)'):
        buckets.setdefault(r['trade_id'], []).append(r)
    cfg = market_limits(store)
    books = {r['book_id'] for r in store.q('select book_id from ref_books')}

    def agg(hhmm):
        out = {}
        for t in _trades(store, hhmm):
            if t['vstatus'] == 'Matured':
                continue
            b = out.setdefault(t['book'], dict(dv01=0.0, trades=0, estimated=0, buckets={}))
            if t['trade_id'] in buckets:           # key-rate buckets add up to the parallel DV01 (an amended bucket moves the total)
                v = 0.0
                for bk in buckets[t['trade_id']]:
                    v += bk['dv01_usd'] or 0.0
                    b['buckets'][bk['bucket']] = b['buckets'].get(bk['bucket'], 0.0) + (bk['dv01_usd'] or 0.0)
            elif t['trade_id'] in risk:
                v = risk[t['trade_id']] or 0.0
            else:
                v = _est_dv01(t, usd)
                b['estimated'] += 1
            b['dv01'] += v
            b['trades'] += 1
        return out
    cur, sod = agg(hh), agg('07:00')
    rows = []
    for book in sorted(books | set(cur)):
        c = cur.get(book, dict(dv01=0.0, trades=0, estimated=0, buckets={}))
        L = cfg.get(book) or dict(limit=float(DEFAULT_MARKET.get(book, DEFAULT_MARKET_OTHER)), warn=WARN, source='default', metric='DV01', updated_at=None)
        use = abs(c['dv01']) / L['limit'] if L['limit'] else 0.0
        st = 'breach' if use > 1.0 else 'warning' if use >= L['warn'] else 'ok'
        s0 = sod.get(book, dict(dv01=0.0))
        rows.append(dict(key=book, book=book, metric='DV01 (USD per bp)', dv01=round(c['dv01'], 2), dv01_sod=round(s0['dv01'], 2),
                         change=round(c['dv01'] - s0['dv01'], 2), limit=L['limit'], warn_pct=L['warn'], usage=round(use, 4),
                         headroom=round(L['limit'] - abs(c['dv01']), 2), status=st, trades=c['trades'], estimated=c['estimated'],
                         source=L['source'], buckets=[dict(bucket=k, dv01=round(v, 2)) for k, v in
                                                      sorted(c['buckets'].items(), key=lambda kv: ['3M', '1Y', '2Y', '5Y', '10Y', '30Y'].index(kv[0]) if kv[0] in ['3M', '1Y', '2Y', '5Y', '10Y', '30Y'] else 9)]))
    return rows


# ---------------------------------------------------------------- credit
def credit_limits(store):
    lim = {}
    if _has(store, 'cfg_credit_limits'):
        try:
            for r in store.q('select * from cfg_credit_limits'):
                if _active(r.get('status')) and r.get('limit_usd') is not None:
                    lim[r['cpty_id']] = dict(limit=float(r['limit_usd']), tenor=r.get('tenor_max_years'), source='cfg_credit_limits',
                                             approved_by=r.get('approved_by'), updated_at=r.get('updated_at'))
        except Exception:
            lim = {}
    return lim


def _factor(table, yrs):
    for cap, f in table:
        if yrs <= cap:
            return f
    return table[-1][1]


def trade_exposure(t, usd):
    pid, fam = t['product_id'] or '', t['family'] or ''
    yrs = _years(t['maturity'])
    n = abs(t['notional'] or 0) * usd.get(t['ccy'], 1.0)
    mtm = t['mtm_usd'] if t['mtm_usd'] is not None else (t['day_one_pnl_usd'] or 0.0)
    if fam == 'Futures':
        return 0.0, 0.0, 0.0, 'listed future, margined daily'
    if fam == 'Bonds':
        settle = as_date(t['value_date'])
        f = 0.01 if settle and settle >= LIVE else 0.0
        return 0.0, n * f, f, 'before settlement' if f else 'settled'
    if fam == 'Repo':
        return 0.0, n * 0.02, 0.02, 'secured, collateral add-on'
    if pid == 'rates-irs':
        f = _factor(IR_ADDON, yrs)
    else:
        if pid == 'fx-spot' and as_date(t['value_date']) and as_date(t['value_date']) < LIVE:
            return 0.0, 0.0, 0.0, 'settled'
        f = _factor(FX_ADDON, yrs)
    return max(mtm, 0.0), n * f, f, f"{yrs:.1f}y residual"


def exposure_tenor(t):
    """Years over which the counterparty exposure runs: to maturity for derivatives and repo, to settlement for a bond
    not yet settled, none for settled bonds and listed futures."""
    if t['family'] == 'Futures':
        return 0.0
    if t['family'] == 'Bonds':
        return _years(t['value_date']) if as_date(t['value_date']) and as_date(t['value_date']) >= LIVE else 0.0
    return _years(t['maturity'])


def credit(store, now, detail=False):
    hh = now.strftime('%H:%M')
    usd = _usd(store)
    cfg = credit_limits(store)
    cps = {r['cpty_id']: r for r in store.q('select * from ref_counterparties')}

    def agg(hhmm):
        out = {}
        for t in _trades(store, hhmm):
            if t['vstatus'] == 'Matured':
                continue
            pm, ad, f, note = trade_exposure(t, usd)
            c = out.setdefault(t['cpty_id'], dict(pos_mtm=0.0, addon=0.0, trades=[], max_tenor=0.0))
            c['pos_mtm'] += pm
            c['addon'] += ad
            ten = exposure_tenor(t)
            c['max_tenor'] = max(c['max_tenor'], ten)
            c['trades'].append(dict(trade_id=t['trade_id'], product=t['product'], book=t['book'], ccy=t['ccy'], notional=t['notional'],
                                    maturity=t['maturity'], mtm_usd=t['mtm_usd'], pos_mtm=round(pm, 2), addon=round(ad, 2),
                                    factor=f, note=note, tenor=round(ten, 2), exposure=round(pm + ad, 2)))
        return out
    cur, sod = agg(hh), agg('07:00')
    rows = []
    for cid in sorted(set(cps) | set(cur)):
        cp = cps.get(cid, {})
        c = cur.get(cid, dict(pos_mtm=0.0, addon=0.0, trades=[], max_tenor=0.0))
        dl, dt_ = DEFAULT_CREDIT.get(cp.get('type'), DEFAULT_CREDIT_OTHER)
        L = cfg.get(cid) or dict(limit=dl, tenor=dt_, source='default')
        exp = c['pos_mtm'] + c['addon']
        s0 = sod.get(cid, dict(pos_mtm=0.0, addon=0.0))
        use = exp / L['limit'] if L['limit'] else 0.0
        tenor_max = float(L['tenor']) if L.get('tenor') is not None else None
        long_trades = [x['trade_id'] for x in c['trades'] if tenor_max is not None and x['tenor'] > tenor_max]
        st = 'breach' if use > 1.0 else 'warning' if use >= WARN else 'ok'
        row = dict(key=cid, cpty_id=cid, name=cp.get('name') or cid, type=cp.get('type'), csa=cp.get('csa'), pos_mtm=round(c['pos_mtm'], 2),
                   addon=round(c['addon'], 2), exposure=round(exp, 2), exposure_sod=round(s0['pos_mtm'] + s0['addon'], 2),
                   change=round(exp - s0['pos_mtm'] - s0['addon'], 2), limit=L['limit'], usage=round(use, 4), headroom=round(L['limit'] - exp, 2),
                   tenor_max=tenor_max, max_tenor=round(c['max_tenor'], 2), tenor_breach=long_trades, status=st,
                   trades=len(c['trades']), source=L['source'])
        if detail:
            row['trade_rows'] = sorted(c['trades'], key=lambda x: -x['exposure'])
        if c['trades'] or cid in cfg:
            rows.append(row)
    return rows


def exceptions(store, now):
    out = []
    eod = now.replace(hour=18, minute=0, second=0, microsecond=0)
    for r in market(store, now):
        if r['status'] in ('breach', 'warning'):
            out.append(dict(source='limits', kind=f"market_{r['status']}", ref_type='book', ref_id=r['book'], trade_id=None,
                            severity='high' if r['status'] == 'breach' else 'low', opened_at=now,
                            due_at=now + timedelta(hours=1) if r['status'] == 'breach' else eod, owner='Market risk',
                            title=f"DV01 {r['status']} {r['book']}: {r['usage']:.0%} of limit",
                            detail=f"DV01 USD {r['dv01']:,.0f} per bp against a limit of {r['limit']:,.0f} ({r['source']}); warning at {r['warn_pct']:.0%}",
                            amount_usd=r['dv01'], ccy='USD'))
    for r in credit(store, now):
        if r['status'] in ('breach', 'warning'):
            out.append(dict(source='limits', kind=f"credit_{r['status']}", ref_type='counterparty', ref_id=r['cpty_id'], trade_id=None,
                            severity='high' if r['status'] == 'breach' else 'low', opened_at=now,
                            due_at=now + timedelta(hours=1) if r['status'] == 'breach' else eod, owner='Credit risk',
                            title=f"Credit {r['status']} {r['name']}: {r['usage']:.0%} of limit",
                            detail=f"Exposure USD {r['exposure']:,.0f} (positive MTM {r['pos_mtm']:,.0f}, add-on {r['addon']:,.0f}) against {r['limit']:,.0f}",
                            amount_usd=r['exposure'], ccy='USD'))
        if r['tenor_breach']:
            out.append(dict(source='limits', kind='credit_tenor', ref_type='counterparty', ref_id=r['cpty_id'], trade_id=r['tenor_breach'][0],
                            severity='medium', opened_at=now, due_at=eod, owner='Credit risk',
                            title=f"Tenor over limit with {r['name']}: {len(r['tenor_breach'])} trade(s)",
                            detail=f"Maximum tenor {r['tenor_max']:g} years; trades {', '.join(r['tenor_breach'][:5])}",
                            amount_usd=None, ccy=None))
    return out


def r_market(app, a):
    now = live.now(app.store)
    rows = market(app.store, now)
    return dict(now=now, rows=rows, cfg=bool(market_limits(app.store)), warn_default=WARN)


def r_credit(app, a):
    now = live.now(app.store)
    return dict(now=now, rows=credit(app.store, now), cfg=bool(credit_limits(app.store)), addon=dict(ir=IR_ADDON, fx=FX_ADDON))


def r_detail(app, a):
    now = live.now(app.store)
    if a.get('kind') == 'credit':
        r = next((x for x in credit(app.store, now, detail=True) if x['cpty_id'] == a.get('id')), None)
    else:
        r = next((x for x in market(app.store, now) if x['book'] == a.get('id')), None)
        if r:
            hh = now.strftime('%H:%M')
            rk = {x['trade_id']: x['dv01_usd'] for x in app.store.q('select trade_id, dv01_usd from risk where date = (select max(date) from risk)')}
            rk.update({x['trade_id']: x['v'] for x in app.store.q('select trade_id, sum(dv01_usd) v from risk_buckets where date = (select max(date) from risk_buckets) group by 1')})
            usd = _usd(app.store)
            r['trade_rows'] = sorted([dict(trade_id=t['trade_id'], product=t['product'], cpty=t['cpty_name'], maturity=t['maturity'],
                                           dv01=rk.get(t['trade_id'], _est_dv01(t, usd)), estimated=t['trade_id'] not in rk,
                                           booked_today=as_date(t['trade_date']) == LIVE)
                                      for t in _trades(app.store, hh) if t['book'] == r['book'] and t['vstatus'] != 'Matured'],
                                     key=lambda x: -abs(x['dv01'] or 0))
    if not r:
        raise KeyError(a.get('id'))
    return r


ROUTES = {'GET /api/limits/market': r_market, 'GET /api/limits/credit': r_credit, 'GET /api/limits/detail': r_detail}
