"""Orders and execution (stream E, front office, screen `execution`).

For each trade booked on the live day: the order or request for quote (RFQ) that produced it, built once from the trades
(seeded) and stored, and compared with the booking at query time.
  channel and venue   from trades.channel: voice (desk line or voice broker), RFQ (multi-dealer platform, swap execution
                      facility, repo platform), single-dealer (Hargrove's own platform, streamed price) and CLOB (futures,
                      central limit order book through an execution gateway). Venue names are fictional
  times               order received, pre-trade check (ops_pretrade.plan, the same seeded times), quotes received, executed,
                      booked (trades.trade_time)
  quotes              RFQ only. Hargrove asks (dealer counterparty, or the executing broker of a cleared swap): the dealers on
                      the counterparty list quote and the winner is the booked counterparty at the booked price. A client asks
                      (client counterparty): Hargrove and two or three dealers quote, Hargrove wins at the booked price
  slippage            against the model mid at execution, as ops_validation measures it: the trade's day-one value (bonds: the
                      price against security_trades.mid_price_at_trade; futures: the settlement price). Positive is a cost to
                      Hargrove, negative is better than mid. In USD and in bp of the USD notional
  best execution      best quote taken, or the reason when not (seeded on one RFQ)
Seeded RFQs that were not traded: no quote accepted before expiry, or traded away.

Exceptions: late booking (execution to booking over 15 minutes, also while still unbooked; medium), best quote not taken
without a reason (high), booked terms differing from the execution record (price, near rate, notional or counterparty: an
amendment of trades.rate shows it; high).

Tables: execution_meta (build stamp), execution_orders (one per order or RFQ), execution_quotes (RFQ quotes),
execution_actions (best execution reasons recorded by people)."""
import json, zlib, random
from datetime import date, datetime, timedelta
from .. import live
from ..front_office import pretrade as PT

D = live.LIVE_DAY
SEED = 20261217
LATE_MIN = 15
VENUE = {
    'Voice': ('Voice', 'Hargrove desk line (recorded)'),
    'Interdealer broker': ('Voice', 'Ashgrove Partners (voice broker)'),
    'Multi-dealer platform': ('RFQ', 'Tradewell MDP'),
    'SEF': ('RFQ', 'Northbridge SEF'),
    'Electronic platform': ('RFQ', 'Calder Repo Exchange'),
    'Single-dealer platform': ('Single-dealer', 'Hargrove Direct'),
    'Exchange': ('CLOB', 'Hollis futures gateway'),
}
# quote step by product, in the product's price unit
STEP = {'FX Spot': 0.00004, 'FX Forward': 0.00005, 'FX Swap': 0.00003, 'Interest Rate Swap': 0.0015, 'Cross-Currency Swap': 0.003,
        'Bond': 0.02, 'Repo': 0.01, 'Future': 0.0}
DP = {'FX Spot': 5, 'FX Forward': 5, 'FX Swap': 5, 'Interest Rate Swap': 5, 'Cross-Currency Swap': 4, 'Bond': 4, 'Repo': 4, 'Future': 6}


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _r(*parts):
    return random.Random(zlib.crc32(':'.join(str(p) for p in (SEED,) + parts).encode()))


def init(store, reset=False):
    if reset:
        for t in ('execution_meta', 'execution_orders', 'execution_quotes', 'execution_actions'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists execution_meta (built_at timestamp, n_orders integer, n_rfq integer, n_not_traded integer)')
    store.x("""create table if not exists execution_orders (order_id varchar, trade_id varchar, kind varchar, channel varchar, venue varchar,
               side varchar, desk varchar, book varchar, trader varchar, product varchar, cpty_id varchar, cpty_name varchar, winner_id varchar,
               winner_name varchar, direction varchar, instrument varchar, ccy varchar, notional double, notional_usd double,
               received_at timestamp, checked_at timestamp, quotes_at timestamp, executed_at timestamp, expires_at timestamp,
               exec_price double, exec_near double, mid double, slippage_usd double, slippage_bp double, native_dev double, native_unit varchar,
               best_taken boolean, best_reason varchar, outcome varchar, note varchar)""")
    store.x("""create table if not exists execution_quotes (order_id varchar, dealer_id varchar, dealer_name varchar, price double, quoted_at timestamp,
               rank integer, winner boolean, note varchar)""")
    store.x("""create table if not exists execution_actions (action_id integer, order_id varchar, action varchar, author varchar, comment varchar,
               sim_ts timestamp, origin varchar, created_real timestamp)""")


def built(store):
    return _has(store, 'execution_meta') and store.q('select count(*) n from execution_meta')[0]['n'] > 0


def ensure(store):
    if built(store):
        return True
    with live._lock:
        if built(store):
            return True
        if not _has(store, 'execution_orders'):
            init(store, False)
        if not PT.ready(store):
            return False
        build(store)
        return True


# ---------------------------------------------------------------- price direction and the model mid
def hargrove_buys(t):
    """True when a higher price is worse for Hargrove (Hargrove buys the price: buys the currency, the bond or the future,
    pays fixed, pays the spread, borrows cash)."""
    d = (t['direction'] or '').lower()
    p = t['product']
    if p in ('FX Spot', 'FX Forward'):
        return d.startswith('buy')
    if p == 'FX Swap':                            # the far leg carries the price: "sell EUR near, buy EUR far"
        return d.split(',')[-1].strip().startswith('buy')
    if p == 'Interest Rate Swap':
        return d.startswith('pay')
    if p == 'Cross-Currency Swap':                # the spread leg: "pay SOFR on USD, receive ESTR + spread on EUR"
        cl = next((c.strip() for c in d.split(';')[0].split(',') if 'spread' in c), '')
        return cl.startswith('pay')
    if p == 'Repo':
        return 'borrow' in d
    return d.startswith('buy')


def mid_and_slippage(t, usd, sectr, futpx):
    """(mid, slippage_usd, slippage_bp of USD notional, native deviation, native unit) at execution. Positive slippage is a
    cost to Hargrove against the model mid."""
    p = t['product']
    n_usd = abs(t['notional'] or 0) * usd.get(t['ccy'], 1.0)
    rate = t['rate']
    buys = hargrove_buys(t)
    sgn = 1 if buys else -1
    if p == 'Bond':
        s = sectr.get(t['trade_id'])
        mid = s['mid_price_at_trade'] if s and s['mid_price_at_trade'] is not None else rate
        cost = (rate - mid) / 100 * abs(t['notional']) * usd.get(t['ccy'], 1.0) * sgn
        return mid, round(cost, 2), round(cost / n_usd * 1e4, 3) if n_usd else 0.0, round((rate - mid) * sgn, 4), 'points'
    if p == 'Future':
        mid = futpx.get((t['trade_date'], t['contract']), rate)
        return mid, 0.0, 0.0, round((rate - mid) * sgn, 6), 'price'
    cost = -(t['day_one_pnl_usd'] or 0.0)
    bp = cost / n_usd * 1e4 if n_usd else 0.0
    yrs = max((t['maturity'] - t['value_date']).days / 365.25, 1 / 365.25) if t['maturity'] and t['value_date'] else 1.0
    if p in ('FX Spot', 'FX Forward', 'FX Swap'):
        q = usd.get(t.get('ccy2') or 'USD', 1.0)
        per = (cost / q) / abs(t['notional']) if t['notional'] else 0.0
        return round(rate - sgn * per, 6), round(cost, 2), round(bp, 3), round(bp, 3), 'bp of notional'
    if p in ('Interest Rate Swap', 'Cross-Currency Swap'):
        run = cost / (n_usd * yrs) * 1e4 if n_usd else 0.0
        return round(rate - sgn * run / 100, 6), round(cost, 2), round(bp, 3), round(run, 3), 'bp running'
    if p == 'Repo':
        y = max((t['maturity'] - t['value_date']).days, 1) / 360
        run = cost / (n_usd * y) * 1e4 if n_usd else 0.0
        return round(rate - sgn * run / 100, 6), round(cost, 2), round(bp, 3), round(run, 3), 'bp a year'
    return rate, round(cost, 2), round(bp, 3), round(bp, 3), 'bp of notional'


# ---------------------------------------------------------------- build
def build(store):
    trades = PT.live_trades(store)
    P = PT.plan(trades)
    usd, fx = PT._usd(store)
    cps = {r['cpty_id']: r for r in store.q('select * from ref_counterparties')}
    dealers = [k for k, v in sorted(cps.items()) if v['type'] == 'dealer']
    sectr = {r['trade_id']: r for r in store.q('select trade_id, mid_price_at_trade from security_trades')}
    futpx = {(r['date'], r['contract']): r['settlement_price'] for r in store.q('select date, contract, settlement_price from md_futures_repo')}
    store.x('delete from execution_orders')
    store.x('delete from execution_quotes')
    orders, quotes, evs = [], [], []
    req_rfqs = []
    for i, t in enumerate(trades, 1):
        p = P[t['trade_id']]
        r = _r('ord', t['trade_id'])
        try:                                      # the terms as captured at execution (a later amendment of trades does not move them)
            cap = json.loads(t.get('terms_json') or '{}')
        except Exception:
            cap = {}
        t = dict(t, rate=cap.get('rate', t['rate']), near_rate=cap.get('near_rate', t['near_rate']), notional=cap.get('notional', t['notional']))
        kind, venue = VENUE.get(t['channel'] or 'Voice', ('Voice', 'Hargrove desk line (recorded)'))
        if t['channel'] == 'Exchange':
            ex = (store.q('select exchange from ref_futures where contract = ?', [t['contract']]) or [{'exchange': ''}])[0]['exchange']
            venue = f'Hollis futures gateway ({ex})' if ex else venue
        winner = t['executing_cpty_id'] or t['cpty_id']
        side = 'Hargrove asks' if (cps.get(winner) or {}).get('type') in ('dealer', 'CCP') else 'Client asks'
        if kind == 'CLOB':
            side = 'Hargrove order'
        elif kind != 'RFQ':
            side = 'Hargrove asks' if side == 'Hargrove asks' else 'Client order'
        mid, sl_usd, sl_bp, ndev, nunit = mid_and_slippage(t, usd, sectr, futpx)
        oid = f"{'RFQ' if kind == 'RFQ' else 'ORD'}-{i:04d}"
        o = dict(order_id=oid, trade_id=t['trade_id'], kind=kind, channel=t['channel'], venue=venue, side=side, desk=t['desk'], book=t['book'],
                 trader=None, product=t['product'], cpty_id=t['cpty_id'], cpty_name=t['cpty_name'], winner_id=winner,
                 winner_name=(cps.get(winner) or {}).get('name', winner), direction=t['direction'], instrument=t['instrument'], ccy=t['ccy'],
                 notional=t['notional'], notional_usd=round(abs(t['notional'] or 0) * usd.get(t['ccy'], 1.0), 2), received_at=p['received'],
                 checked_at=p['checked'], quotes_at=None, executed_at=p['executed'], expires_at=None, exec_price=t['rate'],
                 exec_near=t['near_rate'], mid=mid, slippage_usd=sl_usd, slippage_bp=sl_bp, native_dev=ndev, native_unit=nunit,
                 best_taken=True, best_reason=None, outcome='executed', note=None)
        o['trader'] = r.choice(PT.TRADERS.get(t['desk'], ['Sam Okafor']))
        if kind == 'RFQ':
            qs = rfq_quotes(t, o, p, cps, dealers, r)
            quotes += qs
            o['quotes_at'] = max(q['quoted_at'] for q in qs) if qs else None
            if o['side'] == 'Hargrove asks':
                req_rfqs.append((o, qs))
            o['best_reason'] = f"Best of {len(qs)} quotes taken" if qs else None
        elif kind == 'Voice':
            o['note'] = 'Price agreed on a recorded line' + (' through the voice broker' if t['channel'] == 'Interdealer broker' else '')
            o['best_reason'] = 'Voice: price checked against the model mid and the dealer screens at execution'
        elif kind == 'Single-dealer':
            o['note'] = 'Client clicked the streamed price'
            o['best_reason'] = 'Streamed price within the client spread schedule'
        else:
            o['note'] = 'Order filled on the central limit order book'
            o['best_reason'] = 'Filled at the best bid or offer on the book'
        orders.append(o)
        evs.append(dict(kind='execution', sim_ts=o['executed_at'], ref_id=oid,
                        title=f"Executed {oid}: {t['product']} with {o['winner_name']} on {venue}, slippage {sl_bp:+.2f} bp",
                        detail={'trade_id': t['trade_id'], 'kind': kind}))
    # best quote not taken, with a reason: the first Hargrove request in seeded order
    if req_rfqs:
        o, qs = sorted(req_rfqs, key=lambda x: zlib.crc32(f"{SEED}:best:{x[0]['trade_id']}".encode()))[0]
        others = [q for q in qs if not q['winner']]
        if others:
            w = next(q for q in qs if q['winner'])
            b = others[0]
            buys = hargrove_buys(dict(product=o['product'], direction=o['direction']))
            step = STEP.get(o['product'], 0.0) or 0.0001
            b['price'] = round(w['price'] - step if buys else w['price'] + step, DP.get(o['product'], 6))
            b['note'] = 'Best price, for half the size only'
            for k, q in enumerate(sorted(qs, key=lambda q: q['price'] if buys else -q['price']), 1):
                q['rank'] = k
            o['best_taken'] = False
            o['best_reason'] = (f"Best quote from {b['dealer_name']} was for half the size; full size taken from {w['dealer_name']} "
                                f"at the next best price")
    # RFQs that were not traded
    nt = not_traded(store, trades, cps, dealers, usd, fx)
    for o, qs in nt:
        orders.append(o)
        quotes += qs
        evs.append(dict(kind='execution', sim_ts=o['expires_at'], ref_id=o['order_id'],
                        title=f"RFQ {o['order_id']} not traded: {o['product']} {o['instrument']} with {o['cpty_name']}, {o['outcome']}",
                        detail={'outcome': o['outcome']}))
    cols = ['order_id', 'trade_id', 'kind', 'channel', 'venue', 'side', 'desk', 'book', 'trader', 'product', 'cpty_id', 'cpty_name', 'winner_id',
            'winner_name', 'direction', 'instrument', 'ccy', 'notional', 'notional_usd', 'received_at', 'checked_at', 'quotes_at', 'executed_at',
            'expires_at', 'exec_price', 'exec_near', 'mid', 'slippage_usd', 'slippage_bp', 'native_dev', 'native_unit', 'best_taken', 'best_reason',
            'outcome', 'note']
    store.xmany(f"insert into execution_orders ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [[o[k] for k in cols] for o in orders])
    qc = ['order_id', 'dealer_id', 'dealer_name', 'price', 'quoted_at', 'rank', 'winner', 'note']
    if quotes:
        store.xmany('insert into execution_quotes values (?, ?, ?, ?, ?, ?, ?, ?)', [[q[k] for k in qc] for q in quotes])
    store.x("delete from events where source = 'execution' and seq is null")
    live.emit_many(store, [dict(e, source='execution', ref_type='execution', trade_id=None) for e in evs])
    store.x('delete from execution_meta')
    store.x('insert into execution_meta values (?, ?, ?, ?)', [datetime.now(), len(orders), sum(1 for o in orders if o['kind'] == 'RFQ'), len(nt)])
    print(f"ops_execution: {len(orders)} orders built ({sum(1 for o in orders if o['kind'] == 'RFQ')} RFQs, {len(nt)} not traded)", flush=True)


def rfq_quotes(t, o, p, cps, dealers, r):
    """Quotes of an RFQ: the winner at the booked price, the others worse for the side that asked."""
    prod = t['product']
    step = STEP.get(prod, 0.0001) or 0.0001
    dp = DP.get(prod, 6)
    buys = hargrove_buys(t)
    win = o['winner_id']
    if o['side'] == 'Hargrove asks':
        panel = [win] + [d for d in dealers if d != win]
        panel = panel[:max(3, min(5, len(panel)))]
        worse = 1 if buys else -1                 # Hargrove buys: other quotes are higher
    else:
        others = [d for d in dealers]
        r.shuffle(others)
        panel = ['HARGROVE'] + others[:r.randint(2, 3)]
        worse = -1 if buys else 1                 # the client sells what Hargrove buys: other quotes are lower for the client
    span = max(1.0, (p['executed'] - p['checked']).total_seconds() - 2)
    out = []
    for k, d in enumerate(panel):
        is_w = k == 0
        price = t['rate'] if is_w else round(t['rate'] + worse * step * r.randint(1, 6), dp)
        name = 'Hargrove Bank, N.A.' if d == 'HARGROVE' else (cps.get(d) or {}).get('name', d)
        qt = p['checked'] + timedelta(seconds=round(r.uniform(1.0, span * 0.8), 1))
        out.append(dict(order_id=o['order_id'], dealer_id=d, dealer_name=name, price=price, quoted_at=qt.replace(microsecond=0), rank=None,
                        winner=is_w, note='booked counterparty' if is_w and d != 'HARGROVE' else ('Hargrove quote, accepted' if is_w else None)))
    better_low = (worse == 1)
    for k, q in enumerate(sorted(out, key=lambda q: (q['price'] if better_low else -q['price'], not q['winner'])), 1):
        q['rank'] = k
    return out


def not_traded(store, trades, cps, dealers, usd, fx):
    """Seeded RFQs with no trade: expired without an accepted quote, or traded away by the client."""
    out = []
    T = lambda h, mi, s=0: datetime(2026, 12, 15, h, mi, s)
    clients = [k for k, v in sorted(cps.items()) if v['type'] not in ('dealer', 'CCP')]
    eur = fx.get('EURUSD', 1.104)
    ust = next((t for t in trades if t['product'] == 'Bond' and t['ccy'] == 'USD'), None)
    irs = next((t for t in trades if t['product'] == 'Interest Rate Swap' and t['ccy'] == 'EUR'), None)
    specs = []
    if ust and clients:
        specs.append(dict(at=T(9, 5, 12), side='Client asks', cpty=clients[len(clients) // 2], product='Bond', desk='Government Bonds', book=ust['book'],
                          direction='Sell', instrument=ust['instrument'], ccy='USD', notional=20e6, price=ust['rate'], venue='Tradewell MDP',
                          outcome='traded away', note='Client traded with another dealer; Hargrove quote second best (cover)'))
    if irs:
        specs.append(dict(at=T(13, 40, 30), side='Hargrove asks', cpty=None, product='Interest Rate Swap', desk='Rates', book=irs['book'],
                          direction='Pay fixed', instrument=irs['instrument'], ccy='EUR', notional=50e6, price=irs['rate'], venue='Northbridge SEF',
                          outcome='expired', note='No quote inside the trader limit price; RFQ left to expire'))
    if clients:
        specs.append(dict(at=T(16, 50, 5), side='Client asks', cpty=clients[-1], product='FX Forward', desk='FX', book='FX-FWD-NY',
                          direction='Buy EUR', instrument='EURUSD 3M forward', ccy='EUR', notional=10e6, price=round(eur + 0.0036, 5),
                          venue='Tradewell MDP', outcome='expired', note='Client did not accept any quote before expiry'))
    for n, s in enumerate(specs, 1):
        r = _r('nt', n)
        oid = f'RFQ-N{n:03d}'
        o = dict(order_id=oid, trade_id=None, kind='RFQ', channel='RFQ', venue=s['venue'], side=s['side'], desk=s['desk'], book=s['book'],
                 trader=r.choice(PT.TRADERS.get(s['desk'], ['Sam Okafor'])), product=s['product'],
                 cpty_id=s['cpty'] or '', cpty_name=(cps.get(s['cpty']) or {}).get('name', 'Dealer panel') if s['cpty'] else 'Dealer panel',
                 winner_id=None, winner_name=None, direction=s['direction'], instrument=s['instrument'], ccy=s['ccy'], notional=s['notional'],
                 notional_usd=round(s['notional'] * usd.get(s['ccy'], 1.0), 2), received_at=s['at'], checked_at=s['at'] + timedelta(seconds=6),
                 quotes_at=None, executed_at=None, expires_at=s['at'] + timedelta(minutes=r.choice([2, 3, 5])), exec_price=None, exec_near=None,
                 mid=s['price'], slippage_usd=None, slippage_bp=None, native_dev=None, native_unit=None, best_taken=None, best_reason=None,
                 outcome=s['outcome'], note=s['note'])
        step = STEP.get(s['product'], 0.0001)
        dp = DP.get(s['product'], 6)
        buys = hargrove_buys(dict(product=s['product'], direction=s['direction']))
        panel = (['HARGROVE'] + dealers[:r.randint(2, 3)]) if s['side'] == 'Client asks' else dealers[:5]
        qs = []
        for k, d in enumerate(panel):
            off = step * r.randint(1, 5)
            price = round(s['price'] + (off if buys else -off) * (1 if s['side'] == 'Hargrove asks' else -1), dp)
            qs.append(dict(order_id=oid, dealer_id=d, dealer_name='Hargrove Bank, N.A.' if d == 'HARGROVE' else cps[d]['name'], price=price,
                           quoted_at=(o['checked_at'] + timedelta(seconds=r.randint(3, 40))), rank=None, winner=False,
                           note='Hargrove quote' if d == 'HARGROVE' else None))
        for k, q in enumerate(sorted(qs, key=lambda q: q['price']), 1):
            q['rank'] = k
        o['quotes_at'] = max(q['quoted_at'] for q in qs)
        out.append((o, qs))
    return out


# ---------------------------------------------------------------- derived state
def records(store, now=None):
    now = now or live.now(store)
    hm = now.strftime('%H:%M')
    rows = store.q(f"select * from execution_orders where {live.vis_ts('received_at')} order by received_at, order_id", [now])
    tv = {r['trade_id']: r for r in store.q(f"""select t.trade_id, t.trade_date, t.trade_time, t.rate, t.near_rate, t.notional, t.cpty_id,
                                                t.executing_cpty_id, t.price_display from trades t where t.trade_date = ? and {live.vis_trade('t')}""", [D, hm])}
    acts = {}
    for a in store.q(f"select * from execution_actions where {live.vis_ts('sim_ts')} order by sim_ts, action_id", [now]):
        acts.setdefault(a['order_id'], []).append(a)
    out = []
    for o in rows:
        o = dict(o)
        ex = o['executed_at'] if o['executed_at'] and o['executed_at'] <= now else None
        t = tv.get(o['trade_id']) if o['trade_id'] else None
        o['booked_at'] = PT.booked_dt(t) if t else None
        o['actions'] = acts.get(o['order_id'], [])
        if o['actions'] and not o['best_taken']:
            o['best_reason'] = o['actions'][-1]['comment'] or o['best_reason']
        o['visible_exec'] = bool(ex)
        if not o['trade_id']:
            o['status'] = 'Open' if now < o['expires_at'] else ('Traded away' if o['outcome'] == 'traded away' else 'Expired')
        elif not ex:
            o['status'] = 'Quoting' if o['kind'] == 'RFQ' else 'Working'
        elif not t:
            o['status'] = 'Executed, awaiting booking'
        else:
            o['status'] = 'Booked'
        if ex:
            end = o['booked_at'] or now
            o['exec_to_book_min'] = round((end - ex).total_seconds() / 60, 1)
            o['late'] = o['exec_to_book_min'] > LATE_MIN
        else:
            o['exec_to_book_min'], o['late'] = None, False
        diffs = []
        if t:
            if o['exec_price'] is not None and t['rate'] is not None and abs(o['exec_price'] - t['rate']) > 1e-9:
                diffs.append(dict(field='price', executed=o['exec_price'], booked=t['rate']))
            if o['exec_near'] is not None and t['near_rate'] is not None and abs(o['exec_near'] - t['near_rate']) > 1e-9:
                diffs.append(dict(field='near rate', executed=o['exec_near'], booked=t['near_rate']))
            if o['notional'] is not None and t['notional'] is not None and abs(o['notional'] - t['notional']) > 0.005:
                diffs.append(dict(field='notional', executed=o['notional'], booked=t['notional']))
            if o['winner_id'] and o['winner_id'] not in (t['cpty_id'], t['executing_cpty_id']):
                diffs.append(dict(field='counterparty', executed=o['winner_id'], booked=t['executing_cpty_id'] or t['cpty_id']))
        o['diffs'] = diffs
        o['booked_price'] = t['rate'] if t else None
        o['booked_display'] = t['price_display'] if t else None
        o['best_missing'] = bool(ex and o['kind'] == 'RFQ' and o['best_taken'] is False and not (o['best_reason'] or '').strip())
        if not ex and o['trade_id']:                       # nothing after the clock: hide execution numbers until executed
            for k in ('exec_price', 'exec_near', 'slippage_usd', 'slippage_bp', 'native_dev'):
                o[k] = None
        out.append(o)
    return out


def quotes_of(store, oid, now):
    return store.q(f"select * from execution_quotes where order_id = ? and {live.vis_ts('quoted_at')} order by rank, dealer_name", [oid, now])


def kpis(rows):
    done = [r for r in rows if r['visible_exec']]
    closed_nt = [r for r in rows if not r['trade_id'] and r['status'] != 'Open']
    taker = [r for r in done if r['side'] in ('Hargrove asks', 'Hargrove order') and r['slippage_bp'] is not None]
    client = [r for r in done if r['side'] in ('Client asks', 'Client order') and r['slippage_bp'] is not None]
    allsl = [r['slippage_bp'] for r in done if r['slippage_bp'] is not None]
    return dict(orders=len(rows), executed=len(done), not_traded=len(closed_nt), open=sum(1 for r in rows if r['status'] in ('Open', 'Quoting', 'Working')),
                fill_ratio=round(len(done) / (len(done) + len(closed_nt)), 4) if (done or closed_nt) else None,
                avg_slippage_bp=round(sum(allsl) / len(allsl), 3) if allsl else None,
                avg_taker_bp=round(sum(r['slippage_bp'] for r in taker) / len(taker), 3) if taker else None,
                avg_client_bp=round(sum(r['slippage_bp'] for r in client) / len(client), 3) if client else None,
                slippage_usd=round(sum(r['slippage_usd'] or 0 for r in done), 2),
                late=sum(1 for r in rows if r['late']), rfq=sum(1 for r in rows if r['kind'] == 'RFQ'),
                best_not_taken=sum(1 for r in done if r['best_taken'] is False), best_missing=sum(1 for r in rows if r['best_missing']),
                differs=sum(1 for r in rows if r['diffs']))


# ---------------------------------------------------------------- live
def on_tick(store, now):
    if not built(store):
        ensure(store)


def on_rewind(store, at):
    if _has(store, 'execution_actions'):
        store.x("delete from execution_actions where origin = 'user' and sim_ts > ?", [at])


def exceptions(store, now):
    if not built(store):
        return []
    out = []
    for r in records(store, now):
        if r['late']:
            ex = r['executed_at']
            out.append(dict(source='execution', kind='late booking', ref_type='execution', ref_id=r['order_id'], trade_id=r['trade_id'] if r['booked_at'] else None,
                            severity='medium', opened_at=ex + timedelta(minutes=LATE_MIN), due_at=ex + timedelta(minutes=LATE_MIN), owner='Front office',
                            screen='execution',
                            title=f"{r['trade_id']} {r['product']} with {r['cpty_name']}: " + (f"booked {r['exec_to_book_min']:.0f} minutes after execution"
                                                                                               if r['booked_at'] else f"executed {r['exec_to_book_min']:.0f} minutes ago, not booked"),
                            detail=f"Executed at {ex:%H:%M:%S} on {r['venue']}" + (f", booked at {r['booked_at']:%H:%M}" if r['booked_at'] else ', not booked yet')
                                   + f"; limit {LATE_MIN} minutes", amount_usd=r['notional_usd'], ccy=r['ccy']))
        if r['best_missing']:
            out.append(dict(source='execution', kind='best quote not taken', ref_type='execution', ref_id=r['order_id'], trade_id=r['trade_id'] if r['booked_at'] else None,
                            severity='high', opened_at=r['executed_at'], due_at=r['executed_at'] + timedelta(hours=1), owner='Front office', screen='execution',
                            title=f"{r['order_id']} {r['product']}: best quote not taken and no reason recorded",
                            detail=f"Taken from {r['winner_name']} on {r['venue']}; a better quote was on the RFQ", amount_usd=r['notional_usd'], ccy=r['ccy']))
        if r['diffs']:
            out.append(dict(source='execution', kind='booking differs from execution', ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'],
                            severity='high', opened_at=r['booked_at'], due_at=r['booked_at'] + timedelta(minutes=30), owner='Front office', screen='execution',
                            title=f"{r['trade_id']} {r['product']} with {r['cpty_name']}: booked {', '.join(d['field'] for d in r['diffs'])} differs from the execution",
                            detail='; '.join(f"{d['field']}: executed {d['executed']}, booked {d['booked']}" for d in r['diffs']) + f" ({r['order_id']}, {r['venue']})",
                            amount_usd=r['notional_usd'], ccy=r['ccy']))
    return out


# ---------------------------------------------------------------- routes
def _brief(r):
    return {k: v for k, v in r.items() if k != 'actions'}


def r_list(app, a):
    s = app.store
    now = live.now(s)
    if not ensure(s):
        return dict(now=now, building=True, kpis=kpis([]), rows=[])
    rows = records(s, now)
    k = kpis(rows)
    ch = a.get('kind')
    if ch and ch != 'All':
        rows = [r for r in rows if r['kind'] == ch]
    st = a.get('status')
    if st and st != 'All':
        if st == 'Exceptions':
            rows = [r for r in rows if r['late'] or r['best_missing'] or r['diffs']]
        elif st == 'Late booking':
            rows = [r for r in rows if r['late']]
        elif st == 'Not traded':
            rows = [r for r in rows if not r['trade_id']]
        elif st == 'Best quote not taken':
            rows = [r for r in rows if r['best_taken'] is False and r['visible_exec']]
        else:
            rows = [r for r in rows if r['status'] == st]
    if a.get('q'):
        ql = a['q'].lower()
        rows = [r for r in rows if ql in f"{r['order_id']} {r['trade_id'] or ''} {r['cpty_name']} {r['winner_name'] or ''} {r['instrument']} {r['venue']} {r['product']}".lower()]
    rows.sort(key=lambda r: r['received_at'], reverse=True)
    return dict(now=now, kpis=k, rows=[_brief(r) for r in rows], late_minutes=LATE_MIN)


def r_order(app, a):
    s = app.store
    now = live.now(s)
    ensure(s)
    oid = a.get('id')
    r = next((x for x in records(s, now) if x['order_id'] == oid or (oid and x['trade_id'] == oid)), None)
    if not r:
        raise KeyError(f'{oid} not found or not visible yet')
    r['quotes'] = quotes_of(s, r['order_id'], now)
    r['can_explain'] = bool(r['visible_exec'] and r['kind'] == 'RFQ' and r['best_taken'] is False)
    pre = s.q(f"select order_id, outcome from pretrade_orders where trade_id = ? and {live.vis_ts('checked_at')}", [r['trade_id'], now]) \
        if r['trade_id'] and _has(s, 'pretrade_orders') else []
    r['pretrade'] = pre[0] if pre else None
    return r


def r_explain(app, b):
    s = app.store
    ensure(s)
    now = live.now(s)
    oid = b.get('order_id')
    r = next((x for x in records(s, now) if x['order_id'] == oid), None)
    if not r:
        raise ValueError(f'{oid} is not visible yet')
    if not (r['visible_exec'] and r['kind'] == 'RFQ' and r['best_taken'] is False):
        raise ValueError(f'{oid}: the best quote was taken, no reason needed')
    author = (b.get('author') or '').strip()
    comment = (b.get('comment') or '').strip()
    if not author or not comment:
        raise ValueError('author and reason are required')
    aid = s.q('select coalesce(max(action_id), 0) + 1 n from execution_actions')[0]['n']
    s.x('insert into execution_actions values (?, ?, ?, ?, ?, ?, ?, ?)', [aid, oid, 'best execution reason', author, comment, now, 'user', datetime.now()])
    live.emit(s, 'execution', f"Best execution reason recorded on {oid} by {author}: {comment}", sim_ts=now, source='execution', ref_type='execution',
              ref_id=oid, trade_id=r['trade_id'] if r['booked_at'] else None, detail={'action': 'explain', 'author': author}, action=True)
    live.release(s)
    return dict(ok=True, action_id=aid, order_id=oid, at=now)


ROUTES = {
    'GET /api/execution/list': r_list,
    'GET /api/execution/order': r_order,
    'POST /api/execution/explain': r_explain,
}
