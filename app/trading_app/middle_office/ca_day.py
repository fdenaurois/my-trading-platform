"""Corporate actions, the work of the day: two events on bonds held in safekeeping, a case on each, the notices side by
side, entitlements by account, elections against a deadline, and the actions decided by a second person.

The two bonds, the accounts that hold them and the securities loan belong to this module only. They are held in safekeeping:
they carry no trade, position, valuation or cash movement, and no other screen or scenario uses them.

  CC-01  Merrow Rail 5.75% 15-Apr-2031 (ZZMRW0031041), exchange offer, voluntary. Each USD 1,000 tendered by the early
         deadline receives USD 1,000 of new 6.25% 2034 notes, USD 950 after it. No answer means the bonds are kept.
         Announced December 1; the clients were told on December 8, from the vendor notice, to answer by 16:30 on December 15
  CC-02  Corvane Water 4.90% 1-Sep-2032 (ZZCVW0032091), partial call, mandatory: 20 percent pro rata, record date December 14,
         payment December 22. The notices arrive at 08:30

A case is opened by rule on the first notice for a bond that an account holds. The work on a case is a proposal with a
reason, decided by another person in the team that owns it:
  event      the terms that apply, each checked against the notices            Corporate Actions
  entitle    the entitled face of each account and where it comes from: the    Corporate Actions
             custodian, or a claim on the borrower of a loan
  message    a message to one or several accounts (notify, chase, return)      Corporate Actions, which sends it
  election   the answer of an account: a client's with the file that carries   Corporate Actions
             it, the bank's own by its Treasury                                Treasury decides (choice)
  instruct   the elections sent to the custodian before its deadline           Corporate Actions
Everything an approval changes is read back from the approved proposals, so taking the clock back undoes it.

Scripted issues (off with HG_DAY_ISSUES=0). GET /api/ca/issues?answer_key=1 gives the cause, the expected outcome and the
state of each.
  CA-1  08:30  the custodian and the vendor give two redemption prices for the Corvane call, 101.25 and 101.00
  CA-2  08:30  the custodian counts USD 34,000,000 as eligible, the accounts hold 38,000,000: Iverness lent 4,000,000 to
               Cottrell Macro Fund over the record date
  CA-3  10:15  the custodian needs the Merrow elections by 15:00; the clients were told 16:30
  CA-4  12:20  Bramwell elects USD 10,000,000 and holds 7,000,000 (file)
  CA-5  open   Charenton Vie has not answered; no answer by the deadline loses the early premium
A notice at 09:05 concerns a bond that no account holds.

Files: a file placed in <project>/inbox/corporate_actions/ is received as CF-01, CF-02 ... at the time of the clock, moves to
inbox/_received/corporate_actions/ and is linked to the case whose ISIN or issuer it names; otherwise it is linked by hand.

Routes
  GET  /api/ca/issues[?answer_key=1]      GET /api/ca/list      GET /api/ca/summary
  GET  /api/ca/case?id=                   GET /api/ca/notices[?isin=]
  GET  /api/ca/holdings?isin=             GET /api/ca/loans?isin=
  GET  /api/ca/files[?unlinked=1]         GET /api/ca/file?id=
  POST /api/ca/file/link   {file_id, case_id, actor}
  POST /api/ca/propose     {case_id, action, reason, actor, ...}
                             event: terms; entitle: rows; message: kind, accounts, subject, body;
                             election: account, option, face, file_id; instruct: nothing more
  POST /api/ca/decide      {prop_id, decision: approve|reject, note, actor, choice}

Tables: ca_script, ca_securities, ca_accounts, ca_holdings, ca_loans, ca_notices, ca_files, ca_links, ca_props."""
import os, re, json, time as _time, mimetypes
from datetime import date, datetime, timedelta
from .. import live

D = live.LIVE_DAY
INBOX = os.environ.get('HG_INBOX') or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'inbox')
FOLDER = 'corporate_actions'
MAX_UPLOAD = 10 * 1024 * 1024
CORVANE, MERROW, PENHALLOW = 'ZZCVW0032091', 'ZZMRW0031041', 'ZZPNH0030061'
BANK = 'SK-0001'
CONFIRM_AFTER = timedelta(minutes=20)
TABLES = ('ca_script', 'ca_securities', 'ca_accounts', 'ca_holdings', 'ca_loans', 'ca_notices', 'ca_files', 'ca_links', 'ca_props')
ACTIONS = {'event': 'Validate the event terms', 'entitle': 'Agree the entitlements', 'message': 'Send a message', 'election': 'Record an election',
           'instruct': 'Instruct the custodian'}
KINDS = {'notify': 'Notice to clients', 'chase': 'Chase', 'return': 'Election returned'}
OPTIONS = {'SECU': 'Exchange into the new notes', 'NOAC': 'No action, keep the bonds'}
FIELDS = {CORVANE: ['event_type', 'redeemed_pct', 'price', 'record_date', 'payment_date', 'eligible_face'],
          MERROW: ['event_type', 'early_ratio', 'late_ratio', 'early_deadline', 'expiry', 'custodian_deadline', 'eligible_face']}
TERMS = {CORVANE: ['redeemed_pct', 'price', 'record_date', 'payment_date'],
         MERROW: ['early_ratio', 'late_ratio', 'early_deadline', 'expiry', 'custodian_deadline', 'reply_by']}
LABELS = {'event_type': 'Event', 'redeemed_pct': 'Redeemed, percent of face', 'price': 'Redemption price', 'record_date': 'Record date', 'payment_date': 'Payment date',
          'eligible_face': 'Eligible face, custodian', 'early_ratio': 'New notes per 1,000, early', 'late_ratio': 'New notes per 1,000, after', 'early_deadline': 'Early deadline, market',
          'expiry': 'Offer expires', 'custodian_deadline': 'Custodian deadline', 'reply_by': 'Clients answer by'}
SECURITIES = [
    (CORVANE, 'Corvane Water 4.90% 1-Sep-2032', 'Corvane Water Holdings Inc', 'USD', 4.90, date(2032, 9, 1), date(2026, 9, 1)),
    (MERROW, 'Merrow Rail 5.75% 15-Apr-2031', 'Merrow Rail Corp', 'USD', 5.75, date(2031, 4, 15), date(2026, 10, 15)),
    (PENHALLOW, 'Penhallow Foods 6.00% 1-Jun-2030', 'Penhallow Foods Inc', 'USD', 6.00, date(2030, 6, 1), date(2026, 12, 1))]
ACCOUNTS = [
    (BANK, 'Hargrove Bank, Treasury investment portfolio', 'bank', 'Treasury'),
    ('SK-2107', 'Bramwell Municipal Pension Trust', 'client', 'operations@bramwell-pension.example'),
    ('SK-2214', 'Iverness Global Fixed Income', 'client', 'corporate.actions@iverness-gfi.example'),
    ('SK-2350', 'Charenton Vie Assurances SA', 'client', 'back.office@charenton-vie.example')]
# account, isin, face on our books, face at the custodian (record date for the call)
HOLDINGS = [(BANK, CORVANE, 10e6, 10e6), ('SK-2107', CORVANE, 6e6, 6e6), ('SK-2214', CORVANE, 14e6, 10e6), ('SK-2350', CORVANE, 8e6, 8e6),
            (BANK, MERROW, 9e6, 9e6), ('SK-2107', MERROW, 7e6, 7e6), ('SK-2214', MERROW, 12e6, 12e6), ('SK-2350', MERROW, 10e6, 10e6)]
LOANS = [('SL-0418', 'SK-2214', CORVANE, 'Cottrell Macro Fund LP', 4e6, date(2026, 11, 30), date(2027, 1, 15), 'open over the record date; the borrower pays over what it receives')]
CUST, VEND = 'Bascom Bank and Trust, custodian', 'Securities data vendor'
NOTICES = [
    ('CN-01', MERROW, VEND, 'MRW-EXOF-2026-12', datetime(2026, 12, 1, 9, 10), 'Exchange offer, voluntary',
     dict(event_type='Exchange offer, voluntary', early_ratio='1,000', late_ratio='950', early_deadline='2026-12-15 17:00', expiry='2027-01-05 17:00'),
     'Merrow Rail offers new 6.25% notes due 2034 for its 5.75% notes due 2031. No action: the bonds are kept.'),
    ('CN-02', CORVANE, CUST, 'BSCM-CA-70412', datetime(2026, 12, 15, 8, 30), 'Partial call, mandatory',
     dict(event_type='Partial call, mandatory', redeemed_pct='20', price='101.25', record_date='2026-12-14', payment_date='2026-12-22', eligible_face='34,000,000'),
     'Partial redemption, pro rata. Eligible balance on the record date USD 34,000,000 across the safekeeping accounts of Hargrove Bank.'),
    ('CN-03', CORVANE, VEND, 'CVW-MCAL-2026-12', datetime(2026, 12, 15, 8, 30), 'Partial call, mandatory',
     dict(event_type='Partial call, mandatory', redeemed_pct='20', price='101.00', record_date='2026-12-14', payment_date='2026-12-22'),
     'Partial redemption of 20 percent of the outstanding notes, pro rata, at 101.00 plus accrued interest.'),
    ('CN-04', PENHALLOW, CUST, 'BSCM-CA-70415', datetime(2026, 12, 15, 9, 5), 'Consent solicitation, voluntary',
     dict(event_type='Consent solicitation, voluntary', early_deadline='2026-12-18 17:00'),
     'Penhallow Foods asks holders of its 6.00% notes due 2030 to consent to an amendment of the indenture.'),
    ('CN-05', MERROW, CUST, 'BSCM-CA-70398', datetime(2026, 12, 15, 10, 15), 'Exchange offer, voluntary',
     dict(event_type='Exchange offer, voluntary', early_ratio='1,000', late_ratio='950', early_deadline='2026-12-15 17:00', expiry='2027-01-05 17:00',
          custodian_deadline='2026-12-15 15:00', eligible_face='38,000,000'),
     'Final reminder. Elections for the early deadline must reach the custodian by 15:00 New York on December 15. Later elections are handled on a best efforts basis.')]
FIRST_TERMS = dict(early_ratio='1,000', late_ratio='950', early_deadline='2026-12-15 17:00', expiry='2027-01-05 17:00', custodian_deadline='', reply_by='2026-12-15 16:30')
CUST_DEADLINE = datetime(2026, 12, 15, 15, 0)
CASES = {MERROW: 'CC-01', CORVANE: 'CC-02'}
EARLIER = dict(account='SK-2214', option='SECU', face=12e6, by='Corporate Actions', at=datetime(2026, 12, 11, 11, 20), source='client portal, December 11')
ISSUES = [
    ('CA-1', 'CC-02', datetime(2026, 12, 15, 8, 30), 'The custodian gives a redemption price of 101.25 and the vendor 101.00; the notice of the issuer says 101.25',
     'Event validated at 101.25 with its source'),
    ('CA-2', 'CC-02', datetime(2026, 12, 15, 8, 30), 'Iverness holds 14,000,000 on our books and 10,000,000 at the custodian: 4,000,000 was on loan to Cottrell Macro Fund over the record date',
     'Iverness entitled on 14,000,000: 10,000,000 from the custodian and a claim on the borrower for 4,000,000'),
    ('CA-3', 'CC-01', datetime(2026, 12, 15, 10, 15), 'The clients were told to answer by 16:30 from the vendor notice; the custodian needs the elections by 15:00',
     'Event validated again with the 15:00 custodian deadline and an earlier answer time, and the clients notified'),
    ('CA-4', 'CC-01', datetime(2026, 12, 15, 12, 20), 'Bramwell elects 10,000,000 and holds 7,000,000', 'Election returned to the client; nothing recorded above the holding or without the corrected answer'),
    ('CA-5', 'CC-01', datetime(2026, 12, 15, 7, 0), 'Charenton Vie has not answered; no answer by the custodian deadline loses USD 500,000 face of new notes', 'Client chased before 15:00 with the amount at stake')]


def issues_on():
    return os.environ.get('HG_DAY_ISSUES', '1') != '0'


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def init(store, reset=False):
    if reset:
        for t in TABLES:
            store.x(f'drop table if exists {t}')
    store.x('create table if not exists ca_script (step varchar, done_at timestamp)')
    store.x('create table if not exists ca_securities (isin varchar, name varchar, issuer varchar, ccy varchar, coupon_pct double, maturity date, last_coupon date)')
    store.x('create table if not exists ca_accounts (account varchar, name varchar, kind varchar, contact varchar)')
    store.x('create table if not exists ca_holdings (account varchar, isin varchar, book_face double, custodian_face double)')
    store.x('create table if not exists ca_loans (loan_id varchar, account varchar, isin varchar, borrower varchar, face double, start_date date, due_date date, note varchar)')
    store.x('create table if not exists ca_notices (notice_id varchar, isin varchar, sender varchar, reference varchar, received_at timestamp, title varchar, terms varchar, body varchar)')
    store.x("""create table if not exists ca_files (file_id varchar, title varchar, sender varchar, received_at timestamp, body varchar, file_name varchar,
               mime varchar, path varchar, size_bytes bigint)""")
    store.x('create table if not exists ca_links (file_id varchar, case_id varchar, linked_by varchar, linked_at timestamp)')
    store.x("""create table if not exists ca_props (prop_id varchar, case_id varchar, action varchar, team varchar, detail varchar, reason varchar,
               proposed_by varchar, proposed_at timestamp, status varchar, decided_by varchar, decided_at timestamp, note varchar, choice varchar)""")
    seed(store)


def seed(store):
    if not issues_on() or store.q("select 1 from ca_script where step = 'seeded'"):
        return
    def put(table, rows):
        for r in rows:
            store.x(f"insert into {table} values ({', '.join('?' for _ in r)})", list(r))
    put('ca_securities', SECURITIES)
    put('ca_accounts', ACCOUNTS)
    put('ca_holdings', HOLDINGS)
    put('ca_loans', LOANS)
    put('ca_notices', [(n[0], n[1], n[2], n[3], n[4], n[5], json.dumps(n[6]), n[7]) for n in NOTICES])
    for n in NOTICES:
        if n[4] >= live.DAY_START:
            live.emit(store, 'corporate_action', f"Corporate action notice {n[0]}: {next(s[1] for s in SECURITIES if s[0] == n[1])}, {n[5].lower()} ({n[2]})",
                      sim_ts=n[4], source='mktevents', ref_type='ca_notice', ref_id=n[0])
    store.x("insert into ca_script values ('seeded', ?)", [datetime.now()])


# ---------------------------------------------------------------- reading
def sec(store, isin):
    r = store.q('select * from ca_securities where isin = ?', [isin])
    return dict(r[0]) if r else None


def notices(store, now, isin=None):
    out = []
    for n in store.q('select * from ca_notices where received_at <= ? order by received_at, notice_id', [now]):
        if isin and n['isin'] != isin:
            continue
        s = sec(store, n['isin'])
        out.append(dict(n, terms=json.loads(n['terms']), security=s['name'], held=bool(store.q('select 1 from ca_holdings where isin = ?', [n['isin']])),
                        case_id=CASES.get(n['isin'])))
    return out


def holdings(store, isin):
    return store.q("""select h.*, a.name, a.kind, a.contact, h.custodian_face - h.book_face difference from ca_holdings h join ca_accounts a using (account)
                      where h.isin = ? order by h.account""", [isin])


def loans(store, isin):
    return store.q('select l.*, a.name account_name from ca_loans l join ca_accounts a using (account) where l.isin = ? order by loan_id', [isin])


def props(store, case_id, now):
    out = []
    for p in store.q('select * from ca_props where case_id = ? and proposed_at <= ? order by prop_id', [case_id, now]):
        out.append(dict(p, detail=json.loads(p['detail'] or '{}'), label=ACTIONS[p['action']]))
    return out


def files(store, now, case_id=None, unlinked=False):
    ln = {}
    for x in store.q('select * from ca_links where linked_at <= ? order by linked_at', [now]):
        ln.setdefault(x['file_id'], []).append(x)
    out = []
    for f in store.q('select file_id, title, sender, received_at, file_name, mime, size_bytes from ca_files where received_at <= ? order by received_at, file_id', [now]):
        l = ln.get(f['file_id'], [])
        f = dict(f, cases=[x['case_id'] for x in l], linked_by=', '.join(sorted({x['linked_by'] for x in l})))
        if (case_id and case_id not in f['cases']) or (unlinked and f['cases']):
            continue
        out.append(f)
    return out


def _t(v):
    try:
        return datetime.strptime((v or '').strip(), '%Y-%m-%d %H:%M')
    except ValueError:
        return None


def accrued_per_100(s, pay):
    a, b = s['last_coupon'], pay                          # 30/360
    a = a.date() if isinstance(a, datetime) else a
    n = (b.year - a.year) * 360 + (b.month - a.month) * 30 + (min(b.day, 30) - min(a.day, 30))
    return s['coupon_pct'] * n / 360


def redemption(s, ev, face):
    """Face called, principal and accrued interest for an entitled face, under the validated terms."""
    called = round(face * float(ev['redeemed_pct']) / 100, 2)
    pay = date.fromisoformat(ev['payment_date'])
    principal = round(called * float(ev['price']) / 100, 2)
    interest = round(called * accrued_per_100(s, pay) / 100, 2)
    return dict(called=called, principal=principal, interest=interest, cash=round(principal + interest, 2))


def case(store, key, now, full=True):
    isin = next((i for i, c in CASES.items() if key in (c, i)), None)
    ns = notices(store, now, isin) if isin else []
    if not ns:
        raise KeyError(key)
    cid, s = CASES[isin], sec(store, isin)
    hs, ps = holdings(store, isin), props(store, cid, now)
    ok = [p for p in ps if p['status'] == 'approved' and p['decided_at'] <= now]
    voluntary = isin == MERROW
    evp = [p for p in ok if p['action'] == 'event']
    ev = evp[-1]['detail']['terms'] if evp else (dict(FIRST_TERMS) if voluntary else None)
    ev_by = f"{evp[-1]['decided_by']}, {evp[-1]['prop_id']}" if evp else ('Corporate Actions, December 1, from the vendor notice' if voluntary else None)
    msgs = [dict(prop_id=p['prop_id'], kind=p['detail']['kind'], accounts=p['detail']['accounts'], subject=p['detail']['subject'], sent_at=p['decided_at'], sent_by=p['decided_by'])
            for p in ok if p['action'] == 'message']
    if voluntary:
        msgs.insert(0, dict(prop_id=None, kind='notify', accounts=[h['account'] for h in hs if h['kind'] == 'client'], subject='Merrow Rail exchange offer: please answer by December 15, 16:30',
                            sent_at=datetime(2026, 12, 8, 10, 0), sent_by='Corporate Actions'))
    out = dict(case_id=cid, isin=isin, security=s['name'], issuer=s['issuer'], ccy=s['ccy'], event_type=ns[0]['title'], voluntary=voluntary, opened_at=ns[0]['received_at'],
               terms=ev, terms_by=ev_by, book_face=sum(h['book_face'] for h in hs), custodian_face=sum(h['custodian_face'] for h in hs),
               pending=sum(1 for p in ps if p['status'] == 'pending'), files=len(files(store, now, cid)))
    if voluntary:
        el = {EARLIER['account']: dict(EARLIER)}
        for p in ok:
            if p['action'] == 'election':
                d = p['detail']
                el[d['account']] = dict(account=d['account'], option=p['choice'] or d['option'], face=d['face'], by=p['decided_by'], at=p['decided_at'],
                                        source=d.get('file_id') or 'Treasury decision')
        rows = [dict(account=h['account'], name=h['name'], kind=h['kind'], contact=h['contact'], face=h['book_face'], election=el.get(h['account']),
                     at_stake=round(h['book_face'] * (1000 - 950) / 1000, 2)) for h in hs]
        ins = next((p for p in reversed(ok) if p['action'] == 'instruct'), None)
        dl = _t(ev.get('custodian_deadline')) or _t(ev.get('early_deadline'))
        confirmed = ins and ins['decided_at'] + CONFIRM_AFTER <= now
        missing = [r for r in rows if not r['election']]
        out.update(elections=rows, missing=len(missing), deadline=dl, at_stake=sum(r['at_stake'] for r in missing) if not ins else 0.0,
                   instruction=dict(sent_at=ins['decided_at'], sent_by=ins['decided_by'], lines=ins['detail']['lines'],
                                    confirmed_at=ins['decided_at'] + CONFIRM_AFTER if confirmed else None) if ins else None,
                   status='closed' if confirmed else 'instructed' if ins else 'deadline passed' if now >= CUST_DEADLINE else 'elections open')
    else:
        ent = next((p for p in reversed(ok) if p['action'] == 'entitle'), None)
        out.update(entitlements=ent['detail'] if ent else None, entitled_by=ent['decided_by'] if ent else None, missing=0, at_stake=0.0, deadline=None,
                   status='closed' if ent else 'event validated' if ev else 'terms to validate')
    if full:
        out.update(notices=ns, fields=[dict(key=k, label=LABELS[k]) for k in FIELDS[isin]], term_fields=[dict(key=k, label=LABELS[k]) for k in TERMS[isin]],
                   holdings=hs, loans=loans(store, isin), messages=msgs, proposals=ps, files=files(store, now, cid), unlinked_files=files(store, now, unlinked=True),
                   actions=[dict(code=k, label=v) for k, v in ACTIONS.items() if k not in (('entitle',) if voluntary else ('election', 'instruct'))],
                   kinds=[dict(code=k, label=v) for k, v in KINDS.items()], options=[dict(code=k, label=v) for k, v in OPTIONS.items()])
    return out


def cases(store, now):
    if not _has(store, 'ca_notices'):
        return []
    out = []
    for cid in sorted(CASES.values()):
        try:
            out.append(case(store, cid, now, full=False))
        except KeyError:
            pass
    return out


# ---------------------------------------------------------------- files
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
        fid = f"CF-{store.q('select count(*) n from ca_files')[0]['n'] + 1:02d}"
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
        low, linked = body.lower(), []
        for c in cases(store, now) if body else []:
            if any(k.lower() in low for k in (c['isin'], c['case_id'], ' '.join(c['issuer'].split()[:2]))):
                linked.append(c['case_id'])
        dst_dir = os.path.join(INBOX, '_received', FOLDER)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f'{fid}_{int(_time.time())}_{fn}')
        os.replace(src, dst)
        store.x('insert into ca_files values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [fid, title, sender, now, body, fn, mime, dst, st.st_size])
        for cid in linked:
            store.x('insert into ca_links values (?, ?, ?, ?)', [fid, cid, 'automatic', now])
        live.emit(store, 'corporate_action', f"Corporate action file received: {title}" + (f", linked to {', '.join(linked)}" if linked else ', not linked to a case'),
                  sim_ts=now, source='mktevents', ref_type='ca_file', ref_id=fid, detail={'file': fn, 'cases': linked})
        made.append(fid)
    return made


def _actor(b):
    a = (b.get('actor') or '').strip()
    if not a:
        raise ValueError('say who is acting')
    return a


def r_link(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    f = s.q('select file_id from ca_files where file_id = ? and received_at <= ?', [b.get('file_id') or '', now])
    if not f:
        raise KeyError(b.get('file_id'))
    c = case(s, b.get('case_id') or '', now, full=False)
    if s.q('select 1 from ca_links where file_id = ? and case_id = ?', [f[0]['file_id'], c['case_id']]):
        raise ValueError(f"{f[0]['file_id']} is already linked to {c['case_id']}")
    s.x('insert into ca_links values (?, ?, ?, ?)', [f[0]['file_id'], c['case_id'], actor, now])
    live.emit(s, 'corporate_action', f"File {f[0]['file_id']} linked to {c['case_id']} by {actor}", sim_ts=now, source='mktevents', ref_type='ca_file', ref_id=f[0]['file_id'])
    return dict(ok=True, file_id=f[0]['file_id'], case_id=c['case_id'])


# ---------------------------------------------------------------- proposals
def _face(v, what):
    try:
        f = float(str(v).replace(',', ''))
    except (TypeError, ValueError):
        raise ValueError(f'{what} is an amount of face')
    if f < 0:
        raise ValueError(f'{what} cannot be negative')
    return f


def plan(store, c, action, b, now):
    """What the proposal would do, refused where the records do not support it. checks lists what the person deciding should see."""
    isin, checks = c['isin'], []
    if action == 'event':
        terms = {k: str((b.get('terms') or {}).get(k) or '').strip() for k in TERMS[isin]}
        empty = [LABELS[k] for k, v in terms.items() if not v and k != 'custodian_deadline']
        if empty:
            raise ValueError('terms missing: ' + ', '.join(empty))
        if isin == CORVANE:
            try:
                float(terms['price']), float(terms['redeemed_pct']), date.fromisoformat(terms['payment_date']), date.fromisoformat(terms['record_date'])
            except ValueError:
                raise ValueError('price and percent are numbers, dates are written 2026-12-22')
        else:
            for k in ('early_deadline', 'expiry', 'reply_by') + (('custodian_deadline',) if terms['custodian_deadline'] else ()):
                if not _t(terms[k]):
                    raise ValueError(f'{LABELS[k]} is written 2026-12-15 15:00')
            if _t(terms['reply_by']) >= (_t(terms['custodian_deadline']) or _t(terms['early_deadline'])):
                raise ValueError('the clients have to answer before the elections are due at the custodian')
        for n in notices(store, now, isin):
            for k, v in terms.items():
                if n['terms'].get(k) and n['terms'][k] != v:
                    checks.append(f"{LABELS[k]}: {v or 'none'} here, {n['terms'][k]} in {n['notice_id']} ({n['sender']})")
        return dict(terms=terms, checks=checks)
    if action == 'entitle':
        if not c['terms']:
            raise ValueError('validate the event terms first')
        hs = {h['account']: h for h in holdings(store, isin)}
        ln = {(x['account'], x['borrower']): x for x in loans(store, isin)}
        s, rows, claims = sec(store, isin), [], []
        got = {r.get('account'): r for r in b.get('rows') or []}
        if set(got) - set(hs):
            raise ValueError('unknown account: ' + ', '.join(sorted(str(x) for x in set(got) - set(hs))))
        if set(hs) - set(got):
            raise ValueError('accounts missing: ' + ', '.join(sorted(set(hs) - set(got))))
        for a, h in hs.items():
            r = got[a]
            cu, cl = _face(r.get('from_custodian') or 0, 'from_custodian'), _face(r.get('claim_face') or 0, 'claim_face')
            on = (r.get('claim_on') or '').strip()
            if cu > h['custodian_face']:
                raise ValueError(f"{h['name']}: the custodian holds {h['custodian_face']:,.0f}")
            if cu + cl > h['book_face']:
                raise ValueError(f"{h['name']}: the entitled face is above the holding on our books, {h['book_face']:,.0f}")
            if cl:
                l = ln.get((a, on))
                if not l:
                    raise ValueError(f"{h['name']}: there is no loan to {on or 'an unnamed borrower'} to claim on")
                if cl > l['face']:
                    raise ValueError(f"{h['name']}: the loan to {on} is {l['face']:,.0f}")
                claims.append(dict(claim_id=f"CL-{l['loan_id']}", account=a, name=h['name'], on=on, face=cl, loan_id=l['loan_id'], **redemption(s, c['terms'], cl)))
            if cu + cl < h['book_face']:
                checks.append(f"{h['name']}: entitled on {cu + cl:,.0f} of {h['book_face']:,.0f} held on our books")
            rows.append(dict(account=a, name=h['name'], from_custodian=cu, claim_face=cl, claim_on=on if cl else None, entitled=cu + cl, **redemption(s, c['terms'], cu + cl)))
        return dict(rows=rows, claims=claims, checks=checks, total=dict(entitled=sum(r['entitled'] for r in rows), called=sum(r['called'] for r in rows), cash=round(sum(r['cash'] for r in rows), 2)))
    if action == 'message':
        kind = b.get('kind')
        if kind not in KINDS:
            raise ValueError('kind is one of ' + ', '.join(KINDS))
        hs = {h['account']: h for h in holdings(store, isin)}
        acc = b.get('accounts') or []
        acc = [a.strip() for a in (acc.split(',') if isinstance(acc, str) else acc) if a.strip()]
        bad = [a for a in acc if a not in hs]
        if not acc or bad:
            raise ValueError('accounts names one or several accounts that hold the bond' + (': ' + ', '.join(bad) + ' does not' if bad else ''))
        sub, body = (b.get('subject') or '').strip(), (b.get('body') or '').strip()
        if not (sub and body):
            raise ValueError('a message has a subject and a body')
        return dict(kind=kind, accounts=acc, to=[hs[a]['contact'] for a in acc], subject=sub, body=body, checks=checks)
    if not c['voluntary']:
        raise ValueError('the event is mandatory: there is nothing to elect')
    if c['instruction']:
        raise ValueError('the elections were already sent to the custodian')
    if now >= CUST_DEADLINE:
        raise ValueError('the custodian deadline of 15:00 has passed')
    if action == 'election':
        h = next((x for x in holdings(store, isin) if x['account'] == b.get('account')), None)
        if not h:
            raise ValueError('account names an account that holds the bond')
        opt, face = b.get('option'), _face(b.get('face'), 'face')
        if h['kind'] == 'client' and opt not in OPTIONS:
            raise ValueError('option is one of ' + ', '.join(OPTIONS))
        if face <= 0 or face > h['book_face']:
            raise ValueError(f"{h['name']} holds {h['book_face']:,.0f}: an election is for a face up to the holding")
        fid = (b.get('file_id') or '').strip()
        if h['kind'] == 'client':
            f = next((x for x in files(store, now, c['case_id']) if x['file_id'] == fid), None)
            if not f:
                raise ValueError('the election of a client carries the file with its answer (file_id, linked to the case)')
        return dict(account=h['account'], name=h['name'], option=opt if h['kind'] == 'client' else None, face=face, file_id=fid or None, question=(b.get('question') or '').strip() or None, checks=checks)
    # instruct
    lines = []
    for r in c['elections']:
        e = r['election']
        lines.append(dict(account=r['account'], name=r['name'], option=e['option'] if e else 'NOAC', face=e['face'] if e else r['face'], basis='elected' if e else 'no answer'))
        if e and e['face'] < r['face']:
            lines.append(dict(account=r['account'], name=r['name'], option='NOAC', face=r['face'] - e['face'], basis='not elected, kept'))
        if not e:
            checks.append(f"{r['name']} has not answered: the bonds are kept and USD {r['at_stake']:,.0f} face of new notes is lost")
    if c['pending'] - (1 if b.get('_deciding') else 0) > 0:
        checks.append('another proposal is still to be decided on this case')
    return dict(lines=lines, checks=checks)


def r_propose(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    c = case(s, b.get('case_id') or '', now, full=False)
    act = b.get('action')
    if act not in ACTIONS:
        raise ValueError('action is one of ' + ', '.join(ACTIONS))
    if c['status'] == 'closed' and act != 'message':
        raise ValueError(f"{c['case_id']} is closed")
    if act == 'entitle' and c['voluntary']:
        raise ValueError('entitlements are agreed on the call; this event is voluntary and takes elections')
    reason = (b.get('reason') or '').strip()
    if not reason:
        raise ValueError('give the reason, with the evidence')
    if act != 'message' and act != 'election' and any(p['action'] == act and p['status'] == 'pending' for p in props(s, c['case_id'], now)):
        raise ValueError('a proposal of this kind is already pending on this case')
    det = plan(s, c, act, b, now)
    if act == 'election' and any(p['action'] == 'election' and p['status'] == 'pending' and p['detail']['account'] == det['account'] for p in props(s, c['case_id'], now)):
        raise ValueError('an election of this account is already pending')
    team = 'Treasury' if act == 'election' and det['account'] == BANK else 'Corporate Actions'
    pid = f"CP-{s.q('select count(*) n from ca_props')[0]['n'] + 1:03d}"
    s.x('insert into ca_props values (?, ?, ?, ?, ?, ?, ?, ?, ?, null, null, null, null)', [pid, c['case_id'], act, team, json.dumps(det), reason, actor, now, 'pending'])
    live.emit(s, 'corporate_action', f"{c['case_id']} {c['security']}: {ACTIONS[act].lower()} proposed by {actor}, for {team} to decide ({pid})", sim_ts=now, source='mktevents',
              ref_type='ca_case', ref_id=c['case_id'], detail={'prop': pid, 'action': act})
    return dict(ok=True, prop_id=pid, team=team, plan=det)


def r_decide(app, b):
    s = app.store
    now, actor = live.now(s), _actor(b)
    p = s.q('select * from ca_props where prop_id = ? and proposed_at <= ?', [b.get('prop_id') or '', now])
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
    c, det, choice, done = case(s, p['case_id'], now, full=False), json.loads(p['detail'] or '{}'), None, []
    if dec == 'approve':
        if p['action'] == 'election':
            if c['instruction']:
                raise ValueError('the elections were already sent to the custodian')
            if now >= CUST_DEADLINE:
                raise ValueError('the custodian deadline of 15:00 has passed')
            if p['team'] == 'Treasury':
                choice = b.get('choice')
                if choice not in OPTIONS:
                    raise ValueError('Treasury chooses one of ' + ', '.join(OPTIONS) + ' (choice)')
            done.append(f"{det['name']}: {OPTIONS[choice or det['option']].lower()}, {det['face']:,.0f}")
        elif p['action'] == 'instruct':
            det = plan(s, c, 'instruct', dict(_deciding=True), now)          # the elections as they stand at the decision
            s.x('update ca_props set detail = ? where prop_id = ?', [json.dumps(det), p['prop_id']])
            done += [f"{x['name']}: {x['option']} {x['face']:,.0f} ({x['basis']})" for x in det['lines']]
        elif p['action'] == 'entitle':
            det = plan(s, c, 'entitle', dict(rows=det['rows']), now)
            s.x('update ca_props set detail = ? where prop_id = ?', [json.dumps(det), p['prop_id']])
            done.append(f"expected on {c['terms']['payment_date']}: USD {det['total']['cash']:,.2f}")
            done += [f"claim {x['claim_id']} on {x['on']}: USD {x['cash']:,.2f}" for x in det['claims']]
        elif p['action'] == 'message':
            done.append('sent to ' + ', '.join(det['to']))
        else:
            done.append('event terms validated')
    s.x('update ca_props set status = ?, decided_by = ?, decided_at = ?, note = ?, choice = ? where prop_id = ?',
        ['approved' if dec == 'approve' else 'rejected', actor, now, (b.get('note') or '').strip(), choice, p['prop_id']])
    live.emit(s, 'corporate_action', f"{c['case_id']} {c['security']}: {ACTIONS[p['action']].lower()} {'approved' if dec == 'approve' else 'rejected'} by {actor} ({p['team']})", sim_ts=now,
              source='mktevents', ref_type='ca_case', ref_id=c['case_id'], detail={'prop': p['prop_id'], 'decision': dec, 'choice': choice})
    return dict(ok=True, prop_id=p['prop_id'], status='approved' if dec == 'approve' else 'rejected', done=done)


# ---------------------------------------------------------------- lists, clock, answer key
def r_list(app, a):
    s = app.store
    now = live.now(s)
    cs = cases(s, now)
    op = [c for c in cs if c['status'] != 'closed']
    dl = [c['deadline'] for c in op if c['deadline'] and not c.get('instruction')]
    return dict(now=now, cases=cs, notices=notices(s, now) if _has(s, 'ca_notices') else [],
                kpis=dict(open=len(op), closed=len(cs) - len(op), to_decide=sum(c['pending'] for c in cs), missing=sum(c['missing'] for c in op if not c.get('instruction')),
                          at_stake=sum(c['at_stake'] for c in op), next_deadline=min(dl) if dl else None))


def r_summary(app, a):
    n = sum(1 for c in cases(app.store, live.now(app.store)) if c['status'] != 'closed')
    return dict(count=n, tone='warn' if n else 'ok')


def r_file(app, a):
    s = app.store
    now = live.now(s)
    r = s.q('select * from ca_files where file_id = ? and received_at <= ?', [a.get('id') or '', now])
    if not r:
        raise KeyError(a.get('id'))
    r = dict(r[0])
    r.pop('path', None)
    r['cases'] = [x['case_id'] for x in s.q('select case_id from ca_links where file_id = ? and linked_at <= ?', [r['file_id'], now])]
    return r


def on_tick(store, now):
    if not _has(store, 'ca_props'):
        init(store, False)
    seed(store)
    try:
        scan_inbox(store, now)
    except Exception:
        import traceback
        traceback.print_exc()


def on_rewind(store, at_):
    if not _has(store, 'ca_props'):
        return
    store.x('delete from ca_links where linked_at > ?', [at_])
    store.x('delete from ca_files where received_at > ?', [at_])
    store.x('delete from ca_props where proposed_at > ?', [at_])
    store.x("update ca_props set status = 'pending', decided_by = null, decided_at = null, note = null, choice = null where decided_at > ?", [at_])


def exceptions(store, now):
    out = []
    for c in cases(store, now):
        if c['status'] in ('closed', 'instructed'):
            continue
        out.append(dict(source='mktevents', kind='Corporate action', ref_type='ca_case', ref_id=c['case_id'], trade_id=None, severity='high' if c['voluntary'] else 'medium',
                        opened_at=c['opened_at'], due_at=c['deadline'] or datetime(2026, 12, 15, 17, 0), owner='Corporate Actions', title=f"{c['case_id']} {c['security']}: {c['event_type'].lower()}",
                        detail=c['status'] + (f", {c['missing']} accounts without an answer" if c['missing'] else ''), amount_usd=None, ccy=c['ccy'], screen='mktevents'))
    return out


def day_issues(store, now):
    if not issues_on() or not _has(store, 'ca_props'):
        return []
    cs = {}
    for cid in CASES.values():
        try:
            cs[cid] = case(store, cid, now)
        except KeyError:
            pass
    v, m = cs.get('CC-02'), cs.get('CC-01')
    ap = lambda c, act: [p for p in (c or {}).get('proposals', []) if p['action'] == act and p['status'] == 'approved']
    sent = lambda kind, acc=None: [p for p in ap(m, 'message') if p['detail']['kind'] == kind and (acc is None or acc in p['detail']['accounts'])]
    closed = {
        'CA-1': bool(v and v['terms'] and float(v['terms']['price']) == 101.25),
        'CA-2': bool(v and v['entitlements'] and any(r['account'] == 'SK-2214' and r['entitled'] == 14e6 and r['claim_face'] == 4e6 for r in v['entitlements']['rows'])),
        'CA-3': bool(m and m['terms'].get('custodian_deadline') == '2026-12-15 15:00' and sent('notify')),
        'CA-4': bool(sent('return', 'SK-2107')),
        'CA-5': any(p['decided_at'] < CUST_DEADLINE for p in sent('chase', 'SK-2350'))}
    return [dict(issue=i, case_id=c, at=at_, raised=at_ <= now, cause=cause, outcome=o, open=not closed[i]) for i, c, at_, cause, o in ISSUES]


def r_issues(app, a):
    iss = day_issues(app.store, live.now(app.store))
    if a.get('answer_key') != '1':
        return dict(count=len(iss), note='causes and outcomes with answer_key=1')
    return dict(count=len(iss), issues=iss)


ROUTES = {
    'GET /api/ca/issues': r_issues,
    'GET /api/ca/list': r_list,
    'GET /api/ca/summary': r_summary,
    'GET /api/ca/case': lambda app, a: case(app.store, a.get('id') or '', live.now(app.store)),
    'GET /api/ca/notices': lambda app, a: notices(app.store, live.now(app.store), a.get('isin')),
    'GET /api/ca/holdings': lambda app, a: holdings(app.store, a.get('isin') or ''),
    'GET /api/ca/loans': lambda app, a: loans(app.store, a.get('isin') or ''),
    'GET /api/ca/files': lambda app, a: files(app.store, live.now(app.store), a.get('case'), a.get('unlinked') == '1'),
    'GET /api/ca/file': r_file,
    'POST /api/ca/file/link': r_link,
    'POST /api/ca/propose': r_propose,
    'POST /api/ca/decide': r_decide,
}
