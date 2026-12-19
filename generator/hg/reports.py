"""Finance and risk outputs for the Hargrove demo data (steps 2 and 3).

Tables
  gl_journal     the general ledger's copy of the daily journal batches: the trading sub-ledger's postings summarised by
                 day, book, account and currency, as the GL receives them (the GL side of the sub-ledger to GL reconciliation)
  risk_buckets   DV01 by trade, currency and maturity bucket at the observation close (key-rate bumps that add up to the
                 parallel DV01)
  reports        the index of daily outputs; the service renders each one from the tables when it is opened
"""
from datetime import timedelta

BUCKETS = [('3M', 0.25), ('1Y', 1.0), ('2Y', 2.0), ('5Y', 5.0), ('10Y', 10.0), ('30Y', 30.0)]


def tri(i):
    """Triangular weight of bucket i at maturity t (years); the weights add up to one at every t."""
    xs = [b[1] for b in BUCKETS]

    def w(t):
        if i == 0 and t <= xs[0]:
            return 1.0
        if i == len(xs) - 1 and t >= xs[-1]:
            return 1.0
        lo = xs[i - 1] if i > 0 else None
        hi = xs[i + 1] if i < len(xs) - 1 else None
        if lo is not None and lo <= t <= xs[i]:
            return (t - lo) / (xs[i] - lo)
        if hi is not None and xs[i] <= t <= hi:
            return (hi - t) / (hi - xs[i])
        return 0.0
    return w


def gl_journal(ledger, books, entities):
    bk = {b['book_id']: b for b in books}
    g = ledger.groupby(['date', 'book', 'account', 'account_name', 'ccy'], as_index=False)[['amount_txn', 'amount_usd']].sum()
    g = g[(g.amount_txn.round(2) != 0) | (g.amount_usd.round(2) != 0)].sort_values(['date', 'book', 'account', 'ccy']).reset_index(drop=True)
    rows = []
    for n, r in enumerate(g.itertuples(index=False), 1):
        b = bk[r.book]
        rows.append(dict(gl_line_id=f'G{n:07d}', batch_id=f'GLB{r.date:%y%m%d}', posting_date=r.date, entity_id=b['entity_id'], book=r.book,
                         cost_center=b['cost_center'], account=r.account, account_name=r.account_name, ccy=r.ccy,
                         amount_txn=round(r.amount_txn, 2), amount_usd=round(r.amount_usd, 2), source='Trading sub-ledger'))
    # the residual cent of rounding each summarised line goes to the largest line of the batch and book, so the batch balances
    import pandas as pd
    df = pd.DataFrame(rows)
    for (bid, book), grp in df.groupby(['batch_id', 'book']):
        resid = round(grp.amount_usd.sum(), 2)
        if resid:
            i = grp.amount_usd.abs().idxmax()
            df.at[i, 'amount_usd'] = round(df.at[i, 'amount_usd'] - resid, 2)
    return df


HOUSE = [   # illustrative balance sheet of the bank outside the trading books, USD, at the 30 Nov close (fictional round amounts)
    ('1100', 'Loans and advances to customers', 4_850_000_000), ('1250', 'Investment securities at amortized cost', 1_620_000_000),
    ('1600', 'Premises, equipment and other assets', 185_000_000), ('2200', 'Long-term debt issued', -1_150_000_000),
    ('2900', 'Accruals and other liabilities', -240_000_000), ('3000', 'Share capital and surplus', -1_400_000_000),
    ('3100', 'Retained earnings, house', -910_000_000)]


def gl_opening(T, E, p, books, accounts, bases):
    """Opening trial balance at the 30 Nov close, the start of the December GL.
    Trading books, from the sub-ledger: positions at fair value (1200 to 1500), the trades' settled cash (1010-CCY), the swept
    balances with Treasury (1095-CCY), against retained earnings for value earned before 2026 (3150) and the 2026 P&L to date
    (4100 or 4200, FX translation 4150, from the attribution of the 31 Dec 2025 to 30 Nov 2026 period).
    House book TREASURY-NY, illustrative: the nostro cash outside the trades (house balances of ref_accounts), customer deposits
    in each currency, and the fixed balances in HOUSE; customer deposits in USD close the balance sheet."""
    from .engine import BS_ACCOUNT, PL_ACCOUNT, DEFAULT_PL, FXT
    mtd, ytd = bases['MTD'], bases['YTD']
    m = p.mkt(mtd)
    bk = {b['book_id']: b for b in books}
    bal = {}

    def add(book, acct, name, ccy, txn, usd, src):
        k = (book, acct, name, ccy, src)
        a = bal.setdefault(k, [0.0, 0.0])
        a[0] += txn
        a[1] += usd

    for t in T:
        if t['trade_date'] > mtd:
            continue
        b, src = t['book'], 'Trading sub-ledger'
        mtm, cash = E.state(t, mtd)
        sw = E.sweep(t, mtd)
        bs = BS_ACCOUNT[t['product']]
        for c, v in mtm.items():
            add(b, bs[0], bs[1], c, v, v * m.usd_per(c), src)
        for c, v in cash.items():
            add(b, '1010-' + c, 'Nostro ' + c, c, v, v * m.usd_per(c), src)
        for c, v in sw.items():
            add(b, '1095-' + c, 'FX sweep with Treasury ' + c, c, v, v * m.usd_per(c), src)
        if t['trade_date'] <= ytd:
            re = E.usd(E.value(t, ytd), ytd)
            add(b, '3150', 'Retained earnings, trading', 'USD', -re, -re, src)
        a = E.attribution(t, ytd if t['trade_date'] <= ytd else None, mtd)
        pl = PL_ACCOUNT.get(t['product'], DEFAULT_PL)
        add(b, pl[0], pl[1], 'USD', -(a['total'] - a['fx']), -(a['total'] - a['fx']), src)
        if abs(a['fx']) >= 0.005:
            add(b, FXT[0], FXT[1], 'USD', -a['fx'], -a['fx'], src)
    house, src = 'TREASURY-NY', 'Illustrative opening balance'
    for c, acc in accounts.items():
        v = acc['base']
        add(house, '1010-' + c, 'Nostro ' + c, c, v, v * m.usd_per(c), src)
        if c != 'USD':
            add(house, '2000-' + c, 'Customer deposits ' + c, c, -v, -v * m.usd_per(c), src)
    for acct, name, usd in HOUSE:
        add(house, acct, name, 'USD', usd, usd, src)
    plug = -round(sum(u for (bk_, *_), (x, u) in bal.items() if bk_ == house), 2)
    add(house, '2000-USD', 'Customer deposits USD', 'USD', plug, plug, src)
    rows = []
    for n, ((book, acct, name, ccy, src), (x, u)) in enumerate(sorted(bal.items()), 1):
        if abs(x) < 0.005 and abs(u) < 0.005:
            continue
        b = bk.get(book, {'entity_id': 'HGB-NY', 'cost_center': 'CC1000'})
        rows.append(dict(ob_line_id=f'OB{n:05d}', as_of=mtd, entity_id=b['entity_id'], book=book, cost_center=b['cost_center'], account=acct,
                         account_name=name, ccy=ccy, balance_txn=round(x, 2), balance_usd=round(u, 2), source=src))
    import pandas as pd
    df = pd.DataFrame(rows)
    for book, grp in df.groupby('book'):          # cent rounding: the largest line of each book takes the residual
        resid = round(grp.balance_usd.sum(), 2)
        if resid:
            i = grp.balance_usd.abs().idxmax()
            df.at[i, 'balance_usd'] = round(df.at[i, 'balance_usd'] - resid, 2)
            if df.at[i, 'ccy'] == 'USD':
                df.at[i, 'balance_txn'] = df.at[i, 'balance_usd']
    return df


def risk_buckets(T, p, Market, OBS, dv01_parallel):
    rows = []
    for t in T:
        if t['trade_date'] > OBS:
            continue
        ccys = sorted({f.ccy for f in t['flows']} | ({t['ccy']} if t['product'] == 'Future' else set()))
        for c in ccys:
            for i, (lab, _) in enumerate(BUCKETS):
                w = tri(i)
                vals = []
                for bump in (None, w):
                    m = Market(p.h, OBS)
                    if bump:
                        m.ois[c].bump = (lambda f: (lambda tt: -0.0001 * f(tt)))(w)
                    if t['product'] == 'Future':
                        vals.append(p.future_price(t['future'], m, exact=True) * t['future'].point_value * t['contracts'] * m.usd_per(t['ccy']))
                    else:
                        vals.append(sum(v * m.usd_per(cc) for cc, v in p.pv(t['flows'], m).items()))
                rows.append(dict(trade_id=t['trade_id'], book=t['book'], date=OBS, ccy=c, bucket=lab, dv01_usd=round(vals[1] - vals[0], 2)))
    return rows


def report_index(daily, obs, ccps):
    rows, n = [], 0

    def add(rtype, d, title, system, fmt, **params):
        nonlocal n
        n += 1
        rows.append(dict(report_id=f'R{n:05d}', report_type=rtype, date=d, title=title, system=system, format=fmt, params=str(params) if params else None))
    for d in daily:
        add('gl_journal', d, f'GL journal batch GLB{d:%y%m%d}', 'General ledger', 'CSV, batch header and control totals')
        add('subledger_gl_recon', d, f'Sub-ledger to GL reconciliation, {d:%m/%d/%y}', 'General ledger', 'Table')
        add('pnl_flash', d, f'Daily P&L flash, {d:%m/%d/%y}', 'Product control', 'Table, by desk and book')
        add('pnl_attribution', d, f'P&L attribution, {d:%m/%d/%y}', 'Product control', 'Table, by book')
        add('pnl_to_gl', d, f'P&L to GL attestation, {d:%m/%d/%y}', 'Product control', 'Table, flash against GL P&L accounts by book')
        add('trial_balance', d, f'Trial balance at {d:%m/%d/%y}, opening 11/30/26 and December activity', 'General ledger', 'Table, by account and book')
        add('gl_balances', d, f'GL balances at {d:%m/%d/%y}, by account and currency', 'General ledger', 'Table, by account and currency')
        for ccp in ccps:
            add('ccp_margin', d, f'{ccp} margin statement, {d:%m/%d/%y}', 'Collateral', 'CSV', ccp=ccp)
        add('market_data', d, f'Market data snapshot, {d:%m/%d/%y} close', 'Market data', 'Table: curves, FX, fixings, prices')
    add('risk_dv01', obs, f'Risk report: DV01 by book and maturity, {obs:%m/%d/%y}', 'Market risk', 'Table')
    add('risk_fx', obs, f'Risk report: FX exposure by currency, {obs:%m/%d/%y}', 'Market risk', 'Table')
    return rows
