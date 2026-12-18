import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from openpyxl import Workbook
from openpyxl.styles import Alignment

import render_v2 as rv2
import statements_v2 as sv2

PDFTOTEXT = shutil.which("pdftotext")
ENTITY = "TEST CLIENT LLC"

FIG = {
    "ppe_cost": (90000, 100000),
    "ppe_accum": (-20000, -30000),
    "trade_a": (25000, 30000),
    "trade_b": (15000, 15000),
    "deposits_with_banks": (9000, 10000),
    "due_from_rp": (4000, 5000),
    "advances": (6000, 7000),
    "inventories": (6000, 7000),
    "etb": (-25000, -30000),
    "bank_borrowings_nc": (-45000, -40000),
    "loan_from_shareholder": (-60000, -60000),
    "bank_borrowings_c": (-5000, -5000),
    "trade_payables": (-18000, -20000),
    "due_to_rp": (-2000, -3000),
    "other_payables_ex_tax": (-10000, -12000),
    "share_capital": (-100000, -100000),
    "sca": (-5000, -8000),
    "retained_tb": (-45000, -45000),
    "legal_reserve_tb": (0, 0),
    "revenue": (0, -1200000),
    "cost_of_revenue": (0, 500000),
    "depreciation": (0, 10000),
    "ga_salaries": (0, 150000),
    "ga_rent": (0, 30000),
    "management_remuneration": (0, 20000),
    "finance_expense": (0, 15000),
    "other_income": (0, 0),
}

TREE = [
    {"name": "Fixed assets", "children": [
        {"name": "Cost", "key": "ppe_cost"},
        {"name": "Accumulated depreciation", "key": "ppe_accum"}]},
    {"name": "Current assets", "children": [
        {"name": "Sundry debtors", "children": [
            {"name": "Customer A", "key": "trade_a"},
            {"name": "Customer B", "key": "trade_b"}]},
        {"name": "Deposits", "key": "deposits_with_banks"},
        {"name": "Due from directors", "key": "due_from_rp"},
        {"name": "Staff advances", "key": "advances"},
        {"name": "Inventory", "key": "inventories"},
        {"name": "Cash at bank", "key": "cash"}]},
    {"name": "Non-current liabilities", "children": [
        {"name": "ETB", "key": "etb"},
        {"name": "Bank loan", "key": "bank_borrowings_nc"},
        {"name": "Shareholder loan", "key": "loan_from_shareholder"}]},
    {"name": "Current liabilities", "children": [
        {"name": "Bank overdraft", "key": "bank_borrowings_c"},
        {"name": "Trade creditors", "key": "trade_payables"},
        {"name": "Due to directors", "key": "due_to_rp"},
        {"name": "Accruals", "key": "other_payables_ex_tax"}]},
    {"name": "Equity", "children": [
        {"name": "Capital", "key": "share_capital"},
        {"name": "Shareholder current account", "key": "sca"},
        {"name": "Retained earnings", "key": "retained_tb"},
        {"name": "Legal reserve", "key": "legal_reserve_tb"}]},
    {"name": "Income statement", "children": [
        {"name": "Sales", "key": "revenue"},
        {"name": "Purchases", "key": "cost_of_revenue"},
        {"name": "Depreciation expense", "key": "depreciation"},
        {"name": "Salaries", "key": "ga_salaries"},
        {"name": "Rent", "key": "ga_rent"},
        {"name": "Management remuneration", "key": "management_remuneration"},
        {"name": "Finance charges", "key": "finance_expense"},
        {"name": "Other income", "key": "other_income"}]},
]

LINES = [
    ("ppe_cost", 1, ["Cost"], []),
    ("ppe_accum", -1, ["Accumulated depreciation"], []),
    ("trade_receivables", 1, [], ["Sundry debtors"]),
    ("deposits_with_banks", 1, ["Deposits"], []),
    ("due_from_rp", 1, ["Due from directors"], []),
    ("advances", 1, ["Staff advances"], []),
    ("inventories", 1, ["Inventory"], []),
    ("cash", 1, ["Cash at bank"], []),
    ("etb", -1, ["ETB"], []),
    ("bank_borrowings_nc", -1, ["Bank loan"], []),
    ("loan_from_shareholder", -1, ["Shareholder loan"], []),
    ("bank_borrowings_c", -1, ["Bank overdraft"], []),
    ("trade_payables", -1, ["Trade creditors"], []),
    ("due_to_rp", -1, ["Due to directors"], []),
    ("other_payables_ex_tax", -1, ["Accruals"], []),
    ("share_capital", -1, ["Capital"], []),
    ("sca", -1, ["Shareholder current account"], []),
    ("retained_tb", -1, ["Retained earnings"], []),
    ("legal_reserve_tb", -1, ["Legal reserve"], []),
    ("revenue", -1, ["Sales"], []),
    ("cost_of_revenue", 1, ["Purchases"], []),
    ("depreciation", 1, ["Depreciation expense"], []),
    ("ga_salaries", 1, ["Salaries"], []),
    ("ga_rent", 1, ["Rent"], []),
    ("management_remuneration", 1, ["Management remuneration"], []),
    ("finance_expense", 1, ["Finance charges"], []),
    ("other_income", -1, ["Other income"], []),
]

TAX = {"free_amount": 375000, "rate": 0.09}
LEGAL = {"rate": 0.05, "cap_of_capital": 0.5}
STANDARD_TITLES = ["Fair value of financial instruments", "Liquidity and interest risk", "Exchange rate risk",
                   "Contingent liability and capital commitments", "Events after the reporting period"]


def _figures(over):
    fig = dict(FIG)
    fig.update(over)
    opens = sum(o for o, _ in fig.values())
    closes = sum(c for _, c in fig.values())
    fig["cash"] = (-opens, -closes)
    return fig


def _vals(node, fig):
    if "children" in node:
        tot = [0, 0, 0, 0]
        for c in node["children"]:
            tot = [a + b for a, b in zip(tot, _vals(c, fig))]
        return tot
    opn, close = fig[node["key"]]
    return [opn, max(close - opn, 0), max(opn - close, 0), close]


def write_tb(path, fig):
    wb = Workbook()
    ws = wb.active
    ws.title = "Trial Balance"
    ids = {}
    r = 2

    def cell_amount(row, col, value):
        if value:
            cell = ws.cell(row, col, abs(value))
            cell.number_format = '""0.00" Dr"' if value > 0 else '""0.00" Cr"'
        else:
            ws.cell(row, col, 0)

    def emit(node, level):
        nonlocal r
        ws.cell(r, 1, node["name"]).alignment = Alignment(indent=level)
        ids[node["name"]] = f"r{r}"
        here = r
        r += 1
        if "children" in node:
            for c in node["children"]:
                emit(c, level + 1)
        opn, dr, cr, close = _vals(node, fig)
        cell_amount(here, 2, opn)
        ws.cell(here, 3, dr or None)
        ws.cell(here, 4, cr or None)
        cell_amount(here, 5, close)

    for node in TREE:
        emit(node, 0)
    return wb, ids, r - 1, r


def mapping_for(ids):
    lines = []
    for key, sign, accounts, groups in LINES:
        ln = {"key": key, "label": key, "accounts": [ids[a] for a in accounts], "sign": sign, "measure": "close"}
        if groups:
            ln["groups"] = [ids[g] for g in groups]
            ln["accounts"] = []
        lines.append(ln)
    return {"profile": "crown_v2", "lines": lines, "splits": [], "details": [], "ignored": []}


def setup(tmp_path, comparatives="none", fig=None):
    fig = _figures(fig or {})
    wb, ids, last, total = write_tb(tmp_path / "tb.xlsx", fig)
    wb.save(tmp_path / "tb.xlsx")
    cfg = {
        "profile": "crown_v2", "entity_name": ENTITY, "entity_short": "Test Client",
        "year": 2025, "currency": "AED", "tb_path": "tb.xlsx",
        "tb_layout": {"type": "tally", "sheet": "Trial Balance", "first_row": 2, "last_row": last,
                      "total_row": total},
        "tax": TAX, "legal_reserve": LEGAL,
    }
    mapping = mapping_for(ids)
    (tmp_path / "mapping.json").write_text(json.dumps(mapping), encoding="utf-8")
    if comparatives == "given":
        cfg.update({"prior_year": 2024, "prior_year_file": "prior.json"})
        (tmp_path / "prior.json").write_text(json.dumps(_prior(tmp_path / "config.json", mapping, cfg)),
                                             encoding="utf-8")
    else:
        cfg["comparatives"] = "none"
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return tmp_path / "config.json", tmp_path / "mapping.json"


def _prior(cfg_path, mapping, cfg):
    layout = sv2.load_json(sv2.HERE / "layout_crown_v2.json")
    accounts, tree = sv2._read_accounts(cfg, cfg_path.parent)
    tb, _ = sv2.tb_values(layout, mapping, accounts, tree, {}, "none")
    consts = {"TAX_FREE": TAX["free_amount"], "TAX_RATE": TAX["rate"],
              "LEGAL_RATE": LEGAL["rate"], "LEGAL_CAP": LEGAL["cap_of_capital"]}
    ev = sv2.Items(layout, tb, {}, consts, "none")
    values = {k: ev.get(k, "24") for k, s in layout["items"].items() if s["y24"] == "given"}
    soce = {c: ev.get(c, "24") for c in ("share_capital", "sca", "retained_earnings", "legal_reserves")}
    return {"values": values, "details": {}, "soce_open_2024": soce, "controls": {}}


def build(tmp_path, comparatives="none", fig=None):
    cfg, mp = setup(tmp_path, comparatives, fig)
    return sv2.build_v2(cfg, mp)


def row(res, statement, label):
    return next(r for r in res["statements"][statement] if r["label"] == label)


def labels(res, statement):
    return [r["label"] for r in res["statements"][statement]]


def note_titles(res):
    return [n["title"] for n in res["notes"]]


def test_zero_lines_hidden_and_always_kept(tmp_path):
    res = build(tmp_path, fig={"revenue": (0, 0), "cost_of_revenue": (0, 0), "depreciation": (0, 0),
                               "ppe_accum": (-20000, -20000), "ppe_cost": (90000, 90000)})
    pl = labels(res, "profit_or_loss")
    assert "Cost of revenue" not in pl and "Depreciation" not in pl and "Current Tax" not in pl
    assert row(res, "profit_or_loss", "Revenue")["v25"] == 0
    assert "Cost of revenue" not in note_titles(res)
    ppe = next(n for n in res["notes"] if n["key"] == "ppe")
    assert "Charge for the year" not in [r["label"] for r in ppe["rows"]]
    c = res["checks"]
    assert c["bs_2025_balanced"] and c["cash_flow_ties"]
    assert row(res, "profit_or_loss", "Profit before tax")["v25"] == -215000
    assert row(res, "profit_or_loss", "Total Comprehensive Income for the year")["v25"] == -215000


def test_heading_with_nothing_under_is_hidden(tmp_path):
    res = build(tmp_path, fig={"ppe_cost": (0, 0), "ppe_accum": (0, 0), "depreciation": (0, 0)})
    fp = labels(res, "financial_position")
    assert "Non-current assets" not in fp
    assert "Property, plant and equipment" not in fp
    assert "Assets" in fp and "Current assets:" in fp
    assert res["checks"]["bs_2025_balanced"]


def test_single_year_has_no_prior_values(tmp_path):
    res = build(tmp_path)
    assert res["years"] == {"cur": 2025, "prior": None}
    assert res["comparatives"] == "none"
    for name in ("financial_position", "profit_or_loss", "cash_flows"):
        assert all(r["v24"] is None for r in res["statements"][name]), name
    assert all(r["v24"] is None for n in res["notes"] for r in n["rows"])


def test_single_year_checks(tmp_path):
    res = build(tmp_path)
    c = res["checks"]
    assert c["bs_2025_balanced"] and c["bs_2025_diff"] == 0
    assert c["cash_flow_ties"] and c["cash_flow_diff_2025"] == 0
    cf_end = row(res, "cash_flows", "Cash and cash equivalents, end of the year")["v25"]
    assert cf_end == row(res, "financial_position", "Cash in hand and at banks")["v25"]
    assert c["opening_balanced"] is True
    assert c["prior_controls"] == {}


def test_single_year_soce_has_only_current_block(tmp_path):
    res = build(tmp_path)
    labels_ = [r["label"] for r in res["statements"]["changes_in_equity"]["rows"]]
    assert labels_[0] == "As at January, 2025"
    assert not any("2024" in x for x in labels_)
    assert labels_[-1] == "Balance at December 31, 2025"
    rows = res["statements"]["changes_in_equity"]["rows"]
    assert row_cells_match_running(rows)


def row_cells_match_running(rows):
    running = None
    for r in rows:
        cells = [x or 0 for x in r["cells"]]
        if r["label"].startswith("As at"):
            running = cells
        elif r["total_row"]:
            if cells != running:
                return False
            running = cells
        else:
            running = [a + b for a, b in zip(running, cells)]
    return True


def test_comparative_note_removed_and_renumbered(tmp_path):
    res = build(tmp_path)
    assert "Comparative figures" not in str([n["title"] for n in res["notes"]])
    nums = [int(n["number"]) for n in res["notes"] if n["key"] != "share_capital"]
    assert nums == list(range(6, 6 + len(nums)))


def _pdf_text(pdf, page):
    if PDFTOTEXT is None:
        pytest.skip("pdftotext not installed")
    out = subprocess.run([PDFTOTEXT, "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                         capture_output=True, text=True, check=True)
    return out.stdout


def _page_count(pdf):
    if PDFTOTEXT is None:
        pytest.skip("pdftotext not installed")
    out = subprocess.run([PDFTOTEXT, "-layout", str(pdf), "-"], capture_output=True, text=True, check=True)
    return out.stdout.count("\f")


def _render(tmp_path, data, name):
    out = tmp_path / name
    out.mkdir()
    cfg = {
        "entity_name": ENTITY, "place_line": "Dubai - United Arab Emirates", "year": 2025,
        "report_ref": "", "report_date": "", "legal_framework_phrase": "UAE Federal Law No. (32) of 2021",
        "currency": "AED", "output_stem": "fixture_audit_2025_DRAFT",
        "company_facts": {"shareholders": [{"name": "Fixture Holder", "nationality": "Emirati",
                                            "percent": 100, "amount": 100000}]},
    }
    pdf, pages, _ = rv2.render(cfg, data, str(out))
    return Path(pdf), pages


def test_render_single_year_has_no_prior_year(tmp_path):
    cfg, mp = setup(tmp_path, "none")
    data = sv2.build_v2(cfg, mp)
    pdf, pages = _render(tmp_path, data, "none")
    statements = "".join(_pdf_text(pdf, p) for p in range(6, 10))
    assert "2024" not in statements
    assert "Statement of Financial Position" in statements
    notes = "".join(_pdf_text(pdf, p) for p in range(10, pages + 1))
    assert "December 31, 2024" not in notes
    assert "Comparative figures" not in notes
    assert "2025" in statements and "AED" in statements
    numbers = {t: int(re.search(rf"(\d+)\s+{re.escape(t)}", " ".join(notes.split())).group(1))
               for t in STANDARD_TITLES}
    assert [numbers[t] for t in STANDARD_TITLES] == list(range(numbers[STANDARD_TITLES[0]],
                                                                numbers[STANDARD_TITLES[0]] + 5))
    footer = re.search(r"pages from 8 to (\d+)", " ".join(notes.split()))
    assert footer and int(footer.group(1)) == pages - 2


def test_single_year_has_fewer_pages_than_two_year(tmp_path):
    none_dir, given_dir = tmp_path / "none_cfg", tmp_path / "given_cfg"
    none_dir.mkdir()
    given_dir.mkdir()
    data_none = sv2.build_v2(*setup(none_dir, "none"))
    data_given = sv2.build_v2(*setup(given_dir, "given"))
    pdf_none, pages_none = _render(tmp_path, data_none, "single")
    pdf_given, pages_given = _render(tmp_path, data_given, "two")
    assert pages_none <= pages_given
    words = lambda pdf, n: len(" ".join(_pdf_text(pdf, p) for p in range(1, n + 1)).split())
    assert words(pdf_none, pages_none) < words(pdf_given, pages_given)


def test_default_config_keeps_two_year_output(tmp_path):
    cfg, mp = setup(tmp_path, "given")
    data = sv2.build_v2(cfg, mp)
    assert data["years"]["prior"] == 2024 and data["comparatives"] == "given"
    pdf, pages = _render(tmp_path, data, "two")
    fp = _pdf_text(pdf, 6)
    assert "Statement of Financial Position" in fp
    assert "2025" in fp and "2024" in fp
    notes = "".join(_pdf_text(pdf, p) for p in range(10, pages + 1))
    assert "Comparative figures" in notes
    assert "December 31, 2024" in notes
