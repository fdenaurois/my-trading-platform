"""Product control (stream C): P&L explain, day-one P&L review and independent price verification (IPV).

P&L explain, by book and day: actual = `flash.total`; explained = the trade-level attribution in `pnl_daily` (new business,
carry, rates and prices, FX translation) summed by book. Unexplained = actual - explained; the flash's own components are
also checked against its total. Threshold: USD 1,000 per book and day (EXPLAIN_THRESHOLD). On the live day, new business
counts from the trade's booking time, so the flash moves as trades are booked.

Day-one P&L: trades booked on the live day (visible at the clock), `trades.day_one_pnl_usd` against a threshold by product
(DAYONE_THRESHOLD). Above it, product control signs off; a sign-off is void when the day-one P&L changes afterwards.

IPV: a second price source in pc_ipv_prices, generated deterministically near `md_bond_prices` (clean price),
`md_futures_repo` (settlement price or GC rate) and `md_fx` (spot): most within a third of the tolerance, three instruments a
day outside it. Tolerance by instrument (IPV_TOL). A breach is an exception for the observation date until accepted."""
import re
import hashlib
from datetime import date, datetime, timedelta, time
from .. import live
from ..operations.calendar import as_date, as_dt

LIVE = live.LIVE_DAY
OWNER = 'Product control'
EXPLAIN_THRESHOLD = 1000.0
DAYONE_THRESHOLD = {'rates-irs': 25000, 'rates-xccy': 25000, 'fx-forward': 10000, 'fx-swap': 10000, 'fx-spot': 10000,
                    'fi-ust': 50000, 'fi-govt-eu': 50000, 'fi-corp-us': 50000, 'fi-corp-eu': 50000, 'mm-repo': 5000,
                    'fut-bond-us': 1000, 'fut-bond-eu': 1000, 'fut-stir-us': 1000, 'fut-stir-eu': 1000}
DAYONE_DEFAULT = 10000
# tolerance in price points (bonds, futures), rate points (GC repo) or spot units (FX)
IPV_TOL = {'UST': 0.05, 'Govt EUR': 0.08, 'Corporate': 0.25, 'Bond future': 0.04, 'STIR future': 0.01, 'GC repo rate': 0.05,
           'FX spot': 0.0005}
BREACHES_PER_DAY = 3


def _h(s):
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16) / float(16 ** 12)


def _bond_class(sid, name):
    if sid.startswith('US9999T'):
        return 'UST'
    if any(x in (name or '') for x in ('Bundes', 'OAT', 'Treasury')):
        return 'Govt EUR'
    return 'Corporate'


# ---------------------------------------------------------------- tables
def init(store, reset):
    if reset:
        for t in ('pc_ipv_prices', 'pc_signoff'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists pc_ipv_prices (date date, instrument varchar, name varchar, class varchar, ccy varchar,
               base_price double, source_price double, tolerance double, source varchar)""")
    store.x("""create table if not exists pc_signoff (kind varchar, ref varchar, status varchar, signed_by varchar, signed_at timestamp,
               comment varchar, value_at_signoff double)""")
    if not store.q('select count(*) n from pc_ipv_prices')[0]['n']:
        _gen_ipv(store)


def _gen_ipv(store):
    rows = []
    for r in store.q('select date, security_id, name, clean_price from md_bond_prices'):
        sec = store.q('select ccy from ref_securities where security_id = ?', [r['security_id']])
        rows.append([r['date'], r['security_id'], r['name'], _bond_class(r['security_id'], r['name']), sec[0]['ccy'] if sec else None, r['clean_price']])
    fut = {x['contract']: x for x in store.q('select contract, name, ccy, kind from ref_futures')}
    for r in store.q('select date, contract, settlement_price from md_futures_repo'):
        f = fut.get(r['contract'])
        if f:
            cls, name, ccy = ('Bond future' if f['kind'] == 'BOND' else 'STIR future'), f['name'], f['ccy']
        else:
            cls, name, ccy = 'GC repo rate', r['contract'], ('EUR' if 'EUR' in r['contract'] else 'USD')
        rows.append([r['date'], r['contract'], name, cls, ccy, r['settlement_price']])
    for r in store.q('select date, pair, spot from md_fx'):
        rows.append([r['date'], r['pair'], r['pair'][:3] + '-' + r['pair'][3:] + ' spot', 'FX spot', r['pair'][3:], r['spot']])
    out = []
    bydate = {}
    for d, inst, name, cls, ccy, px in rows:
        bydate.setdefault(d, []).append((inst, name, cls, ccy, px))
    for d, lst in bydate.items():
        ranked = sorted(lst, key=lambda x: _h(f'breach|{d}|{x[0]}'))
        breach = {x[0] for x in ranked[:BREACHES_PER_DAY]}
        for inst, name, cls, ccy, px in lst:
            tol = IPV_TOL[cls]
            u = _h(f'ipv|{d}|{inst}')
            if inst in breach:
                diff = (1.3 + 1.2 * u) * tol * (1 if _h(f'sign|{d}|{inst}') > 0.5 else -1)
            else:
                diff = (u - 0.5) * 0.66 * tol
            dp = 6 if cls == 'FX spot' else 4
            out.append([d, inst, name, cls, ccy, px, round(px + diff, dp), tol, 'Independent consensus close'])
    store.xmany('insert into pc_ipv_prices values (?, ?, ?, ?, ?, ?, ?, ?, ?)', out)


def _signoffs(store, kind):
    return {r['ref']: r for r in store.q('select * from pc_signoff where kind = ?', [kind])}


# ---------------------------------------------------------------- P&L explain
def explain(store, now, day=None):
    hh = now.strftime('%H:%M')
    dates = [as_date(r['date']) for r in store.q('select distinct date from flash order by date')]
    flash = store.q('select * from flash' + (' where date = ?' if day else '') + ' order by date, book', [day] if day else [])
    # explained: trade-level attribution; on the live day only trades booked by now
    expl = {}
    for r in store.q(f"""select p.book, p.date, sum(p.new_business) nb, sum(p.carry) carry, sum(p.rates_prices) rp, sum(p.fx_translation) fx,
                         sum(p.new_business + p.carry + p.rates_prices + p.fx_translation) comp, count(*) n
                         from pnl_daily p join trades t on t.trade_id = p.trade_id where {live.vis_trade('t')} group by 1, 2""", [hh]):
        expl[(r['book'], as_date(r['date']))] = r
    hidden = {}       # trades booked later on the live day: their P&L is taken out of the flash until they are booked
    for r in store.q(f"""select p.book, p.date, sum(p.new_business) nb, sum(p.carry) carry, sum(p.rates_prices) rp, sum(p.fx_translation) fx
                         from pnl_daily p join trades t on t.trade_id = p.trade_id where not {live.vis_trade('t')} group by 1, 2""", [hh]):
        hidden[(r['book'], as_date(r['date']))] = dict(nb=r['nb'] or 0.0, carry=r['carry'] or 0.0, rp=r['rp'] or 0.0, fx=r['fx'] or 0.0)
    so = _signoffs(store, 'explain')
    out = []
    for f in flash:
        k = (f['book'], as_date(f['date']))
        e = expl.get(k, {})
        hid = hidden.get(k, dict(nb=0.0, carry=0.0, rp=0.0, fx=0.0))
        actual = (f['total'] or 0.0) - sum(hid.values())
        nb = (f['new_business'] or 0.0) - hid['nb']
        carry, rp, fxt = (f['carry'] or 0.0) - hid['carry'], (f['rates_prices'] or 0.0) - hid['rp'], (f['fx_translation'] or 0.0) - hid['fx']
        fcomp = nb + carry + rp + fxt
        explained = e.get('comp') or 0.0
        unexpl = round(actual - explained, 2)
        resid = round(actual - fcomp, 2)
        worst = unexpl if abs(unexpl) >= abs(resid) else resid
        ref = f"{f['book']}|{k[1]}"
        s = so.get(ref)
        signed = bool(s and abs((s['value_at_signoff'] or 0) - worst) < 0.5)
        status = 'explained' if abs(worst) <= EXPLAIN_THRESHOLD else ('signed off' if signed else 'unexplained')
        out.append(dict(key=ref, book=f['book'], date=k[1], actual=round(actual, 2), new_business=round(nb, 2), carry=round(carry, 2),
                        rates_prices=round(rp, 2), fx_translation=round(fxt, 2), explained=round(explained, 2),
                        unexplained=unexpl, flash_residual=resid, worst=round(worst, 2), mtd=f['mtd'], status=status,
                        trades=e.get('n') or 0, live_day=k[1] == LIVE, signed_by=s['signed_by'] if signed else None,
                        expl_nb=e.get('nb'), expl_carry=e.get('carry'), expl_rp=e.get('rp'), expl_fx=e.get('fx')))
    return out, dates


def explain_trades(store, now, book, day):
    hh = now.strftime('%H:%M')
    return store.q(f"""select p.*, t.product, t.cpty_name from pnl_daily p join trades t on t.trade_id = p.trade_id
                       where p.book = ? and p.date = ? and {live.vis_trade('t')} order by abs(p.total) desc""", [book, day, hh])


# ---------------------------------------------------------------- day one
def dayone(store, now):
    hh = now.strftime('%H:%M')
    so = _signoffs(store, 'dayone')
    out = []
    for t in store.q(f"""select trade_id, trade_time, product_id, product, book, cpty_name, direction, ccy, notional, instrument,
                         day_one_pnl_usd from trades t where t.trade_date = ? and {live.vis_trade('t')} order by trade_time""", [LIVE, hh]):
        thr = DAYONE_THRESHOLD.get(t['product_id'], DAYONE_DEFAULT)
        p = t['day_one_pnl_usd'] or 0.0
        s = so.get(t['trade_id'])
        valid = bool(s and abs((s['value_at_signoff'] or 0) - p) < 0.5)
        need = abs(p) > thr
        status = ('signed off' if valid else 'review required') if need else ('signed off' if valid else 'within threshold')
        if s and not valid:
            status = 'changed after sign-off' if need else 'within threshold'
        out.append(dict(t, threshold=thr, over=need, status=status, signed_by=s['signed_by'] if s else None,
                        signed_at=s['signed_at'] if s else None, comment=s['comment'] if s else None,
                        value_at_signoff=s['value_at_signoff'] if s else None, ratio=round(abs(p) / thr, 2) if thr else None))
    return out


# ---------------------------------------------------------------- IPV
def positions(store, now):
    """Positions per instrument for valuation impact: bond face by security (signed), futures contracts by contract."""
    hh = now.strftime('%H:%M')
    pos = {}
    for t in store.q(f"""select t.security_id, t.contract, t.direction, t.notional, t.family, t.ccy from trades t
                         join (select trade_id, status from blotter_values where date = (select max(date) from blotter_values)) b on b.trade_id = t.trade_id
                         where b.status = 'Live' and {live.vis_trade('t')}""", [hh]):
        if t['security_id']:
            sgn = -1 if re.search(r'\bsells?\b', (t['direction'] or '').lower()) else 1
            pos[t['security_id']] = pos.get(t['security_id'], 0) + sgn * abs(t['notional'] or 0)
        elif t['contract']:
            pos[t['contract']] = pos.get(t['contract'], 0) + (t['notional'] or 0)
    return pos


def ipv(store, now, day=None):
    day = day or LIVE
    fx = {r['pair']: r['spot'] for r in store.q('select pair, spot from md_fx where date = ?', [day])}
    usd = {'USD': 1.0, 'EUR': fx.get('EURUSD', 1.1), 'GBP': fx.get('GBPUSD', 1.3), 'CAD': 1 / fx.get('USDCAD', 1.37)}
    pv = {r['contract']: r['point_value'] for r in store.q('select contract, point_value from ref_futures')}
    pos = positions(store, now)
    so = _signoffs(store, 'ipv')
    out = []
    for r in store.q('select * from pc_ipv_prices where date = ? order by class, instrument', [day]):
        diff = round(r['source_price'] - r['base_price'], 6)
        tol = r['tolerance']
        p = pos.get(r['instrument'])
        impact = None
        if p and r['class'] in ('UST', 'Govt EUR', 'Corporate'):
            impact = round(diff / 100.0 * p * usd.get(r['ccy'], 1.0), 2)
        elif p and r['class'] in ('Bond future', 'STIR future'):
            impact = round(diff * p * (pv.get(r['instrument']) or 0) * usd.get(r['ccy'], 1.0), 2)   # point value per 1.00 of price
        ref = f"{as_date(r['date'])}|{r['instrument']}"
        s = so.get(ref)
        breach = abs(diff) > tol + 1e-12
        status = ('accepted' if s else 'breach') if breach else 'within tolerance'
        out.append(dict(key=ref, date=r['date'], instrument=r['instrument'], name=r['name'], cls=r['class'], ccy=r['ccy'],
                        base_price=r['base_price'], source_price=r['source_price'], diff=diff, tolerance=tol,
                        ratio=round(abs(diff) / tol, 2) if tol else None, position=p, impact_usd=impact, status=status, held=bool(p),
                        accepted_by=s['signed_by'] if s else None, comment=s['comment'] if s else None, source=r['source']))
    return out


# ---------------------------------------------------------------- exceptions
def exceptions(store, now):
    out = []
    eod = now.replace(hour=18, minute=0, second=0, microsecond=0)
    ex, _ = explain(store, now)
    for r in ex:
        if r['status'] == 'unexplained':
            out.append(dict(source='pc', kind='pnl_unexplained', ref_type='book', ref_id=r['key'], trade_id=None,
                            severity='high' if abs(r['worst']) > 10 * EXPLAIN_THRESHOLD else 'medium', opened_at=now, due_at=eod,
                            owner=OWNER, title=f"Unexplained P&L {r['book']} {r['date']:%d %b}: USD {r['worst']:,.2f}",
                            detail=f"Flash {r['actual']:,.2f}, explained by trades {r['explained']:,.2f}, flash components residual {r['flash_residual']:,.2f}; "
                                   f"threshold USD {EXPLAIN_THRESHOLD:,.0f}", amount_usd=r['worst'], ccy='USD'))
    for r in dayone(store, now):
        if r['status'] in ('review required', 'changed after sign-off'):
            hh, mm = map(int, r['trade_time'].split(':'))
            bt = datetime.combine(LIVE, time(hh, mm))
            out.append(dict(source='pc', kind='dayone_review', ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'],
                            severity='medium', opened_at=bt, due_at=min(bt + timedelta(hours=4), eod) if bt < eod else bt + timedelta(hours=1),
                            owner=OWNER, title=f"Day-one P&L review {r['trade_id']}: USD {r['day_one_pnl_usd']:,.2f}",
                            detail=f"{r['product']} with {r['cpty_name']}; threshold USD {r['threshold']:,.0f}" +
                                   ('; changed after sign-off' if r['status'] == 'changed after sign-off' else ''),
                            amount_usd=r['day_one_pnl_usd'], ccy='USD'))
    for r in ipv(store, now, LIVE):
        if r['status'] == 'breach':
            out.append(dict(source='pc', kind='ipv_breach', ref_type='instrument', ref_id=r['key'], trade_id=None,
                            severity='medium' if r['held'] else 'low', opened_at=datetime.combine(LIVE, time(7, 0)), due_at=eod,
                            owner=OWNER, title=f"IPV breach {r['name']}: {r['diff']:+.4f} vs tolerance {r['tolerance']}",
                            detail=f"Official {r['base_price']}, independent {r['source_price']}" +
                                   (f"; position {r['position']:,.0f}, valuation impact USD {r['impact_usd']:,.2f}" if r['impact_usd'] is not None else '; no position'),
                            amount_usd=r['impact_usd'], ccy=r['ccy']))
    return out


# ---------------------------------------------------------------- routes
def r_explain(app, a):
    now = live.now(app.store)
    day = as_date(a['date']) if a.get('date') else None
    rows, dates = explain(app.store, now, day)
    allrows = rows if not day else explain(app.store, now)[0]
    bydate = {}
    for r in allrows:
        d = bydate.setdefault(str(r['date']), dict(date=r['date'], actual=0.0, explained=0.0, unexplained=0.0, breaks=0, books=0))
        d['actual'] += r['actual']; d['explained'] += r['explained']; d['unexplained'] += r['worst']; d['books'] += 1
        d['breaks'] += r['status'] == 'unexplained'
    if a.get('book'):
        rows = [r for r in rows if r['book'] == a['book']]
    return dict(now=now, rows=rows, dates=[str(d) for d in dates], by_date=list(bydate.values()), threshold=EXPLAIN_THRESHOLD,
                books=sorted({r['book'] for r in allrows}))


def r_explain_trades(app, a):
    return explain_trades(app.store, live.now(app.store), a['book'], as_date(a['date']))


def r_dayone(app, a):
    now = live.now(app.store)
    return dict(now=now, rows=dayone(app.store, now), thresholds=DAYONE_THRESHOLD, default=DAYONE_DEFAULT)


def r_ipv(app, a):
    now = live.now(app.store)
    day = as_date(a['date']) if a.get('date') else LIVE
    dates = [str(as_date(r['date'])) for r in app.store.q('select distinct date from pc_ipv_prices order by date')]
    return dict(now=now, date=day, dates=dates, rows=ipv(app.store, now, day), tolerances=IPV_TOL)


def r_signoff(app, b):
    kind, ref = b.get('kind'), b.get('ref')
    if kind not in ('dayone', 'ipv', 'explain') or not ref:
        raise ValueError('kind (dayone, ipv, explain) and ref are required')
    now = live.now(app.store)
    val = None
    if kind == 'dayone':
        r = app.store.q('select day_one_pnl_usd v from trades where trade_id = ?', [ref])
        if not r:
            raise KeyError(ref)
        val = r[0]['v']
    elif kind == 'explain':
        val = next((x['worst'] for x in explain(app.store, now)[0] if x['key'] == ref), None)
    app.store.x('delete from pc_signoff where kind = ? and ref = ?', [kind, ref])
    if not b.get('revoke'):
        if not (b.get('comment') or '').strip() and kind != 'dayone':
            raise ValueError('a comment is required')
        app.store.x('insert into pc_signoff values (?, ?, ?, ?, ?, ?, ?)', [kind, ref, 'signed off', b.get('by') or 'Product control',
                                                                             now, b.get('comment') or '', val])
        live.emit(app.store, 'signoff', f"Product control sign-off: {kind} {ref}", source='pc', ref_type=kind, ref_id=ref,
                  trade_id=ref if kind == 'dayone' else None, detail={'by': b.get('by'), 'comment': b.get('comment')})
    return dict(kind=kind, ref=ref, signed=not b.get('revoke'), at=now)


_state = {'last': None}


def on_tick(store, now):
    last = _state['last']
    if last and now < last - timedelta(minutes=1):
        store.x('delete from pc_signoff where signed_at > ?', [now])
    _state['last'] = now


ROUTES = {'GET /api/pc/explain': r_explain, 'GET /api/pc/explain_trades': r_explain_trades, 'GET /api/pc/dayone': r_dayone,
          'GET /api/pc/ipv': r_ipv, 'POST /api/pc/signoff': r_signoff}
