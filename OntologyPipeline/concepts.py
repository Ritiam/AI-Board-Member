"""
Attach IFRS taxonomy concepts to FinancialMetric records.

companies/<company>/concept_map.csv  reviewed map: (statement, metric_name) -> concept, match, note
concept_maps/ifrs_2024_concepts.csv  every line-item element of the IFRS Accounting Taxonomy 2024
                                     (names/periods from full_ifrs-cor_2024-03-27.xsd, English labels
                                     from the 2022 label linkbase; IFRS Foundation)

match: exact = same accounting meaning; close = nearest standard element (broader/narrower or a
company grouping); none = no IFRS element (company KPI or derived ratio).
For a company without its own map, rows matched 'exact' in other maps are reused by (statement, label).
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

HERE = Path(__file__).parent / "concept_maps"


TAXONOMY_FILES = {   # framework -> element list used to validate the maps
    "IFRS": "ifrs_2024_concepts.csv",
    "US-GAAP": "usgaap_concepts_observed.csv",   # partial: element names seen in real filings, not the full FASB taxonomy
}


def load_taxonomy(framework: str = "IFRS") -> dict[str, dict]:
    with open(HERE / TAXONOMY_FILES[framework], encoding="utf-8") as f:
        return {r["concept"]: r for r in csv.DictReader(f)}


def _norm(label: str) -> str:
    """Comparison key for a printed label: lowercase words only. A leading '- ' (sub-item marker) and trailing
    footnote references ('interest income 1,2', 'Gain on acquisition 5') are not part of the meaning."""
    label = re.sub(r"^[-–•]\s*", "", label.strip())
    label = re.sub(r"\s+\d(?:\s*,\s*\d)*$", "", label)
    return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()


def load_map(company_short: str, framework: str = "IFRS") -> tuple[dict, dict]:
    """(own map of this company, lines other companies of the same framework matched 'exact')."""
    from company_config import all_configs
    own: dict[tuple[str, str], dict] = {}
    generic: dict[tuple[str, str], dict] = {}
    for cfg in all_configs():
        path = cfg["_dir"] / "concept_map.csv"
        if cfg["framework"] != framework or not path.exists():
            continue
        with open(path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if cfg["short_name"].lower() == company_short.lower():
            own = {(r["statement"], r["metric_name"]): r for r in rows}
        for r in rows:
            if r["match"] == "exact" and r.get("reported_label"):
                generic.setdefault((r["statement"], _norm(r["reported_label"])), r)
    return own, generic


def attach_concepts(metrics: list, company_short: str, issues: list[str], framework: str = "IFRS") -> dict:
    """Sets standard_concept + concept_match on each metric. Returns coverage counts."""
    tax = load_taxonomy(framework)
    own, generic = load_map(company_short, framework)
    stats = {"exact": 0, "close": 0, "none": 0, "unmapped": 0, "derived": 0}
    missing = set()
    unchecked = set()
    for m in metrics:
        if m.metric_name.endswith("_change_pct"):
            m.standard_concept, m.concept_match = None, None          # derived % change, not a reported line
            stats["derived"] += 1
            continue
        row = own.get((m.statement, m.metric_name)) or generic.get((m.statement, _norm(m.reported_label)))
        if row is None:
            m.standard_concept, m.concept_match = None, None
            stats["unmapped"] += 1
            missing.add((m.statement, m.metric_name))
            continue
        concept = row["concept"] or None
        if concept and concept not in tax:
            if framework == "IFRS":
                issues.append(f"concept map: {concept} is not in the IFRS 2024 taxonomy ({m.statement}:{m.metric_name})")
                concept = None
            else:   # US-GAAP list is only a sample of the taxonomy: keep the tag, but record that it is unchecked
                unchecked.add(concept)
        m.standard_concept, m.concept_match = concept, row["match"]
        stats[row["match"]] += 1
    for c in sorted(unchecked):
        issues.append(f"concept map: {c} not found in the sample US-GAAP element list - verify against the FASB taxonomy")
    for s, n in sorted(missing):
        issues.append(f"concept map: no IFRS mapping yet for {s}:{n}")
    return stats
