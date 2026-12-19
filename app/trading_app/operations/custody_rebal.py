"""Custody Rebalancing (Operations): securities inventory by custodian/CSD and depot rebalancing transfers."""
from .. import live

TODAY = live.LIVE_DAY

CUSTODIAN_BY_CCY = {
    'USD': ('DTCC / Fedwire', 'Bascom Bank and Trust'),
    'EUR': ('Clearstream / Euroclear', 'Banque Vernoux'),
    'GBP': ('CREST', 'Fenwick Bank plc'),
    'CAD': ('CDS', 'Northlake Bank of Canada'),
}


def init(store, reset=False):
    if reset:
        store.x('drop table if exists custody_rebal_orders')
    store.x("""create table if not exists custody_rebal_orders (
        transfer_id varchar primary key,
        rebal_date date,
        security_id varchar,
        security_name varchar,
        ccy varchar,
        from_depot varchar,
        to_depot varchar,
        face_amount double,
        usd_value double,
        reason varchar,
        status varchar,
        actor varchar,
        updated_at timestamp
    )""")


def _compute_inventory(st):
    hh = live.hhmm(st)
    # Active bond positions from security_trades
    sec_rows = st.q(f"""select s.security_id, r.name as security_name, r.issuer, r.ccy,
                               t.trade_id, t.book, t.cpty_name, c.custodian,
                               s.side, s.quantity as face, s.net_amount
                        from security_trades s
                        join trades t on t.trade_id = s.trade_id
                        join ref_securities r on r.security_id = s.security_id
                        left join ref_counterparties c on c.cpty_id = t.cpty_id
                        where {live.vis_trade('t')}
                          and coalesce(t.source, '') <> 'historical, closed'
                        order by s.security_id, t.trade_id""", [hh])
    # Repo collateral commitments
    repo_rows = st.q(f"""select t.collateral as security_id, t.trade_id, t.book, t.direction, t.ccy, t.notional
                         from trades t
                         where t.product = 'Repo' and t.collateral is not null
                           and {live.vis_trade('t')}
                           and coalesce(t.source, '') <> 'historical, closed'""", [hh])
    fx = {'USD': 1.0, 'EUR': 1.104, 'GBP': 1.312, 'CAD': 1.0 / 1.376}
    inv = {}
    trades_by_sec = {}
    for r in sec_rows:
        sid = r['security_id']
        sgn = 1.0 if (r['side'] or '').lower().startswith('buy') else -1.0
        face = sgn * float(r['face'] or 0)
        ccy = r['ccy'] or 'USD'
        primary_csd, sub_cust = CUSTODIAN_BY_CCY.get(ccy, ('DTCC / Fedwire', 'Bascom Bank and Trust'))
        depot = r['custodian'] or primary_csd
        e = inv.setdefault(sid, dict(
            security_id=sid, security_name=r['security_name'], issuer=r['issuer'], ccy=ccy,
            primary_csd=primary_csd, sub_cust=sub_cust,
            net_face=0.0, primary_face=0.0, sub_face=0.0, repo_pledged=0.0, trades=0,
        ))
        e['net_face'] = round(e['net_face'] + face, 2)
        if depot == primary_csd:
            e['primary_face'] = round(e['primary_face'] + face, 2)
        else:
            e['sub_face'] = round(e['sub_face'] + face, 2)
        e['trades'] += 1
        trades_by_sec.setdefault(sid, []).append(dict(
            trade_id=r['trade_id'], book=r['book'], cpty_name=r['cpty_name'],
            depot=depot, side=r['side'], face=round(face, 2), ccy=ccy,
        ))
    for rr in repo_rows:
        sid = rr['security_id']
        if sid in inv:
            is_borrow = 'borrows' in (rr['direction'] or '').lower()
            if is_borrow:
                inv[sid]['repo_pledged'] = round(inv[sid]['repo_pledged'] + float(rr['notional'] or 0), 2)
    out = []
    for sid in sorted(inv):
        e = inv[sid]
        rate = fx.get(e['ccy'], 1.0)
        e['available_primary'] = round(e['primary_face'] - e['repo_pledged'], 2)
        e['net_usd'] = round(e['net_face'] * rate, 2)
        # Rebalance needed if primary CSD is short or sub-custodian holds excess > 5m
        if e['available_primary'] < 0 and e['sub_face'] > 0:
            e['imbalance_face'] = round(min(abs(e['available_primary']), e['sub_face']), 2)
            e['from_depot'], e['to_depot'] = e['sub_cust'], e['primary_csd']
            e['reason'] = 'Cover primary CSD / repo collateral shortfall'
        elif e['sub_face'] < 0 and e['available_primary'] > 0:
            e['imbalance_face'] = round(min(abs(e['sub_face']), e['available_primary']), 2)
            e['from_depot'], e['to_depot'] = e['primary_csd'], e['sub_cust']
            e['reason'] = 'Cover sub-custodian delivery shortfall'
        elif abs(e['sub_face']) >= 5_000_000:
            e['imbalance_face'] = round(abs(e['sub_face']) * 0.5, 2)
            e['from_depot'], e['to_depot'] = (e['sub_cust'], e['primary_csd']) if e['sub_face'] > 0 else (e['primary_csd'], e['sub_cust'])
            e['reason'] = 'Depot concentration sweep to primary CSD'
        else:
            e['imbalance_face'] = 0.0
            e['from_depot'], e['to_depot'] = '', ''
            e['reason'] = 'Balanced'
        e['imbalance_usd'] = round(e['imbalance_face'] * rate, 2)
        out.append(e)
    return out, trades_by_sec


def _ensure_transfers(st, inventory):
    existing = {r['security_id']: r for r in st.q('select * from custody_rebal_orders where rebal_date = ?', [TODAY])}
    transfers = []
    for e in inventory:
        if e['imbalance_face'] <= 0:
            continue
        sid = e['security_id']
        ex = existing.get(sid)
        tid = f'CRB-{TODAY:%y%m%d}-{sid[-6:]}'
        if ex:
            tr = dict(ex)
        else:
            tr = dict(
                transfer_id=tid, rebal_date=TODAY, security_id=sid, security_name=e['security_name'],
                ccy=e['ccy'], from_depot=e['from_depot'], to_depot=e['to_depot'],
                face_amount=e['imbalance_face'], usd_value=e['imbalance_usd'],
                reason=e['reason'], status='proposed', actor='', updated_at=None,
            )
            st.x('insert into custody_rebal_orders values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                 [tr['transfer_id'], tr['rebal_date'], tr['security_id'], tr['security_name'], tr['ccy'],
                  tr['from_depot'], tr['to_depot'], tr['face_amount'], tr['usd_value'],
                  tr['reason'], tr['status'], tr['actor'], tr['updated_at']])
        transfers.append(tr)
    return transfers


def r_list(app, a):
    st = app.store
    inventory, trades_by_sec = _compute_inventory(st)
    transfers = _ensure_transfers(st, inventory)
    proposed = sum(1 for t in transfers if t['status'] == 'proposed')
    instructed = sum(1 for t in transfers if t['status'] == 'instructed')
    settled = sum(1 for t in transfers if t['status'] == 'settled')
    open_usd = round(sum(float(t['usd_value']) for t in transfers if t['status'] in ('proposed', 'instructed')), 2)
    return dict(
        date=TODAY,
        kpis=dict(securities=len(inventory), transfers=len(transfers), proposed=proposed,
                  instructed=instructed, settled=settled, open_usd=open_usd),
        inventory=inventory, transfers=transfers, trades_by_sec=trades_by_sec,
    )


def r_act(app, body):
    st = app.store
    action = (body.get('action') or '').strip().lower()
    actor = (body.get('actor') or 'Custody Ops').strip()
    now = live.now(st)
    smap = {'instruct': 'instructed', 'settle': 'settled', 'cancel': 'cancelled', 'reopen': 'proposed'}
    if action == 'instruct_all':
        st.x("update custody_rebal_orders set status = 'instructed', actor = ?, updated_at = ? where rebal_date = ? and status = 'proposed'",
             [actor, now, TODAY])
        live.emit(st, now, 'settle', 'custody_rebal', 'custody_rebal', f'CRB-{TODAY:%y%m%d}', None,
                  f'Custody rebalancing batch instructed by {actor}')
        return {'ok': True}
    if action not in smap:
        raise ValueError(f'unknown action: {action}')
    tid = (body.get('transfer_id') or '').strip()
    if not tid:
        raise ValueError('transfer_id required')
    new_st = smap[action]
    st.x('update custody_rebal_orders set status = ?, actor = ?, updated_at = ? where transfer_id = ?',
         [new_st, actor, now, tid])
    live.emit(st, now, 'settle', 'custody_rebal', 'custody_rebal', tid, None,
              f'Custody transfer {tid} marked {new_st} by {actor}')
    return {'ok': True, 'transfer_id': tid, 'status': new_st}


ROUTES = {
    'GET /api/custodyrebal/list': r_list,
    'POST /api/custodyrebal/act': r_act,
}
