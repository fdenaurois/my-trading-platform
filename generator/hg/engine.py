"""Valuation, P&L, attribution, ledger and flash. Reporting currency USD.

Each trade's value in currency c on date d is V_c(d) = MTM_c(d) + settled cash in c since the trade date
plus the month-end FX sweep (see sweep(): settled non-USD cash is sold to Treasury for USD at each month-end close).
P&L between p and d is
sum_c V_c(d) * spot_c(d) - V_c(p) * spot_c(p). Futures are settled to market daily: their value is the
variation margin received since the trade date, kept in the contract currency.

Daily attribution: new business (the whole P&L of a trade on its trade date), carry (the curves of p rolled
to d), rates and prices (curves of d against p at the FX of p), FX translation. The four add up to the total.

Ledger (per trade and day): settlement lines Nostro / balance sheet (no P&L); revaluation to 4100
(4200 for repos) in the transaction currency at the spot of d; FX translation of the opening balance sheet
and nostro balances to 4150 in USD. The ledger P&L of each book and day equals the flash by construction."""
from datetime import date
from .market import DAYS

OBS = date(2026, 12, 15)
BASES = {'YTD': date(2025, 12, 31), 'QTD': date(2026, 9, 30), 'MTD': date(2026, 11, 30)}
DAILY = [d for d in DAYS if date(2026, 12, 1) <= d <= OBS]
SNAPS = [BASES['YTD'], BASES['QTD'], BASES['MTD']] + DAILY
MONTH_ENDS = sorted({max(x for x in DAYS if (x.year, x.month) == (d.year, d.month)) for d in DAYS if d < date(2026, 12, 1)})

BS_ACCOUNT = {'FX Spot': ('1500', 'Derivatives and FX at fair value'), 'FX Forward': ('1500', 'Derivatives and FX at fair value'),
              'FX Swap': ('1500', 'Derivatives and FX at fair value'), 'Interest Rate Swap': ('1500', 'Derivatives and FX at fair value'),
              'Cross-Currency Swap': ('1500', 'Derivatives and FX at fair value'), 'Bond': ('1200', 'Trading securities at fair value'),
              'Repo': ('1300', 'Repo and reverse repo at fair value'), 'Future': ('1400', 'Margin with clearing houses')}
PL_ACCOUNT = {'Repo': ('4200', 'Net interest income, repo')}
DEFAULT_PL = ('4100', 'Trading revenue')
FXT = ('4150', 'FX translation')


class Engine:
    def __init__(self, pricer, trades):
        self.p, self.T = pricer, trades
        self._v = {}
        self._fp = {}

    def fut_px(self, f, d):
        k = (f.code, d)
        if k not in self._fp:
            self._fp[k] = self.p.future_price(f, self.p.mkt(d))
        return self._fp[k]

    def state(self, t, d, curve_date=None):
        """(mtm by ccy, cash balance by ccy) on d. curve_date: value with that day's curves rolled to d."""
        key = (t['trade_id'], d, curve_date)
        if key in self._v:
            return self._v[key]
        if t['trade_date'] > d:
            r = ({}, {})
        elif t['product'] == 'Future':
            f, n = t['future'], t['contracts']
            px = self.fut_px(f, min(d, f.last_trade)) if curve_date is None else self.fut_px(f, curve_date)
            r = ({}, {f.ccy: (px - t['rate']) * f.point_value * n})
        else:
            m = self.p.mkt(curve_date or d, d if curve_date else None)
            mtm = self.p.pv(t['flows'], m)
            cash = {}
            mk = self.p.mkt(d)
            for fl in t['flows']:
                if t['trade_date'] <= fl.pay <= d:
                    cash[fl.ccy] = cash.get(fl.ccy, 0.0) + self.p.amount(fl, mk)
            r = (mtm, cash)
        self._v[key] = r
        return r

    def cash_at(self, t, s):
        """Settled cash by currency from the trade date to s (futures: variation margin received to s)."""
        if t['trade_date'] > s:
            return {}
        if t['product'] == 'Future':
            f, n = t['future'], t['contracts']
            return {f.ccy: (self.fut_px(f, min(s, f.last_trade)) - t['rate']) * f.point_value * n}
        mk, out = self.p.mkt(s), {}
        for fl in t['flows']:
            if t['trade_date'] <= fl.pay <= s:
                out[fl.ccy] = out.get(fl.ccy, 0.0) + self.p.amount(fl, mk)
        return out

    def sweep(self, t, d):
        """Month-end FX sweep: at the close of each month-end business day, the trade's settled non-USD cash is sold to Treasury
        for USD at that day's spot. Returns the swept position by currency on d: minus the swept amount in each currency, plus
        the USD received. The nostro cash is not moved (the sweep is internal, account 1095)."""
        key = ('sweep', t['trade_id'], d)
        if key in self._v:
            return self._v[key]
        out, done = {}, {}
        for s in MONTH_ENDS:
            if s > d:
                break
            if s < t['trade_date']:
                continue
            spot = self.p.mkt(s)
            for c, v in self.cash_at(t, s).items():
                if c == 'USD':
                    continue
                amt = v - done.get(c, 0.0)                   # cash in c not swept yet
                if abs(amt) < 0.005:
                    continue
                done[c] = v
                out[c] = out.get(c, 0.0) - amt
                out['USD'] = out.get('USD', 0.0) + amt * spot.usd_per(c)
        self._v[key] = out
        return out

    def value(self, t, d, curve_date=None):
        mtm, cash = self.state(t, d, curve_date)
        out = dict(mtm)
        for c, v in list(cash.items()) + list(self.sweep(t, d).items()):
            out[c] = out.get(c, 0.0) + v
        return out

    def usd(self, by_ccy, d):
        m = self.p.mkt(d)
        return sum(v * m.usd_per(c) for c, v in by_ccy.items())

    def pnl(self, t, p, d):
        """P&L in USD from p to d (p None or before the trade date: since inception)."""
        vd = self.usd(self.value(t, d), d)
        vp = self.usd(self.value(t, p), p) if (p is not None and t['trade_date'] <= p) else 0.0
        return vd - vp

    def attribution(self, t, p, d):
        total = self.pnl(t, p, d)
        if t['trade_date'] > d:
            return dict(new=0.0, carry=0.0, rates_prices=0.0, fx=0.0, total=0.0)
        if t['trade_date'] == d or p is None or t['trade_date'] > p:
            return dict(new=total, carry=0.0, rates_prices=0.0, fx=0.0, total=total)
        mp, md = self.p.mkt(p), self.p.mkt(d)
        vp, vd, vr = self.value(t, p), self.value(t, d), self.value(t, d, curve_date=p)
        carry = rates = fx = 0.0
        for c in set(vp) | set(vd) | set(vr):
            sp, sd = mp.usd_per(c), md.usd_per(c)
            carry += (vr.get(c, 0.0) - vp.get(c, 0.0)) * sp
            rates += (vd.get(c, 0.0) - vr.get(c, 0.0)) * sp
            fx += vd.get(c, 0.0) * (sd - sp)
        return dict(new=0.0, carry=carry, rates_prices=rates, fx=fx, total=total)

    def postings(self, t, p, d, seq, target=None, prev=None):
        """Journal lines for trade t from close p to close d. With target (the day's P&L rounded to the cent), the cent left
        over from rounding each line goes to the largest P&L line and its balancing line, so the ledger ties to the flash."""
        out = self._postings(t, p, d, seq, prev)
        if target is None or not out:
            return out
        plines = [r for r in out if r['account'].startswith('4')]
        if not plines:
            return out
        resid = round(target + sum(r['amount_usd'] for r in plines), 2)      # P&L = minus the sum of the P&L lines
        if resid:
            big = max(plines, key=lambda r: abs(r['amount_usd']))
            other = next(r for r in out if r['posting_id'] == big['posting_id'] and r is not big)
            big['amount_usd'] = round(big['amount_usd'] - resid, 2)
            other['amount_usd'] = round(other['amount_usd'] + resid, 2)
        return out

    def _postings(self, t, p, d, seq, prev=None):
        """prev: (engine, trade) holding the balances at p when they were booked on other terms (an amended trade)."""
        pe, pt = prev or (self, t)
        if t['trade_date'] > d:
            return []
        existed = p is not None and t['trade_date'] <= p
        md = self.p.mkt(d)
        mp = self.p.mkt(p) if existed else None
        bs = BS_ACCOUNT[t['product']]
        pl = PL_ACCOUNT.get(t['product'], DEFAULT_PL)
        mtm_d, cash_d = self.state(t, d)
        mtm_p, cash_p = pe.state(pt, p) if existed else ({}, {})
        out = []

        def pair(pid, dr, cr, ccy, txn, usd, desc):
            if abs(usd) < 0.005 and abs(txn) < 0.005:
                return
            for acct, sgn in ((dr, 1), (cr, -1)):
                u, x = round(sgn * usd, 2), round(sgn * txn, 2)
                out.append(dict(posting_id=pid, date=d, book=t['book'], trade_id=t['trade_id'], account=acct[0], account_name=acct[1],
                                dr_cr='Dr' if (u > 0 or (u == 0 and x > 0)) else 'Cr', ccy=ccy, amount_txn=x, amount_usd=u, description=desc))

        sw_d = self.sweep(t, d)
        sw_p = pe.sweep(pt, p) if existed else {}
        k = 0
        for c in sorted(set(mtm_d) | set(mtm_p) | set(cash_d) | set(cash_p) | set(sw_d) | set(sw_p)):
            s = md.usd_per(c)
            nostro = ('1010-' + c, 'Nostro ' + c)
            swacct = ('1095-' + c, 'FX sweep with Treasury ' + c)
            dsw = sw_d.get(c, 0.0) - sw_p.get(c, 0.0)
            cash = cash_d.get(c, 0.0) - cash_p.get(c, 0.0)
            reval = mtm_d.get(c, 0.0) - mtm_p.get(c, 0.0) + cash
            k += 1
            pid = f'GL{d:%y%m%d}-{seq:05d}-{k}'
            if t['product'] == 'Future':
                pair(pid + 'R', bs, pl, c, cash, cash * s, 'Futures variation margin')
                pair(pid + 'S', nostro, bs, c, cash, cash * s, 'Variation margin settled')
            else:
                pair(pid + 'S', nostro, bs, c, cash, cash * s, 'Settlement of trade cash flows')
                pair(pid + 'R', bs, pl, c, reval, reval * s, 'Revaluation at fair value' if existed else 'Initial recognition at fair value')
            if existed and c != 'USD':
                ds = s - mp.usd_per(c)
                pair(pid + 'T', bs, FXT, c, 0.0, mtm_p.get(c, 0.0) * ds, 'FX translation, balance sheet')
                pair(pid + 'N', nostro, FXT, c, 0.0, cash_p.get(c, 0.0) * ds, 'FX translation, cash balance')
                pair(pid + 'X', swacct, FXT, c, 0.0, sw_p.get(c, 0.0) * ds, 'FX translation, swept balance')
            pair(pid + 'W', swacct, FXT, c, dsw, dsw * s, 'Month-end FX sweep to USD')
        return out
