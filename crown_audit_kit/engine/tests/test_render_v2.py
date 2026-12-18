import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest

import render_v2 as rv2

ENTITY = "TEST CLIENT LLC"
PDFTOTEXT = shutil.which("pdftotext")


def fp_line(item, label, v25, v24, note=""):
    return {"t": "line", "label": label, "note": note, "v25": v25, "v24": v24, "item": item, "neg": False}


def fp_sub(v25, v24):
    return {"t": "sub", "label": "", "note": "", "v25": v25, "v24": v24, "item": "", "neg": False}


def head(label):
    return {"t": "head", "label": label, "note": "", "v25": None, "v24": None, "item": "", "neg": False}


def total(label, item, v25, v24):
    return {"t": "total", "label": label, "note": "", "v25": v25, "v24": v24, "item": item, "neg": False}


def line_neg(label, v25, v24, note=""):
    return dict(fp_line("", label, v25, v24, note), neg=True)


def soce_row(label, cells, total_row=False):
    return {"label": label, "cells": cells, "total": sum(x or 0 for x in cells), "total_row": total_row}


def note(key, number, title, rows):
    return {"key": key, "number": number, "title": title, "rows": rows}


def nrow(label, v25, v24, bold=False, total_=False):
    return {"label": label, "v25": v25, "v24": v24, "bold": bold, "total": total_}


@pytest.fixture
def audit_data():
    fp = [
        head("Assets"),
        head("Non-current assets"),
        fp_line("ppe", "Property, plant and equipment", 80000, 90000),
        fp_sub(80000, 90000),
        head("Current assets:"),
        fp_line("trade_receivables", "Trade receivables", 45000, 40000, "6"),
        fp_line("due_from_rp", "Due from related parties", 5000, 4000, "7"),
        fp_line("inventories", "Inventories", 7000, 6000),
        fp_line("deposits_with_banks", "Deposits with banks", 10000, 9000),
        fp_line("advances", "Advances, deposits and other receivables", 7000, 6000),
        fp_line("cash", "Cash in hand and at banks", 595300, 134000),
        fp_sub(662300, 193000),
        total("Total Assets", "total_assets", 742300, 283000),
        head("Equity and Liabilities"),
        head("Non current Liabilities:"),
        fp_line("etb", "Employees' terminal benefits", 30000, 25000),
        fp_line("loan_from_shareholder", "Loan from shareholder", 60000, 60000, "8"),
        fp_sub(90000, 85000),
        head("Current Liabilities:"),
        fp_line("trade_payables", "Trade payables", 20000, 18000),
        fp_line("other_payables", "Other payables, accruals and provisions", 16050, 10000),
        fp_sub(36050, 28000),
        head("Equity:"),
        fp_line("share_capital", "Share capital", 100000, 100000, "2"),
        fp_line("sca", "Shareholder's current a/c", 8000, 5000, "9"),
        fp_line("retained_earnings", "Retained earnings", 487452, 65000),
        fp_line("legal_reserves", "Legal reserves", 20798, 0, "10"),
        fp_sub(616250, 170000),
        total("Total Equity and Liabilities", "total_equity_and_liabilities", 742300, 283000),
    ]
    pl = [
        fp_line("revenue", "Revenue", 1100000, 700000),
        line_neg("Cost of revenue", 500000, 450000, "22"),
        {"t": "sub", "label": "Gross profit", "note": "", "v25": 600000, "v24": 250000, "item": "gross_profit",
         "neg": False},
        head("Operating Expenses"),
        line_neg("Depreciation", 20000, 18000, "6"),
        line_neg("General and administration expenses", 120000, 152000),
        line_neg("Finance Expense", 10000, 15000),
        {"t": "sub", "label": "Profit before tax", "note": "", "v25": 450000, "v24": 65000, "item": "pbt",
         "neg": False},
        fp_line("current_tax", "Current Tax", 6750, 0),
        {"t": "sub", "label": "Net profit for the year", "note": "", "v25": 443250, "v24": 65000, "item": "np",
         "neg": False},
        fp_line("oci", "Other comprehensive income / (expenses)", 0, 0),
        total("Total Comprehensive Income for the year", "tci", 443250, 65000),
    ]
    cf = [
        head("Cash flows from operating activities:"),
        fp_line("pbt", "Profit before tax", 450000, 65000),
        {"t": "plain", "label": "Adjustments for:", "note": "", "v25": None, "v24": None, "item": "", "neg": False},
        fp_line("depreciation", "Depreciation", 20000, 18000),
        fp_line("finance_expense", "Finance expense", 10000, 15000),
        fp_line("cf_etb", "Employees' terminal benefits", 5000, 0),
        {"t": "sub", "label": "Operating profit before working capital changes", "note": "", "v25": 485000,
         "v24": 98000, "item": "", "neg": False},
        {"t": "plain", "label": "(Increase)/decrease in current assets and liabilities", "note": "", "v25": None,
         "v24": None, "item": "", "neg": False},
        fp_line("cf_receivables", "(Increase) / decrease in trade receivables", -5000, 0),
        fp_line("cf_trade_payables", "Increase / (decrease) in trade payables", 2000, 0),
        {"t": "sub", "label": "Cash generated from operating activities", "note": "", "v25": 482000, "v24": 98000,
         "item": "", "neg": False},
        fp_line("cf_tax_paid", "Corporate tax paid", -6750, 0),
        {"t": "sub", "label": "Net cash generated from operating activities (A)", "note": "", "v25": 475250,
         "v24": 98000, "item": "", "neg": False},
        head("Cash flow from Investing activities"),
        fp_line("cf_ppe", "Property, plant, and equipment", -10000, 0),
        {"t": "sub", "label": "Net cash generated from investing activities (B)", "note": "", "v25": -10000,
         "v24": 0, "item": "", "neg": False},
        head("Cash flows from financing activities:"),
        fp_line("cf_sca", "Net movement in shareholders' current account", 3000, 1000),
        fp_line("cf_borrowings", "Borrowings", -42950, 0),
        fp_line("cf_finance_paid", "Finance expense", -10000, -15000),
        {"t": "sub", "label": "Net cash generated from financing activities (C)", "note": "", "v25": -49950,
         "v24": -14000, "item": "", "neg": False},
        {"t": "sub", "label": "Net increase in cash and cash equivalents (A+B+C)", "note": "", "v25": 415300,
         "v24": 84000, "item": "", "neg": False},
        fp_line("cf_begin", "Cash and cash equivalents, beginning of the year", 180000, 50000),
        total("Cash and cash equivalents, end of the year", "cf_end", 595300, 134000),
    ]
    soce = {
        "columns": ["share_capital", "sca", "retained_earnings", "legal_reserves"],
        "rows": [
            soce_row("As at January, 2024", [100000, 4000, 0, 0]),
            soce_row("Net Profit / (loss) for the year", [None, None, 65000, None]),
            soce_row("Net movements in current account", [None, 1000, None, None]),
            soce_row("Balance at December 31, 2024", [100000, 5000, 65000, 0], total_row=True),
            soce_row("Net Profit / (loss) for the year", [None, None, 443250, None]),
            soce_row("Net movements in current account", [None, 3000, None, None]),
            soce_row("Transfer to legal reserve", [None, None, -20798, 20798]),
            soce_row("Balance at December 31, 2025", [100000, 8000, 487452, 20798], total_row=True),
        ],
    }
    notes = [
        note("trade_receivables", "6", "Accounts receivables", [
            nrow("Customer A", 30000, 25000), nrow("Customer B", 15000, 15000),
            nrow("Total accounts receivables", 45000, 40000, bold=True, total_=True)]),
        note("related_parties", "7", "Related party transactions", [
            nrow("Due from directors", 5000, 4000), nrow("Due to directors", 3000, 2000)]),
        note("loan_from_shareholder", "8", "Loan from shareholder", [
            nrow("Shareholder loan", 60000, 60000, bold=True, total_=True)]),
        note("sca", "9", "Shareholder's current account", [
            nrow("Balance brought forward", 5000, 4000), nrow("Net movement in the year", 3000, 1000),
            nrow("Balance at December 31", 8000, 5000, bold=True, total_=True)]),
        note("legal_reserves", "10", "Legal reserves", [
            nrow("Balance brought forward", 0, 0), nrow("Transfer for the year", 20798, 0),
            nrow("Balance at December 31", 20798, 0, bold=True, total_=True)]),
    ]
    return {
        "entity": "Test Client", "currency": "AED", "profile": "crown_v2",
        "years": {"cur": 2025, "prior": 2024},
        "statements": {"financial_position": fp, "profit_or_loss": pl, "cash_flows": cf,
                       "changes_in_equity": soce},
        "notes": [{"key": "share_capital", "number": "2", "title": "Share capital", "rows": []}] + notes,
        "checks": {},
    }


@pytest.fixture
def cfg():
    return {
        "entity_name": ENTITY, "place_line": "Dubai - United Arab Emirates", "year": 2025,
        "report_ref": "", "report_date": "", "legal_framework_phrase": "UAE Federal Law No. (32) of 2021",
        "currency": "AED", "output_stem": "fixture_audit_2025_DRAFT",
        "company_facts": {"shareholders": [{"name": "Fixture Holder", "nationality": "Emirati",
                                            "percent": 100, "amount": 100000}]},
    }


def _std():
    with open(ROOT / "prep" / "std_text.json", encoding="utf-8") as f:
        return json.load(f)


def _geom():
    with open(ROOT / "prep" / "geom_words.json", encoding="utf-8") as f:
        return json.load(f)


def _printed(pdf, n):
    if PDFTOTEXT is None:
        pytest.skip("pdftotext not installed")
    page = n + 2
    out = subprocess.run([PDFTOTEXT, "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                         capture_output=True, text=True, check=True)
    return out.stdout


def _pages(pdf):
    if PDFTOTEXT is None:
        pytest.skip("pdftotext not installed")
    out = subprocess.run([PDFTOTEXT, "-layout", str(pdf), "-"], capture_output=True, text=True, check=True)
    return out.stdout.count("\f")


def _rows(n_lines, label="Line"):
    return [{"t": "line", "label": f"{label} {i}", "note": "", "v25": 1, "v24": 1, "item": f"i{i}", "neg": False}
            for i in range(n_lines)]


def test_layout_rows_spacing_table():
    rows = [
        {"t": "head"}, {"t": "head"}, {"t": "line"}, {"t": "sub"}, {"t": "head"}, {"t": "plain"},
        {"t": "line"}, {"t": "line"}, {"t": "sub"}, {"t": "total"}, {"t": "head"},
    ]
    tops = rv2.layout_rows(rows, "financial_position")
    gaps = [round(b - a, 2) for a, b in zip(tops, tops[1:])]
    assert tops[0] == 194.9
    assert gaps == [19.9, 16.1, 12.0, 20.0, 20.0, 9.4, 11.85, 12.0, 23.5, 20.0]


def test_layout_rows_soce_pitch():
    rows = [{"total_row": False}, {"total_row": False}, {"total_row": True}]
    tops = rv2.layout_rows(rows, "changes_in_equity")
    assert tops[0] == 255.4
    assert [round(b - a, 2) for a, b in zip(tops, tops[1:])] == [24.0, 36.0]


def test_layout_rows_scales_down_to_fit():
    plan = rv2.plan_rows(_rows(40), "financial_position")
    assert 0.88 <= plan.scale < 1.0
    assert plan.tops[-1] <= 640.0
    assert plan.footer[-1] < 725.0
    assert plan.footer[0] > plan.tops[-1]


def test_layout_rows_does_not_fit_raises():
    with pytest.raises(ValueError) as err:
        rv2.layout_rows(_rows(80), "financial_position")
    assert "Statement of Financial Position" in str(err.value)


def test_render_creates_files_and_pages(audit_data, cfg, tmp_path):
    pdf, pages, n_ph = rv2.render(cfg, audit_data, str(tmp_path))
    assert Path(pdf).exists()
    assert (tmp_path / "placeholders.json").exists()
    assert (tmp_path / "dropped_items.txt").exists()
    assert pages >= 12
    assert n_ph > 0
    print(f"\nfixture PDF pages: {pages}")


def test_statement_pages_text(audit_data, cfg, tmp_path):
    pdf, _, _ = rv2.render(cfg, audit_data, str(tmp_path))
    fp = _printed(pdf, 4)
    assert "Statement of Financial Position" in fp
    assert ENTITY in fp
    assert "Cash in hand and at banks" in fp
    assert "595,300" in fp
    assert "Total Assets" in fp
    for n in (4, 5, 6, 7):
        text = _printed(pdf, n)
        assert "2025" in text and "2024" in text, f"page {n} is missing a year label"


def test_changes_in_equity_page_heads(audit_data, cfg, tmp_path):
    pdf, _, _ = rv2.render(cfg, audit_data, str(tmp_path))
    text = _printed(pdf, 7)
    assert "Shareholder's" in text
    for head in ("Share", "Capital", "Current A/c", "Retained", "Earnings", "Legal", "Reserve", "Total"):
        assert head in text, head
    assert "Balance at December 31, 2025" in text
    assert "(20,798)" in text


def test_notes_text(audit_data, cfg, tmp_path):
    pdf, _, _ = rv2.render(cfg, audit_data, str(tmp_path))
    pages = _pages(pdf)
    text = "".join(_printed(pdf, n) for n in range(8, pages - 1))
    assert "Balance as at," in text
    assert "Accounts receivables" in text
    assert "Total accounts receivables" in text
    assert "Fair value of financial instruments" in text
    assert "December 31, 2024" in text
    assert "AED 100,000" in text
    placeholders = json.loads((tmp_path / "placeholders.json").read_text(encoding="utf-8"))
    texts = {p["text"] for p in placeholders}
    assert "[Ageing of receivables to be provided by the client]" in texts
    assert "[Related party transactions for the year to be provided by the client]" in texts
    assert "[Terms of the loan to be provided by the client]" in texts
    assert "[Contingent liabilities and capital commitments to be confirmed by management]" in texts


def test_row_tops_spacing_and_footer(audit_data, cfg, tmp_path):
    doc = rv2.build(str(tmp_path / "tops.pdf"), 12, audit_data, _std(), _geom())
    assert set(doc.layouts) == {"financial_position", "profit_or_loss", "cash_flows", "changes_in_equity"}
    for kind, plan in doc.layouts.items():
        gaps = [b - a for a, b in zip(plan.tops, plan.tops[1:])]
        assert min(gaps) >= 9.0, f"{kind}: smallest gap {min(gaps):.2f}"
        assert plan.footer[0] > plan.tops[-1], kind
        assert plan.footer[-1] < 725.0, kind


def _notes_text(pdf):
    pages = _pages(pdf)
    return " ".join("".join(_printed(pdf, n) for n in range(8, pages - 1)).split())


def test_note_after_text_default(audit_data, cfg, tmp_path):
    pdf, _, _ = rv2.render(cfg, audit_data, str(tmp_path))
    text = _notes_text(pdf)
    assert "The negative balance represents drawings" in text
    assert "has been transferred to a non-distributable reserve" in text


def test_note_after_text_override(audit_data, cfg, tmp_path):
    cfg["note_after_text"] = {"sca": "Override text.", "legal_reserves": ""}
    pdf, _, _ = rv2.render(cfg, audit_data, str(tmp_path))
    text = _notes_text(pdf)
    assert "Override text." in text
    assert "The negative balance represents drawings" not in text
    assert "has been transferred to a non-distributable reserve" not in text


def test_pagination_stable(audit_data, cfg, tmp_path):
    first = tmp_path / "a"
    second = tmp_path / "b"
    first.mkdir()
    second.mkdir()
    _, pages_a, _ = rv2.render(cfg, audit_data, str(first))
    _, pages_b, _ = rv2.render(cfg, audit_data, str(second))
    assert pages_a == pages_b
