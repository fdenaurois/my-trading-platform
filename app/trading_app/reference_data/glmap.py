"""GL account mapping (stream D, screen `glmap`).

Tables
  glmap_seed      the mapping rules in use, derived from ledger_postings: product and posting type (settlement, revaluation,
                  FX translation, margin) to the GL account of each side (position, P&L, cash). Cash maps to 1010-CCY, the nostro
                  ledger account of the posting currency.
  glmap_requests  change requests (maker): one rule, the proposed account
  glmap_steps     approve, reject, withdraw (checker)
  glmap_rules     the rules at the clock, with version and effective date (rebuilt from the seed and the approved requests).
                  An approved change applies from the next business day's postings.

The mapping check compares every visible posting with the rules effective on its date: each posting (posting_id) must use
the accounts of its product and posting type, so an amended ledger_postings.account shows up as a break."""
import json
from datetime import datetime, date, timedelta
from .. import live

D = live.LIVE_DAY
NEXT_BD = date(2026, 12, 16)
SLA_MIN = 120
CATEGORY = {'Settlement of trade cash flows': 'Settlement', 'Revaluation at fair value': 'Revaluation',
            'Initial recognition at fair value': 'Revaluation', 'FX translation, balance sheet': 'FX translation',
            'FX translation, cash balance': 'FX translation', 'FX translation, swept balance': 'FX translation',
            'Month-end FX sweep to USD': 'FX sweep', 'Futures variation margin': 'Margin', 'Variation margin settled': 'Margin'}
ROLE_SQL = "case when l.account like '1010-%' then 'cash' when l.account like '1%' then 'position' else 'P&L' end"
_SIG = {}


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'glmap_steps') or not _has(store, 'glmap_rules'):
        init(store, False)


def norm(acc):
    """Accounts kept by currency (1010-CCY nostro, 1095-CCY FX sweep with Treasury) map to their family."""
    a = acc or ''
    return a[:4] + '-CCY' if (len(a) == 8 and a[4] == '-' and a[:4] in ('1010', '1095')) else acc


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        for t in ('glmap_seed', 'glmap_requests', 'glmap_steps', 'glmap_rules'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists glmap_seed (rule_id varchar, product_id varchar, product varchar, posting_type varchar, category varchar,
               role varchar, account varchar, account_name varchar, effective_from date, approved_by varchar, approved_at timestamp)""")
    store.x("""create table if not exists glmap_requests (req_id varchar, rule_id varchar, product_id varchar, posting_type varchar, role varchar,
               old_account varchar, new_account varchar, new_account_name varchar, reason varchar, requested_by varchar, requested_at timestamp, origin varchar)""")
    store.x('create table if not exists glmap_steps (step_id integer, req_id varchar, action varchar, actor varchar, ts timestamp, note varchar, origin varchar)')
    store.x("""create table if not exists glmap_rules (rule_id varchar, product_id varchar, product varchar, posting_type varchar, category varchar,
               role varchar, account varchar, account_name varchar, version integer, effective_from date, approved_by varchar, approved_at timestamp,
               next_account varchar, next_effective date, pending_req varchar)""")
    if not store.q('select count(*) n from glmap_seed')[0]['n']:
        seed(store)
    rebuild(store, force=True)


def seed(store):
    rows = store.q(f"""select product_id, product, posting_type, rl, acc, min(accname) accname from (
                         select t.product_id, p.label product, l.description posting_type, {ROLE_SQL} as rl,
                           case when l.account like '1010-%' then '1010-CCY' when l.account like '1095-%' then '1095-CCY' else l.account end acc,
                           case when l.account like '1010-%' then 'Nostro (posting currency)'
                                when l.account like '1095-%' then 'FX sweep with Treasury (posting currency)' else l.account_name end accname
                         from ledger_postings l join trades t using(trade_id) join products p on p.product_id = t.product_id)
                       group by 1, 2, 3, 4, 5 order by 1, 3, 4""")
    out = []
    for i, r in enumerate(rows, 1):
        out.append([f'GM-{i:03d}', r['product_id'], r['product'], r['posting_type'], CATEGORY.get(r['posting_type'], 'Other'), r['rl'], r['acc'], r['accname'],
                    date(2026, 1, 1), 'Victor Lam', datetime(2025, 12, 18, 17, 0)])
    store.xmany('insert into glmap_seed values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', out)
    key = {(r[1], r[3], r[5]): r for r in out}

    def req(rid, prod, ptype, role, new, name, reason, by, at):
        r = key[(prod, ptype, role)]
        store.x('insert into glmap_requests values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [rid, r[0], prod, ptype, role, r[6], new, name, reason, by, at, 'scheduled'])

    req('GR-0001', 'fut-stir-us', 'Futures variation margin', 'P&L', '4110', 'Trading revenue, futures',
        'Finance wants futures variation margin reported apart from swap and bond revaluation', 'Grace Holloway', T(9, 30))
    req('GR-0002', 'mm-repo', 'Revaluation at fair value', 'P&L', '4210', 'Net interest income, repo accrual',
        'Split repo accrual from other net interest income for the treasury report', 'Grace Holloway', T(14, 10))
    for r in store.q('select * from glmap_requests'):
        _emit(store, r['req_id'], f"GL mapping request {r['req_id']} by {r['requested_by']}: {r['product_id']} {r['posting_type']} {r['role']} to {r['new_account']}",
              r['requested_at'])


def _emit(store, rid, title, ts):
    live.emit(store, 'gl_mapping', title, sim_ts=ts, source='glmap', ref_type='gl_request', ref_id=rid)


# ---------------------------------------------------------------- derived
def requests(store, now, ids=None):
    reqs = store.q(f"select * from glmap_requests where {live.vis_ts('requested_at')} order by requested_at", [now])
    if ids:
        reqs = [r for r in reqs if r['req_id'] in ids]
    by = {}
    for s in store.q(f"select * from glmap_steps where {live.vis_ts('ts')} order by ts, step_id", [now]):
        by.setdefault(s['req_id'], []).append(s)
    for r in reqs:
        ss = by.get(r['req_id'], [])
        dec = next((s for s in ss if s['action'] in ('approve', 'reject', 'withdraw')), None)
        r['steps'] = ss
        r['decision'] = dec
        r['status'] = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn'}[dec['action']] if dec else 'pending approval'
        r['effective_from'] = NEXT_BD if dec and dec['action'] == 'approve' else None
        r['sla_due'] = r['requested_at'] + timedelta(minutes=SLA_MIN)
    return reqs


def rules_at(store, now, on_date=None):
    """Rules effective on a posting date: {(product_id, posting_type, role): account}."""
    rules = {(r['product_id'], r['posting_type'], r['role']): r['account'] for r in store.q('select * from glmap_seed')}
    for r in sorted([r for r in requests(store, now) if r['status'] == 'approved'], key=lambda r: r['decision']['ts']):
        if on_date is None or r['effective_from'] <= on_date:
            rules[(r['product_id'], r['posting_type'], r['role'])] = r['new_account']
    return rules


def rebuild(store, force=False, now=None):
    with live._lock:
        now = now or live.now(store)
        sig = store.q(f"""select (select count(*) from glmap_steps where {live.vis_ts('ts')}) a,
                                 (select count(*) from glmap_requests where {live.vis_ts('requested_at')}) b""", [now, now])[0]
        sig = (sig['a'], sig['b'])
        if not force and _SIG.get('s') == sig:
            return
        _SIG['s'] = sig
        rq = requests(store, now)
        rows = []
        for s in store.q('select * from glmap_seed order by rule_id'):
            ver, acc, name, eff, by, at = 1, s['account'], s['account_name'], s['effective_from'], s['approved_by'], s['approved_at']
            nxt = nxt_eff = pend = None
            for r in sorted([r for r in rq if r['rule_id'] == s['rule_id'] and r['status'] == 'approved'], key=lambda r: r['decision']['ts']):
                if r['effective_from'] <= now.date():
                    ver, acc, name, eff, by, at = ver + 1, r['new_account'], r['new_account_name'], r['effective_from'], r['decision']['actor'], r['decision']['ts']
                else:
                    nxt, nxt_eff = r['new_account'], r['effective_from']
            p = [r for r in rq if r['rule_id'] == s['rule_id'] and r['status'] == 'pending approval']
            pend = p[0]['req_id'] if p else None
            rows.append([s['rule_id'], s['product_id'], s['product'], s['posting_type'], s['category'], s['role'], acc, name, ver, eff, by, at, nxt, nxt_eff, pend])
        store.x('delete from glmap_rules')
        if rows:
            store.xmany('insert into glmap_rules values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', rows)


def mapping_check(store, now):
    """Postings whose accounts differ from the rules effective on their date (grouped by posting_id), and postings with no rule."""
    lines = store.q(f"""select l.line_id, l.posting_id, l.date, l.book, l.trade_id, l.account, l.account_name, l.dr_cr, l.ccy, l.amount_usd,
                               l.description, t.product_id
                        from ledger_postings l join trades t using(trade_id) where {live.vis_trade('t')} order by l.line_id""", [live.hhmm(store)])
    seed = {}
    for r in store.q('select * from glmap_seed'):
        seed.setdefault((r['product_id'], r['posting_type']), {})[r['role']] = r['account']
    approved = sorted([r for r in requests(store, now) if r['status'] == 'approved'], key=lambda r: r['decision']['ts'])
    groups = {}
    for l in lines:
        groups.setdefault(l['posting_id'], []).append(l)
    out = []
    for pid, ls in groups.items():
        l0 = ls[0]
        exp = dict(seed.get((l0['product_id'], l0['description']), {}))
        for r in approved:
            if r['product_id'] == l0['product_id'] and r['posting_type'] == l0['description'] and r['effective_from'] <= l0['date']:
                exp[r['role']] = r['new_account']
        if not exp:
            out.append(dict(posting_id=pid, date=l0['date'], trade_id=l0['trade_id'], product_id=l0['product_id'], posting_type=l0['description'],
                            issue='no mapping rule', actual=', '.join(sorted(x['account'] for x in ls)), expected='',
                            amount_usd=max(abs(x['amount_usd'] or 0) for x in ls), lines=[x['line_id'] for x in ls]))
            continue
        act = sorted(norm(x['account']) for x in ls)
        want = sorted(exp.values())
        if act != want:
            out.append(dict(posting_id=pid, date=l0['date'], trade_id=l0['trade_id'], product_id=l0['product_id'], posting_type=l0['description'],
                            issue='account differs from the mapping', actual=', '.join(act), expected=', '.join(want),
                            amount_usd=max(abs(x['amount_usd'] or 0) for x in ls), lines=[x['line_id'] for x in ls]))
    return out


def impact(store, product_id, posting_type, role, account, on_date=None):
    """Postings of one day that a proposed rule would remap."""
    if on_date is None:
        on_date = store.q('select max(date) d from ledger_postings where date < ?', [D])[0]['d']
    on_date = on_date if isinstance(on_date, date) else date.fromisoformat(str(on_date)[:10])
    rows = store.q(f"""select l.line_id, l.posting_id, l.date, l.book, l.trade_id, l.account, l.account_name, l.dr_cr, l.ccy, l.amount_txn, l.amount_usd
                       from ledger_postings l join trades t using(trade_id)
                       where l.date = ? and t.product_id = ? and l.description = ? and {ROLE_SQL} = ? order by l.line_id""",
                   [on_date, product_id, posting_type, role])
    moved = [r for r in rows if norm(r['account']) != account]
    for r in moved:
        r['new_account'] = account if not account.endswith('-CCY') else account[:4] + '-' + r['ccy']
    by = {}
    for r in moved:
        k = (r['account'], r['new_account'])
        b = by.setdefault(k, dict(from_account=k[0], to_account=k[1], lines=0, dr_usd=0.0, cr_usd=0.0))
        b['lines'] += 1
        if (r['amount_usd'] or 0) >= 0:
            b['dr_usd'] += r['amount_usd'] or 0
        else:
            b['cr_usd'] += r['amount_usd'] or 0
    return dict(date=on_date, matched=len(rows), remapped=len(moved), lines=moved[:200], by_account=list(by.values()),
                trades=len({r['trade_id'] for r in moved}), net_usd=sum(r['amount_usd'] or 0 for r in moved))


# ---------------------------------------------------------------- live
def on_tick(store, now):
    _ready(store)
    rebuild(store, now=now)


def badge(store, now):
    _ready(store)
    rq = requests(store, now)
    n = sum(1 for r in rq if r['status'] == 'pending approval')
    brk = len(mapping_check(store, now))
    return n + brk, 'bad' if brk else ('warn' if n else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    for r in requests(store, now):
        if r['status'] == 'pending approval' and now > r['sla_due']:
            out.append(dict(source='glmap', kind='approval past SLA', ref_type='gl_request', ref_id=r['req_id'], trade_id=None, severity='medium',
                            opened_at=r['requested_at'], due_at=r['sla_due'], owner='Finance control',
                            title=f"GL mapping request {r['req_id']} awaiting approval for more than {SLA_MIN // 60} hours",
                            detail=f"{r['product_id']} {r['posting_type']} {r['role']}: {r['old_account']} to {r['new_account']}. {r['reason']}",
                            amount_usd=None, ccy=None))
    for m in mapping_check(store, now):
        out.append(dict(source='glmap', kind='posting off the GL mapping', ref_type='ledger_posting', ref_id=m['posting_id'], trade_id=m['trade_id'],
                        severity='high' if m['issue'] != 'no mapping rule' else 'medium', opened_at=live.DAY_START, due_at=None, owner='Finance control',
                        title=f"Posting {m['posting_id']} ({m['date']}) uses {m['actual']}, the mapping gives {m['expected'] or 'no rule'}",
                        detail=f"{m['product_id']}, {m['posting_type']}; lines {', '.join(m['lines'])}", amount_usd=m['amount_usd'], ccy='USD'))
    return out


# ---------------------------------------------------------------- routes
def r_rules(app, a):
    s = app.store
    _ready(s)
    rebuild(s)
    rows = s.q('select * from glmap_rules order by product_id, category, posting_type, role')
    if a.get('product'):
        rows = [r for r in rows if r['product_id'] == a['product']]
    if a.get('category'):
        rows = [r for r in rows if r['category'] == a['category']]
    if a.get('account'):
        rows = [r for r in rows if r['account'] == a['account']]
    return rows


def r_requests(app, a):
    s = app.store
    _ready(s)
    rows = []
    for r in requests(s, live.now(s)):
        d = r.pop('decision')
        r.pop('steps')
        r['decided_by'] = d['actor'] if d else None
        r['decided_at'] = d['ts'] if d else None
        r['decision_note'] = d['note'] if d else None
        rows.append(r)
    if a.get('status') == 'open':
        rows = [r for r in rows if r['status'] == 'pending approval']
    rows.sort(key=lambda r: r['requested_at'], reverse=True)
    return rows


def r_impact(app, a):
    s = app.store
    _ready(s)
    if a.get('req_id'):
        r = s.q('select * from glmap_requests where req_id = ?', [a['req_id']])
        if not r:
            raise KeyError(a['req_id'])
        r = r[0]
        return impact(s, r['product_id'], r['posting_type'], r['role'], r['new_account'], a.get('date'))
    return impact(s, a['product_id'], a['posting_type'], a['role'], a['account'], a.get('date'))


def r_check(app, a):
    _ready(app.store)
    return mapping_check(app.store, live.now(app.store))


def r_accounts(app, a):
    s = app.store
    acc = s.q("""select distinct case when account like '1010-%' then '1010-CCY' when account like '1095-%' then '1095-CCY' else account end account,
                        case when account like '1010-%' then 'Nostro (posting currency)'
                             when account like '1095-%' then 'FX sweep with Treasury (posting currency)' else account_name end account_name
                 from ledger_postings order by 1""")
    have = {r['account'] for r in acc}
    for r in s.q('select distinct new_account account, new_account_name account_name from glmap_requests'):
        if r['account'] not in have:
            acc.append(r)
            have.add(r['account'])
    dates = [r['d'] for r in s.q('select distinct date d from ledger_postings where date < ? order by 1 desc', [D])]
    return {'accounts': acc, 'dates': dates, 'products': s.q('select product_id, label from products order by family, product_id'),
            'posting_types': list(CATEGORY.keys())}


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rq = requests(s, now)
    return dict(rules=s.q('select count(*) n from glmap_rules')[0]['n'], accounts=s.q('select count(distinct account) n from glmap_rules')[0]['n'],
                pending=sum(1 for r in rq if r['status'] == 'pending approval'), approved_today=sum(1 for r in rq if r['status'] == 'approved'),
                breaks=len(mapping_check(s, now)))


def r_request(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        actor = (b.get('actor') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        rule = s.q('select * from glmap_rules where rule_id = ?', [b.get('rule_id')]) if b.get('rule_id') else \
            s.q('select * from glmap_rules where product_id = ? and posting_type = ? and role = ?', [b.get('product_id'), b.get('posting_type'), b.get('role')])
        if not rule:
            raise ValueError('no rule for that product, posting type and side')
        rule = rule[0]
        acc = (b.get('new_account') or '').strip()
        if not acc:
            raise ValueError('give the new account')
        if acc == rule['account'] and not rule['next_account']:
            raise ValueError('the rule already maps to that account')
        if rule['pending_req']:
            raise ValueError(f"rule {rule['rule_id']} already has a request awaiting approval ({rule['pending_req']})")
        if rule['role'] == 'cash' and acc != '1010-CCY':
            raise ValueError('cash lines post to the nostro of their currency (1010-CCY)')
        if not acc[:4].isdigit():
            raise ValueError('GL accounts are numeric, for example 4110')
        known = {r['account']: r['account_name'] for r in r_accounts(app, {})['accounts']}
        name = (b.get('new_account_name') or '').strip() or known.get(acc)
        if not name:
            raise ValueError('a new account needs a name')
        if not (b.get('reason') or '').strip():
            raise ValueError('give the reason')
        n = s.q("select coalesce(max(cast(substr(req_id, 4) as integer)), 0) + 1 n from glmap_requests")[0]['n']
        rid = f'GR-{n:04d}'
        s.x('insert into glmap_requests values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [rid, rule['rule_id'], rule['product_id'], rule['posting_type'], rule['role'], rule['account'], acc, name, b['reason'].strip(), actor, now, 'user'])
        _emit(s, rid, f"GL mapping request {rid} by {actor}: {rule['product_id']} {rule['posting_type']} {rule['role']} to {acc}", now)
        rebuild(s, force=True)
    return {'ok': True, 'req_id': rid}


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
        if action not in ('approve', 'reject', 'withdraw'):
            raise ValueError('action is approve, reject or withdraw')
        if r['status'] != 'pending approval':
            raise ValueError(f"the request is {r['status']}")
        if action in ('approve', 'reject') and actor == r['requested_by']:
            raise ValueError(f"four-eyes rule: {actor} made the request and cannot approve or reject it")
        if action == 'withdraw' and actor != r['requested_by']:
            raise ValueError('only the requester can withdraw')
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from glmap_steps')[0]['n']
        s.x('insert into glmap_steps values (?, ?, ?, ?, ?, ?, ?)', [sid, r['req_id'], action, actor, now, b.get('note') or '', 'user'])
        verb = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn'}[action]
        _emit(s, r['req_id'], f"GL mapping request {r['req_id']} {verb} by {actor}" + (f", effective {NEXT_BD}" if action == 'approve' else ''), now)
        rebuild(s, force=True)
    return {'ok': True}


ROUTES = {
    'GET /api/glmap/rules': r_rules,
    'GET /api/glmap/requests': r_requests,
    'GET /api/glmap/impact': r_impact,
    'GET /api/glmap/check': r_check,
    'GET /api/glmap/accounts': r_accounts,
    'GET /api/glmap/summary': r_summary,
    'POST /api/glmap/request': r_request,
    'POST /api/glmap/decide': r_decide,
}
