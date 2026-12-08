"""
MODULE targets: forward-looking targets, outlook and guidance.
Answers: stated targets (financial & sustainability), guidance met or missed.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, SourceRef


class StrategicTarget(BaseModel):
    """A forward-looking target the company commits to (financial or sustainability)."""
    model_config = ConfigDict(graph_id_fields=["company_name", "statement"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    statement: str = Field(
        description="Target as stated",
        examples=["Improve our overall energy efficiency by 10%", "Transition to 100% electricity from renewable sources"],
    )
    metric_name: Optional[str] = None
    target_value: Optional[float] = None
    target_year: Optional[int] = None
    baseline_year: Optional[int] = None
    source: SourceRef


MODULE = ModuleSpec(
    name="targets",
    description="Targets, outlook, guidance",
    report_fields=[ReportField("targets", List[StrategicTarget], "HAS_TARGET")],
    routes=[(r"\btargets?\b|outlook|expected developments|guidance", ["StrategicTarget"])],
    alignment={"StrategicTarget": (ABM + "StrategicTarget", "extension")},
)
