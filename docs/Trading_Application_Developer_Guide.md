[Documentation](README.md) · Scenarios: [1 Flash to GL](scenarios/01_Flash_to_GL_Attestation.md) · [2 Onboarding](scenarios/02_Client_Onboarding.md) · [3 Confirmations](scenarios/03_Confirmation_Matching.md) · [4 Margin](scenarios/04_Margin_Dispute.md) · [5 Reconciliation](scenarios/05_Reconciliation_Break.md) · [6 Failed Trades](scenarios/06_Failed_Trade_Management.md) · [7 Corporate Actions](scenarios/07_Corporate_Actions.md)

# Trading Application: Developer Guide

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. The folders and files these pages mention are there.

Dec 20, 2026 · Ferréol de Naurois

This guide is for developers who build against the Trading Application. It explains how the application is organized, what each screen shows and lets a user do, what data is there when the day opens, what the day adds, and how the application is deployed and built.

## What the Application Is

The Trading Application is a local demo of the systems of a bank’s capital markets business, from the front office to finance. It runs on one machine as a small service with a browser interface. The bank is fictional: Hargrove Bank, N.A., with branches in London, Frankfurt and Toronto.

The application replays one business day, Tuesday, December 15, 2026, on a simulated clock from 07:00 to 19:00. The portfolio, the market data, the messages and the accounting of the previous days are already there. During the day, trades are booked, messages arrive, queues fill and controls raise breaks, the same way after every reset.

Its purpose is to give external agents a realistic place to work. Everything a person can see or do on a screen is also available through a JSON service, so an agent can read the same data and take the same actions.

| It is                                                                     | It is not                                                                           |
|---------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| A consistent set of trades, valuations, cash, messages and ledger entries | A vendor system or a copy of one                                                    |
| A day that replays the same way, with scripted issues and an answer key   | Connected to any market, network or real counterparty                               |
| A working copy that can be amended, with every change logged              | A source of market data: all parties, identifiers, prices and figures are fictional |

The trade screens and the structure of the trades come from the Financial Markets Atlas (atlas.naurois.net).

## How It Is Organized

The home page lists the five sections and their screens. A badge on a tile counts the items that need attention on that screen at the current time of the clock.

![Home page with the five sections and their screens](img/guide/01.jpg)

| Section               | What it covers                                                                    | Screens |
|-----------------------|-----------------------------------------------------------------------------------|---------|
| Front Office and Risk | Booking, execution and the risk of the portfolio                                  | 7       |
| Middle Office         | Controls on trades after booking, and events on trades                            | 7       |
| Operations            | Confirmation, payment, reconciliation, clearing, custody, collateral, client mail | 7       |
| P&L and Finance       | P&L control, cash, FX sweep and the general ledger                                | 4       |
| Reference Data        | Parties, instruments and the change workflows on static data                      | 7       |

### What Every Page Has

The top bar and the bottom strip are the same on every page.

![Menu open on the Trade Blotter, with the top bar and the live strip](img/guide/02.jpg)

| Element    | Where    | Use                                                                                                                                                     |
|------------|----------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| Menu       | Top left | All screens by section, with the same badges as the home page                                                                                           |
| Clock      | Top bar  | Date and time of the simulated day; play or pause; speed from 1 to 900 simulated seconds per second; the 07:00 button goes back to the start of the day |
| Reports    | Top bar  | Daily outputs: GL, reconciliations, P&L, risk, margin, market data                                                                                      |
| Messages   | Top bar  | Every message sent or received, searchable                                                                                                              |
| Changes    | Top bar  | Amendments made to the working copy, and the form to amend a deal                                                                                       |
| Reset      | Top bar  | Reloads the initial set and goes back to 07:00                                                                                                          |
| Live strip | Bottom   | The latest event of the day, with a link to the trade or item                                                                                           |

### How a Screen Is Laid Out

Most screens follow one pattern: filters at the top, a row of counters, a list, and a detail panel on the right that opens when a row is selected. The actions of a screen are forms and buttons in the detail panel. A trade identifier opens the trade screen; a message name opens the message.

Where an action needs a person’s name, the screen has an “Acting as” field. Many actions need two different people: one who asks and one who approves. The service enforces this, on the screen and for an agent alike.

### Addresses

The application runs at `http://127.0.0.1:7568`. A screen has a direct address, `#s=` followed by its identifier, for example `http://127.0.0.1:7568/#s=nostro`. The identifiers are given with each screen below.

## Front Office and Risk

Seven screens: the portfolio, the path of an order to a booked trade, and the risk and cash position that result. The screenshots in this guide were taken at 14:00 on the clock.

### Trade Blotter (`blotter`)

Every trade visible at the time of the clock, valued at a chosen close, with mark-to-market and P&L of the day and the month. Tabs by product family, filters by book, counterparty, currency and status, grouping on up to three levels with subtotals. A click on a trade opens its trade screen.

- Actions: none on the list; a deal is amended from the trade screen or the Changes window

- Service: `GET /api/blotter`, `GET /api/meta`

![Trade Blotter](img/guide/03.jpg)

### Pre-Trade Checks (`pretrade`)

Each order with the checks run before it could trade (six lights per order) and the outcome: passed, passed with override, or blocked. A second view lists the restricted names.

- Actions: override a failed check, reject an order, record the post-trade review of an override

- Service: `GET /api/pretrade/list`, `/order`, `/restricted`; `POST /api/pretrade/override`, `/reject`, `/review`

![Pre-Trade Checks](img/guide/04.jpg)

### Orders and Execution (`execution`)

Orders and requests for quote by channel and venue, with the quotes received, the executed price, the slippage against the reference and the time from execution to booking.

- Actions: record an explanation on an order

- Service: `GET /api/execution/list`, `/order`; `POST /api/execution/explain`

![Orders and Execution](img/guide/05.jpg)

### Positions (`positions`)

The trades netted into positions by book, product or instrument: quantity, price, market value, DV01, mark-to-market and P&L of the day. Selecting a position lists the trades that make it.

- Actions: none

- Service: `GET /api/positions/list`, `/detail`

![Positions](img/guide/06.jpg)

### Liquidity (`liquidity`)

The cash ladder by currency: opening balance, net flows and cumulative position by time bucket, against a minimum buffer (illustrative amounts). Below it, the payments of the day against each currency’s cut-off.

- Actions: none

- Service: `GET /api/liquidity/ladder`, `/cell`

![Liquidity](img/guide/07.jpg)

### Risk Matrix (`riskmx`)

DV01 by book and tenor with usage against the desk limit, FX exposure by book and currency, and a stress grid of rate and FX shocks.

- Actions: recompute the stress grid

- Service: `GET /api/riskmx/heat`, `/detail`, `/fx`, `/stress`

![Risk Matrix](img/guide/08.jpg)

### Market Data and Curves (`mktdata`)

The close data used for valuation: zero curves by currency, FX spot and forward points, fixings, bond prices and yields, futures and repo rates. Read only. Values under an override request are flagged.

- Actions: none; an override is requested on the Market Data Overrides screen

- Service: `GET /api/mktdata/view`, `/dates`

![Market Data and Curves](img/guide/09.jpg)

## Middle Office

Seven screens: the controls applied to a trade once it is booked, the queue where every break of the bank lands, and the events that change trades during their life.

### Trade Validation (`validation`)

Each trade booked on the live day enters a queue when it becomes visible, with the result of its checks and the time it took to validate.

- Actions: approve a trade, reject it, return it to the front office

- Service: `GET /api/validation/list`, `/trade`; `POST /api/validation/approve`, `/reject`, `/return`

![Trade Validation](img/guide/10.jpg)

### Limits (`limits`)

Two views: market risk (DV01 by book against the limit, with the move since 07:00) and credit exposure by counterparty against the credit line. Read only: a limit is changed on the Limit Changes screen.

- Actions: none

- Service: `GET /api/limits/market`, `/credit`, `/detail`

![Limits](img/guide/11.jpg)

### Regulatory Reporting (`regrep`)

Each reportable trade with its regime (CFTC Part 45, UK EMIR, UK MiFIR, FINRA TRACE), the submission and the acknowledgement messages, the deadline, and a field check of the report against the trade.

- Actions: none

- Service: `GET /api/regrep/reports`, `/report`

![Regulatory Reporting](img/guide/12.jpg)

### Exceptions Queue (`exceptions`)

Every open break raised by any screen of the application, in one queue: source, severity, team, owner, time first seen, service-level deadline and amount at stake. This is the best single place to see what needs attention.

- Actions: update an item (owner, status)

- Service: `GET /api/exceptions/queue`, `/item`, `/summary`; `POST /api/exceptions/update`

![Exceptions Queue](img/guide/13.jpg)

### Lifecycle Calendar (`calendar`)

Upcoming events of the portfolio for the coming days (rate fixings, value dates, coupons, maturities) and the rate publications of the day with the trades that need them.

- Actions: hold a fixing

- Service: `GET /api/calendar/events`, `/fixings`; `POST /api/calendar/fixing_hold`

![Lifecycle Calendar](img/guide/14.jpg)

### Trade Events (`tradeevents`)

Events on single trades: option exercises and expiries, nettings, early terminations, novations, and additional cash flows such as upfront premiums and fees.

- Actions: record a trade event, act on one (review, execute), add a cash flow to a trade

- Service: `GET /api/tradeevents/list`, `/summary`; `POST /api/tradeevents/create`, `/act`; `POST /api/flows/add`

![Trade Events](img/guide/15.jpg)

### Market Events (`mktevents`)

Events that touch several trades at once: corporate actions, credit events, benchmark and rate decisions. Each event lists the trades it affects and the estimated impact.

The Corporate Actions tab holds the corporate action cases on bonds kept in safekeeping for the bank's Treasury and three clients: the notices side by side, the validated terms, holdings by account, loans, entitlements, elections, files and proposals.

- Actions: record a market event (the application finds the affected trades), act on one; on a corporate action case, link a file, validate the terms, agree the entitlements, send a message, record an election, instruct the custodian, approve or reject a proposal

- Service: `GET /api/mktevents/list`, `/detail`, `/summary`; `POST /api/mktevents/create`, `/act`; `GET /api/ca/list`, `/case`, `/notices`, `/holdings`, `/loans`, `/files`, `/file`; `POST /api/ca/file/link`, `/propose`, `/decide`

![Market Events](img/guide/16.jpg)

## Operations

Seven screens: what happens to a trade after it is validated, until its cash and securities have moved and the accounts agree.

### Confirmation Matching (`confirmations`)

The bank’s confirmation of each trade paired with the counterparty’s reply, compared field by field. Three more panels appear when they have content: confirmations received as documents, incoming confirmations with no trade, and requests waiting for the front office.

- Actions: accept, chase or dispute a pair; send a financial difference to the front office and decide it; amend the settlement agent; reissue a confirmation; record the terms of a document; close an incoming confirmation with no trade

- Service: `GET /api/confirm/list`, `/pair`, `/fo/list`, `/alleged`, `/docs`, `/doc`; `POST /api/confirm/accept`, `/chase`, `/dispute`, `/fo/request`, `/fo/decide`, `/agent`, `/reissue`, `/doc/match`, `/alleged/close`

![Confirmation Matching](img/guide/17.jpg)

### Settlements (`settlements`)

Cash payments due by value date with their status (scheduled, released, settled, held, failed), the cut-off of each currency, and the cash ladder of the day by account.

- Actions: release a payment, hold a payment

- Service: `GET /api/settle/list`, `/item`, `/summary`; `POST /api/settle/release`, `/hold`

![Settlements](img/guide/18.jpg)

### Nostro Reconciliation (`nostro`)

Each entry of the bank statements against the cash the bank expected and against the ledger, by account and day. The statement of a day arrives at 18:30. A break carries the files received about it, its cause, the proposed resolution and the decision.

- Actions: link a file to a break, propose a resolution, approve or reject a proposal

- Service: `GET /api/nostro/list`, `/row`, `/summary`; `GET /api/recon/case`, `/files`, `/file`; `POST /api/recon/file/link`, `/propose`, `/decide`

![Nostro Reconciliation](img/guide/19.jpg)

### Clearing and Margin (`clearing`)

Trades registered at each clearing house, registrations pending, and the daily variation margin by clearing house and currency with its call, payment time and statement.

- Actions: none

- Service: `GET /api/clearing/list`, `/trade`, `/summary`

![Clearing and Margin](img/guide/20.jpg)

### Custody (`custodyrebal`)

Two views. Inventory and Rebalancing shows the securities held by depot and the transfers proposed to move them where they are needed. Securities Fails shows bond and repo deliveries by intended settlement date and those that did not settle. A delivery that fails carries a fail case: the status advice of the place of settlement, the cost per day, the allocation, holdings and delivery records, the files received, the cause and priority, and the actions with their decisions.

- Actions: instruct a proposed transfer, or all of them; on a fail case, link a file, record the cause and priority, propose an action (chase, instruct again, partial delivery, put to the front office), approve or reject it

- Service: `GET /api/custodyrebal/list`; `POST /api/custodyrebal/act`; `GET /api/fails/list`, `/item`, `/summary`; `GET /api/failcase/list`, `/case`, `/allocations`, `/holdings`, `/delivery`, `/files`, `/file`; `POST /api/failcase/file/link`, `/assess`, `/propose`, `/decide`

![Custody](img/guide/21.jpg)

### Collateral (`collateral`)

Exposure and collateral held under each collateral agreement, and the margin calls issued and received with their status. A disputed call carries the counterparty’s files, the trade by trade reconciliation, the drivers of the dispute, the referrals and the messages.

- Actions: agree or dispute a call received; link a file; record a driver; refer a driver to Operations or Risk and decide the referral; send a message to the counterparty

- Service: `GET /api/collateral/list`, `/call`, `/summary`; `POST /api/collateral/agree`, `/dispute`; `GET /api/margin/case`, `/files`, `/file`; `POST /api/margin/file/link`, `/driver`, `/refer`, `/refer/decide`, `/reply`

![Collateral](img/guide/22.jpg)

### Client Inquiries (`inquiries`)

The mailbox of emails from clients and counterparties that arrive during the day: payment status, confirmation queries, settlement instructions, statements. Each has a category, the trade it concerns and a due time.

- Actions: reply to an email, change its status; the service also returns a suggested reply

- Service: `GET /api/inquiries/list`, `/item`, `/suggest`; `POST /api/inquiries/reply`, `/status`

![Client Inquiries](img/guide/23.jpg)

## P&L and Finance

Four screens: the control of the P&L, the cash that has moved, the sweep of foreign currency back to USD, and the general ledger with the close of the day.

### P&L and Product Control (`pc`)

Three views. P&L explain breaks the flash of each book into new business, carry, rates and prices, and FX translation, and shows what the trades do not explain. Day-one P&L lists new trades whose first-day P&L needs a review. Price verification compares the prices used with an independent source.

- Actions: sign off a review

- Service: `GET /api/pc/explain`, `/explain_trades`, `/dayone`, `/ipv`; `POST /api/pc/signoff`

![P&L and Product Control](img/guide/24.jpg)

### Cash Balances Analysis (`cashbal`)

Settled cash flows by currency, book, product, trade and date range, with a drill-down to the flows behind a figure.

- Actions: none

- Service: `GET /api/cashbal/summary`, `/drill`

![Cash Balances Analysis](img/guide/25.jpg)

### Daily FX Rebalancing (`fxrebal`)

The net cash and P&L left in each foreign currency, and the sweep proposed to bring it back to USD above a threshold.

- Actions: approve or execute a proposed sweep, or all of them

- Service: `GET /api/fxrebal/list`; `POST /api/fxrebal/act`

![Daily FX Rebalancing](img/guide/26.jpg)

### GL Postings and Close (`gl`)

The journal batch of each day, the reconciliation of the trading sub-ledger to the GL by book, the comparison of the flash P&L to the GL P&L, the sign-off of each book and the close checklist. The batch of the live day arrives at 18:30; before that the day shows as awaiting batch. Two lower panels hold the adjustment journals of the day and the flash sign-off, desk adjustments and restatements. A flat list and a T-account view show the postings.

- Actions: sign off a book; post or reverse an adjustment journal; add or withdraw a desk adjustment to the flash; restate the signed flash of a book

- Service: `GET /api/gl/list`, `/book`, `/taccounts`, `/drilldown`, `/adjustments`, `/accounts`; `GET /api/flash/status`; `POST /api/gl/signoff`, `/api/gl/adjust`, `/api/gl/adjust/reverse`, `/api/flash/adjust`, `/api/flash/adjust/withdraw`, `/api/flash/restate`

![GL Postings and Close](img/guide/27.jpg)

## Reference Data

Seven screens: the directory of parties, and six workflows that change static data. Each workflow has a maker who requests and a checker who decides; the “Acting as” list at the top right sets who is acting.

### Clients and 3rd Parties (`parties`)

The directory of counterparties, dealers, clearing houses and other third parties, with the profile of each: settlement instructions, trades, exposure and relationships.

- Actions: none

- Service: `GET /api/parties/list`, `/detail`

![Clients and 3rd Parties](img/guide/28.jpg)

### Instrument Setup (`secsetup`)

Requests to set up a new bond or futures contract, with a completeness check of the static data field by field.

- Actions: open a request for a bond or a futures contract, edit its fields, approve or reject it

- Service: `GET /api/secsetup/requests`, `/request`, `/instruments`, `/meta`, `/summary`; `POST /api/secsetup/new`, `/edit`, `/decide`

![Instrument Setup](img/guide/29.jpg)

### Client Onboarding (`onboarding`)

One case per prospect, in seven steps from screening to final approval, with the case file of documents received. Documents that arrive without a case wait in a separate panel until they are attached.

- Actions: complete, block or reopen a step; send, withdraw or decide a credit line request; attach an incoming document to a case and step; approve the case

- Service: `GET /api/onboarding/cases`, `/case`, `/docs`, `/doc`, `/file`, `/summary`; `POST /api/onboarding/act`, `/credit`, `/doc/assign`

![Client Onboarding](img/guide/30.jpg)

### SI Changes (`ssichange`)

Requests from counterparties to change their settlement instructions, with the instruction on file, the one requested, the red flags found and the call-back to the counterparty.

- Actions: log a request, record the call-back, approve or reject

- Service: `GET /api/ssichange/requests`, `/request`, `/parties`, `/drift`, `/summary`; `POST /api/ssichange/new`, `/callback`, `/decide`

![SI Changes](img/guide/31.jpg)

### Limit Changes (`limitscfg`)

The credit lines by counterparty and the market limits by book, with their history and the change requests: permanent changes and temporary excesses with an expiry.

- Actions: request a change, approve or reject it

- Service: `GET /api/limitscfg/credit`, `/market`, `/requests`, `/history`, `/summary`; `POST /api/limitscfg/request`, `/decide`

![Limit Changes](img/guide/32.jpg)

### GL Mapping Changes (`glmap`)

The rules that map each product and posting type to a GL account, and the requests to change a rule, with a preview of the postings a change would move.

- Actions: propose a change, approve or reject it

- Service: `GET /api/glmap/rules`, `/requests`, `/accounts`, `/impact`, `/check`, `/summary`; `POST /api/glmap/request`, `/decide`

![GL Mapping Changes](img/guide/33.jpg)

### Market Data Overrides (`mdo`)

Requests to replace a value of the close data (a curve point, a bond price, an FX point) for valuation, with the difference to the vendor value and an expiry. When an override is approved, closed or expires, P&L, risk and the GL are recalculated.

- Actions: request an override, approve, reject or withdraw it

- Service: `GET /api/mdo/overrides`, `/override`, `/data`, `/summary`; `POST /api/mdo/request`, `/decide`

![Market Data Overrides](img/guide/34.jpg)

## Windows Shared by All Screens

Four windows open on top of any screen.

### Trade Screen

A click on a trade identifier, anywhere, opens the trade: terms, legs, valuation, events and identifiers at the top, and eight tabs below (cash flows, lifecycle, parties, settlement, risk and margin, reporting, documents, accounting). The view can be switched to the counterparty’s side. The layout is the one of the Financial Markets Atlas.

- Actions: Amend opens the form to change the deal; a cash flow can be added from the first tab

- Service: `GET /api/screen?id=&asof=` for the screen, `GET /api/tradefile?id=` for the trade file it is drawn from

![Trade screen of an interest rate swap](img/guide/35.jpg)

### Message

A click on a message name opens the message as sent or received (Swift MT, FpML, ISO 20022, FIX, or a document), a second tab with each field explained, and the related messages of the same flow.

- Service: `GET /api/message?id=`, `GET /api/messages` with filters

![Payment message in ISO 20022](img/guide/36.jpg)

### Reports

The daily outputs by date: GL journal batch, sub-ledger to GL reconciliation, P&L flash, P&L attribution, P&L to GL, trial balance, GL balances, clearing house margin statements, market data snapshot, risk reports. Each opens as a table with a CSV version.

- Service: `GET /api/reports`, `GET /api/report?id=`

![Reports of the day](img/guide/37.jpg)

### Changes

The list of every amendment made to the working copy (when, by whom, in which system, old and new value, reason), and the form to amend a deal. A change of rate or notional revalues the day.

- Actions: amend a deal, change or revert an amendment

- Service: `GET /api/changes`, `POST /api/amend`, `POST /api/recalc/run`

![Changes window with the form to amend a deal](img/guide/38.jpg)

## The Initial Set

The initial set is what the application holds at 07:00 after a reset. It is built once by the generator and stored as 38 Parquet files. It never changes while the application runs.

### The Bank

| Item                    | Count    | Detail                                                                                                      |
|-------------------------|----------|-------------------------------------------------------------------------------------------------------------|
| Entities                | 4        | New York (head office), London, Frankfurt and Toronto branches                                              |
| Books                   | 14       | FX (4), government bonds (2), rates (5 including cross-currency), repo (2), treasury funding (1)            |
| Counterparties          | 35       | Funds, hedge funds, asset managers, pensions, insurers, corporates, dealers; 24 with a collateral agreement |
| Cash accounts           | 4        | USD, EUR, GBP, CAD                                                                                          |
| Settlement instructions | 144      | By party and currency                                                                                       |
| Securities and futures  | 10 and 8 | Government and corporate bonds; rate and bond futures                                                       |

### The Portfolio

100 trades, dated from December 31, 2025 to the morning of December 15, 2026 (4 trades are booked between 06:10 and 06:19, before the day opens). The failed trade management scenario adds 5 trades of December 4 to December 11 to the working copy when the service starts: 4 bonds and 1 repo whose deliveries are failing, with messages and no valuation, cash flow or ledger posting.

| Family  | Products                                         | Trades |
|---------|--------------------------------------------------|--------|
| FX      | Spot (9), forward (12), swap (16)                | 37     |
| Rates   | Interest rate swap (23), cross-currency swap (5) | 28     |
| Bonds   | Bond                                             | 18     |
| Futures | Future                                           | 11     |
| Repo    | Repo                                             | 6      |

22 trades are cleared (CME Clearing 7, Eurex Clearing 9, LCH SwapClear 6). 31 trades were written by hand as reference cases and 69 were generated.

### What Comes With the Trades

Each trade carries what the systems of a bank would hold about it, for every business day from December 1 to December 15 (11 closes) plus the year-end, quarter-end and month-end bases.

| Data                            | Rows          | Content                                                                                                 |
|---------------------------------|---------------|---------------------------------------------------------------------------------------------------------|
| Legs and cash flows             | 121 and 1,049 | Terms of each leg; every cash flow, known or projected                                                  |
| Valuations and P&L              | 1,002 and 916 | Mark-to-market by close; P&L of the day and of the period                                               |
| Risk                            | 852           | DV01 by trade, currency and tenor bucket                                                                |
| Messages                        | 933           | 30 types: confirmations, affirmations, payments, statements, clearing, regulatory reports, margin calls |
| Confirmations and trade reports | 89 and 56     | Status of each confirmation and regulatory report                                                       |
| Payments and statement entries  | 123 and 79    | Cash due by value date; entries of the bank statements                                                  |
| Ledger postings                 | 4,636         | The trading sub-ledger, line by line                                                                    |
| GL journal and opening balances | 871 and 77    | One batch per day; balances at the month-end base                                                       |
| Margin                          | 77            | Clearing house margin by day                                                                            |
| Reports                         | 123           | The daily outputs of each close                                                                         |
| Market data                     | 3,500         | Curves, par swap rates, FX, fixings, bond prices, futures and repo rates by close                       |

The figures are consistent with each other: the cash flows produce the payments, the payments appear on the statements, the valuations produce the P&L, and the ledger postings add up to the GL. A break exists only where one was planted.

### What the Service Adds at Start

Some data is not in the Parquet files. The modules of the service create it when the working copy is built: the four onboarding prospects and their case files, the limits, the GL mapping rules, the pending requests of the reference data workflows, the emails, and the scripted issues described in the next section.

## What the Day Adds

The clock starts paused at 07:00. Everything stamped later on December 15 exists but is hidden until the clock passes its time. As the clock runs, or jumps forward, items appear in time order, the live strip announces them and the screens refresh. The day replays identically after each reset.

### Timeline of the Live Day

| Time            | What happens                                                                                                                                                 | Where it shows                                     |
|-----------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------|
| 07:00           | The day opens with the initial set; two nostro breaks from the December 14 statement are already open                                                        | Nostro Reconciliation, Exceptions Queue            |
| 07:00 to 17:30  | 13 emails arrive from clients and counterparties                                                                                                             | Client Inquiries                                   |
| 07:30 to 14:10  | Requests arrive in the reference data workflows: limit changes, market data overrides, settlement instruction changes, instrument setups, GL mapping changes | Reference Data screens                             |
| 07:39 to 17:18  | 20 new trades are booked. Each brings its order, pre-trade checks, validation, confirmation, regulatory report and messages                                  | Front Office, Middle Office and Operations screens |
| 08:00 to 15:20  | Documents and steps progress on the four onboarding cases                                                                                                    | Client Onboarding                                  |
| 08:30 and 10:15 | Two market events are announced                                                                                                                              | Market Events                                      |
| 09:00           | The clearing houses call the variation margin of the previous close                                                                                          | Clearing and Margin                                |
| 09:30           | The bank issues its collateral calls                                                                                                                         | Collateral                                         |
| 10:15           | A collateral call is received from Alderney Credit Partners                                                                                                  | Collateral                                         |
| 11:30           | Northvale Insurance disputes the bank’s call                                                                                                                 | Collateral                                         |
| 11:30 to 15:00  | Trade events fall due: an option exercise, a netting, an early termination, an expiry                                                                        | Trade Events                                       |
| 12:20           | A confirmation arrives for a trade the bank does not have                                                                                                    | Confirmation Matching                              |
| 16:40           | A desk adds an adjustment to its flash P&L                                                                                                                   | GL Postings and Close                              |
| 17:30           | The market data close of December 15 is published                                                                                                            | Market Data and Curves                             |
| 17:45           | The desks sign the flash P&L of every book                                                                                                                   | GL Postings and Close                              |
| 18:05           | The middle office amends the notional of a cross-currency swap                                                                                               | Changes, Trade Blotter                             |
| 18:30           | The GL batch of the day and the bank statements arrive                                                                                                       | GL Postings and Close, Nostro Reconciliation       |
| 19:00           | End of the day                                                                                                                                               |                                                    |

Rate fixings are published through the day and show on the Lifecycle Calendar. The Exceptions Queue grows as controls find breaks.

### Scripted Issues and Answer Keys

The day carries a set of planted issues for the agent scenarios. They are part of the day and replay after every reset. Each scenario has an answer key with the cause, the expected outcome and the open or closed state of each issue. The answer keys are for testing and are not an input to the agents.

| Scenario              | Issues | Answer key                                | Scenario document                                                          |
|-----------------------|--------|-------------------------------------------|----------------------------------------------------------------------------|
| Flash to GL           | 5      | `GET /api/day/issues?answer_key=1`        | [Flash to GL](scenarios/01_Flash_to_GL_Attestation.md)           |
| Client onboarding     | 7      | `GET /api/onboarding/issues?answer_key=1` | [Client Onboarding](scenarios/02_Client_Onboarding.md)     |
| Confirmation matching | 8      | `GET /api/confirm/issues?answer_key=1`    | [Confirmation Matching](scenarios/03_Confirmation_Matching.md) |
| Margin dispute        | 2      | `GET /api/margin/issues?answer_key=1`     | [Margin Dispute](scenarios/04_Margin_Dispute.md)        |
| Reconciliation break  | 2      | `GET /api/recon/issues?answer_key=1`      | [Reconciliation Break](scenarios/05_Reconciliation_Break.md)  |
| Failed trade management | 5    | `GET /api/failcase/issues?answer_key=1`   | [Failed Trade Management](scenarios/06_Failed_Trade_Management.md) |
| Corporate actions | 5 | `GET /api/ca/issues?answer_key=1` | [Corporate Actions](scenarios/07_Corporate_Actions.md) |

Starting the service with `HG_DAY_ISSUES=0` gives a day without the planted issues.

### Files Dropped During the Day

Some evidence arrives as files, not on the clock. The presenter, or a test, copies a file into a folder under `inbox`, and the service receives it at the current time of the clock, then moves it to `inbox/_received`.

| Folder                       | Received as                                             | Screen                |
|------------------------------|---------------------------------------------------------|-----------------------|
| `inbox/OB-P001` to `OB-P004` | A document of that onboarding case                      | Client Onboarding     |
| `inbox/incoming`             | A document with no case yet, to attach                  | Client Onboarding     |
| `inbox/confirmations`        | A signed confirmation                                   | Confirmation Matching |
| `inbox/margin`               | A counterparty portfolio or dispute notice              | Collateral            |
| `inbox/recon`                | A bank advice or a counterparty request on a cash break | Nostro Reconciliation |
| `inbox/fails`                | The custodian fail report or a counterparty message on a settlement fail | Custody, Securities Fails |
| `inbox/corporate_actions` | An issuer notice or a client election on a corporate action | Market Events, Corporate Actions |

Sample files for each folder are in `samples`.

### What a User or an Agent Adds

Actions taken during the day (approvals, proposals, amendments, postings) are stored in the working copy and logged. The 07:00 button of the clock removes them and replays the scheduled events. Reset rebuilds the working copy from the initial set.

## Using the Service

The browser has no data of its own: every screen reads and acts through the same JSON service an agent uses.

| Convention   | Detail                                                                                                                        |
|--------------|-------------------------------------------------------------------------------------------------------------------------------|
| Base address | `http://127.0.0.1:7568`                                                                                                       |
| Read         | `GET` with query parameters; the answer is JSON                                                                               |
| Act          | `POST` with a JSON body; the answer is JSON                                                                                   |
| Errors       | A refused action answers with status 400 and `{"error": "..."}` stating the rule that refused it; an unknown item answers 404 |
| Who acts     | Actions carry a name (`actor`, `user` or `author` depending on the screen); approvals need a second, different name           |
| Time         | Every answer reflects the current time of the clock; nothing later is visible                                                 |
| Sign-in      | None: the service is local and has no user accounts                                                                           |

### Clock and Events

| Call                            | Use                                                                                                       |
|---------------------------------|-----------------------------------------------------------------------------------------------------------|
| `GET /api/clock`                | Current time of the day, running or paused, speed                                                         |
| `POST /api/clock`               | `{action}` is `play`, `pause`, `speed` (with `speed`), `jump` (with `ts`, forward only) or `start_of_day` |
| `GET /api/stream`               | Server-Sent Events: the clock every second and each event as it is released                               |
| `GET /api/events?since=&limit=` | Events released after a given number, for a client that polls                                             |
| `GET /api/exceptions`           | Open breaks from every module, as on the Exceptions Queue                                                 |
| `POST /api/reset`               | Rebuild the working copy from the initial set; the clock goes back to 07:00                               |

### General Calls

| Call                                        | Use                                                                        |
|---------------------------------------------|----------------------------------------------------------------------------|
| `GET /api/meta`                             | Dates, product families, filter lists, systems, tables that can be amended |
| `GET /api/blotter`                          | Trades with values and totals, with filters, sorting, grouping and paging  |
| `GET /api/screen?id=`                       | One trade as shown on the trade screen                                     |
| `GET /api/records?table=&trade_id=`         | Rows of a table for one trade                                              |
| `GET /api/message?id=`, `GET /api/messages` | One message with its fields explained; the list with filters               |
| `GET /api/report?id=`, `GET /api/reports`   | One daily output; the index                                                |
| `GET /api/changes`, `POST /api/amend`       | Amendments to the working copy; make one                                   |

The calls of each screen are listed with the screen above. Their parameters are documented at the top of each module in `app/trading_app`, and in `app/README.md`.

## Deployment

The application runs on one machine, for one user, as a single process. There is no server to provision, no database to install and no build step.

### Requirements

- Python 3.10 or later

- Five Python packages, installed by the start script into a local environment: `duckdb`, `pandas`, `pyarrow`, `numpy`, `holidays`

- A current browser

- The repository: `ferreol-denaurois/my-trading-platform` on GitHub (private) (private)

### Start

    cd app
    ./run.sh

The script creates the Python environment on the first run, builds the initial set if it is missing, starts the service on port 7568 and opens the browser. Ctrl+C stops it.

| Command or setting                                         | Effect                                                                                                                |
|------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| `./run.sh --rebuild`                                       | Regenerates the initial set from the generator, then resets the working copy                                          |
| `./open.sh`                                                | Opens the browser window on a service that is already running                                                         |
| `PORT=7600 ./run.sh`                                       | Another port                                                                                                          |
| `HG_BROWSER=tab ./run.sh`                                  | Opens a normal browser tab; the default is a standalone 1920 by 1200 Chrome window                                    |
| `python -m trading_app.server --port --host --base --work` | Starts the service alone, with the port, the address to listen on, the folder of the initial set and the working file |
| `HG_DAY_ISSUES=0`                                          | A day without the planted issues                                                                                      |
| `HG_LIVE_TRADES=20`                                        | Number of trades booked during the day                                                                                |
| `HG_TRADES=100`                                            | Number of trades in the initial set, used when it is rebuilt                                                          |
| `HG_INBOX=<folder>`                                        | Another location for the drop folders                                                                                 |

The start script opens the browser with the macOS `open` command and Google Chrome. On another system, start the service with the `python -m` command and open the address in a browser; this path has not been tested for this guide.

### What to Know Before Sharing It

- The service listens on `127.0.0.1` only, so it is reachable from the same machine. An agent that runs elsewhere needs the service on its own machine, or the `--host` option and a network path to it

- There is no sign-in and no permission check beyond the two-person rule on actions: do not expose it on an open network

- One working copy serves everyone connected to it: two agents working at once share the same clock and the same data

- Changes to the modules under `app/trading_app/<section>` and to the screens are picked up without a restart; changes to `server.py`, `db.py` and `live.py` need one

## Folders

The project has five top-level folders. Data and code are kept apart: the generator writes the data once, and the application only reads it.

| Folder       | Holds                                                                                                               | In the repository   |
|--------------|---------------------------------------------------------------------------------------------------------------------|---------------------|
| `generator/` | The code that builds the initial set: reference data, trades, market model, pricing, P&L, ledger, messages, reports | Yes                 |
| `data/base/` | The initial set: 38 Parquet files, one per table, and `_manifest.json` with the row counts and dates. Under 1 MB    | Yes                 |
| `data/work/` | The working copy, `trading_app.duckdb`, created from the base on first start. About 37 MB                           | No, rebuilt locally |
| `app/`       | The service, the browser interface and the start scripts                                                            | Yes                 |
| `inbox/`     | The drop folders for files received during the day, and `_received` where they move                                 | Folders only        |
| `samples/`   | Sample files to drop, by scenario, with a note on what each one triggers                                            | Yes                 |

### Inside `generator/`

| Path                                                    | Holds                                                                                    |
|---------------------------------------------------------|------------------------------------------------------------------------------------------|
| `build_base.py`                                         | Entry point: builds every table and writes `data/base`                                   |
| `hg/sample_trades.py`, `hg/bulk.py`                     | The 31 hand-built trades and the generator of the others                                 |
| `hg/refdata.py`, `hg/calendars.py`, `hg/instruments.py` | Entities, books, counterparties, securities, holiday calendars                           |
| `hg/market.py`, `hg/calibrate.py`, `hg/pricing.py`      | Market data by close, curve calibration, valuation                                       |
| `hg/engine.py`, `hg/rows.py`                            | Lifecycle of each trade into cash flows, valuations, P&L, ledger postings and table rows |
| `hg/messages.py`, `hg/reports.py`, `hg/screens.py`      | Messages, daily reports, trade screen data                                               |
| `atlas_templates/`                                      | A dated snapshot of the Atlas trade screen templates, by product                         |

### Inside `app/`

| Path                                                                                        | Holds                                                                                          |
|---------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| `run.sh`, `open.sh`, `requirements.txt`, `README.md`                                        | Start scripts, package list, technical reference                                               |
| `trading_app/server.py`                                                                     | The HTTP service: routes, static files, event stream                                           |
| `trading_app/db.py`                                                                         | The store: loads the base into the working copy, queries, amendments with their log, reset     |
| `trading_app/live.py`                                                                       | The clock, the event log, and the loading of the section modules                               |
| `trading_app/screens.py`, `tradefile.py`                                                    | The data of the trade screen                                                                   |
| `trading_app/msgfmt.py`, `msgfmt2.py`, `rptfmt.py`                                          | Rendering of messages and reports                                                              |
| `trading_app/front_office/`, `middle_office/`, `operations/`, `finance/`, `reference_data/` | One Python module per screen or workflow, with its routes, its tables and its part of the day  |
| `static/index.html`, `shell.js`, `shell.css`                                                | The page, the menu, the top bar, the clock, navigation and shared helpers                      |
| `static/blotter.js`, `messages.js`, `reports.js`, `split.js`                                | The blotter and the shared windows                                                             |
| `static/atlas/`                                                                             | The renderer of the trade screen                                                               |
| `static/screens/<section>/`                                                                 | One script per screen, with an optional style sheet; `shared/` holds common helpers and styles |
| `static/webfonts/`                                                                          | The font, served locally                                                                       |

### How a Screen Is Wired

A screen is two files with the same name: a Python module under `trading_app/<section>/` and a script under `static/screens/<section>/`. The module declares its routes in a `ROUTES` table and may define `init` (create its tables), `on_tick` (progress with the clock), `exceptions` (feed the Exceptions Queue) and `on_rewind` (undo when the clock goes back). The script calls `HG.register` with an identifier, a title and a section, and the menu picks it up. Neither needs to be listed anywhere else. A module owns its tables and does not write to another module’s tables.

## Technology Choices

The choices favor a demo that installs in minutes on a laptop, replays the same way every time, and can be read and changed by one developer.

| Choice                                        | What it is used for                                                       | What it brings                                                                                                                                                            | Trade-off                                                                          |
|-----------------------------------------------|---------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| Parquet for the initial set                   | One file per table in `data/base`                                         | Small, typed, columnar files that any data tool reads; the initial set is versioned with the code and never modified                                                      | Not editable by hand; a change to the initial set means running the generator      |
| DuckDB for the working copy                   | One file, `data/work/trading_app.duckdb`, read and written by the service | A full SQL engine inside the Python process, with no database server to install; fast aggregation for blotter totals, reconciliations and reports; loads Parquet directly | One writer process: the working copy is not meant to be shared by several services |
| Base and working copy kept apart              | Reset copies the base into the working file                               | A clean start at any time, and every difference from the base is a logged amendment                                                                                       | The working copy is disposable: nothing in it should be kept                       |
| Python standard library HTTP server           | `server.py`, threaded, JSON in and out                                    | No web framework to learn or to pin; five packages in total                                                                                                               | No sign-in, no encryption, no load handling: local use only                        |
| Plain JavaScript, no build step               | One script per screen, loaded by the page                                 | A screen is changed by editing a file and reloading; no toolchain                                                                                                         | No component framework; shared helpers are kept in `shell.js` and `screens/shared` |
| Server-Sent Events                            | `GET /api/stream` pushes the clock and the events                         | Screens refresh as the day moves, over plain HTTP                                                                                                                         | One direction only; actions go through `POST`                                      |
| Simulated clock                               | Data of the live day is hidden until its time                             | A day that can be paused, sped up, jumped and replayed, with the same outcome each time                                                                                   | Time only moves forward, except back to 07:00                                      |
| Modules found at start and reloaded on change | One Python module per screen under the section folders                    | A screen is added without touching the core; a change is live without a restart                                                                                           | The core files still need a restart                                                |
| Generator kept outside the application        | `generator/` writes the base; the application only reads it               | The data can be rebuilt at another size with a fixed seed, and stays consistent across trades, cash, messages and ledger                                                  | Changing the portfolio means a rebuild and a reset                                 |
| Fictional data throughout                     | Parties, identifiers, prices, documents                                   | Safe to share and to show; no license or confidentiality constraint on the data                                                                                           | Figures are illustrative and must not be read as market data                       |

The Python packages are `duckdb`, `pandas`, `pyarrow`, `numpy` and `holidays`. `pandas`, `numpy` and `pyarrow` serve the generator and the Parquet files; `holidays` supplies the business day calendars.
