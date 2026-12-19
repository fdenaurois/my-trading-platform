"""Liquidity (stream F, front office and risk, screen `liquidity`).

Cash ladder by currency (USD, EUR, GBP, CAD), read every time from the working tables:
  opening    today's opening balance of the cash account: ref_accounts.opening_balance plus the statement entries valued before
             today (as ops_settle does)
  buckets    net flows of the trades visible at the clock (live.vis_trade) from the flows table (known and projected amounts),
             paid after the previous close (pay date from today on): today, D+1, D+2, D+3 to D+5 (business days of the currency's
             payment calendar, ops_settle.add_bd), to 2 weeks, to 1 month, to 3 months, to 1 year, beyond (calendar)
  cumulative opening plus the net flows up to the end of each bucket
Futures variation margin is not in the flows table (settled daily with the clearing house) and is left out.
Minimum liquidity buffer per currency: illustrative fixed amounts (BUFFER). A shortfall is an exception when the cumulative
position falls below the buffer in any bucket up to 1 month (high when today or D+1, medium after).
Today's payments against each currency's cut-off come from ops_settle.items_view (status, cut-off, minutes left).

Routes: GET /api/liquidity/ladder, GET /api/liquidity/cell?ccy=&bucket=
No tables of its own."""
import calendar
from datetime import date, datetime, timedelta
from .. import live

TODAY = live.LIVE_DAY
CCYS = ['USD', 'EUR', 'GBP', 'CAD']
BUFFER = {'USD': 1500e6, 'EUR': 75e6, 'GBP': 30e6, 'CAD': 25e6}       # illustrative, set for this demo
BUCKETS = [('T', 'Today'), ('D1', 'D+1'), ('D2', 'D+2'), ('D5', 'D+3 to D+5'), ('2W', 'To 2 weeks'), ('1M', 'To 1 month'),
           ('3M', 'To 3 months'), ('1Y', 'To 1 year'), ('XL', 'Beyond 1 year')]
WATCH_IDX = 5                                                         # T, D1, D2, D5, 2W, 1M are watched


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def ends(ccy):
    from ..operations.settle import add_bd
    return [TODAY, add_bd(TODAY, 1, ccy), add_bd(TODAY, 2, ccy), add_bd(TODAY, 5, ccy), TODAY + timedelta(days=14), _add_months(TODAY, 1),
            _add_months(TODAY, 3), _add_months(TODAY, 12), date(9999, 12, 31)]


def bucket_of(d, e):
    for i, x in enumerate(e):
        if d <= x:
            return i
    return len(e) - 1


def openings(store):
    accts = {a['ccy']: a for a in store.q('select * from ref_accounts')}
    prior = {r['account_id']: r['s'] for r in store.q("""select account_id, coalesce(sum(case when cdt_dbt = 'CRDT' then amount else -amount end), 0) s
                                                          from statement_entries where value_date < ? group by 1""", [TODAY])}
    return {c: dict(account_id=a['account_id'], servicer=a['servicer'], rail=a['rail'],
                    opening=round((a['opening_balance'] or 0.0) + (prior.get(a['account_id']) or 0.0), 2)) for c, a in accts.items()}


def flows(store, now):
    return store.q(f"""select f.flow_id, f.trade_id, f.leg, f.kind, f.pay_date, f.ccy, f.amount, f.state_at_obs, t.product, t.book, t.cpty_name,
                              t.trade_date, t.trade_time
                       from flows f join trades t on t.trade_id = f.trade_id
                       where f.pay_date >= ? and {live.vis_trade('t')} and f.amount is not null and abs(f.amount) > 0.005
                       order by f.pay_date, f.ccy, f.trade_id, f.flow_id""", [TODAY, now.strftime('%H:%M')])


def ladder(store, now):
    op = openings(store)
    fl = flows(store, now)
    out = []
    for c in CCYS:
        e = ends(c)
        net = [0.0] * len(BUCKETS)
        n = [0] * len(BUCKETS)
        inflow = [0.0] * len(BUCKETS)
        outflow = [0.0] * len(BUCKETS)
        for f in fl:
            if f['ccy'] != c:
                continue
            i = bucket_of(f['pay_date'], e)
            net[i] += f['amount']
            n[i] += 1
            if f['amount'] > 0:
                inflow[i] += f['amount']
            else:
                outflow[i] += f['amount']
        o = op.get(c, dict(opening=0.0, account_id=None, servicer=None, rail=None))
        cum, run, lows = [], o['opening'], []
        for i in range(len(BUCKETS)):
            run += net[i]
            cum.append(round(run, 2))
        buf = BUFFER.get(c, 0.0)
        short = [i for i in range(WATCH_IDX + 1) if cum[i] < buf]
        out.append(dict(ccy=c, account_id=o['account_id'], servicer=o['servicer'], rail=o['rail'], opening=o['opening'], buffer=buf,
                        ends=[str(x) if x.year < 9999 else None for x in e],
                        cells=[dict(bucket=BUCKETS[i][0], label=BUCKETS[i][1], net=round(net[i], 2), inflow=round(inflow[i], 2), outflow=round(outflow[i], 2),
                                    n=n[i], cum=cum[i], headroom=round(cum[i] - buf, 2), short=cum[i] < buf, watched=i <= WATCH_IDX)
                               for i in range(len(BUCKETS))],
                        min_cum=min(cum[:WATCH_IDX + 1]), shortfall=[BUCKETS[i][0] for i in short],
                        first_short=BUCKETS[short[0]][1] if short else None))
    return out


def today_payments(store, now):
    from ..operations.settle import items_view, CUTOFF, cutoff_dt
    its = items_view(store, now, TODAY, TODAY)
    out = []
    for c in CCYS:
        mine = [i for i in its if i['ccy'] == c]
        co = cutoff_dt(c, TODAY)
        out.append(dict(ccy=c, rail=CUTOFF[c]['rail'], cutoff=co, cutoff_label=f"{co:%H:%M} NY ({CUTOFF[c]['local']})", passed=now >= co,
                        minutes_left=max(0, int((co - now).total_seconds() // 60)),
                        n=len(mine), pay_out=round(sum(i['amount'] for i in mine if i['amount'] < 0), 2),
                        receive_in=round(sum(i['amount'] for i in mine if i['amount'] > 0), 2),
                        settled=sum(1 for i in mine if i['status'] == 'settled'), released=sum(1 for i in mine if i['status'] == 'released'),
                        scheduled=sum(1 for i in mine if i['status'] == 'scheduled'), held=sum(1 for i in mine if i['status'] == 'held'),
                        failed=sum(1 for i in mine if i['status'] == 'failed'),
                        open_out=round(sum(i['amount'] for i in mine if i['amount'] < 0 and i['status'] in ('scheduled', 'released', 'held')), 2)))
    return out


def exceptions(store, now):
    out = []
    for r in ladder(store, now):
        if not r['shortfall']:
            continue
        i = next(k for k, c in enumerate(r['cells']) if c['short'] and c['watched'])
        cell = r['cells'][i]
        sev = 'high' if i <= 1 else 'medium'
        out.append(dict(source='liquidity', kind='liquidity buffer shortfall', ref_type='currency', ref_id=r['ccy'], trade_id=None, severity=sev,
                        opened_at=now, due_at=now + timedelta(hours=1), owner='Treasury', screen='liquidity',
                        title=f"Liquidity buffer shortfall {r['ccy']}: {cell['label']} cumulative {r['ccy']} {cell['cum']:,.0f}",
                        detail=f"Cumulative cash position {r['ccy']} {cell['cum']:,.0f} below the minimum buffer of {r['buffer']:,.0f} "
                               f"(shortfall {abs(cell['headroom']):,.0f}) in bucket {cell['label']}; buckets short up to 1 month: {', '.join(r['shortfall'])}.",
                        amount_usd=None, ccy=r['ccy']))
    return out


def r_ladder(app, a):
    s = app.store
    now = live.now(s)
    lad = ladder(s, now)
    try:
        pays = today_payments(s, now)
    except Exception as e:                       # the settlement module is optional for the ladder
        pays = []
    return dict(now=now, today=TODAY, buckets=[dict(id=b, label=l) for b, l in BUCKETS], watched_to='1M', ladder=lad, payments=pays,
                buffers=BUFFER, shortfalls=sum(1 for r in lad if r['shortfall']),
                note='Buffers are illustrative fixed amounts set for this demo. Futures variation margin is settled daily and not in the ladder.')


def r_cell(app, a):
    s = app.store
    now = live.now(s)
    c, b = a.get('ccy'), a.get('bucket')
    ids = [x[0] for x in BUCKETS]
    if c not in CCYS or b not in ids:
        raise ValueError('ccy and bucket are required')
    e = ends(c)
    i = ids.index(b)
    rows = [f for f in flows(s, now) if f['ccy'] == c and bucket_of(f['pay_date'], e) == i]
    lo = e[i - 1] + timedelta(days=1) if i else TODAY
    return dict(ccy=c, bucket=b, label=BUCKETS[i][1], start=lo, end=e[i] if e[i].year < 9999 else None, rows=rows,
                net=round(sum(f['amount'] for f in rows), 2), n=len(rows), now=now)


ROUTES = {'GET /api/liquidity/ladder': r_ladder, 'GET /api/liquidity/cell': r_cell}
