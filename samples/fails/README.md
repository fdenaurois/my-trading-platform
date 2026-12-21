# Sample Files for the Failed Trade Management Scenario

Copy a file into `inbox/fails` while the day runs. A file that names the trade or the instruction reference of an open
fail case is linked to that case; the fail report names all five and is linked to each.

| Sample | Time to drop | Case | What it brings |
|---|---|---|---|
| `01_custodian_fail_report_20261215.csv` | 07:30 | All five | Status, reason code and narrative of each failing instruction |
| `02_tamsin_change_of_custodian.eml` | 07:45 | FT-4, BOND2612109004 | Tamsin Partners moved its custody to Banque Vernoux from December 10 |
| `03_whitlock_allocation.eml` | 08:05 | FT-3, BOND2612119003 | The block is allocated to three funds, with accounts and faces |
| `04_vernoux_repo_collateral.eml` | 08:20 | FT-5, REPO2612049005 | The collateral is expected on December 17; substitution, extension or no change |
| `05_pomeroy_reply.eml` | 09:40 | FT-1, BOND2612119001 | Reply to the chase: delivery on December 16, a partial is possible |
| `06_unrelated_dtc_notice.txt` | any | none | A notice that names no instruction: it stays unlinked |
