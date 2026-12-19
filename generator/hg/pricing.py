"""Valuation of flows and futures. One method per product, used by both the risk P&L and the ledger."""
import math
from datetime import date, timedelta
from functools import lru_cache
from .calendars import CCY_CAL, is_bd, add_months
from .market import Market, fixing, INDEX, START, REPO_SPREAD, ISSUER_SPREAD, yf365
from .instruments import yf

ON_BASE = {'SOFR': 360.0, 'ESTR': 360.0, 'SONIA': 365.0, 'CORRA': 365.0}
TERM_CCY = {'TSOFR3M': 'USD', 'EURIBOR3M': 'EUR', 'EURIBOR6M': 'EUR'}


class Pricer:
    def __init__(self, hist):
        self.h = hist
        self._fix = {}
        self._mk = {}

    def mkt(self, curve_date, asof=None):
        k = (curve_date, asof)
        if k not in self._mk:
            self._mk[k] = Market(self.h, curve_date, asof)
        return self._mk[k]

    def fix(self, index, d):
        k = (index, d)
        if k not in self._fix:
            v = fixing(self.h, index, d) if d >= START else None
            if v is None and d < START:
                v = fixing(self.h, index, self._first_bd(index))
            self._fix[k] = v
        return self._fix[k]

    def _first_bd(self, index):
        ccy = INDEX.get(index) or TERM_CCY[index]
        d = START
        while not is_bd(d, [CCY_CAL[ccy]]):
            d += timedelta(days=1)
        return d

    # ---- coupon amounts
    def ois_rate(self, f, m):
        """Effective compounded rate (decimal) for an OIS period, realized fixings before m.d, forward after."""
        ccy = INDEX[f.index]
        base = ON_BASE[f.index]
        cal = [CCY_CAL[ccy]]
        v = m.d
        comp = 1.0
        x = f.start
        realized_end = min(v, f.end)
        while x < realized_end:
            if is_bd(x, cal):
                nxt = x + timedelta(days=1)
                while not is_bd(nxt, cal):
                    nxt += timedelta(days=1)
                n = (min(nxt, f.end) - x).days
                r = self.fix(f.index, x)
                comp *= 1 + r / 100 * n / base
                x = nxt
            else:
                x += timedelta(days=1)
        if f.end > v:
            a = max(v, f.start)
            comp *= m.df(ccy, a) / m.df(ccy, f.end)
        return (comp - 1) * base / (f.end - f.start).days

    def amount(self, f, m):
        if f.amount is not None:
            return f.amount
        if f.kind == 'ois':
            r = self.ois_rate(f, m)
        elif f.kind == 'term':
            ccy = TERM_CCY[f.index]
            if f.fixing_date <= m.d:
                r = self.fix(f.index, f.fixing_date) / 100
            else:
                dcb = 360.0
                r = m.fwd_simple(ccy, f.start, f.end, dcb) + m.h.term_basis[f.index] / 100
        else:
            raise ValueError(f.kind)
        return round(f.sign * f.notional * (r + f.spread / 100) * yf(f.dc, f.start, f.end), 2)

    def df(self, f, m):
        t = yf365(m.d, f.pay)
        if t <= 0:
            return 1.0
        if f.curve[0] == 'OIS':
            return m.df(f.ccy, f.pay)
        if f.curve[0] == 'OISX':
            return m.df(f.ccy, f.pay, basis=True)
        if f.curve[0] == 'GOVT':
            return math.exp(-(m.govt_zero(f.ccy, t, ISSUER_SPREAD[f.curve[1]] / 100 * 100) + m.issuer_adj(f.curve[1])) * t)
        if f.curve[0] == 'REPO':
            return math.exp(-(m.zero(f.ccy, t) + REPO_SPREAD[f.ccy] / 100) * t)
        raise ValueError(f.curve)

    def pv(self, flows, m):
        """PV by currency of the flows paid after m.d."""
        out = {}
        for f in flows:
            if f.pay > m.d:
                out[f.ccy] = out.get(f.ccy, 0.0) + self.amount(f, m) * self.df(f, m)
        return out

    def cash(self, flows, after, upto, m):
        """Flows paid in (after, upto], amounts as known at m (m.d >= upto)."""
        out = {}
        for f in flows:
            if after < f.pay <= upto:
                out[f.ccy] = out.get(f.ccy, 0.0) + self.amount(f, m)
        return out

    # ---- bonds
    def bond_dirty(self, bond, m, settle):
        """Dirty price per 100 for settlement on `settle`, forward from m.d."""
        flows = bond.flows_after(settle, 1e6, 1)          # on a 1m face: coupons rounded to the cent, as paid, then per 100
        pv = sum(f.amount * self.df(f, m) for f in flows) / 1e4
        from .instruments import Flow
        dfs = self.df(Flow(settle, bond.ccy, 0, curve=('GOVT', bond.issuer_key)), m)
        return pv / dfs

    def bond_clean(self, bond, m, settle):
        return self.bond_dirty(bond, m, settle) - bond.accrued(settle)

    def bond_yield(self, bond, clean, settle):
        dirty = clean + bond.accrued(settle)
        cds = [c for c in bond.coupon_dates() if c > settle]
        cpn = bond.coupon / bond.freq
        prv, nxt = bond.prev_next(settle)
        w = (nxt - settle).days / (nxt - prv).days
        lo, hi = -0.05, 0.30
        for _ in range(100):
            y = (lo + hi) / 2
            pv = sum((cpn + (100 if i == len(cds) - 1 else 0)) / (1 + y / bond.freq) ** (i + w) for i in range(len(cds)))
            if pv > dirty:
                lo = y
            else:
                hi = y
        return y * 100

    # ---- futures
    @staticmethod
    def tick(fut, d):
        """Minimum price fluctuation. CBOT 10-Year T-Note: 1/2 of 1/32. Eurex Euro-Bund: 0.01. CME SR3: 0.0025 within four
        months of the last trading day, 0.005 before."""
        if fut.tick:
            return fut.tick
        if fut.kind == 'BOND':
            return 1 / 64 if fut.ccy == 'USD' else 0.01
        from .calendars import add_months
        return 0.0025 if add_months(d, 4) >= fut.last_trade else 0.005

    def future_price(self, fut, m, exact=False):
        ov = getattr(self.h, 'fut_override', {}).get((fut.code, m.curve_date))    # an approved settlement price override (service)
        if ov is not None and not exact:
            return ov
        return self._future_price(fut, m, exact)

    def _future_price(self, fut, m, exact=False):
        """Settlement price on the exchange tick grid; exact=True gives the model price (for sensitivities)."""
        px = self._future_model(fut, m)
        if exact:
            return px
        tk = self.tick(fut, m.d)
        return round(round(px / tk) * tk, 7)

    def _future_model(self, fut, m):
        if fut.kind == 'BOND':
            from .instruments import Bond
            nb = Bond('NOTIONAL', 'notional 6%', fut.code, fut.ccy, 6.0, fut.coupon_freq, 'ACT/ACT',
                      fut.notional_maturity, fut.notional_maturity, 0, 'UST' if fut.ccy == 'USD' else 'DBR')
            from datetime import date as _d
            dlv = fut.ref_start
            return self.bond_clean(nb, m, dlv)
        if fut.kind == 'STIR':
            from .instruments import Flow
            f = Flow(fut.ref_end, fut.ccy, None, 'ois', ('OIS',), '', 1.0, fut.ref_start, fut.ref_end,
                     'ACT/360', fut.rate_index, 0.0, None, 1)
            r = self.ois_rate(f, m) if fut.rate_index in INDEX else None
            if r is None:
                r = m.fwd_simple(fut.ccy, fut.ref_start, fut.ref_end, 360.0) + m.h.term_basis[fut.rate_index] / 100
            return 100 - r * 100
        raise ValueError(fut.kind)
