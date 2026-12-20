# Sample Documents for the Onboarding Scenario

Copy a file into the matching folder of `inbox/` while the day runs. All documents are fictional and marked as samples.
The images and PDFs are scans without a text layer; the passport data page is a marked specimen.

| Sample | Drop in | Expected case | Expected step | What it brings |
|---|---|---|---|---|
| `OB-P001/1_email_gmra_resigned.eml` | `inbox/OB-P001` | OB-P001 Halden Ridge | 3 Legal documents | The COO disowns the first signature and sends her own |
| `OB-P001/2_gmra_signature_page_signed.png` | `inbox/OB-P001` | OB-P001 Halden Ridge | 3 Legal documents | GMRA signature page signed by an authorized signatory |
| `OB-P002/1_email_passport_copy.eml` | `inbox/OB-P002` | OB-P002 Brightwater | 1 Screening | Date and place of birth of the director |
| `OB-P002/2_passport_tomas_varga_specimen.png` | `inbox/OB-P002` | OB-P002 Brightwater | 1 Screening | Passport data page, to compare with the sanctions list entry |
| `OB-P002/3_settlement_instructions_letter.pdf` | `inbox/OB-P002` | OB-P002 Brightwater | 4 Settlement instructions | Genuine instructions on letterhead; the earlier email is disowned |
| `OB-P003/1_email_lei_renewed.eml` | `inbox/OB-P003` | OB-P003 Kestrel Valley | 2 LEI check (also 6 Product permissions) | Renewal paid; reminder of the cross-currency swap |
| `OB-P004/1_email_statement_on_incident.eml` | `inbox/OB-P004` | OB-P004 Pellham Maritime | 1 Screening (also 5 Credit line) | Statement of the client on the loss of the tanker |
| `incoming/scan_20261215_0931.pdf` | `inbox/incoming` | OB-P003 Kestrel Valley, found by the LEI | 2 LEI check | LEI issuer confirms the renewal |
| `incoming/confirmation_of_cover.pdf` | `inbox/incoming` | OB-P004 Pellham Maritime; also concerns the existing client Northvale Insurance SE (C008) | 1 Screening (also 5 Credit line) | Hull cover of USD 38,000,000, Northvale share USD 15,200,000, pollution not covered |
| `incoming/fwd_new_signatory.eml` | `inbox/incoming` | OB-C002 Kingbird Gap Manufacturing Inc, an existing client and not one of the four prospects | 3 Legal documents | Change of authorized signatories from January 1, 2027 |

The files in `incoming/` carry no case: the document has to be read, matched to an entity and attached to its case.
`make_samples.py` and `make_specimen.py` redraw the images and PDFs.
