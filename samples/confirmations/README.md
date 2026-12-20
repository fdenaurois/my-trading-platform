# Sample Documents for the Confirmation Matching Scenario

Copy a file into `inbox/confirmations` while the day runs. Both are scanned PDFs without a text layer, fictional and marked as samples.

| Sample | Trade | Drop after | What it brings |
|---|---|---|---|
| `mattox_fx_swap_signed.pdf` | FXSW2612151001, both legs | 15:20 | Signed FX swap confirmation of a corporate; all terms agree with ours |
| `pemberton_irs_signed.pdf` | IRS2612151004 | 15:40 | Signed long-form swap confirmation; the fixed leg day count says 30/360, ours says ACT/360 |

Values to record for the FX swap, from the bank's side:

| Leg | Amount | Ccy | Amount 2 | Ccy 2 | Rate | Value date | Our agent | Counterparty agent |
|---|---|---|---|---|---|---|---|---|
| Near | 10,000,000.00 | EUR | 8,414,600.00 | GBP | 0.84146 | 2026-12-17 | HRGVDEFF | KMBRGB2L |
| Far | 8,463,800.00 | GBP | 10,000,000.00 | EUR | 0.84638 | 2027-06-17 | HRGVGB2L | KMBRDEFF |

`make_samples.py` redraws the PDFs.
