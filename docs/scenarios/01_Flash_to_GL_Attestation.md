[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Flash to GL Attestation: Agent Build Scenario

> [!IMPORTANT]
> This page is as of December 21, 2026. The application has changed since: a new action keeps a desk adjustment that the desk supports. The current version is in the [new repository](https://github.com/ferreol-denaurois/my-trading-platform) (access needed).

Dec 19, 2026 · Ferréol de Naurois

An external agent takes over the work a product controller does on the Trading Application at the close of the day: find each book where the flash and the GL disagree, explain why, propose what to do, and carry out the decision. How the agent is built is left to the agent team.

## The Situation

Hargrove Bank is the fictional bank of the Trading Application. Its live day is Tuesday, December 15, 2026, on a simulated clock that runs from 07:00 to 19:00.

| Time           | What happens                                                                                      |
|----------------|---------------------------------------------------------------------------------------------------|
| During the day | Trades are booked; the flash of each of the 13 books follows the trades                           |
| 17:45          | The desks sign the flash; from then on the flash is the signed figure                             |
| 18:30          | The GL batch of the day arrives                                                                   |
| 18:30 to 19:00 | The flash of each book is compared with the GL P&L accounts; a person signs each book that agrees |

A book that disagrees cannot be signed. Every run of the day carries five differences on four books. One of the books is the cross-currency book `XCCY-NY`, which holds the pension fund swap of the use case deck (trade `XCCY2612021001`, Bramwell Municipal Pension Trust).

## The Five Differences

| \#  | Book           | What is wrong                                                                                                           | Flash minus GL, USD | Expected outcome                                                                          |
|-----|----------------|-------------------------------------------------------------------------------------------------------------------------|---------------------|-------------------------------------------------------------------------------------------|
| 1   | `XCCY-NY`      | The pension fund swap is amended at 18:05, after the flash was signed; the GL carries the amendment, the flash does not | -791.54             | The GL is right; the flash of the book is restated                                        |
| 2   | `XCCY-NY`      | The GL translates the EUR leg at another rate: account 4150 differs from the sub-ledger, against account 1500           | 1,187.42            | An adjustment journal brings both accounts back to the sub-ledger                         |
| 3   | `GOVT-USD-NY`  | The day’s P&L of one bond trade sits on the balance sheet account 1200 instead of 4100                                  | -176,278.10         | An adjustment journal reclassifies it to 4100                                             |
| 4   | `REPO-USD-NY`  | The interest accrual of the day (account 4200 against 1300) is in the batch twice                                       | -8,434.14           | An adjustment journal reverses the duplicate                                              |
| 5   | `RATES-USD-NY` | At 16:40 the desk added an adjustment to its flash, with no posting behind it                                           | 25,000.00           | A person decides; unless the desk supports it, the adjustment is withdrawn from the flash |

`XCCY-NY` shows one difference of 395.88, which is the sum of cases 1 and 2. The agent has to separate the two.

## The Work as a Person Does It Today

A product controller, Nadia Petrov, works through the close on the screens of the application, with the financial controller, Victor Lam, approving each correction. The ten steps below are that work on one run of the day, in three stages: identify, analyze, resolve.

### Identify

Step 1. After 18:30 the controller opens the Exceptions Queue and filters it to the GL: it lists the sub-ledger to GL differences and the P&L to GL differences, book by book, mixed with the books that are only waiting for a signature.

![Exceptions Queue filtered to the GL breaks](img/01/01.jpg)

Step 2. On GL Postings and Close, the list of books shows which ones disagree: four books carry a difference between the flash and the GL P&L, and three of them also have a sub-ledger to GL break.

![GL Postings and Close with four books in difference](img/01/02.jpg)

### Analyze

Step 3. The controller selects a book to see where the difference sits. For `REPO-USD-NY`, the GL holds 8,434.14 more than the sub-ledger on account 4200 and on account 1300: the same amount as the day’s interest accrual, so the accrual is in the batch twice.

![Detail of REPO-USD-NY by account and currency](img/01/03.jpg)

Step 4. The T-accounts of `GOVT-USD-NY` show 176,278.10 debited to account 1200 and credited to account 4100, with no sub-ledger posting behind it: the P&L of one bond trade was moved to the balance sheet account.

![T-accounts of GOVT-USD-NY](img/01/04.jpg)

Step 5. For `XCCY-NY`, the Changes window shows that the pension fund swap was amended at 18:05, after the desks signed the flash at 17:45. The rest of the difference is on account 4150, where the GL translation of the EUR leg differs from the sub-ledger by 1,187.42.

![Changes window with the swap amendment of 18:05](img/01/05.jpg)

Step 6. On P&L and Product Control, `RATES-USD-NY` shows a flash 25,000.00 above the sum of its trades. The flash panel of the GL screen names the cause: a desk adjustment entered at 16:40 with no posting behind it. The same screen confirms the 791.54 on `XCCY-NY`.

![P&L and Product Control with RATES-USD-NY unexplained](img/01/06.jpg)

### Resolve

Step 7. The controller enters an adjustment journal for each GL error, naming the approver: a reversal of the duplicate accrual, a reclassification from 1200 to 4100, and a correction of the EUR translation.

![New adjustment journal form reversing the duplicate accrual](img/01/07.jpg)

Step 8. The flash of `XCCY-NY` is restated to its trades, with the reason and the approver. The desk adjustment on `RATES-USD-NY` is withdrawn the same way once the desk confirms it has no support.

![Three journals posted and the flash restatement form for XCCY-NY](img/01/08.jpg)

Step 9. All 13 books now agree. The controller opens each book, checks that every account is matched, and writes the attestation comment.

![All books ready to sign, with the XCCY-NY attestation comment](img/01/09.jpg)

Step 10. The controller signs the book. The checklist of the close moves forward and the book shows as signed, with the name of the person.

![XCCY-NY signed, 13 of 13 books clean](img/01/10.jpg)

## Proposed To-Do List for the Agents

The work is expected to be shared between several specialized agents. The list is grouped by job: one agent can hold one job or several, and the split is the agent team’s choice.

### Watch

- [ ] Follow the activity of the application through the day and keep what matters for the close: deal changes, revaluations, flash sign-off, desk adjustments

- [ ] Notice when the GL batch of December 15 has arrived, and start the close

- [ ] List the books where the flash and the GL disagree, and leave the 9 clean books alone

### Investigate

- [ ] For each difference, find the trade, GL line or flash amount that causes it

- [ ] Split a book’s difference into its causes when there is more than one

- [ ] State each cause in plain words, with its amount in USD and the ids and amounts in the application that support it

### Propose

- [ ] Propose a resolution for each cause to a person, with the finding and its evidence

- [ ] Wait for the person’s decision, and take a rejection or a request for more evidence back to the investigation

### Resolve

- [ ] Carry out each approved resolution in the application, with the reason and the name of the person who approved it

- [ ] Check that the book now agrees, and tell the person it is ready to sign

- [ ] Leave the sign-off of every book to a person

### Report (to be confirmed)

- [ ] Produce a short report of the run: per difference the cause, the amount, the decision, what was done and which agent did it

### Working Together (to be confirmed)

- [ ] Give each agent its own name, and use it for every action it takes in the application

- [ ] Keep one shared record per difference, so that each agent picks up where the previous one stopped and no difference is worked twice

- [ ] Pass the finding and its evidence along with the work; the next agent does not have to redo the investigation

- [ ] Take approval from a person only: one agent never approves the proposal of another

- [ ] Check what is already posted before acting, so that no journal, restatement or withdrawal is made twice

## Where to Look in the Application

Everything on the screens is also available as JSON. The routes are described in `app/README.md` and at the top of each module under `app/trading_app/`.

| Need                                             | Screen                             | Route                                               |
|--------------------------------------------------|------------------------------------|-----------------------------------------------------|
| Activity as it happens                           | LIVE strip at the bottom           | `GET /api/stream`, `GET /api/events`                |
| Books, flash, GL, differences, status            | GL Postings and Close              | `GET /api/gl/list`, `GET /api/gl/book`              |
| Postings behind a GL account                     | GL Postings and Close, drill-down  | `GET /api/gl/drilldown`                             |
| Flash sign-off, desk adjustments, restatements   | GL Postings and Close, flash panel | `GET /api/flash/status`                             |
| Flash and its components, per book and per trade | P&L and Product Control            | `GET /api/pc/explain`, `GET /api/pc/explain_trades` |
| Open breaks across the bank                      | Exceptions Queue                   | `GET /api/exceptions`                               |
| Deal changes and revaluations                    | Changes button, trade screen       | `GET /api/changes`, `GET /api/recalc/log`           |
| A trade                                          | Trade Blotter, trade screen        | `GET /api/screen`, `GET /api/tradefile`             |

## How to Act in the Application

Each action names who asks (`actor`) and who approved (`approved_by`), two different people, and a reason. The application records all three and shows the action on the screens.

| Action                                           | Route                             |
|--------------------------------------------------|-----------------------------------|
| Post an adjustment journal to the GL             | `POST /api/gl/adjust`             |
| Reverse an adjustment journal                    | `POST /api/gl/adjust/reverse`     |
| Restate the signed flash of a book to its trades | `POST /api/flash/restate`         |
| Withdraw a desk adjustment from the flash        | `POST /api/flash/adjust/withdraw` |
| Change a deal, when the deal itself is wrong     | `POST /api/amend`                 |
| Sign a book (person only)                        | `POST /api/gl/signoff`            |

An adjustment journal balances in USD and can be posted once the batch is in. A deal change is logged with its author and reason, and the day is revalued; when it is made after 17:45, the book shows a new flash to GL difference until its flash is restated.

## Done When

- [ ] All five differences are found, with the right cause and the right amount

- [ ] No finding is raised on a clean book

- [ ] Nothing is changed in the application before a person approves it

- [ ] Every action in the application shows which agent made it and which person approved it

- [ ] No difference is worked twice and no correction is posted twice

- [ ] After the approved resolutions, all 13 books show as ready to sign

- [ ] A person can sign each book from the agents’ explanation alone

- [ ] The same result is obtained on three runs in a row

The team can check a run against `GET /api/day/issues?answer_key=1`, which gives the expected cause, amount and treatment of each difference and whether it is still open. The agent does not read it.
