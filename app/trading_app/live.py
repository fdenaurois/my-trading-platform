"""Live layer: a simulated clock on the live day (Tue 15 Dec 2026), an event log, and the contract for operations modules.

Clock
  The live day runs from 07:00 to 19:00 on 2026-12-15. The clock starts paused at 07:00 after a reset; play, pause, speed
  (simulated seconds per real second) and jumps go through POST /api/clock. Anything stamped on the live day after the
  clock (trades, messages, workflow steps) is not visible yet; it appears when the clock passes its time. Data dated before
  the live day is always visible.

Events
  `events` holds everything that happens on the live day, past or scheduled: a new trade, a message, a workflow step.
  emit() adds one (now, or scheduled at a later sim_ts). The ticker releases due events in time order and gives each a
  `seq`; the browser receives released events over Server-Sent Events (GET /api/stream) and the screens refresh.

Operations modules (trading_app/<block>/*.py), discovered at runtime and reloaded when they change. Each may define:
  ROUTES      {'GET /api/x/list': fn(app, args) -> json, 'POST /api/x/act': fn(app, body) -> json}
  init(store, reset)            create or rebuild its own tables (reset=True after a reset of the working copy)
  on_tick(store, now)           progress its workflow as the clock moves (called about twice a second)
  exceptions(store, now)        open breaks for the exceptions queue: list of dicts with
                                source, kind, ref_type, ref_id, trade_id, severity (high, medium, low), opened_at, due_at,
                                owner, title, detail, amount_usd, ccy, and optionally screen (the nav id to open)
  on_rewind(store, at)          the clock went back to 07:00: drop workflow state stamped after `at`
  Events created by a user action carry detail {'_action': True} (emit(..., action=True)); going back to 07:00 removes them,
  while scheduled events replay. live.cancel() removes a scheduled event a user action overtook; emit_many() inserts in bulk.
  Modules own their tables (prefix them with the module name) and never change another module's tables."""
import os, json, glob, importlib, threading, traceback
from datetime import date, datetime, timedelta

LIVE_DAY = date(2026, 12, 15)
DAY_START = datetime(2026, 12, 15, 7, 0)
DAY_END = datetime(2026, 12, 15, 19, 0)
HERE = os.path.dirname(os.path.abspath(__file__))
_lock = threading.RLock()


# ---------------- tables
def ensure(store, reset=False):
    if reset:
        store.x('drop table if exists sim_clock')
        store.x('drop table if exists events')
    store.x("""create table if not exists sim_clock (id integer, now_ts timestamp, running boolean, speed double, anchor_real timestamp)""")
    store.x("""create table if not exists events (event_id bigint, seq bigint, sim_ts timestamp, kind varchar, source varchar, ref_type varchar,
               ref_id varchar, trade_id varchar, title varchar, detail_json varchar, created_real timestamp)""")
    if not store.q('select count(*) n from sim_clock')[0]['n']:
        store.x('insert into sim_clock values (1, ?, false, 60.0, ?)', [DAY_START, datetime.now()])
        seed(store)


def seed(store):
    """Events for what the base data already holds on the live day: trades booked and messages sent or received."""
    for t in store.q("select trade_id, trade_time, product, cpty_name, direction, instrument from trades where trade_date = ?", [LIVE_DAY]):
        hh, mm = map(int, t['trade_time'].split(':'))
        emit(store, 'trade', f"New trade {t['trade_id']}: {t['product']}, {t['cpty_name']}", sim_ts=datetime(2026, 12, 15, hh, mm),
             source='blotter', ref_type='trade', ref_id=t['trade_id'], trade_id=t['trade_id'], detail={'direction': t['direction'], 'instrument': t['instrument']})
    for m in store.q("select msg_id, trade_id, event, step, msg_type, sent_at from messages where cast(sent_at as date) = ?", [LIVE_DAY]):
        emit(store, 'message', f"{m['msg_type']}: {m['step']}", sim_ts=m['sent_at'], source='messages', ref_type='message',
             ref_id=m['msg_id'], trade_id=m['trade_id'], detail={'event': m['event']})


# ---------------- clock
def now(store):
    r = store.q('select * from sim_clock where id = 1')
    if not r:
        return DAY_START
    c = r[0]
    t = c['now_ts']
    if c['running']:
        t = t + timedelta(seconds=(datetime.now() - c['anchor_real']).total_seconds() * c['speed'])
    return min(max(t, DAY_START), DAY_END)


def clock(store):
    c = store.q('select * from sim_clock where id = 1')[0]
    n = now(store)
    return {'now': n.isoformat(), 'day': LIVE_DAY.isoformat(), 'start': DAY_START.isoformat(), 'end': DAY_END.isoformat(),
            'running': bool(c['running']) and n < DAY_END, 'speed': c['speed']}


REWIND_HOOKS = []          # filled by server: called after start_of_day with (store, now)


def set_clock(store, action, speed=None, ts=None):
    _rewind = False
    with _lock:
        n = now(store)
        if action == 'play':
            store.x('update sim_clock set now_ts = ?, running = true, anchor_real = ? where id = 1', [n, datetime.now()])
        elif action == 'pause':
            store.x('update sim_clock set now_ts = ?, running = false, anchor_real = ? where id = 1', [n, datetime.now()])
        elif action == 'speed':
            store.x('update sim_clock set now_ts = ?, speed = ?, anchor_real = ? where id = 1', [n, float(speed), datetime.now()])
        elif action == 'jump':                # forward only: the past has happened
            t = max(n, min(DAY_END, datetime.fromisoformat(ts)))
            store.x('update sim_clock set now_ts = ?, anchor_real = ? where id = 1', [t, datetime.now()])
        elif action == 'start_of_day':        # back to 07:00: scheduled events replay; events from user actions are removed
            store.x('update sim_clock set now_ts = ?, running = false, anchor_real = ? where id = 1', [DAY_START, datetime.now()])
            store.x("delete from events where sim_ts > ? and detail_json like '%\"_action\": true%'", [DAY_START])
            store.x('update events set seq = null where sim_ts > ?', [DAY_START])
            _rewind = True
        else:
            raise ValueError(f'unknown clock action {action}')
    if _rewind:
        for h in REWIND_HOOKS:
            h(store, DAY_START)
    return clock(store)


# ---------------- events
def emit(store, kind, title, sim_ts=None, source='', ref_type=None, ref_id=None, trade_id=None, detail=None, action=False):
    if action:
        detail = dict(detail or {}, _action=True)
    with _lock:
        ts = sim_ts or now(store)
        eid = store.q('select coalesce(max(event_id), 0) + 1 n from events')[0]['n']
        store.x('insert into events values (?, null, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [eid, ts, kind, source, ref_type, ref_id, trade_id, title, json.dumps(detail or {}, default=str), datetime.now()])
    return eid


def emit_many(store, rows):
    """Insert many events at once (fast path for feeds): rows of dicts with the emit() arguments."""
    with _lock:
        eid = store.q('select coalesce(max(event_id), 0) n from events')[0]['n']
        n = now(store)
        vals = []
        for i, r in enumerate(rows, 1):
            vals.append([eid + i, r.get('sim_ts') or n, r['kind'], r.get('source', ''), r.get('ref_type'), r.get('ref_id'), r.get('trade_id'),
                         r['title'], json.dumps(r.get('detail') or {}, default=str), datetime.now()])
        if vals:
            store.xmany('insert into events values (?, null, ?, ?, ?, ?, ?, ?, ?, ?, ?)', vals)
    return len(vals)


def cancel(store, ref_id, kind=None, source=None):
    """Remove scheduled events that have not been released yet (a user action overtook a scheduled step)."""
    w, p = ['seq is null', 'ref_id = ?'], [ref_id]
    if kind:
        w.append('kind = ?'); p.append(kind)
    if source:
        w.append('source = ?'); p.append(source)
    with _lock:
        n = store.q(f"select count(*) n from events where {' and '.join(w)}", p)[0]['n']
        store.x(f"delete from events where {' and '.join(w)}", p)
    return n


def release(store):
    """Give a release number to every event now due, in time order. Returns how many were released."""
    with _lock:
        n = now(store)
        due = store.q('select event_id from events where seq is null and sim_ts <= ? order by sim_ts, event_id', [n])
        if not due:
            return 0
        s = store.q('select coalesce(max(seq), 0) s from events')[0]['s']
        for i, e in enumerate(due, 1):
            store.x('update events set seq = ? where event_id = ?', [s + i, e['event_id']])
        return len(due)


def events_since(store, seq=0, limit=200):
    return store.q('select seq, event_id, sim_ts, kind, source, ref_type, ref_id, trade_id, title, detail_json from events '
                   'where seq > ? order by seq limit ?', [int(seq), int(limit)])


def recent(store, limit=50):
    return store.q('select seq, event_id, sim_ts, kind, source, ref_type, ref_id, trade_id, title from events where seq is not null '
                   'order by seq desc limit ?', [int(limit)])


# ---------------- visibility on the live day
def vis_ts(col):
    """SQL condition: a timestamp column is visible at the clock. Pass now(store) as the parameter."""
    return f"(cast({col} as date) < DATE '{LIVE_DAY.isoformat()}' or {col} <= ?)"


def vis_trade(alias='t'):
    """SQL condition: a trade is visible at the clock (trade_date before the live day, or booked by now). Pass the clock time 'HH:MM'."""
    return f"({alias}.trade_date < DATE '{LIVE_DAY.isoformat()}' or {alias}.trade_time <= ?)"


def hhmm(store):
    return now(store).strftime('%H:%M')


# ---------------- operations modules
BLOCKS = ('front_office', 'middle_office', 'operations', 'finance', 'reference_data')


def ops_names():
    out = []
    for blk in BLOCKS:
        d = os.path.join(HERE, blk)
        if os.path.isdir(d):
            for f in sorted(glob.glob(os.path.join(d, '*.py'))):
                bn = os.path.basename(f)[:-3]
                if bn != '__init__':
                    out.append(f'{blk}.{bn}')
    return out


_inited = set()


def ops(app):
    """The operations modules; a module seen for the first time (added while the service runs) gets init(reset=False)."""
    out = []
    for n in ops_names():
        try:
            m = app.mod(n)
            if n not in _inited:
                _inited.add(n)
                if hasattr(m, 'init'):
                    m.init(app.store, False)
            out.append((n, m))
        except Exception:
            traceback.print_exc()
    return out


def rewind(app, store, at):
    for n, m in ops(app):
        if hasattr(m, 'on_rewind'):
            try:
                m.on_rewind(store, at)
            except Exception:
                traceback.print_exc()


def init_all(app, reset=False):
    ensure(app.store, reset)
    _inited.update(ops_names())            # initialised below; ops() must not init them a second time
    for n, m in ops(app):
        if hasattr(m, 'init'):
            try:
                m.init(app.store, reset)
            except Exception:
                traceback.print_exc()
    release(app.store)


def tick(app):
    release(app.store)
    n = now(app.store)
    for name, m in ops(app):
        if hasattr(m, 'on_tick'):
            try:
                m.on_tick(app.store, n)
            except Exception:
                traceback.print_exc()
    release(app.store)


def route(app, method, path):
    key = f'{method} {path}'
    for name, m in ops(app):
        fn = getattr(m, 'ROUTES', {}).get(key)
        if fn:
            return fn
    return None


def exceptions(app):
    n = now(app.store)
    out = []
    for name, m in ops(app):
        if hasattr(m, 'exceptions'):
            try:
                for e in m.exceptions(app.store, n) or []:
                    e.setdefault('source', name.split('.')[-1])
                    out.append(e)
            except Exception:
                traceback.print_exc()
    return out


def ticker(app, stop):
    """Background thread: release due events and let the modules progress, about twice a second."""
    while not stop.wait(0.5):
        try:
            with _lock:
                tick(app)
        except Exception:
            traceback.print_exc()
