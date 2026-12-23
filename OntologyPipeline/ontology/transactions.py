"""
MODULE transactions: acquisitions, divestments, mergers, joint ventures.
Answers: deals completed or announced and their consideration.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, Company, MonetaryValue, SourceRef, edge


class CorporateTransaction(BaseModel):
    """An acquisition, divestment, merger or joint venture."""
    model_config = ConfigDict(graph_id_fields=["counterparty_name", "transaction_type"])

    company_name: str
    transaction_type: str = Field(
        description="'acquisition' | 'divestment' | 'merger' | 'joint_venture'", examples=["acquisition", "divestment"]
    )
    counterparty_name: str = Field(examples=["Altair Engineering Inc.", "Dotmatics"])
    counterparty: Company = edge("HAS_COUNTERPARTY", reference=True)
    status: Optional[str] = Field(None, description="'announced' | 'completed'")
    consideration: Optional[MonetaryValue] = None
    completion_date: Optional[date] = None
    source: SourceRef


MODULE = ModuleSpec(
    name="transactions",
    description="M&A and divestments",
    report_fields=[ReportField("transactions", List[CorporateTransaction], "HAS_TRANSACTION")],
    routes=[(r"business combination|acquisition|divestment|disposal", ["CorporateTransaction"])],
    alignment={"CorporateTransaction": (ABM + "CorporateTransaction", "extension")},
)
