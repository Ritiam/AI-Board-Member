"""
Review flags: everything the deterministic readers could not handle, or handled suspiciously, as one structured file
per report (out/<doc>.needs_review.jsonl). One JSON object per line:

  id          stable within a report (flag-0001 ...)
  reason      machine-readable code (table below)
  severity    blocking | check | todo | info
  route       who/what should look at it next:
                human            a person checks the cell/table against the PDF
                llm_text         the text goes to the language model step (quote-verified, may answer 'not stated')
                concept_matching the tag-matching flow (model proposes, script validates, person reviews)
                config           fix a company config / layout rule file
                none             informational only
  document_id, pages, ref (Docling ref), detail (the original issue text), original (quoted cell/label if any)

Numbers are never corrected by a model: a 'human' flag keeps the original cell and a person confirms the fix.
Flags come from the issues the readers already log (classified here by pattern) plus structural checks that compare
what the company config expects with what was found.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

# (regex on the issue text, reason, severity, route)
RULES = [
    (r"NO financial metrics extracted", "nothing_extracted", "blocking", "config"),
    (r"unparseable number", "merged_value", "check", "human"),
    (r"no unit \(thousands", "unit_missing", "check", "human"),
    (r"several units mentioned", "mixed_units", "info", "none"),
    (r"repeats in table", "duplicate_label", "check", "human"),
    (r"gives an empty name", "empty_label", "check", "human"),
    (r"no year columns found", "not_a_period_table", "info", "none"),
    (r"table in statement pages not mapped", "table_skipped", "check", "human"),
    (r"holdings count mismatch", "count_mismatch", "check", "human"),
    (r"holdings label without|location fragment", "holdings_fragment", "check", "human"),
    (r"could not split name", "name_split_failed", "check", "human"),
    (r"is a consolidated subsidiary -> removed", "footnote_marker_missing", "info", "none"),
    (r"has no taxonomy map", "concept_framework_unmapped", "todo", "concept_matching"),
    (r"no IFRS mapping yet|is not in the IFRS 2024 taxonomy", "concept_unmapped", "todo", "concept_matching"),
]
REF = re.compile(r"(#/tables/\d+)(?: p\[([\d, ]+)\])?")
QUOTED = re.compile(r"'([^']{1,160})'|\"([^\"]{1,160})\"")

# extractor key -> what a missing reader means for the report
READERS = {
    "boards": "board member lists", "attendance": "board attendance", "segments": "segment tables",
    "holdings": "subsidiary list", "ratings": "credit ratings",
}


def classify(issue: str) -> dict:
    for rx, reason, sev, route in RULES:
        if re.search(rx, issue):
            break
    else:
        reason, sev, route = "other", "check", "human"
    m = REF.search(issue)
    pages = [int(p) for p in re.findall(r"\d+", m.group(2))] if m and m.group(2) else []
    q = QUOTED.findall(issue)
    original = next((a or b for a, b in q[-1:]), None) if reason in ("merged_value", "duplicate_label") else None
    return {"reason": reason, "severity": sev, "route": route, "pages": pages,
            "ref": m.group(1) if m else None, "detail": issue, "original": original}


def build_flags(document_id: str, issues: list[str], cfg: dict, report, chunks: list) -> list[dict]:
    flags = [classify(i) for i in issues if i.strip()]

    # 1. readers the company config does not have: their content can only come from the text route
    ex = cfg["extractors"]
    for key, what in READERS.items():
        if key not in ex:
            flags.append({"reason": "reader_not_configured", "severity": "todo", "route": "llm_text", "pages": [],
                          "ref": None, "original": None,
                          "detail": f"no '{key}' reader in companies/{cfg['_file']}: {what} are not extracted by "
                                    f"rules; read them from the text, or add a layout rule file"})

    # 2. readers that are configured but found nothing (Siemens-style rules on another layout, or truly absent)
    found = {"boards": len(getattr(report, "governing_bodies", []) or []),
             "segments": len(getattr(report, "segments", []) or []),
             "holdings": len(getattr(report, "holdings", []) or []),
             "ratings": len(getattr(report, "credit_ratings", []) or [])}
    for key, n in found.items():
        if key in ex and n == 0:
            flags.append({"reason": "reader_found_nothing", "severity": "check", "route": "llm_text", "pages": [],
                          "ref": None, "original": None,
                          "detail": f"'{key}' reader is configured but found 0 items: either the report has none, "
                                    f"or its layout differs from the rule"})

    # 3. report parts: if one part holds most of the document, heading recognition did not work
    if chunks:
        parts = Counter(c.part for c in chunks)
        part, n = parts.most_common(1)[0]
        if n / len(chunks) > 0.5 and part == cfg["default_part"]:
            flags.append({"reason": "parts_not_recognised", "severity": "check", "route": "config", "pages": [],
                          "ref": None, "original": None,
                          "detail": f"{n} of {len(chunks)} chunks ({n / len(chunks):.0%}) are still in the default part "
                                    f"'{part}': add the report's section headings to part_titles in companies/{cfg['_file']}"})

    for i, f in enumerate(flags, 1):
        f.update(id=f"flag-{i:04d}", document_id=document_id)
    order = ["id", "reason", "severity", "route", "document_id", "pages", "ref", "original", "detail"]
    return [{k: f[k] for k in order} for f in flags]


def write_flags(path: Path, flags: list[dict]) -> dict:
    path.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in flags), encoding="utf-8")
    return dict(Counter(f["route"] for f in flags))
