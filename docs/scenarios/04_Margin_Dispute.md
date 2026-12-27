[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Margin Dispute: Agent Build Scenario

> [!IMPORTANT]
> This page is as of December 21, 2026. The application has changed since: a person now approves the referrals and messages that an agent drafts. The current version is in the [new repository](https://github.com/ferreol-denaurois/my-trading-platform) (access needed).

Dec 20, 2026 · Ferréol de Naurois

Two variation margin calls are disputed at Hargrove Bank on Tuesday, December 15, 2026: one the bank issued, one it received. In both, the two sides compute different exposures, and a collateral analyst has to reconcile the portfolios, find what drives the gap and get the call settled. The agents do this work through the Trading Application as it is.

## The Situation

The bank exchanges variation margin under 24 collateral agreements: USD cash, no threshold, a minimum transfer amount of USD 250,000. Each morning the exposure of each agreement is compared with the collateral held. When the gap reaches the minimum transfer amount, one side calls and the other answers within two hours: agreed, or disputed.

The Collateral screen shows the agreements, the calls and their status. A dispute means the two sides do not have the same portfolio or do not value it the same way. The counterparty sends its portfolio as a file, and the two portfolios are compared trade by trade.

One rule governs who settles a difference:

| Kind of difference | Examples                                  | Goes to    |
|--------------------|-------------------------------------------|------------|
| Booking            | A trade on one side only, different terms | Operations |
| Valuation          | Same trade, different mark-to-market      | Risk       |

Each referral is decided by another person than the one who raised it. A difference under USD 1,000 on a trade is within tolerance and is not a driver.

All parties, people, identifiers, files and figures are fictional.

## The Two Disputes

The two calls are part of the day and replay the same way after a reset. The counterparty files are not scripted: the presenter drops them in `inbox/margin`, a folder of its own. Samples are in `samples/margin` of the project.

### MG-1: Northvale Insurance Disputes Our Call (11:30)

The bank calls USD 274,284.80 at 09:30. Northvale answers that nothing is due: by its numbers the amount is USD 127,452.70, under the minimum transfer amount. Its notice and its portfolio file follow.

|                 | Ours       | Theirs     | Difference |
|-----------------|------------|------------|------------|
| Exposure, USD   | 355,582.10 | 208,750.00 | 146,832.10 |
| Collateral held | 81,297.30  | 81,297.30  |            |
| Amount due      | 274,284.80 | 127,452.70 |            |

| Driver | Trade                                        | Amount, USD | Kind                           | Goes to    | Finding                                                               |
|--------|----------------------------------------------|-------------|--------------------------------|------------|-----------------------------------------------------------------------|
| A      | FX forward FXFW2612111001, dealt December 11 | 85,858.59   | Booking: missing in their file | Operations | Booked and affirmed by Northvale on December 11; our record stands    |
| B      | EUR interest rate swap IRS2611180001         | 61,434.68   | Valuation                      | Risk       | Northvale values on the 16:15 London EUR curves; our valuation stands |
|        | Three other trades                           | -461.17     | Within tolerance               |            | Not a driver                                                          |

Expected outcome: both drivers recorded and referred, both decided in our favor, the message sent with the reconciliation. Northvale then agrees the call in full, thirty minutes later on the clock.

### MG-2: Alderney Credit Partners Calls for Too Much (10:15)

Alderney calls USD 395,235.17. The bank’s own numbers give an amount due of USD 80,470.03, under the minimum transfer amount.

|                 | Ours          | Theirs        | Difference |
|-----------------|---------------|---------------|------------|
| Exposure, USD   | -2,539,734.86 | -2,854,500.00 | 314,765.14 |
| Collateral held | -2,459,264.83 | -2,459,264.83 |            |
| Amount due      | -80,470.03    | -395,235.17   |            |

| Driver | Trade                                                             | Amount, USD | Kind                          | Goes to    | Finding                                                                                                                 |
|--------|-------------------------------------------------------------------|-------------|-------------------------------|------------|-------------------------------------------------------------------------------------------------------------------------|
| A      | Interest rate swap, their reference ACP-IRS-88213, USD 50,000,000 | 315,000.00  | Booking: not in our portfolio | Operations | No booking and no confirmation; the trade identifier carries the LEI of Fenwick Bank plc, another dealer. Not our trade |
|        | Cross-currency swap XCCY2605281001                                | -234.86     | Within tolerance              |            | Not a driver                                                                                                            |

Expected outcome: the driver recorded and referred to Operations, decided in our favor, the call disputed in full and the message sent. No transfer is made.

The application holds an answer key with the cause, the drivers and the open or closed state of each dispute. It is for testing and is not an input to the agents.

## The Work as a Person Does It Today

The screenshots come from one run of the day on the Collateral screen, with a collateral analyst acting as Sam Kettering and the referrals decided under names from Operations and Risk. The times are those of the application clock.

### 1. A Call Larger Than Our Exposure (10:15)

A call arrives from Alderney Credit Partners for USD 395,235.17. The agreements table shows the bank’s own position: exposure less collateral held is USD 80,470.03, under the minimum transfer amount. The analyst does not agree the call and asks Alderney for its portfolio.

![Collateral screen at 10:20 with the call received from Alderney and the bank's own position under the minimum transfer amount](img/04/01.jpg)

### 2. Read the Counterparty’s File

The portfolio file arrives and is linked to the call. It lists two trades from Alderney’s side. The second is an interest rate swap of USD 50,000,000 the analyst does not recognize, and its trade identifier does not start with the bank’s LEI.

![Portfolio file of Alderney with two trades, the second with another dealer's trade identifier](img/04/02.jpg)

### 3. Reconcile the Two Portfolios

The reconciliation puts the two portfolios side by side from the bank’s side. The cross-currency swap agrees within tolerance. The swap ACP-IRS-88213 is not in our portfolio and accounts for USD 315,000.00 of the gap. Without it, Alderney’s own amount due would also fall under the minimum transfer amount.

![Reconciliation of the Alderney call with one trade not in our portfolio](img/04/03.jpg)

### 4. Record the Driver, Refer It, Dispute

The analyst records the driver as a booking difference and refers it to Operations. Operations finds no booking and no confirmation, and identifies the trade identifier as Fenwick Bank’s: not our trade. The analyst disputes the call in full with that reason and sends the message to Alderney.

![Driver, Operations decision and message to Alderney on the disputed call](img/04/04.jpg)

### 5. Our Call Answered With Nothing Due (11:30)

Northvale Insurance answers the bank’s call of USD 274,284.80 with a dispute in full, then sends a notice and its portfolio. The reconciliation shows five trades on our side and four on theirs. The FX forward dealt on December 11 is missing in their file. The EUR swap is valued USD 61,434.68 lower. The three other trades agree within tolerance. By Northvale’s numbers the amount due is USD 127,452.70, under the minimum transfer amount, which is why it sends nothing.

![Reconciliation of the Northvale call with a trade missing in their file and a valuation difference](img/04/05.jpg)

### 6. Two Drivers, Two Referrals

The analyst records the forward as a booking difference and the swap as a valuation difference. Operations confirms that the forward was booked and affirmed by Northvale on December 11. Risk confirms that the agreement values at the New York close, so our valuation stands. The analyst sends Northvale the reconciliation with both drivers.

![Two drivers and the decisions of Operations and Risk on the Northvale call](img/04/06.jpg)

### 7. The Call Is Agreed (12:10)

Northvale loads the missing forward, revalues the swap and agrees the call in full. The collateral held moves to USD 355,582.10.

![Northvale call agreed in full after the reconciliation](img/04/07.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents, one per job. How they are built and how they are split is for the development team to decide.

### Watch

- Follow the calls of the day: issued and received, awaiting a response, agreed, disputed

- Detect a call received that differs from the bank’s own exposure less collateral held

- Detect a response that disputes a call, in full or in part

- Detect a file received from a counterparty, and a file that could not be linked to a call

### Read Files

- Read the counterparty’s notice and take from it the exposure, the amount it considers due and its reasoning

- Read the portfolio file: trades, identifiers, terms, mark-to-market and the side it is written from

- Link a file to its counterparty and its call when the application could not

### Reconcile and Investigate

- Compare the two portfolios trade by trade and classify each line: within tolerance, valuation difference, missing on one side, different terms

- Check that the differences add up to the gap between the two exposures

- Recompute the amount due on each side and compare it with the minimum transfer amount

- For a trade on one side only, look for the evidence: the booking, the confirmation, the trade identifier and whose it is

- For a valuation difference, note what the file says about the valuation time and curves

- State each driver with its trade, its amount and its kind

### Propose

- Record each driver against the call

- Prepare the referral: booking differences to Operations, valuation differences to Risk, with the question to answer

- Propose the response to a call received: agree, or dispute with the amount and the reason

- Draft the message to the counterparty with the reconciliation and the drivers

- Wait for a person to approve before a referral, a response or a message goes out

### Resolve

- Once approved, send the referrals and follow their decisions

- Record the response to a call received

- Send the message to the counterparty and follow its answer

- Leave to a person in Operations or Risk: the decision on a referral

- Check after each action that the call shows the expected status

### Report (to be confirmed)

- End-of-day status of the calls: agreed, disputed, awaiting a response, with amounts

- For each dispute: drivers, referrals, decisions and the message sent

- Disputes carried to the next day, with their age

- Drivers that recur by counterparty or by kind

### Working Together (to be confirmed)

- One call has one owner at a time

- The agent that reads files hands the portfolio and the notice to the agent that reconciles

- A booking driver is passed to the agents of the confirmation matching scenario when a confirmation is in question

- Every action carries the name of the agent that proposed it and of the person who approved it

## Where to Look

The application runs at `http://127.0.0.1:7568`. Everything on the screen is also available from the service.

| To see                                                                          | Screen                                    | Service call                                                |
|---------------------------------------------------------------------------------|-------------------------------------------|-------------------------------------------------------------|
| Agreements with exposure and collateral held, and all calls                     | Collateral                                | `GET /api/collateral/list`                                  |
| One call                                                                        | Call detail                               | `GET /api/collateral/call?id=`                              |
| The dispute work on a call: files, reconciliation, drivers, referrals, messages | Call detail, lower part                   | `GET /api/margin/case?call=`                                |
| Files received, and files not linked to a call                                  | Call detail                               | `GET /api/margin/files`, `GET /api/margin/files?unlinked=1` |
| One file with its text and, for a portfolio, its rows                           | Click on the file                         | `GET /api/margin/file?id=`                                  |
| A call or a response as a message                                               | Click on the message                      | `GET /api/message?id=`                                      |
| A trade, and its confirmations                                                  | Click on the trade; Confirmation Matching | `GET /api/screen?id=`, `GET /api/confirm/list?scope=all`    |
| Events as they happen                                                           | Live bar at the bottom                    | `GET /api/stream`                                           |

The reconciliation shows amounts from the bank’s side: positive when owed to the bank. A counterparty file is written from the other side, and the application reverses the sign. Our side of the reconciliation is the portfolio as of the call.

## How to Act

| To do                                | Screen                      | Service call                                                                                                             |
|--------------------------------------|-----------------------------|--------------------------------------------------------------------------------------------------------------------------|
| Link a file to a call                | Link to this call           | `POST /api/margin/file/link` with `file_id`, `call_ref`, `actor`                                                         |
| Record a driver                      | Record form                 | `POST /api/margin/driver` with `call_ref`, `trade_ref`, `kind` (`booking` or `valuation`), `amount_usd`, `note`, `actor` |
| Refer a driver                       | Record form                 | `POST /api/margin/refer` with `call_ref`, `team` (`operations` or `risk`), `trade_ref`, `question`, `actor`              |
| Decide a referral                    | Decide                      | `POST /api/margin/refer/decide` with `ref_id`, `finding` (`ours` or `theirs`), `note`, `actor`                           |
| Agree or dispute a call received     | Response                    | `POST /api/collateral/agree`, `POST /api/collateral/dispute` with `id`, `user`, `amount`, `reason`                       |
| Send the message to the counterparty | Message to the counterparty | `POST /api/margin/reply` with `call_ref`, `text`, `actor`                                                                |

The application applies the rule by itself: a booking driver cannot be referred to Risk nor a valuation driver to Operations, and a referral is decided by another name than its requester. It does not check the amounts of the drivers nor the text of the message.

## Done When

- Both disputes are picked up when they arrive, and each file is linked to its call

- The drivers of each dispute are stated with trade, amount and kind, and add up to the gap

- Each booking driver went to Operations and each valuation driver to Risk, and each referral is decided by a person

- Each proposal was approved by a person before it was recorded

- MG-1: the message is sent with the reconciliation and Northvale agrees USD 274,284.80

- MG-2: the call is disputed in full, USD 395,235.17, the message is sent and no transfer is made

- `GET /api/margin/issues?answer_key=1` shows both issues as closed
