"""
MCP server: the parsed annual reports as five read-only tools, answered from the v0.7 knowledge graph.

    python mcp_server.py                 stdio server (Claude Desktop, Claude Code)
    from mcp_server import mcp           the app's chat connects to it in the same process (App/chat.py)

Data: every <doc_id>.annual_report.json under results/ and parsed/ (parsed/ wins), or under $ABM_DATA.
The graph is built from them on the first call and kept in memory; restart the server after a new parse.
Every figure comes with its PDF page and an evidence ID  <document>/p<page>/<docling_ref>  (kg/EVIDENCE_ID.md).
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError  # its message reaches the model

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "kg")]

mcp = MCPServer("ai-board-member", instructions=(
    "Figures from companies' annual reports. Start with list_entities. Values are printed values: multiply by "
    "'scale' for full units. Quote the page and evidence_id of every figure you use."))

_lock = threading.Lock()
_cache: dict = {}

FACTS = """
PREFIX abm: <https://example.org/ai-board-member/ontology/>
SELECT ?report ?reportYear ?companyName ?fullName ?name ?label ?statement ?year ?value ?scale ?currency ?unit
       ?concept ?match ?segment ?aspect ?end ?member ?page ?evidence
WHERE {
  ?r a abm:AnnualReport ; abm:documentId ?report ; abm:issuedBy/abm:name ?fullName ;
     abm:period/abm:fiscalYear ?reportYear ; abm:hasMetric ?m .
  ?m abm:companyName ?companyName ; abm:metricName ?name ; abm:reportedLabel ?label ; abm:statement ?statement ;
     abm:fiscalYear ?year ; abm:value ?value ; abm:scale ?scale ; abm:unit ?unit ; abm:segmentName ?segment ;
     abm:basis "reported" ; abm:kind "actual" ; abm:aspectKey ?aspect ; abm:period/abm:endDate ?end ;
     abm:source ?s .
  ?s abm:evidenceId ?evidence .
  OPTIONAL { ?s abm:pages ?page }
  OPTIONAL { ?m abm:currency ?currency }
  OPTIONAL { ?m abm:standardConcept ?concept }
  OPTIONAL { ?m abm:conceptMatch ?match }
  OPTIONAL { ?m abm:dimensionMember ?member }
}
"""


def _report_files() -> dict[str, Path]:
    dirs = [Path(os.environ["ABM_DATA"])] if os.environ.get("ABM_DATA") else [ROOT / "results", ROOT / "parsed"]
    found: dict[str, Path] = {}
    for d in dirs:                                              # later folders win
        for f in sorted(d.rglob("*.annual_report.json")):
            if not any(part.startswith(".") for part in f.relative_to(d).parts):   # skip half-done .partial folders
                found[f.name.removesuffix(".annual_report.json")] = f
    return found


def _data() -> dict:
    """Build the graph once: {facts: [...], reports: {doc_id: {...}}}."""
    with _lock:
        if _cache:
            return _cache
        files = _report_files()
        if not files:
            raise ToolError("No parsed reports found (results/, parsed/ or $ABM_DATA)")
        with contextlib.redirect_stdout(sys.stderr):            # stdout carries the MCP protocol
            from to_rdf import convert_files, load_dataset
            out = Path(tempfile.mkdtemp(prefix="abm_kg_"))
            convert_files(list(files.values()), out)
            rows = load_dataset(out).query(FACTS)
        facts: dict = {}
        for row in rows:
            f = {str(v): (None if row[v] is None else row[v].toPython()) for v in rows.vars}
            f["value"] = float(f["value"])                       # xsd:decimal -> a JSON number, not a string
            key = (f["report"], f["evidence"], f["name"], f["year"], f["segment"], f["statement"], f["aspect"])
            fact = facts.setdefault(key, {**f, "pages": set()})
            if f["page"] is not None:
                fact["pages"].add(int(f["page"]))
        for f in facts.values():
            f["pages"] = sorted(f["pages"])
            f["end"] = str(f["end"])
        reports = {}
        for doc_id, path in files.items():
            r = json.loads(path.read_text(encoding="utf-8"))
            reports[doc_id] = {"path": path, "company": r["company"]["short_name"], "name": r["company"]["name"],
                               "year": r["period"]["fiscal_year"], "currency": r.get("presentation_currency"),
                               "framework": r.get("accounting_framework")}
        _cache.update(facts=list(facts.values()), reports=reports)
        return _cache


def _company(company: str) -> str:
    """'apple', 'Apple Inc.' -> the short name used in the graph."""
    want = company.strip().lower()
    known = {r["company"]: r["name"] for r in _data()["reports"].values()}
    for short, full in known.items():
        if want and (want == short.lower() or want == full.lower() or short.lower() in want):
            return short
    raise ToolError(f"Unknown company {company!r}. Known: {', '.join(sorted(known))}")


def _words(text: str) -> str:
    """'ProfitLoss' / 'profit_loss' / 'Profit (loss)' -> ' profit loss '."""
    spaced = "".join(f" {c}" if c.isupper() else c for c in text.split(":")[-1])
    return " " + " ".join("".join(c if c.isalnum() else " " for c in spaced.lower()).split()) + " "


# Everyday finance words -> the IFRS / US-GAAP elements that mean them. Reports word the same line very differently
# ('Cash generated by operating activities'), so these go by the element, not the label.
ALIASES = {names: elements.split() for keys, elements in (
    ("revenue|revenues|sales|net sales|turnover", "Revenue RevenueFromContractWithCustomerExcludingAssessedTax"),
    ("net income|profit|net profit|profit for the year|earnings|net earnings", "ProfitLoss NetIncomeLoss"),
    ("gross profit|gross margin", "GrossProfit"),
    ("operating income|operating profit|ebit", "OperatingIncomeLoss ProfitLossFromOperatingActivities"),
    ("total assets|assets", "Assets"),
    ("current assets|total current assets", "AssetsCurrent CurrentAssets"),
    ("current liabilities|total current liabilities", "LiabilitiesCurrent CurrentLiabilities"),
    ("income tax|income taxes|tax expense|income tax expense", "IncomeTaxExpenseBenefit IncomeTaxExpenseContinuingOperations"),
    ("goodwill", "Goodwill"),
    ("long term debt", "LongTermDebtNoncurrent"),
    ("total liabilities|liabilities", "Liabilities"),
    ("equity|total equity|shareholders equity|stockholders equity", "Equity StockholdersEquity"),
    ("cash|cash and cash equivalents", "CashAndCashEquivalents CashAndCashEquivalentsAtCarryingValue"),
    ("operating cash flow|operating cash flows|cash from operations|cash flow from operating activities",
     "CashFlowsFromUsedInOperatingActivities NetCashProvidedByUsedInOperatingActivities"),
    ("capital expenditure|capital expenditures|capex",
     "PaymentsToAcquirePropertyPlantAndEquipment PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities "
     "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"),
    ("dividends|dividends paid", "PaymentsOfDividends DividendsPaidClassifiedAsFinancingActivities "
     "DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities"),
) for names in keys.split("|")}


def _matches(fact: dict, metric: str) -> int:
    """0 = no match. Otherwise tier * 100 - extra words (300 = same words). Matches the taxonomy element, the row's
    own name (not its section heading) or the printed label."""
    wanted = _words(metric).split()
    if not wanted:
        return 0
    names = [_words(fact["concept"] or "").split(), _words(fact["name"].split("__")[-1]).split(),
             _words(fact["label"]).split()]
    hits = [len(n) - len(wanted) for n in names if all(w in n for w in wanted)]
    if not hits:
        return 0
    extra = min(max(min(hits), 0), 99)
    if fact["unit"] != "currency" and "share" not in wanted:
        # 'net income' must not answer with earnings per share or a percentage while the amount exists
        return 100 - extra
    if any(n == wanted for n in names):
        return 300
    return (200 if fact["match"] == "exact" and not fact["member"] else 100) - extra


def _tier(score: int) -> int:
    return (score + 99) // 100


def _out(f: dict) -> dict:
    return {"company": f["companyName"], "year": f["year"], "label": f["label"], "value": f["value"],
            "scale": f["scale"], "unit": f["unit"], "currency": f["currency"], "segment": f["segment"],
            "statement": f["statement"], "concept": f["concept"], "concept_match": f["match"],
            "part_of_total": f["member"], "period_end": f["end"], "report": f["report"], "pages": f["pages"],
            "evidence_id": f["evidence"]}


def _select(company: str, metric: str, segment: str) -> list[tuple[int, dict]]:
    short = _company(company)
    facts = [f for f in _data()["facts"]
             if f["companyName"] == short and f["segment"].lower() == segment.strip().lower()]
    # a common word first: the figure(s) tagged with that element, totals only
    for element in ALIASES.get(_words(metric).strip(), []):
        hits = [(300 if f["match"] == "exact" else 299, f) for f in facts
                if f["concept"] and f["concept"].split(":")[-1] == element and not f["member"]
                and f["unit"] == "currency"]
        if hits:
            return hits
    hits = [(_matches(f, metric), f) for f in facts]
    hits = [h for h in hits if h[0]]
    if not hits:
        segments = sorted({f["segment"] for f in _data()["facts"] if f["companyName"] == short})
        raise ToolError(f"No figure matching {metric!r} for {short} in segment {segment!r}. "
                         f"Segments: {', '.join(segments)}. Try the wording of the report, e.g. 'revenue', "
                         f"'net income', 'total assets'.")
    best = max(score for score, _ in hits)
    return [(s, f) for s, f in hits if _tier(s) >= min(_tier(best), 2)]


@mcp.tool()
def list_entities() -> list[dict]:
    """Which companies and fiscal years are available, with their currency, accounting framework and segments."""
    d = _data()
    out = []
    for short in sorted({r["company"] for r in d["reports"].values()}):
        reports = {k: r for k, r in d["reports"].items() if r["company"] == short}
        any_report = next(iter(reports.values()))
        out.append({"company": short, "name": any_report["name"], "currency": any_report["currency"],
                    "framework": any_report["framework"], "reports": sorted(reports),
                    "years": sorted({f["year"] for f in d["facts"] if f["companyName"] == short}),
                    "segments": sorted({f["segment"] for f in d["facts"]
                                        if f["companyName"] == short and f["segment"] != "GROUP"})})
    return out


@mcp.tool()
def get_metric(company: str, metric: str, year: int | None = None, segment: str = "GROUP") -> list[dict]:
    """Reported figures with their source page. metric is plain words ('revenue', 'total assets') or a taxonomy
    element ('ifrs-full:ProfitLoss'). segment='GROUP' means the whole company. Without year, all years."""
    hits = [(s, f) for s, f in _select(company, metric, segment) if year is None or f["year"] == year]
    if not hits:
        raise ToolError(f"{metric!r} exists for {company}, but not for fiscal year {year}")
    # primary statements first: the same amount is often printed again in the cash flow statement or a segment table
    primary = ("income_statement", "financial_position")
    hits.sort(key=lambda h: (-h[0], h[1]["statement"] not in primary, h[1]["concept"] or "", -h[1]["year"],
                             -h[1]["reportYear"]))
    return [_out(f) if score > 200 else {**_out(f), "search_match": "partial - check the label is what you meant"}
            for score, f in hits[:30]]


@mcp.tool()
def compare_periods(company: str, metric: str, segment: str = "GROUP") -> list[dict]:
    """One figure across years, oldest first, with the change from the previous year. When several reports print
    the same figure, the latest report's value is used (a restatement is noted)."""
    latest: dict = {}
    hits = _select(company, metric, segment)
    score = {f["aspect"]: s for s, f in hits}
    for _, f in sorted(hits, key=lambda h: h[1]["reportYear"]):
        previous = latest.get(f["aspect"])
        earlier = previous["restated_from"] if previous else None
        if previous and previous["value"] != f["value"]:
            earlier = previous["value"]
        latest[f["aspect"]] = {**f, "restated_from": earlier}
    series: dict = {}
    for f in latest.values():
        series.setdefault((f["concept"] or f["name"], f["member"], f["label"]), {})[f["year"]] = f
    out = []
    ranked = sorted(series.items(), key=lambda kv: -max(score[f["aspect"]] for f in kv[1].values()))
    for (concept, member, label), by_year in ranked[:8]:
        points = []
        for year in sorted(by_year):
            f, before = by_year[year], by_year.get(year - 1)
            point = {"year": year, "value": f["value"], "report": f["report"], "pages": f["pages"],
                     "evidence_id": f["evidence"]}
            if before and before["value"]:
                point["change_pct"] = round((f["value"] - before["value"]) / abs(before["value"]) * 100, 1)
            if f["restated_from"] is not None:
                point["restated_from"] = f["restated_from"]
            points.append(point)
        first = next(iter(by_year.values()))
        out.append({"label": label, "concept": concept, "part_of_total": member, "scale": first["scale"],
                    "currency": first["currency"], "unit": first["unit"], "points": points})
    return out


@mcp.tool()
def get_evidence(evidence_id: str) -> dict:
    """What stands behind an evidence ID: the figures extracted from that table and the report text there."""
    parts = evidence_id.strip().split("/", 2)
    if len(parts) < 2 or not parts[1].startswith("p") or not parts[1][1:].isdigit():
        raise ToolError("evidence_id looks like <document>/p<page>/<ref>, e.g. NYSE_SI_2025/p43/#/tables/22")
    doc_id, page, ref = parts[0], int(parts[1][1:]), parts[2] if len(parts) == 3 else ""
    d = _data()
    if doc_id not in d["reports"]:
        raise ToolError(f"Unknown report {doc_id!r}. Known: {', '.join(sorted(d['reports']))}")
    facts = [_out(f) for f in d["facts"] if f["report"] == doc_id and
             (f["evidence"] == evidence_id if ref.startswith("#") else page in f["pages"])]
    chunks_file = d["reports"][doc_id]["path"].with_name(f"{doc_id}.chunks.jsonl")
    text, note = [], ""
    if chunks_file.exists():
        with open(chunks_file, encoding="utf-8") as fh:
            chunks = [json.loads(line) for line in fh]
        same = [c for c in chunks if ref in c["docling_refs"]] or [c for c in chunks if page in c["pages"]]
        text = [{"heading": " > ".join(c["heading_path"]), "pages": c["pages"], "text": c["text"][:3000]}
                for c in same[:4]]
    else:
        note = "No chunks.jsonl next to this report, so no page text. Parse the PDF to get it."
    return {"evidence_id": evidence_id, "figures": facts[:60], "report_text": text, "note": note}


@mcp.tool()
def list_flags(company: str, year: int | None = None) -> dict:
    """Things the pipeline could not read for certain and marked for a person to check."""
    short = _company(company)
    flags = []
    for doc_id, r in _data()["reports"].items():
        path = r["path"].with_name(f"{doc_id}.needs_review.jsonl")
        if r["company"] == short and (year is None or r["year"] == year) and path.exists():
            with open(path, encoding="utf-8") as fh:
                flags += [json.loads(line) for line in fh]
    important = [f for f in flags if f.get("severity") != "info"]
    return {"company": short, "total": len(flags), "needing_a_check": len(important),
            "flags": [{"report": f["document_id"], "pages": f["pages"], "reason": f["reason"], "detail": f["detail"]}
                      for f in important[:40]]}


if __name__ == "__main__":
    mcp.run()
