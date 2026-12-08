"""
MODULE compensation: pay awarded to board / executive members.
Answers: CEO pay and its fixed/variable split, change vs prior year, bonus metrics.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, MonetaryValue, Person, SourceRef, edge


class CompensationAward(BaseModel):
    """Compensation awarded to one board/executive member for one fiscal year."""
    model_config = ConfigDict(graph_id_fields=["person_name", "fiscal_year"])

    company_name: str
    person_name: str = Field(examples=["Roland Busch", "Ralf P. Thomas"])
    recipient: Person = edge("IS_AWARDED_TO", reference=True)
    fiscal_year: int = Field(examples=[2024, 2025])
    fixed_pay: Optional[MonetaryValue] = None
    short_term_variable: Optional[MonetaryValue] = None
    long_term_variable: Optional[MonetaryValue] = None
    pension: Optional[MonetaryValue] = None
    total: Optional[MonetaryValue] = None
    source: SourceRef


MODULE = ModuleSpec(
    name="compensation",
    description="Executive and board compensation",
    report_fields=[ReportField("compensation", List[CompensationAward], "HAS_COMPENSATION")],
    routes=[(r"compensation|remuneration", ["CompensationAward"])],
    part_routes={"compensation_report": ["CompensationAward", "Person"]},
    alignment={"CompensationAward": (ABM + "CompensationAward", "extension")},
)
