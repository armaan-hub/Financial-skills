#!/usr/bin/env python3
"""Run the whole audit build for one client: statements, PDF, then optional XLSX and queries PDF."""
import argparse
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import render_pdf  # noqa: E402
import render_v2  # noqa: E402
import statements  # noqa: E402
import statements_v2  # noqa: E402


def optional_module(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name == name:
            return None
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True, help="client config.json")
    ap.add_argument("--mapping", required=True, help="client mapping.json")
    ap.add_argument("--out", default=str(HERE / "out"), help="output folder")
    args = ap.parse_args(argv)

    cfg_path = Path(args.config).resolve()
    cfg = statements.load_json(cfg_path)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    flags = cfg["outputs"]

    v2 = cfg.get("profile") == "crown_v2"
    if v2:
        data = statements_v2.build_v2(str(cfg_path), args.mapping)
    else:
        data = statements.build(str(cfg_path), args.mapping)
    data_path = out / "audit_data.json"
    data_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    checks = data["checks"]
    print(f"1 statements: {data_path} (unmapped {len(checks['unmapped'])}, "
          f"2025 balance sheet {'balanced' if checks['bs_2025_balanced'] else 'NOT balanced'})")

    if not flags.get("pdf", True):
        print("2 PDF: skipped (outputs.pdf is false)")
    elif v2:
        pdf_path, pages, n_ph = render_v2.render(cfg, data, out)
        print(f"2 PDF: {pdf_path} ({pages} pages, {n_ph} placeholders)")
    else:
        pdf_path, pages, n_ph = render_pdf.render(cfg, data, out)
        print(f"2 PDF: {pdf_path} ({pages} pages, {n_ph} placeholders)")

    steps = [("3 XLSX", "xlsx", "make_audit_xlsx"), ("4 queries PDF", "queries_pdf", "make_queries_pdf")]
    for label, flag, module_name in steps:
        if v2 and flag == "xlsx":
            print(f"{label}: skipped (not supported for crown_v2)")
            continue
        if not flags.get(flag, True):
            print(f"{label}: skipped (outputs.{flag} is false)")
            continue
        module = optional_module(module_name)
        if module is None:
            print(f"{label}: {module_name}.py not present, skipped")
            continue
        result = module.main(str(cfg_path), str(Path(args.mapping).resolve()), str(out))
        print(f"{label}: {result}")


if __name__ == "__main__":
    main()
