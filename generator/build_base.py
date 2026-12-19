"""Build the base dataset as Parquet files: the read-only data the service loads.
Usage: python3 build_base.py OUT_DIR [--trades=100]   (for example ../data/base; 31 hand-built trades plus generated ones; default 100)

Tables
  trades            one row per trade, common to every product, with terms_json for the full terms
  legs              one row per leg (swaps, cross-currency swaps, FX legs, repo cash legs)
  security_trades   bonds and futures: quantity, price, accrued, settlement amounts
  flows             every cash flow, amounts as known at the observation close
  products          product registry: Atlas template (dated snapshot), coverage, detail tables, screen template
  blotter_values    MTM and P&L by trade and business day, 1 to 15 Dec 2026
  risk              DV01 by trade at the observation close
  + reference, market data, valuations, P&L, flash, ledger and downstream records from run_sample.py
"""
import sys, os, json, runpy, tempfile, glob
from datetime import date
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ARGS = [a for a in sys.argv[1:] if not a.startswith('--')]
for a in sys.argv[1:]:
    if a.startswith('--trades='):            # total number of trades: the 31 hand-built ones plus generated ones
        os.environ['HG_TRADES'] = a.split('=', 1)[1]
OUT = os.path.abspath(ARGS[0] if ARGS else os.path.join(HERE, '..', 'data', 'base'))
SNAP_DATE = '2026-12-12'
SNAP = os.path.join(HERE, 'atlas_templates', SNAP_DATE)
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)

tmp = tempfile.mkdtemp()
sys.argv = ['run_sample.py', tmp]
G = runpy.run_path(os.path.join(HERE, 'run_sample.py'), run_name='__main__')
T, E, p, h, tables = G['T'], G['E'], G['p'], G['h'], G['tables']
from hg.engine import OBS, DAILY, BASES
from hg.market import Market
from hg.refdata import SECURITIES, FUTURES, COUNTERPARTIES, BOOKS
from hg.screens import p32, FAMILY

CP = {c['cpty_id']: c for c in COUNTERPARTIES}
BK = {b['book_id']: b for b in BOOKS}

# ---------------- product registry, tied to the dated Atlas snapshot
snap = {}
for f in glob.glob(os.path.join(SNAP, '*.json')):
    d = json.load(open(f))
    snap[os.path.basename(f)[:-5]] = (d.get('trade_file') or {}).get('coverage') or 'not stated'
REG = [
    ('fx-spot', 'FX Spot', 'FX', 'BNK_us_fx-spot', 'legs'),
    ('fx-forward', 'FX Forward', 'FX', 'BNK_us_fx-forward', 'legs'),
    ('fx-swap', 'FX Swap', 'FX', 'BNK_us_fx-swap', 'legs'),
    ('rates-irs', 'Interest Rate Swap', 'Rates', 'BNK_us_rates-irs', 'legs'),
    ('rates-xccy', 'Cross-Currency Swap', 'Rates', 'BNK_us_rates-xccy', 'legs'),
    ('fi-ust', 'US Treasury', 'Bonds', 'BNK_us_fi-ust', 'security_trades'),
    ('fi-govt-eu', 'EUR Government Bond', 'Bonds', 'BNK_eu_fi-ust', 'security_trades'),
    ('fi-corp-us', 'USD Corporate Bond', 'Bonds', 'BNK_us_fi-corp-bonds', 'security_trades'),
    ('fi-corp-eu', 'EUR Corporate Bond', 'Bonds', None, 'security_trades'),
    ('fut-bond-us', 'Treasury Future', 'Futures', 'BNK_us_rates-ust-futures', 'security_trades'),
    ('fut-bond-eu', 'Euro Government Bond Future', 'Futures', None, 'security_trades'),
    ('fut-stir-us', 'SOFR Future', 'Futures', 'BNK_us_rates-sofr-futures', 'security_trades'),
    ('fut-stir-eu', 'Euribor Future', 'Futures', None, 'security_trades'),
    ('mm-repo', 'Repo', 'Repo', 'BNK_us_mm-repo', 'legs'),
]
RICH = {'fi-ust', 'fi-govt-eu', 'fi-corp-us'}   # products with a detailed screen template so far
products = []
for pid, label, fam, tpl, det in REG:
    cov = snap.get(tpl, 'no snapshot') if tpl else 'no snapshot'
    products.append(dict(product_id=pid, label=label, family=fam, atlas_template=(tpl + '.json') if tpl else None,
                         atlas_snapshot_date=SNAP_DATE if tpl else None, atlas_coverage=cov, detail_tables=f'trades, flows, {det}',
                         screen_template='bond' if (pid in RICH and cov == 'full') else 'generic'))


# row builders shared with the live trade feed (app/hgapp/ops_feed.py)
from hg.rows import product_id, price_display, instrument, legs_of, sec_trade, dv01, trade_rows


# ---------------- tables
pmap = {t['trade_id']: product_id(t) for t in T}
trades, legs, secs, risk = [], [], [], []
for t in T:
    tr, lg, st = trade_rows(t, p, E, T, products, pmap[t['trade_id']])
    legs += lg
    if st:
        secs.append(st)
    trades.append(tr)
    risk.append(dict(trade_id=t['trade_id'], date=OBS, dv01_usd=dv01(t, OBS, p)))

bv = tables['pnl_period'].merge(tables['valuations'][['trade_id', 'date', 'mtm_usd', 'cash_usd', 'value_usd']], on=['trade_id', 'date'], how='left')
tmap = {t['trade_id']: t for t in T}
bv['status'] = [('Live' if ((tmap[r.trade_id]['product'] == 'Future' and date.fromisoformat(str(r.date)) <= tmap[r.trade_id]['maturity'])
                            or any(f.pay > date.fromisoformat(str(r.date)) for f in tmap[r.trade_id]['flows'])) else 'Matured')
                for r in bv.itertuples(index=False)]


def write(name, df):
    if not isinstance(df, pd.DataFrame):
        df = pd.DataFrame(df)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].replace('', None)
            sample = df[c].dropna().head(50).tolist()
            if sample and all(isinstance(x, date) for x in sample):
                df[c] = pd.to_datetime(df[c]).dt.date
            elif sample and all(isinstance(x, str) and len(x) == 10 and x[4] == '-' and x[7] == '-' for x in sample):
                df[c] = pd.to_datetime(df[c], errors='coerce').dt.date
            elif sample and any(isinstance(x, (int, float)) for x in sample):
                df[c] = pd.to_numeric(df[c].replace('', None), errors='coerce')
    df.to_parquet(os.path.join(OUT, name + '.parquet'), index=False)
    return len(df)


counts = {}
# Append historical closed trades (Expired / Exercised / Terminated) that settled <= 30 Nov 2026:
# they contribute only to past cash (trades, blotter_values with 0 MTM/P&L, and settled flows).
from hg.bulk import generate_historical_closed
# Off by default (HG_HIST_TRADES=0): the base opens with the live book only. Set HG_HIST_TRADES=9000 for the large history.
n_hist = int(os.environ.get('HG_HIST_TRADES', '0'))
fl = tables['trade_flows'].rename(columns={'state': 'state_at_obs'})
fl.insert(0, 'flow_id', [f'{tid}-F{i:03d}' for tid, i in zip(fl.trade_id, fl.groupby('trade_id').cumcount() + 1)])
fl_live = fl
if n_hist > 0:
    h_trades, h_flows, h_bv = generate_historical_closed(n_hist, [t['trade_id'] for t in trades], BOOKS, COUNTERPARTIES, DAILY)
    trades_all = trades + h_trades
    bv_all = pd.concat([bv, pd.DataFrame(h_bv)], ignore_index=True)
    fl_all = pd.concat([fl, pd.DataFrame(h_flows)], ignore_index=True)
else:
    trades_all, bv_all, fl_all = trades, bv, fl

counts['trades'] = write('trades', trades_all)
counts['legs'] = write('legs', legs)
counts['security_trades'] = write('security_trades', secs)
counts['products'] = write('products', products)
counts['risk'] = write('risk', risk)
counts['blotter_values'] = write('blotter_values', bv_all)
counts['flows'] = write('flows', fl_all)

# ---------------- messages (confirmations, payments, booking notices, statements)
from hg.messages import Builder, ssi_rows, ACCOUNTS
vbc = tables['valuations_by_ccy']
cash_mtd = vbc[vbc.date == BASES['MTD']].groupby('ccy')['cash_balance_ccy'].sum().to_dict()
cash_obs = vbc[vbc.date == OBS].groupby('ccy')['cash_balance_ccy'].sum().to_dict()
MB = Builder(T, CP, trades, legs, fl, tables['payments'], tables['confirmations'], E, DAILY, BASES['MTD'])
MB.secs = {r['trade_id']: r for r in secs}
MB.rep, MB.margin = tables['trade_reports'], tables['margin']
msgs, entries, payments_x = MB.build()
accts = MB.accounts(cash_mtd)
counts['ref_ssi'] = write('ref_ssi', ssi_rows(COUNTERPARTIES))
counts['ref_accounts'] = write('ref_accounts', accts)
counts['messages'] = write('messages', msgs)
counts['statement_entries'] = write('statement_entries', entries)
tables['payments'] = payments_x

# checks: statements against the ledger's nostro accounts, and closing balances against the trades' cash
se = pd.DataFrame(entries)
se['signed'] = se.amount.where(se.cdt_dbt == 'CRDT', -se.amount)
st = se.groupby(['value_date', 'ccy'])['signed'].sum()
lg = tables['ledger_postings']
lg = lg[lg.account.str.startswith('1010-')].assign(ccy=lambda x: x.account.str[5:]).groupby(['date', 'ccy'])['amount_txn'].sum()
both = pd.concat([st.rename('stmt'), lg.rename('ledger')], axis=1).fillna(0.0)
d1 = float((both.stmt - both.ledger).abs().max())
close = {a['ccy']: a['opening_balance'] + float(se[se.ccy == a['ccy']].signed.sum()) for a in accts}
d2 = max(abs(close[c] - (ACCOUNTS[c]['base'] + cash_obs.get(c, 0.0))) for c in close)
extra = [dict(check='Nostro statements equal the ledger nostro postings by day and currency', rows=len(both), max_abs_diff=round(d1, 6),
              result='Pass' if d1 < 0.005 else 'Fail'),
         dict(check='Statement closing balance on 15 Dec equals house balance plus the trades cash, within cent rounding of each movement',
              rows=len(close), max_abs_diff=round(d2, 6), result='Pass' if d2 < 0.005 * max(1, len(se)) ** 0.5 + 0.01 else 'Fail')]

# ---------------- finance and risk outputs
from hg.reports import gl_journal, risk_buckets, report_index
from hg.refdata import ENTITIES
glj = gl_journal(tables['ledger_postings'], BOOKS, ENTITIES)
counts['gl_journal'] = write('gl_journal', glj)
from hg.reports import gl_opening
glo = gl_opening(T, E, p, BOOKS, ACCOUNTS, BASES)
counts['gl_opening'] = write('gl_opening', glo)
d6 = float(glo.groupby('book').balance_usd.sum().round(2).abs().max())
nos = glo[glo.account.str.startswith('1010-')].groupby('ccy').balance_txn.sum()
d7 = max(abs(nos.get(a['ccy'], 0.0) - a['opening_balance']) for a in accts)
rb = pd.DataFrame(risk_buckets(T, p, Market, OBS, None))
counts['risk_buckets'] = write('risk_buckets', rb)
ccps = sorted({t['cleared_at'] for t in T if t.get('cleared_at')})
counts['reports'] = write('reports', report_index(DAILY, OBS, ccps))
sl = tables['ledger_postings'].groupby(['date', 'book', 'account', 'ccy'])[['amount_txn']].sum().round(2)
gj = glj.groupby(['posting_date', 'book', 'account', 'ccy'])[['amount_txn']].sum().round(2)
gj.index.names = sl.index.names
d3 = float((sl.amount_txn - gj.reindex(sl.index).fillna(0).amount_txn).abs().max())
d4 = float(glj.groupby(['batch_id', 'book']).amount_usd.sum().round(2).abs().max())
par = {r['trade_id']: r['dv01_usd'] for r in risk}
sb = rb.groupby('trade_id').dv01_usd.sum()
d5 = max(abs(sb.get(k, 0.0) - (v or 0.0)) - max(5.0, 0.0005 * abs(v or 0.0)) for k, v in par.items())   # excess over the tolerance
extra += [dict(check='GL journal equals the sub-ledger postings by day, book, account and currency', rows=len(sl), max_abs_diff=round(d3, 6),
               result='Pass' if d3 < 0.005 else 'Fail'),
          dict(check='Every GL journal batch balances in USD by book', rows=int(glj.groupby(['batch_id', 'book']).ngroups), max_abs_diff=round(d4, 6),
               result='Pass' if d4 < 0.005 else 'Fail'),
          dict(check='Key-rate DV01 buckets add up to the parallel DV01 within convexity (USD 5 or 0.05%); value shown: largest excess, <= 0 passes',
               rows=len(par), max_abs_diff=round(d5, 2), result='Pass' if d5 <= 0 else 'Fail'),
          dict(check='Opening trial balance at 30 Nov balances in USD by book', rows=int(glo.book.nunique()), max_abs_diff=round(d6, 6),
               result='Pass' if d6 < 0.005 else 'Fail'),
          dict(check='Opening nostro balances in the GL equal the statement opening balances by currency', rows=len(accts),
               max_abs_diff=round(d7, 6), result='Pass' if d7 < 0.01 * len(T) else 'Fail')]
tables['checks'] = pd.concat([tables['checks'], pd.DataFrame(extra)], ignore_index=True)
for name in ['ref_entities', 'ref_books', 'ref_counterparties', 'ref_securities', 'ref_futures', 'ref_dates', 'md_curves', 'md_par_swaps',
             'md_fx', 'md_fixings', 'md_futures_repo', 'md_bond_prices', 'valuations', 'valuations_by_ccy', 'pnl_daily', 'pnl_period',
             'flash', 'ledger_postings', 'confirmations', 'payments', 'margin', 'trade_reports', 'checks']:
    df = tables[name].copy()
    if name == 'ledger_postings':
        df.insert(0, 'line_id', [f'L{i:07d}' for i in range(1, len(df) + 1)])
    for c in ('sent_at', 'matched_at', 'submitted_at'):
        if c in df.columns:
            df[c] = pd.to_datetime(df[c])
    counts[name] = write(name, df)
json.dump(dict(built='by build_base.py', trades=len(T), bulk_seed=20261215, observation=str(OBS), daily=[str(d) for d in DAILY], bases={k: str(v) for k, v in BASES.items()},
               atlas_snapshot=SNAP_DATE, tables=counts), open(os.path.join(OUT, '_manifest.json'), 'w'), indent=1)
print(json.dumps(counts))
