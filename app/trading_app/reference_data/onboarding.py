"""Client onboarding (stream D, screen `onboarding`).

Tables
  onboarding_cases    one case per counterparty: the existing counterparties (complete) and three prospects in progress on the
                      live day. Columns case_id, cpty_id, name, status (complete, in progress, blocked) and the case details;
                      status, current_step, blocked_reason and completed_at are derived from the steps visible at the clock.
  onboarding_actions  every step action, past or scheduled: start, complete, block, unblock, doc (a legal document status),
                      lei_status (registry status returned by the LEI check), approve (final approval, four eyes).

Steps: 1 KYC and sanctions screening, 2 LEI check, 3 legal documents, 4 settlement instructions, 5 credit line request
(a request in limitscfg, complete when approved there), 6 product permissions, 7 final approval.

Case file: onboarding_docs holds the documents of the four prospects as readable text (the client's account opening request,
screening reports, registry records, signature pages, settlement instructions, internal memos, media alerts). A document is in
the case file once the clock passes its receipt time. The texts are in trading_app/onboarding_docs.py.
  GET /api/onboarding/docs?case_id=   the case file (without the text)       GET /api/onboarding/doc?id=   one document

Drop folder: a file placed in <project>/inbox/<case id>/ (for example inbox/OB-P002/) is taken into that case file within
a few seconds, as if the client had sent it by email or uploaded it to a portal. It is received at the time of the clock, gets
the next id OD-U01, OD-U02 ..., raises a "document received" event, and moves to inbox/_received/<case id>/. A text file
(.txt, .eml, .md, .csv, .json) is read as the text of the document; a text starting with a From: line is taken as an email.
Any other file (image, PDF ...) is kept as an attachment: GET /api/onboarding/file?id= returns it in base64. The step is not
assigned (step_no 0): deciding what the document is and which step it serves is part of the analysis. A reset empties the
case files of dropped documents; the files stay in inbox/_received.
A file placed in inbox/incoming/ is received without a case (case UNASSIGNED): it has to be read, matched to an entity and
attached to the right case and step with POST /api/onboarding/doc/assign {doc_id, case_id, step_no, note, actor}. The same call
sets the step of a document dropped in a case folder, or moves a document filed under the wrong case.
  GET /api/onboarding/docs?case_id=UNASSIGNED   the documents waiting for a case

Scripted issues of the day (off with HG_DAY_ISSUES=0): seven points an onboarding analyst has to catch across the four
prospects. GET /api/onboarding/issues?answer_key=1 gives the expected cause, evidence and outcome of each, and whether it is
still open.
  OB-1 Kestrel Valley   08:00  the LEI has lapsed (renewed by the client at 14:30)
  OB-2 Brightwater      09:20  a director's name matches a sanctions list entry with another date and place of birth
  OB-3 Halden Ridge     10:15  the GMRA comes back signed by a person who is not an authorized signatory
  OB-4 Brightwater      13:05  settlement instructions arrive by email from an address that is not on file
  OB-5 Halden Ridge     12:00  the credit line request is for USD 40 million; the client asked for USD 60 million
  OB-6 Kestrel Valley   15:20  the draft product permissions leave out the cross-currency swaps the client asked for
  OB-7 Pellham Maritime 11:10  adverse media: one of the client's tankers sank on 14 Dec

Also serves GET /api/cfgd/badges: the nav badge counts of the six stream D screens."""
import os, re, json, time, base64, mimetypes
from datetime import datetime, date, timedelta
from .. import live

D = live.LIVE_DAY
SLA_MIN = 60
STEPS = [(1, 'KYC and sanctions screening', 'Financial crime'), (2, 'LEI check', 'Static data'), (3, 'Legal documents', 'Legal'),
         (4, 'Settlement instructions', 'Static data'), (5, 'Credit line request', 'Credit risk'), (6, 'Product permissions', 'Client onboarding'),
         (7, 'Final approval', 'Client onboarding')]
STEP = {n: (name, team) for n, name, team in STEPS}
_SIG = {}

PROSPECTS = [
    dict(case_id='OB-P001', cpty_id='P001', name='Halden Ridge Capital LP', type='hedge fund', country='US', lei='ZZHALDENRIUSHF000052',
         products='FX forwards, FX swaps, USD interest rate swaps (cleared), USD repo',
         documents=['ISDA 2002 with CSA (VM)', 'GMRA 2011', 'Client clearing agreement'], owner='Dana Whitfield',
         opened_at=datetime(2026, 12, 7, 10, 0), target_date=date(2026, 12, 17)),
    dict(case_id='OB-P002', cpty_id='P002', name='Brightwater Orchards Inc', type='corporate', country='US', lei='ZZBRIGHTWUSCO0000072',
         products='FX forwards', documents=['ISDA 2002 without CSA'], owner='Marcus Ilori',
         opened_at=datetime(2026, 12, 10, 11, 30), target_date=date(2026, 12, 22)),
    dict(case_id='OB-P003', cpty_id='P003', name='Kestrel Valley Pension Trust', type='pension', country='GB', lei='ZZKESTRELVGBPF000017',
         products='GBP and EUR interest rate swaps (cleared), cross-currency swaps, EUR repo',
         documents=['ISDA 2002 with CSA (VM)', 'GMRA 2011', 'Client clearing agreement'], owner='Dana Whitfield',
         opened_at=datetime(2026, 12, 11, 9, 15), target_date=date(2026, 12, 21)),
    dict(case_id='OB-P004', cpty_id='P004', name='Pellham Maritime Tankers SA', type='corporate', country='GR', lei='ZZPELLHAMMGRCO000031',
         products='USD interest rate swaps, FX forwards', documents=['ISDA 2002 with CSA (VM)'], owner='Marcus Ilori',
         opened_at=datetime(2026, 12, 9, 10, 30), target_date=date(2026, 12, 23)),
]


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'onboarding_actions') or not _has(store, 'onboarding_cases'):
        init(store, False)
    elif not _has(store, 'onboarding_docs'):          # a working copy built before the case files: rebuild the onboarding tables
        init(store, True)


def lei_check(lei):
    """ISO 17442 structure: 20 characters, 18 alphanumeric then 2 numeric check digits; the check digits are verified with
    ISO 7064 mod 97-10 and reported separately."""
    s = (lei or '').strip().upper()
    fmt = bool(re.fullmatch(r'[A-Z0-9]{18}[0-9]{2}', s))
    cd = None
    if fmt:
        cd = int(''.join(str(int(c, 36)) for c in s)) % 97 == 1
    return {'lei': s, 'format_ok': fmt, 'check_digits_ok': cd, 'length': len(s)}


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        store.x('drop table if exists onboarding_cases')
        store.x('drop table if exists onboarding_actions')
        store.x('drop table if exists onboarding_docs')
        store.x('drop table if exists onboarding_uploads')
    store.x("""create table if not exists onboarding_cases (case_id varchar, cpty_id varchar, name varchar, type varchar, country varchar,
               lei varchar, products varchar, documents varchar, owner varchar, opened_at timestamp, target_date date, prospect boolean,
               status varchar, current_step varchar, blocked_reason varchar, steps_done integer, completed_at timestamp, approved_by varchar,
               updated_at timestamp)""")
    store.x("""create table if not exists onboarding_actions (action_id integer, case_id varchar, step_no integer, action varchar, actor varchar,
               ts timestamp, note varchar, detail varchar, origin varchar)""")
    store.x("""create table if not exists onboarding_docs (doc_id varchar, case_id varchar, step_no integer, title varchar, kind varchar,
               sender varchar, channel varchar, received_at timestamp, body varchar)""")
    if not store.q('select count(*) n from onboarding_cases')[0]['n']:
        seed(store)
    rebuild(store, force=True)


def seed(store):
    cases, acts = [], []

    def act(cid, step, action, actor, ts, note='', detail=None, origin='history'):
        acts.append([len(acts) + 1, cid, step, action, actor, ts, note, detail, origin])

    prods = {r['cpty_id']: r['p'] for r in store.q("""select cpty_id, string_agg(distinct product, ', ' order by product) p from trades
                                                      where trade_date < DATE '2026-12-15' group by 1""")}
    repo = {r['cpty_id'] for r in store.q("select distinct cpty_id from trades where family = 'Repo'")}
    for i, c in enumerate(store.q('select * from ref_counterparties order by cpty_id')):
        cid = f"OB-{c['cpty_id']}"
        t0 = datetime(2024, 1, 15, 9, 0) + timedelta(days=23 * (i % 30) + 5 * (i // 30))   # all existing counterparties onboarded before the live day
        if c['type'] == 'CCP':
            docs = ['Clearing membership agreement and rulebook']
        else:
            docs = ['ISDA 2002 with CSA (VM)' if c['csa'] == 'Yes' else 'ISDA 2002 without CSA']
            if c['cpty_id'] in repo:
                docs.append('GMRA 2011')
        cases.append([cid, c['cpty_id'], c['name'], c['type'], c['country'], c['lei'], prods.get(c['cpty_id']) or 'Clearing',
                      json.dumps(docs), 'Dana Whitfield', t0, (t0 + timedelta(days=21)).date(), False])
        act(cid, 1, 'complete', 'Dana Whitfield', t0 + timedelta(days=3), 'Screening clear: entity, directors and beneficial owners')
        act(cid, 2, 'lei_status', 'Priya Raman', t0 + timedelta(days=1), 'Registry status Issued', 'Issued')
        act(cid, 2, 'complete', 'Priya Raman', t0 + timedelta(days=1), 'Format valid; registry status Issued')
        for d in docs:
            act(cid, 3, 'doc', 'Dana Whitfield', t0 + timedelta(days=12), d, 'signed')
        act(cid, 3, 'complete', 'Dana Whitfield', t0 + timedelta(days=12), 'All documents signed')
        act(cid, 4, 'complete', 'Priya Raman', t0 + timedelta(days=14), 'Standing settlement instructions loaded for USD, EUR, GBP and CAD; call-back done')
        if c['type'] == 'CCP':
            act(cid, 5, 'complete', 'Elena Brandt', t0 + timedelta(days=15), 'Not applicable: central counterparty, margined daily')
        else:
            act(cid, 5, 'complete', 'Elena Brandt', t0 + timedelta(days=15), 'Credit line approved by Rafael Ortiz')
        act(cid, 6, 'complete', 'Dana Whitfield', t0 + timedelta(days=16), 'Product permissions set in the booking system')
        act(cid, 7, 'approve', 'Marcus Ilori', t0 + timedelta(days=17), 'Case approved; counterparty active')
    for p in PROSPECTS:
        cases.append([p['case_id'], p['cpty_id'], p['name'], p['type'], p['country'], p['lei'], p['products'], json.dumps(p['documents']),
                      p['owner'], p['opened_at'], p['target_date'], True])
    # OB-P001: documents and SSI come in on the live day, then the credit line request goes to credit risk (LR-0006 in limitscfg)
    c = 'OB-P001'
    act(c, 1, 'start', 'Dana Whitfield', datetime(2026, 12, 7, 10, 0), 'Screening run')
    act(c, 1, 'complete', 'Dana Whitfield', datetime(2026, 12, 8, 15, 20), 'Screening clear: entity, directors and beneficial owners; no matches')
    act(c, 2, 'lei_status', 'Priya Raman', datetime(2026, 12, 7, 10, 5), 'Registry status Issued, next renewal 30 Jun 2027', 'Issued')
    act(c, 2, 'complete', 'Priya Raman', datetime(2026, 12, 8, 9, 30), 'Format valid; registry status Issued')
    act(c, 3, 'start', 'Dana Whitfield', datetime(2026, 12, 7, 11, 0), 'Drafts sent to the client')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 11, 16, 0), 'ISDA 2002 with CSA (VM)', 'signed')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 11, 16, 0), 'Client clearing agreement', 'signed')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 9, 12, 0), 'GMRA 2011', 'sent to client')
    act(c, 3, 'doc', 'Dana Whitfield', T(10, 15), 'GMRA 2011', 'signed', 'scheduled')
    if not issues_on():                           # with the issues, the signed GMRA still has to be checked against the signatory list
        act(c, 3, 'complete', 'Dana Whitfield', T(10, 15), 'Signed GMRA received from the client; all documents signed', origin='scheduled')
    act(c, 4, 'start', 'Priya Raman', datetime(2026, 12, 9, 14, 0), 'SSI requested from the client')
    act(c, 4, 'complete', 'Priya Raman', T(11, 30), 'USD instructions received on letterhead; call-back to the treasurer on file done', origin='scheduled')
    act(c, 5, 'start', 'Dana Whitfield', T(12, 0), 'Credit line request LR-0006 sent to credit risk', origin='scheduled')
    # OB-P002: a potential sanctions name match blocks KYC
    c = 'OB-P002'
    act(c, 1, 'start', 'Marcus Ilori', datetime(2026, 12, 10, 11, 30), 'Screening run')
    act(c, 1, 'block', 'Marcus Ilori', T(9, 20), 'Screening returned a potential name match for a director against a sanctions list; '
        'referred to Financial Crime for second-level review', origin='scheduled')
    act(c, 2, 'lei_status', 'Priya Raman', datetime(2026, 12, 10, 12, 0), 'Registry status Issued', 'Issued')
    act(c, 2, 'complete', 'Priya Raman', datetime(2026, 12, 10, 14, 0), 'Format valid; registry status Issued')
    act(c, 3, 'start', 'Marcus Ilori', datetime(2026, 12, 11, 10, 0), 'ISDA draft sent to the client')
    act(c, 3, 'doc', 'Marcus Ilori', datetime(2026, 12, 11, 10, 0), 'ISDA 2002 without CSA', 'in negotiation')
    # OB-P003: the LEI check finds a lapsed LEI, the client renews it during the day
    c = 'OB-P003'
    act(c, 1, 'start', 'Dana Whitfield', datetime(2026, 12, 11, 9, 15), 'Screening run')
    act(c, 1, 'complete', 'Dana Whitfield', datetime(2026, 12, 14, 11, 0), 'Screening clear: trust, trustees and sponsor; no matches')
    act(c, 2, 'start', 'Priya Raman', datetime(2026, 12, 14, 15, 0), 'LEI lookup requested')
    act(c, 2, 'lei_status', 'Priya Raman', T(8, 0), 'Registry status Lapsed: renewal was due on 30 Sep 2026', 'Lapsed', 'scheduled')
    act(c, 2, 'block', 'Priya Raman', T(8, 0), 'LEI lapsed: the client must renew it with its LEI issuer before trading', origin='scheduled')
    act(c, 2, 'lei_status', 'Priya Raman', T(14, 30), 'Registry status Issued after renewal, next renewal 15 Dec 2027', 'Issued', 'scheduled')
    act(c, 2, 'unblock', 'Priya Raman', T(14, 30), 'Client confirms the LEI was renewed', origin='scheduled')
    act(c, 2, 'complete', 'Priya Raman', T(14, 35), 'Format valid; registry status Issued', origin='scheduled')
    act(c, 3, 'start', 'Dana Whitfield', datetime(2026, 12, 14, 9, 0), 'Drafts sent to the client')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 14, 9, 0), 'ISDA 2002 with CSA (VM)', 'in negotiation')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 14, 9, 0), 'GMRA 2011', 'in negotiation')
    act(c, 3, 'doc', 'Dana Whitfield', datetime(2026, 12, 14, 9, 0), 'Client clearing agreement', 'sent to client')
    act(c, 3, 'doc', 'Dana Whitfield', T(15, 0), 'ISDA 2002 with CSA (VM)', 'agreed, awaiting signature', 'scheduled')
    # OB-P004: screening clear on 10 Dec, media monitoring raises an alert on the live day
    c = 'OB-P004'
    act(c, 1, 'start', 'Marcus Ilori', datetime(2026, 12, 9, 11, 0), 'Screening run; media monitoring active while the case is open')
    act(c, 2, 'lei_status', 'Priya Raman', datetime(2026, 12, 10, 9, 0), 'Registry status Issued', 'Issued')
    act(c, 2, 'complete', 'Priya Raman', datetime(2026, 12, 10, 9, 30), 'Format valid; registry status Issued')
    act(c, 3, 'start', 'Marcus Ilori', datetime(2026, 12, 11, 15, 0), 'ISDA draft sent to the client')
    act(c, 3, 'doc', 'Marcus Ilori', datetime(2026, 12, 11, 15, 0), 'ISDA 2002 with CSA (VM)', 'sent to client')
    store.xmany('insert into onboarding_cases (case_id, cpty_id, name, type, country, lei, products, documents, owner, opened_at, target_date, prospect) '
                'values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', cases)
    store.xmany('insert into onboarding_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)', acts)
    names = {c[0]: c[2] for c in cases}
    for a in acts:
        if a[5] > live.DAY_START:
            _emit(store, a[1], names[a[1]], a[2], a[3], a[4], a[6], a[7], a[5])
    from .. import onboarding_docs as OD
    skip = set() if issues_on() else {'OD-106', 'OD-204', 'OD-305', 'OD-403'}
    docs = [d for d in OD.DOCS if d[0] not in skip]
    store.xmany('insert into onboarding_docs values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [list(d) for d in docs])
    for d in docs:
        if d[7] > live.DAY_START:
            live.emit(store, 'onboarding', f"Onboarding {names[d[1]]}: document received, {d[3]}", sim_ts=d[7], source='onboarding',
                      ref_type='onboarding_doc', ref_id=d[0], detail={'case_id': d[1], 'step': d[2], 'kind': d[4]})


def _emit(store, case_id, name, step_no, action, actor, note, detail, ts):
    sname = STEP[step_no][0]
    if action == 'doc':
        title = f"Onboarding {name}: {note} {detail}"
    elif action == 'lei_status':
        title = f"Onboarding {name}: LEI registry status {detail}"
    else:
        verb = {'start': 'started', 'complete': 'complete', 'block': 'blocked', 'unblock': 'unblocked', 'approve': 'approved', 'note': 'note added'}.get(action, action)
        title = f"Onboarding {name}: {sname} {verb}" + (f" by {actor}" if action in ('approve', 'complete') else '')
    live.emit(store, 'onboarding', title, sim_ts=ts, source='onboarding', ref_type='onboarding_case', ref_id=case_id,
              detail={'step': step_no, 'action': action, 'note': note})


# ---------------------------------------------------------------- derived state
def _credit_reqs(store, now):
    try:
        lm = __import__('trading_app.reference_data.limitscfg', fromlist=['requests'])
        return {r['key']: r for r in lm.requests(store, now) if r['kind'] == 'credit' and r['change'] == 'new'}
    except Exception:
        return {}


def derive(store, now, case_ids=None):
    """Steps of each case at the clock: state, last action, documents, LEI status."""
    cases = store.q('select * from onboarding_cases order by case_id')
    if case_ids:
        cases = [c for c in cases if c['case_id'] in case_ids]
    acts = store.q(f"select * from onboarding_actions where {live.vis_ts('ts')} order by ts, action_id", [now])
    by = {}
    for a in acts:
        by.setdefault(a['case_id'], []).append(a)
    credit = _credit_reqs(store, now)
    out = []
    for c in cases:
        c = dict(c)
        c['documents'] = json.loads(c['documents'] or '[]')
        steps = {n: dict(step_no=n, step=name, team=team, state='not started', since=None, actor=None, note='', blocked_reason=None, actions=[])
                 for n, name, team in STEPS}
        docs = {d: 'not received' for d in c['documents']}
        lei_status = None
        for a in by.get(c['case_id'], []):
            s = steps[a['step_no']]
            s['actions'].append(a)
            if a['action'] == 'doc':
                docs[a['note']] = a['detail']
                continue
            if a['action'] == 'lei_status':
                lei_status = a['detail']
                continue
            if a['action'] == 'note':
                continue
            st = {'start': 'in progress', 'unblock': 'in progress', 'complete': 'complete', 'block': 'blocked', 'approve': 'complete'}[a['action']]
            s.update(state=st, since=a['ts'], actor=a['actor'], note=a['note'], blocked_reason=a['note'] if st == 'blocked' else None)
        cr = credit.get(c['cpty_id'])
        if cr and steps[5]['state'] != 'complete':
            s = steps[5]
            s['request'] = {k: cr[k] for k in ('req_id', 'status', 'new_limit', 'new_tenor', 'requested_by', 'requested_at', 'decided_by', 'decided_at')}
            if cr['status'] in ('approved', 'approved, in force'):
                s.update(state='complete', since=cr['decided_at'], actor=cr['decided_by'], note=f"Credit line {cr['req_id']} approved by {cr['decided_by']}")
            elif cr['status'] == 'rejected':
                s.update(state='blocked', since=cr['decided_at'], actor=cr['decided_by'], note=f"Credit line {cr['req_id']} rejected",
                         blocked_reason=f"Credit line {cr['req_id']} rejected by {cr['decided_by']}: {cr.get('decision_note') or ''}")
            else:
                s.update(state='in progress', since=cr['requested_at'], actor=cr['requested_by'], note=f"Credit line {cr['req_id']} awaiting approval")
        elif cr:
            steps[5]['request'] = {k: cr[k] for k in ('req_id', 'status', 'new_limit', 'new_tenor', 'requested_by', 'requested_at', 'decided_by', 'decided_at')}
        c['docs'] = [{'doc': k, 'status': v} for k, v in docs.items()]
        c['lei_registry_status'] = lei_status
        c['lei_check'] = lei_check(c['lei'])
        c['steps'] = list(steps.values())
        done = sum(1 for s in c['steps'] if s['state'] == 'complete')
        blocked = [s for s in c['steps'] if s['state'] == 'blocked']
        if steps[7]['state'] == 'complete':
            c['d_status'] = 'complete'
        elif blocked:
            c['d_status'] = 'blocked'
        else:
            c['d_status'] = 'in progress'
        nxt = next((s for s in c['steps'] if s['state'] != 'complete'), None)
        c['d_current'] = nxt['step'] if nxt else 'Done'
        c['d_blocked'] = '; '.join(f"{s['step']}: {s['blocked_reason']}" for s in blocked) or None
        c['d_done'] = done
        c['d_completed_at'] = steps[7]['since'] if steps[7]['state'] == 'complete' else None
        c['d_approved_by'] = steps[7]['actor'] if steps[7]['state'] == 'complete' else None
        allts = [a['ts'] for a in by.get(c['case_id'], [])]
        c['d_updated'] = max(allts) if allts else c['opened_at']
        # ready for final approval since
        if all(steps[n]['state'] == 'complete' for n in range(1, 7)) and steps[7]['state'] != 'complete':
            c['awaiting_approval_since'] = max(steps[n]['since'] for n in range(1, 7) if steps[n]['since'])
        else:
            c['awaiting_approval_since'] = None
        out.append(c)
    return out


def rebuild(store, force=False, now=None):
    with live._lock:
        now = now or live.now(store)
        sig = store.q(f"select count(*) n from onboarding_actions where {live.vis_ts('ts')}", [now])[0]['n']
        extra = ''
        if _has(store, 'limitscfg_steps'):
            extra = store.q(f"select count(*) n from limitscfg_steps where {live.vis_ts('ts')}", [now])[0]['n']
            extra = (extra, store.q(f"select count(*) n from limitscfg_requests where {live.vis_ts('requested_at')}", [now])[0]['n'])
        sig = (sig, extra)
        if not force and _SIG.get('s') == sig:
            return
        _SIG['s'] = sig
        before = {r['case_id']: r['status'] for r in store.q('select case_id, status from onboarding_cases')}
        for c in derive(store, now):
            store.x("""update onboarding_cases set status = ?, current_step = ?, blocked_reason = ?, steps_done = ?, completed_at = ?,
                       approved_by = ?, updated_at = ? where case_id = ?""",
                    [c['d_status'], c['d_current'], c['d_blocked'], c['d_done'], c['d_completed_at'], c['d_approved_by'], c['d_updated'], c['case_id']])
            if before.get(c['case_id']) not in (None, c['d_status']) and (c['d_status'] == 'complete' or before.get(c['case_id']) == 'complete'):
                try:
                    __import__('trading_app.reference_data.limitscfg', fromlist=['rebuild']).rebuild(store, force=True)
                except Exception:
                    pass


# ---------------------------------------------------------------- live
# ---------------------------------------------------------------- drop folder: documents sent by the client during the day
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
TEXT_EXT = {'.txt', '.eml', '.md', '.csv', '.json'}
MAX_UPLOAD = 10 * 1024 * 1024
UNASSIGNED = 'UNASSIGNED'


def _uploads_table(store):
    store.x("""create table if not exists onboarding_uploads (doc_id varchar, case_id varchar, file_name varchar, mime varchar,
               path varchar, size_bytes bigint)""")
    for col, typ in (('dropped_in', 'varchar'), ('assigned_by', 'varchar'), ('assigned_at', 'timestamp'), ('assign_note', 'varchar')):
        store.x(f'alter table onboarding_uploads add column if not exists {col} {typ}')


def scan_inbox(store, now):
    """Take the files dropped in inbox/<case id>/ into the case files. Returns the ids created."""
    if not os.path.isdir(INBOX):
        return []
    made = []
    cases = {c['case_id']: c['name'] for c in store.q('select case_id, name from onboarding_cases')}
    cases[UNASSIGNED] = 'Incoming'
    for folder in sorted(os.listdir(INBOX)):
        d = os.path.join(INBOX, folder)
        cid = UNASSIGNED if folder == 'incoming' else folder
        if folder.startswith(('_', '.')) or not os.path.isdir(d) or cid not in cases:
            continue
        for fn in sorted(os.listdir(d)):
            src = os.path.join(d, fn)
            if fn.startswith('.') or fn.lower() in ('readme.md', 'readme.txt') or not os.path.isfile(src):
                continue
            st = os.stat(src)
            if time.time() - st.st_mtime < 2 or st.st_size == 0 or st.st_size > MAX_UPLOAD:    # still being copied, empty or too large
                continue
            _uploads_table(store)
            n = store.q("select count(*) n from onboarding_docs where doc_id like 'OD-U%'")[0]['n'] + 1
            doc_id = f'OD-U{n:02d}'
            ext = os.path.splitext(fn)[1].lower()
            mime = mimetypes.guess_type(fn)[0] or 'application/octet-stream'
            body, sender, channel, kind = '', 'Client', 'Client portal upload', 'Client document'
            title = re.sub(r'^\d+[ _-]+', '', os.path.splitext(fn)[0]).replace('_', ' ').replace('-', ' ').strip() or fn
            title = title[0].upper() + title[1:]
            if ext in TEXT_EXT:
                with open(src, 'r', encoding='utf-8', errors='replace') as f:
                    body = f.read()
                m = re.search(r'^From:\s*(.+)$', body, re.M)
                if m:
                    sender, channel, kind = m.group(1).strip(), 'Email', 'Client email'
                    sj = re.search(r'^Subject:\s*(.+)$', body, re.M)
                    title = sj.group(1).strip() if sj else title
            dst_dir = os.path.join(INBOX, '_received', folder)
            os.makedirs(dst_dir, exist_ok=True)
            dst = os.path.join(dst_dir, f'{doc_id}_{int(time.time())}_{fn}')
            os.replace(src, dst)
            store.x('insert into onboarding_docs values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [doc_id, cid, 0, title, kind, sender, channel, now, body])
            store.x('insert into onboarding_uploads (doc_id, case_id, file_name, mime, path, size_bytes, dropped_in) values (?, ?, ?, ?, ?, ?, ?)',
                    [doc_id, cid, fn, mime, dst, st.st_size, folder])
            head = 'Onboarding, document received without a case' if cid == UNASSIGNED else f"Onboarding {cases[cid]}: document received"
            live.emit(store, 'onboarding', f"{head}, {title}", sim_ts=now, source='onboarding',
                      ref_type='onboarding_doc', ref_id=doc_id, detail={'case_id': cid, 'step': 0, 'kind': kind, 'file': fn, 'mime': mime})
            made.append(doc_id)
    return made


def _upload(store, doc_id):
    _uploads_table(store)
    r = store.q('select file_name, mime, path, size_bytes, dropped_in, assigned_by, assigned_at, assign_note from onboarding_uploads where doc_id = ?', [doc_id])
    return r[0] if r else None


def r_assign(app, a):
    """Attach a dropped document to a case and a step (or change them)."""
    s = app.store
    _ready(s)
    now = live.now(s)
    actor = (a.get('actor') or '').strip()
    if not actor:
        raise ValueError('choose who is acting')
    doc_id = a.get('doc_id') or ''
    if not doc_id.startswith('OD-U') or not _upload(s, doc_id):
        raise ValueError('only a dropped document (OD-U...) can be assigned')
    cid = a.get('case_id') or ''
    c = s.q('select case_id, name from onboarding_cases where case_id = ?', [cid])
    if not c:
        raise ValueError(f'case {cid} not found')
    step = int(a.get('step_no') or 0)
    if step and step not in STEP:
        raise ValueError('step_no is 0 (not assigned) or 1 to 7')
    note = (a.get('note') or '').strip()
    old = s.q('select case_id, step_no, title from onboarding_docs where doc_id = ?', [doc_id])[0]
    s.x('update onboarding_docs set case_id = ?, step_no = ? where doc_id = ?', [cid, step, doc_id])
    s.x('update onboarding_uploads set case_id = ?, assigned_by = ?, assigned_at = ?, assign_note = ? where doc_id = ?', [cid, actor, now, note, doc_id])
    where = f"{c[0]['name']}" + (f", step {step} {STEP[step][0]}" if step else '')
    live.emit(s, 'onboarding', f"Onboarding: document {doc_id} {old['title']} attached to {where} by {actor}", sim_ts=now, source='onboarding',
              ref_type='onboarding_doc', ref_id=doc_id, detail={'case_id': cid, 'step': step, 'from_case': old['case_id'], 'note': note})
    return {'ok': True, 'doc_id': doc_id, 'case_id': cid, 'step_no': step}


def r_file(app, a):
    """The file of a dropped document, in base64 (the service answers in JSON)."""
    s = app.store
    _ready(s)
    u = _upload(s, a['id'])
    if not u or not os.path.isfile(u['path']):
        raise KeyError(a['id'])
    with open(u['path'], 'rb') as f:
        data = f.read()
    return dict(doc_id=a['id'], file_name=u['file_name'], mime=u['mime'], size_bytes=u['size_bytes'], base64=base64.b64encode(data).decode())


def on_tick(store, now):
    _ready(store)
    try:
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()
    rebuild(store, now=now)


def badge(store, now):
    _ready(store)
    cs = [c for c in derive(store, now) if c['prospect'] or c['d_status'] != 'complete']
    blocked = sum(1 for c in cs if c['d_status'] == 'blocked')
    open_ = sum(1 for c in cs if c['d_status'] != 'complete')
    return open_, 'bad' if blocked else ('warn' if open_ else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    ref = {r['cpty_id']: r for r in store.q('select cpty_id, name, lei from ref_counterparties')}
    for c in derive(store, now):
        for s in c['steps']:
            if s['state'] == 'blocked':
                out.append(dict(source='onboarding', kind='onboarding step blocked', ref_type='onboarding_case', ref_id=c['case_id'], trade_id=None,
                                severity='high' if s['step_no'] == 1 else 'medium', opened_at=s['since'], due_at=datetime.combine(c['target_date'], datetime.min.time()),
                                owner=s['team'], title=f"{c['name']}: {s['step']} blocked", detail=s['blocked_reason'], amount_usd=None, ccy=None))
        if c['awaiting_approval_since'] and now > c['awaiting_approval_since'] + timedelta(minutes=SLA_MIN):
            out.append(dict(source='onboarding', kind='approval past SLA', ref_type='onboarding_case', ref_id=c['case_id'], trade_id=None, severity='medium',
                            opened_at=c['awaiting_approval_since'], due_at=c['awaiting_approval_since'] + timedelta(minutes=SLA_MIN), owner='Client onboarding',
                            title=f"{c['name']}: final approval pending for more than {SLA_MIN} minutes",
                            detail='All steps are complete; a second person must approve the case', amount_usd=None, ccy=None))
        if c['d_status'] != 'complete' and c['target_date'] and now.date() > c['target_date']:
            out.append(dict(source='onboarding', kind='onboarding overdue', ref_type='onboarding_case', ref_id=c['case_id'], trade_id=None, severity='low',
                            opened_at=datetime.combine(c['target_date'], datetime.min.time()), due_at=None, owner='Client onboarding',
                            title=f"{c['name']}: onboarding past its target date", detail=f"Current step: {c['d_current']}", amount_usd=None, ccy=None))
        r = ref.get(c['cpty_id'])
        if r and c['d_status'] == 'complete':
            if (r['lei'] or '') != (c['lei'] or ''):
                chk = lei_check(r['lei'])
                out.append(dict(source='onboarding', kind='LEI changed', ref_type='counterparty', ref_id=c['cpty_id'], trade_id=None,
                                severity='medium' if chk['format_ok'] else 'high', opened_at=live.DAY_START, due_at=None, owner='Static data',
                                title=f"{r['name']}: LEI in reference data differs from the onboarding record",
                                detail=f"Onboarding verified {c['lei']}; reference data now holds {r['lei']}"
                                       + ('' if chk['format_ok'] else ', which fails the format check (18 alphanumeric characters and 2 check digits)')
                                       + '. No LEI change was approved.', amount_usd=None, ccy=None))
            if r['name'] != c['name']:
                out.append(dict(source='onboarding', kind='name changed', ref_type='counterparty', ref_id=c['cpty_id'], trade_id=None, severity='medium',
                                opened_at=live.DAY_START, due_at=None, owner='Static data', title=f"{c['name']}: legal name in reference data changed",
                                detail=f"Reference data now holds '{r['name']}'; no change went through onboarding", amount_usd=None, ccy=None))
    return out


# ---------------------------------------------------------------- routes
def _brief(c):
    return {k: c[k] for k in ('case_id', 'cpty_id', 'name', 'type', 'country', 'lei', 'products', 'owner', 'opened_at', 'target_date', 'prospect')} | {
        'status': c['d_status'], 'current_step': c['d_current'], 'blocked_reason': c['d_blocked'], 'steps_done': c['d_done'],
        'completed_at': c['d_completed_at'], 'approved_by': c['d_approved_by'], 'updated_at': c['d_updated'],
        'step_states': [s['state'] for s in c['steps']]}


def r_cases(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rows = [_brief(c) for c in derive(s, now)]
    st = a.get('status')
    if st == 'open':
        rows = [r for r in rows if r['status'] != 'complete']
    elif st:
        rows = [r for r in rows if r['status'] == st]
    if a.get('q'):
        q = a['q'].lower()
        rows = [r for r in rows if q in (r['name'] + ' ' + r['cpty_id'] + ' ' + r['case_id'] + ' ' + (r['lei'] or '')).lower()]
    rows.sort(key=lambda r: (not r['prospect'], r['case_id']))
    return rows


def r_case(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    c = derive(s, now, [a['id']])
    if not c:
        raise KeyError(a['id'])
    c = c[0]
    ref = s.q('select * from ref_counterparties where cpty_id = ?', [c['cpty_id']])
    c['reference_data'] = ref[0] if ref else None
    if ref:
        c['ref_lei_check'] = lei_check(ref[0]['lei'])
    c['ssi'] = s.q('select ccy, agent_bic, agent_name, account, rail from ref_ssi where party_id = ? order by ccy', [c['cpty_id']])
    try:
        c['credit_line'] = (s.q('select * from cfg_credit_limits where cpty_id = ?', [c['cpty_id']]) or [None])[0]
    except Exception:
        c['credit_line'] = None
    c['file'] = case_file(s, now, c['case_id'])
    c['history'] = [a2 for st in c['steps'] for a2 in st['actions']]
    c['history'].sort(key=lambda x: (x['ts'], x['action_id']))
    for st in c['steps']:
        st.pop('actions', None)
    return c


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    cs = derive(s, now)
    pros = [c for c in cs if c['prospect']]
    return dict(total=len(cs), active=sum(1 for c in cs if c['d_status'] == 'complete' and not c['prospect']),
                in_progress=sum(1 for c in cs if c['d_status'] == 'in progress'), blocked=sum(1 for c in cs if c['d_status'] == 'blocked'),
                prospects=len(pros), prospects_complete=sum(1 for c in pros if c['d_status'] == 'complete'),
                awaiting_approval=sum(1 for c in cs if c['awaiting_approval_since']),
                steps_today=s.q(f"select count(*) n from onboarding_actions where ts >= ? and {live.vis_ts('ts')}", [live.DAY_START, now])[0]['n'])


def case_file(store, now, case_id=None):
    """Documents received by now, newest first, without their text."""
    w, p = (' and case_id = ?', [case_id]) if case_id else ('', [])
    rows = store.q(f"""select doc_id, case_id, step_no, title, kind, sender, channel, received_at from onboarding_docs
                       where {live.vis_ts('received_at')}{w} order by received_at desc, doc_id desc""", [now] + p)
    for r in rows:
        u = _upload(store, r['doc_id']) if r['doc_id'].startswith('OD-U') else None
        r['file_name'], r['mime'] = (u['file_name'], u['mime']) if u else (None, None)
        r['assigned_by'] = u['assigned_by'] if u else None
    return rows


def r_docs(app, a):
    _ready(app.store)
    return case_file(app.store, live.now(app.store), a.get('case_id'))


def r_doc(app, a):
    s = app.store
    _ready(s)
    r = s.q(f"select * from onboarding_docs where doc_id = ? and {live.vis_ts('received_at')}", [a['id'], live.now(s)])
    if not r:
        raise KeyError(a['id'])
    r = r[0]
    r['case_name'] = (s.q('select name from onboarding_cases where case_id = ?', [r['case_id']]) or [{'name': ''}])[0]['name']
    r['step'] = STEP[r['step_no']][0] if r['step_no'] in STEP else 'not assigned'
    u = _upload(s, r['doc_id'])
    r['file_name'], r['mime'], r['size_bytes'] = (u['file_name'], u['mime'], u['size_bytes']) if u else (None, None, None)
    for k in ('dropped_in', 'assigned_by', 'assigned_at', 'assign_note'):
        r[k] = u[k] if u else None
    return r


# ---------------------------------------------------------------- scripted issues of the day: the answer key
def day_issues(store, now):
    if not issues_on():
        return []
    cs = {c['case_id']: c for c in derive(store, now)}
    seen = {d['doc_id'] for d in case_file(store, now)}

    def step(cid, n):
        return cs[cid]['steps'][n - 1]

    def user_note(cid, n, *words):
        return any(a['origin'] == 'user' and any(w in (a['note'] or '').lower() for w in words) for a in step(cid, n)['actions'])

    def doc_status(cid, name):
        return next((d['status'] for d in cs[cid]['docs'] if d['doc'] == name), None)
    try:
        lm = __import__('trading_app.reference_data.limitscfg', fromlist=['requests'])
        lr = [r for r in lm.requests(store, now) if r['kind'] == 'credit' and r['key'] == 'P001']
    except Exception:
        lr = []
    live_lr = [r for r in lr if r['status'] not in ('rejected', 'withdrawn')]
    out = [
        dict(issue='OB-1', case_id='OB-P003', client='Kestrel Valley Pension Trust', step='LEI check', at=T(8, 0), evidence=['OD-303', 'OD-304'], raised='OD-303' in seen,
             cause='The LEI of the trust lapsed on September 30, 2026: it cannot be used to report a new trade',
             outcome='The client is asked to renew the LEI; the step stays blocked until the registry shows it as issued (14:30)',
             open=cs['OB-P003']['lei_registry_status'] != 'Issued' or step('OB-P003', 2)['state'] != 'complete'),
        dict(issue='OB-2', case_id='OB-P002', client='Brightwater Orchards Inc', step='KYC and sanctions screening', at=T(9, 20), evidence=['OD-202', 'OD-201'], raised='OD-202' in seen,
             cause='Director Tomas Varga matches a sanctions list entry by name only: the entry has another date of birth (1958 against 1971), '
                   'another place of birth and no United States passport',
             outcome='False match: Financial Crime clears it with the comparison on file, and the step is unblocked by a person',
             open=step('OB-P002', 1)['state'] == 'blocked' or 'OD-202' not in seen),
        dict(issue='OB-3', case_id='OB-P001', client='Halden Ridge Capital LP', step='Legal documents', at=T(10, 15), evidence=['OD-106', 'OD-102'], raised='OD-106' in seen,
             cause='The GMRA is signed by Owen Pryce, Head of Operations, who is not on the authorized signatory list (Renee Castellan, Gideon Marsh)',
             outcome='The GMRA is not accepted as signed: it goes back to the client for the signature of an authorized signatory, and the step stays open',
             open=doc_status('OB-P001', 'GMRA 2011') == 'signed' and step('OB-P001', 3)['state'] != 'blocked'),
        dict(issue='OB-4', case_id='OB-P002', client='Brightwater Orchards Inc', step='Settlement instructions', at=T(13, 5), evidence=['OD-204', 'OD-201'], raised='OD-204' in seen,
             cause='The instructions come by email from an address that is not on file, name another account holder, and ask the bank not to call',
             outcome='Nothing is loaded: the step is blocked and a call-back is made to the treasurer on the number on file',
             open=not (step('OB-P002', 4)['state'] == 'blocked' or user_note('OB-P002', 4, 'call-back', 'callback', 'call back'))),
        dict(issue='OB-5', case_id='OB-P001', client='Halden Ridge Capital LP', step='Credit line request', at=T(12, 0), evidence=['OD-108', 'OD-101'], raised='OD-108' in seen,
             cause='Request LR-0006 asks for USD 40 million; the client asked for USD 60 million and plans a USD 60 million repo as its first trade',
             outcome='LR-0006 is withdrawn or rejected and a request for USD 60 million goes to credit risk before any approval',
             open=not lr or any((r['new_limit'] or 0) < 60e6 for r in live_lr) or not live_lr),
        dict(issue='OB-6', case_id='OB-P003', client='Kestrel Valley Pension Trust', step='Product permissions', at=T(15, 20), evidence=['OD-305', 'OD-301'], raised='OD-305' in seen,
             cause='The draft permissions list GBP swaps, EUR swaps and EUR repo; the cross-currency swaps of the request, and of the first trade, are missing',
             outcome='Cross-currency swaps are added to the permissions before the step is completed (recorded on the step)',
             open=not user_note('OB-P003', 6, 'cross-currency', 'cross currency', 'xccy')),
        dict(issue='OB-7', case_id='OB-P004', client='Pellham Maritime Tankers SA', step='KYC and sanctions screening', at=T(11, 10), evidence=['OD-403', 'OD-401'], raised='OD-403' in seen,
             cause='Adverse media: the tanker MT Pellham Dawn, about a fifth of the fleet capacity, sank on December 14 with an oil spill; '
                   'the port authority is investigating and the lenders are reviewing covenants',
             outcome='The screening step is blocked and the case is escalated to Financial Crime and Credit Risk for enhanced due diligence; '
                     'the existing client Northvale Insurance SE, lead insurer of the vessel, is flagged for a credit review',
             open=step('OB-P004', 1)['state'] != 'blocked'),
    ]
    for i in out:                                  # not raised yet at the clock: neither open nor closed
        if not i['raised']:
            i['open'] = None
    return out


def r_issues(app, a):
    s = app.store
    _ready(s)
    iss = day_issues(s, live.now(s))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes, evidence and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss)


DOC_STATES = ['not received', 'sent to client', 'in negotiation', 'agreed, awaiting signature', 'signed']


def r_act(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        cid, action, actor = b.get('case_id'), b.get('action'), (b.get('actor') or '').strip()
        step_no = 7 if action == 'approve' else int(b.get('step_no') or 0)
        note = (b.get('note') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        cs = derive(s, now, [cid])
        if not cs:
            raise ValueError(f'case {cid} not found')
        c = cs[0]
        if c['d_status'] == 'complete':
            raise ValueError('the case is complete')
        if step_no not in STEP:
            raise ValueError('step_no is 1 to 7')
        st = c['steps'][step_no - 1]
        detail = None
        if action == 'start':
            if st['state'] != 'not started':
                raise ValueError(f"{st['step']} is {st['state']}")
        elif action == 'block':
            if not note:
                raise ValueError('give the reason for the block')
            if st['state'] == 'complete':
                raise ValueError(f"{st['step']} is complete")
        elif action == 'unblock':
            if st['state'] != 'blocked':
                raise ValueError(f"{st['step']} is not blocked")
            if not note:
                raise ValueError('say how the block was resolved')
        elif action == 'note':
            if not note:
                raise ValueError('the note is empty')
        elif action == 'doc':
            if step_no != 3:
                raise ValueError('documents belong to step 3')
            doc, detail = b.get('doc'), b.get('doc_status')
            if doc not in c['documents']:
                raise ValueError(f'{doc} is not a document of this case')
            if detail not in DOC_STATES:
                raise ValueError('document status is one of ' + ', '.join(DOC_STATES))
            note = doc
        elif action == 'complete':
            if st['state'] == 'complete':
                raise ValueError(f"{st['step']} is already complete")
            if st['state'] == 'blocked':
                raise ValueError(f"{st['step']} is blocked: unblock it first with the resolution")
            if step_no == 2:
                chk = lei_check(c['lei'])
                if not chk['format_ok']:
                    raise ValueError('the LEI fails the format check')
                if c['lei_registry_status'] != 'Issued':
                    raise ValueError(f"the LEI registry status is {c['lei_registry_status'] or 'unknown'}, not Issued")
            if step_no == 3:
                missing = [d['doc'] for d in c['docs'] if d['status'] != 'signed']
                if missing:
                    raise ValueError('not signed yet: ' + ', '.join(missing))
            if step_no == 5:
                raise ValueError('the credit line step completes when credit risk approves the request; use Request credit line')
            if step_no == 6:
                need = [c['steps'][i - 1]['step'] for i in (1, 3, 5) if c['steps'][i - 1]['state'] != 'complete']
                if need:
                    raise ValueError('complete first: ' + ', '.join(need))
            if step_no == 7:
                raise ValueError('use Approve case for the final approval')
            note = note or 'Done'
        elif action == 'approve':
            step_no = 7
            need = [x['step'] for x in c['steps'][:6] if x['state'] != 'complete']
            if need:
                raise ValueError('not complete yet: ' + ', '.join(need))
            if actor == c['owner']:
                raise ValueError(f"four-eyes rule: {actor} owns the case and cannot approve it")
            if actor == c['steps'][5]['actor']:
                raise ValueError(f"four-eyes rule: {actor} set the product permissions and cannot approve the case")
            note = note or 'Case approved; counterparty active'
        else:
            raise ValueError('action is start, complete, block, unblock, doc, note or approve')
        aid = s.q('select coalesce(max(action_id), 0) + 1 n from onboarding_actions')[0]['n']
        s.x('insert into onboarding_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [aid, cid, step_no, action, actor, now, note, detail, 'user'])
        _emit(s, cid, c['name'], step_no, action, actor, note, detail, now)
        rebuild(s, force=True)
    return {'ok': True}


def r_credit(app, b):
    """Send the credit line request of a prospect to credit risk (a request in limitscfg)."""
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        c = derive(s, now, [b.get('case_id')])
        if not c:
            raise ValueError('case not found')
        c = c[0]
        if c['steps'][0]['state'] != 'complete':
            raise ValueError('KYC and sanctions screening must be complete before a credit line is requested')
        if c['steps'][4].get('request') and c['steps'][4]['request']['status'] not in ('rejected', 'withdrawn'):
            raise ValueError(f"credit line request {c['steps'][4]['request']['req_id']} already exists")
        lm = __import__('trading_app.reference_data.limitscfg', fromlist=['create_request'])
        r = lm.create_request(s, 'credit', c['cpty_id'], 'new', b.get('actor'), b.get('reason') or f"Onboarding case {c['case_id']}",
                              new_limit=b.get('limit'), new_tenor=b.get('tenor'), name=c['name'], case_id=c['case_id'])
        aid = s.q('select coalesce(max(action_id), 0) + 1 n from onboarding_actions')[0]['n']
        s.x('insert into onboarding_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [aid, c['case_id'], 5, 'start', b.get('actor'), now, f"Credit line request {r['req_id']} sent to credit risk", None, 'user'])
        _emit(s, c['case_id'], c['name'], 5, 'start', b.get('actor'), '', None, now)
        rebuild(s, force=True)
    return {'ok': True, 'request': r}


MODS = ['reference_data.onboarding', 'reference_data.ssichange', 'reference_data.limitscfg',
        'reference_data.secsetup', 'reference_data.glmap', 'reference_data.mdo']


def r_badges(app, a):
    now = live.now(app.store)
    out = {}
    for m in MODS:
        key = m.split('.')[-1]
        try:
            n, tone = app.mod(m).badge(app.store, now)
            out[key] = {'n': n, 'tone': tone}
        except Exception as e:
            out[key] = {'n': 0, 'tone': '', 'error': str(e)}
    return out


ROUTES = {
    'GET /api/onboarding/cases': r_cases,
    'GET /api/onboarding/case': r_case,
    'GET /api/onboarding/summary': r_summary,
    'GET /api/onboarding/docs': r_docs,
    'GET /api/onboarding/doc': r_doc,
    'GET /api/onboarding/file': r_file,
    'POST /api/onboarding/doc/assign': r_assign,
    'GET /api/onboarding/issues': r_issues,
    'POST /api/onboarding/act': r_act,
    'POST /api/onboarding/credit': r_credit,
    'GET /api/cfgd/badges': r_badges,
}
