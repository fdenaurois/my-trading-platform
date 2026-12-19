"""Exceptions queue (stream C): every open break from every operations module, with a workflow on top.

The breaks come from each module's exceptions(store, now) (the same list as GET /api/exceptions, live.exceptions(app)).
Each break has a stable key, source|kind|ref_id. The workflow lives in exceptions_items (one row per key) and
exceptions_log (comments, status changes, assignments):
  status      new, in progress, resolved, closed. A break that disappears from its source is resolved automatically; one that
              comes back after it disappeared is reopened as new.
  owner       the team given by the source (editable) and an assignee (a person)
  SLA         due_at from the source when first seen (kept, not moved by later syncs), else by severity: high 1 hour, medium 4 hours, low end of day (18:00); breached when the
              clock passes it and the item is not resolved or closed
  times       first_seen and resolved_at on the simulated clock; opened_at as given by the source
The queue syncs on every request and about every 3 seconds from on_tick; a new break or an automatic resolution emits an
'exception' event, so the screens flash. This module defines no exceptions() of its own."""
import json, sys, time as _t, traceback
from datetime import date, datetime, timedelta, time
from .. import live
from ..operations.calendar import as_dt

LIVE = live.LIVE_DAY
SLA_MIN = {'high': 60, 'medium': 240}
OPEN = ('new', 'in progress')
STATUSES = ('new', 'in progress', 'resolved', 'closed')
PEOPLE = ['A. Moreland', 'J. Okafor', 'S. Brandt', 'L. Whitcombe', 'R. Castellane', 'M. Iqbal', 'T. Haverford', 'E. Lindgren']
SOURCE_SCREEN = {'calendar': 'calendar', 'regrep': 'regrep', 'pc': 'pc', 'limits': 'limits', 'inquiries': 'inquiries',
                 'validation': 'validation', 'confirmations': 'confirmations', 'settlements': 'settlements', 'nostro': 'nostro',
                 'clearing': 'clearing', 'collateral': 'collateral', 'gl': 'gl', 'fails': 'fails'}
COLS = ['ex_key', 'source', 'kind', 'ref_type', 'ref_id', 'trade_id', 'severity', 'title', 'detail', 'amount_usd', 'ccy', 'team',
        'team_set', 'assignee', 'status', 'opened_at', 'due_at', 'first_seen', 'last_seen', 'resolved_at', 'closed_at', 'auto_resolved',
        'at_source', 'updated_at', 'reopened']


def init(store, reset):
    if reset:
        for t in ('exceptions_items', 'exceptions_log'):
            store.x(f'drop table if exists {t}')
    store.x("""create table if not exists exceptions_items (ex_key varchar primary key, source varchar, kind varchar, ref_type varchar,
               ref_id varchar, trade_id varchar, severity varchar, title varchar, detail varchar, amount_usd double, ccy varchar,
               team varchar, team_set boolean, assignee varchar, status varchar, opened_at timestamp, due_at timestamp,
               first_seen timestamp, last_seen timestamp, resolved_at timestamp, closed_at timestamp, auto_resolved boolean,
               at_source boolean, updated_at timestamp, reopened integer)""")
    store.x("""create table if not exists exceptions_log (ex_key varchar, ts timestamp, author varchar, action varchar, text varchar)""")
    if reset:
        _state['first'] = True


def key_of(e):
    return f"{e.get('source')}|{e.get('kind')}|{e.get('ref_id')}"


def default_due(sev, opened, now):
    base = opened or now
    if sev in SLA_MIN:
        return base + timedelta(minutes=SLA_MIN[sev])
    eod = datetime.combine(base.date(), time(18, 0))
    return eod if eod > base else base + timedelta(hours=2)


def collect(store, now, app=None):
    """All open breaks from the other modules."""
    if app is not None:
        items = live.exceptions(app)
    else:
        items = []
        for n in live.ops_names():
            if n == 'middle_office.exceptions':
                continue
            m = sys.modules.get('trading_app.' + n)
            if m is None or not hasattr(m, 'exceptions'):
                continue
            try:
                for e in m.exceptions(store, now) or []:
                    e.setdefault('source', n.split('.')[-1])
                    items.append(e)
            except Exception:
                traceback.print_exc()
    return items


def _log(store, key, ts, author, action, text):
    store.x('insert into exceptions_log values (?, ?, ?, ?, ?)', [key, ts, author, action, text])


def sync(store, now, items, emit=True):
    with live._lock:
        cur = {r['ex_key']: r for r in store.q('select * from exceptions_items')}
        seen = set()
        first_sync = not cur and _state.get('first', True)
        for e in items:
            k = key_of(e)
            if k in seen:
                continue
            seen.add(k)
            sev = (e.get('severity') or 'medium').lower()
            opened = as_dt(e.get('opened_at')) or now
            due = as_dt(e.get('due_at')) or default_due(sev, opened, now)
            amt = e.get('amount_usd')
            try:
                amt = None if amt is None else float(amt)
            except (TypeError, ValueError):
                amt = None
            title, detail = str(e.get('title') or k)[:300], str(e.get('detail') or '')[:1000]
            r = cur.get(k)
            if r is None:
                store.x(f"insert into exceptions_items values ({','.join('?' * len(COLS))})",
                        [k, e.get('source'), e.get('kind'), e.get('ref_type'), str(e.get('ref_id')), e.get('trade_id'), sev, title, detail, amt,
                         e.get('ccy'), e.get('owner') or 'Operations', False, None, 'new', opened, due, now, now, None, None, False, True, now, 0])
                _log(store, k, now, 'system', 'opened', f'Reported by {e.get("source")}')
                if emit and not first_sync:
                    live.emit(store, 'exception', f"New break ({e.get('source')}): {title}", sim_ts=now, source='exceptions',
                              ref_type='exception', ref_id=k, trade_id=e.get('trade_id'), detail={'severity': sev, 'action': 'opened'})
                continue
            sets, p = [], []
            for col, val in (('severity', sev), ('title', title), ('detail', detail), ('amount_usd', amt), ('trade_id', e.get('trade_id'))):
                if r[col] != val and not (isinstance(val, float) and r[col] is not None and abs(r[col] - val) < 0.005):
                    sets.append(f'{col} = ?'); p.append(val)
            # the SLA is fixed when the break is first seen (sources that give 'now + n hours' would otherwise move it)
            if not r['team_set'] and e.get('owner') and r['team'] != e.get('owner'):
                sets.append('team = ?'); p.append(e.get('owner'))
            if not r['at_source']:
                sets.append('at_source = true')
                if r['status'] in ('resolved', 'closed'):
                    sets += ["status = 'new'", 'resolved_at = null', 'closed_at = null', 'auto_resolved = false', 'reopened = coalesce(reopened, 0) + 1',
                             'due_at = ?']
                    p.append(as_dt(e.get('due_at')) or default_due(sev, now, now))
                    _log(store, k, now, 'system', 'reopened', 'Reported again by the source')
                    if emit:
                        live.emit(store, 'exception', f"Break reopened ({e.get('source')}): {title}", sim_ts=now, source='exceptions',
                                  ref_type='exception', ref_id=k, trade_id=e.get('trade_id'), detail={'severity': sev, 'action': 'reopened'})
            if sets:
                sets.append('updated_at = ?'); p.append(now)
                store.x(f"update exceptions_items set {', '.join(sets)}, last_seen = ? where ex_key = ?", p + [now, k])
        for k, r in cur.items():
            if k in seen or not r['at_source']:
                continue
            if r['status'] in OPEN:
                store.x("""update exceptions_items set at_source = false, status = 'resolved', resolved_at = ?, auto_resolved = true, updated_at = ?
                           where ex_key = ?""", [now, now, k])
                _log(store, k, now, 'system', 'resolved', 'No longer reported by the source')
                if emit:
                    live.emit(store, 'exception', f"Break cleared ({r['source']}): {r['title']}", sim_ts=now, source='exceptions',
                              ref_type='exception', ref_id=k, trade_id=r['trade_id'], detail={'severity': r['severity'], 'action': 'resolved'})
            else:
                store.x('update exceptions_items set at_source = false, updated_at = ? where ex_key = ?', [now, k])
                _log(store, k, now, 'system', 'cleared at source', 'No longer reported by the source')
        _state['first'] = False


_state = {'last': None, 'real': 0.0, 'first': True}


def rewind(store, now):
    """The clock went back to 07:00: drop what was first seen later and undo later resolutions."""
    store.x('delete from exceptions_items where first_seen > ?', [now])
    store.x("""update exceptions_items set status = 'new', resolved_at = null, closed_at = null, auto_resolved = false, at_source = true
               where resolved_at > ? or closed_at > ?""", [now, now])
    store.x('delete from exceptions_log where ts > ?', [now])
    store.x("delete from events where source = 'exceptions' and sim_ts > ?", [now])


def on_tick(store, now):
    last = _state['last']
    if last and now < last - timedelta(minutes=1):
        rewind(store, now)
    _state['last'] = now
    if _t.time() - _state['real'] < 3:
        return
    _state['real'] = _t.time()
    sync(store, now, collect(store, now))


def _rows(store, now):
    rows = store.q('select * from exceptions_items order by first_seen desc')
    for r in rows:
        r['key'] = r['ex_key']
        r['breached'] = r['status'] in OPEN and r['due_at'] is not None and now > r['due_at']
        r['age_min'] = int((now - (r['first_seen'] or now)).total_seconds() // 60)
        r['due_min'] = int((r['due_at'] - now).total_seconds() // 60) if r['due_at'] and r['status'] in OPEN else None
        r['screen'] = SOURCE_SCREEN.get(r['source'], r['source'])
    return rows


SEV_ORDER = {'high': 0, 'medium': 1, 'low': 2}


def r_queue(app, a):
    now = live.now(app.store)
    sync(app.store, now, collect(app.store, now, app))
    rows = _rows(app.store, now)
    allrows = rows
    view = a.get('view') or 'open'
    if view == 'open':
        rows = [r for r in rows if r['status'] in OPEN]
    elif view == 'done':
        rows = [r for r in rows if r['status'] not in OPEN]
    for k, col in (('source', 'source'), ('severity', 'severity'), ('team', 'team'), ('status', 'status'), ('assignee', 'assignee')):
        if a.get(k):
            v = a[k]
            rows = [r for r in rows if (r[col] or '') == ('' if v == '(unassigned)' else v)]
    if a.get('breached') == '1':
        rows = [r for r in rows if r['breached']]
    q = (a.get('q') or '').lower()
    if q:
        rows = [r for r in rows if q in ' '.join(str(r.get(c) or '') for c in ('title', 'detail', 'trade_id', 'ref_id', 'source', 'kind', 'assignee')).lower()]
    rows.sort(key=lambda r: (r['status'] not in OPEN, SEV_ORDER.get(r['severity'], 3), r['due_at'] or datetime.max))
    op = [r for r in allrows if r['status'] in OPEN]
    k = dict(open=len(op), high=sum(r['severity'] == 'high' for r in op), breached=sum(r['breached'] for r in allrows),
             new=sum(r['status'] == 'new' for r in allrows), in_progress=sum(r['status'] == 'in progress' for r in allrows),
             unassigned=sum(not r['assignee'] for r in op),
             resolved_today=sum(r['status'] in ('resolved', 'closed') and r['resolved_at'] is not None and r['resolved_at'].date() == LIVE for r in allrows),
             auto_resolved=sum(bool(r['auto_resolved']) and r['status'] == 'resolved' for r in allrows),
             still_at_source=sum(r['status'] in ('resolved', 'closed') and bool(r['at_source']) for r in allrows),
             usd_open=round(sum(abs(r['amount_usd'] or 0) for r in op), 2))
    by_source = {}
    for r in op:
        s = by_source.setdefault(r['source'], dict(source=r['source'], open=0, high=0, breached=0, screen=r['screen']))
        s['open'] += 1; s['high'] += r['severity'] == 'high'; s['breached'] += r['breached']
    return dict(now=now, rows=rows, kpis=k, by_source=sorted(by_source.values(), key=lambda s: -s['open']),
                sources=sorted({r['source'] for r in allrows}), teams=sorted({r['team'] for r in allrows if r['team']}),
                people=PEOPLE, statuses=list(STATUSES))


def r_item(app, a):
    now = live.now(app.store)
    k = a.get('key')
    r = next((x for x in _rows(app.store, now) if x['ex_key'] == k), None)
    if not r:
        raise KeyError(k)
    r['log'] = app.store.q('select * from exceptions_log where ex_key = ? order by ts, rowid', [k])
    if r['trade_id']:
        r['trade'] = (app.store.q('select trade_id, product, book, cpty_name, ccy, notional, trade_date, trade_time, instrument from trades where trade_id = ?',
                                  [r['trade_id']]) or [None])[0]
        r['messages'] = app.store.q(f"""select msg_id, msg_type, step, sent_at, status from messages where trade_id = ? and {live.vis_ts('sent_at')}
                                        order by sent_at desc limit 12""", [r['trade_id'], now])
        r['changes'] = app.store.q("select change_id, ts, system, table_name, field, old_value, new_value, reason from changes where trade_id = ? and status = 'active' order by change_id",
                                   [r['trade_id']])
    if r['ref_type'] == 'message' and r['ref_id']:
        r['ref_message'] = r['ref_id']
    return r


def r_update(app, b):
    now = live.now(app.store)
    k = b.get('key')
    r = app.store.q('select * from exceptions_items where ex_key = ?', [k])
    if not r:
        raise KeyError(k)
    r = r[0]
    who = b.get('author') or 'Operations user'
    sets, p = [], []
    if b.get('status') and b['status'] != r['status']:
        st = b['status']
        if st not in STATUSES:
            raise ValueError('status is new, in progress, resolved or closed')
        sets.append('status = ?'); p.append(st)
        if st == 'resolved':
            sets += ['resolved_at = ?', 'auto_resolved = false']; p.append(now)
        elif st == 'closed':
            sets += ['closed_at = ?', 'resolved_at = coalesce(resolved_at, ?)']; p += [now, now]
        else:
            sets += ['resolved_at = null', 'closed_at = null', 'auto_resolved = false']
        _log(app.store, k, now, who, 'status', f"{r['status']} to {st}")
    if 'assignee' in b and (b['assignee'] or None) != r['assignee']:
        sets.append('assignee = ?'); p.append(b['assignee'] or None)
        _log(app.store, k, now, who, 'assigned', f"to {b['assignee'] or 'nobody'}")
        if r['status'] == 'new' and b['assignee'] and not b.get('status'):
            sets.append("status = 'in progress'")
            _log(app.store, k, now, who, 'status', 'new to in progress')
    if b.get('team') and b['team'] != r['team']:
        sets += ['team = ?', 'team_set = true']; p.append(b['team'])
        _log(app.store, k, now, who, 'team', f"{r['team']} to {b['team']}")
    if b.get('comment'):
        _log(app.store, k, now, who, 'comment', str(b['comment'])[:2000])
    if sets:
        app.store.x(f"update exceptions_items set {', '.join(sets)}, updated_at = ? where ex_key = ?", p + [now, k])
    live.emit(app.store, 'exception_update', f"Exception updated by {who}: {r['title']}", sim_ts=now, source='exceptions',
              ref_type='exception', ref_id=k, trade_id=r['trade_id'], detail={k2: b.get(k2) for k2 in ('status', 'assignee', 'team') if b.get(k2)})
    return r_item(app, {'key': k})


def r_summary(app, a):
    now = live.now(app.store)
    rows = _rows(app.store, now)
    op = [r for r in rows if r['status'] in OPEN]
    return dict(open=len(op), high=sum(r['severity'] == 'high' for r in op), breached=sum(r['breached'] for r in op))


ROUTES = {'GET /api/exceptions/queue': r_queue, 'GET /api/exceptions/item': r_item, 'POST /api/exceptions/update': r_update,
          'GET /api/exceptions/summary': r_summary}
