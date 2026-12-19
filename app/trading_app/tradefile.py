"""Trade file, version 2, in the Atlas layout (atlas.naurois.net, December 15, 2026 update).

The Atlas now keeps every trade as a trade file that holds the facts, and draws the trade screen from a `display` template
bound to them: each value on the screen is ["tpl", "<format>", [[<path>, <fmt>], ...]] where a path reads the trade file
(`econ:<label>`, `dates/<key>`, `party_details/<i>/<field>`, `identifiers/<i>/value`). The screen is the template resolved
against the file, so a change to a fact shows on every place that uses it.

This module builds the same layout for a Hargrove trade from the working tables:
  econ          [label, value, 'in' | 'der', rule]: the booked inputs, then every value stated on the screen, with its
                provenance (s stated -> in, d derived -> der with the formula, i illustrative -> in, 'illustrative')
  dates         trade, effective or value, maturity, observation
  party_details role, name, LEI, BIC; parties: the roles
  identifiers   trade id, UTI, message references and UETRs, with the messages that carry them
  references    trade id, UTI, UETRs
  execution     facts read from the trade's messages (message id, type, sender, receiver, time, UETR)
  messages      the trade's messages (id, step, type)
  display       version 2: the screen with every value replaced by its binding
render(tf) resolves the display into the screen the renderer shows (static/atlas/atlas_screen.js, unchanged)."""
import json, copy
from datetime import date, datetime

VERSION = 2
TAG = {'s': 'in', 'd': 'der', 'i': 'in'}


def _txt(v):
    if v is None:
        return ''
    if isinstance(v, float):
        return f'{v:,.6f}'.rstrip('0').rstrip('.')
    return str(v)


class _File:
    def __init__(self):
        self.econ, self.idx = [], {}

    def bind(self, label, value, tag='s', why=''):
        """Record a screen value as an econ fact and return its binding."""
        value = '' if value is None else str(value)
        if value == '':
            return value
        base, k, lab = label, 1, label
        while lab in self.idx and self.econ[self.idx[lab]][1] != value:
            k += 1
            lab = f'{base} ({k})'
        if lab not in self.idx:
            rule = (why or '') if tag == 'd' else ('illustrative' if tag == 'i' else 'stated on the screen (display)')
            self.idx[lab] = len(self.econ)
            self.econ.append([lab, value, TAG.get(tag, 'in'), rule])
        return ['tpl', '{0}', [[f'econ:{lab}', '']]]


def _bind_val(F, label, v, tag='s', why=''):
    if isinstance(v, list):            # one value per perspective (bank, counterparty)
        return [_bind_val(F, f'{label}, view {i + 1}', x, tag, why) for i, x in enumerate(v)]
    return F.bind(label, v, tag, why)


def build(sb, tid, asof=None):
    """(trade file v2, screen as built from the tables). sb is a screens.ScreenBuilder."""
    screen = sb.build_direct(tid, asof)
    c = sb.ctx(tid, asof)
    t, prod = c['t'], c['prod'] or {}
    F = _File()
    # booked inputs first
    for lab, key in (('Product', 'product'), ('Instrument', 'instrument'), ('Direction', 'direction'), ('Currency', 'ccy'),
                     ('Notional', 'notional'), ('Second currency', 'ccy2'), ('Second notional', 'notional2'), ('Rate or price', 'rate'),
                     ('Value or effective date', 'value_date'), ('Maturity', 'maturity'), ('Book', 'book'), ('Counterparty', 'cpty_name')):
        if t.get(key) not in (None, ''):
            F.econ.append([lab, _txt(t[key]), 'in', 'booked in the front-office system (trades)'])
            F.idx[lab] = len(F.econ) - 1
    d = copy.deepcopy(screen)
    meta = d.pop('_meta', {})
    tr = d['trades'][0]
    nm = tr.get('sub') or prod.get('label') or 'Trade'
    tr['name'] = F.bind('Screen: name', tr['name'])
    tr['status'] = F.bind('Screen: status', tr['status'])
    tr['side'] = [F.bind(f'Screen: side, view {i + 1}', s) for i, s in enumerate(tr['side'])]
    tr['head'] = [[h[0], _bind_val(F, f'Screen: header, {h[0]}', h[1])] for h in tr.get('head', [])]
    for b in tr.get('blocks', []):
        bh = b['h'] if isinstance(b['h'], str) else b['h'][0]
        rows = []
        for r in b['rows']:
            lab = r[0] if isinstance(r[0], str) else r[0][0]
            tag, why = (r[2] if len(r) > 2 else 's'), (r[3] if len(r) > 3 else '')
            rows.append([r[0], _bind_val(F, f'Screen: {bh}, {lab}', r[1], tag, why)] + list(r[2:]))
        b['rows'] = rows
    # identifiers and parties
    idents, refs = [], []
    for lab, val in tr.get('ids', []):
        steps = [m['msg_id'] for m in c['msgs'] if val and val in (m.get('flow_id') or '')][:6]
        idents.append(dict(label=lab, value=val, source='screen', steps=steps))
        refs.append(dict(name=lab, value=val))
    for p in c['pay']:
        for k in ('uetr', 'end_to_end_id'):
            if p.get(k):
                idents.append(dict(label=f"{'UETR' if k == 'uetr' else 'EndToEndId'}, payment {md_(p.get('value_date'))}", value=p[k], source='payments', steps=[]))
                if k == 'uetr':
                    refs.append(dict(name='UETR', value=p[k]))
    tr['ids'] = [[r[0], ['tpl', '{0}', [[f'identifiers/{i}/value', '']]]] for i, r in enumerate(tr.get('ids', []))]
    pdet = [dict(label=r[0], name=r[1], lei=r[2], bic=r[3]) for r in d.get('parties', [])]
    d['parties'] = [[r[0]] + [['tpl', '{0}', [[f'party_details/{i}/{f}', '']]] if r[j + 1] else '' for j, f in enumerate(('name', 'lei', 'bic'))]
                    for i, r in enumerate(d.get('parties', []))]
    dates = {k: _txt(t.get(k)) for k in ('trade_date', 'value_date', 'maturity') if t.get(k)}
    dates['observation'] = str(c['asof'])
    execution = []
    for m in c['msgs']:
        src = f"stated in the trade file (message {m['msg_type']} ({m['msg_id']}), {m['step'] or m['event']})"
        execution.append([f"{m['msg_id']} sent", _txt(m['sent_at']), 'time', src])
        if m.get('sender'):
            execution.append([f"{m['msg_id']} sender", m['sender'], 'id', src])
        if m.get('receiver'):
            execution.append([f"{m['msg_id']} receiver", m['receiver'], 'id', src])
    tf = dict(id=f'HGB/{tid}', title=f"{nm}, {t.get('instrument') or ''}".strip(', '), cls=t.get('family'), trade_date=_txt(t.get('trade_date')),
              parties=[dict(role=p['label'], name=p['name']) for p in pdet], references=refs, econ=F.econ, dates=dates,
              coverage='inputs, dates and every screen value', as_of=str(c['asof']), party_details=pdet, identifiers=idents,
              reporting=[dict(where=r[0], what=r[1], when=r[2], identifier=r[3]) for r in tr.get('report', []) if len(r) >= 4],
              risk=[dict(label=r[0], value=r[1] if isinstance(r[1], str) else r[1][0]) for r in tr.get('risk', [])],
              settlement=[dict(payment=r[0], rail=r[1], amount=r[2], date=r[3]) for r in d.get('pay', [])],
              messages=[dict(msg_id=m['msg_id'], step=m['step'] or m['event'], type=m['msg_type'], direction=m['direction']) for m in c['msgs']],
              execution=execution, issue_facts=[],
              display=dict(version=VERSION, screen=dict(pid=tid, parties=d['parties'], life=None), trades=[tr]),
              _screen=dict(pay=d.get('pay', []), life=d.get('life', []), refs=d.get('refs', {})), _meta=meta)
    return tf, screen


def md_(v):
    if not v:
        return ''
    if isinstance(v, str):
        v = date.fromisoformat(v[:10])
    return v.strftime('%m/%d/%y')


def _get(tf, path):
    if path.startswith('econ:'):
        lab = path[5:]
        for r in tf['econ']:
            if r[0] == lab:
                return r[1]
        return ''
    cur = tf
    for p in path.split('/'):
        cur = cur[int(p)] if isinstance(cur, list) else cur.get(p, '')
    return '' if cur is None else cur


def resolve(tf, v):
    if isinstance(v, list) and len(v) == 3 and v[0] == 'tpl' and isinstance(v[1], str):
        return v[1].format(*[_txt(_get(tf, p[0])) for p in v[2]])
    if isinstance(v, list):
        return [resolve(tf, x) for x in v]
    if isinstance(v, dict):
        return {k: resolve(tf, x) for k, x in v.items()}
    return v


def render(tf):
    """The trade screen drawn from the trade file: the display resolved against the facts."""
    dp = tf['display']
    tr = resolve(tf, copy.deepcopy(dp['trades'][0]))
    tr['docs'] = list(tr.get('docs') or []) + [['Trade file', 'Version 2, Atlas layout: the facts and the bindings this screen is drawn from',
                                                  f"TF|{dp['screen']['pid']}"]]
    extra = tf.get('_screen', {})
    return {'trades': [tr], 'pay': extra.get('pay', []), 'life': extra.get('life', []), 'parties': resolve(tf, dp['screen']['parties']),
            'refs': extra.get('refs', {}), '_meta': dict(tf.get('_meta', {}), trade_file_version=VERSION, drawn_from='trade file display')}


def public(tf):
    """The trade file as served: without the private keys."""
    return {k: v for k, v in tf.items() if not k.startswith('_')}
