"""Client inquiries mailbox (stream C): emails from clients and counterparties that arrive during the live day.

About a dozen emails are generated deterministically at init from the real trades (payment status, confirmation queries,
settlement instruction questions, statement requests, a swap reset query, a margin call query), each linked to trades and
messages, in inquiries_mail. Each arrives at its received_at time: the mailbox shows it once the clock passes it, and an
'inquiry' event is scheduled so the screens flash. Status new, in progress, answered. A reply is stored in inquiries_reply
(no email is sent). GET /api/inquiries/suggest drafts a factual reply from the data at the clock. An email not answered by
its due time (2 hours for payments and instructions, 4 hours otherwise) is an exception for Client service."""
import json
from datetime import date, datetime, timedelta, time
from .. import live
from ..operations.calendar import as_date, as_dt

LIVE = live.LIVE_DAY
OWNER = 'Client service'
SLA = {'Payment status': 120, 'Settlement instructions': 120, 'Confirmation query': 240, 'Statement request': 240,
       'Rate reset query': 240, 'Margin call query': 120}


def _slug(name):
    w = [x for x in ''.join(c if c.isalnum() or c == ' ' else ' ' for c in (name or '')).lower().split() if x not in ('inc', 'ltd', 'lp', 'llp', 'plc', 'se', 'ag', 'n', 'a')]
    return '-'.join(w[:2]) + '.example'


def _amt(ccy, v):
    return f"{ccy} {abs(v or 0):,.2f}"


def _d(v):
    d = as_date(v)
    return d.strftime('%d %b %Y').lstrip('0') if d else ''


PEOPLE = ['Priya Halvorsen', 'Tomas Lindqvist', 'Marguerite Okonjo', 'Declan Ferris', 'Ines Barraclough', 'Rafael Quennell',
          'Saskia Morland', 'Oliver Penhaligon', 'Leona Achterberg', 'Henrik Salomé', 'Nadia Courtenay', 'Callum Iversen']
TEAM = ['A. Moreland', 'J. Okafor', 'S. Brandt', 'L. Whitcombe']


def _generate(store):
    """The day's mail, built from the trades and messages. Returns rows for inquiries_mail."""
    BASE = "coalesce(t.source, '') <> 'live feed'"      # only the base trades, so the mail is the same with or without the feed
    T = {r['trade_id']: r for r in store.q(f"select t.*, c.type ctype from trades t left join ref_counterparties c on c.cpty_id = t.cpty_id where {BASE}")}
    pays = store.q(f'select p.*, t.cpty_id, t.cpty_name from payments p join trades t using (trade_id) where {BASE} order by value_date, trade_id, ccy')
    mail = []

    def add(hhmm, t, cat, subject, body, trades, msgs, sender_role='operations'):
        if not t:
            return
        i = len(mail)
        hh, mm = map(int, hhmm.split(':'))
        rec = datetime.combine(LIVE, time(hh, mm))
        name = PEOPLE[i % len(PEOPLE)]
        dom = _slug(t['cpty_name'])
        mail.append(dict(mail_id=f'IN{LIVE:%y%m%d}{i + 1:03d}', received_at=rec, from_name=f"{name}, {t['cpty_name']}",
                         from_addr=f"{sender_role}@{dom}", cpty_id=t['cpty_id'], cpty_name=t['cpty_name'], category=cat, subject=subject,
                         body=body.strip(), trade_ids=json.dumps(trades), msg_ids=json.dumps([m for m in msgs if m]),
                         due_at=rec + timedelta(minutes=SLA.get(cat, 240)), status='new', assignee=None, status_at=None))
    # 1-2 payment status: what Hargrove pays today
    today_out = [p for p in pays if as_date(p['value_date']) == LIVE and p['direction'] == 'Pay']
    for hhmm, p in zip(('07:18', '10:25'), today_out[:2]):
        t = T.get(p['trade_id'])
        add(hhmm, t, 'Payment status', f"Payment status {p['trade_id']}, value {_d(p['value_date'])}",
            f"""Hello,

We are due to receive {_amt(p['ccy'], p['amount'])} from you today, value {_d(p['value_date'])}, under trade {p['trade_id']}
({t['product']}). Could you confirm the payment has been released and send us the UETR so we can trace it with our custodian?

Kind regards""", [p['trade_id']], [p['msg_id']], 'settlements')
    # 3 confirmation request for today's swap with a corporate
    irs = next((t for t in T.values() if as_date(t['trade_date']) == LIVE and t['product_id'] == 'rates-irs'), None)
    if irs:
        cm = store.q("select msg_id from messages where trade_id = ? and event = 'confirmation' order by sent_at", [irs['trade_id']])
        bh, bm = map(int, irs['trade_time'].split(':'))
        at = min(bh * 60 + bm + 47, 17 * 60 + 50)
        add(f'{at // 60:02d}:{at % 60:02d}', irs, 'Confirmation query', f"Confirmation for today's swap {irs['trade_id']}",
            f"""Hello,

Our treasury executed a {irs['instrument']} with you at {irs['trade_time']} today, notional {_amt(irs['ccy'], irs['notional'])},
fixed rate {irs['rate']}%. We have not yet seen the long-form confirmation. Can you tell us when it was sent and to which address?

Thank you""", [irs['trade_id']], [m['msg_id'] for m in cm][:2], 'treasury')
    # 4 SSI question on an upcoming repo maturity
    rp = store.q(f"""select f.*, t.cpty_name from flows f join trades t using (trade_id) where f.kind = 'repo' and f.pay_date > ? and {BASE}
                    order by f.pay_date limit 1""", [LIVE])
    if rp:
        r = rp[0]
        t = T.get(r['trade_id'])
        add('08:35', t, 'Settlement instructions', f"Settlement instructions for repo maturity {r['trade_id']}",
            f"""Good morning,

Ahead of the closing leg of repo {r['trade_id']} on {_d(r['pay_date'])} ({_amt(r['ccy'], r['amount'])}), please confirm the
{r['ccy']} account and agent you hold for us. We want to make sure the cash returns to our custody account.

Best regards""", [r['trade_id']], [], 'collateral')
    # 5 statement request: counterparty with the most live trades among pensions or funds
    cnt = store.q(f"""select t.cpty_id, any_value(t.cpty_name) n, count(*) k from trades t join ref_counterparties c on c.cpty_id = t.cpty_id
                     where c.type in ('pension', 'fund', 'insurer') and t.trade_date < ? and {BASE} group by 1 order by k desc, 1 limit 2""", [LIVE])
    for hhmm, c in zip(('09:10', '15:35'), cnt):
        ids = [r['trade_id'] for r in store.q("select trade_id from trades where cpty_id = ? and trade_date < ? and status_at_obs = 'Live' order by trade_date", [c['cpty_id'], LIVE])]
        t = T.get(ids[0])
        add(hhmm, t, 'Statement request', f"Statement of open trades as of {_d(LIVE - timedelta(days=1))}",
            f"""Dear team,

For our month-end reconciliation, could you send a statement of all open trades between {c['n']} and Hargrove Bank as of
close {_d(LIVE - timedelta(days=1))}, with notionals, maturities and your mark-to-market? Our records show {len(ids)} trades.

Many thanks""", ids, [], 'reconciliations')
    # 6 SSI change notice (call-back required)
    fw = store.q(f"""select f.*, t.cpty_name from flows f join trades t using (trade_id) where f.kind = 'principal' and f.leg = 'far'
                    and f.pay_date > ? and f.amount < 0 and {BASE} order by f.pay_date limit 1""", [LIVE])
    if fw:
        r = fw[0]
        t = T.get(r['trade_id'])
        add('11:05', t, 'Settlement instructions', f"Change of {r['ccy']} settlement instructions",
            f"""Hello,

Please note that from today our {r['ccy']} payments should go to our new account. The first payment concerned is the far leg of
{r['trade_id']} on {_d(r['pay_date'])}. Please update your records and confirm. Details follow in a separate secure message.

Regards""", [r['trade_id']], [], 'treasury')
    # 7 rate reset query on a term-rate swap
    tr = store.q(f"""select f.*, t.cpty_name from flows f join trades t using (trade_id) join ref_counterparties c on c.cpty_id = t.cpty_id
                    where f.kind = 'term' and f.pay_date > ? and c.type <> 'CCP' and {BASE} order by f.pay_date limit 1""", [LIVE])
    if tr:
        r = tr[0]
        t = T.get(r['trade_id'])
        add('09:47', t, 'Rate reset query', f"Reset and amount due on {r['trade_id']}",
            f"""Hello,

Could you send us the {r['index']} reset for the current period of swap {r['trade_id']} ({_d(r['period_start'])} to {_d(r['period_end'])})
and the floating amount due on {_d(r['pay_date'])}? We need it for our cash forecast.

Thanks""", [r['trade_id']], [], 'treasury')
    # 8 margin call query on today's call
    mc = store.q(f"""select * from messages where event = 'margin call' and cast(sent_at as date) = ? and step = 'Margin call issued'
                     order by sent_at limit 1""", [LIVE])
    if mc:
        m = mc[0]
        cp = m['sender'] if m['sender'] != 'Hargrove Bank, N.A.' else m['receiver']
        t = next((x for x in T.values() if x['cpty_name'] == cp), None)
        add('10:02', t, 'Margin call query', f"Margin call of {_d(m['sent_at'])}",
            f"""Hello,

Following our margin call this morning for {_amt(m['ccy'], m['amount'])} under the CSA, could you confirm the amount you agree and
the expected settlement time? Our collateral system still shows the call as open.

Regards""", [], [m['msg_id']], 'collateral')
    # 9 confirmation query on an FX swap far leg
    sw = store.q(f"""select t.trade_id from trades t join ref_counterparties c on c.cpty_id = t.cpty_id where t.product_id = 'fx-swap'
                    and t.maturity > ? and {BASE} and c.type in ('fund', 'asset manager', 'hedge fund') order by t.trade_date limit 1""", [LIVE])
    if sw:
        t = T.get(sw[0]['trade_id'])
        cm = store.q("select msg_id from messages where trade_id = ? and event = 'confirmation' order by sent_at", [t['trade_id']])
        add('11:40', t, 'Confirmation query', f"Far leg terms {t['trade_id']}",
            f"""Hello,

Our affirmation platform shows the near leg of {t['trade_id']} but we cannot find the far leg details. Could you confirm the far
rate, the amounts and the value date {_d(t['maturity'])}?

Thank you""", [t['trade_id']], [m['msg_id'] for m in cm], 'operations')
    # 10 payment not received on a past settlement (corporate)
    past = [p for p in pays if as_date(p['value_date']) < LIVE and p['direction'] == 'Pay' and (T.get(p['trade_id']) or {}).get('ctype') == 'corporate']
    if past:
        p = past[-1]
        t = T.get(p['trade_id'])
        add('14:20', t, 'Payment status', f"Missing payment {p['trade_id']}",
            f"""Hello,

Our bank statement does not show your payment of {_amt(p['ccy'], p['amount'])} for {p['trade_id']}, value {_d(p['value_date'])}.
Could you check on your side and send proof of payment?

Regards""", [p['trade_id']], [p['msg_id']], 'treasury')
    # 11 repo repurchase amount
    rp2 = store.q(f"""select f.*, t.cpty_name from flows f join trades t using (trade_id) where f.kind = 'repo' and f.pay_date > ? and {BASE}
                     order by f.pay_date desc limit 1""", [LIVE])
    if rp2:
        r = rp2[0]
        t = T.get(r['trade_id'])
        add('16:45', t, 'Settlement instructions', f"Repurchase amount {r['trade_id']}",
            f"""Hello,

Please confirm the repurchase amount and the settlement instruction for the closing leg of {r['trade_id']} on {_d(r['pay_date'])}.

Best regards""", [r['trade_id']], [], 'collateral')
    # 12 confirmation copy for a bond trade
    bd = store.q(f"""select t.trade_id from trades t where t.family = 'Bonds' and t.trade_date < ? and {BASE} order by t.trade_date desc limit 1""", [LIVE])
    if bd:
        t = T.get(bd[0]['trade_id'])
        cm = store.q("select msg_id from messages where trade_id = ? and event = 'confirmation' order by sent_at", [t['trade_id']])
        add('17:30', t, 'Confirmation query', f"Copy of confirmation {t['trade_id']}",
            f"""Hello,

Our auditors ask for a copy of the confirmation of {t['trade_id']} ({t['instrument']}, {_amt(t['ccy'], t['notional'])} face, traded {_d(t['trade_date'])}).
Could you send it again?

Thank you""", [t['trade_id']], [m['msg_id'] for m in cm][:2], 'operations')
    mail.sort(key=lambda m: m['received_at'])
    for i, m in enumerate(mail):
        m['mail_id'] = f'IN{LIVE:%y%m%d}{i + 1:03d}'
    return mail


COLS = ['mail_id', 'received_at', 'from_name', 'from_addr', 'cpty_id', 'cpty_name', 'category', 'subject', 'body', 'trade_ids',
        'msg_ids', 'due_at', 'status', 'assignee', 'status_at']


def init(store, reset):
    if reset:
        for t in ('inquiries_mail', 'inquiries_reply'):
            store.x(f'drop table if exists {t}')
    exists = store.q("select count(*) n from information_schema.tables where table_name = 'inquiries_mail'")[0]['n']
    store.x("""create table if not exists inquiries_mail (mail_id varchar, received_at timestamp, from_name varchar, from_addr varchar,
               cpty_id varchar, cpty_name varchar, category varchar, subject varchar, body varchar, trade_ids varchar, msg_ids varchar,
               due_at timestamp, status varchar, assignee varchar, status_at timestamp)""")
    store.x('create table if not exists inquiries_reply (mail_id varchar, ts timestamp, author varchar, body varchar)')
    if exists and not reset:
        return
    if store.q('select count(*) n from inquiries_mail')[0]['n']:
        return
    mail = _generate(store)
    store.xmany(f"insert into inquiries_mail values ({','.join('?' * len(COLS))})", [[m[c] for c in COLS] for m in mail])
    for m in mail:
        live.emit(store, 'inquiry', f"Email from {m['cpty_name']}: {m['subject']}", sim_ts=m['received_at'], source='inquiries',
                  ref_type='inquiry', ref_id=m['mail_id'], trade_id=(json.loads(m['trade_ids']) or [None])[0],
                  detail={'category': m['category'], 'from': m['from_addr']})


_state = {'last': None}


def on_tick(store, now):
    last = _state['last']
    if last and now < last - timedelta(minutes=1):          # back to 07:00: replies made later are undone
        store.x('delete from inquiries_reply where ts > ?', [now])
        store.x("update inquiries_mail set status = 'new', assignee = null, status_at = null where status_at > ?", [now])
        store.x("delete from events where source = 'inquiries' and kind <> 'inquiry' and sim_ts > ?", [now])
    _state['last'] = now


def _visible(store, now):
    rows = store.q('select * from inquiries_mail where received_at <= ? order by received_at desc', [now])
    reps = {}
    for r in store.q('select * from inquiries_reply where ts <= ? order by ts', [now]):
        reps.setdefault(r['mail_id'], []).append(r)
    for r in rows:
        r['trade_ids'] = json.loads(r['trade_ids'] or '[]')
        r['msg_ids'] = json.loads(r['msg_ids'] or '[]')
        r['replies'] = reps.get(r['mail_id'], [])
        r['overdue'] = r['status'] != 'answered' and now > r['due_at']
        r['age_min'] = int((now - r['received_at']).total_seconds() // 60)
    return rows


def exceptions(store, now):
    out = []
    for r in _visible(store, now):
        if r['overdue']:
            out.append(dict(source='inquiries', kind='inquiry_overdue', ref_type='inquiry', ref_id=r['mail_id'],
                            trade_id=r['trade_ids'][0] if r['trade_ids'] else None, severity='medium', opened_at=r['due_at'],
                            due_at=r['due_at'], owner=OWNER, title=f"Client email not answered: {r['subject']}",
                            detail=f"From {r['from_name']} at {r['received_at']:%H:%M}, {r['category'].lower()}, due {r['due_at']:%H:%M}",
                            amount_usd=None, ccy=None))
    return out


def r_list(app, a):
    now = live.now(app.store)
    rows = _visible(app.store, now)
    allrows = rows
    for k in ('status', 'category'):
        if a.get(k):
            rows = [r for r in rows if r[k] == a[k]]
    q = (a.get('q') or '').lower()
    if q:
        rows = [r for r in rows if q in ' '.join([r['subject'], r['from_name'], r['body'], ' '.join(r['trade_ids'])]).lower()]
    for r in rows:
        r['preview'] = ' '.join(r['body'].split())[:140]
    nxt = app.store.q('select received_at from inquiries_mail where received_at > ? order by received_at limit 1', [now])
    k = dict(received=len(allrows), new=sum(r['status'] == 'new' for r in allrows), in_progress=sum(r['status'] == 'in progress' for r in allrows),
             answered=sum(r['status'] == 'answered' for r in allrows), overdue=sum(r['overdue'] for r in allrows),
             expected=app.store.q('select count(*) n from inquiries_mail')[0]['n'], next_at=nxt[0]['received_at'] if nxt else None)
    return dict(now=now, rows=rows, kpis=k, categories=sorted(SLA), team=TEAM)


def r_item(app, a):
    now = live.now(app.store)
    r = next((x for x in _visible(app.store, now) if x['mail_id'] == a.get('id')), None)
    if not r:
        raise KeyError(a.get('id'))
    if r['trade_ids']:
        ph = ','.join('?' * len(r['trade_ids']))
        r['trades'] = app.store.q(f'select trade_id, product, instrument, ccy, notional, trade_date, maturity from trades where trade_id in ({ph})', r['trade_ids'])
    if r['msg_ids']:
        ph = ','.join('?' * len(r['msg_ids']))
        r['messages'] = app.store.q(f"select msg_id, msg_type, step, sent_at, status, {live.vis_ts('sent_at')} as visible from messages where msg_id in ({ph})",
                                    [now] + r['msg_ids'])
    return r


def _suggest(store, r, now):
    """A factual draft from the data at the clock."""
    lines = [f"Dear {r['from_name'].split(',')[0].split()[0]},", '']
    tids = r['trade_ids']
    cat = r['category']
    if cat == 'Payment status':
        for p in store.q(f"select p.*, m.sent_at from payments p left join messages m on m.msg_id = p.msg_id where p.trade_id in ({','.join('?' * len(tids))}) and p.direction = 'Pay'", tids):
            if p['sent_at'] is not None and as_dt(p['sent_at']) <= now:
                lines.append(f"Our payment of {_amt(p['ccy'], p['amount'])} for {p['trade_id']}, value {_d(p['value_date'])}, was released on "
                             f"{as_dt(p['sent_at']):%d %b at %H:%M} via {p['rail']}. UETR {p['uetr']}.")
            else:
                lines.append(f"Our payment of {_amt(p['ccy'], p['amount'])} for {p['trade_id']}, value {_d(p['value_date'])}, is scheduled and has not "
                             f"been released yet. We will send you the UETR as soon as it goes.")
    elif cat == 'Confirmation query':
        for c in store.q(f"select * from confirmations where trade_id in ({','.join('?' * len(tids))})", tids):
            sent = as_dt(c['sent_at'])
            if sent and sent <= now:
                lines.append(f"The confirmation of {c['trade_id']} was sent on {sent:%d %b at %H:%M} by {c['method']}; status "
                             f"{(c['status'] or '').lower() if (as_dt(c['matched_at']) or now + timedelta(days=1)) <= now else 'sent, awaiting your match'}.")
            else:
                lines.append(f"The confirmation of {c['trade_id']} is being prepared and will follow today by {c['method']}.")
        t = store.q(f"select * from trades where trade_id in ({','.join('?' * len(tids))})", tids)
        for x in t:
            if x['product_id'] == 'fx-swap':
                lines.append(f"Far leg: value {_d(x['maturity'])}, rate {x['rate']}, {_amt(x['ccy'], x['notional'])} against {x['ccy2']}.")
    elif cat == 'Settlement instructions':
        ccys = {f['ccy'] for f in store.q(f"select ccy from flows where trade_id in ({','.join('?' * len(tids))})", tids)}
        for s in store.q(f"select * from ref_ssi where party_id = ? and ccy in ({','.join('?' * max(1, len(ccys)))})", [r['cpty_id']] + (sorted(ccys) or [''])):
            lines.append(f"We hold for you in {s['ccy']}: {s['agent_name']} ({s['agent_bic']}), account {s['account']}, via {s['rail']}.")
        for f in store.q(f"select * from flows where trade_id in ({','.join('?' * len(tids))}) and pay_date > ? order by pay_date limit 2", tids + [LIVE]):
            lines.append(f"{f['trade_id']}: {_amt(f['ccy'], f['amount'])} on {_d(f['pay_date'])}.")
        if 'change' in r['subject'].lower():
            lines.append('Any change of instructions is only applied after a call-back to your authorised contact on file; we will call you today.')
    elif cat == 'Statement request':
        rows = store.q(f"""select t.trade_id, t.product, t.ccy, t.notional, t.maturity, v.mtm_usd from trades t left join blotter_values v
                           on v.trade_id = t.trade_id and v.date = ? where t.trade_id in ({','.join('?' * len(tids))})""", [LIVE - timedelta(days=1)] + tids)
        lines.append(f"Open trades as of close {_d(LIVE - timedelta(days=1))}:")
        for x in rows:
            lines.append(f"  {x['trade_id']}  {x['product']}  {_amt(x['ccy'], x['notional'])}  maturity {_d(x['maturity'])}  "
                         f"MTM USD {x['mtm_usd'] if x['mtm_usd'] is not None else 0:,.2f}")
    elif cat == 'Rate reset query':
        for f in store.q(f"""select * from flows where trade_id in ({','.join('?' * len(tids))}) and kind = 'term' and pay_date > ?
                            order by pay_date limit 1""", tids + [LIVE]):
            lines.append(f"{f['index']} fixed on {_d(f['fixing_date'])} at {f['rate_pct']:.5f}% for {_d(f['period_start'])} to {_d(f['period_end'])}; "
                         f"floating amount {_amt(f['ccy'], f['amount'])} due {_d(f['pay_date'])}.")
    elif cat == 'Margin call query':
        for m in store.q(f"select * from messages where msg_id in ({','.join('?' * len(r['msg_ids']))})", r['msg_ids']):
            resp = store.q(f"select * from messages where event = 'margin call' and step = 'Margin call agreed' and amount = ? and {live.vis_ts('sent_at')}",
                           [m['amount'], now])
            lines.append(f"Call of {_amt(m['ccy'], m['amount'])}: " + (f"agreed at {as_dt(resp[0]['sent_at']):%H:%M}." if resp else 'under review, we will respond shortly.'))
    lines += ['', 'Kind regards,', 'Client service, Hargrove Bank, N.A.']
    return '\n'.join(lines)


def r_suggest(app, a):
    now = live.now(app.store)
    r = next((x for x in _visible(app.store, now) if x['mail_id'] == a.get('id')), None)
    if not r:
        raise KeyError(a.get('id'))
    return dict(id=r['mail_id'], body=_suggest(app.store, r, now))


def r_reply(app, b):
    now = live.now(app.store)
    mid, body = b.get('id'), (b.get('body') or '').strip()
    if not body:
        raise ValueError('the reply is empty')
    r = app.store.q('select * from inquiries_mail where mail_id = ? and received_at <= ?', [mid, now])
    if not r:
        raise KeyError(mid)
    author = b.get('author') or r[0]['assignee'] or 'Client service'
    app.store.x('insert into inquiries_reply values (?, ?, ?, ?)', [mid, now, author, body])
    app.store.x("update inquiries_mail set status = 'answered', status_at = ?, assignee = coalesce(assignee, ?) where mail_id = ?", [now, author, mid])
    live.emit(app.store, 'inquiry_reply', f"Reply sent to {r[0]['cpty_name']}: {r[0]['subject']}", source='inquiries', ref_type='inquiry',
              ref_id=mid, detail={'author': author})
    return dict(id=mid, status='answered', at=now)


def r_status(app, b):
    now = live.now(app.store)
    mid = b.get('id')
    sets, p = [], []
    if b.get('status'):
        if b['status'] not in ('new', 'in progress', 'answered'):
            raise ValueError('status is new, in progress or answered')
        sets.append('status = ?'); p.append(b['status'])
    if 'assignee' in b:
        sets.append('assignee = ?'); p.append(b['assignee'] or None)
    if not sets:
        raise ValueError('nothing to change')
    app.store.x(f"update inquiries_mail set {', '.join(sets)}, status_at = ? where mail_id = ?", p + [now, mid])
    return dict(id=mid, ok=True)


ROUTES = {'GET /api/inquiries/list': r_list, 'GET /api/inquiries/item': r_item, 'GET /api/inquiries/suggest': r_suggest,
          'POST /api/inquiries/reply': r_reply, 'POST /api/inquiries/status': r_status}
