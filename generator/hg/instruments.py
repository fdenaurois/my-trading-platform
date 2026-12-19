"""Day counts, schedules and the cash flows of each product, from Hargrove Bank's side
(positive = Hargrove receives). Every trade except futures reduces to a list of flows."""
from dataclasses import dataclass, field
from datetime import date
from typing import Optional
from .calendars import adjust, add_bd, add_months, CCY_CAL, is_bd, bdays


def yf(dc, a, b, ref_start=None, ref_end=None, freq=None):
    if dc == 'ACT/360':
        return (b - a).days / 360.0
    if dc == 'ACT/365F':
        return (b - a).days / 365.0
    if dc == '30/360':
        d1, d2 = min(a.day, 30), b.day
        if d1 == 30 and d2 == 31:
            d2 = 30
        return ((b.year - a.year) * 360 + (b.month - a.month) * 30 + (d2 - d1)) / 360.0
    if dc == 'ACT/ACT':  # ICMA, within a regular period
        return (b - a).days / ((ref_end - ref_start).days * freq)
    raise ValueError(dc)


@dataclass
class Flow:
    pay: date
    ccy: str
    amount: Optional[float] = None          # known amount, or None when projected
    kind: str = 'fixed'                     # fixed, ois, term, notional, coupon, principal, settlement, repo, premium, fee, upfront
    curve: tuple = ('OIS',)                 # ('OIS',), ('OISX',) cross-currency basis, ('GOVT', spread), ('REPO',)
    leg: str = ''
    # projected coupon fields
    notional: float = 0.0
    start: Optional[date] = None
    end: Optional[date] = None
    dc: str = 'ACT/360'
    index: str = ''
    spread: float = 0.0                     # percent
    fixing_date: Optional[date] = None
    sign: int = 1
    fixed_rate: float = 0.0                 # percent


def additional_flow(pay, ccy, amount, kind='premium', leg=None, curve=('OIS',)):
    """Additional trade cash flow (e.g. swap upfront premium, structuring/termination fee)."""
    return Flow(pay, ccy, round(float(amount), 2), kind, curve, leg or kind)


def schedule(effective, maturity, months, cals, bdc='MF', pay_lag=0, roll_day=None):
    """Backward-generated periods: list of (adj_start, adj_end, pay, unadj_start, unadj_end)."""
    ends, k = [], 0
    while True:
        e = add_months(maturity, -months * k)
        if roll_day:
            import calendar
            e = e.replace(day=min(roll_day, calendar.monthrange(e.year, e.month)[1]))
        if e <= effective:
            break
        ends.append(e)
        k += 1
    ends = sorted(ends)
    starts = [effective] + ends[:-1]
    out = []
    for s, e in zip(starts, ends):
        a_s = adjust(s, cals, bdc) if s != effective else s
        a_e = adjust(e, cals, bdc)
        pay = add_bd(a_e, pay_lag, cals) if pay_lag else a_e
        out.append((a_s, a_e, pay, s, e))
    return out


def swap_leg(sign, ccy, notional, kind, effective, maturity, months, dc, rate=0.0, index='', spread=0.0,
             pay_lag=0, fix_lag=0, notionals=None, xccy=False, exchange=False, leg='', roll_day=None):
    """kind: FIXED, OIS (compounded in arrears) or TERM (set in advance). notionals: per-period amortizing list."""
    cals = [CCY_CAL[ccy]] + (['USNY'] if xccy and ccy != 'USD' else [])
    per = schedule(effective, maturity, months, cals, 'MF', pay_lag, roll_day)
    curve = ('OISX',) if (xccy and ccy != 'USD') else ('OIS',)
    flows = []
    for i, (s, e, pay, _, _) in enumerate(per):
        n = notionals[i] if notionals else notional
        if kind == 'FIXED':
            amt = sign * n * rate / 100 * yf(dc, s, e)
            flows.append(Flow(pay, ccy, round(amt, 2), 'fixed', curve, leg, n, s, e, dc, '', 0.0, None, sign, rate))
        else:
            fd = add_bd(s, -fix_lag, cals) if kind == 'TERM' else None
            flows.append(Flow(pay, ccy, None, kind.lower(), curve, leg, n, s, e, dc, index, spread, fd, sign))
    if exchange:
        first, last = per[0][0], per[-1][2]
        flows.insert(0, Flow(first, ccy, -sign * notional, 'notional', curve, leg))
        flows.append(Flow(last, ccy, sign * notional, 'notional', curve, leg))
    elif notionals:
        pass
    return flows, per


def fx_flows(pair, buy_base_amount, rate, value_date, leg=''):
    """Hargrove buys buy_base_amount of the base currency (negative = sells) at rate, quote per base."""
    base, quote = pair[:3], pair[3:]
    return [Flow(value_date, base, round(buy_base_amount, 2), 'principal', ('OIS',), leg),
            Flow(value_date, quote, round(-buy_base_amount * rate, 2), 'principal', ('OIS',), leg)]


@dataclass
class Bond:
    sec_id: str
    name: str
    issuer: str
    ccy: str
    coupon: float          # percent
    freq: int
    dc: str
    maturity: date
    first_coupon_ref: date  # any coupon date, to anchor the schedule
    settle_lag: int
    issuer_key: str

    def coupon_dates(self):
        m = 12 // self.freq
        out, k = [], 0
        while True:
            d = add_months(self.maturity, -m * k)
            if d.year < 2015:
                break
            out.append(d)
            k += 1
        return sorted(out)

    def prev_next(self, d):
        cds = self.coupon_dates()
        nxt = next(c for c in cds if c > d)
        prv = add_months(nxt, -12 // self.freq)
        return prv, nxt

    def accrued(self, s):
        prv, nxt = self.prev_next(s)
        if self.dc == '30/360':
            return self.coupon / self.freq * yf('30/360', prv, s) * self.freq
        return self.coupon / self.freq * (s - prv).days / (nxt - prv).days

    def flows_after(self, d, face, sign):
        cal = [CCY_CAL[self.ccy]]
        out = []
        for c in self.coupon_dates():
            if c <= d:
                continue
            pay = adjust(c, cal, 'F')
            out.append(Flow(pay, self.ccy, round(sign * face * self.coupon / 100 / self.freq, 2), 'coupon', ('GOVT', self.issuer_key), 'bond'))
            if c == self.maturity:
                out.append(Flow(pay, self.ccy, round(sign * face, 2), 'principal', ('GOVT', self.issuer_key), 'bond'))
        return out

    def settle_date(self, trade_date):
        return add_bd(trade_date, self.settle_lag, [CCY_CAL[self.ccy]])


@dataclass
class Future:
    code: str
    name: str
    exchange: str
    ccy: str
    kind: str              # BOND or STIR
    point_value: float     # per 1.00 price point, per contract
    last_trade: date
    notional_maturity: Optional[date] = None   # BOND: the notional 6% bond
    coupon_freq: int = 2
    ref_start: Optional[date] = None           # STIR: reference period
    ref_end: Optional[date] = None
    rate_index: str = ''
    tick: float = 0.0                          # minimum price fluctuation; 0 uses the default rule in Pricer.tick
