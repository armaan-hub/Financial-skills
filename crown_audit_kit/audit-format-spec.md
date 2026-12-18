# Crown Auditing report format: what the four demo audits show

Written 2026-12-17 from four signed audits in the RANK OneDrive (Crown Auditing / Audit / 2026): Demo A (ref 00047), Demo B (00048), Falcon Gulf FZCO (00053), and Prospect L.L.C-FZ (00070, a liquidation). The three going-concern PDFs are scans, read by OCR (tesseract) and by eye on a few pages. Prospect also has a workbook (Liquidation Audit Report. - Prospect.xlsm) and supporting documents. Figures were not re-audited. This is a description of the format, not a check of the numbers.

## 1. Two report types

| | Going concern (Demo A, Demo B, Falcon) | Liquidation (Prospect) |
|---|---|---|
| PDF length | 25 to 28 pages | 11 pages |
| Period | year ended 31 December 2025, with 2024 comparatives | 1 January 2026 to 29 June 2026, compared with the year ended 31 December 2025 |
| Report heading | "Report on the audit of the financial statements" | "Report on the audit of the liquidated financial statements" |
| Statement of financial position title | Statement of Financial Position | Statement of Liquidation Financial Position |
| Statement order | financial position, profit or loss, cash flows, changes in equity | financial position, profit or loss, changes in equity, cash flows |
| Notes | 1 to about 28, including about 10 pages of fixed accounting policies | 1 to 10, one liquidation-basis paragraph (3.1), no policy boilerplate |
| Extra document | none | one-page Liquidator's Report on Crown letterhead (ref Crown/011/2026), 11 numbered points |

## 2. Page order of a going-concern report

1. Cover: company name, "Dubai - United Arab Emirates" (or the free zone address), "Financial statements and Independent Auditor's Report".
2. Table of contents with page ranges. Printed numbering starts at the report, so the report is pages 1 to 3 and the notes run to 26 (Demo A) or 23 (Demo B, Falcon).
3. Independent Auditor's Report, 3 pages on Crown letterhead (logo, ref number, footer with phone, email and address).
4. Statement of financial position, 2025 column left, 2024 column right, AED, with a Notes column.
5. Statement of profit or loss and other comprehensive income.
6. Statement of cash flows (indirect method).
7. Statement of changes in shareholders' equity.
8. Notes.

Each statement ends with "The accompanying notes on pages from 8 to N form an integral part of these financial statements.", "The report of the auditor's is set out on the pages 1 to 3.", the company name, and "Authorized signatory".

## 3. The auditor's report is a fixed text block

Compared page by page after OCR, the report text is 97 to 98 percent identical between the three going-concern reports, and the accounting policies note (note 4) is 98 to 100 percent identical. Only these things change:
- Company name, address, period dates, report ref (Crown/2026/000NN) and signing date.
- The legal-framework phrase in the "Other legal and regulatory requirements" section:
  - Mainland LLC: UAE Federal Law No. (32) of 2021 (as amended) or the company's Articles of Association.
  - Free zone company in Dubai Silicon Oasis (Falcon): Dubai Integrated Economic Zones Authority (DIEZA) of Dubai Silicon Oasis or the Articles of Association.
  - Liquidation in Meydan Free Zone (Prospect): the applicable provisions of the Meydan Free Zone and the Articles of Association; only three numbered points, because the "proper books of account" point is left out.
- Signer: Abdulrahman Ahmad Mohammad Sultan, Registration Number 695, for Crown Auditing L.L.C S.O.C.

## 4. Notes: fixed front, variable middle, fixed back

Fixed front (same in all three going-concern reports):
1. Legal status and business activity (incorporation date, license number and issuing authority, activities, registered office, who manages).
2. Share capital, with a shareholder table (name, nationality, % holding, capital in AED). Demo A shows a before and after table because the shareholding changed during the year.
3. Adoption of new and revised IFRS (effective this year, and issued but not yet effective).
4. Summary of significant accounting policies (about 10 pages).
5. Critical accounting judgements and key sources of estimation uncertainty.

Variable middle: one note per line of the financial statements that the client has, in statement order. The count and the order change by client:
- Demo A: PPE (6), accounts receivable with ageing (7), deposits with banks, related parties (a, b, c), advances and deposits, cash, terminal benefits, bank borrowings, trade payables with ageing, other payables, shareholder's current account, retained earnings, legal reserves, revenue, cost of revenue, G&A breakdown, finance cost, other income.
- Demo B: no PPE and no bank borrowings; has due to related parties and a legal reserve.
- Falcon: has inventories and a PPE note; no related-party note; no terminal benefits.

Fixed back:
- Fair value of financial instruments, liquidity and interest risk (with a maturity table), exchange rate risk, contingent liabilities and capital commitments, events after the reporting period, comparative figures.

So the "29 notes" in the current Financial-Agents skill does not match: the real notes run from 10 (liquidation) to about 28, depending on the client.

## 5. Facts that look rule-based (checked against the numbers in the PDFs)

- Legal reserve: 5% of net profit until it equals 50% of share capital (Demo A: 150,000 = 50% of 300,000, already full; Demo B: 41,571 added = 5% of 831,425, which matches the reserve movement from 46,524 to 88,095). The Financial-Agents skill uses 10%, which does not match.
- Corporate tax appears on the face of the profit and loss as "Current tax" and as "Corporate tax payable" inside other payables (Demo A 815,364 and Demo B 54,049). A plain 9% on profit above AED 375,000 does not reproduce these (Demo A would be 594,773, Demo B 45,943). The difference is probably adjustments for non-deductible items. I do not know the method; I need the tax workings.
- Zero shows as "-".
- Negative amounts in brackets; totals have single and double rules.
- Shareholder's current account sits inside equity (negative balance) and the note says the shareholder confirmed this.
- Management remuneration is its own line on the profit and loss for Demo A and Demo B.

## 6. The Prospect workbook (the only machine-readable template)

Sheets: Cover Page, Contents, Audit report, B. Sht, P&L, Equity, C. Flow, Accounting policies, Fixed assets (hidden), Sch. (hidden), sch2., and three hidden client-ledger sheets (pl 2025, BS 2025, pl 2026).
- The hidden ledger sheets hold the client's Tally-style profit and loss and balance sheet, with a mapping column that assigns each client ledger name to a report line (for example "Professional Fees-CA" goes to "Legal, visa and professional", all "Salary - name" lines go to "Salaries and related benefits"). That mapping column is the account-to-line rule the skill needs.
- Problems seen in the workbook (it is not a clean template):
  - It still holds another client's ledgers (a different company's name and figures) in the hidden sheets.
  - Several cells show #REF!.
  - Some cached figures differ from the signed PDF (for example the shareholder's current account opening balance is -77,130 in the workbook and 4,313 in the PDF).
  - A hidden "Fixed assets" sheet still has dates from 2023 and 2024.
- Consequence: before the workbook becomes a template, it needs cleaning, and any copy sent outside the firm must have the other client's data removed.

## 7. Liquidation pack (Prospect folder)

Signed audit PDF (11 pages), Liquidator's Report (1 page), account closure letter (Wio Bank, 25 June 2026), business license, incorporation certificate, MOA, share register, and the workbook. Liquidator's Report states: resolution date (30 May 2026), license number, activities, no assets or liabilities at liquidation, bank accounts closed, shareholder settles later claims personally, employees and creditors settled, no branches, proceedings closed, company may apply to cancel the license.

## 8. Things in the signed PDFs that a reviewer would notice (not fixed, only listed)

- Demo A: two notes are both numbered 23 (other income, and fair value of financial instruments), and the 2024 finance expense in the cash flow statement (219,634) differs from the 2024 finance expense in the profit and loss (469,903).
- Falcon: the page header of the property, plant and equipment note (PDF page 22) says "year ended December 31, 2024" while the other note pages say 2025. Read from OCR only; check on the page image.
- Items above come from OCR text and from two page images (Demo A report page and financial position). Anything not looked at as an image may be an OCR error.

## 9. What the draft generator must do (from the above)

1. Ask which report type: going concern or liquidation, and the legal regime (mainland, which free zone).
2. Take the trial balance, map each ledger name to a report line with a mapping table, and check debits equal credits and assets equal liabilities plus equity.
3. Build the four statements, then only the notes whose lines exist, in statement order, then the fixed front and back notes.
4. Insert the fixed text blocks (report, note 3, note 4, note 5, risk notes) from a library, changing only the names, dates, legal phrase and numbers.
5. Output on the Crown format: cover, contents, report, statements, notes. Leave the signature, stamp and report date for the partner.
6. List every number that did not tie, in a separate check sheet.
