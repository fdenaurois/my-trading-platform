"""Clearing and margin (stream B): trades registered at each clearing house, pending registrations, and the daily variation
margin by clearing house and currency.

Registration, derived every time from the trades and the messages visible at the clock:
  registered  the clearing house's FIXML TrdCaptRpt (futures) or FpML clearingConfirmed (swaps) received with status Cleared,
              and its terms agree with the trade (currency, notional or contracts)
  mismatch    registered, but the terms in the message differ from the trade
  rejected    the clearing house answered with another status
  pending     no answer yet (submitted with requestClearing for swaps)
Variation margin: the clearing house statement of close D (table margin, as the CCP margin report computes it) is called at
09:00 New York on the next business day and paid by 10:00 (illustrative times). The call of today's close is shown after
17:00 as projected. Payment status: awaiting call, called (due 10:00), settled (margin status Settled after 10:00), late.

Tables: clearing_alerts (events already emitted)."""
import ast
from datetime import date, datetime, time, timedelta
from .. import live
from ..operations import settle as S

TODAY = live.LIVE_DAY
CALL_AT = time(9, 0)
PAY_BY = time(10, 0)
CLOSE_AT = time(17, 0)
REG_TYPES = ('FIXML TrdCaptRpt', 'clearingConfirmed')


def init(store, reset):
    if reset:
        store.x('drop table if exists clearing_alerts')
    store.x('create table if not exists clearing_alerts (alert_key varchar, sim_ts timestamp)')
    # the morning calls of the day (previous close), released by the clock at 09:00
    prev = S.add_bd(TODAY, -1)
    have = {r['ref_id'] for r in store.q("select ref_id from events where source = 'clearing' and kind = 'margin'")}
    for m in store.q("select * from margin where date = ? and agreement like '%house account' order by counterparty, ccy", [prev]):
        key = f"VM|{m['date']}|{m['counterparty']}|{m['ccy']}"
        if key in have:
            continue
        side = 'to receive' if m['call_amount'] > 0 else 'to pay'
        live.emit(store, 'margin', f"Variation margin call, {m['counterparty']}: {m['ccy']} {abs(m['call_amount']):,.2f} {side} (close {m['date']:%m/%d/%y})",
                  sim_ts=datetime.combine(TODAY, CALL_AT), source='clearing', ref_type='margin', ref_id=key,
                  detail={'ccp': m['counterparty'], 'ccy': m['ccy'], 'amount': m['call_amount'], 'close': str(m['date'])})


def registrations(store, now):
    hm = now.strftime('%H:%M')
    trades = store.q(f"""select t.trade_id, t.product, t.book, t.cpty_name, t.cleared_at, t.executing_cpty_id, t.trade_date, t.trade_time, t.ccy, t.notional,
                                t.instrument, t.contract, t.direction, t.source, c.name as executing
                         from trades t left join ref_counterparties c on c.cpty_id = t.executing_cpty_id
                         where t.cleared_at is not null and {live.vis_trade('t')} order by t.trade_date desc, t.trade_time desc""", [hm])
    if not trades:
        return []
    ids = [t['trade_id'] for t in trades]
    ph = ','.join('?' * len(ids))
    msgs = store.q(f"""select msg_id, trade_id, msg_type, step, direction, sender, sent_at, status, reference, ccy, amount, value_date from messages
                       where trade_id in ({ph}) and msg_type in ('FIXML TrdCaptRpt', 'clearingConfirmed', 'requestClearing') and {live.vis_ts('sent_at')}
                       order by sent_at""", ids + [now])
    by = {}
    for m in msgs:
        by.setdefault(m['trade_id'], []).append(m)
    out = []
    for t in trades:
        ms = by.get(t['trade_id'], [])
        reg = next((m for m in ms if m['msg_type'] in REG_TYPES), None)
        sub = next((m for m in ms if m['msg_type'] == 'requestClearing'), None)
        hh, mm = map(int, (t['trade_time'] or '00:00').split(':')[:2])
        booked = datetime.combine(S.todate(t['trade_date']), time(hh, mm))
        chk = []
        if reg:
            if reg['ccy'] and reg['ccy'] != t['ccy']:
                chk.append(f"currency {reg['ccy']} in the message, {t['ccy']} on the trade")
            if reg['amount'] is not None and abs(abs(reg['amount']) - abs(t['notional'])) > 0.005:
                what = 'contracts' if t['product'] == 'Future' else 'notional'
                chk.append(f"{what} {abs(reg['amount']):,.2f} in the message, {abs(t['notional']):,.2f} on the trade")
            if reg['sender'] and t['cleared_at'] and reg['sender'] != t['cleared_at']:
                chk.append(f"sent by {reg['sender']}, trade cleared at {t['cleared_at']}")
        if reg is None:
            st = 'pending'
        elif (reg['status'] or '') != 'Cleared':
            st = 'rejected'
        elif chk:
            st = 'mismatch'
        else:
            st = 'registered'
        regat = S.tots(reg['sent_at']) if reg else None
        age = int((now - booked).total_seconds() // 60) if st == 'pending' else None
        out.append(dict(trade_id=t['trade_id'], product=t['product'], book=t['book'], ccp=t['cleared_at'], executing=t['executing'],
                        instrument=t['instrument'], ccy=t['ccy'], notional=t['notional'], booked_at=booked, live=t['source'] == 'live feed' or booked.date() == TODAY,
                        status=st, checks=chk, submitted_id=sub['msg_id'] if sub else None, submitted_at=sub['sent_at'] if sub else None,
                        reg_id=reg['msg_id'] if reg else None, reg_type=reg['msg_type'] if reg else ('FIXML TrdCaptRpt' if t['product'] == 'Future' else 'clearingConfirmed'),
                        reg_at=regat, reg_ref=reg['reference'] if reg else None, minutes_to_register=int((regat - booked).total_seconds() // 60) if regat else None,
                        age_minutes=age))
    return out


def report_ids(store):
    out = {}
    for r in store.q("select report_id, date, params from reports where report_type = 'ccp_margin'"):
        try:
            p = ast.literal_eval(r['params']) if r['params'] else {}
        except Exception:
            p = {}
        out[(S.todate(r['date']), p.get('ccp'))] = r['report_id']
    return out


def vm_calls(store, now):
    from ..operations import nostro as N
    fut = {(v['ccp'], v['ccy'], v['date']): v['amount'] for v in N.expected_vm(store, date(2026, 12, 1), TODAY)}
    pre = N.ccp_prefix(store)
    ents = store.q(f"""select e.entry_id, e.end_to_end_id, e.counterparty_agent, e.ccy, e.amount, e.cdt_dbt, e.booking_date, e.msg_id from statement_entries e
                       join messages m on m.msg_id = e.msg_id where e.bank_tx_code like '%MARG%' and {live.vis_ts('m.sent_at')}""", [now])
    ent = {}
    for e in ents:
        ent[((e['counterparty_agent'] or '')[:4], e['ccy'], (e['end_to_end_id'] or '')[-8:])] = e
    reps = report_ids(store)
    rows = []
    for m in store.q("select * from margin where agreement like '%house account' and date >= ? order by date desc, counterparty, ccy", [date(2026, 12, 1)]):
        d = S.todate(m['date'])
        call_day = S.add_bd(d, 1, m['ccy'])
        call_at = datetime.combine(call_day, CALL_AT)
        pay_by = datetime.combine(call_day, PAY_BY)
        if d == TODAY:
            if now < datetime.combine(TODAY, CLOSE_AT):
                continue
            st = 'projected'
        elif now < call_at:
            st = 'awaiting call'
        elif now < pay_by:
            st = 'called'
        elif (m['status'] or '') == 'Settled':
            st = 'settled'
        else:
            st = 'late'
        f = fut.get((m['counterparty'], m['ccy'], d))
        e = ent.get((pre.get(m['counterparty'], ''), m['ccy'], d.strftime('%Y%m%d')))
        rows.append(dict(key=f"VM|{d}|{m['counterparty']}|{m['ccy']}", close=d, ccp=m['counterparty'], ccy=m['ccy'], amount=m['call_amount'],
                         direction=m['direction'], futures=f, swaps=round(m['call_amount'] - (f or 0), 2), call_at=call_at, pay_by=pay_by,
                         margin_status=m['status'], status=st, report_id=reps.get((d, m['counterparty'])),
                         nostro_entry=e['entry_id'] if e else None, nostro_amount=(e['amount'] if e['cdt_dbt'] == 'CRDT' else -e['amount']) if e else None,
                         nostro_stmt=e['msg_id'] if e else None))
    return rows


def r_list(app, a):
    st = app.store
    now = live.now(st)
    regs = registrations(st, now)
    vm = vm_calls(st, now)
    fx = S.usd_rates(st)
    today_calls = [v for v in vm if S.todate(v['call_at']) == TODAY]
    by_ccp = {}
    for r in regs:
        b = by_ccp.setdefault(r['ccp'], {'ccp': r['ccp'], 'registered': 0, 'pending': 0, 'other': 0})
        b['registered' if r['status'] == 'registered' else 'pending' if r['status'] == 'pending' else 'other'] += 1
    k = dict(registered=sum(1 for r in regs if r['status'] == 'registered'), pending=sum(1 for r in regs if r['status'] == 'pending'),
             breaks=sum(1 for r in regs if r['status'] in ('rejected', 'mismatch')), today_new=sum(1 for r in regs if S.todate(r['booked_at']) == TODAY),
             calls_today=len(today_calls), calls_received=sum(1 for v in today_calls if v['status'] != 'awaiting call'),
             vm_net_usd=round(sum(v['amount'] * (fx.get(v['ccy']) or 0) for v in today_calls if v['status'] != 'awaiting call'), 2),
             late=sum(1 for v in vm if v['status'] == 'late'))
    return dict(now=now, today=TODAY, registrations=regs, vm=vm, by_ccp=list(by_ccp.values()), kpis=k,
                times=dict(call=CALL_AT.strftime('%H:%M'), pay_by=PAY_BY.strftime('%H:%M'), close=CLOSE_AT.strftime('%H:%M')))


def r_trade(app, a):
    st = app.store
    now = live.now(st)
    r = next((x for x in registrations(st, now) if x['trade_id'] == a['id']), None)
    if r is None:
        raise KeyError(a['id'])
    r['messages'] = st.q(f"""select msg_id, msg_type, step, direction, sent_at, status, reference from messages where trade_id = ? and {live.vis_ts('sent_at')}
                             order by sent_at""", [a['id'], now])
    return r


def open_breaks(store, now):
    fx = S.usd_rates(store)
    out = []
    for r in registrations(store, now):
        base = dict(source='clearing', ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'], owner='Clearing operations', ccy=r['ccy'],
                    amount_usd=None, opened_at=r['booked_at'], due_at=r['booked_at'] + timedelta(minutes=60))
        if r['status'] == 'pending':
            sev = 'high' if r['age_minutes'] > 120 else ('medium' if r['age_minutes'] > 30 else 'low')
            out.append(dict(base, kind='pending registration', severity=sev, title=f"Pending registration at {r['ccp']}: {r['trade_id']}",
                            detail=f"{r['product']} {r['instrument']}, booked {r['booked_at']:%m/%d %H:%M}, no {r['reg_type']} after {r['age_minutes']} min."))
        elif r['status'] in ('rejected', 'mismatch'):
            out.append(dict(base, kind=f"registration {r['status']}", severity='high', title=f"Registration {r['status']} at {r['ccp']}: {r['trade_id']}",
                            detail='; '.join(r['checks']) or f"message {r['reg_id']} status is not Cleared"))
    for v in vm_calls(store, now):
        if v['status'] == 'late':
            out.append(dict(source='clearing', kind='margin call late', ref_type='margin', ref_id=v['key'], trade_id=None, severity='high',
                            opened_at=v['pay_by'], due_at=v['pay_by'], owner='Clearing operations', ccy=v['ccy'],
                            amount_usd=round(abs(v['amount']) * (fx.get(v['ccy']) or 0), 2),
                            title=f"Variation margin not settled: {v['ccp']} {v['ccy']} {abs(v['amount']):,.2f}",
                            detail=f"Close {v['close']}, called {v['call_at']:%m/%d %H:%M}, due {v['pay_by']:%H:%M}, margin status {v['margin_status']}."))
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    ex = open_breaks(app.store, live.now(app.store))
    hi = sum(1 for e in ex if e['severity'] in ('high', 'medium'))
    return dict(count=len(ex), tone='bad' if hi else ('warn' if ex else 'ok'))


_last = {}


def on_tick(store, now):
    """Emit a 'clearing' event once when a registration is still pending 30 minutes after booking."""
    k = now.strftime('%H:%M')
    if _last.get(id(store)) == k:
        return
    _last[id(store)] = k
    done = {r['alert_key'] for r in store.q('select alert_key from clearing_alerts')}
    for r in registrations(store, now):
        if r['status'] == 'pending' and r['age_minutes'] >= 30 and S.todate(r['booked_at']) == TODAY and ('pend:' + r['trade_id']) not in done:
            store.x('insert into clearing_alerts values (?, ?)', ['pend:' + r['trade_id'], now])
            live.emit(store, 'clearing', f"Registration pending at {r['ccp']} after 30 min: {r['trade_id']}",
                      sim_ts=min(now, max(r['booked_at'] + timedelta(minutes=30), live.DAY_START)), source='clearing',
                      ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'], detail={'ccp': r['ccp']})


ROUTES = {'GET /api/clearing/list': r_list, 'GET /api/clearing/trade': r_trade, 'GET /api/clearing/summary': r_summary}
