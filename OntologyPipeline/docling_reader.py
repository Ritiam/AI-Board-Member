"""
Read a Docling JSON export (DoclingDocument) and turn it into ontology-ready chunks.

Every chunk keeps: part of the report, heading path, pages, Docling refs, and
which ontology classes it should be extracted into (routing). Text goes to the
LLM as markdown; tables are also rendered as markdown tables.

Usage:
    python docling_reader.py NYSE_SI_2025.json out_dir/
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- #
# Report parts. Annual reports bundle several reports; the part decides which reporting entity numbers belong to
# (group vs. parent company only). The heading -> part table is company-specific and lives in companies/<name>.json
# (`part_titles`, `default_part`); nothing is hard-coded here. Headings are matched UNNUMBERED, lowercase, trailing
# '*' ignored.
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# Routing: which ontology classes a chunk feeds. The rules live in the ontology modules
# (ontology/<module>.py -> MODULE.routes / part_routes), so switching a module off in
# ontology/config.py also removes its routes. Only structural skips are defined here.
# --------------------------------------------------------------------------- #
from ontology import PART_ROUTES as _MODULE_PART_ROUTES
from ontology import ROUTES as _MODULE_ROUTES

SKIP_HEADINGS = r"table of contents|table of reports|abbreviation index|esrs index|forward-?looking"
SKIP_PARTS = {"responsibility_statement", "disclaimer", "front_matter"}

NUMBERED = re.compile(r"^(?:NOTE\s+\d{1,2}|[A-Z]\.(?:\d{1,2}\.)*\d{0,2}|\d{1,2}(?:\.\d{1,2})*\.?)\s+\S")


@dataclass
class Chunk:
    chunk_id: str
    document_id: str
    kind: str                      # "text" | "table"
    part: str
    reporting_entity: str | None   # "group" | "parent_company_only"
    heading_path: list[str]
    pages: list[int]
    docling_refs: list[str]
    routes: list[str]
    text: str
    n_words: int = 0


@dataclass
class _State:
    part: str = "front_matter"
    entity: str | None = "group"
    stack: list[tuple[int, str, bool]] = field(default_factory=list)  # (depth, heading, numbered)


# A part heading may carry the year: "Combined Management Report for fiscal 2024" (Siemens 2024), "... 2023/24".
YEAR_SUFFIX = re.compile(r"\s+(?:for\s+(?:the\s+)?(?:(?:fiscal|financial)\s+)?(?:year\s+)?)?"
                         r"(?:fy\s*)?(?:19|20)\d\d(?:\s*[/-]\s*\d{2,4})?$", re.I)


def _part_key(heading: str, part_titles: dict) -> str:
    """The part_titles key for a heading: lowercase, trailing '*' dropped; if that is not a known part title, also try
    without a trailing year ('... for fiscal 2024'). An exact match always wins, so configured titles keep working."""
    key = heading.rstrip(" *").lower()
    if key in part_titles:
        return key
    return YEAR_SUFFIX.sub("", key)


def _depth(heading: str, prev_depth: int) -> int:
    m = re.match(r"^(\d{1,2}(?:\.\d{1,2})*)\.?\s", heading)
    if m:
        return m.group(1).count(".") + 1
    if re.match(r"^NOTE\s+\d+", heading) or re.match(r"^[A-Z]\.\s", heading):
        return 1
    m = re.match(r"^[A-Z]\.(\d+(?:\.\d+)*)", heading)
    if m:
        return m.group(1).count(".") + 2
    return prev_depth + 1          # unnumbered sub-heading sits under the last heading


def _route(path: list[str], part: str = "") -> list[str]:
    """Classes this chunk should be extracted into. [] = not needed by any enabled module."""
    if part in SKIP_PARTS or re.search(SKIP_HEADINGS, " / ".join(path).lower()):
        return ["SKIP"]
    if part in _MODULE_PART_ROUTES:          # e.g. the whole compensation report -> CompensationAward
        return list(_MODULE_PART_ROUTES[part])
    # deepest heading decides first; fall back to the whole path
    for scope in (path[-1:] if path else [], path):
        s = " / ".join(scope).lower()
        hits = [c for rx, classes in _MODULE_ROUTES if re.search(rx, s) for c in classes]
        if hits:
            return list(dict.fromkeys(hits))
    return []


def table_to_markdown(table: dict) -> str:
    grid = table["data"]["grid"]
    rows = []
    for r in grid:
        cells, last = [], None
        for c in r:
            # merged cells repeat in the grid; keep the text once per span
            key = (c.get("start_row_offset_idx"), c.get("start_col_offset_idx"))
            txt = (c.get("text") or "").replace("|", "/").replace("\n", " ").strip()
            cells.append("" if key == last and txt else txt)
            last = key
        rows.append("| " + " | ".join(cells) + " |")
    if len(rows) > 1:
        rows.insert(1, "|" + "---|" * len(grid[0]))
    return "\n".join(rows)


def read_document(path: Path, part_titles: dict | None = None,
                  default_part: str = "front_matter") -> tuple[dict, list[Chunk]]:
    """part_titles: {heading (lowercase): (part, entity)} from the company config; default_part: the part before the
    first recognised heading ('front_matter' is skipped by routing, so a report without recognised part headings
    needs another default or everything is skipped)."""
    part_titles = part_titles or {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    document_id = doc.get("name") or path.stem

    def resolve(ref: str) -> dict:
        _, coll, idx = ref.split("/")
        return doc[coll][int(idx)]

    def walk(node: dict):
        for child in node.get("children", []):
            item = resolve(child["$ref"])
            if item["self_ref"].startswith("#/groups/"):
                yield from walk(item)
            else:
                yield item
                # list items / captions may have children
                if item.get("children"):
                    yield from walk(item)

    st = _State(part=default_part)
    chunks: list[Chunk] = []
    buf: list[dict] = []

    def heading_path() -> list[str]:
        return [h for _, h, _n in st.stack]

    def flush():
        if not buf:
            return
        text = "\n\n".join(("- " if i["label"] == "list_item" else "") + i["text"] for i in buf)
        _emit("text", text, buf)
        buf.clear()

    def _emit(kind: str, text: str, items: list[dict]):
        pages = sorted({p["page_no"] for i in items for p in i.get("prov", [])})
        path_ = heading_path()
        chunks.append(Chunk(
            chunk_id=f"{document_id}#c{len(chunks):05d}",
            document_id=document_id, kind=kind, part=st.part, reporting_entity=st.entity,
            heading_path=path_, pages=pages, docling_refs=[i["self_ref"] for i in items],
            routes=_route(path_, st.part), text=text, n_words=len(text.split()),
        ))

    for item in walk(doc["body"]):
        label = item.get("label")
        if item.get("content_layer") == "furniture" or label in ("page_header", "page_footer"):
            continue
        if label in ("section_header", "title"):
            flush()
            h = item["text"].strip()
            key = _part_key(h, part_titles)
            exact = key == h.rstrip(" *").lower()
            # a year-suffixed title only starts a part we are not already in ('Compensation Report 2025' right under
            # 'Compensation Report' stays a sub-heading)
            if key in part_titles and not NUMBERED.match(h) and (exact or part_titles[key][0] != st.part):
                part, ent = part_titles[key]
                st.part, st.entity = part, (ent if ent is not None else st.entity)
                st.stack = [(0, h.rstrip(" *"), True)]
                continue
            numbered = bool(NUMBERED.match(h))
            # unnumbered headings are leaves under the last numbered heading:
            # drop previous unnumbered siblings (and, for a numbered heading, all of them)
            while st.stack and not st.stack[-1][2]:
                st.stack.pop()
            if numbered:
                d = _depth(h, 0)
                while st.stack and st.stack[-1][0] >= d and st.stack[-1][0] > 0:
                    st.stack.pop()
            else:
                d = (st.stack[-1][0] if st.stack else 0) + 1
            st.stack.append((d, h, numbered))
            continue
        if item["self_ref"].startswith("#/tables/"):
            flush()
            _emit("table", table_to_markdown(item), [item])
            continue
        if item["self_ref"].startswith("#/pictures/"):
            continue
        if label in ("text", "list_item", "footnote", "caption") and item.get("text"):
            buf.append(item)
            if sum(len(i["text"].split()) for i in buf) > 900:   # ~1200 tokens per text chunk
                flush()
    flush()
    return doc, chunks


if __name__ == "__main__":
    from company_config import for_document
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    cfg = for_document(src.stem)
    _, chunks = read_document(src, cfg["part_titles"], cfg["default_part"])
    with open(out / f"{src.stem}.chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    print(f"{len(chunks)} chunks -> {out / (src.stem + '.chunks.jsonl')}")
