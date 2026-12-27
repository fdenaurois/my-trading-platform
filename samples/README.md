# Sample Files

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. This page is kept as reference; the files it describes are no longer in this repository.

Files to copy into the drop folders under `inbox/` while the day runs. The application receives a file at the current time of the
clock and moves it to `inbox/_received`. Each folder has its own note on what every file is and what it triggers.

| Folder | Drop into | Scenario | Content |
|---|---|---|---|
| [`onboarding/`](onboarding/README.md) | `inbox/OB-P001` to `OB-P004`, `inbox/incoming` | Client Onboarding | Emails, a signed agreement page, an identity document specimen, letters, documents with no case |
| [`confirmations/`](confirmations/README.md) | `inbox/confirmations` | Confirmation Matching | Two signed confirmations as PDF |
| [`margin/`](margin/README.md) | `inbox/margin` | Margin Dispute | Two counterparty portfolios as CSV and a dispute notice |
| [`recon/`](recon/README.md) | `inbox/recon` | Reconciliation Break | A charges advice and a request to return a duplicate payment |
| [`fails/`](fails/README.md) | `inbox/fails` | Failed Trade Management | The custodian fail report and four messages from counterparties, plus one unrelated notice |
| [`corporate_actions/`](corporate_actions/README.md) | `inbox/corporate_actions` | Corporate Actions | An issuer notice, an offer summary and three client messages, plus one unrelated notice |

All files are fictional and marked as such. The identity document is a marked specimen, not a replica of a real document.
The scripts `make_samples.py` and `make_specimen.py` rebuild the generated files.
