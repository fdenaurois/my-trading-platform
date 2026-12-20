"""Trading Application local service: JSON API on the working DuckDB store plus the static UI.

    python -m trading_app.server [--port 7568] [--base ../data/base] [--work ../data/work/trading_app.duckdb]

GET  /api/meta                    dates, families, filter lists, products registry, systems, editable tables
GET  /api/blotter?...             rows or groups with totals (asof, family, q, book, cpty, ccy, status, product, changed,
                                  sort, dir, group, gkey, offset, limit)
GET  /api/screen?id=&asof=        Atlas trade-screen JSON for one trade, built from the tables
GET  /api/record?table=&key=      one editable row, for the amend form
GET  /api/message?id=             one message rendered (Swift MT, FpML, ISO 20022), with its fields explained and related messages
GET  /api/messages?...            message list (trade_id, event, msg_type, direction, ccy, date, q, limit)
GET  /api/report?id=              one daily output (GL journal, recon, flash, attribution, P&L to GL, trial balance, CCP margin,
                                  market data, risk) as columns, rows, total, CSV and notes
GET  /api/reports[?type=][&date=] report index
GET  /api/changes[?trade_id=][&answer_key=1]
POST /api/amend                   {table, key, field, value, system, author, reason, planted, scenario, expected_cause,
                                   expected_amount, expected_treatment}
POST /api/reset                   reload the base into the working copy (changes are archived); the clock goes back to 07:00
GET  /api/clock, POST /api/clock  simulated clock of the live day (15 Dec 2026): {action: play|pause|speed|jump|start_of_day, speed, ts}
GET  /api/stream                  Server-Sent Events: the clock every second and each event as the clock releases it
GET  /api/events?since=&limit=    released events after a release number; /api/events/recent for the latest
GET  /api/exceptions              open breaks from every operations module
GET  /api/ui/screens              the screen scripts and styles in static/screens, loaded by the shell
Operations modules (trading_app/<block>/*.py) add their own routes; see live.py for the contract."""
import os, sys, json, math, argparse, mimetypes, traceback
from datetime import date, datetime
from decimal import Decimal
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .db import Store, EDITABLE
from . import live
import threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(os.path.dirname(HERE), 'static')


def enc(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    if hasattr(o, 'item'):
        return o.item()
    return str(o)


def clean(o):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


class App:
    """Holds the store. screens.py and msgfmt.py are reloaded when they change on disk, so screen and message layouts
    can be adjusted without restarting the service."""
    def __init__(self, base, work):
        self.store = Store(base, work)
        self._mods = {}      # screens, msgfmt (with msgfmt2) and rptfmt reload when they change

    def mod(self, name):
        import importlib
        mod = importlib.import_module('trading_app.' + name)
        mt = os.path.getmtime(mod.__file__)
        cached = self._mods.get(name)
        if cached is None or cached[0] != mt:
            if cached is not None:
                mod = importlib.reload(mod)
            self._mods[name] = (mt, mod)
        return self._mods[name][1]

    @property
    def screens(self):
        return self.mod('screens').ScreenBuilder(self.store)


def handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            sys.stderr.write('%s %s\n' % (self.command, self.path))

        def send(self, code, body, ctype='application/json'):
            if not isinstance(body, (bytes, bytearray)):
                body = json.dumps(clean(body), default=enc).encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            a = {k: v[-1] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == '/api/meta':
                    return self.send(200, app.store.meta())
                if u.path == '/api/blotter':
                    return self.send(200, app.store.blotter(a))
                if u.path == '/api/screen':
                    return self.send(200, app.screens.build(a['id'], a.get('asof')))
                if u.path == '/api/message':
                    return self.send(200, app.mod('msgfmt').render(app.store, a['id']))
                if u.path == '/api/messages':
                    return self.send(200, app.mod('msgfmt').listing(app.store, a))
                if u.path == '/api/report':
                    return self.send(200, app.mod('rptfmt').render(app.store, a['id']))
                if u.path == '/api/reports':
                    return self.send(200, app.mod('rptfmt').listing(app.store, a))
                if u.path == '/api/clock':
                    return self.send(200, live.clock(app.store))
                if u.path == '/api/stream':
                    return self.stream(a)
                if u.path == '/api/events':
                    return self.send(200, live.events_since(app.store, a.get('since', 0), a.get('limit', 200)))
                if u.path == '/api/events/recent':
                    return self.send(200, live.recent(app.store, a.get('limit', 50)))
                if u.path == '/api/exceptions':
                    return self.send(200, live.exceptions(app))
                if u.path == '/api/ui/screens':
                    d = os.path.join(STATIC, 'screens')
                    js, css = [], []
                    order = ('shared', 'front_office', 'middle_office', 'operations', 'finance', 'reference_data')
                    for sub in order:
                        sd = os.path.join(d, sub)
                        if os.path.isdir(sd):
                            for f in sorted(os.listdir(sd)):
                                if f.endswith('.js'):
                                    js.append(f'screens/{sub}/{f}')
                                elif f.endswith('.css'):
                                    css.append(f'screens/{sub}/{f}')
                    if os.path.isdir(d):
                        for f in sorted(os.listdir(d)):
                            if f.endswith('.js'):
                                js.append(f'screens/{f}')
                            elif f.endswith('.css'):
                                css.append(f'screens/{f}')
                    return self.send(200, {'js': js, 'css': css})
                if u.path.startswith('/api/'):
                    fn = live.route(app, 'GET', u.path)
                    if fn:
                        return self.send(200, fn(app, a))
                if u.path == '/api/changes':
                    return self.send(200, app.store.changes(a.get('trade_id'), a.get('answer_key') == '1'))
                if u.path == '/api/record':
                    t = a['table']
                    keys = EDITABLE[t]
                    kv = a['key'].split('|')
                    where = ' and '.join(f'cast({k} as varchar) = ?' for k in keys)
                    return self.send(200, app.store.q(f'select * from {t} where {where}', kv))
                if u.path == '/api/records':
                    t = a['table']
                    if t not in EDITABLE:
                        raise ValueError('not editable')
                    return self.send(200, app.store.q(f'select * from {t} where trade_id = ?', [a['trade_id']]))
                return self.static(u.path)
            except KeyError as e:
                return self.send(404, {'error': f'not found: {e}'})
            except ValueError as e:
                return self.send(400, {'error': str(e)})
            except Exception as e:
                traceback.print_exc()
                return self.send(400, {'error': str(e)})

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}')
            try:
                if u.path == '/api/amend':
                    b = dict(body)
                    r = app.store.amend(b.pop('table'), b.pop('key'), b.pop('field'), b.pop('value'), b.pop('system'), **b)
                    tid = app.store.q('select trade_id from changes where change_id = ?', [r['change_id']])[0]['trade_id']
                    live.emit(app.store, 'amend', f"Amended {r['table']}.{r['field']} of {r['key']}: {r['old']} to {r['new']}", source='amend',
                              ref_type=r['table'], ref_id=r['key'], trade_id=tid, detail=r, action=True)
                    live.release(app.store)
                    return self.send(200, r)
                if u.path == '/api/reset':
                    r = app.store.reset()
                    live.init_all(app, reset=True)
                    return self.send(200, r)
                if u.path == '/api/clock':
                    return self.send(200, live.set_clock(app.store, body.get('action'), body.get('speed'), body.get('ts')))
                fn = live.route(app, 'POST', u.path)
                if fn:
                    return self.send(200, fn(app, body))
                return self.send(404, {'error': 'unknown endpoint'})
            except ValueError as e:                  # refusals (four-eyes, validation): no traceback
                return self.send(400, {'error': str(e)})
            except Exception as e:
                traceback.print_exc()
                return self.send(400, {'error': str(e)})

        def stream(self, a):
            """Server-Sent Events: 'clock' every second, 'event' for each released event (with its seq as the id)."""
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()
            last = int(self.headers.get('Last-Event-ID') or a.get('since') or 0)
            if not last:
                r = app.store.q('select coalesce(max(seq), 0) s from events')
                last = r[0]['s'] if r else 0
            try:
                while True:
                    if SHUTDOWN.is_set():                 # the service is stopping: tell the window, then close the stream
                        self.wfile.write(b"event: shutdown\ndata: {}\n\n")
                        self.wfile.flush()
                        return
                    for e in live.events_since(app.store, last, 200):
                        last = e['seq']
                        self.wfile.write(f"id: {last}\nevent: event\ndata: {json.dumps(clean(e), default=enc)}\n\n".encode())
                    self.wfile.write(f"event: clock\ndata: {json.dumps(live.clock(app.store))}\n\n".encode())
                    self.wfile.flush()
                    SHUTDOWN.wait(1.0)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def static(self, path):
            path = '/index.html' if path in ('', '/') else path
            f = os.path.normpath(os.path.join(STATIC, path.lstrip('/')))
            if not f.startswith(STATIC) or not os.path.isfile(f):
                return self.send(404, {'error': 'not found'})
            ctype = mimetypes.guess_type(f)[0] or 'application/octet-stream'
            if ctype.startswith('text/') or ctype.endswith('javascript'):
                ctype += '; charset=utf-8'
            with open(f, 'rb') as fh:
                return self.send(200, fh.read(), ctype)
    return H


SHUTDOWN = threading.Event()
QUIET = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A browser that closes a kept-alive connection is normal: no traceback for that."""
        if isinstance(sys.exc_info()[1], QUIET):
            return
        super().handle_error(request, client_address)


def main():
    root = os.path.dirname(os.path.dirname(HERE))
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=7568)
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--base', default=os.path.join(root, 'data', 'base'))
    ap.add_argument('--work', default=os.path.join(root, 'data', 'work', 'trading_app.duckdb'))
    a = ap.parse_args()
    app = App(a.base, a.work)
    live.init_all(app, reset=False)
    live.REWIND_HOOKS.append(lambda store, at: live.rewind(app, store, at))
    stop = threading.Event()
    threading.Thread(target=live.ticker, args=(app, stop), daemon=True).start()
    srv = Server((a.host, a.port), handler(app))
    import signal
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)          # a kill stops it the same way as Ctrl+C
    print(f'Trading Application on http://{a.host}:{a.port}  (base {a.base}, working copy {a.work})', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('Stopping: telling the open windows...', flush=True)
        SHUTDOWN.set()                                 # each open event stream sends 'shutdown' within a second
        time.sleep(1.5)
        stop.set()
        srv.server_close()
        print('Stopped.', flush=True)


if __name__ == '__main__':
    main()
