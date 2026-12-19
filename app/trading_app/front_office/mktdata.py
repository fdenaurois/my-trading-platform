"""Market data and curves (stream F, front office and risk, screen `mktdata`). Read only.

The vendor close data of the md_* tables for one close date, with the previous close and 30 Nov for comparison:
  curves    zero rates by currency and curve (OIS, GOVT), points with the day change and the change since 30 Nov in bp
  FX        spot and forward points (1M, 3M, 6M, 1Y), day change (spot in pips, points in points)
  fixings   by index: the value on the selected date (or the latest before it), the change from the previous publication in bp,
            and the publication status (published for the date, or the last value carried from an earlier date)
  bonds     clean price, accrued, yield, day change (price and yield in bp)
  futures   settlement prices, and the GC repo rates of the same table
Dates: every close in the tables; the live day's close (15 Dec) is published at 17:30 (ops_mdo.CLOSE_AT) and is hidden before.
Overrides: an override of ops_mdo.overrides(store, now) with status 'active' on a point of the selected date shows the vendor
close and the value used in valuation (ops_recalc applies it), with a link to the Market Data Overrides screen. Other
statuses (pending approval, expired, closed) are listed for information.

Routes: GET /api/mktdata/dates, GET /api/mktdata/view?date=&ccy=&curve=
No tables and no exceptions."""
from datetime import date
from .. import live

D = live.LIVE_DAY
COMPARE = date(2026, 11, 30)
TEN_ORDER = ['ON', '1M', '3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '15Y', '20Y', '30Y']


def _close_at():
    try:
        from ..reference_data.mdo import CLOSE_AT
        return CLOSE_AT
    except Exception:
        from datetime import datetime
        return datetime(2026, 12, 15, 17, 30)


def dates(store, now):
    ds = [r['d'] for r in store.q('select distinct date d from md_curves order by 1 desc')]
    return [d for d in ds if d < D or now >= _close_at()]


def _d(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _ovr(store, now):
    try:
        from ..reference_data.mdo import overrides
        return overrides(store, now)
    except Exception:
        return []


def _match(ovs, dataset, d, key):
    out = []
    for o in ovs:
        if o['dataset'] != dataset or str(o['key'].get('date'))[:10] != str(d):
            continue
        if all(str(o['key'].get(k)) == str(v) for k, v in key.items()):
            out.append(dict(ovr_id=o['ovr_id'], field=o['field'], status=o['status'], vendor=o['current_close'] if o['current_close'] is not None else o['close_value'],
                            value=o['override_value'], reason=o['reason'], requested_by=o['requested_by'], expiry=o['expiry_now']))
    return out


def view(store, now, d=None, ccy='USD', curve='OIS'):
    ds = dates(store, now)
    if not ds:
        return dict(dates=[], date=None)
    d = _d(d) if d else ds[0]
    if d not in ds:
        raise ValueError(f'the close of {d} is not available yet')
    i = ds.index(d)
    prev = ds[i + 1] if i + 1 < len(ds) else None
    cmp_ = COMPARE if COMPARE in ds and COMPARE != d else None
    ovs = _ovr(store, now)
    act = [o for o in ovs if o['status'] == 'active']

    # curves
    cdates = [x for x in (d, prev, cmp_) if x]
    ph = ','.join('?' * len(cdates))
    cr = store.q(f'select date, ccy, curve, tenor, years, zero_rate_pct from md_curves where date in ({ph}) order by ccy, curve, years', cdates)
    curves = {}
    for r in cr:
        k = f"{r['ccy']} {r['curve']}"
        c = curves.setdefault(k, dict(ccy=r['ccy'], curve=r['curve'], pts={}))
        p = c['pts'].setdefault(r['tenor'], dict(tenor=r['tenor'], years=r['years']))
        lab = 'z' if r['date'] == d else ('z_prev' if r['date'] == prev else 'z_cmp')
        p[lab] = r['zero_rate_pct']
    pairs = sorted(curves.keys())
    sel = curves.get(f'{ccy} {curve}') or (curves[pairs[0]] if pairs else None)
    points = []
    if sel:
        for t in sorted(sel['pts'].values(), key=lambda p: p['years']):
            if t.get('z') is None:
                continue
            t['chg_bp'] = round((t['z'] - t['z_prev']) * 100, 2) if t.get('z_prev') is not None else None
            t['chg_cmp_bp'] = round((t['z'] - t['z_cmp']) * 100, 2) if t.get('z_cmp') is not None else None
            t['overrides'] = _match(ovs, 'md_curves', d, dict(ccy=sel['ccy'], curve=sel['curve'], tenor=t['tenor']))
            a = next((o for o in t['overrides'] if o['status'] == 'active' and o['field'] == 'zero_rate_pct'), None)
            t['used'] = a['value'] if a else t['z']
            points.append(t)
    curve_list = [dict(id=k, ccy=v['ccy'], curve=v['curve'], overrides=sum(1 for o in act if o['dataset'] == 'md_curves' and str(o['key'].get('date'))[:10] == str(d)
                                                                        and o['key'].get('ccy') == v['ccy'] and o['key'].get('curve') == v['curve']))
                  for k, v in sorted(curves.items())]

    # FX
    def by(table, keycol, dd):
        if not dd:
            return {}
        return {r[keycol]: r for r in store.q(f'select * from {table} where date = ?', [dd])}
    fx0, fx1 = by('md_fx', 'pair', d), by('md_fx', 'pair', prev)
    fx = []
    for pair, r in sorted(fx0.items()):
        p = fx1.get(pair) or {}
        pip = 1e4
        row = dict(pair=pair, spot=r['spot'], spot_prev=p.get('spot'), spot_chg_pips=round((r['spot'] - p['spot']) * pip, 1) if p.get('spot') else None,
                   overrides=_match(ovs, 'md_fx', d, dict(pair=pair)))
        for k in ('points_1M', 'points_3M', 'points_6M', 'points_1Y'):
            row[k] = r[k]
            row[k + '_chg'] = round(r[k] - p[k], 2) if p.get(k) is not None and r[k] is not None else None
        fx.append(row)

    # fixings: latest value at or before d by index, and the previous publication
    fixings = []
    for ix in [r['i'] for r in store.q('select distinct index i from md_fixings order by 1')]:
        rs = store.q('select date, fixing_pct from md_fixings where index = ? and date <= ? order by date desc limit 2', [ix, d])
        if not rs:
            continue
        cur, pr = rs[0], (rs[1] if len(rs) > 1 else None)
        fixings.append(dict(index=ix, date=cur['date'], value=cur['fixing_pct'], prev_date=pr['date'] if pr else None, prev=pr['fixing_pct'] if pr else None,
                            chg_bp=round((cur['fixing_pct'] - pr['fixing_pct']) * 100, 2) if pr else None,
                            status='published' if cur['date'] == d else 'carried', overrides=_match(ovs, 'md_fixings', cur['date'], dict(index=ix))))

    # bonds
    b0, b1 = by('md_bond_prices', 'security_id', d), by('md_bond_prices', 'security_id', prev)
    bonds = []
    for sid, r in sorted(b0.items(), key=lambda kv: kv[1]['name']):
        p = b1.get(sid) or {}
        bonds.append(dict(security_id=sid, name=r['name'], settle=r['settle'], clean=r['clean_price'], accrued=r['accrued'], yld=r['yield_pct'],
                          clean_prev=p.get('clean_price'), clean_chg=round(r['clean_price'] - p['clean_price'], 4) if p.get('clean_price') is not None else None,
                          yld_chg_bp=round((r['yield_pct'] - p['yield_pct']) * 100, 2) if p.get('yield_pct') is not None else None,
                          overrides=_match(ovs, 'md_bond_prices', d, dict(security_id=sid))))

    # futures and repo
    f0, f1 = by('md_futures_repo', 'contract', d), by('md_futures_repo', 'contract', prev)
    names = {r['contract']: r for r in store.q('select contract, name, exchange, ccy, last_trade from ref_futures')}
    futures = []
    for k, r in f0.items():
        p = f1.get(k) or {}
        repo = 'repo' in k.lower()
        n = names.get(k) or {}
        futures.append(dict(contract=k, kind='Repo rate %' if repo else 'Future', name=n.get('name') or k, exchange=n.get('exchange'), ccy=n.get('ccy'),
                            price=r['settlement_price'], prev=p.get('settlement_price'),
                            chg=round(r['settlement_price'] - p['settlement_price'], 7) if p.get('settlement_price') is not None else None,
                            overrides=_match(ovs, 'md_futures_repo', d, dict(contract=k))))
    futures.sort(key=lambda x: (x['kind'] != 'Future', x['ccy'] or '', x['contract']))

    olist = [dict(ovr_id=o['ovr_id'], dataset=o['dataset'], key_label=o['key_label'], field=o['field'], status=o['status'],
                  vendor=o['current_close'] if o['current_close'] is not None else o['close_value'], value=o['override_value'],
                  date=str(o['key'].get('date'))[:10]) for o in ovs]
    return dict(date=d, prev=prev, compare=cmp_, dates=ds, ccy=sel['ccy'] if sel else ccy, curve=sel['curve'] if sel else curve, curves=curve_list,
                points=points, fx=fx, fixings=fixings, bonds=bonds, futures=futures, overrides=olist,
                active_on_date=sum(1 for o in act if str(o['key'].get('date'))[:10] == str(d)),
                close_note=None if now >= _close_at() else f"The {D:%m/%d} close is published at {_close_at():%H:%M}.")


def r_dates(app, a):
    s = app.store
    now = live.now(s)
    return dict(now=now, dates=dates(s, now))


def r_view(app, a):
    s = app.store
    now = live.now(s)
    return dict(view(s, now, a.get('date') or None, a.get('ccy') or 'USD', a.get('curve') or 'OIS'), now=now)


ROUTES = {'GET /api/mktdata/dates': r_dates, 'GET /api/mktdata/view': r_view}
