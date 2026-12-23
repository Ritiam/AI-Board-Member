"""
Sanity checks on a mapped AnnualReport. Run after map_report.py:
    python verify.py out_dir/NYSE_SI_2025.annual_report.json

Checks are facts that must hold in ANY correct extraction, so they catch parsing errors without a
hand-made answer key. Financial checks are written against IFRS taxonomy concepts (not company
labels), so they work for every company whose lines are mapped in companies/<name>/concept_map.csv.
Checks that only fit one company's layout live in companies/<name>/checks.py (hook: run(report, check, skip)).
"""

import csv
import json
import sys
from company_base import load_parser
from company_config import by_short_name
from collections import Counter
from pathlib import Path

TAXONOMY = Path(__file__).parent / "concept_maps" / "ifrs_2024_concepts.csv"


def year_ends(metrics: list) -> dict:
    """fiscal year -> its period end date (the most common end date among that year's flows)."""
    ends: dict = {}
    for m in metrics:
        if not m["period"].get("is_point_in_time"):
            ends.setdefault(m["fiscal_year"], Counter())[m["period"]["end_date"]] += 1
    return {y: c.most_common(1)[0][0] for y, c in ends.items()}


def headline(m: dict, ends: dict) -> bool:
    """A figure for the year itself: not a dimension member (Apple 'Products') and not an opening balance
    (dated at the prior year end, v0.7)."""
    return not m.get("dimension_member") and m["period"]["end_date"] == ends.get(m["fiscal_year"], m["period"]["end_date"])


def balance_checks(metrics: list, check, skip) -> None:
    """v0.7 - stocks reported more than once must agree.
    1. opening balance of year Y = closing balance of year Y-1 (same element, same instant)
    2. any element reported at the same instant in two places (cash-flow closing cash vs balance sheet) has one value
    Only group figures with an exact element; dimension members are compared only with the same member."""
    inst = [m for m in metrics if m["period"].get("is_point_in_time") and m["standard_concept"]
            and m["concept_match"] == "exact" and m["segment_name"] == "GROUP" and m["basis"] == "reported"]
    ends = year_ends(metrics)
    groups: dict = {}
    for m in inst:
        groups.setdefault((m["standard_concept"], m.get("dimension_member"), m["period"]["end_date"]), []).append(m)
    openings = [m for m in inst if m["period"]["end_date"] != ends.get(m["fiscal_year"], m["period"]["end_date"])]
    pairs, bad = 0, []
    for o in openings:
        prior = [m for m in groups[(o["standard_concept"], o.get("dimension_member"), o["period"]["end_date"])]
                 if m["fiscal_year"] == o["fiscal_year"] - 1]
        for p in prior:
            pairs += 1
            if abs(p["value"] * p["scale"] - o["value"] * o["scale"]) > max(p["scale"], o["scale"]):
                bad.append(f"{o['metric_key']}={o['value']} vs {p['metric_key']}={p['value']}")
    if not openings:
        skip("opening balance (Y) = closing balance (Y-1)", "no opening balances in this report")
    else:
        check("opening balance (Y) = closing balance (Y-1)", pairs > 0 and not bad,
              f"{pairs} pairs, {len(openings)} openings" + ("; " + "; ".join(bad[:3]) if bad else ""))
    conflicts = []
    for (concept, member, end), ms in groups.items():
        vals = {round(m["value"] * m["scale"], 6) for m in ms}
        if len(vals) > 1:
            conflicts.append(f"{concept}{'/' + member if member else ''}@{end}: " +
                             ", ".join(f"{m['statement']}:{m['metric_name'][:40]}={m['value']}" for m in ms[:3]))
    check("same element at the same date has one value across statements", not conflicts,
          f"{sum(len(v) > 1 for v in groups.values())} shared instants" + ("; " + " | ".join(conflicts[:3]) if conflicts else ""))


def main(path: str) -> int:
    r = json.load(open(path, encoding="utf-8"))
    fails = 0
    skipped = 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += 0 if ok else 1
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

    def skip(name, why):
        nonlocal skipped
        skipped += 1
        print(f"SKIP {name}  [{why}]")

    fy = r["period"]["fiscal_year"]
    cfg = by_short_name(r["company"]["short_name"]) or {}
    metrics = r.get("metrics")
    framework = r.get("accounting_framework", "IFRS")
    if metrics is None:
        print("skip financial checks (module 'financials' is off)")
    elif framework != "IFRS":
        fy_ = r["period"]["fiscal_year"]
        ends = year_ends(metrics)
        grp = [m for m in metrics if m["segment_name"] == "GROUP" and m["basis"] == "reported"]

        def g(concept, y, statement=None, match="exact"):
            v = {m["value"] for m in grp if m["standard_concept"] == f"us-gaap:{concept}" and m["fiscal_year"] == y
                 and (statement is None or m["statement"] == statement) and m["concept_match"] == match
                 and headline(m, ends)}
            return v.pop() if len(v) == 1 else None

        def near(a, b):
            return None not in (a, b) and abs(a - b) <= 1

        for y in (fy_, fy_ - 1):
            rev = g("RevenueFromContractWithCustomerExcludingAssessedTax", y, "income_statement")
            cos, gp = g("CostOfGoodsAndServicesSold", y, "income_statement"), g("GrossProfit", y)
            check(f"{y} GrossProfit = Revenue - CostOfGoodsAndServicesSold", None not in (rev, cos, gp) and near(rev - cos, gp), f"{rev} - {cos} vs {gp}")
            gp2, opx, oi = gp, g("OperatingExpenses", y), g("OperatingIncomeLoss", y)
            check(f"{y} OperatingIncome = GrossProfit - OperatingExpenses", None not in (gp2, opx, oi) and near(gp2 - opx, oi), f"{gp2} - {opx} vs {oi}")
            ni, ni_cf = g("NetIncomeLoss", y, "income_statement"), g("NetIncomeLoss", y, "cash_flows")
            check(f"{y} NetIncome identical in income statement and cash flow statement", near(ni, ni_cf), f"{ni} vs {ni_cf}")
            ta, tle = g("Assets", y), g("LiabilitiesAndStockholdersEquity", y)
            check(f"{y} Assets = Liabilities and equity", near(ta, tle), f"{ta} vs {tle}")
            tl, eq = g("Liabilities", y), g("StockholdersEquity", y)
            check(f"{y} Liabilities + Equity = Assets", None not in (tl, eq, ta) and near(tl + eq, ta), f"{tl} + {eq} vs {ta}")
        balance_checks(metrics, check, skip)
        skip("IFRS-specific identities", "US-GAAP report: checked with us-gaap concepts above")
        unused = [m for m in metrics if m["concept_match"] is None and not m["metric_name"].endswith("_change_pct")]
        check("every reported line has a concept decision (exact / close / none)", not unused, f"{len(unused)} without")
        missing_src = [m["metric_key"] for m in metrics if not m["source"]["pages"]]
        check("every metric has a source page", not missing_src, f"{len(missing_src)} missing")
    else:
        group = [m for m in metrics if m["segment_name"] == "GROUP" and m["basis"] == "reported"]
        ends = year_ends(metrics)

        def c(concept, year, statement=None):
            """Value of an IFRS concept for the group in a year (optionally from one statement)."""
            vals = {m["value"] for m in group if m["standard_concept"] == f"ifrs-full:{concept}"
                    and m["fiscal_year"] == year and (statement is None or m["statement"] == statement)
                    and m["concept_match"] == "exact" and headline(m, ends)}
            return vals.pop() if len(vals) == 1 else None

        def same(a, b):
            return None not in (a, b) and abs(a - b) <= 1

        for y in (fy, fy - 1):
            # A check applies only when the report presents its operands (a bank has no gross profit, Apple has no
            # discontinued operations). Sign-agnostic: Siemens prints expenses negative, Apple positive.
            rev, cos, gp = c("Revenue", y, "income_statement"), c("CostOfSales", y), c("GrossProfit", y)
            if cos is None and gp is None:
                skip(f"{y} GrossProfit = Revenue - CostOfSales", "company presents neither line")
            else:
                check(f"{y} GrossProfit = Revenue - CostOfSales", None not in (rev, cos, gp) and same(rev - abs(cos), gp),
                      f"{rev} - |{cos}| vs {gp}")
            cont, disc, pl = (c("ProfitLossFromContinuingOperations", y), c("ProfitLossFromDiscontinuedOperations", y),
                              c("ProfitLoss", y, "income_statement"))
            if disc is None and cont is None:
                skip(f"{y} ProfitLoss = continuing + discontinued", "no continuing/discontinued split presented")
            else:
                check(f"{y} ProfitLoss = continuing + discontinued",
                      None not in (cont, pl) and same(cont + (disc or 0), pl), f"{cont} + {disc} vs {pl}")
            nci, own = c("ProfitLossAttributableToNoncontrollingInterests", y), c("ProfitLossAttributableToOwnersOfParent", y)
            if own is None:
                skip(f"{y} ProfitLoss = non-controlling interests + owners", "no exact 'owners of the parent' line in this report")
            else:
                check(f"{y} ProfitLoss = non-controlling interests + owners",
                      None not in (own, pl) and same((nci or 0) + own, pl), f"{nci} + {own} vs {pl}")
            ta, tle = c("Assets", y, "financial_position"), c("EquityAndLiabilities", y)
            if ta is None and tle is None:
                skip(f"{y} Assets = EquityAndLiabilities", "neither concept found (balance sheet not mapped/concepts missing)")
            else:
                check(f"{y} Assets = EquityAndLiabilities", same(ta, tle), f"{ta} vs {tle}")
            pl_cf = c("ProfitLoss", y, "cash_flows")
            if pl is None or pl_cf is None:
                skip(f"{y} ProfitLoss identical in income statement and cash flow statement", "ProfitLoss not found in both statements (cash flow may start from profit before tax)")
            else:
                check(f"{y} ProfitLoss identical in income statement and cash flow statement", same(pl, pl_cf), f"{pl} vs {pl_cf}")

        # concept map quality
        tax = {row["concept"]: row for row in csv.DictReader(open(TAXONOMY, encoding="utf-8"))}
        mapped = [m for m in metrics if m["standard_concept"]]
        check("every IFRS concept used exists in the IFRS 2024 taxonomy",
              all(m["standard_concept"] in tax for m in mapped), f"{len(mapped)} mapped figures")
        wrong_period = [m["metric_key"] for m in mapped
                        if tax.get(m["standard_concept"], {}).get("period") == "instant" and m["statement"] in
                        ("income_statement", "comprehensive_income")]
        check("no point-in-time (balance) concept used for an income statement line", not wrong_period,
              f"{len(wrong_period)} found")
        # v0.7 - every statement: the element's period type (taxonomy) must match the figure's period
        mismatch = [m["metric_key"] for m in mapped if tax.get(m["standard_concept"], {}).get("period") in
                    ("instant", "duration") and (tax[m["standard_concept"]]["period"] == "instant")
                    != bool(m["period"].get("is_point_in_time"))]
        check("instant elements have instant periods, duration elements duration periods", not mismatch,
              f"{len(mismatch)} found" + (": " + ", ".join(mismatch[:3]) if mismatch else ""))
        balance_checks(metrics, check, skip)
        unmapped = [m for m in metrics if m["concept_match"] is None and not m["metric_name"].endswith("_change_pct")]
        cnt = Counter(m["concept_match"] for m in metrics if not m["metric_name"].endswith("_change_pct"))
        check("every reported line has a concept decision (exact / close / none)", not unmapped, dict(cnt))

        seg_ok = {m["segment_name"] for m in metrics if m["statement"] == "segment_table" and m["fiscal_year"] == fy
                  and m["metric_name"] in ("revenue", "profit", "earnings_before_taxes")}
        check("every segment has a headline figure", len(seg_ok) == len(r.get("segments", [])),
              f"{len(seg_ok)}/{len(r.get('segments', []))}")
        missing_src = [m["metric_key"] for m in metrics if not m["source"]["pages"]]
        check("every metric has a source page", not missing_src, f"{len(missing_src)} missing")

    if cfg:                                  # checks that only make sense for this company's layout
        load_parser(cfg).checks(r, check, skip)
    else:
        skip("company-specific checks (ratings, boards)", "none defined for this company")

    print(f"\n{fails} check(s) failed, {skipped} skipped (not applicable)")
    return fails


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
