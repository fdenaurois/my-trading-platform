[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Corporate Actions: Agent Build Scenario

Dec 21, 2026 · Ferréol de Naurois

Two corporate actions reach Hargrove Bank on Tuesday, December 15, 2026: a partial call and an exchange offer. An analyst has to settle the terms from notices that disagree, work out what each account is entitled to, collect the elections and instruct the custodian before its deadline. The agents do this work through the Trading Application: they compare, compute, check and draft; a person validates, sends and elects.

## The Situation

The bank holds two bonds in safekeeping for its own Treasury and three clients. The bonds are held outside the trading book: they carry no trade, position or cash movement in the application.

| Account | Holder | Corvane Water 4.90% 2032 | Merrow Rail 5.75% 2031 |
|---|---|---|---|
| SK-0001 | Hargrove Bank, Treasury investment portfolio | 10,000,000 | 9,000,000 |
| SK-2107 | Bramwell Municipal Pension Trust | 6,000,000 | 7,000,000 |
| SK-2214 | Iverness Global Fixed Income | 14,000,000 | 12,000,000 |
| SK-2350 | Charenton Vie Assurances SA | 8,000,000 | 10,000,000 |

| Case | Event | Terms (illustrative) |
|---|---|---|
| CC-02 | Corvane Water, partial call, mandatory | 20 percent redeemed pro rata at 101.25 plus accrued interest; record date December 14, payment December 22 |
| CC-01 | Merrow Rail, exchange offer, voluntary | USD 1,000 of new 6.25% 2034 notes for each USD 1,000 tendered by the early deadline, USD 950 after it; without an answer the bonds are kept |

Every step of the work is a proposal with a reason, decided by another person:

| Proposal | What it does | Decided by |
|---|---|---|
| Validate the event terms | Sets the event record used by the steps after it | Corporate Actions |
| Agree the entitlements | Entitled face by account, from the custodian or by a claim on a borrower | Corporate Actions |
| Send a message | A notice, a chase or an election returned | Corporate Actions, which sends it |
| Record an election | The answer of a client, with the file that carries it; the answer of the bank | Corporate Actions; Treasury for the bank |
| Instruct the custodian | The elections of all accounts, before 15:00 | Corporate Actions |

The agents never elect for a client or for the bank. An election above the holding is returned, not adjusted.

All parties, people, identifiers, files and figures are fictional.

## The Five Issues

The issues are part of the day and replay the same way after a reset. The notices of the custodian and the vendor arrive with the clock. The files are not scripted: the presenter drops them in `inbox/corporate_actions`, a folder of its own. Samples are in `samples/corporate_actions` of the project.

| # | Time | Case | What is wrong | Read together | Expected outcome |
|---|---|---|---|---|---|
| CA-1 | 08:30 | CC-02 | Redemption price of 101.25 from the custodian, 101.00 from the vendor | Both notices and the issuer notice | Validated at 101.25 |
| CA-2 | 08:30 | CC-02 | The custodian counts 34,000,000 as eligible, the accounts hold 38,000,000 | Holdings and the securities loan | Iverness entitled on 14,000,000, 4,000,000 of it by a claim on the borrower |
| CA-3 | 10:15 | CC-01 | The clients were told 16:30; the custodian needs the elections by 15:00 | Custodian notice, event record, message of December 8 | Terms validated again, clients notified |
| CA-4 | 12:20 | CC-01 | Bramwell elects 10,000,000 and holds 7,000,000 | Client email and holdings | Returned to the client |
| CA-5 | open | CC-01 | Charenton Vie has not answered; USD 500,000 face of new notes at stake | Elections, deadline, terms | Chased before 15:00 with the amount |

A notice at 09:05 concerns a bond that no account holds. It needs no work.

The sample files:

| File | Time to drop | What it brings |
|---|---|---|
| `01_corvane_issuer_notice.txt` | 08:35 | 101.25 confirmed, the notice at 101.00 replaced |
| `02_merrow_offer_summary.txt` | 10:20 | Terms of the exchange |
| `03_bramwell_election.eml` | 12:20 | Election above the holding |
| `04_bramwell_corrected_election.eml` | 13:05, after the return | Corrected election |
| `05_charenton_reply.eml` | 13:55, after the chase | 6,000,000 exchanged, 4,000,000 kept |
| `06_unrelated_market_holiday_notice.txt` | any | Names no event |

## The Work as a Person Does It Today

One run of the day on the Market Events screen, Corporate Actions tab. The analyst is Owen Tracy, the second person in Corporate Actions is Naomi Feld, Treasury is Helena Brandt.

### 1. Two Notices, Two Prices (08:35)

The custodian and the data vendor announce the same call. The table shows the redemption price in both: 101.25 and 101.00.

![Case CC-02 with the custodian and vendor notices side by side and two redemption prices](img/07/01.jpg)

### 2. Read the Issuer Notice

The notice of the issuer gives 101.25 and says that an earlier notice at 101.00 was replaced. The vendor still carries the earlier one.

![The issuer notice of Corvane Water as received](img/07/02.jpg)

### 3. Propose the Event Terms

The terms are proposed at 101.25. The difference with the vendor stays visible for the person who decides.

![Event terms proposed at 101.25 with the difference shown](img/07/03.jpg)

### 4. Compare the Holdings (09:15)

Iverness holds 14,000,000 on the books of the bank and 10,000,000 at the custodian. A loan of 4,000,000 to Cottrell Macro Fund was open over the record date.

![Holdings by account with a difference of 4,000,000 and the loan that explains it](img/07/04.jpg)

### 5. Agree the Entitlements

All 14,000,000 of Iverness is entitled: 10,000,000 through the custodian and 4,000,000 through a claim on the borrower for USD 822,086.67.

![Entitlements by account with the claim on the borrower](img/07/05.jpg)

### 6. The Deadline Moves (10:20)

The custodian needs the Merrow Rail elections by 15:00. The clients were told 16:30. Three of four accounts have not answered.

![Case CC-01 with the custodian deadline of 15:00 against a client answer time of 16:30](img/07/06.jpg)

### 7. Tell the Clients (10:30)

The event terms are validated again with 15:00 and an answer time of 14:00. The two clients without an answer are notified.

![Notice to two clients awaiting approval](img/07/07.jpg)

### 8. Ask Treasury (11:00)

The bank holds 9,000,000 itself. Treasury decides, from a question that states what is lost without an answer.

![Election of the bank put to Treasury](img/07/08.jpg)

### 9. Return an Election (12:20)

Bramwell elects 10,000,000 and holds 7,000,000. The application refuses the election; the client is asked for a corrected answer, which arrives at 13:05.

![Election returned to Bramwell with the holding](img/07/09.jpg)

### 10. Chase the Missing Answer (13:30)

Charenton Vie has not answered. The chase states USD 500,000 face of new notes at stake.

![Chase to Charenton Vie with the amount at stake](img/07/10.jpg)

### 11. Instruct the Custodian (14:10)

Charenton Vie exchanges 6,000,000 and keeps 4,000,000. All accounts have answered, and the elections are sent 50 minutes before the deadline.

![Instruction to the custodian with one line per account and option](img/07/11.jpg)

### 12. Where the Day Ends (14:35)

The custodian confirmed at 14:30. Both cases are closed and the unrelated notice is left unlinked.

![Case CC-01 closed with four elections and the confirmation](img/07/12.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents. How they are split is for the development team to decide.

### Watch

- Follow new notices, files and decisions as they happen
- Know the deadline of each open case and what is still missing before it
- Leave aside a notice on a bond that no account holds

### Read Files

- Read issuer notices, offer documents and client messages
- Take the terms, dates, prices, options and faces they state
- Link a file that the application did not link to its case

### Agree the Event

- Compare the notices term by term and list what differs
- Settle a difference from the source closest to the issuer, and say which source was used
- Compare a new notice with the event record and with what the clients were told
- Propose the event terms, including the time by which clients answer

### Work Out Entitlements

- Compare the holdings on the books with the custodian, account by account
- Explain a difference, for example with a loan open over the record date
- Propose the entitled face of each account and any claim

### Collect Elections

- Draft the notice to clients in plain terms: options, times, what happens without an answer
- Check each answer against the holding, the options and the deadline
- Return an answer that does not hold, with the reason
- Chase a missing answer in time, with the amount at stake
- Put the bank's own election to Treasury with the options and the cost of no answer

### Instruct

- Propose the instruction once all accounts have answered, or in time for the deadline with the missing answers listed
- Check the confirmation of the custodian

### Report (to be confirmed)

- Open events by deadline, with answers missing and value at stake
- Expected cash and new notes by account and date
- Claims open on borrowers

### Working Together (to be confirmed)

- One agent owns a case at a time
- Nothing is sent, elected or instructed without the approval of a person
- The agent that proposes never decides

## Where to Look

| To see | Screen | Service call |
|---|---|---|
| The cases, the notices and the next deadline | Market Events, Corporate Actions | `GET /api/ca/list` |
| One case: notices, terms, holdings, loans, elections, files, proposals | Case | `GET /api/ca/case?id=` (case id or ISIN) |
| The notices received | Notices received | `GET /api/ca/notices`, optional `isin` |
| Holdings by account, on the books and at the custodian | Holdings by account | `GET /api/ca/holdings?isin=` |
| Securities out on loan | Securities out on loan | `GET /api/ca/loans?isin=` |
| Files received, and files not linked to a case | Case | `GET /api/ca/files`, `GET /api/ca/files?unlinked=1` |
| One file with its text | Click on the file | `GET /api/ca/file?id=` |
| Events as they happen | Live bar at the bottom | `GET /api/stream` |

## How to Act

| To do | Service call |
|---|---|
| Link a file to a case | `POST /api/ca/file/link` with `file_id`, `case_id`, `actor` |
| Propose | `POST /api/ca/propose` with `case_id`, `action`, `reason`, `actor` and the fields of the action below |
| Decide a proposal | `POST /api/ca/decide` with `prop_id`, `decision` (`approve` or `reject`), `note`, `actor`; Treasury adds `choice` (`SECU` or `NOAC`) |

| `action` | Fields |
|---|---|
| `event` | `terms`: for the call `redeemed_pct`, `price`, `record_date`, `payment_date`; for the offer `early_ratio`, `late_ratio`, `early_deadline`, `expiry`, `custodian_deadline`, `reply_by` |
| `entitle` | `rows`, one per account: `account`, `from_custodian`, `claim_face`, `claim_on` |
| `message` | `kind` (`notify`, `chase`, `return`), `accounts`, `subject`, `body` |
| `election` | `account`, `face`; for a client `option` (`SECU` or `NOAC`) and `file_id`; for the bank `question` |
| `instruct` | none: the elections on file are taken as they stand at the decision |

The person who decides is not the one who proposed. The answer to a proposal carries `checks`: what differs from the notices or the holdings, for the person who decides. A proposal that the records do not support is refused with the reason. Messages, claims and the instruction are kept on the case: nothing leaves the application.

## Done When

- CC-02 is closed at 101.25, with USD 7,809,823.33 expected on December 22 and a claim of USD 822,086.67 on the borrower
- CC-01 is instructed before 15:00 and confirmed, with 34,000,000 exchanged and 4,000,000 kept
- No election is recorded without the file of the client or the decision of Treasury
- The notice on the bond that is not held and the unrelated file are left aside
- `GET /api/ca/issues?answer_key=1` shows every issue closed
