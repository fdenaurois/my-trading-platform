# Data

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. This page is kept as reference; the files it describes are no longer in this repository.

| Folder | Holds | In the repository |
|---|---|---|
| `base/` | The initial set: 38 Parquet files, one per table, and `_manifest.json` (row counts, dates, seed). Read only | Yes |
| `work/` | The working copy, `trading_app.duckdb`, created from `base/` on first start and rebuilt by Reset. About 37 MB | No |

To look at a table without the application:

```
python -c "import duckdb; print(duckdb.sql(\"select * from 'data/base/trades.parquet' limit 5\"))"
```

| Group | Tables |
|---|---|
| Reference | `ref_entities`, `ref_books`, `ref_counterparties`, `ref_ssi`, `ref_accounts`, `ref_securities`, `ref_futures`, `ref_dates`, `products` |
| Trades | `trades`, `legs`, `security_trades`, `flows` |
| Market data | `md_curves`, `md_par_swaps`, `md_fx`, `md_fixings`, `md_bond_prices`, `md_futures_repo` |
| Valuation and risk | `valuations`, `valuations_by_ccy`, `blotter_values`, `pnl_daily`, `pnl_period`, `flash`, `risk`, `risk_buckets`, `margin` |
| Post-trade | `messages`, `confirmations`, `trade_reports`, `payments`, `statement_entries` |
| Accounting | `ledger_postings`, `gl_journal`, `gl_opening` |
| Outputs and checks | `reports`, `checks` |

The working copy holds the same tables plus those the service modules create (workflows, cases, limits, the event log, the change log).
Do not edit `base/` by hand: change the generator and rebuild.
