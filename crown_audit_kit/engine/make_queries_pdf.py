#!/usr/bin/env python3
"""Client document and information request (PDF), selected from the trial balance by query_rules.json.

Also writes an internal checks note (not for the client) next to it."""
import datetime
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import statements  # noqa: E402
import statements_v2  # noqa: E402
from parse_tb import read_tb  # noqa: E402

RULES_PATH = HERE / "query_rules.json"
FIRM = "Rank Accounting and Consultancy LLC"
MARGIN = 40
TABLE_WIDTHS = [30, 190, 170, 70, 55]
BOX = 10


def _wrap(pattern):
    if r"\b" in pattern:
        return pattern
    return rf"\b(?:{pattern})\b"


def load_rules(path=RULES_PATH):
    rules = statements.load_json(path)["rules"]
    for rule in rules:
        if rule.get("raw"):
            continue
        for key in ("patterns", "amount_from"):
            if key in rule:
                rule[key] = [_wrap(p) for p in rule[key]]
    return rules


def _name_hit(name, patterns):
    return any(re.search(p, str(name or ""), re.I) for p in patterns)


def _hits(tb, rule, patterns):
    out = []
    for a in tb:
        name = str(tb[a]["name"] or "")
        if not _name_hit(name, patterns) or _name_hit(name, rule.get("exclude", [])):
            continue
        close = tb[a]["close"]
        side = rule.get("side")
        if (side == "credit" and close >= 0) or (side == "debit" and close <= 0):
            continue
        if "hit_over" in rule and abs(close) <= rule["hit_over"]:
            continue
        out.append(a)
    return out


def _moved(acct, percent):
    if acct["open"] == 0:
        return acct["close"] != 0
    return abs(acct["close"] - acct["open"]) / abs(acct["open"]) * 100 > percent


def _held(context):
    return bool(context.get("prior_year_held", context.get("prior_year_pl", False)))


def _fires(tb, rule, context):
    when = rule["when"]
    if when == "always":
        return True
    if when == "no_prior_pl":
        return not _held(context)
    if when == "prior_year_held":
        return _held(context)
    hits = _hits(tb, rule, rule["patterns"])
    if when == "name_match":
        return bool(hits) or _item_hit(rule, context)
    if when == "balance_over":
        return any(abs(tb[a]["close"]) > rule["min_abs"] for a in hits)
    if when == "change_over":
        return any(_moved(tb[a], rule["percent"]) for a in hits)
    raise ValueError(f"rule {rule['id']}: unknown when {when!r}")


def _money(v):
    return f"{v:,.2f}"


def _amount(tb, accts, mode):
    closes = [tb[a]["close"] for a in accts]
    if mode == "abs_sum":
        value = abs(sum(closes))
    elif mode == "debit_sum":
        value = sum(c for c in closes if c > 0)
    elif mode == "credit_sum":
        value = sum(-c for c in closes if c < 0)
    else:
        raise ValueError(f"unknown balance_mode {mode!r}")
    return round(value, 2)


def _item_keys(rule):
    return rule["item"] if isinstance(rule["item"], list) else [rule["item"]]


def _item_hit(rule, context):
    items = context.get("items")
    if "item" not in rule or items is None:
        return False
    return any(abs(items[k]) > 1.0 for k in _item_keys(rule))


def _balance(tb, rule, context):
    items = context.get("items")
    if "item" in rule and items is not None:
        value = round(sum(abs(items[k]) for k in _item_keys(rule)), 2)
    elif "amount_from" in rule:
        value = _amount(tb, _hits(tb, rule, rule["amount_from"]), rule.get("balance_mode", "abs_sum"))
    else:
        return None
    return value or None


def _fill(text, balance):
    if "{amount}" not in text:
        return text
    if balance is None:
        return re.sub(r"\s*[^.]*\{amount\}\.?", "", text).strip()
    return text.replace("{amount}", f"AED {_money(balance)}")


def select_rules(tb, rules, context=None):
    context = context or {}
    rows = []
    for rule in rules:
        if not _fires(tb, rule, context):
            continue
        balance = _balance(tb, rule, context)
        rows.append({"id": rule["id"], "group": rule["group"], "document": _fill(rule["document"], balance),
                     "why": rule["why"], "balance": balance})
    return rows


def extra_rows(cfg):
    rows = []
    for i, entry in enumerate(cfg.get("extra_requests") or []):
        where = f"extra_requests entry {i}"
        if not isinstance(entry, dict):
            raise ValueError(f"{where}: must be an object")
        for key in ("group", "document", "why"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise ValueError(f"{where}: '{key}' is required text")
        if not re.fullmatch(r"\d+ \S.*", entry["group"]):
            raise ValueError(f"{where}: group {entry['group']!r} must be '<number> <title>'")
        balance = entry.get("balance")
        if balance is not None and (isinstance(balance, bool) or not isinstance(balance, (int, float))):
            raise ValueError(f"{where}: 'balance' must be a number or missing")
        rows.append({"id": None, "group": entry["group"], "document": entry["document"],
                     "why": entry["why"], "balance": None if balance is None else float(balance)})
    return rows


def build_rows(tb, rules, context, cfg):
    return select_rules(tb, rules, context) + extra_rows(cfg)


def v2_items(cfg_path, mapping_path):
    cfg, base = statements_v2._config(cfg_path)
    layout_path = (statements_v2._at(base, cfg["layout_file"]) if "layout_file" in cfg
                   else statements_v2.HERE / "layout_crown_v2.json")
    layout = statements_v2.load_json(layout_path)
    mapping = statements_v2.load_json(mapping_path)
    mode = statements_v2.comparatives_mode(cfg)
    prior = statements_v2.load_prior(cfg, base, mode)
    accounts, tree = statements_v2._read_accounts(cfg, base)
    tb, _ = statements_v2.tb_values(layout, mapping, accounts, tree, prior, mode)
    consts = {"TAX_FREE": cfg["tax"]["free_amount"], "TAX_RATE": cfg["tax"]["rate"],
              "LEGAL_RATE": cfg["legal_reserve"]["rate"], "LEGAL_CAP": cfg["legal_reserve"]["cap_of_capital"]}
    ev = statements_v2.Items(layout, tb, prior, consts, mode)
    return {key: ev.get(key, "25") for key in layout["items"]}


def rule_context(cfg, cfg_path, mapping_path):
    v2 = cfg.get("profile") == "crown_v2"
    prior_file_ok = False
    if cfg.get("prior_year_file"):
        prior = Path(cfg["prior_year_file"])
        prior_file_ok = (prior if prior.is_absolute() else Path(cfg_path).parent / prior).exists()
    single_year = v2 and cfg.get("comparatives", "given") == "none"
    held = bool(cfg.get("prior_year_pl")) and (prior_file_ok or not v2) and not single_year
    return {"prior_year_held": held, "items": v2_items(cfg_path, mapping_path) if v2 else None}


def _group_key(group):
    number, title = group.split(" ", 1)
    return int(number), title


def _styles():
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=9, leading=11)
    return {
        "base": base,
        "cell": ParagraphStyle("cell", parent=base, fontSize=9, leading=11),
        "head": ParagraphStyle("head", parent=base, fontName="Helvetica-Bold"),
        "right": ParagraphStyle("right", parent=base, alignment=2),
        "firm": ParagraphStyle("firm", parent=base, fontName="Helvetica-Bold", fontSize=10),
        "title": ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=16,
                                leading=20, spaceBefore=10, spaceAfter=6),
        "heading": ParagraphStyle("heading", parent=base, fontName="Helvetica-Bold", fontSize=10.5,
                                  leading=13, spaceBefore=10, spaceAfter=4, keepWithNext=1),
    }


def _footer_canvas(entity_name, totals):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            totals.append(len(self._pages))
            for state in self._pages:
                self.__dict__.update(state)
                self.saveState()
                self.setFont("Helvetica", 8)
                self.drawString(MARGIN, 25, entity_name)
                self.drawRightString(A4[0] - MARGIN, 25, f"Page {self._pageNumber} of {totals[0]}")
                self.restoreState()
                super().showPage()
            super().save()

    return NumberedCanvas


def _grouped(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row["group"], []).append(row)
    out, n = [], 0
    for group in sorted(groups, key=_group_key):
        out.append((group, n + 1, groups[group]))
        n += len(groups[group])
    return out


def _group_table(rows, first_no, st):
    header = [Paragraph(h, st["head"]) for h in
              ["No.", "Document or information requested", "Why we need it", "Balance AED", "Received"]]
    data = [header]
    for n, row in enumerate(rows, start=first_no):
        bal = "" if row["balance"] is None else _money(row["balance"])
        box = Drawing(BOX, BOX)
        box.add(Rect(0, 0, BOX, BOX, strokeColor=colors.black, fillColor=None))
        data.append([Paragraph(str(n), st["cell"]),
                     Paragraph(escape(row["document"]), st["cell"]),
                     Paragraph(escape(row["why"]), st["cell"]),
                     Paragraph(bal, st["right"]),
                     box])
    table = Table(data, colWidths=TABLE_WIDTHS, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6E6E6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (4, 1), (4, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _build_pdf(cfg, rows, out_path, date):
    st = _styles()
    entity = cfg["entity_name"]
    totals = []
    story = [
        Paragraph(escape(FIRM), st["firm"]),
        Paragraph("Document and information request", st["title"]),
        Paragraph(f"<b>Client:</b> {escape(entity)}", st["base"]),
        Paragraph(f"Financial statements for the year ended 31 December {cfg['year']}", st["base"]),
        Paragraph(f"Date: {date.strftime('%d %B %Y')}", st["base"]),
        Spacer(1, 8),
        Paragraph(
            f"We are preparing the financial statements for the year ended 31 December {cfg['year']}. "
            "To finish the work, please send us the documents and information listed below, or tell us "
            "if an item does not apply. Balances are shown as positive amounts, taken from the trial "
            "balance at year end.", st["base"]),
        Spacer(1, 8),
        Paragraph("Please send by: ____________________", st["base"]),
    ]
    for group, first_no, group_rows in _grouped(rows):
        number, title = _group_key(group)
        story.append(Paragraph(f"{number}. {escape(title)}", st["heading"]))
        story.append(_group_table(group_rows, first_no, st))
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=45, title="Document and information request",
                            author=FIRM)
    doc.build(story, canvasmaker=_footer_canvas(entity, totals))
    return totals[0]


def _mapping_signs(tb, mapping):
    signs = {}
    for entry in mapping["lines"] + mapping["details"]:
        for a in statements.line_accounts(entry, tb):
            signs.setdefault(a, entry["sign"])
    ignored = {i["account"] for i in mapping.get("ignored", [])}
    unmapped = [a for a in sorted(tb) if a not in signs and a not in ignored]
    return signs, unmapped


def _internal_note_v2(cfg, cfg_path, tb, mapping_path, out_path):
    mapping = statements.load_json(mapping_path)
    data = statements_v2.build_v2(str(cfg_path), str(mapping_path))
    pbt = next(r["v25"] for r in data["statements"]["profit_or_loss"] if r["item"] == "pbt")
    free, rate = cfg["tax"]["free_amount"], cfg["tax"]["rate"]
    taxable = max(0.0, pbt - free)
    total = round(sum(v["close"] for v in tb.values()), 2) or 0.0
    signs, unmapped = statements_v2.mapped_leaves(cfg_path, mapping)
    opposite = sorted((a for a in signs if abs(tb[a]["close"]) > 1.0 and signs[a] * tb[a]["close"] < 0),
                      key=lambda a: -abs(tb[a]["close"]))
    controls = data["checks"]["prior_controls"]
    failed = [k for k, c in controls.items() if not c["ok"]]
    controls_text = ("not applicable, single-year run" if data["years"]["prior"] is None
                     else "none in the prior year file" if not controls
                     else f"all {len(controls)} ok" if not failed
                     else f"{len(failed)} of {len(controls)} failed: {', '.join(failed)}")
    lines = [
        f"# Internal points, not for the client: {cfg['entity_name']}, year {cfg['year']}",
        "",
        f"- Profit before tax: AED {_money(pbt)}",
        f"- Tax at {rate * 100:g} percent over AED {free:,} free amount: AED {_money(round(taxable * rate, 2))}",
        f"- Tax at 15 percent over AED {free:,} free amount: AED {_money(round(taxable * 0.15, 2))}",
        f"- Total of closing balances: AED {_money(total)} "
        f"({'zero' if abs(total) < 0.005 else 'NOT zero'})",
        f"- Accounts with no mapping: {len(unmapped)}" + (f" ({', '.join(unmapped)})" if unmapped else ""),
        f"- 2024 controls: {controls_text}",
        f"- Accounts with closing balance above AED 1.00 opposite to their normal side: {len(opposite)}",
    ]
    for a in opposite[:30]:
        side = "debit" if signs[a] > 0 else "credit"
        lines.append(f"  - {a} {tb[a]['name']}: closing {_money(tb[a]['close'])} (normal side {side})")
    if len(opposite) > 30:
        lines.append(f"  - {len(opposite) - 30} more not listed")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _internal_note(cfg, cfg_path, tb, mapping_path, out_path):
    if cfg.get("profile") == "crown_v2":
        return _internal_note_v2(cfg, cfg_path, tb, mapping_path, out_path)
    mapping = statements.load_json(mapping_path)
    data = statements.build(str(cfg_path), str(mapping_path))
    pbt = data["statements"]["profit_or_loss"]["profit_before_tax"]["2025"]
    free, rate = cfg["tax"]["free_amount"], cfg["tax"]["rate"]
    taxable = max(0.0, pbt - free)
    total = round(sum(v["close"] for v in tb.values()), 2)
    signs, unmapped = _mapping_signs(tb, mapping)
    opposite = [a for a in sorted(tb) if a in signs and tb[a]["close"] != 0
                and (signs[a] > 0) != (tb[a]["close"] > 0)]
    lines = [
        f"# Internal points, not for the client: {cfg['entity_name']}, year {cfg['year']}",
        "",
        f"- Profit before tax: AED {_money(pbt)}",
        f"- Tax at {rate * 100:g} percent over AED {free:,} free amount: AED {_money(round(taxable * rate, 2))}",
        f"- Tax at 15 percent over AED {free:,} free amount: AED {_money(round(taxable * 0.15, 2))}",
        f"- Total of closing balances: AED {_money(total)} "
        f"({'zero' if abs(total) < 0.005 else 'NOT zero'})",
        f"- Accounts with no mapping: {len(unmapped)}" + (f" ({', '.join(unmapped)})" if unmapped else ""),
        f"- Accounts with closing balance opposite to their normal side: {len(opposite)}",
    ]
    for a in opposite:
        acct = tb[a]
        side = "debit" if signs[a] > 0 else "credit"
        lines.append(f"  - {a} {acct['name']}: closing {_money(acct['close'])} (normal side {side})")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(config_path, mapping_path, out_dir, rules_path=RULES_PATH, date=None):
    cfg_path = Path(config_path).resolve()
    mapping_path = Path(mapping_path).resolve()
    cfg = statements.load_json(cfg_path)
    tb_path = Path(cfg["tb_path"])
    if not tb_path.is_absolute():
        tb_path = cfg_path.parent / tb_path
    if cfg.get("profile") == "crown_v2":
        import statements_v2
        tb = statements_v2.load_accounts(cfg_path)
    else:
        tb = read_tb(tb_path, cfg["tb_layout"])

    rows = build_rows(tb, load_rules(rules_path), rule_context(cfg, cfg_path, mapping_path), cfg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{cfg['entity_short'].replace(' ', '')}_{cfg['year']}"
    pdf_path = out / f"Document_Request_{stem}.pdf"
    md_path = out / f"Internal_Points_{stem}.md"
    pages = _build_pdf(cfg, rows, pdf_path, date or datetime.date.today())
    _internal_note(cfg, cfg_path, tb, mapping_path, md_path)
    return f"{pdf_path} ({len(rows)} rows, {pages} pages); internal points {md_path}"


if __name__ == "__main__":
    cfg_arg, map_arg, out_arg = sys.argv[1:4]
    print(main(cfg_arg, map_arg, out_arg))
