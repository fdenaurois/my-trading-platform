"""Working store on DuckDB.

The base Parquet files (data/base) are never modified. On first start, or on reset, every base table is copied into a
working DuckDB file (data/work/trading_app.duckdb), which is read/write. Every change goes through amend(), which updates
the working table and records the change in `changes` (who, when, which system, old and new value, and, for a planted
error, the expected cause, amount and treatment: the answer key). Reset reloads the base and archives the changes."""
import os, glob, json, threading
from datetime import datetime
import duckdb

# editable tables and their key columns (several columns are joined with '|' in key_value)
EDITABLE = {
    'trades': ['trade_id'], 'legs': ['trade_id', 'leg_no'], 'security_trades': ['trade_id'], 'flows': ['flow_id'],
    'payments': ['uetr'], 'confirmations': ['trade_id'], 'trade_reports': ['trade_id'], 'ledger_postings': ['line_id'],
    'ref_counterparties': ['cpty_id'], 'ref_ssi': ['party_id', 'ccy'], 'messages': ['msg_id'], 'statement_entries': ['entry_id'], 'gl_journal': ['gl_line_id'],
    'risk_buckets': ['trade_id', 'ccy', 'bucket'], 'flash': ['book', 'date'], 'margin': ['date', 'agreement', 'ccy'],
    'md_fixings': ['date', 'index'], 'md_bond_prices': ['date', 'security_id'], 'md_fx': ['date', 'pair'],
    'md_curves': ['date', 'ccy', 'curve', 'tenor'], 'md_futures_repo': ['date', 'contract'],
}
SYSTEMS = ['Front office booking', 'Back office booking', 'Confirmation platform', 'Payments and nostro', 'Trade repository',
           'General ledger', 'Collateral', 'Reference data', 'Counterparty', 'Account servicer (bank)', 'Clearing house']

BLOTTER_COLS = {
    'trade_id': 't.trade_id', 'family': 't.family', 'product': 't.product', 'book': 't.book', 'desk': 't.desk', 'cpty': 't.cpty_name',
    'trade_date': 't.trade_date', 'direction': 't.direction', 'instrument': 't.instrument', 'ccy': 't.ccy', 'notional': 't.notional',
    'price': 't.price_display', 'maturity': 't.maturity', 'status': 'v.status', 'mtm': 'v.mtm_usd', 'dtd': 'v.dtd', 'mtd': 'v.mtd',
    'qtd': 'v.qtd', 'ytd': 'v.ytd', 'changes': 'coalesce(ch.n, 0)'}
GROUPABLE = ['book', 'desk', 'family', 'product', 'cpty', 'ccy', 'status', 'trade_date']
SUMS = ['mtm', 'dtd', 'mtd', 'qtd', 'ytd']


class Store:
    def __init__(self, base_dir, work_path):
        self.base, self.path = os.path.abspath(base_dir), os.path.abspath(work_path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.lock = threading.RLock()            # re-entrant: amend() reads the clock while holding the lock
        fresh = not os.path.exists(self.path)
        self.con = duckdb.connect(self.path)
        if fresh or not self._has('trades'):
            self.reset(archive=False)
        self.manifest = json.load(open(os.path.join(self.base, '_manifest.json')))

    def _has(self, name):
        return self.con.execute("select count(*) from information_schema.tables where table_name = ?", [name]).fetchone()[0] > 0

    def x(self, sql, params=None):
        """Execute a statement that returns nothing (create, insert, update, delete)."""
        with self.lock:
            self.con.cursor().execute(sql, params or [])

    def xmany(self, sql, rows):
        with self.lock:
            self.con.cursor().executemany(sql, rows)

    def q(self, sql, params=None):
        with self.lock:
            cur = self.con.cursor()
            res = cur.execute(sql, params or [])
            cols = [d[0] for d in res.description]
            return [dict(zip(cols, r)) for r in res.fetchall()]

    # ---------------- reset and changes
    def reset(self, archive=True):
        with self.lock:
            c = self.con
            c.execute("""create table if not exists changes (change_id integer, ts timestamp, author varchar, system varchar,
                         table_name varchar, key_value varchar, trade_id varchar, field varchar, old_value varchar, new_value varchar,
                         reason varchar, planted boolean, scenario varchar, expected_cause varchar, expected_amount double,
                         expected_treatment varchar, status varchar)""")
            c.execute("create table if not exists changes_archive as select *, now()::timestamp as archived_at from changes where false")
            if archive:
                c.execute("insert into changes_archive select *, now()::timestamp from changes")
            c.execute("delete from changes")
            for f in sorted(glob.glob(os.path.join(self.base, '*.parquet'))):
                name = os.path.basename(f)[:-8]
                c.execute(f"create or replace table {name} as select * from read_parquet(?)", [f])
            c.execute('checkpoint')
        return {'status': 'reset', 'base': self.base}

    def amend(self, table, key_value, field, value, system, author='presenter', reason='', planted=False, scenario=None,
              expected_cause=None, expected_amount=None, expected_treatment=None):
        if table not in EDITABLE:
            raise ValueError(f'table {table} is not editable')
        if system not in SYSTEMS:
            raise ValueError(f'unknown system {system}')
        if table == 'trades' and not (reason or '').strip():
            raise ValueError('a trade amendment needs a reason')
        keys = EDITABLE[table]
        kv = str(key_value).split('|')
        if len(kv) != len(keys):
            raise ValueError(f'key for {table} is {"|".join(keys)}')
        with self.lock:
            c = self.con
            cols = {r[0]: r[1] for r in c.execute("select column_name, data_type from information_schema.columns where table_name = ?", [table]).fetchall()}
            if field not in cols or field in keys:
                raise ValueError(f'field {field} cannot be edited in {table}')
            where = ' and '.join(f'cast({k} as varchar) = ?' for k in keys)
            old = c.execute(f'select cast({field} as varchar) from {table} where {where}', kv).fetchall()
            if len(old) != 1:
                raise ValueError(f'{table} {key_value}: {len(old)} rows found')
            c.execute(f'update {table} set {field} = cast(? as {cols[field]}) where {where}', [value] + kv)
            tid = kv[0] if 'trade_id' in keys else (c.execute(f'select trade_id from {table} where {where}', kv).fetchone()[0]
                                                     if 'trade_id' in cols else None)
            cid = (c.execute('select coalesce(max(change_id), 0) + 1 from changes').fetchone()[0])
            from . import live                  # stamped with the simulated time of the live day
            try:
                sim = live.now(self)
            except Exception:
                sim = datetime.now()
            c.execute('insert into changes values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                      [cid, sim, author, system, table, key_value, tid, field, old[0][0], str(value), reason, bool(planted),
                       scenario, expected_cause, expected_amount, expected_treatment, 'active'])
            c.execute('checkpoint')
        return {'change_id': cid, 'table': table, 'key': key_value, 'field': field, 'old': old[0][0], 'new': str(value)}

    def changes(self, trade_id=None, include_answer_key=False):
        cols = 'change_id, ts, author, system, table_name, key_value, trade_id, field, old_value, new_value, reason, planted, scenario, status'
        if include_answer_key:
            cols += ', expected_cause, expected_amount, expected_treatment'
        sql = f'select {cols} from changes' + (' where trade_id = ?' if trade_id else '') + ' order by change_id'
        return self.q(sql, [trade_id] if trade_id else [])

    # ---------------- blotter
    def meta(self):
        from . import live as _lv
        later = self.q(f"select count(*) n from trades t where not {_lv.vis_trade('t')}", [_lv.hhmm(self)])[0]['n']
        dates = [str(r['date']) for r in self.q("select date from ref_dates where role like 'Daily%' order by date")]
        from . import live
        fam = self.q(f"select family, count(*) n from trades t where {live.vis_trade('t')} group by family order by family", [live.hhmm(self)])
        lists = {k: [r['v'] for r in self.q(f'select distinct {e} as v from trades order by 1')]
                 for k, e in (('book', 'book'), ('cpty', 'cpty_name'), ('ccy', 'ccy'), ('product', 'product'))}
        statuses = [r['s'] for r in self.q('select distinct status s from blotter_values where status is not null order by 1')] or ['Live', 'Matured']
        return dict(dates=dates, families=fam, total=sum(f['n'] for f in fam), later_today=later, lists=lists, statuses=statuses,
                    groupable=GROUPABLE, systems=SYSTEMS, editable={k: v for k, v in EDITABLE.items()},
                    products=self.q('select * from products order by family, product_id'), manifest=self.manifest)

    def _where(self, a):
        w, p = ['v.date = ?'], [a.get('asof') or self.manifest['observation']]
        for k, col in (('family', 't.family'), ('book', 't.book'), ('cpty', 't.cpty_name'), ('ccy', 't.ccy'), ('status', 'v.status'),
                       ('product', 't.product')):
            if a.get(k) and a.get(k) != 'All':
                w.append(f'{col} = ?'); p.append(a[k])
        if a.get('q'):
            w.append("lower(concat_ws(' ', t.trade_id, t.cpty_name, t.instrument, t.product, t.book, t.uti)) like ?")
            p.append('%' + a['q'].lower() + '%')
        if a.get('changed') == '1':
            w.append('coalesce(ch.n, 0) > 0')
        from . import live                      # trades booked on the live day appear when the clock passes their time
        w.append(live.vis_trade('t')); p.append(live.hhmm(self))
        return ' and '.join(w), p

    FROM = """from trades t join blotter_values v on v.trade_id = t.trade_id
              left join (select trade_id, count(*) n from changes where status = 'active' group by trade_id) ch on ch.trade_id = t.trade_id"""

    def blotter(self, a):
        where, p = self._where(a)
        sort = BLOTTER_COLS.get(a.get('sort') or 'trade_date', 't.trade_date')
        d = 'desc' if a.get('dir', 'desc') == 'desc' else 'asc'
        limit, offset = min(int(a.get('limit', 200)), 2000), int(a.get('offset', 0))
        sums = ', '.join(f'sum({BLOTTER_COLS[s]}) as {s}' for s in SUMS)
        # grouping on up to three levels: group=book,cpty,ccy; gpath = the keys of the open path (JSON list)
        grps = [g for g in (a.get('group') or '').split(',') if g in GROUPABLE][:3]
        path = json.loads(a['gpath']) if a.get('gpath') else ([a['gkey']] if a.get('gkey') is not None else [])
        for g, k in zip(grps, path):
            where += f' and coalesce(cast({BLOTTER_COLS[g]} as varchar), \'\') = ?'
            p = p + [k if k is not None else '']
        if grps and len(path) < len(grps):
            ge = BLOTTER_COLS[grps[len(path)]]
            groups = self.q(f"select coalesce(cast({ge} as varchar), '') as key, count(*) as n, {sums} {self.FROM} where {where} group by 1 order by 1", p)
            tot = self.q(f'select count(*) as n, {sums} {self.FROM} where {where}', p)[0]
            return dict(groups=groups, totals=tot, level=len(path))
        sel = ', '.join(f'{e} as {k}' for k, e in BLOTTER_COLS.items())
        rows = self.q(f'select {sel} {self.FROM} where {where} order by {sort} {d}, t.trade_id limit {limit} offset {offset}', p)
        tot = self.q(f'select count(*) as n, {sums} {self.FROM} where {where}', p)[0]
        return dict(rows=rows, totals=tot, offset=offset, limit=limit)
