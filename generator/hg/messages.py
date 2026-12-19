"""Messages and bank statements for the Hargrove demo data (step 1: confirmations and settlement).

Each message is one row holding the fields that matter for matching and reconciliation (references, dates, currencies,
amounts, rates, agents, accounts). The full text (Swift MT, ISO 20022 XML, FpML) is rendered by the service when a message
is opened, so a planted error is a change to one field of one row and the rendered message follows.

Tables
  ref_ssi             standard settlement instructions: party, currency, agent BIC, account, ABA routing number
  ref_accounts        Hargrove's cash accounts (nostros) with servicer and the opening balance on 1 Dec 2026
  messages            confirmations (MT300, FpML, platform affirmations, documents), payments (pacs.009, pacs.008),
                      booking notices (camt.054) and statements (camt.053)
  statement_entries   the entries of each camt.053, as the bank booked them
"""
import json, random, uuid, zlib
import pandas as pd
from datetime import date, datetime, timedelta

FX = ('FX Spot', 'FX Forward', 'FX Swap')
SWAPS = ('Interest Rate Swap', 'Cross-Currency Swap')

ENTITY_BIC = {'HGB-NY': 'HRGVUS33', 'HGB-LDN': 'HRGVGB2L', 'HGB-FRA': 'HRGVDEFF', 'HGB-TOR': 'HRGVCATT'}
HG_LEI = 'ZZHARGROVEUSBK000065'
HG_ABA = '026099998'

# Hargrove's accounts: USD at the Federal Reserve (master account), the other currencies with its own branches
ACCOUNTS = {
    'USD': dict(account_id=HG_ABA, servicer_bic='FRNYUS33', servicer='Federal Reserve Bank of New York, master account',
                agent_bic='HRGVUS33', rail='Fedwire Funds', clr='FDW', tz='-05:00', base=2_450_000_000.0, svc_ref='FW'),
    'EUR': dict(account_id='HRGVNY-EUR-0001', servicer_bic='HRGVDEFF', servicer='Hargrove Bank, N.A., Frankfurt Branch',
                agent_bic='HRGVDEFF', rail='T2 (TARGET)', clr='TGT', tz='+01:00', base=180_000_000.0, svc_ref='T2'),
    'GBP': dict(account_id='HRGVNY-GBP-0001', servicer_bic='HRGVGB2L', servicer='Hargrove Bank, N.A., London Branch',
                agent_bic='HRGVGB2L', rail='CHAPS', clr=None, tz='+00:00', base=95_000_000.0, svc_ref='CH'),
    'CAD': dict(account_id='HRGVNY-CAD-0001', servicer_bic='HRGVCATT', servicer='Hargrove Bank, N.A., Toronto Branch',
                agent_bic='HRGVCATT', rail='Lynx', clr=None, tz='-05:00', base=60_000_000.0, svc_ref='LX'),
}

# counterparties settle through their own bank (dealers, CCPs) or their custodian or house bank (funds, corporates)
AGENT = {'C001': 'BSCM', 'C002': 'KMBR', 'C003': 'VRNX', 'C004': 'FNWK', 'C005': 'BSCM', 'C006': 'FNWK', 'C007': 'NLKB',
         'C008': 'VRNX', 'C009': 'BSCM', 'C010': 'BSCM', 'C011': 'MRLW', 'C012': 'KMBR', 'C013': 'FNWK',
         'C014': 'BSCM', 'C015': 'BSCM', 'C016': 'KMBR', 'C017': 'PMRY', 'C018': 'WNDL', 'C019': 'KMBR',
         'C020': 'FNWK', 'C021': 'BSCM', 'C022': 'VRNX', 'C023': 'NLKB', 'C024': 'BSCM', 'C025': 'FLKR',
         'C026': 'FNWK', 'C027': 'KMBR', 'C028': 'FNWK', 'C029': 'KMBR', 'C030': 'MRLW', 'C031': 'NLKB',
         'CCP1': 'LCHC', 'CCP2': 'CMEC', 'CCP3': 'EUXC', 'CCP4': 'FICC'}
AGENT_NAME = {'BSCM': 'Bascom Bank and Trust', 'KMBR': 'Kimbrough Bank', 'VRNX': 'Banque Vernoux', 'FNWK': 'Fenwick Bank plc',
              'NLKB': 'Northlake Bank of Canada', 'MRLW': 'Marlowe Bank AG', 'PMRY': 'Pomeroy Securities LLC',
              'WNDL': 'Wendlinger Bank', 'FLKR': 'Falkenrath Privatbank AG',
              'LCHC': 'LCH SwapClear', 'CMEC': 'CME Clearing', 'EUXC': 'Eurex Clearing', 'FICC': 'FICC'}
LOC = {'USD': 'US33', 'EUR': 'DEFF', 'GBP': 'GB2L', 'CAD': 'CATT'}
ABA = {'MRLW': '026099894', 'VRNX': '026099985', 'BSCM': '026099971', 'KMBR': '026099964', 'FNWK': '026099957', 'NLKB': '026099943',
       'PMRY': '026099887', 'WNDL': '026099870', 'FLKR': '026099863',
       'LCHC': '026099936', 'CMEC': '026099929', 'EUXC': '026099912', 'FICC': '026099905'}
CONF_PLATFORM = 'FX affirmation platform'
SWAP_PLATFORM = 'OSTTRA'


def agent_bic(cpty_id, ccy):
    return AGENT.get(cpty_id, 'BSCM') + LOC[ccy]


def is_fi(cp):
    return cp['type'] in ('dealer', 'CCP')


def ssi_rows(counterparties):
    rows = []
    for ccy, a in ACCOUNTS.items():
        rows.append(dict(party_id='HARGROVE', party_name='Hargrove Bank, N.A.', ccy=ccy, agent_bic=a['agent_bic'], agent_name=a['servicer'],
                         account=a['account_id'], aba=HG_ABA if ccy == 'USD' else None, rail=a['rail'], is_fi=True))
    for cp in counterparties:
        for ccy in ACCOUNTS:
            pre = AGENT[cp['cpty_id']]
            rows.append(dict(party_id=cp['cpty_id'], party_name=cp['name'], ccy=ccy, agent_bic=pre + LOC[ccy], agent_name=AGENT_NAME[pre],
                             account=None if is_fi(cp) else f"{cp['cpty_id']}-{ccy}-{zlib.crc32(cp['name'].encode()) % 9000000 + 1000000}",
                             aba=ABA.get(pre) if ccy == 'USD' else None, rail=ACCOUNTS[ccy]['rail'], is_fi=is_fi(cp)))
    return rows


def common_ref(bic_a, bic_b, rate):
    """MT300 field 22C: bank and location codes of both parties in alphabetical order around four digits of the rate."""
    digits = ''.join(ch for ch in f'{rate:.6f}'.rstrip('0') if ch.isdigit()).lstrip('0')
    code = (digits[-4:] if len(digits) >= 4 else digits.rjust(4, '0'))
    a, b = sorted([bic_a[:4] + bic_a[6:8], bic_b[:4] + bic_b[6:8]])
    return a + code + b


class Builder:
    def __init__(self, T, CP, trades_rows, legs_rows, flows_df, payments_df, conf_df, E, daily, mtd_base, seed=20261215):
        self.T, self.CP, self.E = T, CP, E
        self.tr = {r['trade_id']: r for r in trades_rows}
        self.legs = {}
        for l in legs_rows:
            self.legs.setdefault(l['trade_id'], []).append(l)
        self.flows, self.pay, self.conf = flows_df, payments_df.copy(), conf_df
        self.daily, self.mtd = daily, mtd_base
        self.rnd = random.Random(seed)
        self.msgs, self.entries = [], []
        self.secs, self.rep, self.margin, self.obs = {}, None, None, daily[-1]   # set by build_base before build()

    # ---------------- helpers
    def mid(self):
        return f'M{len(self.msgs) + 1:06d}'

    def add(self, **k):
        k.setdefault('msg_id', self.mid())
        for c in ('trade_id', 'flow_id', 'related_ref', 'uti', 'trade_date', 'value_date', 'maturity', 'ccy', 'amount', 'ccy2', 'amount2',
                  'rate', 'index_name', 'account_agent', 'account', 'cpty_agent', 'end_to_end_id', 'uetr', 'payment_ref'):
            k.setdefault(c, None)
        k['fields_json'] = json.dumps(k.pop('fields', {}), default=str)
        self.msgs.append(k)
        return k['msg_id']

    def their_ref(self, cpty_id, tag, suffix=''):
        return f"{AGENT[cpty_id]}-{tag}-{self.rnd.randint(100000, 999999)}{suffix}"

    def uuid(self):
        return str(uuid.UUID(int=self.rnd.getrandbits(128), version=4))

    # ---------------- confirmations
    def fx_confirmations(self, t):
        tr, cp = self.tr[t['trade_id']], self.CP[t['cpty_id']]
        ours = ENTITY_BIC[tr['entity_id']]
        cpb = cp.get('bic') or None
        conf = self.conf[self.conf.trade_id == t['trade_id']].iloc[0]
        fl = self.flows[self.flows.trade_id == t['trade_id']]
        legs = [l for l in ('near', 'far') if (fl.leg == l).any()] or [None]
        for k, leg in enumerate(legs):
            g = fl[fl.leg == leg] if leg else fl
            buy, sell = g[g.amount > 0].iloc[0], g[g.amount < 0].iloc[0]
            rate = t['near_rate'] if leg == 'near' else t['rate']
            sfx = {'near': 'N', 'far': 'F'}.get(leg, '')
            ref = t['trade_id'] + sfx
            fields = dict(leg=leg or 'single', pair=t['pair'], party_a=ours, party_b=cpb, party_b_name=cp['name'], party_b_lei=cp['lei'],
                          common_ref=common_ref(ours, cpb or 'UKWNXXXX', rate), master='ISDA', jurisdiction='CFTC' if tr['entity_id'] == 'HGB-NY' else 'UKEMIR',
                          channel=conf.method)
            sent = pd.Timestamp(conf.sent_at).to_pydatetime() + timedelta(minutes=k)
            lg = f", {leg} leg" if leg else ''
            self.add(trade_id=t['trade_id'], flow_id=buy.flow_id, event='confirmation', step='Confirmation' + lg, system='Confirmation platform',
                     direction='out', standard='Swift MT', msg_type='MT300', sender=ours, receiver=cpb or cp['name'], sent_at=sent, status='Sent',
                     reference=ref, uti=t.get('uti') or None, trade_date=t['trade_date'], value_date=buy.pay_date, ccy=buy.ccy, amount=float(buy.amount),
                     ccy2=sell.ccy, amount2=float(-sell.amount), rate=float(rate), account_agent=ACCOUNTS[buy.ccy]['agent_bic'],
                     cpty_agent=agent_bic(t['cpty_id'], sell.ccy), fields=fields)
            back = pd.Timestamp(conf.matched_at).to_pydatetime() - timedelta(minutes=3 - k)
            if cp['type'] == 'dealer':
                f2 = dict(fields, party_a=cpb, party_b=ours, party_b_name='Hargrove Bank, N.A.', party_b_lei=HG_LEI)
                self.add(trade_id=t['trade_id'], flow_id=buy.flow_id, event='confirmation', step='Counterparty confirmation' + lg, system='Confirmation platform',
                         direction='in', standard='Swift MT', msg_type='MT300', sender=cpb, receiver=ours, sent_at=back, status='Matched',
                         reference=self.their_ref(t['cpty_id'], 'FX', sfx), related_ref=ref, uti=t.get('uti') or None, trade_date=t['trade_date'],
                         value_date=buy.pay_date, ccy=sell.ccy, amount=float(-sell.amount), ccy2=buy.ccy, amount2=float(buy.amount), rate=float(rate),
                         account_agent=agent_bic(t['cpty_id'], sell.ccy), cpty_agent=ACCOUNTS[buy.ccy]['agent_bic'], fields=f2)
            elif cp['type'] == 'corporate':
                self.add(trade_id=t['trade_id'], flow_id=buy.flow_id, event='confirmation', step='Signed confirmation returned' + lg, system='Confirmation platform',
                         direction='in', standard='Document', msg_type='Signed confirmation', sender=cp['name'], receiver=ours, sent_at=back,
                         status='Matched', reference=f"{ref}-SIGNED", related_ref=ref, trade_date=t['trade_date'], value_date=buy.pay_date,
                         ccy=buy.ccy, amount=float(buy.amount), ccy2=sell.ccy, amount2=float(-sell.amount), rate=float(rate),
                         account_agent=ACCOUNTS[buy.ccy]['agent_bic'], cpty_agent=agent_bic(t['cpty_id'], sell.ccy),
                         fields=dict(fields, signed_by=f"Treasury, {cp['name']}", channel='Email, PDF'))
            else:
                self.add(trade_id=t['trade_id'], flow_id=buy.flow_id, event='confirmation', step='Client affirmation' + lg, system='Confirmation platform',
                         direction='in', standard='Platform', msg_type='Affirmation', sender=CONF_PLATFORM, receiver=ours, sent_at=back, status='Affirmed',
                         reference=self.their_ref(t['cpty_id'], 'AFF', sfx), related_ref=ref, trade_date=t['trade_date'], value_date=buy.pay_date,
                         ccy=buy.ccy, amount=float(buy.amount), ccy2=sell.ccy, amount2=float(-sell.amount), rate=float(rate),
                         account_agent=ACCOUNTS[buy.ccy]['agent_bic'], cpty_agent=agent_bic(t['cpty_id'], sell.ccy),
                         fields=dict(fields, affirmed_by=cp.get('manager') or cp['name'], platform=CONF_PLATFORM))

    def swap_confirmations(self, t):
        tr, cp = self.tr[t['trade_id']], self.CP[t['cpty_id']]
        ours = ENTITY_BIC[tr['entity_id']]
        conf = self.conf[self.conf.trade_id == t['trade_id']].iloc[0]
        legs = self.legs[t['trade_id']]
        l1 = legs[0]
        l2 = legs[1] if len(legs) > 1 else None
        econ = dict(trade_id=t['trade_id'], uti=t.get('uti') or None, trade_date=t['trade_date'], value_date=l1['effective'], maturity=l1['maturity'],
                    ccy=l1['ccy'], amount=float(l1['notional']), ccy2=l2['ccy'] if l2 and l2['ccy'] != l1['ccy'] else None,
                    amount2=float(l2['notional']) if l2 and l2['ccy'] != l1['ccy'] else None, rate=float(t['rate']), index_name=t.get('index') or None)
        legs_j = [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in l.items() if k != 'trade_id'} for l in legs]
        exe = self.CP[t['executing_cpty']] if t.get('executing_cpty') else None
        fields = dict(legs=legs_j, party_a=ours, party_a_lei=HG_LEI, party_b=(exe or cp)['name'], party_b_lei=(exe or cp)['lei'],
                      product=t['product'], platform=SWAP_PLATFORM, channel=conf.method)
        sent = pd.Timestamp(conf.sent_at).to_pydatetime()
        back = pd.Timestamp(conf.matched_at).to_pydatetime()
        if t.get('cleared_at'):
            ref = f"{t['trade_id']}-CLR"
            self.add(event='confirmation', step='Submitted for clearing', system='Confirmation platform', direction='out', standard='FpML 5.12',
                     msg_type='requestClearing', sender=ours, receiver=f"{SWAP_PLATFORM}, for {t['cleared_at']}", sent_at=sent, status='Sent',
                     reference=ref, fields=dict(fields, ccp=t['cleared_at'], executing=exe['name'] if exe else None), **econ)
            self.add(event='clearing', step='Cleared', system='Confirmation platform', direction='in', standard='FpML 5.12', msg_type='clearingConfirmed',
                     sender=t['cleared_at'], receiver=ours, sent_at=back, status='Cleared', reference=self.their_ref(t['cpty_id'], 'CLR'), related_ref=ref,
                     fields=dict(fields, ccp=t['cleared_at'], executing=exe['name'] if exe else None, party_b=t['cleared_at'],
                                 party_b_lei=cp['lei'], novated_from=exe['name'] if exe else None), **econ)
            return
        ref = f"{t['trade_id']}-CNF"
        self.add(event='confirmation', step='Confirmation submitted', system='Confirmation platform', direction='out', standard='FpML 5.12',
                 msg_type='requestConfirmation', sender=ours, receiver=SWAP_PLATFORM, sent_at=sent, status='Sent', reference=ref, fields=fields, **econ)
        if cp['type'] == 'corporate':
            self.add(event='confirmation', step='Long-form confirmation sent', system='Confirmation platform', direction='out', standard='Document',
                     msg_type='Long-form confirmation', sender=ours, receiver=cp['name'], sent_at=sent + timedelta(minutes=5), status='Sent',
                     reference=f"{t['trade_id']}-LFC", fields=dict(fields, channel='OSTTRA Connect, PDF'), **econ)
            self.add(event='confirmation', step='Signed confirmation returned', system='Confirmation platform', direction='in', standard='Document',
                     msg_type='Signed confirmation', sender=cp['name'], receiver=ours, sent_at=back, status='Matched', reference=f"{t['trade_id']}-LFC-SIGNED",
                     related_ref=f"{t['trade_id']}-LFC", fields=dict(fields, signed_by=f"Treasury, {cp['name']}"), **econ)
        else:
            self.add(event='confirmation', step='Matched on the platform', system='Confirmation platform', direction='in', standard='FpML 5.12',
                     msg_type='confirmationStatus', sender=SWAP_PLATFORM, receiver=ours, sent_at=back, status='Matched',
                     reference=self.their_ref(t['cpty_id'], 'SWP'), related_ref=ref, fields=dict(fields, submitted_by=cp['name']), **econ)

    # ---------------- payments and booking notices
    def end_to_end(self, t, flow):
        if t['product'] in FX:
            return t['trade_id'] + {'near': 'N', 'far': 'F'}.get(flow.leg, '')
        if t['product'] == 'Bond':
            return f"{t['trade_id']}-DVP"
        if t['product'] == 'Repo':
            return f"{t['trade_id']}-{'ST' if flow.pay_date == t['value_date'] else 'MT'}"
        return flow.flow_id

    def payments(self):
        tmap = {t['trade_id']: t for t in self.T}
        fl = self.flows
        out = []
        for i, r in self.pay.iterrows():
            t = tmap[r.trade_id]
            cand = fl[(fl.trade_id == r.trade_id) & (fl.pay_date == r.value_date) & (fl.ccy == r.ccy) & (fl.kind == r.kind)]
            cand = cand.iloc[(cand.amount - r.amount).abs().argsort()[:1]]
            flow = cand.iloc[0]
            cp = self.CP[t['cpty_id']]
            acc = ACCOUNTS[r.ccy]
            e2e_ours = self.end_to_end(t, flow)
            pay = r.amount < 0
            e2e = e2e_ours if pay else (f"DTC-CPN-{self.rnd.randint(100000, 999999)}" if r.kind == 'coupon' else self.their_ref(
                t['cpty_id'], {'principal': 'FX', 'settlement': 'DVP', 'repo': 'REPO'}.get(r.kind, 'SWP'),
                {'near': 'N', 'far': 'F'}.get(flow.leg, '') if t['product'] in FX else ''))
            msg_id = None
            vd = r.value_date
            hh = 8 + (i % 5)
            sent = datetime.combine(vd, datetime.min.time()) + timedelta(hours=hh, minutes=(7 * i) % 60)
            if t['product'] in FX + SWAPS:
                typ = 'pacs.009.001.08' if is_fi(cp) else 'pacs.008.001.08'
                ssi_ag = agent_bic(t['cpty_id'], r.ccy)
                ssi_acct = None if is_fi(cp) else f"{cp['cpty_id']}-{r.ccy}-{zlib.crc32(cp['name'].encode()) % 9000000 + 1000000}"
                common = dict(trade_id=r.trade_id, flow_id=flow.flow_id, event='payment', system='Payments and nostro', value_date=vd, ccy=r.ccy,
                              amount=float(abs(r.amount)), uetr=r.uetr, end_to_end_id=e2e,
                              fields=dict(kind=r.kind, clr=acc['clr'], rail=acc['rail'], purpose='FREX' if t['product'] in FX else 'SWAP',
                                          dbtr_lei=HG_LEI if pay else cp['lei'], cdtr_lei=cp['lei'] if pay else HG_LEI,
                                          dbtr=('Hargrove Bank, N.A.' if pay else cp['name']), cdtr=(cp['name'] if pay else 'Hargrove Bank, N.A.'),
                                          dbtr_bic=('HRGVUS33' if pay else cp.get('bic')), cdtr_bic=(cp.get('bic') if pay else 'HRGVUS33'),
                                          instg_aba=(HG_ABA if pay else ABA.get(AGENT[t['cpty_id']])) if r.ccy == 'USD' else None,
                                          instd_aba=(ABA.get(AGENT[t['cpty_id']]) if pay else HG_ABA) if r.ccy == 'USD' else None))
                if pay:
                    msg_id = self.add(step=f"Pay {r.ccy} {abs(r.amount):,.2f}", direction='out', standard='ISO 20022', msg_type=typ,
                                      sender=acc['agent_bic'], receiver=ssi_ag, sent_at=sent, status='Settled', reference=f"HRGV{vd:%Y%m%d}T{i + 1:06d}",
                                      account_agent=ssi_ag, account=ssi_acct, cpty_agent=acc['agent_bic'], payment_ref=e2e_ours, **common)
                else:
                    msg_id = self.add(step=f"Receive {r.ccy} {abs(r.amount):,.2f}", direction='in', standard='ISO 20022', msg_type=typ,
                                      sender=ssi_ag, receiver=acc['agent_bic'], sent_at=sent, status='Settled',
                                      reference=f"{AGENT[t['cpty_id']]}{vd:%Y%m%d}{self.rnd.randint(10000, 99999)}",
                                      account_agent=acc['agent_bic'], account=acc['account_id'], cpty_agent=ssi_ag, payment_ref=e2e_ours, **common)
                c2 = dict(common, event='booking notice')
                self.add(step=f"{'Debit' if pay else 'Credit'} notice", direction='in', standard='ISO 20022', msg_type='camt.054.001.08',
                         sender=acc['servicer_bic'], receiver='HRGVUS33', sent_at=sent + timedelta(minutes=4), status='Booked',
                         reference=f"NTF{vd:%y%m%d}{i + 1:05d}", related_ref=msg_id, account=acc['account_id'], account_agent=acc['servicer_bic'],
                         cpty_agent=ssi_ag, payment_ref=e2e_ours, **{k: v for k, v in c2.items() if k not in ('fields',)},
                         fields=dict(common['fields'], cdt_dbt='DBIT' if pay else 'CRDT'))
            out.append(dict(flow_id=flow.flow_id, end_to_end_id=e2e_ours, cpty_end_to_end_id=None if pay else e2e, msg_id=msg_id))
        for k in ('flow_id', 'end_to_end_id', 'cpty_end_to_end_id', 'msg_id'):
            self.pay[k] = [o[k] for o in out]
        return self.pay

    # ---------------- statements
    def statements(self):
        tmap = {t['trade_id']: t for t in self.T}
        days = list(self.daily)
        prev = [self.mtd] + days[:-1]
        per = {(d, c): [] for d in days for c in ACCOUNTS}
        for r in self.pay.itertuples(index=False):
            if r.value_date in self.daily:
                t = tmap[r.trade_id]
                cp = self.CP[t['cpty_id']]
                pay = r.amount < 0
                if r.kind == 'coupon':      # paid by the issuer's paying agent through DTC, not by the counterparty
                    per[(r.value_date, r.ccy)].append(dict(amount=round(float(r.amount), 2), e2e=r.cpty_end_to_end_id or r.end_to_end_id, uetr=r.uetr,
                                                            agent='DTCYUS33', btc='SECU / CUST / INTR', info=f"Coupon, {t.get('security', '')}"))
                    continue
                if t['product'] in ('Bond', 'Repo'):
                    btc = 'SECU / SETT / DVPM' if t['product'] == 'Bond' else 'SECU / SETT / REPO'
                else:
                    btc = f"PMNT / {'ICDT' if pay else 'RCDT'} / {'FICT' if is_fi(cp) else 'ESCT'}"
                per[(r.value_date, r.ccy)].append(dict(amount=round(float(r.amount), 2), e2e=r.end_to_end_id if pay else (r.cpty_end_to_end_id or r.end_to_end_id),
                                                        uetr=r.uetr, agent=agent_bic(t['cpty_id'], r.ccy), btc=btc,
                                                        info=f"{'To' if pay else 'From'} {cp['name']}"))
        # futures variation margin: one entry per clearing house, currency and day
        for p_, d in zip(prev, days):
            vm = {}
            for t in self.T:
                if t['product'] != 'Future' or t['trade_date'] > d:
                    continue
                cd = self.E.state(t, d)[1].get(t['ccy'], 0.0)
                cpv = self.E.state(t, p_)[1].get(t['ccy'], 0.0) if t['trade_date'] <= p_ else 0.0
                # each trade's margin rounded to the cent, as the ledger posts it, then summed for the clearing house
                vm[(t['cleared_at'], t['cpty_id'], t['ccy'])] = vm.get((t['cleared_at'], t['cpty_id'], t['ccy']), 0.0) + round(cd - cpv, 2)
            for (ccp, cid, c), v in sorted(vm.items()):
                if round(v, 2):
                    per[(d, c)].append(dict(amount=round(v, 2), e2e=f"{AGENT[cid]}-VM-{d:%Y%m%d}", uetr=self.uuid(), agent=agent_bic(cid, c),
                                            btc='DERV / LFUT / MARG', info=f"{ccp}, futures variation margin"))
        seq = {c: 100 for c in ACCOUNTS}
        n = 0
        for d in days:
            for c, acc in ACCOUNTS.items():
                seq[c] += 1
                sid = f"STM{d:%y%m%d}{c}{seq[c]:04d}"
                mid = self.add(event='statement', step=f"Statement {d:%m/%d/%y}", system='Payments and nostro', direction='in', standard='ISO 20022',
                               msg_type='camt.053.001.08', sender=acc['servicer_bic'], receiver='HRGVUS33',
                               sent_at=datetime.combine(d, datetime.min.time()) + timedelta(hours=18, minutes=30), status='Received', reference=sid,
                               value_date=d, ccy=c, account=acc['account_id'], account_agent=acc['servicer_bic'],
                               fields=dict(electronic_seq=seq[c], servicer=acc['servicer'], tz=acc['tz']))
                for k, e in enumerate(per[(d, c)], 1):
                    n += 1
                    self.entries.append(dict(entry_id=f"E{n:06d}", msg_id=mid, statement_id=sid, account_id=acc['account_id'], entry_no=k,
                                             booking_date=d, value_date=d, ccy=c, amount=abs(e['amount']), cdt_dbt='CRDT' if e['amount'] > 0 else 'DBIT',
                                             status='BOOK', acct_svcr_ref=f"{acc['svc_ref']}-{d:%m%d}-{20000 + n * 7 % 9999:05d}",
                                             end_to_end_id=e['e2e'], uetr=e['uetr'], counterparty_agent=e['agent'], bank_tx_code=e['btc'],
                                             info=e['info']))
        return self.entries

    def accounts(self, cash_at_mtd):
        rows = []
        for c, a in ACCOUNTS.items():
            rows.append(dict(ccy=c, account_id=a['account_id'], servicer_bic=a['servicer_bic'], servicer=a['servicer'], rail=a['rail'],
                             ledger_account='1010-' + c, opening_date=self.daily[0], opening_balance=round(a['base'] + cash_at_mtd.get(c, 0.0), 2),
                             house_balance=a['base'], timezone=a['tz']))
        return rows

    # ---------------- step 4: bonds, repo and futures post-trade
    def tdt(self, t, minutes=0):
        return datetime.combine(t['trade_date'], datetime.strptime(t['trade_time'], '%H:%M').time()) + timedelta(minutes=minutes)

    def place(self, sec_id):
        from .refdata import SECURITIES
        return {'UST': ('FRNYUS33', 'Fedwire Securities Service'), 'CORP_USD_A': ('DTCYUS33', 'The Depository Trust Company'),
                'DBR': ('DAKVDEFF', 'Clearstream Banking AG, Frankfurt'), 'FRTR': ('SICVFRPP', 'Euroclear France'),
                'CORP_EUR_A': ('MGTCBEBE', 'Euroclear Bank')}[SECURITIES[sec_id].issuer_key]

    SAFE = {'FRNYUS33': 'HRGV-FWS-0001', 'DTCYUS33': 'DTC-0907', 'DAKVDEFF': 'CBF-7781', 'SICVFRPP': 'EFR-31207', 'MGTCBEBE': 'EB-94410'}

    def securities(self, t):
        """Bonds: confirmation (DTCC CTM for USD bonds, MT518 for the Bund), settlement instruction (sese.023) and
        confirmation (sese.025). Repo: platform confirmation, then an instruction and a confirmation for each leg."""
        tr, cp = self.tr[t['trade_id']], self.CP[t['cpty_id']]
        ours = ENTITY_BIC[tr['entity_id']]
        st = self.secs.get(t['trade_id'])
        conf = self.conf[self.conf.trade_id == t['trade_id']]
        c0 = conf.iloc[0] if len(conf) else None
        sent = pd.Timestamp(c0.sent_at).to_pydatetime() if c0 is not None else self.tdt(t, 20)
        back = pd.Timestamp(c0.matched_at).to_pydatetime() if c0 is not None else self.tdt(t, 120)
        if t['product'] == 'Bond':
            sec = t['security_id']
            buy = st['side'] == 'Buy'
            psb, psn = self.place(sec)
            econ = dict(trade_id=t['trade_id'], trade_date=t['trade_date'], value_date=st['settle_date'], ccy=t['ccy'], amount=float(st['net_amount']),
                        amount2=float(st['quantity']), rate=float(st['price']), end_to_end_id=f"{t['trade_id']}-DVP")
            f = dict(isin=sec, security=t.get('security'), side=st['side'], principal=st['principal'], accrued=st['accrued_amount'],
                     accrued_days=st['accrued_days'], yield_pct=st['yield_pct'], place=psb, place_name=psn, safekeeping=self.SAFE[psb],
                     cpty_agent=agent_bic(t['cpty_id'], t['ccy']), cpty_name=cp['name'], cpty_lei=cp['lei'], price_display=st['price_display'])
            if t['ccy'] == 'USD':
                ref = f"{t['trade_id']}-CTM"
                self.add(event='confirmation', step='Confirmation to the client', system='Confirmation platform', direction='out', standard='FIX 4.4',
                         msg_type='FIX 35=AK Confirmation', sender=ours, receiver='DTCC CTM', sent_at=sent, status='Sent', reference=ref, fields=f, **econ)
                self.add(event='confirmation', step='Matched on CTM', system='Confirmation platform', direction='in', standard='Platform',
                         msg_type='CTM match status', sender='DTCC CTM', receiver=ours, sent_at=back, status='Matched', reference=self.their_ref(t['cpty_id'], 'CTM'),
                         related_ref=ref, fields=dict(f, platform='DTCC CTM'), **econ)
            else:
                ref = f"{t['trade_id']}-518"
                self.add(event='confirmation', step='Confirmation to the client', system='Confirmation platform', direction='out', standard='Swift MT',
                         msg_type='MT518', sender=ours, receiver=f['cpty_agent'], sent_at=sent, status='Sent', reference=ref, fields=f, **econ)
                self.add(event='confirmation', step="Client's confirmation", system='Confirmation platform', direction='in', standard='Swift MT',
                         msg_type='MT518', sender=f['cpty_agent'], receiver=ours, sent_at=back, status='Matched', reference=self.their_ref(t['cpty_id'], 'SEC'),
                         related_ref=ref, fields=dict(f, side='Sell' if buy else 'Buy', mirror=True), **econ)
            sref = f"{t['trade_id']}-SI"
            self.add(event='securities settlement', step='Settlement instruction', system='Payments and nostro', direction='out', standard='ISO 20022',
                     msg_type='sese.023.001.09', sender=ours, receiver=psb, sent_at=back + timedelta(minutes=15), status='Matched', reference=sref,
                     account=self.SAFE[psb], account_agent=psb, cpty_agent=f['cpty_agent'], fields=dict(f, movement='RECE' if buy else 'DELI', payment='APMT'), **econ)
            if st['settle_date'] <= self.obs:
                self.add(event='securities settlement', step='Settled', system='Payments and nostro', direction='in', standard='ISO 20022',
                         msg_type='sese.025.001.09', sender=psb, receiver=ours,
                         sent_at=max(datetime.combine(st['settle_date'], datetime.min.time()) + timedelta(hours=11, minutes=5), back + timedelta(minutes=60)),
                         status='Settled',
                         reference=f"{psb[:4]}{st['settle_date']:%y%m%d}{self.rnd.randint(10000, 99999)}", related_ref=sref, account=self.SAFE[psb],
                         account_agent=psb, cpty_agent=f['cpty_agent'], fields=dict(f, movement='RECE' if buy else 'DELI', payment='APMT'), **econ)
        else:   # repo
            lends = 'lends' in t['direction']
            coll = t['collateral']
            psb, psn = self.place(coll)
            face = round(t['notional'] * 1.02 / 1e6) * 1e6
            ref = f"{t['trade_id']}-RPC"
            fl = sorted([f for f in t['flows']], key=lambda f: f.pay)
            far_amt = abs(fl[-1].amount)
            f = dict(isin=coll, collateral=coll, face=face, place=psb, place_name=psn, safekeeping=self.SAFE[psb], cpty_agent=agent_bic(t['cpty_id'], t['ccy']),
                     cpty_name=cp['name'], cpty_lei=cp['lei'], repo_rate=t['rate'], start=t['value_date'], end=t['maturity'], repurchase_amount=far_amt,
                     side='Reverse repo: the bank lends cash and receives collateral' if lends else 'Repo: the bank borrows cash and delivers collateral')
            econ = dict(trade_id=t['trade_id'], trade_date=t['trade_date'], value_date=t['value_date'], maturity=t['maturity'], ccy=t['ccy'],
                        amount=float(t['notional']), amount2=face, rate=float(t['rate']))
            self.add(event='confirmation', step='Repo confirmation', system='Confirmation platform', direction='out', standard='Platform', msg_type='Repo confirmation',
                     sender=ours, receiver='Repo platform', sent_at=sent, status='Sent', reference=ref, fields=f, **econ)
            self.add(event='confirmation', step='Repo confirmation matched', system='Confirmation platform', direction='in', standard='Platform',
                     msg_type='Repo confirmation', sender='Repo platform', receiver=ours, sent_at=back, status='Matched', reference=self.their_ref(t['cpty_id'], 'RPO'),
                     related_ref=ref, fields=dict(f, confirmed_by=cp['name']), **econ)
            for leg, d, cash in (('ST', t['value_date'], float(t['notional'])), ('MT', t['maturity'], far_amt)):
                rece = (leg == 'ST') == lends        # reverse repo: receive collateral at start, deliver at maturity
                sref = f"{t['trade_id']}-{leg}"
                e = dict(econ, value_date=d, amount=cash, end_to_end_id=sref)
                ff = dict(f, movement='RECE' if rece else 'DELI', payment='APMT', leg='opening leg' if leg == 'ST' else 'closing leg')
                self.add(event='securities settlement', step=f"Settlement instruction, {ff['leg']}", system='Payments and nostro', direction='out',
                         standard='ISO 20022', msg_type='sese.023.001.09', sender=ours, receiver=psb, sent_at=back + timedelta(minutes=10), status='Matched',
                         reference=sref + '-SI', account=self.SAFE[psb], account_agent=psb, cpty_agent=ff['cpty_agent'], fields=ff, **e)
                if d <= self.obs:
                    self.add(event='securities settlement', step=f"Settled, {ff['leg']}", system='Payments and nostro', direction='in', standard='ISO 20022',
                             msg_type='sese.025.001.09', sender=psb, receiver=ours,
                             sent_at=max(datetime.combine(d, datetime.min.time()) + timedelta(hours=10, minutes=40), back + timedelta(minutes=55)),
                             status='Settled', reference=f"{psb[:4]}{d:%y%m%d}{self.rnd.randint(10000, 99999)}", related_ref=sref + '-SI', account=self.SAFE[psb],
                             account_agent=psb, cpty_agent=ff['cpty_agent'], fields=ff, **e)

    def futures(self, t):
        tr = self.tr[t['trade_id']]
        st = self.secs.get(t['trade_id'])
        self.add(trade_id=t['trade_id'], event='clearing', step='Trade registered at the clearing house', system='Confirmation platform', direction='in',
                 standard='FIXML 5.0 SP2', msg_type='FIXML TrdCaptRpt', sender=t['cleared_at'], receiver=ENTITY_BIC[tr['entity_id']], sent_at=self.tdt(t, 1),
                 status='Cleared', reference=self.their_ref(t['cpty_id'], 'TCR'), trade_date=t['trade_date'], value_date=t['trade_date'], maturity=t['maturity'],
                 ccy=t['ccy'], amount=float(abs(t['contracts'])), rate=float(t['rate']),
                 fields=dict(contract=t['contract'], name=t['future'].name, exchange=t['future'].exchange, side=st['side'], price_display=st['price_display'],
                             account='HRGV-HOUSE', point_value=t['future'].point_value))

    # ---------------- regulatory reporting
    def regulatory(self, t):
        tr, cp = self.tr[t['trade_id']], self.CP[t['cpty_id']]
        ours = ENTITY_BIC[tr['entity_id']]
        rows = self.rep[self.rep.trade_id == t['trade_id']]
        for r in rows.itertuples(index=False):
            sub = pd.Timestamp(r.submitted_at).to_pydatetime()
            emir = 'EMIR' in r.regime
            typ = 'auth.030.001.03' if emir else 'Part 45 submission'
            legs = self.legs.get(t['trade_id'], [])
            l1 = legs[0] if legs else {}
            econ = dict(trade_id=t['trade_id'], uti=r.uti, trade_date=t['trade_date'], value_date=t['value_date'], maturity=t['maturity'], ccy=t['ccy'],
                        amount=float(t['notional']), ccy2=t.get('ccy2') or None, amount2=float(t['notional2']) if t.get('notional2') else None,
                        rate=float(t['rate']))
            f = dict(regime=r.regime, repository=r.repository, action=r.action, reporting_lei=HG_LEI, other_lei=cp['lei'], other_name=cp['name'],
                     product=t['product'], asset_class='FX' if t['product'] in FX else 'IR', cleared='Y' if t.get('cleared_at') else 'N',
                     ccp=t.get('cleared_at'), execution_ts=self.tdt(t).isoformat(), index=t.get('index'), legs=[{k: (v.isoformat() if isinstance(v, date) else v)
                                                                                                         for k, v in l.items() if k != 'trade_id'} for l in legs])
            ref = f"{t['trade_id']}-{'EMIR' if emir else 'P45'}"
            self.add(event='trade report', step=f"Reported to {r.repository}", system='Trade repository', direction='out',
                     standard='ISO 20022' if emir else 'DTCC DDR', msg_type=typ, sender=ours, receiver=r.repository, sent_at=sub, status='Sent', reference=ref,
                     fields=f, **econ)
            self.add(event='trade report', step='Acknowledged', system='Trade repository', direction='in', standard='ISO 20022' if emir else 'DTCC DDR',
                     msg_type='auth.031.001.01' if emir else 'DDR acknowledgement', sender=r.repository, receiver=ours, sent_at=sub + timedelta(minutes=2),
                     status=r.status, reference=f"ACK-{self.rnd.randint(1000000, 9999999)}", related_ref=ref, fields=dict(f, outcome='ACPT'), **econ)

    def bond_reporting(self, t):
        tr = self.tr[t['trade_id']]
        ours = ENTITY_BIC[tr['entity_id']]
        st = self.secs[t['trade_id']]
        cp = self.CP[t['cpty_id']]
        econ = dict(trade_id=t['trade_id'], trade_date=t['trade_date'], value_date=st['settle_date'], ccy=t['ccy'], amount=float(st['quantity']),
                    rate=float(st['price']))
        f = dict(isin=t['security_id'], side=st['side'], cpty_name=cp['name'], cpty_lei=cp['lei'], execution_ts=self.tdt(t).isoformat(),
                 yield_pct=st['yield_pct'], capacity='Principal')
        if t['ccy'] == 'USD':
            ref = 'HRGSGV' + t['trade_id'][-4:]
            self.add(event='trade report', step='TRACE report', system='Trade repository', direction='out', standard='FIX 4.4',
                     msg_type='FIX 35=AE TradeCaptureReport', sender=ours, receiver='FINRA TRACE', sent_at=self.tdt(t, 6), status='Sent', reference=ref,
                     fields=dict(f, venue='OTC'), **econ)
            self.add(event='trade report', step='TRACE acknowledgement', system='Trade repository', direction='in', standard='FIX 4.4',
                     msg_type='FIX 35=AR TradeCaptureReportAck', sender='FINRA TRACE', receiver=ours, sent_at=self.tdt(t, 7), status='Accepted',
                     reference=f"TRC{self.rnd.randint(10000000, 99999999)}", related_ref=ref, fields=f, **econ)
        else:
            ref = f"{t['trade_id']}-TXR"
            self.add(event='trade report', step='Transaction report', system='Trade repository', direction='out', standard='ISO 20022',
                     msg_type='auth.016.001.03', sender=ours, receiver='Approved reporting mechanism (ARM)', sent_at=self.tdt(t, 240), status='Sent',
                     reference=ref, fields=dict(f, regime='UK MiFIR', venue='XOFF'), **econ)
            self.add(event='trade report', step='ARM acknowledgement', system='Trade repository', direction='in', standard='Platform',
                     msg_type='ARM acknowledgement', sender='Approved reporting mechanism (ARM)', receiver=ours, sent_at=self.tdt(t, 245), status='Accepted',
                     reference=f"ARM{self.rnd.randint(10000000, 99999999)}", related_ref=ref, fields=dict(f, regime='UK MiFIR'), **econ)

    # ---------------- collateral: CSA margin calls
    def margin_calls(self):
        for r in self.margin.itertuples(index=False):
            if not str(r.agreement).startswith('CSA'):
                continue
            cid = next(c for c, v in self.CP.items() if v['name'] == r.counterparty)
            we_call = r.call_amount > 0
            when = datetime.combine(r.date, datetime.min.time()) + timedelta(hours=9, minutes=30)
            ref = f"MC-{cid}-{r.date:%Y%m%d}"
            f = dict(agreement=r.agreement, counterparty=r.counterparty, exposure=r.exposure, collateral_before=r.collateral_before, threshold=0,
                     mta=250000, eligible='USD cash', calculation_date=(r.date).isoformat())
            self.add(event='margin call', step='Margin call issued', system='Collateral', direction='out' if we_call else 'in',
                     standard='Platform', msg_type='Margin call', sender='Hargrove Bank, N.A.' if we_call else r.counterparty,
                     receiver=r.counterparty if we_call else 'Hargrove Bank, N.A.', sent_at=when, status='Issued', reference=ref, value_date=r.date,
                     ccy='USD', amount=float(abs(r.call_amount)), fields=dict(f, caller='Hargrove' if we_call else r.counterparty))
            self.add(event='margin call', step='Margin call agreed', system='Collateral', direction='in' if we_call else 'out', standard='Platform',
                     msg_type='Margin call response', sender=r.counterparty if we_call else 'Hargrove Bank, N.A.',
                     receiver='Hargrove Bank, N.A.' if we_call else r.counterparty, sent_at=when + timedelta(hours=2), status='Agreed', reference=ref + '-R',
                     related_ref=ref, value_date=r.date, ccy='USD', amount=float(abs(r.call_amount)), fields=dict(f, response='Full agreement'))

    # ---------------- CDM: execution of each trade and transfer of each settled payment
    def cdm(self, t):
        tr, cp = self.tr[t['trade_id']], self.CP[t['cpty_id']]
        exe = self.CP[t['executing_cpty']] if t.get('executing_cpty') else None
        st = self.secs.get(t['trade_id'])
        legs = [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in l.items() if k != 'trade_id'} for l in self.legs.get(t['trade_id'], [])]
        amt = float(abs(t['contracts'])) if t['product'] == 'Future' else float(t['notional'])
        f = dict(product=t['product'], product_id=tr['product_id'], direction=t.get('direction'), legs=legs, near_rate=t.get('near_rate'),
                 pair=t.get('pair'), security_id=t.get('security_id') or t.get('collateral'), contract=t.get('contract'), cleared_at=t.get('cleared_at'),
                 party_b=cp['name'], party_b_lei=cp['lei'], manager=cp.get('manager') or None, executing=exe['name'] if exe else None,
                 side=st['side'] if st else None, price_display=tr['price_display'], uti=t.get('uti') or None)
        self.add(trade_id=t['trade_id'], event='cdm', step='Trade captured (CDM execution)', system='Front office booking', direction='out',
                 standard='CDM 7.9.0', msg_type='CDM BusinessEvent', sender='Front office trade capture', receiver='Back office booking',
                 sent_at=self.tdt(t, 1), status='Executed', reference=f"{t['trade_id']}-CDM-EXE", uti=t.get('uti') or None,
                 trade_date=t['trade_date'], value_date=t['value_date'], maturity=t['maturity'], ccy=t['ccy'], amount=amt,
                 ccy2=t.get('ccy2') or None, amount2=float(t['notional2']) if t.get('notional2') else None, rate=float(t['rate']),
                 index_name=t.get('index') or None, fields=dict(f, kind='Execution'))

    def cdm_transfers(self):
        tmap = {t['trade_id']: t for t in self.T}
        for r in self.pay.itertuples(index=False):
            t = tmap[r.trade_id]
            cp = self.CP[t['cpty_id']]
            self.add(trade_id=r.trade_id, flow_id=r.flow_id, event='cdm', step='Settled (CDM transfer)', system='Payments and nostro', direction='out',
                     standard='CDM 7.9.0', msg_type='CDM BusinessEvent', sender='Payments', receiver='Back office booking',
                     sent_at=datetime.combine(r.value_date, datetime.min.time()) + timedelta(hours=17), status='Settled',
                     reference=f"{r.flow_id}-CDM-TRF", trade_date=t['trade_date'], value_date=r.value_date, ccy=r.ccy, amount=float(abs(r.amount)),
                     uetr=r.uetr, end_to_end_id=r.end_to_end_id,
                     fields=dict(kind='Transfer', flow_kind=r.kind, payer='Party1' if r.amount < 0 else 'Party2', receiver='Party2' if r.amount < 0 else 'Party1',
                                 party_b=cp['name'], party_b_lei=cp['lei'], product=t['product']))

    def build(self):
        for t in self.T:
            self.cdm(t)
            if t['product'] in FX:
                self.fx_confirmations(t)
            elif t['product'] in SWAPS:
                self.swap_confirmations(t)
            elif t['product'] in ('Bond', 'Repo'):
                self.securities(t)
            elif t['product'] == 'Future':
                self.futures(t)
            if t['product'] in FX + SWAPS:
                self.regulatory(t)
            if t['product'] == 'Bond':
                self.bond_reporting(t)
        pay = self.payments()
        self.cdm_transfers()
        self.margin_calls()
        self.statements()
        self.msgs.sort(key=lambda m: (m['sent_at'], m['msg_id']))
        for i, m in enumerate(self.msgs, 1):     # number in time order; keep references to message ids consistent
            m['_new'] = f'M{i:06d}'
        ren = {m['msg_id']: m['_new'] for m in self.msgs}
        for m in self.msgs:
            m['msg_id'] = m.pop('_new')
            if m.get('related_ref') in ren:
                m['related_ref'] = ren[m['related_ref']]
        for e in self.entries:
            e['msg_id'] = ren[e['msg_id']]
        pay['msg_id'] = [ren.get(x) if x else None for x in pay['msg_id']]
        return self.msgs, self.entries, pay
