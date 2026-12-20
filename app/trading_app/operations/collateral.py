"""Collateral (stream B): exposures under each collateral agreement (counterparties with a CSA), margin calls issued and
received, agreed or disputed, and collateral held.

Exposure: the mark-to-market in USD of the uncleared derivatives (FX forwards and swaps, interest rate and cross-currency
swaps) with the counterparty, as the base computes its CSA calls (table margin). Calls are the 'Margin call' messages
(direction out: Hargrove calls; in: the counterparty calls), answered by a 'Margin call response'.
Status of a call, derived every time:
  awaiting response  no response yet
  agreed             response agrees with the full amount (or agreed by a user in this screen)
  disputed           response with another status or a different amount, or disputed by a user here (with the amount agreed)
Collateral held after a call: collateral before the call plus the agreed amount. Positive: held by Hargrove; negative: posted.

Tables: collateral_actions (agree and dispute decisions on calls received)."""
import json
from datetime import date, datetime, time, timedelta
from .. import live
from ..operations import settle as S

TODAY = live.LIVE_DAY
DER = ('FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap')
RESPONSE_DUE = timedelta(hours=2)
MTA = 250000.0


def init(store, reset):
    if reset:
        store.x('drop table if exists collateral_actions')
    store.x("""create table if not exists collateral_actions (action_id integer, call_ref varchar, action varchar, agreed_amount double,
               disputed_amount double, reason varchar, user_name varchar, sim_ts timestamp, real_ts timestamp)""")


def calls(store, now):
    msgs = store.q(f"""select msg_id, msg_type, direction, sender, receiver, sent_at, status, reference, related_ref, ccy, amount, value_date, fields_json
                       from messages where msg_type in ('Margin call', 'Margin call response') and {live.vis_ts('sent_at')} order by sent_at""", [now])
    resp = {}
    for m in msgs:
        if m['msg_type'] == 'Margin call response' and m['related_ref']:
            resp[m['related_ref']] = m                    # the latest response stands (a dispute can end in an agreement)
    marg = {(S.todate(r['date']), r['counterparty']): r for r in store.q("select * from margin where agreement like 'CSA%'")}
    acts = {}
    for a in store.q('select * from collateral_actions order by sim_ts, action_id'):
        acts.setdefault(a['call_ref'], []).append(a)
    out = []
    for m in msgs:
        if m['msg_type'] != 'Margin call':
            continue
        f = json.loads(m['fields_json'] or '{}')
        cp = f.get('counterparty') or (m['receiver'] if m['direction'] == 'out' else m['sender'])
        d = S.todate(f.get('calculation_date') or m['value_date'])
        mg = marg.get((d, cp))
        issued = m['direction'] == 'out'
        sign = 1 if issued else -1                       # + Hargrove receives collateral, - Hargrove delivers
        amt = abs(m['amount'] or 0)
        r = resp.get(m['reference'])
        hist = acts.get(m['reference'], [])
        last = hist[-1] if hist else None
        sent = S.tots(m['sent_at'])
        chk = []
        if mg and abs(abs(mg['call_amount']) - amt) > S.TOL:
            chk.append(f"call amount {amt:,.2f} differs from the margin calculation {abs(mg['call_amount']):,.2f}")
        if mg and ((mg['call_amount'] > 0) != issued):
            chk.append(f"direction differs from the margin calculation ({mg['direction']})")
        if f.get('exposure') is not None and f.get('collateral_before') is not None:
            calc = abs(f['exposure'] - f['collateral_before'])
            if abs(calc - amt) > S.TOL:
                chk.append(f"call amount {amt:,.2f} differs from exposure less collateral held {calc:,.2f}")
        agreed_amt, disputed_amt, by = None, None, None
        if last is not None and (r is None or S.tots(last['sim_ts']) <= S.tots(r['sent_at']) or not issued):
            if last['action'] == 'agree':
                st, agreed_amt, by = 'agreed', amt, f"agreed by {last['user_name']}"
            else:
                st, agreed_amt, disputed_amt, by = 'disputed', last['agreed_amount'], last['disputed_amount'], f"disputed by {last['user_name']}"
        elif r is not None:
            ramt = abs(r['amount'] or 0)
            rf = json.loads(r['fields_json'] or '{}')
            if (r['status'] or '') == 'Agreed' and abs(ramt - amt) <= S.TOL:
                st, agreed_amt = 'agreed', amt
            else:
                st = 'disputed'
                agreed_amt = ramt if (r['status'] or '') in ('Agreed', 'Partially agreed', 'Disputed') else 0.0
                disputed_amt = round(amt - agreed_amt, 2)
            by = f"response {r['msg_id']}" + (f" ({rf.get('response')})" if rf.get('response') else '')
        else:
            st = 'awaiting response'
        due = sent + RESPONSE_DUE
        overdue = st == 'awaiting response' and now > due
        held_before = f.get('collateral_before', mg['collateral_before'] if mg else None)
        held_after = round(held_before + sign * agreed_amt, 2) if (held_before is not None and agreed_amt is not None) else None
        out.append(dict(call_ref=m['reference'], msg_id=m['msg_id'], response_id=r['msg_id'] if r else None, date=d, counterparty=cp,
                        agreement=f.get('agreement') or (mg['agreement'] if mg else ''), issued=issued, side='issued' if issued else 'received',
                        sent_at=sent, ccy=m['ccy'], amount=amt, signed=sign * amt, exposure=f.get('exposure'), collateral_before=held_before,
                        status=st, overdue=overdue, due_at=due, agreed_amount=agreed_amt, disputed_amount=disputed_amt, decided_by=by,
                        collateral_after=held_after, checks=chk, history=hist, eligible=f.get('eligible'),
                        can_agree=(not issued) and st in ('awaiting response', 'disputed'), can_dispute=(not issued) and st == 'awaiting response'))
    out.sort(key=lambda c: (str(c['sent_at']), c['counterparty']), reverse=True)
    return out


def agreements(store, now, cl):
    cps = store.q("select cpty_id, name, type from ref_counterparties where csa = 'Yes' order by name")
    hm = now.strftime('%H:%M')
    calc = TODAY if now >= datetime.combine(TODAY, time(9, 30)) else S.add_bd(TODAY, -1)
    ph = ','.join('?' * len(DER))
    exp = {r['cpty_name']: r for r in store.q(f"""select t.cpty_name, round(sum(v.mtm_usd), 2) e, count(*) n from valuations v join trades t on t.trade_id = v.trade_id
                                                  where v.date = ? and t.product in ({ph}) and t.cleared_at is null and {live.vis_trade('t')} group by 1""",
                                               [calc] + list(DER) + [hm])}
    init_ = {r['cpty_name']: r['e'] for r in store.q(f"""select t.cpty_name, round(sum(v.mtm_usd), 2) e from valuations v join trades t on t.trade_id = v.trade_id
                                                        where v.date = ? and t.product in ({ph}) and t.trade_date <= ? group by 1""",
                                                     [date(2026, 11, 30)] + list(DER) + [date(2026, 11, 30)])}
    out = []
    for c in cps:
        mine = [x for x in cl if x['counterparty'] == c['name']]
        held = init_.get(c['name'], 0.0)
        last = None
        for x in sorted(mine, key=lambda x: str(x['sent_at'])):
            if x['collateral_after'] is not None:
                held = x['collateral_after']
            elif x['collateral_before'] is not None:
                held = x['collateral_before']
            last = x
        e = exp.get(c['name'], {}).get('e', 0.0) if c['name'] in exp else 0.0
        req = round(e - held, 2)
        out.append(dict(cpty_id=c['cpty_id'], counterparty=c['name'], type=c['type'], agreement=f"CSA {c['name']}, VM, threshold 0, MTA USD 250,000",
                        exposure=e, exposure_date=calc, trades=exp.get(c['name'], {}).get('n', 0), held=round(held, 2),
                        required=req, above_mta=abs(req) >= MTA, last_call=last['call_ref'] if last else None,
                        last_status=last['status'] if last else None, open_calls=sum(1 for x in mine if x['status'] in ('awaiting response', 'disputed'))))
    return out


def r_list(app, a):
    st = app.store
    now = live.now(st)
    cl = calls(st, now)
    ag = agreements(st, now, cl)
    today = [c for c in cl if S.todate(c['sent_at']) == TODAY]
    k = dict(agreements=len(ag), exposure=round(sum(x['exposure'] for x in ag), 2), held=round(sum(x['held'] for x in ag), 2),
             calls_today=len(today), issued_today=sum(1 for c in today if c['issued']), received_today=sum(1 for c in today if not c['issued']),
             awaiting=sum(1 for c in cl if c['status'] == 'awaiting response'), disputed=sum(1 for c in cl if c['status'] == 'disputed'),
             disputed_amount=round(sum(c['disputed_amount'] or 0 for c in cl if c['status'] == 'disputed'), 2))
    return dict(now=now, today=TODAY, calls=cl, agreements=ag, kpis=k, mta=MTA)


def _find(store, now, ref):
    c = next((x for x in calls(store, now) if x['call_ref'] == ref), None)
    if c is None:
        raise KeyError(ref)
    return c


def r_call(app, a):
    st = app.store
    return _find(st, live.now(st), a['id'])


def r_agree(app, b):
    st = app.store
    now = live.now(st)
    c = _find(st, now, b.get('id'))
    if not c['can_agree']:
        raise ValueError(f"call {c['call_ref']} cannot be agreed here (status {c['status']}, {c['side']})")
    user = (b.get('user') or 'Collateral analyst').strip()
    aid = st.q('select coalesce(max(action_id), 0) + 1 n from collateral_actions')[0]['n']
    st.x('insert into collateral_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [aid, c['call_ref'], 'agree', c['amount'], 0.0, b.get('reason') or '', user, now, datetime.now()])
    live.emit(st, 'collateral', f"Margin call agreed: {c['counterparty']} USD {c['amount']:,.2f}", sim_ts=now, source='collateral', ref_type='message',
              ref_id=c['msg_id'], detail={'call': c['call_ref'], 'user': user})
    return dict(ok=True)


def r_dispute(app, b):
    st = app.store
    now = live.now(st)
    c = _find(st, now, b.get('id'))
    if not c['can_dispute']:
        raise ValueError(f"call {c['call_ref']} cannot be disputed here (status {c['status']}, {c['side']})")
    try:
        disputed = round(float(b.get('amount')), 2)
    except (TypeError, ValueError):
        raise ValueError('give the disputed amount')
    if disputed <= 0 or disputed > c['amount'] + S.TOL:
        raise ValueError(f"the disputed amount must be between 0 and {c['amount']:,.2f}")
    user = (b.get('user') or 'Collateral analyst').strip()
    aid = st.q('select coalesce(max(action_id), 0) + 1 n from collateral_actions')[0]['n']
    st.x('insert into collateral_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)',
         [aid, c['call_ref'], 'dispute', round(c['amount'] - disputed, 2), disputed, b.get('reason') or '', user, now, datetime.now()])
    live.emit(st, 'collateral', f"Margin call disputed: {c['counterparty']} USD {disputed:,.2f} of {c['amount']:,.2f}", sim_ts=now, source='collateral',
              ref_type='message', ref_id=c['msg_id'], detail={'call': c['call_ref'], 'user': user, 'disputed': disputed, 'reason': b.get('reason') or ''})
    return dict(ok=True)


def open_breaks(store, now):
    out = []
    for c in calls(store, now):
        base = dict(source='collateral', ref_type='message', ref_id=c['msg_id'], trade_id=None, owner='Collateral management', ccy=c['ccy'],
                    opened_at=c['sent_at'], due_at=c['due_at'])
        if c['status'] == 'disputed':
            out.append(dict(base, kind='disputed margin call', severity='high', amount_usd=c['disputed_amount'],
                            title=f"Disputed margin call, {c['counterparty']}: USD {c['disputed_amount'] or 0:,.2f}",
                            detail=f"Call {c['call_ref']} ({c['side']}) USD {c['amount']:,.2f}, agreed {c['agreed_amount'] or 0:,.2f}; {c['decided_by']}."))
        elif c['overdue']:
            out.append(dict(base, kind='margin call unanswered', severity='medium', amount_usd=c['amount'],
                            title=f"Margin call without response, {c['counterparty']}: USD {c['amount']:,.2f}",
                            detail=f"Call {c['call_ref']} ({c['side']}) sent {c['sent_at']:%m/%d %H:%M}, response due {c['due_at']:%H:%M}."))
        if c['checks']:
            out.append(dict(base, kind='margin call mismatch', severity='medium', amount_usd=c['amount'],
                            title=f"Margin call differs from the calculation, {c['counterparty']}", detail='; '.join(c['checks']) + '.'))
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    ex = open_breaks(app.store, live.now(app.store))
    return dict(count=len(ex), tone='bad' if any(e['severity'] == 'high' for e in ex) else ('warn' if ex else 'ok'))


ROUTES = {'GET /api/collateral/list': r_list, 'GET /api/collateral/call': r_call, 'GET /api/collateral/summary': r_summary,
          'POST /api/collateral/agree': r_agree, 'POST /api/collateral/dispute': r_dispute}
