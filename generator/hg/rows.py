"""Row builders shared by the base build (build_base.py) and the live trade feed (app/hgapp/ops_feed.py).

Each function turns one generator trade (the dictionary layout of sample_trades.py and bulk.py, with its Flow objects)
into the rows of the base tables, so a trade booked on the live day looks exactly like a trade of the base.

  product_id(t)                          product registry id (fi-ust, fx-swap, ...)
  price_display(t), instrument(t)        blotter strings
  legs_of(t)                             rows of `legs`
  sec_trade(t, p, E, T)                  row of `security_trades` (bonds and futures), None otherwise
  dv01(t, d, p)                          parallel DV01 in USD at close d (`risk`)
  trade_rows(t, p, E, T, products, pid)  (row of `trades`, rows of `legs`, row of `security_trades` or None)
  trade_messages(MB, t)                  the per-trade messages.Builder calls, in the order Builder.build() makes them
"""
import json, re
from datetime import date
from .refdata import SECURITIES, COUNTERPARTIES, BOOKS
from .screens import p32, FAMILY
from .engine import OBS
from .market import Market

CP = {c['cpty_id']: c for c in COUNTERPARTIES}
BK = {b['book_id']: b for b in BOOKS}
FX = ('FX Spot', 'FX Forward', 'FX Swap')
SWAPS = ('Interest Rate Swap', 'Cross-Currency Swap')


def product_id(t):
    pr = t['product']
    if pr == 'Bond':
        k = SECURITIES[t['security_id']].issuer_key
        return {'UST': 'fi-ust', 'DBR': 'fi-govt-eu', 'FRTR': 'fi-govt-eu', 'CORP_EUR_A': 'fi-corp-eu'}.get(k, 'fi-corp-us')
    if pr == 'Future':
        f = t['future']
        if f.kind == 'STIR':
            return 'fut-stir-us' if f.ccy == 'USD' else 'fut-stir-eu'
        return 'fut-bond-us' if f.ccy == 'USD' else 'fut-bond-eu'
    return {'FX Spot': 'fx-spot', 'FX Forward': 'fx-forward', 'FX Swap': 'fx-swap', 'Interest Rate Swap': 'rates-irs',
            'Cross-Currency Swap': 'rates-xccy', 'Repo': 'mm-repo'}[pr]


def price_display(t):
    r = t['rate']
    pr = t['product']
    if pr in ('FX Spot', 'FX Forward'):
        return f'{r:.5f}'
    if pr == 'FX Swap':
        return f'{t["near_rate"]:.5f} / {r:.5f}'
    if pr == 'Interest Rate Swap':
        return f'{r:.5f}%'
    if pr == 'Cross-Currency Swap':
        return f'{r * 100:+.1f} bp'
    if pr == 'Bond':
        return p32(r) if SECURITIES[t['security_id']].issuer_key == 'UST' else f'{r:.4f}'
    if pr == 'Future':
        f = t['future']
        if f.kind == 'BOND' and f.ccy == 'USD':
            return p32(r)
        return f'{r:.2f}' if f.kind == 'BOND' else f'{r:.4f}'
    return f'{r:.4f}%'


FIRST_PERSON = {'buys': 'buy', 'sells': 'sell', 'receives': 'receive', 'pays': 'pay', 'lends': 'lend', 'borrows': 'borrow', 'exchanges': 'exchange'}


def we(direction):
    """'Hargrove buys EUR near, sells EUR far' -> 'Buy EUR near, sell EUR far' (the bank's action, no subject)."""
    if not direction or not direction.startswith('Hargrove '):
        return direction
    s = re.sub(r'\b(buys|sells|receives|pays|lends|borrows|exchanges)\b', lambda m: FIRST_PERSON[m.group(1)], direction[len('Hargrove '):])
    return s[:1].upper() + s[1:]


def pair_label(pair):
    """EURUSD -> EUR-USD, for display."""
    return f'{pair[:3]}-{pair[3:]}' if pair and len(pair) == 6 else (pair or '')


def instrument(t):
    pr = t['product']
    if pr in ('Interest Rate Swap', 'Cross-Currency Swap'):
        return f'{t.get("index", "")} {t["ccy"]} {t["maturity"].year - t["value_date"].year}Y'
    if pr == 'Repo':
        return f'{t["ccy"]} repo {t["value_date"]:%m/%d/%y} to {t["maturity"]:%m/%d/%y}'
    if pr == 'Bond':
        return SECURITIES[t['security_id']].name
    if pr == 'Future':
        return f'{t["contract"]}, {t["future"].name}'
    return pair_label(t.get('pair', ''))


# ---------------- legs, inferred from the flows each trade was built with
EXTRA_KINDS = {'premium', 'fee', 'upfront'}


def legs_of(t):
    out = []
    pr = t['product']
    core = [f for f in t['flows'] if f.kind not in EXTRA_KINDS]
    if pr in ('Interest Rate Swap', 'Cross-Currency Swap'):
        names = []
        for f in core:
            if f.leg not in names:
                names.append(f.leg)
        for i, ln in enumerate(names, 1):
            fl = [f for f in core if f.leg == ln and f.start]
            if not fl:
                continue
            ex = [f for f in core if f.leg == ln and f.kind == 'notional']
            f0 = fl[0]
            months = round((fl[0].end - fl[0].start).days / 30.4) if len(fl) == 1 else round((fl[1].end - fl[1].start).days / 30.4)
            nots = [f.notional for f in fl]
            out.append(dict(trade_id=t['trade_id'], leg_no=i, leg_name=ln, leg_type={'fixed': 'Fixed', 'ois': 'Floating, compounded in arrears',
                                                                                      'term': 'Floating, set in advance'}[f0.kind],
                            pay_receive='Receive' if f0.sign > 0 else 'Pay', ccy=f0.ccy, notional=f0.notional,
                            amortizing=len(set(nots)) > 1, notional_schedule=json.dumps(nots) if len(set(nots)) > 1 else None,
                            fixed_rate_pct=f0.fixed_rate if f0.kind == 'fixed' else None, index=f0.index or None,
                            spread_pct=f0.spread or None, frequency_months=months, day_count=f0.dc, effective=fl[0].start, maturity=fl[-1].end,
                            payment_lag_days=(fl[0].pay - fl[0].end).days if fl[0].pay > fl[0].end else 0,
                            fixing_lag='2 business days' if f0.kind == 'term' else None, notional_exchange=bool(ex), value_date=None, rate=None))
    elif pr in ('FX Spot', 'FX Forward', 'FX Swap'):
        names = []
        for f in core:
            if (f.leg or 'single') not in names:
                names.append(f.leg or 'single')
        for i, ln in enumerate(names, 1):
            fl = [f for f in core if (f.leg or 'single') == ln]
            base = next(f for f in fl if f.ccy == t['pair'][:3]); quote = next(f for f in fl if f.ccy == t['pair'][3:])
            out.append(dict(trade_id=t['trade_id'], leg_no=i, leg_name=ln, leg_type='Currency exchange',
                            pay_receive=f'Buy {base.ccy}' if base.amount > 0 else f'Sell {base.ccy}', ccy=base.ccy, notional=abs(base.amount),
                            amortizing=False, notional_schedule=None, fixed_rate_pct=None, index=None, spread_pct=None, frequency_months=None,
                            day_count=None, effective=None, maturity=None, payment_lag_days=None, fixing_lag=None, notional_exchange=False,
                            value_date=base.pay, rate=round(abs(quote.amount / base.amount), 6)))
    elif pr == 'Repo':
        for i, f in enumerate(core, 1):
            out.append(dict(trade_id=t['trade_id'], leg_no=i, leg_name='start' if i == 1 else 'end', leg_type='Cash',
                            pay_receive='Receive' if f.amount > 0 else 'Pay', ccy=f.ccy, notional=abs(f.amount), amortizing=False,
                            notional_schedule=None, fixed_rate_pct=t['rate'], index=None, spread_pct=None, frequency_months=None,
                            day_count='ACT/360', effective=t['value_date'], maturity=t['maturity'], payment_lag_days=None, fixing_lag=None,
                            notional_exchange=False, value_date=f.pay, rate=None))
    return out


# ---------------- security trades (bonds and futures)
def sec_trade(t, p, E, T):
    if t['product'] == 'Bond':
        b = SECURITIES[t['security_id']]
        sd, face, side, px = t['value_date'], t['notional'], t['side'], t['rate']
        m = p.mkt(t['trade_date'])
        mid = p.bond_clean(b, m, sd)
        prv, nxt = b.prev_next(sd)
        acc = b.accrued(sd)
        return dict(trade_id=t['trade_id'], kind='Bond', security_id=b.sec_id, contract=None, side='Buy' if side > 0 else 'Sell',
                    quantity=face, quantity_unit='face', price=px, price_display=price_display(t), yield_pct=round(p.bond_yield(b, px, sd), 5),
                    mid_price_at_trade=round(mid, 6), mid_yield_at_trade=round(p.bond_yield(b, mid, sd), 5),
                    accrued_per_100=round(acc, 8), accrued_days=(sd - prv).days, period_days=(nxt - prv).days,
                    principal=round(face * px / 100, 2), accrued_amount=round(face * acc / 100, 2),
                    net_amount=round(face * (px + acc) / 100, 2), settle_date=sd, desk_margin_usd=round(E.pnl(t, None, t['trade_date']), 2),
                    hedge_trade_id=next((x['trade_id'] for x in T if x.get('linked_trade') == t['trade_id'] or x.get('note', '').endswith(t['trade_id'])), None))
    if t['product'] == 'Future':
        f = t['future']
        return dict(trade_id=t['trade_id'], kind='Future', security_id=None, contract=f.code, side='Buy' if t['contracts'] > 0 else 'Sell',
                    quantity=abs(t['contracts']), quantity_unit='contracts', price=t['rate'], price_display=price_display(t), yield_pct=None,
                    mid_price_at_trade=t['rate'], mid_yield_at_trade=None, accrued_per_100=None, accrued_days=None, period_days=None,
                    principal=None, accrued_amount=None, net_amount=None, settle_date=None, desk_margin_usd=0.0,
                    hedge_trade_id=None)
    return None


def dv01(t, d, p):
    if t['trade_date'] > d:
        return None
    vals = []
    for sh in (0.0, -0.0001):
        m = Market(p.h, d)
        for c in m.ois:
            m.ois[c].shift = sh
        if t['product'] == 'Future':
            vals.append(p.future_price(t['future'], m, exact=True) * t['future'].point_value * t['contracts'] * m.usd_per(t['ccy']))
        else:
            vals.append(sum(v * m.usd_per(c) for c, v in p.pv(t['flows'], m).items()))
    return round(vals[1] - vals[0], 2)


def _iso(v):
    return v.isoformat() if isinstance(v, date) else v


def trade_rows(t, p, E, T, products, pid=None):
    """Row of `trades`, rows of `legs` and the `security_trades` row (or None) for one trade, as the base holds them.
    products: the product registry rows (product_id, atlas_template)."""
    pid = pid or product_id(t)
    terms = {k: _iso(v) for k, v in t.items() if k not in ('flows', 'future') and not callable(v)}
    terms['product_id'] = pid
    terms['atlas_template'] = next(x['atlas_template'] for x in products if x['product_id'] == pid)
    lg = legs_of(t)
    terms['legs'] = [{k: _iso(v) for k, v in l.items() if k != 'trade_id'} for l in lg]
    st = sec_trade(t, p, E, T)
    if st:
        terms['security_trade'] = {k: _iso(v) for k, v in st.items() if k != 'trade_id'}
    live = (t['product'] == 'Future' and OBS <= t['maturity']) or any(f.pay > OBS for f in t['flows'])
    row = dict(
        trade_id=t['trade_id'], version=1, uti=t.get('uti') or None, product_id=pid, product=t['product'],
        family=FAMILY[t['product']], book=t['book'], desk=BK[t['book']]['desk'], entity_id=BK[t['book']]['entity_id'],
        cpty_id=t['cpty_id'], cpty_name=CP[t['cpty_id']]['name'], executing_cpty_id=t.get('executing_cpty') or None,
        cleared_at=t.get('cleared_at') or None, trade_date=t['trade_date'], trade_time=t['trade_time'], direction=we(t.get('direction')),
        ccy=t['ccy'], notional=float(t['contracts'] if t['product'] == 'Future' else t['notional']),
        ccy2=t.get('ccy2') or None, notional2=t.get('notional2') or None, rate=float(t['rate']), near_rate=t.get('near_rate'),
        price_display=price_display(t), instrument=instrument(t), index_name=t.get('index') or None, value_date=t['value_date'],
        maturity=t['maturity'], security_id=t.get('security_id') or None, contract=t.get('contract') or None,
        collateral=t.get('collateral') or None, margin_desc=t.get('margin'), channel=t.get('channel'),
        linked_trade_id=t.get('linked_trade') or (t.get('note', '').replace('hedge of ', '') if t.get('note', '').startswith('hedge of') else None),
        source=t.get('source') or 'generator, sample', status_at_obs='Live' if live else 'Matured',
        day_one_pnl_usd=round(E.pnl(t, None, t['trade_date']), 2),
        terms_json=json.dumps(terms, default=str))
    return row, lg, st


def trade_messages(MB, t):
    """The messages of one trade at booking: CDM execution, confirmations (both ways) or clearing, regulatory and bond
    trade reports. Same calls and order as messages.Builder.build() makes for each trade (payments, statements and margin
    calls are built for the whole book there)."""
    MB.cdm(t)
    if t['product'] in FX:
        MB.fx_confirmations(t)
    elif t['product'] in SWAPS:
        MB.swap_confirmations(t)
    elif t['product'] in ('Bond', 'Repo'):
        MB.securities(t)
    elif t['product'] == 'Future':
        MB.futures(t)
    if t['product'] in FX + SWAPS:
        MB.regulatory(t)
    if t['product'] == 'Bond':
        MB.bond_reporting(t)
