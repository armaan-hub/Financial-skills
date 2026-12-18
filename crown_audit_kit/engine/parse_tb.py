from openpyxl import load_workbook


def amount(v, allow_text_negative=True):
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    if not allow_text_negative:
        raise ValueError(f"text amount {v!r} in a column the config marks as numeric")
    s = str(v).strip().replace(",", "")
    neg = s.endswith("-")
    val = float(s.rstrip("-"))
    return round(-val if neg else val, 2)


def read_tb(path, layout):
    ws = load_workbook(path, data_only=True)[layout["sheet"]]
    tb = {}
    for r in range(layout["first_row"], layout["last_row"] + 1):
        acct = ws.cell(r, layout["col_account"]).value
        if acct is None:
            continue
        acct = str(acct).strip()
        assert acct not in tb, f"duplicate account {acct}"
        tb[acct] = {
            "name": ws.cell(r, layout["col_name"]).value,
            "open": amount(ws.cell(r, layout["col_open"]).value),
            "close": amount(ws.cell(r, layout["col_close"]).value,
                            layout["close_is_text_with_trailing_minus"]),
        }
    return tb
