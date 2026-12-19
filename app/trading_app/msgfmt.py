"""Render the stored message rows as the messages themselves: Swift MT300, FpML 5.12, ISO 20022 pacs.008/pacs.009,
camt.054 and camt.053, platform affirmations and documents. Every rendering comes with a field-by-field explanation.

The key fields come from the message's columns (amount, rate, dates, agents, references), so an amendment to a row shows
in the rendered message. Statements are rebuilt from statement_entries, with balances chained from the opening balance,
so a changed entry also changes the closing balance, as it would on a real statement. This module is reloaded by the
service when it changes on disk."""
import json
from datetime import date, datetime
from xml.sax.saxutils import escape as x

HG = 'Hargrove Bank, N.A.'
FPML_INDEX = {'SOFR': ('USD-SOFR', None), 'TSOFR3M': ('USD-Term SOFR', '3M'), 'ESTR': ('EUR-EuroSTR', None), 'SONIA': ('GBP-SONIA', None),
              'CORRA': ('CAD-CORRA', None), 'EURIBOR3M': ('EUR-EURIBOR', '3M'), 'EURIBOR6M': ('EUR-EURIBOR', '6M')}
TZ = {'USD': '-05:00', 'EUR': '+01:00', 'GBP': '+00:00', 'CAD': '-05:00'}


def d8(d):
    return d.strftime('%Y%m%d') if d else ''


def iso(d):
    return d.isoformat() if d else ''


def mt_amt(v):
    s = f'{abs(v):.2f}'
    i, dec = s.split('.')
    return i + ',' + dec.rstrip('0')


def mt_rate(v):
    s = f'{v:.6f}'.rstrip('0').rstrip('.')
    return s.replace('.', ',') if '.' in s else s + ','


def money(c, v):
    return f'{c} {v:,.2f}' if v is not None else ''


def ts(dt, tz='-05:00'):
    return dt.strftime('%Y-%m-%dT%H:%M:%S') + tz if isinstance(dt, datetime) else ''


def nn(v):
    return v is not None and not (isinstance(v, float) and v != v)


# ---------------- Swift MT300
def mt300(m, f):
    inbound = m['direction'] == 'in'
    a, b = f.get('party_a'), f.get('party_b')
    rows = []
    blocks = f"{{1:F01{m['sender']}AXXX0000000000}}{{2:I300{m['receiver']}XXXXN}}{{4:" if b else \
        f"{{4:   (layout of an MT300, delivered by {f.get('channel', 'platform')}: the counterparty has no BIC)"
    lines = [':15A:', f":20:{m['reference']}", ':22A:NEWT', ':94A:BILA', f":22C:{f.get('common_ref', '')}", f':82A:{a}']
    lines.append(f':87A:{b}' if b else f"87J:/ABIC/UKWN/NAME/{f.get('party_b_name', '').upper()}")
    lines += [':77H:ISDA', ':15B:', f":30T:{d8(m['trade_date'])}", f":30V:{d8(m['value_date'])}", f":36:{mt_rate(m['rate'])}",
              f":32B:{m['ccy']}{mt_amt(m['amount'])}", f":57A:{m['account_agent']}", f":33B:{m['ccy2']}{mt_amt(m['amount2'])}", f":57A:{m['cpty_agent']}"]
    if m.get('uti'):
        lines += [':15E:', f":22L:{f.get('jurisdiction', 'CFTC')}", f":22M:{m['uti'][:20]}", f":22N:{m['uti'][20:]}"]
    text = blocks + '\n' + '\n'.join(lines) + '\n-}'
    who = 'Banque Vernoux' if inbound else 'the bank'
    rows = [['Blocks 1 and 2', f"{m['sender']} to {m['receiver']}", 'Sender and receiver BICs'],
            [':20:', m['reference'], f"Sender's reference{' (the counterparty)' if inbound else ''}"],
            [':22A: / :94A:', 'NEWT / BILA', 'New confirmation of a bilateral trade'],
            [':22C:', f.get('common_ref', ''), 'Common reference: bank and location codes of both parties in alphabetical order around four digits of the rate'],
            [':82A: / :87A:', f"{a} / {b or f.get('party_b_name')}", 'Party A is the sender, party B the receiver'],
            [':30T: / :30V:', f"{iso(m['trade_date'])} / {iso(m['value_date'])}", 'Trade date and value date'],
            [':36:', mt_rate(m['rate']), 'Exchange rate'],
            [':32B:', money(m['ccy'], m['amount']), f"Amount bought by party A ({'the counterparty' if inbound else 'the bank'})"],
            [':57A: under 32B', m['account_agent'], 'Where party A receives what it bought'],
            [':33B:', money(m['ccy2'], m['amount2']), 'Amount sold by party A'],
            [':57A: under 33B', m['cpty_agent'], 'Where party B receives it']]
    if m.get('uti'):
        rows.append([':22M: / :22N:', m['uti'], 'Unique transaction identifier: the LEI of the generating party, then its identifier'])
    return text, rows


# ---------------- platform affirmation and documents
def affirmation(m, f):
    doc = {'platform': f.get('platform'), 'affirmationId': m['reference'], 'tradeRef': m['related_ref'], 'status': 'AFFIRMED',
           'affirmedBy': f.get('affirmed_by'), 'affirmedAt': ts(m['sent_at']),
           'economics': {'tradeDate': iso(m['trade_date']), 'valueDate': iso(m['value_date']), 'pair': (f.get('pair') or '')[:3] + '-' + (f.get('pair') or '')[3:], 'rate': m['rate'],
                         'bankBuys': {'ccy': m['ccy'], 'amount': m['amount']}, 'bankSells': {'ccy': m['ccy2'], 'amount': m['amount2']},
                         'bankReceivingAgent': m['account_agent'], 'clientReceivingAgent': m['cpty_agent']}}
    rows = [['affirmationId', m['reference'], "The platform's reference"], ['tradeRef', m['related_ref'], "The bank's reference it affirms"],
            ['status', 'AFFIRMED', 'The client agrees the economics as sent'], ['affirmedBy', f.get('affirmed_by'), 'Who affirmed, for the client'],
            ['economics', f"{money(m['ccy'], m['amount'])} against {money(m['ccy2'], m['amount2'])} at {m['rate']}", 'What the client affirmed']]
    return json.dumps(doc, indent=2), rows


def document(m, f):
    lines = [f"{m['msg_type'].upper()}", '', f"From: {m['sender']}", f"To: {m['receiver']}", f"Reference: {m['reference']}"]
    if m.get('related_ref'):
        lines.append(f"In reply to: {m['related_ref']}")
    lines += ['', f"Trade date: {iso(m['trade_date'])}"]
    if m.get('ccy2') and m.get('rate') is not None and f.get('pair'):
        lines += [f"Value date: {iso(m['value_date'])}", f"The bank buys {money(m['ccy'], m['amount'])} and sells {money(m['ccy2'], m['amount2'])} at {m['rate']}",
                  f"Bank receives at {m['account_agent']}; you receive at {m['cpty_agent']}"]
    else:
        for lg in f.get('legs', []):
            lines.append(f"Leg {lg['leg_no']}: Hargrove {lg['pay_receive'].lower()}s {lg['leg_type'].lower()}, {lg['ccy']} {lg['notional']:,.2f}"
                         + (f", fixed {lg['fixed_rate_pct']:.5f}%" if lg.get('fixed_rate_pct') is not None else f", {lg.get('index')}"
                            + (f" {lg['spread_pct'] * 100:+.1f} bp" if lg.get('spread_pct') else '')))
        lines += [f"Notional: {money(m['ccy'], m['amount'])}", f"Rate: {m['rate']}", f"Effective: {iso(m['value_date'])}", f"Termination: {iso(m['maturity'])}"]
    lines += ['', 'Governed by the ISDA 2002 Master Agreement between the parties.']
    if f.get('signed_by'):
        lines += ['', f"Signed for and on behalf of {m['sender']}: {f['signed_by']}, {ts(m['sent_at'])}"]
    rows = [['Reference', m['reference'], 'Document reference'], ['Economics', f"{money(m['ccy'], m['amount'])}, rate {m['rate']}", 'Key terms as written in the document']]
    return '\n'.join(lines), rows


# ---------------- FpML
def fpml(m, f):
    legs = f.get('legs', [])
    root = m['msg_type']
    ns = 'http://www.fpml.org/FpML-5/confirmation'
    p1 = ('party1', f.get('party_a_lei'), HG)
    p2 = ('party2', f.get('party_b_lei'), f.get('party_b'))
    streams = []
    for i, lg in enumerate(legs):
        notional = m['amount'] if i == 0 else (m['amount2'] if nn(m.get('amount2')) else m['amount'])
        ccy = m['ccy'] if i == 0 else (m['ccy2'] or m['ccy'])
        payer, recv = ('party1', 'party2') if lg['pay_receive'] == 'Pay' else ('party2', 'party1')
        freq = int(lg.get('frequency_months') or 3)
        xccy = f.get('product') == 'Cross-Currency Swap'
        if lg.get('fixed_rate_pct') is not None:
            r = m['rate'] if (not xccy and m['rate'] is not None) else lg['fixed_rate_pct']     # the trade's fixed rate is the rate column
            rate_xml = f'          <fixedRateSchedule><initialValue>{r / 100:.7f}</initialValue></fixedRateSchedule>\n'
        else:
            idx, ten = FPML_INDEX.get(lg.get('index') or '', (lg.get('index'), None))
            spread = (m['rate'] if (xccy and lg.get('spread_pct') and m['rate'] is not None) else (lg.get('spread_pct') or 0.0))
            rate_xml = ('          <floatingRateCalculation>\n'
                        f'            <floatingRateIndex>{x(str(idx))}</floatingRateIndex>\n'
                        + (f'            <indexTenor><periodMultiplier>{ten[:-1]}</periodMultiplier><period>M</period></indexTenor>\n' if ten else '')
                        + (f'            <spreadSchedule><initialValue>{spread / 100:.6f}</initialValue></spreadSchedule>\n' if spread else '')
                        + '          </floatingRateCalculation>\n')
        streams.append(
            f'      <swapStream id="leg{i + 1}">\n'
            f'        <payerPartyReference href="{payer}"/>\n        <receiverPartyReference href="{recv}"/>\n'
            f'        <calculationPeriodDates id="cpd{i + 1}">\n          <effectiveDate><unadjustedDate>{iso(m["value_date"])}</unadjustedDate></effectiveDate>\n'
            f'          <terminationDate><unadjustedDate>{iso(m["maturity"])}</unadjustedDate></terminationDate>\n'
            f'          <calculationPeriodFrequency><periodMultiplier>{freq}</periodMultiplier><period>M</period></calculationPeriodFrequency>\n        </calculationPeriodDates>\n'
            f'        <paymentDates><paymentFrequency><periodMultiplier>{freq}</periodMultiplier><period>M</period></paymentFrequency>'
            f'<paymentDaysOffset><periodMultiplier>{int(lg.get("payment_lag_days") or 0)}</periodMultiplier><period>D</period><dayType>Business</dayType></paymentDaysOffset></paymentDates>\n'
            f'        <calculationPeriodAmount><calculation>\n          <notionalSchedule><notionalStepSchedule><initialValue>{notional:.2f}</initialValue>'
            f'<currency>{ccy}</currency></notionalStepSchedule></notionalSchedule>\n{rate_xml}'
            f'          <dayCountFraction>{x(str(lg.get("day_count") or ""))}</dayCountFraction>\n        </calculation></calculationPeriodAmount>\n'
            + ('        <principalExchanges><initialExchange>true</initialExchange><finalExchange>true</finalExchange></principalExchanges>\n'
               if lg.get('notional_exchange') else '')
            + '      </swapStream>\n')
    status = {'confirmationStatus': '  <status>Matched</status>\n', 'clearingConfirmed': '  <clearingStatus>Cleared</clearingStatus>\n'}.get(root, '')
    text = (f'<?xml version="1.0" encoding="utf-8"?>\n<{root} xmlns="{ns}" fpmlVersion="5-12">\n'
            f'  <header>\n    <messageId messageIdScheme="http://hargrove.example/coding-scheme/message-id">{x(m["reference"])}</messageId>\n'
            + (f'    <inReplyTo messageIdScheme="http://hargrove.example/coding-scheme/message-id">{x(m["related_ref"])}</inReplyTo>\n' if m.get('related_ref') else '')
            + f'    <sentBy>{x(m["sender"])}</sentBy>\n    <sendTo>{x(m["receiver"])}</sendTo>\n    <creationTimestamp>{ts(m["sent_at"])}</creationTimestamp>\n  </header>\n'
            f'  <isCorrection>false</isCorrection>\n  <correlationId correlationIdScheme="http://hargrove.example/coding-scheme/trade-id">{m["trade_id"]}</correlationId>\n'
            f'  <sequenceNumber>1</sequenceNumber>\n{status}'
            f'  <trade>\n    <tradeHeader>\n      <partyTradeIdentifier>\n        <partyReference href="party1"/>\n'
            f'        <tradeId tradeIdScheme="http://hargrove.example/coding-scheme/trade-id">{m["trade_id"]}</tradeId>\n      </partyTradeIdentifier>\n'
            + (f'      <partyTradeIdentifier>\n        <issuer issuerIdScheme="http://www.fpml.org/coding-scheme/external/cftc/issuer-identifier">{m["uti"][:20]}</issuer>\n'
               f'        <tradeId tradeIdScheme="http://www.fpml.org/coding-scheme/external/unique-transaction-identifier">{m["uti"]}</tradeId>\n      </partyTradeIdentifier>\n' if m.get('uti') else '')
            + f'      <tradeDate>{iso(m["trade_date"])}</tradeDate>\n    </tradeHeader>\n    <swap>\n{"".join(streams)}    </swap>\n  </trade>\n'
            + ''.join(f'  <party id="{pid}">\n    <partyId partyIdScheme="http://www.fpml.org/coding-scheme/external/iso17442">{lei or ""}</partyId>\n'
                      f'    <partyName>{x(str(nm or ""))}</partyName>\n  </party>\n' for pid, lei, nm in (p1, p2))
            + f'</{root}>')
    rows = [['messageId', m['reference'], "The sender's message reference"],
            ['status' if status else 'root element', {'confirmationStatus': 'Matched', 'clearingConfirmed': 'Cleared'}.get(root, root),
             {'requestConfirmation': 'The bank submits its version of the trade for matching',
              'confirmationStatus': 'The platform reports that both sides submitted the same economics',
              'requestClearing': 'The trade is submitted to the clearing house',
              'clearingConfirmed': 'The clearing house accepted the trade and became the counterparty'}.get(root, '')],
            ['tradeDate', iso(m['trade_date']), 'Trade date'],
            ['notional', money(m['ccy'], m['amount']) + (f" / {money(m['ccy2'], m['amount2'])}" if m.get('ccy2') else ''), 'Notional of the legs'],
            ['rate', str(m['rate']), 'Fixed rate in percent (cross-currency swap: the spread in percent)'],
            ['effectiveDate / terminationDate', f"{iso(m['value_date'])} / {iso(m['maturity'])}", 'Start and end of the swap'],
            ['party1 / party2', f"{HG} / {f.get('party_b')}", 'The two parties, identified by LEI']]
    return text, rows


# ---------------- ISO 20022 payments and notices
def agent_xml(bic=None, aba=None, ind='        '):
    if aba:
        return f'{ind}<FinInstnId>\n{ind}  <ClrSysMmbId>\n{ind}    <ClrSysId>\n{ind}      <Cd>USABA</Cd>\n{ind}    </ClrSysId>\n{ind}    <MmbId>{aba}</MmbId>\n{ind}  </ClrSysMmbId>\n{ind}</FinInstnId>\n'
    return f'{ind}<FinInstnId>\n{ind}  <BICFI>{bic}</BICFI>\n{ind}</FinInstnId>\n'


def pacs(m, f):
    is9 = m['msg_type'].startswith('pacs.009')
    ns = m['msg_type']
    out = m['direction'] == 'out'
    tz = TZ.get(m['ccy'], '-05:00')
    sttl = (f'      <SttlmInf>\n        <SttlmMtd>CLRG</SttlmMtd>\n        <ClrSys>\n          <Cd>{f["clr"]}</Cd>\n        </ClrSys>\n      </SttlmInf>\n'
            if f.get('clr') else '      <SttlmInf>\n        <SttlmMtd>INDA</SttlmMtd>\n      </SttlmInf>\n')
    dbtr_agent, cdtr_agent = m['sender'], m['account_agent']    # the payer's bank sends; the creditor agent is in the column

    def party(name, bic, lei, fi):
        if fi:
            return (f'        <FinInstnId>\n          <BICFI>{bic or "NOTPROVIDED"}</BICFI>\n' + (f'          <LEI>{lei}</LEI>\n' if lei else '') + '        </FinInstnId>\n')
        return (f'        <Nm>{x(name or "")}</Nm>\n' + (f'        <Id>\n          <OrgId>\n            <LEI>{lei}</LEI>\n          </OrgId>\n        </Id>\n' if lei else ''))
    dbtr_fi = True if out else is9          # Hargrove is a bank; the counterparty is one only on a pacs.009
    cdtr_fi = is9 if out else True

    tx = 'CdtTrfTxInf'
    body = (f'    <{tx}>\n      <PmtId>\n        <EndToEndId>{x(m["end_to_end_id"] or "")}</EndToEndId>\n        <UETR>{m["uetr"]}</UETR>\n      </PmtId>\n'
            f'      <IntrBkSttlmAmt Ccy="{m["ccy"]}">{m["amount"]:.2f}</IntrBkSttlmAmt>\n      <IntrBkSttlmDt>{iso(m["value_date"])}</IntrBkSttlmDt>\n'
            + ('' if is9 else '      <ChrgBr>SHAR</ChrgBr>\n')
            + f'      <InstgAgt>\n{agent_xml(m["sender"], f.get("instg_aba"))}      </InstgAgt>\n'
            f'      <InstdAgt>\n{agent_xml(m["receiver"], f.get("instd_aba"))}      </InstdAgt>\n'
            f'      <Dbtr>\n{party(f.get("dbtr"), f.get("dbtr_bic"), f.get("dbtr_lei"), dbtr_fi)}      </Dbtr>\n'
            f'      <DbtrAgt>\n{agent_xml(dbtr_agent)}      </DbtrAgt>\n'
            f'      <CdtrAgt>\n{agent_xml(cdtr_agent)}      </CdtrAgt>\n'
            f'      <Cdtr>\n{party(f.get("cdtr"), f.get("cdtr_bic"), f.get("cdtr_lei"), cdtr_fi)}      </Cdtr>\n'
            + (f'      <CdtrAcct>\n        <Id>\n          <Othr>\n            <Id>{x(m["account"])}</Id>\n          </Othr>\n        </Id>\n      </CdtrAcct>\n'
               if m.get('account') and out and not is9 else '')
            + f'      <Purp>\n        <Cd>{f.get("purpose", "FREX")}</Cd>\n      </Purp>\n    </{tx}>\n')
    root = 'FICdtTrf' if is9 else 'FIToFICstmrCdtTrf'
    text = (f'<?xml version="1.0" encoding="utf-8"?>\n<Document xmlns="urn:iso:std:iso:20022:tech:xsd:{ns}">\n  <{root}>\n    <GrpHdr>\n'
            f'      <MsgId>{x(m["reference"])}</MsgId>\n      <CreDtTm>{ts(m["sent_at"], tz)}</CreDtTm>\n      <NbOfTxs>1</NbOfTxs>\n{sttl}    </GrpHdr>\n'
            f'{body}  </{root}>\n</Document>')
    rows = [['MsgId', m['reference'], "The sender's message reference"],
            ['SttlmMtd / ClrSys', f"CLRG / {f['clr']}" if f.get('clr') else 'INDA', 'Through the clearing system (Fedwire FDW, T2 TGT) or across the books of the account servicer'],
            ['EndToEndId', m['end_to_end_id'], "The payer's reference, carried unchanged to the beneficiary"],
            ['UETR', m['uetr'], 'Unique end-to-end transaction reference, the tracking key across every agent'],
            ['IntrBkSttlmAmt', money(m['ccy'], m['amount']), 'Amount settled between the banks'],
            ['IntrBkSttlmDt', iso(m['value_date']), 'Value date'],
            ['InstgAgt / InstdAgt', f"{f.get('instg_aba') or m['sender']} / {f.get('instd_aba') or m['receiver']}", 'Instructing and instructed agents (ABA routing numbers on Fedwire)'],
            ['Dbtr / Cdtr', f"{f.get('dbtr')} / {f.get('cdtr')}", 'Debtor and creditor' + ('' if is9 else '; pacs.008 because the creditor is not a bank')],
            ['CdtrAgt', cdtr_agent, "The creditor's bank, from the standard settlement instructions"],
            ['Purp', f.get('purpose', 'FREX'), 'FREX: foreign exchange; SWAP: swap payment']]
    if m.get('account') and out and not is9:
        rows.append(['CdtrAcct', m['account'], "The creditor's account at its bank"])
    return text, rows


def camt054(m, f):
    cd = f.get('cdt_dbt', 'CRDT')
    tz = TZ.get(m['ccy'], '-05:00')
    text = (f'<?xml version="1.0" encoding="utf-8"?>\n<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.054.001.08">\n  <BkToCstmrDbtCdtNtfctn>\n'
            f'    <GrpHdr>\n      <MsgId>{m["reference"]}</MsgId>\n      <CreDtTm>{ts(m["sent_at"], tz)}</CreDtTm>\n    </GrpHdr>\n    <Ntfctn>\n'
            f'      <Id>{m["reference"]}</Id>\n      <CreDtTm>{ts(m["sent_at"], tz)}</CreDtTm>\n'
            f'      <Acct>\n        <Id>\n          <Othr>\n            <Id>{m["account"]}</Id>\n          </Othr>\n        </Id>\n        <Ccy>{m["ccy"]}</Ccy>\n'
            f'        <Svcr>\n{agent_xml(m["sender"], ind="          ")}        </Svcr>\n      </Acct>\n'
            f'      <Ntry>\n        <Amt Ccy="{m["ccy"]}">{m["amount"]:.2f}</Amt>\n        <CdtDbtInd>{cd}</CdtDbtInd>\n        <Sts>\n          <Cd>BOOK</Cd>\n        </Sts>\n'
            f'        <BookgDt>\n          <Dt>{iso(m["value_date"])}</Dt>\n        </BookgDt>\n        <ValDt>\n          <Dt>{iso(m["value_date"])}</Dt>\n        </ValDt>\n'
            f'        <NtryDtls>\n          <TxDtls>\n            <Refs>\n              <EndToEndId>{x(m["end_to_end_id"] or "")}</EndToEndId>\n              <UETR>{m["uetr"]}</UETR>\n'
            f'            </Refs>\n          </TxDtls>\n        </NtryDtls>\n      </Ntry>\n    </Ntfctn>\n  </BkToCstmrDbtCdtNtfctn>\n</Document>')
    rows = [['Acct', f"{m['account']} at {m['sender']}", 'The account the servicer booked'],
            ['Amt / CdtDbtInd', f"{money(m['ccy'], m['amount'])} {cd}", 'Credited (CRDT) or debited (DBIT)'],
            ['ValDt', iso(m['value_date']), 'Value date'],
            ['EndToEndId / UETR', f"{m['end_to_end_id']} / {m['uetr']}", 'The payment references, to match the notice to the payment']]
    return text, rows


def camt053(m, f, store):
    acct = store.q('select * from ref_accounts where account_id = ?', [m['account']])[0]
    prior = store.q('select coalesce(sum(case when cdt_dbt = \'CRDT\' then amount else -amount end), 0) s from statement_entries '
                    'where account_id = ? and value_date < ?', [m['account'], m['value_date']])[0]['s']
    ents = store.q('select * from statement_entries where msg_id = ? order by entry_no', [m['msg_id']])
    opening = acct['opening_balance'] + prior
    closing = opening + sum(e['amount'] if e['cdt_dbt'] == 'CRDT' else -e['amount'] for e in ents)
    tz = f.get('tz', '-05:00')

    def bal(code, v):
        return (f'      <Bal>\n        <Tp>\n          <CdOrPrtry>\n            <Cd>{code}</Cd>\n          </CdOrPrtry>\n        </Tp>\n'
                f'        <Amt Ccy="{m["ccy"]}">{abs(v):.2f}</Amt>\n        <CdtDbtInd>{"CRDT" if v >= 0 else "DBIT"}</CdtDbtInd>\n'
                f'        <Dt>\n          <Dt>{iso(m["value_date"])}</Dt>\n        </Dt>\n      </Bal>\n')
    ntry = ''
    for e in ents:
        dom, fam, sub = [s.strip() for s in e['bank_tx_code'].split('/')]
        ntry += (f'      <Ntry>\n        <Amt Ccy="{e["ccy"]}">{e["amount"]:.2f}</Amt>\n        <CdtDbtInd>{e["cdt_dbt"]}</CdtDbtInd>\n'
                 f'        <Sts>\n          <Cd>{e["status"]}</Cd>\n        </Sts>\n        <BookgDt>\n          <Dt>{iso(e["booking_date"])}</Dt>\n        </BookgDt>\n'
                 f'        <ValDt>\n          <Dt>{iso(e["value_date"])}</Dt>\n        </ValDt>\n        <AcctSvcrRef>{e["acct_svcr_ref"]}</AcctSvcrRef>\n'
                 f'        <BkTxCd>\n          <Domn>\n            <Cd>{dom}</Cd>\n            <Fmly>\n              <Cd>{fam}</Cd>\n              <SubFmlyCd>{sub}</SubFmlyCd>\n'
                 f'            </Fmly>\n          </Domn>\n        </BkTxCd>\n        <NtryDtls>\n          <TxDtls>\n            <Refs>\n'
                 f'              <EndToEndId>{x(e["end_to_end_id"] or "")}</EndToEndId>\n              <UETR>{e["uetr"]}</UETR>\n            </Refs>\n'
                 f'            <RltdAgts>\n              <{"DbtrAgt" if e["cdt_dbt"] == "CRDT" else "CdtrAgt"}>\n                <FinInstnId>\n'
                 f'                  <BICFI>{e["counterparty_agent"]}</BICFI>\n                </FinInstnId>\n'
                 f'              </{"DbtrAgt" if e["cdt_dbt"] == "CRDT" else "CdtrAgt"}>\n            </RltdAgts>\n'
                 f'            <AddtlTxInf>{x(e["info"] or "")}</AddtlTxInf>\n          </TxDtls>\n        </NtryDtls>\n      </Ntry>\n')
    text = (f'<?xml version="1.0" encoding="utf-8"?>\n<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">\n  <BkToCstmrStmt>\n'
            f'    <GrpHdr>\n      <MsgId>{m["reference"]}</MsgId>\n      <CreDtTm>{ts(m["sent_at"], tz)}</CreDtTm>\n    </GrpHdr>\n    <Stmt>\n'
            f'      <Id>{m["reference"]}</Id>\n      <ElctrncSeqNb>{f.get("electronic_seq", "")}</ElctrncSeqNb>\n      <CreDtTm>{ts(m["sent_at"], tz)}</CreDtTm>\n'
            f'      <Acct>\n        <Id>\n          <Othr>\n            <Id>{m["account"]}</Id>\n          </Othr>\n        </Id>\n        <Ccy>{m["ccy"]}</Ccy>\n'
            f'        <Svcr>\n{agent_xml(m["sender"], ind="          ")}        </Svcr>\n      </Acct>\n'
            f'{bal("OPBD", opening)}{bal("CLBD", closing)}{ntry}    </Stmt>\n  </BkToCstmrStmt>\n</Document>')
    rows = [['Stmt/Id', m['reference'], 'Statement reference'], ['ElctrncSeqNb', str(f.get('electronic_seq', '')), 'Statement number in the sequence'],
            ['Acct', f"{m['account']}, {m['ccy']}, at {f.get('servicer')}", 'The account and its servicer'],
            ['Bal OPBD', money(m['ccy'], opening), 'Opening booked balance: the previous closing balance'],
            ['Bal CLBD', money(m['ccy'], closing), 'Closing booked balance: opening plus the entries of the day'],
            ['Ntry', f"{len(ents)} entries", 'Each entry: amount, credit or debit, references, bank transaction code']]
    return text, rows, ents, dict(opening=round(opening, 2), closing=round(closing, 2))


def render(store, msg_id):
    r = store.q('select * from messages where msg_id = ?', [msg_id])
    if not r:
        raise KeyError(msg_id)
    m = r[0]
    f = json.loads(m.pop('fields_json') or '{}')
    entries, balances = None, None
    t = m['msg_type']
    if t == 'MT300':
        text, rows = mt300(m, f)
    elif t == 'Affirmation':
        text, rows = affirmation(m, f)
    elif t in ('Signed confirmation', 'Long-form confirmation'):
        text, rows = document(m, f)
    elif t in ('requestConfirmation', 'confirmationStatus', 'requestClearing', 'clearingConfirmed'):
        text, rows = fpml(m, f)
    elif t.startswith('pacs.'):
        text, rows = pacs(m, f)
    elif t.startswith('camt.054'):
        text, rows = camt054(m, f)
    elif t.startswith('camt.053'):
        text, rows, entries, balances = camt053(m, f, store)
    else:
        import importlib
        from . import msgfmt2
        msgfmt2 = importlib.reload(msgfmt2)      # picked up without a restart, like this module
        fn = msgfmt2.RENDER.get(t)
        text, rows = fn(m, f) if fn else (json.dumps(m, default=str, indent=2), [])
    related = store.q('select msg_id, msg_type, direction, step, reference, sent_at from messages where msg_id <> ? and '
                      '(related_ref = ? or reference = ? or (flow_id is not null and flow_id = ?) or (trade_id is not null and trade_id = ? and event = ?)) '
                      'order by sent_at', [msg_id, m['reference'], m.get('related_ref') or '', m.get('flow_id') or '', m.get('trade_id') or '', m['event']])
    changes = store.q("select change_id, table_name, field, old_value, new_value, system, ts from changes where status = 'active' and "
                      "((table_name = 'messages' and key_value = ?) or (table_name = 'statement_entries' and key_value in "
                      "(select entry_id from statement_entries where msg_id = ?))) order by change_id", [msg_id, msg_id])
    return dict(msg=m, extra=f, text=text, fields=rows, entries=entries, balances=balances, related=related, changes=changes)


LIST_COLS = ('msg_id, trade_id, event, step, system, direction, standard, msg_type, sender, receiver, sent_at, status, reference, related_ref, '
             'value_date, ccy, amount, ccy2, amount2, rate')


def listing(store, a):
    w, p = [], []
    for k in ('trade_id', 'event', 'msg_type', 'direction', 'ccy'):
        if a.get(k):
            w.append(f'{k} = ?'); p.append(a[k])
    if a.get('date'):
        w.append('cast(sent_at as date) = ?'); p.append(a['date'])
    if a.get('q'):
        w.append("lower(concat_ws(' ', msg_id, trade_id, reference, related_ref, sender, receiver, end_to_end_id, uetr)) like ?")
        p.append('%' + a['q'].lower() + '%')
    from . import live                          # messages on the live day appear when the clock passes them
    w.append(live.vis_ts('sent_at')); p.append(live.now(store))
    sql = f"select {LIST_COLS} from messages" + (' where ' + ' and '.join(w) if w else '') + ' order by sent_at, msg_id'
    limit = min(int(a.get('limit', 500)), 5000)
    return store.q(sql + f' limit {limit}', p)
