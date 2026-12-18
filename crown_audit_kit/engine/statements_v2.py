"""crown_v2 statements: evaluates layout_crown_v2.json over a Tally trial balance, the mapping and prior_year.json."""
import ast
import json
from pathlib import Path

from parse_tally import read_tally, tb_tree_to_accounts
from statements import rnd

HERE = Path(__file__).resolve().parent
CONSTANTS = ("TAX_FREE", "TAX_RATE", "LEGAL_RATE", "LEGAL_CAP")
FUNCTIONS = {"max": max, "min": min, "abs": abs}
ALWAYS_SHOW = {"revenue", "share_capital", "retained_earnings", "cash", "pbt", "cf_begin"}
FINAL_TOTALS = {"total_assets", "total_equity_and_liabilities", "net_profit", "cf_net"}
COMPARATIVES = ("given", "none")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _at(base, path):
    p = Path(path)
    return p if p.is_absolute() else Path(base) / p


def comparatives_mode(cfg):
    mode = cfg.get("comparatives", "given")
    if mode not in COMPARATIVES:
        raise ValueError(f"comparatives must be one of {COMPARATIVES}, not {mode!r}")
    return mode


def load_prior(cfg, base, mode):
    if mode == "none":
        return {}
    return load_json(_at(base, cfg["prior_year_file"]))


def _config(config_path):
    cfg_path = Path(config_path).resolve()
    cfg = load_json(cfg_path)
    if cfg.get("profile") != "crown_v2":
        raise ValueError(f"{cfg_path.name}: profile must be crown_v2")
    if cfg.get("tb_layout", {}).get("type") != "tally":
        raise ValueError(f"{cfg_path.name}: crown_v2 needs tb_layout with type tally")
    return cfg, cfg_path.parent


def _read_accounts(cfg, base):
    layout = {k: v for k, v in cfg["tb_layout"].items() if k != "type"}
    parsed = read_tally(_at(base, cfg["tb_path"]), layout)
    accounts = tb_tree_to_accounts(parsed)
    rows = {f"r{r['row']}": r for r in parsed["rows"]}
    for key, acc in accounts.items():
        acc["debit"] = rows[key]["debit"]
        acc["credit"] = rows[key]["credit"]
    tree = {f"r{r['row']}": [f"r{c}" for c in r["children"]] for r in parsed["rows"]}
    return accounts, tree


def _leaves(ids, tree):
    out = []
    stack = list(reversed(ids))
    while stack:
        i = stack.pop()
        if i not in tree:
            raise ValueError(f"{i} is not a row of the trial balance")
        if tree[i]:
            stack.extend(reversed(tree[i]))
        else:
            out.append(i)
    return list(dict.fromkeys(out))


def _line_ids(line):
    return line.get("groups", []) + line.get("accounts", [])


def _line_value(line, accounts, tree, year):
    measure = line.get("measure", "close")
    total = 0.0
    for leaf in _leaves(_line_ids(line), tree):
        a = accounts[leaf]
        if measure == "close":
            total += line.get("sign", 1) * a["close" if year == "25" else "open"]
        elif measure == "debit":
            total += a["debit"]
        elif measure == "credit":
            total += a["credit"]
        else:
            raise ValueError(f"unknown measure {measure!r} for {line['key']}")
    return total


def _split_values(splits, accounts, tree, year):
    out = {}
    field = "close" if year == "25" else "open"
    for sp in splits:
        for leaf in _leaves(sp["groups"], tree):
            x = accounts[leaf][field]
            if x > 0:
                target, amount = sp["debit_to"], sp.get("debit_sign", 1) * x
            elif x < 0:
                target, amount = sp["credit_to"], sp.get("credit_sign", 1) * -x
            else:
                continue
            out[target] = out.get(target, 0.0) + amount
    return out


def check_mapping(accounts, tree, mapping, layout):
    items = layout["items"]
    tb_keys = {k for k, s in items.items() if s["src"] == "tb"}
    problems = []
    keys = [ln["key"] for ln in mapping["lines"]]
    for k in sorted({k for k in keys if keys.count(k) > 1}):
        problems.append(f"line key {k} is used more than once")
    for k in keys:
        if k not in tb_keys:
            problems.append(f"line key {k} is not a tb item of the layout")
    owners = {}
    for ln in mapping["lines"]:
        for leaf in set(_leaves(_line_ids(ln), tree)):
            owners.setdefault(leaf, []).append(ln["key"])
    for sp in mapping.get("splits", []):
        for target in (sp["debit_to"], sp["credit_to"]):
            if target not in tb_keys:
                problems.append(f"split target {target} is not a tb item of the layout")
        for leaf in set(_leaves(sp["groups"], tree)):
            owners.setdefault(leaf, []).append(f"split {sp['debit_to']}/{sp['credit_to']}")
    ignored = set(mapping.get("ignored", []))
    for leaf, who in sorted(owners.items()):
        if len(who) > 1:
            problems.append(f"account {leaf} is mapped twice: {', '.join(who)}")
        if leaf in ignored:
            problems.append(f"account {leaf} is both mapped and ignored")
    for leaf in sorted(ignored):
        if leaf not in accounts:
            problems.append(f"ignored account {leaf} is not a leaf of the trial balance")
        elif accounts[leaf]["open"] or accounts[leaf]["close"]:
            problems.append(f"ignored account {leaf} has a balance")
    for leaf, acc in sorted(accounts.items()):
        if leaf not in owners and leaf not in ignored and (acc["open"] or acc["close"]):
            problems.append(f"account {leaf} ({acc['name']}) has a balance but is not mapped")
    seen = {}
    for d in mapping.get("details", []):
        if d["parent"] not in items:
            problems.append(f"detail {d['key']} parent {d['parent']} is not a layout item")
        for leaf in set(_leaves(d["groups"], tree)):
            if (d["parent"], leaf) in seen:
                problems.append(f"account {leaf} is in two details of {d['parent']}")
            seen[(d["parent"], leaf)] = d["key"]
    if problems:
        raise ValueError("mapping check failed:\n  " + "\n  ".join(problems))


def tb_values(layout, mapping, accounts, tree, prior, comparatives="given"):
    lines = {}
    for ln in mapping["lines"]:
        lines.setdefault(ln["key"], []).append(ln)
    splits = mapping.get("splits", [])
    targets = {sp[k] for sp in splits for k in ("debit_to", "credit_to")}
    split25 = _split_values(splits, accounts, tree, "25")
    split24 = _split_values(splits, accounts, tree, "24")
    out = {"25": {}, "24": {}}
    unmapped = []
    for key, spec in layout["items"].items():
        if spec["src"] != "tb":
            continue
        ls = lines.get(key, [])
        if not ls and key not in targets:
            unmapped.append(key)
        v25 = sum(_line_value(ln, accounts, tree, "25") for ln in ls) + split25.get(key, 0.0)
        mode = spec["y24"]
        if mode == "given" and comparatives == "none":
            opening_ok = all(ln.get("measure", "close") == "close" for ln in ls)
            v24 = (sum(_line_value(ln, accounts, tree, "24") for ln in ls) + split24.get(key, 0.0)
                   if opening_ok else 0.0)
        elif mode == "tb_open":
            if any(ln.get("measure", "close") != "close" for ln in ls):
                raise ValueError(f"{key}: y24 tb_open needs close measure lines only")
            v24 = sum(_line_value(ln, accounts, tree, "24") for ln in ls) + split24.get(key, 0.0)
        elif mode == "given":
            v24 = prior.get("values", {}).get(key, 0.0)
        elif mode == "zero":
            v24 = 0.0
        else:
            raise ValueError(f"{key}: unknown y24 mode {mode!r}")
        out["25"][key] = round(v25, 2)
        out["24"][key] = round(float(v24), 2)
    return out, unmapped


class Items:
    """Memoised evaluator for the layout's expression items, one node per (item, year)."""

    def __init__(self, layout, tb, prior, consts, comparatives="given"):
        self.spec = layout["items"]
        self.tb = tb
        self.given = prior.get("values", {})
        self.consts = consts
        self.none = comparatives == "none"
        self.memo = {}
        self.stack = []

    def get(self, key, year):
        if key not in self.spec:
            raise ValueError(f"item {key} is not defined in the layout")
        node = (key, year)
        if node in self.memo:
            return self.memo[node]
        spec = self.spec[key]
        if spec["src"] == "tb":
            val = self.tb[year][key]
        elif year == "25" or spec["y24"] == "same" or (self.none and spec["y24"] == "given"):
            if node in self.stack:
                path = self.stack[self.stack.index(node):] + [node]
                raise ValueError("cycle in layout: " + " -> ".join(f"{k} ({y})" for k, y in path))
            self.stack.append(node)
            val = self._eval(spec["y25"], key, year)
            self.stack.pop()
        elif spec["y24"] == "given":
            val = self.given.get(key, 0.0)
        elif spec["y24"] == "zero":
            val = 0.0
        else:
            raise ValueError(f"{key}: unknown y24 mode {spec['y24']!r}")
        self.memo[node] = round(float(val), 2)
        return self.memo[node]

    def _eval(self, expr, key, year):
        env = dict(FUNCTIONS)
        env.update(self.consts)
        for name in names_of(expr):
            if name in self.consts:
                continue
            if name.endswith("__24"):
                base, y = name[:-4], "24"
            else:
                base, y = name, year
            if base not in self.spec:
                raise ValueError(f"{key}: expression uses {name}, which is not an item of the layout")
            env[name] = self.get(base, y)
        return eval(expr, {"__builtins__": {}}, env)


def names_of(expr):
    tree = ast.parse(expr, mode="eval")
    return sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in FUNCTIONS})


def linear_terms(expr):
    def walk(node, sign):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            right = sign if isinstance(node.op, ast.Add) else -sign
            return walk(node.left, sign) + walk(node.right, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return walk(node.operand, -sign if isinstance(node.op, ast.USub) else sign)
        if isinstance(node, ast.Name):
            return [(node.id, sign)]
        if isinstance(node, ast.Constant) and node.value == 0:
            return []
        raise ValueError(f"expression {expr!r} is not a plain sum or difference")
    return walk(ast.parse(expr, mode="eval").body, 1)

def statement_rows(spec_rows, v):
    rows = []
    for r in spec_rows:
        t = r["t"]
        row = {"t": t, "label": r.get("label", ""), "note": r.get("note", ""), "item": "",
               "neg": bool(r.get("neg", False)), "optional": bool(r.get("optional", False)),
               "always": bool(r.get("always", False)),
               "plain": bool(r.get("plain", False)), "r25": None, "r24": None}
        if t == "line":
            row["item"] = r["item"]
            row["r25"] = rnd(v["25"][r["item"]])
            row["r24"] = rnd(v["24"][r["item"]])
        elif t in ("sub", "total"):
            row["item"] = r["of"][0] if t == "sub" else r["item"]
        rows.append(row)
    return rows


def _settle_conflict(i, t, terms, target, plan, made, devs, adj, stmt, v, yr, key):
    term_ids = {id(rw) for rw, _ in terms}
    for j, row, delta, entry in reversed(made):
        jt, jterms = plan[j]
        if j >= i or id(row) not in term_ids or id(jt) in devs:
            continue
        row[key] -= delta
        dev = sum(c * rw[key] for rw, c in jterms) - rnd(v[yr][jt["item"]])
        if abs(dev) <= 1 and sum(c * rw[key] for rw, c in terms) == target:
            made[:] = [m for m in made if m[3] is not entry]
            adj[:] = [a for a in adj if a is not entry]
            if dev:
                devs[id(jt)] = dev
                adj.append({"statement": stmt, "total": jt["label"] or jt["item"], "year": yr,
                            "line": "", "amount": dev})
            return True
        row[key] += delta
    return False


def foot(rows, items, v, stmt, adj):
    lines = {}
    for r in rows:
        if r["t"] == "line":
            lines.setdefault(r["item"], r)
    totals = [r for r in rows if r["t"] in ("sub", "total")]
    subs = {r["item"]: r for r in totals}

    def expand(name, coef, terms, stack):
        if name in lines:
            row = lines[name]
            slot = terms.setdefault(id(row), [row, 0])
            slot[1] += coef
            return
        if name in subs and name not in stack:
            for n2, c2 in linear_terms(items[name]["y25"]):
                expand(n2, coef * c2, terms, stack + [name])
            return
        raise ValueError(f"{stmt}: {name} has no row to foot against")

    def terms_of(row):
        terms = {}
        if row["item"] in lines:
            expand(row["item"], 1, terms, [])
        else:
            for n, c in linear_terms(items[row["item"]]["y25"]):
                expand(n, c, terms, [row["item"]])
        return [(rw, c) for rw, c in terms.values() if c]

    residual = []
    for yr, key in (("25", "r25"), ("24", "r24")):
        plan = [(t, terms_of(t)) for t in totals]
        used_before = [set()]
        for _, terms in plan:
            used_before.append(used_before[-1] | {id(rw) for rw, _ in terms})
        made, devs = [], {}
        for _ in range(20):
            changed = False
            for i, (t, terms) in enumerate(plan):
                target = rnd(v[yr][t["item"]]) + devs.get(id(t), 0)
                cur = sum(c * rw[key] for rw, c in terms)
                d = target - cur
                if d == 0 or not terms:
                    continue
                pool = [tc for tc in terms if id(tc[0]) not in used_before[i]]
                if not pool:
                    if _settle_conflict(i, t, terms, target, plan, made, devs, adj, stmt, v, yr, key):
                        changed = True
                    continue
                row, c = max(pool, key=lambda rc: abs(rc[0][key]))
                if abs(c) != 1:
                    raise ValueError(f"{stmt}: non-unit coefficient in footing {t['item']}")
                delta = d * c
                row[key] += delta
                entry = {"statement": stmt, "total": t["label"] or t["item"], "year": yr,
                         "line": row["label"], "amount": delta}
                adj.append(entry)
                made.append((i, row, delta, entry))
                changed = True
            if not changed:
                break
        for t, terms in plan:
            total = sum(c * rw[key] for rw, c in terms)
            t[key] = total
            if total != rnd(v[yr][t["item"]]) + devs.get(id(t), 0):
                residual.append({"statement": stmt, "item": t["item"], "year": yr})
    return residual


def _printed_evaluator(layout, tb, prior, consts, printed, comparatives="given"):
    ev = Items(layout, tb, prior, consts, comparatives)
    for key, (a, b) in printed.items():
        ev.memo[(key, "25")] = float(a)
        ev.memo[(key, "24")] = float(b)
    return ev


def _cash_subtotals(rows, items, ev, key, yr):
    vals = {}
    for r in rows:
        if r["t"] == "line":
            vals.setdefault(r["item"], r[key])
        elif r["t"] == "sub":
            total = 0
            for name, coef in linear_terms(items[r["item"]]["y25"]):
                total += coef * (vals[name] if name in vals else ev.get(name, yr))
            r[key] = total
            vals[r["item"]] = total


def _wc_lines(rows):
    out, inside = [], False
    for r in rows:
        if r["t"] == "sub" and r["item"] == "cf_op_before_wc":
            inside = True
        elif r["t"] == "sub" and r["item"] == "cf_generated":
            inside = False
        elif inside and r["t"] == "line":
            out.append(r)
    return out


def cast_cash_flows(rows, items, ev, printed, adj):
    residual = {}
    for yr, key, idx in (("25", "r25", 0), ("24", "r24", 1)):
        for r in rows:
            if r["t"] == "line":
                r[key] = rnd(ev.get(r["item"], yr))
        _cash_subtotals(rows, items, ev, key, yr)
        beg = next(r for r in rows if r["t"] == "line" and r["item"] == "cf_begin")[key]
        net = next(r for r in rows if r["t"] == "sub" and r["item"] == "cf_net")[key]
        bs = printed["cash"][idx]
        gap = bs - (beg + net)
        if 0 < abs(gap) <= 3:
            target = max(_wc_lines(rows), key=lambda r: abs(r[key]))
            target[key] += gap
            adj.append({"statement": "cash_flows", "total": "Cash and cash equivalents, end of the year",
                        "year": "2025" if yr == "25" else "2024", "line": target["label"], "amount": gap})
            _cash_subtotals(rows, items, ev, key, yr)
            net = next(r for r in rows if r["t"] == "sub" and r["item"] == "cf_net")[key]
            gap = bs - (beg + net)
        end = next(r for r in rows if r["t"] == "total" and r["item"] == "cf_end")
        end[key] = bs if gap == 0 else beg + net
        residual[yr] = gap
    return residual


def _nonzero(r, keys):
    return any(r[k] for k in keys)


def _lines_around(rows, i, step):
    out, j = [], i + step
    while 0 <= j < len(rows) and rows[j]["t"] not in ("head", "sub", "total"):
        if rows[j]["t"] == "line":
            out.append(j)
        j += step
    return out


def prune_rows(rows, keys):
    shown = [True] * len(rows)
    for i, r in enumerate(rows):
        if r["t"] == "line":
            shown[i] = r["always"] or r["item"] in ALWAYS_SHOW or _nonzero(r, keys)
    for i, r in enumerate(rows):
        if r["t"] == "sub":
            keep = r["item"] in FINAL_TOTALS or r["item"] in ALWAYS_SHOW or _nonzero(r, keys)
            shown[i] = keep or any(shown[j] for j in _lines_around(rows, i, -1))
    for i, r in enumerate(rows):
        if r["t"] in ("head", "plain"):
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            if r["t"] == "head" and nxt is not None and nxt["t"] == "head":
                continue
            shown[i] = any(shown[j] for j in _lines_around(rows, i, 1))
    kept, hidden = [], []
    for i, r in enumerate(rows):
        if shown[i]:
            kept.append(r)
        else:
            hidden.append(f"{r['t']}: {r['label'] or r['item']}")
    return kept, hidden

def _value_of(name, v):
    if name.endswith("__24"):
        return v["24"][name[:-4]]
    return v["25"][name]


def _expr_value(expr, v):
    env = dict(FUNCTIONS)
    for name in names_of(expr):
        env[name] = _value_of(name, v)
    return eval(expr, {"__builtins__": {}}, env)


def _note_row(label, a, b, bold=False, total=False, item=""):
    return {"label": label, "v25": a, "v24": b, "bold": bold, "total": total, "item": item}


def build_notes(layout, mapping, accounts, tree, v, prior, printed, comparatives="given"):
    out = {}
    keys = ("v25",) if comparatives == "none" else ("v25", "v24")
    for key, spec in layout["notes"].items():
        adj = []
        rows = []
        if "rows_from_mapping" in spec:
            parent = spec["rows_from_mapping"]
            s25 = s24 = 0.0
            for d in [d for d in mapping.get("details", []) if d["parent"] == parent]:
                x25 = d.get("sign", 1) * sum(accounts[lf]["close"] for lf in _leaves(d["groups"], tree))
                x24 = prior.get("details", {}).get(d["key"], 0.0)
                rows.append(_note_row(d["label"], x25, x24))
                s25 += x25
                s24 += x24
            o25, o24 = v["25"][parent] - s25, v["24"][parent] - s24
            if abs(o25) >= 0.005 or abs(o24) >= 0.005:
                rows.append(_note_row("Other", o25, o24))
            for ex in spec.get("extra_rows", []):
                rows.append(_note_row(ex["label"], v["25"][ex["item"]], v["24"][ex["item"]], item=ex["item"]))
        else:
            for r in spec.get("rows", []):
                item = r["item"]
                if item.endswith("__24"):
                    a, b = v["24"][item[:-4]], None
                else:
                    a = v["25"][item]
                    b = None if r.get("only_y25") else v["24"][item]
                rows.append(_note_row(r["label"], a, b, r.get("bold", False), r.get("total", False), item))
        ti = spec.get("total_item")
        if ti is None:
            flagged = [r for r in rows if r["total"] and r["item"] and not r["item"].endswith("__24")]
            ti = flagged[0]["item"] if len(flagged) == 1 else None
        if spec.get("total_item"):
            rows.append(_note_row(f"Total {spec['title'].lower()}", None, None, total=True, item=ti))
        for r in rows:
            r["v25"] = None if r["v25"] is None else rnd(r["v25"])
            r["v24"] = None if r["v24"] is None else rnd(r["v24"])
        tot = None
        if ti is not None:
            tot = printed.get(ti, (rnd(v["25"][ti]), rnd(v["24"][ti])))
            for r in rows:
                if r["total"] and r["item"] == ti:
                    r["v25"], r["v24"] = tot
                    break
        lines = [r for r in rows if not r["total"]]
        if spec.get("total_item") and tot is not None and all(
                r["v25"] is not None and r["v24"] is not None for r in lines):
            for idx, yr in ((0, "v25"), (1, "v24")):
                cur = sum(r[yr] for r in lines)
                d = tot[idx] - cur
                if d and lines:
                    target = max(lines, key=lambda r: abs(r[yr]))
                    target[yr] += d
                    adj.append({"note": key, "year": "2025" if idx == 0 else "2024",
                                "line": target["label"], "amount": d})
        nonzero = any(r[k] for r in rows for k in keys)
        show = [r["bold"] or r["total"] or any(r[k] for k in keys) for r in rows]
        kept = [r for r, s in zip(rows, show) if s]
        dropped = [r["label"] for r, s in zip(rows, show) if not s]
        out[key] = {"key": key, "title": spec["title"], "rows": kept, "total_item": ti,
                    "tot": tot, "nonzero": nonzero, "adj": adj, "dropped": dropped}
    return out


def build_soce(layout, v, prior, printed, comparatives="given", cur_year=None):
    spec = layout["changes_in_equity"]
    cols = spec["columns"]
    adj, unfootable, rows = [], [], []
    layout_rows = spec["rows"]
    if comparatives == "none":
        first_total = next(i for i, r in enumerate(layout_rows) if r.get("total_row"))
        opening = {"label": f"As at January, {cur_year}", "given": "opening_tb"}
        layout_rows = [opening] + layout_rows[first_total + 1:]
    for r in layout_rows:
        if "given" in r and r["given"] == "opening_tb":
            cells = [rnd(v["24"][c]) for c in cols]
            rows.append({"label": r["label"], "cells": cells, "total_row": False, "optional": False, "src": "given"})
        elif "given" in r:
            cells = [rnd(prior.get(r["given"], {}).get(c, 0.0)) for c in cols]
            rows.append({"label": r["label"], "cells": cells, "total_row": False, "optional": False, "src": "given"})
        elif r.get("total_row"):
            cells = []
            for name in r["cells_from"]:
                if not name.endswith("__24") and name in printed:
                    cells.append(printed[name][0])
                else:
                    cells.append(rnd(_value_of(name, v)))
            rows.append({"label": r["label"], "cells": cells, "total_row": True, "optional": False, "src": "total"})
        else:
            cells = [None] * len(cols)
            for col, expr in r["cells"].items():
                cells[cols.index(col)] = rnd(_expr_value(expr, v))
            rows.append({"label": r["label"], "cells": cells, "total_row": False,
                         "optional": bool(r.get("optional", False)), "src": "move"})
    running = None
    since = []
    for row in rows:
        if row["src"] == "given":
            running = list(row["cells"])
            since = []
        elif row["total_row"]:
            if running is not None:
                for i, col in enumerate(cols):
                    d = row["cells"][i] - running[i]
                    if not d:
                        continue
                    cands = [m for m in since if m["cells"][i] is not None]
                    if not cands:
                        unfootable.append({"row": row["label"], "column": col, "amount": d})
                        continue
                    m = max(cands, key=lambda m: abs(m["cells"][i]))
                    m["cells"][i] += d
                    adj.append({"statement": "changes_in_equity", "total": row["label"], "year": "",
                                "line": m["label"], "amount": d})
                    running[i] += d
            running = list(row["cells"])
            since = []
        else:
            if running is None:
                running = [0] * len(cols)
            for i, x in enumerate(row["cells"]):
                running[i] += x or 0
            since.append(row)
    hidden = []
    kept = []
    for row in rows:
        if row["optional"] and all(not x for x in row["cells"]):
            hidden.append(row["label"])
            continue
        kept.append(row)
    out = []
    for row in kept:
        out.append({"label": row["label"], "cells": row["cells"], "total": sum(x or 0 for x in row["cells"]),
                    "total_row": row["total_row"]})
    return {"columns": cols, "rows": out}, hidden, adj, unfootable

def _find(rows, item):
    for r in rows:
        if r["t"] in ("sub", "total") and r["item"] == item:
            return r
    raise KeyError(item)


def _out_row(r, numbers, keep24=True):
    v24 = r["r24"] if keep24 else None
    if r["t"] in ("head", "plain"):
        return {"t": r["t"], "label": r["label"], "note": "", "v25": None, "v24": None, "item": "", "neg": False}
    if r["t"] == "line":
        return {"t": "line", "label": r["label"], "note": numbers.get(r["note"], ""),
                "v25": r["r25"], "v24": v24, "item": r["item"], "neg": r["neg"]}
    out = {"t": r["t"], "label": r["label"], "note": "", "v25": r["r25"], "v24": v24,
           "item": r["item"], "neg": False}
    if r["plain"]:
        out["plain"] = True
    return out


def load_accounts(config_path):

    cfg, base = _config(config_path)
    accounts, _ = _read_accounts(cfg, base)
    return {k: {"name": a["name"], "open": a["open"], "close": a["close"]} for k, a in accounts.items()}


def mapped_leaves(config_path, mapping):
    cfg, base = _config(config_path)
    accounts, tree = _read_accounts(cfg, base)
    signs, splits = {}, set()
    for ln in mapping["lines"]:
        for leaf in set(_leaves(_line_ids(ln), tree)):
            signs[leaf] = ln.get("sign", 1)
    for sp in mapping.get("splits", []):
        splits |= set(_leaves(sp["groups"], tree))
    ignored = set(mapping.get("ignored", []))
    unmapped = sorted(leaf for leaf, a in accounts.items()
                      if leaf not in signs and leaf not in splits and leaf not in ignored
                      and (a["open"] or a["close"]))
    return signs, unmapped


def build_v2(config_path, mapping_path):
    cfg, base = _config(config_path)
    mode = comparatives_mode(cfg)
    none = mode == "none"
    layout_path = _at(base, cfg["layout_file"]) if "layout_file" in cfg else HERE / "layout_crown_v2.json"
    layout = load_json(layout_path)
    mapping = load_json(mapping_path)
    prior = load_prior(cfg, base, mode)
    accounts, tree = _read_accounts(cfg, base)
    check_mapping(accounts, tree, mapping, layout)
    consts = {"TAX_FREE": cfg["tax"]["free_amount"], "TAX_RATE": cfg["tax"]["rate"],
              "LEGAL_RATE": cfg["legal_reserve"]["rate"], "LEGAL_CAP": cfg["legal_reserve"]["cap_of_capital"]}
    tb, unmapped_items = tb_values(layout, mapping, accounts, tree, prior, mode)
    ev = Items(layout, tb, prior, consts, mode)
    v = {"25": {}, "24": {}}
    for key in layout["items"]:
        v["25"][key] = ev.get(key, "25")
        v["24"][key] = ev.get(key, "24")
    keys = ("r25",) if none else ("r25", "r24")

    adj, residual, hidden, hidden_labels = [], [], 0, []
    stmts = {}
    for name in ("financial_position", "profit_or_loss"):
        rows = statement_rows(layout["statements"][name], v)
        residual += foot(rows, layout["items"], v, name, adj)
        rows, h = prune_rows(rows, keys)
        hidden += len(h)
        hidden_labels += [f"{name}: {x}" for x in h]
        stmts[name] = rows

    printed = {}
    for name in ("financial_position", "profit_or_loss"):
        for r in stmts[name]:
            if r["t"] == "line":
                printed.setdefault(r["item"], (r["r25"], r["r24"]))

    cf_rows = statement_rows(layout["statements"]["cash_flows"], v)
    cf_gap = cast_cash_flows(cf_rows, layout["items"], _printed_evaluator(layout, tb, prior, consts, printed, mode),
                             printed, adj)
    cf_rows, h = prune_rows(cf_rows, keys)
    hidden += len(h)
    hidden_labels += [f"cash_flows: {x}" for x in h]
    stmts["cash_flows"] = cf_rows
    for r in cf_rows:
        if r["t"] == "line":
            printed.setdefault(r["item"], (r["r25"], r["r24"]))

    notes = build_notes(layout, mapping, accounts, tree, v, prior, printed, mode)
    referenced = {r["note"] for name in stmts for r in stmts[name] if r["t"] == "line" and r["note"]}
    included = {k for k in notes if notes[k]["nonzero"] or k in referenced}
    included |= referenced
    numbers = {"share_capital": "2"}
    counter = layout["note_numbering"]["first_free"]
    for key in layout["note_order"]:
        if key in included:
            numbers[key] = str(counter)
            counter += 1
    note_list = [notes[k] for k in ["share_capital"] + layout["note_order"] if k in included]
    notes_mismatch = []
    for n in note_list:
        n["number"] = numbers[n["key"]]
        adj += [dict(a, note_number=n["number"]) for a in n["adj"]]
        hidden += len(n["dropped"])
        hidden_labels += [f"note {n['number']}: {x}" for x in n["dropped"]]
        if n["tot"] is not None and n["total_item"] in printed:
            if n["tot"] != printed[n["total_item"]]:
                notes_mismatch.append(n["key"])

    cur_year = cfg["year"]
    soce, soce_hidden, soce_adj, unfootable = build_soce(layout, v, prior, printed, mode, cur_year)
    adj += soce_adj
    hidden += len(soce_hidden)
    hidden_labels += [f"changes_in_equity: {x}" for x in soce_hidden]

    ta = _find(stmts["financial_position"], "total_assets")
    eqli = _find(stmts["financial_position"], "total_equity_and_liabilities")
    eq = _find(stmts["financial_position"], "total_equity")
    bs25 = ta["r25"] - eqli["r25"]
    bs24 = ta["r24"] - eqli["r24"]
    unr25 = v["25"]["total_assets"] - v["25"]["total_equity_and_liabilities"]
    unr24 = v["24"]["total_assets"] - v["24"]["total_equity_and_liabilities"]
    cf25, cf24 = cf_gap["25"], cf_gap["24"]
    soce_total = soce["rows"][-1]["total"] if soce["rows"] else None
    controls = {}
    for key, given in prior.get("controls", {}).items():
        computed = rnd(v["24"][key])
        controls[key] = {"given": given, "computed": computed, "ok": abs(given - computed) <= 1}

    checks = {
        "closing_sum": round(sum(a["close"] for a in accounts.values()), 2),
        "opening_diff": round(sum(a["open"] for a in accounts.values()), 2),
        "unmapped": [],
        "items_without_mapping": unmapped_items,
        "bs_2025_balanced": bs25 == 0 and abs(unr25) <= 1.0,
        "bs_2025_diff": bs25,
        "bs_2024_balanced": None if none else bs24 == 0 and abs(unr24) <= 1.0,
        "bs_2024_diff": None if none else bs24,
        "soce_closing_matches_bs": soce_total == eq["r25"],
        "cash_flow_ties": cf25 == 0 and (none or cf24 == 0),
        "cash_flow_diff_2025": cf25,
        "cash_flow_diff_2024": None if none else cf24,
        "prior_controls": {} if none else controls,
        "rounding_adjustments": adj,
        "rows_hidden": hidden,
        "rows_hidden_labels": hidden_labels,
        "notes_total_matches_statement": notes_mismatch,
        "footing_residual": residual,
        "soce_unfootable": unfootable,
    }
    if none:
        checks["opening_balanced"] = abs(unr24) <= 1.0
    statements_out = {name: [_out_row(r, numbers, not none) for r in stmts[name]] for name in stmts}
    statements_out["changes_in_equity"] = soce
    return {
        "entity": cfg["entity_short"],
        "currency": cfg.get("currency", "AED"),
        "profile": "crown_v2",
        "comparatives": mode,
        "years": {"cur": cur_year, "prior": None if none else cfg["prior_year"]},
        "tax_if_15pct": round(max(0.0, v["25"]["pbt"] - consts["TAX_FREE"]) * 0.15, 2),
        "checks": checks,
        "statements": statements_out,
        "notes": [{"key": n["key"], "number": n["number"], "title": n["title"],
                   "rows": [{"label": r["label"], "v25": r["v25"], "v24": None if none else r["v24"],
                             "bold": r["bold"], "total": r["total"]} for r in n["rows"]]}
                  for n in note_list],
    }
