"""
The ontology package. `from ontology import AnnualReport, ...` gives you the model built from the
modules switched on in ontology/config.py.

    core          Company, Person, Period, SourceRef, MonetaryValue   (always on)
    financials    FinancialMetric, OperatingSegment
    governance    GoverningBody, BoardMembership, MeetingAttendance
    compensation  CompensationAward
    risks         RiskFactor
    targets       StrategicTarget
    legal         LegalProceeding
    transactions  CorporateTransaction
    holdings      Ownership
    audit         AuditEngagement, KeyAuditMatter
    capital_market ShareInfo, DividendDecision, ShareBuyback, CreditRatingRecord
"""

from __future__ import annotations

import importlib
from typing import List, Optional

from pydantic import ConfigDict, Field, create_model

from .config import ENABLED_MODULES
from .core import ALIGNMENT as _CORE_ALIGNMENT
from .core import FIBO, ABM, Company, MonetaryValue, Period, Person, SourceRef, edge

# Every module listed in config.py is loaded (in that order); True/False decides if it is used.
MODULE_ORDER = list(ENABLED_MODULES)


def _load(name: str):
    try:
        return importlib.import_module(f".{name}", __name__).MODULE
    except ModuleNotFoundError as e:
        raise ValueError(f"config.py lists module '{name}' but ontology/{name}.py does not exist") from e


ALL_MODULES = {name: _load(name) for name in MODULE_ORDER}
MODULES = {n: m for n, m in ALL_MODULES.items() if ENABLED_MODULES.get(n, False)}


def is_enabled(name: str) -> bool:
    return name in MODULES


# ---------------------------------------------------------------- AnnualReport
_fields = {
    "document_id": (str, Field(examples=["NYSE_SI_2025", "NASDAQ_AAPL_2025"])),
    "company": (Company, edge("ISSUED_BY")),
    "period": (Period, ...),
    "accounting_framework": (Optional[str], Field(None, description="'IFRS' | 'US-GAAP' (same spelling as companies/<name>/config.json)")),
    "presentation_currency": (Optional[str], None),
}
for _m in MODULES.values():
    for _f in _m.report_fields:
        if _f.many:
            _fields[_f.name] = (_f.type_, edge(_f.edge_label, default_factory=list))
        else:
            _fields[_f.name] = (_f.type_, edge(_f.edge_label))

AnnualReport = create_model(
    "AnnualReport",
    __doc__="FIBO Report (with hasReportingPeriod). Root of the template: one per company per fiscal year.",
    __config__=ConfigDict(graph_id_fields=["document_id"]),
    __module__=__name__,
    **_fields,
)

# ---------------------------------------------------------------- lookups used by the pipeline
FIBO_ALIGNMENT = dict(_CORE_ALIGNMENT)
ROUTES: list[tuple[str, list[str]]] = []
PART_ROUTES: dict[str, list[str]] = {}
for _m in MODULES.values():
    FIBO_ALIGNMENT.update(_m.alignment)
    ROUTES.extend(_m.routes)
    for part, classes in _m.part_routes.items():
        PART_ROUTES.setdefault(part, []).extend(c for c in classes if c not in PART_ROUTES.get(part, []))


def summary() -> str:
    lines = []
    for name, m in ALL_MODULES.items():
        flag = "ON " if name in MODULES else "off"
        lines.append(f"[{flag}] {name:13} {m.description:40} -> AnnualReport." +
                     ", ".join(f.name for f in m.report_fields))
    return "\n".join(lines)


# re-export module classes so `from ontology import FinancialMetric` keeps working
from .financials import Basis, FinancialMetric, MeasureKind, OperatingSegment, ValueUnit  # noqa: E402
from .governance import (BoardMembership, BoardRole, BodyType, GoverningBody,  # noqa: E402
                         MeetingAttendance, Representation)
from .compensation import CompensationAward  # noqa: E402
from .risks import RiskCategory, RiskFactor  # noqa: E402
from .targets import StrategicTarget  # noqa: E402
from .legal import LegalProceeding  # noqa: E402
from .transactions import CorporateTransaction  # noqa: E402
from .holdings import Ownership  # noqa: E402
from .audit import AuditEngagement, KeyAuditMatter  # noqa: E402
from .capital_market import CreditRatingRecord, DividendDecision, ShareBuyback, ShareInfo  # noqa: E402
