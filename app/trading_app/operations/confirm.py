"""Confirmation matching: the bank's outgoing confirmation of each confirmable trade (and FX leg) paired with the
counterparty's reply in `messages`, compared field by field.

Pairs (reply.related_ref = ours.reference, same trade):
  MT300 (out)                  MT300 (dealer), Affirmation (platform) or Signed confirmation (corporate)
  requestConfirmation (FpML)   confirmationStatus;  swaps with corporates pair the Long-form confirmation with the signed one
  requestClearing (FpML)       clearingConfirmed
  FIX 35=AK Confirmation       CTM match status
  MT518                        MT518
  Repo confirmation            Repo confirmation
Compared from the message columns: amount, ccy, amount2, ccy2, rate, trade_date, value_date, maturity, account_agent,
cpty_agent. A counterparty MT300 is written from its own side: its ccy/amount are our ccy2/amount2 and its account_agent is
our cpty_agent, so it is mapped to our perspective before the comparison.

Status, derived each time: Awaiting reply (no visible reply), Matched, Mismatched (with the differing fields), Disputed or
Accepted (a decision recorded against the current differences; a new difference reopens the pair). Deadline: FX and repo
the trade date, swaps and bonds the next business day, at 18:00. Actions: chaser, dispute, accept (recorded with who and
when, as events; the data is not changed).

A confirmation whose deal was amended (rate or notional) after it was sent shows as To reissue. Superseded confirmations
leave the list. A reply recorded from a document can carry terms read from it (day count, frequency, index), compared with
the legs of our confirmation. Front office validation, amendments, reissues, documents and the script of the day are in
confirm_day.py.

Table: confirm_actions."""
import os, sys, json
from datetime import date, datetime, timedelta
from .. import live

HERE = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'generator'))
if GEN not in sys.path:
    sys.path.insert(0, GEN)

D = live.LIVE_DAY
CUTOFF = 18                 # hour of the confirmation deadline
OWNER = 'Confirmations'
OUT_TYPES = ('MT300', 'requestConfirmation', 'requestClearing', 'FIX 35=AK Confirmation', 'MT518', 'Repo confirmation', 'Long-form confirmation')
REPLY_TYPES = {'MT300': ('MT300', 'Affirmation', 'Signed confirmation'), 'requestConfirmation': ('confirmationStatus',),
               'requestClearing': ('clearingConfirmed',), 'FIX 35=AK Confirmation': ('CTM match status',), 'MT518': ('MT518',),
               'Repo confirmation': ('Repo confirmation',), 'Long-form confirmation': ('Signed confirmation',)}
FIELDS = [('amount', 'Amount', 'n'), ('ccy', 'Currency', 's'), ('amount2', 'Amount 2', 'n'), ('ccy2', 'Currency 2', 's'), ('rate', 'Rate', 'r'),
          ('trade_date', 'Trade date', 'd'), ('value_date', 'Value date', 'd'), ('maturity', 'Maturity', 'd'),
          ('account_agent', 'Our agent', 's'), ('cpty_agent', 'Counterparty agent', 's')]
MIRROR = {'ccy': 'ccy2', 'ccy2': 'ccy', 'amount': 'amount2', 'amount2': 'amount', 'account_agent': 'cpty_agent', 'cpty_agent': 'account_agent'}
MCOLS = ('msg_id, trade_id, event, step, msg_type, direction, sender, receiver, sent_at, status, reference, related_ref, trade_date, value_date, '
         'maturity, ccy, amount, ccy2, amount2, rate, account_agent, cpty_agent, fields_json')


def init(store, reset=False):
    if reset:
        store.x('drop table if exists confirm_actions')
    store.x("""create table if not exists confirm_actions (action_id integer, pair_id varchar, trade_id varchar, action varchar, author varchar,
               comment varchar, signature varchar, sim_ts timestamp, created_real timestamp)""")


# ---------------- comparison
def _norm(kind, v):
    if v is None or (isinstance(v, float) and v != v):
        return None
    if kind == 's':
        return str(v).strip().upper() or None
    if kind == 'd':
        return v.date() if isinstance(v, datetime) else v
    return float(v)


def _same(kind, a, b):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if kind == 'n':
        return abs(a - b) < 0.005
    if kind == 'r':
        return abs(a - b) < 5e-8
    return a == b


def compare(ours, theirs):
    """Field by field, theirs mapped to our perspective. Returns (rows, differing field names)."""
    mirror = ours['msg_type'] == 'MT300' and theirs['msg_type'] == 'MT300'
    rows, diff = [], []
    for f, label, kind in FIELDS:
        src = MIRROR.get(f, f) if mirror else f
        a, b = _norm(kind, ours.get(f)), _norm(kind, theirs.get(src))
        if a is None and b is None:
            continue
        same = _same(kind, a, b)
        rows.append(dict(field=f, label=label, ours=ours.get(f), theirs=theirs.get(src), their_field=src, same=same))
        if not same:
            diff.append(f)
    try:                                                # terms read from a document, against our legs
        from . import confirm_day as CD
        for r in CD.term_rows(ours, theirs):
            rows.append(r)
            if not r['same']:
                diff.append(r['their_field'])
    except Exception:
        pass
    return rows, diff


def signature(rows):
    return json.dumps([[r['field'], str(r['theirs'])] for r in rows if not r['same']])


# ---------------- deadline
def deadline(product, trade_date):
    from hg.calendars import add_bd
    if product in ('FX Spot', 'FX Forward', 'FX Swap', 'Repo'):
        d = trade_date
    else:
        d = add_bd(trade_date, 1, ['USNY'])
    return datetime.combine(d, datetime.min.time()) + timedelta(hours=CUTOFF)


def _leg(m):
    try:
        return (json.loads(m['fields_json'] or '{}').get('leg') or '')
    except Exception:
        return ''


def pairs(store, now=None, scope='all'):
    now = now or live.now(store)
    ts = [now]
    types = ', '.join(f"'{x}'" for x in OUT_TYPES)
    outs = store.q(f"""select {MCOLS} from messages where direction = 'out' and event in ('confirmation', 'clearing') and msg_type in ({types})
                       and coalesce(status, '') <> 'Superseded' and {live.vis_ts('sent_at')} order by sent_at desc, msg_id""", ts)
    try:
        from . import confirm_day as CD
        amended = CD.stale_changes(store, now)
    except Exception:
        amended = {}
    lfc = {m['trade_id'] for m in outs if m['msg_type'] == 'Long-form confirmation'}
    replies = {}
    for m in store.q(f"""select {MCOLS} from messages where direction = 'in' and event in ('confirmation', 'clearing') and related_ref is not null
                         and {live.vis_ts('sent_at')} order by sent_at, msg_id""", ts):
        replies.setdefault((m['trade_id'], m['related_ref']), []).append(m)
    trades = {r['trade_id']: r for r in store.q('select trade_id, product, cpty_id, cpty_name, book, trade_date, trade_time, notional, ccy, source from trades')}
    acts = {}
    for a in store.q('select * from confirm_actions where sim_ts <= ? order by sim_ts, action_id', [now]):
        acts.setdefault(a['pair_id'], []).append(a)
    pend = {}
    for m in store.q(f"""select trade_id, related_ref, min(sent_at) first_at from messages where direction = 'in' and event in ('confirmation', 'clearing')
                         and related_ref is not null and not {live.vis_ts('sent_at')} group by all""", ts):
        pend[(m['trade_id'], m['related_ref'])] = m["first_at"]
    out = []
    for o in outs:
        if o['msg_type'] == 'requestConfirmation' and o['trade_id'] in lfc:
            continue                                    # corporates confirm on the long-form document
        t = trades.get(o['trade_id']) or {}
        if scope == 'today' and t.get('trade_date') != D:
            continue
        rs = [r for r in replies.get((o['trade_id'], o['reference']), []) if r['msg_type'] in REPLY_TYPES.get(o['msg_type'], ())]
        rep = rs[-1] if rs else None
        dl = deadline(t.get('product'), t.get('trade_date') or o['trade_date'])
        if o['sent_at'] > dl:                           # a confirmation reissued after its first deadline is due the day it is sent
            dl = o['sent_at'].replace(hour=CUTOFF, minute=0, second=0, microsecond=0)
            if o['sent_at'] >= dl:
                dl += timedelta(days=1)
        a = acts.get(o['msg_id'], [])
        chasers = [x for x in a if x['action'] == 'chaser']
        rows, diff = compare(o, rep) if rep else ([], [])
        sig = signature(rows) if rep else None
        decision = next((x for x in reversed(a) if x['action'] in ('dispute', 'accept') and x['signature'] == sig), None) if diff else None
        stale = [c for c in amended.get(o['trade_id'], []) if c['ts'] > o['sent_at']]
        if stale:
            status = 'To reissue'
        elif not rep:
            status = 'Awaiting reply'
        elif not diff:
            status = 'Matched'
        elif decision:
            status = 'Disputed' if decision['action'] == 'dispute' else 'Accepted'
        else:
            status = 'Mismatched'
        if stale:
            dl = max(dl, max(c['ts'] for c in stale).replace(hour=CUTOFF, minute=0, second=0, microsecond=0))
        late = (rep is None and now > dl) or (rep is not None and rep['sent_at'] > dl)
        end = rep['sent_at'] if rep else now
        out.append(dict(pair_id=o['msg_id'], trade_id=o['trade_id'], product=t.get('product'), cpty_id=t.get('cpty_id'), cpty_name=t.get('cpty_name'),
                        book=t.get('book'), trade_date=t.get('trade_date'), leg=_leg(o), our_type=o['msg_type'], our_msg=o['msg_id'],
                        our_ref=o['reference'], sent_at=o['sent_at'], reply_type=rep['msg_type'] if rep else None, reply_msg=rep['msg_id'] if rep else None,
                        reply_ref=rep['reference'] if rep else None, reply_at=rep['sent_at'] if rep else None, status=status, diff=diff,
                        n_diff=len(diff), deadline=dl, overdue=bool(rep is None and now > dl), late=bool(late),
                        age_minutes=round((end - o['sent_at']).total_seconds() / 60, 1), ccy=o['ccy'], amount=o['amount'],
                        chasers=len(chasers), last_chaser=chasers[-1]['sim_ts'] if chasers else None,
                        decision=dict(action=decision['action'], author=decision['author'], at=decision['sim_ts'], comment=decision['comment']) if decision else None,
                        reply_expected=pend.get((o['trade_id'], o['reference'])) is not None, history=t.get('trade_date') != D,
                        stale=stale, _rows=rows, _o=o, _r=rep, _acts=a))
    return out


def _strip(p):
    return {k: v for k, v in p.items() if not k.startswith('_')}


def kpis(ps):
    today = [p for p in ps if not p['history']]
    m = [p for p in today if p['status'] == 'Matched']
    times = [p['age_minutes'] for p in m]
    return dict(total=len(today), matched=len(m), awaiting=sum(1 for p in today if p['status'] == 'Awaiting reply'),
                mismatched=sum(1 for p in ps if p['status'] in ('Mismatched', 'Disputed', 'To reissue')),
                overdue=sum(1 for p in ps if p['overdue']), accepted=sum(1 for p in ps if p['status'] == 'Accepted'),
                avg_minutes=round(sum(times) / len(times), 1) if times else None,
                match_rate=round(100.0 * len(m) / len(today), 1) if today else None)


def _usd(store):
    fx = {r['pair']: r['spot'] for r in store.q("select pair, spot from md_fx where date = (select max(date) from md_fx)")}
    return {'USD': 1.0, 'EUR': fx.get('EURUSD', 1.0), 'GBP': fx.get('GBPUSD', 1.0), 'CAD': 1 / fx['USDCAD'] if fx.get('USDCAD') else 1.0}


# ---------------- live
def exceptions(store, now):
    out = []
    usd = None
    for p in pairs(store, now):
        if p['status'] == 'To reissue':
            c = p['stale'][-1]
            out.append(dict(source='confirm', kind='confirmation to reissue', ref_type='message', ref_id=p['pair_id'], trade_id=p['trade_id'], severity='high',
                            opened_at=c['ts'], due_at=p['deadline'], owner=OWNER,
                            title=f"{p['our_type']} for {p['trade_id']} with {p['cpty_name']} no longer reflects the deal: {c['field']} amended",
                            detail=f"{c['field']}: {c['old_value']} to {c['new_value']} by {c['author']} at {c['ts']:%d %b %H:%M}", amount_usd=None, ccy=p['ccy']))
            continue
        if p['status'] not in ('Mismatched', 'Disputed') and not p['overdue']:
            continue
        usd = usd or _usd(store)
        amt = round(abs(p['amount'] or 0) * usd.get(p['ccy'], 1.0), 2) if p['amount'] is not None else None
        what = f"{p['trade_id']}{(' ' + p['leg'] + ' leg') if p['leg'] and p['leg'] != 'single' else ''} with {p['cpty_name']}"
        if p['status'] in ('Mismatched', 'Disputed'):
            d = [r for r in p['_rows'] if not r['same']]
            out.append(dict(source='confirm', kind='confirmation mismatch', ref_type='message', ref_id=p['pair_id'], trade_id=p['trade_id'],
                            severity='high' if p['status'] == 'Mismatched' else 'medium', opened_at=p['reply_at'], due_at=p['deadline'], owner=OWNER,
                            title=f"{p['our_type']} for {what} {'mismatched' if p['status'] == 'Mismatched' else 'disputed'}: {', '.join(r['label'].lower() for r in d)}",
                            detail='; '.join(f"{r['label']}: ours {r['ours']}, theirs {r['theirs']}" for r in d), amount_usd=amt, ccy=p['ccy']))
        else:
            out.append(dict(source='confirm', kind='confirmation overdue', ref_type='message', ref_id=p['pair_id'], trade_id=p['trade_id'],
                            severity='high' if (now - p['deadline']) > timedelta(hours=24) else 'medium', opened_at=p['deadline'], due_at=p['deadline'],
                            owner=OWNER, title=f"No reply to the {p['our_type']} for {what} past the {p['deadline']:%d %b %H:%M} deadline",
                            detail=f"Sent {p['sent_at']:%d %b %H:%M}, {p['chasers']} chaser(s) sent", amount_usd=amt, ccy=p['ccy']))
    return out


# ---------------- routes
def r_list(app, a):
    s = app.store
    now = live.now(s)
    ps = pairs(s, now)
    k = kpis(ps)
    scope = a.get('scope') or 'today'
    if scope == 'today':
        ps = [p for p in ps if not p['history'] or p['status'] != 'Matched' or p['sent_at'].date() == D or any(x['sim_ts'].date() == D for x in p['_acts'])]
    st = a.get('status')
    if st and st != 'All':
        ps = [p for p in ps if p['status'] == st or (st == 'Overdue' and p['overdue']) or (st == 'Open' and p['status'] in ('Awaiting reply', 'Mismatched', 'Disputed', 'To reissue'))]
    if a.get('product'):
        ps = [p for p in ps if p['product'] == a['product']]
    if a.get('cpty'):
        ps = [p for p in ps if p['cpty_id'] == a['cpty'] or p['cpty_name'] == a['cpty']]
    if a.get('q'):
        ql = a['q'].lower()
        ps = [p for p in ps if ql in f"{p['trade_id']} {p['cpty_name']} {p['our_ref']} {p['reply_ref'] or ''}".lower()]
    return dict(now=now, kpis=k, rows=[_strip(p) for p in ps],
                products=sorted({p['product'] for p in ps if p['product']}),
                cptys=sorted({(p['cpty_id'], p['cpty_name']) for p in ps if p['cpty_id']}))


def _find(store, pid, now=None):
    p = next((x for x in pairs(store, now) if x['pair_id'] == pid), None)
    if not p:
        raise KeyError(f'{pid} is not a visible confirmation')
    return p


def r_pair(app, a):
    s = app.store
    p = _find(s, a['id'])
    out = _strip(p)
    out['fields'] = p['_rows']
    out['mirrored'] = bool(p['_r'] and p['_o']['msg_type'] == 'MT300' and p['_r']['msg_type'] == 'MT300')
    keep = ('msg_id', 'msg_type', 'step', 'sender', 'receiver', 'sent_at', 'status', 'reference', 'related_ref')
    out['ours'] = {k: p['_o'][k] for k in keep}
    out['theirs'] = {k: p['_r'][k] for k in keep} if p['_r'] else None
    out['actions'] = p['_acts']
    try:
        from . import confirm_day as CD
        now = live.now(s)
        out['fo_requests'] = CD.fo_list(s, now, pair_id=p['pair_id'])
        out['ssi_on_file'] = CD.ssi_on_file(s, p)
        out['agents'] = {f: p['_o'].get(f) for f in CD.AGENT_FIELDS}
        sup = s.q('select supersedes from confirm_msgs where msg_id = ?', [p['pair_id']])
        out['supersedes'] = sup[0]['supersedes'] if sup else None
        if out['supersedes']:                             # the history of the confirmation this one replaces
            out['fo_requests'] = CD.fo_list(s, now, pair_id=out['supersedes']) + out['fo_requests']
            out['actions'] = s.q('select * from confirm_actions where pair_id = ? and sim_ts <= ? order by sim_ts, action_id', [out['supersedes'], now]) + out['actions']
        out['documents'] = s.q('select doc_id, linked_by, linked_at from confirm_doc_links where pair_id = ? and linked_at <= ? order by linked_at', [p['pair_id'], now])
    except Exception:
        import traceback
        traceback.print_exc()
    return out


def _act(app, body, action):
    s = app.store
    pid = body.get('pair_id') or body.get('id')
    if not pid:
        raise ValueError('pair_id is required')
    now = live.now(s)
    p = _find(s, pid, now)
    if action in ('dispute', 'accept') and p['status'] not in ('Mismatched', 'Disputed'):
        raise ValueError(f"{pid} is {p['status'].lower()}: only a mismatch can be disputed or accepted")
    if action == 'chaser' and p['status'] != 'Awaiting reply' and p['status'] not in ('Mismatched', 'Disputed'):
        raise ValueError(f"{pid} is {p['status'].lower()}: nothing to chase")
    author = body.get('author') or 'Confirmations analyst'
    comment = body.get('comment') or ''
    sig = signature(p['_rows']) if p['_r'] else None
    aid = s.q('select coalesce(max(action_id), 0) + 1 n from confirm_actions')[0]['n']
    s.x('insert into confirm_actions values (?, ?, ?, ?, ?, ?, ?, ?, ?)', [aid, pid, p['trade_id'], action, author, comment, sig, now, datetime.now()])
    what = f"{p['our_type']} {p['our_ref']} ({p['trade_id']}, {p['cpty_name']})"
    title = {'chaser': f"Chaser sent for {what}", 'dispute': f"Mismatch disputed on {what}: {', '.join(p['diff'])}",
             'accept': f"Counterparty version accepted on {what}: {', '.join(p['diff'])}"}[action]
    live.emit(s, 'chaser' if action == 'chaser' else 'confirmation', title + (f" ({comment})" if comment else ''), sim_ts=now, source='confirm',
              ref_type='message', ref_id=pid, trade_id=p['trade_id'], detail={'action': action, 'author': author, 'comment': comment, 'diff': p['diff']})
    try:
        from . import confirm_day as CD
        CD.after_action(s, p, action, now)
    except Exception:
        import traceback
        traceback.print_exc()
    live.release(s)
    return dict(ok=True, action_id=aid, pair_id=pid, action=action, author=author, at=now)


ROUTES = {
    'GET /api/confirm/list': r_list,
    'GET /api/confirm/pair': r_pair,
    'POST /api/confirm/chase': lambda app, b: _act(app, b, 'chaser'),
    'POST /api/confirm/dispute': lambda app, b: _act(app, b, 'dispute'),
    'POST /api/confirm/accept': lambda app, b: _act(app, b, 'accept'),
}
