"""
Deterministic table -> ontology mappers. Numbers never go through an LLM.

Shared by every company:
    number parsing, unit/scale detection, header dates, map_statement_table (statements and segment tables)
Company-specific readers (boards, subsidiaries, ratings, odd statement layouts) live in companies/<name>/.
Anything that does not parse cleanly is reported in `issues`, never guessed.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Callable, Union
from typing import Optional

from ontology import Basis, FinancialMetric, MeasureKind, Period, SourceRef, ValueUnit

# IFRS concepts are attached afterwards by concepts.py from concept_maps/ (reviewed mapping files).

COUNTRY_ALIASES = {"usa": "United States", "u.s.": "United States", "us": "United States",
                   "uk": "United Kingdom", "u.k.": "United Kingdom", "great britain": "United Kingdom"}


def norm_country(c: str) -> str:
    c = re.sub(r"\s\d$", "", c.strip())
    return COUNTRY_ALIASES.get(c.lower(), c) or "unknown"


CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "₺": "TRY", "eur": "EUR", "usd": "USD", "gbp": "GBP"}
SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_ABBR_SCALE = {"k": 1_000, "000": 1_000, "m": 1_000_000, "bn": 1_000_000_000}
# 'in millions' / 'millions of €' / '$m' / '$bn' / '£000'. The EARLIEST hit in the text wins, so Apple's
# '(In millions, except number of shares, which are reflected in thousands ...)' gives million, not thousand.
_UNIT_RX = re.compile(
    r"\bin\s+(?P<w1>thousand|million|billion)s?\b"
    r"|(?<![A-Za-z])(?:US\$|HK\$|[$€£]|USD|EUR|GBP)\s?(?P<a>bn|m|k|000)\b"
    r"|\b(?P<w2>thousand|million|billion)s?\b", re.I)
_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
           "jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec")
_DATE_RX = re.compile(rf"\b(?:(?P<m1>{_MONTHS})\.?\s+(?P<d1>\d{{1,2}}),?\s+(?P<y1>(?:19|20)\d\d)"
                      rf"|(?P<d2>\d{{1,2}})\s+(?P<m2>{_MONTHS})\.?,?\s+(?P<y2>(?:19|20)\d\d))\b", re.I)

_NUM = re.compile(r"^\(?-?[\d,]*\.?\d+\)?\s*%?\)?$")


def slug(text: str) -> str:
    text = re.sub(r"\(.*?\)", "", text.lower())
    text = text.replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def parse_number(cell: str) -> tuple[Optional[float], bool]:
    """'(48,515)' -> -48515 ; '14.9%' -> 14.9 ; '(4)%' -> -4. Returns (value, is_percent).
    Raises ValueError for anything ambiguous (e.g. a note number merged into the value)."""
    t = cell.strip().replace("−", "-").replace("–", "-").replace("—", "-")
    t = re.sub(r"^(?:US)?[$€£]\s?(?:m|bn)\s+(?=[\d(-])", "", t)    # HSBC: '$m 23,131' (unit glued to first value)
    t = re.sub(r"(?:US|HK|C|A)?[$€£]", "", t)             # 'US$ 391,035' / '$ (2,266)' -> number only
    t = re.sub(r"\(\s+", "(", t)
    t = re.sub(r"\s+\)", ")", t).strip()                  # '(2,266 )' as PDFs often print it
    if t in ("", "-", "--", "n/a", "n.a.", "nm", "n.m."):
        return None, False
    if not _NUM.match(t):
        raise ValueError(f"unparseable number: {cell!r}")
    pct = "%" in t
    neg = t.startswith("(") or t.startswith("-")
    v = float(re.sub(r"[^\d.]", "", t))
    return (-v if neg else v), pct


def _cell(row, i) -> str:
    return (row[i].get("text") or "").strip() if i < len(row) else ""


def _scales_in(text: str) -> list[int]:
    """All unit scales mentioned in `text`, in order of appearance (first = the one that governs)."""
    out = []
    for m in _UNIT_RX.finditer(text):
        w = (m.group("w1") or m.group("w2") or "").lower()
        out.append(SCALES[w] if w else _ABBR_SCALE[m.group("a").lower()])
    return out


def _header_info(header_text: str) -> tuple[Optional[str], Optional[int]]:
    """(currency, scale). scale is None when the text names no unit (the caller must say so, not guess 1)."""
    low = header_text.lower()
    cur = next((iso for sym, iso in CURRENCY_SYMBOLS.items() if sym in low), None)
    sc = _scales_in(header_text)
    return cur, (sc[0] if sc else None)


def parse_header_date(text: str) -> Optional[date]:
    """'September 28, 2024' / 'Sep 30, 2025' / '31 December 2025' -> date. None if no full date in text."""
    m = _DATE_RX.search(text or "")
    if not m:
        return None
    mon, day, yr = (m.group("m1"), m.group("d1"), m.group("y1")) if m.group("m1") else \
                   (m.group("m2"), m.group("d2"), m.group("y2"))
    try:
        return datetime.strptime(f"{mon[:3].title()} {int(day)} {yr}", "%b %d %Y").date()
    except ValueError:
        return None


def _end_date(fy_end: "Union[tuple[int, int], Callable[[int], date]]", year: int) -> date:
    """Fiscal year-end: a fixed (month, day), or a function year -> date (Apple: last Saturday of September)."""
    return fy_end(year) if callable(fy_end) else date(year, *fy_end)


_STATEMENT_SIGNATURES = [          # row-label evidence for which primary statement a table is
    ("cash_flows", r"operating activities|investing activities|financing activities"),
    ("financial_position", r"total assets|total liabilities"),
    ("comprehensive_income", r"other comprehensive income|comprehensive income"),
    ("income_statement", r"net sales|total revenue|revenue|net income|profit for the year|profit before tax|operating income"),
]


def statement_from_rows(table: dict) -> Optional[str]:
    """Fallback when the heading does not name the statement (Docling often attaches the title elsewhere)."""
    labels = " | ".join(_cell(r, 0).lower() for r in table["data"]["grid"])
    for kind, rx in _STATEMENT_SIGNATURES:
        if re.search(rx, labels):
            return kind
    return None


def map_statement_table(
    table: dict, *, company: str, document_id: str, section_path: list[str],
    fy_end, segment: Optional[str] = None, issues: list[str],
    default_currency: Optional[str] = None, statement: str = "notes", units_hint: str = "",
    extra_close: Optional[Callable[[str], bool]] = None,
) -> list[FinancialMetric]:
    """fy_end: (month, day) or a function year -> date. units_hint: text printed just above the table
    (e.g. '(In millions, except ...)'), used only when the table's own header names no unit."""
    grid = table["data"]["grid"]
    if not grid:
        return []
    ncols = len(grid[0])

    # header rows: until the first row with a label and a parseable number
    def is_data(row):
        label = _cell(row, 0)
        if not label or label.startswith("(") or re.match(r"^(in )?(millions|thousands|billions)", label, re.I):
            return False
        cells = [_cell(row, i) for i in range(1, ncols)]
        if all(re.fullmatch(r"(Fiscal\s+)?(19|20)\d\d", c) or not c for c in cells):
            return False   # a row of year labels is a header, not data
        for i in range(1, ncols):
            try:
                if parse_number(_cell(row, i))[0] is not None:
                    return True
            except ValueError:
                pass
        return False

    h = next((i for i, r in enumerate(grid) if is_data(r)), len(grid))
    # Apple-style section rows ('Net sales:') directly above the first data row belong to the body, not the header
    while h > 1 and _cell(grid[h - 1], 0).endswith(":") and not any(_cell(grid[h - 1], i) for i in range(1, ncols)):
        h -= 1
    header = grid[:h]
    header_text = " ".join(_cell(r, i) for r in header for i in range(ncols))
    currency, scale = _header_info(header_text)
    hint_cur, hint_scale = _header_info(units_hint)
    scale_src = "header"
    if scale is None and hint_scale is not None:
        scale, scale_src = hint_scale, "text above table"
    if scale is None and h < len(grid):      # HSBC OCI table: unit glued to the first value ('$m 23,131')
        first = _header_info(" ".join(_cell(grid[h], i) for i in range(ncols)))
        if first[1] is not None and not hint_scale:
            scale, scale_src = first[1], "first data row"
    currency = currency or hint_cur or default_currency
    unit_scales = _scales_in(header_text + " " + (units_hint if scale_src != "header" else ""))
    if scale is None:
        scale = 1
        issues.append(f"{table['self_ref']}: no unit (thousands/millions/billions) found in header or text above "
                      f"-> scale defaulted to 1, CHECK")
    elif len(set(unit_scales)) > 1:
        issues.append(f"{table['self_ref']}: several units mentioned {sorted(set(unit_scales))}; used the first "
                      f"({scale:,}, from {scale_src}). Rows in another unit (share counts) are handled separately.")
    # share counts are often stated in a different unit than money ('number of shares ... in thousands')
    sh = re.search(r"shares[^.)]{0,80}?\b(?:in|reflected in)\s+(thousand|million)s?\b", header_text + " " + units_hint, re.I)
    shares_scale = SCALES[sh.group(1).lower()] if sh else 1

    # column roles
    year_col: dict[int, int] = {}
    col_end: dict[int, date] = {}      # full period-end date when the column header prints one
    change_col: dict[int, Basis] = {}
    for i in range(1, ncols):
        col_txt = " ".join(_cell(r, i) for r in header)
        m = re.search(r"\b(19|20)\d\d\b", col_txt)
        if "change" in col_txt.lower():
            low = col_txt.lower()
            change_col[i] = Basis.COMPARABLE if "comp" in low else (
                Basis.ADJUSTED if "adj" in low else Basis.REPORTED)
        elif m and not re.search(r"note", col_txt, re.I):
            year_col[i] = int(m.group())
            d = parse_header_date(col_txt)
            if d and d.year == year_col[i]:
                col_end[i] = d
    if not year_col:
        issues.append(f"{table['self_ref']}: no year columns found in header {header_text[:80]!r}")
        return []
    current_year = max(year_col.values())
    pages = sorted({p["page_no"] for p in table.get("prov", [])})

    out: list[FinancialMetric] = []
    parent_label = None
    section_colon = False
    section = None          # label-only rows ('Basic earnings per share', 'Cash flows from investing ...')
    seen: dict[str, int] = {}
    point_in_time = statement == "financial_position"
    for row in grid[h:]:
        label = _cell(row, 0)
        if not label:
            continue
        # a section row ('LIABILITIES AND SHAREHOLDERS' EQUITY:') spans all columns: Docling repeats its text in each
        has_values = any(_cell(row, i) and _cell(row, i) != label for i in list(year_col) + list(change_col))
        if not has_values:
            section = slug(label)
            section_colon = label.endswith(":")
            parent_label = None
            continue
        dash_child = bool(re.match(r"^[-–•]\s*\S", label))
        is_child = dash_child or label.lower().startswith(("therein", "thereof", "of which"))
        if dash_child:     # '- interest income 1,2' -> 'interest income' (trailing footnote markers dropped)
            name = slug(re.sub(r"\s+\d(?:,\d)*$", "", label.lstrip("-–• ")))
        else:
            name = slug(label.split(":", 1)[-1]) if is_child else slug(label)
        if is_child and parent_label:
            name = f"{parent_label}__{name}"
        else:
            parent_label = name
        if not name:
            issues.append(f"{table['self_ref']} p{pages}: row label {label!r} gives an empty name - skipped")
            continue
        if section and not is_child:
            name = f"{section}__{name}"
            parent_label = name
            if (extra_close and extra_close(label)) or \
                    (section_colon and label.lower().startswith("total")):
                section = None          # 'Cost of sales:' ends at 'Total cost of sales'; a company hook (extra_close) can close sections at other rows too
                                        # any total/subtotal row ends its section (HSBC: 'Net cash from operating activities')
        lab_ctx = (label + " " + (section or "")).lower().replace("_", " ")
        is_share_count = bool(re.search(r"shares used|number of (ordinary |common )?shares|"
                                        r"weighted.average (number of )?(ordinary |common )?shares", lab_ctx))
        per_share = not is_share_count and bool(re.search(r"per (ordinary |common )?share", lab_ctx))
        # the same label twice in one table (e.g. OCI blocks) cannot be told apart from the row alone
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            issues.append(f"{table['self_ref']} p{pages}: label '{label}' repeats in table -> "
                          f"stored as '{name}__{seen[name]}', check its context")
            name = f"{name}__{seen[name]}"

        def emit(value, pct, year, basis, metric_name, kind_label, col=None):
            unit = ValueUnit.PERCENT if pct else (ValueUnit.PER_SHARE if per_share else
                                                  ValueUnit.COUNT if is_share_count else ValueUnit.CURRENCY)
            seg = segment or "GROUP"
            out.append(FinancialMetric(
                company_name=company,
                metric_key=f"{statement}:{metric_name}|{year}|{seg}|{basis.value}|actual",
                metric_name=metric_name, reported_label=label, statement=statement,
                fiscal_year=year,
                period=Period(fiscal_year=year, end_date=col_end.get(col) or _end_date(fy_end, year),
                              is_point_in_time=point_in_time),
                segment_name=seg, value=value, unit=unit,
                currency=None if (pct or is_share_count) else currency,
                scale=1 if (pct or per_share) else (shares_scale if is_share_count else scale),
                basis=basis, kind=MeasureKind.ACTUAL,
                source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                                 docling_ref=table["self_ref"], quote=f"{label}: {kind_label}"),
            ))

        for i, year in year_col.items():
            raw = _cell(row, i)
            try:
                v, pct = parse_number(raw)
            except ValueError as e:
                issues.append(f"{table['self_ref']} p{pages}: '{label}' {year}: {e}")
                continue
            if v is not None:
                emit(v, pct, year, Basis.REPORTED, name, raw, col=i)
        for i, basis in change_col.items():
            raw = _cell(row, i)
            try:
                v, _ = parse_number(raw)
            except ValueError as e:
                issues.append(f"{table['self_ref']} p{pages}: '{label}' change: {e}")
                continue
            if v is not None:
                emit(v, True, current_year, basis, f"{name}_change_pct", raw)
    return out
