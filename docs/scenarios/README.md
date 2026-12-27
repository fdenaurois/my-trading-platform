# Agent Build Scenarios

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. The folders and files these pages mention are there.

Each scenario gives developers a piece of work that a person does by hand today, with what is needed to build agents that do it
through the application. The agents themselves are out of scope: how they are built and split is for the development team to decide.

| # | Document | The work | Screen | Drop folder | Samples |
|---|---|---|---|---|---|
| 1 | [Flash to GL Attestation](01_Flash_to_GL_Attestation.md) | Explain and clear the differences between the flash P&L and the general ledger after the 18:30 batch | GL Postings and Close | none | none |
| 2 | [Client Onboarding](02_Client_Onboarding.md) | Read the documents of four onboarding cases, attach incoming documents, find what blocks each case | Client Onboarding | `inbox/OB-P001` to `OB-P004`, `inbox/incoming` | `samples/onboarding` |
| 3 | [Confirmation Matching](03_Confirmation_Matching.md) | Match confirmations, send financial differences to the front office, amend non-financial ones, read signed documents | Confirmation Matching | `inbox/confirmations` | `samples/confirmations` |
| 4 | [Margin Dispute](04_Margin_Dispute.md) | Reconcile two disputed margin calls trade by trade, find the drivers, refer them, answer the counterparty | Collateral | `inbox/margin` | `samples/margin` |
| 5 | [Reconciliation Break](05_Reconciliation_Break.md) | Find the cause of two cash breaks, propose the resolution, get the decision of the owning team | Nostro Reconciliation | `inbox/recon` | `samples/recon` |
| 6 | [Failed Trade Management](06_Failed_Trade_Management.md) | Find the cause of five settlement fails across the allocation, holdings and delivery records, rank them by cost, chase and act | Custody, Securities Fails | `inbox/fails` | `samples/fails` |
| 7 | [Corporate Actions](07_Corporate_Actions.md) | Settle the terms of two events from notices that disagree, work out entitlements, collect elections before the custodian deadline | Market Events, Corporate Actions | `inbox/corporate_actions` | `samples/corporate_actions` |

## How Each Document Is Organized

| Section | Content |
|---|---|
| The Situation | The business context and the rules that apply |
| The issues | What is planted in the day, with the expected outcome of each |
| The Work as a Person Does It Today | The manual walk on the screens, with screenshots |
| Proposed To-Do List for the Agents | Tasks by job (watch, read, investigate, propose, resolve, report), assuming several specialized agents |
| Where to Look | Screen and service call for each thing to read |
| How to Act | Screen and service call for each action |
| Done When | The checks that the scenario is complete |

## Testing a Scenario

1. Start the application and press Reset: the day is back at 07:00 with every issue in place
2. Move the clock (play, or `POST /api/clock` with `{"action": "jump", "ts": "2026-12-15T10:00:00"}`)
3. Where the scenario uses files, copy the samples into the drop folder at the time the document gives
4. Check the state of the issues with the answer key of the scenario, for example `GET /api/recon/issues?answer_key=1`

`HG_DAY_ISSUES=0 ./run.sh` starts a day without the planted issues.
