"""Trade validation (middle office): every trade booked on the live day enters a validation queue when it becomes visible.

Checks (each pass or fail, with a reason), derived from the working tables every time:
  price          price against the model mid at the trade-date close, tolerance by product. The distance from mid is the
                 trade's day-one P&L (day_one_pnl_usd) against its notional (FX, swaps, repo) or the security price against
                 its mid (bonds: security_trades.mid_price_at_trade; futures: the settlement price), plus any change of the
                 booked rate since capture (trades.rate against the captured terms in terms_json)
  lei            counterparty LEI present and well formed (20 characters, 18 letters or digits and 2 check digits)
  ssi            settlement instructions on file (ref_ssi) for the counterparty and for Hargrove in each settlement currency
  credit         onboarding complete and credit line available (stream D's onboarding_cases and cfg_credit_limits when they
                 exist; otherwise treated as available)
  book           the book is allowed to hold the product (ref_books.products)
  dates          value date and maturity on business days of the trade's currencies
  clearing       cleared trades carry a clearing house
A trade whose checks all pass is validated automatically a few simulated minutes after booking (event `validation`); a
failing trade stays pending until a person approves, rejects or returns it to the desk (POST actions, event `validation`).
Trades booked before the live day show as validated (history).

Tables: validation_auto (automatic validations), validation_actions (decisions by people), validation_flags (first failure
seen, so the failure event is emitted once)."""
import os, sys, re, json, zlib, time
from datetime import date, datetime, timedelta
from .. import live

HERE = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'generator'))
if GEN not in sys.path:
    sys.path.insert(0, GEN)

D = live.LIVE_DAY
PENDING_LIMIT = 30            # minutes before a pending trade is an exception
OWNER = 'Middle office'
CHECKS = [('price', 'Price against model mid'), ('lei', 'Counterparty LEI'), ('ssi', 'Settlement instructions'),
          ('credit', 'Onboarding and credit line'), ('book', 'Book allowed for the product'), ('dates', 'Value and maturity dates'),
          ('clearing', 'Clearing house')]
CAL = {'USD': 'USNY', 'EUR': 'TARGET', 'GBP': 'GBLO', 'CAD': 'CATO'}
FUT_CAL = {'CME': 'USNY', 'Eurex': 'TARGET'}
# price tolerance: FX in bp of notional, swaps in bp running, repo in bp a year, bonds in points by issuer, futures in % of price
TOL = {'FX': 6.0, 'SWAP': 7.5, 'REPO': 15.0, 'FUT': 0.25,
       'BOND': {'UST': 0.25, 'DBR': 0.15, 'FRTR': 0.15, 'CORP_USD_A': 0.50, 'CORP_EUR_A': 0.50}}
LEI_RE = re.compile(r'^[A-Z0-9]{18}[0-9]{2}$')
_memo = {}


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def init(store, reset=False):
    if reset:
        for t in ('validation_auto', 'validation_actions', 'validation_flags'):
            store.x(f'drop table if exists {t}')
        _memo.clear()
    store.x('create table if not exists validation_auto (trade_id varchar, validated_at timestamp, checks_json varchar, created_real timestamp)')
    store.x("""create table if not exists validation_actions (action_id integer, trade_id varchar, action varchar, author varchar, comment varchar,
               sim_ts timestamp, created_real timestamp)""")
    store.x('create table if not exists validation_flags (trade_id varchar, failed_at timestamp, checks varchar)')


# ---------------- context and checks
def _cal():
    from hg.calendars import is_bd
    return is_bd


def context(store):
    """Everything the checks read, loaded once per request."""
    c = {}
    c['cp'] = {r['cpty_id']: r for r in store.q('select * from ref_counterparties')}
    c['ccp_names'] = {r['name'] for r in c['cp'].values() if r['type'] == 'CCP'}
    c['ssi'] = {(r['party_id'], r['ccy']): r for r in store.q('select * from ref_ssi')}
    c['books'] = {r['book_id']: r for r in store.q('select * from ref_books')}
    c['secs'] = {r['trade_id']: r for r in store.q('select * from security_trades')}
    c['refsec'] = {r['security_id']: r for r in store.q('select security_id, curve_spread_key from ref_securities')}
    c['fut'] = {r['contract']: r for r in store.q('select contract, exchange, last_trade from ref_futures')}
    c['flow_ccy'] = {}
    for r in store.q('select distinct trade_id, ccy from flows'):
        c['flow_ccy'].setdefault(r['trade_id'], set()).add(r['ccy'])
    c['leg_mat'] = {r['trade_id']: r['m'] for r in store.q('select trade_id, max(maturity) m from legs where maturity is not null group by 1')}
    c['fx'] = {}
    for r in store.q('select date, pair, spot from md_fx order by date'):
        c['fx'].setdefault(r['date'], {})[r['pair']] = r['spot']
    c['fx_dates'] = sorted(c['fx'])
    c['futpx'] = {(r['date'], r['contract']): r['settlement_price'] for r in store.q('select date, contract, settlement_price from md_futures_repo')}
    c['credit'] = {r['cpty_id']: r for r in store.q('select * from cfg_credit_limits')} if _has(store, 'cfg_credit_limits') else None
    c['onb'] = None
    if _has(store, 'onboarding_cases'):
        c['onb'] = {}
        for r in store.q('select cpty_id, status from onboarding_cases'):
            c['onb'].setdefault(r['cpty_id'], []).append(str(r['status'] or ''))
    # exposure at the last close before the live day (net positive MTM of FX and rates trades), as stream D measures it
    last = store.q('select max(date) d from valuations where date < ?', [D])[0]['d']
    c['exposure'] = {r['cpty_id']: r['e'] for r in store.q("""select t.cpty_id, greatest(0, sum(v.mtm_usd)) e from trades t
                       join valuations v on v.trade_id = t.trade_id and v.date = ? where t.family in ('FX', 'Rates') and t.maturity >= ? group by 1""", [last, D])}
    c['today_mtm'] = {r['trade_id']: r['mtm_usd'] for r in store.q("""select v.trade_id, v.mtm_usd from valuations v join trades t using (trade_id)
                       where v.date = ? and t.trade_date = ? and t.family in ('FX', 'Rates')""", [D, D])}
    c['is_bd'] = _cal()
    return c


def usd_per(c, ccy, d):
    if ccy == 'USD':
        return 1.0
    ds = [x for x in c['fx_dates'] if x <= d] or c['fx_dates'][:1]
    fx = c['fx'][ds[-1]]
    return {'EUR': fx.get('EURUSD'), 'GBP': fx.get('GBPUSD'), 'CAD': 1 / fx['USDCAD'] if fx.get('USDCAD') else None}.get(ccy) or 1.0


def _years(t):
    return max((t['maturity'] - t['value_date']).days / 365.25, 1 / 365.25) if t['maturity'] and t['value_date'] else 1.0


def _captured(t):
    try:
        j = json.loads(t['terms_json'] or '{}')
    except Exception:
        j = {}
    return j.get('rate'), j.get('near_rate')


def chk_price(t, c):
    pr, d = t['product'], t['trade_date']
    day1 = abs(t['day_one_pnl_usd'] or 0.0)
    r0, n0 = _captured(t)
    dr = abs((t['rate'] or 0) - r0) if r0 is not None and t['rate'] is not None else 0.0
    dn = abs((t['near_rate'] or 0) - n0) if n0 is not None and t['near_rate'] is not None else 0.0
    if pr in ('FX Spot', 'FX Forward', 'FX Swap'):
        n_usd = abs(t['notional']) * usd_per(c, t['ccy'], d)
        dev = day1 + (dr + dn) * abs(t['notional']) * usd_per(c, t['ccy2'], d)
        bp = dev / n_usd * 1e4 if n_usd else 0
        ok = bp <= TOL['FX']
        why = f"{bp:.2f} bp of notional from mid (USD {dev:,.0f}), tolerance {TOL['FX']:g} bp"
    elif pr in ('Interest Rate Swap', 'Cross-Currency Swap'):
        n_usd = abs(t['notional']) * usd_per(c, t['ccy'], d)
        y = _years(t)
        dev = day1 + dr / 100 * n_usd * y
        bp = dev / (n_usd * y) * 1e4 if n_usd else 0
        ok = bp <= TOL['SWAP']
        why = f"{bp:.2f} bp running from mid over {y:.1f} years (USD {dev:,.0f}), tolerance {TOL['SWAP']:g} bp"
    elif pr == 'Repo':
        n_usd = abs(t['notional']) * usd_per(c, t['ccy'], d)
        yrs = max((t['maturity'] - t['value_date']).days, 1) / 360
        dev = day1 + dr / 100 * n_usd * yrs
        bp = dev / (n_usd * yrs) * 1e4 if n_usd else 0
        ok = bp <= TOL['REPO']
        why = f"{bp:.1f} bp a year from the model repo rate (USD {dev:,.0f}), tolerance {TOL['REPO']:g} bp"
    elif pr == 'Bond':
        s = c['secs'].get(t['trade_id'])
        if not s or s['mid_price_at_trade'] is None:
            return False, 'no security trade or mid price on file'
        key = (c['refsec'].get(t['security_id']) or {}).get('curve_spread_key') or 'CORP_USD_A'
        tol = TOL['BOND'].get(key, 0.5)
        pts = abs(t['rate'] - s['mid_price_at_trade'])
        ok = pts <= tol
        why = f"{pts:.4f} points from mid {s['mid_price_at_trade']:.4f}, tolerance {tol:g} points ({key})"
    elif pr == 'Future':
        sp = c['futpx'].get((d, t['contract']))
        if sp is None:
            return True, 'no settlement price for the trade date; not checked'
        pct = abs(t['rate'] - sp) / sp * 100
        ok = pct <= TOL['FUT']
        why = f"{pct:.3f}% from the settlement price {sp:g}, tolerance {TOL['FUT']:g}%"
    else:
        return True, 'no rule for the product'
    if dr or dn:
        why += f"; booked rate changed since capture by {dr + dn:.6g}"
    return ok, why


def chk_lei(t, c):
    bad = []
    for cid in [t['cpty_id']] + ([t['executing_cpty_id']] if t.get('executing_cpty_id') else []):
        cp = c['cp'].get(cid)
        if not cp:
            bad.append(f'{cid} not in reference data')
            continue
        lei = (cp['lei'] or '').strip()
        if not lei:
            bad.append(f"{cp['name']}: no LEI")
        elif not LEI_RE.match(lei):
            bad.append(f"{cp['name']}: LEI {lei} is not well formed ({len(lei)} characters, 20 expected)")
    if bad:
        return False, '; '.join(bad)
    return True, 'LEI ' + ', '.join(c['cp'][x]['lei'] for x in [t['cpty_id']] + ([t['executing_cpty_id']] if t.get('executing_cpty_id') else []))


def settle_ccys(t, c):
    s = set(c['flow_ccy'].get(t['trade_id'], set()))
    if t['product'] in ('Bond', 'Future') or not s:
        s.add(t['ccy'])
    return sorted(s)


def chk_ssi(t, c):
    cp = c['cp'].get(t['cpty_id']) or {}
    miss = []
    for ccy in settle_ccys(t, c):
        for party in ('HARGROVE', t['cpty_id']):
            r = c['ssi'].get((party, ccy))
            if not r or not r.get('agent_bic'):
                miss.append(f"{'Hargrove' if party == 'HARGROVE' else cp.get('name', party)} {ccy}: no instruction")
            elif party != 'HARGROVE' and not r.get('is_fi') and not r.get('account'):
                miss.append(f"{cp.get('name', party)} {ccy}: no account")
    if miss:
        return False, '; '.join(miss)
    return True, 'on file for ' + ', '.join(settle_ccys(t, c))


def chk_credit(t, c):
    cp = c['cp'].get(t['cpty_id']) or {}
    if cp.get('type') == 'CCP':
        return True, 'clearing house: no bilateral line'
    notes = []
    if c['onb'] is not None:
        st = c['onb'].get(t['cpty_id'])
        if st and not any(s.lower() in ('complete', 'completed', 'approved', 'closed') for s in st):
            return False, f"onboarding not complete (case {', '.join(st)})"
        notes.append('onboarding complete' if st else 'no onboarding case open')
    if c['credit'] is None:
        return True, '; '.join(notes + ['credit lines not configured, treated as available'])
    line = c['credit'].get(t['cpty_id'])
    if not line:
        return False, 'no credit line on file'
    if str(line['status'] or '').lower() not in ('active', 'temporary excess'):
        return False, f"credit line status {line['status']}"
    if t['family'] in ('FX', 'Rates', 'Repo') and line.get('tenor_max_years') is not None and t['maturity']:
        ten = (t['maturity'] - D).days / 365.25
        if ten > line['tenor_max_years'] + 1e-9:
            return False, f"tenor {ten:.1f} years above the line's maximum {line['tenor_max_years']} years"
    # exposure at the last close plus the positive day-one value of the trades booked today with the counterparty so far
    used = c['exposure'].get(t['cpty_id'], 0.0) + sum(max(0.0, c['today_mtm'].get(k) or 0.0)
                                                      for k in (c.get('today_cp') or {}).get(t['cpty_id'], ()))
    if line['limit_usd'] is not None and used > line['limit_usd']:
        return False, f"exposure USD {used:,.0f} above the line of USD {line['limit_usd']:,.0f}"
    return True, '; '.join(notes + [f"line USD {line['limit_usd']:,.0f} ({line['status']}), exposure USD {used:,.0f}"])


def book_allows(book, t):
    txt = (book.get('products') or '').lower()
    pid, ccy = t['product_id'], (t['ccy'] or '').lower()
    if pid in ('fx-spot', 'fx-forward', 'fx-swap'):
        word = {'fx-spot': 'spot', 'fx-forward': 'forward', 'fx-swap': 'swap'}[pid]
        if 'fx' not in txt or word not in txt:
            return False
        m = re.search(r'in ([a-z]{3}) and ([a-z]{3}) crosses', txt)
        if m:
            pair = ((t['ccy'] or '') + (t['ccy2'] or '')).lower()
            return m.group(1) in pair or m.group(2) in pair
        return True
    if pid == 'rates-irs':
        return f'{ccy} swaps' in txt or 'funding swaps' in txt
    if pid == 'rates-xccy':
        return 'cross-currency' in txt or 'funding swaps' in txt
    if pid.startswith('fi-'):
        return f'{ccy} bonds' in txt
    if pid == 'mm-repo':
        return f'{ccy} repo' in txt
    if pid.startswith('fut-'):
        key = {'fut-bond-us': 'treasury futures', 'fut-bond-eu': 'bund futures', 'fut-stir-us': 'sofr futures', 'fut-stir-eu': 'euribor futures'}[pid]
        return key in txt
    return False


def chk_book(t, c):
    b = c['books'].get(t['book'])
    if not b:
        return False, f"book {t['book']} not in reference data"
    if book_allows(b, t):
        return True, f"{t['book']} holds {b['products']}"
    return False, f"{t['book']} holds {b['products']}, not {t['product']} in {t['ccy']}"


def trade_cals(t, c):
    if t['product'] == 'Future':
        f = c['fut'].get(t['contract']) or {}
        return [FUT_CAL.get(str(f.get('exchange', '')).split()[0], CAL.get(t['ccy'], 'USNY'))]
    ccys = {t['ccy']} | ({t['ccy2']} if t.get('ccy2') else set())
    if t['product'] == 'Cross-Currency Swap':
        ccys |= set(c['flow_ccy'].get(t['trade_id'], set()))
    return sorted({CAL[x] for x in ccys if x in CAL})


def chk_dates(t, c):
    cals = trade_cals(t, c)
    bad, notes = [], []
    items = [('value date', t['value_date'])]
    if t['product'] in ('Interest Rate Swap', 'Cross-Currency Swap'):
        # the termination date is unadjusted (ISDA); the final period end rolls to a business day
        adj = c['leg_mat'].get(t['trade_id'])
        if adj and t['maturity'] and adj != t['maturity']:
            notes.append(f"termination {t['maturity']:%d %b %Y} adjusts to {adj:%d %b %Y}")
        items.append(('final period end', adj or t['maturity']))
    elif t['product'] != 'Bond':                 # a bond's maturity is the security's, not a booking date
        items.append(('maturity', t['maturity']))
    for lab, d in items:
        if d and not c['is_bd'](d, cals):
            bad.append(f"{lab} {d:%a %d %b %Y} is not a business day ({', '.join(cals)})")
    if t['value_date'] and t['value_date'] < t['trade_date']:
        bad.append('value date before the trade date')
    if bad:
        return False, '; '.join(bad)
    return True, f"business days on {', '.join(cals)}" + (f"; {notes[0]}" if notes else '')


def chk_clearing(t, c):
    cp = c['cp'].get(t['cpty_id']) or {}
    cleared = cp.get('type') == 'CCP' or t['product'] == 'Future' or bool(t.get('executing_cpty_id'))
    if not cleared:
        return True, 'bilateral, not cleared'
    if not t.get('cleared_at'):
        return False, 'cleared trade without a clearing house'
    if t['cleared_at'] not in c['ccp_names']:
        return False, f"clearing house {t['cleared_at']} not in reference data"
    if cp.get('type') == 'CCP' and cp['name'] != t['cleared_at']:
        return False, f"counterparty {cp['name']} differs from the clearing house {t['cleared_at']}"
    return True, f"cleared at {t['cleared_at']}"


FN = {'price': chk_price, 'lei': chk_lei, 'ssi': chk_ssi, 'credit': chk_credit, 'book': chk_book, 'dates': chk_dates, 'clearing': chk_clearing}


def run_checks(t, c):
    out = []
    for k, label in CHECKS:
        try:
            ok, why = FN[k](t, c)
        except Exception as e:
            ok, why = False, f'check could not run: {e}'
        out.append(dict(check=k, label=label, ok=bool(ok), reason=why))
    return out


# ---------------- queue
TCOLS = ('t.trade_id, t.product, t.product_id, t.family, t.book, t.desk, t.cpty_id, t.cpty_name, t.executing_cpty_id, t.cleared_at, t.trade_date, '
         't.trade_time, t.direction, t.ccy, t.notional, t.ccy2, t.notional2, t.rate, t.near_rate, t.price_display, t.instrument, t.value_date, '
         't.maturity, t.security_id, t.contract, t.day_one_pnl_usd, t.terms_json, t.source, t.uti, t.channel, t.margin_desc')


def booked_at(t):
    hh, mm = map(int, t['trade_time'].split(':'))
    return datetime.combine(t['trade_date'], datetime.min.time()) + timedelta(hours=hh, minutes=mm)


def auto_delay(tid):
    return 2 + zlib.crc32(tid.encode()) % 5          # 2 to 6 simulated minutes


def queue(store, now=None, scope='today', with_checks=True):
    now = now or live.now(store)
    hm = now.strftime('%H:%M')
    where = {'today': 't.trade_date = ?', 'history': 't.trade_date < ?', 'all': 't.trade_date <= ?'}.get(scope, 't.trade_date = ?')
    rows = store.q(f"select {TCOLS} from trades t where {where} and {live.vis_trade('t')} order by t.trade_date desc, t.trade_time desc, t.trade_id",
                   [D, hm])
    auto = {r['trade_id']: r for r in store.q('select * from validation_auto where validated_at <= ?', [now])}
    acts = {}
    for a in store.q('select * from validation_actions where sim_ts <= ? order by sim_ts, action_id', [now]):
        acts.setdefault(a['trade_id'], []).append(a)
    c = context(store) if with_checks else None
    if c is not None:
        c['today_cp'] = {}
        for r in rows:
            if r['trade_date'] == D:
                c['today_cp'].setdefault(r['cpty_id'], set()).add(r['trade_id'])
    out = []
    for t in rows:
        b = booked_at(t)
        hist = t['trade_date'] < D
        ch = run_checks(t, c) if (c is not None and (not hist or scope != 'history')) else None
        failed = [x for x in (ch or []) if not x['ok']]
        last = (acts.get(t['trade_id']) or [None])[-1]
        a = auto.get(t['trade_id'])
        if hist:
            status, by, at = 'Validated', 'history', b
        elif last:
            status = {'approve': 'Validated', 'reject': 'Rejected', 'return': 'Returned to desk'}[last['action']]
            by, at = last['author'], last['sim_ts']
        elif a:
            status, by, at = 'Validated', 'automatic', a['validated_at']
        else:
            status, by, at = 'Pending', None, None
        age = (now - b).total_seconds() / 60 if status in ('Pending', 'Returned to desk') else None
        out.append(dict(trade_id=t['trade_id'], product=t['product'], book=t['book'], desk=t['desk'], cpty_id=t['cpty_id'], cpty_name=t['cpty_name'],
                        trade_date=t['trade_date'], trade_time=t['trade_time'], booked_at=b, direction=t['direction'], ccy=t['ccy'],
                        notional=t['notional'], price=t['price_display'], instrument=t['instrument'], value_date=t['value_date'],
                        maturity=t['maturity'], status=status, decided_by=by, decided_at=at,
                        minutes_to_validate=round((at - b).total_seconds() / 60, 1) if status == 'Validated' and not hist and at else None,
                        age_minutes=round(age, 1) if age is not None else None, checks=ch, failed=[x['check'] for x in failed],
                        n_failed=len(failed), overdue=bool(age is not None and age > PENDING_LIMIT), history=hist,
                        actions=acts.get(t['trade_id'], []), source=t['source'], _t=t))
    return out


def kpis(rows):
    today = [r for r in rows if not r['history']]
    val = [r for r in today if r['status'] == 'Validated']
    mins = [r['minutes_to_validate'] for r in val if r['minutes_to_validate'] is not None]
    return dict(booked=len(today), pending=sum(1 for r in today if r['status'] in ('Pending', 'Returned to desk')),
                failed=sum(1 for r in today if r['n_failed'] and r['status'] in ('Pending', 'Returned to desk')), validated=len(val),
                rejected=sum(1 for r in today if r['status'] == 'Rejected'), overdue=sum(1 for r in today if r['overdue']),
                avg_minutes=round(sum(mins) / len(mins), 1) if mins else None)


def _strip(r):
    return {k: v for k, v in r.items() if k != '_t'}


# ---------------- live
def on_tick(store, now):
    """Validate automatically the trades whose checks all pass, a few minutes after booking; flag failing trades once."""
    if now.date() != D:
        return
    hm = now.strftime('%H:%M')
    cand = store.q(f"""select t.trade_id, t.trade_date, t.trade_time from trades t where t.trade_date = ? and {live.vis_trade('t')}
                       and t.trade_id not in (select trade_id from validation_auto)
                       and t.trade_id not in (select trade_id from validation_actions)""", [D, hm])
    due = []
    real = time.time()
    for t in cand:
        at = booked_at(t) + timedelta(minutes=auto_delay(t['trade_id']))
        if at <= now and real - _memo.get(t['trade_id'], 0) > 5:
            due.append((t['trade_id'], at))
    if not due:
        return
    ids = {x for x, _ in due}
    rows = {r['trade_id']: r for r in queue(store, now, 'today') if r['trade_id'] in ids}
    flagged = {r['trade_id'] for r in store.q('select trade_id from validation_flags')}
    for tid, at in due:
        _memo[tid] = real
        r = rows.get(tid)
        if not r:
            continue
        if not r['n_failed']:
            store.x('insert into validation_auto values (?, ?, ?, ?)', [tid, at, json.dumps(r['checks']), datetime.now()])
            live.emit(store, 'validation', f"Trade {tid} validated automatically: all checks passed", sim_ts=at, source='validation',
                      ref_type='trade', ref_id=tid, trade_id=tid, detail={'status': 'Validated', 'by': 'automatic'})
        elif tid not in flagged:
            labels = ', '.join(x['label'] for x in r['checks'] if not x['ok'])
            store.x('insert into validation_flags values (?, ?, ?)', [tid, at, ','.join(r['failed'])])
            live.emit(store, 'validation', f"Trade {tid} held for validation: {labels} failed", sim_ts=at, source='validation',
                      ref_type='trade', ref_id=tid, trade_id=tid, detail={'status': 'Pending', 'failed': r['failed']})


def exceptions(store, now):
    out = []
    for r in queue(store, now, 'today'):
        if r['status'] not in ('Pending', 'Returned to desk'):
            continue
        t = r['_t']
        b = r['booked_at']
        if r['n_failed']:
            bad = [x for x in r['checks'] if not x['ok']]
            sev = 'high' if (r['overdue'] or any(x['check'] in ('price', 'credit') for x in bad)) else 'medium'
            out.append(dict(source='validation', kind='failed checks', ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'],
                            severity=sev, opened_at=b, due_at=b + timedelta(minutes=PENDING_LIMIT),
                            owner='Front office' if r['status'] == 'Returned to desk' else OWNER,
                            title=f"{r['trade_id']} {r['product']} with {r['cpty_name']}: {', '.join(x['label'] for x in bad)} failed",
                            detail='; '.join(f"{x['label']}: {x['reason']}" for x in bad), amount_usd=None, ccy=r['ccy']))
        elif r['overdue']:
            out.append(dict(source='validation', kind='pending over 30 minutes', ref_type='trade', ref_id=r['trade_id'], trade_id=r['trade_id'],
                            severity='medium', opened_at=b + timedelta(minutes=PENDING_LIMIT), due_at=b + timedelta(minutes=PENDING_LIMIT),
                            owner='Front office' if r['status'] == 'Returned to desk' else OWNER,
                            title=f"{r['trade_id']} {r['product']} with {r['cpty_name']} pending validation for {r['age_minutes']:.0f} minutes",
                            detail=f"Status {r['status']}; all checks pass now", amount_usd=None, ccy=r['ccy']))
    return out


# ---------------- routes
def r_list(app, a):
    s = app.store
    now = live.now(s)
    scope = a.get('scope') or 'today'
    rows = queue(s, now, scope)
    k = kpis(queue(s, now, 'today')) if scope != 'today' else kpis(rows)
    st = a.get('status')
    if st and st != 'All':
        rows = [r for r in rows if (r['status'] == st) or (st == 'Failed checks' and r['n_failed']) or (st == 'Overdue' and r['overdue'])]
    if a.get('product'):
        rows = [r for r in rows if r['product'] == a['product']]
    if a.get('q'):
        ql = a['q'].lower()
        rows = [r for r in rows if ql in f"{r['trade_id']} {r['cpty_name']} {r['instrument']} {r['book']}".lower()]
    out = []
    for r in rows:
        x = _strip(r)
        x.pop('checks', None)
        x.pop('actions', None)
        out.append(x)
    return dict(now=now, kpis=k, rows=out, checks=[{'check': c, 'label': l} for c, l in CHECKS])


def r_trade(app, a):
    s = app.store
    now = live.now(s)
    tid = a['id']
    t = s.q('select trade_date from trades where trade_id = ?', [tid])
    if not t:
        raise KeyError(tid)
    scope = 'today' if t[0]['trade_date'] == D else 'all'
    r = next((x for x in queue(s, now, scope) if x['trade_id'] == tid), None)
    if not r:
        raise KeyError(f'{tid} not visible yet')
    tt = r['_t']
    terms = dict(trade_id=tid, product=tt['product'], book=tt['book'], desk=tt['desk'], counterparty=tt['cpty_name'], cpty_id=tt['cpty_id'],
                 executing=tt['executing_cpty_id'], cleared_at=tt['cleared_at'], trade_date=tt['trade_date'], trade_time=tt['trade_time'],
                 direction=tt['direction'], instrument=tt['instrument'], ccy=tt['ccy'], notional=tt['notional'], ccy2=tt['ccy2'],
                 notional2=tt['notional2'], price=tt['price_display'], rate=tt['rate'], value_date=tt['value_date'], maturity=tt['maturity'],
                 day_one_pnl_usd=tt['day_one_pnl_usd'], channel=tt['channel'], margin=tt['margin_desc'], uti=tt['uti'], source=tt['source'])
    out = _strip(r)
    out['terms'] = terms
    out['auto_delay_minutes'] = auto_delay(tid)
    return out


def _act(app, body, action):
    s = app.store
    tid = body.get('trade_id')
    if not tid:
        raise ValueError('trade_id is required')
    now = live.now(s)
    r = next((x for x in queue(s, now, 'today', with_checks=True) if x['trade_id'] == tid), None)
    if not r:
        raise ValueError(f'{tid} is not in the live-day queue (or not booked yet)')
    if r['status'] in ('Validated', 'Rejected'):
        raise ValueError(f"{tid} is already {r['status'].lower()}")
    author = body.get('author') or 'Middle office analyst'
    comment = body.get('comment') or ''
    aid = s.q('select coalesce(max(action_id), 0) + 1 n from validation_actions')[0]['n']
    s.x('insert into validation_actions values (?, ?, ?, ?, ?, ?, ?)', [aid, tid, action, author, comment, now, datetime.now()])
    word = {'approve': 'approved', 'reject': 'rejected', 'return': 'returned to the desk'}[action]
    live.emit(s, 'validation', f"Trade {tid} {word} by {author}" + (f": {comment}" if comment else ''), sim_ts=now, source='validation',
              ref_type='trade', ref_id=tid, trade_id=tid, detail={'action': action, 'author': author, 'comment': comment, 'failed': r['failed']})
    live.release(s)
    return dict(ok=True, action_id=aid, trade_id=tid, action=action, author=author, at=now)


ROUTES = {
    'GET /api/validation/list': r_list,
    'GET /api/validation/trade': r_trade,
    'POST /api/validation/approve': lambda app, b: _act(app, b, 'approve'),
    'POST /api/validation/reject': lambda app, b: _act(app, b, 'reject'),
    'POST /api/validation/return': lambda app, b: _act(app, b, 'return'),
}
