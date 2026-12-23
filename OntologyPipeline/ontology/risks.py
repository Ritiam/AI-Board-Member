"""
MODULE risks: risks the company discloses.
Answers: principal risks, new/removed risks vs prior year, regional exposure narrative.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, SourceRef


class RiskCategory(str, Enum):
    STRATEGIC = "strategic"
    OPERATIONAL = "operational"
    FINANCIAL = "financial"
    COMPLIANCE = "compliance"
    SUSTAINABILITY = "sustainability"
    OTHER = "other"


class RiskFactor(BaseModel):
    """
    A risk the company discloses. One node per (company, risk title) across years:
    which annual reports link to it shows when it appeared or disappeared.
    """
    model_config = ConfigDict(graph_id_fields=["company_name", "title"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    title: str = Field(description="Short risk name as stated", examples=["Cybersecurity", "Geopolitical tensions"])
    category: RiskCategory
    description: str
    assessed_impact: Optional[str] = Field(None, description="Company's own rating", examples=["significant"])
    assessed_likelihood: Optional[str] = None
    source: SourceRef


MODULE = ModuleSpec(
    name="risks",
    description="Disclosed risk factors",
    report_fields=[ReportField("risks", List[RiskFactor], "HAS_RISK")],
    routes=[(r"\brisks?\b|risk factors|principal risks", ["RiskFactor"])],
    alignment={"RiskFactor": (ABM + "RiskFactor", "extension")},
)
