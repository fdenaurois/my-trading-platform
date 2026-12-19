"""Trade screens in the Atlas trade-screen format (the JSON the Atlas renderer reads), built from the generator's
trades, flows, valuations and downstream records. One rich template for Treasury trades, one generic template
for the other products. Tags: s stated in the trade, d derived (hover for the formula), i illustrative."""
import math
from datetime import date
from .market import Market
from .refdata import SECURITIES, COUNTERPARTIES, ENTITIES, BOOKS, HARGROVE_LEI
from .engine import OBS, BASES, DAILY

CP = {c['cpty_id']: c for c in COUNTERPARTIES}
BK = {b['book_id']: b for b in BOOKS}
EN = {e['entity_id']: e for e in ENTITIES}
FAMILY = {'FX Spot': 'FX', 'FX Forward': 'FX', 'FX Swap': 'FX', 'Interest Rate Swap': 'Rates', 'Cross-Currency Swap': 'Rates',
          'Bond': 'Bonds', 'Future': 'Futures', 'Repo': 'Repo'}
TPL = {'FX Spot': 'fxcash', 'FX Forward': 'fxcash', 'FX Swap': 'fxcash', 'Interest Rate Swap': 'swap', 'Cross-Currency Swap': 'xccy',
       'Bond': 'bond', 'Future': 'future', 'Repo': 'repo'}
CUSIP = {'US9999T10N16': '9999T10N1'}


def md(d):
    return d.strftime('%m/%d/%y') if d else ''


def num(x, dp=2):
    return f'{abs(x):,.{dp}f}'


def usd(x, dp=2):
    return ('-' if x < 0 else '') + f'USD {abs(x):,.{dp}f}'


def amt(ccy, x, dp=2):
    return ('-' if x < 0 else '') + f'{ccy} {abs(x):,.{dp}f}'


def p32(px):
    """Price in 32nds: 99.84375 -> 99-27, a half 32nd as +, smaller fractions as decimals of a 32nd (103-15.75)."""
    whole = math.floor(px)
    x = (px - whole) * 32
    if abs(x * 2 - round(x * 2)) > 1e-9:          # not on the 64th grid
        return f'{whole}-{x:05.2f}'.rstrip('0').rstrip('.')
    n64 = round(x * 2)
    if n64 == 64:
        whole, n64 = whole + 1, 0
    return f'{whole}-{n64 // 2:02d}' + ('+' if n64 % 2 else '')


def bumped_dv01_bond(p, b, d, face, sign):
    """USD change in value of the position for a 1 bp parallel fall in USD rates."""
    out = []
    for sh in (0.0, -0.0001):
        m = Market(p.h, d)
        m.ois[b.ccy].shift = sh
        out.append(sum(f.amount * p.df(f, m) for f in b.flows_after(b.settle_date(d), face, sign)))
    return out[1] - out[0]


def bumped_dv01_future(p, fut, d, n):
    out = []
    for sh in (0.0, -0.0001):
        m = Market(p.h, d)
        m.ois[fut.ccy].shift = sh
        out.append(p.future_price(fut, m, exact=True))
    return (out[1] - out[0]) * fut.point_value * n


class Screens:
    def __init__(self, pricer, engine, trades, flows_df, pay_df, conf_df, rep_df):
        self.p, self.E, self.T = pricer, engine, trades
        self.TI = {t['trade_id']: t for t in trades}
        self.flows, self.pay, self.conf, self.rep = flows_df, pay_df, conf_df, rep_df

    # ---- shared pieces
    def valuation_block(self, t):
        E, rows = self.E, []
        mtm, cash = E.state(t, OBS)
        rows.append(['Mark-to-market', usd(E.usd(mtm, OBS)), 'd', 'present value of the remaining flows at the 12/15/26 close'])
        if cash:
            rows.append(['Settled cash, by currency', ', '.join(amt(c, v) for c, v in sorted(cash.items())), 'd', 'cash the trade has paid or received since the trade date, kept in its currency'])
        prev = DAILY[DAILY.index(OBS) - 1]
        for lab, base in (('Day', prev), ('Month to date', BASES['MTD']), ('Quarter to date', BASES['QTD']), ('Year to date', BASES['YTD'])):
            rows.append([f'P&L, {lab.lower()}', usd(E.pnl(t, base, OBS)), 'd', f'value at 12/15/26 less value at {md(base) if t["trade_date"] <= base else "the trade date (traded after " + md(base) + ")"}, in USD'])
        rows.append(['P&L on the trade date', usd(E.pnl(t, None, t['trade_date'])), 'd', 'value at the trade-date close: the margin against the mid'])
        return {'h': 'Valuation at 12/15/26 close', 'rows': rows}

    def flows_table(self, t):
        f = self.flows[self.flows.trade_id == t['trade_id']].sort_values('pay_date')
        rows, rd = [], []
        for r in f.itertuples(index=False):
            has = isinstance(r.period_start, date) and isinstance(r.period_end, date)
            acc = f'{md(r.period_start)} to {md(r.period_end)}' if has else ''
            days = (r.period_end - r.period_start).days if acc else ''
            leg = {'fixed': f'Fixed {r.rate_pct:.5g}%' if r.rate_pct == r.rate_pct else 'Fixed', 'ois': f'{r.index} compounded', 'term': f'{r.index}',
                   'notional': 'Notional exchange', 'coupon': 'Coupon', 'principal': 'Principal', 'settlement': 'Purchase settlement',
                   'repo': 'Repo cash'}.get(r.kind, r.kind)
            if isinstance(r.leg, str) and r.leg and r.leg not in ('bond', 'cash'):
                leg = f'{r.leg.upper() if len(r.leg) <= 3 else r.leg.capitalize()}: {leg}'
            rate = f'{r.rate_pct:.4f}%' if (r.kind in ('ois', 'term') and r.rate_pct == r.rate_pct) else ''
            rows.append([md(r.pay_date), leg, acc, str(days), rate, r.ccy, num(r.amount), r.state])
            rd.append('+' if r.amount > 0 else '-')
        return {'dirs': [None, None, None, None, None, None, '*', None], 'rdirs': rd, 'legs': 1, 'left': [1, 2, 7],
                'cols': ['Pay date', 'Leg', 'Accrual', 'Days', 'Rate', 'Ccy', 'Amount', 'State'], 'rows': rows}

    def pay_rows(self, t, persp):
        cp = CP[t['cpty_id']]['name']
        out = []
        for r in self.pay[self.pay.trade_id == t['trade_id']].itertuples(index=False):
            rec = r.amount > 0
            out.append([f'{"Hargrove receives" if rec else "Hargrove pays"} {r.kind}', r.rail, f'{r.ccy} {abs(r.amount):,.2f}', md(r.value_date),
                        f'UETR {r.uetr}', f'{cp} → Hargrove' if rec else f'Hargrove → {cp}', ['+', '-'] if rec else ['-', '+'], ''])
        return out

    def report_rows(self, t):
        rows = []
        for r in self.rep[self.rep.trade_id == t['trade_id']].itertuples(index=False):
            rows.append([f'{r.repository}', f'{r.regime}, {r.action}, accepted', f'{r.submitted_at:%m/%d/%y %H:%M}, deadline {md(r.deadline)}', f'UTI {r.uti}'])
        return rows

    def parties(self, t):
        bk = BK[t['book']]; en = EN[bk['entity_id']]; cp = CP[t['cpty_id']]
        rows = [['Bank, booking entity', en['name'], HARGROVE_LEI, en['bic']], ['Book', f'{t["book"]}, {bk["desk"]} desk, {bk["cost_center"]}', '', ''],
                ['Counterparty', cp['name'], cp['lei'], cp['bic']]]
        if t.get('executing_cpty'):
            ex = CP[t['executing_cpty']]
            rows.append(['Executing broker or dealer', ex['name'], ex['lei'], ex['bic']])
        if cp.get('manager'):
            rows.append(['Investment manager', cp['manager'], '', ''])
        if cp.get('custodian'):
            rows.append(['Custodian', cp['custodian'], '', ''])
        if t.get('cleared_at'):
            rows.append(['Clearing house', t['cleared_at'], '', ''])
        return rows

    # ---- Treasury template
    def treasury(self, t):
        b = SECURITIES[t['security_id']]
        td, sd, face, side = t['trade_date'], t['value_date'], t['notional'], t['side']
        cp = CP[t['cpty_id']]
        px = t['rate']
        m = self.p.mkt(td)
        mid = self.p.bond_clean(b, m, sd)
        y = self.p.bond_yield(b, px, sd)
        ym = self.p.bond_yield(b, mid, sd)
        prv, nxt = b.prev_next(sd)
        acc = b.accrued(sd)
        principal, accrued = face * px / 100, face * acc / 100
        net = principal + accrued
        margin = (mid - px) * face / 100 * side
        dv01 = bumped_dv01_bond(self.p, b, OBS, face, side)
        hedge = next((x for x in self.T if x.get('note', '').endswith(t['trade_id'])), None)
        persp = ['Hargrove Bank', cp['name']]
        verb = ('Buy', 'Sell') if side > 0 else ('Sell', 'Buy')
        trade = {
            'tpl': 'bond', 'sub': 'Secondary', 'view': 'dealer',
            'name': f'UST 5% 11/15/2036, USD {face:,.0f} {"bought from" if side > 0 else "sold to"} a client at {p32(px)}',
            'status': f'Settled {md(sd)}' if sd <= OBS else f'Settles {md(sd)}',
            'persp': persp,
            'side': [f'{verb[0]} USD {face:,.0f} at {p32(px)}', f'{verb[1]} USD {face:,.0f} at {p32(px)}'],
            'head': [['Face', f'USD {face:,.0f}'], ['Traded', f'{md(td)} {t["trade_time"]} ET'], ['Venue', t['channel']],
                     ['Settlement', f'{md(sd)}, Fedwire Securities DVP'], ['Book', t['book']]],
            'blocks': [
                {'h': 'Security', 'rows': [['Issue', 'US Treasury Note 5% due 11/15/2036', 's', ''], ['CUSIP', CUSIP[b.sec_id], 's', ''],
                                           ['Coupon', '5%, semiannual May 15 and Nov 15', 's', ''], ['Maturity', md(b.maturity), 's', ''],
                                           ['Day count', 'Actual/Actual', 's', ''], ['Quotation', 'Price in 32nds, yield to maturity', 's', '']]},
                {'h': 'Price', 'rows': [['Mid at the trade-date close', f'{p32(mid)} = {mid:.6f}', 'i', f'model price from the Treasury curve, yield {ym:.3f}%'],
                                        ['Client price', f'{p32(px)} = {px:.6f}', 's', '2/32 below mid, rounded down to the 64th'],
                                        ['Yield', f'{y:.3f}%', 'd', 'street convention, semiannual'],
                                        ['Desk margin', usd(margin), 'd', f'{face:,.0f} × ({mid:.6f} − {px:.6f}) / 100'],
                                        ['Trade date', md(td), 's', ''], ['Settlement date', md(sd), 'd', 'T+1, New York business days']]},
                {'h': 'Amounts', 'rows': [['Face', f'USD {face:,.0f}', 's', ''],
                                          ['Principal', usd(principal), 'd', f'{face:,.0f} × {px:.6f} / 100'],
                                          ['Accrued interest', f'{usd(accrued)}, {(sd - prv).days} of {(nxt - prv).days} days', 'd',
                                           f'{face:,.0f} × 5% / 2 × {(sd - prv).days}/{(nxt - prv).days}'],
                                          ['Net amount', usd(net), 'd', 'principal + accrued']]},
                self.valuation_block(t),
            ],
            'ids': [['Trade ID', t['trade_id']], ['CUSIP', CUSIP[b.sec_id]], ['ISIN', b.sec_id], ['TRACE control', 'HRGSGV' + t['trade_id'][-4:]],
                    ['CTM confirmation', f'HRGV-CNF-{t["trade_id"][-6:]}'], ['Fedwire Securities ref', f'HRGV{sd:%Y%m%d}SEC{t["trade_id"][-4:]}']],
            'flows': self.flows_table(t),
            'flownote': 'Coupons the Treasury pays the holder, then the face; the first line is the purchase settling DVP.',
            'risk': [['Position after the trade', [f'Long USD {face:,.0f} of the 10-year', f'Short USD {face:,.0f}'] if side > 0 else [f'Short USD {face:,.0f}', f'Long USD {face:,.0f}'], 's', ''],
                     ['DV01 at 12/15/26', usd(dv01), 'd', 'value change for a 1 bp fall in USD rates, curves bumped in parallel'],
                     ['Hedge', f'{hedge["trade_id"]}: {abs(hedge["contracts"])} {hedge["contract"]} {"short" if hedge["contracts"] < 0 else "long"}, DV01 {usd(bumped_dv01_future(self.p, hedge["future"], OBS, hedge["contracts"]))}' if hedge else 'none', 's' if hedge else 'i',
                      '10-year note futures sold at the same time' if hedge else ''],
                     ['Desk margin', usd(margin), 'd', 'against the mid at the trade-date close'],
                     ['Settlement risk', 'None, DVP on Fedwire Securities', 's', '']],
            'settle': [['Securities leg', 'Fedwire Securities, type 2000 DVP', f'USD {net:,.2f} against {face:,.0f} face', md(sd), f'Sender ref HRGV{sd:%Y%m%d}SEC{t["trade_id"][-4:]}']],
            'report': [['FINRA TRACE', f'Treasury {"purchase from" if side > 0 else "sale to"} a customer, {face:,.0f} at {px:.6f}', f'{md(td)}, within 60 minutes', 'TRACE control HRGSGV' + t['trade_id'][-4:]]],
            'docs': [['Chat', f'{cp["name"]} offers {face / 1e6:,.0f}mm of the 10-year', ''], ['Ticket', f'Booked in {t["book"]} at {p32(px)}', ''],
                     ['Allocation and affirmation', 'DTCC CTM', ''], ['TRACE report', 'FIX 35=AE to FINRA', ''], ['DVP transfer', 'Fedwire Securities', '']],
        }
        conf = self.conf[self.conf.trade_id == t['trade_id']]
        c0 = conf.iloc[0] if len(conf) else None
        life = [[f'{md(td)} {t["trade_time"]}', '1', 'Client offers the bond', 'Client → Bank', []],
                [f'{md(td)} {t["trade_time"]}', '2', f'Done at {p32(px)}', 'Bank → Client', []],
                [f'{md(td)}', '3', f'Booked in {t["book"]}; futures hedge {hedge["trade_id"] if hedge else ""}', 'Bank', []],
                [f'{c0.matched_at:%m/%d/%y %H:%M}' if c0 is not None else md(td), '4', f'Affirmed: {c0.method}' if c0 is not None else 'Affirmed', 'Client → Bank', []],
                [md(td), '5', 'TRACE report', 'Bank → FINRA', []],
                [md(sd), '6', f'DVP settlement, USD {net:,.2f}', 'Fedwire Securities', []],
                ['daily', '7', 'Marked to market, P&L by book', 'Bank', []],
                [md(next(c for c in b.coupon_dates() if c > OBS)), '8', 'Next coupon', 'Treasury → Bank', []]]
        return {'trades': [trade], 'pay': self.pay_rows(t, trade['persp']), 'life': life, 'parties': self.parties(t) + [
            ['Settlement', 'Fedwire Securities Service', '', 'FRNYUS33'], ['Issuer', 'US Treasury, Bureau of the Fiscal Service', '', '']], 'refs': {}}

    # ---- generic template
    def generic(self, t):
        cp = CP[t['cpty_id']]
        prod = t['product']
        persp = ['Hargrove Bank', cp['name']]
        d = t.get('direction', '')
        other = d.replace('Hargrove', cp['name']).replace(' buys ', ' sells ').replace(' sells EUR far', ' buys EUR far')
        terms = [['Product', prod, 's', ''], ['Direction', d, 's', '']]
        for k, lab in (('pair', 'Currency pair'), ('ccy', 'Currency'), ('notional', 'Notional or quantity'), ('ccy2', 'Second currency'),
                       ('notional2', 'Second amount'), ('near_rate', 'Near or initial rate'), ('rate', 'Rate or price'), ('index', 'Index'),
                       ('value_date', 'Value or effective date'), ('maturity', 'Maturity or far date'), ('security', 'Instrument'),
                       ('contract', 'Contract'), ('collateral', 'Collateral'), ('cleared_at', 'Cleared at')):
            v = t.get(k)
            if v in (None, '') or (isinstance(v, float) and v != v):
                continue
            if isinstance(v, date):
                v = md(v)
            elif isinstance(v, float) and k in ('notional', 'notional2'):
                v = f'{v:,.2f}'
            terms.append([lab, str(v), 's', ''])
        pricing = [['Margin', t.get('margin', ''), 's', ''], ['Channel', t.get('channel', ''), 's', ''],
                   ['Trade date', f'{md(t["trade_date"])} {t["trade_time"]} ET', 's', '']]
        if t.get('linked_trade'):
            pricing.append(['Linked trade', t['linked_trade'], 's', ''])
        if t.get('source'):
            pricing.append(['Source', t['source'], 's', ''])
        trade = {'tpl': TPL[prod], 'sub': prod, 'view': 'dealer', 'name': f'{prod}, {t["trade_id"]}, {cp["name"]}',
                 'status': 'Live' if (prod == 'Future' and OBS <= t['maturity']) or any(f.pay > OBS for f in t['flows']) else 'Matured',
                 'persp': persp, 'side': [d, other or d],
                 'head': [['Notional', f'{t.get("ccy", "")} {abs(t["notional"]):,.0f}' if prod != 'Future' else f'{t["contracts"]} contracts'],
                          ['Traded', f'{md(t["trade_date"])} {t["trade_time"]} ET'], ['Book', t['book']]],
                 'blocks': [{'h': 'Terms', 'rows': terms}, {'h': 'Trade', 'rows': pricing}, self.valuation_block(t)],
                 'ids': [['Trade ID', t['trade_id']]] + ([['UTI', t['uti']]] if t.get('uti') else []),
                 'flows': self.flows_table(t) if t['flows'] else None,
                 'risk': [], 'settle': [], 'report': self.report_rows(t), 'docs': []}
        life = [[md(t['trade_date']), '1', 'Trade done and booked', 'Client → Bank', []]]
        for r in self.conf[self.conf.trade_id == t['trade_id']].itertuples(index=False):
            life.append([f'{r.matched_at:%m/%d/%y %H:%M}', '2', f'Confirmed: {r.method}', 'Bank ↔ Counterparty', []])
        for r in self.rep[self.rep.trade_id == t['trade_id']].itertuples(index=False):
            life.append([f'{r.submitted_at:%m/%d/%y %H:%M}', '3', f'Reported to {r.repository}', 'Bank → Trade repository', []])
        life.append(['daily', '4', 'Marked to market, P&L by book', 'Bank', []])
        return {'trades': [trade], 'pay': self.pay_rows(t, persp), 'life': life, 'parties': self.parties(t), 'refs': {}}

    def build(self):
        out = {}
        for t in self.T:
            if t['product'] == 'Bond' and SECURITIES[t['security_id']].issuer_key == 'UST':
                out[t['trade_id']] = self.treasury(t)
            else:
                out[t['trade_id']] = self.generic(t)
        return out
