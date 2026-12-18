import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import statements_v2 as sv2


def _line(item, label, exact):
    return {"t": "line", "item": item, "label": label, "r25": sv2.rnd(exact), "r24": sv2.rnd(exact)}


def _sub(item, label, of):
    return {"t": "sub", "item": item, "label": label, "r25": None, "r24": None, "of": of}


def _total(item, label):
    return {"t": "total", "item": item, "label": label, "r25": None, "r24": None}


def _rows():
    return [
        _line("etb", "Employees' terminal benefits", 38969.89),
        _sub("total_noncurrent_liabilities", "Total non-current liabilities", ["total_noncurrent_liabilities"]),
        _line("trade_payables", "Trade payables", 3058261.04),
        _line("due_to_rp", "Due to related parties", 2050813.72),
        _line("other_payables", "Other payables, accruals and provisions", 1847954.66),
        _sub("total_current_liabilities", "Total current liabilities", ["total_current_liabilities"]),
        _line("share_capital", "Share capital", 1516244.48),
        _sub("total_equity", "Total equity", ["total_equity"]),
        _total("total_equity_and_liabilities", "Total Equity and Liabilities"),
    ]


ITEMS = {
    "total_noncurrent_liabilities": {"src": "expr", "y25": "etb"},
    "total_current_liabilities": {"src": "expr", "y25": "trade_payables + due_to_rp + other_payables"},
    "total_equity": {"src": "expr", "y25": "share_capital"},
    "total_equity_and_liabilities": {
        "src": "expr", "y25": "total_equity + total_noncurrent_liabilities + total_current_liabilities"},
}

V = {
    "25": {"total_noncurrent_liabilities": 38969.89, "total_current_liabilities": 6957029.42,
           "total_equity": 1516244.48, "total_equity_and_liabilities": 8512243.79},
    "24": {"total_noncurrent_liabilities": 38969.89, "total_current_liabilities": 6957029.42,
           "total_equity": 1516244.48, "total_equity_and_liabilities": 8512243.79},
}


def test_foot_resolves_conflict_in_favour_of_outer_total():
    rows = _rows()
    adj = []
    residual = sv2.foot(rows, ITEMS, V, "financial_position", adj)

    by_item = {r["item"]: r for r in rows if r["t"] in ("sub", "total")}
    lines = {r["item"]: r for r in rows if r["t"] == "line"}

    assert residual == []
    assert by_item["total_equity_and_liabilities"]["r25"] == 8512244
    assert lines["trade_payables"]["r25"] == 3058261
    assert by_item["total_current_liabilities"]["r25"] == 6957030
    assert by_item["total_current_liabilities"]["r25"] - 6957029 == 1

    shown = (lines["etb"]["r25"] + by_item["total_current_liabilities"]["r25"]
             + lines["share_capital"]["r25"])
    assert shown == by_item["total_equity_and_liabilities"]["r25"] == 8512244

    deviations = [a for a in adj if a["total"] == "Total current liabilities" and a["year"] == "25"]
    assert len(deviations) == 1
    assert deviations[0]["amount"] == 1
    assert deviations[0]["line"] == ""
