"""Unit tests for the v0.7 fixes in table_mappers.map_statement_table, on small synthetic tables.

    python -m pytest tests/        or        python tests/test_mappers.py

The Siemens cash-flow page (p45) is not among the single-page benchmark files, so its reconciliation block
is rebuilt here from the labels and 2025 values of the v0.6 run.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from table_mappers import map_statement_table, split_note_prefix  # noqa: E402
from company_base import load_parser  # noqa: E402
import company_config  # noqa: E402

# HSBC's "a total row closes its section" rule lives in companies/hsbc/company.py
HSBC_CLOSES = load_parser(company_config.for_document("NYSE_HSBC_2025")).closes_section


def table(rows, header_rows=2):
    grid = [[{"text": c, "column_header": i < header_rows and j > 0} for j, c in enumerate(r)]
            for i, r in enumerate(rows)]
    return {"self_ref": "#/tables/0", "data": {"grid": grid}, "prov": [{"page_no": 1}]}


def run(rows, **kw):
    issues = []
    kw.setdefault("fy_end", (9, 30))
    ms = map_statement_table(table(rows), company="T", document_id="T_2025", section_path=[],
                             issues=issues, **kw)
    return {(m.metric_name, m.fiscal_year): m for m in ms}, issues


SIEMENS_CF = [
    ["", "Fiscal year", "Fiscal year"],
    ["(in millions of €)", "2025", "2024"],
    ["Net income", "10,387", "8,992"],
    ["Cash flows from financing activities", "", ""],
    ["Dividends paid to shareholders of Siemens AG", "(4,099)", "(3,707)"],
    ["Cash flows from financing activities - continuing operations", "3,641", "(6,066)"],
    ["Effect of changes in exchange rates on cash and cash equivalents", "(449)", "(212)"],
    ["Change in cash and cash equivalents", "5,135", "(1,014)"],
    ["Cash and cash equivalents at beginning of period", "9,368", "10,382"],
    ["Cash and cash equivalents at end of period", "14,502", "9,368"],
    ["Less: Cash and cash equivalents of assets classified as held for disposal and discontinued operations "
     "at end of period", "7", "212"],
    ["Cash and cash equivalents at end of period (Consolidated Statements of Financial Position)",
     "14,495", "9,156"],
]


def test_siemens_reconciliation_rows_leave_the_financing_section():
    ms, _ = run(SIEMENS_CF, statement="cash_flows")
    names = {n for n, _ in ms}
    assert "cash_flows_from_financing_activities__dividends_paid_to_shareholders_of_siemens_ag" in names
    for n in ("effect_of_changes_in_exchange_rates_on_cash_and_cash_equivalents",
              "change_in_cash_and_cash_equivalents", "cash_and_cash_equivalents_at_beginning_of_period",
              "cash_and_cash_equivalents_at_end_of_period", "cash_and_cash_equivalents_at_end_of_period__2"):
        assert n in names, n
    assert "cash_flows_from_financing_activities__cash_flows_from_financing_activities_continuing_operations" in names
    assert not any(n.startswith("cash_flows_from_financing_activities__") and ("cash_and_cash_equivalents" in n
                   or "exchange_rates" in n) for n in names)


def test_balances_are_instants_and_opening_is_prior_year_end():
    ms, _ = run(SIEMENS_CF, statement="cash_flows")
    op = ms[("cash_and_cash_equivalents_at_beginning_of_period", 2025)]
    cl = ms[("cash_and_cash_equivalents_at_end_of_period", 2024)]
    assert op.period.is_point_in_time and cl.period.is_point_in_time
    assert op.period.end_date == date(2024, 9, 30) == cl.period.end_date
    assert op.fiscal_year == 2025 and op.value == cl.value == 9368
    flow = ms[("change_in_cash_and_cash_equivalents", 2025)]
    assert not flow.period.is_point_in_time and flow.period.end_date == date(2025, 9, 30)
    held = [m for (n, y), m in ms.items() if n.startswith("less_cash_and_cash_equivalents") and y == 2025]
    assert held and held[0].period.is_point_in_time


HSBC_IS = [
    ["", "2025", "2024"],
    ["", "$m", "$m"],
    ["Profit for the year", "23,131", "24,999"],
    ["Attributable to:", "", ""],
    ["- ordinary shareholders of the parent company", "21,102", "22,917"],
    ["- other equity holders", "1,183", "1,062"],
    ["- non-controlling interests", "846", "1,020"],
    ["Profit for the year", "23,131", "24,999"],
    ["Basic earnings per ordinary share", "1.21", "1.25"],
    ["Diluted earnings per ordinary share", "1.20", "1.24"],
]


def test_hsbc_attribution_block():
    ms, issues = run(HSBC_IS, statement="income_statement", fy_end=(12, 31), extra_close=HSBC_CLOSES)
    names = {n for n, _ in ms}
    assert {"attributable_to__ordinary_shareholders_of_the_parent_company", "attributable_to__other_equity_holders",
            "attributable_to__non_controlling_interests", "basic_earnings_per_ordinary_share",
            "diluted_earnings_per_ordinary_share", "profit_for_the_year"} == names
    assert any("repeat dropped" in i for i in issues)
    assert ms[("basic_earnings_per_ordinary_share", 2025)].value == 1.21


def test_hsbc_dated_balances_and_footnote():
    rows = [["", "2025", "2024"], ["", "$m", "$m"],
            ["Net decrease in cash and cash equivalents", "(5,016)", "(48,515)"],
            ["Cash and cash equivalents at 1 Jan", "434,940", "490,933"],
            ["Exchange differences in respect of cash and cash equivalents", "2,963", "(7,478)"],
            ["Cash and cash equivalents at 31 Dec 6", "432,887", "434,940"]]
    ms, _ = run(rows, statement="cash_flows", fy_end=(12, 31), extra_close=HSBC_CLOSES)
    assert ms[("cash_and_cash_equivalents_at_1_jan", 2025)].period.end_date == date(2024, 12, 31)
    assert ms[("cash_and_cash_equivalents_at_31_dec", 2024)].period.end_date == date(2024, 12, 31)
    assert ms[("cash_and_cash_equivalents_at_31_dec", 2024)].period.is_point_in_time


def test_apple_colon_sections_unchanged():
    rows = [["", "2025", "2024"], ["(In millions)", "", ""],
            ["Net sales:", "", ""], ["Products", "$ 307,003", "$ 294,866"], ["Services", "109,158", "96,169"],
            ["Total net sales", "416,161", "391,035"], ["Gross margin", "195,201", "180,683"]]
    ms, _ = run(rows, statement="income_statement")
    assert {n for n, _ in ms} == {"net_sales__products", "net_sales__services", "net_sales__total_net_sales",
                                  "gross_margin"}


def test_header_absorbed_first_row_is_recovered():
    rows = [["", "Years ended", "Years ended"],
            ["Cash, cash equivalents, and restricted cash and cash equivalents, beginning balances",
             "September 27, 2025 $ 29,943", "September 28, 2024 $ 30,737"],
            ["Operating activities:", "", ""], ["Net income", "112,010", "93,736"],
            ["Cash, cash equivalents, and restricted cash and cash equivalents, ending balances",
             "$ 35,934", "$ 29,943"]]
    ms, issues = run(rows, statement="cash_flows", units_hint="(In millions)")
    b = ms[("cash_cash_equivalents_and_restricted_cash_and_cash_equivalents_beginning_balances", 2025)]
    assert b.value == 29943 and b.period.end_date == date(2024, 9, 30) and b.period.is_point_in_time
    assert ms[("operating_activities__net_income", 2025)].period.end_date == date(2025, 9, 27)
    assert any("merged into the column header" in i for i in issues)


def test_r1_note_number_in_value_cell():
    assert split_note_prefix("4 (1,451)") == ("4", "(1,451)")
    assert split_note_prefix("17 (594)") == ("17", "(594)")
    assert split_note_prefix("12 3,456") == ("12", "3,456")
    assert split_note_prefix("1 234") is None and split_note_prefix("(594)") is None
    rows = [["", "2025", "2024"], ["(in millions of €)", "", ""],
            ["Remeasurements of defined benefit plans", "17 (594)", "687"]]
    ms, issues = run(rows, statement="comprehensive_income")
    assert ms[("remeasurements_of_defined_benefit_plans", 2025)].value == -594
    assert any("(R1)" in i for i in issues)


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:      # noqa: BLE001
                fails += 1
                print("FAIL", name, repr(e))
    sys.exit(1 if fails else 0)
