import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest

import make_queries_pdf as mq


def rule(rule_id, group):
    return {"id": rule_id, "group": group, "document": f"Doc {rule_id}", "why": f"Why {rule_id}", "when": "always"}


RULES = [rule("a", "2 Bank"), rule("b", "3 Receivables"), rule("c", "3 Receivables")]


def build(cfg):
    return mq.build_rows({}, RULES, {}, cfg)


def test_no_extra_requests_gives_same_rows_as_rules():
    expected = mq.select_rules({}, RULES, {})
    assert build({}) == expected
    assert build({"extra_requests": []}) == expected
    assert [r["id"] for r in expected] == ["a", "b", "c"]


def test_entry_in_existing_group_goes_last_in_that_group_with_balance():
    cfg = {"extra_requests": [{"group": "3 Receivables", "document": "Confirm the balance",
                               "why": "One odd balance", "balance": 1730362.86}]}
    groups = mq._grouped(build(cfg))
    assert [g for g, _, _ in groups] == ["2 Bank", "3 Receivables"]
    group, first_no, rows = groups[1]
    assert first_no == 2
    assert [r["id"] for r in rows] == ["b", "c", None]
    extra = rows[-1]
    assert extra["document"] == "Confirm the balance"
    assert extra["why"] == "One odd balance"
    assert mq._money(extra["balance"]) == "1,730,362.86"
    assert first_no + len(rows) - 1 == 4


def test_entry_without_balance_has_none_and_new_group_sorts_by_number():
    cfg = {"extra_requests": [
        {"group": "10 Late item", "document": "Late doc", "why": "Late why"},
        {"group": "1 Licences", "document": "Licence", "why": "Licence why", "balance": 0},
    ]}
    groups = mq._grouped(build(cfg))
    assert [g for g, _, _ in groups] == ["1 Licences", "2 Bank", "3 Receivables", "10 Late item"]
    assert [first for _, first, _ in groups] == [1, 2, 3, 5]
    assert groups[0][2][0]["balance"] == 0.0
    assert groups[3][2][0]["balance"] is None


@pytest.mark.parametrize("bad", [
    {"document": "d", "why": "w"},
    {"group": "3 Receivables", "why": "w"},
    {"group": "3 Receivables", "document": "d"},
    {"group": "3 Receivables", "document": "  ", "why": "w"},
    {"group": "Receivables", "document": "d", "why": "w"},
    {"group": " 3 Receivables", "document": "d", "why": "w"},
    {"group": "3 Receivables", "document": "d", "why": "w", "balance": "1000"},
])
def test_bad_entry_raises_value_error_naming_index(bad):
    cfg = {"extra_requests": [{"group": "3 Receivables", "document": "ok", "why": "ok"}, bad]}
    with pytest.raises(ValueError, match="extra_requests entry 1"):
        build(cfg)
