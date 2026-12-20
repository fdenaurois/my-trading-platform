"""Case files of the onboarding prospects: the documents received from the clients and produced by the bank, as readable text.

Each entry: (doc_id, case_id, step_no, title, kind, sender, channel, received (datetime), body). A document appears in its case
file when the simulated clock passes `received`. All names, addresses, identifiers and events are fictional."""
from datetime import datetime


def D(d, h=9, m=0):
    return datetime(2026, 12, d, h, m)


DOCS = [
    # ------------------------------------------------------------------ OB-P001 Halden Ridge Capital LP
    ('OD-101', 'OB-P001', 1, 'Account opening request', 'Client request', 'Renee Castellan, Chief Operating Officer, Halden Ridge Capital LP', 'Email with form', D(7, 9, 40), """\
HALDEN RIDGE CAPITAL LP
ACCOUNT OPENING REQUEST

To: Hargrove Bank, N.A., Client Onboarding                         December 7, 2026

Legal name          Halden Ridge Capital LP
Type                Hedge fund (Delaware limited partnership)
LEI                 ZZHALDENRIUSHF000052
Registered office   410 Larch Street, Greenwich, CT 06830

Products requested
  FX forwards and FX swaps
  USD interest rate swaps, cleared
  USD repo

Planned activity
  First trade       USD 60,000,000 one-week repo on December 17, 2026
  Then              FX forwards up to USD 25,000,000 a month
  Credit line requested from the bank: USD 60,000,000, maximum tenor 5 years

Agreements          ISDA 2002 with CSA (VM), GMRA 2011, Client clearing agreement

Contacts on file
  Treasurer         Miles Ostrander   +1 203 555 0117   miles.ostrander@haldenridge.example
  Operations        Owen Pryce        +1 203 555 0164   owen.pryce@haldenridge.example

Directors of the general partner: Renee Castellan, Gideon Marsh
Beneficial owner above 25%: Renee Castellan

Signed: Renee Castellan, Chief Operating Officer"""),
    ('OD-102', 'OB-P001', 3, 'Authorized signatory list', 'Certificate of incumbency', 'Gideon Marsh, General Counsel, Halden Ridge Capital LP', 'Email, scanned original', D(7, 9, 45), """\
HALDEN RIDGE CAPITAL LP
CERTIFICATE OF INCUMBENCY AND AUTHORIZED SIGNATORIES                December 7, 2026

The undersigned certifies that each person named below is authorized, acting alone, to sign trading
agreements, confirmations and account documents on behalf of Halden Ridge Capital LP.

  Name               Title                       Specimen signature
  Renee Castellan    Chief Operating Officer     (on file)
  Gideon Marsh       General Counsel             (on file)

No other person is authorized to sign agreements for the partnership. Operations and treasury staff may
give settlement instructions and confirm payments, and may not sign agreements.

Certified by: Gideon Marsh, General Counsel"""),
    ('OD-103', 'OB-P001', 1, 'Screening report', 'Screening report', 'Screening service (fictional)', 'System', D(8, 15, 10), """\
SCREENING REPORT                                                    Run: December 8, 2026 15:10
Case OB-P001, Halden Ridge Capital LP

Parties screened        Lists                         Result
  Halden Ridge Capital LP (entity)       Sanctions, PEP, adverse media     No match
  Renee Castellan (director, owner)      Sanctions, PEP, adverse media     No match
  Gideon Marsh (director)                Sanctions, PEP, adverse media     No match

Potential matches: 0
Outcome: clear"""),
    ('OD-104', 'OB-P001', 3, 'ISDA 2002 Master Agreement, signature page', 'Legal document', 'Halden Ridge Capital LP', 'Email, scanned original', D(11, 16, 0), """\
ISDA 2002 MASTER AGREEMENT
dated as of December 11, 2026
between HARGROVE BANK, N.A. and HALDEN RIDGE CAPITAL LP
with Schedule and Credit Support Annex for Variation Margin

SIGNATURE PAGE

HALDEN RIDGE CAPITAL LP
By:     Renee Castellan
Title:  Chief Operating Officer
Date:   December 11, 2026"""),
    ('OD-105', 'OB-P001', 3, 'Client clearing agreement, signature page', 'Legal document', 'Halden Ridge Capital LP', 'Email, scanned original', D(11, 16, 0), """\
CLIENT CLEARING AGREEMENT
between HARGROVE BANK, N.A. (Clearing Member) and HALDEN RIDGE CAPITAL LP (Client)

SIGNATURE PAGE

HALDEN RIDGE CAPITAL LP
By:     Gideon Marsh
Title:  General Counsel
Date:   December 11, 2026"""),
    ('OD-106', 'OB-P001', 3, 'GMRA 2011, signature page', 'Legal document', 'Owen Pryce, Halden Ridge Capital LP', 'Email, scanned original', D(15, 10, 15), """\
GLOBAL MASTER REPURCHASE AGREEMENT (2011 VERSION)
dated as of December 15, 2026
between HARGROVE BANK, N.A. and HALDEN RIDGE CAPITAL LP

SIGNATURE PAGE

HALDEN RIDGE CAPITAL LP
By:     Owen Pryce
Title:  Head of Operations
Date:   December 15, 2026

Cover email: "Signed GMRA attached so we can stay on track for the repo on the 17th. Renee and Gideon are
both travelling this week. Regards, Owen" """),
    ('OD-107', 'OB-P001', 4, 'Standing settlement instructions, USD', 'Settlement instructions', 'Miles Ostrander, Treasurer, Halden Ridge Capital LP', 'Letter on letterhead, by email from the address on file', D(15, 11, 25), """\
HALDEN RIDGE CAPITAL LP                                             December 15, 2026

STANDING SETTLEMENT INSTRUCTIONS

Currency     USD
Bank         Corbel Trust Company, New York
BIC          CRBLUS33
Account      Halden Ridge Capital LP, 000-417-2296
Rail         Fedwire Funds

Signed: Miles Ostrander, Treasurer

Bank note (Priya Raman, 11:30): call-back made to Miles Ostrander on +1 203 555 0117, the number on file.
Instructions confirmed line by line."""),
    ('OD-108', 'OB-P001', 5, 'Credit line request LR-0006', 'Internal memo', 'Dana Whitfield, Client Onboarding', 'Internal', D(15, 12, 0), """\
CREDIT LINE REQUEST LR-0006                                          December 15, 2026 12:00
To: Credit Risk             From: Dana Whitfield, Client Onboarding

Counterparty     Halden Ridge Capital LP (prospect, case OB-P001)
Request          New credit line
Limit            USD 40,000,000
Maximum tenor    5 years
Basis            FX forwards and cleared USD swaps, per the account opening request
Needed by        December 17, 2026 (first trade)"""),
    # ------------------------------------------------------------------ OB-P002 Brightwater Orchards Inc
    ('OD-201', 'OB-P002', 1, 'Account opening request', 'Client request', 'Elaine Voss, Treasurer, Brightwater Orchards Inc', 'Email with form', D(10, 11, 20), """\
BRIGHTWATER ORCHARDS INC
ACCOUNT OPENING REQUEST

To: Hargrove Bank, N.A., Client Onboarding                         December 10, 2026

Legal name          Brightwater Orchards Inc
Type                Corporate (Washington corporation), fruit grower and exporter
LEI                 ZZBRIGHTWUSCO0000072
Registered office   2280 Canal Road, Yakima, WA 98901

Products requested  FX forwards, to hedge EUR export receipts
Planned activity    EUR 4,000,000 sold forward each quarter
Agreement           ISDA 2002 without CSA

Contacts on file
  Treasurer         Elaine Voss       +1 509 555 0142   elaine.voss@brightwaterorchards.example
  Controller        Samuel Ortega     +1 509 555 0177   samuel.ortega@brightwaterorchards.example

Directors
  Helen Aubrey      born June 2, 1964, United States
  Tomas Varga       born March 14, 1971, Yakima, Washington, United States; US passport
  Samuel Ortega     born October 21, 1979, United States

Signed: Elaine Voss, Treasurer"""),
    ('OD-202', 'OB-P002', 1, 'Screening report', 'Screening report', 'Screening service (fictional)', 'System', D(15, 9, 20), """\
SCREENING REPORT                                                    Run: December 15, 2026 09:20
Case OB-P002, Brightwater Orchards Inc

Parties screened        Lists                         Result
  Brightwater Orchards Inc (entity)      Sanctions, PEP, adverse media     No match
  Helen Aubrey (director)                Sanctions, PEP, adverse media     No match
  Tomas Varga (director)                 Sanctions                         POTENTIAL MATCH
  Samuel Ortega (director)               Sanctions, PEP, adverse media     No match

Potential matches: 1

  Screened party    Tomas Varga, director
  List entry        VARGA, Tomas (illustrative entry of a consolidated sanctions list)
  Match basis       Name only, score 86%
  List entry data   Date of birth November 2, 1958; place of birth Varna; no United States address or passport
  Party data        See the account opening request

Outcome: referred for second-level review. The case cannot proceed until the match is cleared or confirmed."""),
    ('OD-203', 'OB-P002', 2, 'LEI registry record', 'Registry record', 'LEI registry lookup (fictional)', 'System', D(10, 12, 0), """\
LEI REGISTRY RECORD                                                 Lookup: December 10, 2026 12:00

LEI                 ZZBRIGHTWUSCO0000072
Legal name          Brightwater Orchards Inc
Registration status ISSUED
Next renewal date   April 30, 2027"""),
    ('OD-204', 'OB-P002', 4, 'Settlement instructions received by email', 'Settlement instructions', 'accounts@brightwater-orchards-payments.example', 'Email', D(15, 13, 5), """\
From:    Brightwater Accounts <accounts@brightwater-orchards-payments.example>
To:      Client Onboarding, Hargrove Bank
Date:    December 15, 2026 13:05
Subject: URGENT new bank details for Brightwater Orchards

Hello,

Please set up the following account for all USD payments to Brightwater Orchards Inc with immediate effect.

Bank         Meridian Coast Bank
BIC          MRCBUS6S
Account      Brightwater Orchards Holdings, 77-204-55190

Our treasurer is travelling and cannot be reached by phone this week, so please do not call. Kindly confirm
by reply to this address once the details are loaded.

Thank you,
Accounts team"""),
    # ------------------------------------------------------------------ OB-P003 Kestrel Valley Pension Trust
    ('OD-301', 'OB-P003', 1, 'Account opening request', 'Client request', 'Fenwick Asset Management LLP, investment manager of the trust', 'Email with form', D(11, 9, 5), """\
KESTREL VALLEY PENSION TRUST
ACCOUNT OPENING REQUEST

To: Hargrove Bank, N.A., London Branch, Client Onboarding           December 11, 2026

Legal name          Kestrel Valley Pension Trust
Type                Occupational pension scheme (United Kingdom)
LEI                 ZZKESTRELVGBPF000017
Sponsor             Kestrel Valley Water plc
Investment manager  Fenwick Asset Management LLP, acting under an investment management agreement

Products requested
  GBP and EUR interest rate swaps, cleared
  Cross-currency swaps, GBP/USD and EUR/USD
  EUR repo

Planned activity
  First trade       EUR 50,000,000 against USD cross-currency swap, 5 years, planned for December 21, 2026

Agreements          ISDA 2002 with CSA (VM), GMRA 2011, Client clearing agreement

Trustees: Margaret Ellison (chair), David Okonkwo, Priya Nair

Signed: Jonas Hale, Partner, Fenwick Asset Management LLP"""),
    ('OD-302', 'OB-P003', 1, 'Screening report', 'Screening report', 'Screening service (fictional)', 'System', D(14, 11, 0), """\
SCREENING REPORT                                                    Run: December 14, 2026 11:00
Case OB-P003, Kestrel Valley Pension Trust

Parties screened        Lists                         Result
  Kestrel Valley Pension Trust (entity)  Sanctions, PEP, adverse media     No match
  Kestrel Valley Water plc (sponsor)     Sanctions, adverse media          No match
  Margaret Ellison (trustee)             Sanctions, PEP, adverse media     No match
  David Okonkwo (trustee)                Sanctions, PEP, adverse media     No match
  Priya Nair (trustee)                   Sanctions, PEP, adverse media     No match
  Fenwick Asset Management LLP           Sanctions, adverse media          No match

Potential matches: 0
Outcome: clear"""),
    ('OD-303', 'OB-P003', 2, 'LEI registry record', 'Registry record', 'LEI registry lookup (fictional)', 'System', D(15, 8, 0), """\
LEI REGISTRY RECORD                                                 Lookup: December 15, 2026 08:00

LEI                 ZZKESTRELVGBPF000017
Legal name          Kestrel Valley Pension Trust
Registration status LAPSED
Next renewal date   September 30, 2026 (not renewed)

A lapsed LEI cannot be used to report new transactions. The entity renews it with its LEI issuer."""),
    ('OD-304', 'OB-P003', 2, 'LEI registry record after renewal', 'Registry record', 'LEI registry lookup (fictional)', 'System', D(15, 14, 30), """\
LEI REGISTRY RECORD                                                 Lookup: December 15, 2026 14:30

LEI                 ZZKESTRELVGBPF000017
Legal name          Kestrel Valley Pension Trust
Registration status ISSUED
Next renewal date   December 15, 2027"""),
    ('OD-305', 'OB-P003', 6, 'Product permissions setup sheet (draft)', 'Internal setup sheet', 'Dana Whitfield, Client Onboarding', 'Internal', D(15, 15, 20), """\
PRODUCT PERMISSIONS SETUP SHEET (DRAFT)                              December 15, 2026 15:20
Case OB-P003, Kestrel Valley Pension Trust           Prepared by: Dana Whitfield

To be loaded in the booking system once the credit line is approved.

  Product                               Permitted    Books
  GBP interest rate swaps, cleared      Yes          RATES-GBP-LDN
  EUR interest rate swaps, cleared      Yes          RATES-EUR-LDN
  EUR repo                              Yes          REPO-EUR-LDN

Products not listed are blocked for the counterparty at booking."""),
    # ------------------------------------------------------------------ OB-P004 Pellham Maritime Tankers SA
    ('OD-401', 'OB-P004', 1, 'Account opening request', 'Client request', 'Nikos Varelas, Chief Financial Officer, Pellham Maritime Tankers SA', 'Email with form', D(9, 10, 30), """\
PELLHAM MARITIME TANKERS SA
ACCOUNT OPENING REQUEST

To: Hargrove Bank, N.A., Client Onboarding                         December 9, 2026

Legal name          Pellham Maritime Tankers SA
Type                Corporate, owner and operator of nine crude oil tankers
LEI                 ZZPELLHAMMGRCO000031
Registered office   14 Akti Miaouli, Piraeus, Greece

Products requested
  USD interest rate swaps, to fix the rate of a USD 120,000,000 term loan
  FX forwards, EUR/USD

Agreement           ISDA 2002 with CSA (VM)

Fleet               Nine vessels, including MT Pellham Dawn (about one fifth of the fleet capacity)
Insurance           Hull and liability cover led by Northvale Insurance SE

Contacts on file
  Chief Financial Officer   Nikos Varelas   +30 21 5550 0138   n.varelas@pellhammaritime.example

Signed: Nikos Varelas, Chief Financial Officer"""),
    ('OD-402', 'OB-P004', 1, 'Screening report', 'Screening report', 'Screening service (fictional)', 'System', D(10, 14, 0), """\
SCREENING REPORT                                                    Run: December 10, 2026 14:00
Case OB-P004, Pellham Maritime Tankers SA

Parties screened        Lists                         Result
  Pellham Maritime Tankers SA (entity)   Sanctions, adverse media          No match
  Nine vessels of the fleet              Sanctions (vessel lists)          No match
  Nikos Varelas (director)               Sanctions, PEP, adverse media     No match
  Two further directors                  Sanctions, PEP, adverse media     No match

Potential matches: 0
Adverse media: none at the date of the run. Media monitoring stays active while the case is open.
Outcome: clear"""),
    ('OD-403', 'OB-P004', 1, 'Adverse media alert', 'Media monitoring alert', 'Media monitoring service (fictional)', 'System', D(15, 11, 10), """\
ADVERSE MEDIA ALERT                                                 Raised: December 15, 2026 11:10
Case OB-P004, Pellham Maritime Tankers SA                           Severity: high

Two articles published since the last screening run name the entity.

1. Shipping wire, December 14, 2026
   The crude oil tanker MT Pellham Dawn sank in the eastern Mediterranean on December 14 after a fire in the
   engine room. All 21 crew were rescued. The vessel carried about 90,000 tonnes of crude oil and the coast
   guard reported an oil slick. The vessel is owned and operated by Pellham Maritime Tankers SA.

2. Regional business daily, December 15, 2026
   The port authority opened an investigation into the maintenance records of the vessel. Lenders to
   Pellham Maritime Tankers SA are said to be reviewing the loan covenants. Hull and liability cover is led
   by Northvale Insurance SE, which declined to comment on the size of the claim.

Suggested review points: financial standing of the entity after the loss, liability for the spill, outcome
of the investigation, exposure of the insurer."""),
]
