"""Business day calendars and date helpers for the Hargrove Bank demo data.
USNY follows the Federal Reserve K.8 schedule; CATO the Payments Canada bank holidays; NYSE, TARGET and England come from
the python `holidays` package. Checked for 2025 to 2027 against the published lists."""
from datetime import date, timedelta
from functools import lru_cache
import holidays

YEARS = range(2025, 2060)


def _fed(years):
    """Federal Reserve Banks (Fedwire, USD settlement), per the K.8 schedule: a Sunday holiday moves to Monday,
    a Saturday holiday is not moved (the Reserve Banks are open on the Friday before)."""
    out = set()
    for d in holidays.US(years=years, observed=False).keys():
        if d.weekday() == 6:
            out.add(d + timedelta(days=1))
        elif d.weekday() < 5:
            out.add(d)
    return out


def _monday_on_or_after(d):
    return d + timedelta(days=(7 - d.weekday()) % 7)


def _payments_canada(years):
    """Canadian bank holidays when Lynx and ACSS are closed (Payments Canada schedule, as published by the banks):
    regional days such as Family Day, Easter Monday and the Civic Holiday are business days for payments."""
    from dateutil.easter import easter
    out = set()
    for y in years:
        for d in (date(y, 1, 1), date(y, 7, 1), date(y, 9, 30), date(y, 11, 11)):
            out.add(d if d.weekday() < 5 else _monday_on_or_after(d))
        out.add(easter(y) - timedelta(days=2))                                    # Good Friday
        may24 = date(y, 5, 24)
        out.add(may24 - timedelta(days=may24.weekday()))                          # Victoria Day, Monday on or before May 24
        out.add(_monday_on_or_after(date(y, 9, 1)))                               # Labour Day
        out.add(_monday_on_or_after(date(y, 10, 1)) + timedelta(days=7))          # Thanksgiving, second Monday of October
        xmas = date(y, 12, 25)                                                    # Christmas and Boxing Day, moved past the weekend
        days, d = [], xmas
        while len(days) < 2:
            if d.weekday() < 5:
                days.append(d)
            d += timedelta(days=1)
        out.update(days)
    return out


@lru_cache(None)
def _hol(cal):
    if cal == 'USNY':   # Federal Reserve Banks, USD payments
        return _fed(YEARS)
    if cal == 'NYSE':   # exchange days, for futures
        return set(holidays.financial_holidays('NYSE', years=YEARS).keys())
    if cal == 'TARGET':
        return set(holidays.financial_holidays('XECB', years=YEARS).keys())
    if cal == 'GBLO':
        return set(holidays.UK(subdiv='ENG', years=YEARS).keys())
    if cal == 'CATO':   # CAD payments
        return _payments_canada(YEARS)
    raise KeyError(cal)


CCY_CAL = {'USD': 'USNY', 'EUR': 'TARGET', 'GBP': 'GBLO', 'CAD': 'CATO'}


def is_bd(d, cals):
    if d.weekday() >= 5:
        return False
    return all(d not in _hol(c) for c in cals)


def adjust(d, cals, rule='MF'):
    if rule == 'NONE':
        return d
    if rule == 'F' or rule == 'MF':
        x = d
        while not is_bd(x, cals):
            x += timedelta(days=1)
        if rule == 'MF' and x.month != d.month:
            x = d
            while not is_bd(x, cals):
                x -= timedelta(days=1)
        return x
    if rule == 'P':
        x = d
        while not is_bd(x, cals):
            x -= timedelta(days=1)
        return x
    raise ValueError(rule)


def add_bd(d, n, cals):
    x = d
    step = 1 if n >= 0 else -1
    k = 0
    while k < abs(n):
        x += timedelta(days=step)
        if is_bd(x, cals):
            k += 1
    return x


def bdays(start, end, cals):
    """Business days start <= d <= end."""
    out, x = [], start
    while x <= end:
        if is_bd(x, cals):
            out.append(x)
        x += timedelta(days=1)
    return out


def add_months(d, m):
    y, mo = divmod(d.month - 1 + m, 12)
    y += d.year
    mo += 1
    import calendar
    last = calendar.monthrange(y, mo)[1]
    return date(y, mo, min(d.day, last))


def third_wednesday(y, m):
    d = date(y, m, 15)
    while d.weekday() != 2:
        d += timedelta(days=1)
    return d


def fx_spot_date(trade_date, pair):
    """T+2 on both currency calendars, T+1 for USD/CAD."""
    c1, c2 = pair[:3], pair[3:]
    cals = [CCY_CAL[c1], CCY_CAL[c2], 'USNY']
    lag = 1 if pair == 'USDCAD' else 2
    return add_bd(trade_date, lag, cals)
