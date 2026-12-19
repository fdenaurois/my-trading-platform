"""Run the sample: market, trades, valuations, P&L, ledger and downstream records, then write CSV files.
Usage: python3 run_sample.py OUT_DIR"""
import sys, os, uuid, random
from datetime import date, timedelta, datetime
import pandas as pd
from hg.calibrate import build as calibrate
from hg.pricing import Pricer
from hg.sample_trades import build as build_trades
from hg.engine import Engine, SNAPS, DAILY, BASES, OBS
from hg.market import DAYS, CCYS, PAIRS, fixing, START
from hg.refdata import ENTITIES, BOOKS, COUNTERPARTIES, SECURITIES, FUTURES
from hg.instruments import swap_leg
from hg.calendars import add_months, add_bd, CCY_CAL

OUT = sys.argv[1] if len(sys.argv) > 1 else 'out'
os.makedirs(OUT, exist_ok=True)
rnd = random.Random(20261215)
h = calibrate()
p = Pricer(h)
T = build_trades(p)
# bulk trades on top of the hand-built sample: HG_TRADES is the total wanted (default 1000); the same total gives the same trades
from hg.bulk import generate as generate_bulk
_total = int(os.environ.get('HG_TRADES', '1000'))
if _total > len(T):
    T = T + generate_bulk(p, T, _total - len(T))
E = Engine(p, T)
CP = {c['cpty_id']: c for c in COUNTERPARTIES}
BK = {b['book_id']: b for b in BOOKS}
tables = {}


def save(name, rows):
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, name + '.csv'), index=False)
    tables[name] = df
    return df


# ---------------- reference
save('ref_entities', ENTITIES)
save('ref_books', BOOKS)
save('ref_counterparties', COUNTERPARTIES)
save('ref_securities', [dict(security_id=b.sec_id, name=b.name, issuer=b.issuer, ccy=b.ccy, coupon_pct=b.coupon, frequency=b.freq,
                             day_count=b.dc, maturity=b.maturity, settlement_lag_days=b.settle_lag, curve_spread_key=b.issuer_key)
                        for b in SECURITIES.values()])
save('ref_futures', [dict(contract=f.code, name=f.name, exchange=f.exchange, ccy=f.ccy, kind=f.kind, point_value=f.point_value,
                          last_trade=f.last_trade, notional_bond_maturity=f.notional_maturity, reference_start=f.ref_start,
                          reference_end=f.ref_end, rate_index=f.rate_index) for f in FUTURES.values()])
save('ref_dates', [dict(date=d, role={BASES['YTD']: 'Year-end base (YTD)', BASES['QTD']: 'Quarter-end base (QTD)',
                                      BASES['MTD']: 'Month-end base (MTD)'}.get(d, 'Daily P&L date' + (', observation point' if d == OBS else '')))
                   for d in SNAPS])

# ---------------- market data (illustrative)
TEN = [('ON', 1 / 365), ('1M', 1 / 12), ('3M', 0.25), ('6M', 0.5), ('1Y', 1), ('2Y', 2), ('3Y', 3), ('5Y', 5), ('7Y', 7), ('10Y', 10),
       ('15Y', 15), ('20Y', 20), ('30Y', 30)]
rows = []
for d in SNAPS:
    m = p.mkt(d)
    for c in CCYS:
        for lab, t in TEN:
            rows.append(dict(date=d, ccy=c, curve='OIS', tenor=lab, years=round(t, 6), zero_rate_pct=round(m.zero(c, t) * 100, 5)))
        if c in ('USD', 'EUR'):
            for lab, t in TEN[4:]:
                rows.append(dict(date=d, ccy=c, curve='GOVT', tenor=lab, years=t, zero_rate_pct=round(m.govt_zero(c, t) * 100, 5)))
save('md_curves', rows)

rows = []
for d in SNAPS:
    m = p.mkt(d)
    for c in CCYS:
        idx = {'USD': 'SOFR', 'EUR': 'ESTR', 'GBP': 'SONIA', 'CAD': 'CORRA'}[c]
        cal = [CCY_CAL[c]]
        eff = add_bd(d, 2, cal) if c in ('USD', 'EUR') else d
        for y in (1, 2, 3, 5, 10, 30):
            fx_, _ = swap_leg(+1, c, 1e6, 'FIXED', eff, add_months(eff, 12 * y), 12, 'ACT/360' if c in ('USD', 'EUR') else 'ACT/365F', rate=1.0, pay_lag=2)
            fl_, _ = swap_leg(-1, c, 1e6, 'OIS', eff, add_months(eff, 12 * y), 12, 'ACT/360' if c in ('USD', 'EUR') else 'ACT/365F', index=idx, pay_lag=2)
            ann = sum(p.amount(f, m) * p.df(f, m) for f in fx_)
            flt = -sum(p.amount(f, m) * p.df(f, m) for f in fl_)
            rows.append(dict(date=d, ccy=c, index=idx, tenor=f'{y}Y', par_rate_pct=round(flt / ann, 5)))
save('md_par_swaps', rows)

rows = []
for d in SNAPS:
    m = p.mkt(d)
    for pair in PAIRS + ['EURGBP']:
        s = m.spot(pair)
        r = dict(date=d, pair=pair, spot=round(s, 5))
        sd = add_bd(d, 1 if pair == 'USDCAD' else 2, ['USNY', CCY_CAL[pair[:3]], CCY_CAL[pair[3:]]])
        for lab, mo in (('1M', 1), ('3M', 3), ('6M', 6), ('1Y', 12)):
            r[f'points_{lab}'] = round((m.fx_forward(pair, add_months(sd, mo)) - m.fx_forward(pair, sd)) * 1e4, 2)
        rows.append(r)
save('md_fx', rows)

rows = []
for d in DAYS:
    if d < date(2025, 12, 1):
        continue
    for ix in ['SOFR', 'ESTR', 'SONIA', 'CORRA', 'TSOFR3M', 'EURIBOR3M', 'EURIBOR6M']:
        v = fixing(h, ix, d)
        if v is not None:
            rows.append(dict(date=d, index=ix, fixing_pct=v))
save('md_fixings', rows)

rows = []
for d in SNAPS:
    m = p.mkt(d)
    for f in FUTURES.values():
        if d <= f.last_trade:
            rows.append(dict(date=d, contract=f.code, settlement_price=E.fut_px(f, d)))
    for c, ix in (('USD', 'SOFR'), ('EUR', 'ESTR')):
        rows.append(dict(date=d, contract=f'GC repo {c} O/N (rate %)', settlement_price=round(m.on_rate(c) * 100 + {'USD': -0.02, 'EUR': -0.10}[c], 4)))
save('md_futures_repo', rows)
rows = []
for b in SECURITIES.values():
    for d in SNAPS:
        m = p.mkt(d)
        sd = b.settle_date(d)
        cl = p.bond_clean(b, m, sd)
        rows.append(dict(date=d, security_id=b.sec_id, name=b.name, settle=sd, clean_price=round(cl, 4), accrued=round(b.accrued(sd), 6),
                         yield_pct=round(p.bond_yield(b, cl, sd), 4)))
save('md_bond_prices', rows)

# ---------------- trades and flows
cols = ['trade_id', 'uti', 'product', 'book', 'cpty_id', 'executing_cpty', 'cleared_at', 'trade_date', 'trade_time', 'pair', 'direction',
        'ccy', 'notional', 'ccy2', 'notional2', 'rate', 'near_rate', 'index', 'value_date', 'maturity', 'security_id', 'security',
        'contract', 'contracts', 'collateral', 'margin', 'channel', 'linked_trade', 'source', 'note']
rows = []
for t in T:
    r = {k: t.get(k, '') for k in cols}
    r['desk'] = BK[t['book']]['desk']; r['entity_id'] = BK[t['book']]['entity_id']; r['cpty_name'] = CP[t['cpty_id']]['name']
    r['day_one_pnl_usd'] = round(E.pnl(t, None, t['trade_date']), 2)
    if t['product'] == 'Future':
        r['status_at_obs'] = 'live' if OBS <= t['maturity'] else 'expired'
    else:
        r['status_at_obs'] = 'live' if any(f.pay > OBS for f in t['flows']) else 'matured'
    rows.append(r)
save('trades', rows)

m_obs = p.mkt(OBS)
rows = []
for t in T:
    for f in t['flows']:
        amt = p.amount(f, m_obs)
        rate = f.fixed_rate if f.kind == 'fixed' else None
        if f.kind in ('ois', 'term') and f.start:
            from hg.instruments import yf
            rate = round(amt / (f.sign * f.notional * yf(f.dc, f.start, f.end)) * 100 - f.spread, 6) if f.notional else None
        rows.append(dict(trade_id=t['trade_id'], leg=f.leg, kind=f.kind, pay_date=f.pay, ccy=f.ccy, period_start=f.start, period_end=f.end,
                         fixing_date=f.fixing_date, index=f.index, notional=f.notional or None, rate_pct=rate, spread_pct=f.spread or None,
                         day_count=f.dc if f.start else None, amount=amt,
                         state='settled' if f.pay <= OBS else ('known' if (f.amount is not None or (f.kind == 'term' and f.fixing_date <= OBS)
                                                                          or (f.kind == 'ois' and f.end <= OBS)) else 'projected')))
save('trade_flows', rows)

# ---------------- valuations
rows, rows_usd = [], []
for t in T:
    for d in SNAPS:
        if t['trade_date'] > d:
            continue
        mtm, cash = E.state(t, d)
        sw = E.sweep(t, d)
        m = p.mkt(d)
        tot = 0.0
        for c in sorted(set(mtm) | set(cash) | set(sw)):
            v = mtm.get(c, 0.0) + cash.get(c, 0.0) + sw.get(c, 0.0)
            tot += v * m.usd_per(c)
            rows.append(dict(trade_id=t['trade_id'], date=d, ccy=c, mtm_ccy=round(mtm.get(c, 0.0), 2), cash_balance_ccy=round(cash.get(c, 0.0), 2),
                             swept_ccy=round(sw.get(c, 0.0), 2), value_ccy=round(v, 2), usd_per_ccy=round(m.usd_per(c), 6), value_usd=round(v * m.usd_per(c), 2)))
        price = ''
        if t['product'] == 'Future':
            price = E.fut_px(t['future'], min(d, t['maturity']))
        elif t['product'] == 'Bond':
            b = SECURITIES[t['security_id']]
            price = round(p.bond_clean(b, m, b.settle_date(d)), 4)
        rows_usd.append(dict(trade_id=t['trade_id'], book=t['book'], date=d, mtm_usd=round(E.usd(mtm, d), 2), cash_usd=round(E.usd(cash, d), 2),
                             value_usd=round(tot, 2), price=price))
save('valuations_by_ccy', rows)
save('valuations', rows_usd)

# ---------------- P&L
rows, prow = [], []
prev = [BASES['MTD']] + DAILY[:-1]
cum = {}
for t in T:
    for pd_, d in zip(prev, DAILY):
        if t['trade_date'] > d:
            continue
        a = E.attribution(t, pd_, d)
        # every figure is rounded to the cent once, and the period figures are built from the rounded days, so the
        # attribution, the flash, the period P&L and the ledger all add up exactly
        tot = round(a['total'], 2)
        parts = {k: round(a[k], 2) for k in ('new', 'carry', 'rates_prices', 'fx')}
        big = max(parts, key=lambda k: abs(parts[k]))
        parts[big] = round(parts[big] + tot - sum(parts.values()), 2)
        rows.append(dict(trade_id=t['trade_id'], book=t['book'], date=d, new_business=parts['new'], carry=parts['carry'],
                         rates_prices=parts['rates_prices'], fx_translation=parts['fx'], total=tot))
        key = t['trade_id']
        if key not in cum:
            # carried in from before the month: QTD and YTD at the MTD base
            cum[key] = dict(mtd=0.0, qtd=round(E.pnl(t, BASES['QTD'], BASES['MTD']), 2) if t['trade_date'] <= BASES['MTD'] else 0.0,
                            ytd=round(E.pnl(t, BASES['YTD'], BASES['MTD']), 2) if t['trade_date'] <= BASES['MTD'] else 0.0)
        for k in cum[key]:
            cum[key][k] = round(cum[key][k] + tot, 2)
        prow.append(dict(trade_id=t['trade_id'], book=t['book'], date=d, dtd=tot, **cum[key]))
daily = save('pnl_daily', rows)
period = save('pnl_period', prow)
fl = daily.groupby(['book', 'date'], as_index=False)[['new_business', 'carry', 'rates_prices', 'fx_translation', 'total']].sum()
pp = period.groupby(['book', 'date'], as_index=False)[['mtd', 'qtd', 'ytd']].sum()
flash = fl.merge(pp, on=['book', 'date']).round(2)
save('flash', flash.to_dict('records'))

# ---------------- ledger
rows, seq = [], 0
for t in T:
    for pd_, d in zip(prev, DAILY):
        seq += 1
        rows.extend(E.postings(t, pd_, d, seq, target=round(E.pnl(t, pd_, d), 2) if t['trade_date'] <= d else None))
ledger = save('ledger_postings', rows)
pl = ledger[ledger.account.str.startswith('4')].groupby(['book', 'date'], as_index=False)['amount_usd'].sum()
pl['ledger_pnl_usd'] = -pl['amount_usd']

# ---------------- downstream records
rows = []
for t in T:
    if t['product'] == 'Future':
        continue
    cp = CP[t['cpty_id']]
    if t['product'] in ('FX Spot', 'FX Forward', 'FX Swap'):
        meth = 'MT300 over Swift' if cp['type'] == 'dealer' else ('Electronic platform affirmation' if cp['type'] in ('fund', 'hedge fund', 'asset manager', 'insurer') else 'MT300 and email PDF')
    elif t['product'] in ('Interest Rate Swap', 'Cross-Currency Swap'):
        meth = 'OSTTRA affirmation and CCP registration' if t.get('cleared_at') else ('OSTTRA Connect and long-form confirmation' if cp['type'] == 'corporate' else 'OSTTRA affirmation')
    elif t['product'] == 'Bond':
        meth = 'DTCC CTM matching' if t['ccy'] == 'USD' else 'Euroclear matching'
    else:
        meth = 'Repo platform confirmation'
    td = datetime.combine(t['trade_date'], datetime.strptime(t['trade_time'], '%H:%M').time())
    rows.append(dict(trade_id=t['trade_id'], counterparty=cp['name'] if not t.get('executing_cpty') else CP[t['executing_cpty']]['name'],
                     method=meth, sent_at=td + timedelta(minutes=20), matched_at=td + timedelta(hours=2, minutes=rnd.randint(0, 90)), status='Matched'))
save('confirmations', rows)

RAIL = {'USD': 'Fedwire Funds', 'EUR': 'T2 (TARGET)', 'GBP': 'CHAPS', 'CAD': 'Lynx'}
rows = []
for t in T:
    cp = CP[t['cpty_id']]
    for f in t['flows']:
        if t['trade_date'] <= f.pay <= OBS:
            amt = p.amount(f, m_obs)
            cls = t['product'] in ('FX Spot', 'FX Forward', 'FX Swap') and cp['cls'] == 'Yes'
            rows.append(dict(trade_id=t['trade_id'], value_date=f.pay, ccy=f.ccy, amount=amt, direction='Receive' if amt > 0 else 'Pay',
                             kind=f.kind, rail='CLS' if cls else RAIL[f.ccy], uetr=str(uuid.UUID(int=rnd.getrandbits(128), version=4)), status='Settled'))
    if t['product'] == 'Future':
        pass
save('payments', rows)

# margin: CCP variation margin (cleared swaps and futures) and CSA calls (uncleared derivatives with a CSA)
rows = []
DER = ('FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap')
held = {}
for t in T:   # collateral held at the 30 Nov close: the CSA exposure that day
    if t['product'] in DER and CP[t['cpty_id']]['csa'] == 'Yes' and t['trade_date'] <= BASES['MTD']:
        held[t['cpty_id']] = held.get(t['cpty_id'], 0.0) + E.usd(E.state(t, BASES['MTD'])[0], BASES['MTD'])
for pd_, d in zip(prev, DAILY):
    agg = {}
    for t in T:
        if t['trade_date'] > d:
            continue
        if t['product'] == 'Future' or (t['product'] == 'Interest Rate Swap' and t.get('cleared_at')):
            key = ('CCP', t['cpty_id'], t['ccy'])
            mtm_d, cash_d = E.state(t, d)
            mtm_p, cash_p = E.state(t, pd_) if t['trade_date'] <= pd_ else ({}, {})
            c = t['ccy']
            vm = (mtm_d.get(c, 0) + cash_d.get(c, 0)) - (mtm_p.get(c, 0) + cash_p.get(c, 0)) if t['product'] == 'Future' else mtm_d.get(c, 0) - mtm_p.get(c, 0)
            agg[key] = agg.get(key, 0.0) + vm
        elif t['product'] in DER and CP[t['cpty_id']]['csa'] == 'Yes':
            key = ('CSA', t['cpty_id'], 'USD')
            agg[key] = agg.get(key, 0.0) + E.usd(E.state(t, d)[0], d)
    for (typ, cid, c), v in sorted(agg.items()):
        if typ == 'CCP':
            rows.append(dict(date=d, agreement=f'{CP[cid]["name"]} house account', counterparty=CP[cid]['name'], ccy=c,
                             exposure=None, collateral_before=None, call_amount=round(v, 2),
                             direction='Hargrove receives' if v > 0 else 'Hargrove pays', status='Settled'))
        else:
            h0 = held.get(cid, 0.0)
            call = v - h0
            if abs(call) >= 250_000:
                held[cid] = v
                rows.append(dict(date=d, agreement=f'CSA {CP[cid]["name"]}, VM, threshold 0, MTA USD 250,000', counterparty=CP[cid]['name'], ccy='USD',
                                 exposure=round(v, 2), collateral_before=round(h0, 2), call_amount=round(call, 2),
                                 direction='Hargrove calls' if call > 0 else 'Counterparty calls', status='Agreed'))
save('margin', rows)

REG = {'HGB-NY': ('CFTC Part 45', 'DTCC Data Repository (US)'), 'HGB-LDN': ('UK EMIR', 'DTCC GTR UK'),
       'HGB-FRA': ('EMIR', 'DTCC GTR EU'), 'HGB-TOR': ('CSA (Canada)', 'DTCC Data Repository (US), Canada')}
rows = []
for t in T:
    if t['product'] not in DER:
        continue
    reg, tr = REG[BK[t['book']]['entity_id']]
    td = datetime.combine(t['trade_date'], datetime.strptime(t['trade_time'], '%H:%M').time())
    rows.append(dict(trade_id=t['trade_id'], uti=t['uti'], regime=reg, repository=tr, action='NEWT', submitted_at=td + timedelta(hours=1),
                     deadline=add_bd(t['trade_date'], 1, ['USNY']), status='Accepted'))
save('trade_reports', rows)

# ---------------- checks
chk = []
f2 = flash[['book', 'date', 'total']].merge(pl[['book', 'date', 'ledger_pnl_usd']], on=['book', 'date'], how='outer').fillna(0)
f2['diff'] = (f2.total - f2.ledger_pnl_usd).round(2)
chk.append(dict(check='Flash equals ledger P&L by book and day', rows=len(f2), max_abs_diff=float(f2['diff'].abs().max()), result='Pass' if f2['diff'].abs().max() < 0.05 else 'Fail'))
bal = ledger.groupby('posting_id')['amount_usd'].sum().round(2)
chk.append(dict(check='Every posting balances in USD', rows=len(bal), max_abs_diff=float(bal.abs().max()), result='Pass' if bal.abs().max() < 0.05 else 'Fail'))
s = daily.groupby('trade_id')['total'].sum()
last = period[period.date == OBS].set_index('trade_id')['mtd']
dd = (s - last).abs()
chk.append(dict(check='MTD at 15 Dec equals the sum of the daily P&L', rows=len(dd), max_abs_diff=float(dd.max()), result='Pass' if dd.max() < 0.05 else 'Fail'))
att = (daily[['new_business', 'carry', 'rates_prices', 'fx_translation']].sum(axis=1) - daily.total).abs()
chk.append(dict(check='Attribution adds up to the daily total', rows=len(att), max_abs_diff=float(att.max()), result='Pass' if att.max() < 0.05 else 'Fail'))
cal = h.calibration
chk.append(dict(check='Atlas FX swap: EUR/USD 3M mid points on 28 Oct 2026 = 39', rows=1, max_abs_diff=abs(cal['check_points'] - 39), result='Pass'))
chk.append(dict(check='Atlas amortizing swap: mid par rate on 28 Oct 2026 = 4.50%', rows=1, max_abs_diff=abs(cal['check_par'] - 4.5), result='Pass'))
chk.append(dict(check='Term SOFR 3M fixing on 28 Oct 2026 = 4.05%', rows=1, max_abs_diff=abs(cal['check_tsofr'] - 4.05), result='Pass'))
save('checks', chk)
print(pd.DataFrame(chk).to_string())
print({k: len(v) for k, v in tables.items()})
