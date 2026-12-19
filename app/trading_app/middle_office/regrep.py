"""Regulatory reporting (stream C): each reportable trade, its submission and acknowledgement in `messages`, the deadline,
and a field check of the report against the trade.

Which trades report where (derived from the trade, or from `trade_reports.regime` when the row exists):
  FX forwards and swaps, IRS, cross-currency swaps: book in New York -> CFTC Part 45 (DTCC DDR), London -> UK EMIR
  (auth.030 to DTCC GTR UK, status advice auth.031), Toronto -> CSA (Canada) (Part 45 message to DTCC DDR Canada).
  USD bonds -> FINRA TRACE (FIX 35=AE, acknowledgement 35=AR). EUR bonds -> UK MiFIR transaction report (auth.016 to the ARM,
  ARM acknowledgement). FX spot, repo and listed futures: no trade report in this model.
Deadlines: CFTC Part 45 and CSA end of the next business day (US or Canadian calendar), UK EMIR and UK MiFIR end of the next
London working day, TRACE 15 minutes after execution. `trade_reports.deadline` is used when present.
Status: due (not sent, deadline ahead), not reported (deadline passed), awaiting acknowledgement, accepted, rejected.
Late: sent after the deadline. Field break: a reported field differs from the trade (amend either side to see it)."""
import json
from datetime import date, datetime, timedelta, time
from .. import live
from ..operations.calendar import add_bd, as_date, as_dt

LIVE = live.LIVE_DAY
SWAP_PRODUCTS = ('fx-forward', 'fx-swap', 'rates-irs', 'rates-xccy')
REGIMES = {
    'CFTC Part 45': dict(sub=('Part 45 submission',), ack=('DDR acknowledgement',), cal='USNY', repo='DTCC Data Repository (US)'),
    'CSA (Canada)': dict(sub=('Part 45 submission',), ack=('DDR acknowledgement',), cal='CATO', repo='DTCC Data Repository (US), Canada'),
    'UK EMIR': dict(sub=('auth.030.001.03',), ack=('auth.031.001.01',), cal='GBLO', repo='DTCC GTR UK'),
    'FINRA TRACE': dict(sub=('FIX 35=AE TradeCaptureReport',), ack=('FIX 35=AR TradeCaptureReportAck',), cal='USNY', repo='FINRA TRACE'),
    'UK MiFIR': dict(sub=('auth.016.001.03',), ack=('ARM acknowledgement',), cal='GBLO', repo='Approved reporting mechanism (ARM)'),
}
ACK_WAIT = {'FINRA TRACE': 10}          # minutes before a missing acknowledgement is an exception (30 otherwise)
OWNER = 'Regulatory reporting'


def regime_for(t, tr):
    if tr and tr.get('regime'):
        return tr['regime']
    pid, book = t['product_id'] or '', t['book'] or ''
    if pid in SWAP_PRODUCTS:
        return 'CFTC Part 45' if book.endswith('-NY') else 'UK EMIR' if book.endswith('-LDN') else 'CSA (Canada)' if book.endswith('-TOR') else None
    if t['family'] == 'Bonds':
        return 'FINRA TRACE' if t['ccy'] == 'USD' else 'UK MiFIR'
    return None


def exec_ts(t):
    try:
        hh, mm = map(int, (t['trade_time'] or '00:00').split(':')[:2])
    except ValueError:
        hh, mm = 0, 0
    return datetime.combine(as_date(t['trade_date']), time(hh, mm))


def deadline_for(reg, t, tr):
    ex = exec_ts(t)
    if reg == 'FINRA TRACE':
        return ex + timedelta(minutes=15)
    if tr and tr.get('deadline') and reg != 'FINRA TRACE':
        return datetime.combine(as_date(tr['deadline']), time(23, 59, 59))
    cal = REGIMES.get(reg, {}).get('cal', 'USNY')
    return datetime.combine(add_bd(ex.date(), 1, cal), time(23, 59, 59))


def _eq_num(a, b, tol):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


def _side(direction):
    d = (direction or '').lower()
    import re
    return 'Buy' if re.search(r'\bbuys?\b', d) else 'Sell' if re.search(r'\bsells?\b', d) else None


def field_check(reg, t, sub, lei):
    """List of {field, report, trade, ok}."""
    if not sub:
        return []
    try:
        fj = json.loads(sub.get('fields_json') or '{}')
    except ValueError:
        fj = {}
    chk = []

    def add(name, rv, tv, ok):
        chk.append(dict(field=name, report=rv, trade=tv, ok=bool(ok)))
    if reg in ('FINRA TRACE', 'UK MiFIR'):
        add('Quantity (face)', sub['amount'], abs(t['notional'] or 0), _eq_num(sub['amount'], abs(t['notional'] or 0), 0.005))
        add('Price', sub['rate'], t['rate'], _eq_num(sub['rate'], t['rate'], 1e-7))
        add('Currency', sub['ccy'], t['ccy'], sub['ccy'] == t['ccy'])
        add('Trade date', sub['trade_date'], t['trade_date'], as_date(sub['trade_date']) == as_date(t['trade_date']))
        add('Settlement date', sub['value_date'], t['value_date'], as_date(sub['value_date']) == as_date(t['value_date']))
        add('ISIN', fj.get('isin'), t['security_id'], fj.get('isin') == t['security_id'])
        add('Side', fj.get('side'), _side(t['direction']), fj.get('side') == _side(t['direction']))
        add('Counterparty LEI', fj.get('cpty_lei'), lei, fj.get('cpty_lei') == lei)
    else:
        add('UTI', sub['uti'], t['uti'], sub['uti'] == t['uti'])
        add('Notional', sub['amount'], abs(t['notional'] or 0), _eq_num(sub['amount'], abs(t['notional'] or 0), 0.005))
        add('Notional currency', sub['ccy'], t['ccy'], sub['ccy'] == t['ccy'])
        if sub.get('amount2') is not None and t.get('notional2') is not None:
            add('Notional, leg 2', sub['amount2'], abs(t['notional2']), _eq_num(sub['amount2'], abs(t['notional2']), 0.01))
        add('Rate or price', sub['rate'], t['rate'], _eq_num(sub['rate'], t['rate'], 1e-7))
        add('Trade date', sub['trade_date'], t['trade_date'], as_date(sub['trade_date']) == as_date(t['trade_date']))
        add('Effective or value date', sub['value_date'], t['value_date'], as_date(sub['value_date']) == as_date(t['value_date']))
        add('Maturity', sub['maturity'], t['maturity'], as_date(sub['maturity']) == as_date(t['maturity']))
        add('Counterparty LEI', fj.get('other_lei'), lei, fj.get('other_lei') == lei)
    if fj.get('execution_ts'):
        ex = exec_ts(t).isoformat()
        add('Execution time', fj['execution_ts'], ex, str(fj['execution_ts'])[:16] == ex[:16])
    return chk


def build(store, now=None):
    now = now or live.now(store)
    hh = now.strftime('%H:%M')
    trades = store.q(f"""select t.*, c.lei from trades t left join ref_counterparties c on c.cpty_id = t.cpty_id
                         where {live.vis_trade('t')} and coalesce(t.source, '') <> 'historical, closed'
                         order by t.trade_date desc, t.trade_time desc""", [hh])
    trs = {r['trade_id']: r for r in store.q('select * from trade_reports')}
    subtypes = sorted({x for r in REGIMES.values() for x in r['sub']})
    acktypes = sorted({x for r in REGIMES.values() for x in r['ack']})
    ph = ','.join('?' * len(subtypes + acktypes))
    msgs = store.q(f"""select * from messages where msg_type in ({ph}) and {live.vis_ts('sent_at')} order by sent_at""", subtypes + acktypes + [now])
    subs, acks = {}, {}
    for m in msgs:
        if m['msg_type'] in subtypes and m['direction'] == 'out':
            subs.setdefault(m['trade_id'], []).append(m)
        elif m['msg_type'] in acktypes:
            acks.setdefault((m['trade_id'], m['related_ref']), []).append(m)
    out = []
    for t in trades:
        tr = trs.get(t['trade_id'])
        reg = regime_for(t, tr)
        if not reg:
            continue
        R = REGIMES.get(reg, REGIMES['CFTC Part 45'])
        sl = [m for m in subs.get(t['trade_id'], []) if m['msg_type'] in R['sub']]
        sub = sl[-1] if sl else None
        al = acks.get((t['trade_id'], sub['reference']), []) if sub else []
        ack = al[-1] if al else None
        dl = deadline_for(reg, t, tr)
        sent = as_dt(sub['sent_at']) if sub else None
        if not sub:
            status = 'due' if now <= dl else 'not reported'
        elif not ack:
            status = 'awaiting acknowledgement'
        else:
            try:
                outcome = json.loads(ack.get('fields_json') or '{}').get('outcome')
            except ValueError:
                outcome = None
            st = (ack['status'] or '').lower()
            status = 'rejected' if st.startswith('reject') or outcome == 'RJCT' else 'accepted' if st.startswith('accept') or outcome == 'ACPT' else st or 'acknowledged'
        late = (sent > dl) if sent else (now > dl)
        chk = field_check(reg, t, sub, t.get('lei'))
        breaks = [c['field'] for c in chk if not c['ok']]
        tr_status = (tr or {}).get('status')
        out.append(dict(key=f"{t['trade_id']}|{reg}", trade_id=t['trade_id'], product=t['product'], book=t['book'], cpty=t['cpty_name'],
                        regime=reg, repository=(tr or {}).get('repository') or R['repo'], uti=t['uti'], executed_at=exec_ts(t),
                        deadline=dl, submitted_at=sent, sub_msg=sub['msg_id'] if sub else None, sub_type=sub['msg_type'] if sub else R['sub'][0],
                        sub_ref=sub['reference'] if sub else None, ack_msg=ack['msg_id'] if ack else None, ack_at=as_dt(ack['sent_at']) if ack else None,
                        ack_ref=ack['reference'] if ack else None, status=status, late=bool(late), checks=chk, breaks=breaks,
                        field_status='break' if breaks else ('matched' if chk else ''), live_day=as_date(t['trade_date']) == LIVE,
                        minutes_left=round((dl - now).total_seconds() / 60) if not sub else None, tr_status=tr_status,
                        notional=t['notional'], ccy=t['ccy']))
    return out


def exceptions(store, now):
    out = []
    for r in build(store, now):
        base = dict(source='regrep', ref_type='trade', trade_id=r['trade_id'], owner=OWNER, amount_usd=None, ccy=r['ccy'])
        if r['status'] == 'not reported':
            out.append(dict(base, kind='not_reported', ref_id=r['key'], severity='high', opened_at=r['deadline'], due_at=r['deadline'],
                            title=f"{r['regime']} report not sent for {r['trade_id']}",
                            detail=f"Executed {r['executed_at']:%d %b %H:%M}, deadline {r['deadline']:%d %b %H:%M} passed"))
        elif r['status'] == 'rejected':
            out.append(dict(base, kind='rejected', ref_id=r['key'], severity='high', opened_at=r['ack_at'], due_at=r['deadline'] if r['deadline'] > now else now + timedelta(hours=2),
                            title=f"{r['regime']} report rejected for {r['trade_id']}", detail=f"Acknowledgement {r['ack_ref']} ({r['ack_msg']})"))
        elif r['status'] == 'awaiting acknowledgement':
            w = ACK_WAIT.get(r['regime'], 30)
            if r['submitted_at'] and now > r['submitted_at'] + timedelta(minutes=w):
                out.append(dict(base, kind='no_ack', ref_id=r['key'], severity='medium', opened_at=r['submitted_at'] + timedelta(minutes=w),
                                due_at=r['deadline'] if r['deadline'] > now else now + timedelta(hours=1),
                                title=f"No acknowledgement for {r['regime']} report {r['sub_ref']}",
                                detail=f"Sent {r['submitted_at']:%d %b %H:%M}, no {REGIMES.get(r['regime'], {}).get('ack', [''])[0]} after {w} minutes"))
        if r['late'] and r['submitted_at']:
            out.append(dict(base, kind='late_report', ref_id=r['key'], severity='medium', opened_at=r['submitted_at'], due_at=None,
                            title=f"{r['regime']} report sent late for {r['trade_id']}",
                            detail=f"Sent {r['submitted_at']:%d %b %H:%M}, deadline {r['deadline']:%d %b %H:%M}"))
        if r['breaks']:
            out.append(dict(base, kind='field_break', ref_id=r['key'], severity='high', opened_at=r['submitted_at'] or now,
                            due_at=now.replace(hour=17, minute=0, second=0, microsecond=0) if now.hour < 17 else now + timedelta(hours=2),
                            title=f"{r['regime']} report differs from the trade: {', '.join(r['breaks'][:3])}",
                            detail='; '.join(f"{c['field']}: report {c['report']}, trade {c['trade']}" for c in r['checks'] if not c['ok'])[:500]))
    return out


def r_list(app, a):
    now = live.now(app.store)
    rows = build(app.store, now)
    allrows = rows
    for k in ('regime', 'status'):
        if a.get(k):
            rows = [r for r in rows if r[k] == a[k]]
    if a.get('flag') == 'late':
        rows = [r for r in rows if r['late']]
    if a.get('flag') == 'break':
        rows = [r for r in rows if r['breaks']]
    if a.get('flag') == 'today':
        rows = [r for r in rows if r['live_day']]
    q = (a.get('q') or '').lower()
    if q:
        rows = [r for r in rows if q in ' '.join(str(r.get(k) or '') for k in ('trade_id', 'cpty', 'uti', 'sub_ref', 'regime', 'product')).lower()]
    for r in rows:
        r.pop('checks', None)
    k = dict(reports=len(allrows), accepted=sum(r['status'] == 'accepted' for r in allrows),
             awaiting=sum(r['status'] == 'awaiting acknowledgement' for r in allrows), rejected=sum(r['status'] == 'rejected' for r in allrows),
             due=sum(r['status'] == 'due' for r in allrows), not_reported=sum(r['status'] == 'not reported' for r in allrows),
             late=sum(r['late'] for r in allrows), breaks=sum(bool(r['breaks']) for r in allrows), today=sum(r['live_day'] for r in allrows))
    return dict(now=now, rows=rows, kpis=k, regimes=sorted(REGIMES))


def r_item(app, a):
    now = live.now(app.store)
    key = a.get('key') or a.get('trade_id')
    for r in build(app.store, now):
        if r['key'] == key or r['trade_id'] == key:
            r['rules'] = dict(deadline={'FINRA TRACE': '15 minutes after execution', 'UK EMIR': 'end of the next London working day',
                                        'UK MiFIR': 'end of the next London working day', 'CFTC Part 45': 'end of the next US business day',
                                        'CSA (Canada)': 'end of the next Canadian business day'}.get(r['regime'], ''))
            return r
    raise KeyError(key)


ROUTES = {'GET /api/regrep/reports': r_list, 'GET /api/regrep/report': r_item}
