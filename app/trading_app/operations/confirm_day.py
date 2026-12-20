"""Confirmation matching, the work of the day: scripted issues, front office validation, amendments, reissues, confirmations
received as documents and incoming confirmations with no trade.

Rule of the desk: financial terms (rate, amounts, dates, day count, the existence of a trade) go back to the front office
for validation; a person there decides, and only then is the booking amended. Non-financial terms (settlement agents) can be
amended by operations when the new value is the instruction on file.

Scripted issues of the day (off with HG_DAY_ISSUES=0). GET /api/confirm/issues?answer_key=1 gives the cause, the expected
outcome and the open or closed state of each.
  CF-1 FXFW2612151001   16:12  the counterparty affirms another rate: our booking has two digits swapped
  CF-2 FXSW2612151004   09:06  the counterparty signs the far leg for 18 Jan 2027, a US holiday; our 19 Jan is right
  CF-3 FXFW2612151002   14:23  our confirmation carries an old settlement agent of the counterparty
  CF-4 XCCY2612151001   15:53  the EUR amount differs by one cent (rounding)
  CF-5 FXSW2612151001   18:00  no reply from a corporate by the deadline; the signed confirmation comes as a document
  CF-6 IRS2612151004    17:00  the signed long-form confirmation comes as a document, with another fixed leg day count
  CF-7 AL-01            12:20  a counterparty confirms a trade we do not have
  CF-8 XCCY2612021001   18:05  the deal is amended after its confirmation was matched

Documents: a file placed in <project>/inbox/confirmations/ is received as a confirmation document (CD-01, CD-02 ...) at the
time of the clock and moves to inbox/_received/confirmations/. It has to be read, matched to its trade and recorded as the
counterparty's reply with the values read from it (POST /api/confirm/doc/match): the comparison then runs on those values.

Routes
  GET  /api/confirm/issues[?answer_key=1]
  GET  /api/confirm/fo/list                 front office validation requests
  POST /api/confirm/fo/request              {pair_id | alleged_id, field, proposal: amend|keep|not_ours|book, value, reason, actor}
  POST /api/confirm/fo/decide               {req_id, decision: approve|reject, note, actor}   (not the requester)
  POST /api/confirm/agent                   {pair_id, field: account_agent|cpty_agent, value, reason, actor}   non-financial amendment
  POST /api/confirm/reissue                 {pair_id, reason, actor}   after a deal amendment
  GET  /api/confirm/alleged                 incoming confirmations with no trade
  POST /api/confirm/alleged/close           {alleged_id, outcome: returned|booked, note, actor}   needs a front office decision
  GET  /api/confirm/docs    GET /api/confirm/doc?id=    GET /api/confirm/file?id=
  POST /api/confirm/doc/match               {doc_id, pair_id, values: {...}, terms: {...}, note, actor}

Tables: confirm_script, confirm_fo, confirm_alleged, confirm_docs, confirm_doc_links, confirm_msgs."""
import os, re, json, time as _time, base64, mimetypes
from datetime import date, datetime, timedelta
from .. import live

D = live.LIVE_DAY
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
FOLDER = 'confirmations'
TEXT_EXT = {'.txt', '.eml', '.md', '.csv', '.json'}
MAX_UPLOAD = 10 * 1024 * 1024
SCENARIO = 'CONFIRM'
AMENDABLE = {'rate': 'rate', 'notional': 'notional'}          # financial fields the front office decision applies to the booking
AGENT_FIELDS = ('account_agent', 'cpty_agent')
VALUE_FIELDS = ('amount', 'ccy', 'amount2', 'ccy2', 'rate', 'trade_date', 'value_date', 'maturity', 'account_agent', 'cpty_agent')
TERMS = {'fixed_day_count': ('Fixed leg day count', 'fixed', 'day_count'), 'float_day_count': ('Floating leg day count', 'float', 'day_count'),
         'fixed_frequency_months': ('Fixed leg payment frequency, months', 'fixed', 'frequency_months'),
         'float_frequency_months': ('Floating leg payment frequency, months', 'float', 'frequency_months'),
         'float_index': ('Floating rate index', 'float', 'index')}
# what the counterparty holds as the terms of the trade, by our original reference (the answer when a confirmation is reissued)
TRUTH = {'FXFW2612151001': {'rate': 1.37035, 'amount': 20555250.0}}


def T(h, m=0):
    return datetime(D.year, D.month, D.day, h, m)


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


# ---------------------------------------------------------------- tables and the script of the day
def init(store, reset=False):
    if reset:
        for t in ('confirm_script', 'confirm_fo', 'confirm_alleged', 'confirm_docs', 'confirm_doc_links', 'confirm_msgs'):
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists confirm_script (step varchar, done_at timestamp)')
    store.x("""create table if not exists confirm_fo (req_id varchar, pair_id varchar, trade_id varchar, alleged_id varchar, kind varchar, field varchar,
               ours varchar, theirs varchar, proposal varchar, value varchar, reason varchar, requested_by varchar, requested_at timestamp,
               status varchar, decided_by varchar, decided_at timestamp, decision_note varchar, change_id integer)""")
    store.x("""create table if not exists confirm_alleged (alleged_id varchar, received_at timestamp, cpty_id varchar, cpty_name varchar, msg_type varchar,
               reference varchar, addressed_to varchar, body varchar, status varchar, closed_by varchar, closed_at timestamp, note varchar)""")
    store.x("""create table if not exists confirm_docs (doc_id varchar, title varchar, sender varchar, channel varchar, received_at timestamp, body varchar,
               file_name varchar, mime varchar, path varchar, size_bytes bigint)""")
    store.x('create table if not exists confirm_doc_links (doc_id varchar, pair_id varchar, msg_id varchar, linked_by varchar, linked_at timestamp, note varchar)')
    store.x('create table if not exists confirm_msgs (msg_id varchar, created_at timestamp, kind varchar, supersedes varchar)')
    seed(store)


def _reply(store, trade_id, related_ref):
    r = store.q("select msg_id from messages where trade_id = ? and direction = 'in' and related_ref = ? and event = 'confirmation' order by sent_at desc", [trade_id, related_ref])
    return r[0]['msg_id'] if r else None


def _drop_msg(store, msg_id):
    store.x("delete from events where ref_type = 'message' and ref_id = ?", [msg_id])
    store.x('delete from messages where msg_id = ?', [msg_id])


ALLEGED_TEXT = """AFFIRMATION                                         FX affirmation platform
Reference          KMBR-AFF-771204
Sent               December 15, 2026 12:20

From               Halcyon Quantitative LP
To                 HARGROVE SECURITIES EUROPE SA, Frankfurt        (platform id HRGVDEFFSEC)
Delivered to       HARGROVE BANK, N.A., New York                   (platform id HRGVUS33)

Trade date         December 15, 2026
Product            FX Spot
Halcyon sells      EUR 8,000,000.00
Halcyon buys       USD 8,833,600.00
Rate               1.10420
Value date         December 17, 2026
Halcyon receives USD at   KMBRUS33
Counterparty receives EUR at   HRGVDEFFSEC

Our reference      HQ-FX-20261215-0931
Your reference     not provided
"""


def seed(store):
    """Plant the issues of the day once the live trades exist. Safe to call again: it runs once per working copy."""
    if not issues_on() or store.q("select 1 from confirm_script where step = 'seeded'"):
        return
    if not store.q("select 1 from messages where trade_id = 'FXFW2612151001' and direction = 'in' and event = 'confirmation'"):
        return                                            # the live feed has not written its trades yet
    # CF-1: the counterparty affirms the agreed rate, 1.37035; the booking says 1.37305
    m = _reply(store, 'FXFW2612151001', 'FXFW2612151001')
    if m:
        store.x('update messages set rate = 1.37035, amount = 20555250.0 where msg_id = ?', [m])
    # CF-2: the far leg signed for a US holiday
    m = _reply(store, 'FXSW2612151004', 'FXSW2612151004F')
    if m:
        store.x("update messages set value_date = DATE '2027-01-18' where msg_id = ?", [m])
    # CF-3: our confirmation went out with the counterparty's previous USD agent
    store.x("update messages set cpty_agent = 'BSCMUS33' where trade_id = 'FXFW2612151002' and direction = 'out' and msg_type = 'MT300'")
    # CF-4: one cent on the EUR amount
    m = _reply(store, 'XCCY2612151001', 'XCCY2612151001-LFC')
    if m:
        store.x('update messages set amount2 = 40760869.56 where msg_id = ?', [m])
    # CF-5 and CF-6: the signed confirmations do not come through the platform; they arrive as documents
    for tid in ('FXSW2612151001', 'IRS2612151004'):
        for r in store.q("select msg_id from messages where trade_id = ? and direction = 'in' and msg_type = 'Signed confirmation'", [tid]):
            _drop_msg(store, r['msg_id'])
    # CF-7: a confirmation for a trade we do not have
    store.x("insert into confirm_alleged values ('AL-01', ?, 'C027', 'Halcyon Quantitative LP', 'Affirmation', 'KMBR-AFF-771204', ?, ?, 'open', null, null, null)",
            [T(12, 20), 'Hargrove Securities Europe SA', ALLEGED_TEXT])
    live.emit(store, 'confirmation', 'Affirmation KMBR-AFF-771204 from Halcyon Quantitative LP received: no trade found for it', sim_ts=T(12, 20),
              source='confirm', ref_type='alleged', ref_id='AL-01', detail={'cpty': 'Halcyon Quantitative LP'})
    store.x("insert into confirm_script values ('seeded', ?)", [datetime.now()])


# ---------------------------------------------------------------- messages written during the day
def _row(store, msg_id):
    r = store.q('select * from messages where msg_id = ?', [msg_id])
    if not r:
        raise KeyError(msg_id)
    return r[0]


def _new_id(store):
    n = store.q("select coalesce(max(try_cast(substr(msg_id, 2) as integer)), 0) + 1 n from messages")[0]['n']
    return f'M{n:06d}'


def _insert(store, row, kind, created_at, supersedes=None, title=None):
    cols = list(row.keys())
    store.x(f"insert into messages ({', '.join(cols)}) values ({', '.join('?' for _ in cols)})", [row[c] for c in cols])
    store.x('insert into confirm_msgs values (?, ?, ?, ?)', [row['msg_id'], created_at, kind, supersedes])
    live.emit(store, 'message', title or f"{row['msg_type']}: {row['step']}", sim_ts=row['sent_at'], source='confirm', ref_type='message', ref_id=row['msg_id'],
              trade_id=row['trade_id'], detail={'event': 'confirmation'})


def root_ref(ref):
    return re.sub(r'-A\d+$', '', ref or '')


def _schedule_reply(store, ours, prev_reply, now, minutes=12, over=None):
    """The counterparty's answer to a confirmation we just sent: its own terms where the script knows them, ours otherwise."""
    from . import confirm as C
    if prev_reply:
        r = dict(_row(store, prev_reply['msg_id']))
    else:
        r = dict(ours)
        r.update(direction='in', sender=ours['receiver'], receiver=ours['sender'], msg_type=C.REPLY_TYPES.get(ours['msg_type'], ('Affirmation',))[-1],
                 standard='Document', fields_json=None)
    for f in VALUE_FIELDS:
        r[f] = ours[f]
    r.update(TRUTH.get(root_ref(ours['reference']), {}))
    r.update(over or {})
    n = store.q("select count(*) n from messages where trade_id = ? and direction = 'in' and event = ?", [ours['trade_id'], ours['event']])[0]['n'] + 1
    r.update(msg_id=_new_id(store), related_ref=ours['reference'], reference=f"{root_ref(ours['reference'])}-REPLY{n}", sent_at=now + timedelta(minutes=minutes),
             step='Counterparty reply to the amended confirmation', status='Affirmed')
    _insert(store, r, 'reply', now)
    return r['msg_id']


def reissue(store, pair, now, actor, reason, over=None):
    """Supersede our confirmation with an amended one and let the counterparty answer it."""
    old = dict(_row(store, pair['pair_id']))
    new = dict(old)
    for ch in pair.get('stale') or []:
        o, v = float(ch['old_value']), float(ch['new_value'])
        if ch['field'] == 'notional' and o:
            for f in ('amount', 'amount2'):
                if new[f] is not None:
                    new[f] = round(new[f] * v / o, 2)
        elif ch['field'] == 'rate':
            a, b = new['amount'], new['amount2']
            if a and b and abs(b * o - a) <= max(1.0, abs(a) * 1e-6):
                new['amount'] = round(b * v, 2)
            elif a and b and abs(a * o - b) <= max(1.0, abs(b) * 1e-6):
                new['amount2'] = round(a * v, 2)
            new['rate'] = v
    new.update(over or {})
    n = store.q("select count(*) n from confirm_msgs where kind = 'reissue' and supersedes in (select msg_id from messages where trade_id = ?)", [old['trade_id']])[0]['n'] + 1
    new.update(msg_id=_new_id(store), reference=f"{root_ref(old['reference'])}-A{n}", sent_at=now, status='Sent', step='Amended confirmation sent')
    store.x("update messages set status = 'Superseded' where msg_id = ?", [old['msg_id']])
    _insert(store, new, 'reissue', now, supersedes=old['msg_id'], title=f"{new['msg_type']}: amended confirmation {new['reference']} sent by {actor}" + (f" ({reason})" if reason else ''))
    _schedule_reply(store, new, pair.get('_r'), now)
    return new


def stale_changes(store, now):
    """Deal amendments (rate, notional) made after a confirmation was sent: {trade_id: [changes]}."""
    out = {}
    for c in store.q("""select change_id, key_value trade_id, field, old_value, new_value, ts, author from changes
                        where table_name = 'trades' and status = 'active' and field in ('rate', 'notional') and ts <= ? order by change_id""", [now]):
        out.setdefault(c['trade_id'], []).append(c)
    return out


def after_action(store, pair, action, now):
    """Hook of the chaser, dispute and accept actions: on CF-2 the counterparty corrects its confirmation after the dispute."""
    if action == 'dispute' and issues_on() and pair['our_ref'] == 'FXSW2612151004F' and pair['diff'] == ['value_date']:
        o, r = dict(pair['_o']), dict(_row(store, pair['_r']['msg_id']))
        r.update(msg_id=_new_id(store), value_date=o['value_date'], reference=r['reference'] + '-CORRECTED', sent_at=now + timedelta(minutes=25),
                 step='Corrected signed confirmation returned', status='Matched')
        _insert(store, r, 'reply', now)


# ---------------------------------------------------------------- terms read from a document, compared with our legs
def _norm_term(v):
    if v is None or v == '':
        return None
    s = str(v).upper().replace('ACTUAL', 'ACT').replace(' ', '')
    try:
        return str(float(s))
    except ValueError:
        return s


def term_rows(ours, theirs):
    try:
        terms = (json.loads(theirs.get('fields_json') or '{}') or {}).get('doc_terms') or {}
        legs = {l.get('leg_name'): l for l in (json.loads(ours.get('fields_json') or '{}') or {}).get('legs') or []}
    except Exception:
        return []
    rows = []
    for k, v in terms.items():
        if k not in TERMS or v in (None, ''):
            continue
        label, leg, key = TERMS[k]
        a = (legs.get(leg) or {}).get(key)
        rows.append(dict(field='term:' + k, label=label, ours=a, theirs=v, their_field=k, same=_norm_term(a) == _norm_term(v)))
    return rows


# ---------------------------------------------------------------- front office validation
def fo_list(store, now, pair_id=None, alleged_id=None):
    w, p = '', [now]
    if pair_id:
        w, p = ' and pair_id = ?', [now, pair_id]
    if alleged_id:
        w, p = ' and alleged_id = ?', [now, alleged_id]
    return store.q(f'select * from confirm_fo where requested_at <= ?{w} order by req_id', p)


def _actor(b):
    a = (b.get('actor') or b.get('author') or '').strip()
    if not a:
        raise ValueError('say who is acting')
    return a


def r_fo_request(app, b):
    from . import confirm as C
    s = app.store
    now, actor = live.now(s), _actor(b)
    reason = (b.get('reason') or '').strip()
    if not reason:
        raise ValueError('give the reason for the request')
    proposal = b.get('proposal') or ''
    rid = f"FO-{s.q('select count(*) n from confirm_fo')[0]['n'] + 1:03d}"
    if b.get('alleged_id'):
        a = s.q('select * from confirm_alleged where alleged_id = ? and received_at <= ?', [b['alleged_id'], now])
        if not a:
            raise KeyError(b['alleged_id'])
        if proposal not in ('not_ours', 'book'):
            raise ValueError('proposal is not_ours or book')
        s.x('insert into confirm_fo values (?, null, null, ?, ?, ?, null, null, ?, null, ?, ?, ?, ?, null, null, null, null)',
            [rid, b['alleged_id'], 'alleged', 'trade', proposal, reason, actor, now, 'pending'])
        what = f"{a[0]['msg_type']} {a[0]['reference']} from {a[0]['cpty_name']}"
    else:
        p = C._find(s, b.get('pair_id') or '', now)
        field = (b.get('field') or '').strip()
        if not field:
            raise ValueError('name the field')
        if field in AGENT_FIELDS:
            raise ValueError('a settlement agent is not a financial term: amend it with /api/confirm/agent')
        if proposal not in ('amend', 'keep'):
            raise ValueError('proposal is amend (the booking takes the value given) or keep (the booking stays, the counterparty is wrong)')
        row = next((r for r in p['_rows'] if r['field'] == field or r['field'] == 'term:' + field), None)
        value = b.get('value')
        if proposal == 'amend':
            if field not in AMENDABLE:
                raise ValueError('only rate and notional can be amended from here: ask the front office to validate with proposal keep, or to rebook')
            if value in (None, ''):
                raise ValueError('give the value the booking should take')
            float(value)
        s.x('insert into confirm_fo values (?, ?, ?, null, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, null, null, null, null)',
            [rid, p['pair_id'], p['trade_id'], 'amend' if proposal == 'amend' else 'validate', field, str(row['ours']) if row else None,
             str(row['theirs']) if row else None, proposal, None if value in (None, '') else str(value), reason, actor, now, 'pending'])
        what = f"{p['trade_id']} {field}"
    live.emit(s, 'confirmation', f"Front office validation {rid} requested by {actor}: {what} ({reason})", sim_ts=now, source='confirm', ref_type='fo_request', ref_id=rid,
              trade_id=None if b.get('alleged_id') else p['trade_id'], detail={'proposal': proposal, 'field': b.get('field'), 'value': b.get('value')})
    live.release(s)
    return dict(ok=True, req_id=rid)


def r_fo_decide(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    r = s.q('select * from confirm_fo where req_id = ? and requested_at <= ?', [b.get('req_id') or '', now])
    if not r:
        raise KeyError(b.get('req_id'))
    r = r[0]
    if r['status'] != 'pending':
        raise ValueError(f"{r['req_id']} is already {r['status']}")
    if actor == r['requested_by']:
        raise ValueError('four eyes: the request is decided by another person, in the front office')
    dec = b.get('decision')
    if dec not in ('approve', 'reject'):
        raise ValueError('decision is approve or reject')
    cid = None
    if dec == 'approve' and r['kind'] == 'amend':
        res = s.amend('trades', r['trade_id'], AMENDABLE[r['field']], float(r['value']), 'Front office booking', author=actor,
                      reason=f"{r['req_id']}: {r['reason']}", scenario=SCENARIO)
        cid = res['change_id']
    s.x('update confirm_fo set status = ?, decided_by = ?, decided_at = ?, decision_note = ?, change_id = ? where req_id = ?',
        ['approved' if dec == 'approve' else 'rejected', actor, now, (b.get('note') or '').strip(), cid, r['req_id']])
    live.emit(s, 'confirmation', f"Front office validation {r['req_id']} {'approved' if dec == 'approve' else 'rejected'} by {actor}"
              + (f": {r['trade_id']} {r['field']} amended to {r['value']}" if cid else ''), sim_ts=now, source='confirm', ref_type='fo_request', ref_id=r['req_id'],
              trade_id=r['trade_id'], detail={'decision': dec, 'note': b.get('note')})
    live.release(s)
    return dict(ok=True, req_id=r['req_id'], status='approved' if dec == 'approve' else 'rejected', change_id=cid)


# ---------------------------------------------------------------- non-financial amendment and reissue
def ssi_on_file(store, pair):
    o = pair['_o']
    ccys = [c for c in (o.get('ccy'), o.get('ccy2')) if c]
    if not ccys or not _has(store, 'ref_ssi'):
        return []
    ph = ', '.join('?' for _ in ccys)
    return store.q(f"select party_id, party_name, ccy, agent_bic, agent_name, account from ref_ssi where party_id in ('HARGROVE', ?) and ccy in ({ph}) order by party_id, ccy",
                   [pair.get('cpty_id')] + ccys)


def r_agent(app, b):
    from . import confirm as C
    s = app.store
    now, actor = live.now(s), _actor(b)
    p = C._find(s, b.get('pair_id') or '', now)
    field, value = b.get('field'), (b.get('value') or '').strip().upper()
    if field not in AGENT_FIELDS:
        raise ValueError('only the settlement agents (account_agent, cpty_agent) can be amended here; financial terms go to the front office')
    party = 'HARGROVE' if field == 'account_agent' else p['cpty_id']
    if value not in {r['agent_bic'] for r in ssi_on_file(s, p) if r['party_id'] == party}:
        raise ValueError(f'{value} is not the settlement instruction on file for {party} in the currencies of this trade')
    if (p['_o'].get(field) or '').upper() == value:
        raise ValueError(f'our confirmation already shows {value}')
    reason = (b.get('reason') or '').strip()
    if not reason:
        raise ValueError('give the reason for the amendment')
    new = reissue(s, p, now, actor, reason, over={field: value})
    live.emit(s, 'confirmation', f"{p['trade_id']}: {field} amended to {value} by {actor}, the instruction on file; confirmation reissued as {new['reference']}",
              sim_ts=now, source='confirm', ref_type='message', ref_id=new['msg_id'], trade_id=p['trade_id'], detail={'field': field, 'value': value, 'reason': reason})
    live.release(s)
    return dict(ok=True, pair_id=new['msg_id'], reference=new['reference'], supersedes=p['pair_id'])


def r_reissue(app, b):
    from . import confirm as C
    s = app.store
    now, actor = live.now(s), _actor(b)
    p = C._find(s, b.get('pair_id') or '', now)
    if not p.get('stale'):
        raise ValueError(f"{p['pair_id']}: the deal has not been amended since this confirmation was sent")
    new = reissue(s, p, now, actor, (b.get('reason') or '').strip())
    live.release(s)
    return dict(ok=True, pair_id=new['msg_id'], reference=new['reference'], supersedes=p['pair_id'])


# ---------------------------------------------------------------- incoming confirmations with no trade
def alleged(store, now):
    return store.q('select * from confirm_alleged where received_at <= ? order by received_at', [now])


def r_alleged(app, a):
    s = app.store
    now = live.now(s)
    rows = alleged(s, now)
    for r in rows:
        r['fo_requests'] = fo_list(s, now, alleged_id=r['alleged_id'])
    return rows


def r_alleged_close(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    a = s.q('select * from confirm_alleged where alleged_id = ? and received_at <= ?', [b.get('alleged_id') or '', now])
    if not a:
        raise KeyError(b.get('alleged_id'))
    if a[0]['status'] != 'open':
        raise ValueError(f"{a[0]['alleged_id']} is already {a[0]['status']}")
    out = b.get('outcome')
    if out not in ('returned', 'booked'):
        raise ValueError('outcome is returned (not our trade, sent back to the counterparty) or booked (the front office books the trade)')
    need = 'not_ours' if out == 'returned' else 'book'
    if not [f for f in fo_list(s, now, alleged_id=a[0]['alleged_id']) if f['status'] == 'approved' and f['proposal'] == need]:
        raise ValueError('the existence of a trade is a financial matter: a front office decision approving this outcome is needed first')
    s.x('update confirm_alleged set status = ?, closed_by = ?, closed_at = ?, note = ? where alleged_id = ?', [out, actor, now, (b.get('note') or '').strip(), a[0]['alleged_id']])
    live.emit(s, 'confirmation', f"{a[0]['msg_type']} {a[0]['reference']} from {a[0]['cpty_name']} {'returned to the counterparty: not our trade' if out == 'returned' else 'passed for booking'} by {actor}",
              sim_ts=now, source='confirm', ref_type='alleged', ref_id=a[0]['alleged_id'], detail={'outcome': out})
    live.release(s)
    return dict(ok=True, alleged_id=a[0]['alleged_id'], status=out)


# ---------------------------------------------------------------- confirmations received as documents
def scan_inbox(store, now):
    d = os.path.join(INBOX, FOLDER)
    if not os.path.isdir(d):
        return []
    made = []
    for fn in sorted(os.listdir(d)):
        src = os.path.join(d, fn)
        if fn.startswith('.') or fn.lower() in ('readme.md', 'readme.txt') or not os.path.isfile(src):
            continue
        st = os.stat(src)
        if _time.time() - st.st_mtime < 2 or st.st_size == 0 or st.st_size > MAX_UPLOAD:
            continue
        doc_id = f"CD-{store.q('select count(*) n from confirm_docs')[0]['n'] + 1:02d}"
        ext = os.path.splitext(fn)[1].lower()
        mime = mimetypes.guess_type(fn)[0] or 'application/octet-stream'
        body, sender, channel = '', 'Counterparty', 'Document upload'
        title = re.sub(r'^\d+[ _-]+', '', os.path.splitext(fn)[0]).replace('_', ' ').replace('-', ' ').strip() or fn
        title = title[0].upper() + title[1:]
        if ext in TEXT_EXT:
            with open(src, 'r', encoding='utf-8', errors='replace') as f:
                body = f.read()
            m = re.search(r'^From:\s*(.+)$', body, re.M)
            if m:
                sender, channel = m.group(1).strip(), 'Email'
                sj = re.search(r'^Subject:\s*(.+)$', body, re.M)
                title = sj.group(1).strip() if sj else title
        dst_dir = os.path.join(INBOX, '_received', FOLDER)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f'{doc_id}_{int(_time.time())}_{fn}')
        os.replace(src, dst)
        store.x('insert into confirm_docs values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [doc_id, title, sender, channel, now, body, fn, mime, dst, st.st_size])
        live.emit(store, 'confirmation', f"Confirmation document received: {title}", sim_ts=now, source='confirm', ref_type='confirm_doc', ref_id=doc_id,
                  detail={'file': fn, 'mime': mime})
        made.append(doc_id)
    return made


def docs(store, now, doc_id=None):
    w, p = ('', [now]) if not doc_id else (' and doc_id = ?', [now, doc_id])
    rows = store.q(f'select doc_id, title, sender, channel, received_at, file_name, mime, size_bytes from confirm_docs where received_at <= ?{w} order by received_at desc, doc_id desc', p)
    links = {}
    for l in store.q('select * from confirm_doc_links where linked_at <= ? order by linked_at', [now]):
        links.setdefault(l['doc_id'], []).append(l)
    for r in rows:
        r['links'] = links.get(r['doc_id'], [])
        r['status'] = 'recorded' if r['links'] else 'to match'
    return rows


def r_docs(app, a):
    s = app.store
    return docs(s, live.now(s))


def r_doc(app, a):
    s = app.store
    r = docs(s, live.now(s), a['id'])
    if not r:
        raise KeyError(a['id'])
    r = r[0]
    r['body'] = s.q('select body from confirm_docs where doc_id = ?', [a['id']])[0]['body']
    return r


def r_file(app, a):
    s = app.store
    r = s.q('select file_name, mime, path, size_bytes from confirm_docs where doc_id = ? and received_at <= ?', [a['id'], live.now(s)])
    if not r or not os.path.isfile(r[0]['path']):
        raise KeyError(a['id'])
    with open(r[0]['path'], 'rb') as f:
        data = f.read()
    return dict(doc_id=a['id'], file_name=r[0]['file_name'], mime=r[0]['mime'], size_bytes=r[0]['size_bytes'], base64=base64.b64encode(data).decode())


def _val(f, v):
    if v in (None, ''):
        return None
    if f in ('amount', 'amount2', 'rate'):
        return float(str(v).replace(',', ''))
    if f in ('trade_date', 'value_date', 'maturity'):
        return date.fromisoformat(str(v)[:10])
    return str(v).strip().upper()


def r_doc_match(app, b):
    """Record a document as the counterparty's reply to one of our confirmations, with the values read from it."""
    from . import confirm as C
    s = app.store
    now, actor = live.now(s), _actor(b)
    d = s.q('select doc_id, title, sender from confirm_docs where doc_id = ? and received_at <= ?', [b.get('doc_id') or '', now])
    if not d:
        raise KeyError(b.get('doc_id'))
    p = C._find(s, b.get('pair_id') or '', now)
    vals = b.get('values') or {}
    bad = [k for k in vals if k not in VALUE_FIELDS]
    if bad:
        raise ValueError('values are ' + ', '.join(VALUE_FIELDS) + f'; not {", ".join(bad)}')
    if not [k for k in vals if vals[k] not in (None, '')]:
        raise ValueError('give the values read from the document')
    terms = {k: v for k, v in (b.get('terms') or {}).items() if v not in (None, '')}
    bad = [k for k in terms if k not in TERMS]
    if bad:
        raise ValueError('terms are ' + ', '.join(TERMS) + f'; not {", ".join(bad)}')
    o = p['_o']
    r = dict(_row(s, o['msg_id']))
    for f in VALUE_FIELDS:
        r[f] = _val(f, vals.get(f))
    r.update(msg_id=_new_id(s), direction='in', standard='Document', msg_type='Signed confirmation', sender=p['cpty_name'], receiver=o['sender'], sent_at=now,
             status='Received', reference=f"{d[0]['doc_id']}-{o['reference']}", related_ref=o['reference'], step='Signed confirmation received as a document',
             fields_json=json.dumps({'doc_id': d[0]['doc_id'], 'doc_title': d[0]['title'], 'doc_terms': terms, 'recorded_by': actor}))
    _insert(s, r, 'doc', now, title=f"Signed confirmation: {d[0]['doc_id']} recorded as the reply to {o['reference']} by {actor}")
    s.x('insert into confirm_doc_links values (?, ?, ?, ?, ?, ?)', [d[0]['doc_id'], p['pair_id'], r['msg_id'], actor, now, (b.get('note') or '').strip()])
    live.release(s)
    q = C._find(s, p['pair_id'], now)
    return dict(ok=True, doc_id=d[0]['doc_id'], pair_id=p['pair_id'], msg_id=r['msg_id'], status=q['status'], diff=q['diff'])


# ---------------------------------------------------------------- clock
def on_tick(store, now):
    if not _has(store, 'confirm_script'):
        init(store, False)
    seed(store)
    try:
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()


def on_rewind(store, at_):
    """Back to 07:00: what was written during the day goes, the planted issues stay."""
    if not _has(store, 'confirm_msgs'):
        return
    for m in store.q('select msg_id, supersedes from confirm_msgs where created_at > ?', [at_]):
        _drop_msg(store, m['msg_id'])
        if m['supersedes']:
            store.x("update messages set status = 'Sent' where msg_id = ?", [m['supersedes']])
    store.x('delete from confirm_msgs where created_at > ?', [at_])
    for c in store.q("select change_id, key_value, field, old_value from changes where scenario = ? and status = 'active' and table_name = 'trades' and ts > ?", [SCENARIO, at_]):
        store.x(f"update trades set {c['field']} = cast(? as double) where trade_id = ?", [c['old_value'], c['key_value']])
        store.x("update changes set status = 'rewound' where change_id = ?", [c['change_id']])
    store.x('delete from confirm_fo where requested_at > ?', [at_])
    store.x('delete from confirm_doc_links where linked_at > ?', [at_])
    store.x('delete from confirm_docs where received_at > ?', [at_])
    store.x("update confirm_alleged set status = 'open', closed_by = null, closed_at = null, note = null where closed_at > ?", [at_])
    if _has(store, 'confirm_actions'):
        store.x('delete from confirm_actions where sim_ts > ?', [at_])


# ---------------------------------------------------------------- the answer key
def day_issues(store, now):
    if not issues_on():
        return []
    from . import confirm as C
    ps = C.pairs(store, now)

    def pair(trade_id, leg=None):
        c = [p for p in ps if p['trade_id'] == trade_id and (leg is None or root_ref(p['our_ref']).endswith(leg))]
        return c[0] if c else None

    def st(p):
        return p['status'] if p else None
    fo = fo_list(store, now)

    def decided(trade_id=None, alleged_id=None, status=('approved', 'rejected')):
        return any(f['status'] in status and ((trade_id and f['trade_id'] == trade_id) or (alleged_id and f['alleged_id'] == alleged_id)) for f in fo)
    rate = (store.q("select rate from trades where trade_id = 'FXFW2612151001'") or [{'rate': None}])[0]['rate']
    p1, p2, p3, p4 = pair('FXFW2612151001'), pair('FXSW2612151004', 'F'), pair('FXFW2612151002'), pair('XCCY2612151001')
    p5n, p5f, p6, p8 = pair('FXSW2612151001', 'N'), pair('FXSW2612151001', 'F'), pair('IRS2612151004'), pair('XCCY2612021001')
    al = store.q("select status from confirm_alleged where alleged_id = 'AL-01'")
    amended = bool(stale_changes(store, now).get('XCCY2612021001'))
    out = [
        dict(issue='CF-1', ref='FXFW2612151001', at=T(16, 12), raised=now >= T(16, 12), kind='financial',
             cause='The counterparty affirms a rate of 1.37035; the booking says 1.37305: two digits swapped at booking',
             outcome='Sent to the front office, which validates 1.37035; the booking is amended, the confirmation reissued and matched',
             open=not (rate is not None and abs(rate - 1.37035) < 5e-8 and st(p1) in ('Matched', 'Awaiting reply') and not (p1 or {}).get('stale') and decided('FXFW2612151001', status=('approved',)))),
        dict(issue='CF-2', ref='FXSW2612151004 far leg', at=T(9, 6), raised=now >= T(9, 6), kind='financial',
             cause='The counterparty signed the far leg for January 18, 2027, Martin Luther King Jr. Day in New York; our January 19 is the adjusted date',
             outcome='Disputed with the calendar as evidence; the counterparty returns a corrected confirmation and the pair matches',
             open=not (st(p2) == 'Matched' or (st(p2) == 'Disputed'))),
        dict(issue='CF-3', ref='FXFW2612151002', at=T(14, 23), raised=now >= T(14, 23), kind='non-financial',
             cause='Our confirmation carries BSCMUS33 as the USD agent of the counterparty; the instruction on file, and the reply, say MRLWUS33',
             outcome='Our confirmation is amended to the instruction on file by operations and reissued; no front office validation needed',
             open=not (p3 and (p3['_o'].get('cpty_agent') or '') == 'MRLWUS33')),
        dict(issue='CF-4', ref='XCCY2612151001', at=T(15, 53), raised=now >= T(15, 53), kind='financial, within tolerance',
             cause='EUR 40,760,869.56 against our 40,760,869.57: USD 45,000,000 divided by 1.104 is 40,760,869.565, rounded two ways',
             outcome='Accepted with the reason recorded',
             open=st(p4) != 'Accepted'),
        dict(issue='CF-5', ref='FXSW2612151001 both legs', at=T(18, 0), raised=now >= T(17, 18), kind='document',
             cause='A corporate client that signs on paper has not replied two hours after our confirmation; the deadline is 18:00',
             outcome='Chaser sent; the signed confirmation arrives as a document, is read and recorded against both legs, which match',
             open=not (st(p5n) == 'Matched' and st(p5f) == 'Matched')),
        dict(issue='CF-6', ref='IRS2612151004', at=T(17, 0), raised=now >= T(17, 0), kind='financial, document',
             cause='The signed long-form confirmation states a fixed leg day count of 30/360; the booking and our confirmation say ACT/360',
             outcome='Recorded from the document with the differing term, sent to the front office for validation, then disputed with the client',
             open=not (st(p6) in ('Disputed', 'Matched') and decided('IRS2612151004'))),
        dict(issue='CF-7', ref='AL-01', at=T(12, 20), raised=now >= T(12, 20), kind='financial',
             cause='The affirmation is addressed to Hargrove Securities Europe SA, an affiliate, and was delivered to the bank by mistake; the bank has no such trade',
             outcome='Sent to the front office, which confirms there is no such trade; returned to the counterparty, nothing matched',
             open=not (al and al[0]['status'] == 'returned')),
        dict(issue='CF-8', ref='XCCY2612021001', at=T(18, 5), raised=amended, kind='reissue',
             cause='The notional was amended from USD 85,000,000 to 86,000,000 by the front office after the confirmation was matched on December 2',
             outcome='The confirmation is reissued with the amended amounts and matched again',
             open=not (amended and p8 and not p8.get('stale'))),
    ]
    for i in out:
        if not i['raised']:
            i['open'] = None
    return out


def r_issues(app, a):
    s = app.store
    iss = day_issues(s, live.now(s))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss)


def r_fo_list(app, a):
    s = app.store
    return fo_list(s, live.now(s), a.get('pair_id'), a.get('alleged_id'))


ROUTES = {
    'GET /api/confirm/issues': r_issues,
    'GET /api/confirm/fo/list': r_fo_list,
    'POST /api/confirm/fo/request': r_fo_request,
    'POST /api/confirm/fo/decide': r_fo_decide,
    'POST /api/confirm/agent': r_agent,
    'POST /api/confirm/reissue': r_reissue,
    'GET /api/confirm/alleged': r_alleged,
    'POST /api/confirm/alleged/close': r_alleged_close,
    'GET /api/confirm/docs': r_docs,
    'GET /api/confirm/doc': r_doc,
    'GET /api/confirm/file': r_file,
    'POST /api/confirm/doc/match': r_doc_match,
}
