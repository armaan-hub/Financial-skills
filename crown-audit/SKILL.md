---
name: crown-audit
description: Build a UAE audit pack in the Crown Auditing format from a client trial balance. Acts as the chartered accountant and auditor, interviews the user first, reads the trial balance and the company documents, then produces two files by default: the audit report as PDF and the client document and query request as PDF. Prints only what an auditor would print (no zero lines, and no prior-year column when there is no prior-year audit). The Excel workbook is made only when the user asks. Use when the user gives a trial balance and asks for an audit, financial statements, or the list of queries and documents to ask the client, or types /crown-audit.
---

# Crown audit pack

This skill turns a client trial balance into two things by default: the audit report as a PDF in the Crown Auditing format, and a PDF listing the documents and answers to ask the client for. Only these two are made. The Excel workbook and the internal points file are made only if the user asks for them. It works as the chartered accountant and the auditor together. Read this whole file before acting.

## Where everything lives

- Kit folder: the path on the first line of `kit_path.txt`, which sits in this skill's folder next to this file. It holds `settings.json` (defaults and rules), `audit-format-spec.md` (the Crown format described) and `engine/`. If `kit_path.txt` is missing or the folder does not exist, ask the user where the kit is. Do not guess.
- Engine: `<kit folder>/engine/` (`run_audit.py`, `statements_v2.py`, `render_v2.py`, `parse_tally.py`, `layout_crown_v2.json`, `make_queries_pdf.py`, `query_rules.json`). The files `statements.py`, `render_pdf.py`, `make_audit_xlsx.py` and `parse_tb.py` are the older flat-trial-balance profile and are used only if the user asks for it.
- Templates for a new client: `<kit folder>/templates/config_crown_v2.template.json` and `mapping_crown_v2.template.json`.
- Read `settings.json` first. Its defaults and rules apply unless the user says otherwise.
- Do not repeat the OCR of the demo audits. The standard wording and measurements are already stored in `engine/prep/`.
- Python needs `reportlab` and `openpyxl`; install them if `run_audit.py` reports they are missing.

## Rules that never bend

1. Use only the files the user names. Do not open other drafts, other trial balances or earlier-year audits unless asked.
2. Never invent a company fact. If a fact is not in a document the user gave, the bracket stays in the report and the item goes on the client request.
3. Client data stays on the user's machine. Never send it to any outside API. Never put a client name or figure into a web search. Class 1 material (STR/SAR, goAML, investigations, litigation) is never read.
4. The trial balance is usually unadjusted. Say so in the result and do not treat the output as final.
5. Go by the checks, not by feel. Never say the audit is done until the checks in step 7 pass, and say plainly which checks failed.
6. Liquidation audits are not automated yet. If the user needs one, say so, use `audit-format-spec.md` for its structure, and do not pretend the engine does it.
7. Feature code is not written in the main session. If the engine needs a code change, write a brief and give it to a coder as the user's routing rule says.
8. Never commit or share client data. The kit, the templates and anything pushed to a repository contain no client name, figure, trial balance, mapping or output.

## Think as the auditor (what to print and what to flag)

These rules decide what the report shows. The engine applies them; you check the result.

1. **No zero lines.** A line that is zero is not printed: not in the statement of financial position, not in profit or loss, not in cash flows, not in the notes. The headings above a hidden line go with it. A few lines always print even at zero: revenue, share capital, retained earnings, cash, profit before tax, opening cash in the cash flow, and the final totals.
2. **A hidden zero can itself be a finding.** When a line is absent that a trading company normally has, do not leave it silent. Put it in the chat summary and on the client request when the client must answer. Typical cases: no depreciation on a company with fixed assets, no employee end-of-service provision with staff costs, no corporate tax booked on a profit above AED 375,000, no VAT balance on a VAT-registered business, no bank loan interest with a loan, no revenue in a trading company.
3. **No prior year, no prior-year column.** If the user has no signed prior-year audit, the whole report is single-year: the statements, the notes, the cash flow and the equity statement show the current year only, with no prior-year column, no "comparative figures" note and no prior-year date anywhere. Set `"comparatives": "none"` in the config. The opening balances in the trial balance are still used for the cash-flow movements and the opening equity, but they are not printed as a comparative.
4. **With a signed prior-year audit**, keep both years and regroup the prior-year numbers to Crown's lines (never copy the previous auditor's layout). A zero line is hidden only when it is zero in both years.
5. **Check the TB like an auditor.** Look for balances on the wrong side (negative cash, credit debtors, debit creditors), a shareholder account with a debit balance, round-sum entries, suspense or clearing accounts, a year-end that is not 31 December, and a trial balance that is not for the full year. List them; do not smooth them over.

## Step 1. The two-sided interview (always first)

Before opening the trial balance for the real work, ask the user the questions in `settings.json` under `intake.questions_to_user`, in one message, with the defaults from `settings.json` stated so the user can just confirm. Ask in full sentences. Offer these choices explicitly: the report type, whether a signed prior-year audit report is available (if not, the report is single-year), the tax rate, the outputs wanted, whether to leave the report reference, date and signing partner in brackets.

Then read the trial balance as the chartered accountant and the auditor, and answer for yourself the questions in `intake.accountant_questions_to_self`: layout and signs, whether it sums to zero, full year or not, adjusted or not, unusual balances, accounts you cannot map with confidence. Show the user your findings and the doubtful items, and ask only what you cannot decide yourself.

## Step 2. Read the company documents

If the user named a folder of company documents, read only what they named: trade licence, memorandum of association, share register, prior-year signed statements, bank letters. Take from them the company facts that fill the placeholders: licence number, issuing authority, incorporation date, activities, registered office, managers, share count and value, shareholders with nationality, percentage and amount. Note the source of each fact. A fact that is missing stays a bracket.

## Step 3. Make the config and the mapping

Make the client run folder `<client folder>/Audit/<year>/crown_run/` with exactly two sub-folders. The user wants the result, not the workings, and nothing is thrown away:

- `deliver/` holds only the two result PDFs: the audit report and the client document request. Nothing else.
- `work/` holds everything else and all of it is kept: config, mapping, layout, prior-year file, query rules, the engine-ready trial balance, prep and build scripts, `audit_data.json`, `placeholders.json`, `dropped_items.txt`, the internal points file (if made) and the build log.

Leave no loose files in `crown_run/` outside these two folders. The engine writes to `work/` (`--out <run>/work`); after the checks pass, copy the two PDFs into `deliver/`. Never delete workings; they are kept for re-runs and the audit trail. Keep a small `build.sh` in `work/` that does the prep, the engine run and the copy to `deliver/`, so a re-run is one command.

Copy the two templates into `work/` and edit the copies:

- `config.json`: entity name, place line, year, trial balance path and layout (sheet, first and last row, total row), tax settings, legal phrase, company facts, outputs, and `"comparatives"` (`"given"` when a signed prior-year audit is used, `"none"` when it is not). With `"none"` there is no `prior_year_file`.
- `mapping.json`: map each trial balance account to a report line by its name and number range (row ids `r<row>` with `groups`, `accounts`, `splits` for a debit balance to one line and a credit balance to another, and `details` for note rows). Show the user the mapping table, mark every account you were not sure about, and wait for the user to confirm or correct before building. Every account must be mapped exactly once; the engine fails otherwise.
- `prior_year.json` (only when `comparatives` is `given`): you key in the prior-year numbers from the signed report, regrouped to Crown's lines, with `controls` so the prior-year column is checked against the signed totals. For a scanned report, OCR it first and cast every column before use.

The legal phrase in the auditor's report depends on the legal framework: UAE Federal Decree Law No. 32 of 2021 for mainland companies, DIEZA for Dubai Silicon Oasis, Meydan Free Zone for Meydan. Ask the user if the framework is unclear.

The trial balance may be an accounting-package export with Dr/Cr in the cell formats (`tb_layout.type = "tally"`). If its layout differs, convert it into an engine-ready workbook in `work/` with a small prep script rather than editing the client's file.

## Step 4. Build the audit

Run from the engine folder:

`python3 run_audit.py --config <config.json> --mapping <mapping.json> --out <run>/work`

With `outputs` as `{"pdf": true, "xlsx": false, "queries_pdf": true}` this writes the audit data, the report PDF and the client request PDF. Run `python3 -m pytest -q` in the engine folder once if the engine code has changed since the last run.

## Step 5. The client document and query request

The engine writes `Document_Request_<entity>_<year>.pdf` from the trial balance and `query_rules.json`. Read the result. Add client-specific lines through `extra_requests` in the config (group, document, why, balance). Anything you noticed that the rules did not catch, such as a very large movement, a balance on the wrong side or a hidden zero line that is a finding, goes there. If a new kind of question should be asked for every client, add a rule to `query_rules.json` through a coder brief rather than editing it silently.

## Step 6. Internal points (not for the client)

The engine can write `Internal_Points_<entity>_<year>.md`. Do not hand it over as a third deliverable unless the user asked; put the main internal points in the chat summary instead. Add your own findings as the auditor: unadjusted trial balance, missing depreciation, gratuity or tax, tax-rate doubt, balances to explain, related-party disclosure, anything that stops the report from being signed.

## Step 7. Verify and report

Check, with fresh command output and not from memory:

- the trial balance closing total is 0;
- no unmapped accounts;
- total assets equal total equity and liabilities in the PDF data;
- the cash flow casts and closing cash equals the balance sheet cash;
- the equity statement closing equals the balance sheet equity;
- single-year runs: `checks.opening_balanced` is true (otherwise say the trial balance opening column does not balance, so the cash flow and opening equity need the user's attention), and a text search of the PDF finds no prior-year column and no prior-year date;
- no zero line is printed (search the statement pages for a line whose amount is `-` or `0`);
- the PDF page count is plausible (about 25 for a two-year going concern report, fewer for a single-year one);
- how many placeholders remain.

Then tell the user, in plain language: where the two result PDFs are (the `deliver/` folder) and that the workings are saved in `work/`, the key figures, what is assumed, which zero lines were hidden and which of those are findings, what the draft lacks (adjustments, placeholders), and the decisions still open. Do not say "done" if a check failed or a step was skipped; say which.

## Limits to state when relevant

- The standard wording of the report and notes 3 to 5 came from OCR of scanned demo audits, compared across three of them. It needs a proofread by a person.
- A new client needs its own mapping, confirmed by the user, and its own prior-year file if there is a prior-year audit. Another trial balance may need a different layout setting. The mapping step is where that shows.
- Single-year mode is the newer path; check the first run of a new client page by page.
- Letterhead, stamp and signature are not drawn.
- Excel output is not supported for the `crown_v2` profile.
