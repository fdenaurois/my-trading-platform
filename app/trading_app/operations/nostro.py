"""Cash account (nostro) reconciliation (stream B).

For each Hargrove cash account and business day, three sources are matched:
  statement   the entries of the account servicer's camt.053 (statement_entries), visible once the statement message is
              (18:30 each day; the 15 Dec statement arrives at 18:30 on the live day)
  expected    the cash the bank expects: payments (by UETR, then EndToEndId, then the counterparty's reference) and futures
              variation margin by clearing house, currency and day (change in value of the futures, as in the CCP margin
              statement)
  ledger      the sub-ledger's nostro lines (ledger_postings, accounts 1010-CCY, FX translation lines excluded), by trade, day and
              currency, and for margin by clearing house
Status of each line, derived every time: matched, amount difference, date difference, ledger difference, unmatched on the
statement, expected but missing, awaiting statement (today before 18:30, not a break).

Tables: nostro_runs (the reconciliation run events already emitted)."""
import re
from datetime import date, datetime, timedelta
from .. import live
from ..operations import settle as S

TODAY = live.LIVE_DAY
FIRST = date(2026, 12, 1)
OPEN = ('amount difference', 'date difference', 'ledger difference', 'unmatched on the statement', 'expected but missing')


def init(store, reset):
    if reset:
        store.x('drop table if exists nostro_runs')
    store.x('create table if not exists nostro_runs (run_key varchar, sim_ts timestamp, breaks integer)')


def ccp_prefix(store):
    """Clearing house name -> the first four letters of its agent BIC (CMEC, EUXC, LCHC) and back."""
    out = {}
    for r in store.q("""select c.name, s.agent_bic from ref_counterparties c join ref_ssi s on s.party_id = c.cpty_id
                        where c.type = 'CCP' and s.ccy = 'USD'"""):
        out[r['name']] = (r['agent_bic'] or '')[:4]
    return out


def expected_vm(store, d_from, d_to):
    """Futures variation margin by clearing house, currency and day: the change in value of each future since the previous
    close, rounded per trade as the clearing house does."""
    dates = [r['date'] for r in store.q('select distinct date from valuations_by_ccy order by 1')]
    prev = {d: (dates[i - 1] if i else None) for i, d in enumerate(dates)}
    rows = store.q("""select t.trade_id, t.cleared_at, t.ccy, v.date, v.value_ccy from trades t
                      join valuations_by_ccy v on v.trade_id = t.trade_id and v.ccy = t.ccy where t.product = 'Future' and t.cleared_at is not null""")
    val = {(r['trade_id'], r['date']): r for r in rows}
    agg = {}
    for r in rows:
        d = r['date']
        if not (d_from <= d <= d_to):
            continue
        p = val.get((r['trade_id'], prev.get(d)))
        vm = round(r['value_ccy'] - (p['value_ccy'] if p else 0.0), 2)
        k = (r['cleared_at'], r['ccy'], d)
        a = agg.setdefault(k, {'ccp': r['cleared_at'], 'ccy': r['ccy'], 'date': d, 'amount': 0.0, 'trades': []})
        a['amount'] = round(a['amount'] + vm, 2)
        a['trades'].append(r['trade_id'])
    return [a for a in agg.values() if abs(a['amount']) > 0.005]


def recon(store, now):
    accts = store.q('select * from ref_accounts')
    by_ccy = {a['ccy']: a for a in accts}
    pre = ccp_prefix(store)
    pre_rev = {v: k for k, v in pre.items()}
    # statements (one per account and day) and their visibility
    stmts = {}
    for m in store.q("select msg_id, account, ccy, value_date, sent_at, reference from messages where msg_type like 'camt.053%'"):
        m['visible'] = S.visible(m['sent_at'], now)
        stmts[(m['account'], S.todate(m['value_date']))] = m
    days = sorted({d for (_, d) in stmts} | {TODAY})
    # expected cash
    exp = []
    for p in S.payment_items(store, now, FIRST, TODAY):
        if p['ccy'] not in by_ccy:
            continue
        exp.append(dict(kind='payment', key=p['pay_id'], trade_id=p['trade_id'], ccy=p['ccy'], value_date=S.todate(p['value_date']),
                        amount=round(p['amount'], 2), refs=[x for x in (p.get('uetr'), p.get('end_to_end_id'), p.get('cpty_end_to_end_id')) if x],
                        label=f"{p['kind']} {p['cpty_name']}", cpty=p['cpty_name'], flow_id=p['flow_id'], uetr=p.get('uetr'),
                        e2e=p.get('end_to_end_id'), pay_kind=p['kind'], msg_id=p.get('msg_id'), ledger_key=('T', p['trade_id'], S.todate(p['value_date']), p['ccy'])))
    for v in expected_vm(store, FIRST, TODAY):
        if v['ccy'] not in by_ccy:
            continue
        exp.append(dict(kind='margin', key=f"VM-{v['ccp']}-{v['ccy']}-{v['date']}", trade_id=None, ccy=v['ccy'], value_date=v['date'],
                        amount=v['amount'], refs=[], label=f"{v['ccp']}, futures variation margin", cpty=v['ccp'], ccp=v['ccp'],
                        trades=v['trades'], ledger_key=('C', v['ccp'], v['date'], v['ccy'])))
    try:                                                # return payments approved during the day (nostro_day.py)
        from . import nostro_day as ND
        exp += [e for e in ND.expected(store, now) if e['ccy'] in by_ccy]
    except Exception:
        ND = None
    # ledger nostro lines, FX translation excluded; the lines an approval posted come in below, on the line they resolve
    led = {}
    for l in store.q("""select l.line_id, l.date, l.trade_id, l.ccy, l.amount_txn, l.description, t.cleared_at, t.product from ledger_postings l
                        left join trades t on t.trade_id = l.trade_id
                        where l.account like '1010%' and l.date between ? and ? and l.description <> 'FX translation, cash balance'
                          and l.description not like 'Cash operations%'""", [FIRST, TODAY]):
        k = ('C', l['cleared_at'], l['date'], l['ccy']) if l['description'] == 'Variation margin settled' else ('T', l['trade_id'], l['date'], l['ccy'])
        g = led.setdefault(k, {'amount': 0.0, 'lines': []})
        g['amount'] = round(g['amount'] + l['amount_txn'], 2)
        g['lines'].append(l['line_id'])
    if ND is not None:
        try:
            ND.ledger(store, now, led)
        except Exception:
            pass
    exp_by_lk = {}
    for e in exp:
        exp_by_lk.setdefault(e['ledger_key'], []).append(e)
    # statement entries
    ents = store.q('select * from statement_entries order by booking_date, account_id, entry_no')
    by_ref = {}
    for e in exp:
        for r in e['refs']:
            by_ref.setdefault(r, e)
    vm_by = {(e['ccp'], e['ccy'], e['value_date']): e for e in exp if e['kind'] == 'margin'}
    used, rows = set(), []
    acct_of = {a['account_id']: a for a in accts}
    for en in ents:
        st = stmts.get((en['account_id'], S.todate(en['booking_date'])))
        if not st or not st['visible']:
            continue
        sign = 1 if en['cdt_dbt'] == 'CRDT' else -1
        amt = round(sign * en['amount'], 2)
        match = None
        for r in (en['uetr'], en['end_to_end_id']):
            if r and r in by_ref and by_ref[r]['key'] not in used:
                match = by_ref[r]
                break
        if match is None and ('MARG' in (en['bank_tx_code'] or '') or '-VM-' in (en['end_to_end_id'] or '')):
            ccp = pre_rev.get((en['counterparty_agent'] or '')[:4])
            cand = vm_by.get((ccp, en['ccy'], S.todate(en['value_date'])))
            if cand is None:
                mm = re.search(r'(\d{8})$', en['end_to_end_id'] or '')
                if mm:
                    d = datetime.strptime(mm.group(1), '%Y%m%d').date()
                    cand = vm_by.get((ccp, en['ccy'], d))
            if cand is not None and cand['key'] not in used:
                match = cand
        row = dict(day=S.todate(en['booking_date']), account_id=en['account_id'], ccy=en['ccy'], entry=en, statement_msg=st['msg_id'],
                   stmt_amount=amt, stmt_value_date=S.todate(en['value_date']), ref=en['end_to_end_id'], uetr=en['uetr'],
                   info=en['info'], exp=None, exp_amount=None, exp_value_date=None, ledger_amount=None, ledger_lines=[])
        if match:
            used.add(match['key'])
            row.update(exp=match, exp_amount=match['amount'], exp_value_date=match['value_date'])
        rows.append(row)
    for e in exp:
        if e['key'] in used:
            continue
        acc = by_ccy[e['ccy']]['account_id']
        st = stmts.get((acc, e['value_date']))
        rows.append(dict(day=e['value_date'], account_id=acc, ccy=e['ccy'], entry=None, statement_msg=st['msg_id'] if st and st['visible'] else None,
                         stmt_amount=None, stmt_value_date=None, ref=e['e2e'] if e['kind'] == 'payment' else e['key'], uetr=e.get('uetr'),
                         info=e['label'], exp=e, exp_amount=e['amount'], exp_value_date=e['value_date'], ledger_amount=None, ledger_lines=[],
                         stmt_visible=bool(st and st['visible'])))
    # ledger per row (a ledger group shared by several expected items is compared on its total, shown on the first row)
    seen_lk = set()
    for r in rows:
        e = r['exp']
        if not e:
            continue
        lk = e['ledger_key']
        g = led.get(lk)
        grp = exp_by_lk.get(lk, [e])
        if lk in seen_lk:
            r['ledger_amount'], r['ledger_shared'] = None, True
            continue
        seen_lk.add(lk)
        r['ledger_amount'] = g['amount'] if g else 0.0
        r['ledger_lines'] = g['lines'] if g else []
        r['ledger_expected'] = round(sum(x['amount'] for x in grp), 2)
    for lk, g in led.items():
        if lk not in exp_by_lk and lk[0] != 'R' and abs(g['amount']) > 0.005:
            acc = by_ccy.get(lk[3], {}).get('account_id')
            rows.append(dict(day=lk[2], account_id=acc, ccy=lk[3], entry=None, statement_msg=None, stmt_amount=None, stmt_value_date=None,
                             ref=lk[1], uetr=None, info='Ledger nostro lines with no expected cash', exp=None, exp_amount=None, exp_value_date=None,
                             ledger_amount=g['amount'], ledger_lines=g['lines'], ledger_only=True, trade_id=lk[1] if lk[0] == 'T' else None))
    # status
    for r in rows:
        e = r['exp']
        r['trade_id'] = r.get('trade_id') or (e['trade_id'] if e else None)
        if r.get('ledger_only'):
            r['status'], r['diff'] = 'ledger difference', r['ledger_amount']
        elif r['entry'] is None:
            stv = r.get('stmt_visible')
            if r['day'] > TODAY or not stv:
                r['status'], r['diff'] = 'awaiting statement', None
            else:
                r['status'], r['diff'] = 'expected but missing', round(-r['exp_amount'], 2)
        elif e is None:
            r['status'], r['diff'] = 'unmatched on the statement', r['stmt_amount']
        elif abs(r['stmt_amount'] - r['exp_amount']) > S.TOL:
            r['status'], r['diff'] = 'amount difference', round(r['stmt_amount'] - r['exp_amount'], 2)
        elif r['stmt_value_date'] != r['exp_value_date']:
            r['status'], r['diff'] = 'date difference', None
        else:
            r['status'], r['diff'] = 'matched', 0.0
        if r['status'] in ('matched', 'awaiting statement', 'date difference', 'amount difference', 'expected but missing') and e and r.get('ledger_amount') is not None:
            ld = round(r['ledger_amount'] - r.get('ledger_expected', e['amount']), 2)
            r['ledger_diff'] = ld
            if abs(ld) > S.TOL and r['status'] == 'matched':
                r['status'], r['diff'] = 'ledger difference', ld
        r['age'] = S.bdays(r['day'], TODAY, r['ccy']) if r['status'] in OPEN else None
    rows.sort(key=lambda r: (str(r['day']), r['account_id'] or '', r['entry']['entry_no'] if r['entry'] else 99, r['ref'] or ''))
    for i, r in enumerate(rows):
        r['row_id'] = f"{r['account_id']}|{r['day']}|{r['entry']['entry_id'] if r['entry'] else (r['exp']['key'] if r['exp'] else 'L-' + str(r['ref']))}"
    try:                                                # resolutions recorded during the day (nostro_day.py)
        from . import nostro_day as ND
        ND.overlay(store, rows, now)
    except Exception:
        pass
    return accts, stmts, days, rows, led


def slim(r):
    e, x = r['exp'], r['entry']
    return dict(row_id=r['row_id'], day=r['day'], account_id=r['account_id'], ccy=r['ccy'], ref=r['ref'], info=r['info'], status=r['status'],
                stmt_amount=r['stmt_amount'], exp_amount=r['exp_amount'], ledger_amount=r.get('ledger_amount'), diff=r.get('diff'),
                ledger_diff=r.get('ledger_diff'), stmt_value_date=r['stmt_value_date'], exp_value_date=r['exp_value_date'], age=r.get('age'),
                trade_id=r.get('trade_id'), entry_id=x['entry_id'] if x else None, statement_msg=r['statement_msg'],
                kind=(e['kind'] if e else ('ledger' if r.get('ledger_only') else 'unknown')), ledger_lines=r.get('ledger_lines') or [],
                payment_msg=e.get('msg_id') if e else None, flow_id=e.get('flow_id') if e else None, uetr=r.get('uetr'),
                cpty=e.get('cpty') if e else None, trades=e.get('trades') if e else None, shared=r.get('ledger_shared', False),
                resolution=r.get('resolution'), was=r.get('was'), pending=r.get('pending', False))


def summary_by(accts, stmts, days, rows, led, now):
    out = []
    for a in accts:
        for d in days:
            st = stmts.get((a['account_id'], d))
            rs = [r for r in rows if r['account_id'] == a['account_id'] and r['day'] == d]
            lg = round(sum(g['amount'] for k, g in led.items() if k[2] == d and k[3] == a['ccy']), 2)
            vis = bool(st and st['visible'])
            stmt_net = round(sum(r['stmt_amount'] for r in rs if r['stmt_amount'] is not None), 2) if vis else None
            exp_net = round(sum(r['exp_amount'] for r in rs if r['exp_amount'] is not None), 2)
            br = [r for r in rs if r['status'] in OPEN]
            out.append(dict(account_id=a['account_id'], ccy=a['ccy'], day=d, statement_msg=st['msg_id'] if st else None, statement_visible=vis,
                            statement_at=st['sent_at'] if st else None, entries=sum(1 for r in rs if r['entry'] is not None), expected=exp_net,
                            statement=stmt_net, ledger=lg, stmt_vs_ledger=round(stmt_net - lg, 2) if stmt_net is not None else None,
                            breaks=len(br), matched=sum(1 for r in rs if r['status'] == 'matched'),
                            status=('awaiting statement' if not vis else ('break' if br else 'reconciled'))))
    return out


def aging(rows):
    b = {'today': 0, '1 day': 0, '2 to 5 days': 0, 'over 5 days': 0}
    for r in rows:
        if r['status'] not in OPEN:
            continue
        a = r['age'] or 0
        b['today' if a == 0 else '1 day' if a == 1 else '2 to 5 days' if a <= 5 else 'over 5 days'] += 1
    return [{'bucket': k, 'n': v} for k, v in b.items()]


def r_list(app, a):
    st = app.store
    now = live.now(st)
    accts, stmts, days, rows, led = recon(st, now)
    fx = S.usd_rates(st)
    by = summary_by(accts, stmts, days, rows, led, now)
    totals = []
    for ac in accts:
        rs = [r for r in rows if r['account_id'] == ac['account_id']]
        br = [r for r in rs if r['status'] in OPEN]
        totals.append(dict(account_id=ac['account_id'], ccy=ac['ccy'], servicer=ac['servicer'], lines=len(rs),
                           matched=sum(1 for r in rs if r['status'] == 'matched'), breaks=len(br),
                           break_amount=round(sum(abs(r['diff'] or 0) for r in br), 2),
                           break_usd=round(sum(abs(r['diff'] or 0) for r in br) * (fx.get(ac['ccy']) or 0), 2),
                           oldest=max([r['age'] or 0 for r in br], default=None) if br else None))
    t_st = stmts.get((accts[0]['account_id'], TODAY)) if accts else None
    run = dict(day=TODAY, statement_at=f'{TODAY} 18:30', ran=bool(t_st and t_st['visible']))
    opn = [r for r in rows if r['status'] in OPEN]
    k = dict(lines=len([r for r in rows if r['status'] != 'awaiting statement']), matched=sum(1 for r in rows if r['status'] == 'matched'),
             breaks=len(opn), break_usd=round(sum(t['break_usd'] for t in totals), 2), awaiting=sum(1 for r in rows if r['status'] == 'awaiting statement'),
             oldest=max([r['age'] or 0 for r in opn], default=0))
    return dict(now=now, today=TODAY, days=days, accounts=accts, rows=[slim(r) for r in rows], by_day=by, totals=totals, aging=aging(rows),
                kpis=k, run=run)


def r_row(app, a):
    st = app.store
    now = live.now(st)
    accts, stmts, days, rows, led = recon(st, now)
    r = next((x for x in rows if x['row_id'] == a['id']), None)
    if r is None:
        raise KeyError(a['id'])
    out = slim(r)
    out['entry'] = r['entry']
    if r['ledger_lines']:
        ph = ','.join('?' * len(r['ledger_lines']))
        out['ledger'] = st.q(f'select line_id, date, book, trade_id, account, ccy, amount_txn, description from ledger_postings where line_id in ({ph}) order by line_id',
                             r['ledger_lines'])
    else:
        out['ledger'] = []
    e = r['exp']
    msgs = []
    if e and e['kind'] == 'payment':
        msgs = st.q(f"""select msg_id, msg_type, step, direction, sent_at, status, ccy, amount, value_date from messages
                        where trade_id = ? and (flow_id = ? or (msg_type like 'sese%' and end_to_end_id = ?)) and {live.vis_ts('sent_at')} order by sent_at""",
                    [e['trade_id'], e['flow_id'], e['e2e'], now])
        if e.get('pay_kind') == 'return':
            msgs = st.q(f"select msg_id, msg_type, step, direction, sent_at, status, ccy, amount, value_date from messages where msg_id = ? and {live.vis_ts('sent_at')}", [e['msg_id'], now])
    out['messages'] = msgs
    return out


def open_breaks(store, now):
    accts, stmts, days, rows, led = recon(store, now)
    fx = S.usd_rates(store)
    out = []
    for r in rows:
        if r['status'] not in OPEN:
            continue
        sev = 'high' if r['status'] in ('amount difference', 'expected but missing', 'unmatched on the statement') else 'medium'
        amt = abs(r['diff'] or r['stmt_amount'] or r['exp_amount'] or 0)
        due = datetime.combine(S.add_bd(r['day'], 1, r['ccy']), S.CUTOFF.get(r['ccy'], S.CUTOFF['USD'])['ny'])
        out.append(dict(source='nostro', kind=f"nostro {r['status']}", ref_type='statement_entry' if r['entry'] else 'nostro_line', ref_id=r['row_id'],
                        trade_id=r.get('trade_id'), severity=sev, opened_at=datetime.combine(r['day'], S.STATEMENT_TIME), due_at=due,
                        owner='Nostro reconciliation', amount_usd=round(amt * (fx.get(r['ccy']) or 0), 2), ccy=r['ccy'],
                        title=f"Nostro {r['account_id']} {r['day']}: {r['status']}" + (f", {r['ccy']} {r['diff']:,.2f}" if r.get('diff') else ''),
                        detail=f"{r['info']}; reference {r['ref']}; statement {r['stmt_amount']}, expected {r['exp_amount']}, ledger {r.get('ledger_amount')}; "
                               f"open {r['age']} business day(s)."))
    return out


def exceptions(store, now):
    return open_breaks(store, now)


def r_summary(app, a):
    ex = open_breaks(app.store, live.now(app.store))
    return dict(count=len(ex), tone='bad' if ex else 'ok')


_last = {}


def on_tick(store, now):
    """At 18:30 the day's statements arrive: emit one 'recon' event with the result of the day's reconciliation."""
    if now < datetime.combine(TODAY, S.STATEMENT_TIME):
        return
    k = now.strftime('%H:%M')
    if _last.get(id(store)) == k:
        return
    _last[id(store)] = k
    if store.q("select count(*) n from nostro_runs where run_key = ?", [f'run:{TODAY}'])[0]['n']:
        return
    accts, stmts, days, rows, led = recon(store, now)
    br = [r for r in rows if r['day'] == TODAY and r['status'] in OPEN]
    allb = [r for r in rows if r['status'] in OPEN]
    store.x('insert into nostro_runs values (?, ?, ?)', [f'run:{TODAY}', now, len(br)])
    live.emit(store, 'recon', f"Nostro reconciliation for {TODAY:%m/%d/%y} run: {len(br)} break(s) today, {len(allb)} open in total",
              sim_ts=datetime.combine(TODAY, S.STATEMENT_TIME), source='nostro', ref_type='screen', ref_id='nostro',
              detail={'breaks_today': len(br), 'open': len(allb)})


ROUTES = {'GET /api/nostro/list': r_list, 'GET /api/nostro/row': r_row, 'GET /api/nostro/summary': r_summary}
