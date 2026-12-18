#!/usr/bin/env python3
"""Render a crown_v2 audit draft (statements and notes) from the ordered rows made by statements_v2.build_v2.

Everything that does not depend on the client's lines is reused from render_pdf (imported as a module, so its
configured globals such as ENTITY and YEAR_END are read at call time).
"""
import json
import os
from collections import namedtuple

import render_pdf as rp

STATEMENT_START = {"financial_position": 194.9, "profit_or_loss": 213.4, "cash_flows": 198.0,
                   "changes_in_equity": 255.4}
FOOTER_START = {"financial_position": 28.6, "profit_or_loss": 70.4, "cash_flows": 27.6,
                "changes_in_equity": 106.0}
FOOTER_LINES = (0.0, 13.2, 36.5, 72.9)
FOOTER_LIMIT = 725.0
FP_LAST_ROW_MAX = 640.0
MIN_SCALE = 0.88
SOCE_PITCH = 24.0
SOCE_TOTAL_EXTRA = 12.0
STATEMENT_NAMES = {"financial_position": "Statement of Financial Position",
                   "profit_or_loss": "Statement of Profit or Loss and Other Comprehensive Income",
                   "cash_flows": "Statement of Cash Flows",
                   "changes_in_equity": "Statement of Changes in Shareholders' Equity"}
STATEMENTS = {
    "financial_position": ("Statement of Financial Position", "As at", (114.7, 126.7, 146.2, 157.0), 180.7, True, 4),
    "profit_or_loss": ("Statement of Profit or Loss and Other Comprehensive Income", "For the year ended",
                       (113.8, 126.2, 149.3, 161.3), 185.8, True, 5),
    "cash_flows": ("Statement of Cash Flows", "For the year ended", (114.2, 126.5, 149.8, 161.0), 183.8, False, 6),
}
AFTER_ROWS = {
    "trade_receivables": "[Ageing of receivables to be provided by the client]",
    "related_parties": "[Related party transactions for the year to be provided by the client]",
    "loan_from_shareholder": "[Terms of the loan to be provided by the client]",
    "sca": "The negative balance represents drawings made by the shareholder in excess of the shareholder's "
           "contributions. [The shareholder's written confirmation that the balance is presented within equity is "
           "to be obtained.]",
    "legal_reserves": rp.LEGAL_RESERVE_TEXT,
}

Plan = namedtuple("Plan", "tops footer scale")
note_after_text = {}


def row_gap(prev, cur):
    p, c = prev["t"], cur["t"]
    if p == "total":
        return 20.0
    if c == "total":
        return 23.5
    if c == "sub":
        return 12.0 if p == "line" else 20.0
    if c == "line":
        return {"line": 11.85, "plain": 9.4, "head": 16.1}.get(p, 20.0)
    if c == "head" and p == "head":
        return 19.9
    return 20.0


def _gaps(rows, kind):
    if kind == "changes_in_equity":
        return [SOCE_PITCH + (SOCE_TOTAL_EXTRA if cur.get("total_row") else 0.0) for cur in rows[1:]]
    return [row_gap(prev, cur) for prev, cur in zip(rows, rows[1:])]


def plan_rows(rows, kind):
    if kind not in STATEMENT_START:
        raise ValueError(f"unknown statement {kind!r}")
    if not rows:
        raise ValueError(f"{STATEMENT_NAMES[kind]}: no rows to draw")
    cum = [0.0]
    for g in _gaps(rows, kind):
        cum.append(cum[-1] + g)
    start, last = STATEMENT_START[kind], cum[-1]
    limit = FOOTER_LIMIT - FOOTER_LINES[-1] - FOOTER_START[kind]
    if kind == "financial_position":
        limit = min(limit, FP_LAST_ROW_MAX)
    scale = 1.0
    if start + last > limit:
        scale = (limit - start) / last - 1e-9 if last else -1.0
        if scale < MIN_SCALE:
            raise ValueError(f"{STATEMENT_NAMES[kind]} does not fit on one page: {len(rows)} rows need the spacing "
                             f"scaled to {scale:.3f}, below the minimum {MIN_SCALE}")
    tops = [start + scale * c for c in cum]
    footer = [tops[-1] + FOOTER_START[kind] + off for off in FOOTER_LINES]
    return Plan(tops, footer, scale)


def layout_rows(rows, kind):
    return plan_rows(rows, kind).tops


def _place(d, kind, rows):
    plan = plan_rows(rows, kind)
    d.layouts[kind] = plan
    return plan


def _shown(r, x):
    if x is None or not r.get("neg"):
        return x
    return -x


def _two(years):
    return years["prior"] is not None


def _stmt_cols(years):
    return (481, 545.5) if _two(years) else (545.5,)


def _note_cols(years):
    return (488, 551) if _two(years) else (551,)


def _amounts(years, v25, v24):
    return (v25, v24) if _two(years) else (v25,)


def _col_heads(d, date_top, aed_top, years, notes):
    d.rule(77, 546, rp.rule_under(date_top), 1.2)
    head_top = rp.rule_under(date_top) + 2.0
    if notes:
        d.text(341, head_top, "Notes")
    heads = [str(years["cur"])] + ([str(years["prior"])] if _two(years) else [])
    for x, t in zip(_stmt_cols(years), heads):
        d.text(x, head_top, t, align="right")
        d.text(x, aed_top, "AED", align="right")


def _draw_row(d, r, top, notes, years):
    label = r["label"] or None
    t = r["t"]
    cols = _stmt_cols(years)
    if t == "head":
        rp.srow(d, top, label, bold=True)
    elif t == "plain":
        rp.srow(d, top, label)
    elif t == "line":
        rp.srow(d, top, label, r["note"] if notes else None,
                _amounts(years, _shown(r, r["v25"]), _shown(r, r["v24"])), cols=cols)
    elif t == "sub":
        rp.srow(d, top, label, vals=_amounts(years, r["v25"], r["v24"]), rule="sub",
                label_bold=label != "Gross profit", cols=cols)
    else:
        rp.srow(d, top, label, vals=_amounts(years, r["v25"], r["v24"]), rule="total", cols=cols)


def page_statement(d, data, n_last, kind):
    title, prefix, tops, aed_top, notes, page_no = STATEMENTS[kind]
    rows = data["statements"][kind]
    rp.stmt_header(d, title, f"{prefix} {rp.YEAR_END}", tops)
    _col_heads(d, tops[3], aed_top, data["years"], notes)
    plan = _place(d, kind, rows)
    for r, top in zip(rows, plan.tops):
        _draw_row(d, r, top, notes, data["years"])
    rp.stmt_footer(d, plan.footer, n_last)
    d.page_number(page_no)


def page_changes_in_equity(d, data, n_last):
    ce = data["statements"]["changes_in_equity"]
    rp.stmt_header(d, STATEMENT_NAMES["changes_in_equity"], f"For the year ended {rp.YEAR_END}",
                   (114.0, 125.8, 160.8, 172.3))
    d.rule(77, 546, rp.rule_under(172.3), 1.2)
    cols = (256, 330, 404, 478, 546)
    heads = (("Share", "Capital"), ("Shareholder's", "Current A/c"), ("Retained", "Earnings"),
             ("Legal", "Reserve"), ("", "Total"))
    for x, (top_word, bottom_word) in zip(cols, heads):
        if top_word:
            d.text(x, 195.4, top_word, align="right")
        d.text(x, 206.9, bottom_word, align="right")
        d.text(x, 221.0, "AED", align="right")
    plan = _place(d, "changes_in_equity", ce["rows"])
    for row, top in zip(ce["rows"], plan.tops):
        d.text(77, top, row["label"])
        for x, v in zip(cols, list(row["cells"]) + [row["total"]]):
            d.text(x, top, rp.fmt(v), align="right")
        if row["total_row"]:
            for dy in (-2.6, 8.2, 9.7):
                d.rule(200, 546, top + dy)
    rp.stmt_footer(d, plan.footer, n_last)
    d.page_number(7)


def _amount_heads(n, years, texts):
    n.need(1)
    for x, t in zip(_note_cols(years), texts):
        n.d.text(x, n.cursor, t, align="right")
    n.cursor += rp.LEAD


def _balance_head(n, years):
    n.need(3)
    if _two(years):
        n.d.text(519.5, n.cursor, "Balance as at,", align="center")
    else:
        n.d.text(551, n.cursor, "Balance as at,", align="right")
    n.cursor += rp.LEAD
    heads = [str(years["cur"])] + ([str(years["prior"])] if _two(years) else [])
    _amount_heads(n, years, heads)
    _amount_heads(n, years, ["AED"] * len(heads))


def _amount_row(n, row, years):
    n.need(1)
    if row["total"]:
        n.d.rule(418, 551, n.cursor - 2.6)
    n.d.text(111, n.cursor, row["label"], bold=row["bold"])
    for x, val in zip(_note_cols(years), _amounts(years, row["v25"], row["v24"])):
        n.d.text(x, n.cursor, rp.fmt(val), align="right")
    n.cursor += rp.LEAD


def _notes_1_2(n, data):
    d = n.d
    capital = next((r["v25"] for r in data["statements"]["financial_position"]
                    if r["t"] == "line" and r["item"] == "share_capital"), None)
    if capital is None:
        raise ValueError("share_capital row missing from financial_position")
    fact = rp.fact
    n.note_title("1", "Legal status and business activity")
    n.para(111, rp.RIGHT,
           f"1.1  {rp.ENTITY} (the \u201cCompany\u201d) is a limited liability company incorporated in the Emirate of "
           f"Dubai, United Arab Emirates, on {fact('incorporation_date', '[incorporation date]')} under trade licence "
           f"number {fact('license_number', '[license number]')} issued by "
           f"{fact('issuing_authority', '[issuing authority]')}.")
    n.para(111, rp.RIGHT, f"1.2  The principal activities of the Company are "
                          f"{fact('activities', '[main activities]')}.")
    n.para(111, rp.RIGHT, "1.3  The registered office of the Company is at "
                          f"{fact('registered_office', '[registered office address]')}, Dubai, "
                          "United Arab Emirates.")
    n.para(111, rp.RIGHT, f"1.4  The Company is managed by {fact('managers', '[name of manager(s) and their role]')}.")

    n.note_title("2", "Share capital")
    n.para(111, rp.RIGHT, f"Authorized, Issued and Paid up capital of the company is {rp.CURRENCY} {rp.fmt(capital)} "
                          f"divided into {fact('share_count', '[number of shares]')} shares of {rp.CURRENCY} "
                          f"{fact('share_value', '[value]')} each fully paid.")
    d = n.d
    n.need(4)
    d.text(111, n.cursor, "Name", bold=True)
    d.text(250, n.cursor, "Nationality", bold=True)
    d.text(410, n.cursor, "% Holding", bold=True, align="right")
    d.text(488, n.cursor, "Capital (AED)", bold=True, align="right")
    n.cursor += rp.LEAD
    d.rule(111, 488, n.cursor - 2.6)
    for name, nationality, pct, amount in rp.shareholder_rows():
        n.plain_line(111, name)
        d.text(250, n.cursor - rp.LEAD, nationality)
        d.text(410, n.cursor - rp.LEAD, pct, align="right")
        d.text(488, n.cursor - rp.LEAD, amount, align="right")
    d.rule(111, 488, n.cursor - 2.6)
    n.need(1)
    d.text(111, n.cursor, "Total", bold=True)
    d.text(410, n.cursor, "100%", bold=True, align="right")
    d.text(488, n.cursor, rp.fmt(capital), bold=True, align="right")
    d.rule(111, 488, n.cursor - 2.6)
    n.cursor += rp.LEAD + 6


def _flow(n, flow):
    prev = None
    for item in flow:
        if item["start"]:
            n.start(item["start"])
        kind = "head" if (item["bold"] or item["italic"] or item["start"]) else "para"
        if n.cursor > n.top:
            if kind == "head" and prev == "para":
                n.cursor += rp.HEAD_ABOVE
            elif kind == "para" and prev == "head":
                n.cursor += rp.HEAD_BELOW
            elif kind == "para" and prev == "para":
                n.cursor += item["gap"]
        n.para(item["x0"], rp.RIGHT, item["text"], bold=item["bold"], italic=item["italic"],
               gap_after=0, justify=kind == "para")
        prev = kind


def build_notes(n, data, flow, n_last):
    years = data["years"]
    cur, prior = str(years["cur"]), str(years["prior"])
    two = _two(years)
    _notes_1_2(n, data)
    _flow(n, flow)

    dynamic = [note for note in data["notes"] if note["key"] != "share_capital"]
    if dynamic:
        _balance_head(n, years)
    for note in dynamic:
        n.note_title(note["number"], note["title"])
        if note["key"] == "related_parties":
            n.para(111, rp.RIGHT, rp.RELATED_PARTY_INTRO)
        for row in note["rows"]:
            _amount_row(n, row, years)
        after = note_after_text.get(note["key"], AFTER_ROWS.get(note["key"]))
        if after:
            n.para(111, rp.RIGHT, after, gap_after=6)
        else:
            n.cursor += 6

    last_no = max([int(note["number"]) for note in dynamic] or [5])
    shift = last_no + 1 - 23
    for num, title, body in rp.NOTES_23_28:
        if not two and title == "Comparative figures":
            continue
        body = body.replace("31st December, 2025", f"31st December, {cur}")
        if two:
            body = body.replace("December 31, 2024", f"December 31, {prior}")
        n.note_title(str(int(num) + shift), title)
        n.para(111, rp.RIGHT, body)

    n.need(3)
    n.para(82, rp.RIGHT, f"The accompanying notes on pages from 8 to {n_last} form an integral part of these "
                         "financial statements.", bold=True, gap_after=6, justify=False)
    n.para(82, rp.RIGHT, "Authorized Signatory", bold=True, gap_after=0, justify=False)
    return n.printed


def build(path, n_last, data, std, geom):
    d = rp.Doc(path)
    d.layouts = {}
    rp.page_cover(d, geom)
    d.newpage()
    rp.page_toc(d, geom, n_last)
    d.newpage()
    for i, key in enumerate(["report_p3", "report_p4", "report_p5"], start=1):
        rp.page_report(d, std[key], i)
        d.newpage()
    d.notes_last = n_last
    page_statement(d, data, n_last, "financial_position")
    d.newpage()
    page_statement(d, data, n_last, "profit_or_loss")
    d.newpage()
    page_statement(d, data, n_last, "cash_flows")
    d.newpage()
    page_changes_in_equity(d, data, n_last)
    d.newpage()
    notes = rp.Notes(d)
    notes.header()
    items, d.dropped = rp.flow_items(std)
    d.notes_last = build_notes(notes, data, items, n_last)
    d.c.save()
    return d


def render(cfg, data, out_dir):
    global note_after_text
    rp.configure(cfg)
    note_after_text = cfg.get("note_after_text", {})
    with open(os.path.join(rp.HERE, "prep", "std_text.json"), encoding="utf-8") as f:
        std = json.load(f)
    with open(os.path.join(rp.HERE, "prep", "geom_words.json"), encoding="utf-8") as f:
        geom = json.load(f)
    pdf_path = os.path.join(out_dir, cfg["output_stem"] + ".pdf")
    pass1_path = os.path.join(out_dir, "_pass1.pdf")
    first = build(pass1_path, 0, data, std, geom)
    n_last = first.notes_last
    final = build(pdf_path, n_last, data, std, geom)
    assert final.notes_last == n_last, "notes pagination changed between passes"
    os.remove(pass1_path)
    for kind, plan in final.layouts.items():
        if plan.scale < 1.0:
            print(f"render_v2: {STATEMENT_NAMES[kind]} spacing scaled to {plan.scale:.3f}")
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
