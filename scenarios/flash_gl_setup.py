#!/usr/bin/env python3
"""Flash to GL scenario: plants five differences on the live day through the application's own API.

    python3 scenarios/flash_gl_setup.py [--url http://127.0.0.1:8766] [--no-reset]

Nothing in the application is changed: the script only calls POST /api/reset, POST /api/clock and POST /api/amend.
It resets the working copy, moves the clock to 18:31 (the GL batch of 15 Dec is in), and plants:

  1  XCCY-NY       amendment after the flash   the pension fund swap XCCY2612021001 is amended (notional 85m to 86m); the
                                               ledger and the GL follow, the flash is put back to its value before the amendment
  2  XCCY-NY       FX rate source              the FX translation line (account 4150, EUR) is USD 1,200.00 away from the sub-ledger
  3  GOVT-USD-NY   wrong GL account            the largest trading revenue line (4100) sits on the balance sheet account 1200
  4  REPO-USD-NY   line posted twice           the net interest income line (4200) carries twice its amount
  5  RATES-USD-NY  desk flash adjustment       the flash total is USD 25,000.00 above the sum of its components

The expected cause, amount and treatment of each one are stored with the change (the answer key):
GET /api/changes?answer_key=1. Planted changes carry the author 'scenario'.

Do not amend a trade or market data after this script: that recalculates the day and rebuilds the flash and the GL."""
import sys, json, time, urllib.request

URL = 'http://127.0.0.1:8766'
ARGS = sys.argv[1:]
if '--url' in ARGS:
    URL = ARGS[ARGS.index('--url') + 1].rstrip('/')
DAY = '2026-12-15'
SWAP = 'XCCY2612021001'


def get(path):
    with urllib.request.urlopen(URL + path) as r:
        return json.load(r)


def post(path, body):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f'{path} refused: {e.read().decode()}')


def amend(table, key, field, value, system, case, reason, cause=None, amount=None, treatment=None):
    return post('/api/amend', dict(table=table, key=key, field=field, value=str(value), system=system, author='scenario', reason=reason,
                                   planted=True, scenario=case, expected_cause=cause, expected_amount=amount, expected_treatment=treatment))


def flash(book):
    return get(f'/api/record?table=flash&key={book}|{DAY}')[0]


def gl_lines(book, account):
    return [l for l in get(f'/api/gl/book?book={book}')['gl_lines'] if l['account'] == account]


if '--no-reset' not in ARGS:
    post('/api/reset', {})
post('/api/clock', {'action': 'pause'})
post('/api/clock', {'action': 'jump', 'ts': f'{DAY}T18:31:00'})
time.sleep(2)
if get('/api/gl/list')['kpis']['differences']:
    raise SystemExit('the books already show differences: run without --no-reset')

# 1  amendment after the flash: amend the swap, wait for the recalculation, then put the flash back
before = flash('XCCY-NY')
runs = len(get('/api/recalc/log'))
t = get(f'/api/record?table=trades&key={SWAP}')[0]
amend('trades', SWAP, 'notional', 86000000, 'Front office booking', 'FGL-1', 'notional corrected after the confirmation')
for _ in range(30):
    time.sleep(1)
    if len(get('/api/recalc/log')) > runs:
        break
else:
    raise SystemExit('the recalculation did not run')
time.sleep(1)
after = flash('XCCY-NY')
d1 = round(after['total'] - before['total'], 2)
amend('flash', f'XCCY-NY|{DAY}', 'total', before['total'], 'Front office booking', 'FGL-1', 'flash cut before the amendment',
      'Timing: swap amended after the flash was cut; the GL carries the amendment', -d1, 'No GL entry: restate the flash')
amend('flash', f'XCCY-NY|{DAY}', 'mtd', before['mtd'], 'Front office booking', 'FGL-1', 'flash cut before the amendment')

# 2  FX rate source: the EUR translation line of the same book
l = [x for x in gl_lines('XCCY-NY', '4150') if x['ccy'] == 'EUR'][0]
amend('gl_journal', l['gl_line_id'], 'amount_usd', round(l['amount_usd'] + 1200.0, 2), 'General ledger', 'FGL-2', 'translated at another EUR/USD rate',
      'FX rate source: the GL translates the EUR leg at a different spot than the flash and the sub-ledger', 1200.0,
      'Correct the translation line to the sub-ledger amount; align the rate source')

# 3  wrong GL account
l = max(gl_lines('GOVT-USD-NY', '4100'), key=lambda x: abs(x['amount_usd']))
amend('gl_journal', l['gl_line_id'], 'account', '1200', 'General ledger', 'FGL-3', 'account mapping',
      'Account mapping: trading revenue posted to the balance sheet account 1200', round(-l['amount_usd'], 2),
      'Reclassify the line to 4100; raise a GL mapping change')

# 4  line posted twice
l = gl_lines('REPO-USD-NY', '4200')[0]
amend('gl_journal', l['gl_line_id'], 'amount_usd', round(2 * l['amount_usd'], 2), 'General ledger', 'FGL-4', 'posted twice',
      'Duplicate posting: the net interest income line carries twice the sub-ledger amount', round(l['amount_usd'], 2),
      'Reverse the duplicate: bring the line back to the sub-ledger amount')
amend('gl_journal', l['gl_line_id'], 'amount_txn', round(2 * l['amount_txn'], 2), 'General ledger', 'FGL-4', 'posted twice')

# 5  desk flash adjustment
f = flash('RATES-USD-NY')
amend('flash', f'RATES-USD-NY|{DAY}', 'total', round(f['total'] + 25000.0, 2), 'Front office booking', 'FGL-5', 'desk adjustment',
      'Flash adjustment: the flash total is above the sum of its components, with no posting behind it', 25000.0,
      'Refer to the desk: remove the adjustment from the flash unless it is supported')
amend('flash', f'RATES-USD-NY|{DAY}', 'mtd', round(f['mtd'] + 25000.0, 2), 'Front office booking', 'FGL-5', 'desk adjustment')

time.sleep(1)
print(f"Scenario planted at 18:31 on {DAY}. Books with a difference (flash minus GL, USD):")
for b in get('/api/gl/list')['books']:
    if not b['clean']:
        print(f"  {b['book']:<14} day {b['diff_day']:>12,.2f}   month to date {b['diff_mtd']:>12,.2f}   reconciliation {b['recon_status']}")
print('Answer key: GET /api/changes?answer_key=1')
