"""Reader for an accounting-package (Tally-style) trial balance.

Sheet layout (defaults, overridable with the `layout` argument):
  rows first_row..last_row are data, total_row is the Grand Total.
  A = name, B = opening, C = debit movement, D = credit movement, E = closing.
  The sign of B and E comes only from the number format (ends with Dr / Cr).
  Columns C and D are always positive.

Tree rule (arithmetic decides; the indent hint is never used to build the tree):
  Amounts are held as integer cents. A row's value vector is
  (open signed, debit, credit, close signed). Two vectors are equal when every
  component differs by at most 1 cent.

  A block is a row k plus the block of each of its children. The root value of
  a block is the value of its root row only, so a group is never counted
  together with its own children. The scan for row k never crosses the next
  top-level row (indent 0). For each row k:
    - k+1 is always a possible end (k is a leaf). A row with all-zero values
      has only this end.
    - an end e > k+1 is possible when a run of consecutive blocks from k+1 to
      e has root values that sum to the values of k.
  The run search is done by dynamic programming over (position, running sum).
  Among paths, a group end is tried before a leaf end.

  Top-level sections (indent-0 rows) must span their full range up to the next
  section, so a section takes the end at that boundary. Each child then takes
  the end its parent's run gives it. This forces the same answer on rows where
  a group and a leaf have the same values. The shortest-run rule alone got that
  wrong (row 127 ended the section at row 128 and left 128 to 156 as orphans).

  Checks: orphans are rows not covered by a section; unresolved are non-leaf
  rows whose children do not sum to their own values; hint_mismatches are
  leaf rows whose indent hint says they have children (informational only).
"""
from openpyxl import load_workbook

DEFAULT_LAYOUT = {"sheet": "Trial Balance", "first_row": 9, "last_row": 418, "total_row": 419}
TOL_CENTS = 1
ZERO = (0, 0, 0, 0)


def _cents(x):
    return int(round(float(x) * 100))


def _clean_name(value):
    text = "" if value is None else str(value)
    text = text.replace("_x000D_", " ").replace("\r", " ").replace("\n", " ")
    return " ".join(text.split())


def _signed(value, fmt, where):
    if value is None or value == "":
        return 0
    v = float(value)
    if v == 0:
        return 0
    if v < 0:
        raise ValueError(f"negative stored amount at {where}")
    has_dr = 'Dr"' in fmt
    has_cr = 'Cr"' in fmt
    if has_dr == has_cr:
        raise ValueError(f"cannot read Dr/Cr side from format {fmt!r} at {where}")
    return _cents(v) if has_dr else -_cents(v)


def _unsigned(value, where):
    if value is None or value == "":
        return 0
    v = float(value)
    if v < 0:
        raise ValueError(f"negative movement at {where}")
    return _cents(v)


def _same(a, b):
    return all(abs(x - y) <= TOL_CENTS for x, y in zip(a, b))


def _runs(k, vals, options, limit):
    target = vals[k]
    reach = [dict() for _ in range(limit + 1)]
    reach[k + 1][ZERO] = None
    for p in range(k + 1, limit):
        if not reach[p]:
            continue
        ends = sorted(options[p], key=lambda e: e == p + 1)
        for cum in list(reach[p]):
            newcum = tuple(cum[j] + vals[p][j] for j in range(4))
            for e in ends:
                if newcum not in reach[e]:
                    reach[e][newcum] = (p, cum, e)
    found = {}
    for e in range(k + 2, limit + 1):
        if target not in reach[e]:
            continue
        path = []
        pos, cum = e, target
        while reach[pos][cum] is not None:
            p, prev_cum, block_end = reach[pos][cum]
            path.append((p, block_end))
            pos, cum = p, prev_cum
        path.reverse()
        found[e] = path
    return found


def _build_tree(vals, indents):
    n = len(vals)
    limit = [n] * n
    nxt = n
    for i in range(n - 1, -1, -1):
        limit[i] = nxt
        if indents[i] == 0:
            nxt = i

    options = [None] * n
    for k in range(n - 1, -1, -1):
        opts = {k + 1: []}
        if vals[k] != ZERO:
            opts.update(_runs(k, vals, options, limit[k]))
        options[k] = opts

    children = [[] for _ in range(n)]
    chosen = [None] * n
    covered = [False] * n
    section_of = [None] * n
    section_roots = [i for i in range(n) if indents[i] == 0]
    for s in section_roots:
        group_ends = [e for e in options[s] if e > s + 1]
        if limit[s] in options[s]:
            end_s = limit[s]
        else:
            end_s = min(group_ends) if group_ends else s + 1
        stack = [(s, end_s, s)]
        while stack:
            i, e, sec = stack.pop()
            chosen[i] = e
            for j in range(i, e):
                covered[j] = True
                if section_of[j] is None:
                    section_of[j] = sec
            path = options[i][e]
            children[i] = [p for p, _ in path]
            for p, pe in path:
                stack.append((p, pe, sec))

    unresolved = []
    for i in range(n):
        if not children[i]:
            continue
        kids = _sum_vals([vals[c] for c in children[i]])
        if not _same(kids, vals[i]):
            unresolved.append(i)
    hint_mismatches = []
    for i in range(n):
        if children[i] or vals[i] == ZERO or i + 1 >= n:
            continue
        if indents[i + 1] > indents[i]:
            hint_mismatches.append(i)
    orphans = [i for i in range(n) if not covered[i]]
    return children, section_of, section_roots, unresolved, orphans, hint_mismatches


def _sum_vals(vectors):
    return tuple(sum(v[j] for v in vectors) for j in range(4))


def read_tally(path, layout=None):
    lay = dict(DEFAULT_LAYOUT)
    if layout:
        lay.update(layout)
    ws = load_workbook(path, data_only=True)[lay["sheet"]]
    first, last, total_row = lay["first_row"], lay["last_row"], lay["total_row"]

    rows = []
    vals = []
    for r in range(first, last + 1):
        a = ws.cell(r, 1)
        b, c, d, e = (ws.cell(r, col) for col in (2, 3, 4, 5))
        vec = (
            _signed(b.value, b.number_format, f"B{r}"),
            _unsigned(c.value, f"C{r}"),
            _unsigned(d.value, f"D{r}"),
            _signed(e.value, e.number_format, f"E{r}"),
        )
        vals.append(vec)
        rows.append({
            "row": r,
            "name": _clean_name(a.value),
            "indent": int(round(float(a.alignment.indent or 0))),
            "bold": bool(a.font.b),
        })

    tr = ws.cell(total_row, 2), ws.cell(total_row, 3), ws.cell(total_row, 4), ws.cell(total_row, 5)
    total_vec = (
        _signed(tr[0].value, tr[0].number_format, f"B{total_row}"),
        _unsigned(tr[1].value, f"C{total_row}"),
        _unsigned(tr[2].value, f"D{total_row}"),
        _signed(tr[3].value, tr[3].number_format, f"E{total_row}"),
    )

    indents = [x["indent"] for x in rows]
    children, section_of, section_roots, unresolved_idx, orphan_idx, hint_idx = _build_tree(vals, indents)
    n = len(rows)

    parent = [None] * n
    for i in range(n):
        for c in children[i]:
            parent[c] = i

    is_leaf = [not children[i] for i in range(n)]
    leaf_idx = [i for i in range(n) if is_leaf[i]]

    out_rows = []
    for i, rec in enumerate(rows):
        sec = section_of[i]
        out_rows.append({
            "row": rec["row"],
            "name": rec["name"],
            "indent": rec["indent"],
            "bold": rec["bold"],
            "open": vals[i][0] / 100,
            "debit": vals[i][1] / 100,
            "credit": vals[i][2] / 100,
            "close": vals[i][3] / 100,
            "parent": rows[parent[i]]["row"] if parent[i] is not None else None,
            "children": [rows[c]["row"] for c in children[i]],
            "is_leaf": is_leaf[i],
            "section": rows[sec]["name"] if sec is not None else None,
        })

    def _sum(idx):
        return tuple(sum(vals[i][j] for i in idx) for j in range(4))

    leaf_sum = _sum(leaf_idx)
    sections = []
    for s in section_roots:
        members = [i for i in leaf_idx if section_of[i] == s]
        leaf = _sum(members)
        own = vals[s]
        sections.append({
            "row": rows[s]["row"],
            "name": rows[s]["name"],
            "own": {"open": own[0] / 100, "debit": own[1] / 100, "credit": own[2] / 100, "close": own[3] / 100},
            "leaf_sums": {"open": leaf[0] / 100, "debit": leaf[1] / 100, "credit": leaf[2] / 100, "close": leaf[3] / 100},
            "matches": (not is_leaf[s]) and _same(own, leaf),
        })

    checks = {
        "grand_total_row": total_row,
        "grand_close_signed_sum": leaf_sum[3] / 100,
        "grand_open_signed_sum": leaf_sum[0] / 100,
        "grand_debit_sum": leaf_sum[1] / 100,
        "grand_credit_sum": leaf_sum[2] / 100,
        "grand_total_values": {"open": total_vec[0] / 100, "debit": total_vec[1] / 100,
                               "credit": total_vec[2] / 100, "close": total_vec[3] / 100},
        "unresolved": [rows[i]["row"] for i in unresolved_idx],
        "orphans": [rows[i]["row"] for i in orphan_idx],
        "hint_mismatches": [rows[i]["row"] for i in hint_idx],
        "sections": sections,
    }
    return {"rows": out_rows, "tree": [rows[s]["row"] for s in section_roots], "checks": checks}


def tb_tree_to_accounts(parsed):
    by_row = {r["row"]: r for r in parsed["rows"]}
    accounts = {}
    for r in parsed["rows"]:
        if not r["is_leaf"]:
            continue
        chain = []
        cur = r
        while cur is not None:
            chain.append(cur["name"])
            cur = by_row[cur["parent"]] if cur["parent"] is not None else None
        accounts[f"r{r['row']}"] = {
            "name": r["name"],
            "open": r["open"],
            "close": r["close"],
            "path": " / ".join(reversed(chain)),
        }
    return accounts


def _report(parsed):
    checks = parsed["checks"]
    print(f"grand_total_row: {checks['grand_total_row']}")
    print(f"grand_open_signed_sum: {checks['grand_open_signed_sum']}")
    print(f"grand_close_signed_sum: {checks['grand_close_signed_sum']}")
    print(f"grand_debit_sum: {checks['grand_debit_sum']}")
    print(f"grand_credit_sum: {checks['grand_credit_sum']}")
    print(f"grand_total_values: {checks['grand_total_values']}")
    print(f"unresolved: {checks['unresolved']}")
    print(f"orphans: {checks['orphans']}")
    print("sections:")
    for s in checks["sections"]:
        print(f"  row {s['row']} {s['name']}: matches {s['matches']}")
        print(f"    own {s['own']}")
        print(f"    leaf {s['leaf_sums']}")
    print("first 5 lines of each section:")
    for s in checks["sections"]:
        print(f"  [{s['name']}]")
        lines = [r for r in parsed["rows"] if r["section"] == s["name"]][:5]
        for r in lines:
            print(f"    {r['row']:>4} {r['name']} open={r['open']} close={r['close']} leaf={r['is_leaf']}")


def main(argv=None):
    import argparse
    import json
    import os

    ap = argparse.ArgumentParser(description="Parse a Tally-style trial balance into a tree.")
    ap.add_argument("xlsx")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--json", nargs="?", const="", default=None,
                    help="write the parsed tree as JSON; no value writes tb_tree.json next to the xlsx")
    args = ap.parse_args(argv)
    parsed = read_tally(args.xlsx)
    if args.report:
        _report(parsed)
    if args.json is not None:
        target = args.json or os.path.join(os.path.dirname(os.path.abspath(args.xlsx)), "tb_tree.json")
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(parsed, fh, indent=1)
        print(f"wrote {target}")


if __name__ == "__main__":
    main()
