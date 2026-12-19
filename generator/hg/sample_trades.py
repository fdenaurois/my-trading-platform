"""A handful of trades, one or more per product, to check the logic before scaling.
Prices are the model mid at the trade date's close plus the client margin, except the two Atlas trades,
which keep their stated terms (the market is calibrated so that their mids match the Atlas)."""
from datetime import date
from .calendars import fx_spot_date, add_months, add_bd, CCY_CAL, adjust
from .instruments import swap_leg, fx_flows, Flow, additional_flow
from .refdata import SECURITIES, FUTURES, HARGROVE_LEI


def _uti(code, td, seq):
    return f"{HARGROVE_LEI}{code}{td:%y%m%d}{seq:04d}"


def _fx_mid(p, pair, td, vd):
    return p.mkt(td).fx_forward(pair, vd)


def _par(p, td, legs_fixed_unit, legs_float):
    m = p.mkt(td)
    ann = sum(p.amount(f, m) * p.df(f, m) for f in legs_fixed_unit)
    flt = -sum(p.amount(f, m) * p.df(f, m) for f in legs_float)
    return flt / ann


def _irs(p, td, ccy, notional, years, side, index, kind, fixed_months, float_months, fixed_dc, float_dc,
         spot_lag, pay_lag, fix_lag=0, margin_bp=0.0, rate=None, notionals=None, eff=None, mat=None, roll_day=None):
    """side +1: Hargrove receives fixed. Returns flows, fixed rate."""
    cal = [CCY_CAL[ccy]]
    eff = eff or add_bd(td, spot_lag, cal)
    mat = mat or add_months(eff, 12 * years)
    if rate is None:
        unit, _ = swap_leg(+1, ccy, notional, 'FIXED', eff, mat, fixed_months, fixed_dc, rate=1.0, pay_lag=pay_lag, notionals=notionals, roll_day=roll_day)
        flt, _ = swap_leg(-1, ccy, notional, kind, eff, mat, float_months, float_dc, index=index, pay_lag=pay_lag, fix_lag=fix_lag, notionals=notionals, roll_day=roll_day)
        rate = round(_par(p, td, unit, flt) + side * margin_bp / 100, 5)
    fx, _ = swap_leg(side, ccy, notional, 'FIXED', eff, mat, fixed_months, fixed_dc, rate=rate, pay_lag=pay_lag, notionals=notionals, leg='fixed', roll_day=roll_day)
    fl, _ = swap_leg(-side, ccy, notional, kind, eff, mat, float_months, float_dc, index=index, pay_lag=pay_lag, fix_lag=fix_lag, notionals=notionals, leg='float', roll_day=roll_day)
    return fx + fl, rate, eff, mat


def build(p):
    T = []

    def add(**k):
        k.setdefault('status', 'live')
        k.setdefault('linked_trade', '')
        k.setdefault('cleared_at', '')
        T.append(k)

    # 1 FX spot EUR/USD: Ashcombe buys EUR 5m, Hargrove sells at mid + 1.5 pips
    td = date(2026, 12, 10); vd = fx_spot_date(td, 'EURUSD')
    rate = round(_fx_mid(p, 'EURUSD', td, vd) + 0.00015, 5)
    add(trade_id='FXSP2612100001', product='FX Spot', book='FX-SPOT-NY', cpty_id='C005', trade_date=td, trade_time='14:05',
        pair='EURUSD', ccy='EUR', notional=5_000_000, ccy2='USD', notional2=round(5e6 * rate, 2), rate=rate, value_date=vd, maturity=vd,
        direction='Hargrove sells EUR', margin='1.5 pips', channel='Single-dealer platform', flows=fx_flows('EURUSD', -5e6, rate, vd))

    # 2 FX forward GBP/USD 3M: Tamsin sells GBP 8m forward, Hargrove buys 3 pips below mid
    td = date(2026, 11, 16); sd = fx_spot_date(td, 'GBPUSD'); vd = adjust(add_months(sd, 3), ['GBLO', 'USNY'], 'MF')
    rate = round(_fx_mid(p, 'GBPUSD', td, vd) - 0.0003, 5)
    add(trade_id='FXFW2611160001', product='FX Forward', book='FX-LDN', cpty_id='C006', trade_date=td, trade_time='10:20',
        pair='GBPUSD', ccy='GBP', notional=8_000_000, ccy2='USD', notional2=round(8e6 * rate, 2), rate=rate, value_date=vd, maturity=vd,
        direction='Hargrove buys GBP', margin='3 pips', channel='Voice', flows=fx_flows('GBPUSD', 8e6, rate, vd))

    # 3 FX forward USD/CAD 1Y: Corbel buys USD 10m forward, Hargrove sells USD 8 pips above mid (CAD per USD)
    td = date(2026, 3, 16); sd = fx_spot_date(td, 'USDCAD'); vd = adjust(add_months(sd, 12), ['CATO', 'USNY'], 'MF')
    rate = round(_fx_mid(p, 'USDCAD', td, vd) + 0.0008, 5)
    add(trade_id='FXFW2603160001', product='FX Forward', book='FX-FWD-NY', cpty_id='C007', trade_date=td, trade_time='15:40',
        pair='USDCAD', ccy='USD', notional=10_000_000, ccy2='CAD', notional2=round(10e6 * rate, 2), rate=rate, value_date=vd, maturity=vd,
        direction='Hargrove sells USD', margin='8 pips', channel='Voice', flows=fx_flows('USDCAD', -10e6, rate, vd))

    # 4-5 Atlas FX swap with Granberry and its hedge with Banque Vernoux
    td, near, far = date(2026, 10, 28), date(2026, 10, 30), date(2027, 1, 29)
    add(trade_id='FXSW261028001', uti=HARGROVE_LEI + 'FXSW261028001', product='FX Swap', book='FX-SWAPS-NY', cpty_id='C001',
        trade_date=td, trade_time='10:42', pair='EURUSD', ccy='EUR', notional=10_000_000, ccy2='USD', notional2=11_212_500.00,
        rate=1.12125, near_rate=1.11705, value_date=near, maturity=far, direction='Hargrove buys EUR near, sells EUR far',
        margin='2 pips (client +42 against market +40)', channel='Voice', source='Atlas FX swap, sell/buy EUR 3M',
        flows=fx_flows('EURUSD', 10e6, 1.11705, near, 'near') + fx_flows('EURUSD', -10e6, 1.12125, far, 'far'))
    add(trade_id='FXSW261028002', uti=HARGROVE_LEI + 'FXSW261028002', product='FX Swap', book='FX-SWAPS-NY', cpty_id='C003',
        trade_date=td, trade_time='10:44', pair='EURUSD', ccy='EUR', notional=10_000_000, ccy2='USD', notional2=11_210_500.00,
        rate=1.12105, near_rate=1.11705, value_date=near, maturity=far, direction='Hargrove sells EUR near, buys EUR far',
        margin='hedge at +40', channel='Interdealer broker', linked_trade='FXSW261028001', source='Atlas hedge',
        flows=fx_flows('EURUSD', -10e6, 1.11705, near, 'near') + fx_flows('EURUSD', 10e6, 1.12105, far, 'far'))

    # 6 FX swap EUR/GBP 1M: Northvale sells EUR near and buys it back; Hargrove earns 1 pip
    td = date(2026, 12, 3); near = fx_spot_date(td, 'EURGBP'); far = adjust(add_months(near, 1), ['TARGET', 'GBLO'], 'MF')
    m = p.mkt(td)
    nr = round(m.spot('EURGBP'), 5)
    fr = round(nr + (m.fx_forward('EURGBP', far) - m.fx_forward('EURGBP', near)) + 0.0001, 5)
    add(trade_id='FXSW2612030001', product='FX Swap', book='FX-LDN', cpty_id='C008', trade_date=td, trade_time='09:15',
        pair='EURGBP', ccy='EUR', notional=15_000_000, ccy2='GBP', notional2=round(15e6 * fr, 2), rate=fr, near_rate=nr,
        value_date=near, maturity=far, direction='Hargrove buys EUR near, sells EUR far', margin='1 pip', channel='Multi-dealer platform',
        flows=fx_flows('EURGBP', 15e6, nr, near, 'near') + fx_flows('EURGBP', -15e6, fr, far, 'far'))

    # 7 USD SOFR OIS 5Y, receive fixed, interdealer, cleared at LCH, traded 31 Dec 2025
    td = date(2025, 12, 31)
    fl, r, eff, mat = _irs(p, td, 'USD', 100e6, 5, +1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2)
    add(trade_id='IRS2512310001', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='CCP1', trade_date=td, trade_time='11:30',
        ccy='USD', notional=100e6, rate=r, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove receives fixed',
        margin='mid, interdealer', channel='SEF', cleared_at='LCH SwapClear', executing_cpty='C004', flows=fl)

    # 8 Atlas amortizing swap with Kingbird (uncleared, no CSA) and 9 its cleared hedge
    from .calibrate import kingbird_legs
    fx_, fl_ = kingbird_legs(4.63)
    add(trade_id='HRGV-IRS-2610281', uti='ZZHARGROVEUSBK000065IRS2610280101', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='C002',
        trade_date=date(2026, 10, 28), trade_time='10:42', ccy='USD', notional=150e6, rate=4.63, index='TSOFR3M',
        value_date=date(2026, 10, 30), maturity=date(2031, 10, 30), direction='Hargrove receives fixed, amortizing USD 7.5m a quarter',
        margin='13 bp over mid: xVA 11 bp, sales 2 bp', channel='Recorded line', source='Atlas amortizing Term SOFR swap', flows=fx_ + fl_)
    td = date(2026, 10, 28)
    # hedge: pay fixed 3Y SOFR OIS sized to a DV01 of about USD 36,800
    unit, _, eff, mat = _irs(p, td, 'USD', 1e6, 3, +1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, rate=1.0)
    m = p.mkt(td)
    ann = sum(p.amount(f, m) * p.df(f, m) for f in unit if f.leg == 'fixed') / 1.0  # PV of 1% on 1m
    n_hedge = round(36_800 / (ann / 100)) * 1e6
    fl, r, eff, mat = _irs(p, td, 'USD', n_hedge, 3, -1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2)
    add(trade_id='IRS2610280002', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='CCP2', trade_date=td, trade_time='10:50',
        ccy='USD', notional=n_hedge, rate=r, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove pays fixed',
        margin='mid, hedge of HRGV-IRS-2610281 (DV01 about USD 36,800)', channel='SEF', cleared_at='CME Clearing',
        executing_cpty='C003', linked_trade='HRGV-IRS-2610281', flows=fl)

    # 10 EUR 10Y vs 6M EURIBOR, Hargrove pays fixed, cleared at Eurex
    td = date(2026, 9, 15)
    fl, r, eff, mat = _irs(p, td, 'EUR', 50e6, 10, -1, 'EURIBOR6M', 'TERM', 12, 6, '30/360', 'ACT/360', 2, 0, fix_lag=2)
    add(trade_id='IRS2609150001', product='Interest Rate Swap', book='RATES-EUR-LDN', cpty_id='CCP3', trade_date=td, trade_time='13:10',
        ccy='EUR', notional=50e6, rate=r, index='EURIBOR6M', value_date=eff, maturity=mat, direction='Hargrove pays fixed',
        margin='mid, interdealer', channel='Interdealer broker', cleared_at='Eurex Clearing', executing_cpty='C003', flows=fl)

    # 11 GBP SONIA 2Y with Tamsin, Hargrove pays fixed, same-day start, bilateral under CSA, 0.5 bp margin
    td = date(2026, 12, 8)
    fl, r, eff, mat = _irs(p, td, 'GBP', 40e6, 2, -1, 'SONIA', 'OIS', 12, 12, 'ACT/365F', 'ACT/365F', 0, 0, margin_bp=0.5)
    add(trade_id='IRS2612080001', product='Interest Rate Swap', book='RATES-GBP-LDN', cpty_id='C006', trade_date=td, trade_time='11:05',
        ccy='GBP', notional=40e6, rate=r, index='SONIA', value_date=eff, maturity=mat, direction='Hargrove pays fixed',
        margin='0.5 bp', channel='Voice', flows=fl)

    # 12 CAD CORRA 3Y with Corbel, Hargrove receives fixed, semiannual Act/365F, uncleared, 2 bp margin
    td = date(2026, 6, 1)
    fl, r, eff, mat = _irs(p, td, 'CAD', 25e6, 3, +1, 'CORRA', 'OIS', 6, 6, 'ACT/365F', 'ACT/365F', 0, 0, margin_bp=2.0)
    add(trade_id='IRS2606010001', product='Interest Rate Swap', book='RATES-CAD-TOR', cpty_id='C007', trade_date=td, trade_time='10:00',
        ccy='CAD', notional=25e6, rate=r, index='CORRA', value_date=eff, maturity=mat, direction='Hargrove receives fixed',
        margin='2 bp', channel='Voice', flows=fl)

    # 13 EUR/USD cross-currency swap 5Y with Larkspur: Hargrove receives SOFR on USD 60m, pays ESTR + spread on EUR
    td = date(2026, 7, 20)
    m = p.mkt(td)
    eff = add_bd(td, 2, ['TARGET', 'USNY']); mat = add_months(eff, 60)
    s0 = m.spot('EURUSD'); eur_n = round(60e6 / s0, 2)
    spread = round(-0.18 - 0.02, 4)
    usd, _ = swap_leg(+1, 'USD', 60e6, 'OIS', eff, mat, 3, 'ACT/360', index='SOFR', pay_lag=2, xccy=True, exchange=True, leg='usd')
    eur, _ = swap_leg(-1, 'EUR', eur_n, 'OIS', eff, mat, 3, 'ACT/360', index='ESTR', spread=spread, pay_lag=2, xccy=True, exchange=True, leg='eur')
    add(trade_id='XCCY2607200001', product='Cross-Currency Swap', book='XCCY-NY', cpty_id='C009', trade_date=td, trade_time='14:30',
        pair='EURUSD', ccy='USD', notional=60e6, ccy2='EUR', notional2=eur_n, rate=spread, near_rate=round(s0, 5), index='SOFR / ESTR',
        value_date=eff, maturity=mat, direction='Hargrove receives SOFR on USD, pays ESTR + spread on EUR; exchanges USD for EUR at start',
        margin='2 bp on the EUR leg spread', channel='Voice', flows=usd + eur)

    # 14 UST buy 25m from Ashcombe at model - 2/32; 15 Bund sell 20m to Northvale at model + 3 cents; 16 corporate buy 5m
    for tid, sec, td, face, side, marg, cp, book, tm in [
            ('BOND2612020001', 'US9999T10N16', date(2026, 12, 2), 25e6, +1, -0.0625, 'C005', 'GOVT-USD-NY', '09:45'),
            ('BOND2611200001', 'ZZDBR0036081', date(2026, 11, 20), 20e6, -1, 0.03, 'C008', 'GOVT-EUR-LDN', '10:30'),
            ('BOND2608120001', 'ZZNFU0031061', date(2026, 8, 12), 5e6, +1, -0.125, 'C005', 'GOVT-USD-NY', '15:20')]:
        b = SECURITIES[sec]; sd = b.settle_date(td)
        clean = round(p.bond_clean(b, p.mkt(td), sd) + marg, 4)
        if b.issuer_key == 'UST':   # Treasuries trade in 32nds: round to the 64th in Hargrove's favor
            import math
            clean = (math.floor if side > 0 else math.ceil)(clean * 64) / 64
        dirty = clean + b.accrued(sd)
        flows = [Flow(sd, b.ccy, round(-side * face * dirty / 100, 2), 'settlement', ('OIS',), 'bond')] + b.flows_after(sd, face, side)
        add(trade_id=tid, product='Bond', book=book, cpty_id=cp, trade_date=td, trade_time=tm, ccy=b.ccy, notional=face, rate=clean,
            security_id=sec, security=b.name, value_date=sd, maturity=b.maturity, direction='Hargrove buys' if side > 0 else 'Hargrove sells',
            margin=f'{abs(marg):.4f} in price', channel='Voice', accrued=round(b.accrued(sd), 6), flows=flows, side=side)

    # 17-19 futures: price = the model settlement at the trade date close
    for tid, code, td, n, book, tm, note in [
            ('FUT2612020001', 'TYH7', date(2026, 12, 2), -200, 'GOVT-USD-NY', '09:50', 'hedge of BOND2612020001'),
            ('FUT2611250001', 'FGBLH7', date(2026, 11, 25), 150, 'GOVT-EUR-LDN', '16:10', 'hedge of BOND2611200001'),
            ('FUT2610050001', 'SR3H7', date(2026, 10, 5), 400, 'RATES-USD-NY', '08:30', 'curve position')]:
        f = FUTURES[code]
        px = p.future_price(f, p.mkt(td))
        add(trade_id=tid, product='Future', book=book, cpty_id='CCP2' if f.ccy == 'USD' else 'CCP3', trade_date=td, trade_time=tm,
            ccy=f.ccy, notional=n, rate=px, contract=code, security=f.name, value_date=td, maturity=f.last_trade,
            direction='Hargrove buys' if n > 0 else 'Hargrove sells', margin='at settlement price', channel='Exchange',
            cleared_at='CME Clearing' if f.ccy == 'USD' else 'Eurex Clearing', flows=[], future=f, contracts=n, note=note)

    # 20 USD reverse repo with Ashcombe: Hargrove lends USD 50m against Treasuries, 20 Nov to 21 Dec, GC + 5 bp
    td = date(2026, 11, 20); st, en = td, date(2026, 12, 21)
    m = p.mkt(td)
    r = round((m.fwd_simple('USD', st, en) * 100 - 0.02 + 0.05), 4)
    cash = 50e6
    add(trade_id='REPO2611200001', product='Repo', book='REPO-USD-NY', cpty_id='C005', trade_date=td, trade_time='08:15', ccy='USD',
        notional=cash, rate=r, value_date=st, maturity=en, direction='Hargrove lends cash (reverse repo)', margin='GC + 5 bp',
        channel='Voice', collateral='US9999T10N16', flows=[Flow(st, 'USD', -cash, 'repo', ('REPO',), 'cash'),
                                                            Flow(en, 'USD', round(cash * (1 + r / 100 * (en - st).days / 360), 2), 'repo', ('REPO',), 'cash')])
    # 21 EUR repo with Banque Vernoux: Hargrove borrows EUR 30m against Bunds, 7 to 14 Dec, at GC
    td = date(2026, 12, 7); st, en = td, date(2026, 12, 14)
    m = p.mkt(td)
    r = round(m.fwd_simple('EUR', st, en) * 100 - 0.10, 4)
    cash = 30e6
    add(trade_id='REPO2612070001', product='Repo', book='REPO-EUR-LDN', cpty_id='C003', trade_date=td, trade_time='09:00', ccy='EUR',
        notional=cash, rate=r, value_date=st, maturity=en, direction='Hargrove borrows cash (repo)', margin='at GC',
        channel='Electronic platform', collateral='ZZDBR0036081', flows=[Flow(st, 'EUR', cash, 'repo', ('REPO',), 'cash'),
                                                                          Flow(en, 'EUR', round(-cash * (1 + r / 100 * (en - st).days / 360), 2), 'repo', ('REPO',), 'cash')])

    # ---- 10 additional trades showcasing additional cash flows (swap premiums/fees), trade events and market events
    def _upfront(p_, td_, flows_, settle_, ccy_, margin_ccy=0.0):
        m_ = p_.mkt(td_)
        pv_ = sum(p_.amount(f_, m_) * p_.df(f_, m_) for f_ in flows_ if f_.pay > td_)
        df_s = m_.df(ccy_, settle_) if settle_ > td_ else 1.0
        return round((-pv_ + margin_ccy) / df_s, 2)

    # 22 Off-market USD 5Y SOFR IRS (Receive fixed 5.25% vs ~4.55% par) with upfront swap premium paid by Hargrove
    td = date(2026, 11, 10)
    fl, r, eff, mat = _irs(p, td, 'USD', 75e6, 5, +1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, rate=5.25)
    prem = _upfront(p, td, fl, eff, 'USD', margin_ccy=35_000.0)
    fl = [additional_flow(eff, 'USD', prem, 'premium')] + fl
    add(trade_id='IRS2611100001', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='C005', trade_date=td, trade_time='10:15',
        ccy='USD', notional=75e6, rate=r, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove receives fixed (off-market, upfront premium)',
        margin=f'upfront premium USD {prem:,.2f}, sales margin USD 35k', channel='Voice', flows=fl)

    # 23 Off-market EUR 7Y EURIBOR6M IRS (Pay fixed 2.50% vs ~3.20% par) with upfront swap premium paid by Hargrove
    td = date(2026, 11, 18)
    fl, r, eff, mat = _irs(p, td, 'EUR', 40e6, 7, -1, 'EURIBOR6M', 'TERM', 12, 6, '30/360', 'ACT/360', 2, 0, fix_lag=2, rate=2.50)
    prem = _upfront(p, td, fl, eff, 'EUR', margin_ccy=22_000.0)
    fl = [additional_flow(eff, 'EUR', prem, 'premium')] + fl
    add(trade_id='IRS2611180001', product='Interest Rate Swap', book='RATES-EUR-LDN', cpty_id='C008', trade_date=td, trade_time='11:20',
        ccy='EUR', notional=40e6, rate=r, index='EURIBOR6M', value_date=eff, maturity=mat, direction='Hargrove pays fixed (off-market, upfront premium)',
        margin=f'upfront premium EUR {prem:,.2f}, sales margin EUR 22k', channel='Voice', flows=fl)

    # 24 Off-market USD 10Y SOFR IRS (Receive fixed 4.00% vs par) with upfront swap premium received + structuring fee
    td = date(2026, 12, 4)
    fl, r, eff, mat = _irs(p, td, 'USD', 60e6, 10, +1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, rate=4.00)
    prem = _upfront(p, td, fl, eff, 'USD', margin_ccy=40_000.0)
    fl = [additional_flow(eff, 'USD', prem, 'premium'), additional_flow(eff, 'USD', 15_000.0, 'fee')] + fl
    add(trade_id='IRS2612040001', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='C001', trade_date=td, trade_time='14:10',
        ccy='USD', notional=60e6, rate=r, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove receives fixed (off-market, upfront + fee)',
        margin=f'upfront premium USD {prem:,.2f} + structuring fee USD 15k', channel='Voice', flows=fl)

    # 25-26 Offsetting USD 5Y SOFR swaps with Fenwick Bank at LCH (Trade Event: multilateral netting / compression pair)
    td = date(2026, 12, 1)
    fl1, r1, eff, mat = _irs(p, td, 'USD', 50e6, 5, -1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, margin_bp=0.5)
    add(trade_id='IRS2612010001', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='CCP1', trade_date=td, trade_time='09:30',
        ccy='USD', notional=50e6, rate=r1, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove pays fixed',
        margin='0.5 bp; compression pair leg 1', channel='SEF', cleared_at='LCH SwapClear', executing_cpty='C004', flows=fl1)
    fl2, r2, eff, mat = _irs(p, td, 'USD', 35e6, 5, +1, 'SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, margin_bp=0.5)
    add(trade_id='IRS2612010002', product='Interest Rate Swap', book='RATES-USD-NY', cpty_id='CCP1', trade_date=td, trade_time='13:45',
        ccy='USD', notional=35e6, rate=r2, index='SOFR', value_date=eff, maturity=mat, direction='Hargrove receives fixed',
        margin='0.5 bp; compression pair leg 2', channel='SEF', cleared_at='LCH SwapClear', executing_cpty='C004',
        linked_trade='IRS2612010001', flows=fl2)

    # 27 FX Forward EUR/USD arising from option exercise (Trade Event: option exercise / expiry) with upfront option premium
    td = date(2026, 12, 1); vd = date(2026, 12, 15)
    rate = round(_fx_mid(p, 'EURUSD', td, vd) - 0.0004, 5)
    fl = [additional_flow(fx_spot_date(td, 'EURUSD'), 'USD', 62_500.0, 'premium')] + fx_flows('EURUSD', 12e6, rate, vd)
    add(trade_id='FXFW2612010001', product='FX Forward', book='FX-FWD-NY', cpty_id='C006', trade_date=td, trade_time='11:00',
        pair='EURUSD', ccy='EUR', notional=12_000_000, ccy2='USD', notional2=round(12e6 * rate, 2), rate=rate, value_date=vd, maturity=vd,
        direction='Hargrove buys EUR (option exercise delivery)', margin='4 pips + option premium USD 62.5k', channel='Voice', flows=fl)

    # 28 FX Forward GBP/USD maturing / early-termination candidate (Trade Event: expiry / early termination) with amendment fee
    td = date(2026, 12, 2); vd = date(2026, 12, 18)
    rate = round(_fx_mid(p, 'GBPUSD', td, vd) + 0.0003, 5)
    fl = [additional_flow(fx_spot_date(td, 'GBPUSD'), 'USD', 8_500.0, 'fee')] + fx_flows('GBPUSD', -9e6, rate, vd)
    add(trade_id='FXFW2612020001', product='FX Forward', book='FX-LDN', cpty_id='C013', trade_date=td, trade_time='15:10',
        pair='GBPUSD', ccy='GBP', notional=9_000_000, ccy2='USD', notional2=round(9e6 * rate, 2), rate=rate, value_date=vd, maturity=vd,
        direction='Hargrove sells GBP (early termination candidate)', margin='3 pips + fee USD 8.5k', channel='Multi-dealer platform', flows=fl)

    # 29-31 Corporate bonds affected by Market Events (Corporate Action on Northfield Utilities; Credit Event on Halloran Logistics)
    for tid, sec, td, face, side, marg, cp, book, tm in [
            ('BOND2611120001', 'ZZNFU0031061', date(2026, 11, 12), 15e6, +1, -0.10, 'C010', 'GOVT-USD-NY', '10:40'),
            ('BOND2611150001', 'ZZHLX0033031', date(2026, 11, 16), 12e6, +1, -0.15, 'C009', 'GOVT-USD-NY', '11:25'),
            ('BOND2611240001', 'ZZHLX0033031', date(2026, 11, 24), 8e6, -1, 0.12, 'C003', 'GOVT-USD-NY', '14:50')]:
        b = SECURITIES[sec]; sd = b.settle_date(td)
        clean = round(p.bond_clean(b, p.mkt(td), sd) + marg, 4)
        dirty = clean + b.accrued(sd)
        flows = [Flow(sd, b.ccy, round(-side * face * dirty / 100, 2), 'settlement', ('OIS',), 'bond')] + b.flows_after(sd, face, side)
        add(trade_id=tid, product='Bond', book=book, cpty_id=cp, trade_date=td, trade_time=tm, ccy=b.ccy, notional=face, rate=clean,
            security_id=sec, security=b.name, value_date=sd, maturity=b.maturity, direction='Hargrove buys' if side > 0 else 'Hargrove sells',
            margin=f'{abs(marg):.4f} in price', channel='Voice', accrued=round(b.accrued(sd), 6), flows=flows, side=side)
    for i, t in enumerate(T, 1):
        t.setdefault('uti', _uti({'FX Spot': 'FXSP', 'FX Forward': 'FXFW', 'FX Swap': 'FXSW', 'Interest Rate Swap': 'IRS',
                                  'Cross-Currency Swap': 'XCCY', 'Bond': 'BOND', 'Future': 'FUT', 'Repo': 'REPO'}[t['product']], t['trade_date'], i))
        if t['product'] in ('Bond', 'Future'):
            t['uti'] = ''
    return T
