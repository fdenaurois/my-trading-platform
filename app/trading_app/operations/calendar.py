"""Lifecycle calendar (stream C): upcoming events from the live day for N days, and today's rate fixing publications.

Events come from `flows` (payments, swap coupons, FX value dates, bond coupons and redemptions, repo closing legs, bond
settlements), `ref_futures` (last trading days of contracts held) and, for trades booked on the live day without flows yet,
the trade's value date. Fixings needed by floating legs: overnight indices (SOFR, ESTR, SONIA, CORRA) compound daily, so a
publication is needed each business day while an accrual period is open; term indices (EURIBOR, Term SOFR) fix on the
flow's fixing date.

Publication times (clock of the live day is New York time, ET), assumptions stated in the calendar notes below:
  SOFR  08:00 ET next US business day        ESTR  02:00 ET (08:00 CET) next TARGET day
  SONIA 04:00 ET (09:00 London) next London business day     CORRA 09:00 ET next Canadian business day
  EURIBOR 05:00 ET (11:00 CET) on the fixing date             Term SOFR 06:00 ET on the fixing date
A fixing is 'expected' before its time, 'published' when `md_fixings` has the rate and the clock has passed the time,
'awaiting' in the 15 minutes after, then 'missing' (an exception). POST /api/calendar/fixing_hold holds back a publication
to simulate a late fixing (own table calendar_fixing_hold)."""
import json
from datetime import date, datetime, timedelta, time
from functools import lru_cache
from .. import live

LIVE = live.LIVE_DAY
GRACE_MIN = 15

# ---------------------------------------------------------------- business day calendars (same rules as generator/hg/calendars.py)
YEARS = range(2025, 2061)


def _monday_on_or_after(d):
    return d + timedelta(days=(7 - d.weekday()) % 7)


@lru_cache(None)
def _hol(cal):
    try:
        import holidays
    except Exception:                       # no holidays package: the window around the live day, hard coded
        return _FALLBACK.get(cal, set())
    if cal == 'USNY':
        out = set()
        for d in holidays.US(years=YEARS, observed=False).keys():
            if d.weekday() == 6:
                out.add(d + timedelta(days=1))
            elif d.weekday() < 5:
                out.add(d)
        return out
    if cal == 'TARGET':
        return set(holidays.financial_holidays('XECB', years=YEARS).keys())
    if cal == 'GBLO':
        return set(holidays.UK(subdiv='ENG', years=YEARS).keys())
    if cal == 'CATO':
        from dateutil.easter import easter
        out = set()
        for y in YEARS:
            for d in (date(y, 1, 1), date(y, 7, 1), date(y, 9, 30), date(y, 11, 11)):
                out.add(d if d.weekday() < 5 else _monday_on_or_after(d))
            out.add(easter(y) - timedelta(days=2))
            may24 = date(y, 5, 24)
            out.add(may24 - timedelta(days=may24.weekday()))
            out.add(_monday_on_or_after(date(y, 9, 1)))
            out.add(_monday_on_or_after(date(y, 10, 1)) + timedelta(days=7))
            days, d = [], date(y, 12, 25)
            while len(days) < 2:
                if d.weekday() < 5:
                    days.append(d)
                d += timedelta(days=1)
            out.update(days)
        return out
    return set()


_FALLBACK = {
    'USNY': {date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15)},
    'TARGET': {date(2026, 12, 25), date(2027, 1, 1), date(2027, 3, 26), date(2027, 3, 29)},
    'GBLO': {date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1), date(2027, 3, 26), date(2027, 3, 29)},
    'CATO': {date(2026, 11, 11), date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1), date(2027, 3, 26)},
}
CCY_CAL = {'USD': 'USNY', 'EUR': 'TARGET', 'GBP': 'GBLO', 'CAD': 'CATO'}


def is_bd(d, cal):
    return d.weekday() < 5 and d not in _hol(cal)


def add_bd(d, n, cal):
    x, k, step = d, 0, (1 if n >= 0 else -1)
    while k < abs(n):
        x += timedelta(days=step)
        if is_bd(x, cal):
            k += 1
    return x


def bdays(start, end, cal):
    out, x = [], start
    while x <= end:
        if is_bd(x, cal):
            out.append(x)
        x += timedelta(days=1)
    return out


def as_date(v):
    if v is None or isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    return date.fromisoformat(str(v)[:10])


def as_dt(v):
    if v is None or v == '':
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, time(0, 0))
    try:
        return datetime.fromisoformat(str(v).replace('Z', '')[:19])
    except ValueError:
        return None


# ---------------------------------------------------------------- rate indices
INDEX = {
    'SOFR': dict(cal='USNY', kind='overnight', lag=1, at=time(8, 0), admin='Federal Reserve Bank of New York',
                 rule='08:00 ET on the next US business day'),
    'ESTR': dict(cal='TARGET', kind='overnight', lag=1, at=time(2, 0), admin='European Central Bank',
                 rule='08:00 CET (02:00 ET) on the next TARGET day'),
    'SONIA': dict(cal='GBLO', kind='overnight', lag=1, at=time(4, 0), admin='Bank of England',
                  rule='09:00 London (04:00 ET) on the next London business day'),
    'CORRA': dict(cal='CATO', kind='overnight', lag=1, at=time(9, 0), admin='Bank of Canada',
                  rule='09:00 ET on the next Canadian business day'),
    'TSOFR3M': dict(cal='USNY', kind='term', lag=0, at=time(6, 0), admin='CME Group (Term SOFR)',
                    rule='about 06:00 ET on the fixing date'),
    'EURIBOR3M': dict(cal='TARGET', kind='term', lag=0, at=time(5, 0), admin='EMMI', rule='11:00 CET (05:00 ET) on the fixing date'),
    'EURIBOR6M': dict(cal='TARGET', kind='term', lag=0, at=time(5, 0), admin='EMMI', rule='11:00 CET (05:00 ET) on the fixing date'),
}


def pub_time(idx, rate_date):
    i = INDEX[idx]
    d = add_bd(rate_date, i['lag'], i['cal']) if i['lag'] else rate_date
    return datetime.combine(d, i['at'])


def _held(store):
    return {(r['index'], as_date(r['rate_date'])) for r in store.q('select "index", rate_date from calendar_fixing_hold')}


def _md(store, d0, d1):
    return {(r['index'], as_date(r['date'])): r['fixing_pct'] for r in
            store.q('select "index", date, fixing_pct from md_fixings where date between ? and ?', [d0, d1])}


def fixing_state(idx, rate_date, now, md, held):
    pt = pub_time(idx, rate_date)
    have = (idx, rate_date) in md and (idx, rate_date) not in held
    if now < pt:
        st = 'expected' if pt.date() == LIVE else 'scheduled'
    elif have:
        st = 'published'
    elif now < pt + timedelta(minutes=GRACE_MIN):
        st = 'awaiting'
    else:
        st = 'missing'
    return st, pt, (md.get((idx, rate_date)) if have and now >= pt else None)


def _live_trades(store, hh):
    return {r['trade_id']: r for r in store.q(
        f"select t.trade_id, t.product, t.cpty_name, t.book, t.status_at_obs, t.maturity from trades t where {live.vis_trade('t')}", [hh])}


def needed_overnight(store, hh, d0, d1):
    """{index: {rate_date: [trade_id, ...]}} for open compounding periods of visible trades."""
    trades = _live_trades(store, hh)
    out = {}
    rows = store.q("""select trade_id, "index", period_start, period_end from flows
                      where kind = 'ois' and "index" is not null and period_end > ? and period_start <= ?""", [d0, d1])
    for r in rows:
        if r['trade_id'] not in trades or r['index'] not in INDEX:
            continue
        cal = INDEX[r['index']]['cal']
        a, b = max(as_date(r['period_start']), d0), min(as_date(r['period_end']) - timedelta(days=1), d1)
        for d in bdays(a, b, cal):
            out.setdefault(r['index'], {}).setdefault(d, set()).add(r['trade_id'])
    return out


def today_board(store, now=None):
    """Rate publications due on the live day for indices the book needs."""
    now = now or live.now(store)
    hh = now.strftime('%H:%M')
    md, held = _md(store, LIVE - timedelta(days=10), LIVE + timedelta(days=1)), _held(store)
    rows = []
    # overnight: the rate for the previous business day is published today
    need = needed_overnight(store, hh, LIVE - timedelta(days=10), LIVE)
    for idx, i in INDEX.items():
        if i['kind'] != 'overnight' or not is_bd(LIVE, i['cal']):
            continue
        rd = add_bd(LIVE, -1, i['cal'])
        tr = sorted(need.get(idx, {}).get(rd, set()))
        if not tr:
            continue
        st, pt, val = fixing_state(idx, rd, now, md, held)
        rows.append(dict(index=idx, rate_date=rd, publish_at=pt, status=st, fixing_pct=val, trades=tr, admin=i['admin'],
                         rule=i['rule'], kind='Overnight, compounded', held=(idx, rd) in held))
    # term: flows fixing today
    vis = _live_trades(store, hh)
    for r in store.q("""select f.trade_id, f.flow_id, f."index", f.fixing_date from flows f where f.fixing_date = ? and f."index" is not null""", [LIVE]):
        if r['index'] not in INDEX or r['trade_id'] not in vis:
            continue
        st, pt, val = fixing_state(r['index'], LIVE, now, md, held)
        ex = next((x for x in rows if x['index'] == r['index'] and x['rate_date'] == LIVE), None)
        if ex:
            ex['trades'] = sorted(set(ex['trades']) | {r['trade_id']})
            continue
        i = INDEX[r['index']]
        rows.append(dict(index=r['index'], rate_date=LIVE, publish_at=pt, status=st, fixing_pct=val, trades=[r['trade_id']],
                         admin=i['admin'], rule=i['rule'], kind='Term fixing', held=(r['index'], LIVE) in held))
    rows.sort(key=lambda x: x['publish_at'])
    return rows


# ---------------------------------------------------------------- tables
def init(store, reset):
    if reset:
        for t in ('calendar_fixing_hold', 'calendar_fixing_log'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists calendar_fixing_hold ("index" varchar, rate_date date, held_at timestamp, reason varchar)')
    store.x('create table if not exists calendar_fixing_log ("index" varchar, rate_date date, published_at timestamp, fixing_pct double)')


_state = {'last': None, 'real': None}


def on_tick(store, now):
    """Log each publication of the day as it happens (one 'fixing' event per index)."""
    last = _state['last']
    if last and now < last - timedelta(minutes=1):          # clock went back to 07:00: forget what was published after it
        store.x('delete from calendar_fixing_log where published_at > ?', [now])
        store.x("delete from events where source = 'calendar' and sim_ts > ?", [now])
    _state['last'] = now
    import time as _t
    if _state['real'] and _t.time() - _state['real'] < 2:
        return
    _state['real'] = _t.time()
    logged = {(r['index'], as_date(r['rate_date'])) for r in store.q('select "index", rate_date from calendar_fixing_log')}
    for b in today_board(store, now):
        k = (b['index'], b['rate_date'])
        if b['status'] == 'published' and k not in logged:
            store.x('insert into calendar_fixing_log values (?, ?, ?, ?)', [b['index'], b['rate_date'], b['publish_at'], b['fixing_pct']])
            live.emit(store, 'fixing', f"{b['index']} for {b['rate_date'].strftime('%d %b')} published: {b['fixing_pct']:.4f}%",
                      sim_ts=now,
                      source='calendar', ref_type='fixing', ref_id=f"{b['index']}|{b['rate_date']}",
                      detail={'index': b['index'], 'rate_date': str(b['rate_date']), 'fixing_pct': b['fixing_pct']})


def exceptions(store, now):
    out = []
    for b in today_board(store, now):
        if b['status'] != 'missing':
            continue
        out.append(dict(source='calendar', kind='fixing_missing', ref_type='fixing', ref_id=f"{b['index']}|{b['rate_date']}",
                        trade_id=b['trades'][0] if b['trades'] else None, severity='high', opened_at=b['publish_at'] + timedelta(minutes=GRACE_MIN),
                        due_at=b['publish_at'] + timedelta(minutes=60), owner='Rates operations',
                        title=f"{b['index']} fixing for {b['rate_date'].strftime('%d %b')} missing",
                        detail=f"Expected {b['publish_at'].strftime('%H:%M')} ET ({b['rule']}); needed by {len(b['trades'])} trade(s): "
                               f"{', '.join(b['trades'][:6])}", amount_usd=None, ccy=None))
    return out


# ---------------------------------------------------------------- calendar events
TYPE = {'fixed': 'Swap payment', 'ois': 'Swap payment', 'term': 'Swap payment', 'notional': 'Notional exchange',
        'coupon': 'Bond coupon', 'settlement': 'Bond settlement', 'repo': 'Repo maturity'}


def _fx(store):
    r = store.q('select pair, spot from md_fx where date = (select max(date) from md_fx where date <= ?)', [LIVE])
    s = {x['pair']: x['spot'] for x in r}
    return {'USD': 1.0, 'EUR': s.get('EURUSD', 1.1), 'GBP': s.get('GBPUSD', 1.3), 'CAD': 1 / s.get('USDCAD', 1.37)}


def events(store, days=30, now=None):
    now = now or live.now(store)
    hh = now.strftime('%H:%M')
    d0, d1 = LIVE, LIVE + timedelta(days=int(days))
    fx = _fx(store)
    trades = {r['trade_id']: r for r in store.q(
        f"select t.trade_id, t.product, t.product_id, t.family, t.book, t.cpty_name, t.ccy, t.notional, t.value_date, t.maturity, t.contract, "
        f"t.instrument, t.trade_date from trades t where {live.vis_trade('t')}", [hh])}
    pays = {r['flow_id']: r for r in store.q(
        f"""select p.flow_id, p.status, p.msg_id, p.rail, p.uetr, m.sent_at from payments p left join messages m on m.msg_id = p.msg_id
            where p.flow_id is not null""")}
    out = []
    for f in store.q("""select flow_id, trade_id, leg, kind, pay_date, ccy, period_start, period_end, fixing_date, "index", notional, rate_pct,
                        amount, state_at_obs from flows where pay_date between ? and ? order by pay_date, flow_id""", [d0, d1]):
        t = trades.get(f['trade_id'])
        if not t:
            continue
        k = f['kind']
        typ = TYPE.get(k, 'Payment')
        if k == 'principal':
            typ = 'Bond maturity' if f['leg'] == 'bond' else 'FX value date'
        desc = {'Swap payment': f"{(f['leg'] or '').capitalize()} leg {f['index'] or ''} {'' if f['rate_pct'] is None else '%.5f%%' % f['rate_pct']}".replace('  ', ' '),
                'FX value date': f"{(f['leg'] or 'single').capitalize()} leg",
                'Bond coupon': t['instrument'], 'Bond maturity': t['instrument'], 'Bond settlement': t['instrument'],
                'Repo maturity': 'Closing leg, ' + (t['instrument'] or ''), 'Notional exchange': f"{(f['leg'] or '').upper()} notional"}.get(typ, '')
        p = pays.get(f['flow_id'])
        status = 'projected' if f['state_at_obs'] == 'projected' else 'scheduled'
        msg = None
        if as_date(f['pay_date']) == LIVE:
            status = 'due today'
            if p and p['sent_at'] is not None and as_dt(p['sent_at']) <= now:
                status, msg = (p['status'] or 'settled').lower(), p['msg_id']
        amt = f['amount'] or 0.0
        out.append(dict(date=f['pay_date'], time=None, type=typ, trade_id=f['trade_id'], ref=f['flow_id'], product=t['product'],
                        cpty=t['cpty_name'], book=t['book'], ccy=f['ccy'], amount=amt, amount_usd=round(amt * fx.get(f['ccy'], 1.0), 2),
                        direction='Receive' if amt > 0 else 'Pay', desc=desc, status=status, msg_id=msg))
    flowed = {r['trade_id'] for r in store.q('select distinct trade_id from flows')}
    for t in trades.values():                       # live-day trades without flows yet: their value date
        if t['trade_id'] in flowed or t['value_date'] is None:
            continue
        vd = as_date(t['value_date'])
        if d0 <= vd <= d1 and t['family'] not in ('Futures',):
            out.append(dict(date=vd, time=None, type='FX value date' if t['family'] == 'FX' else 'Value date', trade_id=t['trade_id'],
                            ref=t['trade_id'], product=t['product'], cpty=t['cpty_name'], book=t['book'], ccy=t['ccy'],
                            amount=t['notional'], amount_usd=round((t['notional'] or 0) * fx.get(t['ccy'], 1.0), 2), direction='',
                            desc='Booked today, flows not generated yet', status='scheduled', msg_id=None))
    held = {}
    for t in trades.values():
        if t['contract']:
            held.setdefault(t['contract'], []).append(t)
    for fu in store.q('select * from ref_futures where last_trade between ? and ?', [d0, d1]):
        for t in held.get(fu['contract'], []):
            out.append(dict(date=fu['last_trade'], time=None, type='Futures last trading day', trade_id=t['trade_id'], ref=fu['contract'],
                            product=t['product'], cpty=fu['exchange'], book=t['book'], ccy=fu['ccy'], amount=t['notional'], amount_usd=None,
                            direction='', desc=f"{fu['name']}, {int(t['notional'] or 0)} contracts", status='scheduled', msg_id=None))
    # fixings
    md, hld = _md(store, d0 - timedelta(days=10), d1), _held(store)
    need = needed_overnight(store, hh, d0 - timedelta(days=7), d1)
    for idx, by in need.items():
        for rd, tr in by.items():
            st, pt, val = fixing_state(idx, rd, now, md, hld)
            if not (d0 <= pt.date() <= d1):
                continue
            out.append(dict(date=pt.date(), time=pt.strftime('%H:%M'), type='Rate fixing', trade_id=sorted(tr)[0], trades=sorted(tr),
                            ref=f'{idx}|{rd}', product='Overnight index', cpty=INDEX[idx]['admin'], book='', ccy=None, amount=None,
                            amount_usd=None, direction='', desc=f"{idx} for {rd.strftime('%d %b')}, needed by {len(tr)} trade(s)",
                            status=st, fixing_pct=val, msg_id=None))
    for f in store.q("""select trade_id, flow_id, "index", fixing_date, rate_pct from flows where fixing_date between ? and ?""", [d0 - timedelta(days=3), d1]):
        if f['trade_id'] not in trades or f['index'] not in INDEX:
            continue
        st, pt, val = fixing_state(f['index'], as_date(f['fixing_date']), now, md, hld)
        if not (d0 <= pt.date() <= d1):
            continue
        out.append(dict(date=pt.date(), time=pt.strftime('%H:%M'), type='Rate fixing', trade_id=f['trade_id'], trades=[f['trade_id']],
                        ref=f['flow_id'], product='Term index', cpty=INDEX[f['index']]['admin'], book=trades[f['trade_id']]['book'],
                        ccy=None, amount=None, amount_usd=None, direction='', desc=f"{f['index']} fixing for the next period",
                        status=st, fixing_pct=val, msg_id=None))
    out.sort(key=lambda e: (str(e['date']), e['time'] or '99', e['type'], e['trade_id'] or ''))
    for i, e in enumerate(out):
        e['key'] = f"{e['type']}|{e['ref']}|{e['date']}"
    return out


def r_events(app, a):
    days = max(1, min(int(a.get('days') or 30), 180))
    now = live.now(app.store)
    ev = events(app.store, days, now)
    types = sorted({e['type'] for e in ev})
    typ = a.get('type')
    if typ:
        ev = [e for e in ev if e['type'] == typ]
    q = (a.get('q') or '').lower()
    if q:
        ev = [e for e in ev if q in ' '.join(str(e.get(k) or '') for k in ('trade_id', 'cpty', 'desc', 'ref', 'book', 'type')).lower()]
    board = today_board(app.store, now)
    today = [e for e in ev if e['date'] == LIVE]
    kp = dict(events=len(ev), today=len(today), payments_today=sum(1 for e in today if e['type'] not in ('Rate fixing',)),
              fixings_published=sum(1 for b in board if b['status'] == 'published'), fixings_due=len(board),
              fixings_missing=sum(1 for b in board if b['status'] == 'missing'),
              next7=sum(1 for e in ev if as_date(e['date']) <= LIVE + timedelta(days=7)),
              usd_in=round(sum(e['amount_usd'] or 0 for e in ev if (e['amount_usd'] or 0) > 0 and e['type'] != 'Futures last trading day'), 2),
              usd_out=round(sum(e['amount_usd'] or 0 for e in ev if (e['amount_usd'] or 0) < 0), 2))
    return dict(now=now, days=days, from_=LIVE, to=LIVE + timedelta(days=days), events=ev, board=board, kpis=kp, types=types)


def r_board(app, a):
    return today_board(app.store)


def r_hold(app, b):
    idx, rd = b.get('index'), as_date(b.get('rate_date') or b.get('date'))
    if idx not in INDEX or rd is None:
        raise ValueError('index and rate_date are required')
    app.store.x('delete from calendar_fixing_hold where "index" = ? and rate_date = ?', [idx, rd])
    if b.get('hold', True):
        app.store.x('insert into calendar_fixing_hold values (?, ?, ?, ?)', [idx, rd, live.now(app.store), b.get('reason') or 'simulated late publication'])
        app.store.x('delete from calendar_fixing_log where "index" = ? and rate_date = ?', [idx, rd])
    return dict(index=idx, rate_date=rd, held=bool(b.get('hold', True)))


ROUTES = {'GET /api/calendar/events': r_events, 'GET /api/calendar/fixings': r_board, 'POST /api/calendar/fixing_hold': r_hold}
