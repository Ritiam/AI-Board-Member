"""
Validate the knowledge graph against kg/shapes.ttl (SHACL, via pySHACL).

    python kg/validate.py kg/out                 # every <document>.trig in the folder
    python kg/validate.py kg/out/NYSE_SI_2025.trig

Each report graph is validated on its own, so a problem is always tied to one document.
Prints a summary per document and writes the full list to <document>.shacl.txt next to the graph.
Exit code 1 if any sh:Violation was found (warnings alone do not fail the run).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from pyshacl import validate
from rdflib import Dataset, Graph, Namespace
from rdflib.namespace import RDF

SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPES = Path(__file__).resolve().parent / "shapes.ttl"


def short(node) -> str:
    s = str(node)
    for base in ("https://example.org/ai-board-member/data/", "https://example.org/ai-board-member/ontology/"):
        s = s.replace(base, "")
    return s


def validate_file(trig: Path, shapes: Graph) -> tuple[int, int]:
    ds = Dataset()
    ds.parse(trig, format="trig")
    data = Graph()
    for ctx in ds.graphs():
        for t in ctx:
            data.add(t)
    onto = trig.parent / "ontology.ttl"       # v0.7: element catalogue (period types) used by PeriodTypeShape
    if onto.exists():
        data.parse(onto, format="turtle")

    conforms, results, _ = validate(data, shacl_graph=shapes, inference="none",
                                    advanced=True, allow_warnings=True)
    rows = []
    for r in results.subjects(RDF.type, SH.ValidationResult):
        sev = short(results.value(r, SH.resultSeverity)).split("#")[-1]
        msg = str(results.value(r, SH.resultMessage) or "")
        path = results.value(r, SH.resultPath)
        value = results.value(r, SH.value)          # report-level rules name the offending metric here
        focus = short(results.value(r, SH.focusNode)) + (f" -> {short(value)}" if value is not None and not path else "")
        rows.append((sev, short(results.value(r, SH.sourceShape)) if not path else short(path), msg, focus))
    rows.sort()

    n_viol = sum(1 for r in rows if r[0] == "Violation")
    n_warn = sum(1 for r in rows if r[0] == "Warning")
    print(f"{trig.stem:20} {len(data):6} triples   {n_viol:4} violations   {n_warn:4} warnings")
    groups = Counter((sev, where, msg.split(':')[0]) for sev, where, msg, _ in rows)
    for (sev, where, msg), n in groups.most_common():
        print(f"    {sev:9} x{n:<4} {where:28} {msg[:90]}")

    report = trig.with_suffix(".shacl.txt")
    report.write_text("\n".join(f"{sev}\t{where}\t{focus}\t{msg}" for sev, where, msg, focus in rows) + "\n",
                      encoding="utf-8")
    return n_viol, n_warn


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("target", type=Path, help="kg/out folder or one .trig file")
    args = ap.parse_args()
    files = sorted(args.target.glob("*.trig")) if args.target.is_dir() else [args.target]
    if not files:
        sys.exit(f"no .trig files in {args.target}; run kg/to_rdf.py first")
    shapes = Graph().parse(SHAPES, format="turtle")
    total_viol = 0
    for f in files:
        v, _ = validate_file(f, shapes)
        total_viol += v
    print("OK: no violations" if total_viol == 0 else f"FAILED: {total_viol} violation(s); see *.shacl.txt")
    sys.exit(1 if total_viol else 0)


if __name__ == "__main__":
    main()
