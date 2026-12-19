"""Cash balances analysis (Finance): past / settled cash flows across books, products, trades, currencies and date ranges."""
from datetime import date, timedelta
from .. import live

TODAY = live.LIVE_DAY

GROUP_SQL = {
    'ccy': 'f.ccy',
    'book': 't.book',
    'desk': 't.desk',
    'product': 't.product',
    'family': 't.family',
    'trade_id': 'f.trade_id',
    'cpty_name': 't.cpty_name',
    'kind': 'f.kind',
    'month': "strftime(f.pay_date, '%Y-%m')",
    'pay_date': 'cast(f.pay_date as varchar)',
}


def _fx_map(st, asof=TODAY):
    rates = {'USD': 1.0}
    rows = st.q('select pair, spot from md_fx where date = (select max(date) from md_fx where date <= ?)', [asof])
    for r in rows:
        p, sp = r['pair'], float(r['spot'])
        if p.endswith('USD') and len(p) == 6:
            rates[p[:3]] = sp
        elif p.startswith('USD') and len(p) == 6 and sp:
            rates[p[3:]] = 1.0 / sp
    return rates


def _todate(s):
    if not s:
        return None
    return s if isinstance(s, date) else date.fromisoformat(str(s)[:10])


def _query_flows(st, a):
    hh = live.hhmm(st)
    asof = _todate(a.get('asof')) or TODAY
    d_from = _todate(a.get('from_date'))
    d_to = _todate(a.get('to_date')) or asof
    if d_to > asof:
        d_to = asof
    w = ['f.pay_date <= ?', live.vis_trade('t')]
    p = [d_to, hh]
    if d_from:
        w.append('f.pay_date >= ?')
        p.append(d_from)
    for param, col in (('ccy', 'f.ccy'), ('book', 't.book'), ('desk', 't.desk'),
                       ('product', 't.product'), ('family', 't.family'),
                       ('cpty', 't.cpty_name'), ('kind', 'f.kind'), ('trade_id', 'f.trade_id')):
        v = (a.get(param) or '').strip()
        if v:
            w.append(f'{col} = ?')
            p.append(v)
    g1 = (a.get('group_by') or '').strip()
    g2 = (a.get('group_by2') or '').strip()
    k1 = a.get('key1')
    k2 = a.get('key2')
    if g1 in GROUP_SQL and k1 not in (None, ''):
        w.append(f'coalesce(cast({GROUP_SQL[g1]} as varchar), \'\') = ?')
        p.append(k1)
    if g2 in GROUP_SQL and k2 not in (None, ''):
        w.append(f'coalesce(cast({GROUP_SQL[g2]} as varchar), \'\') = ?')
        p.append(k2)
    rows = st.q(f"""select f.flow_id, f.trade_id, f.leg, f.kind, f.pay_date, f.ccy, f.amount, f.state_at_obs,
                           t.book, t.desk, t.family, t.product, t.instrument, t.cpty_name
                    from flows f
                    join trades t on t.trade_id = f.trade_id
                    where {' and '.join(w)}
                    order by f.pay_date desc, f.trade_id, f.flow_id""", p)
    fx = _fx_map(st, asof)
    for r in rows:
        rate = fx.get(r['ccy'], 1.0)
        r['fx_rate'] = round(rate, 6)
        r['amount_usd'] = round(float(r['amount']) * rate, 2)
    return rows, fx, asof, d_from, d_to


def _key_of(r, dim):
    if dim == 'month':
        d = r['pay_date']
        return d.strftime('%Y-%m') if isinstance(d, date) else str(d)[:7]
    if dim == 'pay_date':
        return str(r['pay_date'])
    return str(r.get(dim) or '')


def r_summary(app, a):
    st = app.store
    g1 = (a.get('group_by') or 'book').strip()
    if g1 not in GROUP_SQL:
        g1 = 'book'
    g2 = (a.get('group_by2') or '').strip()
    if g2 not in GROUP_SQL or g2 == g1:
        g2 = ''
    rows, fx, asof, d_from, d_to = _query_flows(st, a)

    # Currency balance summary
    ccy_map = {}
    in_usd = out_usd = 0.0
    tset = set()
    for r in rows:
        tset.add(r['trade_id'])
        amt = float(r['amount'])
        ausd = float(r['amount_usd'])
        if ausd >= 0:
            in_usd = round(in_usd + ausd, 2)
        else:
            out_usd = round(out_usd + ausd, 2)
        ce = ccy_map.setdefault(r['ccy'], dict(ccy=r['ccy'], inflows=0.0, outflows=0.0, net=0.0,
                                               fx_rate=r['fx_rate'], net_usd=0.0, flows=0, _trades=set()))
        ce['flows'] += 1
        ce['_trades'].add(r['trade_id'])
        if amt >= 0:
            ce['inflows'] = round(ce['inflows'] + amt, 2)
        else:
            ce['outflows'] = round(ce['outflows'] + amt, 2)
        ce['net'] = round(ce['net'] + amt, 2)
        ce['net_usd'] = round(ce['net_usd'] + ausd, 2)
    by_ccy = []
    for k in sorted(ccy_map):
        e = ccy_map[k]
        e['trades'] = len(e.pop('_trades'))
        by_ccy.append(e)

    # Grouped rows
    grp_map = {}
    for r in rows:
        k1 = _key_of(r, g1)
        k2 = _key_of(r, g2) if g2 else ''
        gk = (k1, k2)
        ge = grp_map.setdefault(gk, dict(key1=k1, key2=k2, flows=0, _trades=set(), _ccys=set(),
                                         native_net=0.0, inflows_usd=0.0, outflows_usd=0.0, net_usd=0.0))
        amt = float(r['amount'])
        ausd = float(r['amount_usd'])
        ge['flows'] += 1
        ge['_trades'].add(r['trade_id'])
        ge['_ccys'].add(r['ccy'])
        ge['native_net'] = round(ge['native_net'] + amt, 2)
        if ausd >= 0:
            ge['inflows_usd'] = round(ge['inflows_usd'] + ausd, 2)
        else:
            ge['outflows_usd'] = round(ge['outflows_usd'] + ausd, 2)
        ge['net_usd'] = round(ge['net_usd'] + ausd, 2)
    groups = []
    for ge in grp_map.values():
        ccys = ge.pop('_ccys')
        ge['trades'] = len(ge.pop('_trades'))
        ge['native_ccy'] = next(iter(ccys)) if len(ccys) == 1 else 'Multi'
        if len(ccys) != 1:
            ge['native_net'] = None
        groups.append(ge)
    groups.sort(key=lambda x: abs(x['net_usd']), reverse=True)

    # Facets from all past flows up to asof
    hh = live.hhmm(st)
    all_f = st.q(f"""select distinct f.ccy, f.kind, t.book, t.desk, t.product, t.family, t.cpty_name
                     from flows f join trades t on t.trade_id = f.trade_id
                     where f.pay_date <= ? and {live.vis_trade('t')}""", [asof, hh])
    bounds = st.q(f"""select min(f.pay_date) mn, max(f.pay_date) mx
                      from flows f join trades t on t.trade_id = f.trade_id
                      where f.pay_date <= ? and {live.vis_trade('t')}""", [asof, hh])[0]
    facets = dict(
        ccys=sorted({r['ccy'] for r in all_f if r['ccy']}),
        books=sorted({r['book'] for r in all_f if r['book']}),
        products=sorted({r['product'] for r in all_f if r['product']}),
        families=sorted({r['family'] for r in all_f if r['family']}),
        kinds=sorted({r['kind'] for r in all_f if r['kind']}),
        cptys=sorted({r['cpty_name'] for r in all_f if r['cpty_name']}),
        min_date=bounds['mn'],
        max_date=bounds['mx'] or asof,
    )
    return dict(
        asof=asof, from_date=d_from, to_date=d_to, group_by=g1, group_by2=g2,
        kpis=dict(net_usd=round(in_usd + out_usd, 2), inflows_usd=in_usd, outflows_usd=out_usd,
                  flows=len(rows), trades=len(tset), ccys=len(by_ccy)),
        by_ccy=by_ccy, groups=groups, facets=facets,
    )


def r_drill(app, a):
    rows, _, asof, d_from, d_to = _query_flows(app.store, a)
    in_usd = round(sum(r['amount_usd'] for r in rows if r['amount_usd'] >= 0), 2)
    out_usd = round(sum(r['amount_usd'] for r in rows if r['amount_usd'] < 0), 2)
    return dict(asof=asof, from_date=d_from, to_date=d_to, count=len(rows),
                inflows_usd=in_usd, outflows_usd=out_usd, net_usd=round(in_usd + out_usd, 2),
                rows=rows)


ROUTES = {
    'GET /api/cashbal/summary': r_summary,
    'GET /api/cashbal/drill': r_drill,
}
