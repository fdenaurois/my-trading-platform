"""Live trade feed: the trades booked during the live day (Tue 15 Dec 2026), written into the base tables.

init(store, reset) generates HG_LIVE_TRADES trades (default 400) with the generator itself (generator/hg: same product mix,
pricing and conventions as bulk.py, fixed seed), all dated 15 Dec 2026 and booked between 07:30 and 17:30, and writes for
each one exactly the rows the base holds for a trade: trades, legs, security_trades, flows, blotter_values, valuations,
valuations_by_ccy, pnl_daily, pnl_period, ledger_postings (15 Dec, previous close 14 Dec), gl_journal (batch GLB261215),
the flash rows of its book for 15 Dec, risk, risk_buckets, confirmations, trade_reports and its messages
(messages.Builder: CDM execution, confirmations both ways, clearing, trade reports and acknowledgements).
A `trade` event is scheduled at each trade time and a `message` event at each message's sent_at, so the trades and
messages appear as the clock passes them.

Live trades settle after 15 Dec (repos start the next business day), so they bring no cash to 15 Dec and the bank
statements still equal the nostro postings.

Tables owned: feed_trades (the live trades and their booking time), feed_gl (GL lines added), feed_flash (flash
adjustments). Base tables written (stream A only): see the list above."""
import os, sys, json, time, random, threading
from datetime import date, datetime, timedelta

from .. import live

HERE = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'generator'))
if GEN not in sys.path:
    sys.path.insert(0, GEN)

LIVE_DAY = live.LIVE_DAY
PREV = date(2026, 12, 14)
SEED = 20261216
SOURCE = 'live feed'
_cache = {}
_lock = threading.Lock()


# ---------------- market (built once per process)
def market():
    """(history, Pricer). calibrate.build() solves the anchor factors; cached for the life of the process."""
    with _lock:
        if 'p' not in _cache:
            from hg.calibrate import build
            from hg.pricing import Pricer
            h = build()
            _cache['h'], _cache['p'] = h, Pricer(h)
        return _cache['h'], _cache['p']


# ---------------- live trade generator: bulk.py conventions, every trade on 15 Dec
def _live_gen_class():
    from hg import bulk
    from hg.calendars import adjust, add_bd, CCY_CAL
    from hg.instruments import Flow
    from hg.refdata import SECURITIES

    class LiveGen(bulk.Gen):
        def day(self, recent=0.5):
            return LIVE_DAY

        def time(self):
            m = self.r.randint(7 * 60 + 30, 17 * 60 + 30)
            return f'{m // 60:02d}:{m % 60:02d}'

        def repo(self):
            """bulk.Gen.repo with the cash leg starting the next business day (tom/next and term repos), so the live
            day carries no settlement."""
            r, p = self.r, self.p
            ccy = r.choice(['USD', 'EUR'])
            td = self.day(recent=0.6)
            st = add_bd(td, 1, [CCY_CAL[ccy]])
            en = adjust(st + timedelta(days=r.choice([1, 7, 14, 30, 31])), [CCY_CAL[ccy]], 'F')
            lends = r.random() < 0.5
            cash = self.size(10e6, 100e6, 5e6)
            m = p.mkt(td)
            gc = m.fwd_simple(ccy, st, en) * 100 + {'USD': -0.02, 'EUR': -0.10}[ccy]
            bp = r.choice([0, 2, 5])
            rate = round(gc + (bp if lends else -bp) / 100, 4)
            coll = r.choice([s for s, b in SECURITIES.items() if b.ccy == ccy and b.issuer_key in ('UST', 'DBR', 'FRTR')])
            cp = r.choice([c for c in bulk.CLIENTS + bulk.DEALERS if bulk.CP[c]['csa'] == 'Yes'])
            far = round(cash * (1 + rate / 100 * (en - st).days / 360), 2)
            flows = ([Flow(st, ccy, -cash, 'repo', ('REPO',), 'cash'), Flow(en, ccy, far, 'repo', ('REPO',), 'cash')] if lends else
                     [Flow(st, ccy, cash, 'repo', ('REPO',), 'cash'), Flow(en, ccy, -far, 'repo', ('REPO',), 'cash')])
            return dict(product='Repo', book=f'REPO-{ccy}-{"NY" if ccy == "USD" else "LDN"}', cpty_id=cp, trade_date=td, trade_time=self.time(),
                        ccy=ccy, notional=cash, rate=rate, value_date=st, maturity=en,
                        direction='Hargrove lends cash (reverse repo)' if lends else 'Hargrove borrows cash (repo)',
                        margin=f"GC {'+' if lends else '-'} {bp} bp" if bp else 'at GC', channel=r.choice(['Voice', 'Electronic platform']),
                        collateral=coll, flows=flows)
    return LiveGen, bulk


def generate(p, existing_ids, n, seed=SEED):
    """n trades booked on 15 Dec, in the bulk.py layout (same mix, pricing and identifiers scheme), sorted by time."""
    from hg.refdata import HARGROVE_LEI
    LiveGen, bulk = _live_gen_class()
    g = LiveGen(p, [{'trade_id': x} for x in existing_ids], seed)
    out = []
    for product, k in bulk.counts(n).items():
        for _ in range(k):
            t = g.one(product)
            t['trade_id'] = g.tid(product, t['trade_date'])
            t.setdefault('status', 'live')
            t.setdefault('linked_trade', '')
            t.setdefault('cleared_at', '')
            t['source'] = SOURCE
            t['uti'] = HARGROVE_LEI + t['trade_id'] if product not in ('Bond', 'Future', 'FX Spot') else ''
            out.append(t)
    out.sort(key=lambda t: (t['trade_time'], t['trade_id']))
    return out


# ---------------- downstream records, as run_sample.py builds them
DER = ('FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap')
REGIME = {'HGB-NY': ('CFTC Part 45', 'DTCC Data Repository (US)'), 'HGB-LDN': ('UK EMIR', 'DTCC GTR UK'),
          'HGB-FRA': ('EMIR', 'DTCC GTR EU'), 'HGB-TOR': ('CSA (Canada)', 'DTCC Data Repository (US), Canada')}


def tdt(t, minutes=0):
    return datetime.combine(t['trade_date'], datetime.strptime(t['trade_time'], '%H:%M').time()) + timedelta(minutes=minutes)


def conf_row(t, CP, rnd):
    """confirmations row (run_sample.py): our confirmation 20 minutes after the trade, the counterparty's reply one to
    three hours after it."""
    if t['product'] == 'Future':
        return None
    cp = CP[t['cpty_id']]
    if t['product'] in ('FX Spot', 'FX Forward', 'FX Swap'):
        meth = 'MT300 over Swift' if cp['type'] == 'dealer' else ('Electronic platform affirmation' if cp['type'] in ('fund', 'hedge fund', 'asset manager', 'insurer') else 'MT300 and email PDF')
    elif t['product'] in ('Interest Rate Swap', 'Cross-Currency Swap'):
        meth = 'OSTTRA affirmation and CCP registration' if t.get('cleared_at') else ('OSTTRA Connect and long-form confirmation' if cp['type'] == 'corporate' else 'OSTTRA affirmation')
    elif t['product'] == 'Bond':
        meth = 'DTCC CTM matching' if t['ccy'] == 'USD' else 'Euroclear matching'
    else:
        meth = 'Repo platform confirmation'
    sent = tdt(t, 20)
    # cleared swaps register within minutes; other replies take one to three hours, and arrive before 18:40 so the day sees them
    wait = rnd.randint(2, 10) if t.get('cleared_at') else rnd.randint(60, 180)
    back = min(sent + timedelta(minutes=wait), max(sent + timedelta(minutes=5), sent.replace(hour=18, minute=40)))
    return dict(trade_id=t['trade_id'], counterparty=cp['name'] if not t.get('executing_cpty') else CP[t['executing_cpty']]['name'],
                method=meth, sent_at=sent, matched_at=back, status='Matched')


def report_row(t, BK):
    if t['product'] not in DER:
        return None
    from hg.calendars import add_bd
    reg, tr = REGIME[BK[t['book']]['entity_id']]
    return dict(trade_id=t['trade_id'], uti=t['uti'], regime=reg, repository=tr, action='NEWT', submitted_at=tdt(t, 60),
                deadline=add_bd(t['trade_date'], 1, ['USNY']), status='Accepted')


# ---------------- writing
def _clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v if v != '' else None
    if hasattr(v, 'to_pydatetime'):
        return v.to_pydatetime()
    if hasattr(v, 'item') and not isinstance(v, (list, dict)):
        v = v.item()
    if isinstance(v, float) and v != v:
        return None
    return v


def _cols(store, table):
    return [r['column_name'] for r in store.q("select column_name from information_schema.columns where table_name = ? order by ordinal_position", [table])]


def insert(store, table, rows):
    if not rows:
        return 0
    cols = _cols(store, table)
    sql = f"insert into {table} ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})"
    store.xmany(sql, [[_clean(r.get(c)) for c in cols] for r in rows])
    return len(rows)


def emit_many(store, evs):
    """Batch version of live.emit (same columns), so 1,000 trades and their messages schedule in one insert."""
    if not evs:
        return
    with live._lock:
        eid = store.q('select coalesce(max(event_id), 0) n from events')[0]['n']
        now = datetime.now()
        rows = []
        for e in evs:
            eid += 1
            rows.append([eid, None, e['sim_ts'], e['kind'], e.get('source', ''), e.get('ref_type'), e.get('ref_id'), e.get('trade_id'),
                         e['title'], json.dumps(e.get('detail') or {}, default=str), now])
        store.xmany('insert into events values (?, null, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [r[:1] + r[2:] for r in rows])


def ensure(store, reset):
    if reset:
        for t in ('feed_trades', 'feed_gl', 'feed_flash'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists feed_trades (trade_id varchar, trade_time varchar, product varchar, book varchar, cpty_id varchar,
               day_one_pnl_usd double, n_messages integer, created_real timestamp)""")
    store.x('create table if not exists feed_gl (gl_line_id varchar)')
    store.x('create table if not exists feed_flash (book varchar, date date, new_business double, mtd double, qtd double, ytd double, inserted boolean)')


TRADE_TABLES = ['trades', 'legs', 'security_trades', 'flows', 'blotter_values', 'valuations', 'valuations_by_ccy', 'pnl_daily', 'pnl_period',
                'ledger_postings', 'risk', 'risk_buckets', 'messages', 'confirmations', 'trade_reports']


def purge(store):
    """Remove what an earlier init wrote (live trades still in the base tables without a reset of the working copy)."""
    ids = [r['trade_id'] for r in store.q("select trade_id from trades where source = ?", [SOURCE])]
    if not ids:
        return 0
    for t in TRADE_TABLES[1:] + ['trades']:          # trades last: the others select the live ids from it
        store.x(f"delete from {t} where trade_id in (select trade_id from trades where source = ?)", [SOURCE])
    if store.q("select count(*) n from information_schema.tables where table_name = 'feed_gl'")[0]['n']:
        store.x('delete from gl_journal where gl_line_id in (select gl_line_id from feed_gl)')
        for r in store.q('select * from feed_flash'):
            if r['inserted']:
                store.x('delete from flash where book = ? and date = ?', [r['book'], r['date']])
            else:
                store.x('update flash set new_business = round(new_business - ?, 2), total = round(total - ?, 2), mtd = round(mtd - ?, 2), '
                        'qtd = round(qtd - ?, 2), ytd = round(ytd - ?, 2) where book = ? and date = ?',
                        [r['new_business'], r['new_business'], r['mtd'], r['qtd'], r['ytd'], r['book'], r['date']])
    if store.q("select count(*) n from information_schema.tables where table_name = 'events'")[0]['n']:
        store.x("delete from events where source = 'feed'")
    return len(ids)


def build_rows(store, n, seed=SEED):
    """Generate n live trades and every row they bring. Returns (trades, {table: rows}, events)."""
    import pandas as pd
    from hg.engine import Engine, DAILY, BASES, OBS
    from hg.market import Market
    from hg.refdata import SECURITIES, COUNTERPARTIES, BOOKS, ENTITIES
    from hg.rows import trade_rows, dv01, product_id
    from hg.reports import risk_buckets
    from hg.messages import Builder
    from hg.rows import trade_messages
    from hg.instruments import yf
    h, p = market()
    CP = {c['cpty_id']: c for c in COUNTERPARTIES}
    BK = {b['book_id']: b for b in BOOKS}
    existing = [r['trade_id'] for r in store.q('select trade_id from trades')]
    LT = generate(p, existing, n, seed)
    E = Engine(p, LT)
    products = store.q('select product_id, atlas_template from products')
    rnd = random.Random(seed)
    out = {k: [] for k in TRADE_TABLES}
    m_obs = p.mkt(OBS)

    for t in LT:
        tr, lg, st = trade_rows(t, p, E, LT, products, product_id(t))
        out['trades'].append(tr)
        out['legs'] += lg
        if st:
            out['security_trades'].append(st)
        out['risk'].append(dict(trade_id=t['trade_id'], date=OBS, dv01_usd=dv01(t, OBS, p)))
        # flows, as run_sample.py states them at the observation close
        k = 0
        for f in t['flows']:
            k += 1
            amt = p.amount(f, m_obs)
            rate = f.fixed_rate if f.kind == 'fixed' else None
            if f.kind in ('ois', 'term') and f.start:
                rate = round(amt / (f.sign * f.notional * yf(f.dc, f.start, f.end)) * 100 - f.spread, 6) if f.notional else None
            out['flows'].append(dict(flow_id=f"{t['trade_id']}-F{k:03d}", trade_id=t['trade_id'], leg=f.leg, kind=f.kind, pay_date=f.pay, ccy=f.ccy,
                                     period_start=f.start, period_end=f.end, fixing_date=f.fixing_date, index=f.index, notional=f.notional or None,
                                     rate_pct=rate, spread_pct=f.spread or None, day_count=f.dc if f.start else None, amount=amt,
                                     state_at_obs='settled' if f.pay <= OBS else ('known' if (f.amount is not None or (f.kind == 'term' and f.fixing_date <= OBS)
                                                                                         or (f.kind == 'ois' and f.end <= OBS)) else 'projected')))
        # valuations on 15 Dec
        mtm, cash = E.state(t, OBS)
        tot = 0.0
        for c in sorted(set(mtm) | set(cash)):
            v = mtm.get(c, 0.0) + cash.get(c, 0.0)
            tot += v * m_obs.usd_per(c)
            out['valuations_by_ccy'].append(dict(trade_id=t['trade_id'], date=OBS, ccy=c, mtm_ccy=round(mtm.get(c, 0.0), 2),
                                                 cash_balance_ccy=round(cash.get(c, 0.0), 2), swept_ccy=0.0, value_ccy=round(v, 2),
                                                 usd_per_ccy=round(m_obs.usd_per(c), 6), value_usd=round(v * m_obs.usd_per(c), 2)))
        price = None
        if t['product'] == 'Future':
            price = E.fut_px(t['future'], min(OBS, t['maturity']))
        elif t['product'] == 'Bond':
            b = SECURITIES[t['security_id']]
            price = round(p.bond_clean(b, m_obs, b.settle_date(OBS)), 4)
        val = dict(trade_id=t['trade_id'], book=t['book'], date=OBS, mtm_usd=round(E.usd(mtm, OBS), 2), cash_usd=round(E.usd(cash, OBS), 2),
                   value_usd=round(tot, 2), price=price)
        out['valuations'].append(val)
        # P&L: the whole day-one value is new business; MTD, QTD and YTD equal the day
        a = E.attribution(t, PREV, OBS)
        dtd = round(a['total'], 2)
        out['pnl_daily'].append(dict(trade_id=t['trade_id'], book=t['book'], date=OBS, new_business=dtd, carry=0.0, rates_prices=0.0,
                                     fx_translation=0.0, total=dtd))
        out['pnl_period'].append(dict(trade_id=t['trade_id'], book=t['book'], date=OBS, dtd=dtd, mtd=dtd, qtd=dtd, ytd=dtd))
        live_ = (t['product'] == 'Future' and OBS <= t['maturity']) or any(f.pay > OBS for f in t['flows'])
        out['blotter_values'].append(dict(trade_id=t['trade_id'], book=t['book'], date=OBS, dtd=dtd, mtd=dtd, qtd=dtd, ytd=dtd,
                                          mtm_usd=val['mtm_usd'], cash_usd=val['cash_usd'], value_usd=val['value_usd'],
                                          status='Live' if live_ else 'Matured'))
        c = conf_row(t, CP, rnd)
        if c:
            out['confirmations'].append(c)
        r = report_row(t, BK)
        if r:
            out['trade_reports'].append(r)

    # ledger: 15 Dec postings with the previous close on 14 Dec (initial recognition), numbered after the base
    seq0 = store.q("select coalesce(max(try_cast(split_part(posting_id, '-', 2) as integer)), 0) s from ledger_postings")[0]['s']
    line0 = store.q("select coalesce(max(try_cast(substr(line_id, 2) as integer)), 0) s from ledger_postings")[0]['s']
    for i, t in enumerate(LT, 1):
        for row in E.postings(t, PREV, OBS, seq0 + i, target=round(E.pnl(t, PREV, OBS), 2)):
            line0 += 1
            row['line_id'] = f'L{line0:07d}'
            out['ledger_postings'].append(row)

    # risk buckets (key-rate DV01)
    out['risk_buckets'] = risk_buckets(LT, p, Market, OBS, None)

    # messages
    fl = pd.DataFrame(out['flows'])
    MB = Builder(LT, CP, out['trades'], out['legs'], fl, pd.DataFrame(), pd.DataFrame(out['confirmations']), E, DAILY, BASES['MTD'], seed=seed)
    MB.secs = {r['trade_id']: r for r in out['security_trades']}
    MB.rep = pd.DataFrame(out['trade_reports']) if out['trade_reports'] else pd.DataFrame(columns=['trade_id'])
    MB.margin = None
    for t in LT:
        trade_messages(MB, t)
    msgs = sorted(MB.msgs, key=lambda m: (m['sent_at'], m['msg_id']))
    m0 = store.q("select coalesce(max(try_cast(substr(msg_id, 2) as integer)), 0) s from messages")[0]['s']
    ren = {}
    for i, m in enumerate(msgs, 1):
        ren[m['msg_id']] = f'M{m0 + i:06d}'
    for m in msgs:
        m['msg_id'] = ren[m['msg_id']]
        if m.get('related_ref') in ren:
            m['related_ref'] = ren[m['related_ref']]
    out['messages'] = msgs

    # events: each trade at its time, each message at its sent_at (the same titles as live.seed)
    evs = []
    for t in LT:
        evs.append(dict(kind='trade', title=f"New trade {t['trade_id']}: {t['product']}, {CP[t['cpty_id']]['name']}", sim_ts=tdt(t), source='feed',
                        ref_type='trade', ref_id=t['trade_id'], trade_id=t['trade_id'],
                        detail={'direction': t.get('direction'), 'instrument': next(r['instrument'] for r in out['trades'] if r['trade_id'] == t['trade_id'])}))
    for m in msgs:
        evs.append(dict(kind='message', title=f"{m['msg_type']}: {m['step']}", sim_ts=m['sent_at'], source='feed', ref_type='message',
                        ref_id=m['msg_id'], trade_id=m['trade_id'], detail={'event': m['event']}))
    return LT, out, evs


def gl_lines(store, postings):
    """GL journal lines for the live postings: summarised by book, account and currency in batch GLB261215, numbered after the base."""
    books = {r['book_id']: r for r in store.q('select book_id, entity_id, cost_center from ref_books')}
    agg = {}
    for r in postings:
        k = (r['book'], r['account'], r['account_name'], r['ccy'])
        a = agg.setdefault(k, [0.0, 0.0])
        a[0] += r['amount_txn']
        a[1] += r['amount_usd']
    n0 = store.q("select coalesce(max(try_cast(substr(gl_line_id, 2) as integer)), 0) s from gl_journal")[0]['s']
    rows = []
    for (book, acct, name, ccy), (txn, usd) in sorted(agg.items()):
        if round(txn, 2) == 0 and round(usd, 2) == 0:
            continue
        n0 += 1
        b = books[book]
        rows.append(dict(gl_line_id=f'G{n0:07d}', batch_id=f'GLB{LIVE_DAY:%y%m%d}', posting_date=LIVE_DAY, entity_id=b['entity_id'], book=book,
                         cost_center=b['cost_center'], account=acct, account_name=name, ccy=ccy, amount_txn=round(txn, 2), amount_usd=round(usd, 2),
                         source='Trading sub-ledger'))
    by = {}
    for r in rows:
        by.setdefault(r['book'], []).append(r)
    for book, rs in by.items():                 # residual cent to the largest line of the book, as hg.reports.gl_journal does
        resid = round(sum(r['amount_usd'] for r in rs), 2)
        if resid:
            big = max(rs, key=lambda r: abs(r['amount_usd']))
            big['amount_usd'] = round(big['amount_usd'] - resid, 2)
    return rows


def init(store, reset=False):
    t0 = time.time()
    have = store.q("select count(*) n from trades where source = ?", [SOURCE])[0]['n']
    if have and not reset:
        ensure(store, False)
        return
    if have:                                    # live rows still in the base tables: take them out first (needs feed_gl, feed_flash)
        purge(store)
    ensure(store, True)
    n = int(os.environ.get('HG_LIVE_TRADES', '400'))
    if n <= 0:
        return
    LT, out, evs = build_rows(store, n)
    for table in TRADE_TABLES:
        insert(store, table, out[table])
    gl = gl_lines(store, out['ledger_postings'])
    insert(store, 'gl_journal', gl)
    store.xmany('insert into feed_gl values (?)', [[r['gl_line_id']] for r in gl])
    # flash: the book rows of 15 Dec take the live trades' new business
    add = {}
    for r in out['pnl_daily']:
        add[r['book']] = round(add.get(r['book'], 0.0) + r['total'], 2)
    for book, x in sorted(add.items()):
        ex = store.q('select count(*) n from flash where book = ? and date = ?', [book, LIVE_DAY])[0]['n']
        if ex:
            store.x('update flash set new_business = round(new_business + ?, 2), total = round(total + ?, 2), mtd = round(mtd + ?, 2), '
                    'qtd = round(qtd + ?, 2), ytd = round(ytd + ?, 2) where book = ? and date = ?', [x, x, x, x, x, book, LIVE_DAY])
        else:
            store.x('insert into flash (book, date, new_business, carry, rates_prices, fx_translation, total, mtd, qtd, ytd) '
                    'values (?, ?, ?, 0, 0, 0, ?, ?, ?, ?)', [book, LIVE_DAY, x, x, x, x, x])
        store.x('insert into feed_flash values (?, ?, ?, ?, ?, ?, ?)', [book, LIVE_DAY, x, x, x, x, not ex])
    nmsg = {}
    for m in out['messages']:
        nmsg[m['trade_id']] = nmsg.get(m['trade_id'], 0) + 1
    store.xmany('insert into feed_trades values (?, ?, ?, ?, ?, ?, ?, ?)',
                [[r['trade_id'], r['trade_time'], r['product'], r['book'], r['cpty_id'], r['day_one_pnl_usd'], nmsg.get(r['trade_id'], 0), datetime.now()]
                 for r in out['trades']])
    emit_many(store, evs)
    try:
        store.x('checkpoint')
    except Exception:
        pass                                    # another write in flight; DuckDB checkpoints on its own
    _cache['init_seconds'] = round(time.time() - t0, 2)
    _cache['init_counts'] = {k: len(v) for k, v in out.items()} | {'gl_journal': len(gl), 'events': len(evs)}
    print(f"ops_feed: {len(LT)} live trades written in {_cache['init_seconds']} s", flush=True)


# ---------------- routes
def r_status(app, a):
    s = app.store
    hm = live.hhmm(s)
    rows = s.q('select f.trade_id, f.trade_time, f.product, f.book, t.cpty_name, f.day_one_pnl_usd, f.n_messages from feed_trades f '
               'join trades t using (trade_id) order by f.trade_time, f.trade_id')
    booked = [r for r in rows if r['trade_time'] <= hm]
    nxt = next((r for r in rows if r['trade_time'] > hm), None)
    return dict(total=len(rows), booked=len(booked), next=nxt, clock=hm, init_seconds=_cache.get('init_seconds'),
                init_counts=_cache.get('init_counts'), trades=booked if a.get('all') != '1' else rows)


def r_checks(app, a):
    from .. import check_live
    return check_live.run(app.store.q)


ROUTES = {'GET /api/feed/status': r_status, 'GET /api/feed/checks': r_checks}
