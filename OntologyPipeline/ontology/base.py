"""What every module declares. Read this once; each module file is just classes + one ModuleSpec."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ReportField:
    """A field the module adds to AnnualReport, e.g. metrics: List[FinancialMetric] via edge HAS_METRIC."""
    name: str
    type_: Any
    edge_label: str
    many: bool = True


@dataclass
class ModuleSpec:
    name: str
    description: str
    report_fields: list[ReportField]
    # heading-path regex -> classes to extract (routes chunks into the LLM queue)
    routes: list[tuple[str, list[str]]] = field(default_factory=list)
    # report parts that belong to this module wholesale, e.g. 'compensation_report'
    part_routes: dict[str, list[str]] = field(default_factory=dict)
    # class -> (FIBO or project IRI, 'equivalent' | 'specializes' | 'extension')
    alignment: dict[str, tuple[str, str]] = field(default_factory=dict)
