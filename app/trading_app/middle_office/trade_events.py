"""Trade events (option exercises/expiries, trade nettings/compressions, expiries, early terminations, novations)
and additional trade cash flows (swap upfront premiums, structuring/termination fees).

Tables: te_events (event_id, event_type, trade_ids, primary_trade_id, counterparty, ccy, notional, cash_impact,
        event_date, sim_ts, status, owner, summary, detail, actioned_by, actioned_at)."""
from datetime import date, datetime, time
from .. import live

TODAY = live.LIVE_DAY

SEED = [
    ('TE-001', 'Option Exercise', 'FXFW2612010001', 'FXFW2612010001', 'Tamsin Partners LLP', 'EUR', 12_000_000.0, 62_500.0,
     date(2026, 12, 15), datetime(2026, 12, 15, 10, 0), 'executed', 'FX Options Desk',
     'EUR/USD call exercised into spot-settling FX forward (EUR 12m); option premium USD 62,500 settled.',
     'Client exercised 10:00 NY cut option on EUR 12m vs USD; delivery booked as FXFW2612010001 with upfront premium cash flow.'),
    ('TE-002', 'Trade Netting', 'IRS2612010001, IRS2612010002', 'IRS2612010001', 'LCH SwapClear', 'USD', 85_000_000.0, 0.0,
     date(2026, 12, 15), datetime(2026, 12, 15, 11, 30), 'pending review', 'Rates Ops',
     'Multilateral compression / netting cycle: USD 50m pay fixed vs USD 35m receive fixed -> net USD 15m residual.',
     'Both 5Y USD SOFR swaps clear at LCH SwapClear with identical maturity and index. Executing netting compresses gross notional by USD 70m.'),
    ('TE-003', 'Early Termination', 'FXFW2612020001', 'FXFW2612020001', 'Ellery Sovereign Fund', 'GBP', 9_000_000.0, 8_500.0,
     date(2026, 12, 15), datetime(2026, 12, 15, 14, 0), 'scheduled', 'FX Operations',
     'Bilateral early unwind requested ahead of 18 Dec maturity; termination fee USD 8,500 agreed.',
     'Counterparty requested early close-out on GBP 9m forward; unwind settlement and fee flow booked on trade.'),
    ('TE-004', 'Upfront Premium Settlement', 'IRS2611100001', 'IRS2611100001', 'Ashcombe Capital LP', 'USD', 75_000_000.0, -2_300_000.0,
     date(2026, 11, 12), datetime(2026, 11, 12, 9, 0), 'executed', 'Rates Settlements',
     'Off-market 5.25% fixed coupon offset by upfront swap premium paid on effective date.',
     'Fixed rate exceeds par swap rate; upfront swap premium cash flow offsets the discounted future coupon differential.'),
    ('TE-005', 'Upfront Premium & Fee', 'IRS2612040001', 'IRS2612040001', 'Granberry Global Fund', 'USD', 60_000_000.0, 2_750_000.0,
     date(2026, 12, 8), datetime(2026, 12, 8, 9, 30), 'executed', 'Rates Settlements',
     'Off-market 4.00% fixed coupon offset by upfront swap premium received plus USD 15k structuring fee.',
     'Additional cash flows attached to IRS2612040001: upfront swap premium + structuring fee on effective date.'),
    ('TE-006', 'Trade Expiry', 'REPO2612070001', 'REPO2612070001', 'Banque Vernoux', 'EUR', 30_000_000.0, -30_014_583.33,
     date(2026, 12, 14), datetime(2026, 12, 14, 16, 0), 'executed', 'Repo Desk',
     'Term EUR repo matured on 14 Dec; principal and repo interest settled and Bund collateral returned.',
     'Closing leg cash and collateral return completed via T2 / Clearstream.'),
    ('TE-007', 'Option Expiry', 'FXSW261028001', 'FXSW261028001', 'Granberry Global Fund', 'EUR', 10_000_000.0, 0.0,
     date(2026, 12, 15), datetime(2026, 12, 15, 15, 0), 'scheduled', 'FX Options Desk',
     'Linked collar option expiry check at 10:00 NY cut (out-of-the-money, expected to expire worthless).',
     'Monitor spot fix against strike; if unexercised at cut-off, mark expired and release option margin.'),
]


def init(store, reset):
    if reset:
        store.x('drop table if exists te_events')
    store.x("""create table if not exists te_events (
        event_id varchar, event_type varchar, trade_ids varchar, primary_trade_id varchar,
        counterparty varchar, ccy varchar, notional double, cash_impact double,
        event_date date, sim_ts timestamp, status varchar, owner varchar,
        summary varchar, detail varchar, actioned_by varchar, actioned_at timestamp)""")
    if not store.q('select count(*) n from te_events')[0]['n']:
        for row in SEED:
            store.x('insert into te_events values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null)', list(row))
            if row[8] == TODAY and row[10] in ('scheduled', 'pending review'):
                live.emit(store, 'trade_event', f"Trade event {row[0]} ({row[1]}): {row[3]}",
                          sim_ts=row[9], source='tradeevents', ref_type='trade_event', ref_id=row[0], trade_id=row[3])


def on_rewind(store, at):
    store.x('delete from te_events where sim_ts > ? and event_id not in (select event_id from te_events where event_id like ?)', [at, 'TE-00%'])
    for row in SEED:
        if row[9] > at:
            store.x('update te_events set status = ?, actioned_by = null, actioned_at = null where event_id = ?', [row[10], row[0]])


def r_list(app, a):
    st = app.store
    now = live.now(st)
    et = (a.get('type') or '').strip()
    status = (a.get('status') or '').strip()
    q = (a.get('q') or '').strip().lower()
    rows = st.q('select * from te_events order by event_date desc, sim_ts desc, event_id')
    out = []
    for r in rows:
        if et and r['event_type'] != et:
            continue
        if status and r['status'] != status:
            continue
        if q and not any(q in str(r.get(k) or '').lower() for k in ('event_id', 'event_type', 'trade_ids', 'counterparty', 'summary')):
            continue
        r['trades'] = [x.strip() for x in (r['trade_ids'] or '').split(',') if x.strip()]
        out.append(r)
    types = sorted({r['event_type'] for r in rows})
    statuses = sorted({r['status'] for r in rows})
    k = dict(total=len(rows),
             pending=sum(1 for r in rows if r['status'] in ('scheduled', 'pending review')),
             executed=sum(1 for r in rows if r['status'] == 'executed'),
             netting=sum(1 for r in rows if r['event_type'] == 'Trade Netting'),
             options=sum(1 for r in rows if 'Option' in r['event_type']),
             today=sum(1 for r in rows if str(r['event_date']) == str(TODAY)))
    return dict(now=now, rows=out, types=types, statuses=statuses, kpis=k)


def _trade_status_for(event_type, action):
    if action == 'expire':
        return 'Expired'
    if action == 'execute':
        return {
            'Early Termination': 'Terminated',
            'Trade Expiry': 'Matured',
            'Option Expiry': 'Expired',
            'Trade Netting': 'Compressed',
            'Option Exercise': 'Exercised',
            'Novation': 'Novated',
        }.get(event_type)
    return None


def _apply_trade_status(store, trade_ids, event_date, new_trade_status, restore=False):
    for tid in trade_ids:
        if restore:
            tr = store.q('select maturity from trades where trade_id = ?', [tid])
            st_val = 'Matured' if (tr and tr[0].get('maturity') and tr[0]['maturity'] <= TODAY) else 'Live'
            store.x('update blotter_values set status = ? where trade_id = ? and date >= ?', [st_val, tid, event_date])
            store.x('update trades set status_at_obs = ? where trade_id = ?', [st_val, tid])
        elif new_trade_status:
            store.x('update blotter_values set status = ? where trade_id = ? and date >= ?', [new_trade_status, tid, event_date])
            store.x('update trades set status_at_obs = ? where trade_id = ?', [new_trade_status, tid])


def r_act(app, body):
    st = app.store
    now = live.now(st)
    eid = body.get('event_id')
    act = (body.get('action') or '').strip()
    user = (body.get('user') or 'ops').strip()
    r = st.q('select * from te_events where event_id = ?', [eid])
    if not r:
        raise KeyError(eid)
    ev = r[0]
    new_st = {'execute': 'executed', 'expire': 'expired', 'cancel': 'cancelled', 'reopen': 'pending review'}.get(act)
    if not new_st:
        raise ValueError(f'unknown action {act}')
    st.x('update te_events set status = ?, actioned_by = ?, actioned_at = ? where event_id = ?', [new_st, user, now, eid])
    tids = [x.strip() for x in (ev['trade_ids'] or '').split(',') if x.strip()]
    ev_date = ev['event_date'] or TODAY
    trade_st = _trade_status_for(ev['event_type'], act)
    if act in ('reopen', 'cancel'):
        _apply_trade_status(st, tids, ev_date, None, restore=True)
    elif trade_st:
        _apply_trade_status(st, tids, ev_date, trade_st, restore=False)
    live.emit(st, 'trade_event', f"Trade event {eid} ({ev['event_type']}) marked {new_st} by {user}",
              sim_ts=now, source='tradeevents', ref_type='trade_event', ref_id=eid, trade_id=ev['primary_trade_id'], action=True)
    return dict(ok=True, event_id=eid, status=new_st, trade_status=trade_st, trades=tids)


def r_create(app, body):
    st = app.store
    now = live.now(st)
    etype = (body.get('event_type') or 'Option Exercise').strip()
    tids = [x.strip() for x in (body.get('trade_ids') or '').split(',') if x.strip()]
    if not tids:
        raise ValueError('At least one trade ID is required')
    t0 = st.q('select trade_id, cpty_name, ccy, notional from trades where trade_id = ?', [tids[0]])
    cpty = (body.get('counterparty') or (t0[0]['cpty_name'] if t0 else '') or 'Unknown').strip()
    ccy = (body.get('ccy') or (t0[0]['ccy'] if t0 else 'USD')).strip().upper()
    notional = float(body.get('notional') or (abs(t0[0]['notional']) if t0 else 0.0))
    cash = float(body.get('cash_impact') or 0.0)
    ev_date = date.fromisoformat(body.get('event_date') or str(TODAY))
    summary = (body.get('summary') or f'{etype} on {", ".join(tids)}').strip()
    detail = (body.get('detail') or '').strip()
    n = st.q('select count(*) n from te_events')[0]['n'] + 1
    eid = f'TE-{n:03d}'
    st.x('insert into te_events values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null)',
         [eid, etype, ', '.join(tids), tids[0], cpty, ccy, notional, cash, ev_date, now, 'pending review', 'Operations', summary, detail])
    live.emit(st, 'trade_event', f"New trade event {eid} ({etype}): {', '.join(tids)}",
              sim_ts=now, source='tradeevents', ref_type='trade_event', ref_id=eid, trade_id=tids[0], action=True)
    return dict(ok=True, event_id=eid)


def r_add_flow(app, body):
    """Add an additional cash flow (e.g. swap premium, upfront fee, termination fee) to an existing trade."""
    st = app.store
    now = live.now(st)
    tid = (body.get('trade_id') or '').strip()
    if not tid:
        raise ValueError('trade_id is required')
    tr = st.q('select trade_id, ccy from trades where trade_id = ?', [tid])
    if not tr:
        raise KeyError(tid)
    kind = (body.get('kind') or 'premium').strip().lower()
    if kind not in ('premium', 'upfront', 'fee'):
        raise ValueError('kind must be premium, upfront or fee')
    pay_date = date.fromisoformat(body.get('pay_date') or str(TODAY))
    ccy = (body.get('ccy') or tr[0]['ccy'] or 'USD').strip().upper()
    amount = round(float(body.get('amount')), 2)
    if amount == 0:
        raise ValueError('amount must be non-zero')
    n = st.q('select count(*) n from flows where trade_id = ?', [tid])[0]['n'] + 1
    fid = f'{tid}-F{n:03d}'
    while st.q('select 1 from flows where flow_id = ?', [fid]):
        n += 1
        fid = f'{tid}-F{n:03d}'
    state = 'settled' if pay_date <= TODAY else 'known'
    st.x("""insert into flows (flow_id, trade_id, leg, kind, pay_date, ccy, period_start, period_end,
            fixing_date, index, notional, rate_pct, spread_pct, day_count, amount, state_at_obs)
            values (?, ?, ?, ?, ?, ?, null, null, null, null, null, null, null, null, ?, ?)""",
         [fid, tid, kind, kind, pay_date, ccy, amount, state])
    live.emit(st, 'amend', f"Additional cash flow {fid} ({kind}) {ccy} {amount:,.2f} added to {tid}",
              sim_ts=now, source='tradeevents', ref_type='trade', ref_id=tid, trade_id=tid, action=True)
    return dict(ok=True, flow_id=fid, trade_id=tid, kind=kind, pay_date=str(pay_date), ccy=ccy, amount=amount)


def exceptions(store, now):
    out = []
    for r in store.q("select * from te_events where status = 'pending review'"):
        out.append(dict(source='tradeevents', kind='Trade event pending', ref_type='trade_event', ref_id=r['event_id'],
                        trade_id=r['primary_trade_id'], severity='medium', opened_at=r['sim_ts'],
                        due_at=datetime.combine(TODAY, time(17, 0)), owner=r['owner'] or 'Operations',
                        title=f"{r['event_id']} ({r['event_type']}): {r['trade_ids']}", detail=r['summary'],
                        amount_usd=abs(r['cash_impact'] or 0.0), ccy=r['ccy'], screen='tradeevents'))
    return out


def r_summary(app, a):
    n = app.store.q("select count(*) n from te_events where status in ('pending review', 'scheduled')")[0]['n']
    return dict(count=n, tone='warn' if n else 'ok')


ROUTES = {
    'GET /api/tradeevents/list': r_list,
    'GET /api/tradeevents/summary': r_summary,
    'POST /api/tradeevents/act': r_act,
    'POST /api/tradeevents/create': r_create,
    'POST /api/flows/add': r_add_flow,
}
