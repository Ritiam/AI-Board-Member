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


# v0.7 - cash-flow reconciliation rows. They follow the last activity section ('Cash flows from financing
# activities') but belong to none of them, so they close any open section and get no prefix (for every company).
#   Siemens 'Change in cash and cash equivalents', 'Cash and cash equivalents at beginning of period'
#   HSBC    'Exchange differences in respect of cash ...', 'Cash and cash equivalents at 1 Jan'
#   Apple   'Increase/(Decrease) in cash, ...', 'Cash, cash equivalents, and restricted cash ..., ending balances'
CASH_RECONCILIATION_ROW = re.compile(
    r"^(net\s+)?(increase|decrease|change)\b.{0,40}\bcash\b"
    r"|^effect\s+of\b.{0,60}\bexchange|^exchange\s+differences\b.{0,40}\bcash"
    r"|^(less:?\s+)?cash(,|\s+and\b).{0,140}\b(at|as\s+of)\s+(the\s+)?(beginning|end|start|\d{1,2}\s+[a-z]{3})"
    r"|^cash(,|\s+and\b).{0,140}\b(beginning|ending|opening|closing)\s+balances?",
    re.I)
# ... and the balance rows among them are amounts at a point in time, not flows over the year.
# Opening balance of year Y = the instant at the end of year Y-1 (the IFRS/XBRL convention), so it can be
# compared with the closing balance printed for Y-1.
OPENING_BALANCE = re.compile(r"\b(at|as\s+of)\s+(the\s+)?(beginning|start)\b|\bbeginning\s+(balances?|of\s+(the\s+)?(period|year))\b"
                             r"|\bopening\s+balances?\b|\bat\s+1\s+jan(uary)?\b", re.I)
CLOSING_BALANCE = re.compile(r"\b(at|as\s+of)\s+(the\s+)?end\b|\bending\s+balances?\b|\bclosing\s+balances?\b"
                             r"|\bend\s+of\s+(the\s+)?(period|year)\b|\bat\s+31\s+dec(ember)?\b", re.I)

# v0.7 - parser benchmark rule R1: Docling sometimes pushes a note number into the value cell ('4 (1,451)',
# '17 (594)'). Only accepted when the rest is a grouped or bracketed number, so '1 234' is never split.
_NOTE_IN_VALUE = re.compile(r"^(?P<note>\d{1,2})\s+(?P<value>\(?\s*-?(?:[$€£]\s?)?\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*\)?"
                            r"|\(\s*-?(?:[$€£]\s?)?\d+(?:\.\d+)?\s*\))$")


# v0.7 - Docling failure mode from the parser benchmark: the first data row is absorbed into the column header,
# so a header cell holds the column title AND the value (Apple cash flows: 'September 27, 2025 $ 29,943').
_HEADER_WITH_VALUE = re.compile(r"^(?P<head>.*\b(?:19|20)\d\d)\s+(?P<value>(?:[$€£]\s?)?\(?\s*-?\d[\d,]*(?:\.\d+)?\s*\)?)$")
# a balance label that ends in a date plus a footnote marker: 'Cash and cash equivalents at 31 Dec 6'
_DATE_FOOTNOTE = re.compile(r"(\bat\s+\d{1,2}\s+[A-Za-z]{3,9})\s+\d{1,2}$")


def split_note_prefix(cell: str) -> Optional[tuple[str, str]]:
    """'4 (1,451)' -> ('4', '(1,451)'); None when the cell is not 'note + number'."""
    m = _NOTE_IN_VALUE.match(cell.strip())
    return (m.group("note"), m.group("value")) if m else None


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
    # v0.7 - a labelled header row whose cells all end in 'year + number' is a data row Docling merged into the
    # header (Apple: 'Cash, ..., beginning balances' | 'September 27, 2025 $ 29,943'). Split it back out.
    recovered = []
    for r in grid[:h]:
        cells = {i: _cell(r, i) for i in range(1, ncols) if _cell(r, i)}
        hits = {i: _HEADER_WITH_VALUE.match(t) for i, t in cells.items()}
        if _cell(r, 0) and cells and all(hits.values()):
            head_row = [dict(c) for c in r]
            data_row = [dict(c) for c in r]
            head_row[0]["text"] = ""
            for i, m in hits.items():
                head_row[i]["text"], data_row[i]["text"] = m.group("head"), m.group("value")
            recovered.append((r, head_row, data_row))
    if recovered:
        new_header = [next((hr for r0, hr, _ in recovered if r0 is r), r) for r in grid[:h]]
        grid = new_header + [dr for _, _, dr in recovered] + grid[h:]
        for r0, _, _ in recovered:
            issues.append(f"{table['self_ref']}: row {_cell(r0, 0)[:60]!r} was merged into the column header by "
                          f"the parser; values split back out of the header cells (v0.7)")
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
    first_values: dict[str, tuple] = {}    # name -> printed values, to drop verbatim repeats of a total
    section_children = 0    # bulleted rows directly under a 'Header:' row ('Attributable to:' / '- ...')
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
            section_children = 0
            continue
        dash_child = bool(re.match(r"^[-–•]\s*\S", label))
        is_child = dash_child or label.lower().startswith(("therein", "thereof", "of which"))
        # v0.7 - rows that do not belong to the open section end it before they are named:
        #  * cash-flow reconciliation rows after the last activity block (Siemens: 'Change in cash ...',
        #    'Cash and cash equivalents at beginning of period' were 'cash_flows_from_financing_activities__...')
        #  * the first plain row after a bulleted 'Header:' block (HSBC: 'Attributable to:' / '- ordinary
        #    shareholders' / '- non-controlling interests' / 'Profit for the year'). Apple's 'Net sales:' blocks
        #    hold plain rows, never bullets, so they still close at their 'Total ...' row as before.
        recon_row = statement == "cash_flows" and bool(CASH_RECONCILIATION_ROW.match(label))
        if section and not is_child and (recon_row or (section_colon and section_children)):
            section, section_colon, parent_label, section_children = None, False, None, 0
        balance = None      # 'opening' / 'closing': a stock printed inside a flow statement
        if statement != "financial_position":
            balance = "opening" if OPENING_BALANCE.search(label) else ("closing" if CLOSING_BALANCE.search(label)
                                                                      else None)
        if dash_child:     # '- interest income 1,2' -> 'interest income' (trailing footnote markers dropped)
            name = slug(re.sub(r"\s+\d(?:,\d)*$", "", label.lstrip("-–• ")))
        else:
            name = slug(label.split(":", 1)[-1]) if is_child else slug(_DATE_FOOTNOTE.sub(r"\1", label))
        if is_child and parent_label:
            name = f"{parent_label}__{name}"
        elif is_child and section:
            # bullets directly under 'Attributable to:' are siblings, not children of the first bullet
            # (v0.6 gave 'ordinary_shareholders_of_the_parent_company__non_controlling_interests')
            name = f"{section}__{name}"
            section_children += 1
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
        # v0.7 - a total printed again with the same figures (HSBC repeats 'Profit for the year' under the
        # attribution block) is the same fact: keep the first, drop the repeat
        printed = tuple(_cell(row, i) for i in year_col)
        if name in first_values and first_values[name] == printed:
            issues.append(f"{table['self_ref']} p{pages}: '{label}' printed again with identical values - "
                          f"repeat dropped")
            continue
        first_values.setdefault(name, printed)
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
            # flows cover the fiscal year; stocks are instants. An opening balance of year Y is the instant at
            # the end of Y-1 (v0.6 stamped both balances with the end of Y and a duration)
            if balance == "opening":
                end, instant = _end_date(fy_end, year - 1), True
            elif balance == "closing":
                end, instant = col_end.get(col) or _end_date(fy_end, year), True
            else:
                end, instant = col_end.get(col) or _end_date(fy_end, year), point_in_time
            out.append(FinancialMetric(
                company_name=company,
                metric_key=f"{statement}:{metric_name}|{year}|{seg}|{basis.value}|actual",
                metric_name=metric_name, reported_label=label, statement=statement,
                fiscal_year=year,
                period=Period(fiscal_year=year, end_date=end, is_point_in_time=instant),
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
                note = split_note_prefix(raw)       # R1: '4 (1,451)' = note 4, value (1,451)
                if not note:
                    issues.append(f"{table['self_ref']} p{pages}: '{label}' {year}: {e}")
                    continue
                v, pct = parse_number(note[1])
                issues.append(f"{table['self_ref']} p{pages}: '{label}' {year}: note number {note[0]} split off "
                              f"the value cell {raw!r} (R1)")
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
