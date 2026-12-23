"""
TEMPLATE FOR A NEW MODULE.
  1. copy this file to ontology/<name>.py (e.g. ontology/esg.py) and edit the classes + MODULE below
  2. add  "<name>": True  to ENABLED_MODULES in ontology/config.py
That's it: AnnualReport gets the new field, chunks matching `routes` go to the LLM queue.
Check it with:  python lint_ontology.py
(Add a deterministic table mapper in table_mappers.py only if the data sits in clean tables.)
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, SourceRef


class EmissionFigure(BaseModel):
    """One greenhouse-gas figure for one scope and year."""
    model_config = ConfigDict(graph_id_fields=["company_name", "emission_key"])   # max 2 identity fields

    company_name: str = Field(examples=["Siemens", "Apple"])
    emission_key: str = Field(description="'<scope>|<year>'", examples=["scope_1_2|2025", "scope_3|2025"])
    scope: str = Field(examples=["scope_1_2", "scope_3"])
    year: int
    value: float
    unit_text: str = Field(examples=["tCO2e", "kt CO2e"])
    source: SourceRef                     # every fact keeps its source


MODULE = ModuleSpec(
    name="esg",
    description="Greenhouse-gas emissions",
    report_fields=[ReportField("emissions", List[EmissionFigure], "HAS_EMISSION")],   # edge label: VERB_NOUN
    routes=[(r"emission|ghg|climate change", ["EmissionFigure"])],
    alignment={"EmissionFigure": (ABM + "EmissionFigure", "extension")},
)
