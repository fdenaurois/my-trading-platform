"""Client & 3rd party management: directory and detailed visualization of all counterparties, clients,
dealers, CCPs, custodians, and investment managers, with SSIs, trade portfolio, exposure, and relationships."""
from .. import live

TODAY = live.LIVE_DAY


def _all_parties(store):
    cps = store.q('select * from ref_counterparties order by cpty_id')
    tstats = {r['cpty_id']: r for r in store.q("""
        select t.cpty_id, count(*) trade_count,
               sum(case when v.status = 'Live' then 1 else 0 end) live_count,
               round(sum(abs(t.notional)), 2) gross_notional,
               round(sum(coalesce(v.mtm_usd, 0)), 2) mtm_usd
        from trades t left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
        group by t.cpty_id""", [TODAY])}
    ssi_cnt = {r['party_id']: r['n'] for r in store.q('select party_id, count(*) n from ref_ssi group by party_id')}
    parties = []
    known_names = {c['name'] for c in cps}
    for c in cps:
        ts = tstats.get(c['cpty_id'], {})
        parties.append(dict(
            party_id=c['cpty_id'], name=c['name'], role='Counterparty / Client', type=c['type'],
            country=c['country'], lei=c['lei'] or '', bic=c['bic'] or '', csa=c['csa'] or 'No', cls=c['cls'] or 'No',
            manager=c.get('manager') or '', custodian=c.get('custodian') or '',
            trade_count=ts.get('trade_count', 0), live_count=ts.get('live_count', 0),
            mtm_usd=ts.get('mtm_usd', 0.0), ssi_count=ssi_cnt.get(c['cpty_id'], 0), is_third_party=False
        ))
    # extract 3rd parties (custodians & investment managers) not already listed as counterparties
    tp = {}
    for c in cps:
        for col, role_lbl in (('custodian', 'Custodian'), ('manager', 'Investment manager')):
            nm = (c.get(col) or '').strip()
            if not nm or nm in known_names:
                continue
            ent = tp.setdefault(nm, dict(name=nm, roles=set(), clients=[]))
            ent['roles'].add(role_lbl)
            ent['clients'].append(c['cpty_id'])
    for i, nm in enumerate(sorted(tp), 1):
        ent = tp[nm]
        parties.append(dict(
            party_id=f'TP{i:03d}', name=nm, role='3rd Party', type=', '.join(sorted(ent['roles'])),
            country='US', lei='', bic='', csa='N/A', cls='N/A', manager='', custodian='',
            trade_count=sum(tstats.get(cid, {}).get('trade_count', 0) for cid in ent['clients']),
            live_count=sum(tstats.get(cid, {}).get('live_count', 0) for cid in ent['clients']),
            mtm_usd=round(sum(tstats.get(cid, {}).get('mtm_usd', 0.0) for cid in ent['clients']), 2),
            ssi_count=0, is_third_party=True, clients=ent['clients']
        ))
    return parties


def r_list(app, a):
    st = app.store
    parties = _all_parties(st)
    q = (a.get('q') or '').strip().lower()
    ptype = (a.get('type') or '').strip().lower()
    role = (a.get('role') or '').strip()
    csa = (a.get('csa') or '').strip()
    out = []
    for p in parties:
        if role and p['role'] != role:
            continue
        if ptype and ptype not in p['type'].lower():
            continue
        if csa and p['csa'] != csa:
            continue
        if q and not any(q in str(p.get(k) or '').lower() for k in ('party_id', 'name', 'type', 'country', 'lei', 'bic', 'custodian', 'manager')):
            continue
        out.append(p)
    types = sorted({p['type'] for p in parties})
    k = dict(
        total=len(parties),
        clients=sum(1 for p in parties if not p['is_third_party'] and p['type'] not in ('dealer', 'CCP')),
        dealers=sum(1 for p in parties if p['type'] == 'dealer'),
        ccps=sum(1 for p in parties if p['type'] == 'CCP'),
        third_parties=sum(1 for p in parties if p['is_third_party']),
        with_csa=sum(1 for p in parties if p['csa'] == 'Yes'),
    )
    return dict(rows=out, types=types, kpis=k)


def r_detail(app, a):
    st = app.store
    pid = a['party_id']
    parties = _all_parties(st)
    p = next((x for x in parties if x['party_id'] == pid), None)
    if not p:
        raise KeyError(pid)
    if p['is_third_party']:
        cids = p.get('clients') or []
        ph = ','.join(['?'] * len(cids))
        related = st.q(f'select cpty_id, name, type, country, lei, csa from ref_counterparties where cpty_id in ({ph}) order by cpty_id', cids) if cids else []
        trades = st.q(f"""select t.trade_id, t.product, t.book, t.cpty_name, t.instrument, t.ccy, t.notional, t.trade_date, t.maturity,
                                 coalesce(v.mtm_usd, 0) mtm_usd, coalesce(v.status, 'Live') status
                          from trades t left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
                          where t.cpty_id in ({ph}) order by t.trade_date desc, t.trade_id limit 50""", [TODAY] + cids) if cids else []
        ssis = []
    else:
        ssis = st.q('select * from ref_ssi where party_id = ? order by ccy', [pid])
        trades = st.q("""select t.trade_id, t.product, t.book, t.cpty_name, t.instrument, t.ccy, t.notional, t.trade_date, t.maturity,
                                coalesce(v.mtm_usd, 0) mtm_usd, coalesce(v.status, 'Live') status
                         from trades t left join blotter_values v on v.trade_id = t.trade_id and v.date = ?
                         where t.cpty_id = ? order by t.trade_date desc, t.trade_id limit 50""", [TODAY, pid])
        # also find any clients that list this party as custodian or manager
        related = st.q('select cpty_id, name, type, country, lei, csa from ref_counterparties where custodian = ? or manager = ? order by cpty_id', [p['name'], p['name']])
    by_prod = {}
    for t in trades:
        pr = t['product']
        e = by_prod.setdefault(pr, dict(product=pr, count=0, mtm_usd=0.0))
        e['count'] += 1
        e['mtm_usd'] = round(e['mtm_usd'] + float(t['mtm_usd'] or 0.0), 2)
    return dict(party=p, ssis=ssis, trades=trades, related=related, breakdown=sorted(by_prod.values(), key=lambda x: -x['count']))


ROUTES = {
    'GET /api/parties/list': r_list,
    'GET /api/parties/detail': r_detail,
}
