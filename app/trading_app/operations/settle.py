"""Settlements (stream B): cash payments due by value date, payment cut-offs, status derived from the data and the clock,
the cash ladder of the day, and the release and hold actions.

Also holds the helpers the other stream B modules share (calendars, cut-offs, FX to USD, the payment universe and its
evidence), so the nostro reconciliation and the settlement screen read the same expected cash.

Tables: settle_actions (release and hold decisions), settle_alerts (events already emitted for a failed payment).
Status of a payment, derived every time from payments, flows, messages, statement entries and the clock:
  scheduled  nothing sent yet
  released   our pacs message sent (or the counterparty's pacs received for a receipt; sese.023 sent for DVP cash), or
             released by a user in this screen
  held       held by a user (with a reason); a hold stops the release
  settled    camt.054 booking notice received (sese.025 for DVP cash; the statement entry for coupons)
  failed     not settled by the cut-off on the value date (yesterday's open items are failed)"""
import json
from datetime import date, datetime, time, timedelta
from .. import live

TODAY = live.LIVE_DAY
TOL = 0.011                          # amounts within a cent match (futures margin is rounded per trade)

# public holidays in the demo window (Dec 2026 to Jan 2027), by payment calendar (USD Federal Reserve, EUR TARGET,
# GBP England, CAD Payments Canada); weekends are always closed
HOL = {'USD': {date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18)},
       'EUR': {date(2026, 12, 25), date(2027, 1, 1)},
       'GBP': {date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1)},
       'CAD': {date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1)}}

# payment cut-offs in New York time (the clock's time zone); local times as published by each system
CUTOFF = {'USD': {'rail': 'Fedwire Funds', 'ny': time(18, 0), 'local': '18:00 New York'},
          'EUR': {'rail': 'T2', 'ny': time(12, 0), 'local': '18:00 Frankfurt'},
          'GBP': {'rail': 'CHAPS', 'ny': time(13, 0), 'local': '18:00 London'},
          'CAD': {'rail': 'Lynx', 'ny': time(18, 0), 'local': '18:00 Toronto'}}
STATEMENT_TIME = time(18, 30)        # the camt.053 of the day arrives at 18:30
AT_RISK_MIN = 30                     # an outgoing payment not released this close to its cut-off is at risk
DVP_KINDS = ('settlement', 'repo')   # cash that moves against securities: sese.023 and sese.025


# ---------------- calendars and time
def is_bd(d, ccy='USD'):
    return d.weekday() < 5 and d not in HOL.get(ccy, HOL['USD'])


def add_bd(d, n, ccy='USD'):
    step = 1 if n >= 0 else -1
    k = abs(n)
    while k:
        d += timedelta(days=step)
        if is_bd(d, ccy):
            k -= 1
    return d


def bdays(d1, d2, ccy='USD'):
    """Business days in [d1, d2)."""
    n, d = 0, d1
    while d < d2:
        if is_bd(d, ccy):
            n += 1
        d += timedelta(days=1)
    return n


def cutoff_dt(ccy, d):
    return datetime.combine(d, CUTOFF.get(ccy, CUTOFF['USD'])['ny'])


def todate(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def tots(v):
    if v is None or isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v).replace('T', ' ')[:19])


def visible(ts, now):
    ts = tots(ts)
    return ts is not None and (ts.date() < TODAY or ts <= now)


def usd_rates(store):
    r = {'USD': 1.0}
    d = store.q("select max(date) d from md_fx where date <= ?", [TODAY])[0]['d']
    for x in store.q('select pair, spot from md_fx where date = ?', [d]):
        p = x['pair']
        if p.endswith('USD'):
            r[p[:3]] = x['spot']
        elif p.startswith('USD'):
            r[p[3:]] = 1 / x['spot'] if x['spot'] else None
    return r


def fmt_amt(ccy, v):
    return f"{ccy} {v:,.2f}" if v is not None else ''


# ---------------- tables
def init(store, reset):
    if reset:
        store.x('drop table if exists settle_actions')
        store.x('drop table if exists settle_alerts')
    store.x("""create table if not exists settle_actions (action_id integer, pay_id varchar, action varchar, reason varchar, user_name varchar,
               sim_ts timestamp, real_ts timestamp)""")
    store.x('create table if not exists settle_alerts (alert_key varchar, sim_ts timestamp)')


# ---------------- the payment universe
def payment_items(store, now, d_from, d_to):
    """Cash due between two value dates: payments (settled history and today's) and future flows that have no payment row
    yet. Trades booked on the live day count once the clock passes their booking time."""
    hm = now.strftime('%H:%M')
    pays = store.q(f"""select p.trade_id, p.value_date, p.ccy, p.amount, p.direction, p.kind, p.rail, p.uetr, p.flow_id, p.end_to_end_id,
                              p.cpty_end_to_end_id, p.msg_id, t.cpty_id, t.cpty_name, t.product, t.book, f.amount as flow_amount
                       from payments p join trades t on t.trade_id = p.trade_id left join flows f on f.flow_id = p.flow_id
                       where p.value_date between ? and ? and {live.vis_trade('t')}""", [d_from, d_to, hm])
    fl = store.q(f"""select f.flow_id, f.trade_id, f.pay_date as value_date, f.ccy, f.amount, f.kind, f.state_at_obs, t.cpty_id, t.cpty_name,
                            t.product, t.book
                     from flows f join trades t on t.trade_id = f.trade_id
                     where f.pay_date between ? and ? and {live.vis_trade('t')} and t.product <> 'Future' and abs(f.amount) > 0.005
                       and f.flow_id not in (select flow_id from payments where flow_id is not null)""", [d_from, d_to, hm])
    out = []
    for p in pays:
        p['pay_id'] = p['flow_id'] or p['uetr']
        p['source'] = 'payment'
        p['direction'] = p['direction'] or ('Receive' if p['amount'] > 0 else 'Pay')
        out.append(p)
    for f in fl:
        out.append(dict(pay_id=f['flow_id'], source='flow', trade_id=f['trade_id'], value_date=f['value_date'], ccy=f['ccy'], amount=f['amount'],
                        direction='Receive' if f['amount'] > 0 else 'Pay', kind=f['kind'], rail=CUTOFF.get(f['ccy'], {}).get('rail'), uetr=None,
                        flow_id=f['flow_id'], end_to_end_id=None, cpty_end_to_end_id=None, msg_id=None, cpty_id=f['cpty_id'], cpty_name=f['cpty_name'],
                        product=f['product'], book=f['book'], flow_amount=f['amount'], state=f['state_at_obs']))
    return out


def evidence(store, now, items):
    """Messages and statement entries that bear on each item, visible at the clock."""
    tids = sorted({i['trade_id'] for i in items})
    if not tids:
        return {}, {}, {}
    ph = ','.join('?' * len(tids))
    msgs = store.q(f"""select msg_id, trade_id, msg_type, step, direction, sent_at, status, reference, related_ref, ccy, amount, value_date, flow_id,
                              end_to_end_id, uetr, account, account_agent, cpty_agent
                       from messages where trade_id in ({ph}) and (msg_type like 'pacs%' or msg_type like 'camt.054%' or msg_type like 'sese.02%')
                         and {live.vis_ts('sent_at')} order by sent_at""", tids + [now])
    by_flow, by_e2e = {}, {}
    for m in msgs:
        k = m['msg_type'][:8]
        if m['flow_id']:
            by_flow.setdefault(m['flow_id'], {}).setdefault(k, m)
        if m['msg_type'].startswith('sese') and m['end_to_end_id']:
            by_e2e.setdefault((m['trade_id'], m['end_to_end_id']), {}).setdefault(k, m)
    ents = store.q(f"""select e.*, m.sent_at as stmt_at from statement_entries e join messages m on m.msg_id = e.msg_id
                       where {live.vis_ts('m.sent_at')}""", [now])
    stm = {}
    for e in ents:
        for k in (e['uetr'], e['end_to_end_id']):
            if k:
                stm.setdefault(k, e)
    return by_flow, by_e2e, stm


def actions(store):
    acts = {}
    for a in store.q('select * from settle_actions order by sim_ts, action_id'):
        acts.setdefault(a['pay_id'], []).append(a)
    return acts


def ssi_map(store):
    return {(s['party_id'], s['ccy']): s for s in store.q('select * from ref_ssi')}


def derive(it, now, by_flow, by_e2e, stm, acts, ssi):
    """Status, times and checks of one payment item. Mutates and returns it."""
    vd, ccy = todate(it['value_date']), it['ccy']
    co = cutoff_dt(ccy, vd)
    fm = by_flow.get(it['flow_id'] or '', {})
    pacs, notice = fm.get('pacs.008') or fm.get('pacs.009'), fm.get('camt.054')
    dvp = it['kind'] in DVP_KINDS and not pacs
    sese = by_e2e.get((it['trade_id'], it['end_to_end_id']), {}) if dvp else {}
    s023 = sese.get('sese.023')
    s025 = sese.get('sese.025')
    entry = None
    for k in (it.get('uetr'), it.get('end_to_end_id') if not dvp and it['kind'] != 'coupon' else None, it.get('cpty_end_to_end_id')):
        if k and k in stm:
            entry = stm[k]
            break
    coupon = it['kind'] == 'coupon' and not pacs
    it['mode'] = 'DVP' if dvp else ('Custody income' if coupon else 'Payment')
    it['cutoff'] = co
    it['cutoff_label'] = f"{CUTOFF.get(ccy, CUTOFF['USD'])['rail']} {co:%H:%M} NY ({CUTOFF.get(ccy, CUTOFF['USD'])['local']})"
    it['pacs'], it['notice'], it['sese023'], it['sese025'], it['entry'] = pacs, notice, s023, s025, entry
    settled_at = None
    if notice and (notice['status'] or 'Booked') in ('Booked', 'BOOK', 'Settled'):
        settled_at = tots(notice['sent_at'])
    elif dvp and s025 and (s025['status'] or '') == 'Settled':
        settled_at = tots(s025['sent_at'])
    elif entry is not None and (coupon or dvp or not pacs):
        settled_at = tots(entry['stmt_at'])
    released_at, released_by = None, None
    if pacs:
        released_at, released_by = tots(pacs['sent_at']), ('our ' if pacs['direction'] == 'out' else 'counterparty ') + pacs['msg_type'][:8]
    elif dvp and s023:
        released_at, released_by = tots(s023['sent_at']), 'sese.023 instruction'
    hist = acts.get(it['pay_id'], [])
    last = hist[-1] if hist else None
    if last and last['action'] == 'release' and (released_at is None or tots(last['sim_ts']) < released_at):
        released_at, released_by = tots(last['sim_ts']), f"released by {last['user_name']}"
    held = last is not None and last['action'] == 'hold'
    hold_ts = tots(last['sim_ts']) if held else None
    if held and settled_at and settled_at <= hold_ts:
        held = False
    if held:
        settled_at = None
        if released_at and released_at > hold_ts:
            released_at = None
    it['settled_at'], it['released_at'], it['released_by'] = settled_at, released_at, released_by
    it['hold_reason'] = last['reason'] if held else None
    it['history'] = hist
    # status
    stmt_due = datetime.combine(vd, STATEMENT_TIME)
    deadline = stmt_due if coupon else co
    if settled_at:
        st = 'settled'
    elif vd < TODAY or (vd == TODAY and now >= deadline):
        st = 'failed'
    elif held:
        st = 'held'
    elif released_at:
        st = 'released'
    else:
        st = 'scheduled'
    it['status'] = st
    it['late'] = bool(settled_at and settled_at > deadline and not coupon)
    it['minutes_to_cutoff'] = int((co - now).total_seconds() // 60) if vd == TODAY else None
    # checks against the payment record
    chk = []
    amt = abs(it['amount'])
    if it.get('flow_amount') is not None and abs(abs(it['flow_amount']) - amt) > TOL:
        chk.append(f"payment {amt:,.2f} differs from the trade flow {abs(it['flow_amount']):,.2f}")
    for m, lab in ((pacs, 'payment message'), (notice, 'booking notice')):
        if m and m['amount'] is not None and abs(abs(m['amount']) - amt) > TOL:
            chk.append(f"{lab} {m['msg_id']} amount {abs(m['amount']):,.2f} differs from the payment {amt:,.2f}")
        if m and m['value_date'] is not None and todate(m['value_date']) != vd:
            chk.append(f"{lab} {m['msg_id']} value date {todate(m['value_date'])} differs from {vd}")
        if m and m['ccy'] and m['ccy'] != ccy:
            chk.append(f"{lab} {m['msg_id']} currency {m['ccy']} differs from {ccy}")
    if entry is not None and abs(entry['amount'] - amt) > TOL:
        chk.append(f"statement entry {entry['entry_id']} amount {entry['amount']:,.2f} differs from the payment {amt:,.2f}")
    s = ssi.get((it['cpty_id'], ccy))
    if it['direction'] == 'Pay' and it['mode'] == 'Payment':
        if s is None:
            chk.append(f"no standard settlement instruction for {it['cpty_name']} in {ccy}")
        elif pacs and pacs['direction'] == 'out':
            if s['agent_bic'] and pacs['account_agent'] and s['agent_bic'] != pacs['account_agent']:
                chk.append(f"payment message creditor agent {pacs['account_agent']} differs from the SSI {s['agent_bic']}")
            if s['account'] and pacs['account'] and s['account'] != pacs['account']:
                chk.append(f"payment message creditor account {pacs['account']} differs from the SSI {s['account']}")
    it['ssi'] = s
    it['checks'] = chk
    it['can_release'] = it['direction'] == 'Pay' and it['mode'] == 'Payment' and st in ('scheduled', 'held') and not pacs
    it['can_hold'] = it['direction'] == 'Pay' and it['mode'] == 'Payment' and st in ('scheduled', 'released') and not pacs
    return it


def window(now):
    prev = add_bd(TODAY, -1)
    end = add_bd(TODAY, 5)
    return prev, end


def items_view(store, now, d_from=None, d_to=None):
    prev, end = window(now)
    d_from, d_to = d_from or prev, d_to or end
    its = payment_items(store, now, d_from, d_to)
    by_flow, by_e2e, stm = evidence(store, now, its)
    acts, ssi = actions(store), ssi_map(store)
    fx = usd_rates(store)
    out = []
    for it in its:
        derive(it, now, by_flow, by_e2e, stm, acts, ssi)
        it['amount_usd'] = round(it['amount'] * (fx.get(it['ccy']) or 0), 2)
        out.append(it)
    out.sort(key=lambda r: (str(r['value_date']), r['ccy'], str(r['cutoff']), r['trade_id'], r['pay_id']))
    return out


def slim(it):
    m = lambda x: x['msg_id'] if x else None
    return {k: it.get(k) for k in ('pay_id', 'trade_id', 'value_date', 'ccy', 'amount', 'amount_usd', 'direction', 'kind', 'rail', 'mode', 'uetr',
                                   'end_to_end_id', 'cpty_name', 'product', 'book', 'status', 'late', 'cutoff', 'cutoff_label', 'released_at',
                                   'released_by', 'settled_at', 'hold_reason', 'checks', 'can_release', 'can_hold', 'minutes_to_cutoff', 'source')} | {
        'pacs_id': m(it['pacs']), 'notice_id': m(it['notice']), 'sese023_id': m(it['sese023']), 'sese025_id': m(it['sese025']),
        'entry_id': it['entry']['entry_id'] if it['entry'] else None}


# ---------------- cash ladder of the day
def ladder(store, now, items=None):
    items = items if items is not None else items_view(store, now, TODAY, TODAY)
    accts = store.q('select * from ref_accounts order by case ccy when \'USD\' then 1 when \'EUR\' then 2 when \'GBP\' then 3 else 4 end')
    prior = {r['account_id']: r['s'] for r in store.q("""select account_id, coalesce(sum(case when cdt_dbt = 'CRDT' then amount else -amount end), 0) s
                                                          from statement_entries where value_date < ? group by 1""", [TODAY])}
    vm = {}
    for r in store.q("""select ccy, round(sum(amount_txn), 2) a from ledger_postings where account like '1010%' and date = ?
                        and description = 'Variation margin settled' group by 1""", [TODAY]):
        vm[r['ccy']] = r['a']
    stmt = {}
    for r in store.q(f"""select m.account, m.msg_id, m.sent_at, coalesce(sum(case when e.cdt_dbt = 'CRDT' then e.amount else -e.amount end), 0) s
                         from messages m left join statement_entries e on e.msg_id = m.msg_id
                         where m.msg_type like 'camt.053%' and m.value_date = ? and {live.vis_ts('m.sent_at')} group by all""", [TODAY, now]):
        stmt[r['account']] = r
    extra = []
    try:
        from . import nostro_day as ND
        seen = {r['account'] for r in stmt.values()} if stmt else set()
        by_ccy = {x['ccy']: x['account_id'] for x in accts}
        extra = [dict(ccy=x['ccy'], amount=round(x['amount'], 2), value_date=TODAY, status='settled' if by_ccy.get(x['ccy']) in seen else 'released')
                 for x in ND.cash(store, now) if x['role'] == 'return']
    except Exception:
        extra = []
    out = []
    for a in accts:
        c = a['ccy']
        mine = [i for i in items if i['ccy'] == c and todate(i['value_date']) == TODAY]
        mine = mine + [x for x in extra if x['ccy'] == c]          # returns of funds approved on a nostro break
        opening = round(a['opening_balance'] + prior.get(a['account_id'], 0), 2)
        exp_in = round(sum(i['amount'] for i in mine if i['amount'] > 0), 2)
        exp_out = round(sum(i['amount'] for i in mine if i['amount'] < 0), 2)
        v = vm.get(c, 0.0)
        set_in = round(sum(i['amount'] for i in mine if i['amount'] > 0 and i['status'] == 'settled'), 2)
        set_out = round(sum(i['amount'] for i in mine if i['amount'] < 0 and i['status'] == 'settled'), 2)
        fail = round(sum(i['amount'] for i in mine if i['status'] == 'failed'), 2)
        proj = round(opening + exp_in + exp_out + v, 2)
        s = stmt.get(a['account_id'])
        actual = round(opening + s['s'], 2) if s else None
        out.append(dict(account_id=a['account_id'], ccy=c, servicer=a['servicer'], rail=a['rail'], cutoff=CUTOFF[c]['ny'].strftime('%H:%M'),
                        cutoff_local=CUTOFF[c]['local'], opening=opening, expected_in=exp_in, expected_out=exp_out, futures_vm=v, settled_in=set_in,
                        settled_out=set_out, failed=fail, projected_close=proj, current=round(opening + set_in + set_out, 2),
                        statement_close=actual, statement_msg=s['msg_id'] if s else None,
                        close_diff=round(actual - proj, 2) if actual is not None else None, house_balance=a['house_balance'],
                        n=len(mine), open=sum(1 for i in mine if i['status'] in ('scheduled', 'released', 'held'))))
    return out


# ---------------- routes
def r_list(app, a):
    st = app.store
    now = live.now(st)
    its = items_view(st, now)
    days = sorted({str(i['value_date']) for i in its} | {str(TODAY)})
    rows = [slim(i) for i in its]
    today = [i for i in its if todate(i['value_date']) == TODAY]
    k = dict(due_today=len(today), released=sum(1 for i in today if i['status'] == 'released'),
             settled=sum(1 for i in today if i['status'] == 'settled'), held=sum(1 for i in its if i['status'] == 'held'),
             failed=sum(1 for i in its if i['status'] == 'failed'), checks=sum(1 for i in its if i['checks']),
             at_risk=sum(1 for i in today if i['status'] in ('scheduled', 'held') and i['direction'] == 'Pay' and i['minutes_to_cutoff'] is not None
                         and 0 <= i["minutes_to_cutoff"] <= AT_RISK_MIN),
             usd_out_today=round(sum(i['amount_usd'] for i in today if i['amount'] < 0), 2),
             usd_in_today=round(sum(i['amount_usd'] for i in today if i['amount'] > 0), 2))
    cut = [dict(ccy=c, rail=v['rail'], ny=v['ny'].strftime('%H:%M'), local=v['local'], passed=now >= cutoff_dt(c, TODAY)) for c, v in CUTOFF.items()]
    return dict(now=now, today=TODAY, window=list(window(now)), days=days, rows=rows, kpis=k, cutoffs=cut, ladder=ladder(st, now, today))


def r_item(app, a):
    st = app.store
    now = live.now(st)
    pid = a['id']
    its = [i for i in items_view(st, now, date(2026, 1, 1), date(2027, 12, 31)) if i['pay_id'] == pid]
    if not its:
        raise KeyError(pid)
    it = its[0]
    msgs = st.q(f"""select msg_id, msg_type, step, direction, sent_at, status, reference, ccy, amount, value_date from messages
                    where trade_id = ? and (flow_id = ? or (msg_type like 'sese%' and end_to_end_id = ?)) and {live.vis_ts('sent_at')} order by sent_at""",
                [it['trade_id'], it['flow_id'], it['end_to_end_id'], now])
    out = slim(it)
    out['messages'] = msgs
    out['history'] = it['history']
    out['ssi'] = it['ssi']
    out['entry'] = it['entry']
    return out


def _act(app, b, action):
    st = app.store
    now = live.now(st)
    pid = b.get('id')
    its = [i for i in items_view(st, now, date(2026, 1, 1), date(2027, 12, 31)) if i['pay_id'] == pid]
    if not its:
        raise KeyError(pid)
    it = its[0]
    if action == 'release' and not it['can_release']:
        raise ValueError(f"payment {pid} cannot be released (status {it['status']})")
    if action == 'hold':
        if not it['can_hold']:
            raise ValueError(f"payment {pid} cannot be held (status {it['status']})")
        if not (b.get('reason') or '').strip():
            raise ValueError('a hold needs a reason')
    user = (b.get('user') or 'Payments operator').strip()
    aid = st.q('select coalesce(max(action_id), 0) + 1 n from settle_actions')[0]['n']
    st.x('insert into settle_actions values (?, ?, ?, ?, ?, ?, ?)', [aid, pid, action, b.get('reason') or '', user, now, datetime.now()])
    verb = 'released' if action == 'release' else 'held'
    live.emit(st, 'payment', f"Payment {verb}: {it['trade_id']} {fmt_amt(it['ccy'], abs(it['amount']))}" + (f" ({b.get('reason')})" if action == 'hold' else ''),
              sim_ts=now, source='settle', ref_type='payment', ref_id=pid, trade_id=it['trade_id'],
              detail={'action': action, 'user': user, 'reason': b.get('reason') or ''})
    return dict(ok=True, action=action, pay_id=pid)


def r_release(app, b):
    return _act(app, b, 'release')


def r_hold(app, b):
    return _act(app, b, 'hold')


def open_breaks(store, now, its=None):
    its = its if its is not None else items_view(store, now)
    out = []
    for i in its:
        base = dict(source='settle', ref_type='payment', ref_id=i['pay_id'], trade_id=i['trade_id'], owner='Payments operations',
                    amount_usd=abs(i['amount_usd']), ccy=i['ccy'], due_at=i['cutoff'])
        desc = f"{i['direction'].lower()} {fmt_amt(i['ccy'], abs(i['amount']))} {i['cpty_name']}, value {todate(i['value_date'])}"
        if i['status'] == 'failed':
            out.append(dict(base, kind='payment failed', severity='high', opened_at=i['cutoff'],
                            title=f"Payment failed: {i['trade_id']} {fmt_amt(i['ccy'], abs(i['amount']))}",
                            detail=f"Not settled by the cut-off ({i['cutoff_label']}): {desc}." + (f" Held: {i['hold_reason']}." if i['hold_reason'] else '')))
        elif i['direction'] == 'Pay' and i['status'] in ('scheduled', 'held') and i['minutes_to_cutoff'] is not None and 0 <= i["minutes_to_cutoff"] <= AT_RISK_MIN:
            out.append(dict(base, kind='payment late', severity='medium', opened_at=i['cutoff'] - timedelta(minutes=AT_RISK_MIN),
                            title=f"Payment not released, cut-off in {i['minutes_to_cutoff']} min: {i['trade_id']}",
                            detail=f"{desc}. Status {i['status']}." + (f" Held: {i['hold_reason']}." if i['hold_reason'] else '')))
        elif i['status'] == 'held':
            out.append(dict(base, kind='payment held', severity='low', opened_at=tots(i['history'][-1]['sim_ts']) if i['history'] else now,
                            title=f"Payment held: {i['trade_id']} {fmt_amt(i['ccy'], abs(i['amount']))}", detail=f"{desc}. Reason: {i['hold_reason']}."))
        elif i['late']:
            out.append(dict(base, kind='payment late', severity='low', opened_at=i['cutoff'],
                            title=f"Payment settled after the cut-off: {i['trade_id']}", detail=f"{desc}. Settled {i['settled_at']:%H:%M}."))
        if i['checks'] and i['status'] != 'failed':
            out.append(dict(base, kind='payment data mismatch', severity='medium' if i['status'] != 'settled' else 'low', opened_at=now,
                            title=f"Payment data mismatch: {i['trade_id']} {fmt_amt(i['ccy'], abs(i['amount']))}", detail='; '.join(i['checks']) + '.'))
        elif i['checks']:
            out[-1]['detail'] += ' ' + '; '.join(i['checks']) + '.'
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    st = app.store
    now = live.now(st)
    ex = open_breaks(st, now)
    hi = sum(1 for e in ex if e['severity'] == 'high')
    return dict(count=len(ex), tone='bad' if hi else ('warn' if ex else 'ok'), high=hi)


_last = {}


def on_tick(store, now):
    """Emit a 'payment' event once for each payment that passes its cut-off without settlement."""
    k = now.strftime('%H:%M')
    if _last.get(id(store)) == k:
        return
    _last[id(store)] = k
    its = items_view(store, now, TODAY, TODAY)
    done = {r['alert_key'] for r in store.q('select alert_key from settle_alerts')}
    for i in its:
        if i['status'] == 'failed' and ('fail:' + i['pay_id']) not in done:
            store.x('insert into settle_alerts values (?, ?)', ['fail:' + i['pay_id'], now])
            live.emit(store, 'payment', f"Payment failed at the cut-off: {i['trade_id']} {fmt_amt(i['ccy'], abs(i['amount']))}", sim_ts=min(now, max(i['cutoff'], live.DAY_START)),
                      source='settle', ref_type='payment', ref_id=i['pay_id'], trade_id=i['trade_id'], detail={'cutoff': i['cutoff_label']})


ROUTES = {'GET /api/settle/list': r_list, 'GET /api/settle/item': r_item, 'GET /api/settle/summary': r_summary,
          'POST /api/settle/release': r_release, 'POST /api/settle/hold': r_hold}
