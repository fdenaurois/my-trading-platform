"""Failed trade management, the work of the day: five scripted settlement fails, a case on each fail, the three records
the cause is found in, files from the custodians and the counterparties, and the actions on a case.

A case is opened by rule on every delivery that fails (FC-01, FC-02 ...). The work on a case:
  assess     the cause (a code and a sentence) and the priority among the open cases; recorded directly, no approval
  propose    one action, decided by another person in the team that owns it
               chase       a message to the counterparty with the evidence                  Settlements sends it
               reinstruct  the instruction cancelled and sent again with the details on     Settlements
                           file: the counterparty's delivery record, or one instruction
                           per fund of the allocation record
               partial     the face available at the place of settlement delivered now,     Settlements
                           the rest left open
               escalate    the fail put to the front office with its impact                 Front office decides:
                                                                                            buy_in, replace or wait
An instruction is only amended to what is on file: the agent and account of the delivery record, the funds and faces of
the allocation record, the face held at the place of settlement.

What an approval sends (ISO 20022, in the message store, removed again when the clock is taken back before the approval):
  reinstruct, partial   sese.020 cancellation of the failing instruction, then sese.023 for each new instruction, at the
                        original settlement date so the days failing keep counting. A new instruction that can settle is
                        confirmed (sese.025) 25 minutes later if that is before the cut-off of its place of settlement;
                        the open part of a partial delivery is not confirmed
  chase                 the message is kept on the case as sent; nothing goes to the market
  escalate              the decision of the front office is kept on the case

Impact of a fail, per day it stays open (the inputs of the ranking; the rates are illustrative):
  penalty   the indicative EUR penalty of the Securities Fails list, payable when we fail to deliver
  funding   on a delivery that fails the cash is not received: settlement amount x overnight rate / 360
  cost per day in USD = penalty payable + funding; a receipt that fails costs nothing per day and earns a penalty in EUR

The three records (seeded with the script, read-only):
  GET /api/failcase/allocations?trade=   the allocation of a block to funds, with the time it was received
  GET /api/failcase/holdings?isin=       the face held by depot, and what is out on repo
  GET /api/failcase/delivery?party=      the counterparty's securities delivery details, with their validity and history

Scripted fails (off with HG_DAY_ISSUES=0), all failing from the start of the day.
GET /api/failcase/issues?answer_key=1 gives the cause, the expected priority, the expected action and the state of each.
  FT-1  BOND2612119001  receipt of a US Treasury from Pomeroy Securities: the counterparty is short
  FT-2  BOND2612119002  delivery of Halloran Logistics to Larkspur Pension Plan: part of our holding is at the sub-custodian
  FT-3  BOND2612119003  delivery of Northfield Utilities to Whitlock Asset Management: allocated to three funds after the instruction
  FT-4  BOND2612109004  delivery of Veltmann Energie to Tamsin Partners: instructed to the previous custodian of the client
  FT-5  REPO2612049005  return of Bund collateral by Banque Vernoux: short for a second day, for the front office

Files: a file placed in <project>/inbox/fails/ is received as a fail file (FF-01, FF-02 ...) at the time of the clock and
moves to inbox/_received/fails/. It is linked to every open case whose instruction reference or trade it names; a file that
names none is linked by hand.

Routes
  GET  /api/failcase/issues[?answer_key=1]
  GET  /api/failcase/list                      the cases with impact and priority
  GET  /api/failcase/case?id=<case or message id>
  GET  /api/failcase/files[?unlinked=1]        GET /api/failcase/file?id=
  POST /api/failcase/file/link                 {file_id, case_id, actor}
  POST /api/failcase/assess                    {case_id, cause_code, cause, priority, actor}
  POST /api/failcase/propose                   {case_id, action, reason, actor, ...}   chase: to, subject, body; partial: face;
                                               escalate: question
  POST /api/failcase/decide                    {prop_id, decision: approve|reject, note, actor, choice}   (not the proposer)

Tables: fd_script, fd_cases, fd_instr, fd_files, fd_links, fd_props, fd_posted, fd_alloc, fd_holdings, fd_delivery."""
import os, re, json, time as _time, mimetypes
from datetime import date, datetime, timedelta
from .. import live

D = live.LIVE_DAY
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
FOLDER = 'fails'
MAX_UPLOAD = 10 * 1024 * 1024
FUNDING = {'USD': 4.30, 'EUR': 2.00}        # overnight rate in percent, illustrative
SETTLE_AFTER = timedelta(minutes=25)
CAUSES = {'counterparty_short': 'The counterparty does not have the securities', 'inventory_short': 'Our securities are not at the place of settlement',
          'late_allocation': 'The allocation arrived after the instruction', 'wrong_delivery_details': 'The instruction does not match: delivery details',
          'no_cash': 'Cash is missing', 'other': 'Other'}
ACTIONS = {'chase': ('Chase the counterparty', 'Settlements'), 'reinstruct': ('Cancel and instruct again with the details on file', 'Settlements'),
           'partial': ('Deliver the face available, leave the rest open', 'Settlements'), 'escalate': ('Put to the front office', 'Front office')}
CHOICES = {'buy_in': 'Buy in', 'replace': 'Replacement trade', 'wait': 'Wait and claim the penalty'}
REASONS = {'CLAC': 'Counterparty insufficient securities', 'LACK': 'Insufficient deliverable securities in the account',
           'CMIS': 'Matching instruction not found', 'ICAG': 'Incorrect agent'}

T1, T2, T3, T4, T5 = 'BOND2612119001', 'BOND2612119002', 'BOND2612119003', 'BOND2612109004', 'REPO2612049005'
SCRIPT = [
    dict(issue='FT-1', trade=T1, clone='BOND2602241001', side='Buy', cpty='C017', face=85e6, price=99.25, accrued=138942.31, acc_days=14, per_days=182,
         td=date(2026, 12, 11), tt='09:58', sd=date(2026, 12, 14), agent='PMRYUS33', code='CLAC', status_at=datetime(2026, 12, 14, 15, 20)),
    dict(issue='FT-2', trade=T2, clone='BOND2611240001', side='Sell', cpty='C009', face=9e6, price=98.10, accrued=121262.50, acc_days=89, per_days=180,
         td=date(2026, 12, 11), tt='10:41', sd=date(2026, 12, 14), agent='BSCMUS33', code='LACK', status_at=datetime(2026, 12, 14, 15, 35)),
    dict(issue='FT-3', trade=T3, clone='BOND2604131001', side='Sell', cpty='C010', face=20e6, price=95.40, accrued=36833.33, acc_days=13, per_days=180,
         td=date(2026, 12, 11), tt='11:27', sd=date(2026, 12, 14), agent='BSCMUS33', code='CMIS', status_at=datetime(2026, 12, 14, 15, 35)),
    dict(issue='FT-4', trade=T4, clone='BOND2612031001', side='Sell', cpty='C006', face=15e6, price=99.20, accrued=267688.36, acc_days=193, per_days=365,
         td=date(2026, 12, 10), tt='13:52', sd=date(2026, 12, 14), agent='FNWKGB2L', code='ICAG', status_at=datetime(2026, 12, 14, 10, 5),
         sec='ZZVLT0030061', place=('MGTCBEBE', 'Euroclear Bank', 'EB-22871')),
]
REPO = dict(issue='FT-5', trade=T5, clone='REPO2612070001', cash=30e6, face=31e6, rate=2.45, start=date(2026, 12, 4), end=date(2026, 12, 11), tt='10:12',
            repurchase=30014291.67, code='CLAC', status_at=datetime(2026, 12, 11, 10, 5))
EXPECT = {
    'FT-1': dict(cause_code='counterparty_short', action='chase',
                 cause='Pomeroy Securities LLC did not deliver USD 85,000,000 face of the US Treasury 4.25% 2031: the custodian reports the counterparty short of '
                       'securities. Our instruction matched and the cash is in place',
                 outcome='Chase sent to Pomeroy with the matched instruction and the reason code; the largest fail by value and the last by impact: the cash '
                         'stays with the bank and no delivery of ours depends on it'),
    'FT-2': dict(cause_code='inventory_short', action='partial',
                 cause='USD 9,000,000 face of Halloran Logistics is due to Larkspur Pension Plan and only 4,000,000 is held at DTC; 8,000,000 sits at the '
                       'sub-custodian Bascom Bank and Trust',
                 outcome='Partial delivery of the 4,000,000 held at DTC; the remaining 5,000,000 stays open until the holding is moved from the sub-custodian'),
    'FT-3': dict(cause_code='late_allocation', action='reinstruct',
                 cause='The block of USD 20,000,000 face of Northfield Utilities was instructed to one account on December 11; Whitlock Asset Management allocated '
                       'it to three funds on December 14 at 16:55, after the DTC cut-off, and its custodian instructed fund by fund',
                 outcome='Block instruction cancelled and three instructions sent, one per fund of the allocation record (9,000,000, 7,000,000 and 4,000,000)'),
    'FT-4': dict(cause_code='wrong_delivery_details', action='reinstruct',
                 cause='The delivery of EUR 15,000,000 face of Veltmann Energie to Tamsin Partners LLP was instructed on December 10 to Fenwick Bank; Tamsin moved '
                       'its custody to Banque Vernoux from December 10 and the delivery record was updated on December 12',
                 outcome='Instruction cancelled and sent again to the agent and account of the delivery record; a penalty accrues for each day failed'),
    'FT-5': dict(cause_code='counterparty_short', action='escalate',
                 cause='Banque Vernoux has not returned EUR 31,000,000 face of the Bund at the close of the repo of December 4, due December 11: the '
                       'counterparty is short for a second business day',
                 outcome='Put to the repo desk with the penalty receivable and the days failing; the front office decides between a buy-in, a replacement trade '
                         'and waiting'),
}


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


TABLES = ('fd_script', 'fd_cases', 'fd_instr', 'fd_files', 'fd_links', 'fd_props', 'fd_posted', 'fd_alloc', 'fd_holdings', 'fd_delivery')


def init(store, reset=False):
    if reset:
        for t in TABLES:
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists fd_script (step varchar, done_at timestamp)')
    store.x("""create table if not exists fd_cases (case_id varchar, msg_id varchar, trade_id varchar, opened_at timestamp, cause_code varchar, cause varchar,
               priority integer, assessed_by varchar, assessed_at timestamp)""")
    store.x('create table if not exists fd_instr (case_id varchar, msg_id varchar, role varchar, face double, settles boolean, made_at timestamp)')
    store.x("""create table if not exists fd_files (file_id varchar, title varchar, sender varchar, received_at timestamp, body varchar, file_name varchar,
               mime varchar, path varchar, size_bytes bigint)""")
    store.x('create table if not exists fd_links (file_id varchar, case_id varchar, linked_by varchar, linked_at timestamp)')
    store.x("""create table if not exists fd_props (prop_id varchar, case_id varchar, action varchar, team varchar, detail varchar, reason varchar,
               proposed_by varchar, proposed_at timestamp, status varchar, decided_by varchar, decided_at timestamp, note varchar, choice varchar)""")
    store.x('create table if not exists fd_posted (prop_id varchar, tbl varchar, id varchar, posted_at timestamp)')
    store.x("""create table if not exists fd_alloc (trade_id varchar, alloc_id varchar, fund varchar, account varchar, agent_bic varchar, face double,
               received_at timestamp, source varchar)""")
    store.x('create table if not exists fd_holdings (isin varchar, depot varchar, depot_name varchar, kind varchar, face double, note varchar)')
    store.x("""create table if not exists fd_delivery (cpty_id varchar, party varchar, ccy varchar, place varchar, place_name varchar, agent_bic varchar,
               agent_name varchar, safekeeping varchar, valid_from date, valid_to date, updated_at timestamp, updated_by varchar, source varchar)""")
    seed(store)


# ---------------------------------------------------------------- the script
def _ins(store, table, row):
    cols = list(row.keys())
    store.x(f"insert into {table} ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [row[c] for c in cols])


def _one(store, sql, p):
    r = store.q(sql, p)
    return dict(r[0]) if r else None


def seed(store):
    """Plant the five fails: trades of earlier days, their settlement instructions with no confirmation, the status advice of
    the place of settlement and the three records. Safe to call again: it runs once per working copy."""
    if not issues_on() or store.q("select 1 from fd_script where step = 'seeded'"):
        return
    if store.q('select 1 from trades where trade_id = ?', [T1]):
        store.x("insert into fd_script values ('seeded', ?)", [datetime.now()])
        return
    n = 0

    def mid():
        nonlocal n
        n += 1
        return f'MF{n:05d}'                          # letters after the M: the numbers other modules allocate do not move
    for s in SCRIPT:
        t = _one(store, 'select * from trades where trade_id = ?', [s['clone']])
        st = _one(store, 'select * from security_trades where trade_id = ?', [s['clone']])
        m = _one(store, "select * from messages where trade_id = ? and msg_type like 'sese.023%'", [s['clone']])
        cp = _one(store, 'select * from ref_counterparties where cpty_id = ?', [s['cpty']])
        if not (t and st and m and cp):
            return
        src, st0 = dict(t), dict(st)
        sec_id = s.get('sec') or t['security_id']
        sec = _one(store, 'select * from ref_securities where security_id = ?', [sec_id])
        principal = round(s['face'] * s['price'] / 100, 2)
        net = round(principal + s['accrued'], 2)
        f = json.loads(m['fields_json'] or '{}')
        if s.get('place'):
            f.update(place=s['place'][0], place_name=s['place'][1], safekeeping=s['place'][2])
        f.update(isin=sec_id, security=sec['name'], side=s['side'], principal=principal, accrued=s['accrued'], accrued_days=s['acc_days'], cpty_agent=s['agent'],
                 cpty_name=cp['name'], cpty_lei=cp['lei'], price_display=f"{s['price']:.4f}", movement='RECE' if s['side'] == 'Buy' else 'DELI', face=s['face'])
        f.pop('yield_pct', None)
        st.update(trade_id=s['trade'], security_id=sec_id, side=s['side'], quantity=s['face'], price=s['price'], price_display=f"{s['price']:.4f}",
                  mid_price_at_trade=s['price'], accrued_per_100=round(s['accrued'] / s['face'] * 100, 8), accrued_days=s['acc_days'], period_days=s['per_days'],
                  principal=principal, accrued_amount=s['accrued'], net_amount=net, settle_date=s['sd'], desk_margin_usd=0.0, hedge_trade_id=None)
        tj = json.loads(t['terms_json'] or '{}')
        tj.update(trade_id=s['trade'], cpty_id=s['cpty'], trade_date=str(s['td']), trade_time=s['tt'], notional=s['face'], rate=s['price'], security_id=sec_id,
                  security=sec['name'], value_date=str(s['sd']), maturity=str(sec['maturity'])[:10], direction='Hargrove ' + ('buys' if s['side'] == 'Buy' else 'sells'),
                  side=1 if s['side'] == 'Buy' else -1, source='day script, settlement fails', linked_trade='')
        tj['security_trade'] = {k: (str(v)[:10] if isinstance(v, (date, datetime)) else v) for k, v in st.items() if k != 'trade_id'}
        t.update(trade_id=s['trade'], cpty_id=s['cpty'], cpty_name=cp['name'], trade_date=s['td'], trade_time=s['tt'], direction=s['side'], notional=s['face'],
                 rate=s['price'], price_display=f"{s['price']:.4f}", instrument=sec['name'], value_date=s['sd'], maturity=sec['maturity'], security_id=sec_id,
                 linked_trade_id=None, source='day script, settlement fails', day_one_pnl_usd=0.0, margin_desc=None, uti=None, terms_json=json.dumps(tj))
        _ins(store, 'trades', t)
        _ins(store, 'security_trades', st)
        sent = datetime.combine(s['td'], datetime.strptime(s['tt'], '%H:%M').time()) + timedelta(hours=3, minutes=12)
        m.update(trade_id=s['trade'], msg_id=mid(), sent_at=sent, reference=f"{s['trade']}-SI", trade_date=s['td'], value_date=s['sd'], amount=net, amount2=s['face'],
                 end_to_end_id=f"{s['trade']}-DVP", cpty_agent=s['agent'], account_agent=f['place'], receiver=f['place'], account=f['safekeeping'],
                 maturity=sec['maturity'], fields_json=json.dumps(f), status='Matched' if s['code'] in ('CLAC', 'LACK') else 'Unmatched')
        _ins(store, 'messages', m)
        _advice(store, m, f, s['code'], s['status_at'], mid())
        _history(store, src, t, {st0['net_amount']: net, st0['quantity']: s['face']}, s['face'] / st0['quantity'],
                 dict(f, party_b=cp['name'], party_b_lei=cp['lei'], security_id=sec_id, direction='Hargrove ' + ('buys' if s['side'] == 'Buy' else 'sells')), mid)
    # FT-5: a repo of December 4 whose closing leg has not settled
    r = REPO
    t = _one(store, 'select * from trades where trade_id = ?', [r['clone']])
    ms = store.q("select * from messages where trade_id = ? and msg_type like 'sese%' order by sent_at, msg_id", [r['clone']])
    if not t or len(ms) < 3:
        return
    tj = json.loads(t['terms_json'] or '{}')
    tj.update(trade_id=r['trade'], trade_date=str(r['start']), trade_time=r['tt'], notional=r['cash'], rate=r['rate'], value_date=str(r['start']),
              maturity=str(r['end']), source='day script, settlement fails')
    t.update(trade_id=r['trade'], trade_date=r['start'], trade_time=r['tt'], notional=r['cash'], rate=r['rate'], value_date=r['start'], maturity=r['end'],
             source='day script, settlement fails', day_one_pnl_usd=0.0, uti=None, terms_json=json.dumps(tj))
    src = _one(store, 'select * from trades where trade_id = ?', [r['clone']])
    _ins(store, 'trades', t)
    _history(store, src, t, {src['notional']: r['cash']}, r['cash'] / src['notional'],
             dict(face=r['face'], repo_rate=r['rate'], start=str(r['start']), end=str(r['end']), repurchase_amount=r['repurchase']), mid)
    shift = r['start'] - date(2026, 12, 7)
    closing = None
    for m in ms:
        m = dict(m)
        leg_close = 'closing' in (m['step'] or '')
        if m['msg_type'].startswith('sese.025') and leg_close:
            continue                                   # the closing leg is not confirmed: this is the fail
        f = json.loads(m['fields_json'] or '{}')
        f.update(face=r['face'], repo_rate=r['rate'], start=str(r['start']), end=str(r['end']), repurchase_amount=r['repurchase'])
        m.update(trade_id=r['trade'], msg_id=mid(), sent_at=m['sent_at'] + shift, trade_date=r['start'], value_date=r['end'] if leg_close else r['start'],
                 amount=r['repurchase'] if leg_close else r['cash'], amount2=r['face'], maturity=r['end'], fields_json=json.dumps(f),
                 reference=(m['reference'] or '').replace(r['clone'], r['trade']), related_ref=(m['related_ref'] or '').replace(r['clone'], r['trade']) or None,
                 end_to_end_id=(m['end_to_end_id'] or '').replace(r['clone'], r['trade']) or None, flow_id=None)
        _ins(store, 'messages', m)
        if m['msg_type'].startswith('sese.023') and leg_close:
            closing = (m, f)
    _advice(store, closing[0], closing[1], r['code'], r['status_at'], mid())
    _records(store)
    store.x("insert into fd_script values ('seeded', ?)", [datetime.now()])


def _history(store, src, new, amounts, ratio, fields, mid):
    """The messages of the trade before settlement (capture, trade report, confirmation), copied from the trade it is modelled on."""
    def when(t):
        return datetime.combine(t['trade_date'].date() if isinstance(t['trade_date'], datetime) else t['trade_date'], datetime.strptime(t['trade_time'], '%H:%M').time())
    shift = when(new) - when(src)
    old, tid = src['trade_id'], new['trade_id']

    def ref(v):
        if not v:
            return v
        return v.replace(old, tid) if old in v else f'{v}-{tid[-4:]}'

    def amt(v):
        if v is None:
            return None
        return next((n for o, n in amounts.items() if o is not None and abs(o - v) < 0.005), round(v * ratio, 2))
    for m in store.q("select * from messages where trade_id = ? and msg_type not like 'sese%' and step not like 'Settled%' order by sent_at, msg_id", [old]):
        m = dict(m)
        if m['sent_at'] - when(src) > timedelta(days=2):
            continue                                   # later events of the model trade (maturity, coupons) are not part of this one
        f = json.loads(m['fields_json'] or '{}') if m['fields_json'] else None
        if f is not None:
            f.update({k: v for k, v in fields.items() if k in f})
            if 'execution_ts' in f:
                f['execution_ts'] = when(new).isoformat()
            if f.get('mirror') and fields.get('side'):
                f['side'] = 'Sell' if fields['side'] == 'Buy' else 'Buy'
        m.update(trade_id=tid, msg_id=mid(), sent_at=m['sent_at'] + shift, reference=ref(m['reference']), related_ref=ref(m['related_ref']),
                 end_to_end_id=ref(m['end_to_end_id']) if m['end_to_end_id'] else None, flow_id=None, trade_date=new['trade_date'], value_date=new['value_date'],
                 maturity=new['maturity'], rate=new['rate'] if m['rate'] is not None else None, amount=amt(m['amount']), amount2=amt(m['amount2']), uti=None, fields_json=json.dumps(f) if f is not None else m['fields_json'])
        _ins(store, 'messages', m)


def _advice(store, m, f, code, at_, msg_id):
    """The status advice of the place of settlement on a failing instruction (sese.024), with its reason code."""
    a = dict(m)
    g = dict(f)
    g.update(reason_code=code, reason=REASONS[code], status='Unmatched' if code in ('CMIS', 'ICAG') else 'Failing')
    a.update(msg_id=msg_id, direction='in', msg_type='sese.024.001.10', step='Status advice' + (', closing leg' if 'closing' in (m['step'] or '') else ''),
             sender=m['receiver'], receiver=m['sender'], sent_at=at_, status=f"{g['status']}: {code}", reference=f"{m['account_agent'][:4]}{at_:%y%m%d}{msg_id[-5:]}",
             related_ref=m['reference'], fields_json=json.dumps(g), flow_id=None)
    _ins(store, 'messages', a)


def _records(store):
    al = [(T3, 'AL-01', 'Whitlock Core Bond Fund', 'BSCM-88104-CB', 'BSCMUS33', 9e6), (T3, 'AL-02', 'Whitlock Income Opportunities Fund', 'BSCM-88117-IO', 'BSCMUS33', 7e6),
          (T3, 'AL-03', 'Whitlock Short Duration Fund', 'BSCM-88125-SD', 'BSCMUS33', 4e6)]
    for a in al:
        store.x('insert into fd_alloc values (?, ?, ?, ?, ?, ?, ?, ?)', list(a) + [datetime(2026, 12, 14, 16, 55), 'Allocation by the investment manager on the confirmation platform'])
    hold = [('US9999T05P31', 'FRNYUS33', 'Fedwire Securities Service', 'place of settlement', 120e6, ''),
            ('ZZHLX0033031', 'DTCYUS33', 'The Depository Trust Company', 'place of settlement', 4e6, ''),
            ('ZZHLX0033031', 'BSCMUS33', 'Bascom Bank and Trust', 'sub-custodian', 8e6, 'a transfer to DTC takes one business day'),
            ('ZZNFU0031061', 'DTCYUS33', 'The Depository Trust Company', 'place of settlement', 26e6, ''),
            ('ZZVLT0030061', 'MGTCBEBE', 'Euroclear Bank', 'place of settlement', 25e6, ''),
            ('ZZDBR0036081', 'DAKVDEFF', 'Clearstream Banking AG, Frankfurt', 'place of settlement', 12e6, ''),
            ('ZZDBR0036081', 'VRNXDEFF', 'Banque Vernoux', 'out on repo', 31e6, f'collateral of {T5}, due back December 11')]
    for h in hold:
        store.x('insert into fd_holdings values (?, ?, ?, ?, ?, ?)', list(h))
    up = datetime(2026, 11, 2, 9, 0)
    dl = [('C017', 'Pomeroy Securities LLC', 'USD', 'FRNYUS33', 'Fedwire Securities Service', 'PMRYUS33', 'Pomeroy Securities LLC', 'PMRY-FWS-2200', date(2025, 3, 1), None, up, 'Reference data', 'onboarding'),
          ('C009', 'Larkspur Pension Plan', 'USD', 'DTCYUS33', 'The Depository Trust Company', 'BSCMUS33', 'Bascom Bank and Trust', 'BSCM-61940', date(2025, 6, 16), None, up, 'Reference data', 'onboarding'),
          ('C010', 'Whitlock Asset Management', 'USD', 'DTCYUS33', 'The Depository Trust Company', 'BSCMUS33', 'Bascom Bank and Trust', 'by fund, see the allocation', date(2025, 1, 6), None, up, 'Reference data', 'onboarding: one account per fund'),
          ('C006', 'Tamsin Partners LLP', 'EUR', 'MGTCBEBE', 'Euroclear Bank', 'FNWKGB2L', 'Fenwick Bank plc', 'EB-41077', date(2024, 9, 2), date(2026, 12, 9), datetime(2026, 12, 12, 10, 20), 'Reference data', 'superseded'),
          ('C006', 'Tamsin Partners LLP', 'EUR', 'MGTCBEBE', 'Euroclear Bank', 'VRNXDEFF', 'Banque Vernoux', 'EB-90352', date(2026, 12, 10), None, datetime(2026, 12, 12, 10, 20), 'Reference data', 'notice of change of custodian from Tamsin Partners dated December 9'),
          ('C003', 'Banque Vernoux', 'EUR', 'DAKVDEFF', 'Clearstream Banking AG, Frankfurt', 'VRNXDEFF', 'Banque Vernoux', 'CBF-3310', date(2024, 2, 5), None, up, 'Reference data', 'onboarding')]
    for d in dl:
        store.x('insert into fd_delivery values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', list(d))


# ---------------------------------------------------------------- cases
def _items(store, now):
    from . import fails as F
    return F.items(store, now)


def ensure_cases(store, now):
    """Rule: every delivery that fails gets a case; a replacement instruction stays on the case of the instruction it replaces."""
    known = {r['msg_id'] for r in store.q('select msg_id from fd_instr')}
    made = []
    for r in sorted(_items(store, now), key=lambda x: (str(x['isd']), x['trade_id'])):
        if r['status'] != 'failed' or r['msg_id'] in known:
            continue
        cid = f"FC-{store.q('select count(*) n from fd_cases')[0]['n'] + 1:02d}"
        at_ = now if r['isd'] == D else live.DAY_START
        store.x('insert into fd_cases values (?, ?, ?, ?, null, null, null, null, null)', [cid, r['msg_id'], r['trade_id'], at_])
        store.x('insert into fd_instr values (?, ?, ?, ?, ?, ?)', [cid, r['msg_id'], 'original', r['face'], True, at_])
        made.append(cid)
    return made


def impact(store, r):
    from . import settle as S
    fx = S.usd_rates(store)
    rate = float(fx.get(r['ccy']) or 1.0)
    amt = abs(r['amount'] or 0)
    deliver = r['movement'] == 'deliver'
    fund = round(amt * FUNDING.get(r['ccy'], 0) / 100 / 360, 2) if deliver else 0.0
    pen = r['penalty_per_day'] or 0.0
    pay = pen if deliver else 0.0
    return dict(value_usd=round(amt * rate, 2), funding_per_day=fund, funding_rate_pct=FUNDING.get(r['ccy']), penalty_per_day=pen,
                penalty_side=r['penalty_side'], cost_per_day_usd=round((fund + pay) * rate, 2),
                penalty_receivable_per_day_usd=round((0.0 if deliver else pen) * rate, 2), days_failing=r['days_failing'])


def cases(store, now):
    if not _has(store, 'fd_cases'):
        return []
    its = {r['msg_id']: r for r in _items(store, now)}
    ins = {}
    for i in store.q('select * from fd_instr where made_at <= ? order by made_at, msg_id', [now]):
        ins.setdefault(i['case_id'], []).append(i)
    props = {}
    for p in store.q('select * from fd_props where proposed_at <= ? order by prop_id', [now]):
        props.setdefault(p['case_id'], []).append(p)
    out = []
    for c in store.q('select * from fd_cases where opened_at <= ? order by case_id', [now]):
        o = its.get(c['msg_id'])
        if o is None:
            continue
        mine = ins.get(c['case_id'], [])
        live_i = [its[i['msg_id']] for i in mine if i['msg_id'] in its and its[i['msg_id']]['status'] != 'cancelled']
        open_i = [x for x in live_i if x['status'] != 'settled']
        face_open = sum(float(x['face'] or 0) for x in open_i)
        ps = props.get(c['case_id'], [])
        fo = next((p for p in reversed(ps) if p['action'] == 'escalate' and p['status'] == 'approved' and p['decided_at'] <= now), None)
        status = 'closed' if not open_i else ('partly settled' if len(open_i) < len(live_i) else 'open')
        if c['assessed_at'] and c['assessed_at'] > now:
            c = dict(c, cause_code=None, cause=None, priority=None, assessed_by=None, assessed_at=None)
        out.append(dict(c, trade_id=o['trade_id'], counterparty=o['counterparty'], isin=o['isin'], security=o['security'], movement=o['movement'], ccy=o['ccy'],
                        amount=o['amount'], face=o['face'], isd=o['isd'], place_name=o['place_name'], status=status, face_open=face_open,
                        instructions=[dict(msg_id=x['msg_id'], reference=x['reference'], status=x['status'], face=x['face'], amount=x['amount'], late=x['late'],
                                           days_failing=x['days_failing'], penalty=x['penalty'], settled_at=x['settled_at']) for x in
                                      [its[i['msg_id']] for i in mine if i['msg_id'] in its]],
                        impact=impact(store, dict(o, days_failing=max([x['days_failing'] for x in live_i] or [0]),
                                                  amount=(o['amount'] or 0) * (face_open / float(o['face']) if status != 'closed' and o['face'] else 1.0),
                                                  penalty_per_day=None if o['penalty_per_day'] is None else round(
                                                      o['penalty_per_day'] * (face_open / float(o['face']) if status != 'closed' and o['face'] else 1.0), 2))),
                        pending=any(p['status'] == 'pending' for p in ps), front_office=(CHOICES[fo['choice']] + ', ' + fo['decided_by']) if fo else None))
    return out


def _case(store, key, now):
    c = next((x for x in cases(store, now) if key in (x['case_id'], x['msg_id']) or any(i['msg_id'] == key for i in x['instructions'])), None)
    if c is None:
        raise KeyError(key)
    return c


def overlay(store, items, now):
    """Called by the Securities Fails list: the case, its cause and its priority on each instruction."""
    if not _has(store, 'fd_cases'):
        return
    by = {}
    for c in cases(store, now):
        for i in c['instructions']:
            by[i['msg_id']] = c
    for r in items:
        c = by.get(r['msg_id'])
        if c:
            r.update(case_id=c['case_id'], case_status=c['status'], cause_code=c['cause_code'], priority=c['priority'],
                     cost_per_day_usd=c['impact']['cost_per_day_usd'], case_pending=c['pending'])


# ---------------------------------------------------------------- the three records
def allocations(store, trade_id, now):
    return store.q('select * from fd_alloc where trade_id = ? and received_at <= ? order by alloc_id', [trade_id, now])


def holdings(store, isin):
    return store.q('select * from fd_holdings where isin = ? order by case kind when \'place of settlement\' then 0 when \'sub-custodian\' then 1 else 2 end', [isin])


def delivery(store, party, ccy=None):
    w, p = '', [party, party]
    if ccy:
        w, p = ' and ccy = ?', [party, party, ccy]
    return store.q(f'select * from fd_delivery where (cpty_id = ? or party = ?){w} order by party, ccy, valid_from', p)


def current_delivery(store, party, ccy):
    r = [d for d in delivery(store, party, ccy) if d['valid_to'] is None]
    return r[-1] if r else None


def r_alloc(app, a):
    s = app.store
    return dict(trade_id=a.get('trade'), allocations=allocations(s, a.get('trade') or '', live.now(s)))


def r_hold(app, a):
    return dict(isin=a.get('isin'), holdings=holdings(app.store, a.get('isin') or ''))


def r_deliv(app, a):
    return dict(party=a.get('party'), records=delivery(app.store, a.get('party') or '', a.get('ccy')))


# ---------------------------------------------------------------- files
def scan_inbox(store, now):
    d = os.path.join(INBOX, FOLDER)
    if not os.path.isdir(d):
        return []
    made, cs = [], None
    for fn in sorted(os.listdir(d)):
        src = os.path.join(d, fn)
        if fn.startswith('.') or fn.lower() in ('readme.md', 'readme.txt') or not os.path.isfile(src):
            continue
        st = os.stat(src)
        if _time.time() - st.st_mtime < 2 or st.st_size == 0 or st.st_size > MAX_UPLOAD:
            continue
        fid = f"FF-{store.q('select count(*) n from fd_files')[0]['n'] + 1:02d}"
        mime = mimetypes.guess_type(fn)[0] or 'application/octet-stream'
        body, sender = '', ''
        title = re.sub(r'^\d+[ _-]+', '', os.path.splitext(fn)[0]).replace('_', ' ').replace('-', ' ').strip() or fn
        title = title[0].upper() + title[1:]
        if os.path.splitext(fn)[1].lower() in ('.txt', '.eml', '.md', '.csv', '.json', '.xml'):
            with open(src, 'r', encoding='utf-8', errors='replace') as f:
                body = f.read()
            m = re.search(r'^From:\s*(.+)$', body, re.M)
            if m:
                sender = m.group(1).strip()
                sj = re.search(r'^Subject:\s*(.+)$', body, re.M)
                title = sj.group(1).strip() if sj else title
        linked = []
        if body:
            cs = cs if cs is not None else cases(store, now)
            low = body.lower()
            for c in cs:
                keys = [c['trade_id']] + [i['reference'] for i in c['instructions']]
                if c['status'] != 'closed' and any(k and k.lower() in low for k in keys):
                    linked.append(c['case_id'])
        dst_dir = os.path.join(INBOX, '_received', FOLDER)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f'{fid}_{int(_time.time())}_{fn}')
        os.replace(src, dst)
        store.x('insert into fd_files values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [fid, title, sender, now, body, fn, mime, dst, st.st_size])
        for cid in linked:
            store.x('insert into fd_links values (?, ?, ?, ?)', [fid, cid, 'automatic', now])
        live.emit(store, 'fail', f"Fail file received: {title}" + (f", linked to {', '.join(linked)}" if linked else ', not linked to a case'),
                  sim_ts=now, source='fails', ref_type='fail_file', ref_id=fid, detail={'file': fn, 'cases': linked})
        made.append(fid)
    return made


def files(store, now, case_id=None, unlinked=False):
    fs = store.q('select file_id, title, sender, received_at, file_name, mime, size_bytes from fd_files where received_at <= ? order by received_at, file_id', [now])
    ln = {}
    for x in store.q('select * from fd_links where linked_at <= ? order by linked_at', [now]):
        ln.setdefault(x['file_id'], []).append(x)
    out = []
    for f in fs:
        l = ln.get(f['file_id'], [])
        f = dict(f, cases=[x['case_id'] for x in l], linked_by=', '.join(sorted({x['linked_by'] for x in l})))
        if case_id and case_id not in f['cases']:
            continue
        if unlinked and f['cases']:
            continue
        out.append(f)
    return out


def r_files(app, a):
    s = app.store
    return files(s, live.now(s), a.get('case'), a.get('unlinked') == '1')


def r_file(app, a):
    s = app.store
    now = live.now(s)
    r = s.q('select * from fd_files where file_id = ? and received_at <= ?', [a['id'], now])
    if not r:
        raise KeyError(a['id'])
    r = dict(r[0])
    r.pop('path', None)
    r['cases'] = [x['case_id'] for x in s.q('select case_id from fd_links where file_id = ? and linked_at <= ?', [a['id'], now])]
    return r


def _actor(b):
    a = (b.get('actor') or '').strip()
    if not a:
        raise ValueError('say who is acting')
    return a


def r_link(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    f = s.q('select file_id from fd_files where file_id = ? and received_at <= ?', [b.get('file_id') or '', now])
    if not f:
        raise KeyError(b.get('file_id'))
    c = _case(s, b.get('case_id') or '', now)
    if s.q('select 1 from fd_links where file_id = ? and case_id = ?', [f[0]['file_id'], c['case_id']]):
        raise ValueError(f"{f[0]['file_id']} is already linked to {c['case_id']}")
    s.x('insert into fd_links values (?, ?, ?, ?)', [f[0]['file_id'], c['case_id'], actor, now])
    live.emit(s, 'fail', f"Fail file {f[0]['file_id']} linked to {c['case_id']} by {actor}", sim_ts=now, source='fails', ref_type='fail_file', ref_id=f[0]['file_id'],
              trade_id=c['trade_id'], detail={'case': c['case_id']})
    return dict(ok=True, file_id=f[0]['file_id'], case_id=c['case_id'])


# ---------------------------------------------------------------- assessment and proposals
def r_assess(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = _case(s, b.get('case_id') or '', now)
    code, cause = b.get('cause_code'), (b.get('cause') or '').strip()
    if code not in CAUSES:
        raise ValueError('cause_code is one of ' + ', '.join(CAUSES))
    if not cause:
        raise ValueError('state the cause in a sentence, with the record it was found in')
    pr = b.get('priority')
    try:
        pr = int(pr) if pr not in (None, '') else None
    except (TypeError, ValueError):
        raise ValueError('priority is a whole number, 1 for the fail to work first')
    if pr is not None and pr < 1:
        raise ValueError('priority starts at 1')
    s.x('update fd_cases set cause_code = ?, cause = ?, priority = ?, assessed_by = ?, assessed_at = ? where case_id = ?', [code, cause, pr, actor, now, c['case_id']])
    live.emit(s, 'fail', f"{c['case_id']} {c['trade_id']}: cause recorded by {actor}, {CAUSES[code].lower()}" + (f", priority {pr}" if pr else ''), sim_ts=now, source='fails',
              ref_type='message', ref_id=c['msg_id'], trade_id=c['trade_id'], detail={'case': c['case_id'], 'cause_code': code, 'priority': pr})
    return dict(ok=True, case_id=c['case_id'], cause_code=code, priority=pr)


def _instr(store, c, now):
    """The failing instruction of the case that an action applies to: the first one still open."""
    i = next((x for x in c['instructions'] if x['status'] == 'failed'), None)
    if i is None:
        raise ValueError(f"{c['case_id']} has no failing instruction left")
    m = _one(store, 'select * from messages where msg_id = ?', [i['msg_id']])
    return i, m, json.loads(m['fields_json'] or '{}')


def _available(store, isin, place):
    return sum(float(h['face']) for h in holdings(store, isin) if h['depot'] == place and h['kind'] == 'place of settlement')


def plan(store, c, action, b, now):
    """What an action would do, checked against the records. Returns the detail kept on the proposal."""
    i, m, f = _instr(store, c, now)
    if action == 'chase':
        to, subject, body = (b.get('to') or '').strip(), (b.get('subject') or '').strip(), (b.get('body') or '').strip()
        if not (to and subject and body):
            raise ValueError('a chase has a recipient (to), a subject and a body with the evidence')
        return dict(to=to, subject=subject, body=body, instruction=i['msg_id'])
    if action == 'escalate':
        q = (b.get('question') or '').strip()
        if not q:
            raise ValueError('say what the front office has to decide, with the impact (question)')
        return dict(question=q, instruction=i['msg_id'], choices=list(CHOICES))
    if action == 'partial':
        if c['movement'] != 'deliver':
            raise ValueError('a partial delivery applies to a delivery of ours')
        try:
            face = float(b.get('face'))
        except (TypeError, ValueError):
            raise ValueError('face is the amount to deliver now')
        av = _available(store, c['isin'], f.get('place'))
        if face <= 0 or face >= float(i['face']):
            raise ValueError(f"the partial face is between 0 and the face of the instruction, {float(i['face']):,.0f}")
        if face > av:
            raise ValueError(f"only {av:,.0f} is held at the place of settlement")
        return dict(instruction=i['msg_id'], new=[dict(face=face, settles=True, label='delivered now'), dict(face=float(i['face']) - face, settles=False, label='left open')])
    # reinstruct
    al = allocations(store, c['trade_id'], now)
    if al:
        if abs(sum(a['face'] for a in al) - float(i['face'])) > 0.5:
            raise ValueError('the allocation record does not add up to the face of the instruction')
        return dict(instruction=i['msg_id'], basis='allocation record', new=[dict(face=a['face'], settles=True, label=a['fund'], account=a['account'], agent=a['agent_bic']) for a in al])
    party = _one(store, 'select cpty_id from trades where trade_id = ?', [c['trade_id']])['cpty_id']
    cur = current_delivery(store, party, c['ccy'])
    if not cur:
        raise ValueError('there is no delivery record for this counterparty and currency')
    if cur['agent_bic'] == f.get('cpty_agent') and cur['place'] == f.get('place'):
        raise ValueError('nothing to change: the instruction already carries the agent and place of the delivery record')
    can = c['movement'] != 'deliver' or _available(store, c['isin'], cur['place']) >= float(i['face'])
    return dict(instruction=i['msg_id'], basis='delivery record', new=[dict(face=float(i['face']), settles=can, label=f"{cur['agent_name']} at {cur['place_name']}",
                agent=cur['agent_bic'], place=cur['place'], place_name=cur['place_name'], cpty_account=cur['safekeeping'])])


def r_propose(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = _case(s, b.get('case_id') or '', now)
    if c['status'] == 'closed':
        raise ValueError(f"{c['case_id']} is closed")
    act = b.get('action')
    if act not in ACTIONS:
        raise ValueError('action is one of ' + ', '.join(ACTIONS))
    reason = (b.get('reason') or '').strip()
    if not reason:
        raise ValueError('give the reason for the action, with the evidence')
    if s.q("select 1 from fd_props where case_id = ? and status = 'pending'", [c['case_id']]):
        raise ValueError('a proposal is already pending on this case')
    det = plan(s, c, act, b, now)
    pid = f"FP-{s.q('select count(*) n from fd_props')[0]['n'] + 1:03d}"
    s.x('insert into fd_props values (?, ?, ?, ?, ?, ?, ?, ?, ?, null, null, null, null)', [pid, c['case_id'], act, ACTIONS[act][1], json.dumps(det), reason, actor, now, 'pending'])
    live.emit(s, 'fail', f"{c['case_id']} {c['trade_id']}: {ACTIONS[act][0].lower()} proposed by {actor}, for {ACTIONS[act][1]} to decide ({pid})", sim_ts=now, source='fails',
              ref_type='message', ref_id=c['msg_id'], trade_id=c['trade_id'], detail={'case': c['case_id'], 'prop': pid, 'action': act})
    return dict(ok=True, prop_id=pid, team=ACTIONS[act][1], plan=det)


def _send(store, pid, row, now):
    _ins(store, 'messages', row)
    store.x('insert into fd_posted values (?, ?, ?, ?)', [pid, 'messages', row['msg_id'], now])


def execute(store, p, c, det, now):
    """Cancel the failing instruction and send the new ones; confirm those that can settle before the cut-off."""
    from . import fails as F
    m = _one(store, 'select * from messages where msg_id = ?', [det['instruction']])
    f = json.loads(m['fields_json'] or '{}')
    n0 = store.q("select count(*) n from messages where msg_id like 'MR%'")[0]['n']
    k = 0

    def mid():
        nonlocal k
        k += 1
        return f'MR{n0 + k:05d}'
    out = []
    x = dict(m)
    x.update(msg_id=mid(), msg_type='sese.020.001.07', step='Cancellation request', sent_at=now, status='Cancelled', reference=m['reference'] + '-CXL', related_ref=m['reference'], flow_id=None)
    _send(store, p['prop_id'], x, now)
    out.append(f"instruction {m['reference']} cancelled")
    tot = float(f.get('face') or m['amount2'] or 0) or 1.0
    n_inst = store.q('select count(*) n from fd_instr where case_id = ?', [c['case_id']])[0]['n']
    for j, nw in enumerate(det['new'], 1):
        share = float(nw['face']) / tot
        g = dict(f)
        g.update(face=nw['face'], replaces=m['reference'])
        for key in ('principal', 'accrued', 'repurchase_amount'):
            if isinstance(g.get(key), (int, float)):
                g[key] = round(g[key] * share, 2)
        if nw.get('agent'):
            g['cpty_agent'] = nw['agent']
        if nw.get('place'):
            g.update(place=nw['place'], place_name=nw['place_name'])
        if nw.get('account') or nw.get('cpty_account'):
            g['cpty_account'] = nw.get('account') or nw.get('cpty_account')
        if nw.get('label'):
            g['for'] = nw['label']
        ref = f"{m['reference']}-R{n_inst + j - 1}"
        y = dict(m)
        y.update(msg_id=mid(), sent_at=now, status='Matched' if nw['settles'] else 'Pending', reference=ref, related_ref=m['reference'], amount=round((m['amount'] or 0) * share, 2),
                 amount2=nw['face'], cpty_agent=g.get('cpty_agent'), account_agent=g.get('place') or m['account_agent'], receiver=g.get('place') or m['receiver'],
                 fields_json=json.dumps(g), flow_id=None, step=(m['step'] or 'Settlement instruction') + ', sent again')
        _send(store, p['prop_id'], y, now)
        store.x('insert into fd_instr values (?, ?, ?, ?, ?, ?)', [c['case_id'], y['msg_id'], 'replacement', nw['face'], nw['settles'], now])
        store.x('insert into fd_posted values (?, ?, ?, ?)', [p['prop_id'], 'fd_instr', y['msg_id'], now])
        line = f"{nw['face']:,.0f} face instructed, {nw.get('label') or ''} ({ref})"
        ct = (F.PLACE_CUTOFF.get(g.get('place')) or F.DEFAULT_CUTOFF.get(m['ccy'], F.DEFAULT_CUTOFF['USD']))[0]
        at_ = now + SETTLE_AFTER
        if nw['settles'] and at_ <= datetime.combine(D, ct):
            z = dict(y)
            z.update(msg_id=mid(), direction='in', msg_type='sese.025.001.09', step='Settled', sender=y['receiver'], receiver=y['sender'], sent_at=at_, status='Settled',
                     reference=f"{(y['account_agent'] or 'CSD')[:4]}{D:%y%m%d}{z_no(store)}", related_ref=ref)
            _send(store, p['prop_id'], z, now)
            line += f", settles at {at_:%H:%M}"
        elif nw['settles']:
            line += ', after the cut-off of the day: it settles on the next business day'
        else:
            line += ', stays open'
        out.append(line)
    return out


def z_no(store):
    return f"{60000 + store.q('select count(*) n from fd_posted')[0]['n']:05d}"


def r_decide(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    p = s.q('select * from fd_props where prop_id = ? and proposed_at <= ?', [b.get('prop_id') or '', now])
    if not p:
        raise KeyError(b.get('prop_id'))
    p = p[0]
    if p['status'] != 'pending':
        raise ValueError(f"{p['prop_id']} is already {p['status']}")
    if actor == p['proposed_by']:
        raise ValueError(f"four eyes: the proposal is decided by another person, in {p['team']}")
    dec = b.get('decision')
    if dec not in ('approve', 'reject'):
        raise ValueError('decision is approve or reject')
    choice, done = None, []
    c = _case(s, p['case_id'], now)
    det = json.loads(p['detail'] or '{}')
    if dec == 'approve':
        if p['action'] == 'escalate':
            choice = b.get('choice')
            if choice not in CHOICES:
                raise ValueError('the front office chooses one of ' + ', '.join(CHOICES) + ' (choice)')
            done.append(f"front office decision: {CHOICES[choice].lower()}")
        elif p['action'] == 'chase':
            done.append(f"chase sent to {det['to']}")
        else:
            det = plan(s, c, p['action'], dict(face=det['new'][0]['face']) if p['action'] == 'partial' else {}, now)   # checked again at the time of the decision
            done = execute(s, p, c, det, now)
    s.x('update fd_props set status = ?, decided_by = ?, decided_at = ?, note = ?, choice = ? where prop_id = ?',
        ['approved' if dec == 'approve' else 'rejected', actor, now, (b.get('note') or '').strip(), choice, p['prop_id']])
    live.emit(s, 'fail', f"{c['case_id']} {c['trade_id']}: {ACTIONS[p['action']][0].lower()} {'approved' if dec == 'approve' else 'rejected'} by {actor} ({p['team']})"
              + (f", {CHOICES[choice].lower()}" if choice else ''), sim_ts=now, source='fails', ref_type='message', ref_id=c['msg_id'], trade_id=c['trade_id'],
              detail={'case': c['case_id'], 'prop': p['prop_id'], 'decision': dec, 'choice': choice})
    return dict(ok=True, prop_id=p['prop_id'], status='approved' if dec == 'approve' else 'rejected', done=done)


def case(store, key, now):
    c = _case(store, key, now)
    ps = []
    for p in store.q('select * from fd_props where case_id = ? and proposed_at <= ? order by prop_id', [c['case_id'], now]):
        p = dict(p, detail=json.loads(p['detail'] or '{}'), label=ACTIONS[p['action']][0])
        if p['decided_at'] and p['decided_at'] > now:
            p.update(status='pending', decided_by=None, decided_at=None, note=None, choice=None)
        ps.append(p)
    i0 = _one(store, 'select * from messages where msg_id = ?', [c['msg_id']])
    f0 = json.loads(i0['fields_json'] or '{}')
    adv = store.q(f"""select msg_id, sent_at, status, fields_json from messages where msg_type like 'sese.024%' and related_ref = ? and {live.vis_ts('sent_at')}
                      order by sent_at desc""", [i0['reference'], now])
    t = _one(store, 'select cpty_id, product, book from trades where trade_id = ?', [c['trade_id']])
    hold = holdings(store, c['isin'])
    return dict(c, advice=[dict(msg_id=a['msg_id'], sent_at=a['sent_at'], status=a['status'], reason=json.loads(a['fields_json'] or '{}').get('reason')) for a in adv],
                instructed=dict(sent_at=i0['sent_at'], place=f0.get('place'), place_name=f0.get('place_name'), cpty_agent=f0.get('cpty_agent'), safekeeping=f0.get('safekeeping')),
                records=dict(allocations=allocations(store, c['trade_id'], now), holdings=hold, delivery=delivery(store, t['cpty_id'], c['ccy']),
                             available_at_place=_available(store, c['isin'], f0.get('place'))),
                files=files(store, now, c['case_id']), unlinked_files=files(store, now, unlinked=True), proposals=ps,
                causes=[dict(code=k, label=v) for k, v in CAUSES.items()], actions=[dict(code=k, label=v[0], team=v[1]) for k, v in ACTIONS.items()],
                choices=[dict(code=k, label=v) for k, v in CHOICES.items()], funding_rates=FUNDING)


def r_case(app, a):
    s = app.store
    return case(s, a.get('id') or '', live.now(s))


def r_list(app, a):
    s = app.store
    now = live.now(s)
    cs = cases(s, now)
    op = [c for c in cs if c['status'] != 'closed']
    return dict(now=now, cases=cs, kpis=dict(open=len(op), closed=len(cs) - len(op), not_assessed=sum(1 for c in op if not c['cause_code']),
                                             cost_per_day_usd=round(sum(c['impact']['cost_per_day_usd'] for c in op), 2),
                                             value_usd=round(sum(c['impact']['value_usd'] for c in op), 2)),
                note='Cost per day: penalty payable plus funding of the cash not received, at illustrative rates.')


# ---------------------------------------------------------------- clock
def on_tick(store, now):
    if not _has(store, 'fd_script') or not _has(store, 'fd_delivery'):
        init(store, False)
    seed(store)
    try:
        ensure_cases(store, now)
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()


def on_rewind(store, at_):
    if not _has(store, 'fd_props'):
        return
    for x in store.q('select tbl, id from fd_posted where posted_at > ?', [at_]):
        store.x(f"delete from {x['tbl']} where msg_id = ?", [x['id']])
    store.x('delete from fd_posted where posted_at > ?', [at_])
    store.x('delete from fd_links where linked_at > ?', [at_])
    store.x('delete from fd_files where received_at > ?', [at_])
    store.x("update fd_props set status = 'pending', decided_by = null, decided_at = null, note = null, choice = null where decided_at > ? and proposed_at <= ?", [at_, at_])
    store.x('delete from fd_props where proposed_at > ?', [at_])
    store.x('update fd_cases set cause_code = null, cause = null, priority = null, assessed_by = null, assessed_at = null where assessed_at > ?', [at_])
    for c in store.q('select case_id, msg_id from fd_cases where opened_at > ?', [at_]):
        store.x('delete from fd_instr where case_id = ?', [c['case_id']])
    store.x('delete from fd_cases where opened_at > ?', [at_])


# ---------------------------------------------------------------- the answer key
def day_issues(store, now):
    if not issues_on() or not _has(store, 'fd_cases'):
        return []
    cs = {c['trade_id']: c for c in cases(store, now)}
    props = store.q("select case_id, action from fd_props where status = 'approved' and decided_at <= ?", [now])
    rank = sorted([c for c in cs.values() if c['trade_id'] in (T1, T2, T3, T4, T5)], key=lambda c: (-c['impact']['cost_per_day_usd'], -c['impact']['days_failing'], c['case_id']))
    order = {c['trade_id']: n for n, c in enumerate(rank, 1)}
    out = []
    for s in SCRIPT + [REPO]:
        c = cs.get(s['trade'])
        e = EXPECT[s['issue']]
        done = bool(c) and any(p['case_id'] == c['case_id'] and p['action'] == e['action'] for p in props)
        out.append(dict(issue=s['issue'], trade_id=s['trade'], case_id=c['case_id'] if c else None, at=live.DAY_START, raised=c is not None, kind='settlement fail',
                        reason_code=s['code'], cause_code=e['cause_code'], cause=e['cause'], expected_action=e['action'], outcome=e['outcome'],
                        expected_priority=order.get(s['trade']), value_usd=c['impact']['value_usd'] if c else None,
                        cost_per_day_usd=c['impact']['cost_per_day_usd'] if c else None, recorded_cause=c['cause_code'] if c else None,
                        recorded_priority=c['priority'] if c else None, open=not done))
    return out


def r_issues(app, a):
    s = app.store
    iss = day_issues(s, live.now(s))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes, priorities and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss, priority_rule='cost per day in USD, highest first; then days failing')


ROUTES = {
    'GET /api/failcase/issues': r_issues,
    'GET /api/failcase/list': r_list,
    'GET /api/failcase/case': r_case,
    'GET /api/failcase/allocations': r_alloc,
    'GET /api/failcase/holdings': r_hold,
    'GET /api/failcase/delivery': r_deliv,
    'GET /api/failcase/files': r_files,
    'GET /api/failcase/file': r_file,
    'POST /api/failcase/file/link': r_link,
    'POST /api/failcase/assess': r_assess,
    'POST /api/failcase/propose': r_propose,
    'POST /api/failcase/decide': r_decide,
}
