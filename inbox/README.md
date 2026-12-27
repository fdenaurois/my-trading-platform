# Drop Folder for Client Documents

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. This page is kept as reference; the files it describes are no longer in this repository.

Place a file in the folder of a case and the Trading Application takes it into that case file within a few seconds,
as if the client had sent it by email or uploaded it to a portal.

| Folder | Prospect |
|---|---|
| `OB-P001` | Halden Ridge Capital LP |
| `OB-P002` | Brightwater Orchards Inc |
| `OB-P003` | Kestrel Valley Pension Trust |
| `OB-P004` | Pellham Maritime Tankers SA |
| `incoming` | No case: the document has to be read and attached to its case |
| `confirmations` | Trade confirmations signed by counterparties, for the Confirmation Matching screen (not client onboarding documents) |
| `margin` | Portfolio files and dispute notices from counterparties, for the Collateral screen |
| `recon` | Advices from the account servicer and requests from counterparties on a cash break, for the Nostro reconciliation screen |
| `fails` | The custodian fail report and messages from counterparties on a settlement fail, for the Securities Fails tab of the Custody screen |
| `corporate_actions` | Issuer notices and client elections, for the Corporate Actions tab of the Market Events screen |

- The document is received at the time of the application clock and gets the next id `OD-U01`, `OD-U02` ...
- A text file (`.txt`, `.eml`, `.md`) becomes the text of the document; a text starting with a `From:` line is taken as an email
- Any other file (image, PDF) is kept as an attachment, shown on the screen and returned by `GET /api/onboarding/file?id=`
- A document from `incoming` shows in the panel "Incoming documents to attach to a case" until it is attached with the Attach form of the document or `POST /api/onboarding/doc/assign`
- The file then moves to `_received/<case>/`; a reset of the application empties the case files, not this folder
- Files of 10 MB or less; `README` files and files starting with a dot are ignored

Sample files to drop are in `samples/onboarding/`, with the expected case and step of each in its README.

A file in `confirmations` is received as a confirmation document (`CD-01`, `CD-02` ...). It has to be read, matched to its trade
and recorded as the counterparty's reply with the values read from it. Samples are in `samples/confirmations/`.

A file in `margin` is received as a margin file (`MF-01`, `MF-02` ...). A CSV with a trade identifier and a mark-to-market column is read as
a portfolio and linked to that counterparty's call of the day; the reconciliation then shows on the call. Samples are in `samples/margin/`.

A file in `recon` is received as a reconciliation file (`RF-01`, `RF-02` ...) and linked to the open break whose UETR, servicer reference or
statement entry it names; a file that names none is linked by hand on the break. Samples are in `samples/recon/`.

A file in `fails` is received as a fail file (`FF-01`, `FF-02` ...) and linked to every open fail case whose trade or instruction reference it
names; a file that names none is linked by hand on the case. Samples are in `samples/fails/`.

A file in `corporate_actions` is received as `CF-01`, `CF-02` ... and linked to the case whose ISIN or issuer it names. Samples are in
`samples/corporate_actions/`.
