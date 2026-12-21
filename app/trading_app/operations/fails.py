"""Securities settlement fails (stream B): bond and repo deliveries instructed with sese.023 and confirmed with sese.025, by
intended settlement date.

Status, derived every time from the messages visible at the clock:
  pending   instructed, not yet settled, the settlement cut-off of the intended settlement date not passed
  settled   sese.025 received with status Settled (on the intended date, or later: settled late, with the days it failed)
  failed    no sese.025 by the cut-off of the intended settlement date
  cancelled a sese.020 cancellation refers to the instruction: it was sent again from its fail case
Days failing: business days from the intended settlement date to today (or to the actual settlement date).
For EUR securities (settled in T2S, under the EU settlement discipline regime) an indicative cash penalty per business day
failing: the settlement value times a daily rate from the illustrative table RATES below (not the official parameters).
The failing party is taken to be the delivering party: a fail on our delivery is a penalty payable, on our receipt receivable.

Tables: fails_alerts (events already emitted)."""
import json
from datetime import date, datetime, time, timedelta
from .. import live
from ..operations import settle as S

TODAY = live.LIVE_DAY
# settlement cut-offs by place of settlement, New York time (illustrative)
PLACE_CUTOFF = {'FRNYUS33': (time(15, 15), 'Fedwire Securities, 15:15 New York'),
                'DTCYUS33': (time(15, 30), 'DTC, 15:30 New York'),
                'DAKVDEFF': (time(10, 0), 'Clearstream Banking Frankfurt (T2S), 16:00 Frankfurt'),
                'MGTCBEBE': (time(10, 0), 'Euroclear Bank, 16:00 Brussels'),
                'SICVFRPP': (time(10, 0), 'Euroclear France (T2S), 16:00 Paris')}
DEFAULT_CUTOFF = {'USD': (time(15, 15), 'USD default, 15:15 New York'), 'EUR': (time(10, 0), 'EUR default (T2S), 16:00 CET')}
# illustrative daily penalty rates, in basis points of the settlement value per business day failing
RATES = [{'asset': 'Sovereign bonds', 'bp': 0.10}, {'asset': 'Other bonds', 'bp': 0.20}, {'asset': 'Repo collateral (sovereign)', 'bp': 0.10}]


def init(store, reset):
    if reset:
        store.x('drop table if exists fails_alerts')
    store.x('create table if not exists fails_alerts (alert_key varchar, sim_ts timestamp)')


def sovereign(issuer):
    s = (issuer or '').lower()
    return any(w in s for w in ('treasury', 'republic', 'bundes', 'kingdom', 'government'))


def items(store, now):
    hm = now.strftime('%H:%M')
    ins = store.q(f"""select m.msg_id, m.trade_id, m.step, m.sent_at, m.status, m.reference, m.ccy, m.amount, m.value_date, m.end_to_end_id, m.account,
                             m.account_agent, m.cpty_agent, m.fields_json, t.product, t.book, t.cpty_name, t.security_id, t.collateral,
                             coalesce(s1.issuer, s2.issuer) issuer, coalesce(s1.name, s2.name) sec_name
                      from messages m join trades t on t.trade_id = m.trade_id
                      left join ref_securities s1 on s1.security_id = t.security_id left join ref_securities s2 on s2.security_id = t.collateral
                      where m.msg_type like 'sese.023%' and {live.vis_ts('m.sent_at')} and {live.vis_trade('t')}""", [now, hm])
    conf = {}
    for c in store.q(f"""select msg_id, related_ref, sent_at, status, amount, value_date from messages where msg_type like 'sese.025%' and {live.vis_ts('sent_at')}
                         order by sent_at""", [now]):
        if c['related_ref']:
            conf.setdefault(c['related_ref'], []).append(c)
    cancelled = {c['related_ref'] for c in store.q(f"select related_ref from messages where msg_type like 'sese.020%' and {live.vis_ts('sent_at')}", [now])}
    out = []
    for m in ins:
        f = json.loads(m['fields_json'] or '{}')
        isd = S.todate(m['value_date'])
        place = f.get('place') or m['account_agent']
        ct, clab = PLACE_CUTOFF.get(place) or DEFAULT_CUTOFF.get(m['ccy'], DEFAULT_CUTOFF['USD'])
        cutoff = datetime.combine(isd, ct)
        cs = conf.get(m['reference'], [])
        ok = next((c for c in cs if (c['status'] or '') == 'Settled'), None)
        other = next((c for c in cs if (c['status'] or '') != 'Settled'), None)
        deliver = (f.get('movement') or '') == 'DELI'
        if ok:
            sd = S.todate(ok['sent_at'])
            st = 'settled'
            days = S.bdays(isd, sd, m['ccy']) if sd > isd else 0
        elif m['reference'] in cancelled:
            st = 'cancelled'                              # cancelled and sent again from its fail case (fails_day.py)
            days = 0
        elif now >= cutoff or isd < TODAY:
            st = 'failed'
            days = S.bdays(isd, TODAY, m['ccy']) + (1 if (S.is_bd(TODAY, m['ccy']) and now >= datetime.combine(TODAY, ct)) else 0)
        else:
            st = 'pending'
            days = 0
        late = st == 'settled' and days > 0
        chk = []
        if ok and ok['amount'] is not None and m['amount'] is not None and abs(abs(ok['amount']) - abs(m['amount'])) > S.TOL:
            chk.append(f"confirmed amount {abs(ok['amount']):,.2f} differs from the instruction {abs(m['amount']):,.2f}")
        sov = sovereign(m['issuer'])
        rate = None
        if m['ccy'] == 'EUR':
            rate = RATES[2]['bp'] if m['product'] == 'Repo' else (RATES[0]['bp'] if sov else RATES[1]['bp'])
        pen_day = round(abs(m['amount'] or 0) * rate / 10000, 2) if rate is not None else None
        penalty = round(pen_day * days, 2) if (pen_day is not None and days) else (0.0 if pen_day is not None else None)
        out.append(dict(msg_id=m['msg_id'], trade_id=m['trade_id'], step=m['step'], leg=f.get('leg') or ('delivery' if m['product'] != 'Repo' else ''),
                        product=m['product'], book=m['book'], counterparty=m['cpty_name'], isin=f.get('isin') or m['security_id'] or m['collateral'],
                        security=f.get('security') or m['sec_name'], sovereign=sov, movement='deliver' if deliver else 'receive',
                        face=f.get('face') or f.get('principal'), ccy=m['ccy'], amount=m['amount'], isd=isd, place=place,
                        place_name=f.get('place_name') or place, cutoff=cutoff, cutoff_label=clab, instructed_at=m['sent_at'], reference=m['reference'],
                        status=st, late=late, days_failing=days, settled_id=ok['msg_id'] if ok else None, settled_at=ok['sent_at'] if ok else None,
                        other_id=other['msg_id'] if other else None, other_status=other['status'] if other else None, checks=chk,
                        rate_bp=rate, penalty_per_day=pen_day, penalty=penalty,
                        penalty_side=(None if rate is None else ('payable' if deliver else 'receivable'))))
    out.sort(key=lambda r: (str(r['isd']), r['trade_id'], r['msg_id']), reverse=True)
    return out


def _cases(store, its, now):
    try:                                                # the case, cause and priority of each fail (fails_day.py)
        from . import fails_day as FD
        FD.overlay(store, its, now)
    except Exception:
        import traceback
        traceback.print_exc()


def r_list(app, a):
    st = app.store
    now = live.now(st)
    it = items(st, now)
    _cases(st, it, now)
    fx = S.usd_rates(st)
    fails = [r for r in it if r['status'] == 'failed']
    k = dict(due_today=sum(1 for r in it if r['isd'] == TODAY), pending=sum(1 for r in it if r['status'] == 'pending'),
             failed=len(fails), settled_late=sum(1 for r in it if r['late']),
             failing_usd=round(sum(abs(r['amount'] or 0) * (fx.get(r['ccy']) or 0) for r in fails), 2),
             penalty_payable_eur=round(sum(r['penalty'] or 0 for r in it if r['penalty_side'] == 'payable' and (r['status'] == 'failed' or r['late'])), 2),
             penalty_receivable_eur=round(sum(r['penalty'] or 0 for r in it if r['penalty_side'] == 'receivable' and (r['status'] == 'failed' or r['late'])), 2))
    cut = [dict(place=p, ny=v[0].strftime('%H:%M'), label=v[1]) for p, v in PLACE_CUTOFF.items()]
    return dict(now=now, today=TODAY, items=it, kpis=k, rates=RATES, cutoffs=cut,
                note='Indicative penalties only: illustrative rates, not the official parameters of the EU settlement discipline regime.')


def r_item(app, a):
    st = app.store
    now = live.now(st)
    r = next((x for x in items(st, now) if x['msg_id'] == a['id']), None)
    if r is None:
        raise KeyError(a['id'])
    _cases(st, [r], now)
    r['messages'] = st.q(f"""select msg_id, msg_type, step, direction, sent_at, status, reference, related_ref from messages
                             where trade_id = ? and msg_type like 'sese%' and {live.vis_ts('sent_at')} order by sent_at""", [r['trade_id'], now])
    return r


def open_breaks(store, now):
    fx = S.usd_rates(store)
    out = []
    for r in items(store, now):
        if r['status'] != 'failed':
            continue
        sev = 'high' if r['days_failing'] >= 2 or r['isd'] < TODAY else 'medium'
        pen = f" Indicative penalty EUR {r['penalty']:,.2f} {r['penalty_side']}." if r['penalty'] else ''
        out.append(dict(source='fails', kind='securities fail', ref_type='message', ref_id=r['msg_id'], trade_id=r['trade_id'], severity=sev,
                        opened_at=r['cutoff'], due_at=r['cutoff'] + timedelta(days=1), owner='Securities settlement',
                        amount_usd=round(abs(r['amount'] or 0) * (fx.get(r['ccy']) or 0), 2), ccy=r['ccy'],
                        title=f"Securities fail: {r['trade_id']} {r['step'].lower()}, {r['days_failing']} day(s)",
                        detail=f"{r['movement'].capitalize()} {r['isin']} against {r['ccy']} {abs(r['amount'] or 0):,.2f} with {r['counterparty']}, "
                               f"intended {r['isd']}, no sese.025 by {r['cutoff_label']}." + pen))
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    ex = open_breaks(app.store, live.now(app.store))
    return dict(count=len(ex), tone='bad' if ex else 'ok')


_last = {}


def on_tick(store, now):
    """Emit a 'fail' event once for each instruction that passes its cut-off today without confirmation."""
    k = now.strftime('%H:%M')
    if _last.get(id(store)) == k:
        return
    _last[id(store)] = k
    done = {r['alert_key'] for r in store.q('select alert_key from fails_alerts')}
    for r in items(store, now):
        if r['status'] == 'failed' and r['isd'] == TODAY and ('fail:' + r['msg_id']) not in done:
            store.x('insert into fails_alerts values (?, ?)', ['fail:' + r['msg_id'], now])
            live.emit(store, 'fail', f"Securities settlement failed: {r['trade_id']} {r['step'].lower()} ({r['isin']})", sim_ts=min(now, max(r['cutoff'], live.DAY_START)),
                      source='fails', ref_type='message', ref_id=r['msg_id'], trade_id=r['trade_id'], detail={'cutoff': r['cutoff_label']})


ROUTES = {'GET /api/fails/list': r_list, 'GET /api/fails/item': r_item, 'GET /api/fails/summary': r_summary}
