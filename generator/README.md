# Generator

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. This page is kept as reference; the files it describes are no longer in this repository.

Builds the initial set of the application: the Parquet files in `data/base`. The application never writes to them.

```
cd app
./run.sh --rebuild      # runs build_base.py, then resets the working copy
```

| Path | Role |
|---|---|
| `build_base.py` | Entry point: builds every table and writes `data/base` with `_manifest.json` |
| `run_sample.py` | Runs the generator on the sample trades |
| `hg/sample_trades.py`, `hg/bulk.py` | The 31 hand-built trades and the generator of the others (fixed seed) |
| `hg/refdata.py`, `hg/calendars.py`, `hg/instruments.py` | Entities, books, counterparties, securities, calendars |
| `hg/market.py`, `hg/calibrate.py`, `hg/pricing.py` | Market data by close, curve calibration, valuation |
| `hg/engine.py`, `hg/rows.py` | Each trade into cash flows, valuations, P&L, ledger postings and table rows |
| `hg/messages.py`, `hg/reports.py`, `hg/screens.py` | Messages, daily reports, trade screen data |
| `atlas_templates/` | A dated snapshot of the trade screen templates of the Financial Markets Atlas, by product |

The roles above are read from the file names and the tables they feed; the code is the reference.

Settings, read when the base is rebuilt: `HG_TRADES` (trades in the initial set, default 100), `HG_HIST_TRADES` (default 0).
The 20 trades of the live day are not in the base: the service adds them at start (`HG_LIVE_TRADES`).
