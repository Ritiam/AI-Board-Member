"""
DuckDB baseline for the knowledge graph: the same five template questions as kg/queries/*.rq, answered with
SQL over one flat table built from the same *.annual_report.json files. Prints both answers side by side,
whether they agree, and the time each took.

    python kg/duckdb_baseline.py results/*.annual_report.json --kg kg/out

Why keep it: it is the "do we need a graph at all?" control. If a question is answered identically and
faster by a table, the graph has to earn its place elsewhere (provenance joins with Path B, FIBO / taxonomy
alignment, SHACL rules over heterogeneous entities). See kg/README_KG.md for the comparison.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from to_rdf import load_dataset  # noqa: E402

QUERIES = Path(__file__).resolve().parent / "queries"


def flatten(paths: list[Path]) -> list[dict]:
    rows = []
    for p in paths:
        r = json.loads(p.read_text(encoding="utf-8"))
        for m in r.get("metrics", []):
            per, src = m["period"], m["source"]
            rows.append(dict(
                report=r["document_id"], report_year=r["period"]["fiscal_year"], company=r["company"]["name"],
                metric_key=m["metric_key"], statement=m["statement"], label=m["reported_label"],
                concept=m.get("standard_concept"), match=m.get("concept_match"),
                member=m.get("dimension_member"), segment=m["segment_name"], basis=m["basis"], kind=m["kind"],
                year=m["fiscal_year"], period_end=per.get("end_date"), instant=bool(per.get("is_point_in_time")),
                value=m["value"], scale=m["scale"], currency=m.get("currency"),
                page=(src.get("pages") or [None])[0],
                evidence=f"{src['document_id']}/p{(src.get('pages') or ['?'])[0]}/{src.get('docling_ref') or '-'}"))
    return rows


# The aspect key is the same expression kg/to_rdf.py writes as abm:aspectKey.
VIEW = """
CREATE OR REPLACE VIEW f AS SELECT *,
  concept || '|' || COALESCE(member, '') || '|' || segment || '|' || basis || '|' || kind || '|' ||
  COALESCE(CAST(period_end AS VARCHAR), '') || '|' || CASE WHEN instant THEN 'I' ELSE 'D' END AS aspect
FROM metrics WHERE concept IS NOT NULL
"""

SQL = {
    "metric_with_source.rq": ("""
        SELECT company, year, value, evidence FROM f
        WHERE concept IN ('ifrs-full:Revenue', 'ifrs-full:ProfitLoss',
                          'us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax')
          AND match = 'exact' AND segment = 'GROUP' AND basis = 'reported' AND kind = 'actual'
          AND statement = 'income_statement' AND member IS NULL""",
        ("company", "year", "value", "evidence")),
    "time_series_latest.rq": ("""
        WITH latest AS (SELECT company, aspect, MAX(report_year) AS y FROM f GROUP BY company, aspect)
        SELECT DISTINCT f.company, CAST(f.period_end AS VARCHAR) AS periodEnd, f.value, f.report AS fromReport
        FROM f JOIN latest l ON f.company = l.company AND f.aspect = l.aspect AND f.report_year = l.y
        WHERE f.company IN ('HSBC Holdings plc', 'Apple Inc.', 'Siemens Aktiengesellschaft')
          AND f.concept IN ('ifrs-full:CashAndCashEquivalents',
                            'us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents')
          AND f.match = 'exact' AND f.segment = 'GROUP' AND f.member IS NULL""",
        ("company", "periodEnd", "value", "fromReport")),
    "restatements.rq": ("""
        SELECT a.company, a.aspect, a.value AS oldValue, b.value AS newValue
        FROM f a JOIN f b ON a.company = b.company AND a.aspect = b.aspect AND a.scale = b.scale
        WHERE a.report_year < b.report_year AND a.value <> b.value""",
        ("company", "aspect", "oldValue", "newValue")),
    "breakdown.rq": ("""
        SELECT m.company, CAST(m.period_end AS VARCHAR) AS periodEnd, COALESCE(m.member, m.segment) AS part, m.value
        FROM f m JOIN f t ON t.report = m.report AND t.concept = m.concept AND t.period_end = m.period_end
        WHERE m.concept IN ('us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax',
                            'us-gaap:CostOfGoodsAndServicesSold', 'ifrs-full:Revenue')
          AND m.basis = 'reported' AND ((m.member IS NOT NULL AND m.segment = 'GROUP')
                                        OR (m.segment <> 'GROUP' AND m.member IS NULL))
          AND t.segment = 'GROUP' AND t.basis = 'reported' AND t.match = 'exact' AND t.member IS NULL
          AND t.statement = 'income_statement'""",
        ("company", "periodEnd", "part", "value")),
    "evidence_lookup.rq": ("""
        SELECT evidence, label, year, value FROM metrics
        WHERE evidence LIKE 'NYSE_HSBC_2025/p270/%' OR evidence LIKE 'NASDAQ_AAPL_2025/p32/%'""",
        ("evidence", "label", "year", "value")),
}


def norm(row: tuple) -> tuple:
    """Compare SQL and SPARQL values as text, numbers rounded (SPARQL returns literals, SQL native types)."""
    out = []
    for x in row:
        t = str(x)
        try:
            out.append(f"{float(t):.4f}")
        except ValueError:
            out.append(t)
    return tuple(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reports", nargs="+", type=Path)
    ap.add_argument("--kg", type=Path, default=Path("kg/out"), help="folder written by kg/to_rdf.py")
    args = ap.parse_args()

    con = duckdb.connect()
    rows = flatten(args.reports)
    con.execute("CREATE TABLE metrics AS SELECT * FROM (SELECT UNNEST(?, recursive := true))", [rows])
    con.execute(VIEW)
    t0 = time.perf_counter()
    ds = load_dataset(args.kg)
    load_s = time.perf_counter() - t0
    print(f"{len(rows)} figures; DuckDB table built, RDF dataset loaded in {load_s:.2f}s ({len(ds)} triples)\n")

    all_ok = True
    for qfile, (sql, cols) in SQL.items():
        t = time.perf_counter()
        sql_rows = sorted({norm(r) for r in con.execute(sql).fetchall()})
        sql_s = time.perf_counter() - t
        t = time.perf_counter()
        res = ds.query((QUERIES / qfile).read_text(encoding="utf-8"))
        sparql_rows = sorted({norm(tuple(r[c] for c in cols)) for r in res})
        sparql_s = time.perf_counter() - t
        ok = sql_rows == sparql_rows
        all_ok &= ok
        print(f"{qfile:24} rows sql={len(sql_rows):4} sparql={len(sparql_rows):4}  "
              f"time sql={sql_s * 1000:7.1f} ms  sparql={sparql_s * 1000:8.1f} ms  {'SAME' if ok else 'DIFFERENT'}")
        if not ok:
            for r in sorted(set(sql_rows) ^ set(sparql_rows))[:5]:
                print(f"      {'only sql   ' if r in sql_rows else 'only sparql'} {r}")
    print("\nall five questions give the same answer" if all_ok else "\nanswers differ, see above")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
