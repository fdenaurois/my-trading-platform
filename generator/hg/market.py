"""Synthetic market for the Hargrove Bank demo. Illustrative, not market data.

Each currency's overnight-index (OIS) zero curve is a three-factor Nelson-Siegel curve,
z(t) = L + S*g(t) + C*(g(t) - exp(-t/tau)), g(t) = (1 - exp(-t/tau)) / (t/tau), continuous, Act/365F.
The factors and the FX spots follow random walks over weekdays from 1 Dec 2025 to 15 Dec 2026,
bridged so that 28 Oct 2026 reproduces the two Atlas trades (EUR/USD 3M mid +39 points at 1.11705
spot; Term SOFR 3M fixing 4.05%; the amortizing swap at 4.50% mid, solved in calibrate.py)."""
import math
from datetime import date, timedelta
import numpy as np
import pandas as pd
from .calendars import is_bd, CCY_CAL, add_bd

SEED = 20261215
START, END, ANCHOR = date(2025, 12, 1), date(2026, 12, 15), date(2026, 10, 28)
TAU = 2.0
CCYS = ['USD', 'EUR', 'GBP', 'CAD']
PAIRS = ['EURUSD', 'GBPUSD', 'USDCAD']
INDEX = {'SOFR': 'USD', 'ESTR': 'EUR', 'SONIA': 'GBP', 'CORRA': 'CAD'}
ON_INDEX = {v: k for k, v in INDEX.items()}

# factor start and anchor values in percent (L, S, C)
F_START = {'USD': (4.55, -0.60, 0.20), 'EUR': (2.85, -0.95, 0.10), 'GBP': (4.35, -0.35, 0.20), 'CAD': (3.25, -0.95, 0.20)}
F_ANCHOR = {'USD': (4.75, -0.83, 0.30), 'EUR': (3.00, -0.47, 0.00), 'GBP': (4.30, -0.50, 0.20), 'CAD': (3.40, -0.85, 0.20)}
F_VOL = (0.035, 0.030, 0.030)
FX_START = {'EURUSD': 1.1720, 'GBPUSD': 1.3410, 'USDCAD': 1.3790}
FX_ANCHOR = {'EURUSD': 1.11705, 'GBPUSD': 1.3150, 'USDCAD': 1.3700}
FX_VOL = 0.0035
FX_END = {'EURUSD': 1.1040, 'GBPUSD': 1.3120, 'USDCAD': 1.3760}
F_END_DELTA = {'USD': (-0.05, 0.03, 0.0), 'EUR': (0.05, 0.02, 0.0), 'GBP': (-0.05, 0.02, 0.0), 'CAD': (0.03, 0.0, 0.0)}
# spreads in percent
TERM_BASIS = {'TSOFR3M': 0.10, 'EURIBOR3M': 0.10, 'EURIBOR6M': 0.18}   # TSOFR3M re-solved in calibrate.py
XCCY_BASIS = {'EUR': -0.18, 'GBP': -0.08, 'CAD': -0.10}                  # on the non-USD leg
REPO_SPREAD = {'USD': -0.02, 'EUR': -0.10}
GOVT_SPREAD = {'USD': lambda t: min(0.02 + 0.03 * t, 0.35), 'EUR': lambda t: -0.12 + 0.012 * t}
ISSUER_SPREAD = {'UST': 0.0, 'DBR': 0.0, 'FRTR': 0.45, 'CORP_USD_A': 1.05, 'CORP_EUR_A': 0.95}


def weekdays(a, b):
    out, x = [], a
    while x <= b:
        if x.weekday() < 5:
            out.append(x)
        x += timedelta(days=1)
    return out


DAYS = weekdays(START, END)
_IDX = {d: i for i, d in enumerate(DAYS)}


def _bridge(rng, x0, target, vol, n, ia, log=False, end=None):
    """Random walk from x0, pinned to `target` at index ia and, when given, to `end` at the last index."""
    inc = rng.normal(0.0, vol, n - 1)
    path = np.concatenate([[0.0], np.cumsum(inc)])
    if log:
        x0, target = math.log(x0), math.log(target)
        end = math.log(end) if end is not None else None
    path = x0 + path
    gap = target - path[ia]
    w = np.minimum(np.arange(n) / ia, 1.0)
    path = path + gap * w
    if end is not None and ia < n - 1:
        gap2 = end - path[-1]
        w2 = np.clip((np.arange(n) - ia) / (n - 1 - ia), 0.0, 1.0)
        path = path + gap2 * w2
    return np.exp(path) if log else path


class MarketHistory:
    """Daily factor and FX paths. Factors can be overridden at the anchor by calibrate.py."""

    def __init__(self, anchor_overrides=None, term_basis=None):
        rng = np.random.default_rng(SEED)
        n, ia = len(DAYS), _IDX[ANCHOR]
        self.fac = {}
        anchors = dict(F_ANCHOR)
        if anchor_overrides:
            anchors.update(anchor_overrides)
        for c in CCYS:
            cols = []
            for k in range(3):
                cols.append(_bridge(rng, F_START[c][k], anchors[c][k], F_VOL[k], n, ia, end=anchors[c][k] + F_END_DELTA[c][k]))
            self.fac[c] = np.vstack(cols).T  # n x 3, percent
        self.fx = {p: _bridge(rng, FX_START[p], FX_ANCHOR[p], FX_VOL, n, ia, log=True, end=FX_END[p]) for p in PAIRS}
        self.noise = {ix: rng.normal(0.0, 0.006, n) for ix in INDEX}   # percent, on the overnight fixings
        self.term_basis = dict(TERM_BASIS)
        if term_basis:
            self.term_basis.update(term_basis)

    def at(self, d):
        return Market(self, d)


class Curve:
    def __init__(self, L, S, C, shift=0.0):
        self.L, self.S, self.C, self.shift = L / 100, S / 100, C / 100, shift / 100
        self.bump = None          # optional function of t (years), added to the zero rate: key-rate sensitivities
        self.base_bump = None     # optional function of t (years): an approved market data override of this close (service recalculation)

    def zero(self, t):
        t = max(t, 1e-6)
        x = t / TAU
        g = (1 - math.exp(-x)) / x
        return (self.L + self.S * g + self.C * (g - math.exp(-x)) + self.shift + (self.bump(t) if self.bump else 0.0)
                + (self.base_bump(t) if self.base_bump else 0.0))

    def df(self, t):
        return math.exp(-self.zero(t) * t) if t > 0 else 1.0


def yf365(a, b):
    return (b - a).days / 365.0


class Market:
    def __init__(self, hist, d, asof=None):
        self.h, self.d, self.curve_date = hist, (asof or d), d
        i = _IDX.get(d)
        if i is None:
            raise KeyError(f'no market on {d}')
        self.i = i
        self.ois = {c: Curve(*hist.fac[c][i]) for c in CCYS}
        for c in CCYS:                      # overrides of this close (set by the service on a copy of the history; none in the base)
            fb = getattr(hist, 'curve_bumps', {}).get((c, i))
            if fb:
                self.ois[c].base_bump = fb

    def issuer_adj(self, key):
        """Extra spread (decimal) on one issuer's bonds at this close: a bond price override, solved by the service."""
        return getattr(self.h, 'bond_adj', {}).get((key, self.i), 0.0)

    # ---- curves
    def df(self, ccy, when, basis=False):
        t = yf365(self.d, when)
        if t <= 0:
            return 1.0
        z = self.ois[ccy].zero(t) + ((XCCY_BASIS.get(ccy, 0.0) / 100) if basis else 0.0)
        return math.exp(-z * t)

    def zero(self, ccy, t):
        return self.ois[ccy].zero(t)

    def govt_zero(self, ccy, t, issuer_spread=0.0):
        gb = getattr(self.h, 'govt_bumps', {}).get((ccy, self.i))
        return self.ois[ccy].zero(t) + (GOVT_SPREAD[ccy](t) + issuer_spread) / 100 + (gb(t) if gb else 0.0)

    def fwd_simple(self, ccy, a, b, dc=360.0):
        """Simple forward rate between dates a and b from the OIS curve, on Act/dc."""
        if a < self.d:
            a = self.d
        if b <= a:
            return self.on_rate(ccy)
        return (self.df(ccy, a) / self.df(ccy, b) - 1) * dc / (b - a).days

    def on_rate(self, ccy):
        return self.ois[ccy].zero(1 / 365)

    # ---- fx
    def spot(self, pair):
        if pair in self.h.fx:
            return float(self.h.fx[pair][self.i])
        if pair == 'EURGBP':
            return self.spot('EURUSD') / self.spot('GBPUSD')
        if pair[3:] == 'USD' and pair[:3] == 'CAD':
            return 1 / self.spot('USDCAD')
        raise KeyError(pair)

    def usd_per(self, ccy):
        return {'USD': 1.0, 'EUR': self.spot('EURUSD'), 'GBP': self.spot('GBPUSD'), 'CAD': 1 / self.spot('USDCAD')}[ccy]

    def fx_forward(self, pair, when):
        base, quote = pair[:3], pair[3:]
        return self.spot(pair) * self.df(base, when) / self.df(quote, when)


def fixing(hist, index, d):
    """Published fixing (percent) for business day d. None if d is not a business day of the index."""
    ov = getattr(hist, 'fix_override', None)
    if ov and (index, d) in ov:
        return ov[(index, d)]
    src = getattr(hist, 'fix_source', None)        # a copy of the history with overrides keeps the published fixings
    if src:
        return src(index, d)
    if index in INDEX:
        ccy = INDEX[index]
        if not is_bd(d, [CCY_CAL[ccy]]) or d not in _IDX:
            return None
        m = hist.at(d)
        return round(m.on_rate(ccy) * 100 + hist.noise[index][_IDX[d]], 4)
    ccy, months = {'TSOFR3M': ('USD', 3), 'EURIBOR3M': ('EUR', 3), 'EURIBOR6M': ('EUR', 6)}[index]
    if d not in _IDX or not is_bd(d, [CCY_CAL[ccy]]):
        return None
    m = hist.at(d)
    from .calendars import add_months
    s = add_bd(d, 2, [CCY_CAL[ccy]]) if ccy == 'EUR' else d
    e = add_months(s, months)
    return round(m.fwd_simple(ccy, s, e) * 100 + hist.term_basis[index], 5)
