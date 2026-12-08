"""
Per-company setup. One folder per company in companies/<name>/ holds everything that is specific to that company:

    config.json       data: names, fiscal year rule, where the statements are, report section titles   (required)
    concept_map.csv   its line items mapped to IFRS / US-GAAP elements                                  (recommended)
    statements.py     optional code for odd statement layouts (hook: closes_section(label) -> bool)
    governance.py     optional readers for boards, attendance, subsidiaries, ratings
    checks.py         optional extra verify.py checks (hook: run(report, check, skip))

    from company_config import for_document, fiscal_year_end, company_module
    cfg = for_document("NYSE_SI_2025")        # finds the company from a token in the file name ('SI')
    gov = company_module(cfg, "governance")   # the module from the company's folder, or None

Adding a company = copying a folder (e.g. companies/apple/) and editing config.json. Code files are only added when
that company's layout needs them. Required config fields are checked on load, so a typo fails with a clear message
instead of a wrong result. config.json fields:

  keys              file-name tokens that identify the company (NYSE_SI_2025 -> 'SI'); first one is the canonical key
  name, short_name, ticker, country, currency (ISO 4217, presentation currency), framework (IFRS | US-GAAP)
  fiscal_year_end   {"type": "fixed", "month": 9, "day": 30}  or
                    {"type": "last_weekday", "weekday": "saturday", "month": 9}   (Apple)
                    A full date printed in a column header ('September 27, 2025') always wins over this rule.
  default_part      report part before the first recognised heading ('front_matter' is skipped by routing)
  part_titles       {"heading text, lowercase": [part, entity]}  entity: group | parent_company_only | null (inherit)
  extractors        which deterministic readers run, and where. A missing key = that reader is off for this company.
      primary_statements  {"by": "part", "part": ...}  or  {"by": "pages", "pages": [[first, last], ...]}
                          pages = PDF page numbers (Docling page_no), not printed folio numbers
      segments, boards, attendance, ratings, holdings   (see companies/siemens/config.json)
                          boards, attendance, ratings and holdings need the company's governance.py
"""

from __future__ import annotations

import calendar
import importlib.util
import json
import re
from datetime import date, timedelta
from pathlib import Path

DIR = Path(__file__).parent / "companies"
REQUIRED = ["keys", "name", "short_name", "ticker", "country", "currency", "framework", "fiscal_year_end",
            "extractors"]
FRAMEWORKS = {"IFRS", "US-GAAP"}
WEEKDAYS = {n.lower(): i for i, n in enumerate(calendar.day_name)}


def fiscal_year_end(rule: dict, year: int) -> date:
    kind = rule.get("type")
    if kind == "fixed":
        return date(year, rule["month"], rule["day"])
    if kind == "last_weekday":
        d = date(year, rule["month"], calendar.monthrange(year, rule["month"])[1])
        return d - timedelta(days=(d.weekday() - WEEKDAYS[rule["weekday"].lower()]) % 7)
    raise ValueError(f"unknown fiscal_year_end type {kind!r} (use 'fixed' or 'last_weekday')")


def _validate(cfg: dict, path: Path) -> dict:
    missing = [k for k in REQUIRED if k not in cfg]
    if missing:
        raise SystemExit(f"{path.name}: missing field(s) {missing}")
    if cfg["framework"] not in FRAMEWORKS:
        raise SystemExit(f"{path.name}: framework must be one of {sorted(FRAMEWORKS)}, got {cfg['framework']!r}")
    try:
        fiscal_year_end(cfg["fiscal_year_end"], 2000)
    except Exception as e:
        raise SystemExit(f"{path.name}: bad fiscal_year_end: {e}")
    ps = cfg["extractors"].get("primary_statements")
    if ps and ps.get("by") not in ("part", "pages"):
        raise SystemExit(f"{path.name}: extractors.primary_statements.by must be 'part' or 'pages'")
    cfg.setdefault("default_part", "front_matter")
    cfg.setdefault("part_titles", {})
    cfg["part_titles"] = {k.lower(): tuple(v) for k, v in cfg["part_titles"].items()}
    cfg["_dir"] = path.parent
    cfg["_file"] = f"{path.parent.name}/{path.name}"
    return cfg


BROKEN: dict[str, str] = {}      # file-name key -> why that company's config.json cannot be used (filled by load_all)


def load_all() -> dict[str, dict]:
    """{key: config} for every key of every valid company folder. A company whose config.json is broken or still a
    half-filled scaffold is skipped and listed in BROKEN, so it never stops the other companies from running."""
    out: dict[str, dict] = {}
    BROKEN.clear()
    for p in sorted(DIR.glob("*/config.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            BROKEN[p.parent.name.upper()] = f"{p.parent.name}/config.json is not valid JSON: {e}"
            continue
        try:
            cfg = _validate(raw, p)
        except SystemExit as e:
            for k in raw.get("keys", []) if isinstance(raw, dict) else []:
                BROKEN[str(k).upper()] = str(e.code)
            continue
        for k in cfg["keys"]:
            if k.upper() in out:
                raise SystemExit(f"{p.parent.name}/config.json: key {k!r} is already used by {out[k.upper()]['_file']}")
            out[k.upper()] = cfg
    return out


def for_document(name: str) -> dict:
    """Config for a document name/stem: the first file-name token that is a known company key."""
    known = load_all()
    for tok in re.split(r"[_\-\s.]+", name):
        if tok.upper() in known:
            return known[tok.upper()]
        if tok.upper() in BROKEN:
            raise SystemExit(BROKEN[tok.upper()])
    raise SystemExit(f"{name!r}: no company key found in the file name. Known keys: {', '.join(known)}. "
                     f"Add companies/<name>/config.json to register a new company.")


def by_short_name(short_name: str) -> dict | None:
    return next((c for c in load_all().values() if c["short_name"] == short_name), None)


def all_configs() -> list[dict]:
    """Every company once (load_all() lists a company once per key), in folder-name order."""
    seen, out = set(), []
    for cfg in load_all().values():
        if cfg["_file"] not in seen:
            seen.add(cfg["_file"])
            out.append(cfg)
    return sorted(out, key=lambda c: c["_file"])


_modules: dict = {}


def company_module(cfg: dict, name: str):
    """companies/<company>/<name>.py loaded as a module, or None if the company has no such file."""
    path = cfg["_dir"] / f"{name}.py"
    if not path.exists():
        return None
    if path not in _modules:
        spec = importlib.util.spec_from_file_location(f"company_{cfg['_dir'].name}_{name}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _modules[path] = mod
    return _modules[path]
