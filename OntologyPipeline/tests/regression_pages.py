"""Old-vs-new regression on real single-page Docling files (from the parser benchmark).

Runs map_statement_table from two pipeline folders (e.g. v0.6 and v0.7) on every table of every page file and
prints each metric that changed (key, value, period end, instant flag). Anything not in the expected list of
v0.7 changes is a regression.

    python tests/regression_pages.py <old_pipeline_dir> <pages_dir>

Page files are named <COMPANY>_p<page>.json (AAPL, HSBC, SI). The statement kind of each table is decided the
same way map_report.py does it when the page heading is missing: statement_from_rows(), else the PAGES table.
"""
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
CFG = {   # short name -> (fy_end, section_close, framework)
    "AAPL": (None, "colon_total"),        # fy_end filled from company_config (last Saturday of September)
    "HSBC": ((12, 31), "subtotal"),
    "SI": ((9, 30), "colon_total"),
}
PAGES = {   # tables whose kind cannot be read from the rows alone
    ("SI", 43, 0): "income_statement", ("SI", 43, 1): "comprehensive_income", ("SI", 44, 0): "financial_position",
    ("HSBC", 264, 0): "income_statement", ("HSBC", 266, 0): "financial_position", ("HSBC", 270, 0): "cash_flows",
    ("AAPL", 32, 0): "income_statement", ("AAPL", 34, 0): "financial_position", ("AAPL", 36, 0): "cash_flows",
}


def load(pipeline: Path, name: str):
    sys.path.insert(0, str(pipeline))
    for m in [m for m in sys.modules if m.split(".")[0] in ("table_mappers", "ontology", "company_config", "company_base", "concepts")]:
        del sys.modules[m]
    try:
        tm = importlib.import_module("table_mappers")
        cc = importlib.import_module("company_config")
        cb = importlib.import_module("company_base")
    finally:
        sys.path.remove(str(pipeline))
    return tm, cc, cb


def run(pipeline: Path, pages: Path) -> dict:
    tm, cc, cb = load(pipeline, "x")
    out = {}
    for f in sorted(pages.glob("*_p*.json")):
        short, page = f.stem.split("_p")
        page = int(page)
        fy = CFG[short][0]
        cfg = cc.for_document({"SI": "NYSE_SI_2025", "HSBC": "NYSE_HSBC_2025", "AAPL": "NASDAQ_AAPL_2025"}[short])
        closes = cb.load_parser(cfg).closes_section              # company rule (companies/<name>/company.py)
        if short == "AAPL":
            rule = cc.for_document("NASDAQ_AAPL_2025")["fiscal_year_end"]
            fy = lambda y, rule=rule: cc.fiscal_year_end(rule, y)
        doc = json.loads(f.read_text(encoding="utf-8"))
        for ti, t in enumerate(doc.get("tables", [])):
            kind = PAGES.get((short, page, ti))
            if not kind:
                continue
            issues = []
            for m in tm.map_statement_table(t, company=short, document_id=f.stem, section_path=[], fy_end=fy,
                                            issues=issues, statement=kind, extra_close=closes):
                out[(f.stem, m.metric_key)] = (m.value, m.period.end_date.isoformat(), m.period.is_point_in_time)
    return out


if __name__ == "__main__":
    old_dir, pages = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()

    old = run(old_dir, pages)
    new = run(HERE, pages)
    changed = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    print(f"old {len(old)} metrics, new {len(new)}, unchanged {sum(1 for k in old if new.get(k) == old[k])}, "
          f"changed/added/removed {len(changed)}")
    for doc, key in changed:
        print(f"  {doc:<10} {'-' if (doc, key) in old else ' '}{'+' if (doc, key) in new else ' '} "
              f"{key.split('|')[0]:<100} {key.split('|')[1]}  {old.get((doc, key))} -> {new.get((doc, key))}")
