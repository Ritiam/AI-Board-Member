"""
MODULE financials: numbers from the primary statements, segment tables and notes.
Answers: revenue/margin trends, segment performance, net debt, cash flow, EPS, dividends, R&D share.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, Period, SourceRef, edge


class ValueUnit(str, Enum):
    CURRENCY = "currency"
    PERCENT = "percent"
    RATIO = "ratio"
    COUNT = "count"
    PER_SHARE = "currency_per_share"
    OTHER = "other"              # e.g. tCO2e, MWh: put the unit text in unit_text


class Basis(str, Enum):
    REPORTED = "reported"        # as in the primary statements
    COMPARABLE = "comparable"    # e.g. Siemens "Comp." = excl. currency & portfolio effects
    ADJUSTED = "adjusted"        # company-defined non-GAAP measure
    PRO_FORMA = "pro_forma"


class MeasureKind(str, Enum):
    ACTUAL = "actual"
    TARGET = "target"
    GUIDANCE = "guidance"


class OperatingSegment(BaseModel):
    """IFRS 8 / ASC 280 reportable segment."""
    model_config = ConfigDict(graph_id_fields=["segment_key"])

    segment_key: str = Field(
        description="'<company short name> / <segment name>'",
        examples=["Siemens / Digital Industries", "Siemens / Smart Infrastructure", "Apple / Americas"],
    )
    company_name: str
    name: str = Field(examples=["Digital Industries", "Mobility"])
    description: Optional[str] = None


class FinancialMetric(BaseModel):
    """One reported number for one company, statement, period, segment and basis."""
    # metric_key is built by the pipeline (not guessed by the LLM):
    #   '<statement>:<metric_name>|<fiscal_year>|<segment or GROUP>|<basis>|<kind>'
    # The statement is part of the identity because the same label means different things in
    # different statements (income tax is negative in the income statement and added back,
    # positive, in the cash flow statement).
    # report_scoped (v0.7, read by kg/to_rdf.py): one node per report, because the same key is printed again in
    # next year's report as the comparative column and may be restated there. Each report's number keeps its
    # own node and source; queries pick the latest report or compare them (kg/queries/restatements.rq).
    model_config = ConfigDict(graph_id_fields=["company_name", "metric_key"], report_scoped=True)

    company_name: str = Field(examples=["Siemens", "Apple"])
    metric_key: str = Field(
        examples=["income_statement:revenue|2025|GROUP|reported|actual",
                  "segment_table:profit|2025|Digital Industries|reported|actual"]
    )
    statement: str = Field(
        description="Where the number comes from",
        examples=["income_statement", "comprehensive_income", "financial_position", "cash_flows",
                  "segment_table", "notes", "narrative"],
    )
    metric_name: str = Field(description="Normalised snake_case name", examples=["revenue", "net_income"])
    reported_label: str = Field(description="Label exactly as in the document", examples=["Revenue"])
    standard_concept: Optional[str] = Field(
        None, description="IFRS or US-GAAP taxonomy element (set by the pipeline from concept_maps/)",
        examples=["ifrs-full:Revenue", "ifrs-full:ProfitLoss"],
    )
    concept_match: Optional[str] = Field(
        None, description="'exact' | 'close' | 'none' (no standard element) ; None = not mapped yet",
    )
    # v0.7 - XBRL-style dimension. Some lines carry the same element as their total and differ only by a member
    # (Apple 'Products' and 'Services' net sales are both RevenueFromContractWithCustomerExcludingAssessedTax;
    # the filing separates them with ProductOrServiceAxis). Without these two fields the line and the total
    # would look like two conflicting values for one concept. Both empty = the element on its own (the total).
    dimension_axis: Optional[str] = Field(
        None, description="Taxonomy axis of the dimension, set by the pipeline from concept_maps/",
        examples=["srt:ProductOrServiceAxis"],
    )
    dimension_member: Optional[str] = Field(
        None, description="Member on that axis", examples=["us-gaap:ProductMember", "us-gaap:ServiceMember"],
    )
    fiscal_year: int
    period: Period
    segment_name: str = Field("GROUP", description="'GROUP' for consolidated figures")
    segment: Optional[OperatingSegment] = edge(
        "BELONGS_TO_SEGMENT", reference=True, description="Set when segment_name != GROUP"
    )
    value: float = Field(description="Number as printed (sign applied, scale NOT applied)")
    unit: ValueUnit
    currency: Optional[str] = Field(None, description="ISO 4217; required when unit is currency")
    scale: int = 1
    unit_text: Optional[str] = None
    basis: Basis = Basis.REPORTED
    kind: MeasureKind = MeasureKind.ACTUAL
    inflation_adjusted: bool = Field(False, description="True if restated under IAS 29 / TMS 29")
    source: SourceRef


MODULE = ModuleSpec(
    name="financials",
    description="Statement, segment and note figures",
    report_fields=[
        ReportField("segments", List[OperatingSegment], "HAS_SEGMENT"),
        ReportField("metrics", List[FinancialMetric], "HAS_METRIC"),
    ],
    routes=[
        (r"segment", ["OperatingSegment", "FinancialMetric"]),
        (r"statements? of income|income statement|financial position|balance sheet|cash flows?|"
         r"comprehensive income|changes in equity|results of operations|financial performance|metrics|"
         r"earnings per share|dividend|personnel costs|information about geographies", ["FinancialMetric"]),
    ],
    alignment={
        "FinancialMetric": (ABM + "FinancialMetric", "extension"),
        "OperatingSegment": (ABM + "OperatingSegment", "extension"),
    },
)
