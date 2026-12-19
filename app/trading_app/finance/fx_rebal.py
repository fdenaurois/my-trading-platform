"""Daily FX Rebalancing (Front office and risk): sweep non-USD cash and daily P&L residuals back to USD."""
from datetime import date
from .. import live

TODAY = live.LIVE_DAY
DEFAULT_THRESH_USD = 250_000.0


def _fx_map(st):
    rates = {'USD': 1.0}
    for r in st.q('select pair, spot from md_fx where date = (select max(date) from md_fx where date <= ?)', [TODAY]):
        p, sp = r['pair'], float(r['spot'])
        if p.endswith('USD') and len(p) == 6:
            rates[p[:3]] = sp
        elif p.startswith('USD') and len(p) == 6 and sp:
            rates[p[3:]] = 1.0 / sp
    return rates


def init(store, reset=False):
    if reset:
        store.x('drop table if exists fx_rebal_orders')
    store.x("""create table if not exists fx_rebal_orders (
        order_id varchar primary key,
        rebal_date date,
        ccy varchar,
        pair varchar,
        side varchar,
        amount_ccy double,
        spot_rate double,
        amount_usd double,
        status varchar,
        actor varchar,
        updated_at timestamp,
        note varchar
    )""")


def _compute_positions(st):
    hh = live.hhmm(st)
    fx = _fx_map(st)
    # Non-USD valuation & cash residuals on latest close up to TODAY (active books)
    rows = st.q(f"""select v.ccy, t.book,
                           round(sum(coalesce(v.mtm_ccy, 0)), 2) mtm_ccy,
                           round(sum(coalesce(v.cash_balance_ccy, 0)), 2) cash_ccy,
                           count(distinct v.trade_id) trades
                    from valuations_by_ccy v
                    join trades t on t.trade_id = v.trade_id
                    where v.date = (select max(date) from valuations_by_ccy where date <= ?)
                      and v.ccy <> 'USD'
                      and {live.vis_trade('t')}
                      and coalesce(t.source, '') <> 'historical, closed'
                    group by v.ccy, t.book
                    order by v.ccy, t.book""", [TODAY, hh])
    by_ccy = {}
    by_book = {}
    for r in rows:
        ccy = r['ccy']
        rate = fx.get(ccy, 1.0)
        net_ccy = round(float(r['mtm_ccy']) + float(r['cash_ccy']), 2)
        net_usd = round(net_ccy * rate, 2)
        ce = by_ccy.setdefault(ccy, dict(ccy=ccy, fx_rate=round(rate, 5), mtm_ccy=0.0, cash_ccy=0.0,
                                         net_ccy=0.0, net_usd=0.0, trades=0, books=0))
        ce['mtm_ccy'] = round(ce['mtm_ccy'] + float(r['mtm_ccy']), 2)
        ce['cash_ccy'] = round(ce['cash_ccy'] + float(r['cash_ccy']), 2)
        ce['net_ccy'] = round(ce['net_ccy'] + net_ccy, 2)
        ce['net_usd'] = round(ce['net_usd'] + net_usd, 2)
        ce['trades'] += int(r['trades'])
        ce['books'] += 1
        by_book.setdefault(ccy, []).append(dict(
            book=r['book'], ccy=ccy, mtm_ccy=float(r['mtm_ccy']), cash_ccy=float(r['cash_ccy']),
            net_ccy=net_ccy, net_usd=net_usd, trades=int(r['trades']),
        ))
    return by_ccy, by_book, fx


def _ensure_orders(st, by_ccy, thresh_usd):
    existing = {r['ccy']: r for r in st.q('select * from fx_rebal_orders where rebal_date = ?', [TODAY])}
    out = []
    for ccy in sorted(by_ccy):
        pos = by_ccy[ccy]
        ex = existing.get(ccy)
        pair = f'{ccy}USD' if ccy in ('EUR', 'GBP') else f'USD{ccy}'
        # To flatten a positive non-USD residual, Sell ccy; to flatten negative, Buy ccy
        side = 'Sell' if pos['net_ccy'] > 0 else 'Buy'
        amt_ccy = round(abs(pos['net_ccy']), 2)
        amt_usd = round(abs(pos['net_usd']), 2)
        spot = pos['fx_rate'] if pair.endswith('USD') else round(1.0 / pos['fx_rate'], 5)
        needs = amt_usd >= thresh_usd
        oid = f'FXRB-{TODAY:%y%m%d}-{ccy}'
        if ex:
            status = ex['status']
            actor = ex['actor'] or ''
            note = ex['note'] or ''
            updated_at = ex['updated_at']
        else:
            status = 'proposed' if needs else 'within threshold'
            actor, note, updated_at = '', '', None
            if needs:
                st.x("""insert into fx_rebal_orders values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     [oid, TODAY, ccy, pair, side, amt_ccy, spot, amt_usd, 'proposed', '', None, 'Daily FX residual sweep'])
        out.append(dict(
            order_id=oid, rebal_date=TODAY, ccy=ccy, pair=pair, side=side,
            mtm_ccy=pos['mtm_ccy'], cash_ccy=pos['cash_ccy'], net_ccy=pos['net_ccy'], net_usd=pos['net_usd'],
            amount_ccy=amt_ccy, spot_rate=spot, amount_usd=amt_usd,
            books=pos['books'], trades=pos['trades'], needs_rebal=needs,
            status=status, actor=actor, note=note, updated_at=updated_at,
        ))
    return out


def r_list(app, a):
    st = app.store
    thresh = float(a.get('threshold') or DEFAULT_THRESH_USD)
    by_ccy, by_book, _ = _compute_positions(st)
    orders = _ensure_orders(st, by_ccy, thresh)
    proposed = sum(1 for o in orders if o['status'] == 'proposed')
    approved = sum(1 for o in orders if o['status'] == 'approved')
    executed = sum(1 for o in orders if o['status'] == 'executed')
    gross_usd = round(sum(o['amount_usd'] for o in orders if o['status'] in ('proposed', 'approved')), 2)
    return dict(
        date=TODAY, threshold_usd=thresh,
        kpis=dict(currencies=len(orders), proposed=proposed, approved=approved, executed=executed, gross_to_hedge_usd=gross_usd),
        orders=orders, by_book=by_book,
    )


def r_act(app, body):
    st = app.store
    action = (body.get('action') or '').strip().lower()
    actor = (body.get('actor') or 'FX Desk').strip()
    note = (body.get('note') or '').strip()
    now = live.now(st)
    status_map = {'approve': 'approved', 'execute': 'executed', 'waive': 'waived', 'reset': 'proposed'}
    if action == 'execute_all':
        st.x("update fx_rebal_orders set status = 'executed', actor = ?, updated_at = ?, note = coalesce(nullif(?, ''), note) where rebal_date = ? and status in ('proposed', 'approved')",
             [actor, now, note, TODAY])
        live.emit(st, now, 'trade', 'fx_rebal', 'fx_rebal', f'FXRB-{TODAY:%y%m%d}', None,
                  f'Daily FX rebalancing batch executed by {actor}')
        return {'ok': True}
    if action not in status_map:
        raise ValueError(f'unknown action: {action}')
    oid = (body.get('order_id') or '').strip()
    if not oid:
        raise ValueError('order_id required')
    new_st = status_map[action]
    st.x('update fx_rebal_orders set status = ?, actor = ?, updated_at = ?, note = ? where order_id = ?',
         [new_st, actor, now, note, oid])
    live.emit(st, now, 'trade', 'fx_rebal', 'fx_rebal', oid, None,
              f'FX rebalancing {oid} marked {new_st} by {actor}')
    return {'ok': True, 'order_id': oid, 'status': new_st}


ROUTES = {
    'GET /api/fxrebal/list': r_list,
    'POST /api/fxrebal/act': r_act,
}
