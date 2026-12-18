import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest
from pypdf import PdfReader

import make_queries_pdf as mq
import statements_v2 as sv2
from test_statements_v2_cast import TWO_AED_GAP, build, case


@pytest.fixture(scope="module")
def v2_dir(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("queries_v2")
    build(tmp, case(**TWO_AED_GAP))
    return tmp


@pytest.fixture(scope="module")
def run(v2_dir, tmp_path_factory):
    out = tmp_path_factory.mktemp("queries_v2_out")
    mq.main(str(v2_dir / "config.json"), str(v2_dir / "mapping.json"), str(out))
    return out


def _single(folder, pattern):
    found = list(folder.glob(pattern))
    assert len(found) == 1, pattern
    return found[0]


def test_request_pdf_and_internal_points_written(run):
    pdf = _single(run, "Document_Request_*.pdf")
    assert len(PdfReader(str(pdf)).pages) >= 1
    _single(run, "Internal_Points_*.md")


def test_internal_points_show_profit_before_tax(v2_dir, run):
    res = sv2.build_v2(v2_dir / "config.json", v2_dir / "mapping.json")
    pbt = next(r["v25"] for r in res["statements"]["profit_or_loss"] if r["item"] == "pbt")
    text = _single(run, "Internal_Points_*.md").read_text(encoding="utf-8")
    assert "Profit before tax" in text
    assert f"{pbt:,.2f}" in text
    assert "Accounts with no mapping: 0" in text
    assert "Total of closing balances: AED 0.00 (zero)" in text


def test_internal_points_list_opposite_side_balance(v2_dir, tmp_path):
    out = tmp_path / "out"
    mq.main(str(v2_dir / "config.json"), str(v2_dir / "mapping.json"), str(out))
    text = _single(out, "Internal_Points_*.md").read_text(encoding="utf-8")
    assert "Accounts with closing balance above AED 1.00 opposite to their normal side: 0" in text

    flipped = tmp_path / "flipped"
    flipped.mkdir()
    build(flipped, case(**dict(TWO_AED_GAP, advances=-50.0)))
    mq.main(str(flipped / "config.json"), str(flipped / "mapping.json"), str(tmp_path / "out2"))
    text = _single(tmp_path / "out2", "Internal_Points_*.md").read_text(encoding="utf-8")
    assert "Staff advances: closing -50.00 (normal side debit)" in text


def test_name_match_rule_fires_for_synthetic_leaf(v2_dir):
    cfg = v2_dir / "config.json"
    tb = sv2.load_accounts(cfg)
    rows = mq.select_rules(tb, mq.load_rules(), {})
    assert "related_balance_confirmation" in {r["id"] for r in rows}
