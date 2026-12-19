"""Renderers for the step 2 to 4 messages and for CDM: securities confirmations (FIX 35=AK, MT518) and settlement
(sese.023, sese.025), repo and CTM platform messages, clearing house trade registration (FIXML), trade reports (CFTC Part 45
through the DTCC DDR, EMIR auth.030 and its status advice, TRACE FIX 35=AE and 35=AR, MiFIR auth.016), CSA margin calls,
and CDM 7.9.0 business events (execution and transfer).

Layouts follow the published standards; values come from the message row, so an amendment shows in the rendering.
The CDM JSON follows the CDM 7.9.0 layout used in the Atlas; unlike the Atlas samples, it is not run through the FINOS validator."""
import json
from datetime import date, datetime

HG, HG_LEI = 'Hargrove Bank, N.A.', 'ZZHARGROVEUSBK000065'


def iso(d):
    return d.isoformat() if isinstance(d, (date, datetime)) else (d or '')


def money(c, v):
    return f'{c} {v:,.2f}' if v is not None else ''


def ts(dt, tz='-05:00'):
    return dt.strftime('%Y-%m-%dT%H:%M:%S') + tz if isinstance(dt, datetime) else ''


def mt_amt(v):
    i, dec = f'{abs(v):.2f}'.split('.')
    return i + ',' + dec.rstrip('0')


def xml(node, ind=0):
    """node = (tag, value) or (tag, [children]) or (tag, value, {attrs}); None children are skipped."""
    tag, val = node[0], node[1]
    attrs = ''.join(f' {k}="{v}"' for k, v in (node[2] if len(node) > 2 else {}).items())
    pad = '  ' * ind
    if isinstance(val, list):
        kids = [xml(c, ind + 1) for c in val if c is not None]
        return f'{pad}<{tag}{attrs}>\n' + '\n'.join(kids) + f'\n{pad}</{tag}>'
    v = '' if val is None else str(val).replace('&', '&amp;').replace('<', '&lt;')
    return f'{pad}<{tag}{attrs}>{v}</{tag}>'


def doc(ns, root):
    return f'<?xml version="1.0" encoding="utf-8"?>\n<Document xmlns="urn:iso:std:iso:20022:tech:xsd:{ns}">\n' + xml(root, 1) + '\n</Document>'


def fix(pairs):
    body = '|'.join(f'{k}={v}' for k, v in pairs if v is not None and v != '')
    return f'8=FIX.4.4|9={len(body)}|{body}|10=000|'


# ---------------- securities
def fix_ak(m, f):
    side = '1' if f.get('side') == 'Buy' else '2'
    pairs = [(35, 'AK'), (49, m['sender']), (56, 'CTM'), (52, m['sent_at'].strftime('%Y%m%d-%H:%M:%S') if m['sent_at'] else ''), (664, m['reference']),
             (666, 0), (773, 1), (665, 1), (60, m['sent_at'].strftime('%Y%m%d-%H:%M:%S') if m['sent_at'] else ''), (75, m['trade_date'].strftime('%Y%m%d')),
             (55, '[N/A]'), (48, f.get('isin')), (22, 4), (54, side), (80, f"{m['amount2']:.0f}"), (6, f"{m['rate']:.6f}"),
             (381, f"{f.get('principal', 0):.2f}"), (159, f"{f.get('accrued', 0):.2f}"), (118, f"{m['amount']:.2f}"), (64, m['value_date'].strftime('%Y%m%d')),
             (15, m['ccy']), (453, 2), (448, HG_LEI), (447, 'N'), (452, 1), (448, f.get('cpty_lei')), (447, 'N'), (452, 3)]
    rows = [['35=AK', 'Confirmation', 'FIX confirmation sent to DTCC CTM for matching with the client'], ['664 ConfirmID', m['reference'], "The bank's confirmation reference"],
            ['48 / 22', f"{f.get('isin')} / 4 (ISIN)", 'Security'], ['54 Side', side, '1 buy, 2 sell, from the bank'], ['80 AllocQty', f"{m['amount2']:,.0f}", 'Face amount'],
            ['6 AvgPx', f"{m['rate']:.6f} ({f.get('price_display')})", 'Price'], ['381 / 159', f"{f.get('principal', 0):,.2f} / {f.get('accrued', 0):,.2f}", 'Principal and accrued interest'],
            ['118 NetMoney', money(m['ccy'], m['amount']), 'Settlement amount'], ['64 SettlDate', iso(m['value_date']), 'Settlement date']]
    return fix(pairs), rows


def mt518(m, f):
    mirror = f.get('mirror')
    side = f.get('side')
    buy = side == 'Buy'
    lines = [':16R:GENL', f":20C::SEME//{m['reference']}", ':23G:NEWM', ':22F::TRTR//TRAD']
    if m.get('related_ref'):
        lines += [':16R:LINK', f":20C::RELA//{m['related_ref']}", ':16S:LINK']
    lines += [':16S:GENL', ':16R:CONFDET', f":98A::TRAD//{m['trade_date']:%Y%m%d}", f":98A::SETT//{m['value_date']:%Y%m%d}",
              f":90A::DEAL//PRCT/{mt_amt(m['rate'])}", f":22H::BUSE//{'BUYI' if buy else 'SELL'}", ':22H::PAYM//APMT', ':16R:CONFPRTY',
              f":95P::{'SELL' if buy else 'BUYR'}//{m['receiver'] if not mirror else m['sender']}", ':16S:CONFPRTY', f":36B::CONF//FAMT/{mt_amt(m['amount2'])}",
              f":35B:ISIN {f.get('isin')}", ':16S:CONFDET', ':16R:SETDET', ':22F::SETR//TRAD', ':16R:SETPRTY', f":95P::PSET//{f.get('place')}", ':16S:SETPRTY',
              ':16R:AMT', f":19A::SETT//{m['ccy']}{mt_amt(m['amount'])}", ':16S:AMT', ':16S:SETDET']
    text = f"{{1:F01{m['sender']}AXXX0000000000}}{{2:I518{m['receiver']}XXXXN}}{{4:\n" + '\n'.join(lines) + '\n-}'
    rows = [[':20C::SEME', m['reference'], "Sender's reference"], [':22H::BUSE', 'BUYI' if buy else 'SELL', 'Buy or sell, from the sender'],
            [':98A::TRAD / SETT', f"{iso(m['trade_date'])} / {iso(m['value_date'])}", 'Trade and settlement dates'],
            [':90A::DEAL', f"{m['rate']:.4f}", 'Price, percent of face'], [':36B::CONF', f"{m['amount2']:,.0f}", 'Face amount'],
            [':35B:', f.get('isin'), 'Security'], [':95P::PSET', f.get('place'), 'Place of settlement'], [':19A::SETT', money(m['ccy'], m['amount']), 'Settlement amount']]
    return text, rows


def sese(m, f):
    conf = m['msg_type'].startswith('sese.025')
    mv, rece = f.get('movement'), f.get('movement') == 'RECE'
    pty = ('DlvrgSttlmPties' if rece else 'RcvgSttlmPties')
    body = [('TxId', m['reference']) if not conf else ('TxIdDtls', [('AcctOwnrTxId', m['related_ref'])]),
            ('SttlmTpAndAddtlParams', [('SctiesMvmntTp', mv), ('Pmt', f.get('payment', 'APMT'))]),
            ('TradDtls', [('TradDt', [('Dt', [('Dt', iso(m['trade_date']))])]), ('SttlmDt' if not conf else 'EffctvSttlmDt', [('Dt', [('Dt', iso(m['value_date']))])]),
                          ('DealPric', [('Tp', [('Yldd', 'false')]), ('Val', [('Rate', f"{m['rate']:.6f}")])]) if m.get('rate') is not None and 'repo_rate' not in f else None]),
            ('FinInstrmId', [('ISIN', f.get('isin'))]),
            ('QtyAndAcctDtls', [('SttlmQty' if not conf else 'SttldQty', [('Qty', [('FaceAmt', f"{m['amount2']:.2f}")])]), ('SfkpgAcct', [('Id', m['account'])])]),
            ('SttlmPties', [('Dpstry', [('Id', [('AnyBIC', m['account_agent'])])])]),
            (pty, [('Pty1', [('Id', [('AnyBIC', m['cpty_agent'])])])]),
            ('SttlmAmt' if not conf else 'SttldAmt', [('Amt', f"{m['amount']:.2f}", {'Ccy': m['ccy']}), ('CdtDbtInd', 'DBIT' if rece else 'CRDT')])]
    root = ('SctiesSttlmTxConf' if conf else 'SctiesSttlmTxInstr', body)
    rows = [['TxId / AcctOwnrTxId', m['reference'] if not conf else m['related_ref'], "The bank's settlement reference (EndToEndId of the cash entry)"],
            ['SctiesMvmntTp / Pmt', f"{mv} / APMT", 'Receive or deliver the securities, against payment (DVP)'],
            ['Settlement date', iso(m['value_date']), 'Intended (sese.023) or effective (sese.025) settlement date'],
            ['ISIN / face', f"{f.get('isin')} / {m['amount2']:,.0f}", 'Security and quantity'],
            ['SfkpgAcct / Dpstry', f"{m['account']} at {m['account_agent']} ({f.get('place_name')})", "The bank's safekeeping account and the place of settlement"],
            ['Counterparty agent', m['cpty_agent'], f"{'Delivering' if rece else 'Receiving'} agent of {f.get('cpty_name')}"],
            ['SttlmAmt', money(m['ccy'], m['amount']), 'Cash against the securities' + (f", {f.get('leg')}" if f.get('leg') else '')]]
    return doc(m['msg_type'], root), rows


# ---------------- platform messages, documents, margin calls (JSON)
def platform(m, f):
    keep = {k: v for k, v in m.items() if v is not None and k not in ('msg_id', 'event', 'system', 'standard', 'sent_at')}
    keep = {k: (iso(v) if isinstance(v, (date, datetime)) else v) for k, v in keep.items()}
    body = dict(messageType=m['msg_type'], sentAt=ts(m['sent_at']), **keep, details={k: v for k, v in f.items() if k not in ('legs',)})
    rows = [[k, (f'{v:,.2f}' if isinstance(v, float) else str(v)), ''] for k, v in keep.items() if k in
            ('reference', 'related_ref', 'status', 'trade_date', 'value_date', 'maturity', 'ccy', 'amount', 'amount2', 'rate', 'uti')]
    if m['msg_type'] == 'Margin call':
        rows = [['Agreement', f.get('agreement'), 'The credit support annex'], ['Exposure', money('USD', f.get('exposure')), 'Mark-to-market of the trades under the CSA'],
                ['Collateral held', money('USD', f.get('collateral_before')), 'Before this call'], ['Call', money('USD', m['amount']), f"Called by {f.get('caller')}"],
                ['Threshold / MTA', 'USD 0 / USD 250,000', 'No threshold; calls below the minimum transfer amount are not made']]
    return json.dumps(body, indent=2, default=str), rows


# ---------------- clearing house trade registration
def fixml(m, f):
    side = '1' if f.get('side') == 'Buy' else '2'
    text = (f'<FIXML xmlns="http://www.fixprotocol.org/FIXML-5-0-SP2">\n  <TrdCaptRpt RptID="{m["reference"]}" TrdDt="{iso(m["trade_date"])}" '
            f'LastQty="{m["amount"]:.0f}" LastPx="{m["rate"]}" TxnTm="{ts(m["sent_at"])}" TrdTyp="0">\n'
            f'    <Instrmt ID="{f.get("contract")}" Src="H" Exch="{f.get("exchange")}" Desc="{f.get("name")}"/>\n'
            f'    <RptSide Side="{side}" ClOrdID="{m["trade_id"]}">\n      <Pty ID="HRGV" R="1"/>\n      <Pty ID="{m["sender"]}" R="21"/>\n'
            f'      <Pty ID="{f.get("account")}" R="24"/>\n    </RptSide>\n  </TrdCaptRpt>\n</FIXML>')
    rows = [['RptID', m['reference'], "Clearing house's report ID"], ['Instrmt', f"{f.get('contract')}, {f.get('exchange')}", 'Contract'],
            ['LastQty / LastPx', f"{m['amount']:.0f} at {f.get('price_display')}", 'Contracts and price'], ['Side', side, '1 buy, 2 sell'],
            ['Pty R=24', f.get('account'), "The bank's house account at the clearing house"]]
    return text, rows


# ---------------- trade reporting
def part45(m, f):
    legs = f.get('legs', [])
    rows = [('Action type', f.get('action')), ('Event type', 'TRAD'), ('Unique transaction identifier', m['uti']), ('Counterparty 1', f.get('reporting_lei')),
            ('Counterparty 2', f.get('other_lei')), ('Asset class', f.get('asset_class')), ('Cleared', f.get('cleared')), ('Central counterparty', f.get('ccp') or ''),
            ('Execution timestamp', f.get('execution_ts')), ('Effective date', iso(m['value_date'])), ('Expiration date', iso(m['maturity'])),
            ('Notional amount-Leg 1', f"{m['amount']:.2f}"), ('Notional currency-Leg 1', m['ccy'])]
    if m.get('amount2'):
        rows += [('Notional amount-Leg 2', f"{m['amount2']:.2f}"), ('Notional currency-Leg 2', m['ccy2'])]
    if f.get('asset_class') == 'FX':
        rows += [('Exchange rate', m['rate'])]
    else:
        rows += [('Fixed rate-Leg 1', next((l.get('fixed_rate_pct') for l in legs if l.get('fixed_rate_pct') is not None), m['rate'])),
                 ('Floating rate index-Leg 2', f.get('index') or '')]
    text = '\n'.join(f'{k}: {v}' for k, v in rows)
    return text, [[k, str(v), 'CFTC Part 45 data element'] for k, v in rows[:13]]


def auth030(m, f):
    root = ('DerivsTradRpt', [('RptHdr', [('NbRcrds', 1)]), ('TradData', [('Rpt', [('New', [
        ('RptgTmStmp', ts(m['sent_at'], '+00:00')),
        ('CtrPtySpcfcData', [('CtrPty', [('RptgCtrPty', [('Id', [('Lgl', [('Id', [('LEI', f.get('reporting_lei'))])])])]),
                                         ('OthrCtrPty', [('IdTp', [('Lgl', [('Id', [('LEI', f.get('other_lei'))])])])])])]),
        ('CmonTradData', [('TxData', [('TxId', [('UnqTxIdr', m['uti'])]), ('ExctnTmStmp', f.get('execution_ts')), ('FctvDt', iso(m['value_date'])),
                                      ('XprtnDt', iso(m['maturity'])), ('NtnlAmt', [('FrstLeg', [('Amt', [('Amt', f"{m['amount']:.2f}", {'Ccy': m['ccy']})])])]),
                                      ('Clrd', 'Y' if f.get('cleared') == 'Y' else 'N')])])])])])])
    rows = [['UnqTxIdr', m['uti'], 'Unique transaction identifier'], ['RptgCtrPty / OthrCtrPty', f"{f.get('reporting_lei')} / {f.get('other_lei')}", 'Reporting and other counterparty, by LEI'],
            ['NtnlAmt', money(m['ccy'], m['amount']), 'Notional of the first leg'], ['FctvDt / XprtnDt', f"{iso(m['value_date'])} / {iso(m['maturity'])}", 'Effective and expiration dates'],
            ['Clrd', 'Y' if f.get('cleared') == 'Y' else 'N', 'Cleared or not']]
    return doc('auth.030.001.03', root), rows


def auth031(m, f):
    root = ('FinInstrmRptgStsAdvc', [('StsAdvc', [('MsgRptIdr', m['related_ref']), ('MsgSts', [('RptSts', f.get('outcome', 'ACPT'))]),
                                                  ('RcrdSts', [('OrgnlRcrdId', m['uti']), ('Sts', f.get('outcome', 'ACPT'))])])])
    return doc('auth.031.001.01', root), [['MsgRptIdr', m['related_ref'], 'The report it answers'], ['RptSts', f.get('outcome', 'ACPT'), 'Accepted']]


def fix_ae(m, f):
    ack = m['msg_type'].startswith('FIX 35=AR')
    side = '1' if f.get('side') == 'Buy' else '2'
    if ack:
        pairs = [(35, 'AR'), (49, 'FINRA'), (56, m['receiver']), (571, m['related_ref']), (939, 0), (1003, m['reference']), (75, m['trade_date'].strftime('%Y%m%d'))]
        return fix(pairs), [['571 TradeReportID', m['related_ref'], 'The report acknowledged'], ['939 TrdRptStatus', '0', 'Accepted'], ['1003 TradeID', m['reference'], 'TRACE control number']]
    pairs = [(35, 'AE'), (49, m['sender']), (56, 'FINRA'), (571, m['reference']), (487, 0), (856, 0), (55, '[N/A]'), (48, f.get('isin')), (22, 4),
             (32, f"{m['amount']:.0f}"), (31, f"{m['rate']:.6f}"), (75, m['trade_date'].strftime('%Y%m%d')), (60, f.get('execution_ts', '').replace('-', '').replace('T', '-')),
             (64, m['value_date'].strftime('%Y%m%d')), (552, 1), (54, side), (528, 'P'), (453, 1), (448, f.get('cpty_lei')), (452, 17)]
    return fix(pairs), [['571 TradeReportID', m['reference'], "The bank's report ID"], ['48 / 22', f.get('isin'), 'Security (ISIN)'],
                        ['32 / 31', f"{m['amount']:,.0f} at {m['rate']:.6f}", 'Quantity and price'], ['54 Side', side, 'From the bank'], ['528 Capacity', 'P', 'Principal']]


def auth016(m, f):
    buy = f.get('side') == 'Buy'
    root = ('FinInstrmRptgTxRpt', [('Tx', [('New', [('TxId', m['reference']), ('ExctgPty', HG_LEI), ('InvstmtPtyInd', 'true'),
                                                   ('Buyr', [('AcctOwnr', [('Id', [('LEI', HG_LEI if buy else f.get('cpty_lei'))])])]),
                                                   ('Sellr', [('AcctOwnr', [('Id', [('LEI', f.get('cpty_lei') if buy else HG_LEI)])])]),
                                                   ('Tx', [('TradDt', f.get('execution_ts')), ('TradgCpcty', 'DEAL'), ('Qty', [('NmnlVal', f"{m['amount']:.2f}", {'Ccy': m['ccy']})]),
                                                           ('Pric', [('Pric', [('Pctg', f"{m['rate']:.4f}")])]), ('TradVn', 'XOFF')]),
                                                   ('FinInstrm', [('Id', f.get('isin'))])])])])
    return doc('auth.016.001.03', root), [['TxId', m['reference'], "The bank's transaction reference"], ['Buyr / Sellr', 'by LEI', 'Buyer and seller'],
                                         ['Qty / Pric', f"{m['amount']:,.0f} at {m['rate']:.4f}%", 'Nominal and price'], ['TradVn', 'XOFF', 'Off venue'],
                                         ['TradgCpcty', 'DEAL', 'Dealing on own account']]


# ---------------- CDM 7.9.0
def party(key, lei, name):
    return {'@key': key, 'partyId': [{'identifier': {'@scheme': 'http://www.fpml.org/coding-scheme/external/iso17442', '@data': lei}, 'identifierType': 'LEI'}],
            'name': {'@data': (name or '').upper()}}


def cur(c):
    return {'currency': {'@data': c}}


def cash(c):
    return {'@type': 'cdm.base.staticdata.asset.common.Cash', 'identifier': [{'identifier': {'@data': c}, 'identifierType': 'CurrencyCode'}], 'assetType': 'Cash'}


def cdm(m, f):
    parties = [party('party-bank', HG_LEI, 'Hargrove Bank'), party('party-cpty', f.get('party_b_lei'), f.get('party_b'))]
    counterparty = [{'role': 'Party1', 'partyReference': {'@ref': 'party-bank'}}, {'role': 'Party2', 'partyReference': {'@ref': 'party-cpty'}}]
    ids = [{'issuerReference': {'@ref': 'party-bank'}, 'assignedIdentifier': [{'identifier': {'@scheme': 'http://hargrove.example/trade-id', '@data': m['trade_id']}}]}]
    if f.get('uti'):
        ids.append({'issuer': {'@data': HG_LEI}, 'assignedIdentifier': [{'identifier': {'@data': f['uti']}}], 'identifierType': 'UniqueTransactionIdentifier'})
    if f.get('kind') == 'Transfer':
        ev = {'@model': 'cdm', '@type': 'cdm.event.common.BusinessEvent', '@version': '7.9.0', 'eventDate': iso(m['value_date']),
              'instruction': [{'primitiveInstruction': {'transfer': {'transferState': {'transfer': {
                  'quantity': {'value': m['amount'], 'unit': cur(m['ccy'])}, 'asset': {'Cash': cash(m['ccy'])},
                  'payerReceiver': {'payer': f.get('payer'), 'receiver': f.get('receiver')}, 'settlementDate': {'adjustedDate': iso(m['value_date'])},
                  'identifier': [{'assignedIdentifier': [{'identifier': {'@data': m['end_to_end_id'] or m['reference']}}]}]}, 'transferStatus': 'Settled'}}}}],
              'eventQualifier': 'Transfer'}
        rows = [['primitiveInstruction', 'transfer', 'A settled cash transfer'], ['quantity', money(m['ccy'], m['amount']), 'Amount transferred'],
                ['payerReceiver', f"{f.get('payer')} pays {f.get('receiver')}", 'Party1 is the bank'], ['settlementDate', iso(m['value_date']), 'Value date'],
                ['identifier', m['end_to_end_id'], 'The payment reference'], ['check', 'not validated', 'CDM 7.9.0 layout; not run through the FINOS validator']]
        return json.dumps(ev, indent=2), rows
    prod, legs, pq, payouts = f.get('product'), f.get('legs') or [], [], []
    tax = {'FX Spot': 'ForeignExchange_Spot_Forward', 'FX Forward': 'ForeignExchange_Spot_Forward', 'FX Swap': 'ForeignExchange_Swap',
           'Interest Rate Swap': 'InterestRate_IRSwap_FixedFloat', 'Cross-Currency Swap': 'InterestRate_CrossCurrency_Basis',
           'Bond': 'Security', 'Future': 'ListedDerivative', 'Repo': 'RepurchaseAgreement'}.get(prod, prod)
    if prod in ('FX Spot', 'FX Forward', 'FX Swap'):
        base, quote = (f.get('pair') or m['ccy'] + (m['ccy2'] or ''))[:3], (f.get('pair') or '')[3:] or m['ccy2']
        fx_legs = legs or [{'leg_name': 'single', 'pay_receive': 'Buy ' + base, 'value_date': iso(m['value_date']), 'rate': m['rate']}]
        for i, lg in enumerate(fx_legs, 1):
            rate = f.get('near_rate') if lg.get('leg_name') == 'near' else m['rate']
            bank_buys = str(lg.get('pay_receive', '')).startswith('Buy')
            payouts.append({'@type': 'cdm.product.template.SettlementPayout', 'payerReceiver': {'payer': 'Party2' if bank_buys else 'Party1', 'receiver': 'Party1' if bank_buys else 'Party2'},
                            'priceQuantity': {'quantitySchedule': {'@ref:scoped': f'quantity-{i}'}, 'priceSchedule': [{'@ref:scoped': f'price-{i}'}]},
                            'settlementTerms': {'settlementType': 'Physical', 'settlementDate': {'valueDate': lg.get('value_date') or iso(m['value_date'])}},
                            'underlier': {'@type': 'cdm.observable.asset.Observable', '@data': cash(base)}})
            pq.append({'price': [{'@key:scoped': f'price-{i}', 'value': rate, 'unit': cur(quote), 'perUnitOf': cur(base), 'priceType': 'ExchangeRate',
                                  'derivedQuantity': {'value': round(m['amount'] * rate, 2) if base == m['ccy'] else None, 'unit': cur(quote)}}],
                       'quantity': {'@key:scoped': f'quantity-{i}', 'value': m['amount'], 'unit': cur(base)}})
    elif prod in ('Interest Rate Swap', 'Cross-Currency Swap'):
        for i, lg in enumerate(legs, 1):
            notional = m['amount'] if i == 1 else (m['amount2'] if m.get('amount2') else m['amount'])
            ccy = m['ccy'] if i == 1 else (m['ccy2'] or m['ccy'])
            pays = lg['pay_receive'] == 'Pay'
            if lg.get('fixed_rate_pct') is not None:
                r = m['rate'] if prod == 'Interest Rate Swap' else lg['fixed_rate_pct']
                spec = {'FixedRateSpecification': {'rateSchedule': {'price': {'@ref:scoped': f'price-{i}'}}}}
                pq.append({'price': [{'@key:scoped': f'price-{i}', 'value': round(r / 100, 7), 'unit': cur(ccy), 'perUnitOf': cur(ccy), 'priceType': 'InterestRate'}],
                           'quantity': {'@key:scoped': f'quantity-{i}', 'value': notional, 'unit': cur(ccy)}})
            else:
                spread = m['rate'] if (prod == 'Cross-Currency Swap' and lg.get('spread_pct')) else (lg.get('spread_pct') or 0)
                spec = {'FloatingRateSpecification': {'rateOption': {'floatingRateIndex': {'@data': lg.get('index')}},
                                                      **({'spreadSchedule': [{'price': {'value': round(spread / 100, 6), 'priceType': 'InterestRate'}}]} if spread else {})}}
                pq.append({'quantity': {'@key:scoped': f'quantity-{i}', 'value': notional, 'unit': cur(ccy)}})
            p = {'@type': 'cdm.product.asset.InterestRatePayout', 'payerReceiver': {'payer': 'Party1' if pays else 'Party2', 'receiver': 'Party2' if pays else 'Party1'},
                 'priceQuantity': {'quantitySchedule': {'@ref:scoped': f'quantity-{i}'}}, 'rateSpecification': spec,
                 'dayCountFraction': {'@data': lg.get('day_count')},
                 'calculationPeriodDates': {'effectiveDate': {'adjustableDate': {'unadjustedDate': iso(m['value_date'])}},
                                            'terminationDate': {'unadjustedDate': iso(m['maturity'])},
                                            'calculationPeriodFrequency': {'periodMultiplier': int(lg.get('frequency_months') or 3), 'period': 'M'}},
                 'paymentDates': {'paymentFrequency': {'periodMultiplier': int(lg.get('frequency_months') or 3), 'period': 'M'}}}
            if lg.get('notional_exchange'):
                p['principalExchanges'] = {'initialExchange': True, 'finalExchange': True, 'intermediateExchange': False}
            payouts.append(p)
    elif prod in ('Bond', 'Future'):
        ident = f.get('security_id') if prod == 'Bond' else f.get('contract')
        payouts = None
        pq.append({'price': [{'value': m['rate'], 'unit': cur(m['ccy']), 'priceType': 'AssetPrice', **({'priceExpression': 'PercentageOfNotional'} if prod == 'Bond' else {})}],
                   'quantity': {'value': m['amount'], 'unit': cur(m['ccy']) if prod == 'Bond' else {'financialUnit': 'Contract'}}})
    elif prod == 'Repo':
        payouts.append({'@type': 'cdm.product.template.AssetPayout', 'payerReceiver': {'payer': 'Party1' if 'lends' in (f.get('direction') or '') else 'Party2',
                                                                                         'receiver': 'Party2' if 'lends' in (f.get('direction') or '') else 'Party1'},
                        'underlier': {'Security': {'identifier': [{'identifier': {'@data': f.get('security_id')}, 'identifierType': 'ISIN'}]}},
                        'repurchaseTerms': {'repurchaseDate': iso(m['maturity'])}, 'purchaseDate': iso(m['value_date'])})
        pq.append({'price': [{'value': round(m['rate'] / 100, 6), 'unit': cur(m['ccy']), 'priceType': 'InterestRate'}],
                   'quantity': {'value': m['amount'], 'unit': cur(m['ccy'])}})
    if payouts is None:
        product = {'TransferableProduct': {'Instrument': {'Security' if prod == 'Bond' else 'ListedDerivative': {
            'identifier': [{'identifier': {'@data': ident}, 'identifierType': 'ISIN' if prod == 'Bond' else 'ExchangeCode'}],
            **({'securityType': 'Debt'} if prod == 'Bond' else {'exchange': {'@data': f.get('cleared_at')}})}}}}
    else:
        product = {'taxonomy': [{'source': 'ISDA', 'value': {'name': {'@data': tax}}}], 'economicTerms': {'payout': payouts}}
    roles = []
    if f.get('manager'):
        parties.append(party('party-manager', None, f['manager']))
        roles.append({'partyReference': {'@ref': 'party-manager'}, 'role': 'TradingManager', 'ownershipPartyReference': {'@ref': 'party-cpty'}})
    trade = {'product': product, 'tradeLot': [{'priceQuantity': pq}], 'counterparty': counterparty, 'tradeIdentifier': ids, 'tradeDate': {'@data': iso(m['trade_date'])},
             'party': parties, 'partyRole': roles, 'executionDetails': {'executionType': 'Electronic' if prod == 'Future' else 'OffFacility'}}
    ev = {'@model': 'cdm', '@type': 'cdm.event.common.BusinessEvent', '@version': '7.9.0', 'eventDate': iso(m['trade_date']),
          'instruction': [{'primitiveInstruction': {'execution': {'product': product, 'priceQuantity': pq, 'counterparty': counterparty, 'parties': parties,
                                                                  'partyRoles': roles, 'tradeDate': {'@data': iso(m['trade_date'])}, 'tradeIdentifier': ids}}}],
          'after': [{'trade': trade, 'state': {'positionState': 'Executed'}}]}
    qty_txt = f"{m['amount']:,.0f} contracts" if prod == 'Future' else money(m['ccy'], m['amount'])
    rows = [['primitiveInstruction', 'execution', 'The trade as executed, from front-office trade capture'], ['taxonomy', tax, 'ISDA product taxonomy'],
            ['priceQuantity', (qty_txt + f", price or rate {m['rate']}"), 'Quantity and price of each leg; the values the back office books'],
            ['tradeDate', iso(m['trade_date']), 'Trade date'], ['counterparty', f"Party1 {HG}, Party2 {f.get('party_b')}", 'The two parties, by LEI'],
            ['positionState', 'Executed', 'State after the event'], ['check', 'not validated', 'CDM 7.9.0 layout as in the Atlas; not run through the FINOS validator']]
    return json.dumps(ev, indent=2, default=str), rows


RENDER = {'FIX 35=AK Confirmation': fix_ak, 'MT518': mt518, 'sese.023.001.09': sese, 'sese.025.001.09': sese, 'CTM match status': platform,
          'Repo confirmation': platform, 'FIXML TrdCaptRpt': fixml, 'Part 45 submission': part45, 'DDR acknowledgement': platform,
          'auth.030.001.03': auth030, 'auth.031.001.01': auth031, 'FIX 35=AE TradeCaptureReport': fix_ae, 'FIX 35=AR TradeCaptureReportAck': fix_ae,
          'auth.016.001.03': auth016, 'ARM acknowledgement': platform, 'Margin call': platform, 'Margin call response': platform, 'CDM BusinessEvent': cdm}
