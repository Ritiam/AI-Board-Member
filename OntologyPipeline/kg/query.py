"""
Run a SPARQL file against every graph in kg/out and print the result as a table.

    python kg/query.py kg/queries/metric_with_source.rq [--out kg/out]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from to_rdf import load_dataset  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("query", type=Path)
    ap.add_argument("--out", type=Path, default=Path("kg/out"))
    args = ap.parse_args()

    ds = load_dataset(args.out)
    result = ds.query(args.query.read_text(encoding="utf-8"))
    header = [str(v) for v in result.vars]
    rows = [["" if x is None else str(x) for x in row] for row in result]
    widths = [min(60, max(len(h), *(len(r[i]) for r in rows))) if rows else len(h) for i, h in enumerate(header)]
    print("  ".join(h.ljust(w) for h, w in zip(header, widths)))
    for r in rows:
        print("  ".join(c[:w].ljust(w) for c, w in zip(r, widths)))
    print(f"({len(rows)} rows)")


if __name__ == "__main__":
    main()
