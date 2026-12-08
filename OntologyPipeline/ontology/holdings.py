"""
MODULE holdings: subsidiaries, associates and other investments.
Answers: principal subsidiaries, countries, ownership percentages.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import FIBO, Company, SourceRef, edge


class Ownership(BaseModel):
    """FIBO EntityOwnership: the reporting company holds `percentage` of `owned`."""
    model_config = ConfigDict(graph_id_fields=["owner_name", "owned_key"])

    owner_name: str = Field(examples=["Siemens", "Apple"])
    owned_key: str = Field(
        description="'<owned company name> | <country>'",
        examples=["Siemens Healthineers AG | Germany", "Siemens Limited | India"],
    )
    owned_name: str = Field(examples=["Siemens Healthineers AG", "Siemens Mobility GmbH"])
    owned: Company = edge("OWNS_STAKE_IN", reference=True)
    owned_country: Optional[str] = None
    percentage: Optional[float] = None
    is_subsidiary: Optional[bool] = Field(None, description="True if consolidated (FIBO Subsidiary role)")
    source: Optional[SourceRef] = None


MODULE = ModuleSpec(
    name="holdings",
    description="Subsidiaries and investments",
    report_fields=[ReportField("holdings", List[Ownership], "HAS_HOLDING")],
    routes=[(r"subsidiaries|interests in other entities|shareholdings", ["Ownership"])],
    alignment={"Ownership": (FIBO + "BE/OwnershipAndControl/OwnershipParties/EntityOwnership", "equivalent")},
)
