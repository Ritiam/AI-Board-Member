"""
CORE: building blocks every module uses. Always enabled.

Contains the docling-graph edge helper, provenance (SourceRef), Period, MonetaryValue,
and the two entities almost every question touches: Company and Person.
"""

from __future__ import annotations

from datetime import date
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field

FIBO = "https://spec.edmcouncil.org/fibo/ontology/"
ABM = "https://example.org/ai-board-member/ontology/"  # project namespace (replace with team URL)


def edge(label: str, default: Any = None, *, reference: bool = False, **kwargs: Any) -> Any:
    """Declare a field as a graph edge (docling-graph convention, stored in json_schema_extra).
    reference=True means: 'point to an entity described in full elsewhere' (id fields only)."""
    extra = dict(kwargs.pop("json_schema_extra", {}) or {})
    extra["edge_label"] = label
    if reference:
        extra["graph_reference"] = True
    if "default_factory" in kwargs:
        return Field(default_factory=kwargs.pop("default_factory"), json_schema_extra=extra, **kwargs)
    return Field(default, json_schema_extra=extra, **kwargs)


# ----------------------------------------------------------------- components
class SourceRef(BaseModel):
    """Provenance of a fact. Filled by the pipeline from Docling output, never by the LLM."""
    model_config = ConfigDict(is_entity=False)

    document_id: str = Field(description="Document identifier, e.g. 'NYSE_SI_2025'")
    pages: List[int] = Field(default_factory=list, description="1-based page numbers in the PDF")
    section_path: List[str] = Field(default_factory=list, description="Heading path, outermost first")
    docling_ref: Optional[str] = Field(None, description="Docling element ref, e.g. '#/tables/21'")
    quote: Optional[str] = Field(None, description="Short verbatim snippet supporting the fact")


class Period(BaseModel):
    """Reporting period. Fiscal years differ by company (Siemens/Apple: ~30 Sep, HSBC: 31 Dec)."""
    model_config = ConfigDict(is_entity=False)

    fiscal_year: int = Field(description="Fiscal year label as used by the company, e.g. 2025")
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_point_in_time: bool = Field(False, description="True for balance-sheet dates (instant)")


class MonetaryValue(BaseModel):
    """FIBO MonetaryAmount. `amount` is the number as printed; multiply by scale for absolute value."""
    model_config = ConfigDict(is_entity=False)

    amount: float
    currency: str = Field(description="ISO 4217 code, e.g. EUR, USD, TRY")
    scale: int = Field(1, description="1, 1_000, 1_000_000 or 1_000_000_000 as stated in the table header")


# ------------------------------------------------------------------- entities
class Company(BaseModel):
    """FIBO PubliclyHeldCompany; also subsidiaries, auditors, counterparties, outside board seats."""
    # Identity is name + country: groups have many same-named legal entities in different countries
    # ('Siemens Industry Software GmbH' in Cologne, Linz and Zurich are three companies).
    model_config = ConfigDict(graph_id_fields=["name", "country"])

    name: str = Field(
        description="Legal name as written",
        examples=["Siemens Aktiengesellschaft", "Apple Inc.", "HSBC Holdings plc"],
    )
    country: str = Field(
        description="Country of incorporation (FIBO isIncorporatedIn), English short name; 'unknown' if not stated",
        examples=["Germany", "United States", "United Kingdom"],
    )
    short_name: Optional[str] = Field(None, description="Common name", examples=["Siemens", "Apple"])
    ticker: Optional[str] = Field(None, examples=["SIE", "AAPL"])
    lei: Optional[str] = Field(None, description="Legal Entity Identifier (20 chars) if stated")


class Person(BaseModel):
    """FIBO Person. Name without titles or footnote markers; academic titles go to `titles`."""
    model_config = ConfigDict(graph_id_fields=["full_name"])

    full_name: str = Field(
        description="First and last name only",
        examples=["Roland Busch", "Jim Hagemann Snabe", "Birgit Steinborn"],
    )
    titles: Optional[str] = Field(None, description="Academic titles", examples=["Dr. rer. nat.", "Ph.D."])
    date_of_birth: Optional[date] = None
    external_board_seats: List[Company] = edge(
        "MEMBER_OF_BOARD_OF", default_factory=list, reference=True,
        description="Companies OUTSIDE the reporting group where this person holds a board/supervisory seat",
    )


ALIGNMENT = {
    "AnnualReport":  (FIBO + "FND/Arrangements/Reporting/Report", "specializes"),
    "Company":       (FIBO + "BE/LegalEntities/CorporateBodies/PubliclyHeldCompany", "equivalent"),
    "Person":        (FIBO + "FND/AgentsAndPeople/People/Person", "equivalent"),
    "MonetaryValue": (FIBO + "FND/Accounting/CurrencyAmount/MonetaryAmount", "equivalent"),
    "SourceRef":     (ABM + "SourceRef", "extension"),
}
