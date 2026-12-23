"""
Run ONCE per Docling JSON before configuring a new company. Prints what map_report.py needs to know:
  python inspect_docling.py <report>.json [report_inspect.txt]

1. candidate primary-statement tables (kind guess, PDF page, grid shape, header row text, unit text found)
2. the section headers that look like report parts / statements (with page)
3. the first rows of each candidate, so grid problems (merged year header, '$' in its own column) are visible
Page numbers are Docling `page_no` (PDF page index), the same numbers statement_pages in map_report.py uses.
"""
import json
import re
import sys
from pathlib import Path

from table_mappers import _scales_in, statement_from_rows, _cell

src = Path(sys.argv[1])
out = open(sys.argv[2], "w", encoding="utf-8") if len(sys.argv) > 2 else sys.stdout
doc = json.loads(src.read_text(encoding="utf-8"))


def w(*a):
    print(*a, file=out)


w(f"# {src.name}  name={doc.get('name')!r}  pages={len(doc.get('pages', {}))}  tables={len(doc['tables'])}  "
  f"texts={len(doc['texts'])}")

w("\n## Section headers that look like parts / statements")
rx = re.compile(r"statements? of|balance sheet|income statement|financial statements|strategic report|"
                r"report of the directors|item\s+\d+[a-z]?\.|management.s discussion|governance|remuneration|"
                r"directors.? report|risk|notes to", re.I)
for t in doc["texts"]:
    if t.get("label") in ("section_header", "title") and rx.search(t["text"]):
        pg = t["prov"][0]["page_no"] if t.get("prov") else "?"
        w(f"p{pg:>4}  {t['label']:<15} {t['text'][:100]!r}")

w("\n## Candidate primary-statement tables")
by_ref = {t["self_ref"]: t for t in doc["texts"]}
prev_text = {}                       # text item preceding each table in reading order
last = None
def walk(node):
    global last
    for ch in node.get("children", []):
        ref = ch["$ref"]
        coll, idx = ref.split("/")[1:]
        item = doc[coll][int(idx)]
        if coll == "groups":
            walk(item)
        elif coll == "tables":
            prev_text[item["self_ref"]] = last
        elif coll == "texts" and item.get("text"):
            last = item
walk(doc["body"])

for t in doc["tables"]:
    grid = t["data"]["grid"]
    if not grid:
        continue
    kind = statement_from_rows(t)
    if not kind:
        continue
    pages = sorted({p["page_no"] for p in t.get("prov", [])})
    head = " | ".join(_cell(grid[0], i) for i in range(len(grid[0])))
    above = (prev_text.get(t["self_ref"]) or {}).get("text", "")
    scales = _scales_in(" ".join(_cell(r, i) for r in grid[:3] for i in range(len(r))))
    w(f"\n{t['self_ref']}  kind≈{kind}  pages={pages}  shape={len(grid)}x{len(grid[0])}")
    w(f"   unit in first rows: {scales or 'NONE'}   text above: {above[:90]!r} (unit {_scales_in(above) or 'none'})")
    for r in grid[:5]:
        w("   | " + " | ".join(_cell(r, i)[:28] for i in range(len(r))))
