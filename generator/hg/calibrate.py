"""Solve the anchor-date factors so that 28 Oct 2026 reproduces the Atlas trades:
EUR/USD 3M swap points mid +39 (near 30 Oct 2026, far 29 Jan 2027) at spot 1.11705,
Term SOFR 3M fixing 4.05% on 28 Oct 2026, and the Kingbird amortizing swap at 4.50% mid."""
from datetime import date
from .market import MarketHistory, F_ANCHOR, fixing, ANCHOR
from .pricing import Pricer
from .instruments import swap_leg

NEAR, FAR = date(2026, 10, 30), date(2027, 1, 29)


def kingbird_legs(rate=4.50):
    notionals = [150_000_000 - 7_500_000 * i for i in range(20)]
    fx, _ = swap_leg(+1, 'USD', 150e6, 'FIXED', date(2026, 10, 30), date(2031, 10, 30), 3, 'ACT/360', rate=rate,
                     notionals=notionals, leg='fixed', roll_day=30)
    fl, _ = swap_leg(-1, 'USD', 150e6, 'TERM', date(2026, 10, 30), date(2031, 10, 30), 3, 'ACT/360', index='TSOFR3M',
                     fix_lag=2, notionals=notionals, leg='float', roll_day=30)
    return fx, fl


def _solve(f, lo, hi, target, it=60):
    flo = f(lo) - target
    for _ in range(it):
        mid = (lo + hi) / 2
        fm = f(mid) - target
        if (fm > 0) == (flo > 0):
            lo, flo = mid, fm
        else:
            hi = mid
    return (lo + hi) / 2


def build():
    ov = dict(F_ANCHOR)
    tb = {}

    def hist_for(eur_s, usd_c, tsofr_b):
        o = dict(ov)
        o['EUR'] = (ov['EUR'][0], eur_s, ov['EUR'][2])
        o['USD'] = (ov['USD'][0], ov['USD'][1], usd_c)
        return MarketHistory(anchor_overrides=o, term_basis={'TSOFR3M': tsofr_b})

    eur_s = ov['EUR'][1]

    # 2-3. USD curvature for the 4.50% par, with the Term SOFR basis re-solved each time for 4.05%
    def tsofr_basis(usd_c):
        h = hist_for(eur_s, usd_c, 0.0)
        return 4.05 - fixing(h, 'TSOFR3M', ANCHOR)

    def par(usd_c):
        b = tsofr_basis(usd_c)
        h = hist_for(eur_s, usd_c, b)
        p = Pricer(h)
        m = p.mkt(ANCHOR)
        fx, fl = kingbird_legs(1.0)
        ann = sum(p.amount(f, m) * p.df(f, m) for f in fx)   # PV of 1% fixed
        flt = -sum(p.amount(f, m) * p.df(f, m) for f in fl)
        return flt / ann
    usd_c = _solve(par, -3.0, 3.0, 4.50)

    # EUR slope for +39 points, with the final USD curve (the par above does not depend on EUR)
    def pts(es):
        m = hist_for(es, usd_c, 0.10).at(ANCHOR)
        return (m.fx_forward('EURUSD', FAR) - m.fx_forward('EURUSD', NEAR)) * 1e4
    eur_s = _solve(pts, -3.0, 2.0, 39.0)
    b = tsofr_basis(usd_c)
    h = hist_for(eur_s, usd_c, b)
    h.calibration = {'EUR_slope': eur_s, 'USD_curvature': usd_c, 'TSOFR3M_basis': b,
                     'check_points': pts(eur_s), 'check_par': par(usd_c), 'check_tsofr': fixing(h, 'TSOFR3M', ANCHOR)}
    return h
