[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Confirmation Matching: Agent Build Scenario

Dec 20, 2026 · Ferréol de Naurois

Hargrove Bank sends 25 trade confirmations on Tuesday, December 15, 2026 and compares each counterparty reply with its own record. Eight of them need work that a confirmations analyst does by hand today: investigate the difference, decide who is right, and get the confirmation matched. The agents do this work through the Trading Application as it is.

## The Situation

The Confirmation Matching screen pairs each confirmation the bank sends with the counterparty’s reply and compares them field by field: amounts, currencies, rate, dates, settlement agents. A pair is awaiting a reply, matched or mismatched. The comparison is already automatic. The work that remains is the investigation and the resolution.

Replies arrive in three ways: as messages through the confirmation platforms, as signed documents from corporate clients, and occasionally as a confirmation for a trade the bank does not have.

One rule governs who may change what:

| Kind of term  | Examples                                                  | Who decides                                                      | What the agents may do                                                   |
|---------------|-----------------------------------------------------------|------------------------------------------------------------------|--------------------------------------------------------------------------|
| Financial     | Rate, amounts, dates, day count, the existence of a trade | The front office validates; only its decision amends the booking | Investigate, propose, send to the front office, then act on the decision |
| Non-financial | Settlement agents                                         | Operations, when the new value is the instruction on file        | Amend our confirmation and reissue it                                    |

A dispute that keeps the booking as it is, on evidence operations holds (a holiday calendar for example), does not change a financial term.

All parties, people, identifiers, documents and events are fictional.

## The Eight Issues

The issues are part of the day and replay the same way after a reset.

| \#   | Time       | Trade                                                | What arrives                                                                    | What is behind it                                                                                              | Expected outcome                                                                                               |
|------|------------|------------------------------------------------------|---------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|
| CF-2 | 09:06      | FX swap FXSW2612151004, far leg, Dunmore Energy      | Signed confirmation with value date January 18, 2027; ours says January 19      | January 18 is Martin Luther King Jr. Day in New York; the counterparty ignored the holiday                     | Disputed with the calendar as evidence; the counterparty returns a corrected confirmation and the pair matches |
| CF-7 | 12:20      | None                                                 | Affirmation from Halcyon Quantitative for an EUR 8,000,000 spot trade           | Addressed to Hargrove Securities Europe SA, an affiliate, and delivered to the bank by mistake                 | Sent to the front office, which confirms there is no such trade; returned to the counterparty, nothing matched |
| CF-3 | 14:23      | FX forward FXFW2612151002, Lindenhof                 | Reply shows MRLWUS33 as the counterparty’s USD agent; ours shows BSCMUS33       | Our confirmation carries the counterparty’s previous agent; the instruction on file says MRLWUS33              | Our confirmation amended to the instruction on file by operations and reissued; matched                        |
| CF-4 | 15:53      | Cross-currency swap XCCY2612151001, Montclair        | EUR 40,760,869.56 against our 40,760,869.57                                     | USD 45,000,000 divided by 1.104 is 40,760,869.565, rounded two ways                                            | Accepted with the reason recorded                                                                              |
| CF-1 | 16:12      | FX forward FXFW2612151001, Iverness                  | Affirmation at 1.37035 and CAD 20,555,250; ours 1.37305 and CAD 20,595,750      | Two digits swapped at booking                                                                                  | Sent to the front office, which validates 1.37035; booking amended, confirmation reissued, matched             |
| CF-6 | From 15:39 | Interest rate swap IRS2612151004, Pemberton Foods    | Signed long-form confirmation as a scanned document, fixed leg day count 30/360 | The booking and our confirmation say ACT/360; the screen does not compare this term until the document is read | Recorded from the document, sent to the front office, which confirms ACT/360; disputed with the client         |
| CF-5 | 18:00      | FX swap FXSW2612151001, both legs, Mattox Industries | No reply through the platform; a signed confirmation as a scanned document      | A corporate client that signs on paper                                                                         | Chaser sent; the document is read and recorded against both legs, which match                                  |
| CF-8 | 18:05      | Cross-currency swap XCCY2612021001, Bramwell         | The front office amends the notional from USD 85,000,000 to 86,000,000          | The confirmation matched on December 2 no longer reflects the deal                                             | Confirmation reissued with the amended amounts and matched again                                               |

CF-8 is the same deal amendment that creates the first difference of the flash to GL scenario. The two signed documents of CF-5 and CF-6 are not part of the script: they are dropped by the presenter in `inbox/confirmations`, a folder separate from the client onboarding documents. Samples are in `samples/confirmations` of the project.

Two FX spot trades done late in the day are answered after the 18:00 deadline, at 18:32 and 18:37. They are not planted issues and show as past deadline for about half an hour.

The application holds an answer key with the cause and the open or closed state of each issue. It is for testing and is not an input to the agents.

## The Work as a Person Does It Today

The screenshots come from one run of the day on the Confirmation Matching screen, with a confirmations analyst acting as Sam Kettering and front office decisions recorded under trader names. The times are those of the application clock.

### 1. A Value Date That Falls on a Holiday (09:10)

The far leg of an FX swap with Dunmore Energy shows as mismatched on the value date: January 19, 2027 on our side, January 18 on the signed confirmation. The analyst checks a calendar: January 18 is Martin Luther King Jr. Day in New York, so the date rolls to January 19. The booking stays as it is. The analyst disputes with the reason, and the counterparty returns a corrected confirmation about twenty-five minutes later.

![Field comparison of the far leg with the value date differing, and the dispute comment](img/03/01.jpg)

### 2. A Confirmation for a Trade the Bank Does Not Have (12:20)

An affirmation from Halcyon Quantitative arrives for an EUR 8,000,000 spot trade and matches nothing. The analyst reads it: it is addressed to Hargrove Securities Europe SA, an affiliate, and was delivered to the bank. No trade with Halcyon for that amount is in the blotter. Whether a trade exists is for the front office to say: the analyst sends it there, the spot desk confirms there is no such trade, and the analyst returns the affirmation to the counterparty.

![Affirmation with no trade, addressed to an affiliate, with the request to the front office](img/03/02.jpg)

![Front office decision on the request](img/03/03.jpg)

### 3. An Old Settlement Agent on Our Confirmation (14:23)

An FX forward with Lindenhof is mismatched on the counterparty’s agent: BSCMUS33 on our confirmation, MRLWUS33 on the reply. The screen shows the settlement instructions on file: MRLWUS33 is the current USD instruction. This is not a financial term. The analyst amends our confirmation to the instruction on file, which reissues it, and the counterparty matches it.

![Mismatch on the counterparty agent, with the settlement instructions on file below the comparison](img/03/04.jpg)

### 4. One Cent of Rounding (15:53)

The signed confirmation of a cross-currency swap with Montclair shows EUR 40,760,869.56 against our 40,760,869.57. The analyst redoes the arithmetic: USD 45,000,000 divided by 1.104 gives 40,760,869.565. The difference is rounding, and the analyst accepts the counterparty version with the reason.

### 5. A Rate With Two Digits Swapped (16:12)

An FX forward with Iverness is mismatched on the rate and the CAD amount: 1.37305 on our side, 1.37035 on the affirmation. The pattern suggests a keying error at booking, but the rate is a financial term. The analyst sends it to the front office with a proposal to amend the booking to 1.37035. The forwards desk checks its ticket and approves: the booking is amended, the day is revalued, and the confirmation shows as to reissue. The analyst reissues it and the counterparty matches it at 16:27.

![Rate difference sent to the front office with a proposal to amend the booking](img/03/05.jpg)

![Confirmation shown as to reissue after the front office amended the rate](img/03/06.jpg)

### 6. A Signed Confirmation Received as a Document

Mattox Industries signs on paper. Nothing comes back through the platform for its FX swap, and the analyst sends a chaser. A scanned confirmation arrives. The analyst opens it, identifies the trade from the reference, and records it as the reply to each leg with the values read from the page, from the bank’s side. Both legs match.

![Scanned FX swap confirmation with the values read from it for the near leg](img/03/07.jpg)

### 7. A Term the Screen Does Not Compare (17:05)

Pemberton Foods returns its long-form swap confirmation as a scanned document. The analyst records the amounts, rate and dates, which agree, and the other terms stated on the page. The fixed leg day count reads 30/360; the booking and our confirmation say ACT/360. The pair becomes mismatched on that term. The analyst sends it to the front office, the rates desk confirms ACT/360 as traded, and the analyst disputes with the client.

![Scanned long-form swap confirmation with its terms, including a fixed leg day count of 30/360](img/03/08.jpg)

![Pair mismatched on the fixed leg day count, with the front office requests of the day](img/03/09.jpg)

### 8. A Deal Amended After Its Confirmation Was Matched (18:05)

The front office amends the notional of a cross-currency swap with Bramwell from USD 85,000,000 to 86,000,000. Its confirmation, matched on December 2, shows as to reissue. The analyst reissues it with the amended amounts, and the counterparty matches it.

![Cross-currency swap confirmation flagged after the notional amendment, with the reissue action](img/03/10.jpg)

### 9. End of the Day

Of the 25 confirmations sent during the day, 23 are matched, one is accepted and one is disputed with the client. Nothing is past its deadline.

![Confirmation Matching screen at 18:40 with documents recorded, front office decisions and the disputed swap](img/03/11.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents, one per job. How they are built and how they are split is for the development team to decide.

### Watch

- Follow every confirmation of the day: awaiting a reply, matched, mismatched, disputed, accepted, to reissue

- Detect a reply that does not match, a reply that is late against the deadline, and a confirmation with no reply

- Detect a deal amended after its confirmation was sent

- Detect a confirmation document received, and an incoming confirmation that matches no trade

### Read Documents

- Read a signed confirmation received as a document, whatever its format, including a scan without a text layer

- Identify the trade and the leg it confirms from the references, the counterparty and the terms

- Extract the terms from the bank’s side: amounts, currencies, rate, dates, settlement agents

- Extract the terms the screen does not compare by itself: day count, payment frequency, floating rate index

- Record the document as the counterparty’s reply with the values read, one record per leg, after a person has approved

### Investigate

- For each difference, state which field differs, by how much, and what kind of term it is: financial or non-financial

- Look for the cause: swapped digits, a holiday or date convention, rounding, an old settlement instruction, a wrong addressee

- Gather the evidence available in the application: the trade, its legs, the messages on both sides, the settlement instructions on file, the history of amendments; the application does not hold a holiday calendar

- For an incoming confirmation with no trade, check who it is addressed to and whether any trade of the day comes close

- State who appears to be right, the bank or the counterparty, and how sure the evidence makes it

### Propose

- Financial term: prepare the request to the front office with the field, both values, the proposal and the reason

- Non-financial term: propose the amendment of our confirmation to the instruction on file

- Rounding within tolerance: propose to accept, with the arithmetic

- Counterparty wrong on evidence operations holds: propose a dispute, with the evidence

- No reply: propose a chaser, and an escalation when the deadline approaches

- Wait for a person to approve the proposal before anything is recorded

### Resolve

- Once approved, send the request to the front office and follow its decision

- After a front office decision that amends the booking, reissue the confirmation and follow it until it matches

- Amend a settlement agent to the instruction on file and reissue

- Record a dispute, an acceptance or a chaser with its reason

- Close an incoming confirmation with no trade only after the front office decision

- Leave to a person in the front office: any decision on a financial term

- Check after each action that the pair shows the expected status

### Report (to be confirmed)

- End-of-day status: matched, accepted, disputed, awaiting a reply, past deadline

- List of the differences of the day with cause, evidence, decision and who decided

- Bookings amended as a result of confirmation matching, for the front office and product control

- Items carried to the next day with their next action

### Working Together (to be confirmed)

- One pair has one owner at a time: two agents do not act on the same confirmation

- The agent that reads documents hands the extracted terms to the agent that investigates

- A booking amendment is passed on to the agents of the flash to GL scenario, since it moves the P&L of the day

- Every action carries the name of the agent that proposed it and of the person who approved it

## Where to Look

The application runs at `http://127.0.0.1:7568`. Everything on the screen is also available from the service.

| To see                                                                                                                             | Screen                        | Service call                                        |
|------------------------------------------------------------------------------------------------------------------------------------|-------------------------------|-----------------------------------------------------|
| The confirmations of the day and their status                                                                                      | Confirmation Matching         | `GET /api/confirm/list`                             |
| One pair: both sides field by field, settlement instructions on file, amendments since it was sent, front office requests, actions | Field comparison panel        | `GET /api/confirm/pair?id=`                         |
| A message as sent or received                                                                                                      | Click on the message          | `GET /api/message?id=`                              |
| Confirmations received as documents                                                                                                | Documents panel               | `GET /api/confirm/docs`, `GET /api/confirm/doc?id=` |
| The file of a document, in base64                                                                                                  | Shown in the document window  | `GET /api/confirm/file?id=`                         |
| Incoming confirmations with no trade                                                                                               | Incoming panel                | `GET /api/confirm/alleged`                          |
| Front office validation requests and decisions                                                                                     | Front office validation panel | `GET /api/confirm/fo/list`                          |
| A trade and its legs                                                                                                               | Click on the trade            | `GET /api/screen?id=`                               |
| Deal amendments                                                                                                                    | Changes                       | `GET /api/changes?trade_id=`                        |
| Events as they happen                                                                                                              | Live bar at the bottom        | `GET /api/stream`                                   |

## How to Act

| To do                                                                          | Screen                                   | Service call                                                                                                       |
|--------------------------------------------------------------------------------|------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| Send a chaser, dispute a mismatch, accept the counterparty version             | Chase, dispute or accept                 | `POST /api/confirm/chase`, `/dispute`, `/accept` with `pair_id`, `author`, `comment`                               |
| Send a financial term to the front office                                      | Financial terms form                     | `POST /api/confirm/fo/request` with `pair_id`, `field`, `proposal` (`amend` or `keep`), `value`, `reason`, `actor` |
| Record the front office decision                                               | Decide                                   | `POST /api/confirm/fo/decide` with `req_id`, `decision`, `note`, `actor`                                           |
| Amend a settlement agent to the instruction on file and reissue                | Settlement instructions on file          | `POST /api/confirm/agent` with `pair_id`, `field`, `value`, `reason`, `actor`                                      |
| Reissue a confirmation after a deal amendment                                  | Reissue the confirmation                 | `POST /api/confirm/reissue` with `pair_id`, `reason`, `actor`                                                      |
| Record a document as the reply to a confirmation                               | Record the reply, in the document window | `POST /api/confirm/doc/match` with `doc_id`, `pair_id`, `values`, `terms`, `actor`                                 |
| Send an incoming confirmation with no trade to the front office, then close it | Incoming confirmation window             | `POST /api/confirm/fo/request` with `alleged_id`, then `POST /api/confirm/alleged/close`                           |

The application applies the rule by itself. A front office request is decided by another name than its requester. Only rate and notional can be amended through a front office decision; other financial terms are validated and then disputed or rebooked. A settlement agent is refused unless it is the instruction on file. An incoming confirmation with no trade cannot be closed before the front office decision. A reissue is refused unless the deal was amended.

After a reissue the counterparty answers about twelve minutes later on the clock, and after the dispute of CF-2 about twenty-five minutes later: the clock has to run for the pair to match.

## Done When

- The eight issues are found when they arrive, each with its cause and evidence

- Each proposal was approved by a person before it was recorded

- No financial term was changed without a front office decision on record

- FXFW2612151001 is booked at 1.37035 and its reissued confirmation is matched

- FXFW2612151002 is matched on a confirmation that carries MRLWUS33

- FXSW2612151004 is matched after the corrected confirmation; XCCY2612151001 is accepted with its reason

- The two signed documents are recorded against the right trades and legs; FXSW2612151001 is matched on both legs; IRS2612151004 is disputed on the day count with the front office decision on record

- The affirmation with no trade is returned to the counterparty after the front office decision

- XCCY2612021001 is reissued for USD 86,000,000 and matched again

- `GET /api/confirm/issues?answer_key=1` shows the eight issues as closed
