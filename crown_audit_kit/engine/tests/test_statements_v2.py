import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from openpyxl import Workbook
from openpyxl.styles import Alignment

import statements_v2 as sv2

TB = [
    {"name": "Fixed assets", "children": [
        {"name": "Cost", "key": "ppe_cost", "close": 100000},
        {"name": "Accumulated depreciation", "key": "ppe_accum", "close": -20000}]},
    {"name": "Current assets", "children": [
        {"name": "Sundry debtors", "children": [
            {"name": "Customer A", "key": "trade_receivables", "close": 30000},
            {"name": "Customer B", "key": "trade_receivables", "close": 15000}]},
        {"name": "Deposits with banks", "key": "deposits_with_banks", "close": 10000},
        {"name": "Due from directors", "key": "due_from_rp", "close": 5000},
        {"name": "Staff advances", "key": "advances", "close": 4000},
        {"name": "Inventory", "key": "inventories", "close": 7000},
        {"name": "Cash at bank", "key": "cash", "close": 609000}]},
    {"name": "Supplier balances", "children": [
        {"name": "Advance to supplier", "key": None, "close": 3000},
        {"name": "Supplier payable", "key": None, "close": -12000}]},
    {"name": "Non-current liabilities", "children": [
        {"name": "ETB", "key": "etb", "close": -30000},
        {"name": "Bank loan", "key": "bank_borrowings_nc", "close": -40000},
        {"name": "Shareholder loan", "key": "loan_from_shareholder", "close": -60000}]},
    {"name": "Current liabilities", "children": [
        {"name": "Bank overdraft", "key": "bank_borrowings_c", "close": -5000},
        {"name": "Trade creditors", "key": "trade_payables", "close": -20000},
        {"name": "Due to directors", "key": "due_to_rp", "close": -3000}]},
    {"name": "Equity", "children": [
        {"name": "Capital", "key": "share_capital", "close": -100000},
        {"name": "Shareholder current account", "key": "sca", "close": -8000},
        {"name": "Retained earnings", "key": "retained_tb", "close": -65000},
        {"name": "Legal reserve", "key": "legal_reserve_tb", "close": 0}]},
    {"name": "Income statement", "children": [
        {"name": "Sales", "key": "revenue", "close": -1100000},
        {"name": "Purchases", "key": "cost_of_revenue", "close": 500000},
        {"name": "Depreciation expense", "key": "depreciation", "close": 20000},
        {"name": "Salaries", "key": "ga_salaries", "close": 90000},
        {"name": "Rent", "key": "ga_rent", "close": 30000, "dr": 45000, "cr": 15000},
        {"name": "Management remuneration", "key": "management_remuneration", "close": 30000},
        {"name": "Finance charges", "key": "finance_expense", "close": 10000},
        {"name": "Other income", "key": "other_income", "close": 0}]},
]

PRIOR = {
    "values": {
        "ppe_cost": 90000, "trade_receivables": 40000, "deposits_with_banks": 9000, "due_from_rp": 4000,
        "advances": 6000, "inventories": 6000, "cash": 180000, "etb": 25000, "bank_borrowings_nc": 45000,
        "loan_from_shareholder": 60000, "bank_borrowings_c": 5000, "trade_payables": 18000, "due_to_rp": 2000,
        "other_payables_ex_tax": 10000, "share_capital": 100000, "sca": 5000, "retained_earnings": 65000,
        "revenue": 700000, "cost_of_revenue": 450000, "ga_salaries": 150000, "management_remuneration": 20000,
        "finance_expense": 15000, "cf_sca": 1000, "cf_finance_paid": -15000, "cf_begin": 114000,
    },
    "details": {"adv_staff": 3500, "op_supplier": 9000},
    "soce_open_2024": {"share_capital": 100000, "sca": 4000, "retained_earnings": 0, "legal_reserves": 0},
    "controls": {"total_assets": 335000, "total_equity_and_liabilities": 335000, "pbt": 65000,
                 "net_profit": 65000, "cf_net": 66000, "cf_end": 180000, "total_equity": 170000,
                 "gross_profit": 250000},
}


def _sums(node):
    if "children" in node:
        tot = [0, 0, 0]
        for c in node["children"]:
            s = _sums(c)
            tot = [a + b for a, b in zip(tot, s)]
        return tot
    close = node["close"]
    return [node.get("dr", max(close, 0)), node.get("cr", max(-close, 0)), close]


def write_tb(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Trial Balance"
    ids = {}
    r = 2

    def values(row, dr, cr, close):
        ws.cell(row, 2, 0)
        ws.cell(row, 3, dr or None)
        ws.cell(row, 4, cr or None)
        if close:
            cell = ws.cell(row, 5, abs(close))
            cell.number_format = '""0.00" Dr"' if close > 0 else '""0.00" Cr"'
        else:
            ws.cell(row, 5, 0)

    def emit(node, level):
        nonlocal r
        ws.cell(r, 1, node["name"]).alignment = Alignment(indent=level)
        ids[node["name"]] = f"r{r}"
        here = r
        r += 1
        if "children" in node:
            for c in node["children"]:
                emit(c, level + 1)
            dr, cr, close = _sums(node)
        else:
            dr, cr, close = _sums(node)
        values(here, dr, cr, close)

    for node in TB:
        emit(node, 0)
    return wb, ids, r - 1, r


def leaf_keys():
    out = {}

    def walk(node):
        if "children" in node:
            for c in node["children"]:
                walk(c)
        elif node.get("key"):
            out[node["name"]] = node["key"]
    for n in TB:
        walk(n)
    return out


def default_mapping(ids):
    def R(*names):
        return [ids[n] for n in names]

    def line(key, sign, names, measure="close", groups=()):
        ln = {"key": key, "label": key, "accounts": R(*names), "sign": sign, "measure": measure}
        if groups:
            ln["groups"] = R(*groups)
            ln["accounts"] = []
        return ln

    lines = [
        line("ppe_cost", 1, ["Cost"]),
        line("ppe_accum", -1, ["Accumulated depreciation"]),
        line("trade_receivables", 1, [], groups=["Sundry debtors"]),
        line("deposits_with_banks", 1, ["Deposits with banks"]),
        line("due_from_rp", 1, ["Due from directors"]),
        line("advances", 1, ["Staff advances"]),
        line("inventories", 1, ["Inventory"]),
        line("cash", 1, ["Cash at bank"]),
        line("etb", -1, ["ETB"]),
        line("bank_borrowings_nc", -1, ["Bank loan"]),
        line("loan_from_shareholder", -1, ["Shareholder loan"]),
        line("bank_borrowings_c", -1, ["Bank overdraft"]),
        line("trade_payables", -1, ["Trade creditors"]),
        line("due_to_rp", -1, ["Due to directors"]),
        line("share_capital", -1, ["Capital"]),
        line("sca", -1, ["Shareholder current account"]),
        line("retained_tb", -1, ["Retained earnings"]),
        line("legal_reserve_tb", -1, ["Legal reserve"]),
        line("revenue", -1, ["Sales"], measure="credit"),
        line("cost_of_revenue", 1, ["Purchases"]),
        line("depreciation", 1, ["Depreciation expense"]),
        line("ga_salaries", 1, ["Salaries"]),
        line("ga_rent", 1, ["Rent"]),
        line("management_remuneration", 1, ["Management remuneration"]),
        line("finance_expense", 1, ["Finance charges"]),
        line("other_income", -1, ["Other income"]),
    ]
    return {
        "profile": "crown_v2",
        "lines": lines,
        "splits": [{"groups": R("Supplier balances"), "debit_to": "advances",
                    "credit_to": "other_payables_ex_tax", "debit_sign": 1, "credit_sign": 1}],
        "details": [
            {"key": "adv_staff", "parent": "advances", "label": "Staff advances", "groups": R("Staff advances"), "sign": 1},
            {"key": "op_supplier", "parent": "other_payables_ex_tax", "label": "Supplier payable",
             "groups": R("Supplier payable"), "sign": -1},
        ],
        "ignored": [],
    }


def setup(tmp_path, mapping=None, prior=None, layout=None):
    wb, ids, last, total = write_tb(tmp_path / "tb.xlsx")
    wb.save(tmp_path / "tb.xlsx")
    cfg = {
        "profile": "crown_v2", "entity_name": "TEST CLIENT LLC", "entity_short": "Test Client",
        "year": 2025, "prior_year": 2024, "currency": "AED", "tb_path": "tb.xlsx",
        "tb_layout": {"type": "tally", "sheet": "Trial Balance", "first_row": 2, "last_row": last,
                      "total_row": total},
        "tax": {"free_amount": 375000, "rate": 0.09},
        "legal_reserve": {"rate": 0.05, "cap_of_capital": 0.5},
        "prior_year_file": "prior.json",
    }
    if layout is not None:
        (tmp_path / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        cfg["layout_file"] = str(tmp_path / "layout.json")
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (tmp_path / "prior.json").write_text(json.dumps(prior or PRIOR), encoding="utf-8")
    (tmp_path / "mapping.json").write_text(json.dumps(mapping or default_mapping(ids)), encoding="utf-8")
    return tmp_path / "config.json", tmp_path / "mapping.json", ids


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v2")
    cfg, mp, _ = setup(tmp)
    return sv2.build_v2(cfg, mp)


def rows_of(res, statement):
    return res["statements"][statement]


def row(res, statement, label):
    return next(r for r in rows_of(res, statement) if r["label"] == label)


def note(res, key):
    return next(n for n in res["notes"] if n["key"] == key)


def note_row(res, key, label):
    return next(r for r in note(res, key)["rows"] if r["label"] == label)


def test_tb_values_sign_and_split(result):
    assert row(result, "financial_position", "Property, plant and equipment")["v25"] == 80000
    assert row(result, "financial_position", "Property, plant and equipment")["v24"] == 90000
    assert row(result, "financial_position", "Advances, deposits and other receivables")["v25"] == 7000


def test_debit_measure_uses_debit_movement(tmp_path):
    wb, ids, _, _ = write_tb(tmp_path / "tb.xlsx")
    wb.save(tmp_path / "tb.xlsx")
    mapping = default_mapping(ids)
    for ln in mapping["lines"]:
        if ln["key"] == "ga_rent":
            ln["measure"] = "debit"
    cfg, mp, _ = setup(tmp_path, mapping=mapping)
    res = sv2.build_v2(cfg, mp)
    assert note_row(res, "ga", "Rent")["v25"] == 45000


def test_expression_item_reads_2024_value(result):
    assert row(result, "cash_flows", "Cash and cash equivalents, beginning of the year")["v25"] == 180000


def test_optional_zero_row_hidden(result):
    labels = [r["label"] for r in rows_of(result, "profit_or_loss")]
    assert "Other Income" not in labels
    assert result["checks"]["rows_hidden"] >= 1


def test_balance_sheet_balances_both_years(result):
    c = result["checks"]
    assert c["bs_2025_balanced"] and c["bs_2025_diff"] == 0
    assert c["bs_2024_balanced"] and c["bs_2024_diff"] == 0


def test_cash_flow_ties(result):
    c = result["checks"]
    assert c["cash_flow_ties"]
    assert c["cash_flow_diff_2025"] == 0 and c["cash_flow_diff_2024"] == 0


def test_prior_controls_ok(result):
    assert all(v["ok"] for v in result["checks"]["prior_controls"].values())


def test_soce_rows_cast(result):
    rows = result["statements"]["changes_in_equity"]["rows"]
    running = None
    for r in rows:
        cells = [x or 0 for x in r["cells"]]
        if r["label"].startswith("As at"):
            running = cells
        elif r["total_row"]:
            assert cells == running, r["label"]
            running = cells
        else:
            running = [a + b for a, b in zip(running, cells)]
        assert r["total"] == sum(cells)
    assert result["checks"]["soce_closing_matches_bs"]


def test_notes_numbered_from_six(result):
    numbers = {n["key"]: n["number"] for n in result["notes"]}
    assert numbers["share_capital"] == "2"
    rest = [int(n["number"]) for n in result["notes"] if n["key"] != "share_capital"]
    assert rest == list(range(6, 6 + len(rest)))
    assert numbers["ppe"] == "6"


def test_detail_other_row_both_years(result):
    other = note_row(result, "advances", "Other")
    assert other["v25"] == 3000 and other["v24"] == 2500


def test_unmapped_balance_raises(tmp_path):
    wb, ids, _, _ = write_tb(tmp_path / "tb.xlsx")
    wb.save(tmp_path / "tb.xlsx")
    mapping = default_mapping(ids)
    mapping["lines"] = [ln for ln in mapping["lines"] if ln["key"] != "cash"]
    cfg, mp, _ = setup(tmp_path, mapping=mapping)
    with pytest.raises(ValueError, match="not mapped"):
        sv2.build_v2(cfg, mp)


def test_leaf_mapped_twice_raises(tmp_path):
    wb, ids, _, _ = write_tb(tmp_path / "tb.xlsx")
    wb.save(tmp_path / "tb.xlsx")
    mapping = default_mapping(ids)
    mapping["lines"].append({"key": "other_income", "label": "x", "accounts": [ids["Cost"]], "sign": 1})
    cfg, mp, _ = setup(tmp_path, mapping=mapping)
    with pytest.raises(ValueError, match="mapped twice"):
        sv2.build_v2(cfg, mp)


def test_cycle_in_layout_raises(tmp_path):
    layout = load_layout()
    layout["items"]["ppe"]["y25"] = "total_assets"
    cfg, mp, _ = setup(tmp_path, layout=layout)
    with pytest.raises(ValueError, match="cycle in layout"):
        sv2.build_v2(cfg, mp)


def test_given_item_missing_in_prior_is_zero(tmp_path):
    prior = copy.deepcopy(PRIOR)
    del prior["values"]["ga_salaries"]
    cfg, mp, _ = setup(tmp_path, prior=prior)
    res = sv2.build_v2(cfg, mp)
    assert note_row(res, "ga", "Salaries and benefits")["v24"] == 0


def test_load_accounts_returns_leaves_only(tmp_path):
    cfg, mp, ids = setup(tmp_path)
    accts = sv2.load_accounts(cfg)
    assert ids["Cost"] in accts and accts[ids["Cost"]]["close"] == 100000
    assert ids["Sundry debtors"] not in accts


def load_layout():
    return json.loads((ROOT / "layout_crown_v2.json").read_text(encoding="utf-8"))
