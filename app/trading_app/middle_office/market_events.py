"""Market events affecting multiple trades simultaneously: corporate actions (calls, tender offers, coupons, reorganizations),
credit events (ISDA credit events, restructurings, defaults), and benchmark / market-structure events.

Tables: me_events, me_impacts."""
from datetime import date, datetime, time
from .. import live

TODAY = live.LIVE_DAY

SEED_EVENTS = [
    ('ME-001', 'Corporate Action', 'Partial Call / Tender Offer', 'Northfield Utilities Co', 'ZZNFU0031061', 'USD',
     date(2026, 12, 15), datetime(2026, 12, 15, 8, 30), 'action required', 'Corporate Actions',
     'Northfield Utilities 5.10% 1-Jun-2031: 20% make-whole partial call at 101.25.',
     'Issuer announced a 20% pro-rata partial redemption at 101.25 plus accrued interest. Affects every long/short bond and repo position holding ZZNFU0031061.'),
    ('ME-002', 'Credit Event', 'Restructuring (ISDA DC)', 'Halloran Logistics Corp', 'ZZHLX0033031', 'USD',
     date(2026, 12, 15), datetime(2026, 12, 15, 10, 15), 'action required', 'Credit & Risk Ops',
     'Halloran Logistics Corp debt restructuring notice; ISDA Determinations Committee review opened.',
     'Distressed exchange / maturity extension proposed on Halloran Logistics senior notes (ZZHLX0033031). Impacts all long and short bond positions and counterparty exposure.'),
    ('ME-003', 'Benchmark Event', 'Rate Decision / Curve Shift', 'Federal Reserve / SOFR', 'SOFR', 'USD',
     date(2026, 12, 15), datetime(2026, 12, 15, 14, 0), 'monitoring', 'Market Data & Risk',
     'FOMC policy announcement & SOFR fixing review across all USD floating-rate swaps.',
     '25 bp policy move expectation reprices all USD SOFR OIS and cross-currency swaps and updates projected floating cash flows.'),
    ('ME-004', 'Corporate Action', 'Sovereign Coupon & Tax Record', 'Federal Republic of Germany', 'ZZDBR0036081', 'EUR',
     date(2026, 12, 14), datetime(2026, 12, 14, 17, 0), 'processed', 'Corporate Actions',
     'Record-date reconciliation on Bund 2.60% 15-Aug-2036 holdings and repo collateral.',
     'Verified cum/ex entitlement across outright Bund positions and EUR repo collateral pledged/received.'),
]


def _seed_impacts(store):
    """Link each seeded market event to all matching trades currently in the database."""
    for ev in SEED_EVENTS:
        eid, etype, _, _, ref_key, ccy, _, _, _, _, _, _ = ev
        if ref_key.startswith('ZZ') or ref_key.startswith('US'):
            trades = store.q("""select t.trade_id, t.book, t.cpty_name, t.product, t.direction, t.ccy, t.notional,
                                       coalesce(v.mtm_usd, 0) mtm_usd
                                from trades t
                                join security_trades st on st.trade_id = t.trade_id
                                left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
                                where st.security_id = ? order by t.trade_id""", [TODAY, ref_key])
            # also include repos using this security as collateral
            repos = store.q("""select t.trade_id, t.book, t.cpty_name, t.product, t.direction, t.ccy, t.notional,
                                      coalesce(v.mtm_usd, 0) mtm_usd
                               from trades t left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
                               where t.collateral = ? order by t.trade_id""", [TODAY, ref_key])
            trades = trades + repos
        elif ref_key == 'SOFR':
            trades = store.q("""select t.trade_id, t.book, t.cpty_name, t.product, t.direction, t.ccy, t.notional,
                                       coalesce(v.mtm_usd, 0) mtm_usd
                                from trades t left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
                                where t.index_name like '%SOFR%' order by t.trade_id limit 12""", [TODAY])
        else:
            trades = []
        for tr in trades:
            notional = float(tr['notional'] or 0.0)
            if eid == 'ME-001':
                impact = round(notional * 0.20 * 0.0125, 2)
                note = '20% partial call at 101.25'
            elif eid == 'ME-002':
                sign = 1 if 'buy' in (tr['direction'] or '').lower() else -1
                impact = round(-sign * notional * 0.12, 2)
                note = 'Estimated -12pt restructuring mark' if sign > 0 else 'Short position (+12pt gain)'
            elif eid == 'ME-003':
                impact = round(float(tr['mtm_usd'] or 0.0) * 0.05, 2)
                note = 'SOFR curve repricing impact'
            else:
                impact = 0.0
                note = 'Collateral & entitlement reconciled'
            st_val = 'applied' if ev[8] == 'processed' else 'pending'
            store.x('insert into me_impacts values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    [eid, tr['trade_id'], tr['book'], tr['cpty_name'], tr['product'], tr['ccy'], notional, impact, st_val, note])


def init(store, reset):
    if reset:
        store.x('drop table if exists me_events')
        store.x('drop table if exists me_impacts')
    store.x("""create table if not exists me_events (
        event_id varchar, event_type varchar, subtype varchar, issuer_or_index varchar,
        ref_key varchar, ccy varchar, event_date date, sim_ts timestamp, status varchar,
        owner varchar, summary varchar, detail varchar, processed_by varchar, processed_at timestamp)""")
    store.x("""create table if not exists me_impacts (
        event_id varchar, trade_id varchar, book varchar, counterparty varchar,
        product varchar, ccy varchar, notional double, est_impact_usd double,
        status varchar, note varchar)""")
    if not store.q('select count(*) n from me_events')[0]['n']:
        for ev in SEED_EVENTS:
            store.x('insert into me_events values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null)', list(ev))
            if ev[6] == TODAY and ev[8] == 'action required':
                live.emit(store, 'market_event', f"Market event {ev[0]} ({ev[1]}): {ev[3]}",
                          sim_ts=ev[7], source='mktevents', ref_type='market_event', ref_id=ev[0])
        _seed_impacts(store)


def on_rewind(store, at):
    for ev in SEED_EVENTS:
        if ev[7] > at:
            store.x('update me_events set status = ?, processed_by = null, processed_at = null where event_id = ?', [ev[8], ev[0]])
            store.x("update me_impacts set status = 'pending' where event_id = ?", [ev[0]])


def r_list(app, a):
    st = app.store
    now = live.now(st)
    et = (a.get('type') or '').strip()
    status = (a.get('status') or '').strip()
    q = (a.get('q') or '').strip().lower()
    events = st.q('select * from me_events order by event_date desc, sim_ts desc, event_id')
    imp_agg = {r['event_id']: r for r in st.q("""select event_id, count(*) trade_count,
                                                        round(sum(abs(notional)), 2) gross_notional,
                                                        round(sum(est_impact_usd), 2) net_impact_usd
                                                 from me_impacts group by event_id""")}
    out = []
    for r in events:
        ag = imp_agg.get(r['event_id'], {})
        r['trade_count'] = ag.get('trade_count', 0)
        r['gross_notional'] = ag.get('gross_notional', 0.0)
        r['net_impact_usd'] = ag.get('net_impact_usd', 0.0)
        if et and r['event_type'] != et:
            continue
        if status and r['status'] != status:
            continue
        if q and not any(q in str(r.get(k) or '').lower() for k in ('event_id', 'event_type', 'subtype', 'issuer_or_index', 'ref_key', 'summary')):
            continue
        out.append(r)
    types = sorted({r['event_type'] for r in events})
    statuses = sorted({r['status'] for r in events})
    total_trades = sum(imp_agg.get(r['event_id'], {}).get('trade_count', 0) for r in events)
    k = dict(total=len(events),
             action_required=sum(1 for r in events if r['status'] == 'action required'),
             corporate_actions=sum(1 for r in events if r['event_type'] == 'Corporate Action'),
             credit_events=sum(1 for r in events if r['event_type'] == 'Credit Event'),
             affected_trades=total_trades,
             processed=sum(1 for r in events if r['status'] == 'processed'))
    return dict(now=now, rows=out, types=types, statuses=statuses, kpis=k)


def r_detail(app, a):
    st = app.store
    eid = a['event_id']
    ev = st.q('select * from me_events where event_id = ?', [eid])
    if not ev:
        raise KeyError(eid)
    impacts = st.q('select * from me_impacts where event_id = ? order by trade_id', [eid])
    return dict(event=ev[0], impacts=impacts)


def r_act(app, body):
    st = app.store
    now = live.now(st)
    eid = body.get('event_id')
    act = (body.get('action') or '').strip()
    user = (body.get('user') or 'ops').strip()
    ev = st.q('select * from me_events where event_id = ?', [eid])
    if not ev:
        raise KeyError(eid)
    if act == 'apply':
        st.x("update me_events set status = 'processed', processed_by = ?, processed_at = ? where event_id = ?", [user, now, eid])
        st.x("update me_impacts set status = 'applied' where event_id = ?", [eid])
        new_st = 'processed'
    elif act == 'ack':
        st.x("update me_events set status = 'monitoring', processed_by = ?, processed_at = ? where event_id = ?", [user, now, eid])
        new_st = 'monitoring'
    elif act == 'reopen':
        st.x("update me_events set status = 'action required', processed_by = null, processed_at = null where event_id = ?", [eid])
        st.x("update me_impacts set status = 'pending' where event_id = ?", [eid])
        new_st = 'action required'
    else:
        raise ValueError(f'unknown action {act}')
    live.emit(st, 'market_event', f"Market event {eid} ({ev[0]['event_type']}) marked {new_st} by {user}",
              sim_ts=now, source='mktevents', ref_type='market_event', ref_id=eid, action=True)
    return dict(ok=True, event_id=eid, status=new_st)


def r_create(app, body):
    st = app.store
    now = live.now(st)
    etype = (body.get('event_type') or 'Corporate Action').strip()
    subtype = (body.get('subtype') or 'Notice').strip()
    issuer = (body.get('issuer_or_index') or '').strip()
    ref_key = (body.get('ref_key') or '').strip()
    ccy = (body.get('ccy') or 'USD').strip().upper()
    summary = (body.get('summary') or f'{etype}: {issuer or ref_key}').strip()
    detail = (body.get('detail') or '').strip()
    if not (issuer or ref_key):
        raise ValueError('Issuer / index or security / index key is required')
    n = st.q('select count(*) n from me_events')[0]['n'] + 1
    eid = f'ME-{n:03d}'
    st.x('insert into me_events values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null)',
         [eid, etype, subtype, issuer or ref_key, ref_key or issuer, ccy, TODAY, now, 'action required', 'Operations', summary, detail])
    # match affected trades by security_id, instrument, index_name or ccy
    key = ref_key or issuer
    trades = st.q("""select distinct t.trade_id, t.book, t.cpty_name, t.product, t.ccy, t.notional
                     from trades t left join security_trades s on s.trade_id = t.trade_id
                     where s.security_id = ? or lower(t.instrument) like ? or lower(coalesce(t.index_name, '')) like ?
                     order by t.trade_id limit 25""", [key, f'%{key.lower()}%', f'%{key.lower()}%'])
    for tr in trades:
        st.x('insert into me_impacts values (?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?)',
             [eid, tr['trade_id'], tr['book'], tr['cpty_name'], tr['product'], tr['ccy'], float(tr['notional'] or 0.0), 'pending', f'Matched {key}'])
    live.emit(st, 'market_event', f"New market event {eid} ({etype}): {issuer or ref_key} ({len(trades)} trades)",
              sim_ts=now, source='mktevents', ref_type='market_event', ref_id=eid, action=True)
    return dict(ok=True, event_id=eid, trade_count=len(trades))


def exceptions(store, now):
    out = []
    for r in store.q("select * from me_events where status = 'action required'"):
        cnt = store.q('select count(*) n from me_impacts where event_id = ?', [r['event_id']])[0]['n']
        out.append(dict(source='mktevents', kind='Market event', ref_type='market_event', ref_id=r['event_id'],
                        trade_id=None, severity='high' if r['event_type'] == 'Credit Event' else 'medium',
                        opened_at=r['sim_ts'], due_at=datetime.combine(TODAY, time(17, 0)), owner=r['owner'] or 'Operations',
                        title=f"{r['event_id']} ({r['event_type']}): {r['issuer_or_index']} ({cnt} trades)",
                        detail=r['summary'], amount_usd=None, ccy=r['ccy'], screen='mktevents'))
    return out


def r_summary(app, a):
    n = app.store.q("select count(*) n from me_events where status = 'action required'")[0]['n']
    hi = app.store.q("select count(*) n from me_events where status = 'action required' and event_type = 'Credit Event'")[0]['n']
    return dict(count=n, tone='bad' if hi else ('warn' if n else 'ok'))


ROUTES = {
    'GET /api/mktevents/list': r_list,
    'GET /api/mktevents/detail': r_detail,
    'GET /api/mktevents/summary': r_summary,
    'POST /api/mktevents/act': r_act,
    'POST /api/mktevents/create': r_create,
}
