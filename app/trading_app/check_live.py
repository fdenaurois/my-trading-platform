"""Checks on a working copy after the live trade feed (ops_feed) has written the live day's trades.

    python3 -m trading_app.check_live /tmp/trading_app_check.duckdb      (the service must be stopped: DuckDB allows one writer)
    GET /api/feed/checks                                   (same checks through the running service)

The base checks must still hold on 15 Dec with the live trades in:
  1  flash equals the ledger P&L by book and day
  2  the flash of 15 Dec equals the trades' daily P&L by book (day and MTD)
  3  every posting balances in USD
  4  the GL journal equals the sub-ledger postings by day, book, account and currency
  5  every GL journal batch balances in USD by book
  6  the nostro statements equal the ledger nostro postings by day and currency
  7  live trades bring no cash to 15 Dec
  8  every live trade has its rows (detail, flows, values, P&L, postings, risk, confirmation, messages)
  9  the blotter value of each live trade equals its day-one P&L
 10  key-rate DV01 buckets of the live trades add up to the parallel DV01 (USD 5 or 0.05%)"""
import sys

LIVE = '2026-12-15'
SRC = 'live feed'


def run(q):
    out = []

    def add(name, rows, diff, tol=0.005, detail=None):
        out.append(dict(check=name, rows=rows, max_abs_diff=round(float(diff or 0.0), 6), result='Pass' if (diff or 0.0) <= tol else 'Fail',
                        detail=detail))

    r = q("""with f as (select book, date, total from flash),
                  l as (select book, date, -sum(amount_usd) pnl from ledger_postings where account like '4%' group by all)
             select count(*) n, max(abs(coalesce(f.total, 0) - coalesce(l.pnl, 0))) d,
                    max(case when coalesce(f.date, l.date) = DATE '2026-12-15' then abs(coalesce(f.total, 0) - coalesce(l.pnl, 0)) end) d15
             from f full join l on f.book = l.book and f.date = l.date""")[0]
    add('Flash equals ledger P&L by book and day', r['n'], r['d'], detail=f"15 Dec: {r['d15']}")
    r = q("""with f as (select book, total, mtd from flash where date = DATE '2026-12-15'),
                  d as (select book, sum(total) total from pnl_daily where date = DATE '2026-12-15' group by book),
                  m as (select book, sum(mtd) mtd from pnl_period where date = DATE '2026-12-15' group by book)
             select count(*) n, max(greatest(abs(coalesce(f.total, 0) - coalesce(d.total, 0)), abs(coalesce(f.mtd, 0) - coalesce(m.mtd, 0)))) d
             from f full join d on f.book = d.book full join m on coalesce(f.book, d.book) = m.book""")[0]
    add('Flash of 15 Dec equals the daily and MTD P&L of the trades by book', r['n'], r['d'])
    r = q("select count(*) n, max(abs(s)) d from (select posting_id, round(sum(amount_usd), 2) s from ledger_postings group by posting_id)")[0]
    add('Every posting balances in USD', r['n'], r['d'])
    r = q("""with s as (select date, book, account, ccy, round(sum(amount_txn), 2) a from ledger_postings group by all),
                  g as (select posting_date date, book, account, ccy, round(sum(amount_txn), 2) a from gl_journal group by all)
             select count(*) n, max(abs(coalesce(s.a, 0) - coalesce(g.a, 0))) d from s full join g using (date, book, account, ccy)""")[0]
    add('GL journal equals the sub-ledger postings by day, book, account and currency', r['n'], r['d'])
    r = q("select count(*) n, max(abs(s)) d from (select batch_id, book, round(sum(amount_usd), 2) s from gl_journal group by all)")[0]
    add('Every GL journal batch balances in USD by book', r['n'], r['d'])
    r = q("""with st as (select value_date date, ccy, sum(case when cdt_dbt = 'CRDT' then amount else -amount end) a from statement_entries group by all),
                  lg as (select date, substr(account, 6) ccy, sum(amount_txn) a from ledger_postings where account like '1010-%' group by all)
             select count(*) n, max(abs(coalesce(st.a, 0) - coalesce(lg.a, 0))) d from st full join lg using (date, ccy)""")[0]
    add('Nostro statements equal the ledger nostro postings by day and currency', r['n'], r['d'])
    r = q(f"""select count(*) n, coalesce(max(abs(amount_txn)), 0) d from ledger_postings
              where account like '1010-%' and trade_id in (select trade_id from trades where source = '{SRC}')""")[0]
    add('Live trades bring no cash to 15 Dec (no nostro postings)', r['n'], r['d'])
    lt = q(f"select trade_id, product from trades where source = '{SRC}'")
    need = {'flows': "product <> 'Future'", 'blotter_values': None, 'valuations': None, 'pnl_daily': None, 'pnl_period': None,
            'ledger_postings': "product <> 'Future'", 'risk': None, 'risk_buckets': None, 'messages': None, 'confirmations': "product <> 'Future'",
            'legs': "product not in ('Bond', 'Future')", 'security_trades': "product in ('Bond', 'Future')",
            'trade_reports': "product in ('FX Forward', 'FX Swap', 'Interest Rate Swap', 'Cross-Currency Swap')"}
    missing = []
    for table, cond in need.items():
        rows = q(f"""select t.trade_id from trades t where t.source = '{SRC}' {('and ' + cond) if cond else ''}
                     and not exists (select 1 from {table} x where x.trade_id = t.trade_id)""")
        missing += [f"{table}:{x['trade_id']}" for x in rows]
    odd = q(f"select count(*) n from trades where source = '{SRC}' and trade_date <> DATE '{LIVE}'")[0]['n']
    dup = q("select count(*) n from (select trade_id from trades group by 1 having count(*) > 1)")[0]['n']
    add('Every live trade has its rows, is dated 15 Dec and has a unique id', len(lt), len(missing) + odd + dup, tol=0,
        detail=', '.join(missing[:10]) or None)
    r = q(f"""select count(*) n, max(greatest(abs(b.value_usd - t.day_one_pnl_usd), abs(b.dtd - t.day_one_pnl_usd), abs(b.ytd - t.day_one_pnl_usd))) d
              from trades t join blotter_values b on b.trade_id = t.trade_id and b.date = DATE '{LIVE}' where t.source = '{SRC}'""")[0]
    add('Blotter value, DTD and YTD of each live trade equal its day-one P&L', r['n'], r['d'], tol=0.01)
    r = q(f"""with s as (select trade_id, sum(dv01_usd) b from risk_buckets group by 1)
              select count(*) n, max(abs(coalesce(s.b, 0) - coalesce(k.dv01_usd, 0)) - greatest(5.0, 0.0005 * abs(coalesce(k.dv01_usd, 0)))) d
              from risk k left join s using (trade_id) where k.trade_id in (select trade_id from trades where source = '{SRC}')""")[0]
    add('Key-rate DV01 buckets of the live trades add up to the parallel DV01 (excess over USD 5 or 0.05%, <= 0 passes)', r['n'],
        max(0.0, r['d'] or 0.0), tol=0)
    return dict(live_trades=len(lt), passed=sum(1 for c in out if c['result'] == 'Pass'), failed=sum(1 for c in out if c['result'] != 'Pass'),
                checks=out)


def main():
    import duckdb
    path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/trading_app_check.duckdb'
    con = duckdb.connect(path, read_only=True)

    def q(sql, params=None):
        res = con.execute(sql, params or [])
        cols = [d[0] for d in res.description]
        return [dict(zip(cols, r)) for r in res.fetchall()]
    res = run(q)
    for c in res['checks']:
        print(f"{c['result']:5} {c['check']}  rows={c['rows']}  max_abs_diff={c['max_abs_diff']}" + (f"  ({c['detail']})" if c['detail'] else ''))
    print(f"{res['live_trades']} live trades; {res['passed']} passed, {res['failed']} failed")
    sys.exit(1 if res['failed'] else 0)


if __name__ == '__main__':
    main()
