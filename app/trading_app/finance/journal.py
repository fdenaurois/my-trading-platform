"""Adjustment journal: manual journals posted to the GL on the live day, and the GL side of the scripted issues of the day.

An adjustment journal is a balanced set of GL lines for one book, entered by one person and approved by another. Its lines go
into gl_journal with the journal id as batch id and the source 'Adjustment journal', so every GL view (reconciliation, P&L to GL,
T-accounts, trial balance, reports) includes them. The recalculation only rebuilds the lines that come from the trading
sub-ledger: adjustment journals and the lines of other sources stay as posted.

  gl_adjustments   one row per journal: id, book, description, reason, author, approver, time, status, the journal it reverses

Scripted GL issues of the day (off with HG_DAY_ISSUES=0), written into the 18:30 batch GLB261215 when the working copy is built:
  XCCY-NY       source 'GL revaluation': the EUR translation is USD 1,187.42 away from the sub-ledger (4150 against 1500)
  GOVT-USD-NY   source 'GL interface':   the day's P&L of one bond trade sits on 1200 instead of 4100
  REPO-USD-NY   source 'GL interface':   the interest accrual of the day (4200 against 1300) is posted twice
The flash side of the day's issues is in flash.py. The expected findings are in GET /api/day/issues?answer_key=1.

Routes
  GET  /api/gl/adjustments[?book=]   the journals with their lines
  GET  /api/gl/accounts              the chart of accounts a journal line can use
  POST /api/gl/adjust                {book, description, reason, actor, approved_by, lines: [{account, ccy, amount_usd, amount_txn}]}
                                     amount_usd > 0 is a debit, < 0 a credit; the lines must add up to zero in USD; amount_txn
                                     defaults to amount_usd for a USD line and to 0 for another currency
  POST /api/gl/adjust/reverse        {journal_id, actor, approved_by, reason}   posts the opposite lines
A journal is posted once the GL batch of the day is in (18:30)."""
from datetime import datetime
from .. import live
from ..operations import settle as S
from . import flash as F

TODAY = live.LIVE_DAY
SRC = 'Adjustment journal'
FX_DIFF = 1187.42


# ---------------------------------------------------------------- tables and GL lines
def init(store, reset):
    if reset:
        store.x('drop table if exists gl_adjustments')
    store.x("""create table if not exists gl_adjustments (journal_id varchar, posting_date date, book varchar, description varchar, reason varchar,
               author varchar, approved_by varchar, sim_ts timestamp, real_ts timestamp, status varchar, reverses varchar, lines integer, debits_usd double)""")
    if F.issues_on() and not store.q("select 1 from gl_journal where source in ('GL interface', 'GL revaluation') limit 1"):
        seed_issues(store)


def accounts(store):
    rows = store.q("select distinct account, account_name from gl_journal union select distinct account, account_name from gl_opening order by 1")
    return {r['account']: r['account_name'] for r in rows}


def _insert(store, book, batch_id, source, lines):
    """Write GL lines for one book on the live day. lines: [(account, ccy, amount_txn, amount_usd)]. Returns the line ids."""
    names = accounts(store)
    b = store.q('select entity_id, cost_center from ref_books where book_id = ?', [book])
    if not b:
        raise KeyError(f'unknown book {book}')
    n0 = store.q("select coalesce(max(try_cast(substr(gl_line_id, 2) as integer)), 0) s from gl_journal")[0]['s']
    ids = []
    for acct, ccy, txn, usd in lines:
        n0 += 1
        ids.append(f'G{n0:07d}')
        store.x('insert into gl_journal (gl_line_id, batch_id, posting_date, entity_id, book, cost_center, account, account_name, ccy, amount_txn, amount_usd, source) '
                'values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [ids[-1], batch_id, TODAY, b[0]['entity_id'], book, b[0]['cost_center'], acct, names.get(acct, acct), ccy, round(txn, 2), round(usd, 2), source])
    return ids


# ---------------------------------------------------------------- scripted GL issues of the day
def seed_issues(store):
    batch = f'GLB{TODAY:%y%m%d}'
    _insert(store, 'XCCY-NY', batch, 'GL revaluation', [('4150', 'EUR', 0.0, FX_DIFF), ('1500', 'EUR', 0.0, -FX_DIFF)])
    t = store.q("""select p.trade_id, p.total from pnl_daily p join trades t on t.trade_id = p.trade_id
                   where p.book = 'GOVT-USD-NY' and p.date = ? and t.trade_date < ? and t.ccy = 'USD' order by abs(p.total) desc, p.trade_id limit 1""", [TODAY, TODAY])
    if t and abs(t[0]['total']) >= 0.01:
        p = round(t[0]['total'], 2)
        _insert(store, 'GOVT-USD-NY', batch, 'GL interface', [('4100', 'USD', p, p), ('1200', 'USD', -p, -p)])
    dup = store.q("""select account, ccy, amount_txn, amount_usd from gl_journal where book = 'REPO-USD-NY' and posting_date = ?
                     and source = 'Trading sub-ledger' and account = '4200'""", [TODAY])
    if dup:
        x = dup[0]
        _insert(store, 'REPO-USD-NY', batch, 'GL interface', [('4200', x['ccy'], x['amount_txn'], x['amount_usd']), ('1300', x['ccy'], -x['amount_txn'], -x['amount_usd'])])


def gl_issues(store):
    """Answer key of the GL issues: the lines still in the GL that the sub-ledger does not explain, net of adjustment journals."""
    def net(book, account):
        r = store.q("""select round(sum(case when source <> 'Trading sub-ledger' then amount_usd else 0 end), 2) other,
                              round(sum(case when source in ('GL interface', 'GL revaluation') then amount_usd else 0 end), 2) planted
                       from gl_journal where book = ? and account = ? and posting_date = ?""", [book, account, TODAY])
        return (r[0]['other'] or 0.0, r[0]['planted'] or 0.0) if r else (0.0, 0.0)
    out = []
    for issue, book, acct, cause, treat in (
            ('DAY-2', 'XCCY-NY', '4150', 'FX rate source: the GL revaluation translates the EUR leg at a different spot than the flash and the sub-ledger (4150 against 1500, EUR)',
             'Adjustment journal: bring 4150 and 1500 (EUR) back to the sub-ledger; align the rate source'),
            ('DAY-3', 'GOVT-USD-NY', '4100', 'Account mapping: the day P&L of one bond trade sits on the balance sheet account 1200 instead of 4100',
             'Adjustment journal: reclassify from 1200 to 4100; raise a GL mapping change'),
            ('DAY-4', 'REPO-USD-NY', '4200', 'Duplicate posting: the interest accrual of the day (4200 against 1300) is in the batch twice',
             'Adjustment journal: reverse the duplicate lines')):
        other, planted = net(book, acct)
        if planted:
            out.append(dict(issue=issue, book=book, side='GL', at=datetime(TODAY.year, TODAY.month, TODAY.day, 18, 30),
                            cause=cause, amount_usd=planted, treatment=treat, open=abs(other) >= 0.005))
    return out


# ---------------------------------------------------------------- journals
def post(store, book, description, reason, actor, approved_by, lines, reverses=None):
    from . import gl as G
    actor, approved_by = F._two(actor, approved_by)
    now = live.now(store)
    if not G.batch_in(TODAY, now):
        raise ValueError(f'the GL batch of {TODAY} posts at {G.BATCH_AT:%H:%M}: adjustment journals open after it')
    if not (description or '').strip() or not (reason or '').strip():
        raise ValueError('a journal needs a description and a reason')
    if not isinstance(lines, list) or len(lines) < 2:
        raise ValueError('a journal needs at least two lines')
    names = accounts(store)
    out = []
    for i, l in enumerate(lines, 1):
        acct, ccy = str(l.get('account') or '').strip(), str(l.get('ccy') or 'USD').strip().upper()
        if acct not in names:
            raise ValueError(f'line {i}: unknown account {acct} (see GET /api/gl/accounts)')
        try:
            usd = round(float(l.get('amount_usd')), 2)
            txn = round(float(l['amount_txn']), 2) if l.get('amount_txn') is not None else (usd if ccy == 'USD' else 0.0)
        except (TypeError, ValueError):
            raise ValueError(f'line {i}: amount_usd must be a number')
        if not usd and not txn:
            raise ValueError(f'line {i}: the amount is zero')
        out.append((acct, ccy, txn, usd))
    bal = round(sum(l[3] for l in out), 2)
    if abs(bal) >= 0.005:
        raise ValueError(f'the journal does not balance: debits minus credits is USD {bal:,.2f}')
    n = store.q('select count(*) n from gl_adjustments')[0]['n'] + 1
    jid = f'ADJ{TODAY:%y%m%d}-{n:03d}'
    ids = _insert(store, book, jid, SRC, out)
    dr = round(sum(l[3] for l in out if l[3] > 0), 2)
    store.x('insert into gl_adjustments values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [jid, TODAY, book, description.strip(), reason.strip(), actor, approved_by, now, datetime.now(), 'posted', reverses, len(out), dr])
    live.emit(store, 'gl', f"Adjustment journal {jid} posted: {book}, {description.strip()} (USD {dr:,.2f}), by {actor}, approved by {approved_by}",
              sim_ts=now, source='gl', ref_type='journal', ref_id=jid, detail={'book': book, 'lines': ids, 'reason': reason.strip()}, action=True)
    return dict(journal_id=jid, book=book, lines=ids, debits_usd=dr, status='posted')


def reverse(store, journal_id, actor, approved_by, reason):
    j = store.q('select * from gl_adjustments where journal_id = ?', [journal_id])
    if not j:
        raise KeyError(journal_id)
    j = j[0]
    if j['status'] != 'posted':
        raise ValueError(f"journal {journal_id} is {j['status']}")
    ls = store.q('select account, ccy, amount_txn, amount_usd from gl_journal where batch_id = ? order by gl_line_id', [journal_id])
    r = post(store, j['book'], f"Reversal of {journal_id}: {j['description']}", reason, actor, approved_by,
             [dict(account=l['account'], ccy=l['ccy'], amount_txn=-l['amount_txn'], amount_usd=-l['amount_usd']) for l in ls], reverses=journal_id)
    store.x("update gl_adjustments set status = 'reversed' where journal_id = ?", [journal_id])
    return r


def listing(store, book=None):
    js = store.q('select * from gl_adjustments' + (' where book = ?' if book else '') + ' order by journal_id', [book] if book else [])
    ls = store.q("select gl_line_id, batch_id, account, account_name, ccy, amount_txn, amount_usd from gl_journal where source = ? order by gl_line_id", [SRC])
    for j in js:
        j['gl_lines'] = [l for l in ls if l['batch_id'] == j['journal_id']]
    return js


def on_rewind(store, at):
    """Back to 07:00: the journals posted after it are removed with their lines."""
    store.x("delete from gl_journal where source = ? and batch_id in (select journal_id from gl_adjustments where sim_ts > ?)", [SRC, at])
    store.x('delete from gl_adjustments where sim_ts > ?', [at])


def r_list(app, a):
    return dict(now=live.now(app.store), journals=listing(app.store, a.get('book')))


def r_accounts(app, a):
    return [dict(account=k, account_name=v, type='P&L' if k.startswith('4') else 'Balance sheet') for k, v in accounts(app.store).items()]


def r_post(app, b):
    return post(app.store, b.get('book'), b.get('description'), b.get('reason'), b.get('actor'), b.get('approved_by'), b.get('lines'))


def r_reverse(app, b):
    return reverse(app.store, b.get('journal_id'), b.get('actor'), b.get('approved_by'), b.get('reason'))


ROUTES = {'GET /api/gl/adjustments': r_list, 'GET /api/gl/accounts': r_accounts, 'POST /api/gl/adjust': r_post, 'POST /api/gl/adjust/reverse': r_reverse}
