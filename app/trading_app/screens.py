"""Trade screens in the Atlas trade-screen format, built on request from the working tables.

Everything shown comes from the database rows (trades, legs, security_trades, flows, payments, confirmations,
trade_reports, blotter_values, valuations_by_ccy, risk, reference tables), so an amendment made through the service
shows on the next open. Valuations, P&L, risk and postings follow an amendment of trades.rate or .notional and of market data (ops_recalc.py); other derived amounts show what each table holds.
Tags: s stated in the trade, d derived (hover for the formula), i illustrative."""
import math, json, re
from . import live
from datetime import date, datetime

RAIL = {'USD': 'Fedwire Funds', 'EUR': 'T2 (TARGET)', 'GBP': 'CHAPS', 'CAD': 'Lynx'}

TPL = {'fx-spot': 'fxcash', 'fx-forward': 'fxcash', 'fx-swap': 'fxcash', 'rates-irs': 'swap', 'rates-xccy': 'xccy',
       'fut-bond-us': 'future', 'fut-bond-eu': 'future', 'fut-stir-us': 'future', 'mm-repo': 'repo'}

# conventions per bond market
BOND_MKT = {
    'UST': dict(quote='32nds', label='Price in 32nds, yield to maturity', settle='Fedwire Securities, DVP', rail='Fedwire Securities, type 2000 DVP',
                csd='Fedwire Securities Service', csd_bic='FRNYUS33', report='FINRA TRACE', report_what='Treasury', affirm='DTCC CTM',
                lag='T+1, New York business days', yield_conv='street convention, semiannual'),
    'DBR': dict(quote='decimal', label='Price in decimals, yield to maturity', settle='Clearstream Banking Frankfurt, T2S DVP', rail='T2S DVP, Clearstream Banking Frankfurt',
                csd='Clearstream Banking AG', csd_bic='DAKVDEFF', report='UK MiFIR transaction report (ARM)', report_what='Bund', affirm='DTCC CTM',
                lag='T+2, TARGET business days', yield_conv='ICMA, annual'),
    'FRTR': dict(quote='decimal', label='Price in decimals, yield to maturity', settle='Euroclear France, T2S DVP', rail='T2S DVP, Euroclear France',
                 csd='Euroclear France', csd_bic='SICVFRPP', report='UK MiFIR transaction report (ARM)', report_what='OAT', affirm='DTCC CTM',
                 lag='T+2, TARGET business days', yield_conv='ICMA, annual'),
    'CORP_EUR_A': dict(quote='decimal', label='Price in decimals, spread to Bunds', settle='Euroclear Bank, DVP', rail='Euroclear Bank DVP',
                       csd='Euroclear Bank', csd_bic='MGTCBEBE', report='UK MiFIR transaction report (ARM)', report_what='Corporate bond', affirm='DTCC CTM',
                       lag='T+2, TARGET business days', yield_conv='ICMA, annual'),
    'CORP_USD_A': dict(quote='decimal', label='Price in decimals, spread to Treasuries', settle='DTC, DVP', rail='DTC DVP',
                       csd='The Depository Trust Company', csd_bic='DTCYUS33', report='FINRA TRACE', report_what='Corporate bond', affirm='DTCC CTM',
                       lag='T+1, New York business days', yield_conv='street convention, semiannual'),
}


def md(d):
    if d is None or (isinstance(d, float) and d != d):
        return ''
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    return d.strftime('%m/%d/%y')


def nn(v):
    return v is not None and not (isinstance(v, float) and v != v) and v != ''


def num(x, dp=2):
    return f'{abs(x):,.{dp}f}'


def usd(x, dp=2):
    return amt('USD', x, dp)


def amt(ccy, x, dp=2):
    if not nn(x):
        return ''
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


SWAP_WORDS = {'buys': 'sells', 'sells': 'buys', 'pays': 'receives', 'receives': 'pays', 'lends': 'borrows', 'borrows': 'lends',
              'repo': 'reverse repo', 'reverse repo': 'repo'}
THIRD = {'buy': 'buys', 'sell': 'sells', 'receive': 'receives', 'pay': 'pays', 'lend': 'lends', 'borrow': 'borrows', 'exchange': 'exchanges'}


def third(direction):
    """'We buy EUR near, sell EUR far' -> 'buys EUR near, sells EUR far' (the bank's side, after its name in the header)."""
    s = re.sub(r'^(We|Hargrove) ', '', direction or '')
    s = s[:1].lower() + s[1:]
    return re.sub(r'\b(buy|sell|receive|pay|lend|borrow|exchange)\b', lambda m: THIRD[m.group(1)], s)


def mirror(direction, name):
    """The counterparty's side of 'We buy EUR near, sell EUR far': 'sells EUR near, buys EUR far'."""
    s = third(direction)
    return re.sub(r'\b(reverse repo|repo|buys|sells|pays|receives|lends|borrows)\b', lambda m: SWAP_WORDS[m.group(1)], s)


def sched(v):
    """[150000000, 142500000, ..., 7500000] -> 150.0m down to 7.5m over 20 periods."""
    try:
        xs = json.loads(v) if isinstance(v, str) else list(v)
    except Exception:
        return str(v)
    if not xs:
        return ''
    steps = {round(a - b, 2) for a, b in zip(xs, xs[1:])}
    step = f", {next(iter(steps)) / 1e6:g}m a period" if len(steps) == 1 else ''
    return f"{xs[0] / 1e6:g}m down to {xs[-1] / 1e6:g}m over {len(xs)} periods{step}"


def mtype(t):
    """pacs.009.001.08 -> pacs.009; other message types unchanged."""
    parts = t.split('.')
    return '.'.join(parts[:2]) if len(parts) > 2 else t


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    import calendar
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def coupon_dates(maturity, freq, start):
    out, k = [], 0
    while True:
        c = add_months(maturity, -12 // freq * k)
        if c < start:
            break
        out.append(c)
        k += 1
    return sorted(out)


class ScreenBuilder:
    def __init__(self, store):
        self.s = store

    def one(self, sql, p):
        r = self.s.q(sql, p)
        return r[0] if r else None

    # ---------------- shared pieces
    def ctx(self, tid, asof):
        s = self.s
        t = self.one('select * from trades where trade_id = ?', [tid])
        if not t:
            raise KeyError(tid)
        asof = date.fromisoformat(asof) if asof else date.fromisoformat(s.manifest['observation'])
        c = dict(t=t, asof=asof,
                 prod=self.one('select * from products where product_id = ?', [t['product_id']]),
                 cp=self.one('select * from ref_counterparties where cpty_id = ?', [t['cpty_id']]),
                 bk=self.one('select * from ref_books where book_id = ?', [t['book']]),
                 legs=s.q('select * from legs where trade_id = ? order by leg_no', [tid]),
                 st=self.one('select * from security_trades where trade_id = ?', [tid]),
                 flows=s.q('select * from flows where trade_id = ? order by pay_date, flow_id', [tid]),
                 pay=s.q('select * from payments where trade_id = ? order by value_date', [tid]),
                 conf=s.q('select * from confirmations where trade_id = ?', [tid]),
                 rep=s.q('select * from trade_reports where trade_id = ?', [tid]),
                 val=self.one('select * from blotter_values where trade_id = ? and date = ?', [tid, asof]),
                 bycc=s.q('select * from valuations_by_ccy where trade_id = ? and date = ? order by ccy', [tid, asof]),
                 risk=self.one('select * from risk where trade_id = ? order by date desc limit 1', [tid]),
                 changes=s.q("select * from changes where trade_id = ? and status = 'active' order by change_id", [tid]),
                 msgs=s.q('select msg_id, event, step, msg_type, direction, sender, receiver, sent_at, flow_id, status from messages '
                          f'where trade_id = ? and {live.vis_ts("sent_at")} order by sent_at, msg_id', [tid, live.now(s)]))
        c['en'] = self.one('select * from ref_entities where entity_id = ?', [t['entity_id']])
        c['ex'] = self.one('select * from ref_counterparties where cpty_id = ?', [t['executing_cpty_id']]) if t['executing_cpty_id'] else None
        has_te = bool(s.q("select 1 from information_schema.tables where table_name = 'te_events'"))
        has_me = bool(s.q("select 1 from information_schema.tables where table_name = 'me_impacts'"))
        c['trade_events'] = ([r for r in s.q('select * from te_events order by event_date, sim_ts')
                              if tid in [x.strip() for x in (r.get('trade_ids') or '').split(',')]]
                             if has_te else [])
        c['market_events'] = (s.q("""select e.event_id, e.event_type, e.subtype, e.issuer_or_index, e.event_date, e.sim_ts,
                                            e.status as event_status, e.summary, i.est_impact_usd, i.status as impact_status, i.note
                                     from me_impacts i join me_events e on e.event_id = i.event_id
                                     where i.trade_id = ? order by e.event_date, e.sim_ts""", [tid])
                              if has_me else [])
        c['postings'] = s.q("""select line_id, posting_id, date, book, account, account_name, dr_cr, ccy, amount_txn, amount_usd, description
                               from ledger_postings where trade_id = ? and date <= ?
                               order by date desc, line_id""", [tid, asof])
        return c

    def valuation_block(self, c):
        t, asof, v = c['t'], c['asof'], c['val']
        h = f'Valuation at {md(asof)} close'
        if not v:
            return {'h': h, 'rows': [['Valuation', f'none on {md(asof)}: traded after this date', 'i', '']]}
        rows = [['Mark-to-market', usd(v['mtm_usd']), 'd', f'present value of the remaining flows at the {md(asof)} close']]
        cash = [r for r in c['bycc'] if nn(r['cash_balance_ccy']) and abs(r['cash_balance_ccy']) > 0.005]
        if cash:
            rows.append(['Settled cash, by currency', ', '.join(amt(r['ccy'], r['cash_balance_ccy']) for r in cash), 'd',
                         'cash the trade has paid or received since the trade date, kept in its currency'])
        m = self.s.manifest
        days = [date.fromisoformat(x) for x in m['daily']]
        prev = days[days.index(asof) - 1] if asof in days and days.index(asof) > 0 else date.fromisoformat(m['bases']['MTD'])
        for lab, key, base in (('day', 'dtd', prev), ('month to date', 'mtd', m['bases']['MTD']), ('quarter to date', 'qtd', m['bases']['QTD']),
                               ('year to date', 'ytd', m['bases']['YTD'])):
            base = base if isinstance(base, date) else date.fromisoformat(base)
            note = f'value at {md(asof)} less value at ' + (md(base) if t['trade_date'] <= base else f'the trade date (traded after {md(base)})') + ', in USD'
            rows.append([f'P&L, {lab}', usd(v[key]), 'd', note])
        rows.append(['P&L on the trade date', usd(t['day_one_pnl_usd']), 'd', 'value at the trade-date close: the margin against the mid'])
        return {'h': h, 'rows': rows}

    def changes_block(self, c):
        if not c['changes']:
            return None
        return {'h': 'Amended in the working copy', 'rows': [
            [f"{r['table_name']}.{r['field']}", f"{r['old_value']} → {r['new_value']}", 'i',
             f"change {r['change_id']}, {r['system']}, {r['ts']:%m/%d/%y %H:%M}, {r['author']}" + (f": {r['reason']}" if r['reason'] else '')]
            for r in c['changes']]}

    def events_block(self, c):
        rows = []
        for e in c.get('trade_events') or []:
            val = f"{e['event_type']} ({e['status']}), {md(e['event_date'])}"
            if e.get('cash_impact'):
                val += f", {amt(e['ccy'], e['cash_impact'])}"
            why = e.get('summary') or ''
            if e.get('actioned_by'):
                why += f" — actioned by {e['actioned_by']}"
            rows.append([e['event_id'], val, 's', why])
        for e in c.get('market_events') or []:
            val = f"{e['event_type']}: {e['subtype']} ({e['event_status']}), {md(e['event_date'])}"
            why = e.get('note') or e.get('summary') or ''
            rows.append([e['event_id'], val, 's', why])
        return {'h': 'Trade and market events', 'rows': rows} if rows else None

    def flow_state(self, f, asof):
        if f['pay_date'] <= asof:
            return 'settled'
        return 'known' if f['state_at_obs'] == 'settled' else f['state_at_obs']

    def futures_flows(self, c):
        """Daily variation margin: the change in settled cash between closes (the first line covers the days from the
        trade date to the first close in the data)."""
        t = c['t']
        cb = self.s.q('select v.date, v.cash_balance_ccy as cb, p.price from valuations_by_ccy v left join valuations p using (trade_id, date) '
                      'where v.trade_id = ? and v.ccy = ? and v.date <= ? order by v.date', [t['trade_id'], t['ccy'], c['asof']])
        fp = {'fut-bond-us': p32, 'fut-bond-eu': lambda x: f'{x:.2f}'}.get(t['product_id'], lambda x: f'{x:.4f}')
        rows, rd, prev = [], [], 0.0
        for k, r in enumerate(cb):
            vm = round((r['cb'] or 0.0) - prev, 2)
            prev = r['cb'] or 0.0
            if not vm:
                continue
            px = r['price']
            rows.append([md(r['date']), 'Variation margin' + (' since the trade date' if k == 0 else ''),
                         c['st']['price_display'] if k == 0 else '', fp(px) if nn(px) else '', t['ccy'], num(vm), 'settled'])
            rd.append('+' if vm > 0 else '-')
        if not rows:
            return None
        cols = ['Date', 'Flow', 'Trade price', 'Settlement price', 'Ccy', 'Amount', 'State']
        keep = [i for i in range(len(cols)) if any(r[i] for r in rows)]
        return {'dirs': ['*' if cols[i] == 'Amount' else None for i in keep], 'rdirs': rd, 'legs': 1,
                'left': [k for k, i in enumerate(keep) if cols[i] in ('Date', 'Flow', 'State')],
                'cols': [cols[i] for i in keep], 'rows': [[r[i] for i in keep] for r in rows]}

    def flows_table(self, c):
        if not c['flows'] and c['st'] and c['st']['kind'] == 'Future':
            return self.futures_flows(c)
        rows, rd = [], []
        for r in c['flows']:
            has = isinstance(r['period_start'], date) and isinstance(r['period_end'], date)
            k = r['kind']
            leg = {'fixed': 'Fixed', 'ois': f"{r['index']} compounded", 'term': f"{r['index']}",
                   'notional': 'Notional exchange', 'coupon': 'Coupon', 'principal': 'Principal', 'settlement': 'Purchase settlement',
                   'repo': 'Repo cash', 'premium': 'Swap premium', 'upfront': 'Upfront fee', 'fee': 'Fee'}.get(k, k)
            if isinstance(r['leg'], str) and r['leg'] and r['leg'] not in ('bond', 'cash') and r['leg'].lower() != leg.lower():
                leg = f"{r['leg'].upper() if r['leg'].upper() in ('USD', 'EUR', 'GBP', 'CAD') else r['leg'].capitalize()}: {leg}"
            rate = ''
            if nn(r['rate_pct']) and k in ('ois', 'term', 'fixed', 'coupon', 'repo'):
                rate = f"{r['rate_pct']:.4f}%"
                if nn(r['spread_pct']) and r['spread_pct']:
                    rate += f" {r['spread_pct'] * 100:+.1f}bp"
            rows.append({'Pay date': md(r['pay_date']), 'Leg': leg,
                         'Accrual': f"{md(r['period_start'])} to {md(r['period_end'])}" if has else '',
                         'Days': str((r['period_end'] - r['period_start']).days) if has else '',
                         'Rate': rate, 'Ccy': r['ccy'], 'Amount': num(r['amount']), 'State': self.flow_state(r, c['asof'])})
            rd.append('+' if r['amount'] > 0 else '-')
        if not rows:
            return None
        cols = [k for k in rows[0] if any(x[k] for x in rows)]
        text = ('Pay date', 'Leg', 'Accrual', 'State')
        out = {'dirs': ['*' if k == 'Amount' else None for k in cols], 'rdirs': rd, 'legs': 1,
               'left': [i for i, k in enumerate(cols) if k in text], 'cols': cols, 'rows': [[x[k] for k in cols] for x in rows]}
        flip = self._flow_flip(c)
        if flip:
            out['flip'] = flip
        return out

    def _flow_flip(self, c):
        """Swap cash-flow arrangements: All, Net (by date), or Fixed / Floating (tabbed by leg),
        each with an optional consolidation of past cash flows into a single 'Past' row per currency."""
        flows = [r for r in c['flows'] if r.get('kind') in ('fixed', 'ois', 'term', 'notional', 'premium', 'upfront', 'fee')]
        if not flows:
            return None
        has_fixed = any(r['kind'] == 'fixed' for r in flows)
        has_float = any(r['kind'] in ('ois', 'term') for r in flows)
        has_extra = any(r['kind'] in ('premium', 'upfront', 'fee') for r in flows)
        ccys = {r['ccy'] for r in flows}
        if not ((has_fixed and has_float) or (has_float and len(ccys) > 1)):
            return None
        asof = c['asof']
        past_flows = [r for r in flows if r['pay_date'] <= asof]

        def leg_key(r):
            if r['kind'] in ('premium', 'upfront', 'fee'):
                return 'extra'
            if r['kind'] == 'fixed' or r.get('leg') == 'fixed':
                return 'fixed'
            if r.get('leg'):
                return str(r['leg'])
            return 'float' if r['kind'] in ('ois', 'term') else 'notional'

        def leg_title(key, rows):
            if key == 'extra':
                return 'Additional cash flows'
            interest = [r for r in rows if r['kind'] != 'notional']
            sample = interest or rows
            ccy = sample[0]['ccy']
            if key == 'fixed':
                rates = {r['rate_pct'] for r in sample if nn(r.get('rate_pct'))}
                return 'Fixed ' + f'{next(iter(rates)):.4f}%' if len(rates) == 1 else 'Fixed'
            idx = next((r['index'] for r in sample if r.get('index')), '')
            how = 'compounded' if any(r['kind'] == 'ois' for r in sample) else ''
            bits = [b for b in (ccy, idx, how) if b]
            return 'Floating, ' + ' '.join(bits) if bits else 'Floating'

        def cell(text, sign=None):
            return [text, sign]

        def blank():
            return cell('')

        def signed(amount):
            return cell(num(amount), '+' if amount >= 0 else '-')

        def pack(cols, records, text_cols):
            return {'cols': cols, 'rows': [[rec[k][0] for k in cols] for rec in records],
                    'signs': [[rec[k][1] for k in cols] for rec in records],
                    'left': [i for i, k in enumerate(cols) if k in text_cols], 'legs': 1}

        def accrual(r):
            if isinstance(r.get('period_start'), date) and isinstance(r.get('period_end'), date):
                return f"{md(r['period_start'])} to {md(r['period_end'])}"
            return ''

        def days(r):
            if isinstance(r.get('period_start'), date) and isinstance(r.get('period_end'), date):
                return str((r['period_end'] - r['period_start']).days)
            return ''

        def rate(r):
            if nn(r.get('rate_pct')) and r['kind'] in ('ois', 'term', 'fixed'):
                s = f"{r['rate_pct']:.4f}%"
                if nn(r.get('spread_pct')) and r['spread_pct']:
                    s += f" {r['spread_pct'] * 100:+.1f}bp"
                return s
            return ''

        def flow_label(r):
            if r['kind'] == 'premium':
                return 'Swap premium'
            if r['kind'] == 'upfront':
                return 'Upfront fee'
            if r['kind'] == 'fee':
                return 'Fee'
            if r['kind'] == 'notional':
                return 'Notional exchange'
            if r['kind'] == 'fixed':
                return 'Fixed'
            if r['kind'] == 'ois':
                return f"{r['index']} compounded" if r.get('index') else 'Floating'
            return r.get('index') or 'Floating'

        def leg_display(r):
            lbl = flow_label(r)
            if r['kind'] in ('premium', 'upfront', 'fee'):
                return lbl
            if isinstance(r.get('leg'), str) and r['leg'] and r['leg'] not in ('bond', 'cash') and r['leg'].lower() != lbl.lower():
                return f"{r['leg'].upper() if r['leg'].upper() in ('USD', 'EUR', 'GBP', 'CAD') else r['leg'].capitalize()}: {lbl}"
            return lbl

        def rollup(states):
            if 'projected' in states:
                return 'projected'
            if 'known' in states:
                return 'known'
            return states[0] if states else ''

        order = []
        for r in flows:
            k = leg_key(r)
            if k not in order:
                order.append(k)
        order.sort(key=lambda k: (0 if k == 'fixed' else 1 if k == 'float' else 3 if k == 'extra' else 2, k))

        def build_all(consolidate_past):
            cols = ['Pay date', 'Leg', 'Accrual', 'Days', 'Rate', 'Ccy', 'Amount', 'State']
            records = []
            src = [r for r in flows if r['pay_date'] > asof] if consolidate_past else flows
            if consolidate_past and past_flows:
                by_ccy = {}
                for r in past_flows:
                    by_ccy.setdefault(r['ccy'], []).append(r)
                for ccy in sorted(by_ccy):
                    xs = by_ccy[ccy]
                    records.append({'Pay date': cell('Past'), 'Leg': cell(f'Past ({len(xs)} flows)'),
                                    'Accrual': blank(), 'Days': blank(), 'Rate': blank(), 'Ccy': cell(ccy),
                                    'Amount': signed(sum(x['amount'] for x in xs)), 'State': cell('settled')})
            for r in src:
                records.append({'Pay date': cell(md(r['pay_date'])), 'Leg': cell(leg_display(r)), 'Accrual': cell(accrual(r)),
                                'Days': cell(days(r)), 'Rate': cell(rate(r)), 'Ccy': cell(r['ccy']),
                                'Amount': signed(r['amount']), 'State': cell(self.flow_state(r, asof))})
            return pack(cols, records, {'Pay date', 'Leg', 'Accrual', 'State'})

        def build_net(consolidate_past):
            src = [r for r in flows if r['pay_date'] > asof] if consolidate_past else flows
            by_date = {}
            for r in src:
                by_date.setdefault(r['pay_date'], []).append(r)
            if has_fixed and len(ccys) == 1:
                fixed_rows = [r for r in flows if leg_key(r) == 'fixed' and r['kind'] != 'notional']
                float_rows = [r for r in flows if leg_key(r) == 'float' and r['kind'] != 'notional']
                fr = {r['rate_pct'] for r in fixed_rows if nn(r.get('rate_pct'))}
                ix = next((r['index'] for r in float_rows if r.get('index')), '')
                fixed_h = 'Fixed ' + f'{next(iter(fr)):.4f}%' if len(fr) == 1 else 'Fixed'
                float_h = ('Floating, ' + ix) if ix else 'Floating'
                extra_cols = [('Additional', 'extra')] if has_extra else []
                bucket_cols = [(fixed_h, 'fixed'), (float_h, 'float')] + extra_cols
                cols = ['Pay date', 'Ccy'] + [name for name, _ in bucket_cols] + ['Net', 'State']
                records = []
                if consolidate_past and past_flows:
                    by_ccy = {}
                    for r in past_flows:
                        by_ccy.setdefault(r['ccy'], []).append(r)
                    for ccy in sorted(by_ccy):
                        grp = by_ccy[ccy]
                        rec = {'Pay date': cell('Past'), 'Ccy': cell(ccy)}
                        total = 0.0
                        for name, key in bucket_cols:
                            xs = [r for r in grp if leg_key(r) == key]
                            if not xs:
                                rec[name] = blank()
                                continue
                            amt_ = sum(x['amount'] for x in xs)
                            total += amt_
                            rec[name] = signed(amt_)
                        rec['Net'] = signed(total)
                        rec['State'] = cell('settled')
                        records.append(rec)
                for d in sorted(by_date):
                    grp = by_date[d]
                    parts = {}
                    for r in grp:
                        parts.setdefault(leg_key(r), []).append(r)
                    rec = {'Pay date': cell(md(d)), 'Ccy': cell(grp[0]['ccy'])}
                    total = 0.0
                    for name, key in bucket_cols:
                        xs = parts.get(key) or []
                        if not xs:
                            rec[name] = blank()
                            continue
                        amt_ = sum(x['amount'] for x in xs)
                        total += amt_
                        rec[name] = signed(amt_)
                    rec['Net'] = signed(total)
                    rec['State'] = cell(rollup([self.flow_state(x, asof) for x in grp]))
                    records.append(rec)
                return pack(cols, records, {'Pay date', 'State'})
            titles = {k: leg_title(k, [r for r in flows if leg_key(r) == k]) for k in order}
            cols = ['Pay date'] + [titles[k] for k in order] + ['State']
            records = []
            if consolidate_past and past_flows:
                by_ccy = {}
                for r in past_flows:
                    by_ccy.setdefault(r['ccy'], []).append(r)
                for ccy in sorted(by_ccy):
                    grp = by_ccy[ccy]
                    rec = {'Pay date': cell(f'Past ({ccy})'), 'State': cell('settled')}
                    for k in order:
                        xs = [r for r in grp if leg_key(r) == k]
                        rec[titles[k]] = signed(sum(x['amount'] for x in xs)) if xs else blank()
                    records.append(rec)
            for d in sorted(by_date):
                grp = by_date[d]
                rec = {'Pay date': cell(md(d)), 'State': cell(rollup([self.flow_state(x, asof) for x in grp]))}
                for k in order:
                    xs = [r for r in grp if leg_key(r) == k]
                    rec[titles[k]] = signed(sum(x['amount'] for x in xs)) if xs else blank()
                records.append(rec)
            return pack(cols, records, {'Pay date', 'State'})

        def build_leg(consolidate_past):
            groups = []
            for k in order:
                all_k = [r for r in flows if leg_key(r) == k]
                all_k.sort(key=lambda r: (r['pay_date'], 0 if r['kind'] != 'notional' else 1))
                gcols = ['Pay date', 'Flow', 'Accrual', 'Days', 'Rate', 'Ccy', 'Amount', 'State']
                grecs = []
                if consolidate_past:
                    past_k = [r for r in all_k if r['pay_date'] <= asof]
                    fut_k = [r for r in all_k if r['pay_date'] > asof]
                    by_ccy = {}
                    for r in past_k:
                        by_ccy.setdefault(r['ccy'], []).append(r)
                    for ccy in sorted(by_ccy):
                        xs = by_ccy[ccy]
                        grecs.append({'Pay date': cell('Past'), 'Flow': cell(f'Past ({len(xs)} flows)'),
                                      'Accrual': blank(), 'Days': blank(), 'Rate': blank(), 'Ccy': cell(ccy),
                                      'Amount': signed(sum(x['amount'] for x in xs)), 'State': cell('settled')})
                    rows_k = fut_k
                else:
                    rows_k = all_k
                for r in rows_k:
                    grecs.append({'Pay date': cell(md(r['pay_date'])), 'Flow': cell(flow_label(r)), 'Accrual': cell(accrual(r)),
                                  'Days': cell(days(r)), 'Rate': cell(rate(r)), 'Ccy': cell(r['ccy']),
                                  'Amount': signed(r['amount']), 'State': cell(self.flow_state(r, asof))})
                g = pack(gcols, grecs, {'Pay date', 'Flow', 'Accrual', 'State'})
                g['h'] = leg_title(k, all_k)
                groups.append(g)
            return groups

        net_note = ('One row per pay date, with the fixed and floating amounts side by side and the net of that day. A date stays projected while either amount is still projected.'
                    if (has_fixed and len(ccys) == 1) else
                    'One row per pay date and one column per leg. Amounts that fall on the same day, including a notional exchange, are added.')
        third = 'Fixed / Floating' if has_fixed else 'By leg'
        leg_note = 'Switch tabs to inspect the fixed leg or the floating leg in pay-date order.' if has_fixed else 'Switch tabs to inspect each leg in pay-date order.'
        return {'modes': [['all', 'All'], ['net', 'Net'], ['leg', third]],
                'has_past': bool(past_flows),
                'full': {'all': build_all(False), 'net': build_net(False), 'leg': build_leg(False)},
                'past': {'all': build_all(True), 'net': build_net(True), 'leg': build_leg(True)},
                'notes': {'all': 'Each cash flow on its own row, in pay-date order.',
                          'net': net_note, 'leg': leg_note}}

    def pay_rows(self, c):
        cp = c['cp']['name']
        out = []
        for r in c['pay']:
            rec = r['amount'] > 0
            out.append([f"{'Receive' if rec else 'Pay'} {r['kind']}", r['rail'], f"{r['ccy']} {abs(r['amount']):,.2f}",
                        md(r['value_date']), f"UETR {r['uetr']}", f'{cp} → Hargrove' if rec else f'Hargrove → {cp}', ['+', '-'] if rec else ['-', '+'],
                        f"{r['msg_id']}|Open" if r.get('msg_id') else ''])
        return out

    def settle_rows(self, c):
        t, asof = c['t'], c['asof']
        if c['st'] and c['st']['kind'] == 'Future':
            cb = self.s.q('select date, cash_balance_ccy as cb from valuations_by_ccy where trade_id = ? and ccy = ? and date <= ? order by date desc limit 6',
                          [t['trade_id'], t['ccy'], asof])
            return [['Variation margin', f"{t['cleared_at']}, daily cash settlement", amt(t['ccy'], a['cb'] - b['cb']), md(a['date']), 'change in settled cash']
                    for a, b in zip(cb, cb[1:]) if nn(a['cb']) and nn(b['cb']) and round(a['cb'] - b['cb'], 2)]
        nxt = {}
        for f in c['flows']:
            if f['pay_date'] > asof:
                nxt.setdefault((f['pay_date'], f['ccy']), []).append(f)
        out = []
        for (d, ccy), fs in sorted(nxt.items())[:6]:
            net = sum(f['amount'] for f in fs)
            how = f"Through {t['cleared_at']}" if t.get('cleared_at') else RAIL.get(ccy, '')
            out.append(['Next settlement' if not out else 'Then', how, amt(ccy, net), md(d), 'net of ' + ', '.join(sorted({f['kind'] for f in fs})) if len(fs) > 1 else fs[0]['kind']])
        return out

    def report_rows(self, c):
        return [[r['repository'], f"{r['regime']}, {r['action']}, {r['status']}",
                 f"{r['submitted_at']:%m/%d/%y %H:%M}, deadline {md(r['deadline'])}" if isinstance(r['submitted_at'], datetime) else '', f"UTI {r['uti']}"]
                for r in c['rep']]

    def parties(self, c):
        t, bk, en, cp = c['t'], c['bk'], c['en'], c['cp']
        rows = [['Bank, booking entity', en['name'], en['lei'], en['bic']],
                ['Book', f"{t['book']}, {bk['desk']} desk, {bk['cost_center']}", '', ''],
                ['Counterparty', cp['name'], cp['lei'], cp['bic'] or '']]
        if c['ex']:
            rows.append(['Executing broker or dealer', c['ex']['name'], c['ex']['lei'], c['ex']['bic'] or ''])
        if cp.get('manager'):
            rows.append(['Investment manager', cp['manager'], '', ''])
        if cp.get('custodian'):
            rows.append(['Custodian', cp['custodian'], '', ''])
        if t.get('cleared_at'):
            rows.append(['Clearing house', t['cleared_at'], '', ''])
        return rows

    def life_rows(self, c, first):
        t, asof = c['t'], c['asof']
        ev = [(datetime.combine(t['trade_date'], datetime.min.time()), f"{md(t['trade_date'])} {t['trade_time']}", first, 'Client → Bank')]
        cmsgs = [g for g in c['msgs'] if g['event'] in ('confirmation', 'clearing', 'securities settlement', 'trade report')
                 or (g['event'] == 'cdm' and not g['flow_id'])]
        for g in cmsgs:
            ev.append((g['sent_at'], f"{g['sent_at']:%m/%d/%y %H:%M}", f"{g['step']}: {g['msg_type']}, {g['status'].lower()}",
                       f"{g['sender']} → {g['receiver']}", [f"{g['msg_id']}|{mtype(g['msg_type'])}"]))
        if not cmsgs:
            for r in c['conf']:
                if isinstance(r['matched_at'], datetime):
                    ev.append((r['matched_at'], f"{r['matched_at']:%m/%d/%y %H:%M}", f"Confirmed: {r['method']}, {r['status']}", 'Bank ↔ Counterparty'))
        for r in ([] if any(g['event'] == 'trade report' for g in c['msgs']) else c['rep']):
            if isinstance(r['submitted_at'], datetime):
                ev.append((r['submitted_at'], f"{r['submitted_at']:%m/%d/%y %H:%M}", f"Reported to {r['repository']}", 'Bank → Trade repository'))
        for r in c['pay']:
            keys = [f"{g['msg_id']}|{mtype(g['msg_type'])}" for g in c['msgs'] if g['flow_id'] and g['flow_id'] == r.get('flow_id')]
            ev.append((datetime.combine(r['value_date'], datetime.max.time()), md(r['value_date']), f"{r['kind'].capitalize()} {amt(r['ccy'], r['amount'])}",
                       r['rail'], keys))
        for e in c.get('trade_events') or []:
            ts = e['actioned_at'] or e['sim_ts'] or datetime.combine(e['event_date'], datetime.min.time())
            ev.append((ts, f"{ts:%m/%d/%y %H:%M}", f"Trade event {e['event_id']}: {e['event_type']} ({e['status']}) — {e['summary']}",
                       e.get('owner') or 'Middle Office', []))
        for e in c.get('market_events') or []:
            ts = e['sim_ts'] or datetime.combine(e['event_date'], datetime.min.time())
            ev.append((ts, f"{ts:%m/%d/%y %H:%M}", f"Market event {e['event_id']}: {e['event_type']} ({e['event_status']}) — {e['summary']}",
                       e.get('issuer_or_index') or 'Market', []))
        term_ev = next((e for e in (c.get('trade_events') or [])
                        if e.get('event_type') in ('Early Termination', 'Trade Expiry', 'Option Expiry', 'Trade Netting')
                        and e.get('status') != 'cancelled'), None)
        term_date = term_ev['event_date'] if term_ev else None
        if term_ev:
            if term_ev['status'] == 'expired':
                post_label = 'cancelled (expired)'
            elif term_ev['status'] == 'executed':
                post_label = 'cancelled (terminated)'
            else:
                post_label = 'superseded (termination requested)'
        else:
            post_label = 'scheduled'
        nxt = next((f for f in c['flows'] if f['pay_date'] > asof), None)
        if nxt:
            after_term = bool(term_date and nxt['pay_date'] > term_date)
            ev.append((datetime.combine(nxt['pay_date'], datetime.min.time()), md(nxt['pay_date']),
                       f"Next payment: {nxt['kind']} {amt(nxt['ccy'], nxt['amount'])}",
                       post_label if after_term else 'scheduled', [], 'sup' if after_term else ''))
        if nn(t.get('maturity')) and t['maturity'] > asof:
            after_term = bool(term_date and t['maturity'] > term_date)
            ev.append((datetime.combine(t['maturity'], datetime.max.time()), md(t['maturity']),
                       'Maturity' if not c['st'] else 'Last trading day',
                       post_label if after_term else 'scheduled', [], 'sup' if after_term else ''))
        ev.sort(key=lambda e: e[0])
        life = [[e[1], str(k + 1), e[2], e[3], e[4] if len(e) > 4 else [], e[5] if len(e) > 5 else ''] for k, e in enumerate(ev)]
        closed_st = (t.get('status_at_obs') or '').strip().lower()
        if term_ev:
            mtm_status, mtm_cls = post_label, 'sup'
        elif closed_st in ('terminated', 'expired', 'compressed', 'matured', 'cancelled'):
            mtm_status, mtm_cls = f'cancelled ({closed_st})', 'sup'
        else:
            mtm_status, mtm_cls = 'Bank', ''
        life.append(['daily', str(len(life) + 1), 'Marked to market, P&L by book', mtm_status, [], mtm_cls])
        return life

    def postings_data(self, c):
        rows = c.get('postings') or []
        flat = []
        accts = {}
        tot_dr = tot_cr = 0.0
        for r in rows:
            amt_txn = abs(float(r['amount_txn']))
            amt_usd = abs(float(r['amount_usd']))
            dr_cr = r['dr_cr'] or ('Dr' if float(r['amount_usd']) >= 0 else 'Cr')
            flat.append([md(r['date']), r['posting_id'], f"{r['account']} {r['account_name']}", r['ccy'],
                         dr_cr, f'{amt_txn:,.2f}', f'{amt_usd:,.2f}', r.get('description') or ''])
            acc = r['account']
            e = accts.setdefault(acc, {'account': acc, 'account_name': r['account_name'],
                                       'debits': [], 'credits': [], 'total_dr': 0.0, 'total_cr': 0.0})
            item = {'date': md(r['date']), 'posting_id': r['posting_id'], 'ccy': r['ccy'],
                    'amount_txn': round(amt_txn, 2), 'amount_usd': round(amt_usd, 2),
                    'description': r.get('description') or ''}
            if dr_cr == 'Dr':
                e['debits'].append(item)
                e['total_dr'] = round(e['total_dr'] + amt_usd, 2)
                tot_dr = round(tot_dr + amt_usd, 2)
            else:
                e['credits'].append(item)
                e['total_cr'] = round(e['total_cr'] + amt_usd, 2)
                tot_cr = round(tot_cr + amt_usd, 2)
        taccounts = []
        for acc in sorted(accts):
            e = accts[acc]
            net = round(e['total_dr'] - e['total_cr'], 2)
            e['net_usd'] = net
            e['bal_side'] = 'Dr' if net > 0.005 else ('Cr' if net < -0.005 else 'Flat')
            taccounts.append(e)
        return {'flat': flat, 'taccounts': taccounts, 'total_dr': tot_dr, 'total_cr': tot_cr, 'count': len(rows)}

    def credit_row(self, c):
        t, cp = c['t'], c['cp']
        if t.get('cleared_at'):
            return ['Credit', f"Cleared at {t['cleared_at']}: initial and daily variation margin", 's', '']
        if cp['csa'] == 'Yes':
            return ['Credit', 'Bilateral, CSA with daily variation margin, threshold 0, MTA USD 250,000', 's', '']
        mtm = c['val']['mtm_usd'] if c['val'] else 0
        return ['Credit', f"Bilateral, uncollateralized: exposure {usd(max(mtm, 0))} against the {cp['name']} credit line", 'd',
                'positive mark-to-market only']

    def risk_rows(self, c):
        t, st, cp = c['t'], c['st'], c['cp']
        rows = []
        if c['val']:
            rows.append(['Mark-to-market', usd(c['val']['mtm_usd']), 'd', f"at the {md(c['asof'])} close"])
        if c['risk']:
            rows.append(['DV01', usd(c['risk']['dv01_usd']), 'd', 'value change for a 1 bp fall in rates, curves bumped in parallel'])
        rows.append(['P&L on the trade date', usd(t['day_one_pnl_usd']), 'd', t['margin_desc'] or ''])
        rows.append(self.credit_row(c))
        if t['family'] == 'FX':
            cls = any(r['rail'] == 'CLS' for r in c['pay'])
            open_ = [f for f in c['flows'] if f['pay_date'] > c['asof']]
            rows.append(['Settlement risk', 'CLS, payment versus payment' if cls else (
                f"Principal risk on {len(open_)} open payment(s), gross settlement" if open_ else 'None remaining, all legs settled'), 's', ''])
        if st and st['kind'] == 'Future':
            fut = self.one('select * from ref_futures where contract = ?', [st['contract']])
            if fut:
                rows.append(['Contract', f"{fut['name']}, {fut['exchange']}, point value {fut['ccy']} {fut['point_value']:,.0f}", 's', ''])
                rows.append(['Last trading day', md(fut['last_trade']), 's', ''])
        if t.get('linked_trade_id'):
            rows.append(['Linked trade', t['linked_trade_id'], 's', 'hedge or related booking'])
        if t.get('collateral'):
            rows.append(['Collateral', t['collateral'], 's', ''])
        return rows

    def report_or_reason(self, c):
        rows = self.report_rows(c)
        if rows:
            return rows
        pid, t = c['t']['product_id'], c['t']
        if pid == 'fx-spot':
            return [['None', 'Spot FX settling within two days is outside CFTC Part 45 swap reporting', '', '']]
        if pid.startswith('fut-'):
            return [[t['cleared_at'] or 'Exchange', 'Exchange-traded: the exchange reports the trade; position reporting goes through the clearing member', '', f"Trade ID {t['trade_id']}"]]
        if pid == 'mm-repo':
            return [['Not set up in this demo', 'Repo reporting depends on the booking entity: OFR collection in the US, SFTR in the UK and EU', '', '']]
        return [['Not set up in this demo', '', '', '']]

    def msg_docs(self, c):
        """Every message of the trade, in time order, then the bank statements that carry its cash, each with an Open button."""
        rows = []
        for g in c['msgs']:
            rows.append([g['msg_type'], f"{g['step']}: {g['sender']} → {g['receiver']}, {g['sent_at']:%m/%d/%y %H:%M}, {g['status'].lower()}",
                         f"{g['msg_id']}|Open"])
        refs = [r.get('end_to_end_id') for r in c['pay']] + [r.get('cpty_end_to_end_id') for r in c['pay']]
        refs = [x for x in refs if x]
        if refs:
            ph = ','.join('?' * len(refs))
            for g in self.s.q(f"select distinct m.msg_id, m.msg_type, m.reference, m.value_date, m.ccy, m.sender from messages m join statement_entries e "
                              f"on e.msg_id = m.msg_id where e.end_to_end_id in ({ph}) order by m.value_date", refs):
                rows.append([g['msg_type'], f"Bank statement {g['reference']}, {g['ccy']} account at {g['sender']}, {md(g['value_date'])}", f"{g['msg_id']}|Open"])
        return rows

    def docs_rows(self, c):
        t, cp, pid = c['t'], c['cp'], c['t']['product_id']
        rows = []
        for r in c['conf']:
            rows.append(['Confirmation', f"{r['method']}, sent {r['sent_at']:%m/%d/%y %H:%M}, {r['status'].lower()} {r['matched_at']:%m/%d/%y %H:%M}" if isinstance(r['matched_at'], datetime) else r['method'], ''])
        if pid.startswith('fut-'):
            rows.append(['Clearing agreement', f"Exchange and {t['cleared_at']} rules, futures clearing agreement", ''])
        elif pid == 'mm-repo':
            rows.append(['Master agreement', 'SIFMA Master Repurchase Agreement' if t['ccy'] == 'USD' else 'GMRA 2011', ''])
        elif t.get('cleared_at'):
            rows.append(['Clearing', f"Executed under ISDA terms with {cp['name']}, novated to {t['cleared_at']}", ''])
        else:
            rows.append(['Master agreement', 'ISDA 2002 Master Agreement' + (' with a VM Credit Support Annex' if cp['csa'] == 'Yes' else ', no CSA'), ''])
        rows.append(['Ticket', f"Booked in {t['book']} by the {c['bk']['desk']} desk, {t['channel']}", ''])
        for r in c['rep']:
            rows.append(['Regulatory report', f"{r['regime']} to {r['repository']}", ''])
        return rows

    def _failing(self, trade_id):
        """A delivery instructed and not confirmed: the settlement is failing (the Securities Fails list has the detail)."""
        n = self.one("select sum(case when msg_type like 'sese.023%' then 1 else 0 end) i, sum(case when msg_type like 'sese.025%' then 1 else 0 end) s "
                     'from messages where trade_id = ?', [trade_id])
        return bool(n and n['i'] and not n['s'])

    def status(self, c):
        v = c['val']
        return v['status'] if v else ('Not yet traded' if c['t']['trade_date'] > c['asof'] else c['t']['status_at_obs'])

    # ---------------- bond template (UST, Bund, corporate)
    def bond(self, c):
        t, st, cp, asof = c['t'], c['st'], c['cp'], c['asof']
        sec = self.one('select * from ref_securities where security_id = ?', [t['security_id']])
        mk = BOND_MKT[sec['curve_spread_key']]
        ccy, face, px, sd, td = sec['ccy'], st['quantity'], st['price'], st['settle_date'], t['trade_date']
        mid = st['mid_price_at_trade']
        buy = st['side'] == 'Buy'
        fmt = (lambda x: f'{p32(x)} = {x:.6f}') if mk['quote'] == '32nds' else (lambda x: f'{x:.4f}')
        short = (lambda x: p32(x)) if mk['quote'] == '32nds' else (lambda x: f'{x:.4f}')
        cusip = sec['security_id'][2:11] if sec['security_id'].startswith('US') else ''
        freq = int(sec['frequency'])
        cpns = coupon_dates(sec['maturity'], freq, td)
        months = sorted({d.strftime('%b') + ' ' + str(d.day) for d in cpns[-freq:]}, key=lambda s: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'].index(s[:3]))
        cpn_txt = f"{sec['coupon_pct']:g}%, " + {1: 'annual', 2: 'semiannual', 4: 'quarterly'}[freq] + ' ' + ' and '.join(months)
        ref = f"HRGV{sd:%Y%m%d}SEC{t['trade_id'][-4:]}"
        hedge = self.one('select t.trade_id, s.contract, s.side, s.quantity, r.dv01_usd from security_trades s join trades t using (trade_id) '
                         'left join risk r using (trade_id) where t.trade_id = ?', [st['hedge_trade_id']]) if st['hedge_trade_id'] else None
        persp = ['Hargrove Bank', cp['name']]
        verb = ('Buy', 'Sell') if buy else ('Sell', 'Buy')
        sec_rows = [['Issue', sec['name'], 's', ''], ['Issuer', sec['issuer'], 's', '']]
        if cusip:
            sec_rows.append(['CUSIP', cusip, 's', ''])
        sec_rows += [['ISIN', sec['security_id'], 's', ''], ['Coupon', cpn_txt, 's', ''], ['Maturity', md(sec['maturity']), 's', ''],
                     ['Day count', sec['day_count'].replace('ACT/ACT', 'Actual/Actual'), 's', ''], ['Quotation', mk['label'], 's', '']]
        ids = [['Trade ID', t['trade_id']]] + ([['CUSIP', cusip]] if cusip else []) + [['ISIN', sec['security_id']]]
        if 'TRACE' in mk['report']:
            ids.append(['TRACE control', 'HRGSGV' + t['trade_id'][-4:]])
        ids += [['CTM confirmation', f"HRGV-CNF-{t['trade_id'][-6:]}"], ['Settlement ref', ref]]
        nxt = next((d for d in cpns if d > asof), None)
        trade = {
            'tpl': 'bond', 'sub': 'Secondary', 'view': 'dealer',
            'name': f"{sec['name']}, {ccy} {face:,.0f} {'bought from' if buy else 'sold to'} a client at {short(px)}",
            'status': (f'Settles {md(sd)}' if sd > asof else (f'Settlement failing since {md(sd)}' if self._failing(t['trade_id']) else f'Settled {md(sd)}')),
            'persp': persp,
            'side': [f'{verb[0]} {ccy} {face:,.0f} at {short(px)}', f'{verb[1]} {ccy} {face:,.0f} at {short(px)}'],
            'head': [['Face', f'{ccy} {face:,.0f}'], ['Traded', f"{md(td)} {t['trade_time']} ET"], ['Venue', t['channel']],
                     ['Settlement', f"{md(sd)}, {mk['settle']}"], ['Book', t['book']]],
            'blocks': [b for b in [
                {'h': 'Security', 'rows': sec_rows},
                {'h': 'Price', 'rows': [['Mid at the trade-date close', fmt(mid), 'i', f"model price from the curve, yield {st['mid_yield_at_trade']:.3f}%"],
                                        ['Client price', fmt(px), 's', t['margin_desc'] or ''],
                                        ['Yield', f"{st['yield_pct']:.3f}%", 'd', mk['yield_conv']],
                                        ['Desk margin', usd(st['desk_margin_usd']), 'd', f'{face:,.0f} × |{mid:.6f} − {px:.6f}| / 100, in USD at the trade-date spot'],
                                        ['Trade date', md(td), 's', ''], ['Settlement date', md(sd), 'd', mk['lag']]]},
                {'h': 'Amounts', 'rows': [['Face', f'{ccy} {face:,.0f}', 's', ''],
                                          ['Principal', amt(ccy, st['principal']), 'd', f'{face:,.0f} × {px:.6f} / 100'],
                                          ['Accrued interest', f"{amt(ccy, st['accrued_amount'])}, {st['accrued_days']:.0f} of {st['period_days']:.0f} days", 'd',
                                           f"{face:,.0f} × {sec['coupon_pct']:g}% / {freq} × {st['accrued_days']:.0f}/{st['period_days']:.0f}"],
                                          ['Net amount', amt(ccy, st['net_amount']), 'd', 'principal + accrued']]},
                self.valuation_block(c), self.events_block(c), self.changes_block(c)] if b],
            'ids': ids,
            'flows': self.flows_table(c),
            'flownote': ('Coupons the issuer pays the holder, then the face; the first line is the purchase settling DVP.' if buy else
                         'The first line is the sale settling DVP; the coupons and face after it are owed while the position stays short.'),
            'risk': [['Position after the trade', [f'Long {ccy} {face:,.0f}', f'Short {ccy} {face:,.0f}'] if buy else [f'Short {ccy} {face:,.0f}', f'Long {ccy} {face:,.0f}'], 's', ''],
                     ['DV01', usd(c['risk']['dv01_usd']) if c['risk'] else '', 'd', f"value change for a 1 bp fall in rates, curves bumped in parallel, at {md(c['risk']['date']) if c['risk'] else ''}"],
                     ['Hedge', f"{hedge['trade_id']}: {hedge['quantity']:.0f} {hedge['contract']} {'short' if hedge['side'] == 'Sell' else 'long'}, DV01 {usd(hedge['dv01_usd'])}" if hedge else 'none',
                      's' if hedge else 'i', 'futures traded at the same time' if hedge else ''],
                     ['Desk margin', usd(st['desk_margin_usd']), 'd', 'against the mid at the trade-date close'],
                     ['Settlement risk', f"None, {mk['settle']}", 's', '']],
            'settle': [['Securities leg', mk['rail'], f"{amt(ccy, st['net_amount'])} against {face:,.0f} face", md(sd), f'Sender ref {ref}']],
            'report': [[mk['report'], f"{mk['report_what']} {'purchase from' if buy else 'sale to'} a customer, {face:,.0f} at {px:.6f}", md(td),
                        ('TRACE control HRGSGV' + t['trade_id'][-4:]) if 'TRACE' in mk['report'] else f"Trade ID {t['trade_id']}"]] + self.report_rows(c),
            'docs': self.msg_docs(c) + [['Chat', f"{cp['name']} {'offers' if buy else 'bids for'} {face / 1e6:,.0f}mm", ''], ['Ticket', f"Booked in {t['book']} at {short(px)}", ''],
                     ['Allocation and affirmation', mk['affirm'], ''], ['Regulatory report', mk['report'], ''], ['DVP transfer', mk['csd'], '']],
            'postings': self.postings_data(c),
        }
        term_ev = next((e for e in (c.get('trade_events') or [])
                        if e.get('event_type') in ('Early Termination', 'Trade Expiry', 'Option Expiry', 'Trade Netting')
                        and e.get('status') != 'cancelled'), None)
        closed_st = (t.get('status_at_obs') or '').strip().lower()
        if term_ev:
            mtm_status = 'cancelled (expired)' if term_ev['status'] == 'expired' else ('cancelled (terminated)' if term_ev['status'] == 'executed' else 'superseded (termination requested)')
            mtm_cls = 'sup'
        elif closed_st in ('terminated', 'expired', 'compressed', 'matured', 'cancelled'):
            mtm_status, mtm_cls = f'cancelled ({closed_st})', 'sup'
        else:
            mtm_status, mtm_cls = 'Bank', ''
        life = [[f"{md(td)} {t['trade_time']}", '1', f"Client {'offers' if buy else 'bids for'} the bond", 'Client → Bank', [], ''],
                [f"{md(td)} {t['trade_time']}", '2', f'Done at {short(px)}', 'Bank → Client', [], ''],
                [md(td), '3', f"Booked in {t['book']}" + (f"; futures hedge {hedge['trade_id']}" if hedge else ''), 'Bank', [], '']]
        bm = [g for g in c['msgs'] if not (g['event'] == 'cdm' and g['flow_id'])]
        if bm:      # the generated messages: confirmation, settlement, reporting, CDM, payments and notices
            for g in bm:
                life.append([f"{g['sent_at']:%m/%d/%y %H:%M}", str(len(life) + 1), f"{g['step']}: {g['msg_type']}, {g['status'].lower()}",
                             f"{g['sender']} → {g['receiver']}", [f"{g['msg_id']}|{mtype(g['msg_type'])}"], ''])
            life.append(['daily', str(len(life) + 1), 'Marked to market, P&L by book', mtm_status, [], mtm_cls])
        else:
            for r in c['conf']:
                life.append([f"{r['matched_at']:%m/%d/%y %H:%M}" if isinstance(r['matched_at'], datetime) else md(td), str(len(life) + 1),
                             f"Affirmed: {r['method']}", 'Client → Bank', [], ''])
            life += [[md(td), str(len(life) + 1), mk['report'], 'Bank → regulator', [], ''],
                     [md(sd), str(len(life) + 2), f"DVP settlement, {amt(ccy, st['net_amount'])}", mk['csd'], [], ''],
                     ['daily', str(len(life) + 3), 'Marked to market, P&L by book', mtm_status, [], mtm_cls]]
        if nxt:
            after_term = bool(term_ev and nxt > term_ev['event_date'])
            life.append([md(nxt), str(len(life) + 1), 'Next coupon', mtm_status if after_term else 'Issuer → Bank', [], 'sup' if after_term else ''])
        return {'trades': [trade], 'pay': self.pay_rows(c), 'life': life,
                'parties': self.parties(c) + [['Settlement', mk['csd'], '', mk['csd_bic']], ['Issuer', sec['issuer'], '', '']], 'refs': {}}

    # ---------------- generic template
    def generic(self, c):
        t, cp, legs, st = c['t'], c['cp'], c['legs'], c['st']
        prod = t['product']
        d = t['direction'] or ''
        other = mirror(d, cp['name'])
        terms = [['Product', c['prod']['label'], 's', ''], ['Direction', d, 's', '']]
        for k, lab in (('instrument', 'Instrument'), ('ccy', 'Currency'), ('notional', 'Notional'), ('ccy2', 'Second currency'),
                       ('notional2', 'Second amount'), ('near_rate', 'Near rate'), ('rate', 'Rate or price'), ('index_name', 'Index'),
                       ('value_date', 'Value or effective date'), ('maturity', 'Maturity or far date'), ('contract', 'Contract'),
                       ('collateral', 'Collateral'), ('cleared_at', 'Cleared at')):
            v = t.get(k)
            if k == 'rate' and nn(t.get('price_display')):
                v = t['price_display']
            if not nn(v) or (st and k in ('notional', 'ccy2', 'notional2')) or (legs and k in ('ccy2', 'notional2', 'near_rate', 'index_name')):
                continue
            if isinstance(v, date):
                v = md(v)
            elif isinstance(v, float) and k in ('notional', 'notional2'):
                v = f'{v:,.2f}'
            elif isinstance(v, float):
                v = f'{v:.6g}'
            terms.append([lab, str(v), 's', ''])
        blocks = [{'h': 'Terms', 'rows': terms}]
        for lg in legs:
            rows = [['Type', lg['leg_type'] or '', 's', ''], ['Pay or receive', lg['pay_receive'] or '', 's', '']]
            for k, lab, f in (('ccy', 'Currency', str), ('notional', 'Notional', lambda x: f'{x:,.2f}'), ('fixed_rate_pct', 'Fixed rate', lambda x: f'{x:.5f}%'),
                              ('index', 'Index', str), ('spread_pct', 'Spread', lambda x: f'{x * 100:+.1f} bp'), ('frequency_months', 'Frequency', lambda x: f'every {x:g} months'),
                              ('day_count', 'Day count', str), ('effective', 'Effective', md), ('maturity', 'Maturity', md), ('value_date', 'Value date', md),
                              ('rate', 'Rate', lambda x: f'{x:.6g}'), ('payment_lag_days', 'Payment lag', lambda x: f'{x:g} business days'),
                              ('fixing_lag', 'Fixing', str), ('notional_schedule', 'Notional schedule', sched)):
                v = lg.get(k)
                if nn(v):
                    rows.append([lab, f(v), 's', ''])
            if lg.get('amortizing'):
                rows.append(['Amortizing', 'yes', 's', ''])
            if lg.get('notional_exchange'):
                rows.append(['Notional exchange', 'yes', 's', ''])
            blocks.append({'h': f"Leg {lg['leg_no']}: {lg['leg_name']}", 'rows': rows})
        if st:
            blocks.append({'h': 'Contract', 'rows': [['Contract', st['contract'] or '', 's', ''], ['Side', st['side'], 's', ''],
                                                     ['Quantity', f"{st['quantity']:,.0f} {st['quantity_unit']}", 's', ''],
                                                     ['Price', st['price_display'], 's', '']]})
        trade_rows = [['Margin', t['margin_desc'] or '', 's', ''], ['Channel', t['channel'] or '', 's', ''],
                      ['Trade date', f"{md(t['trade_date'])} {t['trade_time']} ET", 's', '']]
        if t.get('linked_trade_id'):
            trade_rows.append(['Linked trade', t['linked_trade_id'], 's', ''])
        if t.get('source'):
            trade_rows.append(['Source', t['source'], 's', ''])
        blocks += [{'h': 'Trade', 'rows': trade_rows}, self.valuation_block(c)]
        if self.events_block(c):
            blocks.append(self.events_block(c))
        if self.changes_block(c):
            blocks.append(self.changes_block(c))
        head = [['Notional', f"{t['ccy']} {abs(t['notional']):,.0f}" if not st else f"{st['quantity']:,.0f} {st['quantity_unit']}"],
                ['Traded', f"{md(t['trade_date'])} {t['trade_time']} ET"], ['Book', t['book']]]
        trade = {'tpl': TPL.get(t['product_id'], 'swap'), 'sub': c['prod']['label'], 'view': 'dealer',
                 'name': f"{c['prod']['label']}, {t['instrument']}, {cp['name']}", 'status': self.status(c),
                 'persp': ['Hargrove Bank', cp['name']], 'side': [third(d), other],
                 'head': head, 'blocks': blocks,
                 'ids': [['Trade ID', t['trade_id']]] + ([['UTI', t['uti']]] if t.get('uti') else []),
                 'flows': self.flows_table(c), 'risk': self.risk_rows(c), 'settle': self.settle_rows(c), 'report': self.report_or_reason(c),
                 'docs': self.msg_docs(c) + self.docs_rows(c), 'postings': self.postings_data(c)}
        return {'trades': [trade], 'pay': self.pay_rows(c), 'life': self.life_rows(c, 'Trade done and booked'), 'parties': self.parties(c), 'refs': {}}

    def build(self, tid, asof=None):
        """The trade screen, drawn from the trade's file (version 2, Atlas layout): see tradefile.py."""
        from . import tradefile
        tf, _ = tradefile.build(self, tid, asof)
        return tradefile.render(tf)

    def trade_file(self, tid, asof=None):
        from . import tradefile
        tf, _ = tradefile.build(self, tid, asof)
        return tradefile.public(tf)

    def build_direct(self, tid, asof=None):
        c = self.ctx(tid, asof)
        tpl = c['prod']['screen_template'] if c['prod'] else 'generic'
        out = self.bond(c) if tpl == 'bond' and c['st'] else self.generic(c)
        out['_meta'] = {'trade_id': tid, 'asof': str(c['asof']), 'template': tpl, 'atlas_template': c['prod']['atlas_template'],
                        'atlas_coverage': c['prod']['atlas_coverage'], 'atlas_snapshot_date': str(c['prod']['atlas_snapshot_date'] or ''),
                        'changes': len(c['changes'])}
        return out
