"""
Siemens-specific readers: the German two-tier board tables, meeting attendance, the list of subsidiaries and
the credit-rating table. They are written for Siemens' layout and live here on purpose: another company's
report gets its own governance.py (or none, and those sections go through the LLM route instead).

Shared helpers (number parsing, country names, slugs) are imported from table_mappers.py.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from ontology import (
    BoardMembership, BoardRole, BodyType, Company, GoverningBody, MeetingAttendance, Person, Representation, SourceRef,
)
from table_mappers import _cell, norm_country

# =========================================================================== #
# Governance tables (German two-tier layout, e.g. Siemens)
# =========================================================================== #
_ROLE_WORDS = r"(First Deputy Chair(?:man|woman)?|Second Deputy Chair(?:man|woman)?|Deputy Chair(?:man|woman)?|Chair(?:man|woman)?)"


def _date(txt: str) -> Optional[date]:
    txt = re.sub(r"\s+\d$", "", txt.strip())
    for fmt in ("%B %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            pass
    return None


def split_person_cell(cell: str) -> dict:
    """'Werner Brandt (Dr. rer. pol.) Second Deputy Chairman' ->
       {name, titles, role_text, footnotes, rest}"""
    t = re.sub(r"\s+", " ", cell).strip()
    since = re.search(r"\((since|until) ([^)]*)\)", t)
    t = re.sub(r"\((since|until|as of) [^)]*\)", "", t).strip()
    titles = None
    m = re.search(r"\(([^)]*(?:Dr\.|Ph\.?D|Prof\.|PhD)[^)]*)\)", t)
    if m:
        titles = m.group(1)
        t = (t[:m.start()] + t[m.end():]).strip()
    # position text starts at the first role keyword
    pos = re.search(r"\b(Member of|President|Chief|" + _ROLE_WORDS + r")", t)
    name_part, rest = (t[:pos.start()], t[pos.start():]) if pos else (t, "")
    footnotes = re.findall(r"\s(\d)\b", " " + name_part)
    name = re.sub(r"\s\d\b", "", name_part).strip(" ,")
    until = _date(since.group(2)) if since and since.group(1) == "until" else None
    return {"name": re.sub(r"\s+", " ", name), "titles": titles, "role_text": rest.strip(),
            "footnotes": footnotes, "since": since.group(0) if since else None, "until": until}


def roles_from_text(text: str, body_type: BodyType) -> list[BoardRole]:
    low = text.lower()
    roles = []
    if re.search(r"\bdeputy chair", low):
        roles.append(BoardRole.DEPUTY_CHAIR)
    elif re.fullmatch(r"chair(man|woman)?", low.strip()) or re.search(r"\bchair(man|woman)? of the (supervisory|managing) board", low):
        roles.append(BoardRole.CHAIR)
    if re.search(r"\bceo\b|chief executive", low) and "ceo of digital" not in low and "ceo of siemens financial" not in low:
        if "president and ceo" in low or "chief executive officer of" in low:
            roles.append(BoardRole.CEO)
    if "chief financial officer" in low:
        roles.append(BoardRole.CFO)
    if body_type == BodyType.MANAGEMENT_BOARD:
        roles.append(BoardRole.EXECUTIVE_MEMBER)
    elif body_type == BodyType.SUPERVISORY_BOARD:
        roles.append(BoardRole.NON_EXECUTIVE_MEMBER)
    return list(dict.fromkeys(roles)) or [BoardRole.MEMBER]


def parse_positions(cell: str, exclude_marker: Optional[str] = None) -> list[tuple[str, Optional[str], str]]:
    """'German positions: → X AG, Munich 1 → Y GmbH, Munich (Chair)' -> [(X AG, None), (Y GmbH, 'Chair')].
    Entries carrying `exclude_marker` (e.g. the 'group company' footnote) are dropped."""
    t = re.sub(r"(\w)- (\w)", r"\1-\2", cell)       # 'Rückversicherungs- Gesellschaft'
    t = re.sub(r"German positions\s*:", "→@DE ", t)
    t = re.sub(r"Positions outside Germany\s*:", "→@INTL ", t)
    out, scope = [], None
    for part in [p.strip() for p in t.split("→") if p.strip()]:
        if part.startswith("@DE") or part.startswith("@INTL"):
            scope = "Germany" if part.startswith("@DE") else None
            part = part.split(" ", 1)[1] if " " in part else ""
            if not part:
                continue
        marks = re.findall(r"\s(\d)(?=\s|$)", " " + part)
        if exclude_marker and exclude_marker in marks:
            continue
        role = None
        m = re.search(r"\(((?:Deputy )?Chair[^)]*)\)", part)
        if m:
            role = m.group(1)
        part = re.sub(r"\([^)]*\)", "", part)
        part = re.sub(r"\s\d(?=\s|$)", "", part).strip(" ,")
        company, _, location = part.rpartition(",") if "," in part else (part, "", "")
        company = company.strip()
        country = scope or norm_country(location)
        if company:
            out.append((re.sub(r"\s+", " ", company), role, country))
    return out


def map_board_members_table(
    table: dict, *, body: GoverningBody, short_name: str, document_id: str, section_path: list[str],
    layout: str, issues: list[str],
) -> None:
    """layout: 'managing_board' (Name|DOB|First appointed|Term|External|Group)
               'supervisory_board' (Name|Occupation|DOB|Member since|Term|Positions; fn 2=employee rep, 4=group co.)"""
    grid = table["data"]["grid"]
    pages = sorted({p["page_no"] for p in table.get("prov", [])})
    start = next(i for i, r in enumerate(grid) if _cell(r, 0).lower() == "name") + 1
    for row in grid[start:]:
        if not _cell(row, 0):
            continue
        info = split_person_cell(_cell(row, 0))
        if layout == "managing_board":
            dob, first, term, ext = _cell(row, 1), _cell(row, 2), _cell(row, 3), _cell(row, 4)
            position = info["role_text"]
            seats = parse_positions(ext)
            representation = Representation.NOT_APPLICABLE
        else:
            position = _cell(row, 1)
            dob, first, term, ext = _cell(row, 2), _cell(row, 3), _cell(row, 4), _cell(row, 5)
            seats = parse_positions(ext, exclude_marker="4")
            representation = Representation.EMPLOYEE if "2" in info["footnotes"] else Representation.SHAREHOLDER
            # board role comes from the name cell ('Chairman'); the occupation column is the person's job
            # elsewhere (e.g. 'President and CEO of Wellcome Leap') and must not create roles here
            occupation = position
            position = info["role_text"] or None
        if not info["name"]:
            issues.append(f"{table['self_ref']}: could not split name from {_cell(row, 0)!r}")
            continue
        person = Person(
            full_name=info["name"], titles=info["titles"], date_of_birth=_date(dob),
            external_board_seats=[Company(name=c, country=k) for c, _, k in seats],
        )
        if layout == "managing_board":
            roles, title = roles_from_text(position, body.body_type), position or None
        else:
            roles = roles_from_text(position or "", body.body_type)
            title = "; ".join(x for x in (position, f"Occupation: {occupation}" if occupation else None) if x)
        body.memberships.append(BoardMembership(
            body_key=body.body_key, person_name=person.full_name, member=person,
            roles=roles, position_title=title or None, left_on=info["until"],
            representation=representation, first_appointed=_date(first),
            term_expires=re.sub(r"\s+\d$", "", term) or None,
            source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                             docling_ref=table["self_ref"], quote=_cell(row, 0)[:120]),
        ))


def map_attendance_table(
    table: dict, *, board: GoverningBody, short_name: str, company: str, document_id: str,
    section_path: list[str], issues: list[str],
) -> list[GoverningBody]:
    """Plenary + committee attendance ('9/9'). Attendance in a committee implies membership, so this
    also yields committee GoverningBody nodes with their members."""
    grid = table["data"]["grid"]
    pages = sorted({p["page_no"] for p in table.get("prov", [])})
    ncols = len(grid[0])
    bodies = {i: _cell(grid[0], i) for i in range(1, ncols)}
    # Docling sometimes splits one person over two rows (name row with empty cells + role/values row)
    rows, pending = [], None
    for r in grid[2:]:
        vals = [_cell(r, i) for i in range(1, ncols)]
        if pending is not None:
            rows.append((pending + " " + _cell(r, 0), vals)); pending = None
        elif not any(vals):
            pending = _cell(r, 0)
        else:
            rows.append((_cell(r, 0), vals))
    by_name = {m.person_name: m for m in board.memberships}
    committees: dict[str, GoverningBody] = {}
    for label, vals in rows:
        if not label:
            continue                            # totals / average row
        info = split_person_cell(label)
        name = info["name"]
        membership = by_name.get(name)
        if membership is None and info["until"]:
            # left during the year: not in the year-end member list, but attended meetings
            membership = BoardMembership(
                body_key=board.body_key, person_name=name, member=Person(full_name=name, titles=info["titles"]),
                roles=[BoardRole.NON_EXECUTIVE_MEMBER], left_on=info["until"], representation=None,
                source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                                 docling_ref=table["self_ref"], quote=label[:120]),
            )
            board.memberships.append(membership)
            by_name[name] = membership
            issues.append(f"{table['self_ref']}: {name!r} left on {info['until']} - added as former member "
                          f"(representation unknown -> LLM route)")
        if membership is None:
            issues.append(f"{table['self_ref']}: attendance row {name!r} not found in board member list")
            continue
        for i in range(1, ncols, 2):           # pairs: 'No.' then 'in %'
            m = re.match(r"^(\d+)\s*/\s*(\d+)$", vals[i - 1])
            if not m:
                continue
            body_name = bodies[i]
            att = MeetingAttendance(body_name=body_name, attended=int(m.group(1)), held=int(m.group(2)))
            membership.attendance.append(att)
            if "supervisory board" in body_name.lower():
                board.meetings_held = max(board.meetings_held or 0, att.held)
                continue
            cb = committees.setdefault(body_name, GoverningBody(
                body_key=f"{short_name} / {body_name}", company_name=company, name=body_name,
                body_type=BodyType.BOARD_COMMITTEE, parent_body_name=board.name, meetings_held=0,
                source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                                 docling_ref=table["self_ref"]),
            ))
            cb.meetings_held = max(cb.meetings_held or 0, att.held)
            cb.memberships.append(BoardMembership(
                body_key=cb.body_key, person_name=name,
                member=Person(full_name=name), roles=[BoardRole.MEMBER],
                representation=membership.representation, attendance=[att],
                source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                                 docling_ref=table["self_ref"], quote=f"{label}: {vals[i - 1]}"),
            ))
    return list(committees.values())


# =========================================================================== #
# List of subsidiaries / associates (IFRS 12 / HGB §313 list)
# =========================================================================== #
_CATEGORY = [
    (re.compile(r"^subsidiaries$", re.I), "subsidiary"),
    (re.compile(r"^associated companies|^joint ventures", re.I), "associate_or_jv"),
    (re.compile(r"^other investments", re.I), "other_investment"),
]
_REGION = re.compile(r"^(?P<region>.+?)\s*\((?P<n>\d+)\s+compan(?:y|ies)\)\s*$", re.I)


def map_holdings_tables(
    tables: list[tuple[dict, list[str]]], *, owner: str, document_id: str, issues: list[str],
) -> tuple[list, dict]:
    """Rows are split by Docling in several ways (name and value on different rows, names wrapped).
    Returns (Ownership list, per-region {stated, parsed} counts) so the result can be checked."""
    from ontology import Ownership

    out, counts = [], {}
    category, region = None, None
    pend_name, pend_val, pend_src = "", None, None

    def emit(name: str, val: str, table: dict, path: list[str]):
        name = re.sub(r"\s+", " ", name).strip(" ,")
        m = re.match(r"^\s*(\d+(?:\.\d+)?)", val or "")
        pct = float(m.group(1)) if m else None
        company, _, location = name.rpartition(", ")
        if not company:
            company, location = name, ""
        country = norm_country(location.split(" / ")[-1]) if " / " in location else (region or "")
        pages = sorted({p["page_no"] for p in table.get("prov", [])})
        out.append(Ownership(
            owner_name=owner, owned_key=f"{company} | {country or 'unknown'}", owned_name=company,
            owned=Company(name=company, country=country or "unknown"),
            owned_country=country or None, percentage=pct, is_subsidiary=(category == "subsidiary"),
            source=SourceRef(document_id=document_id, pages=pages, section_path=path,
                             docling_ref=table["self_ref"], quote=f"{name} | {val}"),
        ))
        key = (category, region)
        counts.setdefault(key, {"stated": None, "parsed": 0})["parsed"] += 1

    for table, path in tables:
        for row in table["data"]["grid"]:
            a = (row[0].get("text") or "").strip()
            b = " ".join((c.get("text") or "") for c in row[1:]).strip()
            if re.match(r"^(september|december|march|june) \d", a, re.I) or "equity interest" in (a + b).lower():
                continue
            cat = next((v for rx, v in _CATEGORY if rx.match(re.sub(r"\s+\d+$", "", a))), None)
            if cat and not b:
                category, region = cat, None
                continue
            m = re.search(r"\((\d+)\s+compan(?:y|ies)\)", a)
            if m:
                # Docling sometimes glues the region header to the next entry: 'Asia, Australia (22 companies) X, City'
                region = a[:m.start()].strip()
                counts.setdefault((category, region), {"stated": None, "parsed": 0})["stated"] = int(m.group(1))
                rest = a[m.end():].strip()
                if not rest:
                    continue
                if rest.startswith("/"):
                    issues.append(f"{table['self_ref']}: location fragment {rest!r} glued to region header - "
                                  f"previous entry may be incomplete")
                    continue
                a = rest
            if a and b:
                if pend_name:                              # name started on previous row(s)
                    emit(pend_name + " " + a, b, table, path); pend_name = ""
                elif "," in a:
                    emit(a, b, table, path)
                else:                                      # wrapped: location follows on next row
                    pend_name, pend_val, pend_src = a, b, (table, path)
            elif a and not b:
                if pend_val is not None:
                    emit(pend_name + " " + a, pend_val, *pend_src); pend_name, pend_val = "", None
                elif "," in a or pend_name:
                    pend_name = (pend_name + " " + a).strip()
                else:
                    issues.append(f"{table['self_ref']}: holdings label without company/value skipped: {a!r}")
            elif b and not a and pend_name:
                emit(pend_name, b, table, path); pend_name = ""
    if pend_name:
        issues.append(f"holdings: dangling name at end of list: {pend_name!r}")
    for (cat, reg), c in counts.items():
        if c["stated"] is not None and c["stated"] != c["parsed"]:
            issues.append(f"holdings count mismatch [{cat} / {reg}]: stated {c['stated']}, parsed {c['parsed']}")
    return out, counts


# =========================================================================== #
# Credit rating table (generic: agencies in the header, long-/short-term rows)
# =========================================================================== #
RATING_AGENCIES = {
    "moody": ("Moody's Investors Service", "United States"),
    "s&p": ("S&P Global Ratings", "United States"),
    "standard & poor": ("S&P Global Ratings", "United States"),
    "fitch": ("Fitch Ratings", "United States"),
    "scope ratings": ("Scope Ratings", "Germany"),
    "dbrs": ("DBRS Morningstar", "Canada"),
}


def is_rating_table(table: dict) -> bool:
    """Agency names in the header rows AND long-/short-term in the row labels (not anywhere in the table:
    'Scope 3' in a sustainability table must not look like 'Scope Ratings')."""
    grid = table["data"]["grid"]
    if not grid:
        return False
    h = next((i for i, r in enumerate(grid) if _cell(r, 0)), len(grid))
    header = " ".join(_cell(r, i) for r in grid[:h] for i in range(len(r))).lower()
    labels = " ".join(_cell(r, 0) for r in grid[h:]).lower()
    return any(k in header for k in RATING_AGENCIES) and bool(re.search(r"\b(long|short)[- ]term", labels))


def map_rating_table(table: dict, *, company: str, document_id: str, section_path: list[str],
                     issues: list[str]) -> list:
    from ontology import CreditRatingRecord

    grid = table["data"]["grid"]
    pages = sorted({p["page_no"] for p in table.get("prov", [])})
    ncols = len(grid[0])
    h = next((i for i, r in enumerate(grid) if _cell(r, 0)), len(grid))
    cols = {}
    for i in range(1, ncols):
        txt = " ".join(_cell(r, i) for r in grid[:h])
        agency = next((v for k, v in RATING_AGENCIES.items() if k in txt.lower()), None)
        m = re.search(r"([A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]+ \d{4})", txt)
        as_of = _date(m.group(1).replace("Sep ", "September ").replace("Dec ", "December ")
                      .replace("Mar ", "March ").replace("Jun ", "June ")) if m else None
        if agency:
            cols[i] = (agency, as_of)
    out = []
    for row in grid[h:]:
        label = _cell(row, 0).lower()
        term = "long-term" if "long" in label else "short-term" if "short" in label else None
        if not term:
            continue
        for i, (agency, as_of) in cols.items():
            rating = _cell(row, i)
            if not rating or rating in ("-", "–"):
                continue
            out.append(CreditRatingRecord(
                company_name=company, rating_key=f"{agency[0]}|{term}|{as_of}",
                agency_name=agency[0], agency=Company(name=agency[0], country=agency[1]),
                term=term, rating=rating, as_of=as_of,
                source=SourceRef(document_id=document_id, pages=pages, section_path=section_path,
                                 docling_ref=table["self_ref"], quote=f"{_cell(row, 0)}: {rating}"),
            ))
    if not out:
        issues.append(f"{table['self_ref']}: looks like a rating table but no rating could be read")
    return out
