"""
The pipeline in one place: PDF -> Docling files -> ontology mapping -> checks.

    python pipeline.py init  NYSE_MSFT_2025 --name "Microsoft Corporation" --framework US-GAAP --currency USD --country "United States"
                                  create companies/<name>/ with config.json (+ an empty concept_map.csv) to fill in
    python pipeline.py check NYSE_MSFT_2025       is this company set up well enough to run?
    python pipeline.py run   inputs/NYSE_MSFT_2025.pdf  --out parsed/     PDF in; or a .json to skip the slow PDF step
                                  stops if the report is in another currency than the company's (wrong company?);
                                  --skip-identity-check maps it anyway

`run` writes parsed/<doc_id>/ :  <doc_id>.json .md _tables/  (the Docling files)  +  .annual_report.json .chunks.jsonl
.llm_queue.jsonl .issues.txt .needs_review.jsonl .verify.txt  (the ontology mapping and checks).

It works in a hidden staging folder (parsed/.<doc_id>.partial) and renames it to parsed/<doc_id> only when every step
succeeded. If anything fails, or you stop it (Ctrl+C), the staging folder is deleted: you never see half-done files.

The web app starts this same command in a separate process (so Stop can really stop it) with --json-progress,
which prints one JSON line per progress event on stdout.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import re
import shutil
import signal
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import company_config

ROOT = Path(__file__).resolve().parent
CONCEPT_MAP_HEADER = ["statement", "metric_name", "reported_label", "concept", "match", "note", "review"]


class PipelineError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Is this company set up?
# --------------------------------------------------------------------------- #
@dataclass
class CompanyStatus:
    state: str                      # "ready" | "incomplete" | "no_formatter"
    doc_id: str
    company: Optional[dict] = None
    problems: list = field(default_factory=list)     # why it cannot run
    notes: list = field(default_factory=list)        # it can run, but with a limitation

    @property
    def ready(self) -> bool:
        return self.state == "ready"


def _todo_paths(obj, path="") -> list[str]:
    if isinstance(obj, dict):
        return [p for k, v in obj.items() for p in _todo_paths(v, f"{path}.{k}" if path else k)]
    if isinstance(obj, list):
        return [p for i, v in enumerate(obj) for p in _todo_paths(v, f"{path}[{i}]")]
    return [path] if isinstance(obj, str) and obj.strip().upper() == "TODO" else []


def _concept_rows(cfg: dict) -> int:
    path = cfg["_dir"] / "concept_map.csv"
    if not path.exists():
        return -1
    with open(path, encoding="utf-8") as f:
        return sum(1 for _ in csv.DictReader(f))


def company_status(doc_id: str) -> CompanyStatus:
    """Required to run: companies/<name>/config.json, valid, with no TODO left and the statement location filled in.
    Optional (reported as notes): concept_map.csv, company.py."""
    try:
        cfg = company_config.for_document(doc_id)
    except SystemExit as e:
        msg = str(e.code)
        broken = "no company key found" not in msg
        return CompanyStatus("incomplete" if broken else "no_formatter", doc_id, None, [msg])

    problems = []
    todo = _todo_paths({k: v for k, v in cfg.items() if not k.startswith("_")})
    if todo:
        problems.append("config.json still has TODO in: " + ", ".join(todo))
    ps = cfg["extractors"].get("primary_statements")
    if not ps:
        problems.append("extractors.primary_statements is missing: say where the financial statements are")
    elif ps["by"] == "pages":
        pages = ps.get("pages")
        ok = isinstance(pages, list) and pages and all(
            isinstance(p, list) and len(p) == 2 and all(isinstance(n, int) for n in p) and p[0] <= p[1] for p in pages)
        if not ok and "extractors.primary_statements.pages" not in " ".join(todo) and not any("pages" in t for t in todo):
            problems.append("extractors.primary_statements.pages must look like [[264, 271]] (PDF page numbers)")
    elif ps["by"] == "part" and not ps.get("part"):
        problems.append("extractors.primary_statements.part is empty")
    if not re.search(r"(19|20)\d\d", doc_id):
        problems.append(f"the file name {doc_id!r} has no year (expected e.g. NYSE_MSFT_2025)")

    notes = []
    n = _concept_rows(cfg)
    if n <= 0:
        notes.append("No concept map yet (concept_map.csv): figures are extracted but not tagged with "
                     f"{cfg['framework']} elements; they are listed as unmapped for you to map.")
    from company_base import load_parser
    if not load_parser(cfg).has_governance_readers:
        notes.append("No board / holdings / rating readers (company.py): those sections are not read by rules.")
    return CompanyStatus("ready" if not problems else "incomplete", doc_id, cfg, problems, notes)


# --------------------------------------------------------------------------- #
# New company
# --------------------------------------------------------------------------- #
def scaffold_company(doc_id: str, *, name: str = None, framework: str = None, currency: str = None,
                     country: str = None, folder: str = None) -> Path:
    """Create companies/<folder>/ with a config.json to fill in (TODO marks what you must set) and an empty concept map."""
    tokens = [t for t in re.split(r"[_\-\s.]+", doc_id) if t and not re.fullmatch(r"(19|20)\d\d", t)]
    key = tokens[-1] if len(tokens) > 1 else tokens[0]       # NYSE_MSFT_2025 -> MSFT
    folder = (folder or key).lower()
    target = company_config.DIR / folder
    if target.exists():
        raise PipelineError(f"{target} already exists")
    short = (name or "TODO").split()[0].strip(",.") if name else "TODO"
    cfg = {
        "keys": [key.upper()],
        "name": name or "TODO", "short_name": short, "ticker": key.upper(),
        "country": country or "TODO", "currency": currency or "TODO", "framework": framework or "TODO",
        "fiscal_year_end": {"type": "TODO", "_help": "fixed: {\"type\":\"fixed\",\"month\":6,\"day\":30}  or  "
                            "last_weekday: {\"type\":\"last_weekday\",\"weekday\":\"saturday\",\"month\":9}"},
        "default_part": "report_body",
        "part_titles": {},
        "extractors": {"primary_statements": {
            "by": "pages", "pages": "TODO",
            "_help": "PDF page numbers of the financial statements, e.g. [[32, 36]]. "
                     "Find them with: python inspect_docling.py inputs/<doc>.json"}},
    }
    target.mkdir(parents=True)
    (target / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(target / "concept_map.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(CONCEPT_MAP_HEADER)
    return target


# --------------------------------------------------------------------------- #
# Run
# --------------------------------------------------------------------------- #
Progress = Callable[[int, str], None]


def run_document(source: Path, out_dir: Path, progress: Optional[Progress] = None, check_identity: bool = True) -> dict:
    """Run every step for one document; returns {"doc_id", "dir", "checks_failed"}. Raises PipelineError.
    check_identity: stop before mapping when the report's front pages are in another currency than the company's
    (usually a subsidiary's or another company's report saved under this name; see report_identity.py)."""
    source, out_dir = Path(source), Path(out_dir)
    doc_id = source.stem
    say = progress or (lambda pct, label: None)
    status = company_status(doc_id)
    if not status.ready:
        raise PipelineError("Company-specific formatter not ready: " + " ".join(status.problems))
    if not source.exists():
        raise PipelineError(f"{source} not found")

    out_dir.mkdir(parents=True, exist_ok=True)
    staging, final = out_dir / f".{doc_id}.partial", out_dir / doc_id
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    try:
        json_path = staging / f"{doc_id}.json"
        if source.suffix.lower() == ".pdf":
            if check_identity:                       # seconds, from the PDF's own text: before minutes of Docling
                from report_identity import check_text, pdf_front_text
                cfg = status.company
                ident = check_text(pdf_front_text(source), cfg.get("currency", ""), cfg.get("name") or doc_id)
                if not ident.ok:
                    raise PipelineError(ident.message + " Check the PDF, or run with --skip-identity-check if it is right.")
            from convert_pdfs import convert_pdf, device_label
            say(2, f"Reading the PDF on {device_label()}")
            convert_pdf(source, staging)
        elif source.suffix.lower() == ".json":
            say(2, "Using the existing Docling JSON")
            shutil.copy(source, json_path)
            # keep the .md and _tables/ that sit next to it, or rebuild them from the JSON (no PDF needed)
            md, tables = source.with_suffix(".md"), source.parent / f"{doc_id}_tables"
            if md.exists() and tables.is_dir():
                shutil.copy(md, staging / md.name)
                shutil.copytree(tables, staging / tables.name)
            else:
                say(4, "Rebuilding the Markdown and table files from the JSON")
                from convert_pdfs import side_files_from_json
                side_files_from_json(json_path, staging)
        else:
            raise PipelineError(f"{source.name}: expected a .pdf or a Docling .json")
        if not json_path.exists():
            raise PipelineError("the conversion produced no JSON file")

        if check_identity:
            from report_identity import check_currency
            say(58, "Checking that this is the right company's report")
            ident = check_currency(json.loads(json_path.read_text(encoding="utf-8")), status.company)
            if not ident.ok:
                raise PipelineError(ident.message + " Check the PDF, or run with --skip-identity-check if it is right.")

        say(60, "Mapping to the ontology")
        import map_report
        map_report.main(json_path, staging)

        say(85, "Running checks")
        import verify
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            failed = verify.main(str(staging / f"{doc_id}.annual_report.json"))
        (staging / f"{doc_id}.verify.txt").write_text(buf.getvalue(), encoding="utf-8")

        say(95, "Finishing")
        old = out_dir / f".{doc_id}.old"
        shutil.rmtree(old, ignore_errors=True)
        if final.exists():
            final.rename(old)
        staging.rename(final)
        shutil.rmtree(old, ignore_errors=True)
        say(100, "Done")
        return {"doc_id": doc_id, "dir": str(final), "checks_failed": failed}
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)       # never leave half-done files behind
        raise


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
def _print_status(st: CompanyStatus) -> None:
    label = {"ready": "READY", "incomplete": "NOT READY (setup incomplete)",
             "no_formatter": "NOT READY (company-specific formatter not found)"}[st.state]
    print(f"{st.doc_id}: {label}")
    for p in st.problems:
        print("  problem:", p)
    for n in st.notes:
        print("  note:   ", n)
    if st.state == "no_formatter":
        print(f"  fix:     python pipeline.py init {st.doc_id} --name \"<Company name>\" --framework IFRS|US-GAAP "
              f"--currency <ISO> --country <country>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check"); p.add_argument("doc_id")
    p = sub.add_parser("init"); p.add_argument("doc_id")
    for a in ("name", "framework", "currency", "country", "folder"):
        p.add_argument(f"--{a}")
    p = sub.add_parser("run"); p.add_argument("source"); p.add_argument("--out", default="parsed")
    p.add_argument("--json-progress", action="store_true", help="machine-readable progress on stdout (used by the app)")
    p.add_argument("--skip-identity-check", action="store_true",
                   help="map the report even if its currency does not match the company's config")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        st = company_status(Path(args.doc_id).stem)
        _print_status(st)
        return 0 if st.ready else 1
    if args.cmd == "init":
        try:
            target = scaffold_company(Path(args.doc_id).stem, name=args.name, framework=args.framework,
                                      currency=args.currency, country=args.country, folder=args.folder)
        except PipelineError as e:
            print("error:", e)
            return 1
        print(f"created {target}/config.json and concept_map.csv")
        print("next: replace every TODO in config.json, then:  python pipeline.py check", Path(args.doc_id).stem)
        return 0

    # run
    real_stdout = sys.stdout
    emit = None
    if args.json_progress:
        sys.stdout = sys.stderr                       # stdout is reserved for progress lines
        emit = lambda obj: (real_stdout.write(json.dumps(obj) + "\n"), real_stdout.flush())
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))          # lets the cleanup in run_document run
    try:
        res = run_document(Path(args.source), Path(args.out), check_identity=not args.skip_identity_check,
                           progress=(lambda pct, label: emit({"percent": pct, "label": label})) if emit else
                           (lambda pct, label: print(f"[{pct:3d}%] {label}", file=sys.stderr)))
    except PipelineError as e:
        (emit or (lambda o: print("error:", o["error"])))({"error": str(e)})
        return 1
    except Exception as e:                            # a bug or an unreadable file: report it, partial files are already gone
        (emit or (lambda o: print("error:", o["error"])))({"error": f"{type(e).__name__}: {e}"})
        return 1
    if emit:
        emit({"done": True, **res})
    else:
        print(f"done: {res['dir']}   ({res['checks_failed']} check(s) failed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
