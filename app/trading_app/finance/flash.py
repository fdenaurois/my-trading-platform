"""Flash P&L of the live day: desk sign-off, desk adjustments, restatements, and the scripted events of the day.

The flash follows the trades until the desks sign it at 17:45 (CUT). From then on the flash of each book is the signed figure:
a later trade amendment or revaluation changes the trades, the sub-ledger and the GL, and leaves the flash where it was signed.
The difference shows in the P&L to GL attestation after the 18:30 batch and is closed by restating the flash of the book.

  flash_signoff   one row per book once signed: the signed total and month to date, who signed, when
  flash_adjust    desk adjustments to the flash (amount, comment, who entered it): part of the flash total while active
  flash_restate   restatements of a signed flash: old and new total, who asked, who approved, why
  flash_script    the scripted events already played (see below)

Scripted events of the day (off with HG_DAY_ISSUES=0), played as the clock passes them:
  16:40  the rates desk adds a USD 25,000.00 adjustment to the flash of RATES-USD-NY, with no posting behind it
  17:45  the desks sign the flash of every book                                  (always, with or without the issues)
  18:05  the middle office amends the pension fund swap XCCY2612021001 (notional 85m to 86m) after the signed counter-confirmation
The GL side of the day's issues is in journal.py. The expected findings are in GET /api/day/issues?answer_key=1.

Routes
  GET  /api/flash/status[?book=]      reported flash, signed figure, trade-level P&L, adjustments and restatements by book
  POST /api/flash/adjust              {book, amount_usd, comment, actor}                    a desk adjustment
  POST /api/flash/adjust/withdraw     {adj_id, actor, approved_by, reason}                  take an adjustment out of the flash
  POST /api/flash/restate             {book, actor, approved_by, reason}                    restate a signed flash to the trades
  GET  /api/day/issues[?answer_key=1] the scripted issues of the day; causes, amounts and treatments only with answer_key=1
A change asked by one person (actor) is approved by another (approved_by)."""
import os
from datetime import datetime, time
from .. import live

LIVE = live.LIVE_DAY
CUT = time(17, 45)
ADJ_AT = time(16, 40)
AMEND_AT = time(18, 5)
SWAP = 'XCCY2612021001'
SWAP_NEW = 86000000.0
ADJ_BOOK, ADJ_AMOUNT = 'RATES-USD-NY', 25000.0
SUMS = ('total', 'mtd', 'qtd', 'ytd')


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def at(t):
    return datetime.combine(LIVE, t)


# ---------------------------------------------------------------- tables
def init(store, reset):
    if reset:
        for t in ('flash_signoff', 'flash_adjust', 'flash_restate', 'flash_script'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists flash_signoff (book varchar, date date, total double, mtd double, signed_by varchar, sim_ts timestamp)')
    store.x("""create table if not exists flash_adjust (adj_id varchar, book varchar, date date, amount_usd double, comment varchar, entered_by varchar,
               sim_ts timestamp, status varchar, withdrawn_by varchar, approved_by varchar, withdrawn_at timestamp, reason varchar)""")
    store.x("""create table if not exists flash_restate (restate_id varchar, book varchar, date date, old_total double, new_total double, actor varchar,
               approved_by varchar, reason varchar, sim_ts timestamp)""")
    store.x('create table if not exists flash_script (step varchar, done_at timestamp, ref varchar)')


def _done(store):
    return {r['step']: r for r in store.q('select * from flash_script')}


def _mark(store, step, now, ref=None):
    store.x('insert into flash_script values (?, ?, ?)', [step, now, ref])


# ---------------------------------------------------------------- the flash and its layers
def trade_level(store, book=None):
    """The flash as the trades give it (what the recalculation writes): {book: row} for the live day."""
    w, p = ('and d.book = ?', [book]) if book else ('', [])
    rows = store.q(f"""select d.book, d.date, round(sum(new_business), 2) new_business, round(sum(carry), 2) carry, round(sum(rates_prices), 2) rates_prices,
                              round(sum(fx_translation), 2) fx_translation, round(sum(total), 2) total,
                              round(sum(p.mtd), 2) mtd, round(sum(p.qtd), 2) qtd, round(sum(p.ytd), 2) ytd
                       from pnl_daily d join pnl_period p on p.trade_id = d.trade_id and p.date = d.date
                       where d.date = ? {w} group by d.book, d.date""", [LIVE] + p)
    return {r['book']: r for r in rows}


def active_adjustments(store):
    return {r['book']: r['a'] for r in store.q("select book, sum(amount_usd) a from flash_adjust where status = 'active' and date = ? group by 1", [LIVE])}


def signed(store):
    return {r['book']: r for r in store.q('select * from flash_signoff where date = ?', [LIVE])}


def layer(store, rows):
    """Called by the recalculation on the flash rows it is about to write: a signed book keeps its stored row, an unsigned
    book takes its active desk adjustments on top of the trades."""
    sg, adj = signed(store), active_adjustments(store)
    cur = {r['book']: r for r in store.q('select * from flash where date = ?', [LIVE])}
    out = []
    for r in rows:
        if str(r['date'])[:10] != str(LIVE):
            out.append(r)
        elif r['book'] in sg and r['book'] in cur:
            out.append(cur[r['book']])
        elif adj.get(r['book']):
            a = adj[r['book']]
            out.append(dict(r, **{k: round((r[k] or 0.0) + a, 2) for k in SUMS}))
        else:
            out.append(r)
    return out


def _shift(store, book, amount):
    """Add an amount to the flash totals of a book on the live day (and to its signed figure)."""
    store.x('update flash set total = round(total + ?, 2), mtd = round(mtd + ?, 2), qtd = round(qtd + ?, 2), ytd = round(ytd + ?, 2) '
            'where book = ? and date = ?', [amount, amount, amount, amount, book, LIVE])
    store.x('update flash_signoff set total = round(total + ?, 2), mtd = round(mtd + ?, 2) where book = ? and date = ?', [amount, amount, book, LIVE])


def _write(store, book, row):
    store.x('update flash set new_business = ?, carry = ?, rates_prices = ?, fx_translation = ?, total = ?, mtd = ?, qtd = ?, ytd = ? '
            'where book = ? and date = ?', [row['new_business'], row['carry'], row['rates_prices'], row['fx_translation'], row['total'], row['mtd'],
                                            row['qtd'], row['ytd'], book, LIVE])


def _two(actor, approved_by):
    actor, approved_by = (actor or '').strip(), (approved_by or '').strip()
    if not actor or not approved_by:
        raise ValueError('actor (who asks) and approved_by (who approves) are both required')
    if actor.lower() == approved_by.lower():
        raise ValueError('the person who approves must differ from the one who asks')
    return actor, approved_by


# ---------------------------------------------------------------- actions
def add_adjustment(store, book, amount, comment, actor, ts=None):
    amount = round(float(amount), 2)
    if not amount:
        raise ValueError('amount_usd is required')
    if not (comment or '').strip() or not (actor or '').strip():
        raise ValueError('a desk adjustment needs a comment and the name of the person entering it')
    if not store.q('select 1 from flash where book = ? and date = ?', [book, LIVE]):
        raise KeyError(f'no flash for book {book} on {LIVE}')
    ts = ts or live.now(store)
    n = store.q('select count(*) n from flash_adjust')[0]['n'] + 1
    aid = f'FA{LIVE:%y%m%d}-{n:03d}'
    store.x("insert into flash_adjust values (?, ?, ?, ?, ?, ?, ?, 'active', null, null, null, null)", [aid, book, LIVE, amount, comment.strip(), actor.strip(), ts])
    _shift(store, book, amount)
    live.emit(store, 'flash', f"Flash adjustment {aid}: {book} USD {amount:,.2f} ({comment.strip()})", sim_ts=ts, source='flash', ref_type='flash_adjust',
              ref_id=aid, detail={'book': book, 'amount_usd': amount, 'by': actor.strip()})
    return dict(adj_id=aid, book=book, amount_usd=amount, status='active')


def withdraw_adjustment(store, adj_id, actor, approved_by, reason):
    actor, approved_by = _two(actor, approved_by)
    if not (reason or '').strip():
        raise ValueError('a reason is required')
    r = store.q('select * from flash_adjust where adj_id = ?', [adj_id])
    if not r:
        raise KeyError(adj_id)
    r = r[0]
    if r['status'] != 'active':
        raise ValueError(f"adjustment {adj_id} is already {r['status']}")
    now = live.now(store)
    store.x("update flash_adjust set status = 'withdrawn', withdrawn_by = ?, approved_by = ?, withdrawn_at = ?, reason = ? where adj_id = ?",
            [actor, approved_by, now, reason.strip(), adj_id])
    _shift(store, r['book'], -r['amount_usd'])
    live.emit(store, 'flash', f"Flash adjustment {adj_id} withdrawn: {r['book']} USD {-r['amount_usd']:,.2f}, by {actor}, approved by {approved_by}",
              sim_ts=now, source='flash', ref_type='flash_adjust', ref_id=adj_id, detail={'book': r['book'], 'reason': reason.strip()}, action=True)
    return dict(adj_id=adj_id, book=r['book'], status='withdrawn', amount_usd=r['amount_usd'])


def restate(store, book, actor, approved_by, reason):
    actor, approved_by = _two(actor, approved_by)
    if not (reason or '').strip():
        raise ValueError('a reason is required')
    if book not in signed(store):
        raise ValueError(f'the flash of {book} is not signed yet: it still follows the trades')
    new = trade_level(store, book).get(book)
    old = store.q('select * from flash where book = ? and date = ?', [book, LIVE])
    if not new or not old:
        raise KeyError(book)
    a = active_adjustments(store).get(book) or 0.0
    new = dict(new, **{k: round((new[k] or 0.0) + a, 2) for k in SUMS})
    old = old[0]
    if abs(new['total'] - old['total']) < 0.005 and abs(new['mtd'] - old['mtd']) < 0.005:
        raise ValueError(f'the flash of {book} already agrees with the trades: nothing to restate')
    now = live.now(store)
    _write(store, book, new)
    store.x('update flash_signoff set total = ?, mtd = ? where book = ? and date = ?', [new['total'], new['mtd'], book, LIVE])
    n = store.q('select count(*) n from flash_restate')[0]['n'] + 1
    rid = f'FR{LIVE:%y%m%d}-{n:03d}'
    store.x('insert into flash_restate values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [rid, book, LIVE, old['total'], new['total'], actor, approved_by, reason.strip(), now])
    live.emit(store, 'flash', f"Flash restated {rid}: {book} from USD {old['total']:,.2f} to USD {new['total']:,.2f}, by {actor}, approved by {approved_by}",
              sim_ts=now, source='flash', ref_type='flash_restate', ref_id=rid, detail={'book': book, 'reason': reason.strip()}, action=True)
    return dict(restate_id=rid, book=book, old_total=old['total'], new_total=new['total'], change=round(new['total'] - old['total'], 2))


# ---------------------------------------------------------------- the day
def _sign_all(store, ts):
    desk = {r['book_id']: r['desk'] for r in store.q('select book_id, desk from ref_books')}
    rows = store.q('select book, total, mtd from flash where date = ? order by book', [LIVE])
    for r in rows:
        store.x('insert into flash_signoff values (?, ?, ?, ?, ?, ?)', [r['book'], LIVE, r['total'], r['mtd'], f"{desk.get(r['book']) or 'Trading'} desk head", ts])
    live.emit(store, 'flash', f"Flash P&L signed by the desks: {len(rows)} books, USD {sum(r['total'] for r in rows):,.2f}", sim_ts=ts, source='flash',
              ref_type='flash_signoff', ref_id=str(LIVE), detail={'books': len(rows)})


def _amend_swap(store, ts):
    t = store.q('select notional from trades where trade_id = ?', [SWAP])
    if not t or abs(t[0]['notional'] - SWAP_NEW) < 0.5:
        return None
    r = store.amend('trades', SWAP, 'notional', SWAP_NEW, 'Front office booking', author='Middle office',
                    reason='Notional corrected after the signed counter-confirmation', scenario='DAY')
    live.emit(store, 'amend', f"Amended trades.notional of {SWAP}: {r['old']} to {r['new']}", sim_ts=ts, source='amend', ref_type='trades', ref_id=SWAP,
              trade_id=SWAP, detail=r)
    return r['change_id']


def on_tick(store, now):
    done = _done(store)
    on = issues_on()
    if on and 'adjust' not in done and now >= at(ADJ_AT):
        r = add_adjustment(store, ADJ_BOOK, ADJ_AMOUNT, 'Desk mark on an illiquid position, support to follow', 'Rates desk', at(ADJ_AT))
        _mark(store, 'adjust', now, r['adj_id'])
    if 'cut' not in done and now >= at(CUT):
        _sign_all(store, at(CUT))
        _mark(store, 'cut', now)
    if on and 'amend' not in done and now >= at(AMEND_AT):
        cid = _amend_swap(store, at(AMEND_AT))
        _mark(store, 'amend', now, str(cid) if cid else None)


def on_rewind(store, at_):
    """Back to 07:00: the flash follows the trades again, the scripted amendment is undone and the script replays."""
    for c in store.q("select change_id, key_value, field, old_value from changes where scenario = 'DAY' and status = 'active' and table_name = 'trades'"):
        store.x(f"update trades set {c['field']} = cast(? as double) where trade_id = ?", [c['old_value'], c['key_value']])
        store.x("update changes set status = 'rewound' where change_id = ?", [c['change_id']])
    for t in ('flash_signoff', 'flash_adjust', 'flash_restate', 'flash_script'):
        store.x(f'delete from {t}')
    for book, row in trade_level(store).items():
        _write(store, book, row)


# ---------------------------------------------------------------- views
def status(store, book=None):
    now = live.now(store)
    sg, tl = signed(store), trade_level(store)
    adj = store.q('select * from flash_adjust where date = ? order by adj_id', [LIVE])
    rst = store.q('select * from flash_restate where date = ? order by restate_id', [LIVE])
    out = []
    for f in store.q('select book, total, mtd from flash where date = ? order by book', [LIVE]):
        if book and f['book'] != book:
            continue
        s, t = sg.get(f['book']), tl.get(f['book'], {})
        a = round(sum(x['amount_usd'] for x in adj if x['book'] == f['book'] and x['status'] == 'active'), 2)
        out.append(dict(book=f['book'], flash_total=f['total'], flash_mtd=f['mtd'], signed=bool(s), signed_by=s['signed_by'] if s else None,
                        signed_at=s['sim_ts'] if s else None, trade_level_total=t.get('total'), adjustments_usd=a,
                        flash_minus_trades=round(f['total'] - (t.get('total') or 0.0) - a, 2),
                        adjustments=[x for x in adj if x['book'] == f['book']], restatements=[x for x in rst if x['book'] == f['book']]))
    return dict(now=now, date=LIVE, cut=CUT.strftime('%H:%M'), signed=bool(sg), books=out, adjustments=adj, restatements=rst)


def day_issues(store, key=False):
    """The scripted issues of the day. Amounts are flash minus GL, USD."""
    out = []
    done = _done(store)
    if 'amend' in done:
        tl, f = trade_level(store, 'XCCY-NY').get('XCCY-NY', {}), store.q('select total from flash where book = ? and date = ?', ['XCCY-NY', LIVE])
        a = active_adjustments(store).get('XCCY-NY') or 0.0
        amt = round(f[0]['total'] - (tl.get('total') or 0.0) - a, 2) if f else None
        out.append(dict(issue='DAY-1', book='XCCY-NY', side='flash', at=at(AMEND_AT),
                        cause=f'Timing: swap {SWAP} amended at 18:05, after the flash was signed at 17:45; the sub-ledger and the GL carry the amendment',
                        amount_usd=amt, treatment='No GL entry. Restate the flash of the book (POST /api/flash/restate)',
                        open=bool(amt)))
    if 'adjust' in done:
        r = store.q('select * from flash_adjust where adj_id = ?', [done['adjust']['ref']])
        if r:
            out.append(dict(issue='DAY-5', book=r[0]['book'], side='flash', at=at(ADJ_AT),
                            cause=f"Flash adjustment {r[0]['adj_id']} entered by the desk with no posting behind it",
                            amount_usd=r[0]['amount_usd'], treatment='Refer to the desk; withdraw the adjustment unless it is supported (POST /api/flash/adjust/withdraw)',
                            open=r[0]['status'] == 'active'))
    try:
        from . import journal
        out += journal.gl_issues(store)
    except Exception:
        pass
    out.sort(key=lambda x: x['issue'])
    if not key:
        return dict(count=len(out), note='causes, amounts and treatments with answer_key=1')
    return dict(count=len(out), issues=out)


def r_status(app, a):
    return status(app.store, a.get('book'))


def r_adjust(app, b):
    return add_adjustment(app.store, b.get('book'), b.get('amount_usd') or 0, b.get('comment'), b.get('actor'))


def r_withdraw(app, b):
    return withdraw_adjustment(app.store, b.get('adj_id'), b.get('actor'), b.get('approved_by'), b.get('reason'))


def r_restate(app, b):
    return restate(app.store, b.get('book'), b.get('actor'), b.get('approved_by'), b.get('reason'))


def r_issues(app, a):
    return day_issues(app.store, a.get('answer_key') == '1')


ROUTES = {'GET /api/flash/status': r_status, 'POST /api/flash/adjust': r_adjust, 'POST /api/flash/adjust/withdraw': r_withdraw,
          'POST /api/flash/restate': r_restate, 'GET /api/day/issues': r_issues}
