#!/usr/bin/env python3
"""Write the audit as an Excel workbook from audit_data.json, the trial balance and the PDF renderer's own text.

Leaf lines are the rounded values from audit_data.json; every subtotal and total is a live formula.
The Checks sheet recomputes the statement lines from the trial balance with SUMIFS."""
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.properties import PageSetupProperties

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import make_queries_pdf as mq  # noqa: E402
import render_pdf  # noqa: E402
import statements  # noqa: E402
from parse_tb import read_tb  # noqa: E402

FONT_NAME = "Times New Roman"
WHOLE = "#,##0;(#,##0);-"
CENTS = "#,##0.00;(#,##0.00);-"
TOLERANCE = 1.5
THIN = Side(style="thin")
SHEET_NAMES = ["Cover", "TB", "Financial Position", "Profit or Loss", "Cash Flows", "Changes in Equity",
               "Notes", "Checks", "Queries", "Assumptions"]
ADJ_TOTALS = {"Total assets", "Total other payables, accruals and provisions", "Total trade payables",
              "General and administration expenses"}
FACT_BRACKETS = [
    ("license_number", "[license number]"),
    ("issuing_authority", "[issuing authority]"),
    ("incorporation_date", "[incorporation date]"),
    ("activities", "[main activities]"),
    ("registered_office", "[registered office address]"),
    ("managers", "[name of manager(s) and their role]"),
    ("share_count", "[number of shares]"),
    ("share_value", "[value]"),
]
WC_ROWS = [
    ("(Increase) / decrease in trade receivables", "(Increase)/decrease in trade receivables"),
    ("(Increase) / decrease in advances, deposits and other receivables",
     "(Increase)/decrease in advances, deposits and other receivables"),
    ("(Increase) / decrease in due from related parties", "(Increase)/decrease in due from related parties"),
    ("(Increase) / decrease in inventories", "(Increase)/decrease in inventories"),
    ("Increase / (decrease) in trade payables", "Increase/(decrease) in trade payables"),
    ("Increase / (decrease) in due to related parties", "Increase/(decrease) in due to related parties"),
    ("Increase / (decrease) in other payables, accruals and provisions",
     "Increase/(decrease) in other payables excluding corporate tax"),
]
CURRENT_ASSETS = ["Inventories", "Trade receivables", "Due from related parties",
                  "Advances, deposits and other receivables", "Cash in hand and at banks"]
R = render_pdf.R
by_label = render_pdf.by_label


def cell(ws, r, col, value, fmt=None, bold=False, italic=False, top=False, bottom=False, align=None,
         wrap=False, indent=0):
    c = ws[f"{col}{r}"]
    c.value = value
    c.font = Font(name=FONT_NAME, size=10, bold=bold, italic=italic)
    if fmt:
        c.number_format = fmt
    if top or bottom:
        c.border = Border(top=THIN if top else None, bottom=THIN if bottom else None)
    horizontal = align or ("left" if indent else None)
    if horizontal or wrap or indent:
        c.alignment = Alignment(horizontal=horizontal, vertical="top" if wrap else None,
                                wrap_text=wrap or None, indent=indent)
    return c


def year_end(cfg):
    return f"December 31, {cfg['year']}"


def heads(ws, cfg, title, date_line, columns, notes=True):
    cell(ws, 1, "A", cfg["entity_name"], bold=True)
    cell(ws, 2, "A", cfg["place_line"], bold=True)
    cell(ws, 3, "A", title, bold=True)
    cell(ws, 4, "A", date_line, bold=True)
    if notes:
        cell(ws, 6, "B", "Notes", bold=True, align="center", bottom=True)
    for col, text in columns.items():
        cell(ws, 6, col, text, bold=True, align="right", bottom=True)
        cell(ws, 7, col, "AED", align="right")


def total_row(ws, r, label, formulas, bold=True):
    cell(ws, r, "A", label, bold=bold)
    for col, f in formulas.items():
        cell(ws, r, col, f, WHOLE, bold=bold, top=True)
    return r


def sum_cols(a, b, cols=("C", "D")):
    return {col: f"=SUM({col}{a}:{col}{b})" for col in cols}


def para(ws, r, text, bold=False, italic=False, width_chars=105):
    ws.merge_cells(f"A{r}:D{r}")
    cell(ws, r, "A", text, bold=bold, italic=italic, wrap=True)
    lines = sum(max(1, -(-len(part) // width_chars)) for part in text.split("\n"))
    ws.row_dimensions[r].height = 13.5 * lines + 3
    return r + 1


class Ledger:
    def __init__(self, data, mapping):
        self.adjs = [a for a in data["checks"]["rounding_adjustments"]
                     if a["year"] == "2025" and a["total"] in ADJ_TOTALS]
        self.lines = {e["label"]: e for e in mapping["lines"]}
        self.details = {e["label"]: e for e in mapping["details"]}
        self.checks = []
        self.unchecked = []

    def basis(self, label):
        if label in self.lines:
            e = self.lines[label]
            return "key", e["key"], e["sign"]
        if label in self.details:
            e = self.details[label]
            assert len(e["accounts"]) == 1, label
            return "account", e["accounts"][0], e["sign"]
        return None

    def adj(self, label):
        return sum(a["amount"] for a in self.adjs if a["line"] == label)

    def record(self, sheet, r, label, P, basis_label):
        b = self.basis(basis_label)
        if b is None:
            self.unchecked.append((sheet, label))
            return
        kind, ref, sign = b
        self.checks.append({"sheet": sheet, "row": r, "label": label, "P": P, "kind": kind, "ref": ref,
                            "sign": sign, "adj": self.adj(label)})


def put_leaf(ws, led, r, label, note, vals, P=1, basis_label=None, check=True):
    cell(ws, r, "A", label, indent=1)
    cell(ws, r, "B", note, align="center")
    for col, v in vals.items():
        if v is not None:
            cell(ws, r, col, P * v, WHOLE)
    if check and vals.get("C") is not None:
        led.record(ws.title, r, label, P, basis_label or label)


def values(item):
    return {"C": R(item, "2025"), "D": R(item, "2024")}


def put_items(ws, led, r0, items):
    for i, item in enumerate(items):
        put_leaf(ws, led, r0 + i, item["label"], item["note"], values(item))
    return r0, r0 + len(items) - 1


def tb_mapping(tb, mapping):
    key_of, label_of, note_of = {}, {}, {}
    for e in mapping["lines"]:
        for a in statements.line_accounts(e, tb):
            key_of.setdefault(a, e["key"])
            label_of.setdefault(a, e["label"])
            note_of.setdefault(a, e.get("note", ""))
    ignored = {i["account"]: i["reason"] for i in mapping.get("ignored", [])}
    return key_of, label_of, note_of, ignored


def write_tb(ws, cfg, tb, mapping):
    key_of, label_of, note_of, ignored = tb_mapping(tb, mapping)
    cell(ws, 1, "A", cfg["entity_name"], bold=True)
    cell(ws, 2, "A", f"Trial balance, year ended {year_end(cfg)} (AED)", bold=True)
    heads_tb = ["Account", "Name", "Opening", "Closing", "Report line key", "Report line label", "Note", "Mapped"]
    for i, text in enumerate(heads_tb):
        cell(ws, 4, "ABCDEFGH"[i], text, bold=True, bottom=True, align="right" if i in (2, 3) else None)
    first = 5
    for i, acct in enumerate(sorted(tb)):
        r = first + i
        a = tb[acct]
        if acct in key_of:
            key, label = key_of[acct], label_of[acct]
        elif acct in ignored:
            key, label = "", "Not reported (zero balance)"
        else:
            key, label = "", "UNMAPPED"
        cell(ws, r, "A", acct)
        cell(ws, r, "B", a["name"])
        cell(ws, r, "C", a["open"], CENTS)
        cell(ws, r, "D", a["close"], CENTS)
        cell(ws, r, "E", key)
        cell(ws, r, "F", label)
        cell(ws, r, "G", note_of.get(acct, ""))
        cell(ws, r, "H", f'=IF(E{r}="","NO","OK")', align="center")
    last = first + len(tb) - 1
    tot = last + 1
    cell(ws, tot, "A", "Total", bold=True)
    cell(ws, tot, "C", f"=ROUND(SUM(C{first}:C{last}),2)", CENTS, bold=True, top=True)
    cell(ws, tot, "D", f"=ROUND(SUM(D{first}:D{last}),2)", CENTS, bold=True, top=True)
    return {"first": first, "last": last, "tot": tot}


def write_fp(ws, cfg, data, led):
    fp = data["statements"]["financial_position"]
    heads(ws, cfg, "Statement of Financial Position", f"As at {year_end(cfg)}", {"C": "2025", "D": "2024"})
    A, NC, CL, EQ = by_label(fp["assets"]), by_label(fp["non_current_liabilities"]), \
        by_label(fp["current_liabilities"]), by_label(fp["equity"])
    ppe = A["Property, plant and equipment"]
    cur = [A[k] for k in CURRENT_ASSETS]
    ncl = [NC["Employees' terminal benefits"], NC["Loan from shareholder"]]
    cl = [CL["Trade payables"], CL["Due to related parties"], CL["Other payables, accruals and provisions"]]
    eq = [EQ["Share capital"], EQ["Retained earnings"], EQ["Legal reserves"]]

    cell(ws, 9, "A", "Assets", bold=True)
    cell(ws, 10, "A", "Non-current assets", bold=True)
    put_leaf(ws, led, 11, ppe["label"], ppe["note"], values(ppe))
    cell(ws, 12, "A", "Current assets:", bold=True)
    c1, c2 = put_items(ws, led, 13, cur)
    tca = total_row(ws, c2 + 1, "Total current assets", sum_cols(c1, c2))
    ta = total_row(ws, tca + 1, "Total assets", {col: f"={col}11+{col}{tca}" for col in "CD"})

    cell(ws, ta + 2, "A", "Equity and liabilities", bold=True)
    r = ta + 3
    cell(ws, r, "A", "Non-current liabilities:", bold=True)
    n1, n2 = put_items(ws, led, r + 1, ncl)
    tncl = total_row(ws, n2 + 1, "Total non-current liabilities", sum_cols(n1, n2))
    r = tncl + 1
    cell(ws, r, "A", "Current liabilities:", bold=True)
    l1, l2 = put_items(ws, led, r + 1, cl)
    tcl = total_row(ws, l2 + 1, "Total current liabilities", sum_cols(l1, l2))
    r = tcl + 1
    cell(ws, r, "A", "Equity:", bold=True)
    e1, e2 = put_items(ws, led, r + 1, eq)
    teq = total_row(ws, e2 + 1, "Total equity", sum_cols(e1, e2))
    tel = total_row(ws, teq + 1, "Total equity and liabilities",
                    {col: f"={col}{teq}+{col}{tncl}+{col}{tcl}" for col in "CD"})
    ws.freeze_panes = "A8"
    return {"ta": ta, "tel": tel, "teq": teq, "cash": c2}


def write_pl(ws, cfg, data, led):
    pl = data["statements"]["profit_or_loss"]
    heads(ws, cfg, "Statement of Profit or Loss and Other Comprehensive Income",
          f"For the year ended {year_end(cfg)}", {"C": "2025"})

    def one(item):
        return {"C": R(item, "2025")}

    put_leaf(ws, led, 9, "Revenue", "18", one(pl["revenue"]), basis_label="Sales")
    put_leaf(ws, led, 10, "Cost of revenue", "19", one(pl["cost_of_revenue"]), P=-1,
             basis_label="Purchase and direct expenses")
    gp = total_row(ws, 11, "Gross profit", {"C": "=C9+C10"})
    cell(ws, 12, "A", "Operating expenses", bold=True)
    put_leaf(ws, led, 13, "Depreciation", "6", one(pl["depreciation"]), P=-1, check=False)
    put_leaf(ws, led, 14, "General and administration expenses", "20",
             one(pl["total_general_administration"]), P=-1, check=False)
    put_leaf(ws, led, 15, "Finance expense", "21", one(pl["total_finance_cost"]), P=-1, check=False)
    put_leaf(ws, led, 16, "Other income", "22", one(pl["other_income"]), basis_label="Interest income")
    pbt = total_row(ws, 17, "Profit before tax", {"C": f"=C{gp}+SUM(C13:C16)"})
    put_leaf(ws, led, 18, "Current tax", "", one(pl["current_tax"]), P=-1, check=False)
    np_ = total_row(ws, 19, "Net profit for the year", {"C": f"=C{pbt}+C18"})
    put_leaf(ws, led, 20, "Other comprehensive income / (expenses)", "", one(pl["other_comprehensive_income"]),
             check=False)
    total_row(ws, 21, "Total comprehensive income for the year", {"C": f"=C{np_}+C20"})
    ws.freeze_panes = "A8"
    return {"pbt": pbt, "np": np_}


def write_cf(ws, cfg, data, led):
    cf = data["statements"]["cash_flows"]
    adj, wc, inv, fin = by_label(cf["adjustments"]), by_label(cf["working_capital"]), \
        by_label(cf["investing"]), by_label(cf["financing"])
    heads(ws, cfg, "Statement of Cash Flows", f"For the year ended {year_end(cfg)}", {"C": "2025"}, notes=True)

    cell(ws, 9, "A", "Cash flows from operating activities:", bold=True)
    pbt = 10
    put_leaf(ws, led, pbt, "Profit before tax", "", {"C": R(cf["profit_before_tax"])}, check=False)
    cell(ws, 11, "A", "Adjustments for:")
    put_leaf(ws, led, 12, "Depreciation", "6", {"C": R(adj["Depreciation"])}, check=False)
    put_leaf(ws, led, 13, "Finance expense", "21", {"C": R(adj["Finance cost"])}, check=False)
    put_leaf(ws, led, 14, "Employees' terminal benefits", "12", {"C": R(adj["Employees' terminal benefits"])},
             check=False)
    opb = total_row(ws, 15, "Operating profit before working capital changes",
                    {"C": f"=C{pbt}+SUM(C12:C14)"})
    cell(ws, 16, "A", "(Increase)/decrease in current assets and liabilities")
    for i, (display, key) in enumerate(WC_ROWS):
        put_leaf(ws, led, 17 + i, display, "", {"C": R(wc[key])}, check=False)
    wc_last = 17 + len(WC_ROWS) - 1
    cgo = total_row(ws, wc_last + 1, "Cash generated from operating activities",
                    {"C": f"=C{opb}+SUM(C17:C{wc_last})"})
    net_a = total_row(ws, cgo + 1, "Net cash generated from operating activities (A)", {"C": f"=C{cgo}"})
    cell(ws, net_a + 2, "A", "Cash flows from investing activities", bold=True)
    r_inv = net_a + 3
    put_leaf(ws, led, r_inv, "Property, plant and equipment", "6", {"C": R(inv["Property, plant and equipment"])},
             check=False)
    net_b = total_row(ws, r_inv + 1, "Net cash generated from investing activities (B)", {"C": f"=SUM(C{r_inv}:C{r_inv})"})
    cell(ws, net_b + 1, "A", "Cash flows from financing activities:", bold=True)
    f1 = net_b + 2
    put_leaf(ws, led, f1, "Net movement in loan from shareholder", "13",
             {"C": R(fin["Net movement in loan from shareholder"])}, check=False)
    put_leaf(ws, led, f1 + 1, "Finance expense", "21", {"C": R(fin["Finance cost paid"])}, check=False)
    net_c = total_row(ws, f1 + 2, "Net cash generated from financing activities (C)", {"C": f"=SUM(C{f1}:C{f1 + 1})"})
    net_inc = total_row(ws, net_c + 1, "Net increase in cash and cash equivalents (A+B+C)",
                        {"C": f"=C{net_a}+C{net_b}+C{net_c}"})
    beg = net_inc + 1
    put_leaf(ws, led, beg, "Cash and cash equivalents, beginning of the year", "",
             {"C": R(cf["cash_at_beginning"])}, check=False)
    end = total_row(ws, beg + 1, "Cash and cash equivalents, end of the year", {"C": f"=C{beg}+C{net_inc}"})
    ws.freeze_panes = "A8"
    return {"pbt": pbt, "end": end}


def write_soce(ws, cfg, data, led):
    ce = data["statements"]["changes_in_equity"]
    heads(ws, cfg, "Statement of Changes in Shareholders' Equity", f"For the year ended {year_end(cfg)}",
          {"C": "Share capital", "D": "Retained earnings", "E": "Legal reserves", "F": "Total"}, notes=False)
    rows = [(9, "As at January, 2025", ce[0]), (10, "Net profit for the year", ce[1]),
            (11, "Transfer to legal reserve", ce[2])]
    for r, label, item in rows:
        cell(ws, r, "A", label, indent=1)
        for col, key in (("C", "share_capital"), ("D", "retained_earnings"), ("E", "legal_reserves")):
            part = item.get(key)
            if part is not None and R(part, "2025") is not None:
                cell(ws, r, col, R(part, "2025"), WHOLE)
        cell(ws, r, "F", f"=SUM(C{r}:E{r})", WHOLE)
    close = total_row(ws, 12, "Balance at December 31, 2025", {col: f"=SUM({col}9:{col}11)" for col in "CDEF"})
    ws.freeze_panes = "A8"
    return {"close": close, "np": 10}


def flow_paragraphs(std):
    items, _ = render_pdf.flow_items(std)
    paras = []
    for it in items:
        last = paras[-1] if paras else None
        if (last and not it["start"] and it["gap"] == 0 and it["bold"] == last["bold"]
                and it["italic"] == last["italic"] and abs(it["x0"] - last["x0"]) < 2):
            last["text"] += " " + it["text"]
        else:
            paras.append({"text": it["text"], "bold": it["bold"], "italic": it["italic"],
                          "start": it["start"], "x0": it["x0"]})
    return paras


def note_table(ws, led, r, num, nd, title, intro=None, after=None):
    cell(ws, r, "A", f"{num}. {title}", bold=True)
    r += 1
    if intro:
        r = para(ws, r, intro)
    first = r
    has24 = any(R(ln, "2024") is not None for ln in nd["lines"])
    for ln in nd["lines"]:
        put_leaf(ws, led, r, ln["label"], "", {"C": R(ln, "2025"), "D": R(ln, "2024")},
                 basis_label=ln["label"])
        r += 1
    last = r - 1
    if nd.get("total"):
        cols = ("C", "D") if has24 else ("C",)
        total_row(ws, r, nd["total"]["label"], {col: f"=SUM({col}{first}:{col}{last})" for col in cols})
        r += 1
    if after:
        r = para(ws, r, after)
    return r + 1


def write_notes(ws, cfg, data, led, std):
    heads(ws, cfg, f"Notes to the financial statements for the year ended {year_end(cfg)}",
          "", {"C": "2025", "D": "2024"}, notes=False)
    cell(ws, 5, "A", "Narrative is taken from the PDF renderer; figures are live formulas over the rounded leaf lines.",
         italic=True)
    N = data["notes"]
    r = 9
    cell(ws, r, "A", "1. Legal status and business activity", bold=True)
    r = para(ws, r + 1, "The wording of note 1 is built inside the PDF renderer and is not reproduced "
                        "in this workbook. See the PDF, Notes to the financial statements.")
    r += 1
    r = note_table(ws, led, r, "2", N["2"], N["2"]["title"], intro=(
        "Authorised, issued and paid-up capital; the share count, nominal value and shareholder table are "
        "in the PDF and are listed as open items on the Assumptions sheet."))

    for p in flow_paragraphs(std):
        if p["start"]:
            r += 1
            cell(ws, r, "A", p["text"], bold=True)
            r += 1
        else:
            r = para(ws, r, p["text"], bold=p["bold"], italic=p["italic"])

    after = {
        "8": "[Ageing of receivables to be provided by the client]",
        "9": "[Related party transactions for the year to be provided by the client]",
        "12": "[Movement of the provision to be provided by the client]",
        "13": "[Terms of the loan to be provided by the client]",
    }
    for num in [str(i) for i in range(6, 23)]:
        nd = N[num]
        r += 1
        if num == "6":
            cell(ws, r, "A", f"6. {render_pdf.NOTE_TITLES['6']}", bold=True)
            r += 1
            for ln in nd["lines"]:
                put_leaf(ws, led, r, ln["label"], "", {"C": R(ln, "2025"), "D": R(ln, "2024")},
                         basis_label=None, check=False)
                r += 1
            r += 1
            continue
        r = note_table(ws, led, r, num, nd, render_pdf.NOTE_TITLES[num],
                       intro=render_pdf.RELATED_PARTY_INTRO if num == "9" else None,
                       after=render_pdf.LEGAL_RESERVE_TEXT if num == "17" else after.get(num))
    for num, title, body in render_pdf.NOTES_23_28:
        r += 1
        cell(ws, r, "A", f"{num}. {title}", bold=True)
        r = para(ws, r + 1, body) + 1
    ws.freeze_panes = "A8"


def write_checks(ws, cfg, led, refs, tb_refs):
    cell(ws, 1, "A", "Checks", bold=True)
    cell(ws, 2, "A", "Overall", bold=True)
    summary = [
        ("Total assets less total equity and liabilities",
         f"='Financial Position'!C{refs['fp']['ta']}-'Financial Position'!C{refs['fp']['tel']}"),
        ("Trial balance closing balances (must be zero)", f"=TB!D{tb_refs['tot']}"),
        ("Trial balance opening balances (must be zero)", f"=TB!C{tb_refs['tot']}"),
        ("Cash flow closing cash less balance sheet cash",
         f"='Cash Flows'!C{refs['cf']['end']}-'Financial Position'!C{refs['fp']['cash']}"),
        ("Equity statement closing total less balance sheet equity",
         f"='Changes in Equity'!F{refs['soce']['close']}-'Financial Position'!C{refs['fp']['teq']}"),
        ("Net profit: equity statement less profit or loss",
         f"='Changes in Equity'!D{refs['soce']['np']}-'Profit or Loss'!C{refs['pl']['np']}"),
        ("Profit before tax: cash flow less profit or loss",
         f"='Cash Flows'!C{refs['cf']['pbt']}-'Profit or Loss'!C{refs['pl']['pbt']}"),
    ]
    for col, text in zip("ABC", ["Summary check", "Difference", "Status"]):
        cell(ws, 4, col, text, bold=True, bottom=True, align="right" if col == "B" else None)
    for i, (label, f) in enumerate(summary):
        r = 5 + i
        cell(ws, r, "A", label)
        cell(ws, r, "B", f, CENTS)
        cell(ws, r, "C", f'=IF(ABS(B{r})<0.005,"OK","DIFF")', align="center")
    summary_last = 5 + len(summary) - 1

    start = summary_last + 3
    cell(ws, start - 1, "A", "Line by line: statement value against the trial balance (sign applied; footing "
                             "adjustments from audit_data.json, rounding to whole AED)", bold=True)
    heads_line = ["Line", "TB key or account", "Shown sign", "TB sign", "TB closing sum", "Footing adj",
                  "Statement value", "Expected whole AED", "Difference", "Status"]
    for i, text in enumerate(heads_line):
        cell(ws, start, "ABCDEFGHIJ"[i], text, bold=True, bottom=True, align="right" if i else None)
    rng_d = f"TB!$D${tb_refs['first']}:$D${tb_refs['last']}"
    rng_e = f"TB!$E${tb_refs['first']}:$E${tb_refs['last']}"
    rng_a = f"TB!$A${tb_refs['first']}:$A${tb_refs['last']}"
    r = start + 1
    for c in led.checks:
        crit = rng_e if c["kind"] == "key" else rng_a
        cell(ws, r, "A", f"{c['sheet']}: {c['label']}")
        cell(ws, r, "B", c["ref"])
        cell(ws, r, "C", c["P"], "0")
        cell(ws, r, "D", c["sign"], "0")
        cell(ws, r, "E", f"=SUMIFS({rng_d},{crit},$B{r})", CENTS)
        cell(ws, r, "F", c["adj"], WHOLE)
        cell(ws, r, "G", f"='{c['sheet']}'!C{c['row']}", WHOLE)
        cell(ws, r, "H", f"=ROUND(E{r}*D{r},0)+F{r}", WHOLE)
        cell(ws, r, "I", f"=ROUND(G{r}-C{r}*H{r},2)", CENTS)
        cell(ws, r, "J", f'=IF(ABS(I{r})<{TOLERANCE},"OK","DIFF")', align="center")
        r += 1
    last = r - 1
    cell(ws, 2, "B", f'=IF(COUNTIF(C5:C{summary_last},"DIFF")+COUNTIF(J{start + 1}:J{last},"DIFF")=0,'
                     f'"ALL CHECKS OK","CHECK FAILED")', bold=True)

    r += 1
    cell(ws, r, "A", "Not checked line by line (no single trial balance account: derived in the engine, "
                     "or an aggregate of checked lines)", bold=True)
    r += 1
    for sheet, label in led.unchecked:
        cell(ws, r, "A", f"{sheet}: {label}")
        r += 1
    cell(ws, r + 1, "A", "2024 figures are not checked line by line; the 2024 column is the trial balance "
                         "opening balance and the statements were produced by the engine.", italic=True)
    ws.freeze_panes = "A5"


def write_queries(ws, cfg, tb, led_rows):
    cell(ws, 1, "A", "Document and information request", bold=True)
    cell(ws, 2, "A", f"Client: {cfg['entity_name']}; year ended {year_end(cfg)}", bold=True)
    for col, text in zip("ABCDEF", ["No.", "Group", "Document or information requested", "Why we need it",
                                    "Balance AED", "Received"]):
        cell(ws, 4, col, text, bold=True, bottom=True, align="right" if col == "E" else None)
    r = 5
    n = 0
    for row in led_rows:
        n += 1
        cell(ws, r, "A", n, "0", align="center")
        cell(ws, r, "B", row["group"], wrap=True)
        cell(ws, r, "C", row["document"], wrap=True)
        cell(ws, r, "D", row["why"], wrap=True)
        cell(ws, r, "E", row["balance"], CENTS)
        r += 1
    ws.freeze_panes = "A5"


def write_assumptions(ws, cfg, cfg_name, mapping_name, placeholders, tb_path):
    cell(ws, 1, "A", "Assumptions, settings and open items", bold=True)
    cell(ws, 3, "A", "Settings", bold=True)
    for col, text in zip("ABC", ["Item", "Value", "Source"]):
        cell(ws, 4, col, text, bold=True, bottom=True)
    tax, legal = cfg["tax"], cfg["legal_reserve"]
    settings = [
        ("Entity", cfg["entity_name"], cfg_name),
        ("Place line", cfg["place_line"], cfg_name),
        ("Year end", year_end(cfg), cfg_name),
        ("Currency", cfg["currency"], cfg_name),
        ("Corporate tax rate", tax["rate"], cfg_name),
        ("Corporate tax free amount (AED)", tax["free_amount"], cfg_name),
        ("Legal reserve rate (share of net profit)", legal["rate"], cfg_name),
        ("Legal reserve cap (share of share capital)", legal["cap_of_capital"], cfg_name),
        ("Legal framework", cfg["legal_framework_phrase"], cfg_name),
        ("Report reference", cfg["report_ref"] or "[ref no.]", cfg_name),
        ("Report date", cfg["report_date"] or "[date]", cfg_name),
    ]
    r = 5
    for label, value, source in settings:
        fmt = "0.0%" if isinstance(value, float) and value < 1 else WHOLE if isinstance(value, int) else None
        cell(ws, r, "A", label)
        cell(ws, r, "B", value, fmt, align="left")
        cell(ws, r, "C", source)
        r += 1
    facts = cfg["company_facts"]
    for key, bracket in FACT_BRACKETS:
        cell(ws, r, "A", f"Company fact: {key.replace('_', ' ')}")
        cell(ws, r, "B", facts.get(key) or bracket)
        cell(ws, r, "C", f"{cfg_name} company_facts; {'given' if facts.get(key) else 'open, placeholder used'}")
        r += 1
    if not facts.get("shareholders"):
        cell(ws, r, "A", "Shareholders")
        cell(ws, r, "B", "[Shareholder name], [Nationality], [%], [amount]")
        cell(ws, r, "C", f"{cfg_name} company_facts.shareholders is empty")
        r += 1

    r += 1
    cell(ws, r, "A", "Open items (placeholders still in the documents)", bold=True)
    r += 1
    for col, text in zip("ABC", ["Placeholder text", "Page", "Why open"]):
        cell(ws, r, col, text, bold=True, bottom=True)
    r += 1
    for ph in placeholders:
        cell(ws, r, "A", ph["text"], wrap=True)
        cell(ws, r, "B", ph["page"], "0", align="left")
        cell(ws, r, "C", ph["why"], wrap=True)
        r += 1

    r += 1
    cell(ws, r, "A", "Basis of this workbook", bold=True)
    notes = [
        f"Trial balance read from {tb_path} with {cfg_name}.",
        f"Account mapping: {mapping_name}.",
        "Statement leaf lines are the rounded values from audit_data.json; subtotals and totals are formulas.",
        "2024 comparatives appear in the statement of financial position only (prior_year_pl is false).",
        "Current tax is taken from the engine, not recomputed; the tax rate and free amount above are shown for reference.",
    ]
    for text in notes:
        r += 1
        cell(ws, r, "A", text)


def write_cover(ws, cfg, placeholders, checks_cell):
    cell(ws, 1, "A", cfg["entity_name"], bold=True)
    cell(ws, 2, "A", f"Audit of the financial statements for the year ended {year_end(cfg)}", bold=True)
    rows = [("Status", "DRAFT"), ("Currency", cfg["currency"]),
            ("Period", f"Year ended {year_end(cfg)}"),
            ("Comparatives", "December 31, 2024 (statement of financial position and notes)")]
    r = 4
    for label, value in rows:
        cell(ws, r, "A", label, bold=True)
        cell(ws, r, "B", value)
        r += 1
    cell(ws, r, "A", "Checks", bold=True)
    cell(ws, r, "B", f"={checks_cell}", bold=True)
    r += 2
    cell(ws, r, "A", "Sheets", bold=True)
    purpose = {
        "Cover": "This page",
        "TB": "Trial balance with report line mapping and the closing total (must be zero)",
        "Financial Position": "Statement of financial position, 2025 and 2024",
        "Profit or Loss": "Statement of profit or loss and other comprehensive income, 2025",
        "Cash Flows": "Statement of cash flows, 2025",
        "Changes in Equity": "Statement of changes in shareholders' equity, 2025",
        "Notes": "Notes to the financial statements (tables and narrative from the PDF renderer)",
        "Checks": "Live checks: balance sheet, trial balance, cash, equity and line-by-line reconciliation",
        "Queries": "Client document and information request",
        "Assumptions": "Settings, company facts, open items and basis of preparation",
    }
    for name in SHEET_NAMES:
        r += 1
        cell(ws, r, "A", name, indent=1)
        cell(ws, r, "B", purpose[name])
    r += 2
    cell(ws, r, "A", "Settings used", bold=True)
    tax, legal = cfg["tax"], cfg["legal_reserve"]
    settings = [
        ("Tax rate", f"{tax['rate'] * 100:g}% on profit above the free amount"),
        ("Tax free amount (AED)", f"{tax['free_amount']:,}"),
        ("Legal reserve", f"{legal['rate'] * 100:g}% of net profit until it reaches "
                          f"{legal['cap_of_capital'] * 100:g}% of share capital"),
        ("Rounding rule", "Each statement line is rounded to whole AED, then totals are formulas over the "
                          "rounded lines. Footing adjustments are listed in audit_data.json and in Checks."),
    ]
    for label, value in settings:
        r += 1
        cell(ws, r, "A", label, indent=1)
        cell(ws, r, "B", value)
    r += 2
    cell(ws, r, "A", f"Open placeholders: {len(placeholders)}", bold=True)
    for ph in placeholders:
        r += 1
        cell(ws, r, "A", ph["text"], indent=1)
        cell(ws, r, "B", f"Page {ph['page']}: {ph['why']}")


def finish(ws, widths, fit=True):
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def load_inputs(config_path, mapping_path, out_dir):
    cfg_path = Path(config_path).resolve()
    cfg = statements.load_json(cfg_path)
    mapping = statements.load_json(mapping_path)
    out = Path(out_dir)
    data = statements.load_json(out / "audit_data.json")
    placeholders = statements.load_json(out / "placeholders.json")
    tb_path = Path(cfg["tb_path"])
    if not tb_path.is_absolute():
        tb_path = cfg_path.parent / tb_path
    tb = read_tb(tb_path, cfg["tb_layout"])
    return cfg_path, cfg, mapping, data, placeholders, tb, tb_path


def main(config_path, mapping_path, out_dir):
    cfg_path, cfg, mapping, data, placeholders, tb, tb_path = load_inputs(config_path, mapping_path, out_dir)
    out = Path(out_dir)
    stem = f"{cfg['entity_short'].replace(' ', '')}_{cfg['year']}"
    out_path = out / f"Audit_{stem}.xlsx"

    wb = Workbook()
    wb.remove(wb.active)
    ws = {name: wb.create_sheet(name) for name in SHEET_NAMES}
    led = Ledger(data, mapping)
    std = statements.load_json(HERE / "prep" / "std_text.json")

    tb_refs = write_tb(ws["TB"], cfg, tb, mapping)
    fp = write_fp(ws["Financial Position"], cfg, data, led)
    pl = write_pl(ws["Profit or Loss"], cfg, data, led)
    cf = write_cf(ws["Cash Flows"], cfg, data, led)
    soce = write_soce(ws["Changes in Equity"], cfg, data, led)
    write_notes(ws["Notes"], cfg, data, led, std)
    refs = {"fp": fp, "pl": pl, "cf": cf, "soce": soce}
    write_checks(ws["Checks"], cfg, led, refs, tb_refs)
    write_queries(ws["Queries"], cfg, tb, mq.select_rules(tb, mq.load_rules(),
                                                          {"prior_year_pl": cfg.get("prior_year_pl", False)}))
    write_assumptions(ws["Assumptions"], cfg, cfg_path.name, Path(mapping_path).name, placeholders, tb_path)
    write_cover(ws["Cover"], cfg, placeholders, "Checks!B2")

    widths = {
        "Cover": {"A": 30, "B": 90},
        "TB": {"A": 10, "B": 40, "C": 16, "D": 16, "E": 18, "F": 40, "G": 8, "H": 10},
        "Financial Position": {"A": 52, "B": 8, "C": 16, "D": 16},
        "Profit or Loss": {"A": 52, "B": 8, "C": 16},
        "Cash Flows": {"A": 60, "B": 8, "C": 16},
        "Changes in Equity": {"A": 34, "B": 4, "C": 18, "D": 18, "E": 18, "F": 18},
        "Notes": {"A": 62, "B": 6, "C": 16, "D": 16},
        "Checks": {"A": 60, "B": 20, "C": 14, "D": 10, "E": 18, "F": 14, "G": 18, "H": 18, "I": 14, "J": 10},
        "Queries": {"A": 6, "B": 26, "C": 60, "D": 52, "E": 16, "F": 10},
        "Assumptions": {"A": 52, "B": 50, "C": 60},
    }
    for name in SHEET_NAMES:
        finish(ws[name], widths.get(name, {}))
    ws["TB"].freeze_panes = "A5"
    ws["Cover"].freeze_panes = None

    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.save(out_path)
    return f"{out_path} ({len(led.checks)} lines checked against the TB, {len(led.unchecked)} not checked line by line)"


if __name__ == "__main__":
    cfg_arg, map_arg, out_arg = sys.argv[1:4]
    print(main(cfg_arg, map_arg, out_arg))
