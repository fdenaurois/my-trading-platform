"""Recalculation: derived data follows market data overrides and trade amendments.

What triggers it (checked on the clock tick, at most every 2 seconds)
  - a market data override that becomes active or stops being active (Market Data Overrides: approved, closed, expired);
  - an amendment through POST /api/amend of a market data table (md_fx spot, md_fixings, md_bond_prices clean price,
    md_curves zero rate, md_futures_repo settlement price) or of a trade's rate, price or notional (trades.rate, trades.notional).
  The trigger is the change of a signature over those inputs, so undoing a change (a rewind, a closed override) recalculates back.

How it values
  The engine of the generator (hg.engine, hg.pricing) runs in the service on a copy of the market history with the overrides
  applied to the close of their date: an FX spot replaces the day's spot; a zero rate moves the curve with a triangular bump
  centered on its tenor (OIS curve, or the government spread for a GOVT curve); a bond clean price is matched by an issuer
  spread solved for that close; a fixing and a futures settlement price replace the published value. Published fixings of
  other days are kept. FX forward points and repo rates are not modelled as inputs: overrides of them stay flagged only.
  A trade amendment is applied to the trade's terms from the live day (15 Dec): its closes before 15 Dec keep the booked
  terms, and the effect of the amendment shows in the 15 Dec P&L as new business (amendment P&L).

What it rewrites (only rows whose value changes; sent messages and statements never change)
  valuations, valuations_by_ccy, pnl_daily, pnl_period, blotter_values, flash (from the earliest affected close to 15 Dec),
  ledger_postings and gl_journal (same dates, lines of a changed trade and day or book and day replaced), risk and
  risk_buckets (15 Dec), flows amounts and trades.day_one_pnl_usd of an amended trade booked on 15 Dec.
  Each run is logged in recalc_log and emits a `recalc` event with the P&L impact.

Scope: every trade is revalued for the affected dates (about 90 trades, a second or two). At 20,000 trades this needs to
select the trades that use the overridden input."""
import copy, json, time, threading, traceback
from dataclasses import replace as dc_replace
from datetime import date, datetime, timedelta
from .. import live

_cache = {}
_lock = threading.Lock()
MD_FIELDS = {('md_fx', 'spot'), ('md_fixings', 'fixing_pct'), ('md_bond_prices', 'clean_price'), ('md_curves', 'zero_rate_pct'),
             ('md_futures_repo', 'settlement_price')}
TRADE_FIELDS = {'rate', 'notional'}
TEN = {'ON': 1 / 365, '1M': 1 / 12, '3M': 0.25, '6M': 0.5, '1Y': 1, '2Y': 2, '3Y': 3, '5Y': 5, '7Y': 7, '10Y': 10, '15Y': 15, '20Y': 20, '30Y': 30}


# ---------------------------------------------------------------- tables
def init(store, reset=False):
    if reset:
        for t in ('recalc_log', 'recalc_state'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists recalc_log (run_id integer, ts timestamp, trigger varchar, first_date date, inputs varchar,
               rows_changed integer, pnl_impact_usd double, by_book varchar, seconds double, note varchar)""")
    store.x('create table if not exists recalc_state (k varchar, v varchar)')
    if not store.q("select 1 from recalc_state where k = 'signature'"):
        store.x("insert into recalc_state values ('signature', ?)", [signature(store, live.now(store))])
        store.x("insert into recalc_state values ('dates', '[]')")


def _state(store, k):
    r = store.q('select v from recalc_state where k = ?', [k])
    return r[0]['v'] if r else None


def _set(store, k, v):
    store.x('delete from recalc_state where k = ?', [k])
    store.x('insert into recalc_state values (?, ?)', [k, v])


# ---------------------------------------------------------------- inputs
def _active_overrides(store, now):
    try:
        from ..reference_data import mdo as ops_mdo
    except Exception:
        return []
    try:
        rows = ops_mdo.overrides(store, now)
    except Exception:
        return []
    return [dict(src=r['ovr_id'], dataset=r['dataset'], key=r['key'], field=r['field'], value=r['override_value'], close=r['close_value'])
            for r in rows if r['status'] == 'active' and (r['dataset'], r['field']) in MD_FIELDS]


def _changes(store):
    rows = store.q("""select change_id, table_name, key_value, trade_id, field, old_value, new_value, status from changes
                      where status = 'active' and (table_name like 'md_%' or (table_name = 'trades' and field in ('rate', 'notional')))
                      order by change_id""")
    return [r for r in rows if r['table_name'] == 'trades' or (r['table_name'], r['field']) in MD_FIELDS]


def signature(store, now):
    ov = [(o['src'], o['value']) for o in _active_overrides(store, now)]
    ch = [(c['change_id'], c['new_value']) for c in _changes(store)]
    return json.dumps([ov, ch], default=str)


def _md_inputs(store, now):
    """Market data inputs to apply: [{date, dataset, key, field, value, close, src}]. An amendment of the table is the close
    itself (the old value is the model's close); an override replaces the close of its date."""
    from ..reference_data.mdo import DATASETS
    out = []
    for c in _changes(store):
        if c['table_name'] == 'trades':
            continue
        keys = ['date'] + DATASETS[c['table_name']]['keys'] if c['table_name'] in DATASETS else None
        if not keys:
            continue
        kv = dict(zip(keys, str(c['key_value']).split('|')))
        try:
            out.append(dict(date=date.fromisoformat(kv['date'][:10]), dataset=c['table_name'], key=kv, field=c['field'],
                            value=float(c['new_value']), close=float(c['old_value']), src=f"change {c['change_id']}"))
        except (TypeError, ValueError):
            continue
    for o in _active_overrides(store, now):
        try:
            out.append(dict(date=date.fromisoformat(str(o['key']['date'])[:10]), dataset=o['dataset'], key=o['key'], field=o['field'],
                            value=float(o['value']), close=float(o['close']) if o['close'] is not None else None, src=o['src']))
        except (TypeError, ValueError):
            continue
    return out


# ---------------------------------------------------------------- engine trades and market overlay
def _base(store):
    """(h, p, T, LT): the base and live trades as the generator and the live feed built them (deterministic), cached."""
    with _lock:
        if 'T' in _cache:
            return _cache['h'], _cache['p'], _cache['T'], _cache['LT']
        from ..front_office import feed as ops_feed
        h, p = ops_feed.market()
        from hg.sample_trades import build as build_trades
        from hg.bulk import generate as gen_bulk
        T = build_trades(p)
        total = int(store.manifest.get('trades') or len(T))
        if total > len(T):
            T = T + gen_bulk(p, T, total - len(T))
        n = store.q('select count(*) n from trades where source = ?', [ops_feed.SOURCE])[0]['n']
        LT = ops_feed.generate(p, [t['trade_id'] for t in T], n, ops_feed.SEED) if n else []
        db_ids = {r['trade_id'] for r in store.q('select trade_id from trades')}
        missing = [t['trade_id'] for t in T + LT if t['trade_id'] not in db_ids]
        if missing:
            raise RuntimeError(f'recalc: engine trades do not match the working copy ({len(missing)} missing, first {missing[0]})')
        _cache.update(h=h, p=p, T=T, LT=LT)
        return h, p, T, LT


def _tri(x, grid):
    """Triangular weight function centered on x over the tenor grid (1 at x, 0 at the neighbours, flat beyond the ends)."""
    i = grid.index(x)
    lo = grid[i - 1] if i > 0 else None
    hi = grid[i + 1] if i + 1 < len(grid) else None

    def w(t):
        if t <= x:
            return 1.0 if lo is None else max(0.0, (t - lo) / (x - lo))
        return 1.0 if hi is None else max(0.0, (hi - t) / (hi - x))
    return w


def _overlay(h, p, inputs):
    """A copy of the history with the market inputs applied. Returns (h2, notes)."""
    from hg.market import _IDX
    from hg.pricing import Pricer
    from hg.refdata import SECURITIES
    h2 = copy.copy(h)
    h2.fx = {k: v.copy() for k, v in h.fx.items()}
    h2.curve_bumps, h2.govt_bumps, h2.bond_adj, h2.fut_override, h2.fix_override = {}, {}, {}, {}, {}
    h2.fix_source = p.fix                               # published fixings stay as published
    notes, bonds = [], []
    grid = sorted(TEN.values())

    def add_bump(store_, k, f):
        prev = store_.get(k)
        store_[k] = f if prev is None else (lambda t, a=prev, b=f: a(t) + b(t))

    for x in sorted(inputs, key=lambda r: r['date']):
        d, ds, k, fld = x['date'], x['dataset'], x['key'], x['field']
        i = _IDX.get(d)
        if i is None:
            notes.append(f"{x['src']}: no model close on {d}")
            continue
        if ds == 'md_fx':
            if k['pair'] in h2.fx:
                h2.fx[k['pair']][i] = x['value']
            else:
                notes.append(f"{x['src']}: {k['pair']} is derived, not an input")
        elif ds == 'md_fixings':
            h2.fix_override[(k['index'], d)] = x['value']
        elif ds == 'md_futures_repo':
            h2.fut_override[(k['contract'], d)] = x['value']
        elif ds == 'md_curves':
            if x['close'] is None:
                continue
            ten = TEN.get(k['tenor'])
            if ten is None:
                continue
            bump = (x['value'] - x['close']) / 100.0
            w = _tri(ten, grid)
            f = (lambda t, w=w, b=bump: b * w(t))
            add_bump(h2.govt_bumps if k['curve'] == 'GOVT' else h2.curve_bumps, (k['ccy'], i), f)
        elif ds == 'md_bond_prices':
            bonds.append(x)
    for x in bonds:                                    # solve an issuer spread on that close that gives the clean price
        b = SECURITIES.get(x['key']['security_id'])
        if not b:
            continue
        i = _IDX[x['date']]
        key = (b.issuer_key, i)

        def px(adj):
            h2.bond_adj[key] = adj
            pp = Pricer(h2)
            m = pp.mkt(x['date'])
            return pp.bond_clean(b, m, b.settle_date(x['date']))
        lo, hi = -0.05, 0.05
        for _ in range(60):
            mid = (lo + hi) / 2
            if px(mid) > x['value']:
                lo = mid
            else:
                hi = mid
        h2.bond_adj[key] = (lo + hi) / 2
    return h2, notes


def _amended(t, ch):
    """A copy of engine trade t with the amended fields applied (latest change of each field)."""
    t2 = dict(t)
    t2['flows'] = list(t['flows'])
    for c in ch:
        try:
            old, new = float(c['old_value']), float(c['new_value'])
        except (TypeError, ValueError):
            continue
        if c['field'] == 'notional' and old:
            k = new / old
            if t['product'] == 'Future':
                t2['contracts'] = t2['contracts'] * k
            t2['flows'] = [dc_replace(f, amount=None if f.amount is None else round(f.amount * k, 2), notional=f.notional * k) for f in t2['flows']]
            t2['notional'] = new
        elif c['field'] == 'rate' and old:
            pr = t['product']
            if pr == 'Future':
                t2['rate'] = new
            elif pr in ('FX Spot', 'FX Forward', 'FX Swap'):
                quote = (t.get('pair') or '')[3:]
                legs = {'near', ''} if pr == 'FX Swap' else None
                t2['flows'] = [dc_replace(f, amount=round(f.amount * new / old, 2)) if (f.ccy == quote and f.amount is not None
                               and (legs is None or f.leg in legs or f.leg == 'near')) else f for f in t2['flows']]
            elif pr in ('Interest Rate Swap',):
                t2['flows'] = [dc_replace(f, fixed_rate=new, amount=None if f.amount is None else round(f.amount * new / old, 2))
                               if f.kind == 'fixed' else f for f in t2['flows']]
            elif pr == 'Bond':
                fl, face = [], abs(float(t2['notional']))
                for f in t2['flows']:          # settlement amount = face x (clean + accrued) / 100: moves with the clean price
                    if f.kind == 'settlement' and f.amount:
                        f = dc_replace(f, amount=round(f.amount + (1 if f.amount > 0 else -1) * face * (new - old) / 100, 2))
                    fl.append(f)
                t2['flows'] = fl
            elif pr == 'Repo':
                fl, near = [], next((f for f in t2['flows'] if f.kind == 'repo'), None)
                for f in t2['flows']:
                    if f.kind == 'repo' and f is not near and near is not None and f.amount is not None:
                        interest = f.amount + near.amount
                        f = dc_replace(f, amount=round(-near.amount + interest * new / old, 2))
                    fl.append(f)
                t2['flows'] = fl
            t2['rate'] = new
    return t2


# ---------------------------------------------------------------- recalculation
def run(store, trigger='inputs changed'):
    t0 = time.time()
    from hg.engine import Engine, DAILY, BASES, OBS
    from hg.market import Market
    from hg.pricing import Pricer
    from hg.rows import dv01
    from hg.reports import risk_buckets
    from ..front_office import feed as ops_feed
    now = live.now(store)
    h, p, T, LT = _base(store)
    allT = T + LT
    inputs = _md_inputs(store, now)
    tch = {}
    for c in _changes(store):
        if c['table_name'] == 'trades':
            tch.setdefault(c['trade_id'], []).append(c)
    h2, notes = _overlay(h, p, inputs)
    p2 = Pricer(h2)
    hist = {t['trade_id']: t for t in allT}
    cur = {tid: (_amended(hist[tid], tch[tid]) if tid in tch else hist[tid]) for tid in hist}
    E_h = Engine(p2, list(hist.values()))
    E_c = Engine(p2, list(cur.values()))
    dates_in = sorted({x['date'] for x in inputs if x['date'] >= DAILY[0]} | ({OBS} if tch else set()))
    prev_dates = [date.fromisoformat(x) for x in json.loads(_state(store, 'dates') or '[]')]
    scope = sorted(set(dates_in) | set(prev_dates))
    if not scope:
        _set(store, 'dates', '[]')
        return None
    d0 = scope[0]
    days = [d for d in DAILY if d >= d0]
    prevd = {d: (BASES['MTD'] if i == 0 else DAILY[i - 1]) for i, d in enumerate(DAILY)}

    def eng(tid, d):
        return (E_c, cur[tid]) if d == OBS else (E_h, hist[tid])

    val_c, val, pnl, period, bv, ledger = [], [], [], [], [], []
    old_period = {(r['trade_id'], str(r['date'])): r for r in store.q('select * from pnl_period where date = ?', [prevd[d0]])}
    old_bv = {(r['trade_id'], str(r['date'])): r for r in store.q('select trade_id, date, status from blotter_values where date >= ?', [d0])}
    seqs = {}
    for r in store.q("select distinct trade_id, date, posting_id from ledger_postings where date >= ?", [d0]):
        try:
            seqs[(r['trade_id'], str(r['date']))] = int(r['posting_id'].split('-')[1])
        except (IndexError, ValueError):
            pass
    nseq = max([0] + list(seqs.values()))
    for tid in hist:
        cum = None
        for d in days:
            E, t = eng(tid, d)
            if t['trade_date'] > d:
                continue
            m = p2.mkt(d)
            mtm, cash = E.state(t, d)
            sw = E.sweep(t, d)
            tot = 0.0
            for c in sorted(set(mtm) | set(cash) | set(sw)):
                v = mtm.get(c, 0.0) + cash.get(c, 0.0) + sw.get(c, 0.0)
                tot += v * m.usd_per(c)
                val_c.append(dict(trade_id=tid, date=d, ccy=c, mtm_ccy=round(mtm.get(c, 0.0), 2), cash_balance_ccy=round(cash.get(c, 0.0), 2),
                                  swept_ccy=round(sw.get(c, 0.0), 2), value_ccy=round(v, 2), usd_per_ccy=round(m.usd_per(c), 6),
                                  value_usd=round(v * m.usd_per(c), 2)))
            price = None
            if t['product'] == 'Future':
                price = E.fut_px(t['future'], min(d, t['maturity']))
            elif t['product'] == 'Bond':
                from hg.refdata import SECURITIES
                b = SECURITIES[t['security_id']]
                price = round(p2.bond_clean(b, m, b.settle_date(d)), 4)
            vrow = dict(trade_id=tid, book=t['book'], date=d, mtm_usd=round(E.usd(mtm, d), 2), cash_usd=round(E.usd(cash, d), 2),
                        value_usd=round(tot, 2), price=price)
            val.append(vrow)
            # P&L: against the previous close as booked (old terms before the live day)
            pd_ = prevd[d]
            a = E.attribution(t, pd_, d)
            prev_t = hist[tid]
            if d == OBS and tid in tch and prev_t['trade_date'] <= pd_:
                eff = E_c.usd(E_c.value(t, pd_), pd_) - E_h.usd(E_h.value(prev_t, pd_), pd_)
                a = dict(a, new=a['new'] + eff, total=a['total'] + eff)
            tot_ = round(a['total'], 2)
            parts = {k: round(a[k], 2) for k in ('new', 'carry', 'rates_prices', 'fx')}
            big = max(parts, key=lambda k: abs(parts[k]))
            parts[big] = round(parts[big] + tot_ - sum(parts.values()), 2)
            pnl.append(dict(trade_id=tid, book=t['book'], date=d, new_business=parts['new'], carry=parts['carry'], rates_prices=parts['rates_prices'],
                            fx_translation=parts['fx'], total=tot_))
            if cum is None:
                o = old_period.get((tid, str(pd_)))
                if o:
                    cum = dict(mtd=o['mtd'] if pd_ != BASES['MTD'] else 0.0, qtd=o['qtd'], ytd=o['ytd'])
                else:
                    cum = dict(mtd=0.0, qtd=round(E_h.pnl(prev_t, BASES['QTD'], BASES['MTD']), 2) if t['trade_date'] <= BASES['MTD'] else 0.0,
                               ytd=round(E_h.pnl(prev_t, BASES['YTD'], BASES['MTD']), 2) if t['trade_date'] <= BASES['MTD'] else 0.0)
            for k in cum:
                cum[k] = round(cum[k] + tot_, 2)
            period.append(dict(trade_id=tid, book=t['book'], date=d, dtd=tot_, **cum))
            st = (old_bv.get((tid, str(d))) or {}).get('status') or 'Live'
            bv.append(dict(trade_id=tid, book=t['book'], date=d, dtd=tot_, mtd=cum['mtd'], qtd=cum['qtd'], ytd=cum['ytd'], mtm_usd=vrow['mtm_usd'],
                           cash_usd=vrow['cash_usd'], value_usd=vrow['value_usd'], status=st))
            seq = seqs.get((tid, str(d)))
            if seq is None:
                nseq += 1
                seq = nseq
            prev = (E_h, prev_t) if (d == OBS and tid in tch) else None
            ledger.extend(dict(r, _k=(tid, str(d))) for r in E.postings(t, pd_, d, seq, target=tot_ if t['trade_date'] <= d else None, prev=prev))

    changed = 0
    impact = {}
    old_obs = {r['trade_id']: r['total'] for r in store.q('select trade_id, total from pnl_daily where date = ?', [OBS])}
    with store.lock:
        changed += _replace(store, 'valuations_by_ccy', ['trade_id', 'date', 'ccy'], val_c, 'date >= ?', [d0])
        changed += _replace(store, 'valuations', ['trade_id', 'date'], val, 'date >= ?', [d0])
        changed += _replace(store, 'pnl_daily', ['trade_id', 'date'], pnl, 'date >= ?', [d0])
        changed += _replace(store, 'pnl_period', ['trade_id', 'date'], period, 'date >= ?', [d0])
        changed += _replace(store, 'blotter_values', ['trade_id', 'date'], bv, 'date >= ?', [d0])
        changed += _ledger(store, ledger, d0)
        changed += _gl(store, d0)
        changed += _flash(store, d0)
        if OBS in scope:
            risk = [dict(trade_id=tid, date=OBS, dv01_usd=dv01(cur[tid], OBS, p2)) for tid in cur if cur[tid]['trade_date'] <= OBS]
            changed += _replace(store, 'risk', ['trade_id', 'date'], risk, 'date = ?', [OBS])
            rb = risk_buckets(list(cur.values()), p2, Market, OBS, None)
            changed += _replace(store, 'risk_buckets', ['trade_id', 'ccy', 'bucket'], rb, 'date = ?', [OBS])
        for tid in tch:                                    # flows and day-one P&L of an amended trade
            t = cur[tid]
            m_obs = p2.mkt(OBS)
            for k, f in enumerate(t['flows'], 1):
                store.con.execute('update flows set amount = ? where flow_id = ? and round(amount, 2) <> round(?, 2)',
                                  [round(p2.amount(f, m_obs), 2), f'{tid}-F{k:03d}', round(p2.amount(f, m_obs), 2)])
            if t['trade_date'] == OBS:
                store.con.execute('update trades set day_one_pnl_usd = ? where trade_id = ?', [round(E_c.pnl(t, None, OBS), 2), tid])
    for r in pnl:
        if str(r['date']) == str(OBS):
            dlt = round(r['total'] - (old_obs.get(r['trade_id']) or 0.0), 2)
            if dlt:
                impact[r['book']] = round(impact.get(r['book'], 0.0) + dlt, 2)
    total_imp = round(sum(impact.values()), 2)
    _set(store, 'dates', json.dumps([str(d) for d in dates_in]))
    secs = round(time.time() - t0, 2)
    rid = store.q('select coalesce(max(run_id), 0) + 1 n from recalc_log')[0]['n']
    srcs = sorted({x['src'] for x in inputs} | {f"trade {k}" for k in tch})
    store.x('insert into recalc_log values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [rid, now, trigger, d0, ', '.join(srcs) or 'none (back to the close)', changed, total_imp, json.dumps(impact), secs, '; '.join(notes) or None])
    live.emit(store, 'recalc', f"Revaluation from {d0:%m/%d}: {changed} rows changed, P&L {OBS:%m/%d} impact USD {total_imp:,.2f}"
              + (f" ({', '.join(srcs)})" if srcs else ' (overrides removed)'),
              sim_ts=now, source='recalc', ref_type='recalc', ref_id=str(rid), detail=dict(impact=impact, inputs=srcs, first_date=str(d0)), action=True)
    print(f'recalc: run {rid} from {d0}, {changed} rows changed, impact {total_imp}, {secs} s', flush=True)
    return dict(run_id=rid, first_date=str(d0), rows_computed=len(val_c) + len(val) + len(pnl) + len(ledger), rows_changed=changed, pnl_impact_usd=total_imp, by_book=impact, seconds=secs, notes=notes)


def _num_eq(a, b):
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return abs(float(a or 0) - float(b or 0)) < 0.005
        except (TypeError, ValueError):
            return a == b
    return (str(a) if a is not None else None) == (str(b) if b is not None else None)


def _replace(store, table, keys, rows, where, params):
    """Replace the rows of `table` in scope whose values differ from `rows` (keyed); delete rows no longer produced."""
    from ..front_office.feed import insert
    old = {tuple(str(r[k]) for k in keys): r for r in store.q(f'select * from {table} where {where}', params)}
    new = {tuple(str(r[k]) for k in keys): r for r in rows}
    cols = [c for c in (next(iter(old.values())).keys() if old else (rows[0].keys() if rows else [])) if c not in keys]
    drop, add = [], []
    for k, r in new.items():
        o = old.get(k)
        if o is None:
            add.append(r)
        elif not all(_num_eq(o.get(c), r.get(c, o.get(c))) for c in cols):
            drop.append(k)
            add.append({**o, **r})
    for k in old:
        if k not in new:
            drop.append(k)
    if drop:
        cond = ' and '.join(f'cast({k} as varchar) = ?' for k in keys)
        store.con.executemany(f'delete from {table} where {cond}', [list(k) for k in drop])
    if add:
        insert(store, table, add)
    return len(set(drop) | {tuple(str(r[k]) for k in keys) for r in add})


def _ledger(store, rows, d0):
    from ..front_office.feed import insert
    old = {}
    for r in store.q('select * from ledger_postings where date >= ?', [d0]):
        old.setdefault((r['trade_id'], str(r['date'])), []).append(r)
    new = {}
    for r in rows:
        new.setdefault(r.pop('_k'), []).append(r)

    def sig(lines):
        return sorted((l['posting_id'], l['account'], l['ccy'], round(float(l['amount_txn']), 2), round(float(l['amount_usd']), 2)) for l in lines)
    n0 = store.q("select coalesce(max(try_cast(substr(line_id, 2) as integer)), 0) s from ledger_postings")[0]['s']
    changed, add = 0, []
    for k in set(old) | set(new):
        if sig(old.get(k, [])) == sig(new.get(k, [])):
            continue
        changed += 1
        store.con.execute('delete from ledger_postings where trade_id = ? and date = ?', [k[0], k[1]])
        for l in new.get(k, []):
            n0 += 1
            add.append(dict(l, line_id=f'L{n0:07d}'))
    if add:
        insert(store, 'ledger_postings', add)
    return changed


def _gl(store, d0):
    """GL journal lines by batch and book, summarised from the ledger as hg.reports.gl_journal does; a book and day whose totals
    by account and currency changed is replaced (new line ids). Only the lines of the trading sub-ledger: adjustment journals
    and lines of other sources are never rebuilt."""
    from ..front_office.feed import insert
    books = {r['book_id']: r for r in store.q('select book_id, entity_id, cost_center from ref_books')}
    agg = {}
    for r in store.q("""select date, book, account, any_value(account_name) account_name, ccy, sum(amount_txn) txn, sum(amount_usd) usd
                        from ledger_postings where date >= ? group by date, book, account, ccy""", [d0]):
        agg.setdefault((str(r['date']), r['book']), []).append(r)
    old = {}
    for r in store.q("select * from gl_journal where posting_date >= ? and source = 'Trading sub-ledger'", [d0]):      # other sources stay as posted
        old.setdefault((str(r['posting_date']), r['book']), []).append(r)
    n0 = store.q("select coalesce(max(try_cast(substr(gl_line_id, 2) as integer)), 0) s from gl_journal")[0]['s']
    changed, add = 0, []
    for k in set(agg) | set(old):
        lines = [r for r in agg.get(k, []) if round(r['txn'], 2) != 0 or round(r['usd'], 2) != 0]
        newl = [dict(account=r['account'], account_name=r['account_name'], ccy=r['ccy'], amount_txn=round(r['txn'], 2), amount_usd=round(r['usd'], 2))
                for r in lines]
        if newl:
            resid = round(sum(l['amount_usd'] for l in newl), 2)
            if resid:
                big = max(newl, key=lambda l: abs(l['amount_usd']))
                big['amount_usd'] = round(big['amount_usd'] - resid, 2)
        tot_old, tot_new = {}, {}
        for l in old.get(k, []):
            kk = (l['account'], l['ccy'])
            a = tot_old.setdefault(kk, [0.0, 0.0])
            a[0] += l['amount_txn']; a[1] += l['amount_usd']
        for l in newl:
            tot_new[(l['account'], l['ccy'])] = [l['amount_txn'], l['amount_usd']]
        same = set(tot_old) == set(tot_new) and all(abs(tot_old[x][0] - tot_new[x][0]) < 0.005 and abs(tot_old[x][1] - tot_new[x][1]) < 0.005
                                                       for x in tot_old)
        if same:
            continue
        changed += 1
        store.con.execute("delete from gl_journal where posting_date = ? and book = ? and source = 'Trading sub-ledger'", [k[0], k[1]])
        b = books.get(k[1], {'entity_id': 'HGB-NY', 'cost_center': ''})
        d = date.fromisoformat(k[0])
        for l in newl:
            n0 += 1
            add.append(dict(gl_line_id=f'G{n0:07d}', batch_id=f'GLB{d:%y%m%d}', posting_date=d, entity_id=b['entity_id'], book=k[1],
                            cost_center=b['cost_center'], source='Trading sub-ledger', **l))
    if add:
        insert(store, 'gl_journal', add)
    return changed


def _flash(store, d0):
    rows = store.q("""select d.book, d.date, round(sum(new_business), 2) new_business, round(sum(carry), 2) carry, round(sum(rates_prices), 2) rates_prices,
                             round(sum(fx_translation), 2) fx_translation, round(sum(total), 2) total,
                             round(sum(p.mtd), 2) mtd, round(sum(p.qtd), 2) qtd, round(sum(p.ytd), 2) ytd
                      from pnl_daily d join pnl_period p on p.trade_id = d.trade_id and p.date = d.date
                      where d.date >= ? group by d.book, d.date""", [d0])
    try:                                             # a signed flash stays as signed; desk adjustments stay on top of the trades
        from ..finance import flash as fin_flash
        rows = fin_flash.layer(store, rows)
    except Exception:
        traceback.print_exc()
    return _replace(store, 'flash', ['book', 'date'], rows, 'date >= ?', [d0])


# ---------------------------------------------------------------- live
def on_tick(store, now):
    t = time.time()
    if t - _cache.get('last', 0) < 2.0 or _cache.get('busy'):
        return
    _cache['last'] = t
    sig = signature(store, now)
    if sig == _state(store, 'signature'):
        return
    _cache['busy'] = True
    try:
        run(store, 'market data or trade terms changed')
        _set(store, 'signature', sig)
    except Exception:
        traceback.print_exc()
        _set(store, 'signature', sig)              # do not retry a failing input on every tick
    finally:
        _cache['busy'] = False


def on_rewind(store, at):
    pass                                            # the signature changes with the inputs; the next tick recalculates back


# ---------------------------------------------------------------- routes
def r_log(app, a):
    return app.store.q('select * from recalc_log order by run_id desc limit 50')


def r_run(app, b):
    s = app.store
    if (b or {}).get('from'):                       # revalue from that close even without inputs (a check: nothing should change)
        ds = set(json.loads(_state(s, 'dates') or '[]')) | {str(date.fromisoformat(b['from']))}
        _set(s, 'dates', json.dumps(sorted(ds)))
    out = run(s, (b or {}).get('reason') or 'requested')
    _set(s, 'signature', signature(s, live.now(s)))
    return out or {'note': 'nothing to recalculate: no override or amendment in force'}


ROUTES = {'GET /api/recalc/log': r_log, 'POST /api/recalc/run': r_run}
