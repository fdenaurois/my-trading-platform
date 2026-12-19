"""Daily finance, risk and collateral outputs, built from the working tables when opened (so amendments show).

Each report returns columns, rows, an optional total row, a CSV text and notes. Types: gl_journal, subledger_gl_recon,
pnl_flash, pnl_attribution, pnl_to_gl, trial_balance, ccp_margin, market_data, risk_dv01, risk_fx."""
import ast
from datetime import date

BUCKETS = ['3M', '1Y', '2Y', '5Y', '10Y', '30Y']


def csv(cols, rows, header=None, trailer=None):
    def cell(v):
        if v is None:
            return ''
        if isinstance(v, float):
            return f'{v:.2f}'
        s = str(v)
        return '"' + s.replace('"', '""') + '"' if (',' in s or '"' in s) else s
    lines = ([header] if header else []) + [','.join(c[1] for c in cols)] + [','.join(cell(r.get(c[0])) for c in cols) for r in rows]
    return '\n'.join(lines + ([trailer] if trailer else []))


def prev_close(store, d):
    m = store.manifest
    days = [date.fromisoformat(x) for x in m['daily']]
    return days[days.index(d) - 1] if d in days and days.index(d) > 0 else date.fromisoformat(m['bases']['MTD'])


def gl_journal(store, d, p):
    rows = store.q('select * from gl_journal where posting_date = ? order by gl_line_id', [d])
    for r in rows:
        r['dr_cr'] = 'Dr' if r['amount_usd'] > 0 or (r['amount_usd'] == 0 and r['amount_txn'] > 0) else 'Cr'
    cols = [('gl_line_id', 'Line'), ('batch_id', 'Batch'), ('entity_id', 'Entity'), ('cost_center', 'Cost center'), ('book', 'Book'), ('account', 'Account'),
            ('account_name', 'Account name'), ('ccy', 'Ccy'), ('amount_txn', 'Amount, ccy', 'n'), ('amount_usd', 'Amount, USD', 'n'), ('dr_cr', 'Dr/Cr')]
    dr = sum(r['amount_usd'] for r in rows if r['amount_usd'] > 0)
    cr = -sum(r['amount_usd'] for r in rows if r['amount_usd'] < 0)
    head = f"HDR,GLB{d:%y%m%d},{d.isoformat()},TRADING-SUBLEDGER,{len(rows)} lines"
    trail = f"TRL,{len(rows)},{dr:.2f},{cr:.2f}"
    notes = [f'Debits USD {dr:,.2f}, credits USD {cr:,.2f}, difference USD {dr - cr:,.2f}.',
             'The GL receives the trading sub-ledger postings summarised by book, account and currency; the trailer carries the control totals.']
    return cols, rows, None, csv(cols, rows, head, trail), notes


def subledger_gl_recon(store, d, p):
    rows = store.q("""with s as (select book, account, ccy, round(sum(amount_txn), 2) sl_txn, round(sum(amount_usd), 2) sl_usd from ledger_postings
                                 where date = ? group by all),
                          g as (select book, account, ccy, round(sum(amount_txn), 2) gl_txn, round(sum(amount_usd), 2) gl_usd from gl_journal
                                 where posting_date = ? group by all)
                      select coalesce(s.book, g.book) book, coalesce(s.account, g.account) account, coalesce(s.ccy, g.ccy) ccy,
                             coalesce(sl_txn, 0) sl_txn, coalesce(gl_txn, 0) gl_txn, coalesce(sl_usd, 0) sl_usd, coalesce(gl_usd, 0) gl_usd
                      from s full outer join g on s.book = g.book and s.account = g.account and s.ccy = g.ccy order by 1, 2, 3""", [d, d])
    for r in rows:
        r['diff_usd'] = round(r['sl_usd'] - r['gl_usd'], 2)
        r['diff_txn'] = round(r['sl_txn'] - r['gl_txn'], 2)
        r['status'] = 'Matched' if abs(r['diff_usd']) < 0.005 and abs(r['diff_txn']) < 0.005 else 'Break'
    cols = [('book', 'Book'), ('account', 'Account'), ('ccy', 'Ccy'), ('sl_txn', 'Sub-ledger, ccy', 'n'), ('gl_txn', 'GL, ccy', 'n'), ('diff_txn', 'Difference, ccy', 'n'),
            ('sl_usd', 'Sub-ledger, USD', 'n'), ('gl_usd', 'GL, USD', 'n'), ('diff_usd', 'Difference, USD', 'n'), ('status', 'Status')]
    breaks = [r for r in rows if r['status'] == 'Break']
    notes = [f"{len(rows)} lines, {len(breaks)} break{'s' if len(breaks) != 1 else ''}."]
    return cols, rows, None, csv(cols, rows), notes


def pnl_flash(store, d, p):
    rows = store.q('select f.book, b.desk, f.total dtd, f.mtd, f.qtd, f.ytd from flash f join ref_books b on b.book_id = f.book where f.date = ? order by b.desk, f.book', [d])
    cols = [('desk', 'Desk'), ('book', 'Book'), ('dtd', 'Day', 'n'), ('mtd', 'Month to date', 'n'), ('qtd', 'Quarter to date', 'n'), ('ytd', 'Year to date', 'n')]
    tot = {'desk': 'Total', 'book': '', **{k: round(sum(r[k] for r in rows), 2) for k in ('dtd', 'mtd', 'qtd', 'ytd')}}
    return cols, rows, tot, csv(cols, rows + [tot]), ['USD. Value at the close less value at the previous close (day), at 30 Nov (month), 30 Sep (quarter) and 31 Dec 2025 (year).']


def pnl_attribution(store, d, p):
    rows = store.q('select f.book, b.desk, f.new_business, f.carry, f.rates_prices, f.fx_translation, f.total from flash f join ref_books b on b.book_id = f.book '
                   'where f.date = ? order by b.desk, f.book', [d])
    cols = [('desk', 'Desk'), ('book', 'Book'), ('new_business', 'New business', 'n'), ('carry', 'Carry', 'n'), ('rates_prices', 'Rates and prices', 'n'),
            ('fx_translation', 'FX translation', 'n'), ('total', 'Total', 'n')]
    tot = {'desk': 'Total', 'book': '', **{k: round(sum(r[k] for r in rows), 2) for k in ('new_business', 'carry', 'rates_prices', 'fx_translation', 'total')}}
    return cols, rows, tot, csv(cols, rows + [tot]), ['USD. Carry: the previous close curves rolled to today; rates and prices: the move in curves and prices; FX translation: the move in spot rates.']


def pnl_to_gl(store, d, p):
    rows = store.q("""with f as (select book, total, mtd from flash where date = ?),
                          g as (select book, -round(sum(case when posting_date = ? then amount_usd else 0 end), 2) gl_day,
                                       -round(sum(amount_usd), 2) gl_mtd from gl_journal
                                 where account like '4%' and posting_date <= ? and posting_date > ? group by book)
                      select coalesce(f.book, g.book) book, coalesce(f.total, 0) flash_day, coalesce(g.gl_day, 0) gl_day,
                             coalesce(f.mtd, 0) flash_mtd, coalesce(g.gl_mtd, 0) gl_mtd
                      from f full outer join g on f.book = g.book order by 1""", [d, d, d, store.manifest['bases']['MTD']])
    for r in rows:
        r['diff_day'] = round(r['flash_day'] - r['gl_day'], 2)
        r['diff_mtd'] = round(r['flash_mtd'] - r['gl_mtd'], 2)
        r['status'] = 'Attested' if abs(r['diff_day']) < 0.005 and abs(r['diff_mtd']) < 0.005 else 'Exception'
    cols = [('book', 'Book'), ('flash_day', 'Flash, day', 'n'), ('gl_day', 'GL P&L, day', 'n'), ('diff_day', 'Difference, day', 'n'), ('flash_mtd', 'Flash, MTD', 'n'),
            ('gl_mtd', 'GL P&L, MTD', 'n'), ('diff_mtd', 'Difference, MTD', 'n'), ('status', 'Status')]
    tot = {'book': 'Total', **{k: round(sum(r[k] for r in rows), 2) for k in ('flash_day', 'gl_day', 'diff_day', 'flash_mtd', 'gl_mtd', 'diff_mtd')}, 'status': ''}
    ex = [r for r in rows if r['status'] != 'Attested']
    return cols, rows, tot, csv(cols, rows + [tot]), [f"USD. GL P&L is the sum of the P&L accounts (4xxx) in the GL journal, sign reversed. {len(ex)} exception{'s' if len(ex) != 1 else ''}."]


def trial_balance(store, d, p):
    has_ob = bool(store.q("select 1 from information_schema.tables where table_name = 'gl_opening'"))
    ob = ("select account, account_name, book, balance_usd as opening, 0.0 as amt from gl_opening union all "
          if has_ob else "")
    rows = store.q(f"""with x as ({ob}select account, account_name, book, 0.0 as opening, amount_usd as amt from gl_journal
                                  where posting_date <= ? and posting_date > ?)
                      select account, any_value(account_name) account_name, book, round(sum(opening), 2) opening,
                             round(sum(case when amt > 0 then amt else 0 end), 2) debits, round(sum(case when amt < 0 then -amt else 0 end), 2) credits,
                             round(sum(opening) + sum(amt), 2) closing
                      from x group by account, book having round(sum(abs(opening)) + sum(abs(amt)), 2) <> 0 order by account, book""",
                   [d, store.manifest['bases']['MTD']])
    cols = [('account', 'Account'), ('account_name', 'Account name'), ('book', 'Book'), ('opening', 'Opening 30 Nov', 'n'), ('debits', 'Debits', 'n'),
            ('credits', 'Credits', 'n'), ('closing', 'Closing', 'n')]
    tot = {'account': 'Total', 'account_name': '', 'book': '', **{k: round(sum(r[k] for r in rows), 2) for k in ('opening', 'debits', 'credits', 'closing')}}
    return cols, rows, tot, csv(cols, rows + [tot]), [
        'USD. Opening balances at the 30 Nov close, December activity from 1 Dec, closing balance. The totals of opening and closing are zero when the ledger balances.',
        'Trading books open from the sub-ledger. Book TREASURY-NY carries an illustrative house balance sheet (loans, investments, deposits, debt, capital). '
        'Accounts 1095-CCY hold the month-end FX sweep of settled non-USD cash to USD with Treasury.']


def ccp_margin(store, d, p):
    ccp = p.get('ccp')
    pc = prev_close(store, d)
    rows = store.q("""select t.trade_id, t.product, t.instrument, t.ccy,
                             case when t.product = 'Future' then v.value_ccy else v.mtm_ccy end as today,
                             coalesce(case when t.product = 'Future' then w.value_ccy else w.mtm_ccy end, 0) as prev
                      from trades t join valuations_by_ccy v on v.trade_id = t.trade_id and v.date = ? and v.ccy = t.ccy
                      left join valuations_by_ccy w on w.trade_id = t.trade_id and w.date = ? and w.ccy = t.ccy
                      where t.cleared_at = ? order by t.trade_id""", [d, pc, ccp])
    for r in rows:
        r['vm'] = round(r['today'] - r['prev'], 2)
    cols = [('trade_id', 'Trade'), ('product', 'Product'), ('instrument', 'Instrument'), ('ccy', 'Ccy'), ('prev', 'Value, previous close', 'n'),
            ('today', 'Value, this close', 'n'), ('vm', 'Variation margin', 'n')]
    tot = {'trade_id': 'Total', 'product': '', 'instrument': '', 'ccy': '', 'prev': None, 'today': None, 'vm': round(sum(r['vm'] for r in rows), 2)}
    m = store.q('select call_amount, ccy from margin where date = ? and counterparty = ?', [d, ccp])
    called = ', '.join(f"{x['ccy']} {x['call_amount']:,.2f}" for x in m) or 'none'
    return cols, rows, tot, csv(cols, rows + [tot], f'MARGIN STATEMENT,{ccp},HARGROVE HOUSE ACCOUNT,{d.isoformat()}'), [
        f'Variation margin positive: paid to the bank. Statement total by currency: {called}.',
        'Futures: change in value including settled margin; cleared swaps: change in mark-to-market. Initial margin is not modelled in the demo.']


def market_data(store, d, p):
    rows = []
    for r in store.q('select pair, spot, points_1M, points_3M, points_6M, points_1Y from md_fx where date = ? order by pair', [d]):
        rows.append(dict(kind='FX spot and points', name=f"{r['pair'][:3]}-{r['pair'][3:]}", tenor='spot', value=r['spot'], detail=f"1M {r['points_1M']}, 3M {r['points_3M']}, 6M {r['points_6M']}, 1Y {r['points_1Y']}"))
    def yrs(t):
        return float(t[:-1]) / (12 if t.endswith('M') else 1) if t[:-1].replace('.', '').isdigit() else 0
    for r in sorted(store.q('select ccy, index, tenor, par_rate_pct from md_par_swaps where date = ?', [d]), key=lambda r: (r['ccy'], r['index'], yrs(r['tenor']))):
        rows.append(dict(kind='Par swap rate, %', name=f"{r['ccy']} {r['index']}", tenor=r['tenor'], value=r['par_rate_pct'], detail=''))
    for r in store.q('select ccy, curve, tenor, zero_rate_pct from md_curves where date = ? order by ccy, curve, years', [d]):
        rows.append(dict(kind='Zero rate, %', name=f"{r['ccy']} {r['curve']}", tenor=r['tenor'], value=r['zero_rate_pct'], detail=''))
    for r in store.q('select index, fixing_pct from md_fixings where date = ? order by index', [d]):
        rows.append(dict(kind='Fixing, %', name=r['index'], tenor='', value=r['fixing_pct'], detail=''))
    for r in store.q('select security_id, name, clean_price, yield_pct from md_bond_prices where date = ? order by security_id', [d]):
        rows.append(dict(kind='Bond close', name=r['name'], tenor=r['security_id'], value=r['clean_price'], detail=f"yield {r['yield_pct']}%"))
    for r in store.q('select contract, settlement_price from md_futures_repo where date = ? order by contract', [d]):
        rows.append(dict(kind='Futures settlement', name=r['contract'], tenor='', value=r['settlement_price'], detail=''))
    cols = [('kind', 'Type'), ('name', 'Name'), ('tenor', 'Tenor or ID'), ('value', 'Value', 'n6'), ('detail', 'Detail')]
    return cols, rows, None, csv(cols, rows), ['The close snapshot every valuation of the day uses.']


def risk_dv01(store, d, p):
    data = store.q('select book, ccy, bucket, round(sum(dv01_usd), 2) v from risk_buckets where date = ? group by all', [d])
    piv = {}
    for r in data:
        k = (r['book'], r['ccy'])
        piv.setdefault(k, {'book': r['book'], 'ccy': r['ccy']})[r['bucket']] = r['v']
    rows = []
    for k in sorted(piv):
        r = piv[k]
        for b in BUCKETS:
            r.setdefault(b, 0.0)
        r['total'] = round(sum(r[b] for b in BUCKETS), 2)
        if any(abs(r[b]) >= 0.5 for b in BUCKETS):
            rows.append(r)
    cols = [('book', 'Book'), ('ccy', 'Curve')] + [(b, b, 'n') for b in BUCKETS] + [('total', 'Total', 'n')]
    tot = {'book': 'Total', 'ccy': '', **{b: round(sum(r[b] for r in rows), 2) for b in BUCKETS + ['total']}}
    return cols, rows, tot, csv(cols, rows + [tot]), ['USD for a 1 bp fall in rates at each maturity point (triangular key-rate bumps of the OIS curve, which every curve is built on).',
                                                      'The buckets add up to the parallel DV01 on the trade screens, within a few dollars of convexity.']


def risk_fx(store, d, p):
    rows = store.q("""select t.book, v.ccy, round(sum(v.value_ccy), 2) as position, max(v.usd_per_ccy) spot, round(sum(v.value_usd), 2) usd
                      from valuations_by_ccy v join trades t using (trade_id) where v.date = ? and v.ccy <> 'USD' group by all order by v.ccy, t.book""", [d])
    for r in rows:
        r['shock'] = round(r['usd'] * 0.01, 2)
    cols = [('ccy', 'Currency'), ('book', 'Book'), ('position', 'Net position, ccy', 'n'), ('spot', 'USD per unit', 'n6'), ('usd', 'Position, USD', 'n'),
            ('shock', 'P&L for a 1% rise in the currency', 'n')]
    tot = {'ccy': 'Total', 'book': '', 'position': None, 'spot': None, 'usd': round(sum(r['usd'] for r in rows), 2), 'shock': round(sum(r['shock'] for r in rows), 2)}
    return cols, rows, tot, csv(cols, rows + [tot]), ['Mark-to-market plus settled cash by currency; first-order sensitivity to the spot rate.']


def gl_balances(store, d, p):
    has_ob = bool(store.q("select 1 from information_schema.tables where table_name = 'gl_opening'"))
    ob = ("select account, account_name, ccy, balance_txn as op_txn, balance_usd as op_usd, 0.0 as mv_txn, 0.0 as mv_usd from gl_opening union all "
          if has_ob else "")
    rows = store.q(f"""with x as ({ob}select account, account_name, ccy, 0.0 as op_txn, 0.0 as op_usd, amount_txn as mv_txn, amount_usd as mv_usd
                                  from gl_journal where posting_date <= ? and posting_date > ?)
                       select account, any_value(account_name) account_name, ccy,
                              round(sum(op_txn), 2) opening_txn, round(sum(op_usd), 2) opening_usd,
                              round(sum(case when mv_usd > 0 then mv_usd else 0 end), 2) debits_usd,
                              round(sum(case when mv_usd < 0 then -mv_usd else 0 end), 2) credits_usd,
                              round(sum(mv_usd), 2) net_usd,
                              round(sum(op_txn) + sum(mv_txn), 2) closing_txn,
                              round(sum(op_usd) + sum(mv_usd), 2) closing_usd
                       from x group by account, ccy
                       having round(sum(abs(op_usd)) + sum(abs(mv_usd)), 2) <> 0
                       order by account, ccy""", [d, store.manifest['bases']['MTD']])
    cls_map = {'1': 'Asset', '2': 'Liability', '3': 'Equity', '4': 'P&L'}
    for r in rows:
        r['acct_class'] = cls_map.get(str(r['account'])[:1], 'Other')
        r['dr_cr'] = 'Dr' if r['closing_usd'] > 0 else ('Cr' if r['closing_usd'] < 0 else 'Flat')
    cols = [('account', 'Account'), ('account_name', 'Account name'), ('acct_class', 'Class'), ('ccy', 'Ccy'),
            ('opening_usd', 'Opening 30 Nov, USD', 'n'), ('debits_usd', 'MTD Debits, USD', 'n'),
            ('credits_usd', 'MTD Credits, USD', 'n'), ('net_usd', 'Net movement, USD', 'n'),
            ('closing_txn', 'Closing, ccy', 'n'), ('closing_usd', 'Closing, USD', 'n'), ('dr_cr', 'Dr/Cr')]
    tot = {'account': 'Total', 'account_name': '', 'acct_class': '', 'ccy': '', 'closing_txn': None, 'dr_cr': '',
           **{k: round(sum(r[k] for r in rows), 2) for k in ('opening_usd', 'debits_usd', 'credits_usd', 'net_usd', 'closing_usd')}}
    notes = ['USD and native currency. Summarised across all books by GL account and currency.',
             'Opening balances as of 30 Nov 2026 close plus December GL journal activity through the report date. Total opening, net movement and closing equal 0.00 when the general ledger balances.']
    return cols, rows, tot, csv(cols, rows + [tot]), notes


FN = {'gl_journal': gl_journal, 'subledger_gl_recon': subledger_gl_recon, 'pnl_flash': pnl_flash, 'pnl_attribution': pnl_attribution,
      'pnl_to_gl': pnl_to_gl, 'trial_balance': trial_balance, 'gl_balances': gl_balances, 'ccp_margin': ccp_margin, 'market_data': market_data, 'risk_dv01': risk_dv01, 'risk_fx': risk_fx}


def render(store, report_id):
    r = store.q('select * from reports where report_id = ?', [report_id])
    if not r:
        raise KeyError(report_id)
    rep = r[0]
    params = ast.literal_eval(rep['params']) if rep.get('params') else {}
    cols, rows, total, text, notes = FN[rep['report_type']](store, rep['date'], params)
    return dict(report=rep, columns=[{'key': c[0], 'label': c[1], 'num': (c[2] if len(c) > 2 else '')} for c in cols], rows=rows, total=total, csv=text, notes=notes)


def listing(store, a):
    w, p = [], []
    if a.get('type'):
        w.append('report_type = ?'); p.append(a['type'])
    if a.get('date'):
        w.append('date = ?'); p.append(a['date'])
    return store.q('select * from reports' + (' where ' + ' and '.join(w) if w else '') + ' order by date desc, report_id', p)
