import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from openpyxl import Workbook
from openpyxl.styles import Alignment

import statements_v2 as sv2

LINES = [
    ("ppe_cost", 1, "Cost"), ("ppe_accum", -1, "Accumulated depreciation"),
    ("trade_receivables", 1, "Trade debtors"), ("cash", 1, "Bank"), ("advances", 1, "Staff advances"),
    ("etb", -1, "ETB"), ("trade_payables", -1, "Trade creditors"),
    ("other_payables_ex_tax", -1, "Accruals"), ("share_capital", -1, "Capital"),
    ("sca", -1, "Shareholder current account"), ("retained_tb", -1, "Retained earnings"),
    ("revenue", -1, "Sales"), ("cost_of_revenue", 1, "Purchases"),
    ("depreciation", 1, "Depreciation expense"), ("ga_salaries", 1, "Salaries"),
]

PRIOR_2024 = {
    "ppe_cost": 1000, "ppe_accum": 200, "trade_receivables": 500, "advances": 100, "etb": 150,
    "trade_payables": 90, "other_payables_ex_tax": 200, "share_capital": 100000, "sca": 8000,
    "retained_earnings": 150000, "retained_open": 150000, "cash": 257040, "cf_begin": 257040,
}


def case(cost=1000.0, accum=2200.3, receivables=500.0, advances=100.0, payables=90.0,
         other=200.0, sca=8000.3, capital=100000, revenue=70000.4, cogs=50000.2, dep=2000.3,
         salaries=9000.1, etb=150.0):
    accum_close = -accum
    rest = [cost, accum_close, receivables, advances, -etb, -payables, -other, -capital, -sca,
            -150000, -revenue, cogs, dep, salaries]
    cash = -sum(rest)
    tb = [
        {"name": "Fixed assets", "children": [
            {"name": "Cost", "key": "ppe_cost", "close": cost},
            {"name": "Accumulated depreciation", "key": "ppe_accum", "close": accum_close}]},
        {"name": "Current assets", "children": [
            {"name": "Trade debtors", "key": "trade_receivables", "close": receivables},
            {"name": "Bank", "key": "cash", "close": cash},
            {"name": "Staff advances", "key": "advances", "close": advances}]},
        {"name": "Liabilities", "children": [
            {"name": "ETB", "key": "etb", "close": -etb},
            {"name": "Trade creditors", "key": "trade_payables", "close": -payables},
            {"name": "Accruals", "key": "other_payables_ex_tax", "close": -other}]},
        {"name": "Equity", "children": [
            {"name": "Capital", "key": "share_capital", "close": -capital},
            {"name": "Shareholder current account", "key": "sca", "close": -sca},
            {"name": "Retained earnings", "key": "retained_tb", "close": -150000}]},
        {"name": "Income statement", "children": [
            {"name": "Sales", "key": "revenue", "close": -revenue},
            {"name": "Purchases", "key": "cost_of_revenue", "close": cogs},
            {"name": "Depreciation expense", "key": "depreciation", "close": dep},
            {"name": "Salaries", "key": "ga_salaries", "close": salaries}]},
    ]
    return tb


def _sums(node):
    if "children" in node:
        tot = [0, 0, 0]
        for c in node["children"]:
            tot = [a + b for a, b in zip(tot, _sums(c))]
        return tot
    close = node["close"]
    return [max(close, 0), max(-close, 0), close]


def write_tb(path, tb):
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
        values(here, *_sums(node))

    for node in tb:
        emit(node, 0)
    wb.save(path)
    return ids, r - 1, r


def build(tmp_path, tb, prior=PRIOR_2024):
    ids, last, total = write_tb(tmp_path / "tb.xlsx", tb)
    cfg = {
        "profile": "crown_v2", "entity_name": "TEST CLIENT LLC", "entity_short": "Test Client",
        "year": 2025, "prior_year": 2024, "currency": "AED", "tb_path": "tb.xlsx",
        "tb_layout": {"type": "tally", "sheet": "Trial Balance", "first_row": 2, "last_row": last,
                      "total_row": total},
        "tax": {"free_amount": 375000, "rate": 0.09},
        "legal_reserve": {"rate": 0.05, "cap_of_capital": 0.5},
        "prior_year_file": "prior.json",
    }
    mapping = {
        "profile": "crown_v2",
        "lines": [{"key": key, "label": key, "accounts": [ids[name]], "sign": sign, "measure": "close"}
                  for key, sign, name in LINES],
        "splits": [], "details": [], "ignored": [],
    }
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (tmp_path / "prior.json").write_text(json.dumps({"values": prior}), encoding="utf-8")
    (tmp_path / "mapping.json").write_text(json.dumps(mapping), encoding="utf-8")
    return sv2.build_v2(tmp_path / "config.json", tmp_path / "mapping.json")


def cast_gap(res):
    return [a for a in res["checks"]["rounding_adjustments"] if a.get("total") == "Cash and cash equivalents, end of the year"]


TWO_AED_GAP = dict(cost=1500.5, receivables=500.2, advances=100.6, sca=8000.4, payables=90.4, other=200.2)


def _cf_items(res, key):
    return {r["item"]: r[key] for r in res["statements"]["cash_flows"] if r["item"] and r["t"] in ("line", "sub", "total")}


def _bs_cash(res):
    return next(r["v25"] for r in res["statements"]["financial_position"] if r["item"] == "cash")


def _pl_pbt(res, key="v25"):
    return next(r[key] for r in res["statements"]["profit_or_loss"] if r["item"] == "pbt")


def test_two_aed_gap_is_pushed_and_cash_flow_ties(tmp_path):
    res = build(tmp_path, case(**TWO_AED_GAP))
    c = res["checks"]
    pushes = cast_gap(res)
    assert len(pushes) == 1 and pushes[0]["amount"] == 2 and pushes[0]["year"] == "2025"
    assert c["cash_flow_ties"] is True
    assert c["cash_flow_diff_2025"] == 0 and c["cash_flow_diff_2024"] == 0
    assert _cf_items(res, "v25")["cf_end"] == _bs_cash(res)
    assert _cf_items(res, "v24")["cf_end"] == _cf_items(res, "v24")["cf_begin"] + _cf_items(res, "v24").get("cf_net", 0)


def test_cash_flow_pbt_equals_profit_or_loss_pbt(tmp_path):
    res = build(tmp_path, case(**TWO_AED_GAP))
    assert _cf_items(res, "v25")["pbt"] == _pl_pbt(res)
    assert _cf_items(res, "v24")["pbt"] == _pl_pbt(res, "v24")


@pytest.mark.parametrize("key", ["v25", "v24"])
def test_cash_flow_subtotals_equal_printed_lines(tmp_path, key):
    res = build(tmp_path, case(**TWO_AED_GAP))
    x = _cf_items(res, key)
    g = lambda name: x.get(name, 0)
    op = g("pbt") + g("depreciation") + g("finance_expense") + g("cf_etb")
    wc = sum(g(n) for n in ("cf_receivables", "cf_advances", "cf_due_from_rp", "cf_inventories",
                            "cf_trade_payables", "cf_due_to_rp", "cf_other_payables"))
    generated = op + wc
    operating = generated + g("cf_etb_paid") + g("cf_tax_paid")
    investing = g("cf_ppe") + g("cf_deposits_with_banks")
    financing = g("cf_sca") + g("cf_finance_paid") + g("cf_borrowings")
    expected = {"cf_op_before_wc": op, "cf_generated": generated, "cf_operating": operating,
                "cf_investing": investing, "cf_financing": financing,
                "cf_net": operating + investing + financing}
    for name, value in expected.items():
        assert (x[name] if name in x else 0) == value, name


def test_gap_above_3_aed_stays_untied(tmp_path):
    res = build(tmp_path, case(**dict(TWO_AED_GAP, capital=105000)))
    c = res["checks"]
    assert cast_gap(res) == []
    assert c["cash_flow_ties"] is False
    assert c["cash_flow_diff_2025"] > 3
