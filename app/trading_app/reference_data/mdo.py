"""Market data overrides (stream D, screen `mdo`).

Tables
  mdo_overrides   manual override requests on the close data (md_curves, md_fx, md_bond_prices, md_futures_repo, md_fixings):
                  dataset, key, field, the close value when requested, the override value, reason, requester, expiry
  mdo_steps       approve, reject, withdraw, close (end an override), extend (new expiry)

An active override replaces the close of its date in valuation (ops_recalc.py revalues P&L, risk and the GL); the md_* tables keep the vendor values."""
import json
from datetime import datetime, date, time, timedelta
from .. import live

D = live.LIVE_DAY
SLA_MIN = 60
CLOSE_AT = datetime(2026, 12, 15, 17, 30)        # the live day's close data is published at 17:30
DATASETS = {
    'md_curves': dict(label='Curves (zero rates)', keys=['ccy', 'curve', 'tenor'], fields=['zero_rate_pct'], order='ccy, curve, years'),
    'md_fx': dict(label='FX spot and forward points', keys=['pair'], fields=['spot', 'points_1M', 'points_3M', 'points_6M', 'points_1Y'], order='pair'),
    'md_bond_prices': dict(label='Bond prices', keys=['security_id'], fields=['clean_price', 'yield_pct'], extra=['name'], order='security_id'),
    'md_futures_repo': dict(label='Futures settlement and repo rates', keys=['contract'], fields=['settlement_price'], order='contract'),
    'md_fixings': dict(label='Rate fixings', keys=['index'], fields=['fixing_pct'], order='index'),
}
_SIG = {}


def T(h, m=0, d=15):
    return datetime(2026, 12, d, h, m)


def _has(store, t):
    return store.q('select count(*) n from information_schema.tables where table_name = ?', [t])[0]['n'] > 0


def _ready(store):
    if not _has(store, 'mdo_steps'):
        init(store, False)


def _ts(v):
    if v in (None, ''):
        return None
    s = str(v).strip().replace(' ', 'T')
    if len(s) <= 5 and ':' in s:
        hh, mm = s.split(':')
        return datetime(D.year, D.month, D.day, int(hh), int(mm))
    return datetime.fromisoformat(s[:19])


def close_value(store, dataset, key, field):
    ds = DATASETS[dataset]
    where = ' and '.join(f'cast("{k}" as varchar) = ?' for k in ['date'] + ds['keys'])
    r = store.q(f'select "{field}" v from {dataset} where {where}', [str(key['date'])] + [str(key[k]) for k in ds['keys']])
    return r[0]['v'] if r else None


def key_label(dataset, key):
    return f"{key['date']} " + ' '.join(str(key[k]) for k in DATASETS[dataset]['keys'])


# ---------------------------------------------------------------- init
def init(store, reset=False):
    if reset:
        store.x('drop table if exists mdo_overrides')
        store.x('drop table if exists mdo_steps')
    store.x("""create table if not exists mdo_overrides (ovr_id varchar, dataset varchar, key_json varchar, key_label varchar, field varchar,
               close_value double, override_value double, reason varchar, requested_by varchar, requested_at timestamp, expiry_at timestamp, origin varchar)""")
    store.x("""create table if not exists mdo_steps (step_id integer, ovr_id varchar, action varchar, actor varchar, ts timestamp, note varchar,
               new_expiry timestamp, origin varchar)""")
    if not store.q('select count(*) n from mdo_overrides')[0]['n']:
        seed(store)


def seed(store):
    def ovr(oid, ds, key, field, value, reason, by, at, exp):
        cv = close_value(store, ds, key, field)
        store.x('insert into mdo_overrides values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                [oid, ds, json.dumps(key, default=str), key_label(ds, key), field, cv, value, reason, by, at, exp, 'scheduled'])

    ovr('MO-0001', 'md_fx', dict(date='2026-12-11', pair='USDCAD'), 'points_1Y', -201.50,
        'Vendor 1-year USDCAD points out of line with the 6-month and the broker run at the close; broker mid used',
        'Leah Novak', datetime(2026, 12, 11, 17, 20), datetime(2026, 12, 14, 18, 0))
    store.x('insert into mdo_steps values (1, ?, ?, ?, ?, ?, ?, ?)',
            ['MO-0001', 'approve', 'Nadia Petrov', datetime(2026, 12, 11, 17, 45), 'Broker run attached; approved to the next close', None, 'scheduled'])
    nfu = close_value(store, 'md_bond_prices', dict(date='2026-12-14', security_id='ZZNFU0031061'), 'clean_price')
    ovr('MO-0002', 'md_bond_prices', dict(date='2026-12-14', security_id='ZZNFU0031061'), 'clean_price', round((nfu or 97.0) + 0.18, 4),
        'Vendor price unchanged since 10 Dec; replaced with the average of two dealer quotes received at the close', 'Leah Novak', T(7, 45), T(18, 0))
    eur30 = close_value(store, 'md_curves', dict(date='2026-12-14', ccy='EUR', curve='OIS', tenor='30Y'), 'zero_rate_pct')
    ovr('MO-0003', 'md_curves', dict(date='2026-12-14', ccy='EUR', curve='OIS', tenor='30Y'), 'zero_rate_pct', round((eur30 or 3.0) + 0.008, 5),
        'Curve check flags the vendor 30-year point as stale; broker screen level at the close used instead', 'Leah Novak', T(11, 0), T(18, 0))
    for r in store.q('select * from mdo_overrides where requested_at > ?', [live.DAY_START]):
        _emit(store, r['ovr_id'], f"Market data override {r['ovr_id']} requested by {r['requested_by']}: {r['dataset']} {r['key_label']} {r['field']}", r['requested_at'])


def _emit(store, oid, title, ts):
    live.emit(store, 'md_override', title, sim_ts=ts, source='mdo', ref_type='md_override', ref_id=oid)


# ---------------------------------------------------------------- derived
def overrides(store, now, ids=None):
    rows = store.q(f"select * from mdo_overrides where {live.vis_ts('requested_at')} order by requested_at", [now])
    if ids:
        rows = [r for r in rows if r['ovr_id'] in ids]
    by = {}
    for s in store.q(f"select * from mdo_steps where {live.vis_ts('ts')} order by ts, step_id", [now]):
        by.setdefault(s['ovr_id'], []).append(s)
    for r in rows:
        ss = by.get(r['ovr_id'], [])
        r['steps'] = ss
        r['key'] = json.loads(r['key_json'])
        dec = next((s for s in ss if s['action'] in ('approve', 'reject', 'withdraw')), None)
        r['decision'] = dec
        exp = r['expiry_at']
        for s in ss:
            if s['action'] == 'extend' and s['new_expiry']:
                exp = s['new_expiry']
        r['expiry_now'] = exp
        closed = next((s for s in ss if s['action'] == 'close'), None)
        r['closed'] = closed
        if not dec:
            st = 'pending approval'
        elif dec['action'] != 'approve':
            st = {'reject': 'rejected', 'withdraw': 'withdrawn'}[dec['action']]
        elif closed:
            st = 'closed'
        elif exp and now >= exp:
            st = 'expired'
        else:
            st = 'active'
        r['status'] = st
        r['current_close'] = close_value(store, r['dataset'], r['key'], r['field'])
        base = r['current_close'] if r['current_close'] is not None else r['close_value']
        r['diff'] = None if base is None or r['override_value'] is None else r['override_value'] - base
        r['diff_pct'] = None if not base or r['diff'] is None else 100 * r['diff'] / abs(base)
        r['sla_due'] = r['requested_at'] + timedelta(minutes=SLA_MIN)
    return rows


# ---------------------------------------------------------------- live
def on_tick(store, now):
    _ready(store)


def badge(store, now):
    _ready(store)
    rs = overrides(store, now)
    n = sum(1 for r in rs if r['status'] in ('pending approval', 'expired'))
    late = any(r['status'] == 'expired' or (r['status'] == 'pending approval' and now > r['sla_due']) for r in rs)
    return n, 'bad' if late else ('warn' if n else 'ok')


def exceptions(store, now):
    _ready(store)
    out = []
    for r in overrides(store, now):
        if r['status'] == 'pending approval' and now > r['sla_due']:
            out.append(dict(source='mdo', kind='approval past SLA', ref_type='md_override', ref_id=r['ovr_id'], trade_id=None, severity='medium',
                            opened_at=r['requested_at'], due_at=r['sla_due'], owner='Product control',
                            title=f"Market data override {r['ovr_id']} awaiting approval for more than {SLA_MIN} minutes",
                            detail=f"{r['dataset']} {r['key_label']} {r['field']}: close {r['close_value']}, override {r['override_value']}. {r['reason']}",
                            amount_usd=None, ccy=None))
        if r['status'] == 'expired':
            out.append(dict(source='mdo', kind='override expired', ref_type='md_override', ref_id=r['ovr_id'], trade_id=None, severity='medium',
                            opened_at=r['expiry_now'], due_at=None, owner='Market data',
                            title=f"Market data override {r['ovr_id']} expired and still flagged",
                            detail=f"{r['dataset']} {r['key_label']} {r['field']} expired {r['expiry_now']:%d %b %H:%M}: close it or extend it with a new approval",
                            amount_usd=None, ccy=None))
        if r['status'] == 'active' and r['expiry_now'] and now >= r['expiry_now'] - timedelta(minutes=60):
            out.append(dict(source='mdo', kind='override expiring', ref_type='md_override', ref_id=r['ovr_id'], trade_id=None, severity='low',
                            opened_at=r['expiry_now'] - timedelta(minutes=60), due_at=r['expiry_now'], owner='Market data',
                            title=f"Market data override {r['ovr_id']} expires at {r['expiry_now']:%H:%M}",
                            detail=f"{r['dataset']} {r['key_label']} {r['field']}", amount_usd=None, ccy=None))
    return out


# ---------------------------------------------------------------- routes
def _brief(r):
    d = {k: r[k] for k in ('ovr_id', 'dataset', 'key_label', 'field', 'close_value', 'current_close', 'override_value', 'diff', 'diff_pct', 'reason',
                           'requested_by', 'requested_at', 'status')}
    d['expiry_at'] = r['expiry_now']
    d['decided_by'] = r['decision']['actor'] if r['decision'] else None
    d['decided_at'] = r['decision']['ts'] if r['decision'] else None
    d['closed_by'] = r['closed']['actor'] if r['closed'] else None
    d['key'] = r['key']
    return d


def r_overrides(app, a):
    s = app.store
    _ready(s)
    rows = [_brief(r) for r in overrides(s, live.now(s))]
    if a.get('status') == 'open':
        rows = [r for r in rows if r['status'] in ('pending approval', 'active', 'expired')]
    elif a.get('status'):
        rows = [r for r in rows if r['status'] == a['status']]
    if a.get('dataset'):
        rows = [r for r in rows if r['dataset'] == a['dataset']]
    rows.sort(key=lambda r: r['requested_at'], reverse=True)
    return rows


def r_override(app, a):
    s = app.store
    _ready(s)
    rs = overrides(s, live.now(s), [a['id']])
    if not rs:
        raise KeyError(a['id'])
    d = _brief(rs[0])
    d['steps'] = rs[0]['steps']
    d['history'] = s.q(f'select date, "{rs[0]["field"]}" v from {rs[0]["dataset"]} where ' +
                       ' and '.join(f'cast("{k}" as varchar) = ?' for k in DATASETS[rs[0]['dataset']]['keys']) + ' order by date desc limit 8',
                       [str(rs[0]['key'][k]) for k in DATASETS[rs[0]['dataset']]['keys']])
    return d


def _dates(store, dataset, now):
    ds = [r['d'] for r in store.q(f'select distinct date d from {dataset} order by 1 desc')]
    return [d for d in ds if d < D or now >= CLOSE_AT]


def r_data(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    dataset = a.get('dataset') or 'md_curves'
    if dataset not in DATASETS:
        raise ValueError('unknown dataset')
    ds = DATASETS[dataset]
    dates = _dates(s, dataset, now)
    d = a.get('date') or (str(dates[0]) if dates else None)
    if d and date.fromisoformat(d[:10]) not in dates:
        raise ValueError(f'the close of {d} is not available yet')
    cols = ds['keys'] + ds.get('extra', []) + ds['fields']
    rows = s.q(f"select {', '.join(chr(34) + c + chr(34) for c in cols)} from {dataset} where date = ? order by {ds['order']}", [d]) if d else []
    ov = [r for r in overrides(s, now) if r['dataset'] == dataset and str(r['key']['date']) == str(d)[:10]]
    for r in rows:
        r['_key'] = '|'.join(str(r[k]) for k in ds['keys'])
        r['_overrides'] = {}
        for o in ov:
            if all(str(o['key'][k]) == str(r[k]) for k in ds['keys']):
                r['_overrides'][o['field']] = dict(ovr_id=o['ovr_id'], value=o['override_value'], status=o['status'])
    return dict(dataset=dataset, label=ds['label'], date=d, dates=dates, keys=ds['keys'], fields=ds['fields'], extra=ds.get('extra', []), rows=rows,
                datasets={k: v['label'] for k, v in DATASETS.items()},
                note='An active override replaces the close of its date in valuation; P&L, risk and the GL are recalculated. FX forward points and repo rates are flagged only.')


def r_summary(app, a):
    s = app.store
    _ready(s)
    now = live.now(s)
    rs = overrides(s, now)
    return dict(pending=sum(1 for r in rs if r['status'] == 'pending approval'), active=sum(1 for r in rs if r['status'] == 'active'),
                expired=sum(1 for r in rs if r['status'] == 'expired'), closed=sum(1 for r in rs if r['status'] == 'closed'),
                rejected=sum(1 for r in rs if r['status'] in ('rejected', 'withdrawn')), late=len(exceptions(s, now)))


def r_request(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        actor = (b.get('actor') or '').strip()
        if not actor:
            raise ValueError('choose who is acting')
        dataset = b.get('dataset')
        if dataset not in DATASETS:
            raise ValueError('unknown dataset')
        ds = DATASETS[dataset]
        key = dict(b.get('key') or {})
        if 'date' not in key or any(k not in key for k in ds['keys']):
            raise ValueError('key needs date and ' + ', '.join(ds['keys']))
        if date.fromisoformat(str(key['date'])[:10]) not in _dates(s, dataset, now):
            raise ValueError('that close is not available')
        field = b.get('field')
        if field not in ds['fields']:
            raise ValueError('field is one of ' + ', '.join(ds['fields']))
        cv = close_value(s, dataset, key, field)
        if cv is None:
            raise ValueError('no close value for that key')
        try:
            val = float(b.get('value'))
        except (TypeError, ValueError):
            raise ValueError('the override value must be a number')
        if val == cv:
            raise ValueError('the override equals the close value')
        if not (b.get('reason') or '').strip():
            raise ValueError('give the reason')
        exp = _ts(b.get('expiry_at'))
        if not exp or exp <= now:
            raise ValueError('give an expiry after the current time')
        if any(r['dataset'] == dataset and r['key'] == key and r['field'] == field and r['status'] in ('pending approval', 'active')
               for r in overrides(s, now)):
            raise ValueError('that value already has an open override')
        n = s.q("select coalesce(max(cast(substr(ovr_id, 4) as integer)), 0) + 1 n from mdo_overrides")[0]['n']
        oid = f'MO-{n:04d}'
        s.x('insert into mdo_overrides values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [oid, dataset, json.dumps(key, default=str), key_label(dataset, key), field, cv, val, b['reason'].strip(), actor, now, exp, 'user'])
        _emit(s, oid, f"Market data override {oid} requested by {actor}: {dataset} {key_label(dataset, key)} {field}", now)
    return {'ok': True, 'ovr_id': oid}


def r_decide(app, b):
    s = app.store
    with live._lock:
        _ready(s)
        now = live.now(s)
        rs = overrides(s, now, [b.get('ovr_id')])
        if not rs:
            raise ValueError('override not found')
        r = rs[0]
        actor, action = (b.get('actor') or '').strip(), b.get('action')
        note = (b.get('note') or '').strip()
        new_exp = None
        if not actor:
            raise ValueError('choose who is acting')
        if action in ('approve', 'reject', 'withdraw'):
            if r['status'] != 'pending approval':
                raise ValueError(f"the override is {r['status']}")
            if action in ('approve', 'reject') and actor == r['requested_by']:
                raise ValueError(f"four-eyes rule: {actor} requested the override and cannot approve or reject it")
            if action == 'withdraw' and actor != r['requested_by']:
                raise ValueError('only the requester can withdraw')
            if action == 'approve' and r['expiry_now'] and r['expiry_now'] <= now:
                raise ValueError('the requested expiry has passed; ask for a new override')
        elif action == 'close':
            if r['status'] not in ('active', 'expired'):
                raise ValueError(f"the override is {r['status']}")
        elif action == 'extend':
            if r['status'] not in ('active', 'expired'):
                raise ValueError(f"the override is {r['status']}")
            if actor == r['requested_by']:
                raise ValueError('four-eyes rule: an extension is approved by someone other than the requester')
            new_exp = _ts(b.get('new_expiry'))
            if not new_exp or new_exp <= now:
                raise ValueError('give a new expiry after the current time')
            if not note:
                raise ValueError('give the reason for the extension')
        else:
            raise ValueError('action is approve, reject, withdraw, close or extend')
        if action == 'reject' and not note:
            raise ValueError('give the reason for the rejection')
        sid = s.q('select coalesce(max(step_id), 0) + 1 n from mdo_steps')[0]['n']
        s.x('insert into mdo_steps values (?, ?, ?, ?, ?, ?, ?, ?)', [sid, r['ovr_id'], action, actor, now, note, new_exp, 'user'])
        verb = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn', 'close': 'closed', 'extend': 'extended'}[action]
        _emit(s, r['ovr_id'], f"Market data override {r['ovr_id']} {verb} by {actor}", now)
    return {'ok': True}


ROUTES = {
    'GET /api/mdo/overrides': r_overrides,
    'GET /api/mdo/override': r_override,
    'GET /api/mdo/data': r_data,
    'GET /api/mdo/summary': r_summary,
    'POST /api/mdo/request': r_request,
    'POST /api/mdo/decide': r_decide,
}
