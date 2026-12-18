import json
import math
from pathlib import Path

from parse_tb import read_tb

YEARS = ("2025", "2024")
COL = {"2025": "close", "2024": "open"}
ON_DEMAND = "On demand or less than 1 year"


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def line_accounts(entry, tb):
    if "range" in entry:
        lo, hi = entry["range"]
        return [a for a in tb if lo <= int(a) <= hi]
    return list(entry["accounts"])


def check_mapping(tb, mapping):
    problems = []
    keys = [e["key"] for e in mapping["lines"] + mapping["details"]]
    for k in sorted({k for k in keys if keys.count(k) > 1}):
        problems.append(f"line key {k} is used more than once")
    owners = {}
    for e in mapping["lines"]:
        for a in line_accounts(e, tb):
            owners.setdefault(a, []).append(e["key"])
        for a in e.get("accounts", []):
            if a not in tb:
                problems.append(f"account {a} ({e['key']}) is not in the trial balance")
    ignored = {i["account"] for i in mapping.get("ignored", [])}
    for a, owned in sorted(owners.items()):
        if len(owned) > 1:
            problems.append(f"account {a} is mapped twice: {', '.join(owned)}")
        if a in ignored:
            problems.append(f"account {a} is both mapped and ignored")
    for a in sorted(tb):
        if a not in owners and a not in ignored:
            problems.append(f"account {a} is not mapped")
        if a in ignored and (tb[a]["open"] or tb[a]["close"]):
            problems.append(f"ignored account {a} has a balance")
    if problems:
        raise ValueError("mapping check failed:\n  " + "\n  ".join(problems))


def rnd(x):
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def P(*rows, s=1):
    return [(r, s) for r in rows]


def foot(pending, adj):
    applied = []
    for y in YEARS:
        for _ in range(20):
            changed = False
            for t, parts in pending:
                if t[y] is None:
                    continue
                d = rnd(t[y]) - sum(s * p["rounded"][y] for p, s in parts)
                if d:
                    p, s = max(parts, key=lambda ps: abs(ps[0][y]))
                    p["rounded"][y] += s * d
                    applied.append((p, y, s * d))
                    adj.append({"total": t["label"], "year": y, "line": p["label"], "amount": d})
                    changed = True
            if not changed:
                break
        for t, parts in pending:
            if t[y] is not None:
                t["rounded"][y] = sum(s * p["rounded"][y] for p, s in parts)
    return applied


def propagate(applied, notes):
    for p, y, delta in applied:
        no = p.get("note")
        if not no or no not in notes:
            continue
        note = notes[no]
        if "lines" not in note or any(p is ln for ln in note["lines"]):
            continue
        cands = [ln for ln in note["lines"] if y in ln["rounded"]]
        target = max(cands, key=lambda ln: abs(ln[y] or 0))
        target["rounded"][y] += delta
        total = note.get("total")
        if total and y in total["rounded"]:
            total["rounded"][y] += delta


def cast_cash_flow(wc, operating, investing, financing, other, operating_totals, net_total, opening, closing, adj):
    def printed(lines):
        return sum(ln["rounded"]["2025"] for ln in lines)

    gap = closing["rounded"]["2025"] - (opening["rounded"]["2025"] + net_total["rounded"]["2025"])
    if gap:
        target = max(wc, key=lambda ln: abs(ln["rounded"]["2025"]))
        target["rounded"]["2025"] += gap
        adj.append({"total": "Cash flow cast", "year": "2025", "line": target["label"], "amount": gap})
    for t in operating_totals:
        t["rounded"]["2025"] = printed(operating)
    net_total["rounded"]["2025"] = printed(operating) + printed(investing) + printed(financing) + printed(other)


def build(config_path, mapping_path):
    cfg = load_json(config_path)
    mapping = load_json(mapping_path)
    tb_path = Path(cfg["tb_path"])
    if not tb_path.is_absolute():
        tb_path = Path(config_path).resolve().parent / tb_path
    tb = read_tb(tb_path, cfg["tb_layout"])
    check_mapping(tb, mapping)
    items = {e["key"]: e for e in mapping["lines"] + mapping["details"]}
    TAX_FREE, TAX_RATE = cfg["tax"]["free_amount"], cfg["tax"]["rate"]
    LEGAL_RATE, LEGAL_CAP = cfg["legal_reserve"]["rate"], cfg["legal_reserve"]["cap_of_capital"]
    used, adj, pending = set(), [], []

    def accts_of(key):
        return line_accounts(items[key], tb)

    def keys_with_note(no):
        return [e["key"] for e in mapping["lines"] if e["note"] == no]

    def amt(accts, year, sign=1):
        used.update(accts)
        return round(sign * sum(tb[a][COL[year]] for a in accts), 2)

    def line(label, note, v25, v24=None):
        row = {"label": label, "note": note, "2025": v25, "2024": v24, "rounded": {}}
        for y in YEARS:
            if row[y] is not None:
                row["rounded"][y] = rnd(row[y])
        return row

    def leaf(label, note, accts, sign=1, both_years=True):
        return line(label, note, amt(accts, "2025", sign),
                    amt(accts, "2024", sign) if both_years else None)

    def tot(label, parts):
        row = {"label": label, "rounded": {}}
        for y in YEARS:
            row[y] = None if any(p[y] is None for p, _ in parts) else round(sum(s * p[y] for p, s in parts), 2)
        pending.append((row, parts))
        return row

    def entry(key):
        e = items[key]
        return leaf(e["label"], e["note"], accts_of(key), e["sign"], e.get("prior", True))

    rev = entry("sales")
    cogs = entry("purchases")
    dep = line("Depreciation", "6", 0.0)
    ga = [entry(k) for k in keys_with_note("20")]
    fin = [entry(k) for k in keys_with_note("21")]
    oi = entry("interest_income")
    oci = line("Other comprehensive income", "", 0.0)
    gross = tot("Gross profit", P(rev) + P(cogs, s=-1))
    ga_total = tot("General and administration expenses", P(*ga))
    fin_total = tot("Finance cost", P(*fin))
    pbt_parts = P(rev, oi) + P(cogs, dep, *ga, *fin, s=-1)
    pbt = tot("Profit before tax", pbt_parts)
    tax_v = round(max(0.0, pbt["2025"] - TAX_FREE) * TAX_RATE, 2)
    tax_15 = round(max(0.0, pbt["2025"] - TAX_FREE) * 0.15, 2)
    tax = line("Current tax", "", tax_v)
    np_t = tot("Net profit for the year", pbt_parts + P(tax, s=-1))
    tci = tot("Total comprehensive income", pbt_parts + P(tax, s=-1) + P(oci))

    np25 = np_t["2025"]
    sc = entry("share_capital")
    sc25 = amt(accts_of("share_capital"), "2025", -1)
    re_open = amt(accts_of("retained_opening"), "2024", -1)
    transfer = round(max(0.0, min(LEGAL_RATE * np25, LEGAL_CAP * sc25)), 2)
    re_close = round(re_open + np25 - transfer, 2)

    ppe = entry("ppe")
    inv = entry("inventories")
    tr = entry("trade_receivables")
    dfr = entry("due_from_rp")
    adv = entry("advances")
    cash = entry("cash")
    re = line("Retained earnings", "16", re_close, re_open)
    lr = line("Legal reserves", "17", transfer, 0.0)
    ebt = entry("employee_benefits")
    loan = entry("loan")
    tp = entry("trade_payables")
    dto = entry("due_to_rp")

    n15 = [entry(k) for k in keys_with_note("15")]
    tax_l15 = line("Corporate tax payable", "15", tax_v, 0.0)
    n15.append(tax_l15)
    n15_t = tot("Total other payables, accruals and provisions", P(*n15))
    other = line("Other payables, accruals and provisions", "15", n15_t["2025"], n15_t["2024"])
    other_ex = line("Other payables, accruals and provisions (excluding corporate tax)", "24",
                    round(n15_t["2025"] - tax_l15["2025"], 2), round(n15_t["2024"] - tax_l15["2024"], 2))

    ta = tot("Total assets", P(ppe, inv, tr, dfr, adv, cash))
    eq = tot("Total equity", P(sc, re, lr))
    liab = tot("Total liabilities", P(ebt, loan, tp, dto, other))
    eqli = tot("Total equity and liabilities", P(sc, re, lr, ebt, loan, tp, dto, other))

    sc_o = line("Share capital", "", sc["2024"])
    re_o = line("Retained earnings", "", re_open)
    lr_o = line("Legal reserves", "", 0.0)
    re_np = line("Net profit for the year", "", np25)
    re_tr = line("Transfer to legal reserves", "", -transfer)
    lr_tr = line("Transfer to legal reserves", "", transfer)
    soce_open = tot("Balance at 1 January 2025", P(sc_o, re_o, lr_o))
    soce_np = tot("Net profit for the year", P(re_np))
    soce_tr = tot("Transfer to legal reserves", P(re_tr, lr_tr))
    sc_c = tot("Share capital at 31 December 2025", P(sc_o))
    re_c = tot("Retained earnings at 31 December 2025", P(re_o, re_np, re_tr))
    lr_c = tot("Legal reserves at 31 December 2025", P(lr_o, lr_tr))
    close_total = tot("Total equity at 31 December 2025", P(sc_o, re_o, lr_o, re_np, re_tr, lr_tr))
    changes_in_equity = [
        {"label": "Balance at 1 January 2025", "share_capital": sc_o, "retained_earnings": re_o,
         "legal_reserves": lr_o, "total": soce_open},
        {"label": "Net profit for the year", "share_capital": None, "retained_earnings": re_np,
         "legal_reserves": None, "total": soce_np},
        {"label": "Transfer to legal reserves", "share_capital": None, "retained_earnings": re_tr,
         "legal_reserves": lr_tr, "total": soce_tr},
        {"label": "Balance at 31 December 2025", "share_capital": sc_c, "retained_earnings": re_c,
         "legal_reserves": lr_c, "total": close_total},
    ]

    fin25 = fin_total["2025"]
    ebt_adj = round(ebt["2025"] - ebt["2024"], 2)
    c_pbt = line("Profit before tax", "", pbt["2025"])
    c_dep = line("Depreciation", "6", 0.0)
    c_fin = line("Finance cost", "21", fin25)
    c_ebt = line("Employees' terminal benefits", "12", ebt_adj)
    op_before = tot("Operating profit before working capital changes", P(c_pbt, c_dep, c_fin, c_ebt))
    wc = [
        line("(Increase)/decrease in trade receivables", "", round(-(tr["2025"] - tr["2024"]), 2)),
        line("(Increase)/decrease in advances, deposits and other receivables", "", round(-(adv["2025"] - adv["2024"]), 2)),
        line("(Increase)/decrease in due from related parties", "", round(-(dfr["2025"] - dfr["2024"]), 2)),
        line("(Increase)/decrease in inventories", "", round(-(inv["2025"] - inv["2024"]), 2)),
        line("Increase/(decrease) in trade payables", "", round(tp["2025"] - tp["2024"], 2)),
        line("Increase/(decrease) in due to related parties", "", round(dto["2025"] - dto["2024"], 2)),
        line("Increase/(decrease) in other payables excluding corporate tax", "",
             round(other_ex["2025"] - other_ex["2024"], 2)),
    ]
    a_leaves = [c_pbt, c_dep, c_fin, c_ebt] + wc
    cash_gen = tot("Cash generated from operating activities", P(*a_leaves))
    net_op = tot("Net cash generated from operating activities (A)", P(*a_leaves))
    c_ppe = line("Property, plant and equipment", "6", round(-(ppe["2025"] - ppe["2024"]), 2))
    inv_b = tot("Net cash used in investing activities (B)", P(c_ppe))
    c_fcp = line("Finance cost paid", "21", round(-fin25, 2))
    c_loan = line("Net movement in loan from shareholder", "13", round(loan["2025"] - loan["2024"], 2))
    fin_c = tot("Net cash from financing activities (C)", P(c_fcp, c_loan))
    beg = amt(accts_of("cash"), "2024")
    end = amt(accts_of("cash"), "2025")
    pre = round(sum(x["2025"] for x in a_leaves + [c_ppe, c_fcp, c_loan]), 2)
    gap = round(end - beg - pre, 2)
    ties = abs(beg + pre - end) <= 1.0
    plug = [] if ties else [line("Other movements (unreconciled)", "", gap)]
    net = tot("Net increase in cash and cash equivalents", P(*a_leaves, c_ppe, c_fcp, c_loan, *plug))
    c_beg = line("Cash at beginning of the year", "", beg)
    c_end = line("Cash at end of the year", "", end)

    notes = {}

    def note(no, title, lines, with_total=True):
        t = tot(f"Total {title.lower()}", P(*lines)) if with_total else None
        notes[no] = {"title": title, "lines": lines, "total": t}

    note("2", "Share capital", [sc])
    notes["6"] = {"title": "Property, plant and equipment", "lines": [
        line("Cost at 1 January", "6", amt(accts_of("ppe"), "2024"), None),
        line("Additions", "6", round(ppe["2025"] - amt(accts_of("ppe"), "2024"), 2), None),
        line("Cost at 31 December", "6", ppe["2025"], ppe["2024"]),
        line("Accumulated depreciation", "6", 0.0, 0.0),
        line("Net book value", "6", ppe["2025"], ppe["2024"]),
    ], "total": None}
    note("7", "Inventories", [entry("inventory_asset"), entry("inventory_interim")])
    note("8", "Trade receivables", [entry("trade_inland"), entry("trade_abroad")])
    note("9", "Related parties", [entry("rp_due_from"), entry("rp_due_to")], False)
    note("10", "Advances, deposits and other receivables", [
        entry("advance_outstanding_invoice"), entry("advance_invoice_receipt")])
    note("11", "Cash in hand and at banks", [entry("cash_in_hand"), entry("cash_at_banks")])
    note("12", "Employees' terminal benefits", [ebt], False)
    note("13", "Loan from shareholder", [loan], False)
    note("14", "Trade payables", [entry("payables_inland"), entry("payables_abroad")])
    notes["15"] = {"title": "Other payables, accruals and provisions", "lines": n15, "total": n15_t}
    re_o16 = line("Balance at 1 January", "16", re_open)
    re_roll = tot("Balance at 31 December", P(re_o16, re_np, re_tr))
    notes["16"] = {"title": "Retained earnings", "lines": [re_o16, re_np, re_tr], "total": re_roll}
    lr_o17 = line("Balance at 1 January", "17", 0.0)
    lr_roll = tot("Legal reserves balance at 31 December", P(lr_o17, lr_tr))
    notes["17"] = {"title": "Legal reserves", "lines": [lr_o17, lr_tr], "total": lr_roll}
    note("18", "Revenue", [rev])
    note("19", "Cost of revenue", [cogs])
    note("20", "General and administration expenses", ga)
    note("21", "Finance cost", fin)
    note("22", "Other income", [oi])

    def mrow(label, src, bucket):
        r = line(label, "24", src["2025"], src["2024"])
        r["bucket"] = bucket
        return r

    fa = [mrow("Trade receivables", tr, ON_DEMAND), mrow("Due from related parties", dfr, ON_DEMAND),
          mrow("Cash in hand and at banks", cash, ON_DEMAND), mrow("Advances, deposits and other receivables", adv, ON_DEMAND)]
    fl = [mrow("Trade payables", tp, ON_DEMAND), mrow("Due to related parties", dto, ON_DEMAND),
          mrow("Other payables, accruals and provisions (excluding corporate tax)", other_ex, ON_DEMAND),
          mrow("Loan from shareholder", loan, "More than 1 year")]
    notes["24"] = {"title": "Maturity analysis of financial instruments", "financial_assets": fa,
                   "financial_liabilities": fl,
                   "total_financial_assets": tot("Total financial assets", P(*fa)),
                   "total_financial_liabilities": tot("Total financial liabilities", P(*fl))}

    applied = foot(pending, adj)
    re_roll["2024"] = re_open
    re_roll["rounded"]["2024"] = rnd(re_open)
    lr_roll["2024"] = 0.0
    lr_roll["rounded"]["2024"] = 0
    propagate(applied, notes)
    c_beg["rounded"]["2025"] = cash["rounded"]["2024"]
    cast_cash_flow(wc, a_leaves, [c_ppe], [c_fcp, c_loan], plug, [cash_gen, net_op], net, c_beg, c_end, adj)

    opening_sum = round(sum(v["open"] for v in tb.values()), 2)
    closing_sum = round(sum(v["close"] for v in tb.values()), 2)
    unmapped = sorted(a for a, v in tb.items() if a not in used and (v["open"] or v["close"]))
    diff25 = round(ta["2025"] - eqli["2025"], 2)
    diff24 = round(ta["2024"] - eqli["2024"], 2)
    checks = {
        "closing_sum": closing_sum,
        "opening_diff": opening_sum,
        "unmapped": unmapped,
        "bs_2025_balanced": abs(diff25) <= 0.01,
        "bs_2025_diff": diff25,
        "bs_2024_balanced": abs(diff24) <= 0.01,
        "bs_2024_diff": diff24,
        "soce_closing_matches_bs": abs(close_total["2025"] - eq["2025"]) <= 0.01,
        "cash_flow_ties": ties,
        "cash_flow_plug": 0.0 if ties else gap,
        "rounding_adjustments": adj,
    }

    return {
        "entity": cfg["entity_short"],
        "currency": cfg["currency"],
        "checks": checks,
        "tax_if_15pct": tax_15,
        "statements": {
            "financial_position": {
                "assets": [ppe, inv, tr, dfr, adv, cash],
                "total_assets": ta,
                "equity": [sc, re, lr],
                "total_equity": eq,
                "non_current_liabilities": [ebt, loan],
                "current_liabilities": [tp, dto, other],
                "total_liabilities": liab,
                "total_equity_and_liabilities": eqli,
            },
            "profit_or_loss": {
                "revenue": rev,
                "cost_of_revenue": cogs,
                "gross_profit": gross,
                "general_administration": ga,
                "total_general_administration": ga_total,
                "depreciation": dep,
                "finance_cost": fin,
                "total_finance_cost": fin_total,
                "other_income": oi,
                "profit_before_tax": pbt,
                "current_tax": tax,
                "net_profit": np_t,
                "other_comprehensive_income": oci,
                "total_comprehensive_income": tci,
            },
            "changes_in_equity": changes_in_equity,
            "cash_flows": {
                "profit_before_tax": c_pbt,
                "adjustments": [c_dep, c_fin, c_ebt],
                "operating_profit_before_working_capital": op_before,
                "working_capital": wc,
                "cash_generated_from_operations": cash_gen,
                "net_cash_from_operating": net_op,
                "investing": [c_ppe],
                "net_cash_from_investing": inv_b,
                "financing": [c_fcp, c_loan],
                "net_cash_from_financing": fin_c,
                "other_movements": plug,
                "net_increase_in_cash": net,
                "cash_at_beginning": c_beg,
                "cash_at_end": c_end,
            },
        },
        "notes": notes,
    }
