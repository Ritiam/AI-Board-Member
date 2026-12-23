"""Knowledge-graph tests on two tiny synthetic reports of one company (FY2025 and FY2024).

The FY2025 report restates FY2024 revenue. Checks:
  * each report keeps its own metric node for the shared key (restatement policy)
  * restatements.rq finds the restated figure, time_series_latest.rq takes the FY2025 value
  * BalanceConsistencyShape fails an opening balance that differs from the prior closing balance
  * PeriodTypeShape fails a cash balance stamped as a duration

    python -m pytest tests/test_kg.py      (needs rdflib + pyshacl)
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "kg"))
from ontology import AnnualReport, Company, Period  # noqa: E402
from ontology.financials import FinancialMetric  # noqa: E402
from ontology.core import SourceRef  # noqa: E402
from to_rdf import convert_files, load_dataset  # noqa: E402

CO = Company(name="Testco AG", short_name="Testco", ticker="TST", country="Germany")


def metric(doc, name, concept, fy, value, end, instant=False, statement="income_statement"):
    return FinancialMetric(
        company_name=CO.name, metric_key=f"{statement}:{name}|{fy}|GROUP|reported|actual", statement=statement,
        metric_name=name, reported_label=name, standard_concept=concept, concept_match="exact", fiscal_year=fy,
        period=Period(fiscal_year=fy, end_date=end, is_point_in_time=instant), value=value, unit="currency",
        currency="EUR", scale=1_000_000, source=SourceRef(document_id=doc, pages=[10], docling_ref="#/tables/1"))


def report(doc, fy, metrics):
    return AnnualReport(document_id=doc, company=CO, period=Period(fiscal_year=fy, end_date=date(fy, 9, 30)),
                        accounting_framework="IFRS", presentation_currency="EUR", metrics=metrics)


def build(tmp: Path, opening_2025=500.0, closing_instant=True):
    y25, y24, y23 = date(2025, 9, 30), date(2024, 9, 30), date(2023, 9, 30)
    r25 = report("TST_2025", 2025, [
        metric("TST_2025", "revenue", "ifrs-full:Revenue", 2025, 1200, y25),
        metric("TST_2025", "revenue", "ifrs-full:Revenue", 2024, 1105, y24),            # restated (was 1100)
        metric("TST_2025", "cash_at_beginning_of_period", "ifrs-full:CashAndCashEquivalents", 2025, opening_2025,
               y24, True, "cash_flows"),
        metric("TST_2025", "cash_at_end_of_period", "ifrs-full:CashAndCashEquivalents", 2025, 650, y25,
               closing_instant, "cash_flows"),
        metric("TST_2025", "cash_at_end_of_period", "ifrs-full:CashAndCashEquivalents", 2024, 500, y24, True,
               "cash_flows"),
    ])
    r24 = report("TST_2024", 2024, [
        metric("TST_2024", "revenue", "ifrs-full:Revenue", 2024, 1100, y24),
        metric("TST_2024", "revenue", "ifrs-full:Revenue", 2023, 1000, y23),
    ])
    paths = []
    for r in (r25, r24):
        p = tmp / f"{r.document_id}.annual_report.json"
        p.write_text(r.model_dump_json(), encoding="utf-8")
        paths.append(p)
    out = tmp / "out"
    convert_files(paths, out)
    return out


def rows(out, query_file):
    ds = load_dataset(out)
    res = ds.query((ROOT / "kg" / "queries" / query_file).read_text(encoding="utf-8")
                   .replace('"HSBC Holdings plc" "Apple Inc." "Siemens Aktiengesellschaft"', '"Testco AG"')
                   .replace('"ifrs-full:CashAndCashEquivalents" "us-gaap:', '"ifrs-full:Revenue" "ifrs-full:CashAndCashEquivalents" "us-gaap:'))
    return [{str(k): (None if row[k] is None else str(row[k])) for k in res.vars} for row in res]


def shacl(out):
    import validate
    from rdflib import Graph
    shapes = Graph().parse(validate.SHAPES, format="turtle")
    trig = out / "TST_2025.trig"
    validate.validate_file(trig, shapes)
    return trig.with_suffix(".shacl.txt").read_text(encoding="utf-8")


def test_restatement_kept_and_latest_wins():
    with tempfile.TemporaryDirectory() as t:
        out = build(Path(t))
        rs = rows(out, "restatements.rq")
        assert len(rs) == 1 and rs[0]["oldValue"] == "1100.0" and rs[0]["newValue"] == "1105.0"
        assert rs[0]["oldReport"] == "TST_2024" and rs[0]["newReport"] == "TST_2025"
        ts = {(r["periodEnd"], r["value"]) for r in rows(out, "time_series_latest.rq")}
        assert ("2024-09-30", "1105.0") in ts and ("2024-09-30", "1100.0") not in ts
        assert ("2023-09-30", "1000.0") in ts            # only the old report has FY2023: it is kept


def test_consistent_report_passes_shacl():
    with tempfile.TemporaryDirectory() as t:
        txt = shacl(build(Path(t)))
        assert "Violation" not in txt, txt


def test_opening_balance_mismatch_is_a_violation():
    with tempfile.TemporaryDirectory() as t:
        txt = shacl(build(Path(t), opening_2025=480.0))
        assert "BalanceConsistencyShape" in txt


def test_balance_as_duration_is_a_violation():
    with tempfile.TemporaryDirectory() as t:
        txt = shacl(build(Path(t), closing_instant=False))
        assert "PeriodTypeShape" in txt


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok  ", k)
