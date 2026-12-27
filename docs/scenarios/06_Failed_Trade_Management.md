[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Failed Trade Management: Agent Build Scenario

Dec 21, 2026 · Ferréol de Naurois

Five securities deliveries of Hargrove Bank are failing on the morning of Tuesday, December 15, 2026. A settlements analyst has to find the cause of each across three records, rank the five by what they cost, chase the counterparty with the evidence, and get the action decided. The agents do this work through the Trading Application: they find the cause, rank the cases and draft the chase; a person sends, approves and decides.

## The Situation

A fail is a delivery that did not settle on its intended settlement date. The Securities Fails tab of the Custody screen lists every bond and repo delivery with its status (pending, failed, settled, cancelled), the days failing and, for EUR securities, an indicative penalty per day.

A case is opened by rule on every delivery that fails. The cause is not on the fail itself. It is found by reading the status advice of the place of settlement and three records:

| Record | What it holds | Service call |
|---|---|---|
| Allocation record | The split of a block to the funds of an investment manager, with the time it was received | `GET /api/failcase/allocations?trade=` |
| Holdings | The face held by depot: place of settlement, sub-custodian, out on repo | `GET /api/failcase/holdings?isin=` |
| Delivery record | The counterparty's agent and account for securities, with validity dates and history | `GET /api/failcase/delivery?party=` |

The work on a case has two parts. The assessment (cause and priority) is recorded directly. An action is proposed and decided by another person:

| Action | When | Decided by |
|---|---|---|
| Chase the counterparty | The counterparty has to deliver or match; the message carries the evidence | Settlements, which sends it |
| Cancel and instruct again | The instruction is wrong against the delivery record or the allocation record | Settlements |
| Partial delivery | Part of the face is held at the place of settlement | Settlements |
| Put to the front office | The fail affects a position: buy in, replacement trade or wait | Front office |

An instruction is only amended to what is on file: the agent and account of the delivery record, the funds and faces of the allocation record, the face held at the place of settlement.

The priority follows the cost of each day the fail stays open, not its value:

| Component | Rule (illustrative rates) |
|---|---|
| Funding | On a delivery of ours that fails, the cash is not received: settlement amount x overnight rate / 360 (USD 4.30 percent, EUR 2.00 percent) |
| Penalty | EUR securities: 0.10 basis point per day for sovereign bonds, 0.20 for other bonds, payable by the party that fails to deliver |
| Cost per day | Funding plus penalty payable, in USD. A receipt that fails costs nothing per day |

All parties, people, identifiers, files and figures are fictional. Reason codes follow the ISO 20022 style and are used for illustration.

## The Five Fails

The five fails are part of the day and replay the same way after a reset. They are open from 07:00. The files are not scripted: the presenter drops them in `inbox/fails`, a folder of its own. Samples are in `samples/fails` of the project.

| # | Trade | Delivery | Value, USD | Cost per day, USD | Reason code | Cause | Expected priority | Expected action |
|---|---|---|---|---|---|---|---|---|
| FT-3 | BOND2612119003 | Deliver USD 20,000,000 Northfield Utilities 5.10% 2031 to Whitlock Asset Management | 19,116,833.33 | 2,283.40 | CMIS, matching instruction not found | Allocated to three funds on December 14 at 16:55, after the block was instructed | 1 | Instruct again, one delivery per fund |
| FT-4 | BOND2612109004 | Deliver EUR 15,000,000 Veltmann Energie 3.375% 2030 to Tamsin Partners LLP | 16,723,047.95 | 1,263.52 | ICAG, incorrect agent | Instructed to the previous custodian of the client | 2 | Instruct again to the agent of the delivery record |
| FT-2 | BOND2612119002 | Deliver USD 9,000,000 Halloran Logistics 5.45% 2033 to Larkspur Pension Plan | 8,950,262.50 | 1,069.06 | LACK, insufficient securities in the account | 4,000,000 held at DTC, 8,000,000 at the sub-custodian | 3 | Partial delivery of 4,000,000 |
| FT-5 | REPO2612049005 | Receive EUR 31,000,000 Bund 2.60% 2036 back from Banque Vernoux, repo closing leg | 33,135,778.00 | 0.00 | CLAC, counterparty insufficient securities | Counterparty short for a second business day | 4 | Put to the front office |
| FT-1 | BOND2612119001 | Receive USD 85,000,000 US Treasury 4.25% 2031 from Pomeroy Securities LLC | 84,501,442.31 | 0.00 | CLAC, counterparty insufficient securities | Counterparty short | 5 | Chase with the evidence |

Sorted by value the order is FT-1, FT-5, FT-3, FT-4, FT-2. Sorted by cost per day, then days failing, the largest fail comes last.

The sample files:

| File | Time to drop | Linked to | What it brings |
|---|---|---|---|
| `01_custodian_fail_report_20261215.csv` | 07:30 | All five cases | Status, reason code and narrative of each failing instruction |
| `02_tamsin_change_of_custodian.eml` | 07:45 | FT-4 | Tamsin moved its custody to Banque Vernoux from December 10 |
| `03_whitlock_allocation.eml` | 08:05 | FT-3 | The three funds, accounts and faces |
| `04_vernoux_repo_collateral.eml` | 08:20 | FT-5 | The bonds are expected on December 17; three offers |
| `05_pomeroy_reply.eml` | 09:40 | FT-1 | Delivery on December 16; a partial of 40,000,000 is possible |
| `06_unrelated_dtc_notice.txt` | any | No case | A maintenance notice that names no instruction |

## The Work as a Person Does It Today

One run of the morning on the Custody screen, Securities Fails tab. The analyst is Sam Kettering, the second person in Settlements is Dana Whitfield, the repo desk is Elena Vasquez.

### 1. The Fail List (07:30)

Five deliveries are failing, USD 162,427,364 in total. Each has a case and no cause yet.

![Securities Fails at 07:30: five failed deliveries with a case each and no cause recorded](img/06/01.jpg)

### 2. Read the Custodian Fail Report

The report of the morning gives a reason code and a narrative for each instruction. It is linked to the five cases.

![The custodian fail report as received, with reason codes and narratives](img/06/02.jpg)

### 3. Find the Cause: Allocation Record

The delivery to Whitlock is unmatched. The allocation record shows three funds received on December 14 at 16:55; the instruction was sent for the block on December 11.

![Fail case of the Whitlock delivery with the allocation record of three funds](img/06/03.jpg)

### 4. Find the Cause: Delivery Record

The delivery to Tamsin went to Fenwick Bank. The delivery record shows Banque Vernoux from December 10, updated on December 12.

![Delivery record of Tamsin Partners: Fenwick Bank superseded by Banque Vernoux](img/06/04.jpg)

### 5. Find the Cause: Holdings

The delivery to Larkspur needs 9,000,000 and 4,000,000 is held at DTC.

![Holdings of Halloran Logistics: 4,000,000 at DTC and 8,000,000 at the sub-custodian](img/06/05.jpg)

### 6. Record the Cause and Rank (07:45)

The cause and the priority are recorded on each case. The list sorts by priority.

![The five fails with cause and priority, sorted by priority](img/06/06.jpg)

### 7. Instruct Again to the Delivery Record (07:50)

For Tamsin the proposal shows the new instruction to Banque Vernoux. It is sent before the 10:00 cut-off of EUR securities and settles the same morning.

![Proposal to cancel and instruct again to Banque Vernoux, awaiting Settlements](img/06/07.jpg)

### 8. Instruct Again per Fund (08:06)

For Whitlock the block instruction is cancelled and three instructions are sent, one per fund.

![Instructions of the case: the block cancelled and three instructions of 9, 7 and 4 million](img/06/08.jpg)

### 9. Put the Repo to the Front Office (08:25)

The question carries the days failing, the penalty and the offers of Banque Vernoux. The repo desk decides.

![The repo fail put to the front office with the question and the three choices](img/06/09.jpg)

### 10. Draft the Chase (08:45)

The chase to Pomeroy carries the instruction, the status advice and the fail report. The analyst approves and sends it.

![Chase to Pomeroy Securities drafted with the evidence, awaiting approval](img/06/10.jpg)

### 11. The Counterparty Replies (09:40)

Pomeroy will deliver on December 16. The case stays open.

![Reply of Pomeroy linked to the case](img/06/11.jpg)

### 12. Where the Morning Ends (09:45)

Two cases are closed, one is partly settled, two are open with their action taken. The cost per day of the open cases is down from USD 4,615.98 to USD 593.92.

![Securities Fails at 09:45: settled late, cancelled and the open part of the partial delivery](img/06/12.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents. How they are split is for the development team to decide.

### Watch

- Follow the fails and their cases; pick up a new case, a new file and a decision as they happen
- Know the cut-off of each place of settlement and what can still settle today

### Read Files

- Read each file received: the custodian fail report, counterparty emails
- Take from the fail report the reason code and narrative of each instruction
- Link a file that the application did not link to its case; leave a file that concerns no case

### Find the Cause

- For each case read the status advice, the allocation record, the holdings and the delivery record
- Compare the instruction with the records: date sent against date of the allocation, agent instructed against agent on file, face to deliver against face held at the place of settlement
- Name the cause with one code and one sentence that cites the record

### Rank

- Compute the cost per day of each open case from the inputs the application gives
- Rank the open cases by cost per day, then by days failing, and record the priority
- Take the cut-off into account: an action that can settle today comes before its cut-off

### Propose

- Propose one action per case, with the reason and the evidence
- Draft the chase: the trade, the instruction, the status advice, the report line, and what is asked of the counterparty
- For the front office state the question, the impact and the options the counterparty offers

### Follow Up

- After a decision, check what was sent and whether it settled
- Read the reply of a counterparty and update the case

### Report (to be confirmed)

- Open cases by priority with cause, cost per day and days failing
- Cases closed in the day, with the days failed and the penalty
- Counterparties and causes that repeat

### Working Together (to be confirmed)

- One agent owns a case at a time
- The assessment is recorded by the agents; nothing is sent to the market or to a counterparty without the approval of a person
- The agent that proposes never decides

## Where to Look

| To see | Screen | Service call |
|---|---|---|
| All deliveries with status, days failing, case, cause and priority | Custody, Securities Fails | `GET /api/fails/list` |
| One delivery with its settlement messages | Delivery detail | `GET /api/fails/item?id=` |
| The cases with impact and priority | Columns of the list | `GET /api/failcase/list` |
| One case: advice, impact, records, files, actions | Delivery detail, lower part | `GET /api/failcase/case?id=` (case id or message id) |
| The allocation of a block | Allocation record | `GET /api/failcase/allocations?trade=` |
| The face held by depot | Holdings | `GET /api/failcase/holdings?isin=` |
| The counterparty's delivery details | Delivery record | `GET /api/failcase/delivery?party=` (counterparty id or name, optional `ccy`) |
| Files received, and files not linked to a case | Delivery detail | `GET /api/failcase/files`, `GET /api/failcase/files?unlinked=1` |
| One file with its text | Click on the file | `GET /api/failcase/file?id=` |
| An instruction, a status advice or a confirmation as a message | Click on the message | `GET /api/message?id=` |
| A trade | Click on the trade | `GET /api/screen?id=` |
| Events as they happen | Live bar at the bottom | `GET /api/stream` |

## How to Act

| To do | Screen | Service call |
|---|---|---|
| Link a file to a case | Link to this case | `POST /api/failcase/file/link` with `file_id`, `case_id`, `actor` |
| Record the cause and priority | Record the cause and priority | `POST /api/failcase/assess` with `case_id`, `cause_code` (`counterparty_short`, `inventory_short`, `late_allocation`, `wrong_delivery_details`, `no_cash`, `other`), `cause`, `priority`, `actor` |
| Propose an action | Propose the action | `POST /api/failcase/propose` with `case_id`, `action` (`chase`, `reinstruct`, `partial`, `escalate`), `reason`, `actor`; a chase adds `to`, `subject`, `body`; a partial adds `face`; an escalation adds `question` |
| Decide a proposal | Approve, Reject | `POST /api/failcase/decide` with `prop_id`, `decision` (`approve` or `reject`), `note`, `actor`; the front office adds `choice` (`buy_in`, `replace`, `wait`) |

The person who decides is not the one who proposed. One proposal is pending on a case at a time.

| Action | Sent on approval |
|---|---|
| Instruct again, partial delivery | A cancellation of the failing instruction (sese.020) and the new instructions (sese.023) at the original settlement date. A new instruction that can settle is confirmed (sese.025) 25 minutes later when that is before the cut-off of its place of settlement. The open part of a partial delivery is not confirmed |
| Chase | The message is kept on the case as sent |
| Put to the front office | The decision is kept on the case |

## Done When

- The five cases carry the cause code of the answer key and a priority from 1 to 5 in the expected order
- FT-3 and FT-4 are instructed again and settle late with one day failing; FT-2 is partly settled with 5,000,000 open
- The chase to Pomeroy is sent with the evidence; the front office has decided on the repo
- The file that concerns no case is left unlinked
- `GET /api/failcase/issues?answer_key=1` shows every issue closed, with the recorded priority equal to the expected priority
