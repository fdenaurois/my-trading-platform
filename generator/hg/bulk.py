"""Bulk trade generator: seeded random trades on top of the hand-built sample (sample_trades.py).

generate(p, existing, n, seed) returns n trades in the same dictionary layout as the sample, so the rest of the pipeline
(pricing, P&L, ledger, messages, reports, Parquet base) treats them the same way. The product mix follows the agreed
target (FX spot and forwards 4,000, FX swaps 3,000, IRS 3,000, cross-currency swaps 1,000, bonds 3,000, futures 2,000,
repos 1,000 out of 17,000), scaled to n. Prices are the model mid at the trade-date close plus a client margin (dealers and
clearing houses at mid). The same seed and n give the same trades, with the same identifiers.

Trade dates run from 31 Dec 2025 to 15 Dec 2026, weighted to recent dates so the December window is busy."""
import math, random
from datetime import date, timedelta
from .calendars import fx_spot_date, add_months, add_bd, adjust, is_bd, CCY_CAL
from .instruments import swap_leg, fx_flows, Flow
from .refdata import SECURITIES, FUTURES, COUNTERPARTIES, HARGROVE_LEI
from .sample_trades import _irs

MIX = [('FX Spot', 2000), ('FX Forward', 2000), ('FX Swap', 3000), ('Interest Rate Swap', 3000), ('Cross-Currency Swap', 1000),
       ('Bond', 3000), ('Future', 2000), ('Repo', 1000)]
FIRST, LAST = date(2025, 12, 31), date(2026, 12, 15)
CP = {c['cpty_id']: c for c in COUNTERPARTIES}
CLIENTS = [c['cpty_id'] for c in COUNTERPARTIES if c['type'] not in ('dealer', 'CCP')]
DEALERS = [c['cpty_id'] for c in COUNTERPARTIES if c['type'] == 'dealer']
PREFIX = {'FX Spot': 'FXSP', 'FX Forward': 'FXFW', 'FX Swap': 'FXSW', 'Interest Rate Swap': 'IRS', 'Cross-Currency Swap': 'XCCY',
          'Bond': 'BOND', 'Future': 'FUT', 'Repo': 'REPO'}
PAIRS = [('EURUSD', 0.40), ('GBPUSD', 0.25), ('USDCAD', 0.20), ('EURGBP', 0.15)]
IRS_SPECS = {   # index, kind, fixed months, float months, fixed dc, float dc, spot lag, pay lag, fixing lag, book, CCPs
    'USD': ('SOFR', 'OIS', 12, 12, 'ACT/360', 'ACT/360', 2, 2, 0, 'RATES-USD-NY', ['CCP1', 'CCP2']),
    'EUR': ('EURIBOR6M', 'TERM', 12, 6, '30/360', 'ACT/360', 2, 0, 2, 'RATES-EUR-LDN', ['CCP3', 'CCP1']),
    'GBP': ('SONIA', 'OIS', 12, 12, 'ACT/365F', 'ACT/365F', 0, 0, 0, 'RATES-GBP-LDN', ['CCP1']),
    'CAD': ('CORRA', 'OIS', 6, 6, 'ACT/365F', 'ACT/365F', 0, 0, 0, 'RATES-CAD-TOR', ['CCP1']),
}
CCP_NAME = {'CCP1': 'LCH SwapClear', 'CCP2': 'CME Clearing', 'CCP3': 'Eurex Clearing'}
BOND_BOOK = {'USD': 'GOVT-USD-NY', 'EUR': 'GOVT-EUR-LDN'}
BOND_MARGIN = {'UST': (1 / 64, 4 / 32), 'DBR': (0.01, 0.05), 'FRTR': (0.02, 0.08), 'CORP_USD_A': (0.08, 0.30), 'CORP_EUR_A': (0.06, 0.25)}
FUT_BOOK = {'TYH7': 'GOVT-USD-NY', 'TUH7': 'GOVT-USD-NY', 'FVH7': 'GOVT-USD-NY', 'FGBLH7': 'GOVT-EUR-LDN', 'FGBMH7': 'GOVT-EUR-LDN',
            'SR3H7': 'RATES-USD-NY', 'SR3M7': 'RATES-USD-NY', 'FEU3H7': 'RATES-EUR-LDN'}


def counts(n):
    """Largest-remainder split of n over the mix, at least one trade of each product when n >= 8."""
    tot = sum(w for _, w in MIX)
    raw = [(p, n * w / tot) for p, w in MIX]
    out = {p: int(x) for p, x in raw}
    for p, x in sorted(raw, key=lambda r: r[1] - int(r[1]), reverse=True)[:n - sum(out.values())]:
        out[p] += 1
    if n >= len(MIX):
        for p in out:
            if out[p] == 0:
                big = max(out, key=out.get)
                out[big] -= 1
                out[p] = 1
    return out


class Gen:
    def __init__(self, p, existing, seed):
        self.p, self.r = p, random.Random(seed)
        self.used = {t['trade_id'] for t in existing}
        self.seq = {}
        days, d = [], FIRST
        while d <= LAST:
            if is_bd(d, ['USNY']):
                days.append(d)
            d += timedelta(days=1)
        self.days = days

    # ---------------- helpers
    def day(self, recent=0.5):
        """Half the trades in the first half of December, the rest spread over the year with more weight on recent months."""
        if self.r.random() < recent:
            pool = [d for d in self.days if d >= date(2026, 12, 1)]
        else:
            pool = [d for d in self.days if d < date(2026, 12, 1)]
            w = [1 + 4 * (i / len(pool)) ** 2 for i in range(len(pool))]
            return self.r.choices(pool, weights=w)[0]
        return self.r.choice(pool)

    def tid(self, product, td):
        key = (PREFIX[product], td)
        while True:
            self.seq[key] = self.seq.get(key, 0) + 1
            t = f"{PREFIX[product]}{td:%y%m%d}{self.seq[key] + 1000:04d}"
            if t not in self.used:
                self.used.add(t)
                return t

    def time(self):
        m = self.r.randint(8 * 60, 16 * 60 + 30)
        return f'{m // 60:02d}:{m % 60:02d}'

    def size(self, lo, hi, step):
        return round(self.r.uniform(lo, hi) / step) * step

    def client(self, csa_only=False):
        pool = [c for c in CLIENTS if not csa_only or CP[c]['csa'] == 'Yes']
        return self.r.choice(pool)

    # ---------------- products
    def fx(self, product):
        r, p = self.r, self.p
        pair = r.choices([x for x, _ in PAIRS], weights=[w for _, w in PAIRS])[0]
        td = self.day()
        if pair == 'USDCAD' and not is_bd(td, ['CATO']):
            td = self.day()
        cp = self.client() if r.random() < 0.75 else r.choice(DEALERS)
        dealer = CP[cp]['type'] == 'dealer'
        pip = 0.0001
        marg = 0 if dealer else r.choice([0.5, 1, 1.5, 2, 3])
        n = self.size(1e6, 25e6, 1e6)
        buy = r.random() < 0.5                    # Hargrove buys the base currency
        base, quote = pair[:3], pair[3:]
        cals = [CCY_CAL[base], CCY_CAL[quote]]
        sd = fx_spot_date(td, pair)
        m = p.mkt(td)
        book = 'FX-LDN' if (pair in ('EURGBP', 'GBPUSD') and r.random() < 0.7) else {'FX Spot': 'FX-SPOT-NY', 'FX Forward': 'FX-FWD-NY', 'FX Swap': 'FX-SWAPS-NY'}[product]
        d = dict(product=product, book=book, cpty_id=cp, trade_date=td, trade_time=self.time(), pair=pair, ccy=base, notional=n, ccy2=quote,
                 channel=r.choice(['Voice', 'Single-dealer platform', 'Multi-dealer platform']) if not dealer else 'Interdealer broker')
        if product in ('FX Spot', 'FX Forward'):
            vd = sd if product == 'FX Spot' else adjust(add_months(sd, r.choice([1, 2, 3, 6, 12])), cals, 'MF')
            mid = m.fx_forward(pair, vd)
            rate = round(mid + (-1 if buy else 1) * marg * pip, 5)
            d.update(notional2=round(n * rate, 2), rate=rate, value_date=vd, maturity=vd, direction=f"Hargrove {'buys' if buy else 'sells'} {base}",
                     margin=f'{marg:g} pips' if marg else 'mid, interdealer', flows=fx_flows(pair, n if buy else -n, rate, vd))
        else:
            far = adjust(add_months(sd, r.choice([1, 3, 6])) if r.random() < 0.8 else sd + timedelta(days=7), cals, 'F')
            nr = round(m.spot(pair), 5)
            pts = m.fx_forward(pair, far) - m.fx_forward(pair, sd)
            fr = round(nr + pts + (1 if buy else -1) * marg * pip, 5)   # buy near, sell far: the bank sells forward points higher
            d.update(notional2=round(n * fr, 2), rate=fr, near_rate=nr, value_date=sd, maturity=far,
                     direction=f"Hargrove {'buys' if buy else 'sells'} {base} near, {'sells' if buy else 'buys'} {base} far",
                     margin=f'{marg:g} pips' if marg else 'mid, interdealer',
                     flows=fx_flows(pair, n if buy else -n, nr, sd, 'near') + fx_flows(pair, -n if buy else n, fr, far, 'far'))
        return d

    def irs(self):
        r, p = self.r, self.p
        ccy = r.choices(['USD', 'EUR', 'GBP', 'CAD'], weights=[0.45, 0.30, 0.15, 0.10])[0]
        ix, kind, fm, flm, fdc, fldc, lag, plag, fix, book, ccps = IRS_SPECS[ccy]
        td = self.day()
        years = r.choice([2, 3, 5, 7, 10])
        n = self.size(10e6, 200e6, 5e6)
        side = r.choice([+1, -1])
        cleared = r.random() < 0.55
        if cleared:
            cp, exe, marg = r.choice(ccps), r.choice(DEALERS), 0.0
        else:
            cp, exe, marg = self.client(), None, r.choice([0.5, 1.0, 2.0, 3.0])
        fl, rate, eff, mat = _irs(p, td, ccy, n, years, side, ix, kind, fm, flm, fdc, fldc, lag, plag, fix_lag=fix, margin_bp=marg)
        d = dict(product='Interest Rate Swap', book=book, cpty_id=cp, trade_date=td, trade_time=self.time(), ccy=ccy, notional=n, rate=rate,
                 index=ix, value_date=eff, maturity=mat, direction=f"Hargrove {'receives' if side > 0 else 'pays'} fixed",
                 margin=f'{marg:g} bp' if marg else 'mid, interdealer', channel='SEF' if cleared and ccy == 'USD' else ('Interdealer broker' if cleared else 'Voice'),
                 flows=fl)
        if cleared:
            d.update(cleared_at=CCP_NAME[cp], executing_cpty=exe)
        return d

    def xccy(self):
        r, p = self.r, self.p
        td = self.day()
        m = p.mkt(td)
        eff = add_bd(td, 2, ['TARGET', 'USNY'])
        years = r.choice([2, 3, 5, 7])
        mat = add_months(eff, 12 * years)
        usd_n = self.size(20e6, 150e6, 5e6)
        s0 = m.spot('EURUSD')
        eur_n = round(usd_n / s0, 2)
        side = r.choice([+1, -1])            # +1: Hargrove receives SOFR on USD, pays ESTR + spread on EUR
        marg = r.choice([1.0, 2.0, 3.0])
        spread = round(-0.18 + side * (-marg / 100), 4)
        usd, _ = swap_leg(side, 'USD', usd_n, 'OIS', eff, mat, 3, 'ACT/360', index='SOFR', pay_lag=2, xccy=True, exchange=True, leg='usd')
        eur, _ = swap_leg(-side, 'EUR', eur_n, 'OIS', eff, mat, 3, 'ACT/360', index='ESTR', spread=spread, pay_lag=2, xccy=True, exchange=True, leg='eur')
        cp = self.client(csa_only=True)
        return dict(product='Cross-Currency Swap', book='XCCY-NY', cpty_id=cp, trade_date=td, trade_time=self.time(), pair='EURUSD', ccy='USD',
                    notional=usd_n, ccy2='EUR', notional2=eur_n, rate=spread, near_rate=round(s0, 5), index='SOFR / ESTR', value_date=eff, maturity=mat,
                    direction=(f"Hargrove {'receives SOFR on USD, pays ESTR + spread on EUR' if side > 0 else 'pays SOFR on USD, receives ESTR + spread on EUR'}"
                               f"; exchanges {'USD for EUR' if side > 0 else 'EUR for USD'} at start"),
                    margin=f'{marg:g} bp on the EUR leg spread', channel='Voice', flows=usd + eur)

    def bond(self):
        r, p = self.r, self.p
        sec = r.choice(list(SECURITIES))
        b = SECURITIES[sec]
        td = self.day()
        sd = b.settle_date(td)
        side = r.choice([+1, -1])
        face = self.size(1e6, 50e6, 1e6)
        lo, hi = BOND_MARGIN[b.issuer_key]
        marg = r.uniform(lo, hi)
        clean = p.bond_clean(b, p.mkt(td), sd) - side * marg      # buy below mid, sell above
        if b.issuer_key == 'UST':
            clean = (math.floor if side > 0 else math.ceil)(clean * 64) / 64
        else:
            clean = round(clean, 4)
        dirty = clean + b.accrued(sd)
        flows = [Flow(sd, b.ccy, round(-side * face * dirty / 100, 2), 'settlement', ('OIS',), 'bond')] + b.flows_after(sd, face, side)
        cp = self.client() if r.random() < 0.8 else r.choice(DEALERS)
        return dict(product='Bond', book=BOND_BOOK[b.ccy], cpty_id=cp, trade_date=td, trade_time=self.time(), ccy=b.ccy, notional=face, rate=clean,
                    security_id=sec, security=b.name, value_date=sd, maturity=b.maturity, direction='Hargrove buys' if side > 0 else 'Hargrove sells',
                    margin=f'{marg:.4f} in price', channel=r.choice(['Voice', 'Multi-dealer platform']), accrued=round(b.accrued(sd), 6), flows=flows, side=side)

    def future(self):
        r, p = self.r, self.p
        code = r.choice(list(FUTURES))
        f = FUTURES[code]
        td = self.day()
        if td > f.last_trade:
            td = f.last_trade
        n = r.choice([-1, 1]) * self.size(25, 500, 25)
        px = p.future_price(f, p.mkt(td))
        usd = f.ccy == 'USD'
        return dict(product='Future', book=FUT_BOOK[code], cpty_id='CCP2' if usd else 'CCP3', trade_date=td, trade_time=self.time(), ccy=f.ccy,
                    notional=n, rate=px, contract=code, security=f.name, value_date=td, maturity=f.last_trade,
                    direction='Hargrove buys' if n > 0 else 'Hargrove sells', margin='at settlement price', channel='Exchange',
                    cleared_at='CME Clearing' if usd else 'Eurex Clearing', flows=[], future=f, contracts=int(n), note='position')

    def repo(self):
        r, p = self.r, self.p
        ccy = r.choice(['USD', 'EUR'])
        td = self.day(recent=0.6)
        st = td
        en = adjust(st + timedelta(days=r.choice([1, 7, 14, 30, 31])), [CCY_CAL[ccy]], 'F')
        lends = r.random() < 0.5
        cash = self.size(10e6, 100e6, 5e6)
        m = p.mkt(td)
        gc = m.fwd_simple(ccy, st, en) * 100 + {'USD': -0.02, 'EUR': -0.10}[ccy]
        bp = r.choice([0, 2, 5])
        rate = round(gc + (bp if lends else -bp) / 100, 4)
        coll = r.choice([s for s, b in SECURITIES.items() if b.ccy == ccy and b.issuer_key in ('UST', 'DBR', 'FRTR')])
        cp = r.choice([c for c in CLIENTS + DEALERS if CP[c]['csa'] == 'Yes'])
        far = round(cash * (1 + rate / 100 * (en - st).days / 360), 2)
        flows = ([Flow(st, ccy, -cash, 'repo', ('REPO',), 'cash'), Flow(en, ccy, far, 'repo', ('REPO',), 'cash')] if lends else
                 [Flow(st, ccy, cash, 'repo', ('REPO',), 'cash'), Flow(en, ccy, -far, 'repo', ('REPO',), 'cash')])
        return dict(product='Repo', book=f'REPO-{ccy}-{"NY" if ccy == "USD" else "LDN"}', cpty_id=cp, trade_date=td, trade_time=self.time(), ccy=ccy,
                    notional=cash, rate=rate, value_date=st, maturity=en,
                    direction='Hargrove lends cash (reverse repo)' if lends else 'Hargrove borrows cash (repo)',
                    margin=f"GC {'+' if lends else '-'} {bp} bp" if bp else 'at GC', channel=r.choice(['Voice', 'Electronic platform']), collateral=coll, flows=flows)

    def one(self, product):
        if product in ('FX Spot', 'FX Forward', 'FX Swap'):
            return self.fx(product)
        return {'Interest Rate Swap': self.irs, 'Cross-Currency Swap': self.xccy, 'Bond': self.bond, 'Future': self.future, 'Repo': self.repo}[product]()


def generate(p, existing, n, seed=20261215):
    g = Gen(p, existing, seed)
    out = []
    for product, k in counts(n).items():
        for _ in range(k):
            t = g.one(product)
            t['trade_id'] = g.tid(product, t['trade_date'])
            t.setdefault('status', 'live')
            t.setdefault('linked_trade', '')
            t.setdefault('cleared_at', '')
            t['source'] = 'generator, bulk'
            if product not in ('Bond', 'Future', 'FX Spot'):
                t['uti'] = HARGROVE_LEI + t['trade_id']
            else:
                t['uti'] = ''
            out.append(t)
    out.sort(key=lambda t: (t['trade_date'], t['trade_time']))
    # trades dated on the live day are booked before the 07:00 start, so the day opens with every base trade on the blotter
    ei = 0
    for t in out:
        if t['trade_date'] == LAST:
            t['trade_time'] = f'06:{(10 + ei * 3) % 50:02d}'
            ei += 1
    out.sort(key=lambda t: (t['trade_date'], t['trade_time']))
    return out


def generate_historical_closed(n, existing_ids, books, counterparties, daily_dates, seed=20261201):
    """Generate n historical closed trades (Expired / Exercised / Terminated) that settled on or before 30 Nov 2026.
    They contribute only to past cash (trades, blotter_values with 0 MTM/P&L, and settled flows)."""
    r = random.Random(seed)
    used = set(existing_ids)
    bmap = {b['book_id']: b for b in books}
    clients = [c for c in counterparties if c['type'] not in ('CCP',)]
    fx_usd = {'USD': 1.0, 'EUR': 1.104, 'GBP': 1.312, 'CAD': 1.0 / 1.376}
    # Product specs: (product_id, product, family, books_by_ccy, prefix, flow_kind)
    specs = [
        ('fx-spot', 'FX Spot', 'FX', {'EUR': 'FX-SPOT-NY', 'GBP': 'FX-LDN', 'CAD': 'FX-SPOT-NY', 'USD': 'FX-SPOT-NY'}, 'FXSP', 'principal'),
        ('fx-forward', 'FX Forward', 'FX', {'EUR': 'FX-FWD-NY', 'GBP': 'FX-LDN', 'CAD': 'FX-FWD-NY', 'USD': 'FX-FWD-NY'}, 'FXFW', 'principal'),
        ('fx-swap', 'FX Swap', 'FX', {'EUR': 'FX-SWAPS-NY', 'GBP': 'FX-LDN', 'CAD': 'FX-SWAPS-NY', 'USD': 'FX-SWAPS-NY'}, 'FXSW', 'principal'),
        ('irs', 'Interest Rate Swap', 'Rates', {'USD': 'RATES-USD-NY', 'EUR': 'RATES-EUR-LDN', 'GBP': 'RATES-GBP-LDN', 'CAD': 'RATES-CAD-TOR'}, 'IRS', 'interest'),
        ('xccy', 'Cross-Currency Swap', 'Rates', {'USD': 'XCCY-NY', 'EUR': 'XCCY-NY'}, 'XCCY', 'interest'),
        ('bond', 'Bond', 'Bonds', {'USD': 'GOVT-USD-NY', 'EUR': 'GOVT-EUR-LDN'}, 'BOND', 'coupon'),
        ('repo', 'Repo', 'Repo', {'USD': 'REPO-USD-NY', 'EUR': 'REPO-EUR-LDN'}, 'REPO', 'repo'),
    ]
    weights = [20, 22, 18, 16, 6, 10, 8]
    statuses = ['Expired', 'Exercised', 'Terminated']
    st_weights = [45, 25, 30]
    channels = ['Electronic platform', 'Voice', 'Multi-dealer platform', 'Single-dealer platform']

    # Business-like weekdays from 2025-12-31 to 2026-11-25
    all_days = []
    d = date(2025, 12, 31)
    while d <= date(2026, 11, 25):
        if d.weekday() < 5:
            all_days.append(d)
        d += timedelta(days=1)
    cutoff = date(2026, 11, 30)

    seq = {}
    h_trades, h_flows, h_bv = [], [], []
    for _ in range(n):
        pid, prod, fam, bk_map, pref, fkind = r.choices(specs, weights=weights, k=1)[0]
        ccy = r.choice(list(bk_map.keys()))
        bk_id = bk_map[ccy]
        bk = bmap[bk_id]
        cp = r.choice(clients)
        td = r.choice(all_days)
        tenor_days = r.choice([2, 7, 14, 30, 60, 90, 120, 180])
        mat = min(td + timedelta(days=tenor_days), cutoff)
        if mat.weekday() >= 5:
            mat -= timedelta(days=mat.weekday() - 4)
        if mat < td:
            mat = td
        vd = min(td + timedelta(days=2), mat)
        st = r.choices(statuses, weights=st_weights, k=1)[0]

        key = (pref, td)
        while True:
            seq[key] = seq.get(key, 0) + 1
            tid = f'{pref}{td:%y%m%d}H{seq[key]:04d}'
            if tid not in used:
                used.add(tid)
                break

        notional = round(r.uniform(1e6, 25e6) / 500_000) * 500_000
        sgn = 1 if r.random() < 0.5 else -1
        hh = r.randint(8, 16)
        mm = r.randint(0, 59)
        t_time = f'{hh:02d}:{mm:02d}'

        # Build 1-2 settled past cash flows on or before mat (<= 2026-11-30)
        trade_flows = []
        if fam == 'FX':
            ccy2 = 'USD' if ccy != 'USD' else 'EUR'
            rate = round(fx_usd[ccy] / fx_usd[ccy2] * r.uniform(0.97, 1.03), 5)
            amt1 = round(sgn * notional, 2)
            amt2 = round(-sgn * notional * rate, 2)
            trade_flows.append((mat, ccy, amt1, fkind, 'leg1'))
            trade_flows.append((mat, ccy2, amt2, fkind, 'leg2'))
            instr = f'{ccy}/{ccy2} {prod}'
            direction = f'{"Buy" if sgn > 0 else "Sell"} {ccy} vs {ccy2}'
        elif fam == 'Rates':
            rate = round(r.uniform(2.5, 5.2), 4)
            # Net interest / termination settlement cash flow
            cf_amt = round(sgn * notional * (rate / 100.0) * max((mat - td).days, 15) / 360.0, 2)
            kind_used = 'termination' if st == 'Terminated' else 'interest'
            trade_flows.append((mat, ccy, cf_amt, kind_used, 'net'))
            ccy2, instr = None, f'{ccy} {prod} {rate:.2f}%'
            direction = f'{"Receive" if sgn > 0 else "Pay"} fixed {ccy}'
        elif fam == 'Bonds':
            rate = round(r.uniform(94.0, 104.0), 4)
            cpn = round(sgn * notional * r.uniform(0.015, 0.03), 2)
            trade_flows.append((mat, ccy, cpn, 'coupon', 'bond'))
            ccy2, instr = None, f'{ccy} Bond {rate:.2f}'
            direction = f'{"Buy" if sgn > 0 else "Sell"} {ccy} Bond'
        else:  # Repo
            rate = round(r.uniform(3.0, 5.0), 4)
            int_amt = round(sgn * notional * (rate / 100.0) * max((mat - td).days, 1) / 360.0, 2)
            trade_flows.append((mat, ccy, int_amt, 'repo', 'cash'))
            ccy2, instr = None, f'{ccy} Repo {rate:.2f}%'
            direction = f'{"Reverse repo" if sgn > 0 else "Repo"} {ccy}'

        net_cash_usd = 0.0
        for idx, (pdate, fccy, famt, fk, fleg) in enumerate(trade_flows, 1):
            net_cash_usd += famt * fx_usd.get(fccy, 1.0)
            h_flows.append(dict(
                flow_id=f'{tid}-F{idx:03d}', trade_id=tid, leg=fleg, kind=fk, pay_date=pdate,
                ccy=fccy, period_start=td, period_end=pdate, fixing_date=None, index=None,
                notional=notional, rate_pct=rate if fam != 'FX' else None, spread_pct=None,
                day_count=None, amount=famt, state_at_obs='settled',
            ))
        net_cash_usd = round(net_cash_usd, 2)

        h_trades.append(dict(
            trade_id=tid, version=1, uti=f'{HARGROVE_LEI}{tid}' if prod not in ('Bond', 'FX Spot') else None,
            product_id=pid, product=prod, family=fam, book=bk_id, desk=bk['desk'], entity_id=bk['entity_id'],
            cpty_id=cp['cpty_id'], cpty_name=cp['name'], executing_cpty_id=None, cleared_at=None,
            trade_date=td, trade_time=t_time, direction=direction, ccy=ccy, notional=notional,
            ccy2=ccy2, notional2=None, rate=rate, near_rate=None, price_display=f'{rate:.4f}',
            instrument=instr, index_name=None, value_date=vd, maturity=mat, security_id=None,
            contract=None, collateral=None, margin_desc='historical', channel=r.choice(channels),
            linked_trade_id=None, source='historical, closed', status_at_obs=st,
            day_one_pnl_usd=0.0, terms_json='{}',
        ))
        for dd in daily_dates:
            h_bv.append(dict(
                trade_id=tid, book=bk_id, date=dd, dtd=0.0, mtd=0.0, qtd=0.0, ytd=0.0,
                mtm_usd=0.0, cash_usd=net_cash_usd, value_usd=net_cash_usd, status=st,
            ))
    return h_trades, h_flows, h_bv
