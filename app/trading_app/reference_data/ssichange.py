"""Settlement instruction change (stream D, screen `ssichange`).

Tables
  ssichange_contacts   the client contacts on file (name, role, phone, email): the only numbers a call-back may use
  ssichange_requests   change requests as received: channel, sender, the instruction in force when received and the one requested
  ssichange_steps      call-back (number used, contact, outcome), approve, reject, effective
  ssichange_baseline   ref_ssi as loaded from the base, to spot instructions changed outside this workflow

Workflow: received, call-back to a contact on file, four-eyes approval (the approver is neither the person who logged the
request nor the one who made the call-back), effective at the requested time. When an approved change becomes effective the
module writes ref_ssi through store.amend(..., 'Reference data'), so the change is logged in `changes`."""
import json
from datetime import datetime, date, timedelta
from .. import live

D = live.LIVE_DAY
SLA_MIN = 60
FIELDS = ['agent_bic', 'agent_name', 'account', 'aba', 'rail']
_SIG = {}

CONTACTS = [
    ('C001', 'Nora Lindqvist', 'Operations manager', '+1 212 555 0141', 'n.lindqvist@granberry-fund.example'),
    ('C002', 'Wes Haldane', 'Assistant treasurer', '+1 312 555 0117', 'treasury@kingbirdgap.example'),
    ('C003', 'Claire Moreau', 'Settlement desk', '+33 1 99 00 41 20', 'settlements@vernoux.example'),
    ('C004', 'Oliver Grant', 'Payments operations', '+44 20 7946 0321', 'payments.ops@fenwickbank.example'),
    ('C005', 'Priyanka Shah', 'Fund operations', '+1 203 555 0188', 'fundops@ashcombe.example'),
    ('C006', 'Harriet Cole', 'Head of operations', '+44 20 7946 0588', 'h.cole@tamsinpartners.example'),
    ('C006', 'Ian Brooke', 'Operations analyst', '+44 20 7946 0590', 'i.brooke@tamsinpartners.example'),
    ('C007', 'Marc Tremblay', 'Treasurer', '+1 416 555 0164', 'treasury@corbel.example'),
    ('C008', 'Jonas Albrecht', 'Treasury operations', '+49 69 5550 1342', 'j.albrecht@northvale-insurance.example'),
    ('C008', 'Sabine Kort', 'Head of treasury', '+49 69 5550 1300', 's.kort@northvale-insurance.example'),
    ('C009', 'Denise Fairbanks', 'Investment operations', '+1 617 555 0129', 'invops@larkspurpension.example'),
    ('C010', 'Rob Castellano', 'Middle office', '+1 646 555 0173', 'middleoffice@whitlockam.example'),
    ('C011', 'Katrin Vogel', 'Settlements', '+49 69 5550 1877', 'settlements@marlowebank.example'),
    ('C012', 'Gail Ostrowski', 'Treasury analyst', '+1 312 555 0152', 'treasury@pembertonfoods.example'),
    ('C013', 'Samuel Okafor', 'Operations', '+44 20 7946 0744', 'operations@ellerysf.example'),
    ('CCP1', 'Clearing operations', 'Member services', '+44 20 7946 0100', 'members@lchswapclear.example'),
    ('CCP2', 'Clearing operations', 'Member services', '+1 312 555 0100', 'members@cmeclearing.example'),
    ('CCP3', 'Clearing operations', 'Member services', '+49 69 5550 1100', 'members@eurexclearing.example'),
    ('CCP4', 'Clearing operations', 'Member services', '+1 212 555 0100', 'members@ficc.example'),
]


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'ssichange_steps') or not _has(store, 'ssichange_baseline'):
        init(store, False)


def _ts(v):
    if v in (None, ''):
        return None
    s = str(v).strip().replace(' ', 'T')
    if len(s) <= 5 and ':' in s:
        hh, mm = s.split(':')
        return datetime(D.year, D.month, D.day, int(hh), int(mm))
    return datetime.fromisoformat(s[:19])


def country(bic):
    return (bic or '')[4:6] if bic and len(bic) >= 6 else None


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        for t in ('ssichange_contacts', 'ssichange_requests', 'ssichange_steps', 'ssichange_baseline'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists ssichange_contacts (cpty_id varchar, contact varchar, role varchar, phone varchar, email varchar, verified_on date)')
    store.x("""create table if not exists ssichange_requests (req_id varchar, cpty_id varchar, cpty_name varchar, ccy varchar, channel varchar,
               received_at timestamp, sender_name varchar, sender_email varchar, sender_phone varchar, logged_by varchar,
               cur_agent_bic varchar, cur_agent_name varchar, cur_account varchar, cur_aba varchar, cur_rail varchar,
               new_agent_bic varchar, new_agent_name varchar, new_account varchar, new_aba varchar, new_rail varchar, new_country varchar,
               effective_at timestamp, reason varchar, message_text varchar, origin varchar)""")
    store.x("""create table if not exists ssichange_steps (step_id integer, req_id varchar, action varchar, actor varchar, ts timestamp,
               phone_used varchar, contact varchar, outcome varchar, note varchar, origin varchar)""")
    if not _has(store, 'ssichange_baseline'):
        store.x('create table ssichange_baseline as select * from ref_ssi')
    if not store.q('select count(*) n from ssichange_contacts')[0]['n']:
        seed(store)


def seed(store):
    store.xmany('insert into ssichange_contacts values (?, ?, ?, ?, ?, ?)', [list(c) + [date(2026, 3, 2)] for c in CONTACTS])
    ssi = {(r['party_id'], r['ccy']): r for r in store.q('select * from ref_ssi')}

    def req(rid, cpty, ccy, channel, at, sname, semail, sphone, logged_by, new, eff, reason, text):
        cur = ssi[(cpty, ccy)]
        store.x('insert into ssichange_requests values (' + ', '.join(['?'] * 25) + ')',
                [rid, cpty, cur['party_name'], ccy, channel, at, sname, semail, sphone, logged_by,
                 cur['agent_bic'], cur['agent_name'], cur['account'], cur['aba'], cur['rail'],
                 new['agent_bic'], new['agent_name'], new['account'], new.get('aba'), new['rail'], country(new['agent_bic']), eff, reason, text, 'scheduled'])

    t = ssi[('C006', 'GBP')]
    req('SSI-0001', 'C006', 'GBP', 'Signed letter on the client portal', T(8, 35), 'Harriet Cole', 'h.cole@tamsinpartners.example',
        '+44 20 7946 0588', 'Priya Raman',
        dict(agent_bic=t['agent_bic'], agent_name=t['agent_name'], account='C006-GBP-5575912', rail=t['rail']), T(16, 0),
        'Client account restructured at its custodian; GBP cash moves to a new account at the same bank',
        'Please update our standing settlement instructions for GBP with effect from 15 December 2026, 16:00 London: '
        'beneficiary bank Fenwick Bank plc (FNWKGB2L), account C006-GBP-5575912. Signed by two authorised signatories '
        'of Tamsin Partners LLP. Contact Harriet Cole, Head of operations.')
    n = ssi[('C008', 'USD')]
    req('SSI-0002', 'C008', 'USD', 'Email', T(9, 48), 'Jonas Albrecht', 'j.albrecht@northvale-insure.example', '+357 22 555 019', 'Priya Raman',
        dict(agent_bic='PLGSCY2L', agent_name='Pelagos Commercial Bank Ltd, Limassol', account='CY-PLGS-0049-8812-01', rail='Fedwire Funds (via correspondent)'),
        T(9, 48), 'Change of banking provider, effective immediately',
        'Dear team, please note that our USD account has moved to a new bank with immediate effect. Kindly use the details below '
        'for today\'s USD payment: Pelagos Commercial Bank Ltd, Limassol, BIC PLGSCY2L, account CY-PLGS-0049-8812-01. '
        'Our treasury line is being moved, so please confirm by reply or call me on +357 22 555 019. Regards, Jonas Albrecht, Treasury operations.')
    store.x('insert into ssichange_steps values (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            ['SSI-0001', 'callback', 'Sam Kettering', T(9, 40), '+44 20 7946 0588', 'Harriet Cole', 'confirmed',
             'Harriet Cole confirmed the new account number and the effective time', 'scheduled'])
    for r in store.q('select * from ssichange_requests'):
        _emit(store, r['req_id'], f"SSI change {r['req_id']} received: {r['cpty_name']} {r['ccy']} by {r['channel'].lower()}", r['received_at'])
    _emit(store, 'SSI-0001', 'SSI change SSI-0001: call-back confirmed by Harriet Cole (Sam Kettering)', T(9, 40))


def _emit(store, rid, title, ts, detail=None):
    live.emit(store, 'ssi_change', title, sim_ts=ts, source='ssichange', ref_type='ssi_request', ref_id=rid, detail=detail or {})


# ---------------------------------------------------------------- derived
def contacts(store, cpty):
    return store.q('select * from ssichange_contacts where cpty_id = ? order by contact', [cpty])


def payments(store, cpty, ccy, now):
    """Payments to and from the counterparty in that currency from the live day on, with their state at the clock."""
    rows = store.q("""select p.uetr, p.trade_id, p.value_date, p.ccy, p.amount, p.direction, p.kind, p.rail, p.msg_id, m.sent_at, p.status
                      from payments p join trades t using(trade_id) left join messages m on m.msg_id = p.msg_id
                      where t.cpty_id = ? and p.ccy = ? and p.value_date >= ? order by coalesce(m.sent_at, cast(p.value_date as timestamp)), p.uetr""",
                   [cpty, ccy, D])
    for r in rows:
        if r['sent_at'] is not None and r['sent_at'] <= now:
            r['state'] = 'sent' if r['direction'] == 'Pay' else 'received'
        else:
            r['state'] = 'pending'
    return rows


def flows(store, cpty, ccy):
    return store.q("""select f.flow_id, f.trade_id, f.pay_date, f.kind, f.amount, f.state_at_obs from flows f join trades t using(trade_id)
                      where t.cpty_id = ? and f.ccy = ? and f.pay_date > ? and f.state_at_obs in ('known', 'projected')
                      order by f.pay_date, f.flow_id""", [cpty, ccy, D])


def _steps(store, now):
    by = {}
    for s in store.q(f"select * from ssichange_steps where {live.vis_ts('ts')} order by ts, step_id", [now]):
        by.setdefault(s['req_id'], []).append(s)
    return by


def requests(store, now, ids=None):
    reqs = store.q(f"select * from ssichange_requests where {live.vis_ts('received_at')} order by received_at", [now])
    if ids:
        reqs = [r for r in reqs if r['req_id'] in ids]
    by = _steps(store, now)
    ssi = {(r['party_id'], r['ccy']): r for r in store.q('select * from ref_ssi')}
    for r in reqs:
        ss = by.get(r['req_id'], [])
        r['steps'] = ss
        cb = [s for s in ss if s['action'] == 'callback']
        dec = next((s for s in ss if s['action'] in ('approve', 'reject')), None)
        eff = next((s for s in ss if s['action'] == 'effective'), None)
        r['callback'] = cb[-1] if cb else None
        r['decision'] = dec
        cur = ssi.get((r['cpty_id'], r['ccy'])) or {}
        r['applied'] = all((cur.get(f) or None) == (r['new_' + f] or None) for f in FIELDS)
        if dec and dec['action'] == 'reject':
            st = 'rejected'
        elif dec:
            r['effective_from'] = max(r['effective_at'] or dec['ts'], dec['ts'])
            st = 'effective' if (eff or (r['applied'] and now >= r['effective_from'])) else 'approved'
        elif not cb or cb[-1]['outcome'] == 'no answer':
            st = 'awaiting call-back'
        elif cb[-1]['outcome'] == 'confirmed':
            st = 'awaiting approval'
        else:
            st = 'call-back failed'
        r['status'] = st
        r['sla_due'] = r['received_at'] + timedelta(minutes=SLA_MIN)
    return reqs


def flags(store, r, now, pays=None):
    """Red flags of a request, derived from the request, the contacts on file and the payments."""
    out = []
    cts = contacts(store, r['cpty_id'])
    domains = {(c['email'] or '').split('@')[-1] for c in cts}
    phones = {c['phone'] for c in cts}
    cc, nc = country(r['cur_agent_bic']), r['new_country'] or country(r['new_agent_bic'])
    if cc and nc and cc != nc:
        out.append(f"New beneficiary bank in another country ({nc}, was {cc})")
    if (r['new_agent_bic'] or '') != (r['cur_agent_bic'] or ''):
        used = store.q('select count(*) n from ssichange_baseline where agent_bic = ?', [r['new_agent_bic']])[0]['n']
        if not used:
            out.append('Beneficiary bank not used in any instruction on file')
    if (r['channel'] or '').lower().startswith('email'):
        out.append('Received by email only, not through an authenticated channel')
    if r['sender_email'] and r['sender_email'].split('@')[-1] not in domains:
        out.append(f"Sender domain {r['sender_email'].split('@')[-1]} differs from the contacts on file ({', '.join(sorted(domains))})")
    if r['sender_phone'] and r['sender_phone'] not in phones:
        out.append(f"Phone number in the request ({r['sender_phone']}) is not on file")
    if r['effective_at'] and r['effective_at'] - r['received_at'] < timedelta(hours=24):
        out.append('Effective less than 24 hours after receipt')
    pays = pays if pays is not None else payments(store, r['cpty_id'], r['ccy'], now)
    nxt = [p for p in pays if p['direction'] == 'Pay' and p['state'] == 'pending']
    if nxt and nxt[0]['sent_at'] and nxt[0]['sent_at'] - r['received_at'] < timedelta(hours=4):
        out.append(f"Large payment due shortly after the request: {r['ccy']} {abs(nxt[0]['amount']):,.2f} at {nxt[0]['sent_at'].strftime('%H:%M')}")
    return out


def drift(store, now=None):
    """ref_ssi fields that differ from the base and are not explained by an approved request of this workflow."""
    ok = {}
    for r in store.q("select r.*, s.ts from ssichange_requests r join ssichange_steps s using(req_id) where s.action = 'approve'"):
        for f in FIELDS:
            ok.setdefault((r['cpty_id'], r['ccy'], f), []).append(r['new_' + f])
    base = {(r['party_id'], r['ccy']): r for r in store.q('select * from ssichange_baseline')}
    out = []
    for r in store.q('select * from ref_ssi'):
        b = base.get((r['party_id'], r['ccy']))
        if not b:
            continue
        for f in FIELDS:
            if (r[f] or None) != (b[f] or None) and (r[f] or None) not in [(v or None) for v in ok.get((r['party_id'], r['ccy'], f), [])]:
                out.append(dict(party_id=r['party_id'], party_name=r['party_name'], ccy=r['ccy'], field=f, base_value=b[f], current_value=r[f]))
    return out


# ---------------------------------------------------------------- live
def on_tick(store, now):
    _ready(store)
    for r in requests(store, now):
        if r['status'] == 'approved' and now >= r['effective_from'] and not r['applied']:
            _apply(store, r, now)


def _apply(store, r, now):
    dec = r['decision']
    cur = store.q('select * from ref_ssi where party_id = ? and ccy = ?', [r['cpty_id'], r['ccy']])
    if not cur:
        return
    cur = cur[0]
    for f in FIELDS:
        new = r['new_' + f]
        if (cur[f] or None) != (new or None):
            store.amend('ref_ssi', f"{r['cpty_id']}|{r['ccy']}", f, new, 'Reference data', author=dec['actor'],
                        reason=f"SSI change {r['req_id']} approved by {dec['actor']}, call-back by {r['callback']['actor']} to {r['callback']['contact']} "
                               f"on {r['callback']['phone_used']}")
    ts = max(now, r['effective_from'])
    sid = store.q('select coalesce(max(step_id), 0) + 1 n from ssichange_steps')[0]['n']
    store.x('insert into ssichange_steps values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [sid, r['req_id'], 'effective', 'system', ts, None, None, None, 'ref_ssi updated through the reference data amendment log', 'system'])
    _emit(store, r['req_id'], f"SSI change {r['req_id']} effective: {r['cpty_name']} {r['ccy']} now settles to {r['new_agent_bic']} {r['new_account'] or ''}", ts)


def badge(store, now):
    _ready(store)
    rq = requests(store, now)
    n = sum(1 for r in rq if r['status'] in ('awaiting call-back', 'awaiting approval', 'call-back failed'))
    bad = any(e['severity'] == 'high' for e in exceptions(store, now))
    return n, 'bad' if bad else ('warn' if n else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    for r in requests(store, now):
        if r['status'] not in ('awaiting call-back', 'awaiting approval', 'call-back failed'):
            continue
        pays = payments(store, r['cpty_id'], r['ccy'], now)
        pend = [p for p in pays if p['direction'] == 'Pay' and p['state'] == 'pending']
        fl = flags(store, r, now, pays)
        if pend:
            p = pend[0]
            out.append(dict(source='ssichange', kind='SSI change near a payment', ref_type='ssi_request', ref_id=r['req_id'], trade_id=p['trade_id'],
                            severity='high', opened_at=r['received_at'], due_at=p['sent_at'], owner='Payments operations',
                            title=f"{r['cpty_name']} {r['ccy']} SSI change {r['status']} with a payment pending"
                                  + (f" at {p['sent_at'].strftime('%H:%M')}" if p['sent_at'] else ''),
                            detail=f"Pay {r['ccy']} {abs(p['amount']):,.2f} on {p['value_date']} ({p['trade_id']}). Keep paying to the instruction on file until the change is "
                                   f"called back and approved. Red flags: {len(fl)}" + (': ' + '; '.join(fl) if fl else ''),
                            amount_usd=None, ccy=r['ccy']))
        elif now > r['sla_due'] and r['status'] != 'call-back failed':
            out.append(dict(source='ssichange', kind='approval past SLA', ref_type='ssi_request', ref_id=r['req_id'], trade_id=None, severity='medium',
                            opened_at=r['received_at'], due_at=r['sla_due'], owner='Static data',
                            title=f"{r['cpty_name']} {r['ccy']} SSI change {r['status']} for more than {SLA_MIN} minutes",
                            detail=f"Received by {r['channel'].lower()} from {r['sender_name']}. Red flags: {len(fl)}", amount_usd=None, ccy=r['ccy']))
        if r['status'] == 'call-back failed':
            out.append(dict(source='ssichange', kind='suspected fraud', ref_type='ssi_request', ref_id=r['req_id'], trade_id=None, severity='high',
                            opened_at=r['callback']['ts'], due_at=None, owner='Financial crime',
                            title=f"{r['cpty_name']}: the contact on file did not confirm the SSI change",
                            detail=f"{r['callback']['contact']} on {r['callback']['phone_used']}: {r['callback']['note']}. Reject the request and report it.",
                            amount_usd=None, ccy=r['ccy']))
    for d in drift(store, now):
        log = store.q("select author, reason from changes where table_name = 'ref_ssi' and key_value = ? and field = ? order by change_id desc limit 1",
                      [f"{d['party_id']}|{d['ccy']}", d['field']])
        who = f" Changed by {log[0]['author']}" + (f" ({log[0]['reason']})" if log[0]['reason'] else '') + '.' if log else ''
        out.append(dict(source='ssichange', kind='SSI changed outside the workflow', ref_type='ssi', ref_id=f"{d['party_id']}|{d['ccy']}", trade_id=None,
                        severity='high', opened_at=live.DAY_START, due_at=None, owner='Static data',
                        title=f"{d['party_name']} {d['ccy']}: settlement instruction changed without an approved request",
                        detail=f"{d['field']} was {d['base_value'] or '(empty)'}, now {d['current_value'] or '(empty)'}; no call-back or four-eyes approval on record.{who}",
                        amount_usd=None, ccy=d['ccy']))
    return out


# ---------------------------------------------------------------- routes
def _brief(store, r, now):
    pays = payments(store, r['cpty_id'], r['ccy'], now)
    pend = [p for p in pays if p['direction'] == 'Pay' and p['state'] == 'pending']
    fl = flags(store, r, now, pays)
    return dict(req_id=r['req_id'], cpty_id=r['cpty_id'], cpty_name=r['cpty_name'], ccy=r['ccy'], channel=r['channel'], received_at=r['received_at'],
                sender_name=r['sender_name'], logged_by=r['logged_by'], new_agent_bic=r['new_agent_bic'], new_agent_name=r['new_agent_name'],
                new_country=r['new_country'], effective_at=r['effective_at'], status=r['status'], flags=len(fl),
                callback_by=r['callback']['actor'] if r['callback'] else None, callback_at=r['callback']['ts'] if r['callback'] else None,
                decided_by=r['decision']['actor'] if r['decision'] else None, decided_at=r['decision']['ts'] if r['decision'] else None,
                next_payment_at=pend[0]['sent_at'] if pend else None, next_payment_amount=pend[0]['amount'] if pend else None,
                overdue=r['status'] in ('awaiting call-back', 'awaiting approval') and now > r['sla_due'])


def r_requests(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rows = [_brief(s, r, now) for r in requests(s, now)]
    if a.get('status') == 'open':
        rows = [r for r in rows if r['status'] not in ('effective', 'rejected')]
    elif a.get('status'):
        rows = [r for r in rows if r['status'] == a['status']]
    rows.sort(key=lambda r: r['received_at'], reverse=True)
    return rows


def r_request(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rq = requests(s, now, [a['id']])
    if not rq:
        raise KeyError(a['id'])
    r = rq[0]
    cur = (s.q('select * from ref_ssi where party_id = ? and ccy = ?', [r['cpty_id'], r['ccy']]) or [{}])[0]
    side = []
    for f, label in (('agent_bic', 'Beneficiary bank BIC'), ('agent_name', 'Beneficiary bank'), ('account', 'Account'), ('aba', 'ABA routing'),
                     ('rail', 'Payment system')):
        side.append(dict(field=f, label=label, at_receipt=r['cur_' + f], on_file=cur.get(f), requested=r['new_' + f],
                         changed=(r['cur_' + f] or None) != (r['new_' + f] or None)))
    side.append(dict(field='country', label='Bank country', at_receipt=country(r['cur_agent_bic']), on_file=country(cur.get('agent_bic')),
                     requested=r['new_country'], changed=country(r['cur_agent_bic']) != r['new_country']))
    pays = payments(s, r['cpty_id'], r['ccy'], now)
    fl = flows(s, r['cpty_id'], r['ccy'])
    out = _brief(s, r, now)
    out.update(message_text=r['message_text'], reason=r['reason'], sender_email=r['sender_email'], sender_phone=r['sender_phone'],
               side_by_side=side, contacts=contacts(s, r['cpty_id']), red_flags=flags(s, r, now, pays), payments=pays,
               flows=fl[:40], flows_count=len(fl), flows_pay=sum(f['amount'] for f in fl if (f['amount'] or 0) < 0),
               flows_receive=sum(f['amount'] for f in fl if (f['amount'] or 0) > 0), steps=r['steps'],
               effective_from=r.get('effective_from'),
               changes=s.q("select change_id, ts, author, field, old_value, new_value, reason from changes where table_name = 'ref_ssi' and key_value = ? order by change_id",
                           [f"{r['cpty_id']}|{r['ccy']}"]))
    return out


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rq = requests(s, now)
    ex = exceptions(s, now)
    return dict(open=sum(1 for r in rq if r['status'] not in ('effective', 'rejected')),
                awaiting_callback=sum(1 for r in rq if r['status'] == 'awaiting call-back'),
                awaiting_approval=sum(1 for r in rq if r['status'] == 'awaiting approval'),
                effective_today=sum(1 for r in rq if r['status'] == 'effective'), rejected=sum(1 for r in rq if r['status'] == 'rejected'),
                near_payment=sum(1 for e in ex if e['kind'] == 'SSI change near a payment'), drift=len(drift(s, now)))


def r_drift(app, a):
    _ready(app.store)
    return drift(app.store)


def r_callback(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rq = requests(s, now, [b.get('req_id')])
        if not rq:
            raise ValueError('request not found')
        r = rq[0]
        actor = (b.get('actor') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        if r['status'] not in ('awaiting call-back', 'awaiting approval'):
            raise ValueError(f"the request is {r['status']}")
        phone = (b.get('phone_used') or '').strip()
        cts = {c['phone']: c for c in contacts(s, r['cpty_id'])}
        if phone not in cts:
            if phone and phone == r['sender_phone']:
                raise ValueError('the call-back must use a number from the contact on file, not the number given in the request')
            raise ValueError('the call-back must use a number from the contact on file')
        outcome = b.get('outcome')
        if outcome not in ('confirmed', 'not confirmed', 'no answer'):
            raise ValueError('outcome is confirmed, not confirmed or no answer')
        note = (b.get('note') or '').strip() or {'confirmed': 'Contact confirmed the change', 'not confirmed': 'Contact did not request any change',
                                                  'no answer': 'No answer; try again'}[outcome]
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from ssichange_steps')[0]['n']
        s.x('insert into ssichange_steps values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [sid, r['req_id'], 'callback', actor, now, phone, cts[phone]['contact'], outcome, note, 'user'])
        _emit(s, r['req_id'], f"SSI change {r['req_id']}: call-back {outcome} by {cts[phone]['contact']} ({actor})", now, {'phone_used': phone})
    return {'ok': True}


def r_decide(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rq = requests(s, now, [b.get('req_id')])
        if not rq:
            raise ValueError('request not found')
        r = rq[0]
        actor, action = (b.get('actor') or '').strip(), b.get('action')
        if not actor:
            raise ValueError('choose who is acting')
        if action not in ('approve', 'reject'):
            raise ValueError('action is approve or reject')
        if r['status'] in ('approved', 'effective', 'rejected'):
            raise ValueError(f"the request is {r['status']}")
        if action == 'approve':
            if r['status'] != 'awaiting approval':
                raise ValueError('a confirmed call-back to a contact on file is needed before approval')
            if actor == r['logged_by']:
                raise ValueError(f"four-eyes rule: {actor} logged the request and cannot approve it")
            if actor == r['callback']['actor']:
                raise ValueError(f"four-eyes rule: {actor} made the call-back and cannot also approve")
        note = (b.get('note') or '').strip()
        if action == 'reject' and not note:
            raise ValueError('give the reason for the rejection')
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from ssichange_steps')[0]['n']
        s.x('insert into ssichange_steps values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [sid, r['req_id'], action, actor, now, None, None, None, note, 'user'])
        _emit(s, r['req_id'], f"SSI change {r['req_id']} {action}d by {actor}: {r['cpty_name']} {r['ccy']}" if action == 'approve'
              else f"SSI change {r['req_id']} rejected by {actor}: {r['cpty_name']} {r['ccy']}", now)
        on_tick(s, now)
    return {'ok': True}


def r_new(app, b):
    """Log a change request received now (maker)."""
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        actor = (b.get('actor') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        cur = s.q('select * from ref_ssi where party_id = ? and ccy = ?', [b.get('cpty_id'), b.get('ccy')])
        if not cur:
            raise ValueError('no instruction on file for that party and currency')
        cur = cur[0]
        for f in ('new_agent_bic', 'new_agent_name', 'new_rail'):
            if not (b.get(f) or '').strip():
                raise ValueError(f'{f} is required')
        if len(b['new_agent_bic'].strip()) not in (8, 11):
            raise ValueError('the BIC has 8 or 11 characters')
        n = s.q("select coalesce(max(cast(substr(req_id, 5) as integer)), 0) + 1 n from ssichange_requests")[0]['n']
        rid = f'SSI-{n:04d}'
        eff = _ts(b.get('effective_at')) or now
        bic = b['new_agent_bic'].strip().upper()
        s.x('insert into ssichange_requests values (' + ', '.join(['?'] * 25) + ')',
            [rid, cur['party_id'], cur['party_name'], cur['ccy'], b.get('channel') or 'Email', now, b.get('sender_name') or '', b.get('sender_email') or '',
             b.get('sender_phone') or '', actor, cur['agent_bic'], cur['agent_name'], cur['account'], cur['aba'], cur['rail'],
             bic, b['new_agent_name'].strip(), (b.get('new_account') or '').strip() or None, (b.get('new_aba') or '').strip() or None, b['new_rail'].strip(),
             country(bic), eff, b.get('reason') or '', b.get('message_text') or '', 'user'])
        _emit(s, rid, f"SSI change {rid} received: {cur['party_name']} {cur['ccy']} logged by {actor}", now)
    return {'ok': True, 'req_id': rid}


def r_parties(app, a):
    return app.store.q("select distinct party_id, party_name from ref_ssi where party_id <> 'HARGROVE' order by party_id")


ROUTES = {
    'GET /api/ssichange/requests': r_requests,
    'GET /api/ssichange/request': r_request,
    'GET /api/ssichange/summary': r_summary,
    'GET /api/ssichange/drift': r_drift,
    'GET /api/ssichange/parties': r_parties,
    'POST /api/ssichange/callback': r_callback,
    'POST /api/ssichange/decide': r_decide,
    'POST /api/ssichange/new': r_new,
}
