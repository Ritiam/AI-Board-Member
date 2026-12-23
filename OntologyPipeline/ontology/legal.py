"""
MODULE legal: significant legal and regulatory proceedings.
Answers: open proceedings / investigations and provisions for them.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, MonetaryValue, SourceRef


class LegalProceeding(BaseModel):
    """A significant legal or regulatory proceeding disclosed by the company."""
    model_config = ConfigDict(graph_id_fields=["company_name", "title"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    title: str = Field(examples=["Alleged compliance violations", "Antitrust investigation"])
    description: str
    provision: Optional[MonetaryValue] = None
    source: SourceRef


MODULE = ModuleSpec(
    name="legal",
    description="Legal proceedings",
    report_fields=[ReportField("legal_proceedings", List[LegalProceeding], "HAS_LEGAL_PROCEEDING")],
    routes=[(r"legal proceedings|litigation|contingenc", ["LegalProceeding"])],
    alignment={"LegalProceeding": (ABM + "LegalProceeding", "extension")},
)
