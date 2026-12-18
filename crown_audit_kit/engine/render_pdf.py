#!/usr/bin/env python3
"""Render an audit draft (financial statements and notes) as an A4 PDF from audit_data.json and config.json."""
import json
import os
import re

from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))

PAGE_W, PAGE_H = 595.28, 841.89
SIZE = 9.3
ASCENT = 0.72 * SIZE
LEAD = 12.0
REG, BOLD, ITALIC = "Times-Roman", "Times-Bold", "Times-Italic"
DESCENDER = 0.217
RULE_GAP = 3.0
RIGHT = 547.5
PAGE_NO_TOP = 735.8
BODY_TOP = 170.0
BODY_LAST_TOP = 715.7
CONT_TOP = 164.0
HEAD_ABOVE, HEAD_BELOW = 18.0, 10.0

ENTITY = PLACE = YEAR_END = REF = SIGN_DATE = LEGAL = CURRENCY = ""
FACTS = {}

PH_RE = re.compile(r"\[[^\]]*\]")

NOTE_TITLES = {
    "6": "Property, plant & equipment",
    "7": "Inventories",
    "8": "Accounts receivables",
    "9": "Related party transactions",
    "10": "Advances, deposits and other receivables",
    "11": "Cash in hand and at banks",
    "12": "Employees' terminal benefits",
    "13": "Loan from shareholder",
    "14": "Trade payables",
    "15": "Other payables, accruals & provisions",
    "16": "Retained earnings",
    "17": "Legal reserves",
    "18": "Revenue",
    "19": "Cost of revenue",
    "20": "General and administration expenses",
    "21": "Finance cost",
    "22": "Other income",
}

RELATED_PARTY_INTRO = (
    "The company enters into transactions with companies and entities that fall within the definition "
    "of a related party as contained in International Accounting Standard (IAS) 24 Related Party "
    "Disclosures. Related parties comprise companies and entities under common ownership and/or common "
    "management and control, their shareholders and key management personnel. The shareholders and "
    "management decide on the terms and conditions of the transactions and services received from/rendered "
    "to related parties as well as on the other charges."
)

LEGAL_RESERVE_TEXT = (
    "In accordance with the UAE Federal Decree Law No. (32) of 2021, 5% of the net profit of the Company "
    "has been transferred to a non-distributable reserve. Transfers to this reserve are required to be made "
    "until such time as it equals at least 50% of the share capital of the Company."
)

NOTES_23_28 = [
    ("23", "Fair value of financial instruments",
     "The company's financial instruments are accounted for under the historical cost convention. Fair value "
     "represents the amount at which an asset could be exchanged or a liability settled between knowledgeable, "
     "willing parties in an arm's length transaction, therefore, differences can arise between values under the "
     "historical cost method and fair value estimates. The fair value of the company's financial instruments is "
     "not materially different from the carrying value at 31st December, 2025."),
    ("24", "Liquidity and interest risk",
     "The Company aims to maintain adequate cash and bank balances to meet its operating commitments. In "
     "addition, the Company has an arrangement to settle its liabilities and obligations on a timely basis in "
     "order to ensure that the Company has sufficient liquidity to meet its operating requirements."),
    ("25", "Exchange rate risk",
     "Since the main underlying currencies of the financial instruments, other assets,other liabilities and "
     "transactions including cost of sales and sales are in U.A.E. Dirhams, the company is not exposed to a "
     "significant exchange rate risk."),
    ("26", "Contingent liability and capital commitments",
     "[Contingent liabilities and capital commitments to be confirmed by management]"),
    ("27", "Events after the reporting period",
     "There are no significant events after the reporting period, which affect the financial statements or "
     "disclosures."),
    ("28", "Comparative figures",
     "Certain figures for the previous year ended December 31, 2024 have been regrouped/reclassified to confirm "
     "with the presentation made during the current year."),
]

TEXT_FIXES = [
    ("shareholders! equity", "shareholders\u2019 equity"),
    ("\u2122~ its", "its"),
    (" Bs li,", ""),
]

NOTE_HEADS = {
    "3": "Adoption of New and Revised International Financial Reporting Standards (IFRS) & Interpretations",
    "4": "Summary of significant accounting policies",
    "5": "Critical accounting judgements and key sources of estimation uncertainty",
}


def configure(cfg):
    global ENTITY, PLACE, YEAR_END, REF, SIGN_DATE, LEGAL, CURRENCY, FACTS
    ENTITY = cfg["entity_name"]
    PLACE = cfg["place_line"]
    YEAR_END = f"December 31, {cfg['year']}"
    REF = cfg["report_ref"] or "Crown/2026/[ref no.]"
    SIGN_DATE = cfg["report_date"] or "[date]"
    LEGAL = cfg["legal_framework_phrase"]
    CURRENCY = cfg["currency"]
    FACTS = cfg["company_facts"]


def fact(key, bracket):
    return FACTS.get(key) or bracket


def base(top):
    return PAGE_H - top - ASCENT


def rule_under(top):
    return top + ASCENT + DESCENDER * SIZE + RULE_GAP


def fmt(v):
    if v is None:
        return "-"
    v = int(round(v))
    if v == 0:
        return "-"
    s = f"{abs(v):,}"
    return f"({s})" if v < 0 else s


def neg(v):
    return None if v is None else -v


def R(item, yr="2025"):
    if not item:
        return None
    return (item.get("rounded") or {}).get(yr)


def sum_r(items, yr="2025"):
    return sum((R(i, yr) or 0) for i in items)


def by_label(items):
    return {i["label"]: i for i in items}


def why(ph):
    p = ph.lower()
    if "ref no" in p:
        return "Reference number is not in the source files; Crown to assign"
    if "signing" in p or p == "[date]":
        return "Signing date is not in the source files; set at signing"
    if "to be" in p:
        return "Client or management information is not in the trial balance; to be provided"
    if "shares" in p or p == "[value]":
        return "Share count and nominal value are not in the trial balance; take from the articles or licence"
    if "shareholder" in p or "nationality" in p or p in ("[%]", "[amount]"):
        return "Shareholder details are not in the trial balance; take from the share register"
    return "Company fact is not in the trial balance; take from the trade licence or the client"


def wrap(s, width, font):
    lines, cur = [], []
    for w in s.split():
        trial = cur + [w]
        if cur and stringWidth(" ".join(trial), font, SIZE) > width:
            lines.append(cur)
            cur = [w]
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def draw_words(c, words, x0, x1, y, font, justify):
    if not justify or len(words) < 2:
        c.drawString(x0, y, " ".join(words))
        return
    widths = [stringWidth(w, font, SIZE) for w in words]
    gap = (x1 - x0 - sum(widths)) / (len(words) - 1)
    x = x0
    for w, wd in zip(words, widths):
        c.drawString(x, y, w)
        x += wd + gap


class Doc:
    def __init__(self, path):
        self.c = canvas.Canvas(path, pagesize=(PAGE_W, PAGE_H))
        self.c.setTitle(f"{ENTITY} - Audit Report, {YEAR_END} (DRAFT)")
        self.page = 1
        self.placeholders = []
        self.notes_last = None

    def record(self, s):
        for m in PH_RE.finditer(s):
            self.placeholders.append({"text": m.group(0), "page": self.page, "why": why(m.group(0))})

    def text(self, x, top, s, bold=False, align="left"):
        font = BOLD if bold else REG
        w = stringWidth(s, font, SIZE)
        if align == "right":
            x -= w
        elif align == "center":
            x -= w / 2
        self.c.setFont(font, SIZE)
        self.c.drawString(x, base(top), s)
        self.record(s)

    def rule(self, x0, x1, top, width=0.5):
        self.c.setLineWidth(width)
        self.c.line(x0, PAGE_H - top, x1, PAGE_H - top)

    def para(self, x0, x1, top, s, bold=False, justify=True):
        font = BOLD if bold else REG
        self.record(s)
        self.c.setFont(font, SIZE)
        n = 0
        for seg in s.split("\n"):
            lines = wrap(seg, x1 - x0, font)
            for i, words in enumerate(lines):
                draw_words(self.c, words, x0, x1, base(top + n * LEAD), font,
                           justify and i < len(lines) - 1)
                self.c.setFont(font, SIZE)
                n += 1
        return n

    def newpage(self):
        self.c.showPage()
        self.page += 1

    def page_number(self, n):
        self.text(297, PAGE_NO_TOP, str(n), align="center")


def srow(d, top, label=None, note=None, vals=None, bold=False, rule=None, cols=(481, 545.5), x_rule=(425, 545.5),
         label_bold=None):
    total_row = rule in ("sub", "total")
    if label:
        if label_bold is None:
            label_bold = bold or total_row
        d.text(77, top, label, bold=label_bold)
    if note:
        d.text(350, top, note, align="center")
    if vals is not None:
        for x, v in zip(cols, vals):
            d.text(x, top, fmt(v), align="right", bold=total_row)
    if rule:
        d.rule(x_rule[0], x_rule[1], top - 2.6)
    if rule == "total":
        d.rule(x_rule[0], x_rule[1], top + 8.2)
        d.rule(x_rule[0], x_rule[1], top + 9.7)


def stmt_header(d, title, date_line, tops):
    d.text(77, tops[0], ENTITY, bold=True)
    d.text(77, tops[1], PLACE, bold=True)
    d.text(77, tops[2], title, bold=True)
    d.text(77, tops[3], date_line, bold=True)


def stmt_footer(d, tops, n_last):
    d.text(77, tops[0], f"The accompanying notes on pages from 8 to {n_last} form an integral part of these "
                        "financial statements.", bold=True)
    d.text(77, tops[1], "The report of the auditor's is set out on the pages 1 to 3.", bold=True)
    d.text(77, tops[2], ENTITY, bold=True)
    d.text(77, tops[3], "Authorized signatory", bold=True)


def col_heads(d, date_top, aed_top, notes=True):
    d.rule(77, 546, rule_under(date_top), 1.2)
    head_top = rule_under(date_top) + 2.0
    if notes:
        d.text(341, head_top, "Notes")
    d.text(481, head_top, "2025", align="right")
    d.text(545.5, head_top, "2024", align="right")
    d.text(481, aed_top, "AED", align="right")
    d.text(545.5, aed_top, "AED", align="right")


def page_cover(d, geom):
    texts = [ENTITY, "DUBAI - UNITED ARAB EMIRATES", "FINANCIAL STATEMENTS AND",
             "INDEPENDENT AUDITOR'S REPORT", f"FOR THE YEAR ENDED {YEAR_END.upper()}"]
    for ln, t in zip(geom["1"], texts):
        d.text(ln["words"][0]["x0"], ln["y"], t, bold=True)
    d.placeholders.append({"text": PLACE, "page": d.page,
                           "why": "Assumed place line under the entity name; not in the trial balance, confirm"})


def page_toc(d, geom, n_last):
    L = geom["2"]

    def centre(ln):
        ws = [w for w in ln["words"] if w["t"] != "|"]
        return (ws[0]["x0"] + ws[-1]["x1"]) / 2

    d.text(centre(L[0]), L[0]["y"], ENTITY, bold=True, align="center")
    d.text(centre(L[1]), L[1]["y"], PLACE, bold=True, align="center")
    d.text(centre(L[2]), L[2]["y"], f"As at {YEAR_END}", bold=True, align="center")
    d.text(centre(L[3]), L[3]["y"], "Table of contents", align="center")
    pages_x = next(w["x0"] for w in L[4]["words"] if w["t"] == "Pages")
    d.text(pages_x, L[4]["y"], "Pages")
    rows = [
        (5, "Independent Auditors' Report", "1 - 3"),
        (6, "Statement of financial position", "4"),
        (7, "Statement of profit or loss and other comprehensive income", "5"),
        (8, "Statement of cash flows", "6"),
        (9, "Statement of changes in shareholders' equity", "7"),
        (10, "Notes to the financial statements", f"8 - {n_last}"),
    ]
    for idx, label, pages in rows:
        d.text(L[idx]["words"][0]["x0"], L[idx]["y"], label)
        d.text(464.5, L[idx]["y"], pages)


def report_text(s):
    for a, b in TEXT_FIXES:
        s = s.replace(a, b)
    s = re.sub(r"\s*~\s*$", "", s)
    s = s.replace("{REF}", REF).replace("{ENTITY}", ENTITY).replace("{LEGAL}", LEGAL)
    s = s.replace(" May 18, 2026", "\n" + SIGN_DATE)
    if s.startswith("The Shareholder"):
        s = "The Shareholder\n" + ENTITY + "\n" + PLACE
    return s


def page_report(d, items, n):
    for it in items:
        if it["text"].strip() == "_ 4":
            continue
        s = report_text(it["text"])
        shareholder = it["text"].startswith("The Shareholder")
        d.para(it["x0"], RIGHT, it["y"], s, bold=it["bold"] or shareholder)
    d.page_number(n)


def page_fp(d, data):
    fp = data["statements"]["financial_position"]
    A = by_label(fp["assets"])
    NC = by_label(fp["non_current_liabilities"])
    CL = by_label(fp["current_liabilities"])
    EQ = by_label(fp["equity"])
    stmt_header(d, "Statement of Financial Position", f"As at {YEAR_END}", (114.7, 126.7, 146.2, 157.0))
    col_heads(d, 157.0, 180.7)

    cur = [A["Inventories"], A["Trade receivables"], A["Due from related parties"],
           A["Advances, deposits and other receivables"], A["Cash in hand and at banks"]]
    ncl = [NC["Employees' terminal benefits"], NC["Loan from shareholder"]]
    cl = [CL["Trade payables"], CL["Due to related parties"], CL["Other payables, accruals and provisions"]]
    eq = [EQ["Share capital"], EQ["Retained earnings"], EQ["Legal reserves"]]
    ppe = A["Property, plant and equipment"]

    def v(item):
        return (R(item, "2025"), R(item, "2024"))

    def vs(items):
        return (sum_r(items, "2025"), sum_r(items, "2024"))

    srow(d, 194.9, "Assets", bold=True)
    srow(d, 214.8, "Non-current assets", bold=True)
    srow(d, 224.6, ppe["label"], ppe["note"], v(ppe))
    srow(d, 253.0, "Current assets:", bold=True)
    for top, item in zip([269.3, 281.2, 293.1, 305.0, 316.9], cur):
        srow(d, top, item["label"], item["note"], v(item))
    srow(d, 328.8, vals=vs(cur), rule="sub")
    srow(d, 352.3, "Total Assets", vals=v(fp["total_assets"]), rule="total")

    srow(d, 372.2, "Equity and Liabilities", bold=True)
    srow(d, 397.7, "Non current Liabilities:", bold=True)
    srow(d, 413.8, ncl[0]["label"], ncl[0]["note"], v(ncl[0]))
    srow(d, 425.5, ncl[1]["label"], ncl[1]["note"], v(ncl[1]))
    srow(d, 437.0, vals=vs(ncl), rule="sub")
    srow(d, 455.3, "Current Liabilities:", bold=True)
    for top, item in zip([471.4, 483.1, 494.9], cl):
        srow(d, top, item["label"], item["note"], v(item))
    srow(d, 507.4, vals=vs(cl), rule="sub")
    srow(d, 529.4, "Equity:", bold=True)
    for top, item in zip([546.2, 558.0, 569.8], eq):
        srow(d, top, item["label"], item["note"], v(item))
    srow(d, 581.8, vals=vs(eq), rule="sub")
    srow(d, 611.5, "Total Equity and Liabilities", vals=v(fp["total_equity_and_liabilities"]), rule="total")

    stmt_footer(d, (640.1, 653.3, 676.6, 713.0), d.notes_last)
    d.page_number(4)


def page_pl(d, data, n_last):
    pl = data["statements"]["profit_or_loss"]
    stmt_header(d, "Statement of Profit or Loss and Other Comprehensive Income",
                f"For the year ended {YEAR_END}", (113.8, 126.2, 149.3, 161.3))
    col_heads(d, 161.3, 185.8)

    def v(item, sign=1):
        return (None if item is None else sign * R(item, "2025"), None)

    srow(d, 213.4, "Revenue", "18", v(pl["revenue"]))
    srow(d, 232.3, "Cost of revenue", "19", v(pl["cost_of_revenue"], -1))
    srow(d, 260.4, "Gross profit", vals=v(pl["gross_profit"]), rule="sub", label_bold=False)
    srow(d, 285.6, "Operating Expenses")
    srow(d, 308.2, "Depreciation", "6", v(pl["depreciation"], -1))
    srow(d, 320.2, "General and administration expenses", "20", v(pl["total_general_administration"], -1))
    srow(d, 331.7, "Finance Expense", "21", v(pl["total_finance_cost"], -1))
    srow(d, 343.4, "Other Income", "22", v(pl["other_income"]))
    srow(d, 366.6, "Profit before tax", vals=v(pl["profit_before_tax"]), rule="sub")
    srow(d, 390.2, "Current Tax", vals=v(pl["current_tax"]))
    srow(d, 414.2, "Net profit for the year", vals=v(pl["net_profit"]), rule="sub")
    srow(d, 438.4, "Other comprehensive income / (expenses)", vals=v(pl["other_comprehensive_income"]))
    srow(d, 462.2, "Total Comprehensive Income for the year", vals=v(pl["total_comprehensive_income"]), rule="total")

    stmt_footer(d, (532.8, 544.6, 637.4, 698.9), n_last)
    d.page_number(5)


def page_cf(d, data, n_last):
    cf = data["statements"]["cash_flows"]
    adj = by_label(cf["adjustments"])
    wc = by_label(cf["working_capital"])
    inv = by_label(cf["investing"])
    fin = by_label(cf["financing"])
    stmt_header(d, "Statement of Cash Flows", f"For the year ended {YEAR_END}", (114.2, 126.5, 149.8, 161.0))
    col_heads(d, 161.0, 183.8, notes=False)

    def v(item):
        return (R(item, "2025"), None)

    srow(d, 198.0, "Cash flows from operating activities:", bold=True)
    srow(d, 215.8, "Profit before tax", vals=v(cf["profit_before_tax"]))
    srow(d, 229.9, "Adjustments for:")
    srow(d, 239.3, "Depreciation", vals=v(adj["Depreciation"]))
    srow(d, 250.6, "Finance expense", vals=v(adj["Finance cost"]))
    srow(d, 261.1, "Employees' terminal benefits", vals=v(adj["Employees' terminal benefits"]))
    srow(d, 283.6, "Operating profit before working capital changes",
         vals=v(cf["operating_profit_before_working_capital"]), rule="sub")
    srow(d, 307.4, "(Increase)/decrease in current assets and liabilities")
    wc_rows = [
        (317.7, "(Increase)/decrease in trade receivables", "(Increase) / decrease in trade receivables"),
        (329.5, "(Increase)/decrease in advances, deposits and other receivables",
         "(Increase) / decrease in advances, deposits and other receivables"),
        (341.3, "(Increase)/decrease in due from related parties",
         "(Increase) / decrease in due from related parties"),
        (353.1, "(Increase)/decrease in inventories", "(Increase) / decrease in inventories"),
        (364.9, "Increase/(decrease) in trade payables", "Increase / (decrease) in trade payables"),
        (376.7, "Increase/(decrease) in due to related parties", "Increase / (decrease) in due to related parties"),
        (388.5, "Increase/(decrease) in other payables excluding corporate tax",
         "Increase / (decrease) in other payables, accruals and provisions"),
    ]
    for top, key, label in wc_rows:
        srow(d, top, label, vals=v(wc[key]))
    srow(d, 407.9, "Cash generated from operating activities", vals=v(cf["cash_generated_from_operations"]),
         rule="sub")
    srow(d, 428.1, "Net cash generated from operating activities (A)", vals=v(cf["net_cash_from_operating"]),
         rule="sub")
    srow(d, 453.3, "Cash flow from Investing activities", bold=True)
    srow(d, 471.0, "Property, plant, and equipment", vals=v(inv["Property, plant and equipment"]))
    srow(d, 499.1, "Net cash generated from investing activities (B)", vals=v(cf["net_cash_from_investing"]),
         rule="sub")
    srow(d, 523.8, "Cash flows from financing activities:", bold=True)
    srow(d, 540.9, "Net movement in loan from shareholder",
         vals=v(fin["Net movement in loan from shareholder"]))
    srow(d, 553.6, "Finance expense", vals=v(fin["Finance cost paid"]))
    srow(d, 577.4, "Net cash generated from financing activities (C)", vals=v(cf["net_cash_from_financing"]),
         rule="sub")
    srow(d, 595.4, "Net increase in cash and cash equivalents (A+B+C)", vals=v(cf["net_increase_in_cash"]),
         rule="sub")
    srow(d, 615.3, "Cash and cash equivalents, beginning of the year", vals=v(cf["cash_at_beginning"]))
    srow(d, 636.4, "Cash and cash equivalents, end of the year", vals=v(cf["cash_at_end"]), rule="total")

    stmt_footer(d, (664.0, 677.0, 692.0, 718.6), n_last)
    d.page_number(6)


def page_soce(d, data, n_last):
    ce = data["statements"]["changes_in_equity"]
    stmt_header(d, "Statement of Changes in Shareholders' Equity", f"For the year ended {YEAR_END}",
                (114.0, 125.8, 160.8, 172.3))
    d.rule(77, 546, rule_under(172.3), 1.2)
    heads = [(318.5, "Share", "Capital"), (442.6, "Retained", "Earnings"), (486.7, "Legal", "Reserve")]
    for x, top_word, bottom_word in heads:
        d.text(x, 195.4, top_word, align="right")
        d.text(x, 206.9, bottom_word, align="right")
    d.text(542.4, 206.9, "Total", align="right")
    cols = (318.5, 442.6, 486.7, 542.4)
    for x in cols:
        d.text(x, 221.0, "AED", align="right")

    def row(top, label, item, bold_rule=None):
        d.text(77, top, label)
        for x, key in zip(cols, ("share_capital", "retained_earnings", "legal_reserves", "total")):
            d.text(x, top, fmt(R(item.get(key))), align="right")
        if bold_rule:
            d.rule(290, 542.4, top - 2.6)
            d.rule(290, 542.4, top + 8.2)
            d.rule(290, 542.4, top + 9.7)

    row(255.4, "As at January, 2025", ce[0])
    row(279.4, "Net Profit / (loss) for the year", ce[1])
    row(302.6, "Transfer to legal reserve", ce[2])
    row(327.4, "Balance at December 31, 2025", ce[3], bold_rule=True)

    stmt_footer(d, (433.4, 445.0, 505.0, 563.3), n_last)
    d.page_number(7)


class Notes:
    def __init__(self, d, first_printed=8):
        self.d = d
        self.printed = first_printed
        self.cursor = self.top = BODY_TOP
        self.bal_done = False
        self.open_note = None
        self.fresh = False

    def header(self):
        d = self.d
        d.text(81, 114.5, ENTITY, bold=True)
        d.text(81, 126.7, PLACE, bold=True)
        d.text(81, 149.8, f"Notes to the financial statements for the year ended {YEAR_END}", bold=True)
        d.rule(81, 553, rule_under(149.8), 1.2)
        d.page_number(self.printed)
        self.cursor = self.top = BODY_TOP

    def next_page(self):
        self.d.newpage()
        self.printed += 1
        self.header()
        if self.open_note in NOTE_HEADS and not self.fresh:
            self.d.text(84.5, CONT_TOP, self.open_note, bold=True)
            self.d.text(100.6, CONT_TOP, f"{NOTE_HEADS[self.open_note]} (Continued)", bold=True)
            self.cursor = self.top = CONT_TOP + LEAD + 10

    def start(self, num):
        self.open_note = num
        self.fresh = True

    def need(self, lines=1):
        if self.cursor + (lines - 1) * LEAD > BODY_LAST_TOP:
            self.next_page()

    def para(self, x0, x1, s, bold=False, gap_after=6, justify=True, italic=False):
        d = self.d
        d.record(s)
        font = BOLD if bold else ITALIC if italic else REG
        for seg in s.split("\n"):
            lines = wrap(seg, x1 - x0, font)
            for i, words in enumerate(lines):
                self.need(1)
                d.c.setFont(font, SIZE)
                draw_words(d.c, words, x0, x1, base(self.cursor), font, justify and i < len(lines) - 1)
                self.fresh = False
                self.cursor += LEAD
        self.cursor += gap_after

    def note_title(self, num, title):
        if self.cursor > self.top:
            self.cursor += 6
        self.start(num)
        self.need(3)
        self.d.text(91, self.cursor, num, bold=True)
        self.d.text(111, self.cursor, title, bold=True)
        self.fresh = False
        self.cursor += LEAD

    def amounts(self, label, vals, xs=(488, 551), total=False):
        self.need(1)
        if total:
            self.d.rule(xs[0] - 70, xs[-1], self.cursor - 2.6)
        self.d.text(111, self.cursor, label)
        for x, val in zip(xs, vals):
            self.d.text(x, self.cursor, fmt(val), align="right")
        self.cursor += LEAD

    def plain_line(self, x, s, bold=False):
        self.need(1)
        self.d.text(x, self.cursor, s, bold=bold)
        self.cursor += LEAD

    def balance_head(self):
        self.need(3)
        self.d.text(425, self.cursor, "Balance as at,", bold=False)
        self.d.text(488, self.cursor, "Balance as at,", bold=False)
        self.cursor += LEAD
        self.amount_heads("2025", "2024")
        self.amount_heads("AED", "AED")

    def amount_heads(self, a, b):
        self.need(1)
        self.d.text(488, self.cursor, a, align="right")
        self.d.text(551, self.cursor, b, align="right")
        self.cursor += LEAD


def shareholder_rows():
    rows = []
    for sh in FACTS.get("shareholders") or [{}]:
        pct = sh.get("percent")
        amount = sh.get("amount")
        rows.append((
            sh.get("name") or "[Shareholder name]",
            sh.get("nationality") or "[Nationality]",
            "[%]" if pct in (None, "") else f"{pct:g}%",
            "[amount]" if amount in (None, "") else fmt(amount),
        ))
    return rows


def build_notes(n, data, flow, n_last):
    d = n.d
    capital = data["statements"]["financial_position"]["equity"][0]["rounded"]["2025"]
    n.note_title("1", "Legal status and business activity")
    n.para(111, RIGHT,
           f"1.1  {ENTITY} (the \u201cCompany\u201d) is a limited liability company incorporated in the Emirate of "
           f"Dubai, United Arab Emirates, on {fact('incorporation_date', '[incorporation date]')} under trade licence "
           f"number {fact('license_number', '[license number]')} issued by "
           f"{fact('issuing_authority', '[issuing authority]')}.")
    n.para(111, RIGHT, f"1.2  The principal activities of the Company are "
                       f"{fact('activities', '[main activities]')}.")
    n.para(111, RIGHT, "1.3  The registered office of the Company is at "
                       f"{fact('registered_office', '[registered office address]')}, Dubai, "
                       "United Arab Emirates.")
    n.para(111, RIGHT, f"1.4  The Company is managed by {fact('managers', '[name of manager(s) and their role]')}.")

    n.note_title("2", "Share capital")
    n.para(111, RIGHT, f"Authorized, Issued and Paid up capital of the company is {CURRENCY} {fmt(capital)} divided into "
                       f"{fact('share_count', '[number of shares]')} shares of {CURRENCY} "
                       f"{fact('share_value', '[value]')} each fully paid.")
    n.need(4)
    d.text(111, n.cursor, "Name", bold=True)
    d.text(250, n.cursor, "Nationality", bold=True)
    d.text(410, n.cursor, "% Holding", bold=True, align="right")
    d.text(488, n.cursor, "Capital (AED)", bold=True, align="right")
    n.cursor += LEAD
    d.rule(111, 488, n.cursor - 2.6)
    for name, nationality, pct, amount in shareholder_rows():
        n.plain_line(111, name)
        d.text(250, n.cursor - LEAD, nationality)
        d.text(410, n.cursor - LEAD, pct, align="right")
        d.text(488, n.cursor - LEAD, amount, align="right")
    d.rule(111, 488, n.cursor - 2.6)
    n.need(1)
    d.text(111, n.cursor, "Total", bold=True)
    d.text(410, n.cursor, "100%", bold=True, align="right")
    d.text(488, n.cursor, fmt(capital), bold=True, align="right")
    d.rule(111, 488, n.cursor - 2.6)
    n.cursor += LEAD + 6

    prev = None
    for item in flow:
        if item["start"]:
            n.start(item["start"])
        kind = "head" if (item["bold"] or item["italic"] or item["start"]) else "para"
        if n.cursor > n.top:
            if kind == "head" and prev == "para":
                n.cursor += HEAD_ABOVE
            elif kind == "para" and prev == "head":
                n.cursor += HEAD_BELOW
            elif kind == "para" and prev == "para":
                n.cursor += item["gap"]
        n.para(item["x0"], RIGHT, item["text"], bold=item["bold"], italic=item["italic"],
               gap_after=0, justify=kind == "para")
        prev = kind

    N = data["notes"]
    for num in [str(i) for i in range(6, 23)]:
        nd = N[num]
        if num == "6":
            n.note_title(num, NOTE_TITLES[num])
            ppe = {ln["label"]: ln for ln in nd["lines"]}
            n.need(1)
            d.text(430, n.cursor, "Office Equipment", align="right")
            d.text(488, n.cursor, "Total", align="right")
            n.cursor += LEAD
            n.plain_line(111, "Cost:")
            n.amounts("At January 01, 2025", [None, None], xs=(430, 488))
            n.amounts("Additions during the year", [R(ppe["Additions"])] * 2, xs=(430, 488))
            n.amounts("At December 31, 2025", [R(ppe["Cost at 31 December"])] * 2, xs=(430, 488), total=True)
            n.plain_line(111, "Depreciation:")
            n.amounts("At January 01, 2025", [None, None], xs=(430, 488))
            n.amounts("Charges for the year", [None, None], xs=(430, 488))
            n.amounts("At December 31, 2025", [None, None], xs=(430, 488), total=True)
            n.plain_line(111, "Net book value:")
            n.amounts("At December 31, 2025", [R(ppe["Net book value"])] * 2, xs=(430, 488))
            n.amounts("At December 31, 2024", [None, None], xs=(430, 488))
            n.cursor += 6
            continue

        if num == "7" and not n.bal_done:
            n.bal_done = True
            n.note_title(num, NOTE_TITLES[num])
            n.balance_head()
        else:
            n.note_title(num, NOTE_TITLES[num])

        if num == "9":
            n.para(111, RIGHT, RELATED_PARTY_INTRO)

        for ln in nd["lines"]:
            n.amounts(ln["label"], [R(ln, "2025"), R(ln, "2024")])
        if nd.get("total"):
            t = nd["total"]
            n.amounts(t["label"], [R(t, "2025"), R(t, "2024")], total=True)

        after = {
            "8": "[Ageing of receivables to be provided by the client]",
            "9": "[Related party transactions for the year to be provided by the client]",
            "12": "[Movement of the provision to be provided by the client]",
            "13": "[Terms of the loan to be provided by the client]",
        }
        if num in after:
            n.para(111, RIGHT, after[num], gap_after=6)
        if num == "17":
            n.para(111, RIGHT, LEGAL_RESERVE_TEXT)
        else:
            n.cursor += 6

    for num, title, body in NOTES_23_28:
        n.note_title(num, title)
        n.para(111, RIGHT, body)

    n.need(3)
    n.para(82, RIGHT, f"The accompanying notes on pages from 8 to {n_last} form an integral part of these "
                      "financial statements.", bold=True, gap_after=6, justify=False)
    n.para(82, RIGHT, "Authorized Signatory", bold=True, gap_after=0, justify=False)
    return n.printed


def is_cont_heading(t):
    m = re.match(r"^(?:[345] )?(.+) \(Continued\)$", t)
    return bool(m) and m.group(1) in NOTE_HEADS.values()


def flow_items(std):
    raw = std["flow_notes_3_to_5"]
    items, dropped = [], []
    prev = None
    for it in raw:
        t0 = " ".join(it["text"].split())
        pg = it["pg"]
        if is_cont_heading(t0) or (it["y"] > 730 and len(t0) < 8):
            dropped.append((pg, t0))
            continue
        t = t0
        for a, b in TEXT_FIXES:
            if a in t and not b:
                dropped.append((pg, f"fragment removed: {a.strip()}  (in: {t0})"))
            t = t.replace(a, b)
        if not t.strip():
            dropped.append((pg, t0))
            continue
        gap = 0.0
        if prev and prev["pg"] == pg and it["y"] - prev["last_y"] > 13:
            gap = it["y"] - prev["last_y"] - LEAD
        m = re.match(r"^([345]) (.+)$", t)
        start = m.group(1) if m and m.group(2) == NOTE_HEADS[m.group(1)] else None
        items.append({"text": t, "x0": it["x0"], "bold": it["bold"], "italic": it["italic"] and not it["bold"],
                      "gap": gap, "start": start})
        prev = it
    return items, dropped


def build(path, n_last, data, std, geom):
    d = Doc(path)
    page_cover(d, geom)
    d.newpage()
    page_toc(d, geom, n_last)
    d.newpage()
    for i, key in enumerate(["report_p3", "report_p4", "report_p5"], start=1):
        page_report(d, std[key], i)
        d.newpage()
    d.notes_last = n_last
    page_fp(d, data)
    d.newpage()
    page_pl(d, data, n_last)
    d.newpage()
    page_cf(d, data, n_last)
    d.newpage()
    page_soce(d, data, n_last)
    d.newpage()
    notes = Notes(d)
    notes.header()
    items, d.dropped = flow_items(std)
    last = build_notes(notes, data, items, n_last)
    d.notes_last = last
    d.c.save()
    return d


def render(cfg, data, out_dir):
    configure(cfg)
    with open(os.path.join(HERE, "prep", "std_text.json"), encoding="utf-8") as f:
        std = json.load(f)
    with open(os.path.join(HERE, "prep", "geom_words.json"), encoding="utf-8") as f:
        geom = json.load(f)
    pdf_path = os.path.join(out_dir, cfg["output_stem"] + ".pdf")
    pass1_path = os.path.join(out_dir, "_pass1.pdf")
    first = build(pass1_path, 0, data, std, geom)
    n_last = first.notes_last
    final = build(pdf_path, n_last, data, std, geom)
    assert final.notes_last == n_last, "notes pagination changed between passes"
    os.remove(pass1_path)
    seen, phs = set(), []
    for p in final.placeholders:
        key = (p["text"], p["page"], p["why"])
        if key not in seen:
            seen.add(key)
            phs.append(p)
    with open(os.path.join(out_dir, "placeholders.json"), "w", encoding="utf-8") as f:
        json.dump(phs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "dropped_items.txt"), "w", encoding="utf-8") as f:
        for pg, text in final.dropped:
            f.write(f"page {pg} | {text}\n")
    return pdf_path, final.page, len(phs)
