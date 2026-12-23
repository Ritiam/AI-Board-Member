"""Tests for report_identity.py, with short front-page excerpts shaped like the real reports in Drive.

    python -m pytest tests/test_report_identity.py      or      python tests/test_report_identity.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from report_identity import check_currency, check_text, front_text  # noqa: E402

SIEMENS = {"name": "Siemens Aktiengesellschaft", "currency": "EUR"}
HSBC = {"name": "HSBC Holdings plc", "currency": "USD"}
APPLE = {"name": "Apple Inc.", "currency": "USD"}

# Siemens Limited (India), saved as NYSE_SI_2022..2024: Docling renders the rupee sign as a backtick.
SIEMENS_INDIA = """Annual Report 2022  Financial Highlights  (` in Million)
2021-22 2020-21 2019-20  Orders received 198,509 146,615  Revenue from operations 152,558 131,045
Profit After Tax (PAT) 15,308 11,030  Dividend - ` Per Share 10 8  Book Value - ` 325.62 290.46
Notice  Directors' Report  Annexure I - Form AOC - 1  Standalone Financial Statements
All amounts in the financial statements are presented in ` in million. Siemens AG, Germany, is the holding company."""

# Siemens AG group report (what NYSE_SI_2025 really is).
SIEMENS_AG = """Siemens Report for fiscal 2025  Combined Management Report  Consolidated Financial Statements
Revenue rose to €79.0 billion. Net income was €10.4 billion. Orders came in at €84.0 billion.
Free cash flow (all figures in millions of €) reached €10,800 million. Dividend of €5.20 per share proposed.
Digital Industries revenue €17.4 billion; Smart Infrastructure revenue €21.4 billion; Mobility €11.6 billion."""

HSBC_GROUP = """HSBC Holdings plc Annual Report and Accounts 2025  A reminder The currency we report in is US dollars.
Reported profit before tax $32.3bn. Revenue $66.1bn. Return on tangible equity 14.6%.
Total assets $3.1tn. Customer lending $0.9tn. Dividends per share $0.66. Hong Kong profit HK$ figures are shown
in US dollars. UK ring-fenced bank results are also given in £ in the legal entity section."""

APPLE_10K = """Apple Inc. Form 10-K  (In millions, except number of shares, which are reflected in thousands, and per-share amounts)
Net sales $ 391,035  Cost of sales $ 210,352  Net income $ 93,736  Earnings per share $ 6.11"""


def doc_from(text: str, page: int = 1) -> dict:
    """A minimal Docling document: one text item per line on the given page."""
    return {"texts": [{"text": line, "prov": [{"page_no": page}]} for line in text.splitlines()], "tables": []}


def test_subsidiary_in_rupees_is_stopped():
    r = check_currency(doc_from(SIEMENS_INDIA), SIEMENS)
    assert not r.ok and r.detected == "INR", r
    assert "INR" in r.message and "EUR" in r.message


def test_group_reports_pass():
    for text, cfg in ((SIEMENS_AG, SIEMENS), (HSBC_GROUP, HSBC), (APPLE_10K, APPLE)):
        r = check_currency(doc_from(text), cfg)
        assert r.ok and r.detected == cfg["currency"], (cfg["name"], r)


def test_little_money_text_is_not_judged():
    r = check_text("Our purpose is to connect customers to opportunities. Contents. Strategic report.", "EUR")
    assert r.ok and r.detected is None


def test_only_front_pages_are_read():
    doc = doc_from(SIEMENS_AG, page=1)
    doc["texts"] += doc_from(SIEMENS_INDIA, page=40)["texts"]          # a subsidiary table deep inside the report
    assert "` in Million" not in front_text(doc)
    assert check_currency(doc, SIEMENS).ok


def test_table_cells_count():
    doc = {"texts": [], "tables": [{"prov": [{"page_no": 2}], "data": {"table_cells": [
        {"text": "(` in Million)"}, {"text": "Revenue"}, {"text": "` 152,558"}, {"text": "Dividend - ` Per Share"},
        {"text": "INR"}]}}]}
    r = check_currency(doc, SIEMENS)
    assert not r.ok and r.detected == "INR", r


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
