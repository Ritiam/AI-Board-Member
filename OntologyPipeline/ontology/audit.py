"""
MODULE audit: the external audit of the year.
Answers: who the auditor is, opinion, key audit matters, audit vs non-audit fees.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import FIBO, Company, MonetaryValue, SourceRef, edge


class KeyAuditMatter(BaseModel):
    """A key audit matter (KAM) reported by the external auditor."""
    model_config = ConfigDict(is_entity=False)

    title: str
    summary: Optional[str] = None
    source: Optional[SourceRef] = None


class AuditEngagement(BaseModel):
    """External audit of one fiscal year (FIBO ExternalAuditor plays the auditor role)."""
    model_config = ConfigDict(graph_id_fields=["company_name", "fiscal_year"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    fiscal_year: int = Field(examples=[2024, 2025])
    auditor_name: str = Field(examples=["PricewaterhouseCoopers GmbH", "Ernst & Young LLP"])
    auditor: Company = edge("IS_PERFORMED_BY", reference=True)
    opinion: Optional[str] = Field(None, description="'unqualified' | 'qualified' | 'adverse' | 'disclaimer'")
    key_audit_matters: List[KeyAuditMatter] = Field(default_factory=list)
    audit_fees: Optional[MonetaryValue] = None
    non_audit_fees: Optional[MonetaryValue] = None
    source: Optional[SourceRef] = None


MODULE = ModuleSpec(
    name="audit",
    description="External audit",
    report_fields=[ReportField("audit", Optional[AuditEngagement], "HAS_AUDIT_ENGAGEMENT", many=False)],
    routes=[(r"auditor'?s report|key audit matters|accountant fees", ["AuditEngagement"])],
    part_routes={"auditor_report": ["AuditEngagement"]},
    alignment={"AuditEngagement": (FIBO + "BE/OwnershipAndControl/Executives/ExternalAuditor", "specializes")},
)
