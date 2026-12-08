"""
THE ONE PLACE TO SWITCH PARTS OF THE ONTOLOGY ON AND OFF.

Set a module to False and it disappears everywhere:
  * its classes are no longer part of AnnualReport (so nothing is extracted into them),
  * its chunks are no longer routed to the LLM queue,
  * its deterministic table mappers are skipped,
  * its checks in verify.py are skipped.

`core` (Company, Person, Period, SourceRef, MonetaryValue) is always on; every module uses it.
To add a new module, see ontology/_module_template.py.
"""

ENABLED_MODULES = {
    "financials":   True,   # FinancialMetric, OperatingSegment       - numbers from statements & segments
    "governance":   True,   # GoverningBody, BoardMembership          - boards, committees, attendance
    "compensation": True,   # CompensationAward                       - executive / board pay
    "risks":        True,   # RiskFactor                              - disclosed risks
    "targets":      True,   # StrategicTarget                         - targets, outlook, guidance
    "legal":        True,   # LegalProceeding                         - litigation, investigations
    "transactions": True,   # CorporateTransaction                    - M&A, divestments
    "holdings":     True,   # Ownership                               - subsidiaries & investments
    "capital_market": True, # ShareInfo, DividendDecision, ShareBuyback, CreditRatingRecord - shares, dividends, ratings
    "audit":        True,   # AuditEngagement, KeyAuditMatter         - external audit
}
