"""verify.balance_checks must catch an opening balance that differs from the prior closing balance."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify import balance_checks  # noqa: E402


def m(name, fy, end, value, instant=True, concept="ifrs-full:CashAndCashEquivalents", statement="cash_flows"):
    return dict(metric_key=f"{statement}:{name}|{fy}|GROUP|reported|actual", metric_name=name, statement=statement,
                fiscal_year=fy, period=dict(end_date=end, is_point_in_time=instant), standard_concept=concept,
                concept_match="exact", segment_name="GROUP", basis="reported", value=value, scale=1_000_000)


def results(metrics):
    out = []
    balance_checks(metrics, lambda n, ok, d="": out.append((n, ok)), lambda n, why: out.append((n, None)))
    return dict(out)


BASE = [m("profit", 2025, "2025-12-31", 10, instant=False, concept="ifrs-full:ProfitLoss", statement="income_statement"),
        m("profit", 2024, "2024-12-31", 9, instant=False, concept="ifrs-full:ProfitLoss", statement="income_statement"),
        m("cash_at_1_jan", 2025, "2024-12-31", 434940), m("cash_at_31_dec", 2025, "2025-12-31", 432887),
        m("cash_at_31_dec", 2024, "2024-12-31", 434940),
        m("cash", 2025, "2025-12-31", 432887, statement="financial_position")]


def test_consistent_balances_pass():
    r = results(BASE)
    assert r["opening balance (Y) = closing balance (Y-1)"] is True
    assert r["same element at the same date has one value across statements"] is True


def test_wrong_opening_fails():
    bad = [dict(x) for x in BASE]
    bad[2] = m("cash_at_1_jan", 2025, "2024-12-31", 434000)
    r = results(bad)
    assert r["opening balance (Y) = closing balance (Y-1)"] is False
    assert r["same element at the same date has one value across statements"] is False


def test_balance_sheet_mismatch_fails():
    bad = BASE[:-1] + [m("cash", 2025, "2025-12-31", 1, statement="financial_position")]
    assert results(bad)["same element at the same date has one value across statements"] is False


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok  ", k)
