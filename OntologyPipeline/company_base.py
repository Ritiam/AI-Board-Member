"""
The one contract between shared code and a company.

Shared code (map_report.py, verify.py, pipeline.py) only ever does this:

    parser = load_parser(cfg)              # the company's own class, or the default one below
    result = parser.build(ctx)             # build the report
    parser.checks(report, check, skip)     # extra verify checks

It never looks for a particular file or function inside a company's folder. A company that needs nothing special has
only config.json (+ concept_map.csv) and gets CompanyParser as it is. A company that does need something adds
companies/<name>/company.py with a class called Parser that extends CompanyParser and overrides only what differs:

    closes_section(label)          odd statement layouts (HSBC)
    board_members / attendance_table / holdings_tables / is_rating_table / rating_table
                                   people and structure readers (Siemens); set has_governance_readers = True
    checks(report, check, skip)    verify checks that only fit this company
    build(ctx)                     replace the whole build, if a company ever needs to
"""
from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from company_config import company_module
from concepts import attach_concepts
from ontology import AnnualReport, BodyType, Company, GoverningBody, OperatingSegment, Period
from table_mappers import map_statement_table, statement_from_rows

# Generic English statement titles (IFRS and US-GAAP). A company can override with extractors.primary_statements.
PRIMARY_STATEMENTS = re.compile(
    r"statements? of income|statements? of comprehensive income|statements? of financial position|"
    r"statements? of cash flows|income statement|balance sheets?|statements? of operations", re.I)


def statement_kind(heading: str) -> str:
    h = heading.lower()
    if "comprehensive income" in h:
        return "comprehensive_income"
    if "income" in h or re.search(r"statements? of operations", h):
        return "income_statement"
    if "financial position" in h or "balance sheet" in h:
        return "financial_position"
    if "cash flow" in h:
        return "cash_flows"
    if "changes in equity" in h or "shareholders' equity" in h or "stockholders' equity" in h:
        return "changes_in_equity"
    return "notes"


def load_sibling(company_file: str, name: str):
    """For a company's own company.py: load another helper file from the same folder (e.g. governance.py)."""
    path = Path(company_file).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"company_{path.parent.name}_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@dataclass
class BuildContext:
    """What the shared code hands to a company's build()."""
    document_id: str
    fy: int
    fy_end: Callable
    chunks: list
    tables: dict
    issues: list
    on: Callable[[str], bool]                       # is this ontology module switched on?


@dataclass
class BuildResult:
    report: AnnualReport
    handled: set = field(default_factory=set)       # chunk ids fully covered by deterministic readers
    concept_stats: object = None


class CompanyParser:
    """Default behaviour, driven only by config.json. Companies extend this (see the top of the file)."""
    has_governance_readers = False

    def __init__(self, cfg: dict):
        self.cfg = cfg

    # ---- hooks a company may override -------------------------------------------------------------
    def closes_section(self, label: str) -> bool:
        return False

    def board_members(self, table, **kw):
        raise NotImplementedError("this company has no board reader")

    def attendance_table(self, table, **kw):
        raise NotImplementedError("this company has no attendance reader")

    def holdings_tables(self, tables, **kw):
        raise NotImplementedError("this company has no holdings reader")

    def is_rating_table(self, table) -> bool:
        return False

    def rating_table(self, table, **kw):
        raise NotImplementedError("this company has no rating reader")

    def checks(self, report: dict, check, skip) -> None:
        skip("company-specific checks (ratings, boards)", "none defined for this company")

    # ---- the build ---------------------------------------------------------------------------------
    def build(self, ctx: BuildContext) -> BuildResult:
        cfg = self.cfg
        ex = cfg["extractors"]
        fy_end, fy, document_id = ctx.fy_end, ctx.fy, ctx.document_id
        chunks, tables, issues, on = ctx.chunks, ctx.tables, ctx.issues, ctx.on
        company, short = cfg["name"], cfg["short_name"]
        concept_stats = None
        report = AnnualReport(
            document_id=document_id,
            company=Company(name=company, short_name=short, ticker=cfg["ticker"], country=cfg["country"]),
            period=Period(fiscal_year=fy, end_date=fy_end(fy)),
            accounting_framework=cfg["framework"], presentation_currency=cfg["currency"],
        )

        handled: set[str] = set()            # chunks fully covered by a deterministic mapper
        metrics, segments_seen = [], {}
        boards_cfg = ex.get("boards", [])
        bodies = {b["id"]: GoverningBody(body_key=f"{short} / {b['name']}", company_name=company, name=b["name"],
                                         body_type=BodyType(b["body_type"])) for b in boards_cfg}
        attendance_tables, holdings_tables, ratings = [], [], []
        seg_cfg, att_cfg, rat_cfg, hold_cfg = (ex.get(k) for k in ("segments", "attendance", "ratings", "holdings"))
        if not self.has_governance_readers and (boards_cfg or att_cfg or rat_cfg or hold_cfg):
            issues.append(f"companies/{cfg['_dir'].name}/config.json configures board/holdings/rating readers but the "
                          f"company has no board/holdings/rating readers: those sections are not read")
            boards_cfg, att_cfg, rat_cfg, hold_cfg = [], None, None, None

        ps = ex.get("primary_statements")
        stmt_pages = ps["pages"] if ps and ps["by"] == "pages" else None
        in_pages = lambda c: any(a <= p <= b for p in c.pages for a, b in stmt_pages)
        for idx, c in enumerate(chunks):
            if c.kind != "table":
                continue
            t = tables[c.docling_refs[0]]
            path = c.heading_path
            last = path[-1] if path else ""
            # the line '(In millions, except ...)' usually sits in the text chunk right above the table
            above = chunks[idx - 1] if idx and chunks[idx - 1].kind == "text" else None
            kw = dict(company=short, document_id=document_id, section_path=path, fy_end=fy_end,
                      issues=issues, default_currency=cfg["currency"], units_hint=above.text[-400:] if above else "",
                      extra_close=self.closes_section)

            # financials: consolidated primary statements (group level only, never parent-only statements)
            # - by 'part': the report has a 'Consolidated financial statements' part; part + heading decide
            # - by 'pages': the configured page range decides; the heading or the row labels say which statement
            if on("financials") and ps and (in_pages(c) if stmt_pages else
                                            (c.part == ps["part"] and PRIMARY_STATEMENTS.search(last))):
                if re.search(r"changes in equity|(share|stock)holders.{0,3} equity", last, re.I):
                    kind = "changes_in_equity"            # its columns are equity components, not periods
                else:
                    kind = statement_kind(last) if PRIMARY_STATEMENTS.search(last) else (statement_from_rows(t) or "notes")
                if kind in ("changes_in_equity", "notes") and stmt_pages:
                    issues.append(f"{t['self_ref']} p{c.pages}: table in statement pages not mapped (kind={kind}, "
                                  f"heading={last!r})")
                    continue
                metrics += map_statement_table(t, statement=kind, **kw)
                handled.add(c.chunk_id)
            # financials: segment tables ('3.x <Segment name>' under a 'segment information' heading)
            elif on("financials") and seg_cfg and c.part == seg_cfg["part"] and len(path) >= seg_cfg["min_path_depth"] \
                    and re.search(seg_cfg["path_regex"], path[seg_cfg["path_index"]], re.I):
                seg = re.sub(r"^\d+(\.\d+)*\s+", "", last)
                if seg_cfg.get("skip_regex") and re.search(seg_cfg["skip_regex"], seg, re.I):
                    continue
                ms = map_statement_table(t, segment=seg, statement="segment_table", **kw)
                if ms:
                    segments_seen[seg] = c.chunk_id
                    metrics += ms
                    handled.add(c.chunk_id)
            # governance: member lists
            elif on("governance") and (b := next((b for b in boards_cfg if c.part == b["part"]
                                                  and re.search(b["heading_regex"], last, re.I)), None)):
                self.board_members(t, body=bodies[b["id"]], short_name=short, document_id=document_id,
                                        section_path=path, layout=b["layout"], issues=issues)
                handled.add(c.chunk_id)
            # governance: attendance
            elif on("governance") and att_cfg and c.part == att_cfg["part"] \
                    and re.search(att_cfg["heading_regex"], last, re.I):
                attendance_tables.append((c, t))
                handled.add(c.chunk_id)
            # capital_market: credit rating table
            elif on("capital_market") and rat_cfg and c.reporting_entity == rat_cfg["entity"] and self.is_rating_table(t):
                ratings += self.rating_table(t, company=short, document_id=document_id, section_path=path, issues=issues)
                handled.add(c.chunk_id)
            # holdings: list of subsidiaries
            elif on("holdings") and hold_cfg and c.part == hold_cfg["part"] \
                    and re.search(hold_cfg["heading_regex"], " ".join(path), re.I):
                holdings_tables.append((t, path))
                handled.add(c.chunk_id)

        if on("financials"):
            report.segments = [OperatingSegment(segment_key=f"{short} / {s}", company_name=company, name=s)
                               for s in segments_seen]
            for m in metrics:
                if m.segment_name != "GROUP":
                    m.segment = next(s for s in report.segments if s.name == m.segment_name)
            if cfg["framework"] in ("IFRS", "US-GAAP"):
                concept_stats = attach_concepts(metrics, short, issues, cfg["framework"])
            else:     # no taxonomy map for this framework yet: leave concepts empty, say so once
                concept_stats = {"skipped": f"{cfg['framework']}: no taxonomy map yet"}
                issues.append(f"concept map: {cfg['framework']} has no taxonomy map -> {len(metrics)} metrics unmapped")
            if not metrics:
                issues.append("NO financial metrics extracted: check extractors.primary_statements in "
                              f"companies/{cfg['_file']}")
            report.metrics = metrics

        holdings = []
        if on("holdings") and self.has_governance_readers:
            holdings, _ = self.holdings_tables(holdings_tables, owner=short, document_id=document_id, issues=issues)
            report.holdings = holdings

        if on("governance"):
            committees = []
            if att_cfg:
                for c, t in attendance_tables:     # after the member lists, so names can be matched
                    committees += self.attendance_table(t, board=bodies[att_cfg["board"]], short_name=short,
                                                       company=company, document_id=document_id,
                                                       section_path=c.heading_path, issues=issues)
            for body in bodies.values():
                if body.memberships:
                    body.source = body.memberships[0].source
            # a seat in a consolidated subsidiary is a group position, not an outside directorship
            group = {h.owned_name.lower() for h in holdings if h.is_subsidiary}
            for b in bodies.values():
                for m in b.memberships:
                    keep = []
                    for seat in m.member.external_board_seats:
                        if seat.name.lower() in group:
                            issues.append(f"{m.person_name}: '{seat.name}' is a consolidated subsidiary -> "
                                          f"removed from external seats (footnote marker missing in source)")
                        else:
                            keep.append(seat)
                    m.member.external_board_seats = keep
            report.governing_bodies = [b for b in bodies.values() if b.memberships] + committees

        if on("capital_market"):
            report.credit_ratings = ratings

        report = AnnualReport.model_validate(report.model_dump())     # full validation round-trip
        return BuildResult(report, handled, concept_stats)


def load_parser(cfg: dict) -> CompanyParser:
    """The company's Parser class (companies/<name>/company.py) or the default one."""
    mod = company_module(cfg, "company")
    return mod.Parser(cfg) if mod is not None else CompanyParser(cfg)
