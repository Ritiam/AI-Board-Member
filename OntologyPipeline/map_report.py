"""
STEP 2 of the pipeline: map one parsed annual report (Docling JSON) onto the ontology.

    python map_report.py inputs/NYSE_SI_2025.json out_dir/

The company is found from the file name (NYSE_SI_2025 -> 'SI') and everything company-specific comes from its
folder companies/<name>/ (config.json, concept_map.csv and optional statements.py / governance.py; see
company_config.py). Nothing about a particular company is written in this file.

Outputs (in out_dir/) = the hand-off to the graph step:
    <doc>.annual_report.json   AnnualReport instance (deterministic part), validated by Pydantic
    <doc>.chunks.jsonl         every chunk of the report with part / heading path / pages / routes
    <doc>.llm_queue.jsonl      chunks still to be extracted by the LLM, with their target classes
    <doc>.issues.txt           everything that did not parse cleanly (review these, do not ignore)
    <doc>.needs_review.jsonl   the same, structured: reason code, severity, route (human / llm_text / concept_matching /
                               config / none), page and Docling ref (see review_flags.py)

Which parts run is decided by ontology/config.py (modules) AND by the company's `extractors` (readers).
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

import ontology
from company_base import BuildContext, load_parser
from company_config import fiscal_year_end, for_document
from docling_reader import read_document
from review_flags import build_flags, write_flags

def main(src: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    try:
        cfg = for_document(src.stem)
    except SystemExit:      # file renamed: fall back to the name stored inside the Docling JSON
        cfg = for_document(json.loads(src.read_text(encoding="utf-8")).get("name") or src.stem)
    fy_rule = cfg["fiscal_year_end"]
    fy_end = lambda year: fiscal_year_end(fy_rule, year)

    doc, chunks = read_document(src, part_titles=cfg["part_titles"], default_part=cfg["default_part"])
    document_id = doc.get("name") or src.stem
    fy = int(re.search(r"(19|20)\d\d", document_id).group())
    issues: list[str] = []
    tables = {t["self_ref"]: t for t in doc["tables"]}
    on = ontology.is_enabled

    ctx = BuildContext(document_id=document_id, fy=fy, fy_end=fy_end, chunks=chunks, tables=tables, issues=issues, on=on)
    parser = load_parser(cfg)                         # the company's own parser class, or the default one
    result = parser.build(ctx)
    report, handled, concept_stats = result.report, result.handled, result.concept_stats


    stem = src.stem
    (out / f"{stem}.annual_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    with open(out / f"{stem}.chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    n_llm = 0
    with open(out / f"{stem}.llm_queue.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            if c.chunk_id in handled or not c.routes or "SKIP" in c.routes:
                continue
            if c.reporting_entity == "parent_company_only" and c.routes == ["FinancialMetric"]:
                continue   # parent-only (HGB) numbers are out of scope for group-level questions
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
            n_llm += 1
    (out / f"{stem}.issues.txt").write_text("\n".join(issues) + "\n", encoding="utf-8")
    flags = build_flags(document_id, issues, cfg, report, chunks)
    by_route = write_flags(out / f"{stem}.needs_review.jsonl", flags)

    print(ontology.summary())
    print(f"\nmetrics={len(getattr(report, 'metrics', []))} segments={len(getattr(report, 'segments', []))} "
          f"bodies={len(getattr(report, 'governing_bodies', []))} holdings={len(getattr(report, 'holdings', []))} "
          f"ratings={len(getattr(report, 'credit_ratings', []))} "
          f"llm_queue={n_llm} issues={len(issues)}")
    print(f"needs_review: {len(flags)} flags by route {by_route}")
    if ontology.is_enabled("financials"):
        print("IFRS concepts:", concept_stats)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
