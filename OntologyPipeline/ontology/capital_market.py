"""
MODULE capital_market: the company's shares, dividends, buybacks and credit ratings.
Answers: dividend per share history, buybacks, shares outstanding, listing, credit rating and outlook.
All classes align to FIBO SEC (securities) / FBC (credit ratings) / IND (market capitalization).
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import ABM, FIBO, Company, MonetaryValue, SourceRef, edge


class ShareInfo(BaseModel):
    """FIBO ListedShare: one class of the company's shares at a reporting date."""
    model_config = ConfigDict(graph_id_fields=["company_name", "share_key"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    share_key: str = Field(description="'<share class>|<as-of date>'",
                           examples=["registered shares|2025-09-30", "common stock|2025-09-27"])
    share_class: str = Field(examples=["registered shares", "common stock", "ordinary shares"])
    as_of: Optional[date] = None
    shares_issued: Optional[float] = None
    treasury_shares: Optional[float] = None
    shares_outstanding: Optional[float] = Field(None, description="FIBO hasSharesOutstanding")
    exchanges: List[str] = Field(default_factory=list, examples=[["Frankfurt Stock Exchange"]])
    isin: Optional[str] = None
    market_capitalization: Optional[MonetaryValue] = Field(None, description="FIBO MarketCapitalization")
    source: SourceRef


class DividendDecision(BaseModel):
    """FIBO Dividend: a dividend proposed or paid for one fiscal year."""
    model_config = ConfigDict(graph_id_fields=["company_name", "dividend_key"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    dividend_key: str = Field(description="'<fiscal year>|<status>'", examples=["2025|proposed", "2024|paid"])
    fiscal_year: int = Field(description="Fiscal year the dividend is paid for")
    status: str = Field(description="'proposed' | 'approved' | 'paid'", examples=["proposed", "paid"])
    per_share: Optional[MonetaryValue] = None
    total_payout: Optional[MonetaryValue] = None
    payout_ratio_pct: Optional[float] = None
    source: SourceRef


class ShareBuyback(BaseModel):
    """A share buyback programme (project extension; FIBO has no buyback class)."""
    model_config = ConfigDict(graph_id_fields=["company_name", "programme_name"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    programme_name: str = Field(examples=["Share buyback 2021-2026", "2025 share repurchase programme"])
    announced_volume: Optional[MonetaryValue] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    repurchased_in_period: Optional[MonetaryValue] = None
    shares_repurchased_in_period: Optional[float] = None
    source: SourceRef


class CreditRatingRecord(BaseModel):
    """FIBO CreditRating issued by a FIBO CreditRatingAgency."""
    model_config = ConfigDict(graph_id_fields=["company_name", "rating_key"])

    company_name: str = Field(examples=["Siemens", "Apple", "HSBC"])
    rating_key: str = Field(description="'<agency>|<term>|<as-of date>'",
                            examples=["S&P Global Ratings|long-term|2025-09-30", "Moody's|short-term|2025-09-30"])
    agency_name: str = Field(examples=["S&P Global Ratings", "Moody's Investors Service"])
    agency: Company = edge("IS_ISSUED_BY", reference=True)
    term: str = Field(description="'long-term' | 'short-term'", examples=["long-term", "short-term"])
    rating: str = Field(examples=["AA-", "Aa3", "A-1+"])
    outlook: Optional[str] = Field(None, examples=["stable", "positive", "negative"])
    as_of: Optional[date] = None
    source: SourceRef


SEC = FIBO + "SEC/Equities/EquityInstruments/"
MODULE = ModuleSpec(
    name="capital_market",
    description="Shares, dividends, buybacks, credit ratings",
    report_fields=[
        ReportField("shares", List[ShareInfo], "HAS_SHARE_CLASS"),
        ReportField("dividends", List[DividendDecision], "HAS_DIVIDEND"),
        ReportField("buybacks", List[ShareBuyback], "HAS_BUYBACK"),
        ReportField("credit_ratings", List[CreditRatingRecord], "HAS_CREDIT_RATING"),
    ],
    routes=[
        (r"dividend", ["DividendDecision"]),
        (r"share buyback|buyback|repurchase|treasury shares", ["ShareBuyback", "ShareInfo"]),
        (r"common stock|share capital|the siemens share|our share|shareholder structure|stock exchange", ["ShareInfo"]),
        (r"capital structure|capital disclosures|capital management|credit rating|\bratings?\b", ["CreditRatingRecord"]),
    ],
    alignment={
        "ShareInfo": (SEC + "ListedShare", "equivalent"),
        "ShareInfo.shares_outstanding": (SEC + "hasSharesOutstanding", "equivalent"),
        "ShareInfo.market_capitalization": (FIBO + "IND/MarketIndices/BasketIndices/MarketCapitalization", "equivalent"),
        "ShareInfo.exchanges": (FIBO + "FBC/FunctionalEntities/Markets/Exchange", "equivalent"),
        "DividendDecision": (SEC + "Dividend", "equivalent"),
        "ShareBuyback": (ABM + "ShareBuyback", "extension"),
        "CreditRatingRecord": (FIBO + "FBC/DebtAndEquities/CreditRatings/CreditRating", "equivalent"),
        "CreditRatingRecord.agency": (FIBO + "FBC/DebtAndEquities/CreditRatings/CreditRatingAgency", "equivalent"),
    },
)
