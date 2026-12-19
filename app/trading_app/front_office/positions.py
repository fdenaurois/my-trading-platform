"""Positions (stream F, front office and risk, screen `positions`).

Positions of the trades visible at the clock (live.vis_trade: a trade booked on the live day counts once the clock passes its
booking time), by book and instrument, read every time from the working tables (no table of its own):
  bonds     face by security (buy +, sell -), clean price and market value at the latest close (valuations.price)
  futures   contracts by contract (buy +, sell -), settlement price (valuations.price), DV01
  swaps     interest rate swaps by instrument (receive fixed +), cross-currency swaps (receive the USD leg +): notional, MTM
  FX        net open position by currency: the sum of valuations_by_ccy.value_ccy of the FX trades (cash settled and not yet
            swept included), its USD value, and the currency's share of the MTM (mtm_ccy x usd_per_ccy, so the currencies of a
            book add up to its FX MTM). The day P&L of an FX trade sits on its non-USD currency (the base currency for a cross)
  repo      cash lent (reverse repo +) or borrowed (repo -) by collateral, matured repos left out
MTM and day P&L in USD from blotter_values (latest close of each trade, 15 Dec), DV01 from risk_buckets (sum of the key-rate
buckets), else risk.dv01_usd, else the ops_limits estimate. Trades whose value status is Matured are left out, except FX
(their cash stays an open currency position until the month-end sweep).

Routes: GET /api/positions/list?group=book|desk|ccy&cls=&q=, GET /api/positions/detail?key=&group=
No exceptions: positions are information, the limits are on the risk matrix and limits screens."""
from datetime import date
from .. import live

LIVE = live.LIVE_DAY
CLASSES = ['Bonds', 'Futures', 'Swaps', 'FX', 'Repo']
UNIT = {'Bonds': 'face', 'Futures': 'contracts', 'Swaps': 'notional', 'FX': 'net amount', 'Repo': 'cash'}


def cls_of(t):
    f = t['family'] or ''
    if f == 'Bonds':
        return 'Bonds'
    if f == 'Futures':
        return 'Futures'
    if f == 'FX':
        return 'FX'
    if f == 'Repo':
        return 'Repo'
    return 'Swaps'


def sign_of(t, st):
    d = (t['direction'] or '').lower()
    c = cls_of(t)
    if c in ('Bonds', 'Futures'):
        return 1 if (st and (st['side'] or '').lower() == 'buy') or (not st and d.startswith('buy')) else -1
    if c == 'Repo':
        return 1 if 'lend' in d else -1
    if t['product'] == 'Cross-Currency Swap':
        return 1 if d.startswith('receive') else -1
    return 1 if d.startswith('receive') else -1


def usd_rates(store):
    r = {'USD': 1.0}
    d = store.q('select max(date) d from md_fx where date <= ?', [LIVE])[0]['d']
    for x in store.q('select pair, spot from md_fx where date = ?', [d]):
        p = x['pair']
        if p.endswith('USD'):
            r[p[:3]] = x['spot']
        elif p.startswith('USD') and x['spot']:
            r[p[3:]] = 1 / x['spot']
    return r


def trades(store, now):
    """Visible trades with their latest value row, security trade, price and DV01."""
    hh = now.strftime('%H:%M')
    rows = store.q(f"""select t.trade_id, t.product, t.product_id, t.family, t.book, t.desk, t.ccy, t.ccy2, t.notional, t.notional2, t.rate, t.direction,
                              t.instrument, t.cpty_name, t.trade_date, t.trade_time, t.maturity, t.collateral, t.security_id, t.contract, t.price_display,
                              b.date as vdate, b.mtm_usd, b.dtd, b.value_usd, b.status as vstatus, v.price as vprice
                       from trades t
                       left join blotter_values b on b.trade_id = t.trade_id
                            and b.date = (select max(date) from blotter_values w where w.trade_id = t.trade_id and w.date <= ?)
                       left join valuations v on v.trade_id = t.trade_id and v.date = b.date
                       where {live.vis_trade('t')} order by t.trade_date, t.trade_time, t.trade_id""", [LIVE, hh])
    st = {r['trade_id']: r for r in store.q('select * from security_trades')}
    dv = {r['trade_id']: r['dv01_usd'] for r in store.q('select trade_id, dv01_usd from risk where date = (select max(date) from risk)')}
    dv.update({r['trade_id']: r['v'] for r in store.q('select trade_id, sum(dv01_usd) v from risk_buckets where date = (select max(date) from risk_buckets) group by 1')})
    from ..middle_office.limits import _est_dv01, _usd
    usd = None
    for r in rows:
        r['st'] = st.get(r['trade_id'])
        r['cls'] = cls_of(r)
        if r['trade_id'] in dv:
            r['dv01'], r['dv01_est'] = dv[r['trade_id']] or 0.0, False
        else:
            usd = usd or _usd(store)
            r['dv01'], r['dv01_est'] = _est_dv01(r, usd), True
        r['booked_today'] = r['trade_date'] == LIVE
    return rows


def _bycc(store, ids):
    if not ids:
        return {}
    ph = ','.join('?' * len(ids))
    out = {}
    for r in store.q(f"""select v.trade_id, v.ccy, v.mtm_ccy, v.value_ccy, v.usd_per_ccy, v.value_usd from valuations_by_ccy v
                         where v.trade_id in ({ph}) and v.date = (select max(date) from valuations_by_ccy w where w.trade_id = v.trade_id and w.date <= ?)""",
                     list(ids) + [LIVE]):
        out.setdefault(r['trade_id'], []).append(r)
    return out


def _gkey(group, t, ccy):
    return {'desk': t['desk'], 'ccy': ccy}.get(group, t['book'])


def build(store, now, group='book'):
    """Positions: list of dicts with key, group, cls, instrument, ccy, qty, unit, price, mv_ccy, mv_usd, dv01, mtm_usd, dtd_usd and trades."""
    ts = trades(store, now)
    usd = usd_rates(store)
    fx = [t for t in ts if t['cls'] == 'FX']
    bycc = _bycc(store, [t['trade_id'] for t in fx])
    sec = {r['security_id']: r['name'] for r in store.q('select security_id, name from ref_securities')}
    fut = {r['contract']: r['name'] for r in store.q('select contract, name from ref_futures')}
    pos = {}

    def slot(g, c, inst, ccy, book):
        k = f'{g}|{c}|{inst}|{ccy}'
        p = pos.get(k)
        if p is None:
            p = pos[k] = dict(key=k, group=g, cls=c, instrument=inst, ccy=ccy, unit=UNIT[c], qty=0.0, mv_ccy=None, mv_usd=None, dv01=0.0, mtm_usd=0.0,
                              dtd_usd=0.0, price=None, price_label='', rate_w=0.0, books=set(), trades=[], estimated=0)
        p['books'].add(book)
        return p

    for t in ts:
        c = t['cls']
        if c == 'FX':
            legs = bycc.get(t['trade_id'], [])
            pair = (t['instrument'] or '').replace('-', '')
            nonusd = pair[:3] if pair[:3] != 'USD' else pair[3:6]
            for l in legs:
                if abs(l['value_ccy'] or 0) < 0.005 and abs(l['mtm_ccy'] or 0) < 0.005 and l['ccy'] != nonusd:
                    continue
                p = slot(_gkey(group, t, l['ccy']), 'FX', f"{l['ccy']} position", l['ccy'], t['book'])
                amt = l['value_ccy'] or 0.0
                mtm = round((l['mtm_ccy'] or 0.0) * (l['usd_per_ccy'] or usd.get(l['ccy'], 1.0)), 2)
                dtd = (t['dtd'] or 0.0) if l['ccy'] == nonusd else 0.0
                p['qty'] += amt
                p['mv_ccy'] = (p['mv_ccy'] or 0.0) + amt
                p['mv_usd'] = (p['mv_usd'] or 0.0) + (l['value_usd'] or 0.0)
                p['mtm_usd'] += mtm
                p['dtd_usd'] += dtd
                p['trades'].append(dict(_trow(t), qty=round(amt, 2), mtm_usd=mtm, dtd_usd=round(dtd, 2), leg_ccy=l['ccy']))
            continue
        if t['vstatus'] == 'Matured':
            continue
        st = t['st']
        sg = sign_of(t, st)
        if c == 'Bonds':
            inst = sec.get(t['security_id'], t['security_id'])
            qty = sg * (st['quantity'] if st else abs(t['notional'] or 0))
        elif c == 'Futures':
            inst = fut.get(t['contract'], t['contract'])
            qty = sg * (st['quantity'] if st else abs(t['notional'] or 0))
        elif c == 'Repo':
            inst = f"Repo, collateral {sec.get(t['collateral'], t['collateral'] or 'general')}"
            qty = sg * abs(t['notional'] or 0)
        else:
            inst = f"{t['product']}: {t['instrument']}"
            qty = sg * abs(t['notional'] or 0)
        ccy = t['ccy']
        p = slot(_gkey(group, t, ccy), c, inst, ccy, t['book'])
        p['qty'] += qty
        p['dv01'] += t['dv01'] or 0.0
        p['estimated'] += 1 if t['dv01_est'] else 0
        p['mtm_usd'] += t['mtm_usd'] or 0.0
        p['dtd_usd'] += t['dtd'] or 0.0
        if c in ('Bonds', 'Futures'):
            if t['vprice'] is not None:
                p['price'] = t['vprice']
            p['price_label'] = 'clean price' if c == 'Bonds' else 'settlement price'
        elif c in ('Swaps', 'Repo') and t['rate'] is not None:
            p['rate_w'] += abs(qty) * t['rate']
        p['trades'].append(dict(_trow(t), qty=round(qty, 2), mtm_usd=t['mtm_usd'], dtd_usd=t['dtd'], dv01=t['dv01'], dv01_est=t['dv01_est']))
    out = []
    for p in pos.values():
        if p['cls'] == 'Bonds' and p['price'] is not None:
            p['mv_ccy'] = round(p['qty'] * p['price'] / 100, 2)
            p['mv_usd'] = round(p['mv_ccy'] * usd.get(p['ccy'], 1.0), 2)
        if p['cls'] in ('Swaps', 'Repo'):
            gross = sum(abs(x['qty']) for x in p['trades'])
            if gross and p['rate_w']:
                p['price'] = round(p['rate_w'] / gross, 5)
                p['price_label'] = 'average spread %' if p['instrument'].startswith('Cross') else 'average rate %'
        if p['cls'] == 'FX' and abs(p['qty']) < 0.5 and abs(p['mtm_usd']) < 0.5 and abs(p['dtd_usd']) < 0.5:
            continue
        p['books'] = sorted(p['books'])
        p['n'] = len({x['trade_id'] for x in p['trades']})
        for k in ('qty', 'dv01', 'mtm_usd', 'dtd_usd'):
            p[k] = round(p[k], 2)
        if p['mv_usd'] is not None:
            p['mv_usd'] = round(p['mv_usd'], 2)
        if p['mv_ccy'] is not None:
            p['mv_ccy'] = round(p['mv_ccy'], 2)
        del p['rate_w']
        out.append(p)
    order = {c: i for i, c in enumerate(CLASSES)}
    out.sort(key=lambda p: (p['group'] or '', order.get(p['cls'], 9), p['instrument'], p['ccy']))
    return out, ts


def _trow(t):
    return dict(trade_id=t['trade_id'], product=t['product'], book=t['book'], desk=t['desk'], direction=t['direction'], cpty=t['cpty_name'],
                ccy=t['ccy'], notional=t['notional'], price=t['price_display'], trade_date=t['trade_date'], trade_time=t['trade_time'],
                maturity=t['maturity'], booked_today=t['booked_today'], vdate=t['vdate'])


def _filter(rows, cls=None, q=None):
    if cls:
        rows = [p for p in rows if p['cls'] == cls]
    if q:
        ql = q.lower()
        rows = [p for p in rows if ql in p['instrument'].lower() or ql in (p['group'] or '').lower() or any(ql in b.lower() for b in p['books'])
                or any(ql in x['trade_id'].lower() or ql in (x['cpty'] or '').lower() for x in p['trades'])]
    return rows


def r_list(app, a):
    s = app.store
    now = live.now(s)
    group = a.get('group') if a.get('group') in ('book', 'desk', 'ccy') else 'book'
    allp, ts = build(s, now, group)
    rows = _filter(allp, a.get('cls'), (a.get('q') or '').strip())
    groups = {}
    for p in rows:
        g = groups.setdefault(p['group'], dict(key=p['group'], rows=[], mtm_usd=0.0, dtd_usd=0.0, dv01=0.0, mv_usd=0.0, n=0))
        g['rows'].append({k: v for k, v in p.items() if k != 'trades'})
        g['mtm_usd'] += p['mtm_usd']
        g['dtd_usd'] += p['dtd_usd']
        g['dv01'] += p['dv01']
        g['mv_usd'] += (p['mv_usd'] or 0.0) if p['cls'] == 'Bonds' else 0.0
        g['n'] += p['n']
    gl = []
    for g in sorted(groups.values(), key=lambda g: g['key'] or ''):
        for k in ('mtm_usd', 'dtd_usd', 'dv01', 'mv_usd'):
            g[k] = round(g[k], 2)
        gl.append(g)
    fxnet = {}
    for p in allp:
        if p['cls'] == 'FX' and p['ccy'] != 'USD':
            fxnet[p['ccy']] = round(fxnet.get(p['ccy'], 0.0) + p['qty'], 2)
    vis = [t for t in ts if not (t['vstatus'] == 'Matured' and t['cls'] != 'FX')]
    k = dict(trades=len(ts), today=sum(1 for t in ts if t['booked_today']), positions=len(allp),
             mtm_usd=round(sum(p['mtm_usd'] for p in allp), 2), dtd_usd=round(sum(p['dtd_usd'] for p in allp), 2),
             dv01=round(sum(t['dv01'] or 0 for t in vis if t['cls'] != 'FX'), 2),
             bonds_mv_usd=round(sum(p['mv_usd'] or 0 for p in allp if p['cls'] == 'Bonds'), 2), fx_net=fxnet,
             repo_net=round(sum(p['qty'] for p in allp if p['cls'] == 'Repo' and p['ccy'] == 'USD'), 2))
    asof = max([t['vdate'] for t in ts if t['vdate']], default=None)
    return dict(now=now, group=group, asof=asof, groups=gl, kpis=k, classes=CLASSES,
                total=dict(mtm_usd=round(sum(g['mtm_usd'] for g in gl), 2), dtd_usd=round(sum(g['dtd_usd'] for g in gl), 2),
                           dv01=round(sum(g['dv01'] for g in gl), 2), n=len(rows)))


def r_detail(app, a):
    s = app.store
    now = live.now(s)
    group = a.get('group') if a.get('group') in ('book', 'desk', 'ccy') else 'book'
    allp, _ = build(s, now, group)
    p = next((x for x in allp if x['key'] == a.get('key')), None)
    if not p:
        raise KeyError(a.get('key'))
    return dict(p, now=now)


ROUTES = {'GET /api/positions/list': r_list, 'GET /api/positions/detail': r_detail}
