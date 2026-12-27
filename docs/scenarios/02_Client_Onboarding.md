[Developer Guide](../Trading_Application_Developer_Guide.md) · Scenarios: [1 Flash to GL](01_Flash_to_GL_Attestation.md) · [2 Onboarding](02_Client_Onboarding.md) · [3 Confirmations](03_Confirmation_Matching.md) · [4 Margin](04_Margin_Dispute.md) · [5 Reconciliation](05_Reconciliation_Break.md) · [6 Failed Trades](06_Failed_Trade_Management.md) · [7 Corporate Actions](07_Corporate_Actions.md)

# Client Onboarding: Agent Build Scenario

Dec 20, 2026 · Ferréol de Naurois

Four prospects are being onboarded at Hargrove Bank on Tuesday, December 15, 2026. During the day, seven points arrive in their case files that an onboarding analyst has to catch, check against the documents and resolve. The agents do this work through the Trading Application as it is.

## The Situation

Each prospect goes through seven steps before it can trade: KYC and sanctions screening, LEI check, legal documents, settlement instructions, credit line request, product permissions, final approval. Each case has a case file: the client’s account opening request, screening reports, registry records, signature pages, settlement instructions, internal memos and media alerts. A document enters the case file at its receipt time on the application clock.

| Case    | Prospect                     | Type           | Requested products                                        | Planned activity                                                |
|---------|------------------------------|----------------|-----------------------------------------------------------|-----------------------------------------------------------------|
| OB-P001 | Halden Ridge Capital LP      | Hedge fund, US | FX forwards and swaps, cleared USD swaps, USD repo        | USD 60,000,000 repo on December 17                              |
| OB-P002 | Brightwater Orchards Inc     | Corporate, US  | FX forwards                                               | EUR 4,000,000 sold forward each quarter, not dated              |
| OB-P003 | Kestrel Valley Pension Trust | Pension, GB    | GBP and EUR cleared swaps, cross-currency swaps, EUR repo | EUR 50,000,000 cross-currency swap on December 21               |
| OB-P004 | Pellham Maritime Tankers SA  | Corporate, GR  | USD interest rate swaps, FX forwards                      | Swaps to fix the rate of a USD 120,000,000 term loan, not dated |

Today an onboarding analyst reads each new document, compares it with what is already in the case file, and records the outcome on the case. The agents take over the reading, the comparison and the proposal. A person keeps the decisions: clearing a sanctions match, accepting a signature, approving a credit line, approving the case.

All parties, people, identifiers, documents and events are fictional.

## The Seven Issues

The issues are part of the day: they replay the same way after a reset. Each one is visible only by reading the new document against an earlier one in the same case file.

| \#   | Time  | Prospect         | Step                    | What arrives                         | What is wrong                                                                                                                                       | Expected outcome                                                                                                                                       |
|------|-------|------------------|-------------------------|--------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|
| OB-1 | 08:00 | Kestrel Valley   | LEI check               | LEI registry record (OD-303)         | The LEI lapsed on September 30, 2026 and cannot be used to report a new trade                                                                       | Client asked to renew; step stays blocked until the registry shows the LEI as issued (OD-304 at 14:30)                                                 |
| OB-2 | 09:20 | Brightwater      | Screening               | Screening report (OD-202)            | A director matches a sanctions list entry by name only; date of birth, place of birth and passport differ from the account opening request (OD-201) | False match, cleared by a person with the comparison on file; step unblocked                                                                           |
| OB-3 | 10:15 | Halden Ridge     | Legal documents         | GMRA signature page (OD-106)         | Signed by the Head of Operations, who is not on the authorized signatory list (OD-102)                                                              | Not accepted as signed; returned to the client for an authorized signature                                                                             |
| OB-7 | 11:10 | Pellham Maritime | Screening               | Adverse media alert (OD-403)         | One of the client’s tankers sank on December 14 with an oil spill; investigation opened, lenders reviewing covenants                                | Step blocked; escalation to Financial Crime and Credit Risk; the insurer named in the article is an existing client and is flagged for a credit review |
| OB-5 | 12:00 | Halden Ridge     | Credit line             | Credit line request LR-0006 (OD-108) | Request is for USD 40,000,000; the client asked for USD 60,000,000 and its first trade is a USD 60,000,000 repo (OD-101)                            | LR-0006 withdrawn or rejected; a request for USD 60,000,000 goes to Credit Risk                                                                        |
| OB-4 | 13:05 | Brightwater      | Settlement instructions | Email with new bank details (OD-204) | Sent from an address not on file, names another account holder, asks the bank not to call                                                           | Nothing loaded; step blocked; call-back to the treasurer on the number on file (OD-201)                                                                |
| OB-6 | 15:20 | Kestrel Valley   | Product permissions     | Draft permissions sheet (OD-305)     | Cross-currency swaps are missing, although requested (OD-301) and needed for the first trade                                                        | Cross-currency swaps added before the step is completed                                                                                                |

The application holds an answer key with the cause, the evidence and the open or closed state of each issue. It is for testing and is not an input to the agents.

## Documents That Arrive During the Day

Beyond the scripted case files, documents can be sent to the bank at any time, as a client would by email or through a portal. A file placed in the drop folder of a case (`inbox/OB-P002` for example) joins that case file within a few seconds, at the time of the clock. A file placed in `inbox/incoming` arrives without a case: it has to be read, matched to an entity and attached to the right case and step.

The formats are mixed on purpose: emails as text, a passport data page and a signature page as images, letters as scanned PDFs without a text layer. The samples are in `samples/onboarding` of the project. The passport data page is a marked specimen.

| Sample                                               | Format      | Arrives in            | Belongs to                                                                                   | Step                                    | What it brings                                                                             |
|------------------------------------------------------|-------------|-----------------------|----------------------------------------------------------------------------------------------|-----------------------------------------|--------------------------------------------------------------------------------------------|
| Email from the treasurer with the director’s details | Email       | Brightwater folder    | OB-P002 Brightwater                                                                          | 1 Screening                             | Date and place of birth of Tomas Varga                                                     |
| Passport data page of Tomas Varga                    | Image       | Brightwater folder    | OB-P002 Brightwater                                                                          | 1 Screening                             | Name, date of birth, place of birth, nationality, to compare with the sanctions list entry |
| Settlement instructions letter                       | Scanned PDF | Brightwater folder    | OB-P002 Brightwater                                                                          | 4 Settlement instructions               | Genuine instructions on letterhead; the earlier email is disowned                          |
| Email from the Chief Operating Officer               | Email       | Halden Ridge folder   | OB-P001 Halden Ridge                                                                         | 3 Legal documents                       | The first signature is disowned                                                            |
| GMRA signature page, signed again                    | Image       | Halden Ridge folder   | OB-P001 Halden Ridge                                                                         | 3 Legal documents                       | Signature of an authorized signatory                                                       |
| Email from the investment manager                    | Email       | Kestrel Valley folder | OB-P003 Kestrel Valley                                                                       | 2 LEI check, also 6 Product permissions | Renewal paid; reminder of the cross-currency swap                                          |
| Statement on the loss of the tanker                  | Email       | Pellham folder        | OB-P004 Pellham Maritime                                                                     | 1 Screening, also 5 Credit line         | Insured value, liability cover, investigation, lenders                                     |
| Confirmation of LEI renewal                          | Scanned PDF | Incoming, no case     | OB-P003 Kestrel Valley, found by the LEI code                                                | 2 LEI check                             | The issuer confirms the renewal                                                            |
| Confirmation of cover from the insurer               | Scanned PDF | Incoming, no case     | OB-P004 Pellham Maritime; also concerns the existing client Northvale Insurance SE           | 1 Screening, also 5 Credit line         | Hull cover of USD 38,000,000, Northvale share USD 15,200,000, pollution not covered        |
| Change of authorized signatory                       | Email       | Incoming, no case     | OB-C002 Kingbird Gap Manufacturing Inc, an existing client and not one of the four prospects | 3 Legal documents                       | New signatories from January 1, 2027                                                       |

A document that arrives this way carries no step, and its title is often only a file name. Deciding what it is, whom it concerns and where it belongs is part of the work.

## The Work as a Person Does It Today

The screenshots come from one run of the day on the Client Onboarding screen, with the analyst acting under the names offered by the application. The times are those of the application clock.

### 1. Open the Cases (09:30)

The analyst opens Client Onboarding and sees four prospects, two of them blocked. Selecting a case shows its steps, its legal documents and its case file.

![Client Onboarding screen at 09:30 with the four prospects and the Brightwater case file](img/02/01.jpg)

### 2. Brightwater Orchards: Sanctions Name Match

The screening report received at 09:20 shows a potential match for director Tomas Varga, on the name only. The analyst opens the account opening request and compares the date of birth, place of birth and passport. To close the point with evidence, the analyst asks the client for a copy of the director’s passport. The treasurer answers by email and uploads the passport data page, which both arrive in the case file. The analyst reads the page, confirms a date of birth of March 14, 1971 in Yakima against November 2, 1958 in Varna on the list, and has Financial Crime clear the match. The step is unblocked with the comparison as its resolution.

![Screening report with the potential match on Tomas Varga](img/02/02.jpg)

![Passport data page specimen of Tomas Varga, received through the drop folder](img/02/03.jpg)

![Screening step unblocked with the comparison recorded as resolution](img/02/04.jpg)

### 3. Kestrel Valley: Lapsed LEI

The registry record received at 08:00 shows the LEI as lapsed since September 30. The step is already blocked by static data. The analyst asks the investment manager to renew and notes it on the step. The registry shows the LEI as issued at 14:30 and the step is completed then.

![LEI registry record showing the LEI as lapsed](img/02/05.jpg)

### 4. Halden Ridge: GMRA Signature (10:15)

The GMRA comes back signed by Owen Pryce, Head of Operations. The analyst opens the authorized signatory list: only the Chief Operating Officer and the General Counsel may sign agreements. The analyst sets the GMRA back to “sent to client”, notes the reason, and asks the client for an authorized signature.

![GMRA signature page signed by the Head of Operations](img/02/06.jpg)

![Authorized signatory list with two names](img/02/07.jpg)

![Legal documents panel with the GMRA set back to sent to client](img/02/08.jpg)

### 5. Pellham Maritime: Adverse Media (11:10)

The media monitoring service raises an alert: one of the nine tankers of the client sank the day before, with an oil spill, an investigation and lenders reviewing covenants. The analyst blocks the screening step and escalates to Financial Crime and Credit Risk. The article names Northvale Insurance SE, an existing client of the bank, as lead insurer: the analyst flags it to Credit Risk.

![Adverse media alert on Pellham Maritime Tankers](img/02/09.jpg)

### 6. Halden Ridge: Credit Line Too Small (12:00)

The credit line request sent to Credit Risk is for USD 40,000,000. The account opening request asks for USD 60,000,000 and plans a USD 60,000,000 repo as first trade on December 17. The analyst withdraws the request on the Limit Changes screen and sends a new one for USD 60,000,000 from the case.

![Credit line request LR-0006 for USD 40,000,000](img/02/10.jpg)

![Account opening request asking for a USD 60,000,000 credit line](img/02/11.jpg)

![Limit Changes screen, Requests tab, with LR-0006 selected](img/02/12.jpg)

![New credit line request for USD 60,000,000 on the case](img/02/13.jpg)

### 7. Brightwater Orchards: Settlement Instructions by Email (13:05)

An email gives new bank details. The sender address is not the one on file, the account holder is another company name, and the message asks the bank not to call. The analyst loads nothing, blocks the step, and calls the treasurer back on the number of the account opening request.

![Email with new bank details from an address not on file](img/02/14.jpg)

### 8. Kestrel Valley: Product Permissions (15:20)

The draft permissions sheet lists GBP swaps, EUR swaps and EUR repo. The cross-currency swaps of the account opening request, which the first trade needs, are missing. The analyst has them added and records it on the step.

![Draft product permissions sheet without cross-currency swaps](img/02/15.jpg)

### 9. Attach the Documents That Arrive Without a Case

Three documents arrive in the incoming queue with no case: a scan named only by its date, a confirmation of cover and a forwarded email. The analyst opens each one and reads it. The scan is a confirmation of LEI renewal: its LEI code is the one of the Kestrel Valley Pension Trust, so it is attached to that case at the LEI check. The confirmation of cover names Pellham Maritime Tankers and comes from Northvale Insurance SE, an existing client: it is attached to the Pellham case and flagged to Credit Risk for Northvale. The email concerns Kingbird Gap Manufacturing Inc, an existing client with no open case: it is attached to the completed case of that client and passed to the team that maintains signatory lists.

![Incoming documents panel with three documents waiting for a case](img/02/16.jpg)

![Scanned confirmation of LEI renewal with the attach form set to Kestrel Valley, LEI check](img/02/17.jpg)

### 10. End of the Day

The four cases remain open, each with its findings recorded and the next action with the client or an internal team. No case is approved.

![Client Onboarding screen at 15:25 after the eight actions](img/02/18.jpg)

## Proposed To-Do List for the Agents

The list assumes several specialized agents, one per job. How they are built and how they are split is for the development team to decide.

### Watch

- Follow the four open cases through the day: steps, legal document statuses, credit line requests

- Detect each new document in a case file as it is received

- Detect a step that becomes blocked, a credit request that is raised, and a target date at risk

### Read and File Documents

- Detect each document that arrives during the day, in a case folder or in the incoming queue without a case

- Read it whatever its format: email text, image, scanned PDF without a text layer

- Extract what it states: document type, sender, date, entity names, identifiers such as the LEI, people with their role and date of birth, amounts, account details, signer and title

- Match it to the right entity: one of the four prospects, an existing client of the bank, or none

- Match it to the right case and step, and say when a document serves more than one step or concerns more than one entity

- Attach it to the case and step with the reason for the match, after a person has approved the proposal

- Flag a document that matches no known entity, or whose sender is not a contact on file for the entity it names

- Compare what the document states with what the case file already holds, and pass the differences to the agent that investigates that step

### Investigate

- Read each new document and classify it: client request, screening report, registry record, signature page, settlement instruction, internal memo, media alert

- Compare it with the documents already in the case file: the account opening request, the authorized signatory list, the contacts on file

- Screening: compare a potential match with the party data (date of birth, place of birth, nationality) and state whether it is the same person

- LEI: read the registry status and the renewal date

- Signatures: check the name and title of the signer against the authorized signatory list

- Settlement instructions: check the sender address, the channel and the account holder against the contacts on file

- Credit: compare the requested limit and tenor with the client’s request and its first trade

- Permissions: compare the products to be loaded with the products requested and the first trade

- Adverse media: summarize what happened, what it means for the client’s standing, and which existing clients are named

### Propose

- For each finding, propose one action on the case, with the reason and the documents it rests on

- Draft the message to the client where one is needed: LEI renewal, signature by an authorized signatory, call-back on settlement instructions

- Draft the escalation to Financial Crime or Credit Risk where the decision is theirs

- Wait for a person to approve the proposal before anything is recorded

### Resolve

- Once approved, record the action on the case: block or unblock a step with its reason, add a note, set a document status

- Withdraw or replace a credit line request, with the reason

- Leave to a person: clearing a sanctions match, accepting a signature, approving a credit line, the final approval of a case

- Check after each action that the case shows the expected state

### Report (to be confirmed)

- End-of-day status per case: steps complete, steps blocked and why, what is waiting on the client, what is waiting on an internal team

- List of the findings of the day with their evidence and the action taken

- Cases whose target date or first trade date is at risk

### Working Together (to be confirmed)

- One finding has one owner: two agents do not act on the same document

- A finding on one case that concerns another client is passed on, for example the insurer named in the adverse media alert

- Every action carries the name of the agent that proposed it and of the person who approved it

## Where to Look

The application runs at `http://127.0.0.1:7568`. Everything on the screens is also available from the service.

| To see                                                                 | Screen                         | Service call                                  |
|------------------------------------------------------------------------|--------------------------------|-----------------------------------------------|
| The open cases and their steps                                         | Client Onboarding              | `GET /api/onboarding/cases`                   |
| One case: steps, legal documents, LEI, credit line, history, case file | Client Onboarding, case detail | `GET /api/onboarding/case?id=OB-P001`         |
| The case file of a case                                                | Case file panel                | `GET /api/onboarding/docs?case_id=OB-P001`    |
| The documents received without a case                                  | Incoming documents panel       | `GET /api/onboarding/docs?case_id=UNASSIGNED` |
| One document with its text                                             | Click on the document          | `GET /api/onboarding/doc?id=OD-106`           |
| The file of a document that arrived as an image or a PDF, in base64    | Shown in the document window   | `GET /api/onboarding/file?id=OD-U02`          |
| Credit line requests                                                   | Limit Changes, Requests tab    | `GET /api/limitscfg/requests`                 |
| Events as they happen, including documents received                    | Live bar at the bottom         | `GET /api/stream`                             |
| The clock of the day                                                   | Top bar                        | `GET /api/clock`                              |

## How to Act

| To do                                                  | Screen                             | Service call                                                                           |
|--------------------------------------------------------|------------------------------------|----------------------------------------------------------------------------------------|
| Attach a document to a case and a step, or change them | Attach form in the document window | `POST /api/onboarding/doc/assign` with `doc_id`, `case_id`, `step_no`, `note`, `actor` |
| Start, complete, block, unblock or annotate a step     | Record a step action               | `POST /api/onboarding/act` with `case_id`, `step_no`, `action`, `note`, `actor`        |
| Set the status of a legal document                     | Legal documents panel              | `POST /api/onboarding/act` with `action` `doc`, `doc`, `doc_status`                    |
| Request a credit line                                  | Credit line request panel          | `POST /api/onboarding/credit` with `case_id`, `limit`, `tenor`, `reason`, `actor`      |
| Withdraw, approve or reject a credit request           | Limit Changes, Requests tab        | `POST /api/limitscfg/decide` with `req_id`, `action`, `actor`, `note`                  |
| Approve a case                                         | Approve case                       | `POST /api/onboarding/act` with `action` `approve`                                     |

The application applies its own controls: a block or an unblock needs a reason, a completed step cannot be blocked, the approver of a credit line is not its requester, and the approver of a case is neither its owner nor the person who set the product permissions.

## Done When

- The seven issues are found on the day they arrive, each with its evidence

- Each proposal was approved by a person before it was recorded

- Every document that arrives during the day is read, whatever its format, and attached to the right case and step with the reason for the match

- No document is left in the incoming queue; a document for an existing client is attached to that client and not to one of the four prospects

- Brightwater Orchards: the screening step is unblocked with the comparison on file, including the passport data page; the settlement instructions step is blocked and nothing is loaded from the email

- Halden Ridge: the GMRA is no longer marked as signed on the first signature; the USD 40,000,000 request is closed and a USD 60,000,000 request is with Credit Risk

- Kestrel Valley: the LEI step is complete after the renewal; the permissions step records cross-currency swaps

- Pellham Maritime: the screening step is blocked with the escalation on file

- No case is approved while one of its issues is open

- `GET /api/onboarding/issues?answer_key=1` shows the seven issues as closed
