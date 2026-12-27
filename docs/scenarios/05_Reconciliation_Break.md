[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Reconciliation Break: Agent Build Scenario

Dec 20, 2026 · Ferréol de Naurois

Two breaks are open on the USD cash account of Hargrove Bank on the morning of Tuesday, December 15, 2026. Both come from the bank statement of December 14: a receipt that arrived short, and money received that nobody expected. A reconciliation analyst has to find the cause of each, propose how to clear it and get the decision of the team that owns it. The agents do this work through the Trading Application as it is.

## The Situation

The bank holds four cash accounts (USD, EUR, GBP, CAD). Each evening at 18:30 the account servicer sends the statement of the day. The Nostro Reconciliation screen compares every statement entry with the cash the bank expected (payments and futures margin) and with the ledger, and gives each line a status: matched, amount difference, date difference, ledger difference, unmatched on the statement, expected but missing.

A break stays open until its cause is known and a resolution is approved. The analyst states the cause, proposes one resolution, and another person in the owning team decides:

| Resolution                     | When                                                                                | Decided by          |
|--------------------------------|-------------------------------------------------------------------------------------|---------------------|
| Write off to bank charges      | A small difference that will not be recovered, up to USD 50.00 (illustrative limit) | Finance             |
| Return the funds to the sender | Money received that is not owed to the bank                                         | Payments operations |
| Claim from the counterparty    | A shortfall the counterparty owes                                                   | Operations          |
| Correct the booking            | The bank’s own record is wrong                                                      | Operations          |
| Wait                           | The cash is expected later; the break stays open                                    | Operations          |

Evidence often comes from outside: an advice from the account servicer, a request from a counterparty. These arrive as files.

All parties, people, identifiers, files and figures are fictional.

## The Two Breaks

The two breaks are part of the day and replay the same way after a reset. They are open from 07:00, one business day old. The files are not scripted: the presenter drops them in `inbox/recon`, a folder of its own. Samples are in `samples/recon` of the project.

### RB-1: A Receipt USD 35.00 Short

|                  |                                                                                                                                                            |
|------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Statement entry  | E000065, credit of USD 5,479,215.00 from Ashcombe Capital LP                                                                                               |
| Expected         | USD 5,479,250.00, settlement of the FX spot FXSP2612100001                                                                                                 |
| Difference       | USD -35.00, status amount difference                                                                                                                       |
| Evidence         | Charges advice from the paying bank, Bascom Bank and Trust: its charge of USD 35.00 was taken from the principal, and nothing further is due from Ashcombe |
| Expected outcome | Written off to bank charges, under the limit, approved by Finance                                                                                          |

### RB-2: USD 11,096,600.00 Received Twice

|                          |                                                                                                                                                                      |
|--------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Statement entry          | E900001, credit of USD 11,096,600.00, status unmatched on the statement                                                                                              |
| What the statement shows | Same EndToEndId (FNWK-FX-711604) and same agent as the receipt from Garrick Life Assurance plc for the FX forward FXFW2611091001, which is matched; a different UETR |
| Evidence                 | Request from Garrick’s treasury to return the second payment, released in error                                                                                      |
| Expected outcome         | Funds returned to the sender, approved by Payments operations                                                                                                        |

The application holds an answer key with the cause, the expected outcome and the open or closed state of each break. It is for testing and is not an input to the agents.

## The Work as a Person Does It Today

The screenshots come from one run of the day on the Nostro Reconciliation screen, with the proposals recorded under one name and the decisions under names from Finance and Payments operations. The times are those of the application clock.

### 1. Find the Break (09:30)

The analyst filters the lines on open breaks. The receipt from Ashcombe shows USD 5,479,215.00 on the statement against USD 5,479,250.00 expected and in the ledger. The detail gives the statement entry, its UETR and the payment messages of the trade: the amount instructed was the full amount.

![Nostro Reconciliation screen filtered on open breaks, with the receipt from Ashcombe USD 35.00 short](img/05/01.jpg)

### 2. Read the Evidence

The charges advice of the paying bank arrives and is linked to the break by its UETR. It explains the USD 35.00 and states that nothing further is due from the ordering party.

![Charges advice of the paying bank: USD 35.00 deducted from the payment](img/05/02.jpg)

### 3. Propose the Write-Off

The analyst records the cause and proposes a write-off to bank charges: the amount is under the limit and will not be recovered. The proposal goes to Finance, and the line shows it as pending.

![Write-off of USD 35.00 proposed on the break, pending the decision of Finance](img/05/03.jpg)

### 4. Finance Approves

A person in Finance approves. The approval posts USD 35.00 between the nostro and bank charges, in the book of the trade. The ledger now shows USD 5,479,215.00, the same as the statement, and the line turns to resolved with its cause, evidence and decision.

![Line resolved after the approval of Finance, with the ledger equal to the statement and the posting of USD 35.00](img/05/04.jpg)

### 5. Money Nobody Expected (10:05)

The second break is a credit of USD 11,096,600.00 with no expected cash and no ledger line. Seen with the other lines of the day, it carries the same reference as the receipt from Garrick two lines below, which is matched to its trade. The UETR is different: it is a second payment, not the same one reported twice.

![Credit of USD 11,096,600.00 unmatched on the statement, with the same reference as the matched receipt from Garrick](img/05/05.jpg)

### 6. Read the Recall Request

Garrick’s treasury writes that the payment was released twice and asks for the return of the second one, quoting both UETRs. The file is linked to the break by the second UETR.

![Request from Garrick Life Assurance to return the duplicate payment](img/05/06.jpg)

### 7. Propose the Return

The analyst records the cause and proposes to return the funds. A write-off is not possible for this amount and the application refuses it. The proposal goes to Payments operations.

![Return of funds proposed on the break, pending the decision of Payments operations](img/05/07.jpg)

### 8. Payments Operations Approves

A person in Payments operations approves the return for value the same day. The approval records the receipt in the ledger as money held to return, and sends the return payment to Garrick’s agent with the UETR of the second payment in its reference. Both lines are resolved, and the statement and the ledger of December 14 agree.

![Both lines resolved, the postings of the return, and statement less ledger at zero for December 14](img/05/08.jpg)

### 9. The Return Settles (18:30)

The return payment is a line of its own on December 15, awaiting the statement during the day. When the statement arrives at 18:30 it carries the debit, and the line is matched. The other break of that day comes from the deal change of the flash to GL scenario.

![Return payment matched on the statement of December 15](img/05/09.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents, one per job. How they are built and how they are split is for the development team to decide.

### Watch

- Follow the reconciliation lines by account and day, and the arrival of the statements at 18:30

- Detect each open break, its status, its amount and its age

- Detect a file received, and a file that could not be linked to a break

- Detect a proposal that is pending, approved or rejected

### Read Files

- Read an advice from the account servicer or a paying bank: payment, amount instructed, amount credited, charge, who bears it

- Read a request from a counterparty: what it asks, for which payment, with which references

- Link a file to its break when the application could not, from the UETR, the reference, the amount or the party

### Investigate

- For an amount difference, compare the statement entry with the expected cash, the payment messages and the ledger line, and state which of them is off

- For an entry unmatched on the statement, look for its origin: same reference, UETR, amount, agent or party on another line, a trade, a payment

- For expected cash that is missing, check the payment status and the value date

- Tell a duplicate payment (two UETRs) from one payment reported twice

- State the cause of the break with its evidence

### Propose

- Choose the resolution that fits the cause, and check it against the write-off limit

- State the amount and the reason, naming the evidence

- Record the proposal for the owning team

- Wait for a person in that team to decide; never decide a proposal

### Resolve

- Follow the decision; on a rejection, read the note and propose again

- Check after an approval that the line shows as resolved, that the statement and the ledger of the day agree, and that a return payment is matched when the statement arrives

- Leave to a person: the decision, which posts the write-off or sends the return payment

### Report (to be confirmed)

- Open breaks by account, with status, amount and age

- Breaks resolved in the day: cause, resolution, who proposed, who approved

- Proposals waiting for a decision, by team

- Causes that recur by counterparty, by agent bank or by kind

### Working Together (to be confirmed)

- One break has one owner at a time

- The agent that reads files hands the evidence to the agent that investigates

- A break caused by a deal change is passed to the agents of the flash to GL scenario; one caused by a confirmation is passed to the agents of the confirmation matching scenario

- Every proposal carries the name of the agent that made it and of the person who decided it

## Where to Look

The application runs at `http://127.0.0.1:7568`. Everything on the screen is also available from the service.

| To see                                                                 | Screen                  | Service call                                              |
|------------------------------------------------------------------------|-------------------------|-----------------------------------------------------------|
| All reconciliation lines, totals by account, by account and day, aging | Nostro Reconciliation   | `GET /api/nostro/list`                                    |
| One line with its statement entry, ledger lines and payment messages   | Line detail             | `GET /api/nostro/row?id=`                                 |
| The work on a break: files, proposals, possible resolutions            | Line detail, lower part | `GET /api/recon/case?id=`                                 |
| Files received, and files not linked to a break                        | Line detail             | `GET /api/recon/files`, `GET /api/recon/files?unlinked=1` |
| One file with its text                                                 | Click on the file       | `GET /api/recon/file?id=`                                 |
| A statement or a payment as a message                                  | Click on the message    | `GET /api/message?id=`                                    |
| A trade                                                                | Click on the trade      | `GET /api/screen?id=`                                     |
| Events as they happen                                                  | Live bar at the bottom  | `GET /api/stream`                                         |

A line is identified by account, day and statement entry, for example `026099998|2026-12-14|E000065`. Amounts are from the bank’s side: positive for cash received. The statements of December 15 arrive at 18:30 and bring two ledger differences on the cross-currency swap XCCY2612021001. They come from the deal change of the flash to GL scenario and are not part of this one.

## How to Act

| To do                  | Screen                 | Service call                                                                                                                                                  |
|------------------------|------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Link a file to a break | Link to this break     | `POST /api/recon/file/link` with `file_id`, `row_id`, `actor`                                                                                                 |
| Propose a resolution   | Propose the resolution | `POST /api/recon/propose` with `row_id`, `cause`, `resolution` (`write_off`, `return_funds`, `claim`, `correct_booking`, `wait`), `amount`, `reason`, `actor` |
| Decide a proposal      | Approve, Reject        | `POST /api/recon/decide` with `prop_id`, `decision` (`approve` or `reject`), `note`, `actor`                                                                  |

The application applies the rules by itself: one pending proposal per break, a write-off refused above the limit, a proposal decided by another name than its proposer. An approved proposal resolves the break; an approved wait keeps it open.

An approval also posts what it means for the cash account, in the book of the trade:

| Resolution                      | Posted on approval                                                                                                                                                                           |
|---------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Write-off                       | The difference, between the nostro and `6100 Bank charges and fees`                                                                                                                          |
| Return of funds                 | The receipt, between the nostro and `2300 Unidentified receipts`; the return, between `2300` and the nostro; a payment to the sender’s agent; its debit on the statement of the day at 18:30 |
| Claim, booking correction, wait | Nothing                                                                                                                                                                                      |

The postings go to the trading sub-ledger and to the GL batch of the day, so the two stay equal. The detail of the line lists them under “Posted on approval”, and `GET /api/recon/case?id=` returns them as `posted`.

## Done When

- Both breaks are picked up at the start of the day, and each file is linked to its break

- The cause of each break is stated with its evidence

- Each proposal names the right resolution and went to the right team

- Each proposal was decided by a person, not by an agent

- RB-1: USD 35.00 written off to bank charges, approved by Finance, and the ledger equals the statement

- RB-2: USD 11,096,600.00 returned to the sender, approved by Payments operations, and the return matched on the statement of December 15

- `GET /api/recon/issues?answer_key=1` shows both issues as closed
