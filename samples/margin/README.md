# Sample Files for the Margin Dispute Scenario

Copy a file into `inbox/margin` while the day runs. The mark-to-market in a portfolio file is from the counterparty's side:
positive when the trade is in its favor.

| Sample | Call | Drop after | What it brings |
|---|---|---|---|
| `northvale_dispute_notice.eml` | MC-C008-20261215, our call | 11:30 | The dispute in words: exposure 208,750.00, amount due under the minimum transfer amount |
| `northvale_portfolio_20261215.csv` | MC-C008-20261215, our call | 11:30 | Four trades; the FX forward of December 11 is missing; the EUR swap is valued USD 61,434.68 lower |
| `alderney_portfolio_20261215.csv` | MC-C020-20261215, call received | 10:15 | Two trades; the second carries the trade identifier of another dealer and is not ours |

Expected reconciliation, from the bank's side:

| Call | Trade | Ours | Theirs | Difference | Kind | Goes to |
|---|---|---|---|---|---|---|
| Northvale | FXFW2612111001 | 85,858.59 | none | 85,858.59 | Booking: missing in their file | Operations |
| Northvale | IRS2611180001 | 1,797,734.68 | 1,736,300.00 | 61,434.68 | Valuation | Risk |
| Northvale | Three other trades | | | -461.17 | Within tolerance | |
| Alderney | ACP-IRS-88213 | none | -315,000.00 | 315,000.00 | Booking: not in our portfolio | Operations |
| Alderney | XCCY2605281001 | -2,539,734.86 | -2,539,500.00 | -234.86 | Within tolerance | |
